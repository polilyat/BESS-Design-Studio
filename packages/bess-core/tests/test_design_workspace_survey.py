import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest
from pydantic import ValidationError

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace
from bess_core.storage.local_projects import LocalProjects


MAP = {"equipmentId": "Cabinet", "portId": "Socket", "x": "East", "y": "North", "unit": "U"}
HEADER = "\ufeffCabinet,Socket,East,North,U\r\n"
PREVIEW, COMMIT = "preview_design_survey", "commit_design_survey"


def sheet(*rows, revision=0, **extra):
    return {"expectedRevision": revision, "filename": "Cảng.csv", "mapping": MAP,
            "sourceVersion": "Survey-2", "csvText": HEADER + "\r\n".join(rows), **extra}


def test_bad_cells_and_cancel_leave_exact_project_head(tmp_path):
    call = DesignWorkspace(tmp_path / "site.db").dispatch
    before = call("get_design_workspace", {})
    data = sheet("E,P,1,2,m", "E,P,1,2,m", "E,Q,1,2,kg", "E,R,nan,1e100000000,mm")
    index = call(PREVIEW, data | {"mapping": dict.fromkeys(MAP, "")})
    assert index["headers"] == list(MAP.values()) and not index["valid"]
    bad = call(PREVIEW, data)
    assert {(i["row"], i["column"]) for i in bad["issues"]} == {(3, "Socket"), (4, "U"), (5, "East"), (5, "North")}
    with pytest.raises(DesignError) as failure:
        call(COMMIT, data)
    assert failure.value.code == "invalid_survey" and failure.value.details["issues"] == bad["issues"]
    assert call(PREVIEW, sheet("A,P,0,1,cm"))["valid"]
    assert call("get_design_workspace", {}) == before


def test_atomic_merge_reopen_history_and_foreign_project(tmp_path):
    catalog = LocalProjects(tmp_path)
    first, second = [catalog.create_project(n) for n in ("Harbor", "Upland")]
    def rpc(method, body, project=first):
        return catalog.dispatch(project, method, body)
    data = sheet('E,"J,1",1.230, -4,m', "E,J2,-30,12,cm", "F,Q,9,10,mm",
                 siteSurvey={"coordinateBasis": "Local pin / east-north", "timeZone": "UTC+07:00", "ambientC": 35})
    preview = rpc(PREVIEW, data)
    assert preview["siteBefore"] is None and preview["siteAfter"]["energyKwh"] is None
    assert preview["sha256"] == sha256(data["csvText"].encode()).hexdigest()
    assert [r["xMm"] for r in preview["rows"]] == [1230, -300, 9]
    saved = rpc(COMMIT, data)
    assert saved["revision"] == saved["cadRevision"] == saved["designRevision"] == 1
    receipt, = saved["surveyImports"]
    assert receipt["rows"] == preview["rows"] and receipt["rows"][0]["sourceX"] == "1.230"
    assert receipt["units"] == ["cm", "m", "mm"] and receipt["actorId"] == "local:engineer"
    assert rpc(COMMIT, data) == rpc(COMMIT, data | {"expectedRevision": 1}) == saved
    assert not rpc("get_design_workspace", {}, second)["surveyImports"]
    bad = rpc(PREVIEW, sheet('F,"J,1",1,1,m', revision=1))
    assert [(e["row"], e["column"]) for e in bad["issues"]] == [(2, "Socket")]
    patch = sheet('E,"J,1",1.25,1,cm', revision=1, siteSurvey={"loadKw": 0})
    updated = rpc(COMMIT, patch)
    change, = updated["surveyImports"][-1]["rows"]
    assert change["action"] == "update" and change["previous"] == {"xMm": 1230, "yMm": -4000}
    assert updated["design"]["equipment"] == [
        {"id": "E", "ports": [{"id": "J,1", "xMm": 12.5, "yMm": 10}, {"id": "J2", "xMm": -300, "yMm": 120}]},
        {"id": "F", "ports": [{"id": "Q", "xMm": 9, "yMm": 10}]}]
    assert updated["design"]["siteSurvey"]["loadKw"] == 0 and updated["design"]["siteSurvey"]["ambientC"] == 35
    assert rpc("get_design_workspace", {"revision": 1})["surveyImports"] == [receipt]
    assert json.loads(rpc("export_design_workspace", {"expectedRevision": 2, "format": "json"})["content"]) == updated
    assert not rpc(PREVIEW, patch | {"expectedRevision": 2, "siteSurvey": {"coordinateBasis": "rotated"}})["valid"]
    with pytest.raises(DesignError, match="phiên bản|Phiên bản|đổi"):
        rpc(COMMIT, data)


def test_permissions_concurrency_and_old_editor(tmp_path):
    db = tmp_path / "site.db"
    call = DesignWorkspace(db).dispatch
    data = sheet("A,P,0,0,m", siteSurvey={"powerKw": 400})
    assert call(PREVIEW, data, "account:b", "viewer")["valid"]
    with pytest.raises(DesignError) as denied:
        call(COMMIT, data, "account:b", "viewer")
    assert denied.value.code == "forbidden"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = [f.result() for f in (pool.submit(call, COMMIT, data), pool.submit(call, COMMIT, data))]
    assert first == retry and first["revision"] == 1
    with pytest.raises(DesignError) as conflict:
        call(COMMIT, data, "another-account", "editor")
    assert conflict.value.code == "revision_conflict"
    for extra in ({"actorId": "reviewer"}, {"projectId": "other"}, {"surveyImports": first["surveyImports"]}):
        with pytest.raises(ValidationError):
            call(COMMIT, data | extra)
    legacy = first["design"].copy()
    del legacy["siteSurvey"]
    legacy["equipment"][0]["ports"][0]["xMm"] = 8
    next_revision = call("save_design_workspace", {"expectedRevision": 1, "design": legacy})
    assert next_revision["design"]["siteSurvey"]["powerKw"] == 400
    assert next_revision["surveyImports"][0]["rows"][0]["xMm"] == 0
    legacy["siteSurvey"] = {"powerKw": 10}
    with pytest.raises(DesignError) as no_source:
        call("save_design_workspace", {"expectedRevision": 2, "design": legacy})
    assert no_source.value.code == "survey_source_required"


def test_provenance_only_and_changed_operating_basis(tmp_path):
    call = DesignWorkspace(tmp_path / "site.db").dispatch
    state = call("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    eq = state["design"]["equipment"][0]
    port = eq["ports"][0]
    data = sheet(f'{eq["id"]},{port["id"]},{port["xMm"]},{port["yMm"]},mm', revision=1)
    before = call(COMMIT, data)
    assert before["revision"] == 2 and before["cadRevision"] == state["cadRevision"]
    assert before["designRevision"] == state["designRevision"] + 1
    assert before["analysis"]["thermal"]["sourceMatchesCase"]
    updated = call(COMMIT, data | {"expectedRevision": 2, "siteSurvey": {"ambientC": 43}})
    assert updated["design"]["timeZone"] == state["design"]["timeZone"]
    assert not updated["analysis"]["thermal"]["sourceMatchesCase"]
    assert not updated["technicalReady"]
