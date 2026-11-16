"""Project evidence policy for a reviewed fire-safety appraisal source."""

import json
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256

from .models import DesignError, Fixture, Identifier, Model, Snapshot
from .research import _has_claused_evidence, _normalize
from .research_sources import AMENDMENT_PAGE, AMENDMENT_PDF, AMENDMENT_SHA256
from .storage.database import Connection, Database, begin, connect, initialize


RULE_ID = "site.pccc-design-packet"
RULE_LABEL = "Hồ sơ phối hợp thẩm định thiết kế PCCC"
RULE_VERSION = 1
SOURCE_ID = "vn-pccc-decree-amendment"
SOURCE_TITLE = "Nghị định 105/2025/NĐ-CP, sửa đổi bởi Nghị định 347/2026/NĐ-CP"
AUTHORITY = "Chính phủ Việt Nam"
CLAUSE = "Điều 11"
VIETNAM_NAMES = {"vn", "vnm", "vietnam", "viet nam", "việt nam", "cộng hòa xã hội chủ nghĩa việt nam"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS site_rule_settings (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    dossier_id TEXT,
    enabled_binding TEXT,
    generation INTEGER NOT NULL DEFAULT 0
);
INSERT INTO site_rule_settings (singleton) VALUES (1) ON CONFLICT(singleton) DO NOTHING;
CREATE TABLE IF NOT EXISTS site_rule_packet (
    dossier_id TEXT NOT NULL,
    binding TEXT NOT NULL,
    study_id TEXT NOT NULL,
    revision_id TEXT NOT NULL,
    geometry_hash TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (dossier_id, binding, study_id)
);
CREATE TABLE IF NOT EXISTS site_rule_audit (
    sequence INTEGER PRIMARY KEY,
    action TEXT NOT NULL,
    dossier_id TEXT,
    rule_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    detail_json TEXT NOT NULL
);
"""


class ContextChange(Model):
    expected_context_version: Identifier


class DossierChange(ContextChange):
    dossier_id: Identifier | None


class RuleChange(ContextChange):
    rule_id: Identifier
    enabled: bool


class RecordPacket(ContextChange):
    rule_id: Identifier
    expected_revision_id: Identifier


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(value: object) -> str:
    return sha256(_dump(value).encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _geometry_hash(design: Snapshot | Fixture) -> str:
    def xyz(values: list[float]) -> list[float]:
        return [0.0 if value == 0 else value for value in values]

    return _hash({
        "studyId": design.study_id,
        "parts": [(part.id, part.kind, xyz(part.position), xyz(part.size), part.parent_id)
                  for part in sorted(design.parts, key=lambda part: part.id)],
        "ports": [(port.id, port.part_id, port.domain, port.polarity, xyz(port.position))
                  for port in sorted(design.ports, key=lambda port: port.id)],
        "connections": [(connection.id, connection.domain, connection.from_port_id, connection.to_port_id)
                        for connection in sorted(design.connections, key=lambda connection: connection.id)],
        "routes": [(route.id, route.connection_id, [xyz(point) for point in route.points])
                   for route in sorted(design.routes, key=lambda route: route.id)],
    })


def _approved_binding(dossier: dict | None) -> str | None:
    if (dossier is None or dossier["status"] != "reviewable"
            or _normalize(dossier["site"]["country"]) not in VIETNAM_NAMES):
        return None
    for source in dossier["sources"]:
        if source["id"] != SOURCE_ID:
            continue
        review = source.get("review") or {}
        clause = review.get("clause")
        if (review.get("decision") == "approved" and review.get("reviewedAt") and source.get("appliedAt")
                and clause and _normalize(clause) == _normalize(CLAUSE)
                and source.get("url") == AMENDMENT_PDF and source.get("sha256") == AMENDMENT_SHA256
                and source.get("digestScope") == "response-body" and source.get("page") == AMENDMENT_PAGE
                and _has_claused_evidence(source, clause)):
            return _hash([dossier["id"], dossier["site"], RULE_ID, RULE_VERSION, AMENDMENT_SHA256,
                          source["excerpt"], review["reviewedAt"], source["appliedAt"]])
    return None


class SiteRules:
    def __init__(self, db: Database) -> None:
        self.db = db
        initialize(db, SCHEMA)

    def _connect(self) -> Connection:
        return connect(self.db, autocommit=True)

    @contextmanager
    def _transaction(self, *, write: bool = False):
        with closing(self._connect()) as conn, conn:
            begin(conn, write=write)
            yield conn

    @staticmethod
    def _dossier(conn: Connection, dossier_id: str | None) -> dict | None:
        if dossier_id is None:
            return None
        row = conn.execute("SELECT dossier_json FROM research_dossier WHERE id = ?", (dossier_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def _context(self, conn: Connection, snapshot: Snapshot | None) -> tuple[dict, str | None]:
        dossier_id, enabled, generation = conn.execute(
            "SELECT dossier_id, enabled_binding, generation FROM site_rule_settings WHERE singleton = 1"
        ).fetchone()
        dossier = self._dossier(conn, dossier_id)
        version = dossier["version"] if dossier else None
        binding = _approved_binding(dossier)
        rule = {"id": RULE_ID, "label": RULE_LABEL, "sourceId": SOURCE_ID, "clause": CLAUSE,
                "sourceTitle": SOURCE_TITLE, "sourceUrl": AMENDMENT_PDF, "authority": AUTHORITY,
                "sourcePage": AMENDMENT_PAGE, "ruleVersion": RULE_VERSION}
        if binding is None:
            rule.update(state="suspended", reason="Chọn hồ sơ đã duyệt và ghi nhận Điều 11 từ bản PDF chính thức.")
        elif enabled is None:
            rule.update(state="available")
        elif enabled != binding:
            rule.update(state="available", reason="Bằng chứng áp dụng đã đổi. Bật lại quy tắc sau khi kiểm tra hồ sơ.")
        else:
            rule.update(state="active")
        if snapshot is not None and rule["state"] == "active":
            packet = conn.execute(
                "SELECT geometry_hash, revision_id FROM site_rule_packet WHERE dossier_id = ? AND binding = ? AND study_id = ?",
                (dossier_id, binding, snapshot.study_id),
            ).fetchone()
            rule["packetState"] = ("missing" if packet is None else
                                   "current" if packet[0] == _geometry_hash(snapshot) else "stale")
            rule["packetRevisionId"] = packet[1] if packet else None
        token = _hash([generation, dossier_id, version, enabled, binding, RULE_VERSION])
        return {"dossierId": dossier_id, "dossierVersion": version, "site": dossier["site"] if dossier else None,
                "contextVersion": token, "rules": [rule]}, binding

    def context(self, snapshot: Snapshot | None = None, *, conn: Connection | None = None) -> dict:
        if conn is not None:
            return self._context(conn, snapshot)[0]
        with self._transaction() as own_connection:
            return self._context(own_connection, snapshot)[0]

    @staticmethod
    def _require_context(context: dict, expected: str) -> None:
        if context["contextVersion"] != expected:
            raise DesignError("context_conflict", "Hồ sơ áp dụng đã đổi. Hãy tải lại quy tắc địa điểm.",
                              currentContextVersion=context["contextVersion"])

    @staticmethod
    def _require_rule(rule_id: str) -> None:
        if rule_id != RULE_ID:
            raise DesignError("unknown_site_rule", "Không tìm thấy quy tắc địa điểm.")

    @staticmethod
    def _changed(conn: Connection, action: str, dossier_id: str | None, detail: dict) -> None:
        conn.execute("UPDATE site_rule_settings SET generation = generation + 1 WHERE singleton = 1")
        conn.execute("INSERT INTO site_rule_audit(action, dossier_id, rule_id, recorded_at, detail_json) VALUES (?, ?, ?, ?, ?)",
                     (action, dossier_id, RULE_ID, _now(), _dump(detail)))

    def set_dossier(self, params: dict) -> dict:
        inputs = DossierChange.model_validate(params)
        with self._transaction(write=True) as conn:
            current = self.context(conn=conn)
            self._require_context(current, inputs.expected_context_version)
            if current["dossierId"] == inputs.dossier_id:
                return current
            if inputs.dossier_id is not None:
                dossier = self._dossier(conn, inputs.dossier_id)
                if dossier is None or dossier["status"] != "reviewable":
                    raise DesignError("invalid_site_dossier", "Chỉ liên kết hồ sơ đã thu thập và sẵn sàng rà soát.")
            conn.execute("UPDATE site_rule_settings SET dossier_id = ?, enabled_binding = NULL WHERE singleton = 1",
                         (inputs.dossier_id,))
            self._changed(conn, "bind_dossier", inputs.dossier_id, {"previousDossierId": current["dossierId"]})
            return self.context(conn=conn)

    def set_enabled(self, params: dict) -> dict:
        inputs = RuleChange.model_validate(params)
        self._require_rule(inputs.rule_id)
        with self._transaction(write=True) as conn:
            current, binding = self._context(conn, None)
            self._require_context(current, inputs.expected_context_version)
            if inputs.enabled and binding is None:
                raise DesignError("site_rule_ineligible", "Cần duyệt và ghi nhận điều khoản cùng nguồn chính thức phù hợp.")
            next_binding = binding if inputs.enabled else None
            conn.execute("UPDATE site_rule_settings SET enabled_binding = ? WHERE singleton = 1", (next_binding,))
            self._changed(conn, "enable" if inputs.enabled else "disable", current["dossierId"],
                          {"dossierVersion": current["dossierVersion"], "binding": next_binding})
            return self.context(conn=conn)

    def record_packet(self, params: dict, snapshot: Snapshot) -> dict:
        inputs = RecordPacket.model_validate(params)
        self._require_rule(inputs.rule_id)
        with self._transaction(write=True) as conn:
            current, binding = self._context(conn, snapshot)
            self._require_context(current, inputs.expected_context_version)
            if current["rules"][0]["state"] != "active":
                raise DesignError("site_rule_inactive", "Hãy bật quy tắc trước khi ghi hồ sơ mẫu.")
            head = conn.execute("SELECT revision.id, revision.design_json FROM study "
                                "JOIN revision ON revision.id = study.head_id WHERE study.id = ?",
                                (snapshot.study_id,)).fetchone()
            if head is None or inputs.expected_revision_id != head[0] or snapshot.revision_id != head[0]:
                raise DesignError("revision_conflict", "Phiên bản đã đổi. Hãy tải lại trước khi ghi hồ sơ mẫu.",
                                  currentRevisionId=head[0] if head else None)
            packet_hash = _geometry_hash(snapshot)
            if packet_hash != _geometry_hash(Fixture.model_validate_json(head[1])):
                raise DesignError("site_rule_draft_packet", "Lưu phương án trước khi ghi hồ sơ mẫu.")
            conn.execute("INSERT INTO site_rule_packet VALUES (?, ?, ?, ?, ?, ?) "
                         "ON CONFLICT(dossier_id, binding, study_id) DO UPDATE SET "
                         "revision_id=excluded.revision_id, geometry_hash=excluded.geometry_hash, recorded_at=excluded.recorded_at",
                         (current["dossierId"], binding, snapshot.study_id, snapshot.revision_id, packet_hash, _now()))
            self._changed(conn, "record_demo_packet", current["dossierId"],
                          {"studyId": snapshot.study_id, "revisionId": snapshot.revision_id,
                           "dossierVersion": current["dossierVersion"], "geometryHash": packet_hash,
                           "binding": binding, "evidenceKind": "synthetic-demo"})
            return self.context(snapshot, conn=conn)

    def evaluate(self, snapshot: Snapshot, context: dict) -> list[dict]:
        rule = context["rules"][0]
        if rule["state"] != "active" or rule.get("packetState") == "current":
            return []
        entity = next((part.id for part in snapshot.parts if part.kind == "container"), snapshot.study_id)
        message = ("Hồ sơ mẫu đã ghi cho bố trí trước. Ghi hồ sơ mới cho phương án hiện tại."
                   if rule.get("packetState") == "stale" else "Chưa ghi hồ sơ mẫu cho phương án hiện tại.")
        return [{
            "id": RULE_ID, "ruleId": RULE_ID, "severity": "warning", "entityId": entity,
            "message": message, "revisionId": snapshot.revision_id, "verdict": "insufficient",
            "source": f"{CLAUSE} Nghị định 105/2025/NĐ-CP, sửa đổi bởi Điều 15 Nghị định 347/2026/NĐ-CP · theo dõi hồ sơ mẫu",
            "regulation": {"sourceTitle": SOURCE_TITLE, "sourceUrl": AMENDMENT_PDF, "sourceId": SOURCE_ID,
                           "authority": AUTHORITY, "sourcePage": AMENDMENT_PAGE, "clause": CLAUSE,
                           "dossierId": context["dossierId"], "dossierVersion": context["dossierVersion"],
                           "ruleVersion": RULE_VERSION},
        }]
