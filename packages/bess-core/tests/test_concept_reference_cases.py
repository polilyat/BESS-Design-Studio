import pytest

from bess_core.control_design import control_artifacts
from bess_core.integrations import concept_controls, concept_thermal_reference
from bess_core.models import DesignError


def test_registered_controls_receipt_requires_all_expected_states():
    case = {"controllerSha256": concept_controls.controller_digest()}
    data = {"version": "MATLAB", "scans": [list(row["expected"].values()) for row in control_artifacts()["scenarios"]]}
    assert concept_controls.verify(case, data)["checks"][0]["status"] == "pass"
    data["scans"][1][1] = True
    with pytest.raises(DesignError):
        concept_controls.verify(case, data)


def test_thermal_energy_check_rejects_missing_heat():
    case = {"capacities": [4000, 4000, 2500], "conductances": [.05, 1.8, 60]}
    data = {"solverVersion": "MATLAB", "delta": [[0., 0., 0.]] * 121}
    checks = concept_thermal_reference.verify(case, data)["checks"]
    assert [item["status"] for item in checks] == ["fail", "insufficient"]
