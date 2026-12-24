"""One engineering workspace and append-only study/review history per project database."""
from contextlib import closing
from base64 import b64decode, b64encode
from hashlib import sha256
import hmac
import json
from secrets import token_bytes
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from .. import design_protection
from ..design_workspace import AmpacityProfile, Dimension, Key, WorkspaceDesign, evaluate, route_values
from ..design_workspace_bom import export_cad_bom
from ..design_workspace_bends import BendRequirement, RULE as BEND_RULE
from ..design_workspace_cad import evaluate_cad_model, world_instances
from ..design_workspace_clearance import measure_clearance
from ..design_workspace_dxf import export_workspace_dxf
from ..design_workspace_layers import enforce_layer_locks, retain_layer_declarations
from ..design_workspace_report import report
from ..design_workspace_samples import an_phu
from ..design_workspace_survey import MAX_BYTES, SurveySheet, survey_preview
from ..design_result_study import STUDIES, demonstration
from ..models import DesignError, Model
from .c1_review import AtRevision, encoded, now, require_revision
from .database import begin, connect, initialize
from .design_evidence import DesignEvidence, METHODS as EVIDENCE_METHODS, READS as EVIDENCE_READS, SCHEMA as EVIDENCE_SCHEMA
from .solver_jobs import PARAMS as SOLVER_JOB_METHODS, SolverJobs
from .survey_draft import METHODS as DRAFT_METHODS, SCHEMA as DRAFT_SCHEMA, SurveyDraft


SCHEMA = """
CREATE TABLE IF NOT EXISTS design_workspace_revision (
    revision INTEGER PRIMARY KEY,
    workspace_json TEXT NOT NULL
);
""" + DRAFT_SCHEMA + EVIDENCE_SCHEMA + design_protection.SCHEMA


class Read(Model):
    revision: Annotated[int, Field(ge=0)] | None = None


class Save(AtRevision):
    design: WorkspaceDesign
    replace_thermal_dataset: bool = False

    @field_validator("design", mode="wrap")
    @classmethod
    def validate_draft(cls, value, _handler):
        # Legacy clients can omit stored elevations and layer declarations.
        # The merged design receives full validation in snapshot(), inside the same transaction as the write.
        return WorkspaceDesign.model_validate(value, context={"pending_merge": True})

    @model_validator(mode="after")
    def valid_time_axis(self):
        if problems := self.design.time_axis_errors():
            raise ValueError(" ".join(problems))
        return self


class Import(AtRevision):
    fixture: Literal["an-phu-hold", "an-phu-ready", "results-ab", "results-ab-incomplete"]


class SurveyImport(AtRevision, SurveySheet):
    pass


class CommitSurvey(SurveyImport):
    draft_version: Annotated[int, Field(ge=1)] | None = None


class Decide(AtRevision):
    action: Literal["approve", "return", "accept", "decline"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Export(AtRevision):
    format: Literal["json", "html", "pdf", "diagnostic-json", "dxf", "bom-csv", "step", "scad"]
    source_revision: Annotated[int, Field(ge=0)] | None = None


class Clearance(AtRevision):
    first_id: Key
    second_id: Key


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

PARAMS = {**design_protection.METHODS, **EVIDENCE_METHODS, "get_design_workspace": Read, "preview_design_workspace": Save, "save_design_workspace": Save,
          "preview_design_survey": SurveyImport, "commit_design_survey": CommitSurvey, **DRAFT_METHODS,
          "import_design_fixture": Import, "check_design_workspace": AtRevision, "decide_design_workspace": Decide,
          "export_design_workspace": Export, ASSISTANT_PREVIEW: WaypointProposal,
          "confirm_design_assistant_waypoint": ConfirmWaypointProposal,
          "record_design_assistant_waypoint_input": RecordWaypointInput, "measure_design_cad_clearance": Clearance}
READ = {*design_protection.READS, *EVIDENCE_READS, "get_design_workspace", "preview_design_workspace", "preview_design_survey", "export_design_workspace",
        "measure_design_cad_clearance", "get_design_survey_draft"}


def digest(obj):
    return sha256(encoded(obj).encode("utf-8")).hexdigest()


def geometry(design):
    return [(design.get("siteSurvey") or {}).get("coordinateBasis"), design.get("cadModel"),
            design["equipment"], [[r.get("dimensionIntent")] + [r[k] for k in ("id", "expectedFromPortId", "expectedToPortId",
             "fromPortId", "toPortId", "points", "referenceGeometryMm", "tailMm", "baseLengthM", "returnLengthM")]
             for r in design["routes"]]]


def initial(name):
    design = WorkspaceDesign.model_validate({"name": name}).model_dump(by_alias=True)
    return {"revision": 0, "designRevision": 0, "cadRevision": 0, "design": design, "check": None,
            "thermalBasisVersion": 2, "thermalBasis": None, "thermalSourceBoundary": None,
            "thermalDatasetBinding": None,
            "decisions": [], "assistantHistory": []}


def connected_polyline(route, ports):
    vertices = [ports[route.expected_from_port_id], *route.points, ports[route.expected_to_port_id]]
    coords = [vertex.coordinates() for vertex in vertices]
    if len({len(point) for point in coords}) != 1:
        # A partial XYZ path has no known straight segments through missing elevations.
        return coords
    path = []
    for point in coords:
        if path and path[-1] == point:
            continue
        if len(path) >= 2:
            a, b = path[-2:]
            u = [y - x for x, y in zip(a, b)]
            v = [y - x for x, y in zip(b, point)]
            # Subdivision of a straight segment does not change its physical path. Keep reversals.
            if (all(u[i] * v[j] == u[j] * v[i] for i in range(len(u)) for j in range(i))
                    and sum(x * y for x, y in zip(u, v)) > 0):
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
    inputs = [model.case_id, model.time_zone, sorted((p, *ports[p].coordinates()) for p in used_ports),
              sorted((c.id, c.group_id) for c in model.cells), circuits]
    if model.design_basis and (conditions := model.design_basis.calculation_conditions()):
        inputs.append(conditions)
    if model.site_survey:
        inputs.append(model.site_survey.model_dump(by_alias=True, exclude_none=True))
    if model.cad_model:
        solids = sorted((p["id"], p["definitionId"], p["worldOriginMm"], p["worldYawDeg"], p["sizeMm"])
                        for p in world_instances(model.cad_model, ports) if p["kind"] == "part")
        if solids:
            inputs.append(solids)
    return digest(inputs)


def supplied_frames(design):
    return (design["thermalSource"], design["frames"])


def frames_digest(design):
    return digest(sorted(design["frames"], key=lambda frame: frame["time"]))


def dataset_matches(binding, design):
    return binding["source"] == design["thermalSource"] and binding["framesDigest"] == frames_digest(design)


def bind_thermal_dataset(previous, design, prior_design, replace=False):
    if replace and (not design["frames"] or not design["thermalSource"] or not design["thermalBoundary"]):
        raise DesignError("incomplete_thermal_replacement", "Cần nguồn, ranh giới đo và các khung của bộ dữ liệu nhiệt thay thế.")
    if not design["frames"]:
        return previous
    boundary = WorkspaceDesign.model_validate(design).thermal_boundary
    source = design["thermalSource"]
    case = thermal_basis(design)
    if previous and not replace:
        if boundary != previous["boundary"] or case != previous["caseBasis"]:
            return previous
        # Reverting a case restores only the original data. Edits made while stale need a full replacement.
        if prior_design and (not dataset_matches(previous, prior_design)
                             or previous["boundary"] != WorkspaceDesign.model_validate(prior_design).thermal_boundary
                             or previous["caseBasis"] != thermal_basis(prior_design)):
            return previous
    samples = frames_digest(design)
    if replace and previous and (source.casefold() == previous["source"].casefold()
                                 or samples in {previous["framesDigest"], frames_digest(prior_design)}):
        raise DesignError("unchanged_thermal_replacement",
                          "Nhập nguồn hoặc phiên bản nguồn mới và thay toàn bộ khung nhiệt của ca đang xét.")
    return {"boundary": boundary, "caseBasis": case, "source": source, "framesDigest": samples}


def thermal_binding_fields(binding, has_frames):
    return {
        "thermalDatasetBinding": binding,
        "thermalBasis": binding["caseBasis"] if has_frames else None,
        "thermalSourceBoundary": binding["boundary"] if has_frames else None,
    }


def restore_basis(conn, workspace):
    if "thermalDatasetBinding" in workspace:
        return
    design = workspace["design"]
    binding = previous_design = None
    first = design
    # Replay pre-upgrade revisions without assigning old samples to a changed measurement case.
    for (payload,) in conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision<=? ORDER BY revision",
                                   (workspace["revision"],)):
        historic = json.loads(payload)
        candidate = historic["design"]
        if previous_design is None or supplied_frames(candidate) != supplied_frames(previous_design):
            first = candidate
        if "thermalDatasetBinding" in historic:
            binding = historic["thermalDatasetBinding"]
        elif candidate != previous_design:
            binding = bind_thermal_dataset(binding, candidate, previous_design)
        previous_design = candidate
    workspace.update(thermal_binding_fields(binding, bool(design["frames"])))
    if workspace.get("thermalBasisVersion") != 2:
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


def revised(old, design, replace_thermal_dataset=False):
    if "cad_model" not in design.model_fields_set and old["design"].get("cadModel") is not None:
        # Previous clients can still edit the rest of the design. Recheck anchors after any port edits.
        design = WorkspaceDesign.model_validate(design.model_dump(by_alias=True, exclude_unset=True)
                                               | {"cadModel": old["design"]["cadModel"]}, context={"pending_merge": True})
    enforce_layer_locks(old["design"], design)
    updated = design.model_dump(by_alias=True)
    retain_dimension_intent(updated, old["design"])
    if "design_basis" not in design.model_fields_set and "designBasis" in old["design"]:
        updated["designBasis"] = old["design"]["designBasis"]
    if updated.get("oemBasis") is None and "oemBasis" in old["design"]:
        updated["oemBasis"] = old["design"]["oemBasis"]
    bind_reference_temperatures(updated, old["design"])
    if "required_evidence_ids" not in design.model_fields_set:
        updated["requiredEvidenceIds"] = old["design"].get("requiredEvidenceIds", [])
    updated["requiredEvidenceIds"] = list(dict.fromkeys([*updated["requiredEvidenceIds"], *(e.id for e in design.evidence)]))
    binding = bind_thermal_dataset(old["thermalDatasetBinding"], updated, old["design"], replace_thermal_dataset)
    if updated == old["design"] and binding == old["thermalDatasetBinding"]:
        return old
    result = {**old, "designRevision": old["designRevision"] + 1, "design": updated, "decisions": [],
              **thermal_binding_fields(binding, bool(updated["frames"])),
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
    after = {**before, "xMm": params.x_mm, "yMm": params.y_mm}
    if before == after:
        raise DesignError("unchanged_waypoint", "Điểm uốn đã ở tọa độ này.")
    points = list(route["points"])
    points[index] = after
    new_routes = [r if r is not route else {**r, "points": points} for r in design["routes"]]
    change = {"source": "assistant_waypoint", "actorId": actor_id, "baseRevision": saved["revision"],
              "routeId": params.route_id, "waypointIndex": index, "before": before, "after": after}
    return change, {**design, "routes": new_routes}


def retain_dimension_intent(design, previous):
    old_routes = {r["id"]: r for r in previous["routes"]}
    old_z = {p["id"] for eq in previous["equipment"] for p in eq["ports"] if p.get("zMm") is not None}
    new_z = {p["id"] for eq in design["equipment"] for p in eq["ports"] if p.get("zMm") is not None}

    def spatial(route, elevated_ports):
        return (any(p.get("zMm") is not None for p in route["points"]) or any(
            route[k] in elevated_ports for k in ("fromPortId", "toPortId", "expectedFromPortId", "expectedToPortId")))

    for route in design["routes"]:
        prior = old_routes.get(route["id"])
        if prior is None or route.get("dimensionIntent") is not None:
            continue
        if prior.get("dimensionIntent") is not None:
            route["dimensionIntent"] = prior["dimensionIntent"]
        elif spatial(prior, old_z) and not spatial(route, new_z):
            # Historical XYZ routes carried the intent only in numeric elevations. Retain it when its last value disappears.
            route["dimensionIntent"] = "xyz"


def waypoint_candidates(old, new):
    """Index is identity for a move. Length-changing legacy edits must preserve order to identify a survivor."""
    if len(old) == len(new):
        displaced = {}
        for index, (before, after) in enumerate(zip(old, new)):
            if before != after:
                displaced.setdefault(before, []).append(index)
        return [[i, *displaced.get(pos, [])] if pos != old[i] else [i] for i, pos in enumerate(new)]

    insertion = len(old) < len(new)
    short, long = (old, new) if insertion else (new, old)
    def embed(forward):
        short_indices = range(len(short)) if forward else reversed(range(len(short)))
        remaining = iter(range(len(long)) if forward else reversed(range(len(long))))
        matched = [0] * len(short)
        for i in short_indices:
            match = next((j for j in remaining if long[j] == short[i]), None)
            if match is None:
                return None
            matched[i] = match
        return matched

    earliest, latest = embed(True), embed(False)
    if earliest is None or latest is None:
        return None
    candidates = [[None] if insertion else [] for _ in new]
    for i, (lo, hi) in enumerate(zip(earliest, latest)):
        if lo == hi:
            dest, source = (lo, i) if insertion else (i, lo)
            candidates[dest] = [source]
        else:
            for j in range(lo, hi + 1):
                if long[j] == short[i]:
                    dest, source = (j, i) if insertion else (i, j)
                    candidates[dest].append(source)
    return candidates


def retain_route_declarations(draft, previous):
    # Older XY editors omit Z. An explicitly supplied null clears the declaration.
    old_ports = {p["id"]: p for eq in previous["equipment"] for p in eq["ports"] if "zMm" in p}
    for equipment in draft.equipment:
        for port in equipment.ports:
            if "z_mm" not in port.model_fields_set and port.id in old_ports:
                port.z_mm = old_ports[port.id]["zMm"]
    routes = {r["id"]: r for r in previous["routes"]}
    for route in draft.routes:
        prior = routes.get(route.id, {})
        if prior.get("bendRequirement") is not None and "bend_requirement" not in route.model_fields_set:
            route.bend_requirement = BendRequirement.model_validate(prior["bendRequirement"])
        if route.model_fields_set.isdisjoint({"ampacity_profile", "ampacity_exclusion"}):
            if prior.get("ampacityProfile"):
                route.ampacity_profile = AmpacityProfile.model_validate(prior["ampacityProfile"])
            elif prior.get("ampacityExclusion"):
                route.ampacity_exclusion = prior["ampacityExclusion"]
        old = prior.get("points", [])
        fields = [(key, attr, code) for key, attr, code in (("zMm", "z_mm", "ambiguous_route_elevation"),
                  ("bendRadiusMm", "bend_radius_mm", "ambiguous_bend_radius")) if any(p.get(key) is not None for p in old)]
        if not fields:
            continue
        candidates = waypoint_candidates([(p["xMm"], p["yMm"]) for p in old], [(p.x_mm, p.y_mm) for p in route.points])
        for i, point in enumerate(route.points):
            for key, attr, code in fields:
                if attr in point.model_fields_set or (key == "bendRadiusMm" and i in (0, len(route.points) - 1)):
                    continue
                if candidates is not None:
                    values = {old[j].get(key) if j is not None else None for j in candidates[i]}
                    if len(values) == 1:
                        setattr(point, attr, values.pop())
                        continue
                raise DesignError(code, f"{route.id} · xác nhận {key} tại P{i} hoặc khai báo null nếu chưa biết.",
                                  routeId=route.id, pointIndex=i, field=key)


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


def snapshot(project_id, workspace, latest, *, archived=False):
    bind_reference_temperatures(workspace["design"], workspace["design"])
    design = WorkspaceDesign.model_validate(workspace["design"])
    check = workspace["check"]
    # Reconstruct the rule set actually used on pre-upgrade signed or archived checks.
    original_rules = bool(check and not check.get("ampacityScopeVersion") and
                          (workspace["decisions"] or archived))
    analysis = evaluate(design, original_ampacity_rules=original_rules)
    cad_geometry = evaluate_cad_model(design.cad_model, {p.id: p for eq in design.equipment for p in eq.ports})
    for clash in cad_geometry["clashes"]:
        analysis["blockers"].append(f"Va chạm CAD · {clash['firstId']} / {clash['secondId']}")
    source_basis = workspace["thermalBasis"]
    current_basis = thermal_basis(workspace["design"]) if design.frames else None
    source_boundary = workspace["thermalSourceBoundary"]
    changed_boundary = bool(design.frames and source_boundary != design.thermal_boundary)
    binding = workspace["thermalDatasetBinding"]
    changed_case = source_basis != current_basis
    different_dataset = bool(binding and not dataset_matches(binding, workspace["design"]))
    stale_frames = bool(design.frames and (changed_case or changed_boundary or different_dataset))
    incomplete_geometry = any(row.get("missingElevations") for row in analysis["electrical"])
    thermal = analysis["thermal"]
    thermal.update(sourceCaseBasis=source_basis, designCaseBasis=current_basis,
                   sourceMatchesCase=bool(source_basis and not stale_frames and not incomplete_geometry))
    if stale_frames:
        if changed_boundary:
            reason = "Ranh giới đo nhiệt đã đổi. Hãy thay bộ dữ liệu nhiệt bằng nguồn và các khung theo ranh giới hiện tại."
        elif changed_case:
            reason = "Cơ sở tính đã đổi. Hãy thay bộ dữ liệu nhiệt bằng nguồn và các khung của ca hiện tại."
        else:
            reason = "Nguồn hoặc khung đã sửa khi dữ liệu bị cũ. Hãy thay bộ dữ liệu nhiệt cho ca hiện tại."
        thermal["reasons"].append(reason)
        analysis["blockers"].append(reason)
    version = workspace["designRevision"]
    active = bool(check and check["designRevision"] == version)
    # Dependency fingerprints include the actual inputs, even if a changed input has the same rounded output.
    routes = {r["id"]: r for r in workspace["design"]["routes"]}
    ports = {p["id"]: p for eq in workspace["design"]["equipment"] for p in eq["ports"]}
    records = check["records"] if check else {}
    changes = []
    conditions = design.design_basis.calculation_conditions() if design.design_basis else None
    bend_by_route = {b["routeId"]: b for b in analysis.get("bends", [])}
    for b in bend_by_route.values():
        b.update(projectId=project_id, designRevision=version, cadRevision=workspace["cadRevision"], caseId=design.case_id)
    for row in analysis["results"]:
        domain = row["domain"]
        if domain in {"electrical", "erc"}:
            r = routes[row["objectId"]]
            path = {k: v for k, v in r.items() if k not in {"ampacityProfile", "ampacityExclusion"}}
            if r["id"] in bend_by_route:
                # Declared tangent lengths do not change the electrical polyline solver.
                path.pop("bendRequirement", None)
                path["points"] = [{k: v for k, v in p.items() if k != "bendRadiusMm"} for p in r["points"]]
            dependency = [path, [ports[p] for p in (r["expectedFromPortId"], r["expectedToPortId"])]]
            if domain == "electrical" and row.get("geometryMode"):
                actual = sorted({r["fromPortId"], r["toPortId"]} - {"", r["expectedFromPortId"], r["expectedToPortId"]})
                dependency.extend(ports[p] for p in actual)
            if domain == "electrical" and conditions:
                dependency.append(conditions)
            if domain == "electrical" and design.site_survey:
                dependency.append(design.site_survey.model_dump(by_alias=True, exclude_none=True))
        elif domain == "cad" and row["ruleId"] == BEND_RULE:
            b = bend_by_route[row["objectId"]]
            dependency = [routes[row["objectId"]]["points"], {k: v for k, v in b.items()
                          if k not in {"projectId", "designRevision", "cadRevision", "caseId"}}]
        elif domain == "thermal":
            d = workspace["design"]
            dependency = [d["frames"], d["cells"], d["thermalSource"], d["timeZone"], row.get("ruleSource")]
            row.update(sourceCaseBasis=source_basis, designCaseBasis=current_basis)
            if stale_frames:
                row["status"] = "stale"
            elif incomplete_geometry:
                row["status"] = "missing"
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
        if prior and not unchanged and "result" in prior:
            row["previousCheck"] = {**prior["result"], "at": prior["at"], "revision": check["revision"],
                                    "designRevision": check["designRevision"], "cadRevision": check["cadRevision"]}
    active = bool(active and not changes and set(records) == {r["id"] for r in analysis["results"]})
    if active:
        for row in analysis["results"]:
            row["validity"] = "current" if latest else "historical"
    for row in analysis["results"]:
        if row["domain"] == "cad" and row["ruleId"] == BEND_RULE:
            bend_by_route[row["objectId"]].update(resultId=row["id"], validity=row["validity"], checkedAt=row["checkedAt"])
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
    pending_owner = workspace["decisions"] and workspace["decisions"][-1]["action"] == "approve"
    if original_rules and pending_owner and not archived and any(r["ampacity"]["status"] == "missing" for r in analysis["electrical"]):
        analysis["blockers"].append("Lượt kiểm đã lưu dùng quy tắc cũ. Bổ sung phạm vi hoặc căn cứ dòng cho phép trước quyết định tiếp theo.")
    ready = active and not analysis["blockers"]
    state = ({"approve": "approved", "return": "step7", "accept": "accepted", "decline": "declined"}[decisions[-1]["action"]]
             if decisions and (active or decisions[-1]["action"] == "return") else "ready" if ready else "blocked" if active else "draft")
    public_check = {k: v for k, v in check.items() if k != "records"} if check else None
    return {**workspace, "surveyImports": workspace.get("surveyImports", []), "cadGeometry": cad_geometry,
            "projectId": project_id, "check": public_check, "checked": active,
            "current": latest, "technicalReady": ready, "analysis": analysis, "state": state}


def saved_snapshot(project_id, workspace, current_revision):
    # A saved revision keeps its assessment at issue. A historical read is different from a draft preview.
    record = snapshot(project_id, workspace, True, archived=workspace["revision"] != current_revision)
    if record["revision"] != current_revision:
        record.update(current=False, currentRevision=current_revision)
        analysis = record["analysis"]
        for rows in (analysis["results"], analysis.get("bends", ())):
            for row in rows:
                row.update(validityAtIssue=row["validity"], validity="historical")
    return record


def export(snapshot, fmt):
    # Filename uses numbers and a digest so project-controlled identifiers cannot travel outside the export directory.
    base = f"BESS-{digest(snapshot['projectId'])[:10]}-r{snapshot['revision']}"
    if fmt == "diagnostic-json":
        from ..design_workspace_pdf import converter
        summary = {"schema": "studio.diagnostics.v1", "revision": snapshot["revision"],
                   "designRevision": snapshot["designRevision"], "cadRevision": snapshot["cadRevision"],
                   "workflowState": snapshot["state"], "pdfRendererAvailable": bool(converter()),
                   "routeCount": len(snapshot["design"]["routes"]), "resultCount": snapshot["analysis"]["resultCount"],
                   "checkedCount": snapshot["analysis"]["checkedCount"], "surveyImportCount": len(snapshot["surveyImports"])}
        return {"filename": base + "-diagnostic.json", "content": json.dumps(summary, indent=2)}
    if fmt == "pdf":
        from ..design_workspace_pdf import render_proposal
        pdf = render_proposal(report(snapshot, None))
        return {"filename": base + ".pdf", "content": b64encode(pdf).decode("ascii"), "encoding": "base64"}
    if fmt == "bom-csv":
        return {"filename": base + "-BOM.csv", "content": export_cad_bom(snapshot)}
    if fmt == "scad":
        from ..design_workspace_scad import export_workspace_scad
        return {"filename": f"{base}-CAD{snapshot['cadRevision']}.scad", "content": export_workspace_scad(snapshot)}
    if fmt == "step":
        from ..design_workspace_step import export_workspace_step
        return {"filename": base + "-CAD" + str(snapshot["cadRevision"]) + ".step",
                "content": export_workspace_step(snapshot)}
    filename = f"{base}.{fmt}"
    if fmt == "dxf":
        return {"filename": filename, "content": export_workspace_dxf(snapshot)}
    data = json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False)
    if fmt == "json":
        return {"filename": filename, "content": data}
    return {"filename": filename, "content": report(snapshot, data)}


class DesignWorkspace:
    def __init__(self, database, project_id=None, project_name=None, fixtures=None):
        self.database = database
        self.project_id = str(project_id or getattr(database, "project_id", None) or database.stem)
        self.name = project_name or "Thiết kế mới"
        self.fixtures = fixtures
        initialize(database, SCHEMA)

    def dispatch(self, method, body, actor_id="local-editor", role="editor"):
        if method in SOLVER_JOB_METHODS:
            return SolverJobs(self.database, self.project_id, self.fixtures).dispatch(method, body, actor_id, role)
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
            if method in design_protection.METHODS:
                return design_protection.dispatch(conn, self.project_id, method, params, saved)
            if method in EVIDENCE_METHODS:
                return DesignEvidence(conn, self.project_id, saved, str(actor_id), role).dispatch(params)
            if method in DRAFT_METHODS:
                return SurveyDraft(conn, self.project_id, str(actor_id), revision).dispatch(params)
            if isinstance(params, Read):
                selected = params.revision
                if selected is not None and selected != revision:
                    row = conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=?", (selected,)).fetchone()
                    if selected and not row:
                        raise DesignError("unknown_revision", "Không tìm thấy phiên bản đã chọn.")
                    saved = json.loads(row[0]) if row else initial(self.name)
                    restore_assistant_history(conn, saved)
                    restore_basis(conn, saved)
                return saved_snapshot(self.project_id, saved, revision)
            if isinstance(params, SurveyImport):
                if isinstance(params, CommitSurvey) and params.draft_version is not None:
                    draft = SurveyDraft(conn, self.project_id, str(actor_id), revision)
                    signature, retry = draft.verify_commit(params)
                    if retry:
                        return snapshot(self.project_id, saved, True)
                    result = self.survey(conn, method, params, saved, str(actor_id))
                    draft.write(signature=signature, commit_revision=result["revision"])
                    return result
                return self.survey(conn, method, params, saved, str(actor_id))
            require_revision(params, revision)
            if isinstance(params, Clearance):
                return measure_clearance(snapshot(self.project_id, saved, True), params.first_id, params.second_id)
            if isinstance(params, Export):
                selected = params.source_revision
                if selected is not None and selected != revision:
                    row = conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=?", (selected,)).fetchone()
                    if selected and not row:
                        raise DesignError("unknown_revision", "Không tìm thấy phiên bản hồ sơ cần xuất.")
                    saved = json.loads(row[0]) if row else initial(self.name)
                    restore_assistant_history(conn, saved)
                    restore_basis(conn, saved)
                # Rendering uses immutable input and may take several seconds.
                conn.commit()
                record = saved_snapshot(self.project_id, saved, revision)
                if not record["current"]:
                    record["exportedAgainstRevision"] = revision
                file = export(record, params.format)
                raw = (b64decode(file["content"]) if file.get("encoding") == "base64" else file["content"].encode("utf-8"))
                return {**file, "sha256": sha256(raw).hexdigest(), "byteLength": len(raw),
                        "revision": saved["revision"], "projectId": self.project_id}
            updated = saved
            if isinstance(params, Import):
                cad = saved["design"].get("cadModel") or {}
                if (any(saved["design"][k] for k in ("routes", "cells", "frames", "equipment", "profiles", "evidence"))
                        or cad.get("instances") or cad.get("definitions") or cad.get("layers") or saved["design"].get("siteSurvey")):
                    raise DesignError("workspace_not_empty", "Chỉ nhập bộ mẫu vào một thiết kế trống.")
                if params.fixture in STUDIES:
                    design, study = demonstration(params.fixture)
                    updated = revised(saved, design)
                    updated["resultStudy"] = {**study, "runId": f"{self.project_id}/study/{revision + 1}",
                                              "boundDesignRev": updated["designRevision"], "boundCadRev": updated["cadRevision"]}
                else:
                    updated = revised(saved, an_phu(params.fixture))
            elif isinstance(params, Save):
                retain_layer_declarations(params.design.cad_model, saved["design"])
                retain_route_declarations(params.design, saved["design"])
                survey = saved["design"].get("siteSurvey")
                if "site_survey" in params.design.model_fields_set:
                    supplied = params.design.site_survey
                    if (supplied.model_dump(by_alias=True) if supplied else None) != survey:
                        raise DesignError("survey_source_required", "Thay khai báo khảo sát qua bản nhập có nguồn.")
                elif survey is not None:
                    params.design = WorkspaceDesign.model_validate(params.design.model_dump(by_alias=True, exclude_unset=True)
                                                                  | {"siteSurvey": survey}, context={"pending_merge": True})
                updated = revised(saved, params.design, params.replace_thermal_dataset)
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
                    records = {r["id"]: {"fingerprint": r["fingerprint"], "at": r["checkedAt"] or timestamp,
                                         "result": {k: r[k] for k in ("caseId", "value", "unit", "status")}}
                               for r in analysis["results"]}
                    check = {"revision": revision + 1, "designRevision": saved["designRevision"],
                             "cadRevision": saved["cadRevision"], "caseId": saved["design"]["caseId"],
                             "at": timestamp, "actorId": str(actor_id), "records": records, "ampacityScopeVersion": 2,
                             "recheckedResultIds": analysis["affectedResultIds"]}
                    updated = {**saved, "check": check,
                               "decisions": [d for d in saved["decisions"] if d["action"] == "return"]}
            if updated is not saved:
                updated = {**updated, "revision": revision + 1}
                conn.execute("INSERT INTO design_workspace_revision VALUES (?,?)", (revision + 1, encoded(updated)))
            return snapshot(self.project_id, updated, True)

    def survey(self, conn, method, params, saved, actor):
        revision = saved["revision"]
        preview_only = method == "preview_design_survey"
        imports = saved.get("surveyImports", [])
        # Use the immutable contents and field mapping, never an ID supplied by the renderer.
        identity = params.model_dump(by_alias=True, exclude_unset=True, exclude={"expected_revision", "csv_text", "draft_version", "original_csv_text"})
        try:
            raw = params.csv_text.encode("utf-8")
            file_hash = sha256(raw).hexdigest()
            if params.original_csv_text is not None:
                original = params.original_csv_text.encode("utf-8")
                if len(original) > MAX_BYTES:
                    raise DesignError("invalid_survey", "Tệp CSV gốc vượt quá 1 MiB.")
                identity["originalSha256"] = sha256(original).hexdigest()
            import_key = digest([file_hash, identity])
        except UnicodeEncodeError as failure:
            raise DesignError("invalid_survey", "Cần tệp và khai báo UTF-8 hợp lệ.") from failure
        if not preview_only and imports and params.expected_revision != revision:
            last = imports[-1]
            if (last["revision"] == revision and last["baseRevision"] == params.expected_revision
                    and last["actorId"] == actor and last["importKey"] == import_key):
                return snapshot(self.project_id, saved, True)
        require_revision(params, revision)
        preview, design = survey_preview(self.project_id, saved, params, len(raw), file_hash)
        if "originalSha256" in identity:
            preview["originalSha256"] = identity["originalSha256"]
        if preview_only:
            return preview
        if not preview["valid"]:
            raise DesignError("invalid_survey", "Bảng khảo sát chưa hợp lệ.", issues=preview["issues"])
        updated = revised(saved, design)
        if updated is saved:
            if any(entry["importKey"] == import_key for entry in imports):
                return snapshot(self.project_id, saved, True)
            updated = {**saved, "designRevision": saved["designRevision"] + 1, "decisions": []}
        receipt = {key: preview[key] for key in ("filename", "sha256", "sourceVersion", "rows")}
        if "originalSha256" in identity:
            receipt["originalSha256"] = identity["originalSha256"]
        receipt.update(mapping=params.mapping.model_dump(by_alias=True), units=sorted({r["unit"] for r in preview["rows"]}),
                       canonicalUnit="mm", siteDeclarations=identity.get("siteSurvey") or {},
                       importKey=import_key, actorId=actor, at=now(), baseRevision=revision, revision=revision + 1,
                       designRevision=updated["designRevision"], cadRevision=updated["cadRevision"])
        updated = {**updated, "surveyImports": [*imports, receipt], "revision": revision + 1}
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
