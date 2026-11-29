import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from bess_core.design_workspace import WorkspaceDesign, evaluate
from bess_core.design_workspace_samples import an_phu
from bess_core.storage.design_workspace import DesignWorkspace


REQUIREMENT = {"minimumRadiusMm": 80, "documentId": "QA cable drawing", "edition": "2",
               "locator": "Test table 3, row C", "radiusBasis": "centerline", "planarAssumption": "xy"}


def drawing(coords, radii, requirement=REQUIREMENT):
    points = [dict(zip(("xMm", "yMm", "zMm"), point)) for point in coords]
    ends = [points[0] | {"id": "from"}, points[-1] | {"id": "to"}]
    for index, radius in radii.items():
        points[index]["bendRadiusMm"] = radius
    route = {"id": "WIRE.7", "expectedFromPortId": "from", "expectedToPortId": "to", "fromPortId": "from", "toPortId": "to",
             "points": points, "baseLengthM": 0, "referenceGeometryMm": 0, "currentA": 2,
             "temperatureC": 20, "conductorMilliohmPerM": 1, "fixedMilliohm": 0, "source": "Test route"}
    if requirement is not None:
        route["bendRequirement"] = requirement
    return {"routes": [route], "equipment": [{"id": "A", "ports": ends}]}


def result(d):
    return evaluate(WorkspaceDesign.model_validate(d))


def test_right_angle_shared_tangency_and_electrical_centerline():
    d = drawing([(0, 0), (200, 0), (200, 150), (400, 150)], {1: 100, 2: 100})
    results = result(d)
    bend, = results["bends"]
    assert [corner["turnDeg"] for corner in bend["corners"]] == [90, 90]
    assert [corner["tangentMm"] for corner in bend["corners"]] == [100, 100]
    assert all(c["status"] == "pass" for c in bend["corners"])
    segment = bend["segments"][1]
    assert (segment["startIndex"], segment["endIndex"], segment["lengthMm"], segment["tangentDemandMm"]) == (1, 2, 150, 200)
    assert segment["status"] == bend["status"] == "fail"
    assert results["electrical"][0]["geometryMm"] == 550
    d["routes"][0]["points"][2]["yMm"] = d["routes"][0]["points"][3]["yMm"] = 200
    assert result(d)["bends"][0]["status"] == "pass"
    d["routes"][0]["points"][2]["bendRadiusMm"] = 70
    assert result(d)["bends"][0]["corners"][1]["status"] == "fail"


def test_complete_3d_missing_elevation_and_unknown_source_are_explicit():
    d = drawing([(0, 0, 0), (0, 0, 200), (200, 0, 200)], {1: 120}, REQUIREMENT | {"planarAssumption": None})
    bend = result(d)["bends"][0]
    assert bend["geometryMode"] == "xyz" and bend["status"] == "pass"
    assert bend["corners"][0]["tangentMm"] == 120
    d["routes"][0]["points"][-1].pop("zMm")
    partial = result(d)["bends"][0]
    assert partial["status"] == partial["corners"][0]["status"] == "insufficient"
    assert partial["corners"][0]["turnDeg"] is None and partial["segments"][1]["lengthMm"] is None
    xy = drawing([(0, 0), (200, 0), (200, 200)], {1: 1}, REQUIREMENT | {"planarAssumption": None})
    assert result(xy)["bends"][0]["status"] == "insufficient"
    for field in ("documentId", "edition", "locator", "radiusBasis", "minimumRadiusMm"):
        incomplete = deepcopy(xy)
        req = incomplete["routes"][0]["bendRequirement"]
        req["planarAssumption"] = "xy"
        del req[field]
        assert result(incomplete)["bends"][0]["status"] == "insufficient"
    assert result(drawing([(0, 0), (1, 0), (1, 1)], {1: 0.1}, None))["bends"][0]["status"] == "insufficient"


def test_missing_radius_straight_reversal_and_duplicate():
    turn = [(0, 0), (150, 0), (150, 150)]
    assert result(drawing(turn, {}))["bends"][0]["corners"][0]["status"] == "insufficient"
    straight = result(drawing([(0, 0), (5, 0), (10, 0)], {}))["bends"][0]
    assert straight["status"] == "pass" and straight["corners"][0]["status"] == "straight"
    assert straight["corners"][0]["tangentMm"] == 0
    back = result(drawing([(0, 0), (5, 0), (0, 0)], {1: 100}))["bends"][0]
    assert back["status"] == "fail" and back["corners"][0]["turnDeg"] == 180
    duplicate = result(drawing([(0, 0), (0, 0), (0, 100)], {1: 100}))["bends"][0]
    assert duplicate["status"] == "fail" and duplicate["segments"][0]["lengthMm"] == 0
    with pytest.raises(ValidationError, match="WIRE.7"):
        result(drawing(turn, {0: 80}))


def test_revisions_historical_evidence_and_legacy_client(tmp_path):
    call = DesignWorkspace(tmp_path / "bends.db", "Pilot").dispatch
    design = an_phu("an-phu-ready").model_dump(by_alias=True)
    design.update(drawing([(0, 0), (200, 0), (200, 200)], {1: 100}), referenceCircuits=[])
    design["routes"][0]["ampacityExclusion"] = "Bend geometry fixture only."
    call("save_design_workspace", {"expectedRevision": 0, "design": design})
    checked = call("check_design_workspace", {"expectedRevision": 1})
    assert checked["technicalReady"]
    signed = call("decide_design_workspace", {"expectedRevision": 2, "action": "approve", "note": "Test case"}, "chief", "reviewer")
    design["routes"][0]["points"][1]["bendRadiusMm"] = 30
    updated = call("save_design_workspace", {"expectedRevision": 3, "design": design})
    assert updated["designRevision"] == signed["designRevision"] + 1 and updated["cadRevision"] == signed["cadRevision"] + 1
    assert updated["decisions"] == [] and not updated["technicalReady"]
    assert updated["analysis"]["affectedResultIds"] == ["cad/6:WIRE.7/bend-envelope"]
    assert updated["analysis"]["electrical"] == signed["analysis"]["electrical"]
    assert updated["analysis"]["thermal"]["sourceMatchesCase"]
    assert call("get_design_workspace", {"revision": 3})["analysis"]["bends"][0]["status"] == "pass"
    assert json.loads(call("export_design_workspace", {"expectedRevision": 4, "format": "json"})["content"]) == updated
    legacy = deepcopy(updated["design"])
    route = legacy["routes"][0]
    del route["bendRequirement"], route["points"][1]["bendRadiusMm"]
    route["points"][1]["xMm"] += 7
    kept = call("save_design_workspace", {"expectedRevision": 4, "design": legacy})
    assert kept["analysis"]["bends"][0]["corners"][0]["declaredRadiusMm"] == 30
    assert kept["analysis"]["bends"][0]["locator"] == REQUIREMENT["locator"]
