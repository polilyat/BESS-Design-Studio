import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

from bess_core.pybamm_worker import BatteryFixture, run_case


FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "simulation" / "pybamm.json"


def test_real_spme_lumped_cell_fixture():
    if find_spec("pybamm") is None:
        pytest.skip("requires the battery dependency group")
    fixture = BatteryFixture.model_validate_json(FIXTURE.read_bytes())
    result = run_case(fixture)
    assert result["solverVersion"] == "26.10.1.1"
    assert result["fixtureId"] == fixture.fixtureId
    checks = {check["id"]: check["status"] for check in result["checks"]}
    assert checks == {
        "battery.discharge-charge-balance": "pass",
        "battery.thermal-balance": "pass",
        "battery.refinement": "pass",
        "battery.measured-data": "insufficient",
    }
    metrics = {metric["label"]: metric["value"] for metric in result["metrics"]}
    assert metrics["Dung lượng đã xả"] == pytest.approx(1.25, abs=1e-6)
    series = {item["id"]: item["points"] for item in result["series"]}
    assert len(series["voltage"]) <= 300
    assert series["voltage"][-1][0] == 900
    assert series["voltage"][-1][1] == pytest.approx(3.775, abs=0.01)
    assert series["temperature"][0][1] == pytest.approx(298.15, abs=0.001)
    assert metrics["Nhiệt độ cực đại"] == pytest.approx(307.192, abs=0.1)
    json.dumps(result, allow_nan=False)


def test_worker_rejects_bad_fixture_before_importing_solver(tmp_path):
    malformed = tmp_path / "invalid.json"
    fixture = json.loads(FIXTURE.read_bytes())
    fixture["currentA"] = -5.0
    malformed.write_text(json.dumps(fixture), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "bess_core.pybamm_worker", "--fixture", str(malformed)],
        capture_output=True, encoding="utf-8", timeout=10,
    )
    assert run.returncode == 1
    assert not run.stdout
    assert "currentA" in run.stderr
