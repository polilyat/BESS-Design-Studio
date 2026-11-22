import json
import sqlite3
import sys
from contextlib import closing

import pytest

from bess_core.models import Fixture
from bess_core.repository import Repository
from bess_core.site_rules import SiteRules
from bess_core.storage.c1_review import C1Review
from bess_core.storage.migrate import main, migrate
from test_c1_review import FIXTURES, candidate
from test_postgres_engineering import project_database  # noqa: F401


@pytest.fixture
def legacy_study(tmp_path):
    source = tmp_path / "40HC archive.sqlite3"
    seed = Fixture.model_validate_json((FIXTURES / "40hc.json").read_bytes())
    Repository(source, seed, SiteRules(source))
    return source


def preview(source, monkeypatch, capsys):
    with monkeypatch.context() as isolated:
        isolated.setattr(sys, "argv", ["migrate", "--source", str(source), "--preview"])
        main()
    return json.loads(capsys.readouterr().out)


def test_empty_c1_review_keeps_the_pre_c1_preview_digest(legacy_study, monkeypatch, capsys):
    baseline = preview(legacy_study, monkeypatch, capsys)
    review = C1Review(legacy_study)
    assert preview(legacy_study, monkeypatch, capsys) == baseline
    review.dispatch("save_c1_review", candidate(0))
    populated = preview(legacy_study, monkeypatch, capsys)
    assert populated["counts"] == {**baseline["counts"], "c1_review_revision": 1}
    assert populated["digest"] != baseline["digest"]


def test_c1_migration_preserves_history_and_existing_project_guards(legacy_study, project_database, monkeypatch, capsys):
    old_project = project_database()
    baseline = preview(legacy_study, monkeypatch, capsys)
    assert migrate(legacy_study, old_project) == {**baseline, "state": "imported"}
    source_review = C1Review(legacy_study)
    assert migrate(legacy_study, old_project) == {**baseline, "state": "already_imported"}

    source_review.dispatch("save_c1_review", candidate(0), "designer")
    source_review.dispatch("decide_c1_review", {"expectedRevision": 1, "decision": "hold", "note": "Review note"}, "first-reviewer")
    source_review.dispatch("save_c1_review", candidate(1, p1Y=1820), "designer")
    checked = source_review.dispatch("check_c1_review", {"expectedRevision": 2}, "second-reviewer")
    approved = source_review.dispatch("decide_c1_review", {
        "expectedRevision": 2, "decision": "approve", "note": "Đạt trong phạm vi concept",
    }, "third-reviewer")
    assert approved["checked"] and approved["conceptReady"] and not approved["technicalReady"]
    assert approved["decision"]["checkAt"] == checked["check"]["at"]

    destination = project_database()
    destination_review = C1Review(destination)
    expected = preview(legacy_study, monkeypatch, capsys)
    assert expected["counts"]["c1_review_revision"] == 2
    assert migrate(legacy_study, destination) == {**expected, "state": "imported"}
    assert migrate(legacy_study, destination) == {**expected, "state": "already_imported"}
    assert destination_review.dispatch("get_c1_review", {}) == approved
    with closing(sqlite3.connect(legacy_study)) as original, closing(destination.connect()) as restored:
        query = "SELECT revision, design_json, check_json, decision_json FROM c1_review_revision ORDER BY revision"
        assert list(restored.execute(query)) == list(original.execute(query))

    # Changing only the decision is still a new snapshot. An import receipt must not mask it.
    source_review.dispatch("decide_c1_review", {
        "expectedRevision": 2, "decision": "hold", "note": "Review revised",
        "expectedDecision": {"decision": "approve", "note": "Đạt trong phạm vi concept"},
    }, "third-reviewer")
    newer_preview = preview(legacy_study, monkeypatch, capsys)
    assert newer_preview["counts"] == expected["counts"]
    assert newer_preview["digest"] != expected["digest"]
    for project in (old_project, destination):
        with pytest.raises(ValueError, match="different engineering snapshot"):
            migrate(legacy_study, project)

    occupied = project_database()
    occupied_review = C1Review(occupied)
    existing = occupied_review.dispatch("save_c1_review", candidate(0, p1Y=1900), "other-designer")
    with pytest.raises(ValueError, match="already contains engineering data"):
        migrate(legacy_study, occupied)
    assert occupied_review.dispatch("get_c1_review", {}) == existing
    with closing(occupied.connect()) as conn:
        assert conn.execute("SELECT to_regclass(current_schema() || '.study')").fetchone() == (None,)
    assert destination_review.dispatch("get_c1_review", {}) == approved
