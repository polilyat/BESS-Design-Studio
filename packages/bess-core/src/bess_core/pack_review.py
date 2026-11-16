"""Check a generated module independently of the layout and routing compiler."""

from itertools import combinations, pairwise
from math import dist

from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Pnt

from .cad_geometry import MM_PER_M, bounds, clash, cylinder_shape, part_shape
from .checks import evaluate
from .electrical_design import netlist_artifact
from .pack_assembly import TOPWELL_TOLERANCE_M


TOLERANCE_M = 1e-7


def _edge(start, end):
    return BRepBuilderAPI_MakeEdge(*(gp_Pnt(*(value * MM_PER_M for value in point)) for point in (start, end))).Edge()


def _touches_cell(start, end, solids):
    length = dist(start, end)
    if length <= TOLERANCE_M:
        return True
    # Ignore the endpoint itself so that a wire may leave a terminal normally.
    trim = min(0.01, 100 * TOLERANCE_M / length)
    a, b = [[x + (y - x) * t for x, y in zip(start, end)] for t in (trim, 1 - trim)]
    edge = None
    for solid, (low, high) in solids.values():
        if any(max(x, y) < lo - TOLERANCE_M or min(x, y) > hi + TOLERANCE_M
               for x, y, lo, hi in zip(a, b, low, high)):
            continue
        if edge is None:
            edge = _edge(a, b)
        distance = BRepExtrema_DistShapeShape(edge, solid)
        if not distance.IsDone() or distance.Value() <= TOLERANCE_M * MM_PER_M:
            return True
    return False


def _crossing_nets(routes, net_by_wire):
    segments = []
    touching = set()
    for route in routes:
        for a, b in pairwise(route.points):
            if dist(a, b) <= TOLERANCE_M:
                touching.add(route.id)
                continue
            limits = [(min(x, y), max(x, y)) for x, y in zip(a, b)]
            segments.append((route.id, net_by_wire[route.connection_id], limits, _edge(a, b)))
    segments.sort(key=lambda segment: segment[2][0][0])
    for index, (left, net, limits, edge) in enumerate(segments):
        for right, other_net, other_limits, other_edge in segments[index + 1:]:
            if other_limits[0][0] > limits[0][1] + TOLERANCE_M:
                break
            if net == other_net or any(a1 + TOLERANCE_M < b0 or b1 + TOLERANCE_M < a0
                                      for (a0, a1), (b0, b1) in zip(limits, other_limits)):
                continue
            distance = BRepExtrema_DistShapeShape(edge, other_edge)
            if not distance.IsDone() or distance.Value() <= TOLERANCE_M * MM_PER_M:
                touching.update((left, right))
    return sorted(touching)


def _assembly_check(check, design, netlist, solids, enclosure, requirements):
    hardware = {part.id: part for part in design.parts if part.kind != "module"}
    all_shapes = {part_id: shape for part_id, (shape, _) in solids.items()}
    failures = set()
    for part_id, part in hardware.items():
        if part.cad is None:
            failures.add(part_id)
            continue
        try:
            if part_id not in all_shapes:
                all_shapes[part_id] = part_shape(part)
            low, high = bounds(all_shapes[part_id])
            if any(a < lo - TOLERANCE_M or b > hi + TOLERANCE_M or abs(b - a - size) > TOLERANCE_M
                   for a, b, lo, hi, size in zip(low, high, *enclosure, part.size)):
                failures.add(part_id)
        except ValueError:
            failures.add(part_id)
    complete = [part.kind for part in hardware.values()]
    present = (complete.count("tray"), complete.count("busbar"), complete.count("insulator"))
    contact_pairs = set()
    for (left, first), (right, second) in combinations(all_shapes.items(), 2):
        state, _ = clash(first, second)
        if state == "clash":
            failures.update([left, right])
        elif state == "contact":
            contact_pairs.add(frozenset((left, right)))
    check("cad.assembly", "Lắp ráp và giao khối", not failures and present == (1, 5, 10),
          f"Đo {len(all_shapes)} khối CAD, kiểm giao khối và ghi nhận {len(contact_pairs)} tiếp xúc.", failures)

    holders = [part for part in hardware.values() if part.id in {"holder-lower", "holder-upper"} and part.id in all_shapes]
    fits = {part.id for part in holders}
    max_diameter = requirements.cell_size_mm[0] / MM_PER_M + TOPWELL_TOLERANCE_M
    for holder in holders:
        for cell_id in solids:
            x, _, z = hardware[cell_id].position
            worst_case = cylinder_shape([x, holder.position[1], z], [max_diameter, holder.size[1] + 0.002, max_diameter])
            if clash(worst_case, all_shapes[holder.id])[0] != "clear":
                fits.discard(holder.id)
    check("cad.holder-fit", "Lỗ tấm cách điện và dung sai cell", len(fits) == len(holders) == 2,
          f"Thử lắp cell đường kính {max_diameter * MM_PER_M:g} mm ở hai tấm định vị.",
          {part.id for part in holders} - fits)

    port_by_id = {port.id: port for port in design.ports}
    bars = {part.id: part.cad.net_id for part in hardware.values() if part.kind == "busbar" and part.cad}
    net_members = {net["id"]: set(net["terminals"]) for net in netlist["nets"] if net["complete"]}
    wrong = set()
    cap_clearance_mm = []
    for bar_id, net_id in bars.items():
        bar = all_shapes.get(bar_id)
        hits = set()
        if bar is not None:
            for port_id, port in port_by_id.items():
                vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*(value * MM_PER_M for value in port.position))).Vertex()
                distance = BRepExtrema_DistShapeShape(vertex, bar)
                if distance.IsDone() and distance.Value() <= TOLERANCE_M * MM_PER_M:
                    hits.add(port_id)
                    if port.polarity == "positive" and port.part_id in solids:
                        cell = hardware[port.part_id]
                        base = cell.cad.base
                        center = [value + offset for value, offset in zip(cell.position, base.offset)]
                        can = cylinder_shape(center, base.size)
                        separation = BRepExtrema_DistShapeShape(can, bar)
                        if not separation.IsDone() or separation.Value() <= TOLERANCE_M * MM_PER_M:
                            wrong.add(bar_id)
                        else:
                            cap_clearance_mm.append(separation.Value())
        if hits != net_members.get(net_id) or any(
            bar_id in pair and not (pair - {bar_id}) <= {port_by_id[port_id].part_id for port_id in hits}
            for pair in contact_pairs
        ):
            wrong.add(bar_id)
    check("electrical.busbar-contacts", "Tiếp xúc busbar và net", not wrong and len(bars) == len(set(bars.values())) == 5
          and set(bars.values()) == set(net_members),
          "Đo tiếp xúc hình học của busbar theo từng đầu cực, phát hiện tiếp xúc ngoài 5 net khai báo.", wrong)
    pairs = [(left, right) for left, right in combinations(bars, 2) if bars[left] != bars[right]]
    pairs += [(bar, "tray") for bar in bars]
    distances = []
    for left, right in pairs:
        if left in all_shapes and right in all_shapes:
            measured = BRepExtrema_DistShapeShape(all_shapes[left], all_shapes[right])
            if measured.IsDone():
                distances.append(measured.Value())
    measured = (f"Busbar khác net hoặc khay: khoảng cách hình học nhỏ nhất {min(distances):.3g} mm. "
                if len(distances) == len(pairs) and distances else "")
    if cap_clearance_mm:
        measured += f"Busbar dương tới phần thân cùng cell: {min(cap_clearance_mm):.3g} mm danh nghĩa. "
    check("standards.insulation", "Phối hợp cách điện", None,
          measured + "Cần điện áp làm việc/xung, điều kiện môi trường, cấp vật liệu và thẩm định đường rò. "
          "Đánh giá thêm cách điện với vỏ cell và đường thoát khí theo bản vẽ OEM.",
          source="https://webstore.iec.ch/en/publication/59671")
    check("standards.battery", "An toàn cell và bộ pin", None,
          "Cần bản vẽ đầu cực, vùng nối do OEM cho phép, che chắn đầu ra, "
          "dữ liệu cơ khí và phương án bảo vệ khi đoản mạch. Hồ sơ thử phải khớp cấu hình.",
          source="https://webstore.iec.ch/en/publication/64073")


def verify_pack(design, requirements, revision):
    """Return evidence against the input geometry, terminal contract and netlist."""
    checks = []

    def check(code, label, passed, detail, part_ids=(), *, source=None):
        item = {"id": code, "label": label, "status": {True: "pass", False: "fail", None: "insufficient"}[passed],
                "detail": detail, "partIds": sorted(part_ids)}
        if source:
            item["source"] = source
        checks.append(item)

    parts = {part.id: part for part in design.parts if part.kind == "cell"}
    module = next(part for part in design.parts if part.id == "module-pack")
    enclosure_min, enclosure_max = bounds(part_shape(module))
    solids = {}
    dimensions = [value / MM_PER_M for value in requirements.cell_size_mm]
    invalid = set()
    for part_id, part in parts.items():
        shape = part_shape(part)
        low, high = bounds(shape)
        solids[part_id] = shape, (low, high)
        if (not BRepCheck_Analyzer(shape).IsValid() or part.cell_shape != requirements.cell_shape
                or any(abs(b - a - size) > TOLERANCE_M or a < lo - TOLERANCE_M or b > hi + TOLERANCE_M
                       for a, b, size, lo, hi in zip(low, high, dimensions, enclosure_min, enclosure_max))):
            invalid.add(part_id)
    measured = [round((hi - lo) * MM_PER_M, 4) for lo, hi in zip(*next(iter(solids.values()))[1])] if solids else []
    expected_count = requirements.series_cells * requirements.parallel_cells
    check("cad.solid", "Khối CAD và kích thước", not invalid and len(parts) == expected_count,
          f"Open CASCADE kiểm {len(parts)}/{expected_count} khối và bao module."
          + (" Kích thước đo trên cell đầu: " + " × ".join(f"{value:g}" for value in measured) + " mm." if measured else ""),
          invalid)

    minimum_gap = requirements.gap_mm / MM_PER_M
    tight = set()
    gaps = []
    # shortcut: bound-to-bound clearance is conservative, switch to solid distances for staggered layouts.
    for (left, (_, (a, b))), (right, (_, (c, d))) in combinations(solids.items(), 2):
        gap = dist([0, 0, 0], [max(0, lo_b - hi_a, lo_a - hi_b) for lo_a, hi_a, lo_b, hi_b in zip(a, b, c, d)])
        gaps.append(gap)
        if gap < minimum_gap - TOLERANCE_M:
            tight.update((left, right))
    gap_detail = f"Khe bảo thủ đo từ các hộp giới hạn: {min(gaps) * MM_PER_M:.4g} mm." if gaps else "Chỉ có một cell."
    check("cad.clearance", "Khe giữa cell", not tight, gap_detail, tight)

    invalid_ports = set()
    for port in design.ports:
        if port.part_id in solids:
            _, (low, high) = solids[port.part_id]
            cell = parts[port.part_id]
            up = cell.cad.terminal_up if cell.cad else "positive"
            center = [(low[0] + high[0]) / 2, high[1] if port.polarity == up else low[1], (low[2] + high[2]) / 2]
            if dist(port.position, center) > TOLERANCE_M:
                invalid_ports.add(port.part_id)
    check("cad.terminals", "Vị trí đầu cực", not invalid_ports, "Đối chiếu hai đầu trục của từng cell.", invalid_ports)

    expected = [{"module-pack-negative"}]
    for group in range(1, requirements.series_cells + 1):
        expected.append(set())
        for branch in range(1, requirements.parallel_cells + 1):
            expected[group - 1].add(f"cell-{group}-{branch}-negative")
            expected[group].add(f"cell-{group}-{branch}-positive")
    expected[-1].add("module-pack-positive")
    netlist = netlist_artifact(design, revision)
    if requirements.assembly:
        _assembly_check(check, design, netlist, solids, (enclosure_min, enclosure_max), requirements)
    else:
        touching = [route.id for route in design.routes
                    if any(_touches_cell(a, b, solids) for a, b in pairwise(route.points))]
        crossings = _crossing_nets(design.routes, {wire["id"]: wire["netId"] for wire in netlist["wires"]})
        check("cad.routes", "Tuyến dây và thân cell", not touching and not crossings,
              f"Kiểm tra tim của {len(design.routes)} tuyến trên CAD. "
              f"{len(touching)} tuyến chạm thân cell, {len(crossings)} tuyến chạm net khác.")
        checks[-1]["routeIds"] = sorted(set(touching) | set(crossings))
    actual = [frozenset(net["terminals"]) for net in netlist["nets"] if net["complete"]]
    issues = evaluate(design, revision, 0).issues
    check("electrical.netlist", "Kết nối điện", not issues and len(actual) == len(netlist["nets"])
          and sorted(map(sorted, actual)) == sorted(map(sorted, expected)),
          f"Đối chiếu ERC và thành viên của từng net với cấu hình {requirements.series_cells}S{requirements.parallel_cells}P.")
    check("physics.inputs", "Tương tác cơ khí", None,
          "Cần kiểm khe và lực ép đầu cực theo dung sai chiều cao, vỏ, chi tiết gá và tải thử cơ khí."
          if requirements.assembly else "Cần vỏ, gá đỡ, kích thước dây và dữ liệu tải để kiểm lắp đặt và độ bền.")
    check("simscape.inputs", "Mô phỏng điện–nhiệt", None,
          "Cần mã cell, dữ liệu điện–nhiệt và mô hình Simscape cho cấu hình này.")
    check("openfoam.inputs", "Kiểm chứng nhiệt", None,
          "Cần tải nhiệt đã đo và đối chiếu thực nghiệm. Các ca OpenFOAM tham chiếu hiển thị bên dưới.")
    check("standards.inputs", "Quy chuẩn", None,
          "Cần hồ sơ áp dụng đã duyệt cho địa điểm, cấu hình và phạm vi công trình.",
          source="https://tcvn.gov.vn/quyet-dinh-so-2904-qd-bkhcn-cong-bo-tieu-chuan-quoc-gia/25/11/2025/"
          if requirements.assembly else None)
    return checks
