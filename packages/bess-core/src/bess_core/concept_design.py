"""Compile product-independent BESS concepts from bounded engineering inputs."""

from math import ceil, floor, isfinite
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, FiniteFloat

from .cabinet_layout import CabinetSize, PackCount
from .cad_geometry import bounds, clash, part_shape
from .cad_maintenance import maintenance_intersection
from .cad_motion import first_contact
from .checks import evaluate
from .concept_cabinet import (CABINET_REFERENCES, CELL_ENERGY_KWH, DEFAULT_ENVELOPE, DEFAULT_RACK,
                              SHELF_PITCH, add_controls, add_coolant_service, add_motion, add_pack, add_rack_cooling,
                              case_features, cell_layout, is_liquid_cabinet)
from .concept_enclosure import add_shell, box, fascia_slots
from .evidence_digest import canonical_digest
from .models import Connection, Fixture, Model, Part, Port, Route
from .module_design import blank_module
from .repository import validate_fixture


Architecture = Literal["cabinet", "container", "station"]
Dimension = Annotated[FiniteFloat, Field(ge=0.2, le=100)]
Text = Annotated[str, Field(min_length=1, max_length=160)]
ARCHITECTURES = {
    "cabinet": ("Tủ BESS", "battery cabinet", 100.0, [0.65, 1.65, 0.62], [2.2, 2.25, 2.4]),
    "container": ("Container BESS", "container battery storage", 200.0, [0.78, 2.0, 0.82], [12.0, 2.65, 3.0]),
    "station": ("Nhà trạm BESS", "indoor battery energy storage facility", 350.0, [0.95, 2.25, 1.0], [18.0, 3.5, 9.0]),
}
CONTAINER_FORMATS = {"20DV": [6.058, 2.591, 2.438], "40HC": [12.192, 2.896, 2.438]}
CONTAINER_DIMENSIONS_URL = "https://tools.tritoncontainer.com/tritoncontainer/unitSpecs/fleet"
CHEMISTRIES = {"lfp", "lithium iron phosphate", "nmc", "lithium ion", "sodium ion", "lead acid", "flow battery"}
MAX_RACKS = 32
PANEL = 0.025
EDGE = 0.15
GAP = 0.09
TOLERANCE = 1e-7
SOURCE = "Concept Studio · giả định bố trí"


class ConceptBrief(Model):
    architecture: Architecture | None = None
    container_format: Literal["20DV", "40HC"] | None = None
    power_kw: Annotated[FiniteFloat, Field(gt=0, le=1_000_000)] | None = None
    capacity_kwh: Annotated[FiniteFloat, Field(gt=0, le=10_000_000)] | None = None
    chemistry: Text | None = None
    site: Text | None = None
    country: Text | None = None
    administrative_area: Text | None = None
    facility_type: Text | None = None
    operating_mode: Text | None = None
    oem: Text | None = None
    battery_format: Literal["prismatic-cells", "oem-pack"] | None = None
    battery_cooling: Literal["liquid", "air"] | None = None
    controls_cooling: Literal["air", "liquid"] | None = None
    controls: list[Literal["bms", "ems"]] = Field(default_factory=list, max_length=2)
    requested_checks: list[Literal["electrical", "thermal", "fluid", "motion", "fire"]] = Field(default_factory=list, max_length=5)
    ambient_temperature_c: Annotated[FiniteFloat, Field(ge=-100, le=160)] | None = None
    available_size_m: Annotated[list[Dimension], Field(min_length=3, max_length=3)] | None = None
    cabinet_size_m: CabinetSize | None = None
    pack_count: PackCount | None = None
    pack_size_m: CabinetSize | None = None
    rack_size_m: Annotated[list[Annotated[FiniteFloat, Field(ge=0.35, le=6)]], Field(min_length=3, max_length=3)] | None = None
    rack_energy_kwh: Annotated[FiniteFloat, Field(ge=0.01, le=100_000)] | None = None
    service_clearance_m: Annotated[FiniteFloat, Field(ge=0.2, le=10)] | None = None


def reference_query(brief: ConceptBrief) -> list[str]:
    words = [ARCHITECTURES[brief.architecture][1] if brief.architecture else "battery energy storage"]
    chemistry = (brief.chemistry or "").lower().replace("-", " ")
    if chemistry in CHEMISTRIES:
        words.append(chemistry)
    if brief.battery_format == "prismatic-cells":
        words.extend(("prismatic cells", "battery management"))
    if brief.battery_cooling == "liquid":
        words.extend(("liquid cooling", "cold plate"))
    return words


def _number(value):
    return type(value) in (float, int) and isfinite(value) and value > 0


def interface_compatibility(left: dict, right: dict) -> Literal["compatible", "incompatible", "unknown"]:
    """Check a proposed mate against declared interface qualifications."""
    for field in ("domain", "connectorStandard"):
        if left.get(field) and right.get(field) and left[field] != right[field]:
            return "incompatible"
    domain = left.get("domain")
    if not domain or not right.get("domain") or not left.get("connectorStandard") or not right.get("connectorStandard"):
        return "unknown"
    pair = {left.get("role"), right.get("role")}
    expected = {"dc": {"source", "sink"}, "ac": {"source", "sink"}, "mechanical": {"pin", "socket"},
                "coolant": {"outlet", "inlet"}}
    if domain not in expected or None in pair:
        return "unknown"
    if pair != expected[domain]:
        return "incompatible"
    if not left.get("sourceId") or not right.get("sourceId"):
        return "unknown"
    source, receiver = (left, right) if left["role"] in ("source", "pin", "outlet") else (right, left)
    if domain in {"dc", "ac"}:
        if domain == "dc":
            if not source.get("polarity") or not receiver.get("polarity"):
                return "unknown"
            if source["polarity"] != receiver["polarity"]:
                return "incompatible"
        keys = ("minVoltageV", "maxVoltageV", "maxCurrentA")
        if not all(_number(item.get(key)) for item in (source, receiver) for key in keys):
            return "unknown"
        if any(item["minVoltageV"] > item["maxVoltageV"] for item in (source, receiver)):
            return "unknown"
        fits = (receiver["minVoltageV"] <= source["minVoltageV"] <= source["maxVoltageV"] <= receiver["maxVoltageV"]
                and source["maxCurrentA"] <= receiver["maxCurrentA"])
        if domain == "ac":
            if not all(_number(item.get("frequencyHz")) and item.get("phases") in (1, 3) for item in (source, receiver)):
                return "unknown"
            fits = fits and (source["frequencyHz"], source["phases"]) == (receiver["frequencyHz"], receiver["phases"])
    elif domain == "mechanical":
        if not all(_number(item.get(key)) for item in (source, receiver) for key in ("nominalSizeM", "toleranceM")):
            return "unknown"
        fits = source["nominalSizeM"] + source["toleranceM"] <= receiver["nominalSizeM"] - receiver["toleranceM"]
    else:
        if not source.get("fluid") or not receiver.get("fluid") or not _number(source.get("operatingPressurePa")) or not _number(receiver.get("maxPressurePa")):
            return "unknown"
        fits = source["fluid"] == receiver["fluid"] and source["operatingPressurePa"] <= receiver["maxPressurePa"]
    return "compatible" if fits else "incompatible"


def characteristic_match(expected: dict, candidate: dict) -> bool:
    """Allow interchange only for the same part function, solid and interface envelope."""
    fields = ("code", "kind", "sizeM", "geometry")
    if any(candidate.get(key) != expected.get(key) for key in fields):
        return False
    base_interfaces = expected.get("interfaces", [])
    candidate_interfaces = candidate.get("interfaces", [])
    if not isinstance(candidate_interfaces, list) or not all(isinstance(item, dict) for item in candidate_interfaces):
        return False
    return base_interfaces == candidate_interfaces


def _reviewed_catalog(catalog):
    versions = {}
    for item in catalog:
        definition = {key: value for key, value in item.items() if key != "version"}
        if item.get("version") == canonical_digest(definition):
            versions[item["version"]] = item
    return versions


def _qualified_component(expected, catalog):
    if exact := catalog.get(expected["version"]):
        return exact
    for version in sorted(catalog):
        candidate = catalog[version]
        if not characteristic_match(expected, candidate):
            continue
        provenance = candidate.get("provenance")
        if not isinstance(provenance, dict) or provenance.get("kind") != "oem" or not provenance.get("dimensionBasis"):
            continue
        source = provenance.get("url")
        if not isinstance(source, str) or not isinstance(candidate.get("name"), str) or not isinstance(candidate.get("material"), str):
            continue
        try:
            url = urlsplit(source)
        except ValueError:
            continue
        if url.scheme == "https" and url.hostname and not url.username and not url.password:
            return candidate
    return None


def _check(identifier, label, status, detail, parts=()):
    return {"id": identifier, "label": label, "status": status, "detail": detail, "partIds": sorted(parts)}


def _edges(position, size):
    return ([value - length / 2 for value, length in zip(position, size)],
            [value + length / 2 for value, length in zip(position, size)])


def _overlap(left, right):
    return all(min(a, b) - max(c, d) > TOLERANCE for a, b, c, d in zip(left[1], right[1], left[0], right[0]))


def _variant(count, rows, rack_size, clearance, available, access_width, oem_component=None):
    columns = ceil(count / rows)
    width, height, depth = rack_size
    pcs_width = min(width, 0.8)
    required = [2 * EDGE + columns * (width + GAP) + pcs_width + GAP + access_width,
                height + 2 * EDGE, 2 * EDGE + rows * (depth + clearance)]
    if oem_component:
        x, y, z = oem_component["sizeM"]
        required[0] += x + GAP
        required[1] = max(required[1], y + 2 * EDGE)
        required[2] = max(required[2], z + 2 * EDGE)
    overflow = [max(0.0, needed - provided) for needed, provided in zip(required, available)]
    return {"id": f"rows-{rows}", "label": f"{rows} hàng · {columns} cột", "rows": rows, "columns": columns,
            "requiredSizeM": required, "fits": max(overflow) <= TOLERANCE,
            "overflowM": overflow, "footprintM2": required[0] * required[2], "serviceClearanceM": clearance}


def _component(build, code, name, kind, size, material, interfaces, *, solid, features, provenance=None):
    rules = ["cad.solid", "cad.dimensions", "cad.fit", "cad.clash", "data.specification"]
    cad = {"base": box(size), **(features or {})} if solid else None
    definition = {"code": code, "name": name, "description": name + " trong bản lắp concept",
                  "kind": kind, "sizeM": size, "material": material,
                  "provenance": provenance or {"kind": "assumption", "name": SOURCE, "dimensionBasis": "Hình học concept"},
                  "observation": "uncertain", "rules": rules, "geometry": cad, "interfaces": list(interfaces)}
    version = canonical_digest(definition)
    build[version] = {**definition, "version": version}
    source = provenance.get("url", SOURCE) if provenance and provenance["kind"] == "oem" else SOURCE
    return version, {"material": material, "source": source, **cad} if cad else None


def _add_ports(fixture, part, dc_only=False):
    x, y, z = part.position
    width, height, depth = part.size
    pins = {}
    for polarity, ratio, sign in (("positive", .2, "+"), ("negative", -.2, "−")):
        fixture.ports.append(pin := Port(id=f"{part.id}-dc-{polarity}", partId=part.id, label=f"DC {sign}",
                                         domain="dc", polarity=polarity, required=True,
                                         position=[x + width * ratio, y + height * .28, z + depth / 2]))
        pins[polarity] = pin
    if not dc_only:
        fixture.ports.append(pin := Port(id=f"{part.id}-ac", partId=part.id, label="AC", domain="ac",
                                         polarity="none", required=True, position=[x, y, z + depth / 2]))
        pins["ac"] = pin
    return pins


def _connect(fixture, start, end, route_z):
    ident = f"wire-{len(fixture.connections) + 1:02d}"
    label = f"{start.label} · {start.part_id} → {end.part_id}"
    fixture.connections.append(Connection(id=ident, label=label, fromPortId=start.id,
                                          toPortId=end.id, domain=start.domain))
    p, q = start.position, end.position
    intermediate = [[p[0], p[1], route_z], [q[0], p[1], route_z], [q[0], q[1], route_z]]
    points = [p]
    for point in [*intermediate, q]:
        if point != points[-1]:
            points.append(point)
    fixture.routes.append(Route(id="route-" + ident, connectionId=ident, label=label, points=points))


def _verify(fixture, envelope, racks, service_zones, pathways, access_zone, *, imported_shapes=None):
    imported_shapes = imported_shapes or {}
    solids = {}
    invalid = []
    mismeasured = []
    for part in fixture.parts:
        if not part.cad:
            continue
        try:
            solid = imported_shapes[part.id] if part.id in imported_shapes else part_shape(part)
            limits = bounds(solid)
        except ValueError:
            invalid.append(part.id)
            continue
        solids[part.id] = (solid, limits)
        if any(abs(hi - lo - size) > (max(0.00025, 0.001 * size) if part.id in imported_shapes else TOLERANCE)
               for lo, hi, size in zip(*limits, part.size)):
            mismeasured.append(part.id)
    parts = {part.id: part for part in fixture.parts}
    outside = [key for key, (_, (low, high)) in solids.items() if any(
        lo < base - TOLERANCE or hi > limit + TOLERANCE
        for lo, hi, base, limit in zip(low, high, *envelope)
    )]
    intersections = set()
    indeterminate = set()
    # All manufactured parts are solids. Envelopes and clearance regions remain separate geometry.
    ordered = sorted(solids, key=lambda key: solids[key][1][0][0])
    for index, left in enumerate(ordered):
        lhs, lhs_bounds = solids[left]
        for candidate in range(index + 1, len(ordered)):
            right = ordered[candidate]
            rhs, rhs_bounds = solids[right]
            if rhs_bounds[0][0] >= lhs_bounds[1][0] - TOLERANCE:
                break
            if not _overlap(lhs_bounds, rhs_bounds):
                continue
            try:
                if clash(lhs, rhs)[1] > TOLERANCE**3:
                    intersections.update((left, right))
            except ValueError:
                indeterminate.update((left, right))
    blocked_zones = set()
    uncertain_zones = set()
    blocked_paths = set()
    motion_incomplete = set()
    for rack, zone, path in zip(racks, service_zones, pathways):
        zone_bounds = _edges(zone["positionM"], zone["sizeM"])
        for part_id, (shape, limits) in solids.items():
            if part_id != rack.id and _overlap(zone_bounds, limits):
                try:
                    if maintenance_intersection(zone["positionM"], zone["sizeM"], shape)[0] == "clash":
                        blocked_zones.update((rack.id, part_id))
                except ValueError:
                    uncertain_zones.update((rack.id, part_id))
        start = [a - b for a, b in zip(path["waypoints"][0], rack.position)]
        rack_bounds = _edges(rack.position, rack.size)
        swept = rack_bounds[0], [*rack_bounds[1][:2], rack_bounds[1][2] + start[2]]
        nearby = [part_id for part_id, (_, limits) in solids.items()
                  if _overlap(swept, limits) and not part_id.startswith(rack.id + "-")]
        if nearby:
            moving = part_shape(rack)
            for part_id in nearby:
                try:
                    if first_contact(moving, solids[part_id][0], start, [0.0, 0.0, 0.0]):
                        blocked_paths.update((rack.id, part_id))
                except ValueError:
                    motion_incomplete.update((rack.id, part_id))

    erc = evaluate(fixture, "concept", 0)
    rule_failures = [item for item in erc.issues if item.verdict == "fail" or item.rule_id.startswith("route.")]
    issue_parts = {item.entity_id for item in rule_failures} & parts.keys()
    results = [
        _check("cad.solid", "Khối CAD hợp lệ", "fail" if invalid else "pass",
               f"Open CASCADE dựng {len(solids)} khối chi tiết.", invalid),
        _check("cad.dimensions", "Kích thước CAD", "fail" if mismeasured else "pass",
               "So kích thước đo trên solid với định nghĩa concept.", mismeasured),
        _check("cad.fit", "Kích thước khu vực", "fail" if outside else "pass",
               "So bao chi tiết với giới hạn không gian của brief.", outside),
        _check("cad.clash", "Giao lấn chi tiết", "fail" if intersections else "insufficient" if indeterminate else "pass",
               "Kiểm thể tích giao giữa các solid có hộp bao chồng nhau.", intersections | indeterminate),
        _check("concept.maintenance", "Vùng bảo trì trước rack", "fail" if blocked_zones else "insufficient" if uncertain_zones else "pass",
               "So vùng bảo trì khai báo với solid trong mô hình concept.", blocked_zones | uncertain_zones),
        _check("concept.installation", "Quỹ đạo đặt rack cự ly ngắn", "fail" if blocked_paths else "insufficient" if motion_incomplete else "pass",
               "Kiểm đoạn đưa rack từ vùng thao tác vào vị trí. Quỹ đạo vận chuyển từ cổng công trình chưa được kiểm.",
               blocked_paths | motion_incomplete),
        _check("concept.topology", "Đầu nối và tuyến sơ đồ", "fail" if rule_failures else "pass",
               "Kiểm miền DC/AC, cực tính, điểm neo và kết nối cấu trúc trên sơ đồ chức năng.", issue_parts),
        _check("data.specification", "Đối chứng mã linh kiện và dung sai", "insufficient",
               "Cần bản vẽ OEM, vật liệu và dung sai áp dụng cho đúng mã linh kiện."),
        _check("concept.ratings", "Định mức và phối hợp bảo vệ", "insufficient",
               "Cần cấu hình pack, điện áp và dòng định mức, thiết bị bảo vệ, tải và thông số kích cỡ dây cáp."),
        _check("concept.pccc", "PCCC và lối thoát nạn", "insufficient",
               "Cần dữ liệu công trình, điều khoản áp dụng đã được duyệt và phép kiểm tương ứng."),
    ]
    if access_zone:
        access_bounds = _edges(access_zone["positionM"], access_zone["sizeM"])
        obstacles = [part_id for part_id, (_, limits) in solids.items() if _overlap(access_bounds, limits)]
        if any(lo < base - TOLERANCE or hi > limit + TOLERANCE
               for lo, hi, base, limit in zip(*access_bounds, *envelope)):
            obstacles.append(fixture.parts[0].id)
        results.append(_check("concept.access", "Hành lang và cửa nhà trạm", "fail" if obstacles else "pass",
                              "Kiểm bao hình học hành lang và cửa. Kích thước concept chưa xác nhận quy chuẩn.", obstacles))
    return results


def _build_layout(study_id, title, architecture, available, size, clearance, access_width, count, columns,
                  approved, oem_pack, oem_component, *, industrial=False, forced_air=True):
    label = ARCHITECTURES[architecture][0]
    design = blank_module(study_id, title)
    entries = {}
    reused = set()
    matches = {}
    racks, zones, pathways = [], [], []
    coolant = []
    total_w, total_h, total_d = available
    root = "concept-site"

    def part(identifier, name, kind, position, dimensions, parent, *, interfaces=(), solid=True, code=None,
             label=None, material="Chưa xác nhận", features=None, provenance=None):
        if industrial and identifier.startswith("shell-") and provenance is None:
            reference, url = CABINET_REFERENCES["enclosure"]
            provenance = {"kind": "reference", "name": reference, "url": url,
                          "dimensionBasis": "Bố trí khung, cánh cửa và chân đế tham chiếu; kích thước theo bao concept."}
        version, cad = _component(entries, code or kind, name, kind, dimensions, material, interfaces,
                                  solid=solid, features=features, provenance=provenance)
        if version not in matches:
            matches[version] = _qualified_component(entries[version], approved)
        if shared := matches[version]:
            del entries[version]
            version = shared["version"]
            entries[version] = shared
            reused.add(version)
            name = shared["name"]
            if cad is not None:
                cad.update(material=shared["material"], source=(shared["provenance"].get("url") or SOURCE))
        value = Part.model_validate({"id": identifier, "label": label or name, "kind": kind, "position": position,
                                     "size": dimensions, "parentId": parent, "componentVersion": version, "cad": cad})
        design.parts.append(value)
        return value

    def oem_part(identifier, parent, position, source, kind):
        provenance = {"kind": "oem", "name": source["label"], "url": source["sourceUrl"],
                      "dimensionBasis": "Bao hình học đo từ STEP đúng mã " + source["model"]}
        return part(identifier, source["label"], kind, position, source["sizeM"], parent, code=source["model"],
                    provenance=provenance)

    shell = part(root, label, "concept-container", [0.0, total_h / 2, 0.0], available, None, solid=False, code=architecture)
    envelope = _edges(shell.position, available)
    floor_y = min(.11, total_h * .25) if architecture == "container" else .080 if industrial else PANEL
    floor_panel = min(.014, floor_y / 2) if architecture == "container" or industrial else PANEL
    part("shell-floor", "Sàn lắp đặt", "panel", [0.0, floor_y - floor_panel / 2, 0.0], [total_w, floor_panel, total_d], root,
         code="floor", material="Thép kết cấu" if architecture != "station" else "Chưa xác nhận")
    wall_h = total_h - PANEL
    if architecture == "station":
        part("shell-rear", "Vách khu vực", "panel", [0.0, PANEL + wall_h / 2, (PANEL - total_d) / 2],
             [total_w, wall_h, PANEL], root)
        for name, sign in (("left", -1), ("right", 1)):
            part(f"shell-{name}", "Vách khu vực", "panel",
                 [sign * (total_w - PANEL) / 2, PANEL + wall_h / 2, PANEL / 2],
                 [PANEL, wall_h, total_d - PANEL], root)
    else:
        add_shell(part, root, available, floor_y, floor_panel=floor_panel,
                  corrugate=architecture == "container", industrial=industrial)
    width, height, depth = size
    x0 = -total_w / 2 + EDGE + width / 2
    z0 = -total_d / 2 + EDGE + depth / 2
    pcs_w = min(width, 0.8)
    pcs_x = -total_w / 2 + EDGE + columns * (width + GAP) + pcs_w / 2
    access_zone = None
    if architecture == "station":
        right = total_w / 2 - PANEL
        left = max(-right, right - access_width)
        door_h = min(2.2, wall_h)
        face_z = (total_d - PANEL) / 2
        if left > -right:
            part("entry-wall", "Vách trước nhà trạm", "panel", [(left - right) / 2, PANEL + wall_h / 2, face_z],
                 [left + right, wall_h, PANEL], root, code="entry-wall")
        if wall_h > door_h:
            part("entry-header", "Đà trên cửa nhà trạm", "panel",
                 [(left + right) / 2, PANEL + (door_h + wall_h) / 2, face_z],
                 [right - left, wall_h - door_h, PANEL], root, code="entry-header")
        access_zone = {"id": "station-access", "partId": root, "label": "Hành lang tới cửa nhà trạm",
                       "positionM": [right - access_width / 2, PANEL + door_h / 2, PANEL / 2],
                       "sizeM": [access_width, door_h, total_d - PANEL]}

    dc_interface = {"id": "dc", "domain": "dc", "description": "Cực dương và cực âm DC", "ratingStatus": "unknown"}
    pcs_h = min(height * .7, 1.3)
    ac_h = min(height * .26, .44)
    if industrial:
        pcs_h, ac_h = min(pcs_h, total_h * .46), min(ac_h, total_h * .17)
    pcs_size = [pcs_w, pcs_h, depth * .8]
    pcs = part("concept-pcs", "Bộ biến đổi PCS", "pcs", [pcs_x, pcs_h / 2 + floor_y, z0],
               pcs_size, root, interfaces=[dc_interface], material="Thép sơn phủ",
               features=case_features(pcs_size) if industrial else None)
    power_pins = _add_ports(design, pcs)
    ac = part("concept-ac", "Tủ đấu nối AC", "switchgear", [pcs_x, floor_y + pcs_h + .02 + ac_h / 2, z0],
              [pcs_w, ac_h, depth * .62], root, material="Thép sơn phủ",
              interfaces=[{"id": "ac", "domain": "ac", "ratingStatus": "unknown"}])
    if oem_component:
        w, h, d = oem_component["sizeM"]
        oem_part("concept-oem-component", root, [pcs_x + (pcs_w + w) / 2 + GAP, floor_y + h / 2,
                                                EDGE + (d - total_d) / 2], oem_component, "oem-component")
    for device, name in ((pcs, "Mặt dịch vụ PCS"), (ac, "Bảng đấu nối AC")):
        x, y, z = device.position
        w, h, d = device.size
        fascia_size = [w - .026, h - .024, .008]
        if not (industrial and device is pcs):
            part(f"{device.id}-fascia", name, "device-fascia", [x, y, z + (d + fascia_size[2]) / 2], fascia_size,
                 device.id, material="Thép sơn phủ", features=fascia_slots(*fascia_size) if device is pcs else None)
    controls = add_controls(part, design, root, pcs, ac, total_h, PANEL - total_d / 2,
                            forced_air=forced_air) if industrial else {}
    service_parts = add_coolant_service(part, pcs, root, available, floor_y) if industrial else []
    design.ports.append(ac_port := Port(id="concept-ac-in", partId=ac.id, label="AC vào", domain="ac",
                                       polarity="none", required=True, position=[pcs_x, ac.position[1], z0 + ac.size[2] / 2]))
    _connect(design, power_pins["ac"], ac_port, z0 + depth * .48)
    for index in range(count):
        row, column = divmod(index, columns)
        x, z = x0 + column * (width + GAP), z0 + row * (depth + clearance)
        identifier = f"rack-{index + 1:02d}"
        rack = part(identifier, "Rack pin", "rack", [x, height / 2 + floor_y, z], size, root,
                    interfaces=[dc_interface], solid=False, label=f"Rack pin {index + 1}")
        racks.append(rack)
        post = min(.034, width / 16, depth / 16)
        for side, sign in (("left", -1), ("right", 1)):
            xp = x + sign * (width - post) / 2
            for end, zs in (("front", 1), ("rear", -1)):
                # The front datum keeps the existing part ID for saved links.
                suffix = f"-{end}" if end == "rear" else ""
                part(f"{identifier}-rail-{side}{suffix}", "Thanh đứng rack", "rail",
                     [xp, rack.position[1], z + zs * (depth - post) / 2],
                     [post, height, post], identifier, material="Thép mạ")
            for end, floor_sign in (("top", 1), ("base", -1)):
                part(f"{identifier}-rail-{side}-{end}", "Dầm dọc rack", "rail",
                     [xp, rack.position[1] + floor_sign * (height - post) / 2, z],
                     [post, post, depth - 2 * post], identifier, material="Thép mạ")
        pack_count = max(1, min(6, floor(height / .23)))
        pack_pitch = (height - .05) / pack_count
        pack_size = [width - .08, pack_pitch - .025, depth - .07]
        rack_packs = []
        if industrial:
            cell_columns, cell_rows, shelves = cell_layout(size)
            pack_count = shelves if cell_columns and cell_rows and controls else 0
            pack_pitch = SHELF_PITCH
            pack_size = [width - .08, pack_pitch - .022, depth - .07]
        if oem_pack:
            measured = oem_pack["sizeM"]
            pack_count = max(1, min(6, floor((height - .05) / (measured[1] + .026))))
            pack_pitch = (height - .05) / pack_count
            if "packsPerRack" in oem_pack:
                pack_count = min(oem_pack["packsPerRack"], pack_count)
        for pack_index in range(pack_count):
            y = floor_y + .025 + (pack_index + .5) * pack_pitch
            key = f"{identifier}-pack-{pack_index + 1:02d}"
            if industrial:
                rack_packs.append(add_pack(part, design, rack, key, [x, y, z], pack_size,
                                          cell_columns, cell_rows, terminals=controls))
                continue
            if oem_pack:
                oem_part(key, identifier, [x, y, z], oem_pack, "module")
                shelf = .012
                part(f"{key}-shelf", "Kệ đỡ module", "rail", [x, y - (measured[1] + shelf) / 2, z],
                     [width - 2 * post, shelf, depth - 2 * post], identifier, material="Thép mạ")
                continue
            part(key, "Pack pin", "module", [x, y, z], pack_size, identifier,
                 solid=False, label=f"Pack pin {pack_index + 1}", code="pack")
            part(key + "-tray", "Khay pack", "tray", [x, y - (pack_size[1] - .014) / 2, z],
                 [pack_size[0], .014, pack_size[2]], key)
            for side, sign in (("left", -1), ("right", 1)):
                runner_w = (.08 - 2 * post) / 2
                part(f"{key}-runner-{side}", "Ray đỡ pack", "rail",
                     [x + sign * (pack_size[0] + runner_w) / 2, y - (pack_size[1] - .014) / 2, z],
                     [runner_w, .014, pack_size[2]], key, material="Thép mạ")
            assembly_y = y + .004
            bank_len = (pack_size[2] - .05) / 2
            for bank_index, direction in enumerate((-1, 1), 1):
                part(f"{key}-bank-{bank_index}", "Cụm pin tham số", "battery-bank",
                     [x, assembly_y, z + direction * (bank_len + .016) / 2],
                     [pack_size[0] - .04, pack_size[1] - .04, bank_len], key)
            part(key + "-lid", "Nắp pack", "lid", [x, y + (pack_size[1] - .008) / 2, z],
                 [pack_size[0], .008, pack_size[2]], key)
            fascia_size = [pack_size[0], pack_size[1] - .022, .009]
            part(key + "-fascia", "Mặt pack pin", "pack-fascia", [x, y + .003, z + (pack_size[2] - .009) / 2],
                 fascia_size, key, material="Thép sơn phủ", features=fascia_slots(*fascia_size))
        dc = _add_ports(design, rack, dc_only=True)
        if industrial:
            coolant.extend(add_rack_cooling(part, design, rack, rack_packs, dc))
        for polarity, offset in (("positive", .035), ("negative", .064)):
            _connect(design, dc[polarity], power_pins[polarity], z + depth / 2 + offset)
        zones.append({"id": f"service-{identifier}", "partId": identifier, "label": "Vùng thao tác trước rack",
                      "positionM": [x, rack.position[1], z + (depth + clearance) / 2], "sizeM": [width, height, clearance]})
        pathways.append({"id": f"install-{identifier}", "partId": identifier, "label": "Đưa rack từ vùng thao tác",
                         "waypoints": [[x, rack.position[1], z + clearance], rack.position]})

    validate_fixture(design)
    checks = _verify(design, envelope, racks, zones, pathways, access_zone)
    layout = {"maintenance": zones, "installation": pathways, "access": access_zone}
    if industrial:
        layout.update(coolant=coolant, coolantEquipment=service_parts, motion=add_motion(design.parts, clearance))
    return design, list(entries.values()), checks, layout, sorted(reused)


def compile_concept(study_id: str, title: str, brief: ConceptBrief, *, catalog=(), preference="compact",
                    oem_pack=None, oem_component=None) -> tuple[Fixture, dict, list[dict], list[dict]]:
    """Compile a container or station. Live cabinets use verified specifications and explicit positions."""
    if (brief.architecture or ("container" if brief.container_format else "cabinet")) == "cabinet":
        from .models import DesignError

        raise DesignError("cabinet_evidence_missing", "Tủ BESS cần kích thước và bố trí gắn với bằng chứng đã đối chiếu.")
    return compile_reference_concept(study_id, title, brief, catalog=catalog, preference=preference,
                                     oem_pack=oem_pack, oem_component=oem_component)


def compile_reference_concept(study_id: str, title: str, brief: ConceptBrief, *, catalog=(), preference="compact",
                              oem_pack=None, oem_component=None) -> tuple[Fixture, dict, list[dict], list[dict]]:
    """Compile a reference fixture for historical CAD checks and registered solver tests."""
    architecture = brief.architecture or ("container" if brief.container_format else "cabinet")
    label, _, default_energy, default_rack, default_space = ARCHITECTURES[architecture]
    industrial = is_liquid_cabinet(brief, architecture)
    if industrial:
        default_rack, default_space = DEFAULT_RACK, DEFAULT_ENVELOPE
        oem_pack = None
    format_size = CONTAINER_FORMATS.get(brief.container_format) if architecture == "container" else None
    size = brief.rack_size_m or default_rack
    # shortcut: slot sizing assumes a declared or reference rack energy, use OEM pack configuration when verified.
    cells = 0
    if industrial:
        columns, rows, shelves = cell_layout(size)
        cells = columns * rows * shelves
    energy_per_rack = cells * CELL_ENERGY_KWH if industrial and cells else brief.rack_energy_kwh or default_energy
    available = brief.available_size_m or format_size or default_space
    capacity = brief.capacity_kwh or energy_per_rack
    if oem_pack:
        measured = oem_pack["sizeM"]
        size = [max(required, provided) for required, provided in zip(
            [measured[0] + .08, measured[1] + .076, measured[2] + .07], size)]
        if nominal := oem_pack.get("energyKwh"):
            max_slots = max(1, min(6, floor((size[1] - .05) / (measured[1] + .026))))
            capacity = brief.capacity_kwh or nominal
            needed = ceil(capacity / nominal)
            slots = min(ceil(needed / ceil(needed / max_slots)), max_slots)
            oem_pack = {**oem_pack, "packsPerRack": slots}
            energy_per_rack = nominal * slots
    clearance = brief.service_clearance_m or 0.85
    access_width = max(clearance, 1.2) if architecture == "station" else 0.0
    required_count = ceil(capacity / energy_per_rack)
    rack_limit = min(MAX_RACKS, max(1, 420 // max(1, cells * 4))) if industrial else MAX_RACKS
    count = min(required_count, rack_limit)
    options = [_variant(count, rows, size, clearance, available, access_width, oem_component)
               for rows in range(1, min(3, count) + 1)]
    def rank(item):
        criterion = {"fewer_rows": item["rows"], "shorter_width": item["requiredSizeM"][0]}.get(preference, item["footprintM2"])
        return not item["fits"], sum(item["overflowM"]), criterion, item["footprintM2"], item["rows"]

    options.sort(key=rank)
    approved = _reviewed_catalog(catalog)
    attempts = []
    chosen, fallback = None, None
    recoverable = {"cad.fit", "cad.clash", "concept.maintenance", "concept.installation", "concept.access"}
    for option in options:
        if attempts and not option["fits"]:
            break
        built = _build_layout(study_id, title, architecture, available, size, clearance, access_width,
                              count, option["columns"], approved, oem_pack, oem_component,
                              industrial=industrial, forced_air=brief.controls_cooling != "liquid")
        failed = [check["id"] for check in built[2] if check["status"] == "fail"]
        option["failedChecks"] = failed
        attempts.append({"variantId": option["id"], "failed": failed, "raisedRoutes": False})
        if fallback is None:
            fallback = (option, built)
        if not failed:
            chosen = (option, built)
            break
        if not (set(failed) & recoverable):
            break
    chosen, (design, entries, checks, layout, reused) = chosen or fallback
    both_fit = chosen["fits"] and required_count <= rack_limit and not any(check["status"] == "fail" for check in checks)
    basis = {"fewer_rows": "ít hàng", "shorter_width": "bề rộng nhỏ"}.get(preference, "diện tích sử dụng thấp")
    chosen_reason = (f"Nằm trong bao không gian và ưu tiên {basis}."
                     if both_fit and chosen is options[0] else
                     "Đã kiểm lại biến thể sau khi bố trí ban đầu chưa đạt phép kiểm hình học."
                     if both_fit else "Hiển thị phương án gần nhất để xử lý các giới hạn về không gian hoặc quy mô.")
    root = design.parts[0].id
    if not chosen["fits"]:
        checks.append(_check("concept.layout", "Chỗ bố trí và bảo trì", "fail",
                             "Khu vực không chứa đủ thiết bị và chiều sâu thao tác đã khai báo.", [root]))
    if required_count > rack_limit:
        checks.append(_check("concept.capacity", "Phạm vi bố trí concept", "insufficient",
                             f"Yêu cầu tương đương {required_count} rack. Bản nháp chỉ mô hình hóa {count} rack.", [root]))
    if industrial:
        checks.append(_check("concept.coolant", "Vòng làm mát cell và rack", "insufficient" if layout["coolant"] else "fail",
                             "Đã dựng rãnh lạnh, ống nhánh và cổ góp. Cần lưu lượng, tải nhiệt và thông số vật liệu để kiểm."
                             if layout["coolant"] else "Bao lắp không có chỗ cho khay cell và khoang điều khiển.", [root]))
    assumptions = ["Kích thước và vật liệu linh kiện là dữ liệu concept cho tới khi đối chiếu đúng mã OEM.",
                   "Tuyến thể hiện cấu trúc kết nối. Cần kiểm đường cáp, gá đỡ, bán kính uốn và định mức khi chọn thiết bị."]
    assumptions.extend(text for unknown, text in (
        (brief.architecture is None, f"Chưa chọn kiến trúc, dùng {label.lower()} để phác thảo."),
        (brief.available_size_m is None and not format_size, "Dùng kích thước khu vực minh họa theo loại kiến trúc."),
        (brief.rack_energy_kwh is None and not (oem_pack and oem_pack.get("energyKwh")),
         f"Dùng {energy_per_rack:g} kWh/rack chỉ để ước lượng số vị trí."),
        (brief.service_clearance_m is None, f"Dùng {clearance:g} m trước rack cho so sánh bố trí concept."),
        (brief.capacity_kwh is None, "Chưa có dung lượng yêu cầu, dựng một rack minh họa."),
        (oem_component is not None, "Linh kiện OEM được đặt riêng để kiểm chỗ lắp. Cần xác nhận vai trò và đầu nối trước khi đấu vào hệ thống."),
    ) if unknown)
    if industrial:
        assumptions.extend([
            "Cell lăng trụ lớp 280 Ah dùng bao tham chiếu công khai. Vị trí cực, 3,2 V danh định và cách nhóm dùng cho concept.",
            "Đầu cấp và hồi nối theo từng cold plate. Cần chọn bơm, bộ trao đổi nhiệt và chốt tuyến vòng ngoài.",
            "Các bo PCB là bố trí chức năng. Điện áp chuỗi, phối hợp bảo vệ, cách điện và giới hạn điều độ cần dữ liệu thiết bị.",
        ])
    facts = [{"name": name, "value": value, "basis": basis} for name, value, basis in (
        ("Kiến trúc", label, "Yêu cầu" if brief.architecture else "Giả định bố trí"),
        ("Công suất yêu cầu", f"{brief.power_kw:g} kW" if brief.power_kw is not None else "Chưa xác nhận", "Brief"),
        ("Dung lượng yêu cầu", f"{brief.capacity_kwh:g} kWh" if brief.capacity_kwh is not None else "Chưa xác nhận", "Brief"),
        ("Công nghệ", brief.chemistry or "Chưa xác nhận", "Brief"),
        ("Địa điểm", brief.site or brief.administrative_area or "Chưa xác nhận", "Brief"),
        ("Mã hoặc hãng cần đối chiếu", brief.oem or "Chưa xác nhận", "Brief"),
    )]
    if format_size:
        facts.append({"name": "Kiểu vỏ container", "value": brief.container_format, "basis": "Bao ngoài tham chiếu",
                      "url": CONTAINER_DIMENSIONS_URL})
    if industrial:
        facts.extend({"name": name, "value": "Tham chiếu thiết kế", "basis": "Tài liệu công khai của hãng", "url": url}
                     for name, url in CABINET_REFERENCES.values())
    review = {"version": 1, "attempts": attempts, "checks": checks, "assumptions": assumptions, "variants": options,
              "selectedVariant": chosen["id"], "selectionReason": chosen_reason, "reusedComponents": reused,
              "layout": layout}
    return design, review, entries, facts
