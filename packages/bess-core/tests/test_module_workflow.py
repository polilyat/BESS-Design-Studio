import os
from uuid import uuid4

import pytest


DSN = os.getenv("BESS_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="External PostgreSQL QA DSN required")


def test_approved_reference_module_and_worker_fencing(monkeypatch):
    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate

    monkeypatch.delenv("BESS_POSTGRES_DSN_FILE", raising=False)
    monkeypatch.setenv("BESS_POSTGRES_DSN", DSN)
    monkeypatch.setenv("BESS_ALLOW_REFERENCE_PROJECTS", "true")
    migrate()
    client = TestClient(app)

    def viewer_credentials(conn):
        viewer = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *",
                              (uuid4(), "module-" + uuid4().hex)).fetchone()
        return viewer["id"], {"Authorization": "Bearer " + start_session(conn, viewer)["token"]}

    with connect() as conn:
        owner, owner_auth = viewer_credentials(conn)
        viewer, viewer_auth = viewer_credentials(conn)
        _, outsider_auth = viewer_credentials(conn)

    def post(path, data, headers=owner_auth, status=200):
        reply = client.post(path, json=data, headers=headers)
        assert reply.status_code == status, reply.text
        return reply.json()

    project = post("/v1/projects", {"title": " QA module ", "kind": "module"})
    assert project == {"id": project["id"], "title": "QA module", "kind": "module", "role": "owner"}
    base = "/v1/projects/" + project["id"]
    endpoint = base + "/module"
    with connect() as conn:
        conn.execute("INSERT INTO members VALUES (%s,%s,'viewer')", (project["id"], viewer))
        assert conn.execute("SELECT role FROM members WHERE project_id=%s AND user_id=%s",
                            (project["id"], owner)).fetchone()["role"] == "owner"
    first = client.get(endpoint, headers=owner_auth).json()
    revision = first["revisionId"]
    assert first == {"revisionId": revision, "workflow": None, "history": []}
    assert client.get(endpoint, headers=outsider_auth).status_code == 403
    assert not post(base + "/engineering/get_study", {})["parts"]
    assert post(base + "/engineering/get_engineering", {"expectedRevisionId": revision, "expectedCadVersion": 0})["bom"] == []
    payload = {"action": "propose", "expectedRevisionId": revision, "requirements": {
        "initialSoc": 0.8, "dischargeCurrentA": 2.5, "ambientTemperatureC": 25, "durationS": 120}}
    post(endpoint, payload, viewer_auth, status=403)
    proposal = post(endpoint, payload)["workflow"]
    workflow_id = proposal["id"]
    assert proposal["status"] == "proposed"
    assert post(endpoint, payload)["workflow"]["id"] == workflow_id
    approval = {"action": "approve", "expectedRevisionId": revision, "workflowId": workflow_id}
    post(endpoint, approval, viewer_auth, status=403)
    accepted = post(endpoint, approval)
    approved_revision = accepted["revisionId"]
    assert approved_revision != revision
    assert accepted["workflow"]["revisionId"] == approved_revision
    post(endpoint, approval, status=409)
    snapshot = post(base + "/engineering/get_study", {})
    assert [part["id"] for part in snapshot["parts"]] == ["module-2s1p", "cell-1", "cell-2"]
    assert not snapshot["issues"]
    geometry = post(base + "/engineering/get_cad", {"expectedRevisionId": approved_revision})
    assert [row["partId"] for row in geometry["meshes"]] == ["cell-1", "cell-2"]
    device = str(uuid4())
    run = {"action": "run", "expectedRevisionId": approved_revision, "workflowId": workflow_id, "device": device}
    assert post(endpoint, run)["workflow"]["status"] == "queued"
    assert post(endpoint, run)["workflow"]["status"] == "queued"
    assert post("/v1/module/claim", {"device": device}, viewer_auth) is None
    assert post("/v1/module/claim", {"device": str(uuid4())}) is None
    claim = post("/v1/module/claim", {"device": device})
    assert claim["manifest"]["revisionId"] == approved_revision
    assert claim["caseHash"] == accepted["workflow"]["caseHash"]
    assert len(claim["caseHash"]) == 64
    update = f"/v1/module/{workflow_id}/update"
    post(update, {"lease": str(uuid4()), "status": "heartbeat"}, status=409)
    post(update, {"lease": claim["lease"], "status": "failed", "error": "QA interrupted"})
    assert client.get(endpoint, headers=viewer_auth).json()["workflow"]["status"] == "failed"
    assert post(endpoint, run)["workflow"]["status"] == "queued"
    second = post("/v1/module/claim", {"device": device})
    assert second["lease"] != claim["lease"]
    post(update, {"lease": claim["lease"], "status": "failed"}, status=409)
    from math import exp

    from bess_core.integrations.simscape_module import BREAKER_BLOCK, MODULE_BLOCK, _interpolate, verify
    from bess_core.server.engineering import fixtures

    case = second["manifest"]
    current = case["currentA"]
    thermal_capacity, resistance_to_air = case["thermalCapacityJK"], case["thermalResistanceKW"]
    temp = ambient = case["ambientK"]
    traces = []
    for seconds in range(case["durationS"] + 1):
        soc = case["initialSoc"] - current * seconds / (3600 * case["capacityAh"])
        resistance = _interpolate(soc, case["soc"], case["resistanceOhm"])
        voltage = _interpolate(soc, case["soc"], case["ocvV"]) - current * resistance
        heat = current * current * resistance
        traces.append([seconds, 2 * voltage, current, voltage, voltage, soc, soc, temp, temp, heat, heat])
        equilibrium = ambient + heat * resistance_to_air
        temp = equilibrium + (temp - equilibrium) * exp(-1 / (resistance_to_air * thermal_capacity))
    runtime = {"version": "API-test-only", "models": 2, "moduleBlock": MODULE_BLOCK,
               "breakerBlock": BREAKER_BLOCK, "inputSha256": second["caseHash"]}
    result = verify(fixtures(), case, traces, runtime)
    result["checks"][0]["detail"] = "client must not decide this check"
    output = {"inputSha256": second["caseHash"], "result": result, "traces": traces, "runtime": runtime}
    completion = {"lease": second["lease"], "status": "completed", "result": output}
    post(update, {**completion, "result": {**output, "inputSha256": "a" * 64}}, status=400)
    post(update, {**completion, "result": {**output, "traces": [row[:4] for row in traces]}}, status=422)
    post(update, completion)
    stored = client.get(endpoint, headers=viewer_auth).json()["workflow"]
    assert stored["status"] == "completed"
    assert stored["result"]["checks"][0]["detail"] != result["checks"][0]["detail"]
    next_proposal = post(endpoint, {**payload, "expectedRevisionId": approved_revision})["workflow"]
    assert next_proposal["id"] != workflow_id
    current = client.get(endpoint, headers=viewer_auth).json()
    assert current["history"][0]["id"] == workflow_id
    next_approval = post(endpoint, {"action": "approve", "expectedRevisionId": approved_revision,
                                    "workflowId": next_proposal["id"]})
    assert next_approval["revisionId"] != approved_revision
    previous = client.get(endpoint + "/" + workflow_id, headers=viewer_auth).json()
    assert previous["workflow"]["stale"]
    assert previous["workflow"]["revisionId"] == approved_revision
    assert previous["workflow"]["status"] == "completed"
    assert previous["workflow"]["result"] == stored["result"]
