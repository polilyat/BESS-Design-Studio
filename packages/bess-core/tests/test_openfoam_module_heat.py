import copy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from openfoam_test_runtime import native_openfoam, openfoam_enabled

from bess_core.thermal_exchange import heat_exchange


SCRIPT = Path(__file__).resolve().parents[3] / "simulation" / "openfoam" / "verify_module_heat.py"
SPEC = importlib.util.spec_from_file_location("verify_module_heat", SCRIPT)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def reference_source():
    """Synthetic positive time-varying rates through the production exchange serializer."""
    manifest = {"revisionId": "heat-reference-r1", "inputSha256": "a" * 64, "ambientK": 298.15,
                "volumetricHeatCapacityJKM3": 2_850_000,
                "thermalSource": "https://doi.org/10.1016/j.electacta.2021.138524", "cells": [
                    {"id": "cell-1", "label": "Cell 1", "position": [-0.0125, 0.035, 0], "size": [0.021, 0.07, 0.021]},
                    {"id": "cell-2", "label": "Cell 2", "position": [0.0125, 0.035, 0], "size": [0.021, 0.07, 0.021]},
                ]}
    traces = [[i, *[0] * 8, 0.10 + 0.002 * i, 0.21 + 0.03 * (i % 7)] for i in range(121)]
    return heat_exchange(manifest, traces)


def test_interval_average_conserves_energy_at_both_steps():
    payload = reference_source()
    verifier.validate(payload)
    for part in payload["parts"]:
        for step in verifier.STEPS_S:
            rates = verifier.step_rates(part["powerDensityWM3"], step)
            assert len(rates) - 1 == 120 / step
            energy = sum(rate * step for _, rate in rates[1:]) * verifier.CAPACITY_J_K_M3 * part["volumeM3"]
            assert energy == pytest.approx(part["energyJ"], rel=1e-12)


def test_heat_exchange_rejects_tampering_and_nonconservative_units():
    payload = reference_source()
    modified = copy.deepcopy(payload)
    modified["parts"][0]["powerDensityWM3"][1] *= 2
    with pytest.raises(ValueError, match="SHA-256"):
        verifier.validate(modified)
    del modified["sha256"]
    modified["sha256"] = sha256(json.dumps(modified, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with pytest.raises(ValueError, match="density"):
        verifier.validate(modified)


@pytest.mark.skipif(not openfoam_enabled("BESS_TEST_OPENFOAM_IMAGE"), reason="needs OpenFOAM v2512")
def test_real_openfoam_heat_closure(tmp_path):
    payload = reference_source()
    source = tmp_path / "heat.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    if native_openfoam():
        command = [sys.executable, str(SCRIPT), str(source)]
    else:
        command = [
            "docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only", "--user", "65534:65534",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", "1", "--memory", "768m",
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,mode=1777,size=128m",
            "--mount", f"type=bind,source={source},target=/heat.json,readonly",
            "--mount", f"type=bind,source={SCRIPT},target=/verify.py,readonly",
            os.environ["BESS_TEST_OPENFOAM_IMAGE"], "python3", "/verify.py", "/heat.json",
        ]
    report = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=45)
    assert report.returncode == 0, report.stderr
    audit = json.loads(report.stdout)
    assert audit["solverVersion"] == "OpenFOAM v2512 · laplacianFoam"
    assert audit["baseRevisionId"] == payload["baseRevisionId"]
    assert audit["heatSha256"] == payload["sha256"]
    assert audit["inputSha256"] == payload["inputSha256"]
    assert {(item["partId"], item["stepS"]) for item in audit["checks"]} == {
        (part["partId"], step) for part in payload["parts"] for step in verifier.STEPS_S
    }
    for item in audit["checks"]:
        assert item["meanK"] > payload["ambientK"]
        assert item["absoluteErrorJ"] <= item["toleranceJ"]
