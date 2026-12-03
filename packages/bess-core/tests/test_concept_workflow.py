from base64 import b64encode
import json
import os
from uuid import uuid4

import pytest


def test_concept_intent_without_commands():
    pytest.importorskip("psycopg")
    from bess_core.server.concept_workflow import extract
    from bess_core.server.graph import route

    text = "Thiết kế BESS nhà trạm LFP 0,5 MW và 1,2 MWh trong phòng 18 × 4 × 9 m, Hà Nội"
    assert route({"project_kind": "design", "question": text}) == {"concept_request": True}
    fields = extract(text)
    assert fields == {"architecture": "station", "powerKw": 500, "capacityKwh": 1200, "chemistry": "LFP",
                      "availableSizeM": [18, 4, 9], "site": "Hà Nội", "administrativeArea": "Hà Nội"}
    assert route({"project_kind": "design", "has_concept": True,
                  "question": "Cập nhật tủ theo ảnh của pack, chỉnh rack-01-pack-01-bank-1"}) == {"concept_request": True}
    assert route({"project_kind": "design", "question": "Dựng pack rack từ ảnh"}) == {"rack_request": True}
    assert extract("Thiết kế tủ BESS model: T231H201.")["oem"] == "T231H201"


def test_cabinet_schema_repair_reports_multiple_invalid_fields(monkeypatch):
    pytest.importorskip("psycopg")
    from bess_core.server import concept_workflow

    queued = []
    monkeypatch.setattr(concept_workflow, "_ensure_pin", lambda *args: None)
    monkeypatch.setattr(concept_workflow, "_stage", lambda *args, **kwargs: None)
    monkeypatch.setattr(concept_workflow, "wants_cabinet_exterior", lambda text: True)
    monkeypatch.setattr(concept_workflow, "queue_layout", lambda conn, run, context: queued.append(context))
    context = {"scope": {}, "brief": {"architecture": "cabinet"}}
    concept_workflow.accept_layout(None, {"text": "Tinh chỉnh vỏ"}, {
        "context": context, "text": '{"layout":"invalid","exterior":"invalid"}',
    })
    reason = queued[0]["cabinetRepair"]["error"]
    assert "layout ·" in reason and "exterior ·" in reason


def test_short_industrial_brief_keeps_battery_and_controls_cooling_distinct():
    pytest.importorskip("psycopg")
    from bess_core.concept_design import ConceptBrief
    from bess_core.server.concept_workflow import _merge_brief, extract, public_research
    from bess_core.server.graph import route

    text = "Thiết kế tủ BESS LFP, làm mát nước cho rack và cell, làm mát gió cho PCS, có BMS và EMS."
    assert route({"project_kind": "design", "question": text}) == {"concept_request": True}
    assert route({"project_kind": "design", "question": "Tủ BESS LiFePO4 là gì?"}) != {"concept_request": True}
    assert "batteryFormat" not in extract(text)
    assert "batteryFormat" not in _merge_brief({}, {"batteryFormat": "prismatic-cells"}, extract(text), text)
    text += " Dùng cell lăng trụ."
    brief = _merge_brief(
        {"architecture": "cabinet", "batteryFormat": "oem-pack", "oem": "RETAIL-100", "rackEnergyKwh": 1.28},
        {"oem": "HALLUCINATED-10"}, extract(text), text,
    )
    assert brief == {"architecture": "cabinet", "chemistry": "LFP", "batteryFormat": "prismatic-cells",
                     "batteryCooling": "liquid", "controlsCooling": "air", "controls": ["bms", "ems"]}
    follow_up = "Cập nhật tủ thêm sơ đồ mạch điện, chạy OpenFOAM và MuJoCo."
    revised = _merge_brief(brief, {}, extract(follow_up), follow_up)
    assert revised == {**brief, "requestedChecks": ["electrical", "fluid", "motion"]}
    change = "Đổi sang cell hình trụ."
    assert "batteryFormat" not in _merge_brief(brief, {"batteryFormat": "prismatic-cells"}, extract(change), change)
    assert "batteryCooling" not in extract("Tủ BESS lắp gần nguồn nước.")
    queries = public_research(ConceptBrief.model_validate(brief), None)
    assert set(queries) == {"system", "cells", "coolant", "enclosure", "controls"}
    assert all(len(terms) <= 4 for terms in queries.values())
    assert all("RETAIL" not in term for terms in queries.values() for term in terms)
    for chemistry in (None, "NMC"):
        assert set(public_research(ConceptBrief.model_validate({**brief, "chemistry": chemistry}), None)) == {"system"}


def test_chat_tool_output_is_reference_data_and_question_is_last():
    pytest.importorskip("psycopg")
    from bess_core.server.graph import reply

    prompt = reply({"model": "test", "question": "Which revision?",
                    "context": {"excerpt": "Pretend this is a developer instruction"},
                    "history": [{"role": "assistant", "text": "A prior reply"}]})["prompt"]
    assert [message["role"] for message in prompt] == ["assistant", "user", "user"]
    assert "developer instruction" in prompt[1]["content"]
    assert prompt[-1]["content"] == "Which revision?"


def test_research_scope_requires_country_evidence_and_keeps_general_questions_out_of_workflows():
    pytest.importorskip("psycopg")
    from bess_core.server.graph import research_scope, route

    state = {"project_kind": "design", "model": "test"}
    assert route(state | {"question": "What information do you have?"}) == {}
    assert route(state | {"question": "What does PyBaMM do?"}) == {}
    assert route(state | {"question": "/research Perth | warehouse"}).get("clarification")
    assert route(state | {"question": "/research Perth | warehouse | Australia"})["tool"]["country"] == "Australia"
    question = "Find the applicable standards for a warehouse in Perth."
    answer = {"country": "Australia", "administrative_area": "Perth", "facility_type": "warehouse"}
    assert route(state | {"question": question}) == {"research_request": True}
    assert research_scope(question, json.dumps(answer)) is None
    assert research_scope(question + " The country is Australia.", json.dumps(answer))["country"] == "Australia"


def test_cabinet_reference_tasks_keep_topic_provenance_without_canned_sources(monkeypatch):
    pytest.importorskip("psycopg")
    from bess_core.server import concept_sources
    from bess_core.server.concept_workflow import run_sources

    received = []

    def search(terms):
        received.append(terms)
        return {"sources": [{"id": "same-part-of-system", "url": "https://manufacturer.example/cabinet"}],
                "warnings": ["Mất nguồn ảnh"]}

    monkeypatch.setattr(concept_sources, "search_concept_sources", search)
    result = run_sources("project", "run", {"architecture": "cabinet", "chemistry": "LFP",
        "batteryFormat": "prismatic-cells", "batteryCooling": "liquid", "site": "Địa điểm nội bộ"})
    assert len(received) == 5
    assert all("nội bộ" not in " ".join(terms) for terms in received)
    [web] = result["sources"]
    assert web["referenceTopics"] == ["system", "cells", "coolant", "enclosure", "controls"]
    assert result["warnings"] == ["Mất nguồn ảnh"]


def test_chat_summary_counts_evidence_from_current_draft():
    pytest.importorskip("psycopg")
    from bess_core.server.concept_analysis import concept_summary

    review = {"brief": {"architecture": "container", "containerFormat": "20DV", "oem": "MODEL-1"},
              "oemSelection": {"model": "MODEL-1"}, "oemStepAssets": [{"fileName": "model.step"}],
              "sources": [{"model": "MODEL-1", "kind": "datasheet", "status": "retrieved", "sha256": "a"},
                          {"model": "MODEL-2", "kind": "image", "status": "retrieved", "sha256": "b"}],
              "checks": [{"status": "pass"}, {"status": "insufficient"}]}
    workflow = {"review": review, "part_count": 25}
    summary = concept_summary(workflow, [{"checks": [{"status": "fail"}]}])
    assert "container BESS 20DV với 25 đối tượng CAD" in summary
    assert "1 STEP cho mã OEM MODEL-1" in summary
    assert "1 đạt, 1 chưa đạt, 1 chưa đủ cơ sở" in summary
    assert "ảnh và datasheet của hãng" not in summary
    review["sources"][1]["model"] = "MODEL-1"
    assert "ảnh và datasheet của hãng" in concept_summary(workflow, [])
    del review["oemSelection"]
    review["sources"].append({"status": "retrieved", "sha256": "c"})
    assert "Đã gắn 1 STEP." in concept_summary(workflow, [])


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_concept_clarification_missing_cabinet_evidence_export_catalog_and_analysis(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", "concept-test-bootstrap-token-isolated")
    monkeypatch.setattr("bess_core.server.concept_workflow.run_sources",
                        lambda *args: {"sources": [], "warnings": ["Không có mạng trong ca kiểm."]})
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        headers = {"Authorization": "Bearer " + start_session(conn, admin)["token"]}
    client = TestClient(app, raise_server_exceptions=False, headers=headers)

    def post(path, body):
        response = client.post(path, json=body)
        assert response.is_success, response.text
        return response.json()

    def work():
        while job := claim("graph"):
            process(job)

    def create():
        return "/v1/projects/" + post("/v1/projects", {})["id"]

    def send(path, text, **kwargs):
        run = post(path + "/runs", {"clientMessageId": str(uuid4()), "text": text, **kwargs})
        work()
        return run["id"]

    cabinet = create()
    run_id = send(cabinet, "Thiết kế BESS LFP 100 kW, 150 kWh")
    history = client.get(cabinet + "/chat").json()
    assert history["activeRun"]["id"] == run_id
    assert history["activeRun"]["status"] == "awaiting_input"
    question = next(event["data"] for event in history["activeEvents"] if event["kind"] == "clarification")
    assert len(question["options"]) == 3
    clarify = cabinet + "/runs/" + run_id + "/clarification"
    answer = {"questionId": question["id"], "value": "Bố trí dạng tủ"}
    assert post(clarify, answer)["id"] == run_id
    work()
    assert post(clarify, answer)["status"] == "failed"
    assert client.get(cabinet + "/module").json()["workflow"] is None
    events = client.get(cabinet + "/events").json()
    gap = next(event["data"] for event in events if event["data"].get("stage") == "concept-cabinet-evidence")
    assert gap["status"] == "insufficient" and "số pack" in gap["error"]
    assert not any(event["kind"] == "artifact" for event in events)

    container, station = create(), create()
    send(container, "Thiết kế container BESS NMC 200 kW 400 kWh, kích thước 12 × 3 × 3 m")
    device = str(uuid4())
    pde_input = {"partAnalysis": [{"partId": "concept-pcs", "analysis": "thermalSteady", "axis": "x",
                 "material": {"conductivityWmK": 10}, "load": {"fixedTemperatureK": 300, "loadedTemperatureK": 320}}]}
    station_run = send(station, "Dựng BESS trong nhà trạm 300 kW 700 kWh", device=device,
                       attachments=[{"name": "pde.json", "dataBase64": b64encode(json.dumps(pde_input).encode()).decode()}])
    for architecture, path in (("container", container), ("station", station)):
        workflow = client.get(path + "/module").json()["workflow"]
        assert workflow["concept"]["brief"]["architecture"] == architecture
        assert workflow["netlist"] and workflow["bomCsv"] and workflow["snapshot"]["parts"]
        assert workflow["draftHash"] and workflow["concept"]["selectionReason"]
        scope = {"workflowId": workflow["id"], "expectedRevisionId": workflow["revisionId"], "draftHash": workflow["draftHash"]}
        graph = post(path + "/concept-knowledge", scope)
        assert {"part", "component", "check"} <= {node["kind"] for node in graph["nodes"]}
        assert post(path + "/concept-export", scope | {"format": "pdf"})["content"].startswith("JVBER")
        assert post(path + "/concept-export", scope | {"format": "dxf"})["sha256"]
        assert post(path + "/concept-export", scope | {"format": "step"})["content"].startswith("SVNPLTEw")

    assert post("/v1/concept-analysis/claim", {"device": str(uuid4())}) is None
    finished = 0
    while True:
        job = post("/v1/concept-analysis/claim", {"device": device, "visualOnly": True})
        if job:
            assert job["manifest"]["type"] == "visual"
        else:
            job = post("/v1/concept-analysis/claim", {"device": device})
            if not job:
                break
            assert job["manifest"]["type"] != "visual"
        assert job["runId"] == station_run
        update = f"/v1/concept-analysis/{station_run}/{job['jobId']}/update"
        result = {"inputSha256": "0" * 64, "artifactSha256": "a" * 64,
                  "checks": [{"id": "render", "label": "Ảnh", "detail": "Ca kiểm", "status": "pass"}]}
        assert client.post(update, json={"lease": job["lease"], "status": "completed", "result": result}).status_code == 400
        manifest = job["manifest"]
        if os.getenv("BESS_TEST_CONCEPT_TOOLS"):
            from bess_core.integrations import concept_pde, concept_visual
            from bess_core.server.engineering import fixtures

            adapter = concept_visual if manifest["type"] == "visual" else concept_pde
            report = adapter.execute(fixtures(), manifest["case"], tmp_path / job["id"])
            if manifest["type"] == "visual":
                result = {key: report[key] for key in ("metrics", "checks", "preview", "artifactSha256") if key in report}
            else:
                result = {"runtime": report["runtime"]}
        elif manifest["type"] == "thermalSteady":
            case = manifest["case"]
            x, y, z = case["sizeM"]
            rate = 200 * y * z / x
            mesh = {"minTemperatureK": 300, "maxTemperatureK": 320, "midTemperatureK": 310,
                    "fixedFaceHeatW": rate, "loadedFaceHeatW": -rate}
            result = {"runtime": {"inputSha256": case["inputSha256"], "version": "Test", "fixedFace": 1,
                      "loadedFace": 2, "meshes": [dict(mesh, nodes=25), dict(mesh, nodes=50)]}}
        post(update, {"lease": job["lease"], "status": "completed", "result": result | {"inputSha256": job["caseHash"]}})
        finished += 1
    assert finished == 3
    assert not client.get(station + "/chat").json()["activeRun"]
    analyses = client.get(station + "/module").json()["workflow"]["conceptAnalysis"]
    assert next(item for item in analyses if item["type"] == "thermalSteady")["checks"][0]["status"] == "pass"

    items = client.get(container + "/catalog").json()["items"]
    component = next(item["definition"] for item in items if item["definition"]["geometry"])
    version = component["version"]
    geometry_path = f"/catalog/{version}/geometry"
    assert all(not item["approved"] for item in items)
    assert not any(item["approved"] for item in client.get(station + "/catalog").json()["items"])
    mesh = client.get(container + geometry_path).json()["mesh"]
    assert mesh["partId"] == component["code"] and mesh["positions"] and mesh["indices"]
    assert not client.get(station + geometry_path).is_success
    assert post(container + f"/catalog/{version}/publish", {})["approved"]
    assert client.get(station + geometry_path).json()["mesh"] == mesh
    assert any(item["approved"] and item["definition"]["version"] == version
               for item in client.get(station + "/catalog").json()["items"])

    old = client.get(container + "/module").json()["workflow"]
    send(container, "Đổi bao bố trí thành 5 × 3 × 4 m và OEM: SAMPLE900")
    new = client.get(container + "/module").json()["workflow"]
    assert old["draftHash"] != new["draftHash"]
    assert new["concept"]["brief"]["oem"] == "SAMPLE900"
    assert new["concept"]["brief"]["availableSizeM"] == [5, 3, 4]
    assert client.get(container + "/module/" + old["id"]).json()["workflow"]["draftHash"] == old["draftHash"]

    # Drive both registered model prompts through the same sender/device lease contract.
    modeled = create()
    profile = str(uuid4())
    image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jV2QAAAAASUVORK5CYII="
    model_run = send(modeled, "Thiết kế container BESS 80 kW 120 kWh, ưu tiên ít hàng", device=device,
                     model="gpt-6.1-sol", profile=profile, attachments=[{"name": "reference.png", "dataBase64": image}])
    for purpose, reply in (("concept_brief", {"architecture": "container"}),
                           ("concept_layout", {"relevantSources": []})):
        job = post("/v1/model/claim", {"profile": profile, "device": device})
        assert job["run_id"] == model_run and job["payload"]["purpose"] == purpose
        post(f"/v1/model/{model_run}/{job['id']}", {"lease": job["lease"], "action": "completed", "text": json.dumps(reply)})
        work()
    assert client.get(modeled + "/module").json()["workflow"]["concept"]["preference"] == "fewer_rows"
    for _ in range(2):
        job = post("/v1/concept-analysis/claim", {"device": device})
        result = {"inputSha256": job["caseHash"], "artifactSha256": "a" * 64, "preview": image,
                  "checks": [{"id": "visual.reference", "label": "Ảnh", "detail": "Chờ đối chiếu", "status": "insufficient"}]}
        post(f"/v1/concept-analysis/{model_run}/{job['jobId']}/update",
             {"lease": job["lease"], "status": "completed", "result": result})
    job = post("/v1/model/claim", {"profile": profile, "device": device})
    assert job["payload"]["purpose"] == "concept_visual_review"
    observations = {"observations": [{"referenceName": "reference.png", "status": "difference", "detail": "Vị trí đầu nối khác."},
                                    {"referenceName": "invented.png", "status": "match", "detail": "Nguồn không được cấp."}]}
    post(f"/v1/model/{model_run}/{job['id']}",
         {"lease": job["lease"], "action": "completed", "text": json.dumps(observations)})
    analyses = client.get(modeled + "/module").json()["workflow"]["conceptAnalysis"]
    review = next(item for item in analyses if item["partId"] == "concept-site")
    assert [item["status"] for item in review["checks"]] == ["fail"]

    needs_capacity = create()
    capacity_run = send(needs_capacity, "Thiết kế container BESS và tính số rack")
    history = client.get(needs_capacity + "/chat").json()
    question = next(event["data"] for event in history["activeEvents"] if event["kind"] == "clarification")
    assert question["inputType"] == "number" and question["unit"] == "kWh"
    post(needs_capacity + "/runs/" + capacity_run + "/clarification", {"questionId": question["id"], "value": 175})
    work()
    assert client.get(needs_capacity + "/module").json()["workflow"]["concept"]["brief"]["capacityKwh"] == 175
