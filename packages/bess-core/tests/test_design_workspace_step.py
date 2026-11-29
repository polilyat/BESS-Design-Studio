"""Independent STEP/XCAF readback; bounds and volumes below are analytic in millimetres."""
from copy import deepcopy
import json

from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.STEPControl import STEPControl_Controller
from OCP.StepBasic import StepBasic_Product
from OCP.StepRepr import StepRepr_NextAssemblyUsageOccurrence
from OCP.TCollection import TCollection_ExtendedString
from OCP.TColStd import TColStd_SequenceOfAsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool
import pytest

from bess_core.design_workspace_step import export_workspace_step
from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


PART = r"Rect|雪:'\X2\0041\X0\:"
FIRST = "P'1|北"
TITLE = "Module · Đà Nẵng 🧰"


def design_a():
    def node(key, definition, xyz, yaw, **links):
        return {"id": key, "definitionId": definition, "positionMm": xyz, "yawDeg": yaw, **links}
    return {"equipment": [{"id": "E", "ports": [{"id": "survey", "xMm": 300, "yMm": 400, "zMm": 9999},
                                                 {"id": "other", "xMm": 450, "yMm": 700}]}],
            "routes": [{"id": "WIRE-only", "expectedFromPortId": "survey", "expectedToPortId": "other",
                        "points": [{"xMm": 0, "yMm": 0}, {"xMm": 1000, "yMm": 0}], "baseLengthM": 0,
                        "referenceGeometryMm": 0, "currentA": 2, "temperatureC": 20, "conductorMilliohmPerM": 1,
                        "fixedMilliohm": 0, "source": "Test"}],
            "cadModel": {"definitions": [{"id": "grp", "kind": "assembly", "label": "Khung"},
                                         {"id": PART, "kind": "part", "label": TITLE, "sizeMm": [100, 200, 50]},
                                         {"id": "unused", "kind": "part", "label": "Chưa đặt", "sizeMm": [1, 1, 1]}],
                         "instances": [node(FIRST, PART, [10, 20, 5], 90, parentId="nest"),
                                       node("twin", PART, [10, 20, 105], 90, parentId="nest"),
                                       node("nest", "grp", [1000, 0, 15], -90, parentId="frame A"),
                                       node("frame A", "grp", [0, 0, 10], 90, anchorPortId="survey"),
                                       node("frame B", "grp", [-2000, 0, -20], 180),
                                       node("other", PART, [100, 0, 0], 0, parentId="frame B"),
                                       node("empty frame", "grp", [50, 0, 0], 45)]}}


def geometry(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return box.Get(), props.Mass()


def label_name(label):
    attr = TDataStd_Name()
    assert label.FindAttribute(TDataStd_Name.GetID_s(), attr)
    return attr.Get().ToExtString()


def read_step(path):
    reader = STEPCAFControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    reader.Reader().SetSystemLengthUnit(1.0)
    units = [TColStd_SequenceOfAsciiString() for _ in range(3)]
    reader.Reader().FileUnits(*units)
    assert {units[0].Value(i).ToCString() for i in range(1, units[0].Length() + 1)} == {"millimetre"}
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    assert reader.Transfer(doc)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    assert roots.Length() == 1
    root = roots.Value(1)
    tree, leaves = {}, {}
    def walk(parent, path, location):
        children = TDF_LabelSequence()
        tool.GetComponents_s(parent, children)
        for j in range(1, children.Length() + 1):
            component = children.Value(j)
            ref = TDF_Label()
            assert tool.GetReferredShape_s(component, ref)
            name = label_name(component)
            full_path = (*path, name)
            tree[full_path] = label_name(ref)
            loc = location.Multiplied(tool.GetLocation_s(component))
            if tool.IsAssembly_s(ref):
                walk(ref, full_path, loc)
            else:
                leaves[full_path] = geometry(tool.GetShape_s(ref).Located(loc))
    walk(root, (), TopLoc_Location())
    products, relations = {}, []
    model = reader.Reader().StepModel()
    for i in range(1, model.NbEntities() + 1):
        item = model.Value(i)
        if isinstance(item, StepBasic_Product):
            products[tuple(json.loads(item.Id().ToCString()))] = json.loads(item.Description().ToCString())
        elif isinstance(item, StepRepr_NextAssemblyUsageOccurrence):
            assert item.Name().ToCString() == item.Id().ToCString()
            relations.append(item.Name().ToCString())
    assert sorted(relations) == sorted(path[-1] for path in tree)
    return products, tree, leaves, geometry(tool.GetShape_s(root))


def test_nested_world_positions_unicode_names_reuse_and_internal_links(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "A.sqlite", "Cảng | A'1").dispatch
    saved = dispatch("save_design_workspace", {"expectedRevision": 0, "design": design_a()})
    # Export should derive geometry from canonical design even if a cached renderer summary is missing.
    saved.pop("cadGeometry")
    path = tmp_path / "scene.step"
    first = export_workspace_step(saved)
    path.write_bytes(first.encode("ascii"))
    assert first.startswith("ISO-10303-21;") and "EXTERNAL_SOURCE(" not in first and "DOCUMENT_FILE(" not in first
    products, tree, leaves, (bounds, volume) = read_step(path)
    assert products[("project", saved["projectId"])] == {"projectId": saved["projectId"], "revision": 1, "designRevision": 1,
                         "cadRevision": 1, "unit": "mm", "upAxis": "Z", "scope": "mechanical-parts"}
    assert products[("definition", PART)] == {"label": TITLE, "definitionId": PART, "kind": "part", "sizeMm": [100, 200, 50]}
    assert set(products) == {("project", saved["projectId"]), ("definition", PART), ("assembly", "frame A"),
                             ("assembly", "nest"), ("assembly", "frame B")}
    assert len(tree) == 6 and len(leaves) == 3
    assert tree[("frame A", "nest", FIRST)] == tree[("frame A", "nest", "twin")] == tree[("frame B", "other")] == PART
    expected = {("frame A", "nest", FIRST): (110, 1420, 30, 310, 1520, 80),
                ("frame A", "nest", "twin"): (110, 1420, 130, 310, 1520, 180),
                ("frame B", "other"): (-2200, -200, -20, -2100, 0, 30)}
    for name, extent in expected.items():
        actual, mass = leaves[name]
        assert actual == pytest.approx(extent, abs=1e-6)
        assert mass == pytest.approx(1_000_000)
    assert bounds == pytest.approx((-2200, -200, -20, 310, 1520, 180), abs=1e-6)
    assert volume == pytest.approx(3_000_000)
    path.write_bytes(export_workspace_step(saved).encode("ascii"))
    assert read_step(path) == (products, tree, leaves, (bounds, volume))


def test_step_layer_metadata_and_dxf_flags_follow_occurrences(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "layers.sqlite", "Tầng thử").dispatch
    design = design_a()
    layer = {"id":"cơ khí / 1", "label":"Khung đỡ", "locked":True}
    design["cadModel"]["layers"] = [layer]
    design["cadModel"]["instances"][0]["layerId"] = layer["id"]
    saved = dispatch("save_design_workspace", {"expectedRevision":0, "design":design})
    def export(fmt):
        return dispatch("export_design_workspace", {"expectedRevision":saved["revision"], "format":fmt})["content"]

    path = tmp_path / "group.step"
    path.write_bytes(export("step").encode("ascii"))
    products, _, leaves, _ = read_step(path)
    assert products[("project",saved["projectId"])]["mechanicalLayers"] == [layer | {"occurrenceIds":[FIRST]}]
    assert len(leaves) == 3
    lines = export("dxf").splitlines()
    records = []
    for code,value in zip(map(int, lines[::2]), lines[1::2], strict=True):
        if code == 0:
            records.append({})
        records[-1].setdefault(code, []).append(value)
    layer_row, = [r for r in records if r[0]==["LAYER"] and 1000 in r]
    assert layer_row[70]==["4"] and json.loads("".join(layer_row[1000]))==layer
    geometry, = [r for r in records if r[0]==["LWPOLYLINE"] and r[8]==layer_row[2]]
    extension = json.loads("".join(geometry[1000]))
    assert (extension["id"],extension["layerId"],extension["layerLocked"]) == (FIRST,layer["id"],True)


def test_another_project_unit_setting_and_no_silent_partial_geometry(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "B.sqlite", "Lab B").dispatch
    empty = dispatch("get_design_workspace", {})
    with pytest.raises(DesignError, match="instance part"):
        export_workspace_step(empty)
    design = {"cadModel": {"definitions": [{"id": "brick", "label": "Coupon", "kind": "part", "sizeMm": [2, 3, 4]}],
                           "instances": [{"id": "one", "definitionId": "brick", "positionMm": [-10, 40, -5], "yawDeg": 90}]}}
    saved = dispatch("save_design_workspace", {"expectedRevision": 0, "design": design})
    path = tmp_path / "B.step"
    assert STEPControl_Controller.Init_s()
    original = Interface_Static.CVal_s("write.step.unit")
    try:
        assert Interface_Static.SetCVal_s("write.step.unit", "INCH")
        path.write_bytes(export_workspace_step(saved).encode("ascii"))
        assert Interface_Static.CVal_s("write.step.unit") == "INCH"
    finally:
        Interface_Static.SetCVal_s("write.step.unit", original)
    products, tree, leaves, (bounds, volume) = read_step(path)
    assert set(products) == {("project", "Lab B"), ("definition", "brick")}
    assert tree == {("one",): "brick"} and len(leaves) == 1
    assert bounds == pytest.approx((-13, 40, -5, -10, 42, -1), abs=1e-6)
    assert volume == pytest.approx(24)
    corrupt = deepcopy(saved)
    corrupt["design"]["cadModel"]["definitions"][0]["sizeMm"] = [1e-9, 2, 3]
    with pytest.raises(DesignError, match="brick"):
        export_workspace_step(corrupt)
    corrupt["design"]["cadModel"]["instances"] *= 513
    with pytest.raises(DesignError, match="mô hình"):
        export_workspace_step(corrupt)
