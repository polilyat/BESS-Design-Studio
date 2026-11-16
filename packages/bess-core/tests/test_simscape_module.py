import math
from pathlib import Path

import pytest

from bess_core.integrations.simscape_module import BREAKER_BLOCK, MODULE_BLOCK, compile_case, verify
from bess_core.models import DesignError

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def compile_reference(**changes):
    settings = dict(revision_id="r1", current_a=1.5, duration_s=120, initial_soc=0.8, ambient_k=298.15)
    return compile_case(FIXTURES, **(settings | changes))


def test_compile_case_freezes_inputs_and_cell_positions():
    manifest = compile_reference()
    assert manifest == compile_reference()
    assert manifest["inputSha256"] != compile_reference(current_a=1.51)["inputSha256"]
    assert manifest["inputSha256"] != compile_reference(revision_id="r2")["inputSha256"]
    assert [(cell["id"], cell["position"][0]) for cell in manifest["cells"]] == [
        ("cell-1", -0.0125), ("cell-2", 0.0125)
    ]
    assert all(r > 0 for r in manifest["resistanceOhm"])
    with pytest.raises(DesignError, match="SOC cuối"):
        compile_reference(initial_soc=0.21, current_a=5, duration_s=120)


def test_verifier_rejects_wrong_runtime_or_manifest_and_flags_stale_temperature():
    manifest = compile_reference(current_a=1e-7, duration_s=10)
    runtime = {"version": "test runtime", "models": 2, "moduleBlock": MODULE_BLOCK,
               "breakerBlock": BREAKER_BLOCK, "inputSha256": manifest["inputSha256"]}
    rows = [[i, 7.6, 1e-7, 3.8, 3.8, 0.8, 0.8, 298.15, 298.15, 0, 0] for i in range(11)]
    result = verify(FIXTURES, manifest, rows, runtime)
    assert [item["status"] for item in result["checks"]] == ["pass", "pass", "pass", "insufficient"]
    assert all(len(series["points"]) == len(rows) for series in result["series"])
    assert math.isfinite(result["metrics"][-1]["value"])
    with pytest.raises(DesignError, match="runtime"):
        verify(FIXTURES, manifest, rows, runtime | {"breakerBlock": "wrong"})
    with pytest.raises(DesignError, match="biên dịch"):
        verify(FIXTURES, manifest | {"ambientK": 300}, rows, runtime)
    rows[-1][7] += 1
    assert verify(FIXTURES, manifest, rows, runtime)["checks"][2]["status"] == "fail"
