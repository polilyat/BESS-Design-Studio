import math
import os
from pathlib import Path

import pytest

from bess_core.integrations import simscape_module, simscape_pack
from bess_core.models import DesignError
from bess_core.pack_assembly import TOPWELL_ASSEMBLY, TOPWELL_CELL_LABEL, TOPWELL_SOURCE
from bess_core.pack_design import PackRequirements, compile_pack


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def compile_design():
    return compile_pack("study", "Topwell 4S2P", PackRequirements(
        seriesCells=4, parallelCells=2, cellLabel=TOPWELL_CELL_LABEL, cellSizeMm=[21.7, 70.8, 21.7],
        cellShape="cylinder", dimensionSource=TOPWELL_SOURCE, assembly=TOPWELL_ASSEMBLY))


def compile_case(design=None, **changes):
    settings = {"revision_id": "r1", "draft_hash": "a" * 64, "current_a": 4.0,
                "duration_s": 120, "initial_soc": 0.7, "ambient_k": 298.15}
    return simscape_pack.compile_case(FIXTURES, design=design or compile_design(), **(settings | changes))


def test_registered_case_pins_geometry_netlist_and_hashes():
    design = compile_design()
    case = compile_case(design)
    assert case == compile_case()
    assert case["inputSha256"] != compile_case(draft_hash="b" * 64)["inputSha256"]
    assert case["inputSha256"] != compile_case(revision_id="r2")["inputSha256"]
    assert len(case["nets"]) == 5
    assert {net["id"] for net in case["nets"]} == {
        part.cad.net_id for part in design.parts if part.kind == "busbar"
    }
    design.connections[0].to_port_id = "cell-4-1-positive"
    with pytest.raises(DesignError, match="Netlist"):
        compile_case(design)


def test_verifier_checks_kcl_kvl_heat_and_immutable_draft():
    case = compile_case()
    runtime = {"version": "test runtime", "model": simscape_pack.MODEL, "models": 8, "physicalNets": 5}
    runtime.update((key, case[key]) for key in ("revisionId", "draftHash", "inputSha256", "netlistSha256"))
    cell_current = case["currentA"] / 2
    heat = cell_current**2 * case["resistanceOhm"]
    conductance = case["ambientCoefficientWM2K"] * case["thermalGeometry"]["cell-1-1"]["sideAreaM2"]
    thermal_mass = case["cellMassKg"] * case["specificHeatJKgK"]
    traces = [[t, 12.6, 4.0, *([3.15, cell_current, 0.7 - cell_current * t / (3600 * 3),
        case["ambientK"] + heat / conductance * -math.expm1(-conductance * t / thermal_mass)] * 8)]
        for t in range(case["durationS"] + 1)]
    result = simscape_module.verify(FIXTURES, case, traces, runtime)
    assert [check["status"] for check in result["checks"]] == ["pass", "pass", "pass", "insufficient"]
    exchange = simscape_pack.heat_exchange(case, traces)
    assert exchange["draftHash"] == case["draftHash"]
    assert exchange["totalEnergyJ"] == pytest.approx(96)
    with pytest.raises(DesignError, match="bản nháp"):
        simscape_module.verify(FIXTURES, case, traces, runtime | {"draftHash": "b" * 64})
    traces[-1][4] = 1.9
    assert simscape_module.verify(FIXTURES, case, traces, runtime)["checks"][0]["status"] == "fail"


@pytest.mark.skipif(not os.getenv("BESS_TEST_MATLAB"), reason="set BESS_TEST_MATLAB for licensed verification")
def test_matlab_executes_and_exports_locked_design(tmp_path):
    case = compile_case()
    run = simscape_module.execute(FIXTURES, case, tmp_path)
    assert run["runtime"]["draftHash"] == case["draftHash"]
    assert [check["status"] for check in run["result"]["checks"]] == ["pass", "pass", "pass", "insufficient"]
    assert simscape_pack.heat_exchange(case, run["traces"])["totalEnergyJ"] == pytest.approx(96, abs=0.01)
    assert Path(run["artifactPath"]).is_file()
