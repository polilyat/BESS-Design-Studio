"""Execute the bundled battery and CFD fixtures in their dedicated images."""

import importlib.util
from pathlib import Path
import subprocess

from bess_core.models import DesignError
from bess_core.simulations import Solver, SolverResult, input_digest


def execute(solver: Solver, fixtures: Path) -> dict:
    fixtures = fixtures.resolve()
    root = fixtures.parent
    project = root / "packages" / "bess-core"
    simulation = fixtures / "simulation"
    if solver == "pybamm":
        from bess_core.pybamm_worker import BatteryFixture, run_case

        fixture = simulation / "pybamm.json"
        inputs = [fixture, project / "uv.lock", project / "pyproject.toml",
                  project / "src" / "bess_core" / "pybamm_worker.py"]
        digest = input_digest(inputs, root)
        with fixture.open("rb") as source:
            content = source.read(16_385)
        if len(content) > 16_384:
            raise ValueError("Battery fixture exceeds 16 KiB")
        payload = run_case(BatteryFixture.model_validate_json(content))
    elif solver == "openfoam":
        adapter = root / "simulation" / "openfoam" / "run.py"
        spec = importlib.util.spec_from_file_location("bess_openfoam_fixture", adapter)
        if spec is None or spec.loader is None:
            raise DesignError("runtime_missing", "Không tìm thấy ca OpenFOAM đi kèm Studio.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        fixture = simulation / "openfoam"
        inputs = [adapter, fixture / "fixture.json", *(fixture / path for path in module.CASE_FILES)]
        digest = input_digest(inputs, root)
        try:
            payload = module.evaluate(module.run_installed(module.case_archive(fixture)))
        except subprocess.TimeoutExpired as exc:
            raise DesignError("solver_timeout", "Ca OpenFOAM vượt quá thời gian 45 giây.") from exc
        except RuntimeError as exc:
            raise DesignError("solver_failed", f"OpenFOAM: {exc}") from exc
    else:
        raise ValueError(f"Unsupported solver: {solver}")
    if str(payload.get("solver", "")).lower() != solver or digest != input_digest(inputs, root):
        raise DesignError("invalid_result", "Không thể xác nhận solver hoặc đầu vào của kết quả.")
    result = SolverResult.model_validate({**payload, "solver": solver})
    return {"inputSha256": digest, "result": result.model_dump(by_alias=True)}
