"""One engineering workspace and append-only study/review history per project database."""
from contextlib import closing
from hashlib import sha256
import hmac
import json
from secrets import token_bytes
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from ..design_workspace import Dimension, Key, WorkspaceDesign, evaluate, route_values
from ..design_workspace_dxf import export_workspace_dxf
from ..design_workspace_report import report
from ..design_workspace_samples import an_phu
from ..design_result_study import STUDIES, demonstration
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

    @model_validator(mode="after")
    def valid_time_axis(self):
        if problems := self.design.time_axis_errors():
            raise ValueError(" ".join(problems))
        return self


class Import(AtRevision):
    fixture: Literal["an-phu-hold", "an-phu-ready", "results-ab", "results-ab-incomplete"]


class Decide(AtRevision):
    action: Literal["approve", "return", "accept", "decline"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Export(AtRevision):
    format: Literal["json", "html", "dxf"]


class WaypointTarget(AtRevision):
    route_id: Key
    waypoint_index: Annotated[int, Field(ge=0)]


class WaypointProposal(WaypointTarget):
    x_mm: Dimension
    y_mm: Dimension


class ConfirmWaypointProposal(WaypointProposal):
    token: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class RecordWaypointInput(WaypointTarget):
    missing_dimensions: list[Literal["xMm", "yMm"]] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def distinct_dimensions(self):
        if len(set(self.missing_dimensions)) != len(self.missing_dimensions):
            raise ValueError("Các trục cần bổ sung phải khác nhau.")
        return self


ASSISTANT_PREVIEW = "preview_design_assistant_waypoint"
# Pending proposals expire when the serving process restarts.
_ASSISTANT_KEY = token_bytes(32)

PARAMS = {"get_design_workspace": Read, "preview_design_workspace": Save, "save_design_workspace": Save,
          "import_design_fixture": Import, "check_design_workspace": AtRevision, "decide_design_workspace": Decide,
          "export_design_workspace": Export, ASSISTANT_PREVIEW: WaypointProposal,
          "confirm_design_assistant_waypoint": ConfirmWaypointProposal,
          "record_design_assistant_waypoint_input": RecordWaypointInput}
READ = {"get_design_workspace", "preview_design_workspace", "export_design_workspace"}


def digest(obj):
    return sha256(encoded(obj).encode("utf-8")).hexdigest()


def geometry(design):
    return [design["equipment"], [[r[k] for k in ("id", "expectedFromPortId", "expectedToPortId",
             "fromPortId", "toPortId", "points", "referenceGeometryMm", "tailMm", "baseLengthM", "returnLengthM")]
             for r in design["routes"]]]


def initial(name):
    design = WorkspaceDesign.model_validate({"name": name}).model_dump(by_alias=True)
    return {"revision": 0, "designRevision": 0, "cadRevision": 0, "design": design, "check": None,
            "thermalBasisVersion": 2, "thermalBasis": None, "thermalSourceBoundary": None,
            "decisions": [], "assistantHistory": []}


def connected_polyline(route, ports):
    vertices = [ports[route.expected_from_port_id], *route.points, ports[route.expected_to_port_id]]
    path = []
    for vertex in vertices:
        point = (vertex.x_mm, vertex.y_mm)
        if path and path[-1] == point:
            continue
        if len(path) >= 2:
            a, b = path[-2:]
            ux, uy = b[0] - a[0], b[1] - a[1]
            vx, vy = point[0] - b[0], point[1] - b[1]
            # Subdivision of a straight segment does not change its physical path. Keep reversals.
            if ux * vy == uy * vx and ux * vx + uy * vy > 0:
                path.pop()
        path.append(point)
    return path


def thermal_basis(design):
    """Identify the modeled operating point and intended connected CAD geometry for supplied cell frames."""
    model = WorkspaceDesign.model_validate(design)
    ports = {p.id: p for eq in model.equipment for p in eq.ports}
    circuits = []
    for route in sorted(model.routes, key=lambda r: r.id):
        # B0 frames can be for the intended connected design. ERC separately gates the actual endpoints.
        connected = route.model_copy(update={"from_port_id": route.expected_from_port_id, "to_port_id": route.expected_to_port_id})
        values = route_values(connected, ports)
        circuits.append([route.id, route.expected_from_port_id, route.expected_to_port_id,
                         connected_polyline(route, ports), route.current_a, route.temperature_c,
                         values["lengthM"], values["returnLengthM"], values["resistanceMilliohm"], route.boundary])
    used_ports = {p for r in model.routes for p in (r.expected_from_port_id, r.expected_to_port_id)}
    inputs = [model.case_id, model.time_zone, sorted((p, ports[p].x_mm, ports[p].y_mm) for p in used_ports),
              sorted((c.id, c.group_id) for c in model.cells), circuits]
    if model.design_basis and (conditions := model.design_basis.calculation_conditions()):
        inputs.append(conditions)
    return digest(inputs)


def supplied_frames(design):
    return (design["thermalSource"], design["frames"])


def restore_basis(conn, workspace):
    has_basis = workspace.get("thermalBasisVersion") == 2
    if has_basis and "thermalSourceBoundary" in workspace:
        return
    design = workspace["design"]
    first = design
    # Recover the source measurement boundary from its introduction, even on an already checked design.
    for (payload,) in conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision<=? ORDER BY revision DESC",
                                   (workspace["revision"],)):
        candidate = json.loads(payload)["design"]
        if supplied_frames(candidate) != supplied_frames(design):
            break
        first = candidate
    workspace["thermalSourceBoundary"] = WorkspaceDesign.model_validate(first).thermal_boundary if design["frames"] else None
    if not has_basis:
        workspace["thermalBasis"] = thermal_basis(first) if design["frames"] else None
        workspace["thermalBasisVersion"] = 2
        design.setdefault("requiredEvidenceIds", [item["id"] for item in first["evidence"]])


def restore_assistant_history(conn, workspace):
    if "assistantHistory" in workspace:
        return
    records = conn.execute("SELECT revision,workspace_json FROM design_workspace_revision "
                           "WHERE revision<=? AND workspace_json LIKE ? ORDER BY revision",
                           (workspace["revision"], '%"assistantChange"%'))
    history = []
    for revision, payload in records:
        change = json.loads(payload).get("assistantChange")
        if change and change["revision"] == revision:
            history.append(change)
    workspace["assistantHistory"] = history


def revised(old, design):
    updated = design.model_dump(by_alias=True)
    if "design_basis" not in design.model_fields_set and "designBasis" in old["design"]:
        updated["designBasis"] = old["design"]["designBasis"]
    if updated.get("oemBasis") is None and "oemBasis" in old["design"]:
        updated["oemBasis"] = old["design"]["oemBasis"]
    bind_reference_temperatures(updated, old["design"])
    if "required_evidence_ids" not in design.model_fields_set:
        updated["requiredEvidenceIds"] = old["design"].get("requiredEvidenceIds", [])
    updated["requiredEvidenceIds"] = list(dict.fromkeys([*updated["requiredEvidenceIds"], *(e.id for e in design.evidence)]))
    if updated == old["design"]:
        return old
    basis = old.get("thermalBasis")
    source_boundary = old["thermalSourceBoundary"]
    if supplied_frames(updated) != supplied_frames(old["design"]):
        basis = thermal_basis(updated) if updated["frames"] else None
        source_boundary = updated["thermalBoundary"] if updated["frames"] else None
    result = {**old, "designRevision": old["designRevision"] + 1, "design": updated, "decisions": [], "thermalBasis": basis,
              "thermalSourceBoundary": source_boundary,
              "cadRevision": old["cadRevision"] + (geometry(updated) != geometry(old["design"]))}
    result.pop("assistantChange", None)
    return result


def waypoint_route(design, params):
    route = next((route for route in design["routes"] if route["id"] == params.route_id), None)
    if route is None:
        raise DesignError("unknown_route", "Không tìm thấy tuyến cáp trong dự án hiện hành.")
    if not 0 < params.waypoint_index < len(route["points"]) - 1:
        raise DesignError("invalid_waypoint", "Hãy chọn một điểm uốn bên trong tuyến cáp.")
    return route


def waypoint_change(saved, params, actor_id):
    design = saved["design"]
    route = waypoint_route(design, params)
    index = params.waypoint_index
    before = route["points"][index]
    after = {"xMm": params.x_mm, "yMm": params.y_mm}
    if before == after:
        raise DesignError("unchanged_waypoint", "Điểm uốn đã ở tọa độ này.")
    points = list(route["points"])
    points[index] = after
    new_routes = [r if r is not route else {**r, "points": points} for r in design["routes"]]
    change = {"source": "assistant_waypoint", "actorId": actor_id, "baseRevision": saved["revision"],
              "routeId": params.route_id, "waypointIndex": index, "before": before, "after": after}
    return change, {**design, "routes": new_routes}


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
    source_basis = workspace["thermalBasis"]
    current_basis = thermal_basis(workspace["design"]) if design.frames else None
    source_boundary = workspace["thermalSourceBoundary"]
    changed_boundary = bool(design.frames and source_boundary != design.thermal_boundary)
    stale_frames = bool(design.frames and (source_basis != current_basis or changed_boundary))
    thermal = analysis["thermal"]
    thermal.update(sourceCaseBasis=source_basis, designCaseBasis=current_basis,
                   sourceMatchesCase=bool(source_basis and not stale_frames))
    if stale_frames:
        reason = ("Ranh giới đo nhiệt đã đổi. Cần nguồn hoặc khung nhiệt theo ranh giới hiện tại."
                  if changed_boundary else "Cơ sở tính đã đổi. Cần nguồn hoặc khung nhiệt của ca tính hiện tại.")
        thermal["reasons"].append(reason)
        analysis["blockers"].append(reason)
    check = workspace["check"]
    version = workspace["designRevision"]
    active = bool(check and check["designRevision"] == version)
    # Dependency fingerprints include the actual inputs, even if a changed input has the same rounded output.
    routes = {r["id"]: r for r in workspace["design"]["routes"]}
    ports = {p["id"]: p for eq in workspace["design"]["equipment"] for p in eq["ports"]}
    records = check["records"] if check else {}
    changes = []
    conditions = design.design_basis.calculation_conditions() if design.design_basis else None
    for row in analysis["results"]:
        domain = row["domain"]
        if domain in {"electrical", "erc"}:
            r = routes[row["objectId"]]
            dependency = [r, [ports[p] for p in (r["expectedFromPortId"], r["expectedToPortId"])]]
            if domain == "electrical" and conditions:
                dependency.append(conditions)
        elif domain == "thermal":
            d = workspace["design"]
            dependency = [d["frames"], d["cells"], d["thermalSource"], d["timeZone"], row.get("ruleSource")]
            row.update(sourceCaseBasis=source_basis, designCaseBasis=current_basis)
            if stale_frames:
                row["status"] = "stale"
        else:
            dependency = row["source"]
        fingerprint = digest([row, dependency])
        # A source checkbox records a declaration. Preserve fingerprints from previously saved reviews.
        if domain == "evidence" and row["status"] == "pass":
            row["status"] = "declared"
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
    if not latest:
        thermal["reasons"].append("Kết quả nhiệt thuộc phiên bản chưa hiện hành.")
    if stale_frames or not latest:
        thermal["assessment"] = "insufficient"
    elif thermal["assessment"] == "unchecked":
        if active:
            exceeded = any(row["domain"] == "thermal" and row["status"] == "fail" for row in analysis["results"])
            thermal["assessment"] = "fail" if exceeded else "pass"
        else:
            thermal["reasons"].append("Chưa kiểm nhiệt trên phiên bản hiện hành.")
    analysis["affectedResultIds"] = changes
    analysis["checkedCount"] = len(analysis["results"]) if active else 0
    analysis["checkedSampleCount"] = analysis["sampleCount"] if thermal["assessment"] in {"pass", "fail"} else 0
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
    # Filename uses numbers and a digest so project-controlled identifiers cannot travel outside the export directory.
    filename = f"BESS-{digest(snapshot['projectId'])[:10]}-r{snapshot['revision']}.{fmt}"
    if fmt == "dxf":
        return {"filename": filename, "content": export_workspace_dxf(snapshot)}
    data = json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False)
    if fmt == "json":
        return {"filename": filename, "content": data}
    return {"filename": filename, "content": report(snapshot, data)}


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
        if method not in READ and role == "viewer":
            raise DesignError("forbidden", "Cần quyền chỉnh sửa trong dự án.")
        write = method not in READ and method != ASSISTANT_PREVIEW
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=write)
            head = conn.execute("SELECT revision,workspace_json FROM design_workspace_revision "
                                "ORDER BY revision DESC LIMIT 1").fetchone()
            saved = json.loads(head[1]) if head else initial(self.name)
            restore_assistant_history(conn, saved)
            restore_basis(conn, saved)
            revision = saved["revision"]
            if isinstance(params, Read):
                selected = params.revision
                if selected is not None and selected != revision:
                    row = conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=?", (selected,)).fetchone()
                    if selected and not row:
                        raise DesignError("unknown_revision", "Không tìm thấy phiên bản đã chọn.")
                    saved = json.loads(row[0]) if row else initial(self.name)
                    restore_assistant_history(conn, saved)
                    restore_basis(conn, saved)
                return snapshot(self.project_id, saved, saved["revision"] == revision)
            require_revision(params, revision)
            if isinstance(params, Export):
                return export(snapshot(self.project_id, saved, True), params.format)
            updated = saved
            if isinstance(params, Import):
                if any(saved["design"][k] for k in ("routes", "cells", "frames", "equipment", "profiles", "evidence")):
                    raise DesignError("workspace_not_empty", "Chỉ nhập bộ mẫu vào một thiết kế trống.")
                if params.fixture in STUDIES:
                    design, study = demonstration(params.fixture)
                    updated = revised(saved, design)
                    updated["resultStudy"] = {**study, "runId": f"{self.project_id}/study/{revision + 1}",
                                              "boundDesignRev": updated["designRevision"], "boundCadRev": updated["cadRevision"]}
                else:
                    updated = revised(saved, an_phu(params.fixture))
            elif isinstance(params, Save):
                updated = revised(saved, params.design)
                if method == "preview_design_workspace":
                    return snapshot(self.project_id, updated, updated is saved) | {"preview": True}
            elif isinstance(params, RecordWaypointInput):
                waypoint_route(saved["design"], params)
                request = {"source": "assistant_waypoint", "actorId": str(actor_id), "at": now(),
                           "baseRevision": revision, "revision": revision + 1, "designRevision": saved["designRevision"],
                           "cadRevision": saved["cadRevision"], "routeId": params.route_id,
                           "waypointIndex": params.waypoint_index, "missingDimensions": sorted(params.missing_dimensions)}
                updated = {**saved, "assistantInputRequests": [*saved.get("assistantInputRequests", []), request]}
            elif isinstance(params, WaypointProposal):
                change, design = waypoint_change(saved, params, str(actor_id))
                payload = encoded([self.project_id, change, digest(saved)]).encode("utf-8")
                token = hmac.digest(_ASSISTANT_KEY, payload, "sha256").hex()
                if isinstance(params, ConfirmWaypointProposal) and not hmac.compare_digest(params.token, token):
                    raise DesignError("proposal_conflict", "Đề xuất không còn khớp. Hãy xem trước lại để xác nhận.")
                validated = Save.model_validate({"expectedRevision": revision, "design": design})
                updated = revised(saved, validated.design)
                if method == ASSISTANT_PREVIEW:
                    preview = snapshot(self.project_id, updated, False) | {"preview": True}
                    return {**change, "token": token, "preview": preview}
                updated["assistantChange"] = {**change, "at": now(), "revision": revision + 1,
                                              "designRevision": updated["designRevision"], "cadRevision": updated["cadRevision"]}
                updated["assistantHistory"] = [*saved["assistantHistory"], updated["assistantChange"]]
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
