"""Persist one revisioned C1 review per engineering workspace."""

from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from ..c1_route import C1_DEFAULTS, evaluate_c1, export_c1_dxf, export_c1_report
from ..models import DesignError, Model
from .database import begin, connect, initialize
from .postgres import ProjectConnection


SCHEMA = """
CREATE TABLE IF NOT EXISTS c1_review_revision (
    revision INTEGER PRIMARY KEY,
    design_json TEXT NOT NULL,
    check_json TEXT,
    decision_json TEXT
);
"""

SurveyValue = Annotated[str, StringConstraints(strip_whitespace=True, max_length=260)]


class Survey(Model):
    site: SurveyValue = ""
    service: SurveyValue = ""
    demand: SurveyValue = ""
    layout: SurveyValue = ""
    equipment: SurveyValue = ""
    pe: SurveyValue = ""
    ambient: SurveyValue = ""


class Cad(Model):
    route_frame: Literal["c1-local-mm-v1"] = C1_DEFAULTS["routeFrame"]
    rack_offset: Annotated[int, Field(ge=-400, le=850)] = C1_DEFAULTS["rackOffset"]
    module_offset: Annotated[int, Field(ge=-250, le=250)] = C1_DEFAULTS["moduleOffset"]
    p1_y: Annotated[int, Field(alias="p1Y", ge=1250, le=2378)] = C1_DEFAULTS["p1Y"]
    p2_y: Annotated[int, Field(alias="p2Y", ge=1250, le=2378)] = C1_DEFAULTS["p2Y"]
    target_port: Literal["pcs-01-dc-plus", "pcs-01-dc-minus", ""] = C1_DEFAULTS["targetPort"]
    wall_opening: bool = C1_DEFAULTS["wallOpening"]


class AtRevision(Model):
    expected_revision: Annotated[int, Field(ge=0)]


class Save(AtRevision):
    cad: Cad
    current_a: Annotated[float, Field(ge=0.01, le=10000, allow_inf_nan=False)]
    thermal_profile: Literal["strict", "wide"]
    survey: Survey

    def design(self):
        return self.model_dump(by_alias=True, exclude={"expected_revision"})


class Decision(Model):
    decision: Literal["approve", "hold"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Decide(AtRevision, Decision):
    expected_decision: Decision | None = None


class Export(AtRevision):
    format: Literal["dxf", "html"]


PARAMS = {
    "get_c1_review": Model,
    "preview_c1_review": Save,
    "save_c1_review": Save,
    "check_c1_review": AtRevision,
    "decide_c1_review": Decide,
    "export_c1_review": Export,
}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(design, analysis):
    return sha256(encoded([design, analysis]).encode("utf-8")).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def defaults():
    return {"cad": dict(C1_DEFAULTS), "currentA": 20.0, "thermalProfile": "strict", "survey": Survey().model_dump()}


def check_public(check):
    return {key: check[key] for key in ("revision", "at", "reviewerId")} if check else None


def snapshot(revision, design, analysis, check, decision):
    key = fingerprint(design, analysis)
    checked = check is not None and check["revision"] == revision and check["fingerprint"] == key
    approved = decision and decision["decision"] == "approve"
    current_decision = decision if not approved or (checked and decision["checkAt"] == check["at"]) else None
    survey_ready = all(design["survey"].get(key) for key in ("site", "service", "demand", "layout", "equipment"))
    return {
        "revision": revision, **design, "analysis": analysis, "checked": checked,
        "check": check_public(check) if checked else None, "decision": current_decision,
        "conceptReady": bool(checked and survey_ready and analysis["conceptEligible"]),
        "technicalReady": False,
    }


def analysis_for(design):
    return evaluate_c1(design["cad"], design["currentA"], design["thermalProfile"])


def require_revision(params, revision):
    if params.expected_revision != revision:
        raise DesignError("revision_conflict", "Bản CAD đã thay đổi. Tải bản lưu mới để tiếp tục.", actualRevision=revision)


class C1Review:
    def __init__(self, database):
        self.database = database
        self.study_id = str(getattr(database, "project_id", "40HC-C1"))
        initialize(database, SCHEMA)

    @staticmethod
    def preview(database, body):
        params = Save.model_validate(body)
        with closing(connect(database)) as conn, conn:
            begin(conn)
            # A new server project can be previewed before any engineering tables are provisioned.
            has_review = not isinstance(conn, ProjectConnection) or conn.execute(
                "SELECT to_regclass(?)", (f"{conn.schema}.c1_review_revision",)
            ).fetchone()[0] is not None
            revision = conn.execute("SELECT COALESCE(MAX(revision), 0) FROM c1_review_revision").fetchone()[0] if has_review else 0
            require_revision(params, revision)
        draft = params.design()
        return snapshot(revision, draft, analysis_for(draft), None, None)

    def dispatch(self, method, body, reviewer_id=None):
        if method == "preview_c1_review":
            return self.preview(self.database, body)
        params = PARAMS[method].model_validate(body)
        write = method in {"save_c1_review", "check_c1_review", "decide_c1_review"}
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=write)
            row = conn.execute("SELECT revision,design_json,check_json,decision_json FROM c1_review_revision "
                               "ORDER BY revision DESC LIMIT 1").fetchone()
            revision = row[0] if row else 0
            design = json.loads(row[1]) if row else defaults()
            check = json.loads(row[2]) if row and row[2] else None
            decision = json.loads(row[3]) if row and row[3] else None
            if isinstance(params, AtRevision):
                require_revision(params, revision)

            if isinstance(params, Save):
                saved = params.design()
                if saved != design:
                    revision += 1
                    analysis = analysis_for(saved)
                    conn.execute("INSERT INTO c1_review_revision (revision,design_json) VALUES (?,?)", (revision, encoded(saved)))
                    return snapshot(revision, saved, analysis, None, None)

            analysis = analysis_for(design)
            result = snapshot(revision, design, analysis, check, decision)
            if method == "check_c1_review" and not result["checked"]:
                check = {"revision": revision, "at": now(), "reviewerId": reviewer_id,
                         "fingerprint": fingerprint(design, analysis)}
                conn.execute("INSERT INTO c1_review_revision (revision,design_json,check_json) VALUES (?,?,?) "
                             "ON CONFLICT (revision) DO UPDATE SET check_json=excluded.check_json",
                             (revision, encoded(design), encoded(check)))
                result = snapshot(revision, design, analysis, check, decision)
            if isinstance(params, Decide):
                result = self.decide(conn, params, result, reviewer_id)
            if isinstance(params, Export):
                if params.format == "dxf":
                    content = export_c1_dxf(analysis, revision, self.study_id)
                    name = f"{self.study_id}-dc-route-01-r{revision}.dxf"
                else:
                    content = export_c1_report(analysis, revision, self.study_id, review=result)
                    name = f"BESS-{self.study_id}-r{revision}.html"
                return {"filename": name, "content": content}
            return result

    @staticmethod
    def decide(conn, params, result, reviewer_id):
        if params.decision == "approve" and not result["conceptReady"]:
            raise DesignError("c1_concept_blocked", "Cần đủ khảo sát và kết quả đạt của bản đang lưu để duyệt concept.")
        previous = result["decision"]
        proposed = params.model_dump(include={"decision", "note"})
        prior = {key: previous[key] for key in proposed} if previous else None
        if prior == proposed and previous["reviewerId"] == reviewer_id:
            return result
        expected = params.expected_decision.model_dump() if params.expected_decision is not None else None
        revision = result["revision"]
        if expected != prior:
            raise DesignError("revision_conflict", "Quyết định đã thay đổi. Tải bản lưu để xem quyết định trước khi ghi đè.",
                              actualRevision=revision)
        decision = {**proposed, "reviewerId": reviewer_id, "at": now(), "revision": revision,
                    "checkAt": result["check"]["at"] if result["check"] else None}
        design = {key: result[key] for key in ("cad", "currentA", "thermalProfile", "survey")}
        conn.execute("INSERT INTO c1_review_revision (revision,design_json,decision_json) VALUES (?,?,?) "
                     "ON CONFLICT (revision) DO UPDATE SET decision_json=excluded.decision_json",
                     (revision, encoded(design), encoded(decision)))
        return {**result, "decision": decision}
