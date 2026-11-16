import os
from uuid import uuid4

import pytest

from bess_core.server.chat import Send
from bess_core.server.graph import route
from bess_core.server.powerstack_workflow import decision


def test_powerstack_prompt_scope_and_model_default():
    params = dict(clientMessageId=uuid4(), text="Dựng PowerStack", model="gpt-6.1-sol",
                  device=uuid4(), profile=uuid4())
    assert Send(**params).effort == "xhigh"
    assert Send(**params, effort="high").effort == "high"
    assert decision("Dựng ST255, chạy Simscape") == "clarify"
    assert decision("Dùng dữ liệu Bath 280 Ah") == "research"
    assert decision("Chỉ dựng CAD và chờ dữ liệu OEM") == "design"
    assert route({"project_kind": "design", "question": "Dùng ca nghiên cứu Bath",
                  "powerstack_pending": True})["powerstack_request"]
    assert route({"project_kind": "design", "question": "Chạy Bath cho từng pack",
                  "powerstack_draft": True})["powerstack_request"]
    assert not route({"project_kind": "design", "question": "Cho xem kết quả ca Bath",
                      "powerstack_draft": True}).get("powerstack_request")


def test_cht_maps_each_cell_to_a_real_channel_with_the_same_draft():
    from bess_core.integrations.powerstack_cht import compile_case
    from bess_core.models import DesignError
    from bess_core.powerstack_pack import build

    design, _ = build("test-case", "PowerStack")
    pack = "pack-1"
    manifest = {"packId": pack, "revisionId": "r0", "draftHash": "9" * 64, "inputSha256": "1" * 64}
    heat = {"draftHash": manifest["draftHash"], "timeS": [0, 45, 55, 65, 90], "parts": [
        {"partId": part.id, "powerW": [-1., 2., 3., 4., 0.]}
        for part in design.parts if part.parent_id == pack and part.kind == "cell"
    ]}
    case = compile_case(design, manifest, heat)
    assert case["heatWindowS"] == [45, 65]
    assert case["heatW"] == 192
    assert [sum(source["channel"] == i for source in case["sources"]) for i in range(4)] == [16] * 4
    assert len(case["channels"]) == 4 and case["plate"]["id"] == "pack-1-cold-plate"
    with pytest.raises(DesignError):
        compile_case(design, manifest, {**heat, "parts": heat["parts"][:-1]})


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_powerstack_resume_and_reject_wrong_pack_hash(monkeypatch):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", "test-bootstrap-unused-if-admin-already-exists")
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        headers = {"Authorization": "Bearer " + start_session(conn, admin)["token"]}
    api = TestClient(app, raise_server_exceptions=False)
    project = api.post("/v1/projects", headers=headers, json={}).json()
    base = "/v1/projects/" + project["id"]
    device = str(uuid4())

    def send(prompt):
        response = api.post(base + "/runs", headers=headers,
                            json={"text": prompt, "clientMessageId": str(uuid4()), "device": device})
        assert response.status_code == 200, response.text
        while job := claim("graph"):
            process(job)
        return response.json()["id"]

    send("Dựng hệ BESS ST255CS-2H và chạy Simscape")
    history = api.get(base + "/chat", headers=headers).json()
    assert "Bath" in history["messages"][-1]["text"]
    active = send("Dùng ca nghiên cứu Bath 280 Ah")
    workflow = api.get(base + "/module", headers=headers).json()["workflow"]
    assert len(workflow["packRuns"]) == 4
    assert len({part["id"] for part in workflow["snapshot"]["parts"] if part["kind"] == "cell"}) == 256
    assert api.post("/v1/pack-runs/claim", headers=headers, json={"device": str(uuid4())}).json() is None
    job = api.post("/v1/pack-runs/claim", headers=headers, json={"device": device}).json()
    assert job["manifest"]["packId"] == "pack-1"
    stale = {"lease": job["lease"], "status": "completed",
             "result": {"inputSha256": "0" * 64, "traces": [[0.] * 323] * 2, "runtime": {}}}
    result = api.post(f"/v1/pack-runs/{job['id']}/update", headers=headers, json=stale)
    assert result.status_code == 400, result.text
    assert api.post(base + f"/runs/{active}/stop", headers=headers, json={}).status_code == 200
    assert api.post("/v1/pack-runs/claim", headers=headers, json={"device": device}).json() is None
