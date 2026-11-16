"""Source-backed ST255CS-2H reference system with provisional internal CAD envelopes."""

from .checks import evaluate
from .models import Connection, Part, Port
from .module_design import blank_module
from .rack_pack import _box, _version, verify as verify_geometry

PROFILE = "st255cs-2h"
VIEWER = "https://baermedia-digital-events.com/sungrow/3d-energy-solutions/#/powerstack-st255"
VIEWER_ASSET = "https://baermedia-digital-events.com/sungrow/3d-energy-solutions/unity/assets/powerstack-st255.glb"
DATASHEET = "https://info-support.sungrowpower.com/datasheet-materials/b4f56963-dbd2-4c43-8cbc-0808eb4cf083.pdf"
MANUAL = "https://info-support.sungrowpower.com/product-material/db918e16-8407-420b-8964-86e1fab70128.pdf"
SYSTEM_SAFETY = "https://webstore.iec.ch/en/publication/68297"
BATTERY_SAFETY = "https://webstore.iec.ch/en/publication/29224"
INSULATION = "https://webstore.iec.ch/en/publication/59671"
FIRE = "https://www.nfpa.org/codes-and-standards/nfpa-standard-development-process/855"
SIZE = [1.150, 2.450, 1.610]
PACK_SIZE = [.868, .247, 1.415]
PACK_COUNT = 4
CELLS_PER_PACK = 64
CELL_V = 3.2
CELL_AH = 314


def facts():
    return [
        {"name": "Công suất AC định mức", "value": "125 kW · 400 V · 50/60 Hz", "url": DATASHEET, "basis": "OEM"},
        {"name": "Năng lượng và cấu hình", "value": "257 kWh · LFP 256S1P · 4 pack × 64S1P", "url": MANUAL, "basis": "OEM"},
        {"name": "Điện áp DC", "value": "819,2 V danh định · 691,2–934,4 V", "url": MANUAL, "basis": "OEM"},
        {"name": "Cell", "value": "3,2 V · 314 Ah · lăng trụ LFP · mã OEM cần đối chiếu", "url": MANUAL, "basis": "OEM"},
        {"name": "Bao tủ W × H × D", "value": "1.150 × 2.450 × 1.610 mm · ≤ 2.900 kg (manual 12/2025)", "url": MANUAL, "basis": "OEM"},
        {"name": "Làm mát", "value": "Giải nhiệt chất lỏng cho pin, thông gió cưỡng bức cho PCS", "url": MANUAL, "basis": "OEM"},
        {"name": "Điều khiển", "value": "LC300 · EMS300CP tùy chọn · Modbus TCP", "url": MANUAL, "basis": "OEM"},
        {"name": "Năng lượng tính theo cell", "value": f"{PACK_COUNT * CELLS_PER_PACK * CELL_V * CELL_AH / 1000:.3f} kWh", "url": DATASHEET, "basis": "Tính từ dữ liệu OEM"},
        {"name": "Mô hình trực quan", "value": "Trình xem trình bày, dùng để đối chiếu bố cục", "url": VIEWER, "basis": "Trực quan"},
        {"name": "Nhóm chi tiết trong GLB", "value": "Case, Door, Battery_Group, Cooling, Fire_Protect, Shelves_Interior",
         "url": VIEWER_ASSET, "basis": "Metadata GLB"},
        {"name": "Cơ khí nội bộ", "value": "Bao chi tiết và vị trí lắp sơ bộ; chờ STEP và kiểm chứng dung sai", "url": MANUAL, "basis": "Giả định"},
    ]


def library():
    # X: width, Y: height, Z: rear to front. Parts are checked in the closed position.
    catalog = [
        ("plinth", "Đế tủ", "tray", [1.15, .12, 1.61], [0, .06, 0]),
        ("top", "Nóc tủ", "panel", [1.15, .045, 1.61], [0, 2.4275, 0]),
        ("wall-left", "Vách trái", "panel", [.025, 2.28, 1.56], [-.5625, 1.26, 0]),
        ("wall-right", "Vách phải", "panel", [.025, 2.28, 1.56], [.5625, 1.26, 0]),
        ("rear-panel", "Vách lưng", "panel", [1.1, 2.28, .025], [0, 1.26, -.7925]),
        ("front-door", "Cửa tủ trước", "panel", [1.1, 2.28, .022], [0, 1.26, .794]),
        ("pack", "PACK LFP 64S1P", "battery-bank", PACK_SIZE, [-.095, .54, -.016]),
        ("pcs", "PCS SC125CX", "pcs", [.81, .32, .68], [-.09, 2.182, -.32]),
        ("cooling", "Bộ làm mát chất lỏng (LCS)", "cooling", [.81, .27, .68], [-.09, 1.848, -.32]),
        ("bsp", "Battery Supply Panel (BSP)", "aux", [.81, .18, .72], [-.09, .285, 0]),
        ("lc", "Bộ điều khiển LC300", "controller", [.12, .24, .18], [.435, 1.28, .54]),
        ("fss", "Cụm phát hiện và báo cháy", "alarm", [.12, .13, .24], [.431, 1.98, .53]),
        ("aerosol", "Cụm chữa cháy aerosol", "alarm", [.11, .14, .20], [.430, 1.74, .54]),
        ("dehumidifier", "Bộ hút ẩm", "aux", [.12, .22, .18], [.435, .93, .54]),
        ("supply", "Ống cấp nước làm mát · sơ đồ", "cooling", [.025, 1.24, .025], [.399, 1.071, -.53]),
        ("return", "Ống hồi nước làm mát · sơ đồ", "cooling", [.025, 1.24, .025], [.467, 1.071, -.53]),
    ]
    entries = []
    for code, name, kind, size, position in catalog:
        cutouts = []
        if code == "front-door":
            cutouts = [_box([col * .182, .79 + row * .045, 0], [.142, .025, .04])
                       for col in (-2, -1, 0, 1, 2) for row in (-1, 0, 1, 2)]
        entry = {"code": code, "name": name, "kind": kind, "sizeM": size, "positionM": position,
                 "material": "Chưa có dữ liệu vật liệu", "observation": "uncertain",
                 "provenance": {"kind": "oem", "name": "Sungrow ST255CS-2H · §2.3", "url": MANUAL,
                                "dimensionBasis": "OEM · Bảng 2-5" if code == "pack" else "Giả định bố trí"},
                 "rules": ["cad.solid", "cad.dimensions", "cad.fit", "cad.clash", "data.specification"],
                 "geometry": {"base": _box([0., 0., 0.], size), "cutouts": cutouts}}
        entries.append({**entry, "version": _version(entry)})
    return entries


def assemble(study_id, title, entries):
    design = blank_module(study_id, title)
    design.parts.append(Part(id="powerstack-system", kind="module", label="ST255CS-2H · Bao tủ OEM",
                             position=[0., SIZE[1] / 2, 0.], size=SIZE))
    for item in entries:
        code = item["code"]
        x, y, z = item["positionM"]
        instances = [(code, [x, y, z])] if code != "pack" else [
            (f"pack-{number}", [x, y + (PACK_COUNT - number) * .292, z]) for number in range(1, PACK_COUNT + 1)
        ]
        for part_id, position in instances:
            design.parts.append(Part.model_validate({"id": part_id, "label": item["name"], "kind": item["kind"],
                "position": position, "size": item["sizeM"], "parentId": "powerstack-system", "componentVersion": item["version"],
                "cad": {"material": item["material"], "source": MANUAL, **item["geometry"]}}))
    locations = {part.id: part.position for part in design.parts}
    locations["grid"] = [.46, .21, .68]

    def link(code, label, a, b, domain):
        for part_id, pin in (a, b):
            if not any(port.id == f"{part_id}-{pin}" for port in design.ports):
                design.ports.append(Port(id=f"{part_id}-{pin}", partId="powerstack-system" if part_id == "grid" else part_id,
                    label=pin, domain=domain, polarity="positive" if pin == "BAT+" else "negative" if pin == "BAT−" else "signal",
                    position=locations[part_id], required=True))
        design.connections.append(Connection(id=code, label=label, fromPortId="-".join(a), toPortId="-".join(b), domain=domain))

    for i in range(1, PACK_COUNT):
        link(f"series-{i}", "Nối tiếp PACK", (f"pack-{i}", "BAT−"), (f"pack-{i + 1}", "BAT+"), "battery-series")
    link("pcs-bat-pos", "DC dương", ("pack-1", "BAT+"), ("pcs", "BAT+"), "battery-series")
    link("pcs-bat-neg", "DC âm", ("pack-4", "BAT−"), ("pcs", "BAT−"), "battery-series")
    link("ac-pcs-bsp", "AC 400 V · chức năng", ("pcs", "AC"), ("bsp", "AC-IN"), "ac")
    link("ac-grid", "Điểm đấu nối AC · chức năng", ("bsp", "AC-OUT"), ("grid", "AC-GRID"), "ac")
    link("lcs-supply", "Vòng cấp · chức năng", ("cooling", "SUPPLY"), ("supply", "LCS"), "coolant")
    link("lcs-return", "Vòng hồi · chức năng", ("return", "LCS"), ("cooling", "RETURN"), "coolant")
    for i in range(1, PACK_COUNT + 1):
        link(f"coolant-in-{i}", "Cấp cho PACK · chức năng", ("supply", f"PACK{i}"), (f"pack-{i}", "COOL-IN"), "coolant")
        link(f"coolant-out-{i}", "Hồi từ PACK · chức năng", (f"pack-{i}", "COOL-OUT"), ("return", f"PACK{i}"), "coolant")
    link("monitor-pcs", "Điều khiển PCS · chức năng", ("lc", "PCS"), ("pcs", "COM"), "control")
    link("monitor-lcs", "Giám sát LCS · chức năng", ("lc", "LCS"), ("cooling", "COM"), "control")
    return design


def verify(design, entries):
    envelope = ((-SIZE[0] / 2, 0., -SIZE[2] / 2), (SIZE[0] / 2, SIZE[1], SIZE[2] / 2))
    checks = verify_geometry(design, entries, envelope=envelope)[:4]
    def check(code, label, status, detail, source):
        return {"id": code, "label": label, "status": status, "detail": detail, "source": source, "partIds": []}
    actual = {frozenset((item.from_port_id, item.to_port_id)) for item in design.connections if item.domain == "battery-series"}
    expected = {frozenset((f"pack-{i}-BAT−", f"pack-{i + 1}-BAT+")) for i in range(1, PACK_COUNT)}
    expected.update((frozenset(("pack-1-BAT+", "pcs-BAT+")), frozenset(("pack-4-BAT−", "pcs-BAT−"))))
    cells = sum(part.kind == "battery-bank" for part in design.parts) * CELLS_PER_PACK
    correct = (actual == expected and cells == 256 and not evaluate(design, "reference", 0).issues
               and round(cells * CELL_AH * CELL_V / 1000) == 257)
    checks.extend([
        check("powerstack.topology", "Đối chiếu cấu hình DC và năng lượng", "pass" if correct else "fail",
              "4 PACK × 64S1P; 819,2 V và 257,229 kWh tính từ cell. Đối chiếu sơ đồ PACK–PCS và cổng AC.", MANUAL),
        check("data.specification", "Dữ liệu cơ khí và bảo trì", "insufficient",
              "Đã dùng bao tủ và bao PACK của hãng. Cần STEP, dung sai, bệ đỡ và không gian thao tác theo §4.2.3 tại địa điểm.", MANUAL),
        check("safety.system", "An toàn hệ BESS", "insufficient",
              "Cần sơ đồ bảo vệ, phân tích nguy cơ, cấu hình đấu lưới và hồ sơ thử hệ thống.", SYSTEM_SAFETY),
        check("safety.battery", "An toàn pin ESS", "insufficient",
              "Cần truy xuất mã cell và pack, báo cáo thử đúng cấu hình và giới hạn vận hành.", BATTERY_SAFETY),
        check("safety.insulation", "Phối hợp cách điện", "insufficient",
              "Cần dữ liệu vật liệu, điện áp xung, độ nhiễm bẩn và hình học thực để kiểm khe hở và đường rò.", INSULATION),
        check("safety.fire", "PCCC tại nơi lắp đặt", "insufficient",
              "Cần địa chỉ, cấu hình PCCC giao thực tế và báo cáo thử phù hợp; NFPA 855 là nguồn đối chiếu khi áp dụng.", FIRE),
        check("thermal.inputs", "Kiểm chứng làm mát", "insufficient",
              "Cần dữ liệu cell, nguồn nhiệt, hình học cold plate, lưu lượng, đặc tính bơm và số đo độc lập.", MANUAL),
    ])
    return checks


def detailed(study_id, title):
    from .powerstack_pack import build
    from .powerstack_verify import check_detailed

    design, entries = build(study_id, title)
    return design, entries, check_detailed(design, entries)
