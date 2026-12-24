import hashlib
import json
from pathlib import Path
import shutil

import pytest

from bess_core.integrations import portable_solver
from bess_core.models import DesignError


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"
EXPECTED = {
    "scipy-thermal": ("Công suất nhiệt qua mặt đặt nhiệt độ", 1.5, "W", "pde.analytic"),
    "scipy-structural": ("Phản lực dọc trục ở mặt ngàm", 900, "N", "pde.reaction"),
    "scipy-coldplate": ("Cell gia nhiệt", 25.272687, "°C", "balance"),
    "scipy-3cell": ("Cell gia nhiệt", 34.399981, "°C", "ordering"),
    "scipy-64s1p": ("Điện áp nhỏ nhất", 209.198318, "V", "charge"),
    "ngspice-3s2p": ("Tổng nhiệt Joule", 7.2, "J", "topology"),
    "ngspice-4s2p": ("Tổng nhiệt Joule", 96, "J", "topology"),
    "pybamm-2s1p": ("Điện áp pack cuối", 7.819295, "V", "series"),
    "ngspice-openfoam": ("Nhiệt độ khí ra", 26.259393, "°C", "transfer"),
}


@pytest.mark.parametrize("case_id", EXPECTED)
def test_registered_reference_through_child(case_id):
    pytest.importorskip("scipy")
    if case_id == "pybamm-2s1p":
        pytest.importorskip("pybamm")
    if case_id.startswith("ngspice") and not shutil.which("ngspice"):
        pytest.skip("Requires the ngspice CLI")
    if case_id == "ngspice-openfoam" and not all(shutil.which(program) for program in (
        "blockMesh", "checkMesh", "buoyantBoussinesqSimpleFoam", "postProcess"
    )):
        pytest.skip("Requires the native OpenFOAM Boussinesq solver")
    receipt = portable_solver.execute(case_id, FIXTURES, lambda: False, 90)
    result = receipt["result"]
    assert len(bytes.fromhex(receipt["inputSha256"])) == hashlib.sha256().digest_size
    assert result["fixtureId"] == case_id
    assert result["solver"] == portable_solver.CASES[case_id][0]
    label, value, unit, verified = EXPECTED[case_id]
    metric = next(m for m in result["metrics"] if m["label"] == label)
    assert metric["value"] == pytest.approx(value, rel=1e-5)
    assert metric["unit"] == unit
    assert {c["id"]: c["status"] for c in result["checks"]}[verified] == "pass"
    assert all(check["status"] != "fail" for check in result["checks"])
    assert all(2 <= len(curve["points"]) <= 300 for curve in result["series"])
    assert all(source["url"].startswith("https://") for source in result["provenance"])
    if case_id in {"ngspice-3s2p", "ngspice-4s2p"}:
        import scipy
        assert f"SciPy {scipy.__version__}" in result["solverVersion"]
        assert any("scipy.integrate.solve_ivp" in row["url"] for row in result["provenance"])


def test_pins_reject_modified_input_before_solver_launch(tmp_path):
    p = tmp_path / "simulation" / "simscape-thermal.json"
    p.parent.mkdir()
    source = json.loads((FIXTURES / "simulation" / p.name).read_bytes())
    p.write_text(json.dumps(source | {"heatW": source["heatW"] + 1}))
    with pytest.raises(DesignError) as exc:
        portable_solver.execute("scipy-3cell", tmp_path, lambda: False, 30)
    assert exc.value.code == "invalid_case"


def test_cancel_stops_live_child_and_timeout(tmp_path, monkeypatch):
    # A clean temporary root also detects leaked run folders (including CFD meshes created by descendants).
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    probes = 0

    def cancel_after_spawn():
        nonlocal probes
        probes += 1
        return probes >= 2

    for cancel, budget, code in [(cancel_after_spawn, 30, "solver_cancelled"), (lambda: False, 0.001, "solver_timeout")]:
        with pytest.raises(DesignError) as exc:
            portable_solver.execute("scipy-coldplate", FIXTURES, cancel, budget)
        assert exc.value.code == code
    assert list(tmp_path.iterdir()) == []


def test_only_registered_cases_have_an_execution_path(tmp_path):
    with pytest.raises(DesignError) as exc:
        portable_solver.execute("../scipy-3cell", tmp_path, lambda: False, 30)
    assert exc.value.code == "invalid_params"


@pytest.mark.skipif(shutil.which("ngspice") is None, reason="ngspice CLI required")
def test_ngspice_isolates_netlist_and_output_from_launcher_working_directory(monkeypatch, tmp_path):
    from bess_core.integrations.portable_electric import circuit

    monkeypatch.chdir(tmp_path)
    for name in ("reference.cir", "values.dat"):
        (tmp_path / name).write_text("existing application file")
    fixture = json.loads((FIXTURES / "simulation/portable/ngspice-3s2p.json").read_bytes())
    _, voltage, _, power = circuit(fixture)
    assert voltage == pytest.approx(10.32) and power.sum() == pytest.approx(0.72)
    for name in ("reference.cir", "values.dat"):
        assert (tmp_path / name).read_text() == "existing application file"
