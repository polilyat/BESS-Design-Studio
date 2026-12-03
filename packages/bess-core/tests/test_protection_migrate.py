import sqlite3
from contextlib import closing

import pytest

from bess_core.storage.design_workspace import DesignWorkspace
from bess_core.storage.migrate import migrate
from bess_core.storage.solver_jobs import SolverJobs
from test_c1_migrate import legacy_study, preview
from test_design_protection import inputs
from test_design_survey_draft import sheet
from test_postgres_engineering import project_database
from test_workspace_solver_jobs import request, wait


def absent(project):
    with closing(project.connect()) as conn:
        return conn.execute("SELECT to_regnamespace(?) IS NULL", (project.schema,)).fetchone()[0]


def test_versioned_receipts_survive_import_and_repeat(legacy_study, project_database, monkeypatch, capsys):
    dst = project_database()
    owner = str(dst.project_id)
    before = preview(legacy_study, monkeypatch, capsys)
    local = DesignWorkspace(legacy_study, owner).dispatch
    assert preview(legacy_study, monkeypatch, capsys) == before
    first = local("save_design_protection", {"expectedRevision": 0, "study": inputs()})
    head = local("get_design_workspace", {})
    revision = local("save_design_workspace", {"expectedRevision": 0, "design": head["design"] | {"name": "Revision 1"}})
    second = local("save_design_protection", {"expectedRevision": revision["revision"], "study": inputs() | {"requiredMargin": 180}})
    expected = preview(legacy_study, monkeypatch, capsys)
    assert expected["counts"]["design_protection_receipt"] == 2 and expected["digest"] != before["digest"]

    other = project_database()
    with pytest.raises(ValueError, match=f"belongs to project {owner}"):
        migrate(legacy_study, other)
    assert absent(other)

    assert migrate(legacy_study, dst) == {**expected, "state": "imported"}
    assert migrate(legacy_study, dst) == {**expected, "state": "already_imported"}
    restored = DesignWorkspace(dst).dispatch
    assert local("list_design_protection", {}) == restored("list_design_protection", {})
    for record in (first, second):
        assert restored("get_design_protection", {"receiptId": record["receiptId"]}, role="viewer") == record
    local("save_design_protection", {"expectedRevision": revision["revision"], "study": inputs() | {"requiredMargin": 181}})
    with pytest.raises(ValueError, match="different engineering snapshot"):
        migrate(legacy_study, dst)
    assert len(restored("list_design_protection", {})) == 2


def test_bad_or_occupied_receipts_fail_without_publishing_a_migration(legacy_study, project_database):
    destination = project_database()
    owner = str(destination.project_id)
    call = DesignWorkspace(destination).dispatch
    body = {"expectedRevision": 0, "study": inputs()}
    existing = call("save_design_protection", body)
    with pytest.raises(ValueError, match="already contains"):
        migrate(legacy_study, destination)
    assert call("get_design_protection", {"receiptId": existing["receiptId"]}) == existing
    with closing(destination.connect()) as conn:
        assert conn.execute("SELECT to_regclass(current_schema() || '.legacy_migration')").fetchone() == (None,)
    DesignWorkspace(legacy_study, owner).dispatch("save_design_protection", body)
    with closing(sqlite3.connect(legacy_study)) as db, db:
        db.execute("UPDATE design_protection_receipt SET record_json='{}'")
    fresh = project_database()
    with pytest.raises(ValueError, match="Invalid protection receipt"):
        migrate(legacy_study, fresh)
    assert absent(fresh)


@pytest.mark.parametrize("table", ["workspace_solver_job", "design_survey_draft"])
def test_private_local_state_is_disclosed_in_preview_and_prevents_import(legacy_study, project_database, monkeypatch, capsys, table):
    destination = project_database()
    owner = str(destination.project_id)
    blank = preview(legacy_study, monkeypatch, capsys)
    workspace = DesignWorkspace(legacy_study, owner)
    jobs = SolverJobs(legacy_study, owner, None)
    assert preview(legacy_study, monkeypatch, capsys) == blank
    if table == "design_survey_draft":
        workspace.dispatch("save_design_survey_draft", sheet() | {"expectedDraftVersion": 0}, "local-editor")
    else:
        started = jobs.dispatch("start_solver_job", request(), "local-editor", "editor")
        assert wait(workspace.dispatch, started)["state"] == "succeeded"
    current = preview(legacy_study, monkeypatch, capsys)
    assert current["counts"][table] == 1 and current["digest"] != blank["digest"]
    assert table in current["blockers"]
    with pytest.raises(ValueError, match=f"actor-bound engineering data.*{table}"):
        migrate(legacy_study, destination)
    assert absent(destination)
