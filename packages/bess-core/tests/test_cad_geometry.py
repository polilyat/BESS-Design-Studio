import subprocess
import sys
from pathlib import Path

import pytest
from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Pln, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound
from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_DocumentTool

from bess_core.cad_geometry import bounds, box_shape, clash, clash_volume_m3, load_step, load_step_with_mesh, mesh, projected_edges


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "cad"
AUX_CENTER = (5.4, 1, 0.5)
PCS_CENTER = (6.65, 1.1, 0.73)


def _step_file(path, shape, unit="MM"):
    writer = STEPControl_Writer()
    try:
        assert Interface_Static.SetCVal_s("write.step.unit", unit)
        assert writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
        assert writer.Write(str(path)) == IFSelect_RetDone
    finally:
        Interface_Static.SetCVal_s("write.step.unit", "MM")
    return path


@pytest.mark.parametrize(
    ("variant", "expected_state", "expected_volume"),
    [("clash", "clash", 0.004), ("clear", "clear", 0.0), ("contact", "contact", 0.0)],
)
def test_40hc_exact_pairs(variant, expected_state, expected_volume, pcs_contact_step):
    aux = load_step(FIXTURES / "40hc-aux.step", AUX_CENTER)
    source = pcs_contact_step if variant == "contact" else FIXTURES / f"40hc-pcs-{variant}.step"
    pcs = load_step(source, PCS_CENTER)
    low, high = bounds(pcs)
    assert tuple((start + end) / 2 for start, end in zip(low, high)) == pytest.approx(PCS_CENTER)
    aux_low, aux_high = bounds(aux)
    if variant in ("clash", "clear"):
        assert all(max(i, j) < min(k, m) for i, j, k, m in zip(low, aux_low, high, aux_high))
    state, volume = clash(aux, pcs)
    assert state == expected_state
    assert volume == pytest.approx(expected_volume)
    assert clash_volume_m3(box_shape(AUX_CENTER, (0.9, 1.9, 0.9)), pcs) == pytest.approx(expected_volume)


def test_step_inch_units_z_up_and_yaw(tmp_path):
    source = _step_file(tmp_path / "rectangular-inch.step", BRepPrimAPI_MakeBox(25.4, 50.8, 76.2).Shape(), "INCH")
    path = tmp_path / "thiết-bị.step"
    source.rename(path)
    for yaw, dimensions in ((0, (0.0254, 0.0762, 0.0508)), (90, (0.0508, 0.0762, 0.0254))):
        center = (1, 2, 3)
        shape = load_step(path, center, yaw)
        low, high = bounds(shape)
        assert tuple((start + end) / 2 for start, end in zip(low, high)) == pytest.approx(center)
        assert tuple(end - start for start, end in zip(low, high)) == pytest.approx(dimensions)


def test_common_does_not_double_count_overlapping_solids_in_one_part():
    left = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(left)
    builder.Add(left, box_shape((0, 0, 0), (2, 2, 2)))
    builder.Add(left, box_shape((0.5, 0, 0), (2, 2, 2)))
    state, volume = clash(left, box_shape((0, 0, 0), (4, 4, 4)))
    assert state == "clash"
    assert volume == pytest.approx(10.0)


def test_mesh_has_outward_winding_and_world_coordinates():
    shape = load_step(FIXTURES / "40hc-aux.step", AUX_CENTER)
    result = mesh(shape)
    vertices = list(zip(result["positions"][::3], result["positions"][1::3], result["positions"][2::3]))
    triangles = list(zip(result["indices"][::3], result["indices"][1::3], result["indices"][2::3]))
    low, high = bounds(shape)
    assert len(vertices) == 24
    assert len(triangles) == 12
    for axis in range(3):
        assert min(point[axis] for point in vertices) == pytest.approx(low[axis])
        assert max(point[axis] for point in vertices) == pytest.approx(high[axis])
    for indices in triangles:
        assert max(indices) < len(vertices)
        a, b, c = (vertices[index] for index in indices)
        u = [end - start for start, end in zip(a, b)]
        v = [end - start for start, end in zip(a, c)]
        normal = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        assert sum(direction * (coordinate - center) for direction, coordinate, center in zip(normal, a, AUX_CENTER)) > 0


def test_step_assembly_colors_follow_positioned_solids(tmp_path):
    document = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    colors = XCAFDoc_DocumentTool.ColorTool_s(document.Main())
    root = shapes.NewShape()
    for x, rgb in [(0, (1., 0., 0.)), (30, (0., 0., 1.))]:
        child = shapes.AddShape(BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 10, 10, 10).Shape(), False)
        colors.SetColor(child, Quantity_Color(*rgb, Quantity_TOC_sRGB), XCAFDoc_ColorGen)
        shapes.AddComponent(root, child, TopLoc_Location())
    shapes.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    assert writer.Transfer(document)
    path = tmp_path / "styled.step"
    assert writer.Write(str(path)) == IFSelect_RetDone

    center = (0.1, 0.2, 0.3)
    _, tessellation = load_step_with_mesh(path, center, 90)
    groups = tessellation.pop("surfaceColors")
    assert tessellation == mesh(load_step(path, center, 90))
    assert {group["color"]: group["count"] for group in groups} == {0xff0000: 36, 0x0000ff: 36}
    for group in groups:
        first, last = group["start"], group["start"] + group["count"]
        z_coordinates = [tessellation["positions"][i * 3 + 2] for i in tessellation["indices"][first:last]]
        assert all(z > center[2] for z in z_coordinates) if group["color"] == 0xff0000 else all(
            z < center[2] for z in z_coordinates)


@pytest.mark.parametrize(("view", "axes"), [("top", (0, 2)), ("front", (0, 1)), ("right", (2, 1))])
def test_projection_uses_expected_world_axes_and_hides_rear_edges(view, axes):
    shape = load_step(FIXTURES / "40hc-aux.step", AUX_CENTER)
    lines = projected_edges(shape, view)
    assert len(lines) == 4
    assert all(len(line) == 2 for line in lines)
    low, high = bounds(shape)
    for projected_axis, study_axis in enumerate(axes):
        coordinates = [point[projected_axis] for line in lines for point in line]
        assert min(coordinates) == pytest.approx(low[study_axis] * 1000)
        assert max(coordinates) == pytest.approx(high[study_axis] * 1000)


def test_hlr_projects_curved_surface_and_preserves_closed_outline():
    cylinder = BRepPrimAPI_MakeCylinder(100, 400).Shape()
    front_lines = projected_edges(cylinder, "front")
    circular = [points for points in front_lines if len(points) > 4]
    assert len(circular) == 1
    assert circular[0][0] == circular[0][-1]
    assert all(x * x + y * y == pytest.approx(10_000) for x, y in circular[0])
    top_lines = projected_edges(cylinder, "top")
    assert len(top_lines) >= 4
    assert min(point[0] for line in top_lines for point in line) == pytest.approx(-100)
    assert max(point[0] for line in top_lines for point in line) == pytest.approx(100)


def test_shell_and_external_links_are_rejected(tmp_path):
    face = BRepBuilderAPI_MakeFace(gp_Pln(), -100, 100, -100, 100).Shape()
    surface = _step_file(tmp_path / "surface.step", face)
    with pytest.raises(ValueError, match="closed solids"):
        load_step(surface, PCS_CENTER)
    external = tmp_path / "external.step"
    external.write_bytes(b"ISO-10303-21;\nREFERENCE;\n#1=<external.step>;\nENDSEC;")
    with pytest.raises(ValueError, match="external references"):
        load_step(external, PCS_CENTER)


def test_malformed_step_does_not_pollute_rpc_stdout(tmp_path):
    invalid = tmp_path / "broken.step"
    invalid.write_bytes(b"ISO-10303-21;\nHEADER;\nTruncated file.")
    execution = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys\nfrom pathlib import Path\nfrom bess_core.cad_geometry import load_step\n"
            "try:\n load_step(Path(sys.argv[1]), (0, 0, 0))\n"
            "except ValueError:\n print('clean output')\n",
            str(invalid),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    assert execution.stdout.splitlines() == ["clean output"]
