import json
import os
from uuid import uuid4

import pytest


def test_harness_route_leaves_registered_solver_commands_intact():
    pytest.importorskip("psycopg")
    from bess_core.server.graph import route

    def choose(question):
        return route({"question": question, "project_kind": "design"})

    assert choose("/kế-hoạch dựng pack rồi kiểm CAD") == {"harness_request": True}
    assert choose("Hãy tự kiểm CAD trên bản nháp.") == {"harness_request": True}
    assert choose("https://example.test/tu%20kiem%20cad") == {}
    assert choose("/lam-mat gio 0.25 25 1")['tool']['name'] == 'module_cooling'
    assert route({"question": "Thiết kế pack LFP 3S2P", "project_kind": "design", "model": "gpt-6.1-sol"}) == {"harness_request": True}
    assert route({"question": "Thiết kế module tham chiếu 2S1P", "project_kind": "design", "model": "gpt-6.1-sol"}) == {"design_request": True}
    assert choose("Dựng pack Topwell 4S2P có khay, kiểm CAD và chạy Simscape") == {"design_request": True}


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_harness_rejects_ungranted_mcp_and_checks_the_draft_it_created(monkeypatch):
    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.delenv("BESS_POSTGRES_DSN_FILE", raising=False)
    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_STUDIO_MCP_GRANTS", "[]")
    migrate()
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *", (uuid4(), str(uuid4()))).fetchone()
        request_headers = {"Authorization": "Bearer " + start_session(conn, user)["token"]}
    api = TestClient(app, headers=request_headers)

    def post(path, payload):
        response = api.post(path, json=payload)
        assert response.status_code == 200, response.text
        return response.json()

    def work(run):
        task = claim("graph")
        assert task and str(task["run_id"]) == run["id"]
        process(task)

    def send(text):
        run = post(prefix + "/runs", {"text": text, "clientMessageId": str(uuid4()), "device": device,
                                      "profile": profile, "model": "gpt-6.1-sol"})
        work(run)
        return run

    def model_output(run, output):
        job = post("/v1/model/claim", {"device": device, "profile": profile})
        assert job and job["run_id"] == run["id"]
        path = f"/v1/model/{run['id']}/{job['id']}"
        post(path, {"lease": job["lease"], "action": "delta", "text": '{"internal": true}'})
        post(path, {"lease": job["lease"], "action": "completed", "text": json.dumps(output)})
        work(run)

    prefix = f"/v1/projects/{post('/v1/projects', {})['id']}"
    revision = api.get(prefix + "/module").json()["revisionId"]
    profile, device = str(uuid4()), str(uuid4())

    forbidden = send("/ke-hoach dùng MCP mcp.ungranted")
    model_output(forbidden, {"steps": ["mcp.ungranted"]})
    history = api.get(prefix + "/events?afterSeq=0").json()
    assert any(item["kind"] == "failed" and "không được cấp quyền" in item["data"]["message"] for item in history)
    assert not any(item["kind"] == "delta" for item in history)

    run = send("/ke-hoach Thiết kế pack Topwell IFR21700 TWE0501 4S2P cell hình trụ, khay, busbar chữ H và cách điện. Tự kiểm CAD và tóm tắt revision.")
    model_output(run, {"steps": ["revision", "pack_draft"]})
    for _ in range(3):
        work(run)
    current = api.get(prefix + "/module").json()
    draft = current["workflow"]
    assert draft["isDraft"] and current["revisionId"] == revision
    assert len([part for part in draft["snapshot"]["parts"] if part["kind"] == "cell"]) == 8
    history = [item for item in api.get(prefix + "/events?afterSeq=0").json() if item["runId"] == run["id"]]
    assert any(item["data"].get("steps") == ["pack_draft", "cad_review", "revision"] for item in history)
    cad = next(item["data"] for item in history if item["data"].get("stage") == "cad_review")
    assert cad["draftHash"] == draft["draftHash"]
    assert cad["revisionId"] == revision
    assert cad["counts"]["pass"] > 0 and cad["counts"]["insufficient"] > 0
    model_output(run, {"priorities": [75, 1]})
    answer = api.get(prefix + "/chat").json()["messages"][-1]["text"]
    assert "Các điểm cần xác nhận" in answer and "75" not in answer.split("\n", 1)[1]
    assert "8 cell" in answer and "Open CASCADE" in answer
    assert not post(prefix + "/engineering/get_study", {})["parts"]

    project_id = prefix.rsplit("/", 1)[-1]
    monkeypatch.setenv("BESS_STUDIO_MCP_GRANTS", json.dumps([{
        "alias": "catalog", "description": "Read the registered parts catalog", "projectIds": [project_id],
        "endpoint": "https://fixture.example/mcp", "tool": "search", "readOnly": True, "arguments": {"catalog": "cells"},
    }]))
    reference = "Catalog fixture: cell QA-008"
    from bess_core.server import mcp_client

    def mock_mcp(endpoint, tool, arguments, *, token):
        assert (endpoint, tool, arguments, token) == ("https://fixture.example/mcp", "search", {"catalog": "cells"}, None)
        return reference

    monkeypatch.setattr(mcp_client, "call", mock_mcp)
    run = send("/ke-hoach dùng MCP mcp.catalog để xem mã cell")
    model_output(run, {"steps": ["mcp.catalog"]})
    work(run)
    answer = api.get(prefix + "/chat").json()["messages"][-1]["text"]
    assert "Dữ liệu tham khảo từ mcp.catalog" in answer and reference in answer
