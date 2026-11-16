"""Open CASCADE geometry boundary. BReps are in mm and use the study's Y-up axes."""

import re
from collections.abc import Iterator, Sequence
from io import BytesIO
from math import isfinite, radians
from pathlib import Path
from typing import Literal

from OCP.Bnd import Bnd_Box
from OCP.BOPAlgo import BOPAlgo_BOP, BOPAlgo_COMMON
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepLib import BRepLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Line
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.IFSelect import IFSelect_RetDone
from OCP.Message import Message, Message_PrinterOStream
from OCP.Quantity import Quantity_TOC_sRGB
from OCP.Standard import Standard_Failure
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.STEPControl import STEPControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDF import TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import (
    TopAbs_COMPOUND,
    TopAbs_COMPSOLID,
    TopAbs_EDGE,
    TopAbs_FACE,
    TopAbs_REVERSED,
    TopAbs_SOLID,
    TopAbs_ShapeEnum,
)
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Iterator, TopoDS_Shape
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.XCAFPrs import XCAFPrs, XCAFPrs_IndexedDataMapOfShapeStyle

from .models import Part


MM_PER_M = 1_000.0
CONTACT_TOLERANCE_M = 1e-9
PROJECTION_DEFLECTION_MM = 0.25
MESH_DEFLECTION_MM = 0.5
MAX_STEP_BYTES = 16 * 1024 * 1024
MAX_STEP_ENTITIES = 150_000
MAX_FACES = 4_000
MAX_MESH_NODES = 200_000
MAX_MESH_TRIANGLES = 300_000
MAX_PROJECTION_POINTS = 100_000
MAX_COORDINATE_MM = 1_000_000.0

Vector = tuple[float, float, float]
_ORIGIN = gp_Pnt(0, 0, 0)
_EXTERNAL_STEP_LINK = re.compile(
    rb"\bREFERENCE\s*;|\bEXTERNALLY_DEFINED_REPRESENTATION\s*\("
    rb"|\bDOCUMENT_FILE\s*\(|\bPRODUCT_DEFINITION_WITH_ASSOCIATED_DOCUMENTS\s*\(",
    re.IGNORECASE,
)
_STEP_STYLE = re.compile(rb"\bSTYLED_ITEM\s*\(", re.IGNORECASE)
_VIEWS = {
    # Projector X axis, camera side, and sign required to match the drawing basis.
    "front": ((1, 0, 0), (0, 0, 1), 1),
    "top": ((1, 0, 0), (0, 1, 0), -1),
    "right": ((0, 0, 1), (1, 0, 0), -1),
}


def _shapes(shape: TopoDS_Shape, kind: TopAbs_ShapeEnum) -> Iterator[TopoDS_Shape]:
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def _coordinates_mm(values: Sequence[float]) -> Vector:
    if len(values) != 3:
        raise ValueError("CAD coordinates must contain three components.")
    x, y, z = (value * MM_PER_M for value in values)
    if not all(isfinite(value) and abs(value) <= MAX_COORDINATE_MM for value in (x, y, z)):
        raise ValueError("CAD coordinates exceed the supported study extent.")
    return x, y, z


def _bounds_mm(shape: TopoDS_Shape) -> tuple[Vector, Vector]:
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    if box.IsVoid() or box.IsOpen():
        raise ValueError("CAD geometry has no finite bounding box.")
    x1, y1, z1, x2, y2, z2 = box.Get()
    if not all(isfinite(value) and abs(value) <= MAX_COORDINATE_MM for value in (x1, y1, z1, x2, y2, z2)):
        raise ValueError("CAD geometry exceeds the supported study extent.")
    return (x1, y1, z1), (x2, y2, z2)


def bounds(shape: TopoDS_Shape) -> tuple[Vector, Vector]:
    """Return precise, unpadded minimum and maximum study coordinates in metres."""
    low, high = _bounds_mm(shape)
    return tuple(value / MM_PER_M for value in low), tuple(value / MM_PER_M for value in high)


def _volume_mm3(shape: TopoDS_Shape) -> float:
    properties = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, properties, True)
    return properties.Mass()


def _solid_leaves(shape: TopoDS_Shape) -> Iterator[TopoDS_Shape]:
    stack = [shape]
    while stack:
        candidate = stack.pop()
        kind = candidate.ShapeType()
        if kind == TopAbs_SOLID:
            yield candidate
            continue
        if kind not in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
            raise ValueError("STEP must contain closed solids without loose faces or wires.")
        children = TopoDS_Iterator(candidate)
        if not children.More():
            raise ValueError("STEP contains an empty shape.")
        while children.More():
            stack.append(children.Value())
            children.Next()


def _validate_step_shape(shape: TopoDS_Shape) -> None:
    if shape.IsNull():
        raise ValueError("STEP contains no transferable solid geometry.")
    count = 0
    for count, _ in enumerate(_shapes(shape, TopAbs_FACE), start=1):
        if count > MAX_FACES:
            raise ValueError("STEP exceeds the supported face count.")
    if count == 0:
        raise ValueError("STEP contains no faces.")
    for solid in _solid_leaves(shape):
        if not BRepCheck_Analyzer(solid).IsValid():
            raise ValueError("STEP contains an invalid solid.")
        volume = _volume_mm3(solid)
        if not isfinite(volume) or volume <= 0:
            raise ValueError("STEP must contain positively oriented solids with finite volume.")


def _has_step_failure(checks) -> bool:
    checks.Start()
    while checks.More():
        if checks.Value().HasFailed():
            return True
        checks.Next()
    return False


def _read_step_document(path: Path, with_colors: bool = False) -> tuple[TopoDS_Shape, TDocStd_Document | None]:
    with path.open("rb") as stream:
        payload = stream.read(MAX_STEP_BYTES + 1)
    if len(payload) > MAX_STEP_BYTES:
        raise ValueError("STEP exceeds the supported file size.")
    if not payload.lstrip().startswith(b"ISO-10303-21;"):
        raise ValueError("The selected file is not a STEP exchange file.")
    if _EXTERNAL_STEP_LINK.search(payload):
        raise ValueError("STEP external references are unsupported. Export a self-contained solid file.")

    # The Python process uses stdout as a line-delimited RPC channel.
    Message.DefaultMessenger_s().RemovePrinters(Message_PrinterOStream.get_type_descriptor_s())
    presentation = STEPCAFControl_Reader() if with_colors and _STEP_STYLE.search(payload) else None
    reader = presentation.ChangeReader() if presentation else STEPControl_Reader()
    if (presentation or reader).ReadStream("study.step", BytesIO(payload)) != IFSelect_RetDone:
        raise ValueError("OCCT could not read the STEP exchange file.")
    model = reader.StepModel()
    if model.NbEntities() > MAX_STEP_ENTITIES:
        raise ValueError("STEP exceeds the supported entity count.")
    if _has_step_failure(reader.WS().ModelCheckList(False)):
        raise ValueError("STEP contains invalid or unresolved entities.")
    reader.SetSystemLengthUnit(1.0)
    roots = reader.NbRootsForTransfer()
    document = None
    if presentation and roots:
        document = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
        transferred = reader.NbShapes() if presentation.Transfer(document) else 0
    else:
        transferred = reader.TransferRoots() if roots else 0
    if not roots or transferred != roots:
        raise ValueError("OCCT could not transfer all STEP roots.")
    if _has_step_failure(reader.WS().TransferReader().LastCheckList()):
        raise ValueError("OCCT reported a STEP transfer error.")
    return reader.OneShape(), document


def _read_step(path: Path) -> TopoDS_Shape:
    return _read_step_document(path)[0]


def _step_face_colors(shape: TopoDS_Shape, document: TDocStd_Document) -> list[int | None]:
    roots = TDF_LabelSequence()
    XCAFDoc_DocumentTool.ShapeTool_s(document.Main()).GetFreeShapes(roots)
    styles = XCAFPrs_IndexedDataMapOfShapeStyle()
    for index in range(1, roots.Length() + 1):
        XCAFPrs.CollectStyleSettings_s(roots.Value(index), TopLoc_Location(), styles)
    styled = [(styles.FindKey(index), styles.FindFromIndex(index)) for index in range(1, styles.Extent() + 1)]
    colors_by_face = {}
    # Apply assembly finishes first so a separately styled solid or face can override them.
    for style_shape, style in sorted(styled, key=lambda entry: int(entry[0].ShapeType())):
        if not style.IsSetColorSurf():
            continue
        r, g, b = (round(value * 255) for value in style.GetColorSurf().Values(Quantity_TOC_sRGB))
        color = (r << 16) | (g << 8) | b
        faces = (style_shape,) if style_shape.ShapeType() == TopAbs_FACE else _shapes(style_shape, TopAbs_FACE)
        for face in faces:
            colors_by_face[hash(face)] = (face, color)
    return [match[1] if (match := colors_by_face.get(hash(face))) and face.IsSame(match[0]) else None
            for face in _shapes(shape, TopAbs_FACE)]


def load_step(path: Path, center_m: Sequence[float], rotation_deg: float = 0) -> TopoDS_Shape:
    """Read a self-contained Z-up STEP and center its rotated bounds at center_m."""
    return _load_step(path, center_m, rotation_deg, False)[0]


def load_step_with_mesh(path: Path, center_m: Sequence[float], rotation_deg: float = 0):
    """Use the same positioned STEP geometry for BRep checks and the styled display mesh."""
    shape, colors = _load_step(path, center_m, rotation_deg, True)
    return shape, mesh(shape, colors)


def _load_step(path: Path, center_m: Sequence[float], rotation_deg: float, with_colors: bool):
    center = _coordinates_mm(center_m)
    if not isfinite(rotation_deg):
        raise ValueError("STEP yaw must be finite.")
    try:
        shape, document = _read_step_document(path, with_colors)
        _validate_step_shape(shape)
        # Rigid transforms keep the underlying face order with copyGeometry disabled.
        face_colors = _step_face_colors(shape, document) if document is not None else None
        z_to_y = gp_Trsf()
        z_to_y.SetRotation(gp_Ax1(_ORIGIN, gp_Dir(1, 0, 0)), -radians(90))
        yaw = gp_Trsf()
        yaw.SetRotation(gp_Ax1(_ORIGIN, gp_Dir(0, 1, 0)), radians(rotation_deg % 360))
        normalized = yaw.Multiplied(z_to_y)
        rotated = BRepBuilderAPI_Transform(shape, normalized, False).Shape()
        low, high = _bounds_mm(rotated)
        offset = [target - (low[axis] + high[axis]) / 2 for axis, target in enumerate(center)]
        translation = gp_Trsf()
        translation.SetTranslation(gp_Vec(*offset))
        placed = BRepBuilderAPI_Transform(rotated, translation, False).Shape()
        _bounds_mm(placed)
        return placed, face_colors
    except (OSError, RuntimeError, Standard_Failure) as exc:
        raise ValueError("OCCT could not import a valid STEP solid.") from exc


def box_shape(center_m: Sequence[float], size_m: Sequence[float]) -> TopoDS_Shape:
    """Create a BRep for an axis-aligned study proxy."""
    x, y, z = _coordinates_mm(center_m)
    width, height, depth = _coordinates_mm(size_m)
    if min(width, height, depth) <= 0:
        raise ValueError("CAD box sizes must be positive.")
    minimum = gp_Pnt(x - width / 2, y - height / 2, z - depth / 2)
    try:
        return BRepPrimAPI_MakeBox(minimum, width, height, depth).Shape()
    except (RuntimeError, Standard_Failure) as exc:
        raise ValueError("OCCT could not construct the CAD box proxy.") from exc


def cylinder_shape(center_m: Sequence[float], size_m: Sequence[float], *, front: bool = False) -> TopoDS_Shape:
    """Create a cylinder along Y, or along Z for a front-facing part."""
    x, y, z = _coordinates_mm(center_m)
    diameter, size_y, size_z = _coordinates_mm(size_m)
    length, other_diameter = (size_z, size_y) if front else (size_y, size_z)
    if min(diameter, length) <= 0 or diameter != other_diameter:
        raise ValueError("CAD cylinder must have positive length and a circular section.")
    if front:
        axis = gp_Ax2(gp_Pnt(x, y, z - length / 2), gp_Dir(0, 0, 1))
    else:
        axis = gp_Ax2(gp_Pnt(x, y - length / 2, z), gp_Dir(0, 1, 0))
    return BRepPrimAPI_MakeCylinder(axis, diameter / 2, length).Shape()


def _front_profile_shape(profile: Literal["front-capsule", "front-triangle"], center_m: Sequence[float],
                         size_m: Sequence[float]) -> TopoDS_Shape:
    x, y, z = _coordinates_mm(center_m)
    width, height, depth = _coordinates_mm(size_m)
    if min(width, height, depth) <= 0:
        raise ValueError("CAD front profile sizes must be positive.")
    z_back = z - depth / 2
    radius = width / 2
    if profile == "front-triangle":
        bottom = y - height / 2
        outline = BRepBuilderAPI_MakePolygon(
            gp_Pnt(x - radius, bottom, z_back), gp_Pnt(x + radius, bottom, z_back),
            gp_Pnt(x, y + height / 2, z_back), True,
        ).Wire()
    else:
        if width > height:
            raise ValueError("A CAD capsule requires X width no greater than Y height.")
        if width == height:
            return cylinder_shape(center_m, size_m, front=True)
        half_stem = (height - width) / 2
        lower_left = gp_Pnt(x - radius, y - half_stem, z_back)
        lower_right = gp_Pnt(x + radius, y - half_stem, z_back)
        upper_right = gp_Pnt(x + radius, y + half_stem, z_back)
        upper_left = gp_Pnt(x - radius, y + half_stem, z_back)
        lower_arc = GC_MakeArcOfCircle(lower_left, gp_Pnt(x, y - height / 2, z_back), lower_right).Value()
        upper_arc = GC_MakeArcOfCircle(upper_right, gp_Pnt(x, y + height / 2, z_back), upper_left).Value()
        outline = BRepBuilderAPI_MakeWire(
            BRepBuilderAPI_MakeEdge(lower_arc).Edge(), BRepBuilderAPI_MakeEdge(lower_right, upper_right).Edge(),
            BRepBuilderAPI_MakeEdge(upper_arc).Edge(), BRepBuilderAPI_MakeEdge(upper_left, lower_left).Edge(),
        ).Wire()
    face = BRepBuilderAPI_MakeFace(outline, True).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, depth)).Shape()


def part_shape(part: Part) -> TopoDS_Shape:
    if part.cad:
        def primitive(spec):
            center = [origin + offset for origin, offset in zip(part.position, spec.offset)]
            if spec.shape in {"cylinder", "front-cylinder"}:
                return cylinder_shape(center, spec.size, front=spec.shape == "front-cylinder")
            if spec.shape in {"front-capsule", "front-triangle"}:
                return _front_profile_shape(spec.shape, center, spec.size)
            return box_shape(center, spec.size)

        try:
            shape = primitive(part.cad.base)
            for operation, features in ((BRepAlgoAPI_Fuse, part.cad.additions), (BRepAlgoAPI_Cut, part.cad.cutouts)):
                for feature in features:
                    boolean = operation(shape, primitive(feature))
                    if not boolean.IsDone() or boolean.Shape().IsNull():
                        raise ValueError(f"CAD could not apply a feature to {part.id}.")
                    shape = boolean.Shape()
            solids = list(_solid_leaves(shape))
            if len(solids) != 1 or not BRepCheck_Analyzer(solids[0]).IsValid():
                raise ValueError(f"CAD requires one valid solid for {part.id}.")
            return solids[0]
        except (RuntimeError, Standard_Failure) as exc:
            raise ValueError(f"CAD could not construct {part.id}.") from exc
    cylindrical = part.kind == "cell" and (part.cell_shape == "cylinder"
                    or (part.cell_shape is None and part.parent_id != "module-pack"))
    make_shape = cylinder_shape if cylindrical else box_shape
    return make_shape(part.position, part.size)


def mesh(shape: TopoDS_Shape, face_colors: Sequence[int | None] | None = None) -> dict:
    """Tessellate the BRep with outward winding and world-aligned metre positions."""
    try:
        tessellation = BRepMesh_IncrementalMesh(shape, MESH_DEFLECTION_MM, False, 0.3, False)
        if not tessellation.IsDone():
            raise ValueError("OCCT could not tessellate the CAD solid.")
        positions: list[float] = []
        indices: list[int] = []
        surface_colors = []
        faces = _shapes(shape, TopAbs_FACE)
        colored_faces = zip(faces, face_colors, strict=True) if face_colors is not None else ((face, None) for face in faces)
        for face_shape, color in colored_faces:
            face = TopoDS.Face_s(face_shape)
            location = TopLoc_Location()
            triangles = BRep_Tool.Triangulation_s(face, location)
            if triangles is None:
                raise ValueError("A CAD face has no triangulation.")
            offset = len(positions) // 3
            if (
                offset + triangles.NbNodes() > MAX_MESH_NODES
                or len(indices) // 3 + triangles.NbTriangles() > MAX_MESH_TRIANGLES
            ):
                raise ValueError("CAD tessellation exceeds the supported mesh complexity.")
            transform = location.Transformation()
            for index in range(1, triangles.NbNodes() + 1):
                node = triangles.Node(index).Transformed(transform)
                positions.extend((node.X() / MM_PER_M, node.Y() / MM_PER_M, node.Z() / MM_PER_M))
            index_count = 3 * triangles.NbTriangles()
            if color is not None and index_count:
                if (surface_colors and surface_colors[-1]["color"] == color
                        and surface_colors[-1]["start"] + surface_colors[-1]["count"] == len(indices)):
                    surface_colors[-1]["count"] += index_count
                else:
                    surface_colors.append({"start": len(indices), "count": index_count, "color": color})
            for index in range(1, triangles.NbTriangles() + 1):
                a, b, c = triangles.Triangle(index).Get()
                if face.Orientation() == TopAbs_REVERSED:
                    b, c = c, b
                indices.extend((offset + a - 1, offset + b - 1, offset + c - 1))
        if not positions or not indices or not all(isfinite(value) for value in positions):
            raise ValueError("CAD tessellation produced an empty or invalid mesh.")
        return {"positions": positions, "indices": indices, **({"surfaceColors": surface_colors} if surface_colors else {})}
    except (RuntimeError, Standard_Failure) as exc:
        raise ValueError("OCCT could not tessellate the CAD solid.") from exc


def clash(left: TopoDS_Shape, right: TopoDS_Shape) -> tuple[str, float]:
    """Classify positive volume, tolerance-level contact, or disjoint solids."""
    try:
        left_low, left_high = bounds(left)
        right_low, right_high = bounds(right)
        if any(
            left_low[axis] - right_high[axis] > CONTACT_TOLERANCE_M
            or right_low[axis] - left_high[axis] > CONTACT_TOLERANCE_M
            for axis in range(3)
        ):
            return "clear", 0.0
        # Supply each solid separately so shared volume within an imported
        # multi-body part is split once instead of counted once per body.
        common = BOPAlgo_BOP()
        for solid in _solid_leaves(left):
            common.AddArgument(solid)
        for solid in _solid_leaves(right):
            common.AddTool(solid)
        common.SetOperation(BOPAlgo_COMMON)
        common.SetNonDestructive(True)
        common.Perform()
        if common.HasErrors() or common.Shape().IsNull():
            raise ValueError("OCCT could not compute a reliable CAD intersection.")
        volume_mm3 = sum(_volume_mm3(solid) for solid in _shapes(common.Shape(), TopAbs_SOLID))
        if not isfinite(volume_mm3) or volume_mm3 < 0:
            raise ValueError("OCCT computed an invalid CAD intersection volume.")
        if volume_mm3 > 0:
            return "clash", volume_mm3 / MM_PER_M**3
        distance = BRepExtrema_DistShapeShape(left, right, CONTACT_TOLERANCE_M * MM_PER_M)
        if not distance.IsDone() or not isfinite(distance.Value()):
            raise ValueError("OCCT could not classify contact between the CAD solids.")
        return ("contact" if distance.Value() <= CONTACT_TOLERANCE_M * MM_PER_M else "clear"), 0.0
    except (RuntimeError, Standard_Failure) as exc:
        raise ValueError("OCCT could not compute a reliable CAD intersection.") from exc


def clash_volume_m3(left: TopoDS_Shape, right: TopoDS_Shape) -> float:
    return clash(left, right)[1]


def projected_edges(shape: TopoDS_Shape, view: str) -> list[list[tuple[float, float]]]:
    """Return per-solid orthographic visible edges in the drawing's world-mm axes."""
    if view not in _VIEWS:
        raise ValueError("Unsupported orthographic CAD view.")
    horizontal, normal, sign = _VIEWS[view]
    try:
        algorithm = HLRBRep_Algo()
        algorithm.Add(shape)
        algorithm.Projector(HLRAlgo_Projector(gp_Ax2(_ORIGIN, gp_Dir(*normal), gp_Dir(*horizontal))))
        algorithm.Update()
        algorithm.Hide()
        visible = HLRBRep_HLRToShape(algorithm)
        lines: list[list[tuple[float, float]]] = []
        total_points = 0
        for compound in (visible.VCompound(), visible.OutLineVCompound()):
            if compound.IsNull():
                continue
            if not BRepLib.BuildCurves3d_s(compound):
                raise ValueError("OCCT could not reconstruct projected CAD curves.")
            for edge in _shapes(compound, TopAbs_EDGE):
                curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
                if curve.GetType() == GeomAbs_Line:
                    nodes = (curve.Value(curve.FirstParameter()), curve.Value(curve.LastParameter()))
                else:
                    sampled = GCPnts_QuasiUniformDeflection(curve, PROJECTION_DEFLECTION_MM)
                    if not sampled.IsDone() or sampled.NbPoints() > MAX_PROJECTION_POINTS - total_points:
                        raise ValueError("A projected CAD curve exceeds the supported tessellation complexity.")
                    nodes = (sampled.Value(index) for index in range(1, sampled.NbPoints() + 1))
                points = [(node.X(), sign * node.Y()) for node in nodes]
                if not all(isfinite(value) for point in points for value in point):
                    raise ValueError("OCCT produced invalid projected coordinates.")
                if len(points) > 2 and curve.IsClosed():
                    points[-1] = points[0]
                if len(points) > 1 and any(point != points[0] for point in points[1:]):
                    total_points += len(points)
                    if total_points > MAX_PROJECTION_POINTS:
                        raise ValueError("CAD projection exceeds the supported point count.")
                    lines.append(points)
        if not lines:
            raise ValueError("OCCT did not produce visible CAD edges for this view.")
        return lines
    except (RuntimeError, Standard_Failure) as exc:
        raise ValueError("OCCT could not project the CAD solid.") from exc
