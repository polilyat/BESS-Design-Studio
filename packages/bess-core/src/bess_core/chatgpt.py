"""Sign in with ChatGPT for the trusted Windows runtime, using OpenAI's public SIWC contract."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
from secrets import token_urlsafe
from threading import RLock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4
import webbrowser

import jwt

from .agent_prompts import MODEL_OUTPUT_LIMIT
from .chatgpt_storage import CredentialError, CredentialStore

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
DISCOVERY = ISSUER + "/.well-known/openid-configuration"
API = "https://api.openai.com/v1"
CALLBACK = "/auth/callback"
SHARING = "chatgpt.tokens.use.direct"
SCOPE = "openid profile email offline_access resource.invoke " + SHARING
USAGE = "https://chatgpt.com/settings/usage"
MAX_BODY = 2_000_000
TERMINAL_REFRESH_ERRORS = frozenset({
    "invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
    "refresh_token_invalidated", "refresh_token_reused",
})
LIMIT_CODES = frozenset({"subscription_sharing_usage_limit_exceeded", "subscription_sharing_usage_unavailable"})
VERIFIED_EFFORT = {"gpt-6.1-sol": ("low", "medium", "high", "xhigh", "max")}


class ChatGPTError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _provider_error(code: str, http_status: int | None = None) -> ChatGPTError:
    if code in LIMIT_CODES or http_status == 429:
        return ChatGPTError("usage_unavailable", "ChatGPT plan usage is unavailable or its limit was reached. Review usage in ChatGPT settings.")
    if code in TERMINAL_REFRESH_ERRORS or http_status == 401:
        return ChatGPTError("reauth_required", "Please reconnect your ChatGPT account.")
    if http_status == 403:
        return ChatGPTError("plan_unavailable", "OpenAI did not authorize this account or app for this operation.")
    return ChatGPTError("provider_error", "OpenAI could not complete this ChatGPT request. Try again later.")


def _remote(url: str, *, data=None, access_token: str | None = None, stream=False):
    headers = {"Accept": "text/event-stream" if stream else "application/json"}
    if access_token:
        headers["Authorization"] = "Bearer " + access_token
    if data is not None:
        headers["Content-Type"] = "application/json" if stream else "application/x-www-form-urlencoded"
        data = json.dumps(data).encode("utf-8") if stream else urlencode(data).encode("ascii")
    try:
        return build_opener(_NoRedirect).open(Request(url, data=data, headers=headers), timeout=12)
    except HTTPError as exc:
        with exc:
            try:
                error = json.loads(exc.read(65_536)).get("error")
                code = error.get("code", "") if isinstance(error, dict) else error
            except (AttributeError, OSError, ValueError, UnicodeError):
                code = ""
        raise _provider_error(code if isinstance(code, str) else "", exc.code) from None
    except (URLError, TimeoutError, OSError):
        raise ChatGPTError("network_error", "Could not reach OpenAI. Check your connection and retry.") from None


def _json(url: str, **kwargs) -> dict:
    try:
        with _remote(url, **kwargs) as response:
            result = json.loads(response.read(MAX_BODY + 1))
        if isinstance(result, dict):
            return result
    except (OSError, UnicodeError, ValueError):
        pass
    raise ChatGPTError("invalid_response", "OpenAI returned an unexpected response.")


def _openid_url(name: str) -> str:
    value = _json(DISCOVERY).get(name)
    if isinstance(value, str):
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.netloc == "auth.openai.com" and not parts.fragment and not parts.query:
            return value
    raise ChatGPTError("invalid_provider", "OpenAI's published sign-in configuration is unavailable.")


def _identity(token: str, client: str, nonce: str | None) -> dict:
    try:
        key_id = jwt.get_unverified_header(token).get("kid")
        keys = _json(_openid_url("jwks_uri")).get("keys")
        jwk = next((key for key in keys if isinstance(key, dict) and key.get("kid") == key_id and key.get("kty") == "RSA"
                    and key.get("use", "sig") == "sig" and key.get("alg", "RS256") == "RS256"), None) if isinstance(keys, list) and key_id else None
        if jwk is None:
            raise jwt.InvalidTokenError("Unknown signing key")
        signing_key = jwt.PyJWK.from_dict(jwk, algorithm="RS256")
        claims = jwt.decode(token, signing_key.key, algorithms=["RS256"], issuer=ISSUER, audience=client,
                            options={"require": ["sub", "exp", "iss", "aud"]})
    except (jwt.PyJWTError, ValueError, TypeError):
        raise ChatGPTError("identity_invalid", "The returned ChatGPT identity could not be verified.") from None
    subject = claims.get("sub")
    if (not isinstance(subject, str) or not subject or (nonce is not None and claims.get("nonce") != nonce)
            or (isinstance(claims["aud"], list) and len(claims["aud"]) > 1 and claims.get("azp") != client)
            or ("azp" in claims and claims["azp"] != client)):
        raise ChatGPTError("identity_invalid", "The returned ChatGPT identity could not be verified.")
    return {key: claims[key] for key in ("sub", "name", "email") if isinstance(claims.get(key), str)}


def _tokens(response: dict, previous: dict | None = None) -> dict:
    previous = previous or {}
    access = response.get("access_token")
    refresh = response.get("refresh_token")
    expiry = response.get("expires_in")
    scope = response.get("scope", previous.get("scope", ""))
    if (not isinstance(access, str) or not access or str(response.get("token_type")).casefold() != "bearer"
            or type(expiry) is not int or not 0 < expiry <= 86_400 or not isinstance(scope, str)
            or (refresh is not None and (not isinstance(refresh, str) or not refresh))
            or ("offline_access" in scope.split() and not refresh)):
        raise ChatGPTError("invalid_token_response", "OpenAI returned an incomplete ChatGPT session.")
    earliest = response.get("earliest_refresh_at")
    if isinstance(earliest, str):
        try:
            date = datetime.fromisoformat(earliest)
            earliest = date.timestamp() if date.tzinfo else None
        except ValueError:
            earliest = None
    return {"access": access, "refresh": refresh, "expires": time.time() + expiry, "scope": scope,
            "earliest": earliest if type(earliest) in (float, int) else None}


@dataclass
class _Attempt:
    host: str
    client: str | None
    state: str = field(default_factory=token_urlsafe)
    nonce: str = field(default_factory=token_urlsafe)
    verifier: str = field(default_factory=lambda: token_urlsafe(48), init=False)
    result: dict | None = None
    cancelled: bool = False

def _callback(server: HTTPServer, attempt: _Attempt):
    class Handler(BaseHTTPRequestHandler):
        timeout = 2

        def log_message(self, *_args):
            pass

        def do_GET(self):
            expected_host = f"127.0.0.1:{server.server_port}"
            try:
                parts = urlsplit(self.path)
                fields = parse_qs(parts.query, keep_blank_values=True, max_num_fields=12)
            except ValueError:
                fields, parts = {}, None
            state = fields.get("state", [])
            if (self.headers.get_all("Host") != [expected_host] or not parts or parts.netloc
                    or parts.path != CALLBACK or len(state) != 1 or not compare_digest(state[0].encode(), attempt.state.encode())):
                self._reply(400, "Invalid ChatGPT sign-in callback.")
                return
            if any(len(values) != 1 for values in fields.values()):
                self._reply(400, "Invalid ChatGPT sign-in callback.")
                return
            attempt.result = {key: values[0] for key, values in fields.items()}
            self._reply(200, "You can return to BESS Design Studio to check the ChatGPT connection.")

        def _reply(self, code, message):
            body = message.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


class ChatGPT:
    """Expose UI-safe account state, not OpenAI credentials, from the local core."""

    def __init__(self, data_dir: Path):
        self._store = CredentialStore(data_dir)
        self._lock = RLock()
        self._attempt: _Attempt | None = None
        self._error: str | None = None
        self._generation = 0
        self._revoking = False

    @staticmethod
    def _profile(record: dict) -> dict:
        profiles = record.get("profiles", {})
        return profiles.get(record.get("active"), {})

    @staticmethod
    def _account_profiles(record: dict) -> list[dict]:
        return [{"id": profile_id, "name": item.get("name"), "email": item.get("email"),
                 "active": profile_id == record.get("active"), "connected": ChatGPT._is_connected(item),
                 "planUsageEnabled": ChatGPT._is_connected(item) and SHARING in item.get("tokens", {}).get("scope", "").split()}
                for profile_id, item in record.get("profiles", {}).items() if item.get("sub")]

    @staticmethod
    def _is_connected(profile: dict) -> bool:
        tokens = profile.get("tokens", {})
        return bool(tokens.get("refresh") or tokens.get("expires", 0) > time.time())

    def status(self) -> dict:
        result = {"state": "signed_out", "connected": False, "planUsageEnabled": False, "account": None,
                  "accounts": [], "message": None, "usageUrl": USAGE, "revocationPending": False}
        if not self._store.available():
            return {**result, "state": "unavailable", "message": "Protected ChatGPT sign-in requires the Windows desktop."}
        with self._lock:
            try:
                record = self._store.load()
            except (CredentialError, OSError):
                return {**result, "state": "error", "message": "The saved ChatGPT connection is unreadable."}
            profile = self._profile(record)
            tokens = profile.get("tokens", {})
            result["revocationPending"] = self._revoking
            result["accounts"] = self._account_profiles(record)
            if profile.get("sub"):
                result["account"] = {key: profile.get(key) for key in ("name", "email")}
            if self._revoking:
                return {**result, "message": "Disconnecting the saved ChatGPT session."}
            if self._attempt:
                return {**result, "state": "authorizing"}
            if tokens:
                result["connected"] = self._is_connected(profile)
                result["planUsageEnabled"] = result["connected"] and SHARING in tokens.get("scope", "").split()
                result["state"] = ("connected" if result["planUsageEnabled"] else "plan_unavailable") if result["connected"] else "signed_out"
                if result["state"] == "plan_unavailable":
                    result["message"] = "ChatGPT is connected. Plan usage has not been granted for this connection."
            if self._error:
                result["message"] = self._error
                if not result["connected"] and not self._error.startswith("Signed out locally."):
                    result["state"] = "error"
        return result

    def start(self, *, account_id: str | None = None, new_account: bool = False) -> dict:
        with self._lock:
            if self._attempt or self._revoking or not self._store.available():
                return self.status()
            self._error = None
            try:
                record = self._store.load()
                if not record:
                    with self._store.lock():
                        record = self._store.load()
                        if not record:
                            record = {"host": "urn:uuid:" + str(uuid4()), "profiles": {}}
                            self._store.save(record)
                account_id = None if new_account else account_id or record.get("active")
                profile = record.get("profiles", {}).get(account_id, {})
                if account_id is not None and not profile:
                    raise ChatGPTError("account_not_found", "The selected ChatGPT connection could not be found.")
                attempt = _Attempt(record["host"], profile.get("client"))
                server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
                server.timeout = 0.25
                server.RequestHandlerClass = _callback(server, attempt)
                self._attempt = attempt
                self._generation += 1
                try:
                    Thread(target=self._authorize, args=(server, attempt, account_id, profile), daemon=True).start()
                except (OSError, RuntimeError):
                    self._attempt = None
                    server.server_close()
                    raise ChatGPTError("authorization_unavailable", "Could not start the local ChatGPT sign-in.") from None
            except (CredentialError, ChatGPTError, OSError) as exc:
                self._error = str(exc) if isinstance(exc, (CredentialError, ChatGPTError)) else "Could not start the local ChatGPT sign-in."
        return self.status()

    def _authorize(self, server, attempt, account_id, previous):
        redirect = f"http://127.0.0.1:{server.server_port}{CALLBACK}"
        challenge = urlsafe_b64encode(sha256(attempt.verifier.encode()).digest()).decode().rstrip("=")
        args = {
            "client_id": attempt.client or "dynamic_agent_client", "ext_agent_host_id": attempt.host,
            "response_type": "code", "redirect_uri": redirect, "resource": API, "scope": SCOPE,
            "state": attempt.state, "nonce": attempt.nonce, "code_challenge": challenge, "code_challenge_method": "S256",
        }
        if not attempt.client:
            args["agent_name_hint"] = "BESS Design Studio"
        elif previous.get("id_token"):
            args["id_token_hint"] = previous["id_token"]
        if attempt.client and previous.get("needs_consent"):
            args["prompt"] = "consent"
        try:
            with server:
                if not webbrowser.open(AUTHORIZE + "?" + urlencode(args), new=2):
                    raise ChatGPTError("browser_unavailable", "Could not open the system browser for ChatGPT sign-in.")
                deadline = time.monotonic() + 180
                while not attempt.cancelled and attempt.result is None and time.monotonic() < deadline:
                    server.handle_request()
            if attempt.cancelled:
                return
            result = attempt.result
            if result is None:
                raise ChatGPTError("authorization_timeout", "ChatGPT sign-in expired. Choose Continue with ChatGPT to try again.")
            if result.get("error"):
                raise ChatGPTError("authorization_denied", "ChatGPT sign-in was cancelled or OpenAI did not grant access.")
            client = result.get("client_id", attempt.client)
            if not isinstance(client, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", client) or client == "dynamic_agent_client" or (attempt.client and client != attempt.client):
                raise ChatGPTError("registration_incomplete", "OpenAI did not return the expected ChatGPT client registration.")
            code = result.get("code")
            if not isinstance(code, str) or not 0 < len(code) <= 4096:
                raise ChatGPTError("authorization_incomplete", "ChatGPT sign-in returned no authorization code.")
            try:
                response = _json(TOKEN, data={"grant_type": "authorization_code", "client_id": client, "code": code,
                                             "code_verifier": attempt.verifier, "redirect_uri": redirect, "resource": API})
            except ChatGPTError as exc:
                if exc.code == "reauth_required" and not attempt.client:
                    with self._lock, self._store.lock():
                        if not attempt.cancelled:
                            record = self._store.load()
                            profile_id = str(uuid4())
                            record["profiles"][profile_id] = {"client": client, "needs_consent": True}
                            self._store.save({**record, "active": profile_id})
                raise
            token = response.get("id_token")
            if not isinstance(token, str) or not token:
                raise ChatGPTError("identity_invalid", "ChatGPT returned no ID token.")
            identity = _identity(token, client, attempt.nonce)
            if previous.get("sub") and previous["sub"] != identity["sub"]:
                raise ChatGPTError("identity_mismatch", "This authorization returned a different ChatGPT account.")
            tokens = _tokens(response)
            with self._lock, self._store.lock():
                if not attempt.cancelled:
                    record = self._store.load()
                    profile_id = account_id or str(uuid4())
                    record["profiles"][profile_id] = {
                        **identity, "client": client, "tokens": tokens, "id_token": token,
                        "needs_consent": SHARING not in tokens["scope"].split(),
                    }
                    self._store.save({**record, "active": profile_id})
        except (ChatGPTError, CredentialError, OSError) as exc:
            if not attempt.cancelled:
                with self._lock:
                    self._error = str(exc) if isinstance(exc, (ChatGPTError, CredentialError)) else "Could not complete ChatGPT sign-in."
        except Exception:
            with self._lock:
                if self._attempt is attempt:
                    self._error = "Could not complete ChatGPT sign-in."
        finally:
            with self._lock:
                if self._attempt is attempt:
                    self._attempt = None

    def select_account(self, account_id: str) -> dict:
        with self._lock:
            if self._attempt or self._revoking:
                raise ChatGPTError("session_changing", "Wait until the ChatGPT connection finishes changing.")
            if not self._store.available():
                raise ChatGPTError("unavailable", "ChatGPT sign-in requires protected Windows storage.")
            with self._store.lock():
                record = self._store.load()
                if not record.get("profiles", {}).get(account_id, {}).get("sub"):
                    raise ChatGPTError("account_not_found", "The selected ChatGPT connection could not be found.")
                if record.get("active") != account_id:
                    self._store.save({**record, "active": account_id})
                    self._generation += 1
                self._error = None
        return self.status()

    def sign_out(self, account_id: str | None = None) -> dict:
        with self._lock:
            if self._revoking:
                return self.status()
            self._error = None
            self._generation += 1
            generation = self._generation
            if self._attempt:
                self._attempt.cancelled = True
                self._attempt = None
                return self.status()
            if not self._store.available():
                return self.status()
            try:
                record = self._store.load()
                account_id = account_id or record.get("active")
                profile = record.get("profiles", {}).get(account_id, {})
                if not profile.get("tokens") and not profile.get("pending"):
                    return self.status()
                client = profile["client"]
                self._revoking = True
                Thread(target=self._revoke, args=(generation, account_id, client), daemon=True).start()
            except (CredentialError, OSError, RuntimeError):
                self._revoking = False
                self._error = "Protected ChatGPT credentials could not be cleared."
        return self.status()

    def _revoke(self, generation: int, account_id: str, client: str):
        warning = None
        try:
            with self._store.lock():
                record = self._store.load()
                profile = record.get("profiles", {}).get(account_id, {})
                if profile.get("client") != client:
                    return
                refresh = profile.get("pending", {}).get("tokens", profile.get("tokens", {})).get("refresh")
                profile.pop("tokens", None)
                profile.pop("id_token", None)
                profile.pop("pending", None)
                self._store.save(record)
            if refresh:
                for retry in range(2):
                    try:
                        revoke = _openid_url("revocation_endpoint")
                        with _remote(revoke, data={"token": refresh, "token_type_hint": "refresh_token", "client_id": client}):
                            break
                    except ChatGPTError as exc:
                        if retry == 0 and exc.code in {"network_error", "provider_error"}:
                            time.sleep(0.3)
                            continue
                        warning = "Signed out locally. OpenAI revocation could not be confirmed. Disconnect the app in ChatGPT settings if needed."
                        break
        except (CredentialError, OSError):
            warning = "Protected ChatGPT credentials could not be cleared."
        except Exception:
            warning = "Could not confirm the ChatGPT sign-out. Review the connection in ChatGPT settings."
        finally:
            with self._lock:
                if generation == self._generation:
                    self._error = warning
                self._revoking = False

    def _access(self, expected_account_id: str | None = None) -> tuple[str, int]:
        if not self._store.available():
            raise ChatGPTError("unavailable", "ChatGPT sign-in requires protected Windows storage.")
        with self._lock:
            if self._revoking or self._attempt:
                raise ChatGPTError("session_changing", "Wait until the ChatGPT connection finishes changing.")
            generation = self._generation
        with self._store.lock():
            record = self._store.load()
            if expected_account_id is not None and record.get("active") != expected_account_id:
                raise ChatGPTError("session_changing", "Tài khoản ChatGPT đã thay đổi. Hãy gửi lại yêu cầu.")
            profile = self._profile(record)
            tokens = profile.get("tokens", {})
            if SHARING not in tokens.get("scope", "").split():
                raise ChatGPTError("plan_unavailable", "Connect ChatGPT and allow plan usage before requesting a summary.")
            now = time.time()
            earliest = tokens.get("earliest")
            if profile.get("pending") or tokens["expires"] <= now or (tokens["expires"] <= now + 30 and (earliest is None or now >= earliest)):
                tokens = self._refresh(record, profile, tokens)
            if SHARING not in tokens.get("scope", "").split():
                raise ChatGPTError("plan_unavailable", "The refreshed ChatGPT session does not grant plan usage.")
            if generation != self._generation:
                raise ChatGPTError("session_changing", "The ChatGPT connection changed before completing the request.")
            return tokens["access"], generation

    def _refresh(self, record, profile, previous):
        pending = profile.get("pending")
        if pending is None:
            if not previous.get("refresh"):
                raise ChatGPTError("reauth_required", "Please reconnect your ChatGPT account.")
            try:
                response = _json(TOKEN, data={"grant_type": "refresh_token", "client_id": profile["client"],
                                             "refresh_token": previous["refresh"], "resource": API})
            except ChatGPTError as exc:
                if exc.code == "reauth_required":
                    profile.pop("tokens", None)
                    self._store.save(record)
                raise
            pending = {"tokens": _tokens(response, previous), "id_token": response.get("id_token")}
            profile["pending"] = pending
            self._store.save(record)
        identity_token = pending.get("id_token")
        if identity_token:
            try:
                if not isinstance(identity_token, str) or _identity(identity_token, profile["client"], None)["sub"] != profile["sub"]:
                    raise ChatGPTError("identity_mismatch", "The renewed ChatGPT session returned a different account.")
            except ChatGPTError as exc:
                if exc.code in {"identity_mismatch", "identity_invalid"}:
                    profile.pop("pending", None)
                    profile.pop("tokens", None)
                    self._store.save(record)
                raise
            profile["id_token"] = identity_token
        profile["tokens"] = pending["tokens"]
        profile["needs_consent"] = SHARING not in profile["tokens"]["scope"].split()
        profile.pop("pending")
        self._store.save(record)
        return profile["tokens"]

    def list_models(self) -> list[dict]:
        access, generation = self._access()
        try:
            return [{**model, "reasoningEfforts": list(VERIFIED_EFFORT.get(model["slug"], ()))}
                    for model in self._models(access)]
        except ChatGPTError as exc:
            self._handle_api_failure(exc, access, generation)
            raise

    def _handle_api_failure(self, error: ChatGPTError, access: str, generation: int):
        if error.code == "reauth_required":
            try:
                with self._store.lock():
                    if generation != self._generation:
                        return
                    record = self._store.load()
                    profile = self._profile(record)
                    if profile.get("tokens", {}).get("access") == access:
                        profile.pop("tokens", None)
                        profile.pop("id_token", None)
                        profile.pop("pending", None)
                        self._store.save(record)
            except (CredentialError, OSError):
                return
        with self._lock:
            if generation == self._generation:
                self._error = str(error)

    @staticmethod
    def _models(access: str) -> list[dict]:
        catalog = _json(API + "/models", access_token=access).get("models")
        if not isinstance(catalog, list):
            raise ChatGPTError("invalid_response", "OpenAI returned an unexpected model catalog.")
        return [{"slug": item["slug"], "displayName": item["display_name"]} for item in catalog
                if isinstance(item, dict) and item.get("visibility") == "list" and isinstance(item.get("display_name"), str)
                and isinstance(item.get("slug"), str) and item["slug"]]

    def active_profile(self) -> str | None:
        if not self._store.available():
            return None
        with self._lock:
            if self._attempt or self._revoking:
                return None
            record = self._store.load()
            if self._is_connected(self._profile(record)):
                return record.get("active")
        return None

    def respond_to_studio(self, messages, *, model, effort, profile, on_delta, output_limit=MODEL_OUTPUT_LIMIT) -> str:
        from .agent_prompts import BASE_PROMPT

        access, generation = self._access(profile)

        def forward(value):
            if generation != self._generation or self.active_profile() != profile:
                raise ChatGPTError("session_changing", "Tài khoản ChatGPT đã thay đổi. Hãy thử lại.")
            on_delta(value)

        data = {"model": model, "input": [
            {"role": "developer", "content": BASE_PROMPT},
            *messages,
        ], "store": False, "stream": True}
        try:
            if model not in {item["slug"] for item in self._models(access)}:
                raise ChatGPTError("model_unavailable", "Tài khoản ChatGPT hiện không có quyền dùng mô hình đã chọn.")
            if effort:
                if effort not in VERIFIED_EFFORT.get(model, ()):
                    raise ChatGPTError("effort_unavailable", "Mức suy luận này chưa được xác minh cho mô hình.")
                data["reasoning"] = {"effort": effort}
            with _remote(API + "/responses", data=data, access_token=access, stream=True) as response:
                result = _consume(response, on_delta=forward, seconds=300 if output_limit > MODEL_OUTPUT_LIMIT else 180,
                                  output_limit=output_limit)
            if generation != self._generation or self.active_profile() != profile:
                raise ChatGPTError("session_changing", "Tài khoản ChatGPT đã thay đổi. Hãy thử lại.")
            return result
        except ChatGPTError as exc:
            self._handle_api_failure(exc, access, generation)
            raise
        except (OSError, UnicodeError):
            raise ChatGPTError("network_error", "Luồng ChatGPT đã bị gián đoạn.") from None

    def summarize_research(self, sources: list[dict], *, messages: list[dict] | None = None,
                           expected_account_id: str | None = None) -> str:
        from .agent_prompts import research_summary_messages

        if not sources:
            raise ChatGPTError("no_sources", "There are no stored source records to summarize.")
        try:
            access, generation = self._access(expected_account_id) if expected_account_id is not None else self._access()
        except (CredentialError, OSError):
            raise ChatGPTError("session_unavailable", "Could not read the protected ChatGPT session. Try again.") from None
        inputs = research_summary_messages(sources, messages or [])
        try:
            models = self._models(access)
            if not models:
                raise ChatGPTError("no_models", "OpenAI returned no available ChatGPT models for this account.")
            with self._lock:
                if generation != self._generation or self._revoking or self._attempt:
                    raise ChatGPTError("session_changing", "Wait until the ChatGPT connection finishes changing.")
            with _remote(API + "/responses", data={"model": models[0]["slug"], "input": inputs,
                                                  "store": False, "stream": True}, access_token=access, stream=True) as response:
                summary = _consume(response)
            with self._lock:
                if generation != self._generation:
                    raise ChatGPTError("session_changing", "The active ChatGPT connection changed before the summary completed.")
                self._error = None
            return summary
        except ChatGPTError as exc:
            self._handle_api_failure(exc, access, generation)
            raise
        except (OSError, UnicodeError):
            raise ChatGPTError("network_error", "The ChatGPT response stream was interrupted.") from None


def _consume(response, *, on_delta=None, seconds=60, output_limit=MODEL_OUTPUT_LIMIT) -> str:
    chunks = []
    output_size = 0
    body_size = 0
    data = []
    deadline = time.monotonic() + seconds
    while line := response.readline(65_537):
        body_size += len(line)
        if len(line) > 65_536 or body_size > MAX_BODY or time.monotonic() > deadline:
            raise ChatGPTError("stream_limit", "The ChatGPT response exceeded the local stream limit.")
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            data.append(line[5:].lstrip(b" "))
        if line or not data:
            continue
        try:
            event = json.loads(b"\n".join(data))
        except (ValueError, UnicodeError):
            raise ChatGPTError("invalid_response", "OpenAI returned an invalid response stream.") from None
        data.clear()
        if not isinstance(event, dict):
            raise ChatGPTError("invalid_response", "OpenAI returned an invalid response stream.")
        kind = event.get("type")
        if kind == "response.output_text.delta" and isinstance(event.get("delta"), str):
            output_size += len(event["delta"])
            if output_size > output_limit:
                raise ChatGPTError("stream_limit", "Phản hồi Codex dài hơn giới hạn xử lý của Studio.")
            chunks.append(event["delta"])
            if on_delta:
                on_delta(event["delta"])
        if kind == "response.completed":
            summary = "".join(chunks).strip()
            if summary:
                return summary
            raise ChatGPTError("empty_response", "ChatGPT completed without returning a text summary.")
        if kind in {"response.failed", "response.incomplete", "error"}:
            detail = event.get("response")
            error = detail.get("error") if isinstance(detail, dict) else event
            code = error.get("code", "") if isinstance(error, dict) else ""
            raise _provider_error(code if isinstance(code, str) else "")
    raise ChatGPTError("interrupted_response", "ChatGPT disconnected before completing the summary.")
