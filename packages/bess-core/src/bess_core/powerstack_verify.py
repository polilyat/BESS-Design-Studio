"""Independent checks for the pack-level CAD and electrical model."""

import json
from math import dist

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_IN, TopAbs_ON

from . import powerstack
from .cad_geometry import MM_PER_M, bounds, box_shape, clash, part_shape
from .cad_motion import first_contact
from .checks import anchors_match, evaluate
from .rack_pack import _version


FIT_TOLERANCE_M = 1e-7
MAX_CLASH_VOLUME_M3 = 1e-12


def _finding(code, label, detail, offenders=(), *, source=powerstack.MANUAL, unresolved=False):
    return {"id": code, "label": label, "detail": detail, "partIds": sorted(set(offenders)),
            "source": source, "status": "insufficient" if unresolved else "fail" if offenders else "pass"}


def _geometry_key(part):
    return json.dumps(part.cad.model_dump(include={"base", "cutouts", "additions"}), sort_keys=True)


def _move(shape, position):
    transform = gp_Trsf()
    transform.SetTranslation(gp_Vec(*(coordinate * MM_PER_M for coordinate in position)))
    return BRepBuilderAPI_Transform(shape, transform, False).Shape()


def _local_solids(parts):
    solids, keys, invalid = {}, {}, []
    for part in parts:
        key = _geometry_key(part)
        keys[part.id] = key
        if key not in solids:
            try:
                solids[key] = part_shape(part.model_copy(update={"position": [0., 0., 0.]}))
            except ValueError:
                solids[key] = None
        if solids[key] is None:
            invalid.append(part.id)
    return solids, keys, invalid


def _inside(low, high, wall_low, wall_high):
    return all(lo >= wlo - FIT_TOLERANCE_M and hi <= whi + FIT_TOLERANCE_M
               for lo, hi, wlo, whi in zip(low, high, wall_low, wall_high, strict=True))


def _limits(center, span):
    return tuple(tuple(c + sign * width / 2 for c, width in zip(center, span, strict=True)) for sign in (-1, 1))


def _clashes(parts, extents, solids, keys):
    pending = []
    collisions, unresolved = set(), set()
    cache = {}
    tests = 0
    for right in sorted(parts, key=lambda part: extents[part.id][0][0]):
        low, high = extents[right.id]
        pending = [left for left in pending if extents[left.id][1][0] - low[0] > FIT_TOLERANCE_M]
        for left in pending:
            a_low, a_high = extents[left.id]
            if any(min(a_high[axis], high[axis]) - max(a_low[axis], low[axis]) <= FIT_TOLERANCE_M for axis in (1, 2)):
                continue
            rel = tuple(round(b - a, 10) for a, b in zip(left.position, right.position, strict=True))
            key = keys[left.id], keys[right.id], rel
            if key not in cache:
                try:
                    cache[key] = clash(solids[key[0]], _move(solids[key[1]], rel))[1]
                except ValueError:
                    cache[key] = None
            volume = cache[key]
            if volume is None:
                unresolved.update((left.id, right.id))
            elif volume > MAX_CLASH_VOLUME_M3:
                collisions.update((left.id, right.id))
            tests += 1
        pending.append(right)
    return collisions, unresolved, tests


def _shape_contains(shape, point):
    return BRepClass3d_SolidClassifier(shape, gp_Pnt(*(value * MM_PER_M for value in point)),
                                       FIT_TOLERANCE_M * MM_PER_M).State() in (TopAbs_IN, TopAbs_ON)


def _electrical(design, by_id, shapes, packs):
    from .powerstack_pack import PACK_DOMAIN, cell_ids, dc_links

    ports = {port.id: port for port in design.ports}
    connections = {c.id: c for c in design.connections if c.domain == PACK_DOMAIN}
    measurement = {c.id: c for c in design.connections if c.domain == "pack-sense"}
    expected = {wire: (start, end) for pack in packs for wire, start, end in dc_links(pack)}
    expected.update({f"series-{i}": (f"pack-{i}-BAT−", f"pack-{i + 1}-BAT+") for i in range(1, len(packs))})
    expected.update({"pcs-bat-pos": (f"{packs[0]}-BAT+", "pcs-BAT+"),
                     "pcs-bat-neg": (f"{packs[-1]}-BAT−", "pcs-BAT−")})
    incorrect = {wire for wire in set(connections) | set(expected) if wire not in expected or wire not in connections
                 or (connections[wire].from_port_id, connections[wire].to_port_id) != expected[wire]
                 or any(pin not in ports or ports[pin].domain != PACK_DOMAIN for pin in expected[wire])}
    contacts, sensing = [], []
    for pack in packs:
        cell_order = cell_ids(pack)
        ns = set(cell_order)
        actual = {part.id for part in design.parts if part.kind == "cell" and part.parent_id == pack}
        if actual != ns:
            incorrect.add(pack)
        fuse = by_id.get(f"{pack}-fuse")
        if (not fuse or (fuse.kind, fuse.parent_id) != ("fuse", pack)
                or any(pin not in ports or ports[pin].part_id != fuse.id
                       for pin in (f"{pack}-fuse-in", f"{pack}-fuse-out"))):
            incorrect.add(pack)
        for index, cell in enumerate(cell_order, 1):
            for letter, polarity in (("P", "positive"), ("N", "negative")):
                port = ports.get(f"{cell}-{letter}")
                terminal_id = f"{cell}-terminal-{polarity}"
                if not port or (port.polarity, port.domain, port.part_id) != (polarity, PACK_DOMAIN, cell):
                    incorrect.add(cell)
                elif terminal_id not in shapes or not _shape_contains(shapes[terminal_id], port.position):
                    contacts.append(cell)
            sample = measurement.get(f"{cell}-measurement")
            if (not sample or (sample.from_port_id, sample.to_port_id) !=
                    (f"{cell}-sense", f"{pack}-bmu-input-{index:02d}")):
                sensing.append(cell)
    bars = {part.cad.net_id: part for part in by_id.values() if part.kind == "busbar" and part.cad}
    for wire, (start, end) in expected.items():
        if "-link-" not in wire or wire in incorrect or not (start in ports and end in ports):
            continue
        bar = bars.get(wire)
        if bar is None or bar.id not in shapes or any(
                not _shape_contains(shapes[bar.id], ports[pin].position) for pin in (start, end)):
            contacts.append(bar.id if bar else ports[start].part_id)
    sensing.extend(issue.entity_id for issue in evaluate(design, "reference", 0).issues
                   if issue.rule_id.startswith("erc.") and issue.entity_id not in incorrect)
    invalid_routes = []
    for route in design.routes:
        wire = connections.get(route.connection_id)
        if wire and (not anchors_match(route, ports.get(wire.from_port_id), ports.get(wire.to_port_id)) or
                     any(dist(a, b) <= FIT_TOLERANCE_M for a, b in zip(route.points, route.points[1:]))):
            invalid_routes.append(route.id)
    return [
        _finding("powerstack.topology", "Topology 4 × 64S1P", "Kiểm từng cực cell, tuyến nối tiếp, cầu chì và liên kết PACK–PCS.", incorrect),
        _finding("cad.contacts", "Tọa độ đầu cực và tiếp xúc busbar", "Đối chiếu vị trí pin netlist với khối đầu cực và busbar CAD.", contacts),
        _finding("pack.sense", "Định danh cổng đo BMU", "Kiểm cổng bắt buộc trong sơ đồ đo điện áp/nhiệt độ theo từng cell.", sensing),
        _finding("cad.routes", "Đầu mút tuyến DC", "So đầu mút CAD với điểm nối và loại đoạn trùng lặp. Cần dữ liệu để kiểm bán kính uốn.", invalid_routes),
    ]


def check_detailed(design, entries):
    from .powerstack_pack import CELL_TOLERANCE_M, FRONT_FITTINGS, PACKS

    by_id = {part.id: part for part in design.parts}
    registered = {item["version"]: item for item in entries
                  if item["version"] == _version({k: v for k, v in item.items() if k != "version"})}
    parts = [part for part in design.parts if part.cad]
    solids, keys, invalid = _local_solids(parts)
    shapes, extents = {}, {}
    wrong_size, outside, tolerance = [], [], []
    system_box = ((-powerstack.SIZE[0] / 2, 0., -powerstack.SIZE[2] / 2),
                  (powerstack.SIZE[0] / 2, powerstack.SIZE[1], powerstack.SIZE[2] / 2))
    for part in parts:
        local = solids[keys[part.id]]
        if local is None:
            continue
        shapes[part.id] = _move(local, part.position)
        low, high = extents[part.id] = bounds(shapes[part.id])
        definition = registered.get(part.component_version)
        spec = part.cad.model_dump(include={"base", "cutouts", "additions"})
        if (not definition or part.cad.material != definition["material"]
                or any(spec[key] != definition["geometry"].get(key, []) for key in spec)
                or any(abs(hi - lo - size) > FIT_TOLERANCE_M
                       for lo, hi, size in zip(low, high, definition["sizeM"], strict=True))):
            wrong_size.append(part.id)
        parent = by_id.get(part.parent_id)
        while parent and parent.id not in PACKS:
            parent = by_id.get(parent.parent_id)
        envelope = _limits(parent.position, parent.size) if parent and parent.id in PACKS else system_box
        # The OEM PACK envelope excludes wiring terminals and coolant fittings.
        approved_projection = parent and part.id in {f"{parent.id}-{detail}" for detail in FRONT_FITTINGS}
        if not _inside(low, high, *envelope) and not (approved_projection and _inside(low, high, *system_box)):
            outside.append(part.id)
        if part.kind == "cell" and parent:
            grown = (tuple(lo - tolerance for lo, tolerance in zip(low, CELL_TOLERANCE_M, strict=True)),
                     tuple(hi + tolerance for hi, tolerance in zip(high, CELL_TOLERANCE_M, strict=True)))
            if not _inside(*grown, *envelope):
                tolerance.append(part.id)
    collision_parts = [part for part in parts if part.id in extents]
    collisions, unresolved, candidates = _clashes(collision_parts, extents, solids, keys)
    cabinet = [part for part in collision_parts if part.parent_id == "powerstack-system" and not part.id.startswith("door-")
               and part.id != "front-door"]
    blocked, motion_unresolved = [], []
    for pack in PACKS:
        if pack not in by_id:
            blocked.append(pack)
            continue
        part = by_id[pack]
        envelope = box_shape(part.position, part.size)
        for obstacle in cabinet:
            try:
                contact = first_contact(envelope, shapes[obstacle.id], (0., 0., 0.), (0., 0., 1.6))
            except ValueError:
                motion_unresolved.extend((pack, obstacle.id))
                continue
            if contact is not None:
                blocked.extend((pack, obstacle.id))
    checks = [
        _finding("cad.solid", "Khối CAD hợp lệ", f"Open CASCADE kiểm {len(shapes)}/{len(parts)} chi tiết.", invalid),
        _finding("cad.dimensions", "Kích thước CAD và phiên bản", "Đo các khối CAD và so phiên bản kho linh kiện.", wrong_size),
        _finding("cad.fit", "Bao lắp đặt", "Đối chiếu bao tủ, bao PACK và dung sai bao cell OEM.", outside + tolerance),
        _finding("cad.clash", "Giao thể tích ngoài tiếp xúc dự kiến",
                 f"Kiểm {candidates} cặp gần nhau bằng Open CASCADE. Tiếp xúc mặt được phép ở mức bố trí.",
                 collisions if collisions else unresolved, unresolved=bool(unresolved and not collisions)),
        _finding("cad.removal", "Quỹ đạo tháo pack tham chiếu",
                 "Kiểm kéo thẳng về trước 1,6 m với cửa mở, dùng bao nominal. Thiết bị đã tháo theo quy trình OEM cần xác nhận tại chỗ.",
                 blocked if blocked else motion_unresolved, unresolved=bool(motion_unresolved and not blocked)),
        *_electrical(design, by_id, shapes, PACKS),
    ]
    for code, label, detail, source in (
        ("data.specification", "Biến thể cell và kết cấu thực", "Dùng Bảng 2-4 dòng 1 và bố trí 4 × 16 giả định. Cần mã cell, STEP và vật liệu, mô-men và dung sai lắp ráp của OEM.", powerstack.MANUAL),
        ("safety.insulation", "Phối hợp cách điện", "Cần điện áp xung, độ nhiễm bẩn, CTI, hình dạng đường rò và chứng cứ thử điện môi.", powerstack.INSULATION),
        ("safety.ingress", "Kín nước và bụi", "OEM công bố IP65 cho PACK. Gioăng và đầu nối CAD là thiết kế tham chiếu. Cần báo cáo thử cho cấu hình thực.", "https://webstore.iec.ch/en/publication/2452"),
        ("safety.protection", "Bảo vệ pin ESS và PCCC", "Cần loại cầu chì, hồ sơ thử pin, thiết lập bảo vệ và hồ sơ PCCC tại địa điểm.", powerstack.BATTERY_SAFETY),
        ("thermal.inputs", "Đặc tính nhiệt OEM", "Cần vật liệu, tiếp xúc nhiệt, CAD đường nước, lưu lượng và số đo độc lập.", powerstack.MANUAL),
    ):
        checks.append(_finding(code, label, detail, source=source, unresolved=True))
    return checks
