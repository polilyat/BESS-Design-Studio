import json
import sqlite3
from pathlib import Path
from threading import Event
from time import monotonic, sleep

from bess_core.rpc import Rpc
from bess_core.simulations import Simulations, SolverResult


def test_simulation_runs_asynchronously_and_preserves_revision(tmp_path, monkeypatch):
    fixtures = Path(__file__).resolve().parents[3] / "fixtures"
    db = tmp_path / "fixture.sqlite"
    rpc = Rpc(db, fixtures)
    release = Event()

    def fake_worker(solver):
        assert release.wait(5)
        return SolverResult.model_validate({
            "solver": solver,
            "solverVersion": "smoke",
            "fixtureId": "synthetic-test",
            "provenance": [{"title": "Test fixture", "url": "https://example.org/test"}],
            "metrics": [{"label": "Value", "value": 1.0, "unit": "K"}],
            "checks": [{"id": "data", "label": "Data", "status": "insufficient", "detail": "Test"}],
            "series": [{"id": "plot", "label": "plot", "xUnit": "s", "yUnit": "K",
                        "points": [[0, 1], [1, 2]]}],
        }), "0" * 64

    monkeypatch.setattr(rpc.simulations, "_execute", fake_worker)

    def call(method, params=None):
        return rpc.respond(json.dumps({"id": 1, "method": method, "params": params or {}}))

    assert call("start_simulation", {"solver": "other"})["error"]["code"] == "invalid_params"
    before = call("get_study")["result"]
    run = call("start_simulation", {"solver": "pybamm"})["result"]
    assert run["studyRevisionId"] == before["revisionId"]
    assert run["state"] == "running"
    assert call("start_simulation", {"solver": "pybamm"})["result"]["id"] == run["id"]
    assert call("get_study")["result"] == before
    release.set()
    deadline = monotonic() + 5
    while (persisted := call("get_simulations")["result"][0])["state"] == "running":
        assert monotonic() < deadline
        sleep(0.01)
    assert persisted["state"] == "completed"
    assert persisted["result"]["checks"][0]["status"] == "insufficient"
    assert Rpc(db, fixtures).simulations.status() == [persisted]


def test_legacy_latest_result_backfills_history_once(tmp_path):
    path = tmp_path / "legacy.sqlite"
    fixtures = Path(__file__).resolve().parents[3] / "fixtures"
    latest = {"id": "legacy-run", "solver": "openfoam", "state": "failed", "error": "unavailable",
              "startedAt": "2026-11-13T00:00:00+00:00", "finishedAt": "2026-11-13T00:01:00+00:00"}
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE simulation_run (solver TEXT PRIMARY KEY, run_json TEXT NOT NULL)")
        conn.execute("INSERT INTO simulation_run VALUES (?, ?)", (latest["solver"], json.dumps(latest)))

    for _ in range(2):
        simulations = Simulations(path, fixtures)
        assert simulations.get_result(latest["id"]) == latest
        assert simulations.list_results() == [latest]
