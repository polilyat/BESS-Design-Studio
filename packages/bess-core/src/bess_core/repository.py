import math
import sqlite3
from contextlib import closing
from hashlib import sha256
from uuid import uuid4

from .checks import RULE_VERSION, anchors_match, evaluate
from .models import ApplyParams, DesignError, Fixture, Issue, PreviewParams, PreviewRouteParams, Reroute, SetEndpoint, Snapshot
from .site_rules import SiteRules
from .storage.database import Connection, Database, begin, connect, initialize


SCHEMA = """
CREATE TABLE IF NOT EXISTS revision (
    id TEXT PRIMARY KEY,
    number INTEGER NOT NULL UNIQUE,
    parent_id TEXT REFERENCES revision(id),
    design_json TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    checks_version INTEGER NOT NULL,
    evidence_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS study (
    id TEXT PRIMARY KEY,
    head_id TEXT NOT NULL REFERENCES revision(id)
);
CREATE TABLE IF NOT EXISTS receipt (
    id TEXT PRIMARY KEY,
    request_json TEXT NOT NULL,
    revision_id TEXT NOT NULL REFERENCES revision(id)
);
CREATE TABLE IF NOT EXISTS audit (
    sequence INTEGER PRIMARY KEY,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    request_id TEXT NOT NULL,
    request_json TEXT NOT NULL,
    active_revision_id TEXT NOT NULL REFERENCES revision(id),
    applied_revision_id TEXT REFERENCES revision(id),
    outcome TEXT NOT NULL
);
"""


def validate_fixture(fixture: Fixture) -> None:
    ids = [obj.id for obj in (*fixture.parts, *fixture.ports, *fixture.connections, *fixture.routes)]
    if len(set(ids)) != len(ids):
        raise ValueError("Fixture object IDs must be unique")
    parents = {part.id: part.parent_id for part in fixture.parts}
    for part_id in parents:
        seen = {part_id}
        parent = parents[part_id]
        while parent is not None:
            if parent in seen or parent not in parents:
                raise ValueError(f"Part {part_id} has an invalid parent chain")
            seen.add(parent)
            parent = parents[parent]
    for port in fixture.ports:
        if port.part_id not in parents:
            raise ValueError(f"Port {port.id} references an unknown part")
    port_ids = {port.id for port in fixture.ports}
    for connection in fixture.connections:
        endpoints = (connection.from_port_id, connection.to_port_id)
        if any(port is not None and port not in port_ids for port in endpoints):
            raise ValueError(f"Connection {connection.id} references an unknown port")
    connection_ids = {connection.id for connection in fixture.connections}
    for route in fixture.routes:
        if route.connection_id not in connection_ids:
            raise ValueError(f"Route {route.id} references an unknown connection")


def apply_operation(fixture: Fixture, operation: Reroute | SetEndpoint) -> None:
    ports = {port.id: port for port in fixture.ports}
    connections = {connection.id: connection for connection in fixture.connections}
    if isinstance(operation, SetEndpoint):
        connection = connections.get(operation.connection_id)
        if connection is None:
            raise DesignError("unknown_connection", "Không tìm thấy kết nối.")
        if operation.port_id is not None and operation.port_id not in ports:
            raise DesignError("unknown_port", "Không tìm thấy cổng.")
        if operation.end == "from":
            connection.from_port_id = operation.port_id
        else:
            connection.to_port_id = operation.port_id
        return

    route = next((route for route in fixture.routes if route.id == operation.route_id), None)
    if route is None:
        raise DesignError("unknown_route", "Không tìm thấy tuyến cáp.")
    route.points = operation.waypoints
    connection = connections[route.connection_id]
    if not anchors_match(route, ports.get(connection.from_port_id), ports.get(connection.to_port_id)):
        raise DesignError("route_anchor_mismatch", "Hai điểm đầu và cuối phải khớp với hai cổng của kết nối.")
    length = sum(math.dist(a, b) for a, b in zip(route.points, route.points[1:]))
    if not math.isfinite(length) or length <= 0:
        raise DesignError("invalid_route", "Chiều dài tuyến phải hữu hạn và lớn hơn 0.")


class Repository:
    def __init__(self, path: Database, seed: Fixture, site_rules: SiteRules | None = None) -> None:
        self.path = path
        self.study_id = seed.study_id
        self.site_rules = site_rules
        validate_fixture(seed)
        initialize(self.path, SCHEMA)
        with closing(self._connect()) as conn:
            begin(conn, write=True)
            existing_study = conn.execute("SELECT id FROM study").fetchone()
            if existing_study is None:
                revision_id = self._insert_revision(conn, seed, 0, None)
                conn.execute("INSERT INTO study VALUES (?, ?)", (self.study_id, revision_id))
            elif existing_study["id"] != self.study_id:
                raise ValueError("Database belongs to a different study")
            conn.commit()

    def _connect(self) -> Connection:
        return connect(self.path, mapping=True, autocommit=True)

    def _head(self, conn: Connection):
        return conn.execute(
            "SELECT revision.* FROM revision JOIN study ON study.head_id = revision.id WHERE study.id = ?",
            (self.study_id,),
        ).fetchone()

    @staticmethod
    def _insert_revision(conn: Connection, design: Fixture, number: int, parent: str | None) -> str:
        revision_id = uuid4().hex
        design_json = design.model_dump_json(by_alias=True)
        fingerprint = sha256(design_json.encode()).hexdigest()
        evidence_json = evaluate(design, revision_id, number).model_dump_json(by_alias=True)
        conn.execute("INSERT INTO revision VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (revision_id, number, parent, design_json, fingerprint, RULE_VERSION, evidence_json))
        return revision_id

    @staticmethod
    def _require_revision(head: sqlite3.Row, expected: str) -> None:
        if head["id"] != expected:
            raise DesignError("revision_conflict", "Thiết kế đã thay đổi. Hãy tải lại phiên bản hiện tại.",
                              currentRevisionId=head["id"])

    def get_study(self) -> Snapshot:
        with closing(self._connect()) as conn:
            begin(conn)
            return self._with_site_rules(conn, self._read_evidence(self._head(conn)))

    def get_revision(self, revision_id: str) -> Snapshot:
        with closing(self._connect()) as conn:
            begin(conn)
            head = self._head(conn)
            if head["id"] == revision_id:
                return self._with_site_rules(conn, self._read_evidence(head))
            row = conn.execute("SELECT * FROM revision WHERE id = ?", (revision_id,)).fetchone()
            if row is None:
                raise DesignError("unknown_revision", "Không tìm thấy phiên bản thiết kế.")
            # Historical rows preserve design evidence. Site rules are evaluated against the live dossier.
            return self._read_evidence(row)

    def revise(self, conn: Connection, design: Fixture, *, expected: str, request_id: str,
               request_json: str) -> str:
        """Add a full design revision inside a caller-owned write transaction."""
        validate_fixture(design)
        if design.study_id != self.study_id:
            raise ValueError("Design belongs to a different study")
        head = self._head(conn)
        self._require_revision(head, expected)
        revision_id = self._insert_revision(conn, design, head["number"] + 1, head["id"])
        conn.execute("UPDATE study SET head_id = ? WHERE id = ?", (revision_id, self.study_id))
        self._audit(conn, request_id, request_json, head["id"], revision_id, "applied")
        return revision_id

    @staticmethod
    def _require_context(context: dict | None, expected: str | None) -> None:
        if expected is not None and (context is None or context["contextVersion"] != expected):
            raise DesignError("rule_context_conflict", "Quy tắc theo địa điểm đã thay đổi. Hãy kiểm tra lại bản xem trước.",
                              currentContextVersion=context["contextVersion"] if context else None)

    def _with_site_rules(self, conn: Connection, snapshot: Snapshot, expected: str | None = None) -> Snapshot:
        if self.site_rules is not None:
            context = self.site_rules.context(snapshot, conn=conn)
            self._require_context(context, expected)
            snapshot.site_rule_context = context
            snapshot.issues.extend(Issue.model_validate(issue) for issue in self.site_rules.evaluate(snapshot, context))
        return snapshot

    @staticmethod
    def _read_evidence(head: sqlite3.Row) -> Snapshot:
        design = Fixture.model_validate_json(head["design_json"])
        persisted = Snapshot.model_validate_json(head["evidence_json"])
        looks_current = (
            head["checks_version"] == RULE_VERSION
            and head["input_sha256"] == sha256(head["design_json"].encode()).hexdigest()
            and persisted.study_id == design.study_id
            and persisted.revision_id == head["id"]
            and persisted.revision_number == head["number"]
        )
        stored_routes = {route.id: route for route in persisted.routes} if looks_current else {}
        return evaluate(design, head["id"], head["number"], stored_routes=stored_routes)

    def preview(self, params: PreviewParams) -> Snapshot:
        with closing(self._connect()) as conn:
            begin(conn)
            head = self._head(conn)
            self._require_revision(head, params.expected_revision_id)
            design = Fixture.model_validate_json(head["design_json"])
            if isinstance(params, PreviewRouteParams):
                operation = Reroute(kind="reroute", routeId=params.route_id, waypoints=params.waypoints)
            else:
                operation = params.operation
            apply_operation(design, operation)
            return self._with_site_rules(conn, evaluate(design, head["id"], head["number"]),
                                         params.expected_context_version)

    @staticmethod
    def _audit(conn: Connection, request_id: str, request_json: str,
               head_id: str, applied_id: str | None, outcome: str) -> None:
        conn.execute("INSERT INTO audit(request_id, request_json, active_revision_id, applied_revision_id, outcome) "
                     "VALUES (?, ?, ?, ?, ?)", (request_id, request_json, head_id, applied_id, outcome))

    def apply(self, params: ApplyParams) -> tuple[str, Snapshot]:
        # Keep receipts from versions before site rules replayable.
        exclude = {"expected_context_version"} if params.expected_context_version is None else None
        request_json = params.model_dump_json(by_alias=True, exclude=exclude)
        with closing(self._connect()) as conn:
            begin(conn, write=True)
            head = self._head(conn)
            try:
                receipt = conn.execute("SELECT * FROM receipt WHERE id = ?", (params.request_id,)).fetchone()
                if receipt is not None:
                    if receipt["request_json"] != request_json:
                        raise DesignError("request_conflict", "Mã yêu cầu đã được dùng cho nội dung khác.")
                    return receipt["revision_id"], self._with_site_rules(conn, self._read_evidence(head))
                self._require_revision(head, params.expected_revision_id)
                if params.expected_context_version is not None and self.site_rules is not None:
                    self._require_context(self.site_rules.context(conn=conn), params.expected_context_version)
                design = Fixture.model_validate_json(head["design_json"])
                apply_operation(design, params.operation)
            except DesignError as error:
                self._audit(conn, params.request_id, request_json, head["id"], None, error.code)
                conn.commit()
                raise

            revision_id = self._insert_revision(conn, design, head["number"] + 1, head["id"])
            conn.execute("UPDATE study SET head_id = ? WHERE id = ?", (revision_id, self.study_id))
            conn.execute("INSERT INTO receipt VALUES (?, ?, ?)", (params.request_id, request_json, revision_id))
            self._audit(conn, params.request_id, request_json, head["id"], revision_id, "applied")
            active = self._with_site_rules(conn, self._read_evidence(self._head(conn)))
            conn.commit()
            return revision_id, active
