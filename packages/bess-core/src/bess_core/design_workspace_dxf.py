"""ASCII AutoCAD 2000 drawing (mm). Fully elevated routes use 3D polylines.

Each entity's BESS_STUDIO XDATA contains an ASCII JSON object split into consecutive 1000
strings. CABLE_ROUTE follows actual bindings. INTENDED_PORT locates planned terminals without
drawing a connection. ROUTE_ANCHOR preserves every editable waypoint, including coincidences.
EQUIPMENT_PORT locates declared terminals. CAD_PART stores each placed prism's closed
footprint, base elevation and height. CAD_ASSEMBLY stores placement frame origins.
"""
import json
from hashlib import sha256
from math import inf
import re


LAYERS = {"CABLE_ROUTE": 5, "ROUTE_ANCHOR": 3, "EQUIPMENT_PORT": 7, "INTENDED_PORT": 4,
          "ERC_ISSUE": 1, "LABEL": 7, "PROJECT_INFO": 7}


def label(value):
    # Group values occupy one physical line. Preserve Unicode on ASCII-only DXF readers.
    chunks = []
    for char in str(value):
        if char in "\r\n\t":
            chunks.append(" ")
        elif ord(char) > 126 or ord(char) < 32 or char == "\\":
            utf16 = char.encode("utf-16-be")
            chunks.extend("\\U+" + utf16[i:i + 2].hex().upper() for i in range(0, len(utf16), 2))
        else:
            chunks.append(char)
    return "".join(chunks)


def export_workspace_dxf(snapshot):
    design = snapshot["design"]
    groups = []
    handle = 256
    extent_min = [inf, inf, inf]
    extent_max = [-inf, -inf, -inf]

    def add(*pairs):
        for code, value in pairs:
            groups.append(f"{code}\r\n{value}\r\n")

    def include(x, y, z):
        for axis, value in enumerate((x, y, z)):
            extent_min[axis] = min(extent_min[axis], value)
            extent_max[axis] = max(extent_max[axis], value)

    def next_handle():
        nonlocal handle
        value = f"{handle:X}"
        handle += 1
        return value

    def start(kind, layer, subclass, owner=None):
        value = next_handle()
        add((0, kind), (5, value))
        if owner:
            add((330, owner))
        add((100, "AcDbEntity"), (8, layer), (100, subclass))
        return value

    def attach(data):
        value = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        add((1001, "BESS_STUDIO"))
        add(*[(1000, value[i:i + 200]) for i in range(0, len(value), 200)])

    def point(layer, xy, info, z=0):
        start("POINT", layer, "AcDbPoint")
        add((10, xy[0]), (20, xy[1]), (30, z))
        include(xy[0], xy[1], z)
        attach(info)

    def text(layer, xy, size, message, info=None):
        start("TEXT", layer, "AcDbText")
        add((10, xy[0]), (20, xy[1]), (30, 0), (40, size), (1, label(message)), (100, "AcDbText"))
        # The receiver selects the text font. Reserve space for glyphs above, below and right of the baseline.
        x, y = xy
        include(x - size / 2, y - size / 2, 0)
        include(x + (len(message) + 1) * size, y + 1.5 * size, 0)
        if info is not None:
            attach(info)

    instances = (snapshot.get("cadGeometry") or {}).get("instances", [])
    layers = {**LAYERS, "CAD_PART": 3, "CAD_ASSEMBLY": 4} if instances else LAYERS
    mechanical = {}
    layer_names = {}
    for item in (design.get("cadModel") or {}).get("layers") or []:
        key = item["id"]
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", key)[:32].strip("_") or "LAYER"
        name = "BESS_" + slug + "_" + sha256(key.encode("utf8")).hexdigest()[:16]
        mechanical[name] = item
        layer_names[key] = name
    layers = {**layers, **dict.fromkeys(mechanical, 3)}
    route_results = {row["routeId"]: row for row in snapshot["analysis"]["electrical"]}
    ports = {p["id"]: (p["xMm"], p["yMm"]) for eq in design["equipment"] for p in eq["ports"]}
    elevations = {p["id"]: p.get("zMm") for eq in design["equipment"] for p in eq["ports"]}
    has_z = bool(instances or any(z is not None for z in elevations.values())
                 or any(row.get("geometryMode") for row in route_results.values()))
    point_layers = ("EQUIPMENT_PORT", "ROUTE_ANCHOR", "INTENDED_PORT", "ERC_ISSUE")
    if has_z:
        layers.update({name + "_XY_ONLY": 2 for name in point_layers})

    def located_point(layer, xy, data, elevation):
        if has_z and elevation is None:
            point(layer + "_XY_ONLY", xy, {**data, "zMm": None, "projectionOf": layer})
        else:
            point(layer, xy, data, elevation if elevation is not None else 0)
    if any(row.get("geometryMode") == "incomplete-xyz" for row in route_results.values()):
        layers = {**layers, "ROUTE_PROJECTION": 2}
    app_table, layer_table = next_handle(), next_handle()
    add((0, "SECTION"), (2, "TABLES"),
        (0, "TABLE"), (2, "APPID"), (5, app_table), (330, "0"), (100, "AcDbSymbolTable"), (70, 1),
        (0, "APPID"), (5, next_handle()), (330, app_table), (100, "AcDbSymbolTableRecord"),
        (100, "AcDbRegAppTableRecord"), (2, "BESS_STUDIO"), (70, 0), (0, "ENDTAB"),
        (0, "TABLE"), (2, "LAYER"), (5, layer_table), (330, "0"), (100, "AcDbSymbolTable"), (70, len(layers)))
    for name, color in layers.items():
        layer = mechanical.get(name)
        add((0, "LAYER"), (5, next_handle()), (330, layer_table), (100, "AcDbSymbolTableRecord"), (100, "AcDbLayerTableRecord"), (2, name),
            (70, 4 if layer and layer["locked"] else 0), (62, color), (6, "CONTINUOUS"))
        if layer:
            attach(layer)
    add((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))

    coords = list(ports.values()) + [(p["xMm"], p["yMm"]) for r in design["routes"] for p in r["points"]]
    for instance in instances:
        coords.extend(p[:2] for p in instance["outlineMm"] or [instance["worldOriginMm"]])
    xs, ys = zip(*(coords or [(0, 0)]))
    size = max(1, max(max(xs) - min(xs), max(ys) - min(ys)) / 125)
    meta = {k: snapshot[k] for k in ("projectId", "revision", "designRevision", "cadRevision", "state")}
    meta.update(caseId=design["caseId"], name=design["name"], units="mm", plane="XY", coordinateScope="project-local")
    if has_z:
        meta.update(plane="XYZ", projectionLayer="ROUTE_PROJECTION", unknownElevationLayers=[name + "_XY_ONLY" for name in point_layers])
    survey_ports = {}
    survey_elevations = {}
    if (site := design.get("siteSurvey")) and site.get("coordinateBasis"):
        meta["coordinateBasis"] = site["coordinateBasis"]
    for entry in snapshot.get("surveyImports", []):
        for row in entry["rows"]:
            key = (row["equipmentId"], row["portId"])
            survey_ports[key] = {
                "filename": entry["filename"], "sourceVersion": entry["sourceVersion"], "sha256": entry["sha256"],
                "importRevision": entry["revision"], "row": row["row"], "unit": row["unit"],
                "xMm": row["xMm"], "yMm": row["yMm"],
            }
            if "sourceZ" in row:
                survey_ports[key].update(zMm=row["zMm"], sourceZ=row["sourceZ"])
                survey_elevations[key] = survey_ports[key]
    text("PROJECT_INFO", (min(xs), max(ys) + size * 7), size, design["name"], meta)
    text("PROJECT_INFO", (min(xs), max(ys) + size * 5), size,
         f'{snapshot["projectId"]} | R{snapshot["revision"]} | DESIGN {snapshot["designRevision"]} | CAD {snapshot["cadRevision"]}')
    text("PROJECT_INFO", (min(xs), max(ys) + size * 3), size,
         f'{design["caseId"]} | {"XYZ MODEL" if has_z else "XY PLAN"} | mm')
    for instance in instances:
        info = {key: instance[key] for key in ("id", "definitionId", "kind", "parentId", "anchorPortId",
                                                "worldOriginMm", "worldYawDeg", "sizeMm")}
        origin = instance["worldOriginMm"]
        assigned = layer_names.get(instance.get("layerId"))
        if assigned:
            info.update(layerId=instance["layerId"], layerLocked=mechanical[assigned]["locked"])
        if instance["kind"] == "assembly":
            point(assigned or "CAD_ASSEMBLY", origin, info, origin[2])
        else:
            outline = instance["outlineMm"]
            start("LWPOLYLINE", assigned or "CAD_PART", "AcDbPolyline")
            add((90, len(outline)), (70, 1), (38, origin[2]), (39, instance["sizeMm"][2]))
            for x, y, _ in outline:
                add((10, x), (20, y))
                include(x, y, origin[2])
                include(x, y, origin[2] + instance["sizeMm"][2])
            attach(info)
        text(assigned or "LABEL", (origin[0], origin[1] + size / 2), size, instance["id"])
    for eq in design["equipment"]:
        for p in eq["ports"]:
            xy = ports[p["id"]]
            info = {"equipmentId": eq["id"], "portId": p["id"]}
            if acquisition := survey_ports.get((eq["id"], p["id"])):
                info["lastSurveyObservation"] = acquisition
            if height := survey_elevations.get((eq["id"], p["id"])):
                info["lastSurveyElevationObservation"] = height
            if has_z:
                info["zMm"] = p.get("zMm")
            located_point("EQUIPMENT_PORT", xy, info, p.get("zMm"))
            note = " | XY ONLY - Z UNKNOWN" if has_z and p.get("zMm") is None else ""
            text("LABEL", (xy[0] + size / 2, xy[1] + size / 2), size, f'{eq["id"]} / {p["id"]}' + note)
    for r in design["routes"]:
        anchors = [(p["xMm"], p["yMm"]) for p in r["points"]]
        result = route_results.get(r["id"], {})
        mode = result.get("geometryMode")
        z_values = [p.get("zMm") for p in r["points"]]
        vertices = ([ports[r["fromPortId"]]] if r["fromPortId"] else []) + anchors
        if r["fromPortId"]:
            z_values.insert(0, elevations[r["fromPortId"]])
        if r["toPortId"]:
            vertices.append(ports[r["toPortId"]])
            z_values.append(elevations[r["toPortId"]])
        if mode == "xyz":
            vertices = [(*xy, z) for xy, z in zip(vertices, z_values, strict=True)]
        path = [p for i, p in enumerate(vertices) if i == 0 or p != vertices[i - 1]]
        route = {k: r[k] for k in ("id", "expectedFromPortId", "expectedToPortId", "fromPortId", "toPortId")}
        bend = next((item for item in snapshot["analysis"].get("bends", []) if item["routeId"] == r["id"]), None)
        if bend:
            route["bendCheck"] = {k: bend.get(k) for k in ("status", "minimumRadiusMm", "documentId", "edition", "locator",
                                                            "ruleId", "ruleVersion", "scope")}
            route["centerlineRepresentation"] = "polyline"
        corners = {c["pointIndex"]: c for c in bend["corners"]} if bend else {}
        layer = "ROUTE_PROJECTION" if mode == "incomplete-xyz" else "CABLE_ROUTE"
        if mode:
            route.update(geometryMode=mode, missingElevations=result["missingElevations"])
        if len(path) == 1:
            point(layer, path[0], route, path[0][2] if mode == "xyz" else 0)
        elif mode == "xyz":
            polyline = start("POLYLINE", layer, "AcDb3dPolyline")
            add((66, 1), (10, 0), (20, 0), (30, 0), (70, 8))
            attach(route)
            for x, y, z in path:
                start("VERTEX", layer, "AcDbVertex", owner=polyline)
                add((100, "AcDb3dPolylineVertex"), (10, x), (20, y), (30, z), (70, 32))
                include(x, y, z)
            add((0, "SEQEND"), (5, next_handle()), (330, polyline), (100, "AcDbEntity"), (8, layer))
        else:
            start("LWPOLYLINE", layer, "AcDbPolyline")
            add((90, len(path)), (70, 0))
            for x, y in path:
                add((10, x), (20, y))
                include(x, y, 0)
            attach(route)
        for index, xy in enumerate(anchors):
            info = {"routeId": r["id"], "index": index}
            if index in corners:
                corner = corners[index]
                info["bendCheck"] = {k: corner.get(k) for k in ("turnDeg", "declaredRadiusMm", "tangentMm", "status")}
            z = r["points"][index].get("zMm")
            if has_z:
                info["zMm"] = z
            located_point("ROUTE_ANCHOR", xy, info, z)
        caption = r["id"] + (" | XY PROJECTION - INCOMPLETE Z" if mode == "incomplete-xyz" else "")
        text("LABEL", (anchors[0][0], anchors[0][1] - size * 1.5), size, caption)
        for end, key, expected_key, anchor in (("from", "fromPortId", "expectedFromPortId", anchors[0]),
                                               ("to", "toPortId", "expectedToPortId", anchors[-1])):
            actual, expected = r[key], r[expected_key]
            info = {"routeId": r["id"], "end": end, "expectedPortId": expected, "actualPortId": actual}
            located_point("INTENDED_PORT", ports[expected], info, elevations[expected])
            if actual != expected:
                issue = ports[actual] if actual else anchor
                z = elevations[actual] if actual else r["points"][0 if end == "from" else -1].get("zMm")
                located_point("ERC_ISSUE", issue, info, z)
                text("ERC_ISSUE", (issue[0], issue[1] + size), size,
                     f'{r["id"]} {end}: {actual or "OPEN"} -> {expected}')
    add((0, "ENDSEC"), (0, "EOF"))
    header = [(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"), (9, "$INSUNITS"), (70, 4),
              (9, "$MEASUREMENT"), (70, 1), (9, "$HANDSEED"), (5, f"{handle:X}")]
    for key, xyz in (("$EXTMIN", extent_min), ("$EXTMAX", extent_max)):
        header.append((9, key))
        header.extend(zip((10, 20, 30), xyz, strict=True))
    header.append((0, "ENDSEC"))
    groups[:0] = [f"{code}\r\n{value}\r\n" for code, value in header]
    return "".join(groups)
