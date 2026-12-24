"""Project-scoped FastAPI review against the opt-in PostgreSQL QA database."""
import json
import os
from uuid import uuid4

import pytest


@pytest.mark.skipif(not os.environ.get("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
def test_authenticated_workspace_review_and_separate_signatures(monkeypatch):
    from fastapi.testclient import TestClient
    from bess_core.desktop import api as request_api
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.c1_mcp import Session
    from bess_core.server.database import connect, migrate

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", uuid4().hex)
    migrate()
    bootstrap()
    with connect() as conn:
        admin = start_session(conn, conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    client = TestClient(app)
    admin_headers = {"Authorization": "Bearer " + admin["token"]}
    def post(path, body, headers, expected=200):
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == expected, (path, response.status_code, response.text)
        return response.json()
    def create(title):
        return post("/v1/projects", {"kind": "design", "title": title}, admin_headers)["id"]
    first, second = create("QA Đông"), create("QA Tây")
    def account(role):
        invitation = post("/v1/admin/users", {"username": "qa-bess-" + uuid4().hex,
            "projectId": first if role else None, "role": role}, admin_headers)
        user = post("/v1/auth/activate", {"code": invitation["code"], "password": "qa-" + uuid4().hex}, {})
        return invitation["user"]["id"], {"Authorization": "Bearer " + user["token"]}
    _, viewer = account("viewer")
    editor_id, editor = account("editor")
    _, outsider = account(None)
    reviewer_id, reviewer = account("reviewer")
    investor_id, investor = account("owner")
    def rpc(method, body, who, expected=200, project=first):
        return post(f"/v1/projects/{project}/engineering/{method}", body, who, expected)

    def mcp_session(who, project=first):
        token = who["Authorization"].removeprefix("Bearer ")
        endpoint = f"/v1/projects/{project}/engineering/"
        session = Session(lambda method, body: request_api(client, "http://testserver", endpoint + method, body, token))
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}
        assert session.respond(json.dumps(init))["result"]["protocolVersion"] == "2025-11-25"
        assert session.respond('{"jsonrpc":"2.0","method":"notifications/initialized"}') is None
        return session

    def tool(session, name, args):
        return session.respond(json.dumps({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": args},
        }))

    viewer_mcp = mcp_session(viewer)
    editor_mcp = mcp_session(editor)
    outside_mcp = mcp_session(outsider)
    admin_mcp = mcp_session(admin_headers)
    investor_mcp = mcp_session(investor)
    rpc("get_design_workspace", {}, {}, 401)
    rpc("get_design_workspace", {}, outsider, 403)
    rpc("get_design_workspace", {}, viewer, project=second, expected=403)
    empty = rpc("get_design_workspace", {}, viewer)
    assert empty["projectId"] == first and empty["design"]["name"] == "QA Đông"
    fixture = {"fixture": "an-phu-ready", "expectedRevision": 0}
    rpc("import_design_fixture", fixture, viewer, 403)
    for session, method, args in [
        (outside_mcp, "get_design_workspace", {}),
        (mcp_session(viewer, second), "get_design_workspace", {}),
        (outside_mcp, "import_design_fixture", fixture),
        (viewer_mcp, "import_design_fixture", fixture),
    ]:
        denied = tool(session, method, args)["result"]
        assert denied["isError"] and denied["structuredContent"]["code"] == "forbidden"
    assert tool(viewer_mcp, "get_design_workspace", {"projectId": second})["error"]["code"] == -32602
    assert tool(editor_mcp, "import_design_fixture", fixture | {"actorId": reviewer_id})["error"]["code"] == -32602
    design = tool(editor_mcp, "import_design_fixture", fixture)["result"]["structuredContent"]["design"]
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    body = {"expectedRevision": 1, "design": design}
    rpc("save_design_workspace", body, viewer, 403)
    saved = rpc("save_design_workspace", body, editor)
    assert rpc("save_design_workspace", body, editor, 409)["code"] == "revision_conflict"
    stale = tool(investor_mcp, "save_design_workspace", body)["result"]
    assert stale["isError"] and stale["structuredContent"]["code"] == "revision_conflict"
    assert stale["structuredContent"]["actualRevision"] == 2
    assert tool(investor_mcp, "get_design_workspace", {})["result"]["structuredContent"] == saved
    checked = rpc("check_design_workspace", {"expectedRevision": 2}, editor)
    assert checked["technicalReady"] and checked["analysis"]["electrical"][0]["lossW"] == 810.4
    decision = {"expectedRevision": 3, "action": "approve", "note": "Reviewed sample fixtures"}
    rpc("decide_design_workspace", decision, editor, 403)
    rpc("decide_design_workspace", decision | {"action": "accept"}, investor, 400)
    early = tool(investor_mcp, "decide_design_workspace", decision | {"action": "accept"})["result"]
    assert early["isError"] and early["structuredContent"]["code"] == "review_blocked"

    # The project owner can perform the chief step, but cannot also record the investor step.
    chief = rpc("decide_design_workspace", decision, admin_headers)
    after = {"expectedRevision": 4, "action": "accept", "note": "Sample decision"}
    same_actor = tool(admin_mcp, "decide_design_workspace", after)["result"]
    assert same_actor["isError"] and same_actor["structuredContent"]["code"] == "forbidden"
    rpc("decide_design_workspace", after, reviewer, 403)
    accepted = tool(investor_mcp, "decide_design_workspace", after)["result"]["structuredContent"]
    assert accepted["state"] == "accepted" and accepted["decisions"][1]["actorId"] == investor_id
    assert chief["decisions"][0]["actorId"] != investor_id
    assert rpc("get_design_workspace", {}, viewer) == accepted
    assert rpc("get_design_workspace", {}, admin_headers, project=second)["revision"] == 0
    exported = tool(viewer_mcp, "export_design_workspace", {"expectedRevision": 5, "format": "json"})
    assert json.loads(exported["result"]["structuredContent"]["content"]) == accepted

    design["profileId"] = "strict"
    rpc("save_design_workspace", {"design": design, "expectedRevision": 5}, editor)
    blocked = rpc("check_design_workspace", {"expectedRevision": 6}, reviewer)
    assert blocked["state"] == "blocked" and not blocked["decisions"]
    rpc("decide_design_workspace", decision | {"expectedRevision": 7}, reviewer, 400)
    returned = rpc("decide_design_workspace", {"expectedRevision": 7, "action": "return", "note": "Revisit heat data"}, reviewer)
    assert returned["state"] == "step7" and returned["decisions"][0]["actorId"] == reviewer_id
    bend = {"expectedRevision": returned["revision"], "routeId": route["id"], "waypointIndex": 1,
            "xMm": route["points"][1]["xMm"], "yMm": route["points"][1]["yMm"] + 100}
    rpc("preview_design_assistant_waypoint", bend, viewer, 403)
    proposal = rpc("preview_design_assistant_waypoint", bend, editor)
    confirmed = bend | {"token": proposal["token"]}
    rpc("confirm_design_assistant_waypoint", confirmed, viewer, 403)
    rpc("confirm_design_assistant_waypoint", confirmed, reviewer, 409)
    assert rpc("get_design_workspace", {}, viewer) == returned
    saved = rpc("confirm_design_assistant_waypoint", confirmed, editor)
    assert saved["decisions"] == []
    assert saved["assistantChange"]["actorId"] == editor_id
    assert rpc("get_design_workspace", {}, viewer) == saved
    request = {"expectedRevision": saved["revision"], "routeId": route["id"], "waypointIndex": 2,
               "missingDimensions": ["xMm", "yMm"]}
    rpc("record_design_assistant_waypoint_input", request, viewer, 403)
    logged = rpc("record_design_assistant_waypoint_input", request, editor)
    assert logged["assistantInputRequests"][0]["actorId"] == editor_id
    assert logged["cadRevision"] == saved["cadRevision"] and logged["designRevision"] == saved["designRevision"]

    survey = {"expectedRevision": logged["revision"], "filename": "survey.csv", "sourceVersion": "A",
              "mapping": {k: k for k in ("equipmentId", "portId", "x", "y", "unit")},
              "csvText": "equipmentId,portId,x,y,unit\nEast,Socket-99,1.2,0,m"}
    preview = rpc("preview_design_survey", survey, viewer)
    assert preview["valid"] and preview["rows"][0]["xMm"] == 1200
    rpc("commit_design_survey", survey, viewer, 403)
    rpc("preview_design_survey", survey, outsider, 403)
    denied = tool(mcp_session(editor, second), "commit_design_survey", survey)["result"]
    assert denied["isError"] and denied["structuredContent"]["code"] == "forbidden"
    response = tool(editor_mcp, "commit_design_survey", survey)["result"]["structuredContent"]
    assert response["surveyImports"][0]["actorId"] == editor_id
    assert rpc("commit_design_survey", survey, editor) == response
    assert rpc("get_design_workspace", {}, admin_headers, project=second)["surveyImports"] == []

    base = survey | {"expectedRevision": response["revision"]}
    draft = base | {"expectedDraftVersion": 0}
    rpc("save_design_survey_draft", draft, viewer, 403)
    rpc("get_design_survey_draft", {}, outsider, 403)
    assert tool(editor_mcp, "save_design_survey_draft", draft)["result"]["structuredContent"]["draftVersion"] == 1
    assert rpc("get_design_survey_draft", {}, viewer)["draft"] is None
    assert rpc("get_design_survey_draft", {}, editor)["draft"]["csvText"] == base["csvText"]
    rpc("commit_design_survey", base | {"draftVersion": 1, "sourceVersion": "other"}, editor, 409)
    assert rpc("commit_design_survey", base | {"draftVersion": 1}, editor) == response
    assert tool(editor_mcp, "get_design_survey_draft", {})["result"]["structuredContent"]["draft"] is None
