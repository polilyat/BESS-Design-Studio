from base64 import b64encode
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest

from openfoam_test_runtime import native_openfoam, openfoam_enabled

from bess_core.concept_design import ConceptBrief, compile_reference_concept
from bess_core.integrations import concept_system
from bess_core.models import DesignError, Part


ROOT = Path(__file__).resolve().parents[3]
SOURCE = "attachment:" + "a" * 64
REVISION = "r0"
DRAFT = "b" * 64
INPUTS = {"partId": "rack-01-pack-01-bank-1", "seriesCells": 3, "parallelCells": 2,
          "cellSizeM": [.035, .06, .035], "cellGapM": .01,
          "electrical": {"capacityAh": 3.4, "openCircuitV": 3.5, "resistanceOhm": .03, "cellMassKg": .07,
                         "specificHeatJKgK": 1000, "ambientCoefficientWM2K": 7.5, "currentA": 4,
                         "durationS": 10, "initialSoc": .7, "ambientK": 298.15},
          "cooling": {"fluid": "air", "inletVelocityMS": .06, "inletTemperatureC": 25}}


def select(request=INPUTS):
    design, *_ = compile_reference_concept("study", "Design", ConceptBrief(architecture="cabinet"))
    return concept_system.select_cases(ROOT / "fixtures", design, REVISION, DRAFT, request, source_id=SOURCE)


def analytical_runtime(manifest):
    cells = manifest["cells"]
    traces = []
    current = manifest["currentA"] / 2
    resistance = manifest["resistanceOhm"]
    voltage = manifest["openCircuitV"] - current * resistance
    ambient = manifest["ambientK"]
    convection = manifest["ambientCoefficientWM2K"] * manifest["thermalGeometry"][cells[0]["id"]]["sideAreaM2"]
    thermal_mass = manifest["cellMassKg"] * manifest["specificHeatJKgK"]
    for sec in range(manifest["durationS"] + 1):
        soc = manifest["initialSoc"] - current * sec / (manifest["capacityAh"] * 3600)
        temp = ambient + current**2 * resistance * -math.expm1(-convection * sec / thermal_mass) / convection
        traces.append([sec, voltage * 3, manifest["currentA"], *([voltage, current, soc, temp] * len(cells))])
    return {"engine": {**{key: manifest[key] for key in ("revisionId", "draftHash", "inputSha256", "netlistSha256")},
                       "models": len(cells), "physicalNets": 4, "model": "bess_topwell_4s2p", "version": "Test"},
            "traces": traces}


def test_build_novel_bank_and_couple_verified_heat():
    jobs, gaps = select()
    assert not gaps
    [job] = jobs
    case = job["manifest"]
    assert job["kind"] == "simscape" and len(case["cells"]) == 6 and len(case["nets"]) == 4
    assert case["sourceId"] == SOURCE and case["draftHash"] == DRAFT
    runtime = analytical_runtime(case)
    result = concept_system.verify_simscape(case, runtime)
    assert [item["status"] for item in result["checks"]] == ["pass", "pass", "pass", "insufficient"]
    cooling = concept_system.cooling_after_simscape(case, result)["manifest"]
    assert cooling["draftHash"] == case["draftHash"] and cooling["simscapeSha256"] == case["inputSha256"]
    assert cooling["openfoam"]["heatW"] == pytest.approx(.72)
    runtime["traces"][-1][5] = .3
    assert not concept_system.cooling_after_simscape(case, concept_system.verify_simscape(case, runtime))
    runtime["engine"]["draftHash"] = "c" * 64
    with pytest.raises(DesignError):
        concept_system.verify_simscape(case, runtime)


def test_select_cooling_without_electrical_and_reject_unfit_cells():
    direct = INPUTS | {"electrical": None, "cooling": INPUTS["cooling"] | {"heatWPerCell": .1}}
    jobs, gaps = select(direct)
    assert not gaps and [job["kind"] for job in jobs] == ["openfoam"]
    assert select(direct | {"cooling": INPUTS["cooling"]})[1]
    with pytest.raises(DesignError, match="không vừa"):
        select(direct | {"cellSizeM": [.2, .06, .2]})


def reference_design():
    design, *_ = compile_reference_concept("study", "Design", ConceptBrief(architecture="cabinet"))
    tray = next(part for part in design.parts if part.kind == "tray")

    def cad_box(id_, kind, position, size):
        return Part(id=id_, label=id_, kind=kind, position=position, size=size, parentId=tray.parent_id,
                    cad=tray.cad.model_copy(update={"base": tray.cad.base.model_copy(update={"size": size})}))

    x, y, z = tray.position
    design.parts.extend([cad_box("cold-plate", "cold-plate", [x, y + .02, z], [.45, .02, .3]),
                         *[cad_box(f"cell-{label}", "cell", [x + offset, y + .14, z], [.0717, .2072, .1739])
                           for label, offset in (("03", .1494), ("02", .0747), ("01", 0))]])
    return design, tray


def test_reference_cooling_keeps_cad_cells_and_rejects_changed_boundary(monkeypatch):
    design, tray = reference_design()
    job = concept_system.reference_cooling(design, REVISION, DRAFT)
    assert job["partId"] == tray.id
    manifest = job["manifest"]
    assert manifest["revisionId"] == REVISION and manifest["draftHash"] == DRAFT
    assert manifest["componentVersion"] == tray.component_version
    source = {part.id: part for part in design.parts}
    assert [cell["id"] for cell in manifest["cells"]] == ["cell-01", "cell-02"]
    assert all(cell["size"] == source[cell["id"]].size and cell["position"] == source[cell["id"]].position
               for cell in manifest["cells"])
    assert manifest["openfoam"]["thermalModel"] == "ideal-heated-wall"
    assert manifest["openfoam"]["heatW"] == 6
    monkeypatch.setattr(concept_system.openfoam_cooling, "execute", lambda case: {
        **case, "outletTemperatureC": 25.02, "pressureDropPa": 3.1,
        "checks": [{"id": "validation", "status": "insufficient", "detail": "Independent data required"}]})
    report = concept_system.execute_openfoam(manifest)
    assert {check["id"] for check in report["checks"] if check["status"] == "insufficient"} == {"validation", "cad-domain"}
    with pytest.raises(DesignError, match="dấu vân tay"):
        concept_system.execute_openfoam({**manifest, "openfoam": {**manifest["openfoam"], "inletVelocityMS": .05}})
    design.parts.remove(source["cold-plate"])
    assert concept_system.reference_cooling(design, REVISION, DRAFT) is None


@pytest.mark.skipif(not os.getenv("BESS_RUN_MATLAB"), reason="requires licensed MATLAB Simscape")
def test_real_simscape_novel_bank(tmp_path):
    case = select()[0][0]["manifest"]
    runtime = concept_system.execute_simscape(ROOT / "fixtures", case, tmp_path)["runtime"]
    checks = concept_system.verify_simscape(case, runtime)["checks"]
    assert [item["status"] for item in checks] == ["pass", "pass", "pass", "insufficient"]


@pytest.mark.skipif(not openfoam_enabled("BESS_RUN_CONCEPT_FOAM"), reason="requires a configured OpenFOAM runtime")
def test_real_openfoam_novel_bank():
    manifest = select(INPUTS | {"electrical": None, "cooling": INPUTS["cooling"] | {"heatWPerCell": .1}})[0][0]["manifest"]
    command = "from bess_core.integrations.concept_system import execute_openfoam; import json,sys; print(json.dumps(execute_openfoam(json.load(sys.stdin))))"
    if native_openfoam():
        args = [sys.executable, "-c", command]
    else:
        args = ["docker", "run", "--rm", "--network", "none", "-i", os.environ["BESS_RUN_CONCEPT_FOAM"],
                "python", "-c", command]
    proc = subprocess.run(args, input=json.dumps(manifest), text=True, capture_output=True, timeout=130)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["metrics"]["Công suất nhiệt (W)"] == pytest.approx(.6)
    assert report["checks"][0]["status"] == "pass"


@pytest.mark.skipif(not (os.getenv("BESS_TEST_POSTGRES_DSN") and os.getenv("BESS_RUN_MATLAB")
                         and openfoam_enabled("BESS_RUN_CONCEPT_FOAM")),
                    reason="requires isolated PostgreSQL, licensed MATLAB and a configured OpenFOAM runtime")
def test_real_system_queue_from_prompt(monkeypatch):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    dsn = os.environ["BESS_TEST_POSTGRES_DSN"]
    monkeypatch.setenv("BESS_POSTGRES_DSN", dsn)
    monkeypatch.setenv("BESS_BOOTSTRAP", "concept-system-integration-secret-isolated")
    monkeypatch.setattr("bess_core.server.concept_workflow.run_sources", lambda *args: {"sources": [], "warnings": []})
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        headers = {"Authorization": "Bearer " + start_session(conn, admin)["token"]}
    client = TestClient(app, headers=headers, raise_server_exceptions=False)

    def post(path, body):
        response = client.post(path, json=body)
        assert response.is_success, response.text
        return response.json()

    device = str(uuid4())
    project = post("/v1/projects", {})["id"]
    root = "/v1/projects/" + project
    data = b64encode(json.dumps({"systemSimulation": INPUTS}).encode()).decode()
    run = post(root + "/runs", {"clientMessageId": str(uuid4()), "device": device,
                              "text": "Thiết kế container BESS 80 kW, 120 kWh và chạy mô phỏng cụm pin",
                              "attachments": [{"name": "engineering-inputs.json", "dataBase64": data}]})["id"]
    while job := claim("graph"):
        process(job)

    while job := post("/v1/concept-analysis/claim", {"device": device}):
        url = f"/v1/concept-analysis/{run}/{job['jobId']}/update"
        if job["manifest"]["type"] == "simscape":
            # Simulate desktop heartbeat while MATLAB holds the sender-affine lease.
            from threading import Event, Thread

            stop = Event()

            def keep_lease():
                while not stop.wait(5):
                    post(url, {"lease": job["lease"], "status": "heartbeat"})

            thread = Thread(target=keep_lease)
            thread.start()
            try:
                runtime = concept_system.execute_simscape(ROOT / "fixtures", job["manifest"]["case"])["runtime"]
                post(url, {"lease": job["lease"], "status": "completed",
                           "result": {"inputSha256": job["caseHash"], "runtime": runtime}})
            finally:
                stop.set()
                thread.join()
        else:
            post(url, {"lease": job["lease"], "status": "failed", "error": "Render outside this system-solver test"})

    code = ("from bess_core.server.jobs import claim,process; j=claim('openfoam'); "
            "assert j and 'conceptAnalysisId' in j['payload']; process(j)")
    worker_env = os.environ.copy()
    if native_openfoam():
        args = [sys.executable, "-c", code]
    else:
        worker_env["BESS_POSTGRES_DSN"] = os.getenv("BESS_TEST_FOAM_DSN", dsn.replace("127.0.0.1", "host.docker.internal"))
        network = ["--network", value] if (value := os.getenv("BESS_TEST_FOAM_NETWORK")) else []
        args = ["docker", "run", "--rm", *network, "-e", "BESS_POSTGRES_DSN", "-e", "BESS_FIXTURES=/opt/bess/fixtures",
                os.environ["BESS_RUN_CONCEPT_FOAM"], "python", "-c", code]
    proc = subprocess.run(args, env=worker_env, capture_output=True, text=True, timeout=130)
    assert proc.returncode == 0, proc.stderr
    workflow = client.get(root + "/module").json()["workflow"]
    reports = {item["type"]: item for item in workflow["conceptAnalysis"]}
    assert client.get(root + "/chat").json()["activeRun"] is None
    assert reports["simscape"]["status"] == reports["openfoam"]["status"] == "completed", reports
    assert reports["openfoam"]["metrics"]["Công suất nhiệt (W)"] == pytest.approx(.72, abs=.001)
    with connect() as conn:
        saved = conn.execute("SELECT manifest FROM concept_analysis WHERE workflow_id=%s AND kind='openfoam'", (workflow["id"],)).fetchone()
    assert saved["manifest"]["case"]["draftHash"] == workflow["draftHash"]
    assert saved["manifest"]["case"]["simscapeSha256"]
