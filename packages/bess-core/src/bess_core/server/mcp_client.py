"""Execute a single read-only grant using the MCP Streamable HTTP transport."""

import json
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from time import monotonic
from urllib.parse import urlsplit

from ..models import DesignError


VERSION = "2025-11-25"
COMPATIBLE_VERSIONS = {VERSION, "2025-06-18", "2025-03-26"}
MAX_REPLY_BYTES = 64 * 1024


def _unavailable():
    return DesignError("mcp_unavailable", "Máy chủ MCP không trả kết quả hợp lệ trong giới hạn cho phép.")


def _reply(response, request_id, deadline):
    content_type = response.headers.get_content_type()
    received = 0
    pending = b""
    event_data = []
    if content_type not in {"application/json", "text/event-stream"}:
        raise _unavailable()
    while monotonic() < deadline:
        chunk = response.read1(min(4096, MAX_REPLY_BYTES + 1 - received))
        received += len(chunk)
        if received > MAX_REPLY_BYTES:
            break
        pending += chunk
        if content_type == "text/event-stream":
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                line = line.rstrip(b"\r")
                if line.startswith(b"data:"):
                    event_data.append(line[5:].removeprefix(b" "))
                elif not line and event_data:
                    value = json.loads(b"\n".join(event_data))
                    event_data.clear()
                    if isinstance(value, dict) and value.get("id") == request_id:
                        return value
        if not chunk:
            if content_type == "application/json":
                return json.loads(pending)
            break
    raise _unavailable()


BRAVE_COMPOSE_ENDPOINT = "http://brave-search:8080/mcp"


def call(endpoint, tool, arguments, *, token=None):
    url = urlsplit(endpoint)
    connection = HTTPConnection if endpoint == BRAVE_COMPOSE_ENDPOINT else HTTPSConnection
    port = url.port or 443
    deadline = monotonic() + 18
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
               "Connection": "close"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    def send(method, params=None, request_id=None):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise _unavailable()
        request = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            request["params"] = params
        if request_id is not None:
            request["id"] = request_id
        conn = connection(url.hostname, port, timeout=min(remaining, 5))
        try:
            conn.request("POST", url.path or "/", body=json.dumps(request, allow_nan=False).encode(), headers=headers)
            with conn.getresponse() as response:
                if request_id is None and response.status == 202:
                    return None, None
                if request_id is None or response.status != 200:
                    raise _unavailable()
                message = _reply(response, request_id, deadline)
                if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
                        or type(message.get("id")) is not int or message["id"] != request_id
                        or "error" in message or not isinstance(message.get("result"), dict)):
                    raise _unavailable()
                return message["result"], response.headers.get("Mcp-Session-Id")
        except (OSError, HTTPException, ValueError, RecursionError):
            raise _unavailable() from None
        finally:
            conn.close()

    hello, session = send("initialize", {"protocolVersion": VERSION, "capabilities": {},
                                         "clientInfo": {"name": "BESS Design Studio", "version": "0.9.0"}}, 1)
    version = hello.get("protocolVersion")
    capabilities = hello.get("capabilities")
    if not isinstance(version, str) or version not in COMPATIBLE_VERSIONS or not isinstance(capabilities, dict) or "tools" not in capabilities:
        raise _unavailable()
    headers["MCP-Protocol-Version"] = version
    if session:
        if len(session) > 256 or not session.isascii() or not all(33 <= ord(char) <= 126 for char in session):
            raise _unavailable()
        headers["Mcp-Session-Id"] = session
    try:
        send("notifications/initialized")
        result, _ = send("tools/call", {"name": tool, "arguments": arguments}, 2)
        if result.get("isError"):
            raise DesignError("mcp_tool_failed", "Công cụ MCP đã báo lỗi.")
        content = result.get("content")
        texts = [item["text"] for item in content if isinstance(item, dict) and item.get("type") == "text"
                 and isinstance(item.get("text"), str)] if isinstance(content, list) else []
        if not texts and isinstance(result.get("structuredContent"), dict):
            texts = [json.dumps(result["structuredContent"], ensure_ascii=False)]
        if not texts:
            raise DesignError("mcp_empty", "Công cụ MCP chưa trả dữ liệu văn bản hoặc JSON.")
        return "\n".join(texts)[:6000]
    finally:
        if session and (remaining := deadline - monotonic()) > 0:
            conn = connection(url.hostname, port, timeout=min(remaining, 2))
            try:
                conn.request("DELETE", url.path or "/", headers=headers)
                conn.getresponse().close()
            except (OSError, HTTPException):
                pass
            finally:
                conn.close()
