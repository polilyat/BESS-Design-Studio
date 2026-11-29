import json
import sqlite3
import subprocess
import sys
from html import unescape
from pydantic import ValidationError
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


def test_signed_ohmic_route_and_ampacity_receipts(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "electrical.sqlite", "design-A").dispatch
    design = dispatch("get_design_workspace", {})["design"]
    design["equipment"] = [{"id": "BAT-Q", "ports": [{"id": "Q.DC-", "xMm": 0, "yMm": 0}]},
                           {"id": "PCS-R", "ports": [{"id": "R.DC-", "xMm": 4000, "yMm": 0}]}]
    route = {"id": "FEED-Q17", "expectedFromPortId": "Q.DC-", "expectedToPortId": "R.DC-",
             "fromPortId": "Q.DC-", "toPortId": "", "points": [{"xMm": 0, "yMm": 0}, {"xMm": 4000, "yMm": 0}],
             "baseLengthM": 4, "returnLengthM": 1, "referenceGeometryMm": 4000, "temperatureC": 25,
             "conductorMilliohmPerM": 1, "currentA": 200, "fixedMilliohm": 0, "source": "Analytic QA"}
    design["routes"] = [route]

    def save(revision):
        return dispatch("save_design_workspace", {"expectedRevision": revision, "design": design})

    def check(revision):
        return dispatch("check_design_workspace", {"expectedRevision": revision})

    opened = check(save(0)["revision"])
    assert opened["analysis"]["electrical"][0]["voltageDropV"] is None
    route["toPortId"] = "R.DC-"
    connected = check(save(opened["revision"])["revision"])
    forward = connected["analysis"]["electrical"][0]
    assert (forward["resistanceMilliohm"], forward["voltageDropV"], forward["lossW"], forward["ampacity"]["status"]) == (5, 1, 200, "missing")
    assert not connected["technicalReady"] and any("giới hạn dòng" in b for b in connected["analysis"]["blockers"])
    gap = next(r for r in connected["analysis"]["results"] if r["id"].endswith("/ampacity"))
    assert gap["status"] == "missing" and gap["threshold"] is None and gap["value"] is None
    route["currentA"] = -200
    route["ampacityProfile"] = {"documentId": "QA-CBL", "edition": "R1", "locator": "table 2, row Q17",
                                 "allowedA": 180, "installationConditions": "QA fixture, free air at 25 °C"}
    reversed_draft = save(connected["revision"])
    signed = next(r for r in reversed_draft["analysis"]["results"] if r["id"].endswith("/voltageDropV"))
    assert (signed["value"], signed["unit"], signed["validity"]) == (-1, "V", "stale")
    assert signed["previousCheck"]["value"] == 1 and signed["previousCheck"]["revision"] == connected["revision"]
    reversed_check = check(reversed_draft["revision"])
    reverse = reversed_check["analysis"]["electrical"][0]
    assert (reverse["voltageDropV"], reverse["lossW"], reverse["ampacity"]["status"]) == (-1, 200, "fail")
    assert reverse["ampacity"]["demandA"] == 200 and reverse["ampacity"]["source"] == "QA-CBL · R1 · table 2, row Q17"
    route["ampacityProfile"]["allowedA"] = 200
    amended = save(reversed_check["revision"])
    assert amended["analysis"]["affectedResultIds"] == ["electrical/8:FEED-Q17/ampacity"]
    assert amended["analysis"]["electrical"][0]["ampacity"]["status"] == "pass"
    del route["ampacityProfile"]
    assert save(amended["revision"])["design"]["routes"][0]["ampacityProfile"]["allowedA"] == 200


def test_ampacity_scope_alone_gates_signatures_and_preserves_ohmic_results(tmp_path):
    call = DesignWorkspace(tmp_path / "scope.sqlite", "scope").dispatch
    sample = call("import_design_fixture", {"fixture": "an-phu-ready", "expectedRevision": 0})
    design = sample["design"]
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    route["ampacityExclusion"] = None
    call("save_design_workspace", {"design": design, "expectedRevision": 1})
    blocked = call("check_design_workspace", {"expectedRevision": 2})
    assert len(blocked["analysis"]["blockers"]) == 1 and not blocked["technicalReady"]
    assert blocked["analysis"]["thermal"]["assessment"] == "pass"
    assert blocked["analysis"]["electrical"][0]["lossW"] == 810.4
    with pytest.raises(DesignError) as rejected:
        call("decide_design_workspace", {"action":"approve", "note":"review", "expectedRevision":3}, "chief", "reviewer")
    assert rejected.value.code == "review_blocked"
    route["ampacityExclusion"] = "Study of loop losses only; conductor sizing is separately reviewed."
    call("save_design_workspace", {"design":design, "expectedRevision":3})
    qualified = call("check_design_workspace", {"expectedRevision":4})
    assert qualified["technicalReady"]
    assert qualified["analysis"]["electrical"][0]["ampacity"]["status"] == "out-of-scope"
    report = call("export_design_workspace", {"format":"html", "expectedRevision":5})["content"]
    assert "Ngoài phạm vi" in report and route["ampacityExclusion"] in report


@pytest.mark.parametrize("fixture", ["an-phu-hold", "an-phu-ready"])
def test_revision_check_gate_and_report(tmp_path, fixture):
    store = DesignWorkspace(tmp_path / "study.sqlite", project_id="p1", project_name="Hồ sơ")
    dispatch = store.dispatch
    b0 = dispatch("import_design_fixture", {"fixture": fixture, "expectedRevision": 0})
    assert b0["analysis"]["erc"][1]["portId"] == "PCS-01.DC+"
    assert b0["analysis"]["electrical"][0]["lengthM"] == 27.88
    assert b0["analysis"]["referenceCircuits"][0]["resistanceMilliohm"] == 3.325
    old = dispatch("check_design_workspace", {"expectedRevision": b0["revision"]})
    design = deepcopy(old["design"])
    design["routes"][0]["toPortId"] = "PCS-01.DC+"
    body = {"expectedRevision": old["revision"], "design": design}
    preview = dispatch("preview_design_workspace", body)
    assert preview["preview"] and not preview["checked"] and preview["revision"] == old["revision"]
    assert dispatch("get_design_workspace", {}) == old
    b1 = dispatch("save_design_workspace", body)
    assert b1["designRevision"] == b0["designRevision"] + 1 and b1["cadRevision"] == b0["cadRevision"] + 1
    assert dispatch("get_design_workspace", {"revision": b0["revision"]})["analysis"]["erc"][1]["status"] == "fail"
    assert b1["analysis"]["electrical"][0]["resistanceMilliohm"] == 5.065
    assert b1["analysis"]["electrical"][0]["lossW"] == 810.4
    assert b1["analysis"]["affectedResultIds"]
    assert all("thermal" not in key for key in b1["analysis"]["affectedResultIds"])
    current = dispatch("check_design_workspace", {"expectedRevision": b1["revision"]})
    assert current == DesignWorkspace(tmp_path / "study.sqlite", "p1").dispatch("get_design_workspace", {})
    assert current["analysis"]["checkedSampleCount"] == current["analysis"]["sampleCount"] == 4
    thermal = current["analysis"]["thermal"]
    assert (thermal["tmax"]["cellId"], thermal["tmax"]["time"], thermal["tmax"]["value"]) == ("C12", "15:40", 43.1)
    assert (thermal["delta"]["hotCellId"], thermal["delta"]["coldCellId"], thermal["delta"]["value"]) == ("C10", "C07", 4.7)
    note = {"expectedRevision": current["revision"], "note": "Xem biên bản", "action": "approve"}
    with pytest.raises(DesignError, match="duyệt kỹ thuật"):
        dispatch("decide_design_workspace", note, "engineer", "editor")
    if fixture == "an-phu-hold":
        assert not current["technicalReady"] and any("AP-HOT" in b for b in current["analysis"]["blockers"])
        with pytest.raises(DesignError, match="bằng chứng"):
            dispatch("decide_design_workspace", note, "chief", "reviewer")
        final = dispatch("decide_design_workspace", note | {"action": "return"}, "chief", "reviewer")
        assert final["state"] == "step7"
    else:
        with pytest.raises(DesignError, match="trước"):
            dispatch("decide_design_workspace", note | {"action": "accept"}, "board", "owner")
        approved = dispatch("decide_design_workspace", note, "chief", "reviewer")
        investor = note | {"action": "accept", "expectedRevision": approved["revision"]}
        with pytest.raises(DesignError, match="người ký khác"):
            dispatch("decide_design_workspace", investor, "chief", "owner")
        final = dispatch("decide_design_workspace", investor, "board", "owner")
        assert final["state"] == "accepted"
    assert json.loads(dispatch("export_design_workspace", {"format": "json", "expectedRevision": final["revision"]})["content"]) == final
    html = dispatch("export_design_workspace", {"format": "html", "expectedRevision": final["revision"]})["content"]
    assert "5.065" in html and "Cap_Nhiet!A15:E16" in html
    visible, raw = html.split("<details>", 1)
    assert "<details open" not in html and json.loads(unescape(raw.split("<pre>")[1].split("</pre>")[0])) == final
    for text in ("Phương án trình duyệt", "R3.DC+", "PCS-01.DC+", "C12", "15:40", "C10 / C07", "17:05",
                 "Dữ liệu nhiệt giả định", "810,4", "5,065", "Xem biên bản", "UTC+07:00", "@media print"):
        assert text in visible


def test_user_workspace_and_group_coverage(tmp_path):
    left = DesignWorkspace(tmp_path / "left.db", "left", "Factory <North>")
    right = DesignWorkspace(tmp_path / "right.db", "right", "Road")
    empty = left.dispatch("get_design_workspace", {})
    assert empty["design"]["name"] == "Factory <North>" and not empty["design"]["routes"]
    assert right.dispatch("get_design_workspace", {})["design"]["name"] == "Road"
    design = empty["design"] | {
        "equipment": [{"id": "store", "ports": [{"id": "s", "xMm": 0, "yMm": 0}]},
                      {"id": "load", "ports": [{"id": "l", "xMm": 3000, "yMm": 0}]}],
        "routes": [{"id": "WIRE", "fromPortId": "s", "toPortId": "l", "expectedFromPortId": "s",
                    "expectedToPortId": "l", "points": [{"xMm": 0, "yMm": 0}, {"xMm": 3000, "yMm": 0}],
                    "baseLengthM": 3, "referenceGeometryMm": 3000, "currentA": 2, "temperatureC": 20,
                    "conductorMilliohmPerM": 1, "fixedMilliohm": 0, "source": "DWG 1",
                    "ampacityExclusion": "This fixture exercises geometry and thermal coverage only."}],
        "cells": [{"id": c, "groupId": g} for c, g in (("A", "X"), ("B", "X"), ("J", "Y"), ("K", "Y"))],
        "frames": [{"time": "10:01", "temperatures": {"A": 10, "B": 12, "J": 25, "K": 26}}],
        "profiles": [{"id": "limits", "maxC": 30, "maxDeltaK": 4, "source": "Brief §2"}], "profileId": "limits",
        "thermalSource": "RUN 7", "evidence": [{"id": "run7", "label": "Heating", "available": True, "source": "RUN 7"}],
    }
    body = {"expectedRevision": 0, "design": design}
    def save():
        try:
            return left.dispatch("save_design_workspace", body)["revision"]
        except DesignError as e:
            return e.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(lambda _: save(), range(2))) == {1, "revision_conflict"}
    saved = left.dispatch("check_design_workspace", {"expectedRevision": 1})
    assert saved["technicalReady"] and saved["analysis"]["thermal"]["delta"]["value"] == 2
    assert right.dispatch("get_design_workspace", {})["revision"] == 0
    del design["frames"][0]["temperatures"]["K"]
    preview = left.dispatch("preview_design_workspace", {"expectedRevision": 2, "design": design})
    assert any("10:01" in b for b in preview["analysis"]["blockers"])
    assert not preview["technicalReady"] and not preview["checked"]


def test_assistant_waypoint_confirmation_is_bound_to_project_actor_revision_and_change(tmp_path):
    left = DesignWorkspace(tmp_path / "left.db", "left", "Factory").dispatch
    right = DesignWorkspace(tmp_path / "right.db", "right", "Factory").dispatch
    points = [{"xMm": 0, "yMm": 0}, {"xMm": 1200, "yMm": 0}, {"xMm": 3000, "yMm": 0}]
    design = left("get_design_workspace", {})["design"] | {
        "equipment": [{"id": "store", "ports": [points[0] | {"id": "s"}]},
                      {"id": "load", "ports": [points[-1] | {"id": "l"}]}],
        "routes": [{"id": "WIRE-12", "fromPortId": "s", "toPortId": "l", "expectedFromPortId": "s",
                    "expectedToPortId": "l", "points": points, "baseLengthM": 3, "referenceGeometryMm": 3000,
                    "currentA": 2, "temperatureC": 20, "conductorMilliohmPerM": 1, "fixedMilliohm": 0,
                    "source": "DWG 12"}],
    }
    for call in (left, right):
        call("save_design_workspace", {"expectedRevision": 0, "design": design})
    preview_method = "preview_design_assistant_waypoint"
    confirm_method = "confirm_design_assistant_waypoint"
    body = {"expectedRevision": 1, "routeId": "WIRE-12", "waypointIndex": 1, "xMm": 1200, "yMm": 900}
    old = left("get_design_workspace", {})
    proposal = left(preview_method, body, "engineer")
    assert proposal["before"] == points[1]
    assert proposal["after"] == {"xMm": 1200, "yMm": 900}
    assert proposal["preview"]["preview"] and proposal["preview"]["revision"] == 1
    assert proposal["preview"]["analysis"]["electrical"][0]["lengthM"] > 3
    assert left("get_design_workspace", {}) == old
    token_body = body | {"token": proposal["token"]}
    invalid_cases = (
        (left, preview_method, body | {"routeId": "OTHER"}, "engineer", "editor", "unknown_route"),
        (left, preview_method, body | {"waypointIndex": 0}, "engineer", "editor", "invalid_waypoint"),
        (left, preview_method, body | {"waypointIndex": 2}, "engineer", "editor", "invalid_waypoint"),
        (left, preview_method, body | {"yMm": 0}, "engineer", "editor", "unchanged_waypoint"),
        (left, preview_method, body, "viewer", "viewer", "forbidden"),
        (left, confirm_method, token_body, "viewer", "viewer", "forbidden"),
        (left, confirm_method, token_body, "someone-else", "editor", "proposal_conflict"),
        (left, confirm_method, token_body | {"yMm": 901}, "engineer", "editor", "proposal_conflict"),
        (right, confirm_method, token_body, "engineer", "editor", "proposal_conflict"),
    )
    for call, method, request, actor, role, expected in invalid_cases:
        with pytest.raises(DesignError) as denied:
            call(method, request, actor, role)
        assert denied.value.code == expected
    with pytest.raises(ValidationError):
        left(preview_method, body | {"xMm": float("inf")}, "engineer")
    assert left("get_design_workspace", {}) == old
    assert right("get_design_workspace", {})["revision"] == 1
    reviewed = left("decide_design_workspace", {"expectedRevision": 1, "action": "return", "note": "Fix the bend"},
                    "chief", "reviewer")
    with pytest.raises(DesignError) as stale:
        left(confirm_method, token_body, "engineer")
    assert (stale.value.code, stale.value.details["actualRevision"]) == ("revision_conflict", 2)
    revised_body = body | {"expectedRevision": reviewed["revision"]}
    fresh = left(preview_method, revised_body, "engineer")
    saved = left(confirm_method, revised_body | {"token": fresh["token"]}, "engineer")
    assert saved["decisions"] == [] and saved["state"] == "draft"
    assert (saved["revision"], saved["designRevision"], saved["cadRevision"]) == (3, 2, 2)
    assert saved["design"]["routes"][0]["points"] == [points[0], proposal["after"], points[2]]
    change = saved["assistantChange"]
    assert (change["source"], change["actorId"], change["baseRevision"]) == ("assistant_waypoint", "engineer", 2)
    reopened = DesignWorkspace(tmp_path / "left.db", "left").dispatch
    assert reopened("get_design_workspace", {}) == saved
    assert reopened("get_design_workspace", {"revision": 2})["decisions"] == reviewed["decisions"]
    checked = reopened("check_design_workspace", {"expectedRevision": 3})
    assert checked["assistantChange"] == change
    exported = reopened("export_design_workspace", {"expectedRevision": 4, "format": "json"})
    assert json.loads(exported["content"])["assistantChange"] == change
    assert fresh["token"] not in exported["content"]
    html = reopened("export_design_workspace", {"expectedRevision": 4, "format": "html"})["content"]
    assert "Chỉnh điểm uốn qua trợ lý" in html and "R2 → R3" in html
    edited = reopened("save_design_workspace", {"expectedRevision": 4, "design": design})
    assert "assistantChange" not in edited
    assert edited["assistantHistory"] == [change]
    report = reopened("export_design_workspace", {"expectedRevision": edited["revision"], "format": "html"})["content"]
    assert f'<td>P{change["waypointIndex"]}</td>' in report and "R2 → R3" in report
    assert reopened("get_design_workspace", {"revision": 3})["assistantChange"] == change


def test_missing_waypoint_coordinates_recorded_without_changing_approved_design(tmp_path):
    database = tmp_path / "airport.db"
    call = DesignWorkspace(database, "airport").dispatch
    initial = call("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    route = initial["design"]["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    call("save_design_workspace", {"expectedRevision": 1, "design": initial["design"]})
    call("check_design_workspace", {"expectedRevision": 2})
    approved = call("decide_design_workspace", {"expectedRevision": 3, "action": "approve", "note": "Approved basis"},
                    "chief", "reviewer")
    assert approved["state"] == "approved"
    method = "record_design_assistant_waypoint_input"
    body = {"expectedRevision": 4, "routeId": route["id"], "waypointIndex": 2, "missingDimensions": ["yMm"]}
    with pytest.raises(DesignError, match="quyền chỉnh sửa"):
        call(method, body, "reader", "viewer")
    with pytest.raises(DesignError) as stale:
        call(method, body | {"expectedRevision": 3}, "engineer")
    assert stale.value.code == "revision_conflict"
    with pytest.raises(ValidationError):
        call(method, body | {"missingDimensions": ["yMm", "yMm"]}, "engineer")
    assert call("get_design_workspace", {}) == approved
    recorded = call(method, body, "engineer")
    assert recorded["revision"] == 5
    for key in ("state", "design", "designRevision", "cadRevision", "check", "decisions", "analysis"):
        assert recorded[key] == approved[key]
    row, = recorded["assistantInputRequests"]
    assert (row["actorId"], row["baseRevision"], row["revision"]) == ("engineer", 4, 5)
    assert row["at"] and row["routeId"] == route["id"] and row["waypointIndex"] == 2
    assert row["missingDimensions"] == ["yMm"] and row["source"] == "assistant_waypoint"
    reopened = DesignWorkspace(database, "airport").dispatch
    assert reopened("get_design_workspace", {})["assistantInputRequests"] == [row]
    assert "assistantInputRequests" not in reopened("get_design_workspace", {"revision": 4})
    exported = reopened("export_design_workspace", {"expectedRevision": 5, "format": "json"})
    assert json.loads(exported["content"])["assistantInputRequests"] == [row]
    html = reopened("export_design_workspace", {"expectedRevision": 5, "format": "html"})["content"]
    assert "Yêu cầu bổ sung tọa độ" in html and "Y (mm)" in html and "R4 → R5" in html


def test_temperature_basis_and_evidence_kind(tmp_path):
    call = DesignWorkspace(tmp_path / "new.db").dispatch
    fixture = call("import_design_fixture", {"fixture": "an-phu-ready", "expectedRevision": 0})
    edit = fixture["design"]
    route = edit["routes"][0]
    route.update(toPortId="PCS-01.DC+", temperatureC=80)
    change = {"expectedRevision": 1, "design": edit}
    hot = call("preview_design_workspace", change)
    assert hot["analysis"]["electrical"][0]["resistanceMilliohm"] == 5.395
    assert hot["analysis"]["electrical"][0]["lossW"] == 863.2
    assert {r["evidenceKind"] for r in hot["analysis"]["results"] if r["domain"] == "thermal"} == {"derived-from-synthetic"}
    assert hot["analysis"]["independentlyVerifiedSampleCount"] == 0
    # Previous-version clients omit both fields and send a unit resistance only.
    del route["referenceTemperatureC"], route["temperatureCoefficientPerK"]
    blocked = call("preview_design_workspace", change)
    assert blocked["design"]["routes"][0]["referenceTemperatureC"] == 20
    assert blocked["analysis"]["electrical"][0]["resistanceMilliohm"] is None
    assert any("hệ số nhiệt" in row for row in blocked["analysis"]["blockers"])


def test_representation_of_same_cable_and_time_axis(tmp_path):
    api = DesignWorkspace(tmp_path / "layout.db").dispatch
    initial = api("import_design_fixture", {"fixture": "an-phu-ready", "expectedRevision": 0})
    design = initial["design"]
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    route["points"][-1]["yMm"] = -1050
    route["points"].append(dict(route["points"][-1]))
    body = {"expectedRevision": 1, "design": design}
    canonical = api("preview_design_workspace", body)
    assert canonical["thermalBasis"] == initial["thermalBasis"]
    assert canonical["analysis"]["thermal"]["sourceMatchesCase"]
    electrical = canonical["analysis"]["electrical"][0]
    assert (electrical["lengthM"], electrical["currentA"], electrical["resistanceMilliohm"], electrical["lossW"]) == (28, 400, 5.065, 810.4)
    assert not canonical["analysis"]["blockers"]
    route["points"][1]["xMm"] += 100
    assert not api("preview_design_workspace", body)["analysis"]["thermal"]["sourceMatchesCase"]
    design["timeZone"] = "Asia/Ho_Chi_Minh"
    design["frames"][0]["time"] = "2026-03-15T15:40:10+07:00"
    api("preview_design_workspace", body)
    design["frames"][0]["time"] = "99:88"
    with pytest.raises(ValidationError, match="99:88"):
        api("save_design_workspace", body)
    design["frames"][0]["time"] = "15:40"
    design["timeZone"] = "UTC+19:87"
    with pytest.raises(ValidationError, match="Múi giờ"):
        api("save_design_workspace", body)


def test_existing_signature_expires_when_calculation_basis_changes(tmp_path):
    db = tmp_path / "study.db"
    call = DesignWorkspace(db).dispatch
    design = call("import_design_fixture", {"fixture": "an-phu-ready", "expectedRevision": 0})["design"]
    design["routes"][0]["toPortId"] = "PCS-01.DC+"
    call("save_design_workspace", {"expectedRevision": 1, "design": design})
    call("check_design_workspace", {"expectedRevision": 2})
    note = {"expectedRevision": 3, "action": "approve", "note": "Sample only"}
    call("decide_design_workspace", note, "a", "reviewer")
    with sqlite3.connect(db) as conn:
        payload = json.loads(conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=4").fetchone()[0])
        first_result = next(iter(payload["check"]["records"].values()))
        first_result["fingerprint"] = "input-hash-from-an-older-engine"
        conn.execute("UPDATE design_workspace_revision SET workspace_json=? WHERE revision=4", (json.dumps(payload),))
    stale = call("get_design_workspace", {})
    assert not stale["checked"] and not stale["technicalReady"] and stale["state"] == "draft"
    assert call("check_design_workspace", {"expectedRevision": 4})["decisions"] == []


def test_source_frames_and_required_register_gate_physical_edits(tmp_path):
    api = DesignWorkspace(tmp_path / "energy.db", "p", "x" * 200).dispatch
    assert api("get_design_workspace", {})["design"]["name"] == "x" * 200
    design = api("import_design_fixture", {"fixture": "an-phu-hold", "expectedRevision": 0})["design"]
    design["profileId"] = "wide"
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    design["evidence"] = [item for item in design["evidence"] if item["id"] != "AP-HOT"]
    design["frames"][0]["temperatures"] = {"C12": 43.1, "C04": 43.1}
    saved = api("save_design_workspace", {"expectedRevision": 1, "design": design})
    assert saved["analysis"]["thermal"]["tmax"] == api("get_design_workspace", {})["analysis"]["thermal"]["tmax"]
    checked = api("check_design_workspace", {"expectedRevision": 2})
    assert not checked["technicalReady"] and any("AP-HOT" in row for row in checked["analysis"]["blockers"])
    design["evidence"].append({"id": "AP-HOT", "label": "Hot test", "available": True, "source": "TEST 02"})
    route["currentA"] = 800
    api("save_design_workspace", {"expectedRevision": 3, "design": design})
    hot = api("check_design_workspace", {"expectedRevision": 4})
    assert not hot["technicalReady"] and hot["analysis"]["electrical"][0]["lossW"] == 3241.6
    assert hot["analysis"]["checkedSampleCount"] == 0 and not hot["analysis"]["thermal"]["sourceMatchesCase"]
    assert all(r["status"] == "stale" for r in hot["analysis"]["results"] if r["domain"] == "thermal")
    design["thermalSource"] = "Test dataset for revised 800 A case"
    design["frames"] = [{**frame, "time": time} for frame, time in zip(design["frames"], ("15:50", "17:15"))]
    api("save_design_workspace", {"expectedRevision": 5, "design": design, "replaceThermalDataset": True})
    assert api("check_design_workspace", {"expectedRevision": 6})["technicalReady"]


def test_native_local_projects_without_legacy_fixtures(tmp_path):
    fixtures = tmp_path / "empty-fixtures"
    fixtures.mkdir()
    legacy_db = tmp_path / "legacy.sqlite"
    with subprocess.Popen([sys.executable, "-m", "bess_core", "--db", str(legacy_db), "--fixtures", str(fixtures)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8") as process:
        def call(command, **params):
            process.stdin.write(json.dumps({"id": 1, "method": command, "params": params}) + "\n")
            process.stdin.flush()
            return json.loads(process.stdout.readline())
        try:
            assert call("studio_local_workspaces")["result"] == []
            project = call("studio_local_create_workspace", title="Local BESS")["result"]["id"]
            assert [p["id"] for p in call("studio_local_workspaces")["result"]] == [project]
            scoped = {"projectId": project}
            note = call("studio_local_notes", **scoped, text="Review cell A")["result"]
            assert call("studio_local_notes", **scoped)["result"] == [note]
            def engineering(method, **params):
                return call("studio_local_workspace_rpc", **scoped, method=method, params=params)["result"]
            initial = engineering("get_design_workspace")
            design = initial["design"] | {"caseId": "user-case"}
            updated = engineering("save_design_workspace", expectedRevision=0, design=design)
            assert updated["revision"] == 1 and updated["design"]["name"] == "Local BESS"
            assert call("get_study")["error"]["code"] == "missing_study_fixture"
            assert engineering("get_design_workspace")["revision"] == 1
            fixture = engineering("import_design_fixture", expectedRevision=1, fixture="an-phu-hold")
            route = fixture["design"]["routes"][0]
            bend = {"expectedRevision": 2, "routeId": route["id"], "waypointIndex": 1, "xMm": 2100, "yMm": 900}
            proposal = engineering("preview_design_assistant_waypoint", **bend)
            assert engineering("get_design_workspace") == fixture
            saved = engineering("confirm_design_assistant_waypoint", **bend, token=proposal["token"])
            assert saved["assistantChange"]["baseRevision"] == 2
            assert saved["design"]["routes"][0]["points"][1] == {"xMm": 2100, "yMm": 900}
            assert not legacy_db.exists()
        finally:
            process.stdin.close()
            process.wait(timeout=15)
