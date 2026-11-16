import json
import sqlite3
from threading import Event
from time import monotonic, sleep

import pytest
from pydantic import ValidationError

from bess_core import research
from bess_core.models import DesignError


SITE = {"country": "Việt Nam", "administrativeArea": "Hà Nội", "locality": "Khu riêng tư",
        "facilityType": "BESS dạng container"}
OFFICIAL = {"id": "official", "title": "Văn bản gốc", "url": "https://example.gov.vn/official",
            "authority": "Cơ quan quản lý", "edition": "2026", "scope": "Phạm vi kỹ thuật",
            "category": "vietnam-regulation", "status": "fetched", "official": True,
            "excerpt": "Điều 10b. Phạm vi. Điều 21. Thuật ngữ.", "locator": "Điều 10b",
            "fetchedAt": "2026-11-13T09:41:20+00:00", "sha256": "2" * 64, "digestScope": "complete-response"}
POINTER = {**OFFICIAL, "id": "pointer", "status": "catalog"}


def collected(site, catalog):
    assert site == SITE
    return {"sources": [OFFICIAL, POINTER], "queries": ["Nguồn có thẩm quyền"], "warnings": ["Còn thiếu dữ liệu."]}


def wait_for(service, dossier, status):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        current = service.get({"dossierId": dossier["id"]})
        if current["status"] == status:
            return current
        sleep(0.02)
    pytest.fail(f"Expected {status}, observed {current['status']}")


def select(dossier, source_id="official"):
    return {"dossierId": dossier["id"], "expectedVersion": dossier["version"], "sourceId": source_id}


def test_graph_and_manual_review_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(research, "collect_sources", collected)
    path = tmp_path / "research.sqlite3"
    service = research.Research(path, [])
    assert {(edge.source, edge.target) for edge in service.graph.get_graph().edges} == {
        ("__start__", "plan"), ("plan", "source_lookup"),
        ("source_lookup", "persist_reviewable"), ("persist_reviewable", "__end__"),
    }
    queued = service.start(SITE)
    assert queued["status"] == "queued"
    dossier = wait_for(service, queued, "reviewable")
    assert dossier["plan"] and dossier["queries"]
    assert all("review" not in source and "appliedAt" not in source for source in dossier["sources"])
    with pytest.raises(DesignError, match="Nguồn cần được duyệt"):
        service.apply(select(dossier))
    for source_id, clause in (("pointer", "Điều 10b"), ("official", "Điều 10"), ("official", "Điều 999")):
        with pytest.raises(DesignError) as exc:
            service.review({**select(dossier, source_id), "decision": "approved", "clause": clause})
        assert exc.value.code == "source_evidence_insufficient"

    reviewed = service.review({**select(dossier), "decision": "approved", "clause": "  Điều 10B ", "note": "Đã rà soát"})
    assert reviewed["sources"][0]["review"]["decision"] == "approved"
    assert "appliedAt" not in reviewed["sources"][0]
    with pytest.raises(DesignError) as exc:
        service.apply(select(dossier))
    assert exc.value.code == "dossier_conflict"
    applied = service.apply(select(reviewed))
    assert applied["sources"][0]["appliedAt"]
    assert service.apply(select(applied)) == applied

    reopened = research.Research(path, [])
    assert reopened.get({"dossierId": dossier["id"]}) == applied
    assert reopened.list()[0]["sources"][0]["digestScope"] == "complete-response"
    changed = reopened.review({**select(applied), "decision": "approved", "clause": "Điều 21"})
    assert "appliedAt" not in changed["sources"][0]
    rejected = reopened.review({**select(changed), "decision": "rejected", "note": "Chờ phụ lục"})
    assert rejected["sources"][0]["review"]["decision"] == "rejected"
    with sqlite3.connect(path) as conn:
        actions = [row[0] for row in conn.execute("SELECT action FROM research_audit ORDER BY sequence")]
    assert actions == ["queued", "plan", "collecting", "source_lookup", "reviewable", "review", "apply", "review", "review"]


def test_graph_failure_and_interruption_remain_review_ineligible(tmp_path, monkeypatch):
    def unavailable(site, catalog):
        raise OSError("private detail")

    monkeypatch.setattr(research, "collect_sources", unavailable)
    service = research.Research(tmp_path / "failed.sqlite3", [])
    current = wait_for(service, service.start(SITE), "failed")
    assert "private detail" not in json.dumps(current)
    assert current["plan"] and current["sources"] == []
    with pytest.raises(DesignError) as exc:
        service.apply(select(current))
    assert exc.value.code == "dossier_not_reviewable"

    reached_lookup = Event()
    release_lookup = Event()
    worker_finished = Event()

    def waiting(site, catalog):
        reached_lookup.set()
        assert release_lookup.wait(timeout=5)
        return collected(site, catalog)

    monkeypatch.setattr(research, "collect_sources", waiting)
    path = tmp_path / "interrupted.sqlite3"
    service = research.Research(path, [])
    original_run = service._run

    def tracked(*args):
        try:
            original_run(*args)
        finally:
            worker_finished.set()

    monkeypatch.setattr(service, "_run", tracked)
    current = service.start(SITE)
    try:
        assert reached_lookup.wait(timeout=5)
        with pytest.raises(DesignError) as exc:
            service.start(SITE)
        assert exc.value.code == "research_busy"
        reopened = research.Research(path, [])
        interrupted = reopened.get({"dossierId": current["id"]})
        assert interrupted["status"] == "interrupted" and interrupted["plan"]
    finally:
        release_lookup.set()
    assert worker_finished.wait(timeout=5)
    assert reopened.list() == [interrupted]


def test_chat_assist_receives_only_approved_input_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(research, "collect_sources", collected)

    class Chat:
        calls = []
        unavailable = False

        def summarize_research(self, records):
            self.calls.append(records)
            if self.unavailable:
                raise research.ChatGPTError("usage_unavailable", "private provider details")
            return "Tóm tắt nguồn."

    chat = Chat()
    service = research.Research(tmp_path / "chat.sqlite3", [], chat=chat)
    plain = wait_for(service, service.start(SITE), "reviewable")
    assert plain["summary"] is None and not chat.calls
    assisted = wait_for(service, service.start({**SITE, "useChatGPT": True}), "reviewable")
    assert assisted["summary"] == "Tóm tắt nguồn."
    expected = {field: OFFICIAL[field] for field in ("id", "title", "url", "authority", "edition", "category", "locator")}
    assert chat.calls == [[expected]]
    chat.unavailable = True
    limited = wait_for(service, service.start({**SITE, "useChatGPT": True}), "reviewable")
    assert limited["summary"] is None
    assert any("hạn mức" in issue for issue in limited["issues"])
    assert "private provider details" not in ": ".join(limited["issues"])
    with pytest.raises(ValidationError):
        service.start({**SITE, "useChatGPT": "true"})


def test_agent_follow_up_records_conversation_and_safe_source_context(tmp_path, monkeypatch):
    monkeypatch.setattr(research, "collect_sources", collected)

    class Chat:
        def status(self):
            return {"state": "connected", "planUsageEnabled": True, "accounts": [{"id": "active", "active": True}]}

        def summarize_research(self, records, *, messages, expected_account_id):
            assert records[0]["id"] == OFFICIAL["id"] and "excerpt" not in records[0]
            assert expected_account_id == "active"
            return "Trả lời " + messages[-1]["text"]

    service = research.Research(tmp_path / "agent.sqlite3", [], chat=Chat())
    run = wait_for(service, service.start({**SITE, "question": "Tìm nguồn PCCC", "useChatGPT": True}), "reviewable")
    assert run["summary"] == "Trả lời Tìm nguồn PCCC"
    params = {"dossierId": run["id"]}
    service.follow_up({**params, "text": "Nguồn nào cần đọc?"})
    from time import monotonic, sleep
    deadline = monotonic() + 3
    while (reply := service.get(params)).get("replyPending") and monotonic() < deadline:
        sleep(0.02)
    assert reply["messages"][-1] == {"role": "assistant", "text": "Trả lời Nguồn nào cần đọc?"}
    assert [event["action"] for event in service.activity(params)][-3:] == ["reviewable", "question", "answer"]
