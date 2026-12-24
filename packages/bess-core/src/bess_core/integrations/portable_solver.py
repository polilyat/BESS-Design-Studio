"""Execute only compiled-in reference cases in private, cancellable child processes."""

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from ..evidence_digest import canonical_digest
from ..models import DesignError


# Fixed input paths relative to fixtures/simulation. JSON pins survive platform line-ending changes.
FILE_PINS = {
    "portable/ngspice-3s2p.json": "cf40dc0a0f5edd32ae96fecb3d4a328b3e6207334f4b399a3c7ba127c20d1817",
    "portable/ngspice-4s2p.json": "0e149329e567dcd8c56cf0eba0f486b85bc12af4be63afc1ea541f4a0f36b428",
    "portable/ngspice-openfoam.json": "33ad67950ab9daa76003d7dbb31e5b6c65a481047eb6f1ca5d96b9928979c9e8",
    "portable/pybamm-2s1p.json": "10eb30021a29958bf790aab1554fa04cce1f1f46385de6d0d4ae1d52f6a696db",
    "portable/scipy-64s1p.json": "e6ab9fba35cf079d4c44a23c71fc4bc3e1715eeafbfd4f4930403e3e34e0e9d5",
    "portable/scipy-coldplate.json": "93252e9fd31386d18cd7dc03db6a74d8444ce34aed897953f17b074c03588dfe",
    "portable/scipy-structural.json": "e7eebffd855896132c5388235c3a5a536285031e029b6ac77651a16aff2581e5",
    "portable/scipy-thermal.json": "d36b38a4656b04ea176bf3544d7d3b1021ffe5325005aca691e051e189814973",
    "simscape-thermal.json": "bf725388002258a5f51bb946018456a7722105adeff679c34cdf8a3487c0762d",
    "powerstack-bath-lic.json": "cee5960e7632e2db2296bd125fc7bfc46ec5fb1b6d86f02815c58d7ed2497da0",
}

CASES = {
    "scipy-thermal": ("scipy", ["portable/scipy-thermal.json"], ["portable_scipy", "portable_cuboid", "concept_pde"]),
    "scipy-structural": ("scipy", ["portable/scipy-structural.json"], ["portable_scipy", "portable_cuboid", "concept_pde"]),
    "scipy-3cell": ("scipy", ["simscape-thermal.json"], ["portable_scipy"]),
    "scipy-coldplate": ("scipy", ["portable/scipy-coldplate.json"], ["portable_scipy", "concept_thermal_reference"]),
    "scipy-64s1p": ("scipy", ["portable/scipy-64s1p.json", "powerstack-bath-lic.json"], ["portable_scipy"]),
    "ngspice-3s2p": ("ngspice", ["portable/ngspice-3s2p.json"], ["portable_electric"]),
    "ngspice-4s2p": ("ngspice", ["portable/ngspice-4s2p.json"], ["portable_electric"]),
    "pybamm-2s1p": ("pybamm", ["portable/pybamm-2s1p.json"], ["portable_electric"]),
    "ngspice-openfoam": ("ngspice-openfoam", ["portable/ngspice-openfoam.json", "portable/ngspice-3s2p.json"],
                         ["portable_electric", "openfoam_cooling"]),
}


def _identity(case_id, data):
    if case_id not in CASES:
        raise DesignError("invalid_params", "Ca tham chiếu chưa đăng ký.")
    _, files, modules = CASES[case_id]
    if not isinstance(data, list) or len(data) != len(files):
        raise DesignError("invalid_case", "Thiếu dữ liệu của ca tham chiếu.")
    pins = {path: canonical_digest(item) for path, item in zip(files, data)}
    if any(digest != FILE_PINS[path] for path, digest in pins.items()):
        raise DesignError("invalid_case", "Dữ liệu không khớp ca tham chiếu đã đăng ký.")
    sources = {}
    for module in ["portable_solver", "portable_report", *modules]:
        path = Path(__file__).with_name(module + ".py")
        try:
            sources[module] = sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        except OSError as exc:
            raise DesignError("runtime_missing", f"Thiếu mã nguồn tính định danh {module}.") from exc
    return canonical_digest({"case": case_id, "fixtures": pins, "sources": sources})


def _load(case_id, fixtures):
    if case_id not in CASES:
        raise DesignError("invalid_params", "Ca tham chiếu chưa đăng ký.")
    try:
        inputs = [json.loads((Path(fixtures) / "simulation" / name).read_bytes()) for name in CASES[case_id][1]]
    except (OSError, ValueError) as exc:
        raise DesignError("invalid_case", "Không đọc được dữ liệu ca tham chiếu.") from exc
    return inputs, _identity(case_id, inputs)


def worker(argv):
    try:
        if len(argv) != 1 or argv[0] not in CASES:
            raise DesignError("invalid_params", "Chỉ chạy ca tham chiếu đã đăng ký.")
        case_id = argv[0]
        data = json.loads(sys.stdin.buffer.read(262145))
        digest = _identity(case_id, data)
        if CASES[case_id][0] == "scipy":
            from .portable_scipy import run
        else:
            from .portable_electric import run
        version, metrics, checks, series, provenance = run(case_id, data)
        receipt = {"inputSha256": digest,
                   "result": {"solver": CASES[case_id][0], "fixtureId": case_id, "solverVersion": version,
                              "metrics": metrics, "checks": checks, "series": series, "provenance": provenance}}
        print(json.dumps(receipt, allow_nan=False, ensure_ascii=True), flush=True)
        return 0
    except (ImportError, DesignError, subprocess.TimeoutExpired) as exc:
        code = exc.code if isinstance(exc, DesignError) else "solver_timeout" if isinstance(exc, subprocess.TimeoutExpired) else "runtime_missing"
        print(json.dumps({"code": code, "message": str(exc)[:1000]}, ensure_ascii=True), flush=True)
        return 1


def _stop(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def execute(case_id, fixtures, cancelled, timeout, run_id=None):
    if not isinstance(timeout, (float, int)) or not math.isfinite(timeout) or timeout <= 0:
        raise DesignError("invalid_params", "Thời hạn solver phải là số dương hữu hạn.")
    data, digest = _load(case_id, fixtures)
    deadline = monotonic() + timeout
    if cancelled and cancelled():
        raise DesignError("solver_cancelled", "Đã hủy ca tham chiếu.")
    with TemporaryDirectory(prefix="bess-numerical-") as tmp:
        work = Path(tmp)
        environment = os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp, "PYBAMM_DISABLE_TELEMETRY": "true",
                                    "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--portable-solver-worker", case_id]
        else:
            # Spawn the same package that opened this job, including in editable development checkouts.
            environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
            command = [sys.executable, "-m", "bess_core.integrations.portable_solver", case_id]
        if (case_id == "ngspice-openfoam" and not shutil.which("buoyantBoussinesqSimpleFoam")
                and Path("/openfoam/run").is_file()):
            # The OpenCFD worker image activates its runtime before executing this fixed command.
            command = ["/openfoam/run", *command]
        with (work / "inputs.json").open("w+b") as submitted, (work / "output.json").open("w+b") as output, \
                (work / "diagnostics.log").open("w+b") as diagnostics:
            submitted.write(json.dumps(data, allow_nan=False).encode())
            submitted.seek(0)
            with subprocess.Popen(command, stdin=submitted, stdout=output, stderr=diagnostics, cwd=work, env=environment,
                                  start_new_session=os.name != "nt",
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
                try:
                    while process.poll() is None:
                        if cancelled and cancelled():
                            raise DesignError("solver_cancelled", "Đã hủy ca tham chiếu.")
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise DesignError("solver_timeout", "Ca tham chiếu vượt thời hạn.")
                        try:
                            process.wait(timeout=min(0.1, remaining))
                        except subprocess.TimeoutExpired:
                            continue
                except BaseException:
                    _stop(process)
                    raise
            output.seek(0)
            try:
                receipt = json.loads(output.read(1_048_577))
            except (UnicodeError, ValueError):
                receipt = {}
            if process.returncode:
                if receipt.get("code") in {"invalid_params", "invalid_case", "runtime_missing", "solver_timeout", "invalid_result", "solver_failed"}:
                    raise DesignError(receipt["code"], receipt["message"])
                diagnostics.seek(max(0, diagnostics.tell() - 1000))
                raise DesignError("solver_failed", diagnostics.read(1000).decode("utf-8", errors="replace"))
    if receipt.get("inputSha256") != digest or _load(case_id, fixtures)[1] != digest:
        raise DesignError("invalid_result", "Định danh kết quả và đầu vào không khớp.")
    return receipt


if __name__ == "__main__":
    raise SystemExit(worker(sys.argv[1:]))
