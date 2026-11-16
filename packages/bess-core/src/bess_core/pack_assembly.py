"""Controlled mechanical fixture for the Topwell 4S2P concept."""

from .models import CadPrimitive, Part, PartCad


TOPWELL_ASSEMBLY = "topwell-ifr21700-4s2p"
TOPWELL_SOURCE = "https://www.topwellpower.com/pages/ifr21700-cell-engineering-reference"
TOPWELL_CELL_LABEL = "Topwell IFR21700 TWE0501"
TOPWELL_SIZE_MM = (21.7, 70.8, 21.7)
TOPWELL_GAP_MM = 3.0
TOPWELL_TOLERANCE_M = 0.0002
POSITIVE_BUTTON_HEIGHT_M = 0.0005
PLATE_CONTACT_DIA_M = 0.008
BUSBAR_WIDTH_M = 0.008
BUSBAR_THICKNESS_M = 0.0006
TAKEOFF_LENGTH_M = 0.008
C110_SOURCE = "https://alloys.copper.org/alloy/C11000"
FR4_SOURCE = "https://www.norplex-micarta.com/grades/np510A/"
AL6061_SOURCE = "https://www.hydro.com/en/global/aluminium/products/extruded-profiles/alloys-for-extruded-profiles/6061-alloy/"
POLYESTER_SOURCE = "https://mylar.com/market-areas-for-mylar-specialty-films-range/mylar-polyester-film-for-electrical-insulation/"


def primitive(size, offset=(0.0, 0.0, 0.0), *, shape="box"):
    return CadPrimitive(shape=shape, offset=list(offset), size=list(size))


def topwell_cell_cad(size, *, positive_up):
    diameter, height, _ = size
    button = POSITIVE_BUTTON_HEIGHT_M
    sign = 1 if positive_up else -1
    return PartCad(
        material="lfp-equivalent", source=TOPWELL_SOURCE, terminalUp="positive" if positive_up else "negative",
        base=primitive([diameter, height - button, diameter], [0.0, -sign * button / 2, 0.0], shape="cylinder"),
        additions=[primitive([PLATE_CONTACT_DIA_M, button, PLATE_CONTACT_DIA_M],
                             [0.0, sign * (height - button) / 2, 0.0], shape="cylinder")],
    )


def module_takeoff_x(group_x):
    return group_x + (-1 if group_x < 0 else 1) * TAKEOFF_LENGTH_M


def topwell_hardware(module_id, cells, cell_height, pitch_x, pitch_z, span_x, span_z):
    def component(identifier, label, kind, position, size, material, source, **cad_options):
        base = cad_options.pop("base", primitive(size))
        return Part(id=identifier, label=label, kind=kind, position=position, size=size, parentId=module_id,
                    cad=PartCad(material=material, source=source, base=base, **cad_options))

    tray_width, tray_depth = span_x + 0.004, span_z + 0.004
    tray_floor, tray_top, rim, floor_thickness = -0.005, 0.007, 0.0015, 0.002
    tray_height = tray_top - tray_floor
    inner_depth = tray_depth - 2 * rim
    vents = [primitive([0.012, 0.005, rim * 2], [(index - 1) * pitch_x, 0.0015, side * (tray_depth - rim) / 2])
             for index in range(3) for side in (-1, 1)]
    yield component("tray", "Khay thoáng nhôm 6061", "tray", [0.0, (tray_floor + tray_top) / 2, 0.0],
                    [tray_width, tray_height, tray_depth], "aluminum-6061", AL6061_SOURCE,
                    cutouts=[primitive([tray_width + 0.002, tray_height, inner_depth], [0.0, floor_thickness, 0.0]),
                             *vents])

    hole_diameter = cells[0].size[0] + 2 * TOPWELL_TOLERANCE_M + 0.0002
    hole_pitch = [primitive([hole_diameter, 0.004, hole_diameter], [cell.position[0], 0.0, cell.position[2]],
                            shape="cylinder") for cell in cells]
    for where, y in (("lower", 0.004), ("upper", cell_height - 0.004)):
        yield component(f"holder-{where}", "Tấm định vị cách điện FR-4", "insulator", [0.0, y, 0.0],
                        [span_x, 0.002, inner_depth], "fr4", FR4_SOURCE, cutouts=hole_pitch)

    # Two terminal rows and one cross-tie form a single open busbar for each series net.
    for index, net in enumerate(("pack-negative", "series-1", "series-2", "series-3", "pack-positive")):
        upper = index % 2 == 1
        rail_x = (max(0, index - 1) + min(3, index)) / 2 * pitch_x - 1.5 * pitch_x
        rail_y = cell_height + BUSBAR_THICKNESS_M / 2 if upper else -BUSBAR_THICKNESS_M / 2
        web = [BUSBAR_WIDTH_M, BUSBAR_THICKNESS_M, pitch_z + BUSBAR_WIDTH_M]
        base = primitive(web)
        if 0 < index < 4:
            strip = [pitch_x + BUSBAR_WIDTH_M, BUSBAR_THICKNESS_M, BUSBAR_WIDTH_M]
            wings = [primitive(strip, [0.0, 0.0, side * pitch_z / 2]) for side in (-1, 1)]
            width = strip[0]
            label = "Busbar nối tiếp chữ H · C110"
        else:
            takeoff = module_takeoff_x(rail_x) - rail_x
            offset = takeoff / 2
            width = BUSBAR_WIDTH_M + abs(takeoff)
            base = primitive(web, [-offset, 0.0, 0.0])
            wings = [primitive([width, BUSBAR_THICKNESS_M, BUSBAR_WIDTH_M])]
            rail_x += offset
            label = "Busbar đầu ra · C110"
        yield component(f"busbar-{net}", label, "busbar", [rail_x, rail_y, 0.0],
                        [width, BUSBAR_THICKNESS_M, web[2]], "copper-c110", C110_SOURCE,
                        base=base, additions=wings, netId=net)

    ring_thickness, ring_diameter, ring_bore = 0.00035, 0.020, 0.010
    for cell in cells:
        sign = 1 if cell.cad.terminal_up == "positive" else -1
        x, _, z = cell.position
        shoulder_y = cell_height - POSITIVE_BUTTON_HEIGHT_M if sign == 1 else POSITIVE_BUTTON_HEIGHT_M
        ring_size = [ring_diameter, ring_thickness, ring_diameter]
        yield component(f"washer-{cell.id}", "Vòng cách điện PET", "insulator",
                        [x, shoulder_y + sign * ring_thickness / 2, z], ring_size, "polyester-insulation", POLYESTER_SOURCE,
                        base=primitive(ring_size, shape="cylinder"),
                        cutouts=[primitive([ring_bore, 2 * ring_thickness, ring_bore], shape="cylinder")])
