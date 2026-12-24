"""Render a Studio CAD manifest as GLB and a still image using Blender."""

import hashlib
import json
import math
import re
import sys
from os import environ
from pathlib import Path

import bpy
from mathutils import Vector

ASSETS = Path(__file__).resolve().parent
EXTERIOR_PREFIX = "cabinet-exterior-"
BADGE_PREFIX = EXTERIOR_PREFIX + "badge-"
TRIANGULAR_GRILLES = {"triangle-mesh", "perforated-triangles"}
GRILLE_TEXTURES = {"diamond-mesh", "horizontal-louvers"} | TRIANGULAR_GRILLES


def finish(part_id, kind, material):
    case = (kind + " " + material).lower()
    if kind == "bmu-cover":
        return (0.54, 0.56, 0.49), 0.34, 0.52
    if part_id.startswith("pack-") and part_id.endswith("-dc-positive"):
        return (0.76, 0.17, 0.022), 0.10, 0.45
    if part_id.startswith("pack-") and part_id.endswith("-dc-negative"):
        return (0.030, 0.044, 0.059), 0.10, 0.52
    if part_id.endswith("-lid-front-skirt"):
        return (0.16, 0.23, 0.30), 0.44, 0.44
    if "cell " in case:
        return (0.18, 0.36, 0.50), 0.55, 0.36
    if any(token in case for token in ("copper", "đồng", "busbar")):
        return (0.67, 0.31, 0.11), 0.76, 0.31
    if any(token in case for token in ("pcb", "bmu", "bms")):
        return (0.022, 0.24, 0.12), 0.10, 0.47
    if any(token in case for token in ("seal", "gasket", "gioăng", "rubber")):
        return (0.028, 0.041, 0.060), 0.02, 0.84
    if any(token in case for token in ("insulat", "cách điện", "poly", "silicone")):
        return (0.50, 0.29, 0.13), 0.06, 0.66
    if any(token in case for token in ("panel", "lid", "powder", "sơn")):
        return (0.22, 0.30, 0.41), 0.18, 0.54
    return (0.44, 0.49, 0.56), 0.58, 0.35


def linear_rgb(color):
    rgb = (int(color[index:index + 2], 16) / 255 for index in (1, 3, 5))
    return tuple(value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in rgb)


def concept_finish(part, palette):
    kind = "oem-component" if part.get("oemGeometry") else part["kind"]
    color, metalness, roughness, pattern = (palette["parts"].get(part["id"]) or
                                            palette["kinds"].get(kind) or palette["default"])
    if part["id"].startswith(EXTERIOR_PREFIX):
        coating = re.search(r" (#[0-9A-Fa-f]{6})(?: texture=(diamond-mesh|horizontal-louvers|triangle-mesh|perforated-triangles)| ink=#[0-9A-Fa-f]{6})?$", part.get("material") or "")
        if coating:
            pattern = coating[2] if coating[2] and part["id"].startswith(EXTERIOR_PREFIX + "grille-") else "powder"
            color, metalness, roughness = coating[1], .10, .52
    return linear_rgb(color), metalness, roughness, pattern


def make_material(color, metalness, roughness, pattern=None):
    material = bpy.data.materials.new(f"Studio finish {len(bpy.data.materials)}")
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    bsdf = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metalness
    bsdf.inputs["Roughness"].default_value = roughness

    grille = pattern in GRILLE_TEXTURES
    perforated = pattern == "perforated-triangles"
    size = 256 if perforated else 64 if grille else 32
    image = bpy.data.images.new(material.name, width=size, height=size)
    image.colorspace_settings.name = "Non-Color"
    pixels = []
    grille_pixels = []
    for y in range(size):
        for x in range(size):
            angle = 2 * math.pi / size
            seed = (x * 374761393 + y * 668265263) & 0xffffffff
            fleck = (((seed ^ (seed >> 13)) * 1274126177 & 0xffffffff) >> 20) / 4095 * 2 - 1
            if grille:
                # Horizontal ribs pass through each diagonal intersection in the triangular lattice.
                if pattern in TRIANGULAR_GRILLES:
                    lines = (1.5 * x + y, 1.5 * x - y, 2 * y)
                else:
                    lines = (x + y, x - y) if pattern == "diamond-mesh" else (y,)
                distance = min(abs((4 * line / size + .5) % 1 - .5) for line in lines)
                relief = 1 - 2 * min(distance / .23, 1)
                shade = .18 + .82 * max(0, 1 - (distance / .18) ** 2)
                if perforated:
                    rail = max(0, min(1, (.085 - distance) / .035))
                    row = 56 * y / size
                    column = 60 * x / size + .5 * (int(row) % 2)
                    center = math.hypot(column % 1 - .5, row % 1 - .5)
                    hole = max(0, min(1, (.30 - center) / .10))
                    field = .47 - .28 * hole
                    shade = field + (1 - field) * rail
                    relief = 2 * shade - 1
                grille_pixels.extend((*(component * shade for component in color), 1))
            else:
                relief = (.62 * math.sin(angle * (11 * y + x)) + .18 * fleck if pattern == "brushed" else
                          .6 * fleck + .2 * math.sin(angle * (5 * x + 7 * y)) if pattern == "powder" else
                          .27 * fleck if pattern == "satin" else
                          math.sin(angle * (4 * y + x)) * math.cos(angle * x))
            grain = .87 + .14 * relief
            pixels.extend((grain, min(1, roughness * grain / .87) if pattern else roughness + .065 * relief, metalness, 1))
    image.pixels.foreach_set(pixels)
    image.pack()
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    channels = nodes.new("ShaderNodeSeparateColor")
    material.node_tree.links.new(texture.outputs["Color"], channels.inputs[0])
    material.node_tree.links.new(channels.outputs["Green"], bsdf.inputs["Roughness"])
    material.node_tree.links.new(channels.outputs["Blue"], bsdf.inputs["Metallic"])
    if grille:
        paint = bpy.data.images.new(material.name + " grille", width=size, height=size)
        paint.colorspace_settings.name = "Linear Rec.709"
        paint.pixels.foreach_set(grille_pixels)
        paint.pack()
        grille_texture = nodes.new("ShaderNodeTexImage")
        grille_texture.image = paint
        material.node_tree.links.new(grille_texture.outputs["Color"], bsdf.inputs["Base Color"])
    if pattern:
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .28
        bump.inputs["Distance"].default_value = .00025 if pattern == "satin" else .00055
        material.node_tree.links.new(channels.outputs["Red"], bump.inputs["Height"])
        material.node_tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return material


def concept_decal(door, spec, scene):
    corners = door.bound_box
    x_min, y_min, z_min = (min(vertex[index] for vertex in corners) for index in range(3))
    x_max = max(vertex[0] for vertex in corners)
    z_max = max(vertex[2] for vertex in corners)
    width = min(spec["maxWidth"], spec["widthRatio"] * (x_max - x_min))
    height = width * spec["heightRatio"]
    x = (x_min + x_max) * .5
    y = y_min - spec["surfaceGap"]
    z = (z_min + z_max) * .5 + (z_max - z_min) * spec["verticalOffset"]
    mesh = bpy.data.meshes.new("Studio decal plane")
    mesh.from_pydata([(x - width / 2, y, z - height / 2), (x + width / 2, y, z - height / 2),
                      (x + width / 2, y, z + height / 2), (x - width / 2, y, z + height / 2)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new()
    for loop, coordinate in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = coordinate
    material = bpy.data.materials.new("Studio nameplate")
    material.use_nodes = True
    bsdf = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = .62
    image = material.node_tree.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(ASSETS / "concept-decal.png"))
    image.image.pack()
    material.node_tree.links.new(image.outputs["Color"], bsdf.inputs["Base Color"])
    mesh.materials.append(material)
    decal = bpy.data.objects.new("Studio concept nameplate", mesh)
    decal.parent = door
    scene.collection.objects.link(decal)
    return decal


def exterior_mark(plate, part, scene):
    # The text is a child presentation mesh. STEP and CAD verification use only the plaque solid.
    label = part["label"]
    if not isinstance(label, str) or not label.isprintable() or not label.strip() or len(label) > 64:
        raise ValueError(f"Invalid exterior badge display text for {plate.name}")
    corners = plate.bound_box
    x0, y0, z0 = (min(point[index] for point in corners) for index in range(3))
    x1, _, z1 = (max(point[index] for point in corners) for index in range(3))
    font = bpy.data.curves.new(plate.name + "-lettering", "FONT")
    font.body = label
    symbol = label.strip().rstrip("\ufe0e\ufe0f")
    if sys.platform == "win32" and symbol in {"⚠", "⚡"}:
        symbol_font = Path(environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguisym.ttf"
        if symbol_font.is_file():
            font.font = bpy.data.fonts.load(str(symbol_font), check_existing=True)
            font.body = symbol
    temporary = bpy.data.objects.new(font.name, font)
    scene.collection.objects.link(temporary)
    bpy.context.view_layer.update()
    glyphs = bpy.data.meshes.new_from_object(temporary.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(temporary, do_unlink=True)
    bpy.data.curves.remove(font)
    if not glyphs.polygons:
        raise ValueError(f"Blender could not draw exterior badge {plate.name}")
    gx0, gz0 = (min(vertex.co[index] for vertex in glyphs.vertices) for index in (0, 1))
    gx1, gz1 = (max(vertex.co[index] for vertex in glyphs.vertices) for index in (0, 1))
    scale = min(.84 * (x1 - x0) / (gx1 - gx0), .68 * (z1 - z0) / (gz1 - gz0))
    for vertex in glyphs.vertices:
        x, z = vertex.co[:2]
        vertex.co = ((x0 + x1) / 2 + (x - (gx0 + gx1) / 2) * scale,
                     y0 - .00015, (z0 + z1) / 2 + (z - (gz0 + gz1) / 2) * scale)
    glyphs.update()
    color = plate.data.materials[0].diffuse_color
    ink = (.035, .035, .035) if .2126 * color[0] + .7152 * color[1] + .0722 * color[2] >= .4 else (.94, .94, .94)
    if specified_ink := re.search(r"\bink=(#[0-9A-Fa-f]{6})\b", part.get("material") or ""):
        ink = linear_rgb(specified_ink[1])
    material = bpy.data.materials.new("Exterior badge ink")
    material.diffuse_color = (*ink, 1)
    material.use_nodes = True
    shader = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*ink, 1)
    shader.inputs["Roughness"].default_value = .7
    glyphs.materials.append(material)
    mark = bpy.data.objects.new(label, glyphs)
    mark.parent = plate
    scene.collection.objects.link(mark)
    return mark


def apply_surface_colors(mesh, groups, materials):
    previous_end = 0
    slots = {}
    for group in groups:
        start, count, color = (group[key] for key in ("start", "count", "color"))
        end = start + count
        if (any(type(value) is not int for value in (start, count, color)) or start < previous_end
                or count <= 0 or start % 3 or count % 3 or end > len(mesh.polygons) * 3
                or not 0 <= color <= 0xffffff):
            raise ValueError(f"Invalid CAD surface color for {mesh.name}")
        if color not in slots:
            if color not in materials:
                rgb = linear_rgb(f"#{color:06x}")
                finish = bpy.data.materials.new(f"CAD finish #{color:06x}")
                finish.diffuse_color = (*rgb, 1)
                finish.use_nodes = True
                shader = next(node for node in finish.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
                shader.inputs["Base Color"].default_value = finish.diffuse_color
                shader.inputs["Roughness"].default_value = .54
                materials[color] = finish
            slots[color] = len(mesh.materials)
            mesh.materials.append(materials[color])
        for index in range(start // 3, end // 3):
            mesh.polygons[index].material_index = slots[color]
        previous_end = end


def mesh_from(source, part, material, pattern=None, surface_materials=None):
    flat = source["positions"]
    indices = source["indices"]
    if not flat or len(flat) % 3 or len(indices) % 3:
        raise ValueError("Invalid CAD tessellation")
    vertices = [(float(flat[i]), -float(flat[i + 2]), float(flat[i + 1])) for i in range(0, len(flat), 3)]
    if any(not math.isfinite(value) or abs(value) > 1000 for vertex in vertices for value in vertex):
        raise ValueError("Invalid CAD coordinate")
    if any(type(index) is not int or not 0 <= index < len(vertices) for index in indices):
        raise ValueError("Invalid CAD triangle index")
    triangles = [indices[i:i + 3] for i in range(0, len(indices), 3)]
    mesh = bpy.data.meshes.new(part["id"])
    mesh.from_pydata(vertices, [], triangles)
    if mesh.validate():
        raise ValueError(f"Invalid mesh faces for {part['id']}")
    mesh.update()
    mesh.materials.append(material)
    if surface_colors := source.get("surfaceColors"):
        apply_surface_colors(mesh, surface_colors, surface_materials if surface_materials is not None else {})
    uv = mesh.uv_layers.new()
    if pattern in TRIANGULAR_GRILLES:
        bounds = [(min(coordinates), max(coordinates)) for coordinates in zip(*(vertex.co for vertex in mesh.vertices))]
        lower = tuple(start for start, _ in bounds)
        spans = tuple((end - start) or 1 for start, end in bounds)
    for face in mesh.polygons:
        axis = max(range(3), key=lambda index: abs(face.normal[index]))
        plane = [index for index in range(3) if index != axis]
        for loop in face.loop_indices:
            position = mesh.vertices[mesh.loops[loop].vertex_index].co
            if pattern in TRIANGULAR_GRILLES:
                # One tile gives 12 triangles across; seven eighths gives seven rows.
                u, v = ((position[index] - lower[index]) / spans[index] for index in plane)
                uv.data[loop].uv = u, v * 7 / 8
            else:
                uv.data[loop].uv = tuple(position[index] * 4 for index in plane)
    return mesh


def render(manifest, output, pack_id):
    if manifest.stat().st_size > 80_000_000:
        raise ValueError("Studio CAD manifest exceeds 80 MB")
    raw = manifest.read_bytes()
    data = json.loads(raw)
    if data.get("schemaVersion") != 1 or not data.get("draftHash") or not data.get("revisionId"):
        raise ValueError("Invalid Studio CAD manifest identity")
    parts = {part["id"]: part for part in data["parts"]}
    if len(parts) > 5000 or len(parts) != len(data["parts"]):
        raise ValueError("Invalid or excessive part IDs")
    concept = data.get("concept") is True and not pack_id
    exterior = concept and any(part_id.startswith(EXTERIOR_PREFIX) for part_id in parts)
    enclosure = concept and any(part["kind"] == "enclosure-roof" for part in parts.values())
    palette = json.loads((ASSETS / "concept-finish.json").read_text(encoding="utf-8")) if concept else None
    if pack_id and (pack_id not in parts or not pack_id.startswith("pack-")):
        raise ValueError("Pack ID is missing from the CAD manifest")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    view = bpy.context.scene
    materials = {}
    surface_materials = {}
    objects = {}
    for source in data["meshes"]:
        part = parts[source["partId"]]
        is_pack_member = pack_id and (part["id"] == pack_id or part["id"].startswith(pack_id + "-"))
        if pack_id and not is_pack_member:
            continue
        if part["id"] in objects:
            raise ValueError(f"Duplicate CAD mesh for {part['id']}")
        if not source["indices"]:
            continue
        coating = (concept_finish(part, palette) if concept else
                   finish(part["id"], part["kind"], part.get("material") or ""))
        if coating not in materials:
            materials[coating] = make_material(*coating)
        mesh = mesh_from(source, part, materials[coating], coating[3] if concept else None, surface_materials)
        obj = bpy.data.objects.new(part["id"], mesh)
        obj["partId"] = part["id"]
        obj["partLabel"] = part["label"]
        obj["parentId"] = part.get("parentId") or ""
        view.collection.objects.link(obj)
        objects[part["id"]] = obj
    if not objects:
        raise ValueError("The manifest has no geometry to export")
    for obj in objects.values():
        parent = objects.get(obj["parentId"])
        if parent:
            obj.parent = parent
    bpy.context.view_layer.update()
    decals = []
    if exterior:
        for part_id, plate in objects.items():
            if part_id.startswith(BADGE_PREFIX):
                decals.append(exterior_mark(plate, parts[part_id], view))
    elif palette:
        spec = palette["decal"]
        door_id = spec["doorId"]
        if (door := objects.get(door_id)) is not None and parts[door_id]["kind"] == "enclosure-door" and not parts[door_id].get("oemGeometry"):
            decals.append(concept_decal(door, spec, view))
    output.mkdir(parents=True, exist_ok=True)
    glb = output / "powerstack.glb"
    bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", export_extras=True)
    if not glb.is_file():
        raise RuntimeError("Blender did not create the GLB artifact")

    hidden = {"front-door", "wall-right", f"{pack_id}-lid"}
    if enclosure:
        hidden.update(part_id for part_id in objects if part_id.startswith(("shell-front", "shell-right", "shell-roof")))
    elif concept:
        hidden.update(part_id for part_id in objects if parts[part_id]["kind"] in {"panel", "lid", "door"}
                      and part_id != "shell-floor")
    if exterior:
        hidden.update(part_id for part_id in objects
                      if part_id.startswith((EXTERIOR_PREFIX + "door-", EXTERIOR_PREFIX + "roof-", BADGE_PREFIX)))
    for part_id in objects:
        parent = objects[part_id].parent
        while parent:
            if parent.name in hidden:
                hidden.add(part_id)
                break
            parent = parent.parent
    if concept and set(objects) <= hidden:
        hidden.clear()
    corners = [obj.matrix_world @ Vector(corner) for obj in objects.values() for corner in obj.bound_box]
    low, high = (Vector([extreme(point[axis] for point in corners) for axis in range(3)]) for extreme in (min, max))
    center = (high + low) * 0.5
    radius = max((high - low).length, 0.03)
    camera = bpy.data.objects.new("Technical view", bpy.data.cameras.new("Technical view"))
    angle = (-.64, -1.9, .49) if exterior else (-.91, -1.6, .91) if enclosure else (.73, -1.8, .57)
    camera.location = center + Vector(angle) * radius
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = radius * 1.1
    camera.data.clip_end = radius * 10
    view.collection.objects.link(camera)
    view.camera = camera
    view.world = bpy.data.worlds.new("Neutral studio")
    view.world.use_nodes = True
    background = next(node for node in view.world.node_tree.nodes if node.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.17, 0.23, 0.27, 1) if enclosure else (0.065, 0.086, 0.13, 1)
    background.inputs["Strength"].default_value = 0.55
    for label, position, power, tint in (
        ("Key", (0.6, -0.9, 1.1), 43, (0.84, 0.92, 1)),
        ("Fill", (-0.9, -0.2, 0.7), 21, (1, 0.88, 0.74)),
        ("Rim", (0.1, 0.8, 0.9), 34, (0.71, 0.85, 1)),
    ):
        light = bpy.data.objects.new(label, bpy.data.lights.new(label, "AREA"))
        light.location = center + Vector(position) * radius
        light.rotation_euler = (center - light.location).to_track_quat("-Z", "Y").to_euler()
        light.data.energy = power * radius ** 2
        light.data.size = 0.8 * radius
        light.data.color = tint
        view.collection.objects.link(light)
    view.render.engine = "CYCLES"
    view.cycles.samples = 16
    view.cycles.use_denoising = True
    view.render.resolution_x = 768 if concept else 1280
    view.render.resolution_y = 540 if concept else 900
    view.render.resolution_percentage = 100

    def frame_enclosure():
        rotation = camera.rotation_euler.to_matrix().transposed()
        projected = [rotation @ (point - center) for point in corners]
        reach_x = 2 * max(abs(point.x) for point in projected)
        reach_y = 2 * max(abs(point.y) for point in projected)
        camera.data.ortho_scale = 1.09 * max(reach_x, reach_y * view.render.resolution_x / view.render.resolution_y)

    if enclosure:
        frame_enclosure()
    png = output / "powerstack.png"
    view.render.filepath = str(png)
    bpy.ops.render.render(write_still=True)
    if concept and png.stat().st_size > 600_000:
        preview = bpy.data.images.load(str(png), check_existing=False)
        preview.scale(448, 315)
        preview.save()
        bpy.data.images.remove(preview)
    cutaway = output / "powerstack-cutaway.png"
    for part_id in hidden:
        if obj := objects.get(part_id):
            obj.hide_render = True
    for decal in decals:
        decal.hide_render = decal.parent.name in hidden
    camera.location = center + Vector((1.15, -1.60, 1.12)) * radius
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    if enclosure:
        frame_enclosure()
    view.render.filepath = str(cutaway)
    bpy.ops.render.render(write_still=True)
    receipt = {
        **{key: data[key] for key in ("projectId", "revisionId", "workflowId", "draftHash")},
        "engineVersion": bpy.app.version_string,
        "inputSha256": hashlib.sha256(raw).hexdigest(),
        "packId": pack_id,
        "partIds": sorted(objects),
        "artifacts": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (glb, png, cutaway)},
    }
    (output / "render.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    render(Path(args[0]).resolve(), Path(args[1]).resolve(), args[2] if len(args) == 3 else None)
