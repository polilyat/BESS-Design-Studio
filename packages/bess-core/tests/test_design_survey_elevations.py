import json
from hashlib import sha256

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace
from test_design_workspace_elevations import drawing
from test_design_workspace_layers import locked_project
from test_design_workspace_survey import COMMIT, MAP, PREVIEW, sheet


def spatial(*rows, revision=0, **changes):
    text = "Cabinet,Socket,East,North,U,Elevation\r\n" + "\r\n".join(rows)
    return sheet(revision=revision, mapping=MAP | {"z": "Elevation"}, csvText=text, **changes)


def test_measured_negative_and_zero_distinguish_unchanged_unknown_and_absent(tmp_path):
    db = tmp_path / "site.db"
    call = DesignWorkspace(db).dispatch
    seed = sheet("E,P,1,2,m")
    xy = call(COMMIT, seed)
    receipt = xy["surveyImports"][0]
    assert receipt["mapping"] == MAP and "sourceZ" not in receipt["rows"][0]
    measured = spatial("E,P,1,2,m,  -0.0250 ", "E,Q,1,3,cm,0", "E,R,1,4,mm,", revision=1)
    preview = call(PREVIEW, measured)
    assert preview["valid"] and call("get_design_workspace", {}) == xy
    p, q, r = preview["rows"]
    assert p["sourceZ"] == "  -0.0250 " and p["zMm"] == -25 and p["previous"]["zMm"] is None
    assert p["action"] == "update" and q["zMm"] == 0 and q["previous"] is None
    assert "sourceZ" not in r and "zMm" not in r
    saved = call(COMMIT, measured)
    receipt = saved["surveyImports"][-1]
    assert receipt["rows"] == preview["rows"] and receipt["sha256"] == sha256(measured["csvText"].encode()).hexdigest()
    assert receipt["mapping"]["z"] == "Elevation" and receipt["sourceVersion"] == measured["sourceVersion"]
    assert p["row"] == 2 and receipt["canonicalUnit"] == "mm"
    assert saved["cadRevision"] == 2 and len(saved["surveyImports"]) == 2
    assert call(COMMIT, measured) == call(COMMIT, measured | {"expectedRevision": 2}) == saved
    old = call("get_design_workspace", {"revision": 1})
    assert not old["current"] and old["surveyImports"] == xy["surveyImports"] and old["design"] == xy["design"]
    assert DesignWorkspace(db).dispatch("get_design_workspace", {}) == saved
    assert json.loads(call("export_design_workspace", {"expectedRevision": 2, "format": "json"})["content"]) == saved
    independent = DesignWorkspace(tmp_path / "another.db").dispatch
    other = independent(COMMIT, spatial("E,P,1,2,m,2"))
    assert other["design"]["equipment"][0]["ports"][0]["zMm"] == 2000
    assert call("get_design_workspace", {}) == saved


@pytest.mark.parametrize("mapping,cell", [(MAP, "999"), (MAP | {"z": ""}, "-999"),
                                          (MAP | {"z": "Elevation"}, "  ")])
def test_unmapped_and_blank_cells_keep_known_z_without_claiming_measurement(tmp_path, mapping, cell):
    call = DesignWorkspace(tmp_path / "site.db").dispatch
    call(COMMIT, spatial("E,P,10,20,mm,13"))
    data = spatial(f"E,P,10,20,mm,{cell}", f"E,Q,0,0,mm,{cell}", revision=1)
    data["mapping"] = mapping
    saved = call(COMMIT, data)
    r, new = saved["surveyImports"][-1]["rows"]
    assert r["action"] == "unchanged" and r["previous"] == {"xMm": 10, "yMm": 20, "zMm": 13}
    assert all("zMm" not in row and "sourceZ" not in row for row in (r, new))
    p, q = saved["design"]["equipment"][0]["ports"]
    assert p["zMm"] == 13 and "zMm" not in q
    if not mapping.get("z"):
        # Explicitly unmapped and omitted share the old retry identity.
        assert call(COMMIT, data | {"mapping": MAP}) == saved
        assert saved["surveyImports"][-1]["mapping"] == MAP


def test_z_validation_names_physical_cell_and_rolls_back_entire_sheet(tmp_path):
    call = DesignWorkspace(tmp_path / "site.db").dispatch
    original = call("get_design_workspace", {})
    data = spatial("E,P,0,0,mm,100", "", "E,Q,0,0,m,-1000001", "E,P,0,0,cm,nan")
    preview = call(PREVIEW, data)
    assert {(i["row"], i["column"]) for i in preview["issues"]} == {(4, "Elevation"), (5, "Socket"), (5, "Elevation")}
    with pytest.raises(DesignError) as rejected:
        call(COMMIT, data)
    assert rejected.value.details["issues"] == preview["issues"]
    assert call("get_design_workspace", {}) == original
    for invalid in ("U", "Missing"):
        report = call(PREVIEW, data | {"mapping": MAP | {"z": invalid}})
        assert not report["valid"] and report["issues"][0]["column"] == "z"


def test_z_only_remeasurement_changes_lead_and_electrical_result(tmp_path):
    call = DesignWorkspace(tmp_path / "route.db").dispatch
    state = call("save_design_workspace", {"expectedRevision": 0, "design": drawing()})
    assert state["analysis"]["electrical"][0]["lengthM"] == 14
    measured = spatial("A,T,3,4,m,14", revision=1)
    changed = call(COMMIT, measured)
    change, = changed["surveyImports"][-1]["rows"]
    assert change["action"] == "update" and change["previous"]["zMm"] == 13000 and change["zMm"] == 14000
    result, = changed["analysis"]["electrical"]
    assert (result["leadLengthMm"], result["lengthM"], result["resistanceMilliohm"]) == (2000, 15, 15)
    assert changed["cadRevision"] == state["cadRevision"] + 1


def test_saved_draft_preserves_binding_to_the_selected_z_header(tmp_path):
    call = DesignWorkspace(tmp_path / "draft.db").dispatch
    data = spatial("E,P,1,2,cm,1.75")
    call("save_design_survey_draft", data | {"expectedDraftVersion": 0})
    assert call("get_design_survey_draft", {})["draft"]["mapping"]["z"] == "Elevation"
    with pytest.raises(DesignError) as wrong_mapping:
        call(COMMIT, data | {"draftVersion": 1, "mapping": MAP})
    assert wrong_mapping.value.code == "survey_draft_conflict"
    saved = call(COMMIT, data | {"draftVersion": 1})
    assert saved["surveyImports"][0]["rows"][0]["zMm"] == 17.5
    assert not call("get_design_survey_draft", {})["hasDraft"]


def test_new_basis_requires_remeasuring_known_elevation_and_respects_mechanical_xy_lock(tmp_path):
    call = DesignWorkspace(tmp_path / "basis.db").dispatch
    head = call(COMMIT, spatial("E,P,0,0,m,0", siteSurvey={"coordinateBasis": "Datum A"}))
    reframe = spatial("E,P,0,0,m,", revision=1, siteSurvey={"coordinateBasis": "Datum B"})
    assert call(PREVIEW, reframe)["issues"][0]["column"] == "coordinateBasis"
    assert call("get_design_workspace", {}) == head
    survey = spatial("E,P,1,1,m,0.01", revision=1, siteSurvey={"coordinateBasis": "Datum B"})
    assert call(COMMIT, survey)["design"]["equipment"][0]["ports"][0]["zMm"] == 10

    call, locked = locked_project(tmp_path / "cad.db")
    move = spatial("Rack,P,30,41,cm,20", revision=locked["revision"])
    error, = call(PREVIEW, move)["issues"]
    assert (error["row"], error["column"]) == (2, "North")
    with pytest.raises(DesignError, match="chưa hợp lệ"):
        call(COMMIT, move)
    assert call("get_design_workspace", {}) == locked
    z_only = spatial("Rack,P,30,40,cm,20", revision=locked["revision"])
    accepted = call(COMMIT, z_only)
    assert accepted["cadGeometry"]["instances"] == locked["cadGeometry"]["instances"]
    assert accepted["design"]["equipment"][0]["ports"][0]["zMm"] == 200
