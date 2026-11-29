from copy import deepcopy
import json

import pytest
from pydantic import ValidationError

from bess_core.design_workspace_samples import an_phu
from bess_core.storage.design_workspace import DesignWorkspace, digest, initial, revised, snapshot


def drawing():
    points = [{"xMm": 0, "yMm": 0, "zMm": 0}, {"xMm": 1500, "yMm": 2000, "zMm": 6000},
              {"xMm": 3000, "yMm": 4000, "zMm": 12000}]
    return {"equipment": [{"id": "A", "ports": [points[0] | {"id": "S"}, points[-1] | {"id": "T", "zMm": 13000}]}],
            "routes": [{"id": "R", "expectedFromPortId": "S", "expectedToPortId": "T", "fromPortId": "S", "toPortId": "T",
                        "points": points, "baseLengthM": 0, "referenceGeometryMm": 0, "returnLengthM": 0, "fixedMilliohm": 0,
                        "currentA": 2, "conductorMilliohmPerM": 1, "temperatureC": 20, "source": "Analytic drafting case"}]}


def save(call, design, revision):
    return call("save_design_workspace", {"expectedRevision": revision, "design": design})


def test_3d_distance_lead_and_connected_electrical_results(tmp_path):
    call = DesignWorkspace(tmp_path / "test.db").dispatch
    head = save(call, drawing(), 0)
    result, = head["analysis"]["electrical"]
    assert result["geometryMode"] == "xyz" and result["missingElevations"] == []
    assert (result["geometryMm"], result["leadLengthMm"], result["lengthM"]) == (13000, 1000, 14)
    assert (result["resistanceMilliohm"], result["voltageDropV"], result["lossW"]) == (14, 0.028, 0.056)
    assert json.loads(call("export_design_workspace", {"expectedRevision": 1, "format": "json"})["content"]) == head
    legacy = deepcopy(head["design"])
    for point in legacy["routes"][0]["points"] + legacy["equipment"][0]["ports"]:
        point.pop("zMm")
    legacy["routes"][0]["points"][1]["xMm"] = 1501
    updated = save(call, legacy, 1)
    assert [p["zMm"] for p in updated["design"]["routes"][0]["points"]] == [0, 6000, 12000]
    assert [p["zMm"] for p in updated["design"]["equipment"][0]["ports"]] == [0, 13000]
    proposal = call("preview_design_assistant_waypoint", {
        "expectedRevision": 2, "routeId": "R", "waypointIndex": 1, "xMm": 1700, "yMm": 3200})
    assert proposal["before"]["zMm"] == proposal["after"]["zMm"] == 6000
    imported = call("commit_design_survey", {"expectedRevision": 2, "csvText": "eq,p,x,y,u\nA,T,2,3,m",
                   "mapping": dict(zip(("equipmentId", "portId", "x", "y", "unit"), ("eq", "p", "x", "y", "u"))),
                   "filename": "plan.csv", "sourceVersion": "1"})
    assert imported["design"]["equipment"][0]["ports"][-1] == {"id": "T", "xMm": 2000, "yMm": 3000, "zMm": 13000}
    assert "zMm" not in imported["surveyImports"][-1]["rows"][0]


def test_incomplete_z_save_check_and_thermal_validity(tmp_path):
    call = DesignWorkspace(tmp_path / "test.db").dispatch
    baseline = call("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    design = deepcopy(baseline["design"])
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    for eq in design["equipment"]:
        for p in eq["ports"]:
            p["zMm"] = 0
    for p in route["points"]:
        p["zMm"] = 0
    full = save(call, design, 1)
    assert full["analysis"]["electrical"][0]["geometryMode"] == "xyz"
    assert not full["analysis"]["thermal"]["sourceMatchesCase"]
    route["points"][1]["zMm"] = None
    to = next(p for eq in design["equipment"] for p in eq["ports"] if p["id"] == route["toPortId"])
    to["zMm"] = None
    partial = save(call, design, 2)
    electrical = partial["analysis"]["electrical"][0]
    assert electrical["geometryMode"] == "incomplete-xyz"
    assert electrical["missingElevations"] == [
        {"kind": "port", "portId": to["id"]}, {"kind": "waypoint", "pointIndex": 1}]
    for key in ("geometryMm", "leadLengthMm", "lengthM", "resistanceMilliohm", "voltageDropV", "lossW"):
        assert electrical[key] is None
    checked = call("check_design_workspace", {"expectedRevision": 3})
    assert not checked["technicalReady"] and checked["analysis"]["checkedSampleCount"] == 0
    assert [r["status"] for r in checked["analysis"]["results"] if r["domain"] == "electrical"] == ["missing"] * 4
    assert all(r["status"] == "pass" for r in checked["analysis"]["erc"])
    assert checked["analysis"]["thermal"]["assessment"] == "insufficient"
    assert call("get_design_workspace", {"revision": 2})["analysis"]["electrical"][0] == full["analysis"]["electrical"][0]


def test_legacy_planar_hash_and_bad_elevation(tmp_path):
    # Fingerprints from the unmodified planar backend at 06a03c6.
    head = snapshot("planar", revised(initial("Planar"), an_phu("an-phu-ready")), True)
    assert head["thermalBasis"] == "53e83557cc9d32071592f21814a071ee163f8e5d5452774df5a46eea020e07d3"
    assert digest(head["analysis"]["electrical"][0]) == "07992574a89a7a9e1bdf747f18264a552beba6b65412c90fc76bf141fedca7fb"
    assert digest([r["fingerprint"] for r in head["analysis"]["results"]]) == "a2a9d298373f99aee05ac12ee887dc921f0fef53e7db0e0089644275c924334c"
    call = DesignWorkspace(tmp_path / "test.db").dispatch
    design = drawing()
    for invalid in (float("nan"), float("inf"), 1e9 + 1, "3"):
        design["routes"][0]["points"][1]["zMm"] = invalid
        with pytest.raises(ValidationError):
            save(call, design, 0)
    assert call("get_design_workspace", {})["revision"] == 0


def test_projection_with_negative_reference_offset_validates_after_z_is_restored(tmp_path):
    call = DesignWorkspace(tmp_path / "test.db").dispatch
    design = drawing()
    route = design["routes"][0]
    route["referenceGeometryMm"] = 10000
    head = save(call, design, 0)
    assert head["analysis"]["electrical"][0]["lengthM"] == 4
    for point in route["points"] + design["equipment"][0]["ports"]:
        point.pop("zMm")
    route["points"][1]["xMm"] += 20
    moved = save(call, design, 1)
    assert moved["analysis"]["electrical"][0]["lengthM"] > 4
    for point in route["points"] + design["equipment"][0]["ports"]:
        point["zMm"] = None
    with pytest.raises(ValidationError, match="negative"):
        save(call, design, 2)
    assert call("get_design_workspace", {}) == moved
