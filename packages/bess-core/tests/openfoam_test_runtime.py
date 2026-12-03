"""Run the registered OpenFOAM QA case with a configured native or image runtime."""

import json
import os
from pathlib import Path
import subprocess
import sys


def native_openfoam():
    return os.getenv("BESS_TEST_NATIVE_OPENFOAM") == "1"


def openfoam_enabled(image_variable):
    return native_openfoam() or bool(os.getenv(image_variable))


def cooling_report(case, image_variable, *, resource_limits=(), timeout=130):
    solver = ("import json,sys; from bess_core.integrations.openfoam_cooling import execute; "
              "print(json.dumps(execute(json.load(sys.stdin))))")
    if native_openfoam():
        command = [sys.executable, "-c", solver]
    else:
        source = Path(__file__).resolve().parents[1] / "src"
        command = [
            "docker", "run", "--rm", "--network", "none", *resource_limits, "-i",
            "--mount", f"type=bind,source={source},target=/src,readonly", "-e", "PYTHONPATH=/src",
            os.environ[image_variable], "python", "-c", solver,
        ]
    result = subprocess.run(command, input=json.dumps(case), capture_output=True, encoding="utf-8", timeout=timeout)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)
