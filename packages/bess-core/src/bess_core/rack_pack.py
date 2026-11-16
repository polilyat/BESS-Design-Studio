"""Mechanical concept derived from a reference photo. Dimensions are layout assumptions."""

from hashlib import sha256
from itertools import combinations
import json

from .cad_geometry import bounds, clash, part_shape
from .models import Fixture, Part
from .module_design import blank_module

PROFILE = "rack-pack-photo"
RULES = {
    "cad.dimensions": "Kích thước CAD khớp định nghĩa trong kho",
    "cad.solid": "Khối CAD hợp lệ",
    "cad.fit": "Nằm trong bao lắp đặt",
    "cad.clash": "Không giao thể tích với chi tiết khác",
    "data.specification": "Thông số và vật liệu cần đối chứng",
}


def _box(offset, size):
    return {"shape": "box", "offset": offset, "size": size}


def _designs():
    # X: width, Y: height, Z: rear to front. Design coordinates are in metres.
    return (
        ("base", "Đáy khay", "tray", [.440, .004, .520], [0, .002, 0], "Tấm kim loại", []),
        ("lid", "Nắp trên", "lid", [.440, .003, .520], [0, .1785, 0], "Tấm kim loại", []),
        ("side", "Vách bên", "panel", [.003, .172, .512], [-.2185, .090, 0], "Tấm kim loại", [
            _box([0, 0, .02], [.005, .028, .080]),
        ]),
        ("rear", "Vách sau thông gió", "panel", [.433, .172, .004], [0, .090, -.258], "Tấm kim loại", [
            _box([col * .072, .004 + row * .027, 0], [.056, .015, .006])
            for row in (-2, -1, 0, 1, 2) for col in (-1.5, -.5, .5, 1.5)
        ]),
        ("front", "Mặt trước thông gió", "panel", [.470, .172, .004], [0, .090, .258], "Tấm kim loại", [
            _box([sign * .110, -.012 + row * .014, 0], [.065, .007, .006])
            for sign in (-1, 1) for row in (-2, -1, 0, 1, 2)
        ]),
        ("bank", "Cụm pin dạng khối", "battery-bank", [.186, .115, .354], [-.100, .0725, -.035], "Chưa xác nhận", []),
        ("bank-top", "Tấm che cụm pin", "bank-top", [.186, .001, .354], [-.100, .1305, -.035], "Chưa xác nhận", []),
        ("pad", "Miếng tiếp điểm minh họa", "terminal-pad", [.045, .003, .026], [-.145, .1325, -.170], "Chưa xác nhận", []),
        ("bms", "Bo BMS", "bms", [.151, .068, .012], [0, .077, .163], "Chưa xác nhận", []),
        ("handle", "Tay nắm", "handle", [.012, .092, .018], [-.203, .093, .269], "Chưa xác nhận", []),
        ("terminal-positive", "Cọc DC (+)", "dc-positive", [.026, .026, .022], [.075, .136, .271], "Chưa xác nhận", []),
        ("terminal-negative", "Cọc DC (−)", "dc-negative", [.026, .026, .022], [-.075, .136, .271], "Chưa xác nhận", []),
    )


def library(reference=None, observations=None):
    source = {"kind": "photo" if reference else "assumption", **(reference or {})}
    entries = []
    for code, label, kind, size, position, material, cutouts in _designs():
        entry = {"code": code, "name": label, "kind": kind, "sizeM": size, "positionM": position,
                 "material": material, "provenance": source, "rules": list(RULES),
                 "observation": (observations or {}).get(code, "uncertain"),
                 "geometry": {"base": _box([0.0, 0.0, 0.0], size), "cutouts": cutouts}}
        entries.append({**entry, "version": _version(entry)})
    return entries


def _version(entry):
    return sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def assemble(study_id, title, entries) -> Fixture:
    design = blank_module(study_id, title)
    design.parts.append(Part(id="rack-pack", label="Pack pin dạng rack", kind="module",
                             position=[0., .090, .012], size=[.470, .180, .554]))
    for item in entries:
        code = item["code"]
        position = item["positionM"]
        instances = [(code, position)]
        if code in {"side", "bank", "bank-top", "handle"}:
            instances.append((code + "-right", [-position[0], *position[1:]]))
        elif code == "pad":
            instances = [(f"pad-{col + 1}-{row + 1}", [x, position[1], position[2] + row * .058])
                         for col, x in enumerate((-.145, -.055, .055, .145)) for row in range(6)]
        for part_id, at in instances:
            design.parts.append(Part.model_validate({"id": part_id, "label": item["name"], "kind": item["kind"],
                "position": at, "size": item["sizeM"], "parentId": "rack-pack", "componentVersion": item["version"],
                "cad": {"material": item["material"], "source": "", **item["geometry"]}}))
    return design


def verify(design, entries, *, envelope=((-.235, 0., -.265), (.235, .180, .295))):
    revisions = {item["version"]: item for item in entries
                 if item["version"] == _version({key: value for key, value in item.items() if key != "version"})}
    shapes, invalid = {}, []
    for part in design.parts[1:]:
        try:
            shapes[part.id] = part_shape(part)
        except ValueError:
            invalid.append(part.id)
    by_id = {part.id: part for part in design.parts[1:]}
    mismatches = []
    for part_id, solid in shapes.items():
        entry = revisions.get(by_id[part_id].component_version)
        low, high = bounds(solid)
        if entry is None or any(abs(hi - lo - size) > 1e-6 for lo, hi, size in zip(low, high, entry["sizeM"])):
            mismatches.append(part_id)
    outside = [part_id for part_id, solid in shapes.items() if any(
        low < expected_low - 1e-6 or high > expected_high + 1e-6
        for low, high, expected_low, expected_high in zip(*bounds(solid), *envelope))]
    collisions = sorted({part_id for a, b in combinations(shapes, 2)
                         if clash(shapes[a], shapes[b])[1] > 1e-12 for part_id in (a, b)})

    def result(code, status, detail, part_ids=()):
        return {"id": code, "label": RULES.get(code, "Sơ đồ điện và bảo vệ"), "status": status,
                "detail": detail, "partIds": sorted(part_ids)}

    return [
        result("cad.solid", "fail" if invalid else "pass",
               f"Open CASCADE kiểm {len(shapes)}/{len(design.parts) - 1} chi tiết.", invalid),
        result("cad.dimensions", "fail" if mismatches else "pass",
               "Đối chiếu phiên bản linh kiện và đo kích thước từng khối CAD.", mismatches),
        result("cad.fit", "fail" if outside else "pass", "Kiểm thành phần trong bao cơ khí giả định.", outside),
        result("cad.clash", "fail" if collisions else "pass", "Kiểm giao thể tích giữa các chi tiết CAD.", collisions),
        result("data.specification", "insufficient",
               f"{len(entries)} định nghĩa linh kiện dùng kích thước bố trí giả định. Cần bản vẽ, dung sai và mã OEM."),
        result("electrical.unconfirmed", "insufficient",
               "Cần cấu hình cell, sơ đồ đấu dây, định mức BMS, cầu chì và cách điện. Cọc và tiếp điểm chỉ để bố trí.")
    ]
