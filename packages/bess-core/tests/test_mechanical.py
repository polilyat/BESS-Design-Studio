import json
from pathlib import Path

import pytest

from bess_core.checks import evaluate
from bess_core.mechanical import Mechanical
from bess_core.models import DesignError, Fixture, Issue


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"
PROFILE = FIXTURES / "40hc-mechanical.json"


@pytest.fixture
def snapshot():
    design = Fixture.model_validate_json((FIXTURES / "40hc.json").read_bytes())
    return evaluate(design, "mechanical-test", 0)


def test_40hc_illustrative_maintenance_and_installation(snapshot):
    evaluator = Mechanical(PROFILE)
    default = evaluator.evaluate(snapshot)
    assert default["scenarioId"] == "rack-first"
    assert default["issues"] == []
    assert [step["state"] for step in default["installation"]] == ["ready", "ready", "ready"]
    assert "rack-04-pack-07" in default["initialPartIds"]
    assert "rack-05-pack-07" not in default["installation"][0]["presentPartIds"]
    assert "rack-05-pack-07" in default["installation"][1]["presentPartIds"]
    assert {row["code"]: row["quantity"] for row in default["bom"]} == {
        "ENV-40HC": 1, "RACK-7": 5, "PACK-DEMO": 35, "AUX-01": 1, "PCS-EXT": 1,
    }
    top = default["drawing"]["views"][0]
    shell = next(rect for rect in top["parts"] if rect["partId"] == "container-40hc")
    assert (top["horizontalAxis"], top["verticalAxis"]) == ("x", "z")
    assert (shell["x"], shell["width"], shell["height"]) == pytest.approx((-6.016, 12.032, 2.352))

    result = evaluator.evaluate(snapshot, {"scenarioId": "pcs-first"})
    assert [step["state"] for step in result["installation"]] == ["ready", "blocked", "waiting"]
    blocked = result["installation"][1]
    assert blocked["obstacleIds"] == ["pcs-01"]
    assert blocked["stopAt"] == pytest.approx([7.675, 1.1, 0.73])
    assert "pcs-01" in blocked["presentPartIds"]
    assert "rack-05" not in result["installation"][2]["presentPartIds"]
    assert blocked["swept"][0]["max"][0] == pytest.approx(8.95)
    problem = Issue.model_validate(result["issues"][0])
    assert problem.rule_id == "mechanical.installation-collision"
    assert problem.entity_id == "rack-05"
    assert problem.mechanical.feature_id == "insert-rack-05"

    result = evaluator.evaluate(snapshot, {"scenarioId": "service-conflict"})
    problem = Issue.model_validate(result["issues"][0])
    assert problem.rule_id == "mechanical.maintenance-overlap"
    assert problem.entity_id == "aux-01"
    assert problem.mechanical.obstacle_ids == ["pcs-01"]
    assert len(result["issues"]) == 1


def test_installation_reorder_is_preview_and_waits_for_prerequisite(tmp_path, snapshot):
    fixture = json.loads(PROFILE.read_bytes())
    fixture["scenarios"][0]["steps"][1]["requires"] = ["insert-rack-05"]
    custom = tmp_path / "fixture.json"
    custom.write_text(json.dumps(fixture), encoding="utf-8")
    evaluator = Mechanical(custom)
    result = evaluator.evaluate(snapshot, {"installationOrder": ["install-aux", "insert-rack-05", "install-pcs"]})
    assert [step["state"] for step in result["installation"]] == ["waiting"] * 3
    assert result["installation"][0]["missingStepIds"] == ["insert-rack-05"]
    assert [issue["ruleId"] for issue in result["issues"]] == ["mechanical.installation-prerequisite"]
    assert result["revisionId"] == snapshot.revision_id
    assert evaluator.evaluate(snapshot)["issues"] == []
    with pytest.raises(DesignError) as error:
        evaluator.evaluate(snapshot, {"installationOrder": ["install-aux", "install-aux", "install-pcs"]})
    assert error.value.code == "invalid_installation_order"


@pytest.mark.parametrize("invalid", ["cycle", "diagonal"])
def test_fixture_rejects_unsupported_motion_or_cycle(tmp_path, invalid):
    fixture = json.loads(PROFILE.read_bytes())
    rack, aux, _ = fixture["scenarios"][0]["steps"]
    if invalid == "cycle":
        rack["requires"] = [aux["id"]]
        aux["requires"] = [rack["id"]]
    else:
        rack["waypoints"][0][2] += 1
    custom = tmp_path / "fixture.json"
    custom.write_text(json.dumps(fixture), encoding="utf-8")
    with pytest.raises(ValueError):
        Mechanical(custom)
