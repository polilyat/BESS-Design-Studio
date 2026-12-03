import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, TextIOWrapper
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import pytest

from bess_core.models import DesignError
from bess_core.__main__ import main as sidecar_main
from bess_core.desktop import Desktop
from bess_core.rpc import Rpc
from bess_core.server.c1_mcp import Session
from bess_core.storage.c1_review import C1Review
from bess_core.storage.design_workspace import PARAMS as WORKSPACE_PARAMS
from bess_core.storage.solver_jobs import PARAMS as SOLVER_PARAMS, READ as SOLVER_READS
from test_core import FIXTURES as REPO_FIXTURES
from test_postgres_engineering import project_database  # noqa: F401


SURVEY = {"site": "Sample DN-01", "service": "PV shift", "demand": "MOCK-LOAD-01",
          "layout": "MOCK-LAYOUT-01", "equipment": "MOCK-INTERFACE-01", "pe": "MOCK-PE-01"}
FIXTURES = Path(os.environ.get("BESS_FIXTURES", REPO_FIXTURES))


def candidate(revision, **cad):
    return {"expectedRevision": revision, "cad": {"wallOpening": True, **cad}, "currentA": 20,
            "thermalProfile": "wide", "survey": SURVEY}


def test_sidecar_mcp_lists_tools_without_api_or_token(monkeypatch, capsys):
    messages = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "get_c1_review"}},
    ]
    lines = "\n".join(json.dumps({"jsonrpc": "2.0", **message}) for message in messages).encode()
    with TextIOWrapper(BytesIO(lines)) as stdin, TextIOWrapper(BytesIO()) as stdout, monkeypatch.context() as env:
        env.delenv("BESS_STUDIO_MCP_TOKEN", raising=False)
        env.setattr(sys, "stdin", stdin)
        env.setattr(sys, "stdout", stdout)
        assert sidecar_main(["--c1-mcp", "--server", "http://127.0.0.1:1", "--project", str(uuid4())]) == 0
        stdout.seek(0)
        initialized, listed, called = map(json.loads, stdout)
    assert initialized["result"]["protocolVersion"] == "2025-11-25"
    listed_tools = {tool["name"]: tool for tool in listed["result"]["tools"]}
    assert set(listed_tools) == {
        "get_c1_review", "preview_c1_review", "save_c1_review", "check_c1_review", "decide_c1_review", "export_c1_review",
    } | WORKSPACE_PARAMS.keys() | SOLVER_PARAMS.keys()
    assert listed_tools["preview_c1_review"]["annotations"]["readOnlyHint"]
    assert listed_tools["preview_c1_review"]["inputSchema"] == listed_tools["save_c1_review"]["inputSchema"]
    for name, params in (WORKSPACE_PARAMS | SOLVER_PARAMS).items():
        assert listed_tools[name]["inputSchema"] == params.model_json_schema(by_alias=True)
    for name in SOLVER_PARAMS:
        assert listed_tools[name]["annotations"]["readOnlyHint"] == (name in SOLVER_READS)
    assert listed_tools["preview_design_assistant_waypoint"]["annotations"]["readOnlyHint"]
    assert not listed_tools["save_design_workspace"]["annotations"]["readOnlyHint"]
    assert called["result"]["structuredContent"]["code"] == "unauthorized"
    assert capsys.readouterr().err == ""


def test_native_review_and_exports_are_bound_to_saved_revision(tmp_path):
    db = tmp_path / "study.sqlite3"
    rpc = Rpc(db, FIXTURES)

    def call(method, body, error=None):
        response = rpc.respond(json.dumps({"id": 1, "method": method, "params": body}))
        if error:
            assert response["error"]["code"] == error
            return response["error"]
        return response["result"]

    initial = call("get_c1_review", {})
    assert initial["revision"] == 0
    assert not initial["checked"] and not initial["analysis"]["geometryPass"]
    assert call("check_c1_review", {"expectedRevision": 0})["checked"]
    call("decide_c1_review", {"expectedRevision": 0, "decision": "approve", "note": "Too soon"}, "c1_concept_blocked")
    first = call("save_c1_review", candidate(0))
    assert first["revision"] == 1 and first["analysis"]["conceptEligible"] and not first["conceptReady"]
    assert call("check_c1_review", {"expectedRevision": 0}, "revision_conflict")["actualRevision"] == 1
    checked = call("check_c1_review", {"expectedRevision": 1})
    assert checked["conceptReady"] and not checked["technicalReady"]
    hold = {"expectedRevision": 1, "decision": "hold", "note": "Confirm design", "expectedDecision": None}
    held = call("decide_c1_review", hold)
    assert call("decide_c1_review", hold) == held
    approval = {**hold, "decision": "approve", "note": "Concept only <sample>"}
    call("decide_c1_review", approval, "revision_conflict")
    approved = call("decide_c1_review", {**approval, "expectedDecision": {"decision": "hold", "note": "Confirm design"}})
    assert approved["decision"]["checkAt"] == checked["check"]["at"]
    assert call("save_c1_review", candidate(1)) == approved
    rpc = Rpc(db, FIXTURES)
    assert call("get_c1_review", {}) == approved
    draft = {**candidate(1, targetPort=""), "currentA": 25, "thermalProfile": "strict",
             "survey": {**SURVEY, "site": "Draft survey"}}
    preview = call("preview_c1_review", draft)
    assert preview["revision"] == 1 and preview["survey"]["site"] == "Draft survey"
    assert preview["currentA"] == 25 and preview["thermalProfile"] == "strict"
    assert preview["cad"]["targetPort"] == "" and not preview["analysis"]["route"]["connected"]
    assert not preview["checked"] and preview["check"] is None and preview["decision"] is None
    assert not preview["conceptReady"] and not preview["technicalReady"]
    assert call("preview_c1_review", candidate(0), "revision_conflict")["actualRevision"] == 1
    call("preview_c1_review", candidate(1, p1Y="1800"), "invalid_params")
    call("preview_c1_review", candidate(1, p2Y=2358), "invalid_c1_input")
    assert call("get_c1_review", {}) == approved
    html = call("export_c1_review", {"expectedRevision": 1, "format": "html"})
    dxf = call("export_c1_review", {"expectedRevision": 1, "format": "dxf"})
    assert html["filename"].endswith("-r1.html") and "Concept only &lt;sample&gt;" in html["content"]
    assert dxf["filename"].endswith("-dc-route-01-r1.dxf") and "c1-local-mm-v1" in dxf["content"]
    changed = call("save_c1_review", candidate(1, targetPort="pcs-01-dc-minus"))
    assert changed["revision"] == 2 and changed["decision"] is None and not changed["checked"]
    call("export_c1_review", {"expectedRevision": 2, "format": "dxf"}, "c1_route_unexportable")
    call("export_c1_review", {"expectedRevision": 2, "format": "html", "path": "test.html"}, "invalid_params")


def test_native_broker_fences_the_selected_project():
    selected, previous = str(uuid4()), str(uuid4())
    desktop = Desktop.__new__(Desktop)
    desktop.binding = {"projectId": selected}
    desktop.call = lambda path, params, **_: (path, params)
    endpoint = f"/v1/projects/{selected}"
    with pytest.raises(DesignError) as stale:
        desktop.engineering(endpoint, "check_c1_review", {"projectId": previous, "expectedRevision": 1})
    assert stale.value.code == "project_changed"
    assert desktop.engineering(endpoint, "check_c1_review", {"projectId": selected, "expectedRevision": 1}) == (
        endpoint + "/engineering/check_c1_review", {"expectedRevision": 1},
    )


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_cas_between_writers_and_project_isolation(backend, tmp_path, request):
    if backend == "postgres":
        project_db = request.getfixturevalue("project_database")
        db, separate = project_db(), project_db()
    else:
        db, separate = tmp_path / "one.sqlite3", tmp_path / "two.sqlite3"
    first, second = C1Review(db), C1Review(db)

    def race(writes):
        barrier = Barrier(2)

        def write(service, method, params, actor):
            barrier.wait(timeout=5)
            try:
                return service.dispatch(method, params, actor)
            except DesignError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=2) as executor:
            replies = [executor.submit(write, *args) for args in writes]
            return [reply.result(timeout=15) for reply in replies]

    saves = race([(first, "save_c1_review", candidate(0), "editor-a"),
                  (second, "save_c1_review", candidate(0, p1Y=1810), "editor-b")])
    assert saves.count("revision_conflict") == 1
    assert first.dispatch("check_c1_review", {"expectedRevision": 1})["conceptReady"]
    decisions = race([(first, "decide_c1_review", {"expectedRevision": 1, "decision": "approve", "note": "A"}, "reviewer-a"),
                      (second, "decide_c1_review", {"expectedRevision": 1, "decision": "hold", "note": "B"}, "reviewer-b")])
    assert decisions.count("revision_conflict") == 1
    winner = next(reply for reply in decisions if isinstance(reply, dict))
    assert first.dispatch("get_c1_review", {})["decision"] == winner["decision"]

    saved, preview = race([
        (first, "save_c1_review", candidate(1, p1Y=1840), "editor-a"),
        (second, "preview_c1_review", candidate(1, p1Y=1900), "viewer"),
    ])
    assert saved["revision"] == 2 and saved["cad"]["p1Y"] == 1840
    if preview != "revision_conflict":
        assert preview["revision"] == 1 and preview["cad"]["p1Y"] == 1900
        assert preview["check"] is None and preview["decision"] is None
    assert second.dispatch("get_c1_review", {}) == saved
    with pytest.raises(DesignError) as stale:
        second.dispatch("preview_c1_review", candidate(1), "viewer")
    assert stale.value.code == "revision_conflict" and stale.value.details["actualRevision"] == 2
    malformed, valid = race([
        (first, "preview_c1_review", candidate(2, p2Y=2358), "viewer"),
        (second, "preview_c1_review", candidate(2, p1Y=1910), "viewer"),
    ])
    assert malformed == "invalid_c1_input" and valid["cad"]["p1Y"] == 1910
    assert first.dispatch("get_c1_review", {}) == saved
    assert C1Review(separate).dispatch("get_c1_review", {})["revision"] == 0


def test_membership_api_and_project_bound_mcp(monkeypatch):
    dsn = os.getenv("BESS_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("Set BESS_TEST_POSTGRES_DSN to an isolated PostgreSQL test database")
    from fastapi.testclient import TestClient
    from bess_core.desktop import api as request_api
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate

    monkeypatch.setenv("BESS_POSTGRES_DSN", dsn)
    monkeypatch.setenv("BESS_BOOTSTRAP", uuid4().hex)
    migrate()
    bootstrap()
    with connect() as conn:
        admin = start_session(conn, conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    client = TestClient(app)
    headers = lambda token: {"Authorization": f"Bearer {token}"}
    admin_headers = headers(admin["token"])
    project = client.post("/v1/projects", headers=admin_headers, json={"title": "C1 Adapter QA", "kind": "design"}).json()["id"]
    endpoint = f"/v1/projects/{project}/engineering/"

    def account(role):
        invitation = client.post("/v1/admin/users", headers=admin_headers, json={
            "username": "qa-c1-" + uuid4().hex, "projectId": project if role else None, "role": role,
        }).json()
        active = client.post("/v1/auth/activate", json={"code": invitation["code"], "password": "test-" + uuid4().hex})
        return invitation["user"]["id"], active.json()["token"]

    viewer_id, viewer_token = account("viewer")
    _, editor_token = account("editor")
    _, outsider_token = account(None)
    reviewer_id, reviewer_token = account("reviewer")
    assert client.post(endpoint + "preview_c1_review", json=candidate(0)).status_code == 401
    assert client.post(endpoint + "preview_c1_review", json=candidate(0), headers=headers(outsider_token)).status_code == 403
    viewer_preview = client.post(endpoint + "preview_c1_review", json=candidate(0), headers=headers(viewer_token))
    assert viewer_preview.status_code == 200
    assert viewer_preview.json()["revision"] == 0 and viewer_preview.json()["analysis"]["geometryPass"]
    assert viewer_preview.json()["decision"] is None and not viewer_preview.json()["conceptReady"]
    with connect() as conn:
        unpublished_schema = f"project_{UUID(project).hex}"
        assert conn.execute("SELECT to_regnamespace(%s) AS value", (unpublished_schema,)).fetchone()["value"] is None
    assert client.post(endpoint + "preview_c1_review", json=candidate(0, p2Y=2358), headers=headers(viewer_token)).status_code == 400
    assert client.post(endpoint + "get_c1_review", json={}, headers=headers(outsider_token)).status_code == 403
    assert client.post(endpoint + "get_c1_review", json={}, headers=headers(viewer_token)).status_code == 200
    assert client.post(endpoint + "save_c1_review", json=candidate(0), headers=headers(viewer_token)).status_code == 403
    assert client.post(endpoint + "decide_c1_review", headers=headers(editor_token), json={
        "expectedRevision": 0, "decision": "hold", "note": "Must be a reviewer",
    }).status_code == 403

    session = Session(lambda method, body: request_api(client, "http://testserver", endpoint + method, body, reviewer_token))

    def mcp(method, params, id_=1):
        return session.respond(json.dumps({"jsonrpc": "2.0", "method": method, "id": id_, "params": params}))

    assert mcp("initialize", {"protocolVersion": "2025-11-25"})["result"]["capabilities"] == {"tools": {}}
    assert session.respond('{"jsonrpc":"2.0","method":"notifications/initialized"}') is None
    assert {tool["name"] for tool in mcp("tools/list", {})["result"]["tools"]} == {
        "get_c1_review", "preview_c1_review", "save_c1_review", "check_c1_review", "decide_c1_review", "export_c1_review",
    } | WORKSPACE_PARAMS.keys() | SOLVER_PARAMS.keys()
    rejected = mcp("tools/call", {"name": "get_c1_review", "arguments": {"projectId": str(uuid4())}})
    assert rejected["error"]["code"] == -32602
    saved = mcp("tools/call", {"name": "save_c1_review", "arguments": candidate(0)})
    assert saved["result"]["structuredContent"]["revision"] == 1
    check = mcp("tools/call", {"name": "check_c1_review", "arguments": {"expectedRevision": 1}})
    assert check["result"]["structuredContent"]["check"]["reviewerId"] == reviewer_id != viewer_id
    notice = mcp("tools/call", {"name": "decide_c1_review", "arguments": {"expectedRevision": 1, "decision": "approve", "note": "Reviewed concept"}})
    approved = notice["result"]["structuredContent"]
    assert approved["decision"]["reviewerId"] == reviewer_id
    preview = mcp("tools/call", {"name": "preview_c1_review", "arguments": candidate(1, p1Y=1900)})
    assert preview["result"]["structuredContent"]["cad"]["p1Y"] == 1900
    assert preview["result"]["structuredContent"]["check"] is None
    assert preview["result"]["structuredContent"]["decision"] is None
    rejected = mcp("tools/call", {"name": "preview_c1_review", "arguments": candidate(1, p1Y="1800")})
    assert rejected["error"]["code"] == -32602
    outdated = mcp("tools/call", {"name": "preview_c1_review", "arguments": candidate(0)})
    assert outdated["result"]["isError"] and outdated["result"]["structuredContent"]["actualRevision"] == 1
    assert mcp("tools/call", {"name": "get_c1_review"})["result"]["structuredContent"] == approved
    stale = mcp("tools/call", {"name": "export_c1_review", "arguments": {"expectedRevision": 0, "format": "html"}})
    assert stale["result"]["isError"] and stale["result"]["structuredContent"]["code"] == "revision_conflict"

    # A reviewer who stays signed in loses this project's reads and exports immediately.
    other = client.post("/v1/projects", headers=headers(reviewer_token), json={"title": "Independent project"}).json()["id"]
    members_url = f"/v1/projects/{project}/members"
    reviewer_url = f"{members_url}/{reviewer_id}"
    assert any(row["id"] == reviewer_id for row in client.get(members_url, headers=admin_headers).json())
    for token in (editor_token, reviewer_token, outsider_token):
        assert client.get(members_url, headers=headers(token)).status_code == 403
        assert client.delete(reviewer_url, headers=headers(token)).status_code == 403
    owner_id = client.get("/v1/auth/session", headers=admin_headers).json()["id"]
    assert client.delete(f"{members_url}/{owner_id}", headers=admin_headers).status_code == 409
    assert client.put(f"{members_url}/{owner_id}", headers=admin_headers, json={"role": "viewer"}).status_code == 409
    assert client.delete(reviewer_url, headers=admin_headers).json() == {"removed": True}
    assert client.delete(reviewer_url, headers=admin_headers).json() == {"removed": False}
    for name, args in [("get_c1_review", {}), ("export_c1_review", {"expectedRevision": 1, "format": "html"})]:
        assert client.post(endpoint + name, json=args, headers=headers(reviewer_token)).status_code == 403
        result = mcp("tools/call", {"name": name, "arguments": args})["result"]
        assert result["isError"] and result["structuredContent"]["code"] == "forbidden"
    assert client.get("/v1/auth/session", headers=headers(reviewer_token)).status_code == 200
    assert client.get(f"/v1/projects/{other}/version", headers=headers(reviewer_token)).status_code == 200
    assert client.post(endpoint + "get_c1_review", json={}, headers=headers(viewer_token)).json()["decision"] == approved["decision"]
