from copy import deepcopy

import pytest

from bess_core.models import DesignError
from pydantic import ValidationError
from bess_core.storage.design_workspace import DesignWorkspace
from test_design_workspace_cad import MODEL, request, surveyed


def locked_project(path):
    call = DesignWorkspace(path).dispatch
    surveyed(call)
    cad = deepcopy(MODEL)
    cad["layers"] = [{"id": "L01", "label": "Lớp tủ / A", "locked": True},
                     {"id": "L02", "label": "Khối rời", "locked": False}]
    cad["instances"][0]["layerId"] = "L01"
    cad["instances"].append({"id": "loose", "definitionId": "rect-v1", "layerId": "L02",
                             "positionMm": [-2000, 0, 0]})
    return call, call("save_design_workspace", request(call, cad))


@pytest.mark.parametrize("operation", ["translate", "rotate", "resize", "replace", "parent", "parent-turn",
                                       "delete", "reassign", "unassign", "insert", "delete-layer", "drop-cad",
                                       "unlock-move"])
def test_saved_lock_protects_direct_and_indirect_changes_in_both_entry_points(tmp_path, operation):
    call, head = locked_project(tmp_path / "plant.db")
    cad = deepcopy(head["design"]["cadModel"])
    box, frame, loose = cad["instances"]
    if operation in {"translate", "unlock-move"}:
        box["positionMm"][0] += 100
        if operation == "unlock-move":
            cad["layers"][0]["locked"] = False
    elif operation == "rotate":
        box["yawDeg"] += 90
    elif operation == "resize":
        cad["definitions"][1]["sizeMm"][0] += 20
    elif operation == "replace":
        cad["definitions"].append(dict(cad["definitions"][1], id="other-part"))
        box["definitionId"] = "other-part"
    elif operation == "parent":
        frame["positionMm"][2] += 5
    elif operation == "parent-turn":
        frame["yawDeg"] -= 45
    elif operation == "delete":
        cad["instances"].remove(box)
    elif operation == "reassign":
        box["layerId"] = "L02"
    elif operation == "unassign":
        box["layerId"] = None
    elif operation == "insert":
        loose["layerId"] = "L01"
    elif operation == "delete-layer":
        cad["layers"].pop(0)
    elif operation == "drop-cad":
        cad = None
    for method in ["preview_design_workspace", "save_design_workspace"]:
        with pytest.raises(DesignError) as locked:
            call(method, request(call, cad))
        assert locked.value.code == "cad_layer_locked" and locked.value.details["layerId"] == "L01"
    assert call("get_design_workspace", {}) == head


def test_legacy_layer_retention_separate_unlock_and_history(tmp_path):
    call, head = locked_project(tmp_path / "plant.db")
    assert [(r.get("layerId"), r.get("layerLocked")) for r in head["cadGeometry"]["instances"]] == [
        ("L01", True), (None, None), ("L02", False)]
    cad = deepcopy(head["design"]["cadModel"])
    del cad["layers"]
    for item in cad["instances"]:
        item.pop("layerId", None)
    cad["instances"][2]["positionMm"][1] = 750
    changed = call("save_design_workspace", request(call, cad))
    assert changed["revision"] == head["revision"] + 1
    assert changed["design"]["cadModel"]["layers"] == head["design"]["cadModel"]["layers"]
    box, frame, loose = changed["cadGeometry"]["instances"]
    assert box["layerId"] == "L01" and box["layerLocked"] and "layerId" not in frame
    assert loose["worldOriginMm"] == [-2000, 750, 0] and loose["layerId"] == "L02"
    cad = deepcopy(changed["design"]["cadModel"])
    del cad["layers"][0]["locked"]
    assert call("preview_design_workspace", request(call, cad))["cadGeometry"]["instances"][0]["layerLocked"]
    cad["layers"][0]["locked"] = False
    body = request(call, cad)
    with pytest.raises(DesignError) as forbidden:
        call("save_design_workspace", body, role="viewer")
    assert forbidden.value.code == "forbidden"
    unlocked = call("save_design_workspace", body)
    assert not unlocked["cadGeometry"]["instances"][0]["layerLocked"]
    cad["instances"][0].update(layerId=None, positionMm=[400, 0, 50])
    cad["layers"].pop(0)
    with pytest.raises(DesignError) as stale:
        call("save_design_workspace", body)
    assert stale.value.code == "revision_conflict"
    moved = call("save_design_workspace", request(call, cad))
    assert moved["cadRevision"] == unlocked["cadRevision"] + 1
    assert moved["cadGeometry"]["instances"][0]["worldOriginMm"] == [300, 800, 60]
    assert "layerId" not in moved["design"]["cadModel"]["instances"][0]
    reopened = DesignWorkspace(tmp_path / "plant.db").dispatch
    assert reopened("get_design_workspace", {"revision": head["revision"]})["cadGeometry"] == head["cadGeometry"]
    assert reopened("get_design_workspace", {}) == moved


def test_survey_and_old_clients_cannot_move_locked_descendant(tmp_path):
    call, head = locked_project(tmp_path / "plant.db")
    legacy = deepcopy(head["design"])
    del legacy["cadModel"]
    legacy["equipment"][0]["ports"][0]["yMm"] += 20
    with pytest.raises(DesignError) as locked:
        call("save_design_workspace", {"expectedRevision": head["revision"], "design": legacy})
    assert locked.value.details == {"layerId": "L01", "objectId": "box", "anchorPortId": "P"}
    sheet = {"expectedRevision": head["revision"], "filename": "revisit.csv", "sourceVersion": "R2",
             "csvText": "e,p,X,Y,u\nPanel,Q,0,0,mm\nRack,P,30,42,cm",
             "mapping": {"equipmentId": "e", "portId": "p", "x": "X", "y": "Y", "unit": "u"}}
    preview = call("preview_design_survey", sheet)
    assert not preview["valid"]
    issue, = preview["issues"]
    assert (issue["row"], issue["column"]) == (3, "Y") and "box" in issue["message"] and "L01" in issue["message"]
    with pytest.raises(DesignError) as rejected:
        call("commit_design_survey", sheet)
    assert rejected.value.code == "invalid_survey" and rejected.value.details["issues"] == preview["issues"]
    assert call("get_design_workspace", {}) == head
    sheet["csvText"] = "e,p,X,Y,u\nPanel,Q,1,2,mm"
    other_anchor = call("commit_design_survey", sheet)
    assert other_anchor["cadGeometry"]["instances"] == head["cadGeometry"]["instances"]


def test_empty_catalog_and_invalid_membership_are_project_scoped(tmp_path):
    first = DesignWorkspace(tmp_path / "a.db").dispatch
    second = DesignWorkspace(tmp_path / "b.db").dispatch
    saved = first("save_design_workspace", request(first, {"layers": [{"id": "L", "label": "Khóa", "locked": True}]}))
    with pytest.raises(DesignError) as rejected:
        first("import_design_fixture", {"expectedRevision": saved["revision"], "fixture": "an-phu-ready"})
    assert rejected.value.code == "workspace_not_empty"
    old = {"definitions": [MODEL["definitions"][1]], "instances": [{"id": "box", "definitionId": "rect-v1", "positionMm": [0, 0, 0]}]}
    legacy = second("save_design_workspace", request(second, old))
    assert "layers" not in legacy["design"]["cadModel"] and "layerId" not in legacy["cadGeometry"]["instances"][0]
    old["instances"][0]["layerId"] = "L"
    with pytest.raises(DesignError) as invalid:
        second("save_design_workspace", request(second, old))
    assert invalid.value.code == "invalid_cad_constraint"
    old["layers"] = [{"id": "L", "label": "Own layer", "locked": False}]
    own = second("save_design_workspace", request(second, old))
    assert not own["cadGeometry"]["instances"][0]["layerLocked"]
    old["layers"][0]["label"] = "Embedded\nnewline"
    with pytest.raises(ValidationError):
        second("save_design_workspace", request(second, old))
    assert second("get_design_workspace", {}) == own
