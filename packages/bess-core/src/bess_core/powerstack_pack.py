"""Versioned cell and pack assembly for the ST255CS-2H reference design."""

from . import powerstack
from .models import Connection, Part, Port, Route
from .rack_pack import _box, _version


CELL_SOURCE = "https://info-support.sungrowpower.com/product-materials/b905814c-8472-480b-9c7a-8fb5d6b265d3.pdf"
SERVICE_SOURCE = "https://www.memodo.it/mwdownloads/5fa02cb35fdc593a99b39b5a3d5edec9"
CELL_CASE = [.1747, .20457, .07157]
CELL_FULL = [.1747, .20720, .07157]
CELL_TOLERANCE_M = [.0008, .0008, .0005]
CELL_BOTTOM = -.1015
CASE_TOP = CELL_BOTTOM + CELL_CASE[1]
POST_TOP = CELL_BOTTOM + CELL_FULL[1]
CHANNEL_X = (-.270, -.090, .090, .270)
CHANNEL_SIZE = [.030, .005, 1.252]
PLATE_CENTER = [0., -.1105, 0.]
PLATE_SIZE = [.756, .013, 1.252]
PACK_SEAL_Y = .11825
PACK_DOMAIN = "pack-dc"
PACKS = tuple(f"pack-{i}" for i in range(1, powerstack.PACK_COUNT + 1))
PACK_FRONT_Z = .7075
POWER_PORT_X = .272
POWER_PORT_Y = -.026
POWER_PORT_DEPTH = .020
POWER_PORT_Z = .7095
COOLANT_PORT_X = .338
COOLANT_PORT_Y = -.072
COOLANT_PORT_Z = .710
FRONT_FITTINGS = ("dc-positive", "dc-negative", "coolant-in", "coolant-out", "communication-left", "communication-right")


def _cylinder(offset, diameter, height):
    return {"shape": "cylinder", "offset": offset, "size": [diameter, height, diameter]}


def _add(a, b):
    return [round(x + y, 10) for x, y in zip(a, b, strict=True)]


def cell_ids(pack_id):
    return tuple(f"{pack_id}-cell-{i:02d}" for i in range(1, powerstack.CELLS_PER_PACK + 1))


def dc_links(pack_id):
    cells = cell_ids(pack_id)
    return [
        (f"{pack_id}-negative", f"{pack_id}-BAT−", f"{cells[0]}-N"),
        *((f"{pack_id}-link-{i:02d}", f"{left}-P", f"{right}-N")
          for i, (left, right) in enumerate(zip(cells, cells[1:]), 1)),
        (f"{pack_id}-positive", f"{cells[-1]}-P", f"{pack_id}-fuse-in"),
        (f"{pack_id}-fuse-output", f"{pack_id}-fuse-out", f"{pack_id}-BAT+"),
    ]


def _definition(code, name, kind, shape, material, *, cuts=(), additions=(), size=None, cell_evidence=False,
                service_figure=None):
    source = {"kind": "reference", "name": "BESS Design Studio · bố trí tham chiếu", "url": CELL_SOURCE,
              "dimensionBasis": "Giả định bố trí, cần bản vẽ và vật liệu thực"}
    if cell_evidence:
        source.update(kind="oem", name="Sungrow · ST255CS-2H-UEN-Ver11-202512 · Bảng 2-4, dòng 1",
                      dimensionBasis="Bao cell theo bảng hãng, chi tiết nội bộ giả định; chưa xác nhận mã cell",
                      envelopeM=CELL_FULL, caseEnvelopeM=CELL_CASE, caseToleranceM=CELL_TOLERANCE_M)
    if service_figure:
        source.update(kind="oem", name=f"Sungrow · Hướng dẫn O&M 08/2025 · {service_figure}", url=SERVICE_SOURCE,
                      dimensionBasis="Nhận diện từ hình hãng, kích thước suy ra chưa đo xác nhận")
    entry = {"code": code, "name": name, "kind": kind, "sizeM": size or shape["size"], "material": material,
             "provenance": source, "rules": ["cad.solid", "cad.dimensions", "cad.fit", "cad.clash"],
             "geometry": {"base": shape, "cutouts": list(cuts), "additions": list(additions)}}
    return {**entry, "version": _version(entry)}


def _component(code, name, kind, size, material, **kwargs):
    return _definition(code, name, kind, _box([0., 0., 0.], size), material, **kwargs)


def _disk(code, name, kind, diameter, depth, material, *, axis=2, cuts=(), service_figure):
    # The primitive format is Y-axis for cylinders. Stepped profiles keep front-facing details in the shared CAD schema.
    span = diameter / 7
    bands = (.51, .82, .96, 1., .96, .82, .51)
    sizes = [[width * diameter, span, depth] for width in bands]
    offsets = [[0., (i - 3) * span, 0.] for i in range(len(bands))]
    if axis == 0:
        sizes = [[z, y, x] for x, y, z in sizes]
    features = [_box(at, size) for at, size in zip(offsets, sizes, strict=True)]
    size = [depth, diameter, diameter] if axis == 0 else [diameter, diameter, depth]
    return _definition(code, name, kind, features[3], material, additions=[*features[:3][::-1], *features[4:]],
                       size=size, cuts=cuts, service_figure=service_figure)


def _part(part_id, parent_id, at, definition, *, net=None):
    geometry = definition["geometry"]
    return Part.model_validate({"id": part_id, "parentId": parent_id, "label": definition["name"],
        "kind": definition["kind"], "position": at, "size": definition["sizeM"],
        "componentVersion": definition["version"],
        "cellShape": "box" if definition["kind"] == "cell" else None,
        "cad": {**geometry, "material": definition["material"], "source": definition["provenance"]["url"],
                "netId": net}})


def _cell_definitions():
    w, h, d = CELL_CASE
    strip = .00035
    body_height = h - .002
    return {
        "body": _component("st255-cell", "Cell LFP lăng trụ 314 Ah · vỏ", "cell", [w, body_height, d],
                           "Nhôm · vỏ cell", cell_evidence=True),
        "cap": _component("st255-cell-cap", "Nắp cell", "cell-cap", [w, .002, d], "Nhôm · hoàn thiện mờ"),
        "sleeve": _component("st255-cell-sleeve", "Màng cách điện cell", "insulator",
                             [w + 2 * strip, .198, d + 2 * strip], "Màng polymer · màu lam",
                             cuts=[_box([0., 0., 0.], [w, .201, d])]),
        "terminal-positive": _component("st255-cell-pos", "Cực dương cell", "dc-positive",
                                        [.040, POST_TOP - CASE_TOP, .015], "Nhôm · cực dương"),
        "terminal-negative": _component("st255-cell-neg", "Cực âm cell", "dc-negative",
                                        [.040, POST_TOP - CASE_TOP, .015], "Đồng mạ nickel · cực âm"),
        "vent": _component("st255-cell-vent", "Vùng van xả cell", "vent", [.027, .0006, .012], "Nhôm · van minh họa"),
        "pad": _component("st255-heat-pad", "Tấm tiếp xúc nhiệt cell", "thermal-pad", [.166, .0025, .064],
                          "Silicone dẫn nhiệt · giả định"),
    }


def _pack_front_definitions():
    front_openings = [_box([0., .05725, 0.], [.790, .106, .010]),
                      _box([0., -.05475, 0.], [.282, .103, .010])]
    for sign in (-1, 1):
        front_openings.extend((
            _box([sign * POWER_PORT_X, POWER_PORT_Y + .00225, 0.], [.043, .043, .010]),
            _box([sign * COOLANT_PORT_X, COOLANT_PORT_Y + .00225, 0.], [.036, .036, .010]),
            _box([sign * .176, -.07775, 0.], [.024, .028, .010]),
            _box([sign * .413, -.05075, 0.], [.027, .083, .010]),
        ))
    return {
        "front": _component("st255-pack-front", "Mặt kết nối pack", "panel", [.868, .2365, .004], "Thép phủ bột xám",
                            cuts=front_openings, service_figure="Hình 5-7, 5-14 và 5-30"),
        "lid-front-skirt": _component("st255-pack-lid-face", "Mép trước nắp pack", "lid", [.786, .102, .006],
                                      "Thép sơn xám đậm", cuts=[_box([0., 0., 0.], [.053, .053, .010])],
                                      service_figure="Hình 5-7 và 5-30"),
        "pull-fixture": _disk("st255-pack-puller", "Điểm gá kéo pack", "handle", .050, .010,
                              "Thép sáng · ren không xác nhận", cuts=[_box([0., 0., 0.], [.014, .014, .014])],
                              service_figure="§5.3.4.1 và Hình 5-30"),
        "bmu-cover": _component("st255-bmu-cover", "Nắp bảo trì BMU", "bmu-cover", [.279, .100, .011],
                                "Thép sơn trắng ngà", service_figure="Hình 5-30"),
        "bmu-cover-bolt": _disk("st255-bmu-cover-bolt", "Vít nắp BMU", "fastener", .008, .002,
                                "Thép sáng", service_figure="Hình 5-30"),
        "retainer": _component("st255-pack-retainer", "Tai giữ pack", "bracket", [.025, .080, .012], "Thép mạ xám",
                               cuts=[_box([0., y, 0.], [.009, .013, .014]) for y in (-.021, .021)],
                               service_figure="Hình 5-10 và 5-11"),
        "roller": _disk("st255-pack-roller", "Con lăn đáy pack", "roller", .028, .013, "Thép xám sẫm", axis=0,
                        service_figure="§5.3.4.1"),
        "dc-positive": _disk("st255-outlet-pos", "Đầu nối DC dương pack", "dc-positive", .040, POWER_PORT_DEPTH,
                             "Polymer cam và tiếp điểm đồng", service_figure="Hình 5-7 và 5-14"),
        "dc-negative": _disk("st255-outlet-neg", "Đầu nối DC âm pack", "dc-negative", .040, POWER_PORT_DEPTH,
                             "Polymer đen và tiếp điểm đồng", service_figure="Hình 5-7 và 5-14"),
        "communication": _component("st255-pack-comms", "Giắc truyền thông pack", "communication", [.020, .024, .010],
                                    "Polymer đen", service_figure="§5.3.2.3.5"),
        "coolant-fitting": _disk("st255-pack-coolant-qd", "Đầu nối nhanh nước làm mát", "coolant-fitting", .031, .017,
                                  "Inox và polymer đen", cuts=[_box([0., 0., 0.], [.012, .012, .021])],
                                  service_figure="Hình 5-7 và 5-14"),
    }


def _pack_definitions():
    hole_x = (-.404, .404)
    hole_z = (-.54, 0., .54)
    return {
        "tray": _component("st255-tray", "Đáy khay pack", "tray", [.868, .003, 1.415], "Thép phủ bột xám",
                           cuts=[_box([sign * .412, 0., z], [.016, .005, .031])
                                 for sign in (-1, 1) for z in (-.58, .57)]),
        "side": _component("st255-pack-side", "Vách dọc pack", "panel", [.004, .2365, 1.407], "Thép phủ bột xám"),
        "rear": _component("st255-pack-rear", "Vách sau pack", "panel", [.868, .2365, .004], "Thép phủ bột xám"),
        "lid": _component("st255-pack-lid", "Nắp pack", "lid", [.868, .003, 1.415], "Thép phủ bột xám",
                          cuts=[_cylinder([x, 0., z], .010, .006) for x in hole_x for z in hole_z]),
        "screw": _definition("st255-pack-screw", "Vít nắp pack", "fastener", _cylinder([0., 0., 0.], .009, .003),
                             "Inox · chưa có cấp bền", size=[.009, .0065, .009],
                             additions=[_cylinder([0., -.003, 0.], .004, .004)]),
        "gasket": _component("st255-pack-gasket", "Gioăng kín nắp pack", "gasket", [.868, .0045, 1.415],
                             "Elastomer · chưa thử IP", cuts=[_box([0., 0., 0.], [.860, .009, 1.407])]),
        "cold-plate": _component("st255-cold-plate", "Tấm làm mát nhôm", "cooling", PLATE_SIZE, "Nhôm · cold plate tham chiếu",
                                 cuts=[_box([x, 0., 0.], [CHANNEL_SIZE[0], CHANNEL_SIZE[1], CHANNEL_SIZE[2] + .004])
                                       for x in CHANNEL_X]),
        "coolant-channel": _component("st255-coolant-channel", "Miền chất lỏng trong kênh", "coolant-channel",
                                      CHANNEL_SIZE, "Chất tải nhiệt · miền mô phỏng"),
        "thermal-barrier": _component("st255-thermal-break", "Lớp cách nhiệt dưới cold plate", "thermal-barrier",
                                      [.756, .0035, 1.252], "Tấm cách nhiệt · giả định"),
        "electrical-barrier": _component("st255-hv-divider", "Tấm ngăn cách điện cạnh pack", "insulator",
                                         [.003, .199, 1.220], "GFRP cách điện · chưa có CTI"),
        "fuse": _component("st255-pack-fuse", "Cầu chì DC pack", "fuse", [.055, .022, .030],
                           "Gốm và đồng · chưa có đặc tính bảo vệ"),
        "bmu": _component("st255-bmu", "BMU · PCB mô hình chức năng", "bms", [.148, .079, .003], "FR-4 · solder mask xanh"),
        "chip": _component("st255-bmu-ic", "IC giám sát BMU", "ic", [.015, .015, .003], "Epoxy đen · cấu hình tham chiếu"),
        "sense-rail": _component("st255-sense-rail", "Bó dây đo cell trong máng", "harness", [.015, .012, 1.252],
                                  "Vỏ cáp polymer · kích thước minh họa"),
        **_pack_front_definitions(),
    }


def _positive_side(pack_id):
    return -1 if PACKS.index(pack_id) % 2 == 0 else 1


def _module_layout(pack_id):
    side = _positive_side(pack_id)
    # shortcut: straight rectangular coolant channels, replace with measured cold plate topology when supplied.
    return [
        ("tray", "tray", [0., -.122, 0.]), ("lid", "lid", [0., .122, 0.]),
        ("side-left", "side", [-.432, -.00225, 0.]), ("side-right", "side", [.432, -.00225, 0.]),
        ("rear", "rear", [0., -.00225, -.7055]), ("front", "front", [0., -.00225, .7055]),
        ("gasket", "gasket", [0., PACK_SEAL_Y, 0.]), ("cold-plate", "cold-plate", PLATE_CENTER),
        ("thermal-barrier", "thermal-barrier", [0., -.11875, 0.]),
        ("barrier-left", "electrical-barrier", [-.376, .001, 0.]),
        ("barrier-right", "electrical-barrier", [.376, .001, 0.]),
        ("bmu", "bmu", [0., -.055, .675]), ("fuse", "fuse", [.285, .041, .651]),
        ("sense-rail-left", "sense-rail", [-.394, .081, 0.]), ("sense-rail-right", "sense-rail", [.394, .081, 0.]),
        ("dc-positive", "dc-positive", [side * POWER_PORT_X, POWER_PORT_Y, POWER_PORT_Z]),
        ("dc-negative", "dc-negative", [-side * POWER_PORT_X, POWER_PORT_Y, POWER_PORT_Z]),
        ("lid-front-skirt", "lid-front-skirt", [0., .055, .7040]),
        ("pull-fixture", "pull-fixture", [0., .055, .7025]),
        ("bmu-cover", "bmu-cover", [0., -.057, .7000]),
        ("communication-left", "communication", [-.176, -.080, .705]),
        ("communication-right", "communication", [.176, -.080, .705]),
        ("retainer-left", "retainer", [-.413, -.053, .701]),
        ("retainer-right", "retainer", [.413, -.053, .701]),
        ("coolant-in", "coolant-fitting", [-COOLANT_PORT_X, COOLANT_PORT_Y, COOLANT_PORT_Z]),
        ("coolant-out", "coolant-fitting", [COOLANT_PORT_X, COOLANT_PORT_Y, COOLANT_PORT_Z]),
        *((f"bmu-cover-bolt-{i}-{j}", "bmu-cover-bolt", [x, y, .7065])
          for i, x in enumerate((-.114, -.038, .038, .114), 1) for j, y in enumerate((-.097, -.017), 1)),
        *((f"roller-{i}-{j}", "roller", [x, -.1095, z])
          for i, x in enumerate((-.412, .412), 1) for j, z in enumerate((-.58, .57), 1)),
        *((f"coolant-channel-{i}", "coolant-channel", [x, PLATE_CENTER[1], 0.]) for i, x in enumerate(CHANNEL_X, 1)),
        *((f"bmu-ic-{i}", "chip", [x, -.053, .678]) for i, x in enumerate((-.044, -.016, .016, .044), 1)),
        *((f"screw-{i}-{j}", "screw", [x, .122, z])
          for i, x in enumerate((-.404, .404), 1) for j, z in enumerate((-.54, 0., .54), 1)),
    ]


def _port(design, port_id, owner, label, polarity, at, *, domain=PACK_DOMAIN, required=True):
    port = Port(id=port_id, partId=owner, label=label, polarity=polarity,
                position=at, domain=domain, required=required)
    design.ports.append(port)
    return port


def _connect(design, wire_id, label, start, end):
    design.connections.append(Connection(id=wire_id, label=label, fromPortId=start.id,
                                         toPortId=end.id, domain=start.domain))


def _dc_route(design, wire_id, label, start, end):
    height = max(start.position[1], end.position[1]) + .003
    a, b = start.position, end.position
    points = [a, [a[0], height, a[2]], [a[0], height, b[2]], [b[0], height, b[2]], b]
    points = [p for i, p in enumerate(points) if not i or p != points[i - 1]]
    design.routes.append(Route(id=f"route-{wire_id}", connectionId=wire_id, label=label, points=points))


def _busbar(design, pack, wire_id, start, end, definitions):
    a, b = start.position, end.position
    # Cell sequence runs lengthwise; junctions between columns use a transverse bridge.
    collinear = abs(a[0] - b[0]) < 1e-7
    if collinear:
        size = [.025, .0018, round(abs(b[2] - a[2]) + .012, 7)]
        at = [a[0], a[1] + .0009, (a[2] + b[2]) / 2]
        shape = _box([0., 0., 0.], size)
        additions = []
    else:
        # Cross-column terminal spacing differs in both plan axes. Lift the bridge over the other pole.
        dx = abs(b[0] - a[0])
        dz = abs(b[2] - a[2])
        sign_z = 1 if a[2] > b[2] else -1
        size = [round(dx + .025, 7), .0048, round(dz + .014, 7)]
        at = [(a[0] + b[0]) / 2, a[1] + .0024, (a[2] + b[2]) / 2]
        shape = _box([0., .0015, sign_z * dz / 2], [size[0], .0018, .014])
        additions = [
            _box([dx / 2, .0015, 0.], [.025, .0018, size[2]]),
            _box([-dx / 2, -.0009, sign_z * dz / 2], [.025, .003, .014]),
            _box([dx / 2, -.0009, -sign_z * dz / 2], [.025, .003, .014]),
        ]
    code = "st255-busbar-long" if collinear else f"st255-busbar-cross-{sign_z:+d}"
    if code not in definitions:
        definitions[code] = _definition(code, "Busbar nối tiếp cell", "busbar", shape, "Đồng · chưa xác nhận tiết diện",
                                        additions=additions, size=size)
    design.parts.append(_part(wire_id.replace("-link-", "-busbar-"), pack.id, at, definitions[code], net=wire_id))


def _put_pack(design, pack, parts, cells, bars):
    x, y, z = pack.position
    for suffix, code, local in _module_layout(pack.id):
        parent = pack.id
        if code in {"lid-front-skirt", "pull-fixture", "screw"}:
            parent = f"{pack.id}-lid"
        elif code == "bmu-cover-bolt":
            parent = f"{pack.id}-bmu-cover"
        design.parts.append(_part(f"{pack.id}-{suffix}", parent, _add(pack.position, local), parts[code]))
    ns = cell_ids(pack.id)
    for i, cell_id in enumerate(ns):
        col, slot = divmod(i, 16)
        row = 15 - slot if col % 2 == 0 else slot
        cx = x + (col - 1.5) * .1837
        cz = z + (row - 7.5) * .07557
        sign = -1 if col % 2 == 0 else 1
        design.parts.append(_part(cell_id, pack.id, [cx, y + CELL_BOTTOM + (CELL_CASE[1] - .002) / 2, cz], cells["body"]))
        subparts = {
            "cap": [cx, y + CASE_TOP - .001, cz],
            "sleeve": [cx, y + CELL_BOTTOM + .100, cz],
            "terminal-positive": [cx, y + (CASE_TOP + POST_TOP) / 2, cz + sign * .025],
            "terminal-negative": [cx, y + (CASE_TOP + POST_TOP) / 2, cz - sign * .025],
            "vent": [cx, y + CASE_TOP + .0003, cz],
            "pad": [cx, y - .10275, cz],
        }
        for code, at in subparts.items():
            parent = pack.id if code == "pad" else cell_id
            design.parts.append(_part(f"{cell_id}-{code}", parent, at, cells[code]))
        for letter, polarity, offset in (("P", "positive", sign), ("N", "negative", -sign)):
            _port(design, f"{cell_id}-{letter}", cell_id, "+" if letter == "P" else "−", polarity,
                  [cx, y + POST_TOP, cz + offset * .025])
        measured = _port(design, f"{cell_id}-sense", cell_id, "V/T", "signal", [cx, y + CASE_TOP, cz],
                         domain="pack-sense")
        bmu = _port(design, f"{pack.id}-bmu-input-{i+1:02d}", f"{pack.id}-bmu", f"V/T {i+1:02d}", "signal",
                    _add(pack.position, [-.07 + i * .0022, -.027, .677]), domain="pack-sense")
        _connect(design, f"{cell_id}-measurement", "Lấy mẫu điện áp và nhiệt độ · chức năng", measured, bmu)
    _port(design, f"{pack.id}-fuse-in", f"{pack.id}-fuse", "IN", "signal", _add(pack.position, [.258, .052, .651]))
    _port(design, f"{pack.id}-fuse-out", f"{pack.id}-fuse", "OUT", "signal", _add(pack.position, [.312, .052, .651]))
    ports = {port.id: port for port in design.ports}
    for wire_id, start_id, end_id in dc_links(pack.id):
        label = "Nối tiếp cell" if "-link-" in wire_id else "Đầu nối DC pack"
        start, end = ports[start_id], ports[end_id]
        _connect(design, wire_id, label, start, end)
        if "-link-" in wire_id:
            _busbar(design, pack, wire_id, start, end, bars)
        else:
            _dc_route(design, wire_id, label, start, end)


def _cabinet_hardware():
    hinge = _component("st255-hinge", "Bản lề cửa tủ", "hinge", [.040, .110, .023], "Inox · hình học tham chiếu")
    handle = _component("st255-door-handle", "Tay khóa cửa tủ", "handle", [.045, .190, .015], "Polyamide · màu đen")
    return [("door-hinge-lower", [.525, .50, .7715], hinge), ("door-hinge-upper", [.525, 2.10, .7715], hinge),
            ("door-handle", [-.410, 1.30, .7975], handle)]


def build(study_id, title):
    """Build the component definitions once and instance one 64S layout four times."""
    baseline = powerstack.library()
    door_entry = next(item for item in baseline if item["code"] == "front-door")
    door_entry["geometry"]["cutouts"].pop()
    door_entry["geometry"]["cutouts"].append(_box([-.410, .04, .009], [.049, .195, .026]))
    door_entry.pop("version")
    door_entry["version"] = _version(door_entry)
    design = powerstack.assemble(study_id, title, baseline)
    packs = [part for part in design.parts if part.id in PACKS]
    for pack in packs:
        pack.cad = None
    for port in design.ports:
        if port.domain == "battery-series":
            port.domain = PACK_DOMAIN
        if port.part_id in PACKS:
            pack = next(pack for pack in packs if pack.id == port.part_id)
            if port.label in {"BAT+", "BAT−"}:
                sign = _positive_side(pack.id) * (1 if port.label == "BAT+" else -1)
                port.position = _add(pack.position, [sign * POWER_PORT_X, POWER_PORT_Y, POWER_PORT_Z + POWER_PORT_DEPTH / 2])
            elif port.label in {"COOL-IN", "COOL-OUT"}:
                sign = -1 if port.label == "COOL-IN" else 1
                port.position = _add(pack.position, [sign * COOLANT_PORT_X, COOLANT_PORT_Y, COOLANT_PORT_Z + .0085])
    for connection in design.connections:
        if connection.domain == "battery-series":
            connection.domain = PACK_DOMAIN
    cells, parts, bars = _cell_definitions(), _pack_definitions(), {}
    for pack in packs:
        _put_pack(design, pack, parts, cells, bars)
    cabinet = _cabinet_hardware()
    for part_id, at, definition in cabinet:
        design.parts.append(_part(part_id, "front-door" if part_id == "door-handle" else "powerstack-system", at, definition))
    cabinet_entries = {item[2]["code"]: item[2] for item in cabinet}
    return design, [*baseline, *cells.values(), *parts.values(), *bars.values(), *cabinet_entries.values()]
