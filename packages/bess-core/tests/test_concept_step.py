import json
import os
from base64 import b64decode, b64encode
from hashlib import sha256
from uuid import uuid4

import pytest

from bess_core.cad import Cad
from bess_core.cad_geometry import bounds, load_step, part_shape
from bess_core.chat_media import STEP_MIME, Attachment
from bess_core.checks import evaluate
from bess_core.concept_design import ConceptBrief, compile_concept, compile_reference_concept
from bess_core.integrations import concept_step
from bess_core.powerstack_export import write_solids


@pytest.fixture
def cabinet():
    design, review, _, _ = compile_reference_concept("example", "Cabinet", ConceptBrief(architecture="cabinet"))
    part = next(item for item in design.parts if item.id == "rack-01-pack-01-tray")
    return design, review, part


def source_file(tmp_path, part):
    file = tmp_path / "source.step"
    write_solids([(part.id, part_shape(part))], file)
    return file.read_bytes()


def test_named_step_replaces_mesh_and_can_be_reexported(cabinet, tmp_path):
    design, review, part = cabinet
    data = source_file(tmp_path, part)
    assets, evidence, checks = concept_step.intake(design, [Attachment(part.id + ".step", STEP_MIME, data)])
    assert checks[0]["status"] == "pass"
    assert evidence[0]["sha256"] == sha256(data).hexdigest()
    assert evidence[0]["measuredSizeM"] == pytest.approx(part.size)
    assert not any(item["status"] == "fail" for item in concept_step.geometry_checks(design, assets, review))
    geometry, _ = Cad._evaluate(evaluate(design, "r0", 0), 0, assets, procedural_only=True)
    assert geometry["assets"][0]["sha256"] == evidence[0]["sha256"]
    assert sum(mesh["partId"] == part.id for mesh in geometry["meshes"]) == 1
    output = tmp_path / "combined.step"
    concept_step.export_step(design, output, assets)
    assert output.read_bytes().startswith(b"ISO-10303-21;")
    low, high = bounds(load_step(output, [0, 0, 0]))
    assert high[0] - low[0] == pytest.approx(design.parts[0].size[0])


def test_remote_step_needs_explicit_target_public_url_and_matching_hash(cabinet, tmp_path, monkeypatch):
    design, _, part = cabinet
    raw = source_file(tmp_path, part)
    url = "https://example.com/oem/tray.step"
    prompt = f"Dựng tủ BESS. STEP OEM cho {part.id}: {url}."
    specs = concept_step.requested_in(prompt)
    assert specs == [{"partId": part.id, "url": url}]
    assert concept_step.requested_in(f"Dựng tủ BESS, xem thêm {url}") == []
    assert concept_step.requested_urls([], specs) == [url]
    assert concept_step.requested_urls([], [{"partId": part.id, "url": url + "?secret=x"}]) == []
    monkeypatch.setattr(concept_step, "download", lambda _: pytest.fail("Must use the fetched source result"))
    assets, evidence, checks = concept_step.intake(design, [], extra_specs=specs, downloaded={url: (raw, None)})
    assert checks[0]["status"] == "pass" and assets[part.id].step == raw and evidence[0]["source"] == url
    rejected, _, checks = concept_step.intake(design, [], extra_specs=[specs[0] | {"sha256": "0" * 64}],
                                             downloaded={url: (raw, None)})
    assert not rejected and checks[0]["status"] == "fail"


def test_manifest_binds_attachment_and_rejects_geometrically_different_source(cabinet, tmp_path):
    design, _, part = cabinet
    record = {"oemStep": [{"partId": part.id, "fileName": "oem.step"}]}
    data = source_file(tmp_path, part.model_copy(update={"position": [7.0, 7.0, 7.0]}))
    attachments = [Attachment("mapping.json", "application/json", json.dumps(record).encode()),
                   Attachment("oem.step", STEP_MIME, data)]
    assets, evidence, checks = concept_step.intake(design, attachments)
    assert checks[0]["status"] == "pass"
    changed = design.model_copy(deep=True)
    next(item for item in changed.parts if item.id == part.id).size[0] += 0.02
    rejected, _, checks = concept_step.intake(changed, [], previous={part.id: (assets[part.id], evidence[0])})
    assert not rejected and checks[0]["status"] == "fail"


def test_step_body_is_not_sent_to_model(cabinet, tmp_path, monkeypatch):
    from bess_core.integrations import chat_media

    _, _, part = cabinet
    attachment = Attachment(part.id + ".step", STEP_MIME, source_file(tmp_path, part))
    monkeypatch.setattr(chat_media, "read_link", lambda _: pytest.fail("Must not read STEP URL for model input"))
    payload = {"messages": [{"role": "user", "content": "Thiết kế concept"}], "attachments": [attachment.wire()],
               "links": ["https://example.com/oem/tray.STEP"]}
    messages = chat_media.prepare_messages(payload, lambda _: None)
    assert [item["text"] for item in messages[-1]["content"]] == ["Thiết kế concept"]


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_concept_step_upload_retains_original_across_followup(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    design, *_ = compile_concept("example", "Container", ConceptBrief(architecture="container", capacityKwh=150))
    part = next(item for item in design.parts if item.id == "rack-01-pack-01-tray")
    data = source_file(tmp_path, part)
    digest = sha256(data).hexdigest()
    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", "concept-step-bootstrap-token-isolated")
    monkeypatch.setattr("bess_core.server.concept_workflow.run_sources", lambda *_: {"sources": [], "warnings": []})
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        headers = {"Authorization": "Bearer " + start_session(conn, admin)["token"]}
    client = TestClient(app, raise_server_exceptions=False, headers=headers)

    def post(path, payload):
        response = client.post(path, json=payload)
        assert response.is_success, response.text
        return response.json()

    project = "/v1/projects/" + post("/v1/projects", {})["id"]

    def send(text, **kwargs):
        post(project + "/runs", {"clientMessageId": str(uuid4()), "text": text, **kwargs})
        while row := claim("graph"):
            process(row)
        response = client.get(project + "/module").json()["workflow"]
        assets = response["concept"]["oemStepAssets"]
        assert len(assets) == 1 and assets[0]["partId"] == part.id and assets[0]["sha256"] == digest
        scope = {"workflowId": response["id"], "expectedRevisionId": response["revisionId"]}
        cad = post(project + "/engineering/get_cad", scope)
        assert cad["assets"][0]["sha256"] == digest
        assert any(mesh["partId"] == part.id for mesh in cad["meshes"])
        step = post(project + "/concept-export", {**scope, "draftHash": response["draftHash"], "format": "step"})
        assert b64decode(step["content"]).startswith(b"ISO-10303-21;")
        return response

    original = send("Thiết kế container BESS LFP 100 kW, 150 kWh", attachments=[{
        "name": part.id + ".step", "dataBase64": b64encode(data).decode("ascii")}])
    updated = send("Đổi bao bố trí thành 5 × 3 × 4 m")
    assert original["id"] != updated["id"] and original["draftHash"] != updated["draftHash"]
    with connect() as conn:
        stored = conn.execute("SELECT content FROM concept_step_assets WHERE workflow_id IN (%s,%s) AND part_id=%s",
                              (original["id"], updated["id"], part.id)).fetchall()
    assert [row["content"] for row in stored] == [data, data]
