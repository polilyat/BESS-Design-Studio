from base64 import b64encode
import json
import os
from uuid import uuid4

import pytest

from bess_core.concept_design import ConceptBrief, compile_concept


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
@pytest.mark.parametrize("change,accept", [(0.004, True), (0.025, False)])
def test_photo_correction_checks_new_draft_and_rejects_clash(monkeypatch, change, accept):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", "refinement-isolated-test-bootstrap-secret")
    monkeypatch.setattr("bess_core.server.concept_workflow.run_sources", lambda *args: {"sources": [], "warnings": []})
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        client = TestClient(app, headers={"Authorization": "Bearer " + start_session(conn, admin)["token"]})

    def post(path, body):
        response = client.post(path, json=body)
        assert response.is_success, response.text
        return response.json()

    def work():
        while job := claim("graph"):
            process(job)

    def read(path):
        response = client.get(path)
        assert response.is_success, response.text
        return response.json()

    project = "/v1/projects/" + post("/v1/projects", {})["id"]
    device, profile = str(uuid4()), str(uuid4())
    image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jV2QAAAAASUVORK5CYII="
    baseline, _, _, _ = compile_concept("test", "Container", ConceptBrief(architecture="container"))
    part = next(part for part in baseline.parts if part.id == "rack-01-pack-01-bank-1")
    target = [part.position[0], part.position[1], part.position[2] + change]
    measurements = {"cadCorrections": [{"id": "measurement-1", "partId": part.id, "positionM": target}]}
    run = post(project + "/runs", {"clientMessageId": str(uuid4()), "text": "Thiết kế container BESS, đối chiếu ảnh",
               "device": device, "profile": profile, "model": "gpt-6.1-sol", "attachments": [
                   {"name": "reference.png", "dataBase64": image},
                   {"name": "measure.json", "dataBase64": b64encode(json.dumps(measurements).encode()).decode()},
               ]})["id"]

    def model(purpose, message):
        job = post("/v1/model/claim", {"profile": profile, "device": device})
        assert job["run_id"] == run and job["payload"]["purpose"] == purpose
        post(f"/v1/model/{run}/{job['id']}", {"lease": job["lease"], "action": "completed", "text": json.dumps(message)})
        work()
        return job["payload"]

    def render(draft_hash):
        rendered = set()
        while job := post("/v1/concept-analysis/claim", {"device": device}):
            visual = job["manifest"]["case"]["visual"]
            assert visual["draftHash"] == draft_hash
            rendered.add(visual.get("reviewFocus", "assembly"))
            result = {"inputSha256": job["caseHash"], "artifactSha256": "a" * 64, "preview": image,
                      "checks": [{"id": "visual.reference", "label": "Ảnh", "status": "insufficient", "detail": "Chờ đối chiếu"}]}
            post(f"/v1/concept-analysis/{run}/{job['jobId']}/update",
                 {"lease": job["lease"], "status": "completed", "result": result})
        assert rendered == {"assembly", part.id}

    work()
    model("concept_brief", {"architecture": "container"})
    model("concept_layout", {"relevantSources": []})
    original = read(project + "/module")["workflow"]
    render(original["draftHash"])
    reply = {"observations": [{"referenceName": "reference.png", "status": "difference", "partId": part.id,
                              "detail": "Đối chiếu thấy lệch vị trí cụm pin."}],
             "corrections": [{"referenceName": "reference.png", "partId": part.id, "evidenceId": "measurement-1"}]}
    context = model("concept_visual_review", reply)
    assert json.loads(context["messages"][-1]["content"])["measuredPositions"][0]["sourceName"] == "measure.json"
    latest = read(project + "/module")["workflow"]
    if accept:
        assert latest["draftHash"] != original["draftHash"]
        assert latest["concept"]["refinement"]["previousDraftHash"] == original["draftHash"]
        checked_part = next(item for item in latest["snapshot"]["parts"] if item["id"] == part.id)
        assert checked_part["position"] == target
        assert checked_part["componentVersion"] == part.component_version
        render(latest["draftHash"])
        # A second mismatch must be reported without creating a third draft in the same run.
        second = model("concept_visual_review", reply)
        assert not json.loads(second["messages"][-1]["content"])["candidateParts"]
        assert read(project + "/module")["workflow"]["draftHash"] == latest["draftHash"]
        assert read(project + "/module/" + original["id"])["workflow"]["draftHash"] == original["draftHash"]
    else:
        assert latest["draftHash"] == original["draftHash"]
        assert "refinement" not in latest["concept"]
    assert read(project + "/chat")["activeRun"] is None
