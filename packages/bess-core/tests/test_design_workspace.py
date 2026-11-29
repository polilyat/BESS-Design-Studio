import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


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
                    "conductorMilliohmPerM": 1, "fixedMilliohm": 0, "source": "DWG 1"}],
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
