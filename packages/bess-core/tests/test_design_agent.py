import json
import os
import sys
from uuid import uuid4

import pytest

from openfoam_test_runtime import native_openfoam, openfoam_enabled

from bess_core.control_design import control_artifacts


def test_vietnamese_reference_brief_requires_missing_input():
    pytest.importorskip("psycopg")
    from bess_core.server.design_agent import extract_reference
    from bess_core.server.graph import route

    prior = extract_reference("Thiết kế mẫu 2S1P LG M50, xả 2,5 A trong 2 phút ở 25 °C", {})
    assert prior.initial_soc is None
    assert prior.duration_s == 120 and prior.discharge_current_a == 2.5
    continued = extract_reference("SOC ban đầu 80%", prior.model_dump(by_alias=True))
    assert continued.initial_soc == 0.8 and continued.ambient_temperature_c == 25
    assert continued.action == "simulate"
    assert extract_reference("Kết quả nhiệt thế nào?", continued.model_dump(by_alias=True)).action == "inspect"
    assert extract_reference("Chuyển sang thiết kế LFP 16S1P", continued.model_dump(by_alias=True)).case == "other"
    assert route({"question": "Thiết kế module", "project_kind": "design"}) == {"design_request": True}
    assert route({"question": "Thiết kế mẫu 2S1P LG M50", "project_kind": "design"}) == {"design_request": True}
    assert route({"question": "2S1P là gì?", "project_kind": "design"}) == {}
    assert route({"question": "/kiem-nhiet", "project_kind": "design"})["tool"]["name"] == "module_heat"


def test_model_plan_contract_rejects_claims_as_evidence():
    pytest.importorskip("psycopg")
    from pydantic import ValidationError
    from bess_core.server.design_agent import Brief

    fields = {"title": "BESS công nghiệp", "goal": "Thiết kế 100 kWh", "case": "other",
              "steps": [{"discipline": "requirements", "task": "Chốt dải điện áp DC"}]}
    assert Brief.model_validate(fields).steps[0].discipline == "requirements"
    with pytest.raises(ValidationError):
        Brief.model_validate(fields | {"solverStatus": "completed", "revisionId": "other", "sourceUrl": "https://invalid.test"})
    with pytest.raises(ValidationError):
        Brief.model_validate(fields | {"case": "unregistered_case", "action": "approve"})


def test_control_test_vectors_cover_stop_and_fault_priority():
    results = {row["label"]: row["expected"] for row in control_artifacts()["scenarios"]}
    assert results["Khởi động và giới hạn công suất"]["PowerCommand"] == 5
    assert results["Mất liên lạc"]["Alarm"] and not results["Giữ lỗi"]["Contactor"]
    assert results["Cảm biến lỗi"]["Cooling"]
    assert results["Dừng"]["PowerCommand"] == 0


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
@pytest.mark.parametrize("solve", [False, pytest.param(True, marks=pytest.mark.skipif(
    not os.getenv("BESS_TEST_MATLAB"), reason="Real MATLAB/Simscape integration is opt-in"))])
def test_design_project_chat_queues_draft_without_publishing(monkeypatch, tmp_path, solve):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    migrate()
    client = TestClient(app)
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *",
                            (uuid4(), str(uuid4()))).fetchone()
        client.headers['Authorization'] = 'Bearer ' + start_session(conn, user)["token"]

    def post(path, payload):
        response = client.post(path, json=payload)
        assert response.status_code == 200, response.text
        return response.json()

    project = post("/v1/projects", {})
    assert project["kind"] == "design"
    prefix = f"/v1/projects/{project['id']}"
    revision = client.get(prefix + "/module").json()["revisionId"]
    device = str(uuid4())

    def message(text):
        payload = {"text": text, "clientMessageId": str(uuid4()), "device": device}
        sent = post(prefix + "/runs", payload)
        assert post(prefix + "/runs", payload)["id"] == sent["id"]
        process(claim("graph"))
        return sent

    message("Thiết kế mẫu 2S1P LG M50, xả 2,5 A trong 120 s ở 25 °C")
    history = client.get(prefix + "/chat").json()
    assert "SOC ban đầu" in history["messages"][-1]["text"]
    assert client.get("/v1/projects").json()[0]["title"] == "Module 2S1P LG M50"
    post(prefix + "/title", {"title": "Bản thử của kỹ sư"})
    run = message("SOC ban đầu 80%")
    draft = client.get(prefix + "/module").json()["workflow"]
    assert draft["isDraft"] and draft["status"] == "queued" and draft["snapshot"]["parts"]
    assert client.get("/v1/projects").json()[0]["title"] == "Bản thử của kỹ sư"
    claim_path = "/v1/module/claim"
    leased = post(claim_path, {"device": device})
    assert leased["caseHash"] == draft["draftHash"]
    assert not post(prefix + "/engineering/get_study", {})["parts"]
    assert client.post(prefix + "/module", json={"action": "approve", "workflowId": draft["id"],
        "expectedRevisionId": revision, "draftHash": draft["draftHash"]}).status_code == 409
    if solve:
        from threading import Event, Thread
        from bess_core.integrations.simscape_module import execute
        from bess_core.server.engineering import fixtures

        update = "/v1/module/" + leased["id"] + "/update"
        done = Event()

        def heartbeat():
            while not done.wait(5):
                post(update, {"lease": leased["lease"], "status": "heartbeat"})

        keeper = Thread(target=heartbeat, daemon=True)
        keeper.start()
        try:
            result = execute(fixtures(), leased["manifest"])
        finally:
            done.set()
            keeper.join()
        post(update, {"lease": leased["lease"], "status": "completed", "result": result})
        completed = client.get(prefix + "/module").json()["workflow"]
        assert completed["status"] == "completed" and completed["isDraft"]
        assert completed["result"]["runtime"]["controlScansChecked"] == 9
        assert "Simscape đã chạy" in client.get(prefix + "/chat").json()["messages"][-1]["text"]
        heat = client.get(prefix + "/module/" + draft["id"] + "/heat").json()
        assert heat["inputSha256"] == leased["caseHash"] and len(heat["parts"]) == 2
        assert all(part["energyJ"] > 0 for part in heat["parts"])
        assert heat["totalEnergyJ"] == pytest.approx(sum(part["energyJ"] for part in heat["parts"]))
        assert all(part["powerW"][0] == pytest.approx(part["powerDensityWM3"][0] * part["volumeM3"])
                   for part in heat["parts"])
        approval = {"action": "approve", "workflowId": draft["id"], "expectedRevisionId": revision}
        assert client.post(prefix + "/module", json={**approval, "draftHash": "0" * 64}).status_code == 409
        approved = post(prefix + "/module", {**approval, "draftHash": draft["draftHash"]})
        assert approved["revisionId"] != revision and not approved["workflow"]["isDraft"]
        assert {p["id"] for p in post(prefix + "/engineering/get_study", {})["parts"]} == {"module-2s1p", "cell-1", "cell-2"}
        if openfoam_enabled("BESS_TEST_OPENFOAM_IMAGE"):
            import subprocess
            from bess_core.server import jobs

            message("/kiem-nhiet")
            lease = claim("openfoam")
            original = jobs.long_task

            def openfoam(row):
                data = row["payload"]
                (tmp_path / "heat.json").write_text(json.dumps(data["heat"]), encoding="utf-8")
                script = fixtures().parent / "simulation" / "openfoam" / "verify_module_heat.py"
                if native_openfoam():
                    command = [sys.executable, str(script), str(tmp_path / "heat.json")]
                else:
                    command = ["docker", "run", "--rm", "--network", "none",
                               "--mount", f"type=bind,source={tmp_path},target=/case,readonly",
                               "--mount", f"type=bind,source={script},target=/verify.py,readonly",
                               os.environ["BESS_TEST_OPENFOAM_IMAGE"], "bash", "-lc", "python /verify.py /case/heat.json"]
                result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=True)
                report = json.loads(result.stdout)
                return {"type": "simulation", "id": data["heatWorkflow"], "label": "Kiểm nguồn nhiệt"}, report, None

            monkeypatch.setattr(jobs, "long_task", openfoam)
            process(lease)
            monkeypatch.setattr(jobs, "long_task", original)
            audit = client.get(prefix + "/module").json()["workflow"]["heatAudit"]
            assert len(audit["checks"]) == 4 and audit["heatSha256"] == heat["sha256"]
        return
    post(prefix + "/runs/" + run["id"] + "/stop", {})
    assert client.get(prefix + "/module").json()["workflow"]["status"] == "failed"

    profile = str(uuid4())
    other = post(prefix + "/runs", {"text": "Thiết kế LFP 16S1P", "clientMessageId": str(uuid4()),
                                     "device": device, "profile": profile, "model": "gpt-6.1-sol"})
    process(claim("graph"))
    planner = post("/v1/model/claim", {"device": device, "profile": profile})
    path = f"/v1/model/{other['id']}/{planner['id']}"
    post(path, {"lease": planner["lease"], "action": "delta", "text": '{"internal": true}'})
    assert not any(event["kind"] == "delta" for event in client.get(prefix + "/events?afterSeq=0").json())
    post(path, {"lease": planner["lease"], "action": "completed", "text": json.dumps(
        {"title": "Thiết kế LFP", "goal": "Module LFP 16S1P", "case": "other", "action": "plan",
         "questions": ["Cần dung lượng bao nhiêu Ah?"], "steps": [{"discipline": "requirements", "task": "Chốt dung lượng"}]})})
    process(claim("graph"))
    final_text = client.get(prefix + "/chat").json()["messages"][-1]["text"]
    assert "Chốt dung lượng" in final_text and "bao nhiêu Ah" in final_text
    assert post("/v1/module/claim", {"device": device}) is None
