"""Parametric dry and liquid-cooled compartments for a prismatic-cell cabinet."""

from math import floor

from .concept_enclosure import box
from .models import Connection, Port, Route


CABINET_REFERENCES = {
    "cell": ("CATL · BESS Product Brochure, Prismatic 280 Ah LFP",
             "https://www.catl.com/en/uploads/1/file/public/202010/20201026135925_y06ysmij9p.pdf"),
    "cold-plate": ("Boyd · Liquid-Cooled Cold Plates, figs. 1–3",
                   "https://info.boydcorp.com/hubfs/Thermal/Liquid-Cooling/Boyd-Legacy-Liquid-Cooled-Cold-Plates-Technical-Datasheet.pdf"),
    "controller": ("STMicroelectronics · UM2846, pack controller board",
                   "https://www.st.com/resource/en/user_manual/dm00775336-evall9963emcu-evaluation-board-stmicroelectronics.pdf"),
    "ventilation": ("ebm-papst · EC Axial Compact Fans",
                    "https://www.ebmpapst.com/content/dam/ebm-papst/products/compact-fans/axial-compact-fans/EC_axial_compact_fans_catalog.pdf"),
    "enclosure": ("Rittal · VX25 enclosure",
                  "https://www.rittal.com/imf3/none/3_8738/7993122_Data_sheets_EN/"),
    "architecture": ("Sungrow · C&I ESS user manual, thermal architecture",
                     "https://info-support.sungrowpower.com/product-materials/c5b77e13-aec9-47b9-9df0-1000ad4cb7c8.pdf"),
}
PRISMATIC_SIZE = [.0717, .2072, .1739]
CELL_GAP = .003
SHELF_PITCH = .29
CELL_ENERGY_KWH = 3.2 * 280 / 1000
DEFAULT_RACK = [.78, 1.82, .78]
DEFAULT_ENVELOPE = [2.2, 2.13, 1.98]


def is_liquid_cabinet(brief, architecture):
    chemistry = (brief.chemistry or "").lower().replace("-", " ")
    return (architecture == "cabinet" and brief.battery_format == "prismatic-cells"
            and brief.battery_cooling == "liquid"
            and chemistry in {"lfp", "lifepo4", "lithium iron phosphate"})


def _reference(key, basis):
    name, url = CABINET_REFERENCES[key]
    return {"kind": "reference", "name": name, "url": url, "dimensionBasis": basis}


def cell_layout(size):
    columns = min(8, floor((size[0] - .10 + CELL_GAP) / (PRISMATIC_SIZE[0] + CELL_GAP)))
    rows = min(4, floor((size[2] - .13 + CELL_GAP) / (PRISMATIC_SIZE[2] + CELL_GAP)))
    shelves = min(6, floor((size[1] - .08) / SHELF_PITCH))
    return max(0, columns), max(0, rows), max(0, shelves)


def _cylinder(diameter, height, offset=(0., 0., 0.)):
    return {"shape": "cylinder", "size": [diameter, height, diameter], "offset": list(offset)}


def _port(design, owner, suffix, label, location, domain, polarity="none"):
    value = Port(id=f"{owner.id}-{suffix}", partId=owner.id, label=label, domain=domain,
                 polarity=polarity, position=list(location), required=True)
    design.ports.append(value)
    return value


def _wire(design, identifier, label, a, b, *, waypoints=()):
    design.connections.append(Connection(id=identifier, label=label, fromPortId=a.id, toPortId=b.id, domain=a.domain))
    if waypoints:
        points = [a.position]
        for point in (*waypoints, b.position):
            if point != points[-1]:
                points.append(point)
        design.routes.append(Route(id="route-" + identifier, connectionId=identifier, label=label, points=points))


def _vertical_route(a, b, y):
    return ([a.position[0], y, a.position[2]], [a.position[0], y, b.position[2]],
            [b.position[0], y, b.position[2]])


def _cold_plate(section, width, depth):
    lane_span = width - .080
    lane_depth = depth - .048
    slots = min(12, max(3, round(lane_span / .053)))
    pitch = lane_span / (slots - 1)
    lane_width = min(.012, pitch * .36)
    lane_height = .008
    top = (section + lane_height) / 2 - lane_height + .001
    runs = [box([lane_width, lane_height, lane_depth],
                [-lane_span / 2 + index * pitch, top, 0.]) for index in range(slots)]
    headers = [box([lane_span + lane_width, lane_height, .024], [0., top, sign * (lane_depth - .011) / 2])
               for sign in (-1, 1)]
    # Both bulkhead connections are on the rear. The front header feeds the isolated return edge.
    return_x = width / 2 - .014
    left_entry = -lane_span / 2
    front = (lane_depth - .011) / 2
    rear = -(depth / 2 + front) / 2
    return_lane = box([lane_width, lane_height, depth / 2 + front + .006], [return_x, top, (front - depth / 2) / 2])
    entry = box([lane_width, lane_height, depth / 2 - front + .008], [left_entry, top, rear])
    bridge = box([return_x - lane_span / 2 + lane_width, lane_height, .012],
                 [(return_x + lane_span / 2) / 2, top, front])
    return [*runs, *headers, return_lane, entry, bridge], (left_entry, return_x), slots


def add_pack(part, design, rack, key, at, dimensions, columns, rows, *, terminals):
    x, y, z = at
    width, _, depth = dimensions
    cell_w, cell_h, cell_d = PRISMATIC_SIZE
    tray_y = y - .126
    plate_y = tray_y + .011
    cover_y = plate_y + .0075
    pad_y = cover_y + .0025
    cell_y = pad_y + .001 + cell_h / 2
    plate_w, plate_d = width - .026, depth - .056
    plate_z = z - .012
    rear_face = plate_z - plate_d / 2
    coolant_reference = _reference("cold-plate", "Kênh song song và cổ góp là kích thước đề xuất của bản nháp.")
    cell_reference = _reference("cell", "Bao tham chiếu 71,7 × 207,2 × 173,9 mm; vị trí đầu cực mô hình hóa.")
    controller_reference = _reference("controller", "Đo điện áp/nhiệt theo cụm; kích thước và đầu nối là bản nháp.")
    pack = part(key, "Module cell LFP làm mát nước", "module", at, dimensions, rack.id, solid=False, code="liquid-module")
    part(key + "-tray", "Khay module tháo lắp", "tray", [x, tray_y, z], [width, .010, depth], key, material="Thép mạ")
    cutouts, ports_x, lanes = _cold_plate(.012, plate_w, plate_d)
    part(key + "-plate", "Đế cold plate nhôm phay rãnh", "cold-plate", [x, plate_y, plate_z],
         [plate_w, .012, plate_d], key, material="Nhôm", features={"cutouts": cutouts}, provenance=coolant_reference)
    part(key + "-plate-cover", "Nắp kín cold plate", "cold-plate-cover", [x, cover_y, plate_z],
         [plate_w, .003, plate_d], key, material="Nhôm", provenance=coolant_reference)
    part(key + "-thermal-pad", "Tấm cách điện dẫn nhiệt", "thermal-pad", [x, pad_y, plate_z],
         [plate_w, .002, plate_d], key, material="Silicone dẫn nhiệt", provenance=coolant_reference)

    front_height = .243
    front = part(key + "-fascia", "Mặt tháo lắp module", "pack-fascia",
                 [x, tray_y + .005 + front_height / 2, z + depth / 2 + .004],
                 [width, front_height, .008], key, material="Thép sơn phủ")
    for side in (-1, 1):
        for index, dy in enumerate((-.078, .078), 1):
            part(f"{key}-fascia-screw-{side + 1}-{index}", "Vít giữ mặt module", "fastener",
                 [x + side * (width / 2 - .018), front.position[1] + dy, front.position[2] + .007],
                 [.012, .012, .005], front.id, material="Thép không gỉ",
                 features={"cutouts": [box([.007, .0015, .0018], [0., 0., .002])]})
        part(f"{key}-pull-{side + 1}", "Tay kéo module", "enclosure-hardware",
             [x + side * width * .32, front.position[1], front.position[2] + .0145],
             [.027, .116, .021], front.id, material="Nhôm",
             features={"cutouts": [box([.028, .074, .013], [0., 0., -.007])]})
    lid_y = cell_y + cell_h / 2 + .023
    part(key + "-lid", "Nắp cách điện bảo vệ đầu cực", "lid", [x, lid_y, z - .013],
         [width, .004, depth - .057], key, material="Polycarbonate")

    monitor = part(key + "-bms", "PCB giám sát cell", "pcb", [x, y + .021, z + depth / 2 - .023],
                   [min(.24, width * .5), .065, .002], key, material="FR-4", provenance=controller_reference)
    _board_parts(part, monitor, "bms", controller_reference)
    cell_ports = []
    for row in range(rows):
        for slot in range(columns):
            column = columns - 1 - slot if row % 2 else slot
            index = row * columns + slot + 1
            cx = x + (column - (columns - 1) / 2) * (cell_w + CELL_GAP)
            cz = plate_z + (row - (rows - 1) / 2) * (cell_d + CELL_GAP)
            cell = part(f"{key}-cell-{index:02d}", "Cell LFP lăng trụ", "cell", [cx, cell_y, cz], PRISMATIC_SIZE,
                        key, material="Vỏ nhôm cách điện", provenance=cell_reference)
            measured = []
            terminal_y = cell_y + (cell_h + .006) / 2
            sign = -1 if index % 2 else 1
            for suffix, marker, direction in (("positive", "+", sign), ("negative", "−", -sign)):
                terminal_z = cz + direction * .052
                terminal = f"{cell.id}-terminal-{suffix}"
                part(terminal, "Đầu cực cell " + marker, f"terminal-{suffix}", [cx, terminal_y, terminal_z],
                     [.018, .006, .018], cell.id, material="Kim loại dẫn điện",
                     features={"base": _cylinder(.018, .006)}, provenance=cell_reference)
                measured.append(_port(design, cell, suffix, marker, [cx, terminal_y + .003, terminal_z], "pack-dc", suffix))
            sensor = _port(design, cell, "sense", "V/T", [cx, cell_y + cell_h / 2, cz], "signal")
            board = _port(design, monitor, f"measure-{index:02d}", f"V/T {index:02d}",
                          monitor.position, "signal")
            _wire(design, cell.id + "-sense-wire", "Đo điện áp và nhiệt độ · chức năng", sensor, board)
            cell_ports.append(measured)
    for index, ((positive, _), (_, negative)) in enumerate(zip(cell_ports, cell_ports[1:]), 1):
        wire = f"{key}-series-{index:02d}"
        a, b = positive.position, negative.position
        if index % columns:
            width_bar = round(abs(a[0] - b[0]) + .016, 7)
            part(f"{wire}-busbar", "Thanh cái nối tiếp cell", "busbar", [(a[0] + b[0]) / 2, a[1] + .001, a[2]],
                 [width_bar, .002, .014], key, material="Đồng",
                 provenance=cell_reference).cad.net_id = wire
            _wire(design, wire, "Nối tiếp cell", positive, negative)
        else:
            _wire(design, wire, "Cầu nối giữa hai dãy cell", positive, negative,
                  waypoints=_vertical_route(positive, negative, a[1] + .009))
    positive, negative = cell_ports[-1][0], cell_ports[0][1]
    telemetry = _port(design, monitor, "network", "Giám sát module", monitor.position, "signal")
    _wire(design, key + "-telemetry", "Giám sát module → BMS", telemetry, terminals["telemetry"])
    return {"part": pack, "positive": positive, "negative": negative, "rear": rear_face,
            "portsX": [x + offset for offset in ports_x], "portY": plate_y + .003, "channels": lanes}


def _board_parts(part, board, role, source):
    x, y, z = board.position
    w, h, d = board.size
    for name, label, px, py, width, height, depth in (
        ("mcu", "Vi điều khiển", -.15, .14, .031, .027, .006),
        ("isolation", "IC giao tiếp cách ly", .18, .14, .022, .016, .006),
        ("head", "Đầu nối giám sát" if role == "bms" else "Đầu nối truyền thông", .0, -.28, .08, .012, .011),
    ):
        component = [min(width, w * .4), min(height, h * .38), depth]
        part(f"{board.id}-{name}", label, "pcb-component", [x + w * px, y + h * py, z + (d + depth) / 2],
             component, board.id, material="Polymer / mạch tích hợp", provenance=source)


def case_features(size, wall=.004):
    width, height, depth = size
    return {"cutouts": [box([width - 2 * wall, height - 2 * wall, depth], [0., 0., wall])]}


def add_controls(part, design, root, pcs, ac, total_height, rear_wall, *, forced_air):
    x, y, z = pcs.position
    width, height, depth = pcs.size
    front = z + depth / 2
    back = z - depth / 2
    source = _reference("controller", "Minh họa vai trò BMS/EMS và bố trí; chưa xác định mạch sản xuất.")
    for index, position in enumerate((-.22, .22), 1):
        sink_size = [width * .36, height * .70, .064]
        fins = [box([.004, sink_size[1], .061], [sink_size[0] * (i - 4) / 10, 0., .0015]) for i in range(9)]
        part(f"concept-pcs-heatsink-{index}", "Tản nhiệt nhôm tầng công suất", "heatsink",
             [x + width * position, y, back + .040], sink_size, pcs.id, material="Nhôm",
             features={"base": box([sink_size[0], sink_size[1], .006], [0., 0., -.029]), "additions": fins})
    pcb = part("concept-pcs-board", "PCB tầng công suất PCS", "pcb", [x, y, front - .065],
               [width * .78, height * .70, .003], pcs.id, material="FR-4")
    _board_parts(part, pcb, "pcs", source)
    for index in range(3):
        part(f"concept-pcs-power-stage-{index + 1}", "Module bán dẫn công suất", "pcb-component",
             [x + (index - 1) * width * .23, y - height * .035, front - .050],
             [min(.072, width * .17), .068, .027], pcb.id, material="Polymer / mạch tích hợp")

    cab_x, cab_y, cab_z = ac.position
    control_height = min(.22, total_height - (cab_y + ac.size[1] / 2) - .19)
    if control_height < .12:
        return {}
    controls_size = [width, control_height, ac.size[2]]
    controls_y = cab_y + (ac.size[1] + control_height) / 2 + .025
    bay = part("concept-controls", "Khoang điều khiển", "controller-rack", [cab_x, controls_y, cab_z],
               controls_size, root, material="Thép sơn phủ", features=case_features(controls_size), provenance=source)
    ctrl_front = cab_z + controls_size[2] / 2
    ctrl = {}
    for index, role, name in ((-1, "bms", "BMS · điều phối và bảo vệ pin"), (1, "ems", "EMS · giám sát và điều độ")):
        pc = part(f"concept-controls-{role}", name, "pcb", [x + index * width * .23, controls_y, ctrl_front - .073],
                  [width * .38, control_height * .65, .002], bay.id, material="FR-4", provenance=source)
        _board_parts(part, pc, role, source)
        ctrl[role] = pc
    ctrl["telemetry"] = _port(design, ctrl["bms"], "modules", "Giám sát module", ctrl["bms"].position, "signal")
    _wire(design, "controls-bms-ems", "Trạng thái và giới hạn BMS",
          _port(design, ctrl["bms"], "ems", "Trạng thái BMS", ctrl["bms"].position, "signal"),
          _port(design, ctrl["ems"], "bms", "Giới hạn BMS", ctrl["ems"].position, "signal"))
    _wire(design, "controls-ems-pcs", "Lệnh công suất EMS → PCS",
          _port(design, ctrl["ems"], "pcs", "Đặt công suất", ctrl["ems"].position, "signal"),
          _port(design, pcb, "ems", "Điều khiển PCS", pcb.position, "signal"))
    if forced_air:
        ctrl["rotor"] = _add_fan(part, bay, rear_wall)
    return ctrl


def _add_fan(part, bay, rear_wall):
    x, y, z = bay.position
    diameter = min(.16, bay.size[0] * .48, bay.size[2] * .75)
    height = .035
    fan_y = y + bay.size[1] / 2 + .025
    source = _reference("ventilation", "Bao quạt hướng trục; cần xác nhận đường đặc tính lưu lượng–áp suất và mã đặt hàng.")
    fan = part("concept-controls-fan", "Khung quạt thông gió", "fan-frame", [x, fan_y, z],
               [diameter, height, diameter], bay.id, material="Polyamide gia cường",
               features={"cutouts": [_cylinder(diameter * .90, height * 1.1)]}, provenance=source)
    blade_d = diameter * .72
    # A balanced rotor envelope keeps each blade joined to the hub for swept-contact checks.
    blade_width = blade_d * .16
    rotor = part(f"{fan.id}-rotor", "Rotor quạt và cánh", "fan-rotor", fan.position, [blade_d, .022, blade_d],
                 fan.id, material="Polyamide gia cường",
                 features={"base": _cylinder(blade_d * .38, .022), "additions": [
                     box([blade_d, .009, blade_width]), box([blade_width, .009, blade_d])]}, provenance=source)
    duct_span = z - diameter / 2 - rear_wall
    if duct_span > .025:
        duct_size = [diameter, .085, duct_span]
        part("concept-controls-air-duct", "Ống hướng gió khoang điện", "air-duct",
             [x, fan_y + .060, rear_wall + duct_span / 2], duct_size, bay.id, material="Thép sơn phủ",
             features={"cutouts": [box([duct_size[0] - .008, duct_size[1] - .008, duct_span * 1.05])]},
             provenance=source)
    return rotor


def add_coolant_service(part, pcs, root, available, floor_y):
    """Place the service hardware in the strip beside the power bay when present."""
    w, _, d = available
    left = pcs.position[0] + pcs.size[0] / 2 + .025
    width = min(.27, w / 2 - left - .08)
    if width < .15:
        return []
    x, z = left + width / 2, pcs.position[2] - .10
    source = _reference("architecture", "Vị trí dự kiến cho bộ tuần hoàn; thông số bơm và bộ trao đổi nhiệt chờ xác nhận.")
    group = part("concept-coolant", "Khoang tuần hoàn nước", "coolant-system", [x, floor_y + .38, z],
                 [width, .76, min(.37, d * .25)], root, material="Thép sơn phủ", solid=False, provenance=source)
    pump_d = min(.12, width * .6)
    pump = part("concept-coolant-pump", "Bơm tuần hoàn", "coolant-pump", [x, floor_y + .13, z],
                [pump_d, .22, pump_d], group.id, material="Thép không gỉ",
                features={"base": _cylinder(pump_d, .22)}, provenance=source)
    exchanger_size = [width * .86, .29, group.size[2] * .70]
    ribs = [box([exchanger_size[0], .004, exchanger_size[2]], [0., (i - 3) * .036, 0.]) for i in range(7)]
    exchanger = part("concept-coolant-exchanger", "Bộ trao đổi nhiệt dạng tấm", "coolant-exchanger",
                     [x, floor_y + .50, z], exchanger_size, group.id, material="Thép không gỉ",
                     features={"base": box([exchanger_size[0] * .86, .29, exchanger_size[2] * .85]), "additions": ribs},
                     provenance=source)
    return [pump.id, exchanger.id]


def add_rack_cooling(part, design, rack, packs, pins):
    if not packs:
        return []
    x, y, z = rack.position
    rear = z - rack.size[2] / 2
    source = _reference("cold-plate", "Cổ góp và tuyến ống đề xuất; chưa có thông số bơm, đường kính và kiểm áp.")
    tip = rear - .045
    bore = .008
    branches = []
    main_size = [.024, rack.size[1] - .065, .024]
    for index, name in enumerate(("supply", "return")):
        xp = packs[0]["portsX"][index]
        header = part(f"{rack.id}-manifold-{name}", "Cổ góp cấp" if index == 0 else "Cổ góp hồi", "cooling-pipe",
                      [xp, y, tip - main_size[0] / 2], main_size, rack.id, material="Thép không gỉ",
                      features={"base": _cylinder(main_size[0], main_size[1]),
                                "cutouts": [_cylinder(.018, main_size[1] + .008),
                                            *[box([bore, bore, main_size[0]], [0., item["portY"] - y, main_size[0] / 2])
                                              for item in packs]]}, provenance=source)
        for item in packs:
            end = item["rear"]
            length = end - tip
            yp = item["portY"]
            pipe = part(item["part"].id + f"-pipe-{name}", "Ống nhánh cấp" if index == 0 else "Ống nhánh hồi",
                        "cooling-pipe", [xp, yp, tip + length / 2], [.016, .013, length], rack.id,
                        material="Ống làm mát cách nhiệt", features={"cutouts": [box([bore, bore, length + .006])]},
                        provenance=source)
            branches.append({"partId": pipe.id, "manifoldId": header.id, "plateId": item["part"].id + "-plate",
                             "direction": name, "centerlineM": [[xp, yp, tip], [xp, yp, end]], "boreM": [bore, bore],
                             "parallelChannels": item["channels"]})

    for index, (a, b) in enumerate(zip(packs, packs[1:]), 1):
        start, end = a["positive"], b["negative"]
        _wire(design, f"{rack.id}-series-{index:02d}", "Nối tiếp module", start, end,
              waypoints=_vertical_route(start, end, end.position[1] + .009))
    for polarity, item in (("negative", packs[0]), ("positive", packs[-1])):
        port = pins[polarity]
        terminal = item[polarity]
        # Publish distinct internal and external domains at the rack power interface.
        bridge = _port(design, rack, f"pack-{polarity}", port.label, port.position, "pack-dc", polarity)
        _wire(design, f"{rack.id}-internal-{polarity}", f"Đầu ra chuỗi module {port.label}", terminal, bridge,
              waypoints=_vertical_route(terminal, bridge, terminal.position[1] + .010))
    return branches


def add_motion(parts, clearance):
    motion = []
    for part in parts:
        if part.kind == "enclosure-door":
            sx = -1 if part.id.endswith("left") else 1
            pivot = [part.position[0] + sx * (part.size[0] / 2 + .001), part.position[1],
                     part.position[2] + part.size[2] / 2 + .006]
            motion.append({"partId": part.id, "kind": "hinge", "pivotM": pivot,
                       "axis": [0, sx, 0], "travel": 95.})
        if part.id == "rack-01-pack-01":
            motion.append({"partId": part.id, "kind": "slide", "pivotM": part.position,
                           "axis": [0, 0, 1], "travel": min(.12, clearance / 2)})
        if part.kind == "fan-rotor":
            motion.append({"partId": part.id, "kind": "spin", "pivotM": part.position,
                           "axis": [0, 1, 0], "travel": 360.})
        if part.id == "rack-01-pack-01-fascia-screw-0-1":
            motion.append({"partId": part.id, "kind": "screw", "pivotM": part.position,
                           "axis": [0, 0, 1], "travel": 360.})
    return motion[:8]
