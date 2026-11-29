from copy import deepcopy
import json

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


MODEL = {
    "definitions": [
        {"id": "group-v1", "label": "Group", "kind": "assembly", "sizeMm": None},
        {"id": "rect-v1", "label": "Rectangle", "kind": "part", "sizeMm": [100, 200, 50], "source": "Test drawing"},
    ],
    # Resolve parents by ID even when they appear later in the file.
    "instances": [
        {"id": "box", "definitionId": "rect-v1", "parentId": "frame", "positionMm": [1000, 0, 15], "yawDeg": 0},
        {"id": "frame", "definitionId": "group-v1", "anchorPortId": "P", "positionMm": [0, 0, 10], "yawDeg": 90},
    ],
}


def request(call, model):
    state = call("get_design_workspace", {})
    return {"expectedRevision": state["revision"], "design": state["design"] | {"cadModel": model}}


def surveyed(call):
    return call("commit_design_survey", {"expectedRevision": 0, "filename": "field.csv", "sourceVersion": "R1",
                "siteSurvey": {"coordinateBasis": "East / North"}, "csvText": "e,p,x,y,u\nRack,P,30,40,cm",
                "mapping": {"equipmentId": "e", "portId": "p", "x": "x", "y": "y", "unit": "u"}})


def test_anchored_rotation_bom_preview_reopen_and_legacy_editor(tmp_path):
    call = DesignWorkspace(tmp_path / "one.db").dispatch
    first = surveyed(call)
    body = request(call, MODEL)
    preview = call("preview_design_workspace", body)
    assert call("get_design_workspace", {}) == first
    box, frame = preview["cadGeometry"]["instances"]
    assert frame["worldOriginMm"] == [300, 400, 10]
    assert box["worldOriginMm"] == [300, 1400, 25] and box["worldYawDeg"] == 90
    assert box["outlineMm"] == [[300, 1400, 25], [300, 1500, 25], [100, 1500, 25], [100, 1400, 25]]
    assert [(row["definitionId"], row["quantity"]) for row in preview["cadGeometry"]["bom"]] == [
        ("group-v1", 1), ("rect-v1", 1)]
    saved = call("save_design_workspace", body)
    assert saved["cadGeometry"] == preview["cadGeometry"]
    assert call("get_design_workspace", {}) == saved
    assert saved["cadRevision"] == first["cadRevision"] + 1
    assert json.loads(call("export_design_workspace", {"expectedRevision": 2, "format": "json"})["content"]) == saved
    legacy = deepcopy(saved["design"])
    del legacy["cadModel"]
    legacy["equipment"][0]["ports"][0]["yMm"] = -20
    moved = call("save_design_workspace", {"expectedRevision": 2, "design": legacy})
    assert moved["cadGeometry"]["instances"][0]["worldOriginMm"] == [300, 980, 25]
    assert call("get_design_workspace", {"revision": 2})["cadGeometry"] == preview["cadGeometry"]
    legacy["equipment"].clear()
    with pytest.raises(DesignError, match="cổng neo P"):
        call("save_design_workspace", {"expectedRevision": 3, "design": legacy})
    assert call("get_design_workspace", {}) == moved
    frame_change = call("preview_design_survey", {"expectedRevision": 3, "filename": "survey.csv", "sourceVersion": "B",
                        "siteSurvey": {"coordinateBasis": "Other"}, "csvText": "a,b,c,d,e\nRack,P,0,0,mm",
                        "mapping": dict(zip(("equipmentId", "portId", "x", "y", "unit"), "abcde"))})
    assert not frame_change["valid"] and frame_change["issues"][0]["column"] == "coordinateBasis"


@pytest.mark.parametrize("patch,problem", [
    ({"parentId": "missing"}, "missing"), ({"parentId": "box"}, "vòng lặp"),
    ({"definitionId": "missing"}, "missing"), ({"parentId": "frame", "anchorPortId": "P"}, "một ràng buộc"),
    ({"parentId": None, "anchorPortId": "P"}, "khóa tọa độ"),
    ({"parentId": None, "anchorPortId": "elsewhere"}, "elsewhere")])
def test_broken_constraints_name_instance_without_mutating(tmp_path, patch, problem):
    call = DesignWorkspace(tmp_path / "one.db").dispatch
    head = surveyed(call)
    invalid = deepcopy(MODEL)
    invalid["instances"][0].update(patch)
    with pytest.raises(DesignError, match=problem) as invalid_cad:
        call("save_design_workspace", request(call, invalid))
    assert invalid_cad.value.code == "invalid_cad_constraint" and invalid_cad.value.details["objectId"] == "box"
    assert call("get_design_workspace", {}) == head


def test_positive_intersection_and_separation_of_rotated_boxes(tmp_path):
    call = DesignWorkspace(tmp_path / "site.db").dispatch
    surveyed(call)
    model = deepcopy(MODEL)
    first = model["instances"][0]
    first.update(positionMm=[0, 0, 0], parentId=None, yawDeg=45)
    second = {**first, "id": "other", "positionMm": [0, 0, 49]}
    model["instances"].append(second)
    intersect = call("save_design_workspace", request(call, model))
    assert intersect["cadGeometry"]["clashes"] == [{"firstId": "box", "secondId": "other"}]
    assert intersect["cadGeometry"]["bom"][1]["quantity"] == 2
    assert any("box / other" in reason for reason in intersect["analysis"]["blockers"])
    # Two 45-degree boxes touch across an oblique face; their world-aligned bounding boxes overlap.
    step = 100 * 2 ** -0.5
    second.update(positionMm=[step, step, 0])
    assert call("preview_design_workspace", request(call, model))["cadGeometry"]["clashes"] == []
    second.update(positionMm=[0, 0, 50])
    assert call("preview_design_workspace", request(call, model))["cadGeometry"]["clashes"] == []


def test_installed_solid_invalidates_bound_cells_and_fixture_cannot_overwrite_library(tmp_path):
    call = DesignWorkspace(tmp_path / "site.db").dispatch
    saved = call("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    assert saved["analysis"]["thermal"]["sourceMatchesCase"]
    model = deepcopy(MODEL)
    library = call("save_design_workspace", request(call, model | {"instances": []}))
    assert library["analysis"]["thermal"]["sourceMatchesCase"]
    model["instances"][1]["anchorPortId"] = saved["design"]["equipment"][0]["ports"][0]["id"]
    placed = call("save_design_workspace", request(call, model))
    assert not placed["analysis"]["thermal"]["sourceMatchesCase"] and not placed["technicalReady"]
    other = DesignWorkspace(tmp_path / "other.db").dispatch
    other("save_design_workspace", request(other, model | {"instances": []}))
    with pytest.raises(DesignError) as occupied:
        other("import_design_fixture", {"expectedRevision": 1, "fixture": "an-phu-ready"})
    assert occupied.value.code == "workspace_not_empty"
