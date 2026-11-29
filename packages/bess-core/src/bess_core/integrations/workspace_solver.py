"""Execute Studio's registered job fixtures. Requests never provide commands or paths."""
import importlib.util
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
from time import monotonic
from uuid import uuid4

from ..models import DesignError
from ..simulations import input_digest


CASES = {
    "illustrative": ("Kết quả mẫu · chưa chạy solver", "synthetic", "Cặp cell mô phỏng giao diện · s từ khi bắt đầu ca"),
    "simscape": ("Simscape · mạng nhiệt ba cell", "calculated", "Mạng nhiệt mẫu ba cell · s từ khi cấp nhiệt"),
    "openfoam": ("OpenFOAM · kênh phẳng Poiseuille", "calculated", "Dòng chảy ổn định · tọa độ qua khe tính bằng m"),
}


def illustrative():
    return {
        "solver": "simscape", "solverVersion": "Studio fixture 1", "fixtureId": "illustrative-thermal",
        "provenance": [{"title": "MathWorks · Ví dụ mạng nhiệt mô-đun",
                        "url": "https://www.mathworks.com/help/simscape-battery/ug/build-battery-module-thermal-effects.html"}],
        "metrics": [{"label": "Tmax · Cell mẫu A · 60 s", "value": 39.2, "unit": "°C"},
                    {"label": "ΔT · A/B tại 60 s", "value": 2, "unit": "K"}],
        "checks": [{"id": "sample.evidence", "label": "Đối chiếu độc lập", "status": "insufficient",
                    "detail": "Dữ liệu minh họa. Chưa chạy solver hoặc xác minh với thiết bị của dự án."}],
        "series": [{"id": "sample-a", "label": "Cell mẫu A", "xUnit": "s", "yUnit": "°C",
                    "points": [[0, 25], [30, 33], [60, 39.2]]},
                   {"id": "sample-b", "label": "Cell mẫu B", "xUnit": "s", "yUnit": "°C",
                    "points": [[0, 25], [30, 31], [60, 37.2]]}],
    }


def openfoam_adapter(path):
    spec = importlib.util.spec_from_file_location("bess_registered_openfoam_job", path)
    if spec is None or spec.loader is None or not path.is_file():
        raise DesignError("runtime_missing", "Thiếu adapter OpenFOAM đã đăng ký.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def container_name(run_id):
    return "bess-workspace-job-" + run_id


def cleanup_openfoam(run_id):
    docker = shutil.which("docker")
    if docker is None or not re.fullmatch(r"[a-f0-9]{32}", run_id):
        return
    options = {"timeout": 5, "stderr": subprocess.DEVNULL,
               "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    name = container_name(run_id)
    try:
        info = subprocess.run([docker, "inspect", "--type", "container",
                               "--format", '{{index .Config.Labels "com.bess.workspace-run"}}', name],
                              stdout=subprocess.PIPE, text=True, check=False, **options)
        if info.returncode == 0 and info.stdout.strip() == run_id:
            subprocess.run([docker, "stop", "--time", "1", name],
                           stdout=subprocess.DEVNULL, check=False, **options)
    except (OSError, subprocess.TimeoutExpired):
        pass


def openfoam(fixtures, cancelled, timeout, *, run_id=None):
    root = fixtures.parent
    module = openfoam_adapter(root / "simulation/openfoam/run.py")
    case = fixtures / "simulation/openfoam"
    paths = [Path(module.__file__), case / "fixture.json", *(case / f for f in module.CASE_FILES)]
    digest = input_digest(paths, root)
    archive = module.case_archive(case)
    image = "bess-studio-openfoam:local"
    docker = shutil.which("docker")
    container = None
    run_id = run_id or uuid4().hex
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise DesignError("invalid_result", "Mã lượt OpenFOAM không hợp lệ.")
    if Path("/openfoam/run").is_file():
        command = ["/openfoam/run"]
    elif docker:
        container = container_name(run_id)
        command = [docker, "run", "--rm", "--pull", "never", "--name", container,
                   "--label", "com.bess.workspace-run=" + run_id,
                   "--network", "none", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,mode=1777,size=128m",
                   "--cpus", "1", "--memory", "512m", "--pids-limit", "64",
                   "-i", "--entrypoint", "/openfoam/run", image]
    else:
        raise DesignError("runtime_missing", "Cần OpenFOAM worker hoặc ảnh Docker bess-studio-openfoam:local.")
    command += ["bash", "-ec", module.SHELL, "bess-openfoam", *map(str, module.PARAMETERS["crossGapCells"])]
    deadline = monotonic() + timeout
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=os.name != "nt",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
        try:
            data = archive
            while True:
                if cancelled():
                    raise DesignError("solver_cancelled", "Đã dừng ca OpenFOAM.")
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise DesignError("solver_timeout", "Ca OpenFOAM vượt thời gian chờ.")
                try:
                    output, diagnostics = process.communicate(data, timeout=min(0.5, remaining))
                    break
                except subprocess.TimeoutExpired:
                    data = None
        except BaseException:
            if container:
                cleanup_openfoam(run_id)
            if process.poll() is None:
                if os.name != "nt":
                    import signal
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            process.communicate()
            raise
    if process.returncode:
        detail = diagnostics.decode("utf-8", errors="replace")
        if "No such image" in detail or "Cannot connect to the Docker daemon" in detail:
            raise DesignError("runtime_missing", "Chưa sẵn sàng ảnh hoặc dịch vụ Docker cho OpenFOAM.")
        raise DesignError("solver_failed", "OpenFOAM: " + detail[-900:])
    if digest != input_digest(paths, root):
        raise DesignError("invalid_result", "Đầu vào OpenFOAM đổi trong lúc chạy.")
    return {"inputSha256": digest, "result": module.evaluate(output.decode("utf-8")) | {"solver": "openfoam"}}


def execute(case_id, fixtures, cancelled, timeout, *, run_id=None):
    if case_id == "illustrative":
        return {"result": illustrative()}
    if case_id == "simscape":
        from .simscape import execute as run_simscape, matlab_executable
        matlab = matlab_executable()
        if matlab:
            toolbox = Path(matlab).resolve().parent.parent / "toolbox" / "physmod"
            if toolbox.is_dir() and not any(toolbox.glob("**/batteryModule.m")):
                raise DesignError("toolbox_missing", "MATLAB không có Battery Builder của Simscape Battery.")
        return run_simscape(fixtures, cancelled=cancelled)
    if case_id == "openfoam":
        return openfoam(fixtures, cancelled, timeout, run_id=run_id)
    raise DesignError("invalid_params", "Ca solver chưa đăng ký.")
