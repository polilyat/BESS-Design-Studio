"""Project electrical topology and bill of materials for one design revision."""

import csv
from collections import Counter, defaultdict
from hashlib import sha256
from io import StringIO
import json
import re

from .csv_export import safe_cell
from .models import Connection, Fixture, Port, Snapshot


_PACK_BRANCH = re.compile(r"(pack-(?:negative|positive))-\d+|(series-\d+)-(?:from|to)-\d+")


def _conducts(wire: Connection, terminals: dict[str, Port]) -> bool:
    start = terminals.get(wire.from_port_id)
    end = terminals.get(wire.to_port_id)
    if start is None or end is None or start.id == end.id or start.domain != wire.domain or end.domain != wire.domain:
        return False
    return wire.domain != "dc" or {start.polarity, end.polarity} != {"positive", "negative"}


def _net_id(wires: list[Connection]) -> str:
    if wires[0].domain == "battery-series":
        if match := _PACK_BRANCH.fullmatch(wires[0].id):
            first = match[1] or match[2]
            if all(wire.id.startswith(first + "-") for wire in wires):
                return first
    return wires[0].id


def netlist_artifact(design: Fixture | Snapshot, revision_id: str) -> dict:
    """Map wire branches to nets without equating a component's distinct terminals."""
    terminals = {port.id: port for port in design.ports}
    roots = {port_id: port_id for port_id in terminals}

    def find(identifier: str) -> str:
        while roots[identifier] != identifier:
            roots[identifier] = roots[roots[identifier]]
            identifier = roots[identifier]
        return identifier

    connections = sorted(design.connections, key=lambda wire: wire.id)
    valid: list[Connection] = []
    invalid: list[Connection] = []
    for wire in connections:
        if _conducts(wire, terminals):
            roots[find(wire.to_port_id)] = find(wire.from_port_id)
            valid.append(wire)
        else:
            invalid.append(wire)
    grouped = defaultdict(list)
    for wire in valid:
        grouped[find(wire.from_port_id)].append(wire)

    branches = [(group, True) for group in grouped.values()] + [([wire], False) for wire in invalid]
    identifiers = [_net_id(group) if complete else group[0].id for group, complete in branches]
    counts = Counter(identifiers)
    reserved = {wire.id for wire in connections}
    nets = []
    net_by_wire = {}
    active_net_by_terminal = {}
    for (group, complete), candidate in zip(branches, identifiers, strict=True):
        identifier = candidate
        if counts[candidate] > 1 or (candidate in reserved and candidate != group[0].id):
            identifier = group[0].id
        members = sorted({port_id for wire in group for port_id in (wire.from_port_id, wire.to_port_id)
                          if port_id in terminals})
        connection_ids = [wire.id for wire in group]
        nets.append({"id": identifier, "label": group[0].label, "terminals": members,
                     "connectionIds": connection_ids, "complete": complete})
        net_by_wire.update((wire_id, identifier) for wire_id in connection_ids)
        if complete:
            active_net_by_terminal.update((port_id, identifier) for port_id in members)

    part_terminals = defaultdict(list)
    ports = []
    for terminal in sorted(terminals.values(), key=lambda port: port.id):
        part_terminals[terminal.part_id].append(terminal.id)
        ports.append({"id": terminal.id, "componentId": terminal.part_id, "label": terminal.label,
                      "polarity": terminal.polarity, "domain": terminal.domain,
                      "netId": active_net_by_terminal.get(terminal.id)})
    components = []
    groups = defaultdict(list)
    busbar_nets = {}
    tray_parents = {part.parent_id for part in design.parts if part.kind == "tray"}
    for part in sorted(design.parts, key=lambda part: part.id):
        description = part.label
        if part.kind == "cell" and part.parent_id == "module-2s1p":
            description = part.label.partition(" · ")[0]
        components.append({"id": part.id, "label": part.label, "kind": part.kind, "parentId": part.parent_id,
                           "terminalIds": part_terminals[part.id], "position": part.position, "size": part.size})
        if part.kind == "module" and part.id in tray_parents:
            continue
        cad = getattr(part, "cad", None)
        if part.kind == "busbar" and cad and cad.net_id:
            busbar_nets[part.id] = cad.net_id
        groups[(part.kind, description, tuple(part.size))].append(part.id)

    bom = []
    for (kind, description, size), part_ids in sorted(groups.items()):
        digest = sha256(json.dumps([kind, description, size]).encode()).hexdigest()[:12]
        net_ids = {active_net_by_terminal[terminal_id] for part_id in part_ids for terminal_id in part_terminals[part_id]
                   if terminal_id in active_net_by_terminal}
        net_ids.update(busbar_nets[part_id] for part_id in part_ids if part_id in busbar_nets)
        bom.append({"code": f"{kind}-{digest}", "description": description, "quantity": len(part_ids),
                    "unit": "cái", "partIds": part_ids, "netIds": sorted(net_ids), "connectionIds": []})
    nets.sort(key=lambda net: net["id"])
    realized_nets = set(busbar_nets.values())
    domains = {wire.id: wire.domain for wire in connections}
    for net in nets:
        if net["id"] in realized_nets:
            continue
        pipe = domains[net["connectionIds"][0]] == "coolant"
        prefix, label = ("pipe-", "Đường làm mát") if pipe else ("wire-", "Nhánh dây")
        bom.append({"code": prefix + net["id"], "description": f"{label} · {net['label']}",
                    "quantity": len(net["connectionIds"]), "unit": "nhánh", "partIds": [],
                    "netIds": [net["id"]], "connectionIds": net["connectionIds"]})
    route_ids = defaultdict(list)
    for route in sorted(design.routes, key=lambda route: route.id):
        route_ids[route.connection_id].append(route.id)
    wires = []
    for wire in connections:
        data = wire.model_dump(by_alias=True)
        data["netId"] = net_by_wire[wire.id]
        data["routeIds"] = route_ids[wire.id]
        wires.append(data)

    netlist = {"schemaVersion": 1, "studyId": design.study_id, "revisionId": revision_id, "components": components,
               "terminals": ports, "nets": nets, "wires": wires, "bom": bom}
    netlist["sha256"] = sha256(json.dumps(netlist, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return netlist


def bom_csv(netlist: dict) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(("study_id", "revision_id", "netlist_sha256", "code", "description", "quantity",
                     "unit", "part_ids", "net_ids", "connection_ids"))
    for row in netlist["bom"]:
        fields = (netlist["studyId"], netlist["revisionId"], netlist["sha256"], row["code"], row["description"],
                  row["quantity"], row["unit"], " ".join(row["partIds"]), " ".join(row["netIds"]),
                  " ".join(row["connectionIds"]))
        writer.writerow([safe_cell(value) for value in fields])
    return output.getvalue()
