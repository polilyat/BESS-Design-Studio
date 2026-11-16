import os
from uuid import uuid4

import pytest

DSN = os.getenv("BESS_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="External PostgreSQL QA DSN required")


def test_shared_chat_and_fenced_model_delivery(monkeypatch):
    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", DSN)
    monkeypatch.setenv("BESS_BOOTSTRAP", "test-bootstrap-unused-if-admin-already-exists")
    migrate()
    bootstrap()
    with connect() as conn:
        from bess_core.server.auth import start_session

        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        head = start_session(conn, admin)
    client = TestClient(app, raise_server_exceptions=False)
    authorized = lambda token: {"Authorization": "Bearer " + token}
    admin_header = authorized(head["token"])
    reference = {"title": "QA 40HC", "kind": "demo"}
    monkeypatch.delenv("BESS_ALLOW_REFERENCE_PROJECTS", raising=False)
    assert client.post("/v1/projects", json=reference, headers=admin_header).status_code == 400
    monkeypatch.setenv("BESS_ALLOW_REFERENCE_PROJECTS", "true")
    project = client.post("/v1/projects", json=reference, headers=admin_header).json()["id"]
    base = f"/v1/projects/{project}"
    accounts = []
    for role in ["editor", "viewer", None]:
        user = client.post("/v1/admin/users", headers=admin_header,
                           json={"username": "qa-" + uuid4().hex, "projectId": project, "role": role}).json()
        password = "qa-password-" + uuid4().hex
        out = client.post("/v1/auth/activate", json={"code": user["code"], "password": password})
        assert out.status_code == 200, out.text
        assert client.post("/v1/auth/activate", json={"code": user["code"], "password": password}).status_code == 400
        accounts.append((user["user"], authorized(out.json()["token"]), password))
    (user, editor, password), (_, viewer, _), (_, outsider, _) = accounts

    def post(suffix, json, headers=editor, status=200):
        response = client.post(base + suffix, json=json, headers=headers)
        assert response.status_code == status, response.text
        return response.json()

    first = post("/engineering/get_study", {})
    assert post("/engineering/get_study", {}, viewer)["revisionId"] == first["revisionId"]
    info = client.get(base + "/version", headers=viewer)
    assert info.status_code == 200, info.text
    assert info.json()["revisionId"] == first["revisionId"]
    for url in ["/chat", "/events", "/version"]:
        assert client.get(base + url, headers=outsider).status_code == 403
    post("/engineering/get_cad", {"expectedRevisionId": first["revisionId"]}, outsider, 403)
    post("/engineering/get_research", {}, outsider, 403)
    post("/engineering/get_knowledge", {}, outsider, 403)
    knowledge = post("/engineering/get_knowledge", {}, viewer)
    assert knowledge["revisionId"] == first["revisionId"]
    post("/engineering/start_simulation", {"solver": "pybamm"}, viewer, 403)

    payload = {"clientMessageId": str(uuid4()), "text": "Đọc revision"}
    post("/runs", payload, viewer, 403)
    first_run = post("/runs", payload)
    assert post("/runs", payload)["id"] == first_run["id"]
    post("/runs", {**payload, "text": "changed"}, status=409)
    post("/runs", {**payload, "clientMessageId": str(uuid4())}, status=409)
    while position := claim("graph"):
        process(position)
    snapshot = client.get(base + "/chat", headers=viewer).json()
    assert [item["role"] for item in snapshot["messages"]] == ["user", "assistant"]
    cursor = snapshot["latestSeq"]
    assert first["revisionId"] in snapshot["messages"][-1]["text"]

    affinity = {"profile": str(uuid4()), "device": str(uuid4())}
    run = post("/runs", {"text": "Tóm tắt thêm", "clientMessageId": str(uuid4()), **affinity,
                         "model": "gpt-6.1-sol", "effort": "high"})
    process(claim("graph"))
    assert client.post("/v1/model/claim", json=affinity, headers=viewer).json() is None
    result = client.post("/v1/model/claim", json=affinity, headers=editor).json()
    assert result["effort"] == "high"
    assert first["revisionId"] in str(result["payload"]["messages"])
    path = f"/v1/model/{run['id']}/{result['id']}"
    assert client.post(path, json={"lease": str(uuid4()), "action": "completed", "text": "stale"},
                       headers=editor).status_code == 409
    for action, text in [("delta", "Đã đối chiếu"), ("completed", "Đã đối chiếu revision.")]:
        response = client.post(path, json={"lease": result["lease"], "action": action, "text": text},
                               headers=editor)
        assert response.status_code == 200, response.text
    process(claim("graph"))
    events = client.get(base + f"/events?afterSeq={cursor}", headers=viewer).json()
    assert [event["kind"] for event in events] == ["queued", "stage", "delta", "completed"]
    other = client.post("/v1/auth/login", json={"username": user["username"], "password": password})
    assert other.status_code == 200
    new = "qa-new-password-" + uuid4().hex
    assert client.post("/v1/auth/password", headers=editor,
                       json={"currentPassword": password, "newPassword": new}).status_code == 200
    assert client.get("/v1/auth/session", headers=authorized(other.json()["token"])).status_code == 401
    assert client.get("/v1/auth/session", headers=editor).status_code == 200

    run = post("/runs", {"text": "/pybamm", "clientMessageId": str(uuid4())})
    cancelled = post(f"/runs/{run['id']}/stop", {})
    assert cancelled["status"] == "cancelled"
    retried = post(f"/runs/{run['id']}/retry", {})
    assert retried["id"] != run["id"]
    post(f"/runs/{retried['id']}/stop", {})
    lookup = post("/runs", {"text": "/knowledge Rack 05", "clientMessageId": str(uuid4())})
    while position := claim("graph"):
        process(position)
    graph_events = client.get(base + "/events", headers=viewer).json()
    assert any(item["kind"] == "artifact" and item["runId"] == lookup["id"]
               and item["data"]["id"] == "part:rack-05" for item in graph_events)
