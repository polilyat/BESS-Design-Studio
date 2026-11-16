import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event
from uuid import uuid4

import pytest

from bess_core import research, site_rules
from bess_core.cad import Cad, LoadStepFixture, ReadCad
from bess_core.mechanical import Mechanical
from bess_core.models import ApplyParams, DesignError, Fixture
from bess_core.repository import Repository
from bess_core.simulations import Simulations
from bess_core.storage.migrate import migrate
from bess_core.storage.postgres import ProjectDatabase
from test_core import DETOUR, FIXTURES, FROM, TO, reroute
from test_site_rules import SITE, SOURCE, approve, bind, dossier_params, rule_params


@pytest.fixture
def project_database():
    dsn = os.environ.get("BESS_TEST_POSTGRES_DSN") or os.environ.get("BESS_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set BESS_TEST_POSTGRES_DSN to an isolated PostgreSQL test database")
    import psycopg
    from psycopg import sql

    created = []

    def create():
        database = ProjectDatabase(dsn, uuid4())
        created.append(database.schema)
        return database

    yield create
    with psycopg.connect(dsn, autocommit=True) as conn:
        for schema in created:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))


def services(db):
    dossiers = research.Research(db, [])
    rules = site_rules.SiteRules(db)
    seed = Fixture.model_validate_json((FIXTURES / "40hc.json").read_bytes())
    repo = Repository(db, seed, rules)
    cad = Cad(db, FIXTURES, Mechanical(FIXTURES / "40hc-mechanical.json"))
    return dossiers, rules, repo, cad, Simulations(db, FIXTURES)


def test_concurrent_revisions_preserve_receipts_and_project_separation(project_database):
    db = project_database()
    _, _, repo, _, _ = services(db)
    initial = repo.get_study().model_dump(by_alias=True)
    other = services(project_database())[2]
    barrier = Barrier(2)

    def apply(request_id, path):
        barrier.wait(timeout=5)
        try:
            return repo.apply(ApplyParams.model_validate(reroute(initial, path, request_id)))[0]
        except DesignError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(apply, "first", DETOUR)
        second = executor.submit(apply, "second", [FROM, TO])
        results = {first.result(timeout=15), second.result(timeout=15)}
    active = repo.get_study()
    assert results == {"revision_conflict", active.revision_id}
    assert active.revision_number == 1
    assert other.get_study().revision_number == 0
    assert other.get_study().revision_id != initial["revisionId"]
    with closing(db.connect()) as conn:
        query = conn.execute("SELECT outcome FROM audit ORDER BY sequence")
        assert list(query) == [("applied",), ("revision_conflict",)]


def test_live_research_is_not_interrupted_and_request_replays(project_database, monkeypatch):
    db = project_database()
    service = research.Research(db, [])
    entered, release = Event(), Event()
    calls = []

    def collect(*_):
        calls.append(1)
        entered.set()
        assert release.wait(10)
        return {"sources": [SOURCE], "queries": [], "warnings": []}

    monkeypatch.setattr(research, "collect_sources", collect)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(service.run_now, SITE, request_id="run-1")
        try:
            assert entered.wait(10)
            reopened = research.Research(db, [])
            assert reopened.list()[0]["status"] == "running"
            assert reopened.run_now(SITE, request_id="run-1")["status"] == "running"
        finally:
            release.set()
        dossier = future.result(timeout=10)
    assert dossier["status"] == "reviewable"
    assert reopened.run_now(SITE, request_id="run-1") == dossier
    assert calls == [1]
    with pytest.raises(DesignError) as exc:
        reopened.run_now({**SITE, "country": "Italy"}, request_id="run-1")
    assert exc.value.code == "request_conflict"


def test_legacy_import_preserves_review_constraints_cad_and_evidence(project_database, tmp_path, monkeypatch):
    legacy = tmp_path / "cáp 40HC.sqlite3"
    dossiers, rules, repo, cad, simulations = services(legacy)
    old = repo.get_study().model_dump(by_alias=True)
    command = ApplyParams.model_validate(reroute(old, DETOUR, "saved-route"))
    applied_id, _ = repo.apply(command)
    monkeypatch.setattr(research, "collect_sources", lambda *_: {"sources": [SOURCE], "queries": [], "warnings": []})
    dossier = dossiers.run_now(SITE, request_id="source-review")
    approved = dossiers.apply(dossier_params(approve(dossiers, dossier)))
    context = bind(rules, approved)
    rules.set_enabled({**rule_params(context), "enabled": True})
    before = repo.get_study()
    read = {"expectedRevisionId": before.revision_id}
    cad_before = cad.change(before, LoadStepFixture.model_validate({**read, "expectedCadVersion": 0}))
    assert cad_before["issues"][0]["verdict"] == "fail"
    run = {"solver": "pybamm", "id": "reference-run", "studyRevisionId": applied_id, "state": "failed",
           "startedAt": "2026-11-13T00:00:00+00:00", "finishedAt": "2026-11-13T00:01:00+00:00", "error": "fixture"}
    simulations.record_result(run)
    with sqlite3.connect(legacy) as conn:
        conn.execute("CREATE TABLE credentials (secret TEXT NOT NULL)")
        conn.execute("INSERT INTO credentials VALUES ('never import')")

    db = project_database()
    imported = migrate(legacy, db)
    assert imported["state"] == "imported"
    assert imported["counts"]["cad_asset"] == 2
    assert migrate(legacy, db) == {**imported, "state": "already_imported"}
    target_dossiers, _, target_repo, target_cad, target_sim = services(db)
    assert target_dossiers.run_now(SITE, request_id="source-review") == approved
    assert target_repo.get_study() == before
    assert target_repo.get_revision(old["revisionId"]).revision_number == 0
    assert target_repo.get_revision(applied_id) == before
    assert target_repo.apply(command) == (applied_id, before)
    assert target_cad.get(before, ReadCad.model_validate(read)) == cad_before
    assert target_sim.status() == [run]
    older = {**run, "id": "older-result", "startedAt": "2026-11-12T00:00:00+00:00"}
    assert target_sim.record_result(older) == older
    assert target_sim.status() == [run]
    assert target_sim.list_results() == [run, older]
    assert target_sim.get_result(older["id"]) == older
    with closing(db.connect()) as conn:
        assert conn.execute("SELECT to_regclass(current_schema() || '.credentials')").fetchone() == (None,)
    newer = ApplyParams.model_validate(reroute(before.model_dump(by_alias=True), [FROM, TO], "new-route"))
    assert target_repo.apply(newer)[1].revision_number == 2
    with closing(db.connect()) as conn:
        assert list(conn.execute("SELECT sequence FROM audit ORDER BY sequence")) == [(1,), (2,)]
    repo.apply(newer)
    with pytest.raises(ValueError, match="different engineering snapshot"):
        migrate(legacy, db)
    seeded = project_database()
    services(seeded)
    with pytest.raises(ValueError, match="already contains engineering data"):
        migrate(legacy, seeded)
