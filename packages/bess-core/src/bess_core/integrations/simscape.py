"""Execute the registered Simscape fixture on a licensed Windows host."""

import csv
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from ..models import DesignError
from ..simulations import SolverResult, input_digest

SOURCE = "https://www.mathworks.com/help/simscape-battery/ug/build-battery-module-thermal-effects.html"


def matlab_executable():
    configured = os.getenv("BESS_MATLAB_EXE")
    if configured:
        return Path(configured) if Path(configured).is_file() else None
    if executable := shutil.which("matlab"):
        return Path(executable)
    if os.name == "nt":
        root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "MATLAB"
        versions = sorted(root.glob("R*/bin/matlab.exe"), reverse=True)
        return versions[0] if versions else None
    return None


def thermal_runtime_available():
    """Probe the Battery Builder and thermal libraries used by the registered fixture."""
    exe = matlab_executable()
    if not exe:
        return False
    marker = "BESS_THERMAL_RUNTIME_READY"
    probe = ("m=@(x) simscape.Value(x,'m');"
             "cellModel=batteryCell(batteryPouchGeometry(m(0.1),m(0.3),m(0.012)));"
             "batteryModule(batteryParallelAssembly(cellModel,1),3);"
             "load_system('fl_lib');load_system('nesl_utility');"
             f"disp('{marker}')")
    args = [str(exe), *(["-wait"] if os.name == "nt" else []), "-batch", probe]
    try:
        with TemporaryDirectory(prefix="bess-matlab-probe-") as work:
            result = subprocess.run(args, cwd=work, capture_output=True, timeout=90)
        return result.returncode == 0 and marker.encode() in result.stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        return False


def inputs(fixtures):
    fixtures = fixtures.resolve()
    return fixtures / "simulation/simscape-thermal.json", fixtures.parent / "simulation/simscape/bess_thermal_fixture.m"


def result(data, rows, runtime):
    duration = data["durationS"]
    if (len(rows) != duration + 1 or any(len(r) != 4 or r[0] != i or not all(map(math.isfinite, r))
                                         for i, r in enumerate(rows))):
        raise DesignError("invalid_result", "Chuỗi nhiệt Simscape không đúng lưới thời gian của fixture.")
    ambient = data["ambientK"]
    capacity = data["massKg"] * data["specificHeatJKgK"]
    loss = [sum(row[i] - ambient for i in (1, 2, 3)) / data["toAmbientKW"] for row in rows]
    residual = abs(data["heatW"] * duration - capacity * sum(rows[-1][i] - rows[0][i] for i in (1, 2, 3))
                   - sum((a + b)/2 for a, b in zip(loss, loss[1:])))
    passed = rows[-1][1] > rows[-1][2] > rows[-1][3] >= ambient
    checks = [
        {"id": "simscape.energy", "label": "Cân bằng năng lượng", "status": "pass" if residual < 1 else "fail",
         "detail": f"Sai số tích phân theo lưới 1 s {residual:.3g} J. Ngưỡng fixture 1 J."},
        {"id": "simscape.conduction", "label": "Thứ tự lan truyền nhiệt", "status": "pass" if passed else "fail",
         "detail": "Cuối ca: cell nhận nhiệt > cell kề > cell xa, so với nhiệt độ môi trường."},
        {"id": "simscape.experimental", "label": "Đối chiếu đo độc lập", "status": "insufficient",
         "detail": "Mạng truyền nhiệt tuyến tính với thông số minh họa. Chưa mô hình phản ứng thermal runaway hoặc kiểm chứng trên cell OEM."},
    ]
    series = [{"id": f"cell-{i}", "label": f"Cell {i}", "xUnit": "s", "yUnit": "°C",
               "points": [[row[0], row[i] - 273.15] for row in rows]} for i in (1, 2, 3)]
    metrics = [{"label": f"Cell {i} cuối ca", "value": rows[-1][i] - 273.15, "unit": "°C"} for i in (1, 2, 3)]
    metrics.append({"label": "Sai số cân bằng tích phân", "value": residual, "unit": "J"})
    cells = [{"id": s["id"], "label": s["label"], "position": [((i-1)*(data["thicknessM"] + data["gapM"])), 0, 0],
              "size": [data["thicknessM"], data["heightM"], data["lengthM"]]} for i, s in enumerate(series, 1)]
    return SolverResult.model_validate({"solver": "simscape", "solverVersion": runtime["version"], "fixtureId": data["id"],
        "provenance": [{"title": "MathWorks · Battery Module with Thermal Effects", "url": SOURCE}],
        "metrics": metrics, "checks": checks, "series": series, "thermalCells": cells})


def run_matlab_batch(work: Path, command: str, *, cancelled=None):
    exe = matlab_executable()
    if exe is None:
        raise DesignError("runtime_missing", "Không tìm thấy MATLAB. Kiểm tra PATH hoặc BESS_MATLAB_EXE.")
    log = work / "batch.log"
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    args = [str(exe), "-wait", "-batch", command] if os.name == "nt" else [str(exe), "-batch", command]
    with log.open("wb") as stream:
        with subprocess.Popen(args, cwd=work, stdout=stream, stderr=subprocess.STDOUT, creationflags=flags) as child:
            deadline = monotonic() + 240
            while child.poll() is None:
                if (cancelled and cancelled()) or monotonic() >= deadline:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                                       creationflags=flags)
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=10)
                    is_cancelled = cancelled and cancelled()
                    code = "solver_cancelled" if is_cancelled else "solver_timeout"
                    raise DesignError(code, "Lượt Simscape đã dừng hoặc quá thời gian chờ.")
                try:
                    child.wait(0.5)
                except subprocess.TimeoutExpired:
                    pass
    if child.returncode != 0:
        tail = re.sub(r"[\x00-\x08]", "", log.read_text(encoding="utf-8", errors="replace")[-2200:]).strip()
        if "License Manager Error" in tail or "License checkout failed" in tail:
            raise DesignError("license_missing", "MATLAB không cấp được giấy phép cho ca đã đăng ký.")
        if "BESS:BatteryMissing" in tail or "Simscape Battery is required" in tail:
            raise DesignError("toolbox_missing", "MATLAB chưa có Simscape Battery.")
        if "BESS:ElectricalMissing" in tail or "Simscape Electrical is required" in tail:
            raise DesignError("toolbox_missing", "MATLAB chưa có Simscape Electrical.")
        raise DesignError("simscape_failed", "MATLAB không chạy xong ca Simscape. " + tail)


def execute(fixtures: Path, output: Path | None = None, *, cancelled=None):
    root = fixtures.resolve().parent
    fixture, script = inputs(fixtures)
    digest = input_digest([fixture, script], root)
    with TemporaryDirectory(prefix="bess-simscape-", ignore_cleanup_errors=True) as directory:
        work = Path(directory)
        shutil.copyfile(fixture, work / fixture.name)
        shutil.copyfile(script, work / script.name)
        run_matlab_batch(work, "bess_thermal_fixture(pwd)", cancelled=cancelled)
        runtime = json.loads((work / "status.json").read_bytes())
        if runtime["models"] != 3 or digest != input_digest([fixture, script], root):
            raise DesignError("invalid_result", "Fixture hoặc số cell Simscape đã thay đổi khi chạy.")
        with (work / "thermal.csv").open(encoding="utf-8", newline="") as file:
            rows = [[float(value) for value in row] for row in csv.reader(file)]
        verified = result(json.loads(fixture.read_bytes()), rows, runtime).model_dump(by_alias=True, exclude_none=True)
        if output:
            output.mkdir(parents=True, exist_ok=True)
            for artifact in work.iterdir():
                if artifact.is_file() and artifact.name not in (fixture.name, script.name):
                    shutil.copyfile(artifact, output / artifact.name)
                elif artifact.is_dir() and artifact.name == "+bess_demo_module":
                    shutil.copytree(artifact, output / artifact.name, dirs_exist_ok=True)
    return {"inputSha256": digest, "result": verified}
