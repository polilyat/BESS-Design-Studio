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
