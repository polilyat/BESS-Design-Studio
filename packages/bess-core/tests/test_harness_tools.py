import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ssl
from threading import Thread
from uuid import uuid4

import pytest

from bess_core.models import DesignError
from bess_core.server import harness_tools, mcp_client


def test_mcp_grants_are_project_scoped_and_revocable(monkeypatch):
    own = uuid4()
    other = uuid4()
    run = {"project_id": own, "user_id": uuid4(), "harness_revision": "r0", "text": "private prompt"}
    grant = {"alias": "cell-catalog", "description": "Read cell data", "projectIds": [str(own)],
             "endpoint": "https://catalog.test/mcp", "tool": "lookup_cell", "readOnly": True,
             "arguments": {"cell": "model-7"}}
    monkeypatch.setenv("BESS_STUDIO_MCP_GRANTS", json.dumps([grant]))
    monkeypatch.delenv("BESS_STUDIO_MCP_GRANTS_FILE", raising=False)
    monkeypatch.setattr(harness_tools, "_authorize", lambda conn, row: "design")
    receipts = []
    monkeypatch.setattr(harness_tools, "event", lambda conn, row, kind, data: receipts.append(data))

    def call(endpoint, tool, arguments, *, token):
        assert (endpoint, tool, arguments, token) == (grant["endpoint"], grant["tool"], grant["arguments"], None)
        return "Data from MCP"

    monkeypatch.setattr(mcp_client, "call", call)
    assert [tool["name"] for tool in harness_tools.catalog(None, run)] == ["cad_review", "mcp.cell-catalog"]
    assert [tool["name"] for tool in harness_tools.catalog(None, {**run, "project_id": other})] == ["cad_review"]
    result = harness_tools.invoke(None, run, "mcp.cell-catalog")
    assert result["reference"] == "Data from MCP" and receipts[0]["revisionId"] == "r0"
    for invalid in ([], [{**grant, "readOnly": False}], [{**grant, "endpoint": "https://u:p@catalog.test/mcp"}]):
        monkeypatch.setenv("BESS_STUDIO_MCP_GRANTS", json.dumps(invalid))
        with pytest.raises(DesignError) as denied:
            harness_tools.invoke(None, run, "mcp.cell-catalog")
        assert denied.value.code == "mcp_forbidden"


@pytest.fixture
def mcp_tls(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta
    from ipaddress import ip_address

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(UTC)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1)).add_extension(
                x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    crt, private = tmp_path / "fixture.crt", tmp_path / "fixture.key"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(crt, private)
    monkeypatch.setenv("SSL_CERT_FILE", str(crt))
    return context


def test_https_mcp_negotiates_session_and_reads_sse(mcp_tls):
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            captured.append((self.path, self.headers["Authorization"], self.headers["Mcp-Session-Id"],
                             self.headers["MCP-Protocol-Version"], message))
            method = message["method"]
            if method == "initialize":
                result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Mcp-Session-Id", "fixture-session")
                self.end_headers()
                self.wfile.write(json.dumps({"id": message["id"], "result": result, "jsonrpc": "2.0"}).encode())
            elif method == "notifications/initialized":
                self.send_response(202)
                self.end_headers()
            else:
                result = {"content": [{"type": "text", "text": "2.4 mm fixture only"}]}
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/message"}\n\n')
                self.wfile.write(b"event: message\ndata: " + json.dumps(
                    {"id": message["id"], "result": result, "jsonrpc": "2.0"}).encode() + b"\r\n\r\n")

        def do_DELETE(self):
            captured.append(self.headers["Mcp-Session-Id"])
            self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = mcp_tls.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = mcp_client.call(f"https://127.0.0.1:{server.server_port}/mcp", "check_clearance", {"mode": "fixture"},
                                     token="fixture-token")
        finally:
            server.shutdown()
            thread.join(timeout=2)
    assert result == "2.4 mm fixture only"
    assert captured[0][:4] == ("/mcp", "Bearer fixture-token", None, None)
    assert captured[2][:4] == ("/mcp", "Bearer fixture-token", "fixture-session", "2025-06-18")
    assert captured[2][4]["params"] == {"name": "check_clearance", "arguments": {"mode": "fixture"}}
    assert captured[-1] == "fixture-session"


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_cad_review_rechecks_exact_draft_and_preserves_hash(monkeypatch):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, event, migrate
    from bess_core.server.module_workflow import latest, queue_pack_draft

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    migrate()
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *", (uuid4(), str(uuid4()))).fetchone()
        auth = {"Authorization": "Bearer " + start_session(conn, user)["token"]}
    client = TestClient(app, headers=auth)
    project = client.post("/v1/projects", json={}).json()["id"]
    prefix = f"/v1/projects/{project}"
    run_id = client.post(f"{prefix}/runs", json={"clientMessageId": str(uuid4()), "text": "test"}).json()["id"]
    run = {"id": run_id, "user_id": user["id"], "project_id": project}
    with connect() as conn:
        assert harness_tools.invoke(conn, run, "cad_review")["checks"][0]["status"] == "insufficient"
        workflow, original = queue_pack_draft(conn, run, {"seriesCells": 2, "parallelCells": 2, "cellLabel": "CAD QA",
            "cellSizeMm": [21.0, 70.0, 21.0], "gapMm": 3.0, "cellShape": "cylinder"})
        row = latest(conn, project)
        pinned = {**run, "harness_revision": row["revision_id"], "harness_workflow": str(workflow),
                  "harness_draft_hash": row["draft_hash"]}
        receipt = harness_tools.invoke(conn, pinned, "cad_review")
        assert receipt["checks"] == original["checks"]
        assert receipt["counts"]["pass"] >= 4 and receipt["counts"]["insufficient"] > 0
        assert receipt["draftHash"] == latest(conn, project)["draft_hash"] == pinned["harness_draft_hash"]
        assert receipt["revisionId"] == pinned["harness_revision"]
        with pytest.raises(DesignError) as stale:
            harness_tools.invoke(conn, {**pinned, "harness_draft_hash": "0" * 64}, "cad_review")
        assert stale.value.code == "workflow_conflict"
        with pytest.raises(DesignError) as outsider:
            harness_tools.invoke(conn, {**pinned, "user_id": uuid4()}, "cad_review")
        assert outsider.value.code == "forbidden"
        conn.execute("DELETE FROM jobs WHERE run_id=%s", (run_id,))
        assert conn.execute("SELECT count(*) AS count FROM module_workflows WHERE project_id=%s", (project,)).fetchone()["count"] == 1
        assert not conn.execute("SELECT 1 FROM events WHERE run_id=%s AND data->>'type'='revision'", (run_id,)).fetchone()
        failure = {**receipt, "stage": "cad_review", "label": "Fixture QA",
                   "checks": [{"id": "cad.solid", "label": "Geometry", "detail": "Geometry regression", "status": "fail"}]}
        event(conn, run, "stage", {**failure, "draftHash": "e" * 64})
    fresh = client.get(f"{prefix}/module").json()["workflow"]
    assert fresh["selfCheck"] == receipt
    with connect() as conn:
        event(conn, run, "stage", failure)
    assert client.get(f"{prefix}/module").json()["workflow"]["selfCheck"]["checks"][0]["status"] == "fail"
    denied = client.post(f"{prefix}/module", json={"action": "approve", "expectedRevisionId": pinned["harness_revision"],
                         "workflowId": str(workflow), "draftHash": pinned["harness_draft_hash"]})
    assert denied.status_code == 409 and "tự kiểm CAD" in denied.json()["message"]
    assert client.get(f"{prefix}/module").json()["revisionId"] == pinned["harness_revision"]
    events = client.get(f"{prefix}/events").json()
    assert any(item["data"].get("draftHash") == row["draft_hash"] for item in events)
    assert any(item["kind"] == "artifact" and item["data"].get("panel") == "problems" for item in events)
