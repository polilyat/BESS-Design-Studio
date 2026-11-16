from types import SimpleNamespace

import pytest

pytest.importorskip("psycopg")

from bess_core.concept_design import ConceptBrief, compile_reference_concept
from bess_core.server import chat_attachments, concept_workflow


def test_exact_model_is_extracted_but_reference_oem_is_not_strict():
    text = "Tìm bản vẽ và sơ đồ điện đúng mã EVE T231H201, rồi dựng 5 pack, PCS, BMS."
    assert concept_workflow.exact_system_model(text) == "T231H201"
    assert concept_workflow.extract(text)["oem"] == "T231H201"
    assert concept_workflow.exact_system_model("Use the exact OEM model ACME XH-100.") == "XH-100"
    assert concept_workflow.exact_system_model("Tủ concept tham khảo OEM: SAMPLE900") is None


def test_exact_model_search_uses_only_bounded_model_terms_and_supplied_public_links(monkeypatch):
    from bess_core.server import concept_sources

    queries, fetched = [], []

    def search(terms):
        queries.append(terms)
        return {"sources": [], "warnings": []}

    def retrieve(record, *, exact_term):
        fetched.append((record["url"], exact_term))
        return {**record, "status": "retrieved", "excerpt": "T231H201 sales sheet"}

    monkeypatch.setattr(concept_sources, "search_concept_sources", search)
    monkeypatch.setattr(concept_sources, "_retrieve", retrieve)
    result = concept_workflow.run_sources("p", "r", {"oem": "T231H201"}, "T231H201",
        exact_model="T231H201", source_urls=["https://example.org/technical-sheet.pdf", "https://127.0.0.1/file"])
    assert len(queries) == 4
    assert {terms[1] for terms in queries if len(terms) > 1} == {
        "assembly installation drawing", "electrical schematic wiring diagram", "coolant circuit mechanical service manual",
    }
    assert all(terms[0] == "T231H201" for terms in queries)
    assert fetched == [("https://example.org/technical-sheet.pdf", "T231H201")]
    assert result["sources"][0]["referenceTopics"] == ["supplied"]


def test_exact_system_halts_after_research_and_does_not_advance_to_generic_layout(monkeypatch):
    stages, closed = [], []
    monkeypatch.setattr(concept_workflow, "_ensure_pin", lambda *args: None)
    monkeypatch.setattr(concept_workflow, "_stage", lambda *args, **kw: stages.append((args[2:], kw)))
    monkeypatch.setattr(concept_workflow, "close", lambda *args, **kw: closed.append((args[2], kw)))
    monkeypatch.setattr(concept_workflow, "queue_layout", lambda *args: pytest.fail("generic layout was queued"))
    run = {"text": "Tìm bản vẽ và sơ đồ điện đúng mã EVE T231H201 rồi dựng các cụm."}
    payload = {"brief": {"oem": "T231H201"}, "scope": {"revisionId": "r1"}}
    result = {"warnings": [], "sources": [
        {"id": "catalog", "status": "retrieved", "excerpt": "T231H201 sales sheet"},
        {"id": "step", "status": "retrieved", "excerpt": "STEP model T231H201"},
        {"id": "misleading", "status": "retrieved", "title": "T231H201", "excerpt": "Other model T231H202"},
        {"id": "confidential", "status": "retrieved", "excerpt": "T231H201 confidential document"},
    ]}
    concept_workflow.accept_sources(None, run, payload, result)
    assert stages[-1][0][:2] == ("concept-oem-evidence", "insufficient")
    assert [item["id"] for item in stages[-1][1]["sources"]] == ["catalog", "step"]
    assert closed[0][0] == "failed"
    assert "sơ đồ đấu nối và PE" in closed[0][1]["error"]


@pytest.fixture
def clean_concept():
    design, review, *_ = compile_reference_concept("test", "Test", ConceptBrief(architecture="cabinet"))
    return design, review


def test_geometry_erc_and_required_pe_block_before_any_downstream_job(clean_concept, monkeypatch):
    design, review = clean_concept
    assert concept_workflow._simulation_blocker(design, review, "r1", require_pe=False) is None
    reasons = []
    monkeypatch.setattr(concept_workflow, "_stop", lambda *args, **kw: reasons.append(args[2:]))
    monkeypatch.setattr(concept_workflow, "system_cases", lambda *args, **kw: pytest.fail("unsafe job was prepared"))
    run = {"project_id": "p", "text": "Kiểm tra va chạm, đấu nối và PE trước khi chạy mô phỏng."}
    concept_workflow.queue_checks(None, run, "w", "r1", "x", design, review)
    assert reasons.pop()[1] == "insufficient"

    run["text"] = "Kiểm chuyển động MuJoCo."
    bad_review = {**review, "checks": [{"id": "cad.clash", "status": "fail", "label": "Va chạm", "detail": "Hai chi tiết giao nhau."}]}
    concept_workflow.queue_checks(None, run, "w", "r1", "x", design, bad_review)
    assert reasons.pop()[1] == "fail"

    design.connections[0].to_port_id = None
    concept_workflow.queue_checks(None, run, "w", "r1", "x", design, review)
    assert "erc.open-connection" in reasons.pop()[2]


def test_invalid_system_attachment_prevents_partial_results(clean_concept, monkeypatch):
    from bess_core.integrations import concept_system
    from bess_core.server import module_workflow

    design, _ = clean_concept
    attachments = [SimpleNamespace(mime="application/json",
        data=b'{"systemSimulation":{"partId":"part"}}', metadata=lambda: {"sha256": "1" * 64})]
    monkeypatch.setattr(chat_attachments, "files", lambda *args: attachments)
    monkeypatch.setattr(module_workflow, "fixtures", lambda: None)
    monkeypatch.setattr(concept_system, "select_cases", lambda *args, **kw: (
        [{"partId": "part", "kind": "simscape", "manifest": {}}], ["Thiếu miền làm mát."]))
    conn = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchall=lambda: []))
    cases, gap = concept_workflow.system_cases(conn, {"id": "r"}, "w", design, "r1", "x",
                                                required=True, reference=False)
    assert cases == [] and gap == "Thiếu miền làm mát."
