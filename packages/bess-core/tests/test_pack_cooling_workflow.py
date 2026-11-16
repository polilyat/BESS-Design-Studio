import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import pytest


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
def test_simscape_job_routes_heat_to_same_reviewed_cad(monkeypatch):
    import math
    from fastapi.testclient import TestClient
    from bess_core.integrations import simscape_pack
    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    migrate()
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *", (uuid4(), str(uuid4()))).fetchone()
        headers = {"Authorization": "Bearer " + start_session(conn, user)["token"]}
    api = TestClient(app, headers=headers)

    def post(path, payload):
        response = api.post(path, json=payload)
        assert response.status_code == 200, response.text
        return response.json()

    project = post("/v1/projects", {})
    prefix = f"/v1/projects/{project['id']}"
    device = str(uuid4())
    run = post(prefix + "/runs", {"clientMessageId": str(uuid4()), "device": device, "text":
               "Dựng module Topwell 4S2P có khay, busbar và cách điện. "
               "Sau đó chạy Simscape ở SOC 70%, xả 4 A trong 120 s ở 25 °C, rồi chạy làm mát bằng gió ở 0,2 m/s, 25 °C."})
    task = claim("graph")
    assert str(task["run_id"]) == run["id"]
    process(task)
    job = post("/v1/module/claim", {"device": device})
    case = job["manifest"]
    assert case["caseId"] == simscape_pack.CASE_ID and len(case["cells"]) == 8
    workflow = api.get(prefix + "/module").json()["workflow"]
    assert workflow["draftHash"] == case["draftHash"]
    runtime = {"version": "fixture", "model": simscape_pack.MODEL, "models": 8, "physicalNets": 5}
    runtime.update((key, case[key]) for key in ("revisionId", "draftHash", "inputSha256", "netlistSha256"))
    conductance = case["ambientCoefficientWM2K"] * case["thermalGeometry"]["cell-1-1"]["sideAreaM2"]
    thermal_mass = case["cellMassKg"] * case["specificHeatJKgK"]
    traces = [[t, 12.6, 4.0, *([3.15, 2.0, 0.7 - t / 5400,
                               case["ambientK"] + 0.1 / conductance * -math.expm1(-conductance * t / thermal_mass)] * 8)]
              for t in range(121)]
    result = simscape_pack.verify(Path(__file__).resolve().parents[3] / "fixtures", case, traces, runtime)
    post(f"/v1/module/{job['id']}/update", {"lease": job["lease"], "status": "completed",
         "result": {"inputSha256": job["caseHash"], "result": result, "runtime": runtime, "traces": traces}})
    stored = api.get(prefix + "/module").json()["workflow"]
    assert stored["status"] == "completed" and stored["simulationSha256"] == job["caseHash"]
    with connect() as conn:
        payload = conn.execute("SELECT payload FROM jobs WHERE run_id=%s AND kind='openfoam'", (run["id"],)).fetchone()["payload"]
    assert payload["draftHash"] == workflow["draftHash"] and payload["coolingWorkflow"] == workflow["id"]
    assert len(payload["case"]["geometry"]["cadParts"]) == 24
    assert payload["case"]["heatW"] == pytest.approx(0.8)
    post(prefix + f"/runs/{run['id']}/stop", {})


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
def test_chat_pack_revision_netlist_bom_and_cooling(monkeypatch):
    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process
    from bess_core.server import cooling_jobs

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    migrate()
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *", (uuid4(), str(uuid4()))).fetchone()
        auth = {"Authorization": "Bearer " + start_session(conn, user)["token"]}
    api = TestClient(app, headers=auth)

    def post(path, payload):
        response = api.post(path, json=payload)
        assert response.status_code == 200, response.text
        return response.json()

    project = post("/v1/projects", {})
    prefix = f"/v1/projects/{project['id']}"

    def send(text):
        run = post(prefix + "/runs", {"text": text, "clientMessageId": str(uuid4())})
        process(claim("graph"))
        return run["id"]

    send("Thiết kế module LFP 4S2P")
    assert api.get(prefix + "/module").json()["workflow"] is None
    send("Cell 21 × 70 × 21 mm, khe 3 mm")
    state = api.get(prefix + "/module").json()
    draft = state["workflow"]
    assert draft["kind"] == "pack" and draft["isDraft"]
    assert len([p for p in draft["snapshot"]["parts"] if p["kind"] == "cell"]) == 8
    assert sum(row["quantity"] for row in draft["netlist"]["bom"] if len(row["partIds"]) == 8) == 8
    assert "LFP" in draft["bomCsv"]
    assert len(draft["netlist"]["nets"]) == 5
    assert not post(prefix + "/engineering/get_study", {})["parts"]

    # The unit test exercises the real compiler and queue. OpenFOAM itself is tested in its worker image.
    cases = {}

    def report(payload):
        case = payload["case"]
        cases[case["fluid"]] = case
        image = os.getenv("BESS_TEST_OPENFOAM_IMAGE")
        if not image:
            return {key: case[key] for key in ("fluid", "revisionId", "inputSha256", "thermalModel")} | {"checks": [{"status": "pass"}]}
        src = Path(__file__).resolve().parents[1] / "src"
        solver = ("import json,sys; from bess_core.integrations.openfoam_cooling import execute; "
                  "print(json.dumps(execute(json.load(sys.stdin))))")
        reply = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "-i", "--mount",
             f"type=bind,source={src},target=/src,readonly", "-e", "PYTHONPATH=/src",
             image, "python", "-c", solver], input=json.dumps(case), capture_output=True, text=True, timeout=130,
        )
        assert reply.returncode == 0, reply.stderr
        outcome = json.loads(reply.stdout)
        assert {check["status"] for check in outcome["checks"]} == {"pass", "insufficient"}, (
            outcome["fluid"], outcome["checks"], outcome["energyResidualFraction"], outcome["massResidualFraction"])
        assert outcome["peakFluidTemperatureC"] >= outcome["outletTemperatureC"] > 25
        assert outcome["pressureDropPa"] > 0
        assert outcome["fieldSamples"] and len(outcome["fieldSamples"]) <= 1601
        return outcome

    monkeypatch.setattr(cooling_jobs, "execute", report)
    for text in ("Chạy làm mát bằng gió ở 0,2 m/s, 25 °C, 0,32 W mỗi cell", "/lam-mat nuoc 0.04 25 0.32"):
        run_id = send(text)
        lease = claim("openfoam")
        assert lease is not None, api.get(prefix + "/chat").json()["messages"][-1]["text"]
        assert lease["payload"]["coolingWorkflow"] == draft["id"]
        process(lease)
        result = api.get(prefix + "/cooling/" + run_id)
        assert result.status_code == 200, result.text
        assert result.json()["result"]["revisionId"] == state["revisionId"]
    assert cases["air"]["inputSha256"] != cases["water"]["inputSha256"]
    summaries = api.get(prefix + "/module").json()["workflow"]["coolingRuns"]
    assert len(summaries) == 2 and all("fieldSamples" not in row["result"] for row in summaries)

    action = {"action": "approve", "expectedRevisionId": state["revisionId"], "workflowId": draft["id"]}
    denied = api.post(prefix + "/module", json={**action, "draftHash": "0" * 64})
    assert denied.status_code == 409
    released = post(prefix + "/module", {**action, "draftHash": draft["draftHash"]})
    assert released["revisionId"] != state["revisionId"]
    approved = api.get(prefix + "/module").json()["workflow"]
    assert not approved["isDraft"] and {n["id"] for n in approved["netlist"]["nets"]} == {n["id"] for n in draft["netlist"]["nets"]}
    assert all(r["result"]["revisionId"] == state["revisionId"] for r in approved["coolingRuns"])
    send("Đổi khe giữa cell thành 4 mm")
    current = api.get(prefix + "/module").json()["workflow"]
    assert current["id"] != draft["id"] and not current["coolingRuns"]
    assert api.get(prefix + "/cooling/" + run_id).json()["workflowId"] == draft["id"]

    other = post("/v1/projects", {})
    assert api.get(f"/v1/projects/{other['id']}/cooling/{run_id}").status_code == 404
