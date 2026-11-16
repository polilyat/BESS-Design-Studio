"""Place the concept enclosure from the same envelope used for layout checks."""

from math import ceil


def box(size, offset=(0.0, 0.0, 0.0)):
    return {"shape": "box", "size": list(size), "offset": list(offset)}


def corrugated(size, length_axis, relief_axis, direction):
    length, thickness = size[length_axis], size[relief_axis]
    # shortcut: use one solid with at most 18 ribs until split-panel CAD is available for large spans.
    count = min(18, max(3, ceil(length / .38)))
    pitch = length / count
    sheet = list(size)
    sheet[relief_axis] = thickness * .35
    sheet_offset = [0.0, 0.0, 0.0]
    sheet_offset[relief_axis] = -direction * (thickness - sheet[relief_axis]) / 2
    rib = list(size)
    rib[length_axis] = pitch * .38
    rib[relief_axis] = thickness * .7
    ribs = []
    for index in range(count):
        offset = [0.0, 0.0, 0.0]
        offset[length_axis] = pitch * (index + .5) - length / 2
        offset[relief_axis] = direction * (thickness - rib[relief_axis]) / 2
        ribs.append(box(rib, offset))
    return {"base": box(sheet, sheet_offset), "additions": ribs}


def add_shell(part, root, available, floor, *, floor_panel, corrugate, industrial=False):
    w, h, d = available
    frame = min(.085 if corrugate else .055, w / 8, d / 8, (h - floor) / 7)
    sheet = min(.026 if corrugate else .014, frame * .35)
    roof_h = h - sheet
    clear_h = roof_h - floor - 2 * frame
    wall_y = floor + frame + clear_h / 2
    clear_w, clear_d = w - 2 * frame, d - 2 * frame
    coating, frame_material = "Thép sơn phủ", "Thép kết cấu"
    if corrugate or industrial:
        _add_underfloor(part, root, w, d, floor - floor_panel, frame, frame_material)
    for side, xs in (("left", -1), ("right", 1)):
        x = xs * (w - frame) / 2
        for end, zs in (("rear", -1), ("front", 1)):
            z = zs * (d - frame) / 2
            post = f"shell-post-{side}-{end}"
            foot = frame if corrugate else 0.0
            part(post, "Cột góc", "enclosure-frame", [x, (floor + roof_h) / 2, z],
                 [frame, roof_h - floor - 2 * foot, frame], root, material=frame_material)
            if corrugate:
                for level, y in (("base", floor + foot / 2), ("top", roof_h - foot / 2)):
                    relief = [box([foot * .54, foot * .4, foot * .7], [0.0, 0.0, zs * foot / 2]),
                              box([foot * .7, foot * .4, foot * .54], [xs * foot / 2, 0.0, 0.0])]
                    part(f"shell-corner-{side}-{end}-{level}", "Khối góc", "enclosure-frame", [x, y, z],
                         [frame, foot, frame], root, material=frame_material, features={"cutouts": relief})
        for beam, y in (("sill", floor + frame / 2), ("header", roof_h - frame / 2)):
            part(f"shell-{beam}-{side}", "Dầm biên", "enclosure-frame", [x, y, 0.0],
                 [frame, frame, clear_d], root, material=frame_material)
        if corrugate and side == "left":
            _add_doors(part, root, clear_d, clear_h, wall_y, w, frame, sheet, True, end_axis=True)
        else:
            side_size = [sheet, clear_h, clear_d]
            part(f"shell-{side}", "Vách đầu hồi", "enclosure-wall", [xs * (w - sheet) / 2, wall_y, 0.0], side_size, root,
                 material=coating, features=corrugated(side_size, 2, 0, xs) if corrugate else None)
    for end, sign in (("rear", -1), ("front", 1)):
        for beam, y in (("sill", floor + frame / 2), ("header", roof_h - frame / 2)):
            part(f"shell-{beam}-{end}", "Dầm ngang", "enclosure-frame", [0.0, y, sign * (d - frame) / 2],
                 [clear_w, frame, frame], root, material=frame_material)
    rear = [clear_w, clear_h, sheet]
    part("shell-rear", "Vách sau", "enclosure-wall", [0.0, wall_y, (sheet - d) / 2], rear, root,
         material=coating, features=corrugated(rear, 0, 2, -1) if corrugate else None)
    roof = [w, sheet, d]
    part("shell-roof", "Tấm mái", "enclosure-roof", [0.0, h - sheet / 2, 0.0], roof, root,
         material=coating, features=corrugated(roof, 0, 1, 1) if corrugate else None)
    _add_doors(part, root, clear_w, clear_h, wall_y, d, frame, sheet, corrugate, industrial=industrial)


def _add_underfloor(part, root, w, d, height, frame, material):
    for end, sign in (("rear", -1), ("front", 1)):
        part(f"shell-floor-{end}", "Dầm sàn dọc", "enclosure-frame", [0.0, height / 2, sign * (d - frame) / 2],
             [w, height, frame], root, material=material)
    count = min(24, max(3, ceil(w / .55)))
    pitch = w / count
    for index in range(count):
        x = pitch * (index + .5) - w / 2
        part(f"shell-floor-joist-{index + 1:02d}", "Dầm ngang sàn", "enclosure-frame", [x, height / 2, 0.0],
             [min(frame, pitch / 2), height, d - 2 * frame], root, material=material)


def _add_doors(part, root, w, h, y, depth, frame, sheet, corrugate, *, end_axis=False, industrial=False):
    gap = min(.006, h / 24, w / 80)
    bays = 1 if end_axis else min(12, max(1, ceil(w / (2.05 if corrugate else 2.5))))
    bay = w / bays
    leaf_w = bay / 2 - gap
    leaf_h = h - 2 * gap
    # Set the leaf behind the front frame so handles and hinges stay inside the envelope.
    face_z = depth / 2 - frame * .5
    hardware = min(sheet * .55, .012)

    def coordinates(x, y, z):
        return [-z, y, x] if end_axis else [x, y, z]

    def dimensions(w, h, d):
        return [d, h, w] if end_axis else [w, h, d]

    prefix = "shell-left-end" if end_axis else "shell-front"
    for index in range(bays):
        center = -w / 2 + (index + .5) * bay
        for side, sign in (("left", -1), ("right", 1)):
            id = f"{prefix}-{index + 1:02d}-{side}"
            x = center + sign * bay / 4
            size = dimensions(leaf_w, leaf_h, sheet)
            features = corrugated(size, 1, 0 if end_axis else 2, -1 if end_axis else 1) if corrugate else None
            if industrial:
                rim, thickness = min(.022, leaf_w / 12), sheet * .65
                features = {"cutouts": [box([leaf_w - 2 * rim, leaf_h - 2 * rim, thickness], [0., 0., -sheet / 2 + .001])]}
            part(id, "Cánh cửa đầu hồi" if end_axis else "Cánh cửa bảo trì", "enclosure-door",
                 coordinates(x, y, face_z - sheet / 2), size, root, material="Thép sơn phủ",
                 features=features)
            for suffix, height in (("lower", -.36), ("upper", .36)):
                hinge = dimensions(min(.033, leaf_w / 5), min(.080, leaf_h / 6), hardware)
                part(f"{id}-hinge-{suffix}", "Bản lề cửa", "enclosure-hardware",
                     coordinates(x + sign * leaf_w * .42, y + leaf_h * height, face_z + hardware / 2),
                     hinge, id, material="Thép mạ")
            handle = dimensions(min(.034, leaf_w / 6), min(.22, leaf_h * .43), hardware)
            part(f"{id}-handle", "Tay khóa cửa", "enclosure-hardware",
                 coordinates(x - sign * leaf_w * .35, y, face_z + hardware / 2), handle, id, material="Thép mạ")
            if end_axis:
                for bar, ratio in (("near", -.25), ("far", .25)):
                    part(f"{id}-lock-{bar}", "Thanh khóa dọc", "enclosure-hardware",
                         coordinates(x + leaf_w * ratio, y, face_z + hardware / 2),
                         dimensions(min(.016, leaf_w / 14), leaf_h * .9, hardware), id, material="Thép mạ")


def fascia_slots(width, height, depth):
    slot_w = min(.13, width * .3)
    slot_h = min(.018, height * .1)
    return {"cutouts": [box([slot_w, slot_h, depth * 1.2], [side * width * .28, height * .14, 0.0])
                        for side in (-1, 1)]}
