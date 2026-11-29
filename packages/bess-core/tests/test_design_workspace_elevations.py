from copy import deepcopy
import json

import pytest
from pydantic import ValidationError

from bess_core.design_workspace_samples import an_phu
from bess_core.models import DesignError
from bess_core.design_workspace import route_values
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
    rows = [r for r in checked["analysis"]["results"] if r["domain"] == "electrical"]
    assert [r["status"] for r in rows if not r["id"].endswith("/ampacity")] == ["missing"] * 4
    assert [r["status"] for r in rows if r["id"].endswith("/ampacity")] == ["out-of-scope"]
    assert all(r["status"] == "pass" for r in checked["analysis"]["erc"])
    assert checked["analysis"]["thermal"]["assessment"] == "insufficient"
    assert call("get_design_workspace", {"revision": 2})["analysis"]["electrical"][0] == full["analysis"]["electrical"][0]


def test_legacy_planar_hash_and_bad_elevation(tmp_path):
    # The candidate path and thermal binding remain stable. An open route cannot transfer power.
    design = an_phu("an-phu-ready")
    head = snapshot("planar", revised(initial("Planar"), design), True)
    assert head["thermalBasis"] == "53e83557cc9d32071592f21814a071ee163f8e5d5452774df5a46eea020e07d3"
    ports = {p.id: p for eq in design.equipment for p in eq.ports}
    assert digest(route_values(design.routes[0], ports)) == "07992574a89a7a9e1bdf747f18264a552beba6b65412c90fc76bf141fedca7fb"
    route = head["analysis"]["electrical"][0]
    assert route["circuitStatus"] == "blocked-erc"
    assert route["voltageDropV"] is route["lossW"] is None
    assert route["lengthM"] > 0 and route["resistanceMilliohm"] > 0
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
    design["cadModel"] = {"definitions": [], "instances": []}
    route = design["routes"][0]
    route["referenceGeometryMm"] = 10000
    head = save(call, design, 0)
    assert head["analysis"]["electrical"][0]["lengthM"] == 4
    del design["cadModel"]
    for point in route["points"] + design["equipment"][0]["ports"]:
        point.pop("zMm")
    route["points"][1]["xMm"] += 20
    moved = save(call, design, 1)
    assert moved["analysis"]["electrical"][0]["lengthM"] > 4
    for point in route["points"] + design["equipment"][0]["ports"]:
        point["zMm"] = None
    partial = save(call, design, 2)
    assert partial["analysis"]["electrical"][0]["geometryMode"] == "incomplete-xyz"
    assert partial["design"]["routes"][0]["dimensionIntent"] == "xyz"
    route["dimensionIntent"] = "xy"
    with pytest.raises(ValidationError, match="negative"):
        save(call, design, 3)
    assert call("get_design_workspace", {}) == partial


def test_clearing_last_z_keeps_xyz_through_preview_check_reopen_and_dxf(tmp_path):
    db = tmp_path / "review.db"
    call = DesignWorkspace(db).dispatch
    design = drawing()
    for p in design["equipment"][0]["ports"] + design["routes"][0]["points"]:
        p.pop("zMm")
    design.update({"thermalSource": "QA observations", "cells": [{"id": "C1"}, {"id": "C2"}],
                   "frames": [{"time": "10:00", "temperatures": {"C1": 31, "C2": 30}}]})
    route = design["routes"][0]
    route["points"][1]["zMm"] = 4000
    before = save(call, design, 0)
    route["points"][1]["zMm"] = None
    preview = call("preview_design_workspace", {"expectedRevision": 1, "design": design})
    assert call("get_design_workspace", {}) == before
    saved = save(call, design, 1)
    reopened = DesignWorkspace(db).dispatch("get_design_workspace", {})
    checked = call("check_design_workspace", {"expectedRevision": 2})
    exported = json.loads(call("export_design_workspace", {"expectedRevision": 3, "format": "json"})["content"])
    assert reopened == saved and exported == checked
    for state in [preview, saved, reopened, checked, exported]:
        geometry = state["analysis"]["electrical"][0]
        assert geometry["geometryMode"] == "incomplete-xyz" and len(geometry["missingElevations"]) == 5
        assert geometry["lengthM"] is None and geometry["lossW"] is None
        assert state["cadRevision"] == 2 and not state["technicalReady"]
        assert not state["analysis"]["thermal"]["sourceMatchesCase"]
        assert state["analysis"]["thermal"]["assessment"] == "insufficient"
    dxf = call("export_design_workspace", {"expectedRevision": 3, "format": "dxf"})["content"]
    assert "XYZ MODEL" in dxf and "ROUTE_PROJECTION" in dxf and "incomplete-xyz" in dxf
    del route["points"][1]["zMm"]
    assert save(call, design, 3) == checked  # Older caller omits the newly introduced marker.
    route["dimensionIntent"] = "xy"
    planar = save(call, design, 3)
    assert planar["cadRevision"] == 3 and "geometryMode" not in planar["analysis"]["electrical"][0]
    assert planar["analysis"]["electrical"][0]["lengthM"] == 5
    route["points"][0]["zMm"] = 0
    with pytest.raises(ValidationError, match="XY"):
        save(call, design, 4)


def test_xy_collision_cannot_copy_another_waypoints_elevation_or_bend_radius(tmp_path):
    call = DesignWorkspace(tmp_path / "collisions.db").dispatch
    design = drawing()
    route = design["routes"][0]
    route["points"] = [{"xMm": x, "yMm": 0, "zMm": z} for x, z in [(0, 0), (3000, 4000), (6000, 0), (7000, 0)]]
    route["points"][1]["bendRadiusMm"] = 75
    route["points"][2]["bendRadiusMm"] = 125
    save(call, design, 0)
    for p in route["points"]:
        p.pop("zMm")
        p.pop("bendRadiusMm", None)
    route["points"][1]["xMm"] = 6000
    moved = save(call, design, 1)
    actual = moved["design"]["routes"][0]["points"]
    assert (actual[1]["zMm"], actual[1]["bendRadiusMm"]) == (4000, 75)
    assert (actual[2]["zMm"], actual[2]["bendRadiusMm"]) == (0, 125)
    route["points"].insert(1, {"xMm": 1000, "yMm": 0})
    inserted = save(call, design, 2)["design"]["routes"][0]["points"]
    assert "zMm" not in inserted[1] and "bendRadiusMm" not in inserted[1]
    assert [p["zMm"] for p in inserted[2:]] == [4000, 0, 0]
    assert [p["bendRadiusMm"] for p in inserted[2:4]] == [75, 125]
    # Deleting one coincident waypoint cannot identify which declaration survives.
    del route["points"][2]
    with pytest.raises(DesignError) as ambiguous:
        save(call, design, 3)
    assert ambiguous.value.code == "ambiguous_route_elevation" and ambiguous.value.details["pointIndex"] == 2
    route["points"][2]["zMm"] = 4000
    with pytest.raises(DesignError) as ambiguous_bend:
        save(call, design, 3)
    assert ambiguous_bend.value.code == "ambiguous_bend_radius"
    route["points"][2]["bendRadiusMm"] = 75
    assert save(call, design, 3)["design"]["routes"][0]["points"][2]["bendRadiusMm"] == 75


def test_reviewed_legacy_xy_move_preserves_analytic_spatial_length(tmp_path):
    call = DesignWorkspace(tmp_path / "review-length.db").dispatch
    design = drawing()
    route = design["routes"][0]
    route["points"] = [{"xMm": x, "yMm": 0, "zMm": z} for x, z in [(0, 0), (3000, 4000), (6000, 0)]]
    design["equipment"][0]["ports"] = [route["points"][0] | {"id": "S"}, route["points"][-1] | {"id": "T"}]
    saved = save(call, design, 0)
    assert saved["analysis"]["electrical"][0]["lengthM"] == 10
    for p in route["points"]:
        del p["zMm"]
    route["points"][1]["xMm"] = 6000
    updated = save(call, design, 1)
    assert updated["design"]["routes"][0]["points"][1]["zMm"] == 4000
    assert updated["analysis"]["electrical"][0]["lengthM"] == pytest.approx(11.21110255092798)
