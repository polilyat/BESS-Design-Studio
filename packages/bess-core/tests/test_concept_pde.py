import os
from pathlib import Path

import pytest

from bess_core.integrations.concept_pde import compile_case, execute, verify
from bess_core.models import DesignError, Part


def block():
    return Part.model_validate({"id": "test-part", "label": "Khối thử", "kind": "panel", "position": [0, 0, 0],
        "size": [.12, .03, .03], "componentVersion": "b" * 64,
        "cad": {"base": {"shape": "box", "offset": [0, 0, 0], "size": [.12, .03, .03]},
                "material": "Chất liệu giải tích", "source": "test-input"}})


def thermal():
    return {"analysis": "thermalSteady", "axis": "x", "material": {"sourceId": "test-input", "conductivityWmK": 10},
            "load": {"sourceId": "test-input", "fixedTemperatureK": 300, "loadedTemperatureK": 320}}


def structural():
    return {"analysis": "structuralStatic", "axis": "x",
            "material": {"sourceId": "test-input", "youngsModulusPa": 70e9, "poissonRatio": 0.3},
            "load": {"sourceId": "test-input", "pressurePa": 1e6}}


def test_pde_receipt_binds_hash_and_independently_checks_heat_flow():
    case = compile_case(block(), "r1", "a" * 64, thermal())
    assert case["inputSha256"] != compile_case(block(), "r2", "a" * 64, thermal())["inputSha256"]
    mesh = {"minTemperatureK": 300, "maxTemperatureK": 320, "midTemperatureK": 310,
            "fixedFaceHeatW": 1.5, "loadedFaceHeatW": -1.5}
    runtime = {"inputSha256": case["inputSha256"], "version": "test", "fixedFace": 1, "loadedFace": 2,
               "meshes": [dict(mesh, nodes=25), dict(mesh, nodes=50)]}
    report = verify(case, runtime)
    assert [item["status"] for item in report["checks"]] == ["pass", "insufficient", "pass"]
    with pytest.raises(DesignError):
        verify({**case, "sizeM": [3, 3, 3]}, runtime)
    with pytest.raises(DesignError):
        verify(case, {**runtime, "inputSha256": "b" * 64})
    report = verify(case, {**runtime, "meshes": [*runtime["meshes"][:1], dict(mesh, nodes=50, loadedFaceHeatW=0)]})
    assert report["checks"][0]["status"] == "fail"


@pytest.mark.skipif(not os.environ.get("BESS_RUN_MATLAB"), reason="requires licensed MATLAB PDE Toolbox")
@pytest.mark.parametrize("request_factory", (thermal, structural))
def test_real_matlab_on_analytic_cuboid(request_factory, tmp_path):
    case = compile_case(block(), "r1", "a" * 64, request_factory())
    fixtures = Path(__file__).resolve().parents[3] / "fixtures"
    report = execute(fixtures, case, tmp_path)
    metrics = {metric["unit"]: metric["value"] for metric in report["metrics"]}
    if request_factory == thermal:
        assert metrics["W"] == pytest.approx(1.5, rel=.01)
        assert report["checks"][0]["status"] == "pass"
    else:
        assert metrics["m"] == pytest.approx(1e6 * .12 / 70e9, rel=.05)
        assert metrics["N"] == pytest.approx(900, rel=.1)
        assert report["checks"][0]["status"] == "pass"
    assert report["checks"][-1]["status"] == "pass"
