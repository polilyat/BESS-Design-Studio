import pytest

from bess_core.models import Issue
from bess_core.rpc import Rpc
from test_core import FIXTURES, request


@pytest.fixture
def cad_study(tmp_path):
    rpc = Rpc(tmp_path / "study.sqlite3", FIXTURES)
    revision = request(rpc, "get_study")["result"]["revisionId"]
    expected = {"expectedRevisionId": revision, "expectedCadVersion": 0}
    return rpc, expected


def load(rpc, expected, variant):
    state = request(rpc, "load_step_fixture", {**expected, "variant": variant})["result"]
    return {**expected, "expectedCadVersion": state["cadVersion"]}


def test_moving_step_and_service_clearance_use_same_cad_version(cad_study):
    rpc, expected = cad_study
    clash = load(rpc, expected, "clash")
    assert request(rpc, "get_engineering", expected)["error"]["code"] == "cad_version_conflict"
    result = request(rpc, "get_engineering", clash)["result"]
    assert result["cadVersion"] == 1 and result["geometryMode"] == "step"
    assert [step["state"] for step in result["installation"]] == ["ready", "ready", "blocked"]
    pcs = result["installation"][-1]
    assert pcs["obstacleIds"] == ["aux-01"]
    assert pcs["stopAt"] == pytest.approx([6.75, 1.10, 0.73], abs=1e-4)
    assert pcs["stopSegmentIndex"] == 0 and pcs["stopFraction"] == pcs["contact"]["fraction"]
    assert pcs["contact"]["point"][0] == pytest.approx(5.85, abs=1e-4)
    maintenance = next(zone for zone in result["maintenance"] if zone["id"] == "aux-east-clear")
    assert maintenance["overlapM3"] == pytest.approx(0.0136)
    assert maintenance["obstacleIds"] == ["pcs-01"]
    issues = {issue.rule_id: issue for issue in map(Issue.model_validate, result["issues"])}
    assert issues["mechanical.maintenance-overlap"].mechanical.overlap_m3 == pytest.approx(0.0136)
    assert "40hc-pcs-clash.step" in issues["mechanical.installation-collision"].source
    assert "40hc-aux.step" in issues["mechanical.installation-collision"].source
    assert issues["mechanical.installation-collision"].mechanical.geometry == "step"
    assert issues["mechanical.installation-collision"].severity == issues["mechanical.maintenance-overlap"].severity == "error"
    assert "SHA-256" in issues["mechanical.installation-collision"].source

    clear = load(rpc, clash, "clear")
    assert request(rpc, "get_engineering", clash)["error"]["code"] == "cad_version_conflict"
    reopened = Rpc(rpc.repository.path, FIXTURES)
    result = request(reopened, "get_engineering", clear)["result"]
    assert result["cadVersion"] == 2 and result["issues"] == []
    assert [step["state"] for step in result["installation"]] == ["ready", "ready", "ready"]
    assert all(zone["verdict"] == "pass" for zone in result["maintenance"])


def test_rack_with_packs_stops_on_installed_step_and_following_step_waits(cad_study):
    rpc, expected = cad_study
    cad = load(rpc, expected, "clear")
    result = request(rpc, "get_engineering", {**cad, "scenarioId": "pcs-first"})["result"]
    assert [step["state"] for step in result["installation"]] == ["ready", "blocked", "waiting"]
    rack, waiting = result["installation"][1:]
    assert rack["partId"] == "rack-05" and rack["obstacleIds"] == ["pcs-01"]
    assert rack["stopAt"] == pytest.approx([8.20, 1.10, 0.73], abs=1e-4)
    assert rack["contact"]["point"][0] == pytest.approx(7.55, abs=1e-4)
    assert "rack-05-pack-01" not in waiting["presentPartIds"]


def test_uncertain_solves_report_insufficient_and_stop_playback(cad_study, monkeypatch):
    from bess_core import cad_maintenance, cad_motion

    rpc, expected = cad_study
    cad = load(rpc, expected, "clash")

    def fail(*args):
        raise ValueError("solver failed")

    monkeypatch.setattr(cad_motion, "first_contact", fail)
    monkeypatch.setattr(cad_maintenance, "maintenance_intersection", fail)
    result = request(rpc, "get_engineering", {**cad, "scenarioId": "pcs-first"})["result"]
    assert [step["state"] for step in result["installation"]] == ["unverified", "waiting", "waiting"]
    assert "stopAt" not in result["installation"][0]
    assert all(issue["verdict"] == "insufficient" for issue in result["issues"])
    assert {issue["ruleId"] for issue in result["issues"]} == {
        "mechanical.maintenance-unverified", "mechanical.installation-unverified",
    }
