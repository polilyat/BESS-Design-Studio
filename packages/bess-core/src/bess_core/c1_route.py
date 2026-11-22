"""C1 design-route geometry and bounded M01/E38 evidence used by Studio."""

import json
import math

from .c1_route_exports import export_c1_dxf, export_c1_report
from .models import DesignError


C1_FRAME_ID = "c1-local-mm-v1"
ROUTE_ID = "dc-route-01"
SOURCE_PORT = "rack-05-dc-plus"
PCS_PLUS = "pcs-01-dc-plus"
PCS_MINUS = "pcs-01-dc-minus"
C1_DEFAULTS = {
    "routeFrame": C1_FRAME_ID,
    "rackOffset": 0,
    "moduleOffset": 0,
    "p1Y": 1800,
    "p2Y": 1750,
    "targetPort": PCS_PLUS,
    "wallOpening": False,
}
_BOUNDS = {"rackOffset": (-400, 850), "moduleOffset": (-250, 250), "p1Y": (1250, 2378), "p2Y": (1250, 2378)}
_SHA256 = "d5a07cc921397bf1ad291bcc6d72b14263ef42c0b93d8b47908daa79c1bfa152"
_GLB_SOURCE = "02_BESS_Engineering_Archive_01.zip / Library_Recent/BESSFit_40HC_CONCEPT_C1_cutaway_compact.glb"
# World bounds of castings in GLB metres and their rounded C1 dimensions in mm.
_CONTROLS = (
    (23, (0, 0, 0), (0, 0, 0)),
    (27, (12.192000579, 0, 0), (12192, 0, 0)),
    (25, (0, 0, -2.438000116), (0, 2438, 0)),
    (24, (0, 2.896000138, 0), (0, 0, 2896)),
)
_TEMP_C = {"pouch-1": 34.40, "pouch-2": 26.55, "pouch-3": 25.21}
_THERMAL_LIMITS = {"strict": (33, 8), "wide": (36, 10)}


def _box(x0, x1, y0, y1, z0, z1):
    return {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "z0": z0, "z1": z1}


_SHELL = _box(0, 12192, 0, 2438, 0, 2896)
_RACK = _box(4750, 5788, 130, 1356, 180, 2700)
_MODULE = _box(4840, 5698, 218, 1276, 1450, 1685)
_PCS = _box(6400, 7000, 3404, 3900, 250, 2130)
_FLOOR = _box(178, 12014, 60, 2378, 160, 180)
_REAR_WALL = _box(178, 8750, 2358, 2438, 180, 2786)
_OPENING = _box(5740, 5860, 2358, 2438, 1140, 1260)


def _invalid(field, reason):
    raise DesignError("invalid_c1_input", f"{field} · {reason}", field=field)


def _in_range(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi


def _cad_inputs(cad):
    if not isinstance(cad, dict):
        _invalid("cad", "Cần một đối tượng tham số CAD.")
    unknown = cad.keys() - C1_DEFAULTS.keys()
    if unknown:
        _invalid(min(unknown, key=str), "Tham số CAD chưa được hỗ trợ.")
    values = {**C1_DEFAULTS, **cad}
    if values["routeFrame"] != C1_FRAME_ID:
        _invalid("routeFrame", "Cần hệ tọa độ thiết kế C1.")
    if values["targetPort"] not in ("", PCS_PLUS, PCS_MINUS):
        _invalid("targetPort", "Cần mã cổng PCS 1 hoặc chuỗi rỗng cho đầu hở.")
    if type(values["wallOpening"]) is not bool:
        _invalid("wallOpening", "Cần giá trị đúng hoặc sai.")
    for field, (lo, hi) in _BOUNDS.items():
        if field == "p2Y" and values["wallOpening"]:
            hi = _OPENING["y0"] - 1
        value = values[field]
        if not _in_range(value, lo, hi) or value % 1:
            _invalid(field, f"Cần số nguyên trong khoảng {lo}–{hi} mm.")
        values[field] = int(value)
    return values


def _registration():
    def c1(glb):
        x, y, z = glb
        return 1000 * x, -1000 * z, 1000 * y

    residual = max(math.dist(c1(glb), expected) for _, glb, expected in _CONTROLS)
    tolerance = .001
    return {
        "status": "design-registered",
        "verified": residual <= tolerance,
        "physicalVerified": False,
        "source": _GLB_SOURCE,
        "sha256": _SHA256,
        "locator": "GLB nodes 23–30 · CornerCasting; 129–132 · Rack 05; 2628 · PCS 1 / front_door",
        "origin": "Góc dưới của CornerCasting_000_REFERENCE_ONLY",
        "axes": "+X dọc container, +Y từ Rack 05 về phía PCS, +Z lên cao",
        "units": "mm",
        "transform": "GLB (x, y, z) m → C1 (1000x, −1000z, 1000y) mm",
        "maxResidualMm": residual,
        "toleranceMm": tolerance,
        "controls": [{"node": node, "glb": list(glb), "c1": list(expected)} for node, glb, expected in _CONTROLS],
        "limits": "Sai số quy đổi và làm tròn hình bao C1. Cần đầu cốt OEM, cao độ thực đo và phê duyệt xuyên vách.",
    }


def _ports(rack):
    def port(id_, label, point, asset, polarity, provenance):
        return {"id": id_, "label": label, "point": point, "assetId": asset, "polarity": polarity, "provenance": provenance}

    pcs_face = "Điểm neo thiết kế trên mặt −Y cửa PCS 1 · GLB node 2628 / front_door"
    return {
        SOURCE_PORT: port(SOURCE_PORT, "Rack 05 DC+", [(rack["x0"] + rack["x1"]) // 2, rack["y1"], 1200], "rack-05", "+",
                          "Điểm neo thiết kế trên mặt +Y của khung Rack 05 · GLB nodes 129–132"),
        PCS_PLUS: port(PCS_PLUS, "PCS 1 DC+", [6550, 3415, 1200], "pcs", "+", pcs_face),
        PCS_MINUS: port(PCS_MINUS, "PCS 1 DC−", [6850, 3415, 1200], "pcs", "−", pcs_face),
    }


def _obstacles(with_opening):
    rear = [_REAR_WALL.copy()]
    if with_opening:
        x0, x1, z0, z1 = (_OPENING[key] for key in ("x0", "x1", "z0", "z1"))
        rear = [
            {**_REAR_WALL, "x1": x0}, {**_REAR_WALL, "x0": x1},
            {**_REAR_WALL, "x0": x0, "x1": x1, "z1": z0},
            {**_REAR_WALL, "x0": x0, "x1": x1, "z0": z1},
        ]
    return [
        {"id": "c1-passage-door", "label": "Cửa ngăn khoang C1",
         "boxes": [_box(6110, 6140, 1405, 2353, 185, 2455)],
         "locator": "GLB node 94 · BATTERY_AUX_PASSAGE_DOOR_UNRATED"},
        {"id": "c1-bulkhead", "label": "Vách ngăn khoang C1",
         "boxes": [_box(6080, 6140, 80, 1400, 180, 2786), _box(6080, 6140, 1400, 2358, 2460, 2786)],
         "locator": "GLB nodes 95–96 · BATTERY_AUX_BULKHEAD_UNRATED / HEADER_UNRATED"},
        {"id": "c1-rear-wall", "label": "Vách và lớp lót phía PCS", "boxes": rear,
         "locator": "GLB nodes 86/89 · REAR_CORRUGATED_PANEL_A_CONCEPT / REAR_LINING_A_THICKNESS_ASSUMED"},
    ]


def _intersect(a, b, box):
    lo, hi = 0.0, 1.0
    for axis, start, end in zip("xyz", a, b, strict=True):
        lower, upper = box[axis + "0"], box[axis + "1"]
        delta = end - start
        if not delta:
            if not lower <= start <= upper:
                return None
            continue
        t0, t1 = sorted(((lower - start) / delta, (upper - start) / delta))
        lo, hi = max(lo, t0), min(hi, t1)
        if lo > hi:
            return None
    midpoint = (lo + hi) / 2
    return [start + (end - start) * midpoint for start, end in zip(a, b, strict=True)]


def _rules(cad, rack, route, obstacles):
    p1, p2 = route["vertices"][1:3]

    def rule(id_, label, value, minimum, object_id, source_id="rack-clearance"):
        return {"id": id_, "label": label, "value": value, "min": minimum, "unit": "mm", "objectId": object_id,
                "sourceId": source_id, "pass": value >= minimum}

    rear_aisle = _REAR_WALL["y0"] - rack["y1"]
    far_x = min(p2[0], rack["x1"])
    route_y = p1[1] + (p2[1] - p1[1]) * (far_x - p1[0]) / (p2[0] - p1[0])
    clearance = min(p1[1], route_y) - rack["y1"]
    offset = cad["moduleOffset"]
    fit = min(_MODULE["y0"] + offset - _RACK["y0"], _RACK["y1"] - _MODULE["y1"] - offset)
    rules = [
        rule("aisle", "Lối thao tác trước Rack 05", rear_aisle, 900, "rack-05"),
        rule("rack-fit", "Rack 05 so với mép sàn phía sau", rack["y0"] - _FLOOR["y0"], 0, "rack-05"),
        rule("route-clearance", "Đoạn P1–P2 với mặt Rack 05", clearance, 200, ROUTE_ID, "route-clearance"),
        rule("module-fit", "Cụm pin 04 trong khung Rack 05", fit, 0, "module-05"),
    ]
    vertices = route["vertices"]
    segments = list(zip(vertices, vertices[1:]))
    conflicts = []
    for obstacle in obstacles:
        contact = next(
            ((i, point) for i, (a, b) in enumerate(segments) for box in obstacle["boxes"]
             if (point := _intersect(a, b, box)) is not None),
            None,
        )
        detail = obstacle["locator"]
        if contact is not None:
            index, point = contact
            segment = route["vertexIds"][index:index + 2]
            conflicts.append({"objectId": obstacle["id"], "segmentIds": segment, "point": point, "locator": detail})
            xyz = " / ".join(f"{v:.3f}".rstrip("0").rstrip(".") for v in point)
            detail = f"{' → '.join(segment)} · XYZ {xyz} mm · {detail}"
        rules.append({"id": obstacle["id"], "label": obstacle["label"], "objectId": obstacle["id"],
                      "sourceId": "route-clearance", "value": int(contact is not None), "max": 0,
                      "unit": "giao cắt", "pass": contact is None, "detail": detail})
    return rules, conflicts


def _thermal(profile):
    if not isinstance(profile, str) or profile not in _THERMAL_LIMITS:
        _invalid("thermalProfile", "Chọn strict hoặc wide.")
    max_limit, delta_limit = _THERMAL_LIMITS[profile]
    max_cell = max(_TEMP_C, key=_TEMP_C.__getitem__)
    min_cell = min(_TEMP_C, key=_TEMP_C.__getitem__)
    peak = _TEMP_C[max_cell]
    delta = round(peak - _TEMP_C[min_cell], 2)
    return {
        "profile": profile, "tMaxC": peak, "deltaTK": delta, "maxCell": max_cell, "minCell": min_cell,
        "maxLimitC": max_limit, "deltaLimitK": delta_limit, "maxPass": peak <= max_limit, "deltaPass": delta <= delta_limit,
        "temperatureC": _TEMP_C.copy(), "timeS": 120, "authority": "fixture",
        "source": "docs/SIMSCAPE_STUDIO.md:59–65 · simscape-three-pouch-thermal · MATLAB R2026b Update 1 · 14/11/2026",
    }


def evaluate_c1(cad: dict, current_a: float = 20, thermal_profile: str = "strict") -> dict:
    """Evaluate one design-level route against the C1 assembly and replay evidence."""
    values = _cad_inputs(cad)
    if not _in_range(current_a, .01, 10_000):
        _invalid("currentA", "Cần dòng giả định trong khoảng 0,01–10.000 A.")
    thermal = _thermal(thermal_profile)
    offset = values["rackOffset"]
    rack = {**_RACK, "y0": _RACK["y0"] + offset, "y1": _RACK["y1"] + offset}
    module_offset = offset + values["moduleOffset"]
    module = {**_MODULE, "y0": _MODULE["y0"] + module_offset, "y1": _MODULE["y1"] + module_offset}
    with_opening = values["wallOpening"]
    ports = _ports(rack)
    source, target = ports[SOURCE_PORT], ports.get(values["targetPort"])
    vertices = [source["point"].copy(), [source["point"][0], values["p1Y"], 1200],
                [5800 if with_opening else 6500, values["p2Y"], 1200]]
    vertex_ids = [SOURCE_PORT, "P1", "P2"]
    opening = None
    if with_opening:
        vertices.extend([[5800, _OPENING["y0"], 1200], [5800, _OPENING["y1"], 1200]])
        vertex_ids.extend(["c1-wall-entry", "c1-wall-exit"])
        opening = {**_OPENING, "status": "proposed", "widthMm": 120, "heightMm": 120}
    if target:
        vertices.append(target["point"].copy())
        vertex_ids.append(target["id"])
    length = sum(math.dist(a, b) for a, b in zip(vertices, vertices[1:])) if target else None
    polarity = target is not None and source["polarity"] == target["polarity"]
    route = {"id": ROUTE_ID, "sourcePort": source, "targetPort": target, "requiredPortId": PCS_PLUS,
             "selectedPortId": values["targetPort"], "vertices": vertices, "vertexIds": vertex_ids,
             "connected": target is not None, "polarityPass": polarity, "lengthMm": length, "opening": opening}
    obstacles = _obstacles(with_opening)
    rules, conflicts = _rules(values, rack, route, obstacles)
    registration = _registration()
    geometry_pass = registration["verified"] and route["connected"] and all(rule["pass"] for rule in rules)
    resistance_milliohm = 1.724 * (length / 1000.0) + .2 if length is not None else None
    electrical = {
        "currentA": current_a, "resistanceMilliOhm": resistance_milliohm,
        "dropV": current_a * resistance_milliohm / 1000 if resistance_milliohm is not None else None,
        "lossW": current_a ** 2 * resistance_milliohm / 1000 if resistance_milliohm is not None else None,
        "status": "open" if target is None else "connected" if polarity else "wrong-polarity",
        "resistancePerMetreMilliOhm": 1.724, "fixedResistanceMilliOhm": .2,
        "source": "Review-05 / Mo-hinh-tuyen-r1.xlsx · M01 / tuyen-cap.html:310–327 · mô hình một dây DC",
    }
    return {
        "frameId": C1_FRAME_ID, "modelKey": json.dumps(values, separators=(",", ":")), "inputs": values,
        "registration": registration, "route": route, "ports": ports,
        "equipment": {"container": _SHELL.copy(), "rack-05": rack, "module-05": module, "pcs": _PCS.copy()},
        "obstacles": obstacles, "rules": rules, "conflicts": conflicts, "geometryPass": geometry_pass,
        "lengthMm": length, "aisleMm": rules[0]["value"], "routeClearanceMm": rules[2]["value"], "moduleFitMm": rules[3]["value"],
        "electrical": electrical, "thermal": thermal,
        "conceptEligible": geometry_pass and polarity and thermal["maxPass"] and thermal["deltaPass"],
        "technicalReady": False,
    }
