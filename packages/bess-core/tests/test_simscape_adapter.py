import json
from pathlib import Path

import pytest

from bess_core.integrations.simscape import result
from bess_core.models import DesignError

FIXTURE = Path(__file__).resolve().parents[3] / "fixtures/simulation/simscape-thermal.json"


def test_simscape_normalizes_units_and_flags_missing_experiment():
    data = json.loads(FIXTURE.read_bytes())
    ambient = data["ambientK"]
    rows = [[i, ambient, ambient, ambient] for i in range(data["durationS"] + 1)]
    output = result(data, rows, {"version": "R2026b"})
    assert output.solver == "simscape"
    assert [cell.id for cell in output.thermal_cells] == [series.id for series in output.series]
    assert output.series[0].points[0] == pytest.approx([0, 25])
    assert [check.status for check in output.checks] == ["fail", "fail", "insufficient"]
    rows[4][0] = 7
    with pytest.raises(DesignError, match="lưới thời gian"):
        result(data, rows, {"version": "R2026b"})


@pytest.mark.parametrize(("status", "stdout", "expected"), [
    (1, b"License checkout failed", False),
    (0, b"", False),
    (0, b"BESS_THERMAL_RUNTIME_READY\n", True),
])
def test_thermal_capability_requires_a_successful_toolbox_probe(monkeypatch, tmp_path, status, stdout, expected):
    import subprocess
    from bess_core.integrations import simscape
    from bess_core.server import workspace_solver

    exe = tmp_path / "matlab"
    monkeypatch.setattr(simscape, "matlab_executable", lambda: exe)

    def run(args, **options):
        assert args[0] == str(exe) and args[-2] == "-batch" and options["timeout"] > 0
        assert "batteryModule(" in args[-1] and "load_system('fl_lib')" in args[-1]
        return subprocess.CompletedProcess(args, status, stdout=stdout)

    monkeypatch.setattr(simscape.subprocess, "run", run)
    cases = workspace_solver.available_cases(("illustrative", "simscape", "import"))
    assert ("simscape" in cases) == expected
    assert {"illustrative", "import"} <= set(cases)
