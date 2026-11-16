from base64 import urlsafe_b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from threading import Event
from time import monotonic, sleep, time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

from bess_core import chatgpt
from bess_core.chatgpt_storage import CredentialStore


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI desktop runtime")


def await_state(chat, accepted):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        current = chat.status()
        if accepted(current):
            return current
        sleep(0.01)
    pytest.fail("ChatGPT mock state timed out")


def test_windows_dpapi_encrypts_app_record(tmp_path):
    store = CredentialStore(tmp_path)
    record = {"host": "urn:uuid:test", "profiles": {"mock": {"tokens": {"access": "synthetic-sentinel"}}}}
    with store.lock():
        store.save(record)
    assert b"synthetic-sentinel" not in store.path.read_bytes()
    assert store.load() == {"version": 1, **record}


def test_id_token_rejects_invalid_nonce_audience_and_signature(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks = {"keys": [dict(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True), kid="test", use="sig")]}
    monkeypatch.setattr(chatgpt, "_json", lambda url: {"jwks_uri": chatgpt.ISSUER + "/keys"} if url == chatgpt.DISCOVERY else jwks)
    claims = {"iss": chatgpt.ISSUER, "sub": "unit-account", "aud": "registered-client", "exp": int(time()) + 60, "nonce": "auth-nonce"}
    token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test"})
    assert chatgpt._identity(token, "registered-client", "auth-nonce") == {"sub": "unit-account"}
    for client, nonce in (("other-client", "auth-nonce"), ("registered-client", "different-nonce")):
        with pytest.raises(chatgpt.ChatGPTError, match="could not be verified"):
            chatgpt._identity(token, client, nonce)
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    impostor = jwt.encode(claims, other_key, algorithm="RS256", headers={"kid": "test"})
    with pytest.raises(chatgpt.ChatGPTError, match="could not be verified"):
        chatgpt._identity(impostor, "registered-client", "auth-nonce")


def test_authorization_reuses_registration_and_has_separate_plan_consent(tmp_path, monkeypatch):
    chat = chatgpt.ChatGPT(tmp_path)
    opened = []
    callback = Event()
    monkeypatch.setattr(chatgpt.webbrowser, "open", lambda url, **_args: opened.append(url) or callback.set() or True)
    monkeypatch.setattr(chatgpt, "_identity", lambda *_args: {"sub": "same-account", "name": "Test User"})
    plan_scope = "openid email"

    def exchange(url, *, data):
        query = parse_qs(urlsplit(opened[-1]).query)
        challenge = urlsafe_b64encode(sha256(data["code_verifier"].encode()).digest()).decode().rstrip("=")
        assert url == chatgpt.TOKEN and data["redirect_uri"] == query["redirect_uri"][0]
        assert query["code_challenge"] == [challenge] and data["client_id"] == "issued-mock-client"
        return {"access_token": "synthetic-access", "id_token": "synthetic-id", "token_type": "Bearer",
                "refresh_token": "synthetic-refresh", "expires_in": 3600, "scope": plan_scope}

    monkeypatch.setattr(chatgpt, "_json", exchange)
    assert chat.start()["state"] == "authorizing"
    assert callback.wait(3)
    query = parse_qs(urlsplit(opened[-1]).query)
    assert query["client_id"] == ["dynamic_agent_client"]
    assert query["agent_name_hint"] == ["BESS Design Studio"]
    redirect = query["redirect_uri"][0]
    assert redirect.startswith("http://127.0.0.1:") and redirect.endswith(chatgpt.CALLBACK)
    for parameters, headers in (({"state": "wrong"}, {}), ({"state": query["state"][0]}, {"Host": "localhost"})):
        with pytest.raises(HTTPError, match="400"):
            urlopen(Request(redirect + "?" + urlencode(parameters), headers=headers), timeout=2)
    assert chat.status()["state"] == "authorizing"
    with urlopen(redirect + "?" + urlencode({"state": query["state"][0], "code": "code", "client_id": "issued-mock-client"}), timeout=2):
        pass
    state = await_state(chat, lambda current: current["state"] != "authorizing")
    assert state["state"] == "plan_unavailable" and state["connected"] and not state["planUsageEnabled"]
    assert "synthetic-" not in json.dumps(state)

    callback.clear()
    plan_scope = chatgpt.SCOPE
    assert chat.start()["state"] == "authorizing"
    assert callback.wait(3)
    returning = parse_qs(urlsplit(opened[-1]).query)
    assert returning["client_id"] == ["issued-mock-client"]
    assert returning["ext_agent_host_id"] == query["ext_agent_host_id"]
    assert returning["prompt"] == ["consent"]
    assert "agent_name_hint" not in returning
    with urlopen(returning["redirect_uri"][0] + "?" + urlencode({"state": returning["state"][0], "code": "fresh-code"}), timeout=2):
        pass
    state = await_state(chat, lambda current: current["state"] != "authorizing")
    assert state["state"] == "connected" and state["planUsageEnabled"]
    assert len(state["accounts"]) == 1


def test_sign_out_clears_protected_tokens_and_revokes_without_blocking(tmp_path, monkeypatch):
    chat = chatgpt.ChatGPT(tmp_path)
    record = {"host": "urn:uuid:test", "active": "example", "profiles": {"example": {
        "sub": "test", "client": "registered-client", "id_token": "prior-token",
        "tokens": {"access": "mock-access", "refresh": "mock-renewal", "expires": time() + 50, "scope": chatgpt.SCOPE},
    }}}
    with chat._store.lock():
        chat._store.save(record)
    started, release = Event(), Event()
    monkeypatch.setattr(chatgpt, "_openid_url", lambda field: "https://auth.openai.com/revoke")

    def remote(_url, *, data):
        assert data == {"token": "mock-renewal", "token_type_hint": "refresh_token", "client_id": "registered-client"}
        started.set()
        assert release.wait(3)
        return BytesIO()

    monkeypatch.setattr(chatgpt, "_remote", remote)
    assert chat.sign_out()["connected"] is False
    assert started.wait(3)
    assert chat.status()["revocationPending"]
    stored = chat._store.load()["profiles"]["example"]
    assert stored == {"sub": "test", "client": "registered-client"}
    release.set()
    assert await_state(chat, lambda state: not state["revocationPending"])["state"] == "signed_out"


def test_summary_contract_only_transmits_public_metadata_and_requires_completion(tmp_path, monkeypatch):
    chat = chatgpt.ChatGPT(tmp_path)
    monkeypatch.setattr(chat, "_access", lambda: ("fake access", 0))
    monkeypatch.setattr(chatgpt, "_json", lambda *_args, **_kwargs: {"models": [
        {"visibility": "hidden", "slug": "hidden", "display_name": "Hidden"},
        {"visibility": "list", "slug": "visible", "display_name": "Visible"},
    ]})
    lines = (b'data: {"type":"response.output_text.delta","delta":"summary"}\r\n\r\n'
             b'data: {"type":"response.completed"}\r\n\r\n')

    def responses(url, *, data, access_token, stream):
        assert url == chatgpt.API + "/responses" and stream and access_token == "fake access"
        assert data["model"] == "visible" and data["store"] is False and data["stream"] is True
        assert [item["role"] for item in data["input"]] == ["developer", "user"]
        assert "jurisdiction" in data["input"][0]["content"]
        prompt = data["input"][1]["content"]
        assert "public title" in prompt and "private location" not in prompt and "excerpt text" not in prompt
        return BytesIO(lines)

    monkeypatch.setattr(chatgpt, "_remote", responses)
    assert chat.summarize_research([{"id": "x", "title": "public title", "location": "private location", "excerpt": "excerpt text"}]) == "summary"
    with pytest.raises(chatgpt.ChatGPTError, match="before completing"):
        chatgpt._consume(BytesIO(lines.split(b'data: {"type":"response.completed"}')[0]))


def test_cad_plan_stream_has_a_larger_bounded_output():
    from bess_core.agent_prompts import CAD_LAYOUT_OUTPUT_LIMIT, MODEL_OUTPUT_LIMIT

    text = "x" * (MODEL_OUTPUT_LIMIT + 1)
    stream = b'data: {"type":"response.output_text.delta","delta":"' + text.encode() + b'"}\n\n'
    stream += b'data: {"type":"response.completed"}\n\n'
    with pytest.raises(chatgpt.ChatGPTError, match="giới hạn"):
        chatgpt._consume(BytesIO(stream))
    assert chatgpt._consume(BytesIO(stream), output_limit=CAD_LAYOUT_OUTPUT_LIMIT) == text


def test_account_switch_and_targeted_disconnect(tmp_path, monkeypatch):
    chat = chatgpt.ChatGPT(tmp_path)
    def profile(name):
        return {"sub": name, "client": "client-" + name, "tokens": {
            "access": "access-" + name, "refresh": "refresh-" + name, "expires": time() + 300, "scope": chatgpt.SCOPE,
        }}
    with chat._store.lock():
        chat._store.save({"host": "urn:uuid:test", "active": "first",
                          "profiles": {name: profile(name) for name in ("first", "second")}})
    monkeypatch.setattr(chatgpt, "_openid_url", lambda _field: "https://auth.openai.com/revoke")
    revoked = []

    def revoke(_url, *, data):
        revoked.append(data["token"])
        return BytesIO()

    monkeypatch.setattr(chatgpt, "_remote", revoke)
    state = chat.select_account("second")
    assert [account["id"] for account in state["accounts"] if account["active"]] == ["second"]
    assert chat._access()[0] == "access-second"
    chat.sign_out("first")
    state = await_state(chat, lambda state: not state["revocationPending"])
    assert revoked == ["refresh-first"]
    assert [account["id"] for account in state["accounts"] if account["connected"]] == ["second"]
    assert chat._access()[0] == "access-second"


def test_refresh_preserves_rotated_tokens_across_jwks_network_failure(tmp_path, monkeypatch):
    chat = chatgpt.ChatGPT(tmp_path)
    record = {"host": "urn:uuid:test", "active": "example", "profiles": {"example": {
        "sub": "test", "client": "registered-client", "id_token": "prior-token",
        "tokens": {"access": "old-access", "refresh": "old-renewal", "expires": time() - 1, "scope": chatgpt.SCOPE},
    }}}
    with chat._store.lock():
        chat._store.save(record)
    refresh_requests = []

    def refresh(url, *, data):
        assert url == chatgpt.TOKEN and data["refresh_token"] == "old-renewal"
        refresh_requests.append(url)
        return {"access_token": "new-access", "refresh_token": "new-renewal", "id_token": "rotated-id",
                "token_type": "Bearer", "expires_in": 3600}

    def network_failure(*_args):
        raise chatgpt.ChatGPTError("network_error", "Key service temporarily unavailable.")

    monkeypatch.setattr(chatgpt, "_json", refresh)
    monkeypatch.setattr(chatgpt, "_identity", network_failure)
    with pytest.raises(chatgpt.ChatGPTError, match="temporarily unavailable"):
        chat._access()
    pending = chat._store.load()["profiles"]["example"]["pending"]
    assert pending["tokens"]["refresh"] == "new-renewal"

    monkeypatch.setattr(chatgpt, "_identity", lambda *_args: {"sub": "test"})
    restarted = chatgpt.ChatGPT(tmp_path)
    assert restarted._access()[0] == "new-access"
    active = restarted._store.load()["profiles"]["example"]
    assert active["tokens"]["refresh"] == "new-renewal" and "pending" not in active
    assert len(refresh_requests) == 1
