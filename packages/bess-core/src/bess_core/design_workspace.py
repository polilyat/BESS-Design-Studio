"""Project-owned route, ERC and cell-temperature study. Canonical units are mm, m, A, °C and mΩ."""
from math import dist
from datetime import datetime, time
import re
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, FiniteFloat, StringConstraints, ValidationInfo, model_validator

from .design_workspace_basis import DesignBasis, OemBasis
from .design_workspace_bends import BendRequirement, DeclaredRadius, evaluate_bends
from .design_workspace_cad import WorkspaceCad, world_instances
from .models import Model

Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Ref = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)]
Dimension = Annotated[FiniteFloat, Field(ge=-1e9, le=1e9)]
Nonnegative = Annotated[FiniteFloat, Field(ge=0, le=1e9)]
Temperature = Annotated[FiniteFloat, Field(ge=-273.15, le=2000)]


class Point(Model):
    x_mm: Dimension
    y_mm: Dimension
    z_mm: Dimension | None = Field(default=None, exclude_if=lambda value: value is None)

    def coordinates(self):
        xy = (self.x_mm, self.y_mm)
        return xy if self.z_mm is None else (*xy, self.z_mm)


class Port(Point):
    id: Key


class RoutePoint(Point):
    bend_radius_mm: DeclaredRadius | None = Field(default=None, exclude_if=lambda value: value is None)


class Equipment(Model):
    id: Key
    ports: list[Port] = Field(default_factory=list, max_length=128)


class SiteSurvey(Model):
    coordinate_basis: Description | None = None
    time_zone: Ref | None = None
    power_kw: Nonnegative | None = None
    energy_kwh: Nonnegative | None = None
    load_kw: Nonnegative | None = None
    ambient_c: Temperature | None = None
    measurement_boundary: Description | None = None

    @model_validator(mode="after")
    def valid_site_zone(self):
        if self.time_zone and not valid_zone(self.time_zone):
            raise ValueError("Múi giờ khảo sát không hợp lệ.")
        return self


class Conductor(Model):
    temperature_c: Temperature
    conductor_milliohm_per_m: Nonnegative
    current_a: Annotated[FiniteFloat, Field(ge=-1e9, le=1e9)]
    fixed_milliohm: Nonnegative
    reference_temperature_c: Temperature | None = None
    temperature_coefficient_per_k: Annotated[FiniteFloat, Field(ge=0, le=1)] | None = None

    def coefficient_at_temperature(self):
        reference = self.reference_temperature_c if self.reference_temperature_c is not None else self.temperature_c
        difference = self.temperature_c - reference
        if difference and self.temperature_coefficient_per_k is None:
            return None
        scale = 1 + (self.temperature_coefficient_per_k or 0) * difference
        return self.conductor_milliohm_per_m * scale if scale > 0 else None

    def series_results(self, loop_length_m):
        effective = self.coefficient_at_temperature()
        if effective is None:
            return {"effectiveMilliohmPerM": None, "resistanceMilliohm": None, "voltageDropV": None, "lossW": None}
        resistance = loop_length_m * effective + self.fixed_milliohm
        return {"effectiveMilliohmPerM": round(effective, 12), "resistanceMilliohm": round(resistance, 9),
                "voltageDropV": round(self.current_a * resistance / 1000, 9),
                "lossW": round(self.current_a ** 2 * resistance / 1000, 8)}


class AmpacityProfile(Model):
    allowed_a: Annotated[FiniteFloat, Field(gt=0, le=1e9)]
    document_id: Key
    edition: Key
    locator: Key
    installation_conditions: Annotated[Description, StringConstraints(min_length=1)]


class Route(Conductor):
    id: Key
    dimension_intent: Literal["xy", "xyz"] | None = Field(default=None, exclude_if=lambda v: v is None)
    expected_from_port_id: Key
    expected_to_port_id: Key
    from_port_id: Ref = ""
    to_port_id: Ref = ""
    points: list[RoutePoint] = Field(min_length=2, max_length=1024)
    bend_requirement: BendRequirement | None = Field(default=None, exclude_if=lambda value: value is None)
    ampacity_profile: AmpacityProfile | None = Field(default=None, exclude_if=lambda value: value is None)
    ampacity_exclusion: Annotated[Description, StringConstraints(min_length=1)] | None = Field(default=None, exclude_if=lambda value: value is None)
    base_length_m: Nonnegative
    return_length_m: Nonnegative = 0
    reference_geometry_mm: Nonnegative
    tail_mm: Nonnegative = 0
    source: Description
    boundary: Description = "Mạch đi và về, kể cả điện trở tiếp xúc đã khai báo"

    @model_validator(mode="after")
    def unambiguous_ampacity_scope(self):
        if self.ampacity_profile and self.ampacity_exclusion:
            raise ValueError("Tuyến đã có căn cứ dòng cho phép và lý do loại trừ cùng phép kiểm.")
        return self


class Cell(Model):
    id: Key
    group_id: Key = "default"


class Frame(Model):
    time: Key
    temperatures: dict[Key, Temperature] = Field(min_length=1, max_length=4096)


class Profile(Model):
    id: Key
    max_c: Temperature
    max_delta_k: Nonnegative
    source: Description
    version: Key = "1"


class Evidence(Model):
    id: Key
    label: Key
    available: bool
    source: Description


class ReferenceCircuit(Conductor):
    id: Key
    route_id: Key
    length_m: Nonnegative
    return_length_m: Nonnegative
    source: Description


def unique(values, kind):
    items = list(values)
    if len(set(items)) != len(items):
        raise ValueError(f"{kind}: duplicate ID or timestamp")
    return set(items)


def valid_zone(value):
    if value in {"UTC", "GMT", "Etc/UTC", "Asia/Ho_Chi_Minh", "Asia/Saigon"}:
        return True
    offset = re.fullmatch(r"(?:UTC|GMT)?[+-](\d{1,2})(?::?([0-5]\d))?", value)
    if offset:
        hours, minutes = int(offset[1]), int(offset[2] or 0)
        return hours < 14 or (hours == 14 and minutes == 0)
    try:
        ZoneInfo(value)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def valid_frame_time(value):
    try:
        if "T" in value[1:] or " " in value:
            datetime.fromisoformat(value)
        else:
            time.fromisoformat(value)
    except ValueError:
        return False
    return True


def route_values(r, ports):
    ids = list(dict.fromkeys(p for p in (r.from_port_id, r.to_port_id, r.expected_from_port_id, r.expected_to_port_id) if p))
    has_z = any(point.z_mm is not None for point in r.points) or any(ports[p].z_mm is not None for p in ids)
    if r.dimension_intent == "xy" and has_z:
        raise ValueError(f"{r.id} · tuyến XY còn cao độ Z. Chọn XYZ hoặc xác nhận xóa các cao độ.")
    spatial = r.dimension_intent == "xyz" or has_z
    details = {}
    missing = []
    if spatial:
        missing = [{"kind": "port", "portId": p} for p in ids if ports[p].z_mm is None]
        missing.extend({"kind": "waypoint", "pointIndex": i} for i, point in enumerate(r.points) if point.z_mm is None)
        details = {"geometryMode": "incomplete-xyz" if missing else "xyz", "missingElevations": missing, "leadLengthMm": None}
    if missing:
        geometry = length = None
        series = {"effectiveMilliohmPerM": r.coefficient_at_temperature(), "resistanceMilliohm": None,
                  "voltageDropV": None, "lossW": None}
    else:
        vertices = [point.coordinates() for point in r.points]
        geometry = sum(dist(a, b) for a, b in zip(vertices, vertices[1:]))
        leads = sum(dist(point, ports[p].coordinates()) for point, p in
                    ((vertices[0], r.from_port_id), (vertices[-1], r.to_port_id)) if p)
        length = r.base_length_m + (geometry + leads - r.reference_geometry_mm - r.tail_mm) / 1000
        series = r.series_results(length + r.return_length_m)
        geometry, length = round(geometry, 6), round(length, 8)
        if spatial:
            details["leadLengthMm"] = round(leads, 6)
    return {"routeId": r.id, "lengthM": length, "returnLengthM": r.return_length_m,
            "geometryMm": geometry, **details, **series,
            "referenceTemperatureC": r.reference_temperature_c,
            "temperatureCoefficientPerK": r.temperature_coefficient_per_k,
            "temperatureC": r.temperature_c, "currentA": r.current_a, "boundary": r.boundary, "source": r.source}


CURRENT_CONVENTION = "I > 0 từ cổng đi đến cổng đến; ΔV = I × R vòng; tổn hao = I² × R vòng."


class WorkspaceDesign(Model):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = "Thiết kế mới"
    case_id: Key = "CASE-01"
    time_zone: Key = "UTC"
    equipment: list[Equipment] = Field(default_factory=list, max_length=512)
    routes: list[Route] = Field(default_factory=list, max_length=1024)
    cells: list[Cell] = Field(default_factory=list, max_length=4096)
    frames: list[Frame] = Field(default_factory=list, max_length=2048)
    profiles: list[Profile] = Field(default_factory=list, max_length=128)
    profile_id: Ref = ""
    evidence: list[Evidence] = Field(default_factory=list, max_length=512)
    required_evidence_ids: list[Key] = Field(default_factory=list, max_length=512)
    reference_circuits: list[ReferenceCircuit] = Field(default_factory=list, max_length=256)
    thermal_source: Description = ""
    thermal_data_kind: Literal["supplied", "synthetic"] = "supplied"
    frame_coverage: Literal["all-cells", "reported-group-extrema"] = "all-cells"
    thermal_boundary: Description = "Các cell đã cung cấp trong từng khung cùng thời điểm"
    scope: Description = "Kiểm tra mô hình theo đầu vào và tiêu chí của dự án"
    design_basis: DesignBasis | None = Field(default=None, exclude_if=lambda value: value is None)
    site_survey: SiteSurvey | None = Field(default=None, exclude_if=lambda value: value is None)
    cad_model: WorkspaceCad | None = Field(default=None, exclude_if=lambda value: value is None)

    oem_basis: OemBasis | None = Field(default=None, exclude_if=lambda value: value is None)

    def time_axis_errors(self):
        problems = [] if valid_zone(self.time_zone) else [f"Múi giờ không hợp lệ: {self.time_zone}."]
        problems.extend(f"Thời điểm khung nhiệt không hợp lệ: {f.time}." for f in self.frames if not valid_frame_time(f.time))
        return problems

    @model_validator(mode="after")
    def references(self, info: ValidationInfo):
        for rows in (self.equipment, self.routes, self.cells, self.profiles, self.evidence, self.reference_circuits):
            unique((row.id for row in rows), "object")
        unique((f.time for f in self.frames), "frame")
        unique(self.required_evidence_ids, "required evidence")
        ports = unique((p.id for eq in self.equipment for p in eq.ports), "port")
        positions = {p.id: p for eq in self.equipment for p in eq.ports}
        pending_merge = bool((info.context or {}).get("pending_merge"))
        if self.cad_model is not None:
            world_instances(self.cad_model, positions, pending_layers=pending_merge)
        for r in self.routes:
            if r.points[0].bend_radius_mm is not None or r.points[-1].bend_radius_mm is not None:
                raise ValueError(f"{r.id} · chỉ khai báo bán kính tại đỉnh bên trong đường gấp khúc.")
            if (r.expected_from_port_id == r.expected_to_port_id
                    or not {r.expected_from_port_id, r.expected_to_port_id} <= ports
                    or not {r.from_port_id, r.to_port_id} <= (ports | {""})):
                raise ValueError("Unknown or identical planned route endpoints")
            if not pending_merge:
                length = route_values(r, positions)["lengthM"]
                if length is not None and length < 0:
                    raise ValueError("Effective route length is negative")
        cells = {c.id for c in self.cells}
        if any(c.route_id not in {r.id for r in self.routes} for c in self.reference_circuits):
            raise ValueError("Unknown reference circuit route")
        if any(not f.temperatures.keys() <= cells for f in self.frames):
            raise ValueError("Temperature frame refers to an unknown cell")
        if self.profile_id and self.profile_id not in {p.id for p in self.profiles}:
            raise ValueError("Unknown selected thermal profile")
        return self


def evaluate(design, *, original_ampacity_rules=False):
    results, erc, electrical, blockers = [], [], [], []
    bends = []
    thermal_gaps, thermal_breaches = design.time_axis_errors(), []
    ports = {p.id: p for eq in design.equipment for p in eq.ports}
    profile = next((p for p in design.profiles if p.id == design.profile_id), None)

    def row(domain, obj, metric, source, boundary, value, unit, rule, version, threshold, status, **extra):
        results.append({"id": f"{domain}/{len(obj)}:{obj}/{metric}", "domain": domain, "objectId": obj,
                        "caseId": design.case_id, "source": source, "boundary": boundary, "value": value,
                        "unit": unit, "ruleId": rule, "ruleVersion": version, "threshold": threshold,
                        "status": status, "evidenceKind": {"erc": "computed-connectivity", "electrical": "modeled", "cad": "declared-bend-fit",
                        "thermal": "derived-from-" + design.thermal_data_kind, "evidence": "declared-source"}[domain], **extra})

    for r in design.routes:
        connected = r.from_port_id == r.expected_from_port_id and r.to_port_id == r.expected_to_port_id
        for end, expected, actual in (("from", r.expected_from_port_id, r.from_port_id),
                                      ("to", r.expected_to_port_id, r.to_port_id)):
            valid = actual == expected
            label = "Đầu đi" if end == "from" else "Đầu đến"
            message = f"{label} nối đúng cổng" if valid else f"{label} {'sai cổng' if actual else 'chưa nối'} · {expected}"
            row("erc", r.id, end, r.source, f"{r.expected_from_port_id} → {r.expected_to_port_id}",
                actual or None, "port ID", "endpoint-match", "1", expected, "pass" if valid else "fail",
                portId=expected, actualPortId=actual, end=end, routeId=r.id, message=message)
            erc.append(results[-1])
            if not valid:
                blockers.append(f"{r.id} · {message}")
        values = route_values(r, ports)
        if not connected:
            values.update(voltageDropV=None, lossW=None)
        values["circuitStatus"] = "connected" if connected else "blocked-erc"
        values["currentConvention"] = CURRENT_CONVENTION
        profile_ampacity = r.ampacity_profile
        demand_a = abs(r.current_a)
        ampacity = {"demandA": demand_a, "unit": "A", "status": "missing",
                    "reason": "Thiếu giới hạn dòng theo điều kiện lắp đặt có tài liệu và vị trí tra cứu."}
        if profile_ampacity:
            allowed = profile_ampacity.allowed_a
            source = f"{profile_ampacity.document_id} · {profile_ampacity.edition} · {profile_ampacity.locator}"
            status = ("pass" if demand_a <= allowed else "fail") if connected else "blocked-erc"
            reason = {"pass": "Dòng tuyệt đối trong giới hạn khai báo.", "fail": "Dòng tuyệt đối vượt giới hạn khai báo.",
                      "blocked-erc": "Sửa kết nối ERC trước khi so dòng với giới hạn cáp."}[status]
            ampacity.update(status=status, allowedA=allowed, source=source, reason=reason,
                            installationConditions=profile_ampacity.installation_conditions,
                            documentId=profile_ampacity.document_id, edition=profile_ampacity.edition, locator=profile_ampacity.locator)
            row("electrical", r.id, "ampacity", r.source, r.boundary, demand_a if connected else None, "A",
                "declared-cable-ampacity", "1", allowed, status, ruleSource=source,
                installationConditions=profile_ampacity.installation_conditions)
            if status == "fail":
                blockers.append(f"{r.id} · {demand_a:g} A vượt dòng cho phép {allowed:g} A · {source}")
        elif not original_ampacity_rules:
            if r.ampacity_exclusion:
                ampacity.update(status="out-of-scope", reason=r.ampacity_exclusion)
            else:
                blockers.append(f"{r.id} · {ampacity['reason']}")
            row("electrical", r.id, "ampacity", r.source, r.boundary, None, "A",
                "declared-cable-ampacity", "2", None, ampacity["status"],
                scopeReason=ampacity["reason"])
        else:
            ampacity.update(scopeAtIssue="undeclared", reason="Lượt kiểm đã lưu chưa khai báo phạm vi và căn cứ dòng cho phép.")
        values["ampacity"] = ampacity
        electrical.append(values)
        bend = evaluate_bends(r, values.get("geometryMode", "xy"))
        if bend:
            bends.append(bend)
            status = bend["status"]
            source = " · ".join(bend[k] for k in ("documentId", "edition", "locator") if bend[k])
            row("cad", r.id, "bend-envelope", source, bend["scope"], status, "assessment", bend["ruleId"],
                bend["ruleVersion"], "pass", "missing" if status == "insufficient" else status,
                minimumRadiusMm=bend["minimumRadiusMm"])
            if status != "pass":
                blockers.append(f"{r.id} · bán kính uốn · {bend['reasons'][0]}")
        spatial_details = {k: values[k] for k in ("geometryMode", "missingElevations", "leadLengthMm") if k in values}
        for field, unit in (("lengthM", "m"), ("resistanceMilliohm", "mΩ"), ("voltageDropV", "V"), ("lossW", "W")):
            boundary = f"{r.expected_from_port_id} → {r.expected_to_port_id} (một chiều)" if field == "lengthM" else r.boundary
            status = "modeled" if values[field] is not None else "missing"
            if not connected and field in {"voltageDropV", "lossW"}:
                status = "blocked-erc"
            row("electrical", r.id, field, r.source, boundary, values[field], unit, "fixed-current-series", "3" if spatial_details else "2",
                None, status, currentA=r.current_a,
                temperatureC=r.temperature_c, referenceTemperatureC=r.reference_temperature_c,
                coefficientAtReference=r.conductor_milliohm_per_m, temperatureCoefficientPerK=r.temperature_coefficient_per_k,
                **spatial_details)
        if gaps := values.get("missingElevations"):
            locations = [gap["portId"] if gap["kind"] == "port" else f"đỉnh {gap['pointIndex'] + 1}" for gap in gaps]
            thermal_gaps.append(f"{r.id} · thiếu cao độ Z: " + ", ".join(locations))
        if values["effectiveMilliohmPerM"] is None:
            blockers.append(f"{r.id} · thiếu hệ số nhiệt hợp lệ để quy đổi điện trở lõi")
        if not r.source or not r.boundary or r.conductor_milliohm_per_m <= 0 or (values["lengthM"] is not None and values["lengthM"] <= 0):
            blockers.append(f"{r.id} · thiếu nguồn hoặc thông số tính điện")
    if not design.routes:
        blockers.append("Chưa có tuyến để kiểm tra ERC và điện.")

    tmax, delta = None, None
    groups = {c.id: c.group_id for c in design.cells}
    missing_frames = []
    for f in design.frames:
        values_by_group = {}
        for cell, temperature in f.temperatures.items():
            values_by_group.setdefault(groups[cell], {})[cell] = temperature
        if design.frame_coverage == "all-cells" and f.temperatures.keys() != groups.keys():
            missing_frames.append(f.time)
        if design.frame_coverage == "reported-group-extrema" and (
                values_by_group.keys() != set(groups.values()) or any(len(v) < 2 for v in values_by_group.values())):
            missing_frames.append(f.time)
        for group_id, values in sorted(values_by_group.items()):
            hot = min(values, key=lambda cell: (-values[cell], cell))
            cold = min((cell for cell in values if cell != hot), key=lambda cell: (values[cell], cell), default=hot)
            peak = values[hot]
            if tmax is None or peak > tmax["value"]:
                tmax = {"cellId": hot, "groupId": group_id, "time": f.time, "value": peak}
            spread = round(peak - values[cold], 9)
            if len(values) > 1 and (delta is None or spread > delta["value"]):
                delta = {"hotCellId": hot, "coldCellId": cold, "groupId": group_id, "time": f.time, "value": spread}
    if missing_frames:
        thermal_gaps.append("Thiếu độ phủ cell trong khung " + ", ".join(missing_frames))
    if not design.frames:
        thermal_gaps.append("Chưa có khung nhiệt.")
    if not design.thermal_source:
        thermal_gaps.append("Chưa khai báo nguồn dữ liệu nhiệt.")
    if not design.thermal_boundary:
        thermal_gaps.append("Chưa khai báo ranh giới đo nhiệt.")
    if profile is None:
        thermal_gaps.append("Chưa chọn tiêu chí nhiệt có ngưỡng Tmax và ΔT.")
    elif not profile.source:
        thermal_gaps.append("Thiếu căn cứ ngưỡng của tiêu chí nhiệt.")
    for metric, extreme, limit, unit in (("tmax", tmax, profile.max_c if profile else None, "°C"),
                                          ("delta", delta, profile.max_delta_k if profile else None, "K")):
        value = extreme["value"] if extreme else None
        status = "missing" if limit is None or value is None else ("pass" if value <= limit else "fail")
        row("thermal", design.case_id, metric, design.thermal_source, design.thermal_boundary, value, unit,
            profile.id if profile else None, profile.version if profile else None, limit, status,
            ruleSource=profile.source if profile else None, timeZone=design.time_zone, coverage=design.frame_coverage,
            incompleteFrames=missing_frames,
            **{k: v for k, v in (extreme or {}).items() if k != "value"})
        label = "Tmax" if metric == "tmax" else "ΔT"
        if value is None and design.frames:
            thermal_gaps.append(f"{label} · thiếu dữ liệu để tính.")
        if status == "fail":
            thermal_breaches.append(f"{label} · {value} {unit} > {limit} {unit}")
    thermal_reasons = thermal_gaps + thermal_breaches
    blockers.extend(thermal_reasons)
    for item in design.evidence:
        valid = item.available and bool(item.source)
        row("evidence", item.id, "available", item.source, item.label, item.available, "boolean",
            "required-source", "1", True, "pass" if valid else "missing")
        if not valid:
            blockers.append(f"{item.id} · {item.label} · thiếu bằng chứng")
    for missing in sorted(set(design.required_evidence_ids) - {e.id for e in design.evidence}):
        row("evidence", missing, "available", "", "Danh mục bằng chứng bắt buộc", False, "boolean",
            "required-source", "1", True, "missing")
        blockers.append(f"{missing} · chưa có trong hồ sơ bằng chứng bắt buộc")
    if not design.evidence:
        blockers.append("Chưa khai báo bằng chứng bắt buộc của ca tính.")
    qualification = (
        design.oem_basis.qualification(design.thermal_data_kind == "synthetic")
        if design.oem_basis else {"status": "not-required", "reasons": []}
    )
    blockers.extend(qualification["reasons"])
    references = []
    for base in design.reference_circuits:
        references.append({**base.model_dump(by_alias=True), **base.series_results(base.length_m + base.return_length_m)})
    thermal = {"tmax": tmax, "delta": delta, "assessment": "insufficient" if thermal_gaps else "unchecked",
               "reasons": thermal_reasons}
    return {**({"bends": bends} if bends else {}), "erc": erc, "electrical": electrical, "referenceCircuits": references, "thermal": thermal,
            "results": results, "blockers": blockers, "oemQualification": qualification,
            "sampleCount": sum(len(f.temperatures) for f in design.frames),
            "frameCount": len(design.frames)}
