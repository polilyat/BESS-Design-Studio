import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


READ = "get_design_survey_draft"
SAVE = "save_design_survey_draft"
DISCARD = "discard_design_survey_draft"
COMMIT = "commit_design_survey"


def sheet(unit="m", version="Field A"):
    return {"expectedRevision": 0, "csvText": f"Equipment,Port,X,Y,U\nA,P,1,0,{unit}",
            "filename": "draft.csv", "sourceVersion": version,
            "mapping": dict(zip(("equipmentId", "portId", "x", "y", "unit"), ("Equipment", "Port", "X", "Y", "U"))),
            "siteSurvey": {"timeZone": "UTC", "ambientC": 0}}


def test_save_only_on_request_private_reopen_and_discard(tmp_path):
    db = tmp_path / "design.db"
    call = DesignWorkspace(db, "A").dispatch
    head = call("get_design_workspace", {})
    preview = call("preview_design_survey", sheet("kg"), "Pat")
    assert not preview["valid"] and call(READ, {}, "Pat")["draft"] is None
    data = sheet("kg", "")
    data["mapping"]["x"] = ""
    draft = call(SAVE, data | {"expectedDraftVersion": 0}, "Pat")
    assert draft == {"projectId": "A", "draftVersion": 1, "hasDraft": True, "baseRevision": 0, "headRevision": 0}
    assert call(SAVE, data | {"expectedDraftVersion": 0}, "Pat") == draft
    assert call("get_design_workspace", {}) == head
    assert json.loads(call("export_design_workspace", {"expectedRevision": 0, "format": "json"})["content"]) == head
    reopened = DesignWorkspace(db, "A").dispatch(READ, {}, "Pat")
    assert reopened["draft"]["savedAt"] and reopened["draft"]["baseRevision"] == 0
    for key in data.keys() - {"expectedRevision"}:
        assert reopened["draft"][key] == data[key]
    assert call(READ, {}, "Lee")["draft"] is None
    assert DesignWorkspace(db, "B").dispatch(READ, {}, "Pat")["draft"] is None
    with pytest.raises(DesignError) as denied:
        call(DISCARD, {"expectedDraftVersion": 1}, "Pat", "viewer")
    assert denied.value.code == "forbidden"
    assert call(READ, {}, "Pat", "viewer") == reopened
    assert call(DISCARD, {"expectedDraftVersion": 1}, "Pat")["draftVersion"] == 2
    assert call(DISCARD, {"expectedDraftVersion": 1}, "Pat")["draftVersion"] == 2
    assert call(READ, {}, "Pat")["draft"] is None
    with pytest.raises(DesignError) as stale:
        call(SAVE, data | {"expectedDraftVersion": 0}, "Pat")
    assert stale.value.code == "survey_draft_conflict" and stale.value.details["actualDraftVersion"] == 2


def test_concurrent_edits_stale_design_and_exact_commit_scope(tmp_path):
    call = DesignWorkspace(tmp_path / "design.db").dispatch
    def edit(label):
        try:
            return call(SAVE, sheet(version=label) | {"expectedDraftVersion": 0}, "Pat")["draftVersion"]
        except DesignError as failure:
            return failure.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(edit, ["A", "B"])) == {1, "survey_draft_conflict"}
    data = sheet(version=call(READ, {}, "Pat")["draft"]["sourceVersion"])
    for change in ({"csvText": data["csvText"] + "\n"}, {"filename": "alt.csv"}, {"sourceVersion": "bad"},
                   {"mapping": data["mapping"] | {"unit": "X"}}, {"siteSurvey": {"ambientC": 0}}):
        with pytest.raises(DesignError) as altered:
            call(COMMIT, data | {"draftVersion": 1} | change, "Pat")
        assert altered.value.code == "survey_draft_conflict"
    with pytest.raises(DesignError) as other:
        call(COMMIT, data | {"draftVersion": 1}, "Lee")
    assert other.value.code == "survey_draft_conflict"
    call("save_design_workspace", {"expectedRevision": 0, "design": {"name": "Changed"}}, "Lee")
    assert call(READ, {}, "Pat")["headRevision"] == 1
    for expected in (0, 1):
        with pytest.raises(DesignError) as stale:
            call(COMMIT, data | {"draftVersion": 1, "expectedRevision": expected}, "Pat")
        assert stale.value.details == {"actualDraftVersion": 1, "actualRevision": 1}
    fresh = data | {"expectedRevision": 1}
    assert call(SAVE, fresh | {"expectedDraftVersion": 1}, "Pat")["draftVersion"] == 2
    request = fresh | {"draftVersion": 2}
    saved = call(COMMIT, request, "Pat")
    assert saved["revision"] == 2 and len(saved["surveyImports"]) == 1
    assert call(COMMIT, request, "Pat") == saved
    assert call(READ, {}, "Pat") == {"projectId": "design", "draftVersion": 3, "hasDraft": False,
                                     "baseRevision": None, "headRevision": 2, "draft": None}
    call(SAVE, fresh | {"expectedDraftVersion": 3, "expectedRevision": 2}, "Pat")
    with pytest.raises(DesignError, match="nháp"):
        call(COMMIT, request, "Pat")
    assert call(READ, {}, "Pat")["draftVersion"] == 4


def test_invalid_or_failed_commit_preserves_raw_draft_and_no_new_revision(tmp_path):
    db = tmp_path / "design.db"
    call = DesignWorkspace(db).dispatch
    bad = sheet("kg")
    call(SAVE, bad | {"expectedDraftVersion": 0}, "Pat")
    with pytest.raises(DesignError) as invalid:
        call(COMMIT, bad | {"draftVersion": 1}, "Pat")
    assert invalid.value.code == "invalid_survey"
    assert call(READ, {}, "Pat")["draft"]["csvText"] == bad["csvText"]
    data = sheet()
    call(SAVE, data | {"expectedDraftVersion": 1}, "Pat")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TRIGGER simulate_disk_failure BEFORE UPDATE ON design_survey_draft "
                     "WHEN NEW.sheet_json IS NULL BEGIN SELECT RAISE(ABORT, 'test commit failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="test commit failure"):
        call(COMMIT, data | {"draftVersion": 2}, "Pat")
    assert call("get_design_workspace", {})["revision"] == 0
    assert call(READ, {}, "Pat")["draftVersion"] == 2
    with pytest.raises(DesignError) as too_big:
        call(SAVE, data | {"expectedDraftVersion": 2, "csvText": "ấ" * 400000}, "Pat")
    assert too_big.value.code == "invalid_survey" and call(READ, {}, "Pat")["draftVersion"] == 2
    # Ordinary import is independent of a private draft and never discards it.
    without_binding = call(COMMIT, data, "Pat")
    assert without_binding["revision"] == 1 and call(READ, {}, "Pat")["hasDraft"]


def test_consuming_duplicate_import_retries_without_creating_another_design_revision(tmp_path):
    call = DesignWorkspace(tmp_path / "design.db").dispatch
    saved = call(COMMIT, sheet(), "Pat")
    data = sheet() | {"expectedRevision": 1}
    call(SAVE, data | {"expectedDraftVersion": 0}, "Pat")
    request = data | {"draftVersion": 1}
    assert call(COMMIT, request, "Pat") == saved
    assert call(COMMIT, request, "Pat") == saved
    assert not call(READ, {}, "Pat")["hasDraft"]


def test_corrected_cell_keeps_source_and_edited_hash_on_resume_and_commit(tmp_path):
    from hashlib import sha256

    store = DesignWorkspace(tmp_path / "sheet.db")
    original = sheet("kg")
    corrected = sheet("cm") | {"originalCsvText": original["csvText"]}
    store.dispatch(SAVE, corrected | {"expectedDraftVersion": 0}, "Pat")
    reopened = store.dispatch(READ, {}, "Pat")["draft"]
    assert reopened["originalCsvText"] == original["csvText"] and reopened["csvText"] == corrected["csvText"]
    with pytest.raises(DesignError) as mismatch:
        store.dispatch(COMMIT, corrected | {"originalCsvText": "different", "draftVersion": 1}, "Pat")
    assert mismatch.value.code == "survey_draft_conflict"
    result = store.dispatch(COMMIT, corrected | {"draftVersion": 1}, "Pat")
    receipt, = result["surveyImports"]
    assert receipt["originalSha256"] == sha256(original["csvText"].encode()).hexdigest()
    assert receipt["sha256"] == sha256(corrected["csvText"].encode()).hexdigest()
    assert store.dispatch(COMMIT, corrected | {"draftVersion": 1}, "Pat") == result
    assert result["revision"] == 1 and store.dispatch(READ, {}, "Pat")["draft"] is None
