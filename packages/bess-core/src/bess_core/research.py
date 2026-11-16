"""Orchestrate source collection and record local, explicit reviewer decisions."""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from threading import Thread
from typing import Annotated, Literal, TypedDict
from uuid import NAMESPACE_URL, uuid4, uuid5

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import Field, StringConstraints

from .chatgpt import ChatGPTError
from .models import DesignError, Identifier, Model
from .research_sources import collect_sources
from .storage.database import Connection, Database, begin, connect, initialize, worker_lock
from .storage.postgres import ProjectDatabase


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
SCHEMA = """
CREATE TABLE IF NOT EXISTS research_dossier (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    dossier_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_audit (
    sequence INTEGER PRIMARY KEY,
    dossier_id TEXT NOT NULL REFERENCES research_dossier(id),
    version INTEGER NOT NULL,
    action TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    detail_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_request (
    id TEXT PRIMARY KEY,
    input_json TEXT NOT NULL,
    dossier_id TEXT NOT NULL REFERENCES research_dossier(id)
);
CREATE INDEX IF NOT EXISTS research_audit_dossier_sequence ON research_audit (dossier_id, sequence);
"""


class Site(Model):
    country: ShortText
    administrative_area: ShortText
    locality: ShortText | None = None
    facility_type: ShortText


class StartResearch(Site):
    use_chat_gpt: bool = Field(default=False, alias="useChatGPT")
    question: Message | None = None


class ReadResearch(Model):
    dossier_id: Identifier


class ResearchMessage(ReadResearch):
    text: Message


class SourceAction(ReadResearch):
    expected_version: Annotated[int, Field(ge=1)]
    source_id: Identifier


class ReviewResearch(SourceAction):
    decision: Literal["approved", "rejected"]
    clause: ShortText | None = None
    note: Note | None = None


class Workflow(TypedDict):
    id: str
    site: dict
    use_chatgpt: bool
    account_id: str | None


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _has_claused_evidence(source: dict, clause: str | None) -> bool:
    if not (
        clause and source.get("category") != "official-guidance"
        and source.get("status") == "fetched" and source.get("official") is True
        and source.get("url", "").startswith("https://") and source.get("fetchedAt")
        and re.fullmatch(r"[0-9a-f]{64}", source.get("sha256") or "")
    ):
        return False
    reference = _normalize(clause)
    if source.get("category") == "official-law":
        return bool(source.get("excerpt") and source.get("edition")
                    and reference == _normalize(source.get("locator") or ""))
    # Require a numbered locator. The match checks an excerpt contains it, not legal applicability.
    if not re.search(r"(?:\b(?:điều|khoản|mục|article|section|clause)\s+|§\s*)\d|\b\d+(?:\.\d+)+\b",
                     reference):
        return False
    return re.search(r"(?<![\w/-])(?<!\d\.)" + re.escape(reference) + r"(?![\w/-]|\.\d)",
                     _normalize(source.get("excerpt") or "")) is not None


class Research:
    def __init__(self, db: Database, catalog: list[dict], chat=None, *, recover: bool = True) -> None:
        self.db = db
        self.catalog = catalog
        self.chat = chat
        self.graph = (StateGraph(Workflow)
                      .add_node("plan", self._plan)
                      .add_node("source_lookup", self._source_lookup)
                      .add_node("persist_reviewable", self._persist_reviewable)
                      .add_edge(START, "plan")
                      .add_edge("plan", "source_lookup")
                      .add_edge("source_lookup", "persist_reviewable")
                      .add_edge("persist_reviewable", END)
                      .compile())
        initialize(db, SCHEMA)
        if recover:
            self.recover_interrupted()

    def recover_interrupted(self, *, exclude: str | None = None) -> None:
        with closing(self._connect()) as conn:
            candidates = [dossier for (stored,) in conn.execute(
                "SELECT dossier_json FROM research_dossier WHERE status IN ('queued', 'running', 'reviewable')"
            ) if (dossier := json.loads(stored))["id"] != exclude
                and (dossier["status"] in ("queued", "running") or dossier.get("replyPending"))]
        for candidate in candidates:
            with worker_lock(self.db, f"research:{candidate['id']}") as held:
                if not held:
                    continue
                with self._write() as conn:
                    dossier = self._read(conn, candidate["id"])
                    if dossier["status"] in ("queued", "running"):
                        dossier["status"] = "interrupted"
                        dossier["issues"].append("Phiên nghiên cứu đã kết thúc trước khi thu thập xong. Hãy tạo lượt nghiên cứu mới.")
                        self._save(conn, dossier, "interrupted")
                    elif dossier.get("replyPending"):
                        dossier["replyPending"] = False
                        dossier["replyError"] = "Câu trả lời bị gián đoạn khi Studio đóng. Hãy gửi lại."
                        self._save(conn, dossier, "answer_failed")

    def _connect(self) -> Connection:
        return connect(self.db)

    @contextmanager
    def _write(self):
        with closing(self._connect()) as conn, conn:
            begin(conn, write=True)
            yield conn

    @staticmethod
    def _read(conn, dossier_id: str) -> dict:
        row = conn.execute("SELECT dossier_json FROM research_dossier WHERE id = ?", (dossier_id,)).fetchone()
        if row is None:
            raise DesignError("unknown_dossier", "Không tìm thấy hồ sơ nghiên cứu.")
        return json.loads(row[0])

    @staticmethod
    def _save(conn, dossier: dict, action: str, detail: dict | None = None) -> None:
        dossier["version"] += 1
        dossier["updatedAt"] = _now()
        conn.execute("INSERT INTO research_dossier VALUES (?, ?, ?) "
                     "ON CONFLICT(id) DO UPDATE SET status=excluded.status, dossier_json=excluded.dossier_json",
                     (dossier["id"], dossier["status"], _dump(dossier)))
        conn.execute("INSERT INTO research_audit(dossier_id, version, action, recorded_at, detail_json) "
                     "VALUES (?, ?, ?, ?, ?)",
                     (dossier["id"], dossier["version"], action, dossier["updatedAt"], _dump(detail or {})))

    def _enqueue(self, inputs: StartResearch, dossier_id: str, request_id: str | None = None,
                 *, start_allowed: bool = True) -> tuple[dict, str | None]:
        site = inputs.model_dump(by_alias=True, exclude={"use_chat_gpt", "question"}, exclude_none=True)
        dossier = {"id": dossier_id, "version": 0, "status": "queued", "site": site,
                   "plan": [], "queries": [], "sources": [], "issues": [], "summary": None, "createdAt": _now()}
        if inputs.question:
            dossier["messages"] = [{"role": "user", "text": inputs.question}]
            dossier["initialQuestion"] = inputs.question
        serialized = inputs.model_dump_json(by_alias=True)
        with self._write() as conn:
            prior = conn.execute("SELECT input_json, dossier_id FROM research_request WHERE id = ?",
                                 (request_id,)).fetchone() if request_id is not None else None
            if prior is not None:
                if prior[0] != serialized:
                    raise DesignError("request_conflict", "Mã yêu cầu đã được dùng cho nội dung khác.")
                dossier = self._read(conn, prior[1])
                if not start_allowed or dossier["status"] not in ("queued", "running"):
                    return dossier, None
                account_id = self._active_account_id() if inputs.question and inputs.use_chat_gpt else None
                return dossier, account_id
            if not start_allowed or conn.execute(
                "SELECT 1 FROM research_dossier WHERE status IN ('queued', 'running') LIMIT 1"
            ).fetchone():
                raise DesignError("research_busy", "Một lượt nghiên cứu đang chạy. Hãy chờ hồ sơ hoàn tất.")
            account_id = self._active_account_id() if inputs.question and inputs.use_chat_gpt else None
            self._save(conn, dossier, "queued", {"useChatGPT": inputs.use_chat_gpt})
            if request_id is not None:
                conn.execute("INSERT INTO research_request VALUES (?, ?, ?)", (request_id, serialized, dossier_id))
        return dossier, account_id

    @staticmethod
    def _start_thread(lease: ExitStack, target, args: tuple) -> None:
        worker_lease = lease.pop_all()

        def run() -> None:
            with worker_lease:
                target(*args)

        try:
            Thread(target=run, daemon=True).start()
        except BaseException:
            worker_lease.close()
            raise

    def start(self, params: dict) -> dict:
        inputs = StartResearch.model_validate(params)
        dossier_id = uuid4().hex
        if isinstance(self.db, ProjectDatabase):
            self.recover_interrupted()
        with ExitStack() as lease:
            held = lease.enter_context(worker_lock(self.db, f"research:{dossier_id}"))
            dossier, account_id = self._enqueue(inputs, dossier_id, start_allowed=held)
            try:
                self._start_thread(lease, self._run, (dossier_id, dossier["site"], inputs.use_chat_gpt, account_id))
            except RuntimeError:
                self._fail(dossier_id)
                return self.get({"dossierId": dossier_id})
            return dossier

    def run_now(self, params: dict, *, request_id: str | None = None) -> dict:
        inputs = StartResearch.model_validate(params)
        if request_id is not None and not (0 < len(request_id) <= 120):
            raise ValueError("Invalid research request ID")
        dossier_id = uuid5(NAMESPACE_URL, f"bess:research:{request_id}").hex if request_id else uuid4().hex
        if isinstance(self.db, ProjectDatabase):
            self.recover_interrupted(exclude=dossier_id)
        with worker_lock(self.db, f"research:{dossier_id}") as held:
            dossier, account_id = self._enqueue(inputs, dossier_id, request_id, start_allowed=held)
            if not held or dossier["status"] not in ("queued", "running"):
                return dossier
            self._run(dossier_id, dossier["site"], inputs.use_chat_gpt, account_id)
            return self.get({"dossierId": dossier_id})

    def list(self) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT dossier_json FROM research_dossier JOIN ("
                                "SELECT dossier_id, MIN(sequence) AS created_sequence FROM research_audit "
                                "GROUP BY dossier_id) as created ON created.dossier_id = research_dossier.id "
                                "ORDER BY created_sequence DESC LIMIT 20")
            return [json.loads(row[0]) for row in rows]

    def get(self, params: dict) -> dict:
        inputs = ReadResearch.model_validate(params)
        with closing(self._connect()) as conn:
            return self._read(conn, inputs.dossier_id)

    def activity(self, params: dict) -> list[dict]:
        inputs = ReadResearch.model_validate(params)
        with closing(self._connect()) as conn:
            self._read(conn, inputs.dossier_id)
            return [{"action": action, "at": at} for action, at in conn.execute(
                "SELECT action, recorded_at FROM research_audit WHERE dossier_id = ? ORDER BY sequence",
                (inputs.dossier_id,))]

    @staticmethod
    def public_records(dossier: dict) -> list[dict]:
        allowed = {"id", "title", "url", "authority", "edition", "category", "locator"}
        return [{key: value for key, value in source.items() if key in allowed or
                 (key in {"scope", "evidence"} and source.get("category") == "official-law") or
                 (key == "excerpt" and source.get("category") in {"official-guidance", "official-law"})}
                for source in dossier["sources"] if source.get("official") is True
                and source.get("status") == "fetched" and source.get("excerpt")]

    def follow_up(self, params: dict) -> dict:
        inputs = ResearchMessage.model_validate(params)
        account_id = self._active_account_id()
        if isinstance(self.db, ProjectDatabase):
            self.recover_interrupted()
        with ExitStack() as lease:
            if not lease.enter_context(worker_lock(self.db, f"research:{inputs.dossier_id}")):
                raise DesignError("reply_pending", "Agent đang xử lý hồ sơ này.")
            dossier = self._enqueue_reply(inputs)
            try:
                self._start_thread(lease, self._reply, (inputs.dossier_id, account_id))
            except RuntimeError:
                self._finish_reply(inputs.dossier_id, error="Không thể bắt đầu trả lời. Hãy gửi lại câu hỏi.")
                return self.get({"dossierId": inputs.dossier_id})
            return dossier

    def _enqueue_reply(self, inputs: ResearchMessage) -> dict:
        with self._write() as conn:
            dossier = self._read(conn, inputs.dossier_id)
            if dossier["status"] != "reviewable" or not self.public_records(dossier):
                raise DesignError("no_sources", "Hồ sơ cần có nguồn chính thức đã tải để trả lời.")
            if dossier.get("replyPending"):
                raise DesignError("reply_pending", "Agent đang trả lời câu hỏi trước.")
            messages = dossier.setdefault("messages", [])
            if len(messages) >= 39:
                raise DesignError("message_limit", "Hồ sơ đã đủ 40 tin nhắn. Hãy tạo lượt tra cứu mới.")
            messages.append({"role": "user", "text": inputs.text})
            dossier["replyPending"] = True
            dossier.pop("replyError", None)
            self._save(conn, dossier, "question")
        return dossier

    def _active_account_id(self) -> str:
        status = self.chat.status() if self.chat is not None else {}
        if status.get("state") == "connected" and status.get("planUsageEnabled"):
            for item in status["accounts"]:
                if item["active"]:
                    return item["id"]
        raise DesignError("plan_unavailable", "Kết nối ChatGPT và cấp quyền dùng gói để gửi câu hỏi.")

    def _reply(self, dossier_id: str, account_id: str | None) -> None:
        try:
            dossier = self.get({"dossierId": dossier_id})
            answer = self.chat.summarize_research(self.public_records(dossier), messages=dossier["messages"],
                                                 expected_account_id=account_id)
            self._finish_reply(dossier_id, answer=answer[:4000])
        except ChatGPTError as error:
            self._finish_reply(dossier_id, error=str(error))
        except Exception:
            logging.exception("Research follow-up failed")
            self._finish_reply(dossier_id, error="Không nhận được câu trả lời. Hãy thử lại.")

    def _finish_reply(self, dossier_id: str, *, answer: str | None = None, error: str | None = None) -> None:
        with self._write() as conn:
            dossier = self._read(conn, dossier_id)
            if not dossier.get("replyPending"):
                return
            dossier["replyPending"] = False
            if answer:
                dossier["messages"].append({"role": "assistant", "text": answer})
            else:
                dossier["replyError"] = error or "ChatGPT chưa trả lời. Hãy thử lại."
            self._save(conn, dossier, "answer" if answer else "answer_failed")

    def _transition(self, dossier_id: str, action: str, **changes: object) -> None:
        with self._write() as conn:
            dossier = self._read(conn, dossier_id)
            if dossier["status"] not in ("queued", "running"):
                raise DesignError("research_stopped", "Lượt nghiên cứu đã dừng.")
            dossier.update(changes)
            self._save(conn, dossier, action)

    def _plan(self, state: Workflow) -> dict:
        self._transition(state["id"], "plan", status="running", plan=[
            "Xác định nhóm nguồn theo địa điểm và loại công trình.",
            "Kiểm tra nguồn chính thức và lưu trích đoạn có thể đối chiếu.",
            "Lập danh sách để người phụ trách rà soát điều khoản và phạm vi áp dụng.",
        ])
        return {}

    def _source_lookup(self, state: Workflow) -> dict:
        self._transition(state["id"], "collecting")
        found = collect_sources(state["site"], self.catalog)
        records = found["sources"]
        if len({record["id"] for record in records}) != len(records):
            raise ValueError("Duplicate source ID in research collection")
        allowed_fields = {"id", "title", "url", "authority", "edition", "scope", "category", "status", "official",
                          "excerpt", "fetchedAt", "sha256", "digestScope", "requestedUrl", "evidence", "detail",
                          "locator", "page", "catalogUrl"}
        sources = [{key: value for key, value in record.items() if key in allowed_fields} for record in records]
        self._transition(state["id"], "source_lookup", queries=found["queries"], sources=sources, issues=found["warnings"])
        return {}

    def _persist_reviewable(self, state: Workflow) -> dict:
        dossier = self.get({"dossierId": state["id"]})
        summary = None
        if state["use_chatgpt"]:
            records = self.public_records(dossier)
            if self.chat is not None and records:
                try:
                    self._transition(state["id"], "synthesizing")
                    if dossier.get("messages"):
                        summary = self.chat.summarize_research(records, messages=dossier["messages"],
                                                              expected_account_id=state["account_id"]).strip()[:4000] or None
                    else:
                        summary = self.chat.summarize_research(records).strip()[:4000] or None
                except ChatGPTError as error:
                    issue = {
                        "usage_unavailable": "Gói ChatGPT chưa khả dụng hoặc đã hết hạn mức. Kiểm tra mục sử dụng trong ChatGPT.",
                        "plan_unavailable": "Kết nối ChatGPT chưa cấp quyền sử dụng gói cho ứng dụng.",
                        "reauth_required": "Hãy kết nối lại tài khoản ChatGPT để lấy bản tóm tắt.",
                    }.get(error.code, "ChatGPT chưa trả được bản tóm tắt.")
                    dossier["issues"].append(issue + " Hồ sơ nguồn vẫn có thể rà soát.")
                except Exception:
                    dossier["issues"].append("Không nhận được bản tóm tắt từ ChatGPT. Hồ sơ nguồn vẫn có thể rà soát.")
            else:
                dossier["issues"].append("Chưa có kết nối ChatGPT hoặc nguồn chính thức phù hợp để tóm tắt.")
        self._transition(state["id"], "reviewable", status="reviewable", summary=summary, issues=dossier["issues"])
        return {}

    def _run(self, dossier_id: str, site: dict, use_chatgpt: bool, account_id: str | None = None) -> None:
        try:
            with tracing_context(enabled=False, parent=False):
                self.graph.invoke({"id": dossier_id, "site": site, "use_chatgpt": use_chatgpt, "account_id": account_id})
        except DesignError as error:
            if error.code != "research_stopped":
                self._fail(dossier_id)
        except Exception:
            logging.exception("Research workflow failed")
            self._fail(dossier_id)

    def _fail(self, dossier_id: str) -> None:
        with self._write() as conn:
            dossier = self._read(conn, dossier_id)
            if dossier["status"] in ("queued", "running"):
                dossier["status"] = "failed"
                dossier["issues"].append("Không thể hoàn thành lượt thu thập nguồn. Hãy kiểm tra kết nối và thử lại.")
                self._save(conn, dossier, "failed")

    def _review_source(self, conn, inputs: SourceAction) -> tuple[dict, dict]:
        dossier = self._read(conn, inputs.dossier_id)
        if dossier["version"] != inputs.expected_version:
            raise DesignError("dossier_conflict", "Hồ sơ đã thay đổi. Hãy tải lại để tiếp tục.",
                              currentVersion=dossier["version"])
        if dossier["status"] != "reviewable":
            raise DesignError("dossier_not_reviewable", "Hồ sơ chưa sẵn sàng để rà soát.")
        source = next((source for source in dossier["sources"] if source["id"] == inputs.source_id), None)
        if source is None:
            raise DesignError("unknown_source", "Không tìm thấy nguồn trong hồ sơ.")
        return dossier, source

    def review(self, params: dict) -> dict:
        inputs = ReviewResearch.model_validate(params)
        with self._write() as conn:
            dossier, source = self._review_source(conn, inputs)
            if inputs.decision == "approved" and not _has_claused_evidence(source, inputs.clause):
                raise DesignError("source_evidence_insufficient",
                                  "Cần trích đoạn từ nguồn chính thức và số điều khoản khớp với trích đoạn đã lưu.")
            revoked = source.pop("appliedAt", None)
            source["review"] = {"decision": inputs.decision, "clause": inputs.clause, "note": inputs.note,
                                "reviewedAt": _now()}
            self._save(conn, dossier, "review", {"sourceId": source["id"], **source["review"],
                                                  "previousAppliedAt": revoked})
            return dossier

    def apply(self, params: dict) -> dict:
        inputs = SourceAction.model_validate(params)
        with self._write() as conn:
            dossier, source = self._review_source(conn, inputs)
            review = source.get("review", {})
            if review.get("decision") != "approved" or not _has_claused_evidence(source, review.get("clause")):
                raise DesignError("source_not_approved", "Nguồn cần được duyệt cùng điều khoản có thể đối chiếu.")
            if "appliedAt" not in source:
                source["appliedAt"] = _now()
                self._save(conn, dossier, "apply", {"sourceId": source["id"], "clause": review["clause"],
                                                     "sourceSha256": source["sha256"]})
            return dossier
