"""Reference 2S1P design drawing and electrical topology."""

from .models import Cable, Connection, Fixture, Part, Port, Route


MODULE_ID = "module-2s1p"


def testbench_nets(cells):
    """Physical electrical nets of the registered module testbench."""
    return [
        {"id": "pack-positive", "terminals": [cells[1]["id"] + "-positive", "breaker-in", "voltage-positive"],
         "simscape": ["modulePositive", "breakerInput", "voltagePositive"]},
        {"id": "series-jumper", "terminals": [cells[0]["id"] + "-positive", cells[1]["id"] + "-negative"],
         "simscape": []},
        {"id": "load-feed", "terminals": ["breaker-out", "load-positive"], "simscape": ["breakerOutput", "loadPositive"]},
        {"id": "pack-negative", "terminals": [cells[0]["id"] + "-negative", "load-negative", "voltage-negative", "ground"],
         "simscape": ["moduleNegative", "loadNegative", "voltageNegative", "electricalGround", "solverReference"]},
    ]


def blank_module(study_id: str, title: str) -> Fixture:
    return Fixture(studyId=study_id, title=title, parts=[], ports=[], connections=[], routes=[],
                   cable=Cable(resistivityOhmM=1.724e-8, areaM2=1e-6, contactResistanceOhm=0.0, currentA=0.0))


def reference_module(study_id: str, title: str, cells: list[dict]) -> Fixture:
    design = blank_module(study_id, title)
    left, right = cells
    diameter, height, depth = left["size"]
    span = right["position"][0] - left["position"][0] + diameter
    design.parts.append(Part(id=MODULE_ID, label="Module 2S1P", kind="module",
                             position=[0, height / 2, 0], size=[span, height, depth + 0.002]))
    for index, cell in enumerate(cells):
        cell_id = cell["id"]
        x, y, z = cell["position"]
        half_height = cell["size"][1] / 2
        design.parts.append(Part(id=cell_id, label=f"LG M50 · {cell['label']}", kind="cell",
                                 position=cell["position"], size=cell["size"], parentId=MODULE_ID))
        for role, polarity, terminal_y, required in (("+", "positive", y + half_height, index == 0),
                                                      ("−", "negative", y - half_height, index == 1)):
            design.ports.append(Port(id=f"{cell_id}-{polarity}", partId=cell_id, label=role,
                                     domain="battery-series", polarity=polarity,
                                     position=[x, terminal_y, z], required=required))
    positive, series, _, negative = testbench_nets(cells)
    ports = {port.id: port for port in design.ports}
    for net, polarity, sign, cell in [(negative, "negative", "−", left), (positive, "positive", "+", right)]:
        cell_port = ports[net["terminals"][0]]
        x, y, z = cell_port.position
        external = Port(id=f"{MODULE_ID}-{polarity}", partId=MODULE_ID, label=sign, domain="battery-series",
                        polarity=polarity, position=[x, y, z + cell["size"][2] / 2], required=False)
        design.ports.append(external)
        label = "Cực âm module" if polarity == "negative" else "Cực dương module"
        wire_start, wire_end = (external, cell_port) if polarity == "negative" else (cell_port, external)
        design.connections.append(Connection(id=net["id"], label=label, fromPortId=wire_start.id,
                                             toPortId=wire_end.id, domain="battery-series"))
        design.routes.append(Route(id="route-" + net["id"], connectionId=net["id"], label=label,
                                   points=[wire_start.position, wire_end.position]))
    source, target = (ports[terminal] for terminal in series["terminals"])
    label = "Cầu nối tiếp"
    design.connections.append(Connection(id=series["id"], label=label, fromPortId=source.id,
                                         toPortId=target.id, domain="battery-series"))
    start, end = source.position, target.position
    bend = max(start[2], end[2]) + diameter / 2 + 0.002
    design.routes.append(Route(id="route-series-jumper", connectionId=series["id"], label=label,
                               points=[start, [start[0], start[1], bend], [end[0], end[1], bend], end]))
    return design
