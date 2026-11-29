"""One engineering workspace and append-only study/review history per project database."""
from contextlib import closing
from hashlib import sha256
from html import escape
import json
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from ..design_workspace import WorkspaceDesign, evaluate
from ..design_workspace_samples import an_phu
from ..models import DesignError, Model
from .c1_review import AtRevision, encoded, now, require_revision
from .database import begin, connect, initialize


SCHEMA = """
CREATE TABLE IF NOT EXISTS design_workspace_revision (
    revision INTEGER PRIMARY KEY,
    workspace_json TEXT NOT NULL
);
"""


class Read(Model):
    revision: Annotated[int, Field(ge=0)] | None = None


class Save(AtRevision):
    design: WorkspaceDesign


class Import(AtRevision):
    fixture: Literal["an-phu-hold", "an-phu-ready"]


class Decide(AtRevision):
    action: Literal["approve", "return", "accept", "decline"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Export(AtRevision):
    format: Literal["json", "html"]


PARAMS = {"get_design_workspace": Read, "preview_design_workspace": Save, "save_design_workspace": Save,
          "import_design_fixture": Import, "check_design_workspace": AtRevision, "decide_design_workspace": Decide,
          "export_design_workspace": Export}
READ = {"get_design_workspace", "preview_design_workspace", "export_design_workspace"}


def digest(obj):
    return sha256(encoded(obj).encode("utf-8")).hexdigest()


def geometry(design):
    return [design["equipment"], [[r[k] for k in ("id", "expectedFromPortId", "expectedToPortId",
             "fromPortId", "toPortId", "points", "referenceGeometryMm", "tailMm", "baseLengthM", "returnLengthM")]
             for r in design["routes"]]]


def initial(name):
    design = WorkspaceDesign.model_validate({"name": name}).model_dump(by_alias=True)
    return {"revision": 0, "designRevision": 0, "cadRevision": 0, "design": design, "check": None, "decisions": []}


def revised(old, design):
    updated = design.model_dump(by_alias=True)
    bind_reference_temperatures(updated, old["design"])
    if updated == old["design"]:
        return old
    return {**old, "designRevision": old["designRevision"] + 1, "design": updated, "decisions": [],
            "cadRevision": old["cadRevision"] + (geometry(updated) != geometry(old["design"]))}


def bind_reference_temperatures(design, previous):
    # Legacy payloads gave R per metre at the supplied operating temperature. Keep that basis across edits.
    for key in ("routes", "referenceCircuits"):
        prior = {r["id"]: r for r in previous.get(key, [])}
        for r in design.get(key, []):
            if r.get("referenceTemperatureC") is None:
                old = prior.get(r["id"], r)
                r["referenceTemperatureC"] = old.get("referenceTemperatureC")
                if r["referenceTemperatureC"] is None:
                    r["referenceTemperatureC"] = old["temperatureC"]


def snapshot(project_id, workspace, latest):
    bind_reference_temperatures(workspace["design"], workspace["design"])
    design = WorkspaceDesign.model_validate(workspace["design"])
    analysis = evaluate(design)
    check = workspace["check"]
    version = workspace["designRevision"]
    active = bool(check and check["designRevision"] == version)
    # Dependency fingerprints include the actual inputs, even if a changed input has the same rounded output.
    routes = {r["id"]: r for r in workspace["design"]["routes"]}
    ports = {p["id"]: p for eq in workspace["design"]["equipment"] for p in eq["ports"]}
    records = check["records"] if check else {}
    changes = []
    for row in analysis["results"]:
        domain = row["domain"]
        if domain in {"electrical", "erc"}:
            r = routes[row["objectId"]]
            dependency = [r, [ports[p] for p in (r["expectedFromPortId"], r["expectedToPortId"])]]
        elif domain == "thermal":
            d = workspace["design"]
            dependency = [d["frames"], d["cells"], d["thermalSource"], d["timeZone"], row.get("ruleSource")]
        else:
            dependency = row["source"]
        fingerprint = digest([row, dependency])
        prior = records.get(row["id"])
        unchanged = prior and prior["fingerprint"] == fingerprint
        if not unchanged:
            changes.append(row["id"])
        row.update(projectId=project_id, designRevision=version, cadRevision=workspace["cadRevision"],
                   fingerprint=fingerprint, checkedAt=prior["at"] if unchanged else None,
                   validity="unchanged" if unchanged else "stale" if prior else "unchecked")
    active = bool(active and not changes and set(records) == {r["id"] for r in analysis["results"]})
    if active:
        for row in analysis["results"]:
            row["validity"] = "current" if latest else "historical"
    analysis["affectedResultIds"] = changes
    analysis["checkedCount"] = len(analysis["results"]) if active else 0
    analysis["checkedSampleCount"] = analysis["sampleCount"] if active and workspace["design"]["thermalSource"] else 0
    analysis["independentlyVerifiedSampleCount"] = 0
    analysis["resultCount"] = len(analysis["results"])
    decisions = workspace["decisions"]
    ready = active and not analysis["blockers"]
    state = ({"approve": "approved", "return": "step7", "accept": "accepted", "decline": "declined"}[decisions[-1]["action"]]
             if decisions and (active or decisions[-1]["action"] == "return") else "ready" if ready else "blocked" if active else "draft")
    public_check = {k: v for k, v in check.items() if k != "records"} if check else None
    return {**workspace, "projectId": project_id, "check": public_check, "checked": active,
            "current": latest, "technicalReady": ready, "analysis": analysis, "state": state}


def export(snapshot, fmt):
    data = json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False)
    # Filename uses numbers and a digest so project-controlled identifiers cannot travel outside the export directory.
    filename = f"BESS-{digest(snapshot['projectId'])[:10]}-r{snapshot['revision']}.{fmt}"
    if fmt == "json":
        return {"filename": filename, "content": data}
    rows = []
    for result in snapshot["analysis"]["results"]:
        fields = (result["id"], result["value"], result["unit"], result["boundary"],
                  result["ruleId"], result["ruleVersion"], result["threshold"], result["status"], result["source"])
        rows.append("<tr>" + "".join(f"<td>{escape(str(v)) if v is not None else '—'}</td>" for v in fields) + "</tr>")
    title = escape(snapshot["design"]["name"])
    page = (f'<!doctype html><html lang="vi"><meta charset="utf-8"><title>{title}</title><h1>{title}</h1>'
            f'<p>{escape(snapshot["design"]["scope"])}</p><p>Revision {snapshot["revision"]} · '
            f'Design {snapshot["designRevision"]} · CAD {snapshot["cadRevision"]} · {snapshot["state"]}</p>'
            '<table border="1"><thead><tr><th>ID</th><th>Giá trị</th><th>Đơn vị</th><th>Ranh giới</th>'
            '<th>Tiêu chí</th><th>Phiên bản</th><th>Ngưỡng</th><th>Kết luận</th><th>Nguồn</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table><h2>Hồ sơ đầy đủ</h2><pre>" + escape(data) + "</pre></html>")
    return {"filename": filename, "content": page}


class DesignWorkspace:
    def __init__(self, database, project_id=None, project_name=None):
        self.database = database
        self.project_id = str(project_id or getattr(database, "project_id", None) or database.stem)
        self.name = project_name or "Thiết kế mới"
        initialize(database, SCHEMA)

    def dispatch(self, method, body, actor_id="local-editor", role="editor"):
        params = PARAMS[method].model_validate(body)
        if role not in {"viewer", "editor", "reviewer", "owner"} or not actor_id:
            raise DesignError("forbidden", "Cần thành viên đã xác thực.")
        write = method not in READ
        if write and role == "viewer":
            raise DesignError("forbidden", "Cần quyền chỉnh sửa trong dự án.")
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=write)
            head = conn.execute("SELECT revision,workspace_json FROM design_workspace_revision "
                                "ORDER BY revision DESC LIMIT 1").fetchone()
            saved = json.loads(head[1]) if head else initial(self.name)
            revision = saved["revision"]
            if isinstance(params, Read):
                selected = params.revision
                if selected is not None and selected != revision:
                    row = conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=?", (selected,)).fetchone()
                    if selected and not row:
                        raise DesignError("unknown_revision", "Không tìm thấy phiên bản đã chọn.")
                    saved = json.loads(row[0]) if row else initial(self.name)
                return snapshot(self.project_id, saved, saved["revision"] == revision)
            require_revision(params, revision)
            if isinstance(params, Export):
                return export(snapshot(self.project_id, saved, True), params.format)
            updated = saved
            if isinstance(params, Import):
                if any(saved["design"][k] for k in ("routes", "cells", "frames", "equipment", "profiles", "evidence")):
                    raise DesignError("workspace_not_empty", "Chỉ nhập bộ mẫu vào một thiết kế trống.")
                updated = revised(saved, an_phu(params.fixture))
            elif isinstance(params, Save):
                updated = revised(saved, params.design)
                if method == "preview_design_workspace":
                    return snapshot(self.project_id, updated, updated is saved) | {"preview": True}
            else:
                result = snapshot(self.project_id, saved, True)
                if isinstance(params, Decide):
                    updated = self.decide(saved, result, params, str(actor_id), role)
                elif not result["checked"]:
                    timestamp = now()
                    analysis = result["analysis"]
                    records = {r["id"]: {"fingerprint": r["fingerprint"], "at": r["checkedAt"] or timestamp}
                               for r in analysis["results"]}
                    check = {"revision": revision + 1, "designRevision": saved["designRevision"],
                             "cadRevision": saved["cadRevision"], "caseId": saved["design"]["caseId"],
                             "at": timestamp, "actorId": str(actor_id), "records": records,
                             "recheckedResultIds": analysis["affectedResultIds"]}
                    updated = {**saved, "check": check,
                               "decisions": [d for d in saved["decisions"] if d["action"] == "return"]}
            if updated is not saved:
                updated = {**updated, "revision": revision + 1}
                conn.execute("INSERT INTO design_workspace_revision VALUES (?,?)", (revision + 1, encoded(updated)))
            return snapshot(self.project_id, updated, True)

    @staticmethod
    def decide(saved, result, params, actor_id, role):
        action = params.action
        history = saved["decisions"]
        if action in {"approve", "return"}:
            if role not in {"reviewer", "owner"}:
                raise DesignError("forbidden", "Kỹ sư trưởng có quyền duyệt kỹ thuật.")
            if history:
                raise DesignError("decision_recorded", "Đã ghi quyết định. Lưu một bản sửa để trình lại.")
            if action == "approve" and not result["technicalReady"]:
                raise DesignError("review_blocked", "Chưa đủ kết quả đạt và bằng chứng cho phiên bản này.")
        else:
            if role != "owner":
                raise DesignError("forbidden", "Cần quyền chủ đầu tư để quyết định sau thẩm tra.")
            if result["state"] != "approved" or not result["technicalReady"]:
                raise DesignError("review_blocked", "Cần kỹ sư trưởng duyệt đúng phiên bản và ca tính trước.")
            if history[-1]["actorId"] == actor_id:
                raise DesignError("forbidden", "Quyết định đầu tư cần người ký khác người duyệt kỹ thuật.")
        decision = {"action": action, "note": params.note, "at": now(), "actorId": actor_id, "role": role,
                    "revision": saved["revision"] + 1, "designRevision": saved["designRevision"],
                    "cadRevision": saved["cadRevision"], "caseId": saved["design"]["caseId"],
                    "checkRevision": saved["check"]["revision"] if saved["check"] else None}
        return {**saved, "decisions": [*history, decision]}
