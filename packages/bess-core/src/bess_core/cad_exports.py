"""Export the current CAD projections and the revision's declared BOM."""

import csv
import json
import math
import unicodedata
from dataclasses import dataclass
from io import BytesIO, StringIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from .csv_export import safe_cell
from .models import DesignError


MM_TO_PT = 72 / 25.4
CHORD_TOLERANCE_MM = 0.25
VIEWS = (("top", "TOP (X/Z)", 0, 2), ("front", "FRONT (X/Y)", 0, 1), ("right", "RIGHT (Z/Y)", 2, 1))
Point = tuple[float, float]
Polyline = list[Point]
Projections = dict[str, dict[str, list[Polyline]]]


@dataclass
class View:
    id: str
    label: str
    outlines: list[tuple[Polyline, bool]]
    bounds: tuple[float, float, float, float]


def _ascii(value: str, limit: int = 120) -> str:
    value = value.replace("đ", "d").replace("Đ", "D")
    clean = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return " ".join("".join(char if char.isprintable() else " " for char in clean).split())[:limit]


def _number(value: float) -> str:
    formatted = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if formatted == "-0" else formatted


def _outline_views(parts: list[dict], projections: Projections) -> list[View]:
    result = []
    for key, label, horizontal, vertical in VIEWS:
        outlines: list[tuple[Polyline, bool]] = []
        for part in parts:
            polylines = [line for line in projections.get(key, {}).get(part["id"], []) if len(set(map(tuple, line))) > 1]
            if polylines:
                outlines.extend(([(float(x), float(y)) for x, y in line], True) for line in polylines)
                continue
            x, y = [part["position"][axis] * 1000 for axis in (horizontal, vertical)]
            a, b = [part["size"][axis] * 500 for axis in (horizontal, vertical)]
            outlines.append(([(x - a, y - b), (x + a, y - b), (x + a, y + b),
                              (x - a, y + b), (x - a, y - b)], False))
        if not outlines:
            raise DesignError("empty_cad_projection", f"Không có đường nét để xuất hình chiếu {label}.")
        coordinates = [point for line, _ in outlines for point in line]
        if any(not math.isfinite(value) for point in coordinates for value in point):
            raise DesignError("invalid_cad_projection", f"Hình chiếu {label} chứa tọa độ không hữu hạn.")
        xs, ys = zip(*coordinates)
        result.append(View(key, label, outlines, (min(xs), min(ys), max(xs), max(ys))))
    return result


def _provenance_label(views: list[View], assets: list[dict]) -> str:
    if not any(real for view in views for _, real in view.outlines):
        return "CONCEPT FIXTURE - ENVELOPE GEOMETRY"
    if any(not real for view in views for _, real in view.outlines) or any(asset.get("fixture") for asset in assets):
        return "REFERENCE DRAWING - CAD AND/OR FIXTURE GEOMETRY"
    return "REFERENCE DRAWING - IMPORTED CAD GEOMETRY"


def _line_path(points: Polyline) -> str:
    if not points:
        return ""
    commands = [f"{_number(x)} {_number(y)} {'m' if index == 0 else 'l'}"
                for index, (x, y) in enumerate(points)]
    return " ".join(commands) + " S"


def _text(x: float, y: float, size: int, text: str) -> str:
    escaped = _ascii(text).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {size} Tf {_number(x)} {_number(y)} Td ({escaped}) Tj ET"


def _revision_label(revision_id: str, cad_version: int | None) -> str:
    return f"Revision {revision_id}" + (f" | CAD v{cad_version}" if cad_version is not None else "")


def _asset_metadata(assets: list[dict]) -> list[dict]:
    return [{"partId": asset["partId"], "fileName": asset["fileName"], "sha256": asset["sha256"],
             "rotationDeg": asset.get("rotationDeg", 0), "fixture": bool(asset.get("fixture"))}
            for asset in assets]


def _export_pdf(project_name: str, revision_id: str, cad_version: int | None, views: list[View], assets: list[dict]) -> bytes:
    writer = PdfWriter()
    revision = _revision_label(revision_id, cad_version)
    writer.add_metadata({"/Title": project_name, "/Subject": f"Orthographic views | {revision}",
                         "/Creator": "BESS Design Studio", "/BESSCADAssets": json.dumps(_asset_metadata(assets), ensure_ascii=False)})
    width, height = 420 * MM_TO_PT, 297 * MM_TO_PT
    provenance = _provenance_label(views, assets)
    curve_note = (f"CAD curve sampling target {CHORD_TOLERANCE_MM:g} mm. "
                  if any(real for view in views for _, real in view.outlines) else "")
    max_width = max(view.bounds[2] - view.bounds[0] for view in views)
    max_height = max(view.bounds[3] - view.bounds[1] for view in views)
    required = max(1, max_width / 320, max_height / 179)
    magnitude = 10 ** math.floor(math.log10(required))
    scale_denominator = next(step * magnitude for step in (1, 2, 2.5, 5, 10) if step * magnitude >= required)
    scale = MM_TO_PT / scale_denominator
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for index, view in enumerate(views, start=1):
        page = writer.add_blank_page(width=width, height=height)
        resources = page["/Resources"]
        resources[NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
        left, bottom, right, top = view.bounds
        center_x, center_y = (left + right) / 2, (top + bottom) / 2

        def paper(x: float, y: float) -> Point:
            return width / 2 + (x - center_x) * scale, height / 2 + (y - center_y) * scale

        commands = ["0.1 0.18 0.24 RG 0.1 0.18 0.24 rg 0.7 w", _text(44, height - 49, 23, _ascii(project_name, 76)),
                    _text(44, height - 74, 12, f"{view.label}  |  ORTHOGRAPHIC  |  UNITS mm  |  SCALE 1:{scale_denominator:g}"),
                    _line_path([(44, height - 89), (width - 44, height - 89)]),
                    _text(44, 88, 11, provenance),
                    _text(44, 67, 10, f"{revision}  |  A3 landscape  |  Sheet {index} of {len(views)}"),
                    _text(44, 46, 9, f"Print at 100%. {curve_note}Overall projected extents.")]
        for polyline, real in view.outlines:
            commands.extend(["0.06 0.09 0.13 RG [] 0 d" if real else "0.35 0.41 0.46 RG [3 2] 0 d",
                             _line_path([paper(x, y) for x, y in polyline])])
        x0, y0 = paper(left, bottom)
        x1, y1 = paper(right, top)
        commands.extend([
            "[] 0 d 0.17 0.36 0.53 RG 0.17 0.36 0.53 rg 0.5 w",
            _line_path([(x0, y0 - 4), (x0, y0 - 30), (x1, y0 - 30), (x1, y0 - 4)]),
            _line_path([(x1 + 4, y0), (x1 + 30, y0), (x1 + 30, y1), (x1 + 4, y1)]),
            _text((x0 + x1) / 2 - 22, y0 - 45, 10, f"{right - left:.1f} mm"),
            _text(x1 + 35, (y0 + y1) / 2, 10, f"{top - bottom:.1f} mm"),
        ])
        stream = DecodedStreamObject()
        stream.set_data("\n".join(commands).encode("ascii"))
        page.replace_contents(stream.flate_encode())
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _export_dxf(project_name: str, revision_id: str, cad_version: int | None, views: list[View], assets: list[dict]) -> bytes:
    pairs = []
    handle = 256

    def groups(*items: tuple[int, object]) -> None:
        pairs.extend(f"{code}\r\n{value}\r\n" for code, value in items)

    def entity(kind: str, layer: str) -> None:
        nonlocal handle
        groups((0, kind), (5, f"{handle:X}"), (100, "AcDbEntity"), (8, layer))
        handle += 1

    def text(x: float, y: float, height: float, label: str) -> None:
        entity("TEXT", "ANNOTATION")
        groups((100, "AcDbText"), (10, _number(x)), (20, _number(y)), (30, 0), (40, _number(height)),
               (1, _ascii(label)), (100, "AcDbText"))

    groups((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"), (9, "$INSUNITS"), (70, 4),
           (9, "$MEASUREMENT"), (70, 1), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
    for asset in _asset_metadata(assets):
        groups((999, "BESS CAD ASSET " + json.dumps(asset, ensure_ascii=True)))
    span = max(max(view.bounds[2] - view.bounds[0], view.bounds[3] - view.bounds[1]) for view in views)
    font_size, padding = max(1, span / 90), max(12, span / 7)
    cursor = 0.0
    provenance = _provenance_label(views, assets)
    revision = _revision_label(revision_id, cad_version)
    for view in views:
        left, bottom, right, _ = view.bounds
        for outline, real in view.outlines:
            closed = outline[0] == outline[-1]
            points = outline[:-1] if closed else outline
            if len(points) < 2:
                continue
            layer = f"{view.id.upper()}_{'CAD' if real else 'FIXTURE'}"
            entity("LWPOLYLINE", layer)
            groups((100, "AcDbPolyline"), (90, len(points)), (70, int(closed)))
            for x, y in points:
                groups((10, _number(cursor + x - left)), (20, _number(y - bottom)))
        text(cursor, -2.0 * font_size, font_size, f"{view.label} | mm | 1:1 | {revision}")
        curve_note = f" | chord target {CHORD_TOLERANCE_MM:g} mm" if any(real for _, real in view.outlines) else ""
        text(cursor, -3.6 * font_size, font_size * 0.70, provenance + curve_note)
        cursor += right - left + padding
    text(0, -6.2 * font_size, font_size, project_name)
    groups((0, "ENDSEC"), (0, "EOF"))
    return "".join(pairs).encode("ascii")


def _export_bom(project_name: str, revision_id: str, cad_version: int | None, bom: list[dict], assets: list[dict]) -> bytes:
    output = StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(("project", "revision", "cad_version", "code", "label", "material", "quantity", "unit", "part_ids",
                     "cad_provenance", "cad_file_names", "cad_sha256", "cad_anchor_yaw_deg"))
    by_part = {asset["partId"]: asset for asset in assets}
    for row in bom:
        part_ids = row["partIds"]
        sources = [by_part[part_id] for part_id in part_ids if part_id in by_part]
        provenance = [f"{asset['partId']}:{'fixture STEP' if asset.get('fixture') else 'imported STEP'}" for asset in sources]
        provenance.extend(f"{part_id}:fixture envelope" for part_id in part_ids if part_id not in by_part)
        values = (project_name, revision_id, cad_version, row["code"], row["label"], row["material"], row["quantity"], row["unit"],
                  "; ".join(part_ids), "; ".join(provenance), "; ".join(asset["fileName"] for asset in sources),
                  "; ".join(asset["sha256"] for asset in sources),
                  "; ".join(f"{asset['partId']}:{asset.get('rotationDeg', 0):g}" for asset in sources))
        writer.writerow([safe_cell(value) for value in values])
    return output.getvalue().encode("utf-8-sig")


def export_design(format: str, project_name: str, revision_id: str, bom: list[dict], parts: list[dict],
                  projections: Projections, assets: list[dict], *, cad_version: int | None = None) -> bytes:
    if format == "csv":
        return _export_bom(project_name, revision_id, cad_version, bom, assets)
    if format not in {"pdf", "dxf"}:
        raise DesignError("unknown_cad_export", "Định dạng xuất cần là PDF, DXF hoặc CSV.")
    views = _outline_views(parts, projections)
    if format == "pdf":
        return _export_pdf(project_name, revision_id, cad_version, views, assets)
    return _export_dxf(project_name, revision_id, cad_version, views, assets)
