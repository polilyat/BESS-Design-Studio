"""Run the bundled plane Poiseuille case in an isolated OpenFOAM container."""

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from uuid import uuid4


IMAGE = "opencfd/openfoam-default@sha256:33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319"
CASE_FILES = (
    "0/U", "0/p", "constant/fvOptions", "constant/transportProperties",
    "constant/turbulenceProperties", "system/blockMeshDict", "system/controlDict",
    "system/fvSchemes", "system/fvSolution",
)
CASE_SHA256 = "d13689ca79ea8ee087415185d63bb669fbd88461b5f69fb93fe19670b3d3861d"
PARAMETERS = {
    "id": "plane-poiseuille",
    "lengthM": 0.04,
    "gapM": 0.02,
    "spanM": 0.01,
    "kinematicViscosityM2S": 0.00001,
    "densityKgM3": 1000,
    "accelerationMS2": 0.05,
    "crossGapCells": [10, 20, 40],
}
SHELL = r"""
ulimit -c 0
workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT
cd "$workdir"
mkdir template
tar -xf - -C template
printf '=== version ===\n%s\n' "$WM_PROJECT_VERSION"
for n; do
    echo "OpenFOAM: mesh height cells=$n" >&2
    cp -r template "$n"
    cd "$n"
    sed -i "s/__CELLS__/$n/g" caseParameters
    run() {
        log="log.$1"
        if ! "$@" >"$log" 2>&1; then
            tail -n 50 "$log" >&2
            exit 1
        fi
    }
    run blockMesh
    run checkMesh -allGeometry -allTopology
    run simpleFoam
    run postProcess -func writeCellCentres -latestTime
    printf '=== %s/mesh ===\n' "$n"
    tail -n 20 log.checkMesh
    printf '=== %s/solve ===\n' "$n"
    tail -n 20 log.simpleFoam
    for field in U Cy phi; do
        printf '=== %s/%s ===\n' "$n" "$field"
        cat "12000/$field"
    done
    printf '=== %s/previousU ===\n' "$n"
    cat 6000/U
    cd "$workdir"
done
"""


def case_archive(fixture: Path) -> bytes:
    """Allow the verified bundled dictionaries and run only their exact bytes."""
    manifest = json.loads((fixture / "fixture.json").read_text(encoding="utf-8"))
    if manifest != PARAMETERS:
        raise ValueError("Fixture không khớp với cấu hình Poiseuille đi kèm ứng dụng.")
    files = {name: (fixture / name).read_text(encoding="utf-8").encode() for name in CASE_FILES}
    digest = hashlib.sha256()
    for name, content in files.items():
        digest.update(name.encode() + b"\0" + content + b"\0")
    if digest.hexdigest() != CASE_SHA256:
        raise ValueError("Các dictionary OpenFOAM đã thay đổi. Cần xác minh lại fixture trước khi chạy.")

    files["caseParameters"] = (
        "".join(f"{key} {PARAMETERS[key]};\n" for key in (
            "lengthM", "gapM", "spanM", "kinematicViscosityM2S", "accelerationMS2"
        )) + "crossGapCells __CELLS__;\n"
    ).encode()
    content = io.BytesIO()
    with tarfile.open(fileobj=content, mode="w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return content.getvalue()


def run_container(archive: bytes) -> str:
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("Cần Docker CLI và Docker Engine chạy Linux containers.")
    name = f"bess-poiseuille-{uuid4().hex}"
    command = [
        docker, "run", "--rm", "--pull", "never", "--name", name, "-i",
        "--platform", "linux/amd64", "--network", "none", "--read-only",
        "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,mode=1777,size=128m",
        "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--cpus", "1", "--memory", "512m", "--pids-limit", "64", IMAGE,
        "bash", "-ec", SHELL, "bess-openfoam", *map(str, PARAMETERS["crossGapCells"]),
    ]
    print("OpenFOAM: đang chạy ba lưới Poiseuille trong Docker.", file=sys.stderr, flush=True)
    try:
        result = subprocess.run(
            command, input=archive, stdout=subprocess.PIPE, stderr=None, timeout=45, check=False
        )
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        try:
            subprocess.run([docker, "rm", "-f", name], check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            print(f"OpenFOAM: cần kiểm tra container tạm {name}.", file=sys.stderr)
        raise
    if result.returncode:
        raise RuntimeError(
            f"OpenFOAM/Docker thoát với mã {result.returncode}; xem log stderr. "
            f"Kiểm tra Docker và ảnh cục bộ {IMAGE}."
        )
    return result.stdout.decode("utf-8")


def run_installed(archive: bytes) -> str:
    """Run inside the dedicated OpenFOAM image, using its preloaded solver."""
    entrypoint = Path("/openfoam/run")
    if not entrypoint.is_file():
        raise RuntimeError("Không tìm thấy OpenFOAM trong ảnh worker.")
    command = [str(entrypoint), "bash", "-ec", SHELL, "bess-openfoam",
               *map(str, PARAMETERS["crossGapCells"])]
    with TemporaryDirectory(prefix="bess-openfoam-") as temporary:
        with subprocess.Popen(
            command, env={**os.environ, "TMPDIR": temporary}, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        ) as process:
            try:
                output, diagnostics = process.communicate(archive, timeout=45)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                raise
    if process.returncode:
        raise RuntimeError(diagnostics.decode("utf-8", errors="replace")[-2000:])
    return output.decode("utf-8")


def read_list(text: str, prefix: str, vector: bool = False) -> list:
    value_type = "vector" if vector else "scalar"
    match = re.search(rf"\b{prefix}\s+nonuniform\s+List<{value_type}>\s*(\d+)\s*\((.*?)\)\s*;",
                      text, re.S)
    if not match:
        raise ValueError(f"Không tìm thấy danh sách {value_type} {prefix} trong trường OpenFOAM.")
    data = match[2]
    if vector:
        values = [tuple(float(component) for component in value.split())
                  for value in re.findall(r"\(([^()]*)\)", data)]
        finite = all(len(row) == 3 and all(map(math.isfinite, row)) for row in values)
    else:
        values = [float(value) for value in data.split()]
        finite = all(map(math.isfinite, values))
    if len(values) != int(match[1]) or not finite:
        raise ValueError(f"Số lượng hoặc giá trị của trường {prefix} không hợp lệ.")
    return values


def flux(field: str, patch: str, count: int) -> float:
    section = re.search(rf"\b{patch}\s*\{{([^{{}}]*)\}}", field)
    if not section:
        raise ValueError(f"Thiếu biên {patch} của trường phi.")
    values = read_list(section[1], "value")
    if len(values) != count:
        raise ValueError(f"Số mặt tại biên {patch} không khớp với lưới.")
    return math.fsum(values)


def rms(values) -> float:
    return math.sqrt(math.fsum(value * value for value in values) / len(values))


def evaluate(output: str) -> dict:
    sections = re.split(r"^=== ([\w/]+) ===\s*$", output, flags=re.M)
    if sections[0].strip():
        raise ValueError("Trình chạy OpenFOAM trả dữ liệu trước dòng phiên bản.")
    fields = dict(zip(sections[1::2], sections[2::2], strict=True))
    version = fields["version"].strip()
    if version != "v2512":
        raise ValueError("Phiên bản OpenFOAM khác với phiên bản đã xác minh.")

    gap = PARAMETERS["gapM"]
    nu = PARAMETERS["kinematicViscosityM2S"]
    acceleration = PARAMETERS["accelerationMS2"]
    analytic_speed = acceleration * gap**2 / (12 * nu)
    analytic_flux = analytic_speed * gap * PARAMETERS["spanM"]
    mesh_errors: list[float] = []
    flux_errors: list[float] = []
    steady_errors: list[float] = []
    continuity_errors: list[float] = []
    mesh_reports: list[bool] = []
    flux_directions: list[bool] = []
    profile: list[list[float]] = []
    reference: list[list[float]] = []

    for cells in PARAMETERS["crossGapCells"]:
        y = read_list(fields[f"{cells}/Cy"], "internalField")
        u = read_list(fields[f"{cells}/U"], "internalField", vector=True)
        earlier = read_list(fields[f"{cells}/previousU"], "internalField", vector=True)
        if not (len(y) == len(u) == len(earlier) == 4 * cells):
            raise ValueError("Số ô trong trường vận tốc không khớp với lưới.")
        # The pressure-driven profile is exact at each cell centre.
        exact = [acceleration / (2 * nu) * h * (gap - h) for h in y]
        axial = [row[0] for row in u]
        mesh_errors.append(rms([a - b for a, b in zip(axial, exact)]) / rms(exact))
        steady_errors.append(max(abs(a - b[0]) for a, b in zip(axial, earlier)) / analytic_speed)

        phi = fields[f"{cells}/phi"]
        upstream = flux(phi, "upstream", cells)
        downstream = flux(phi, "downstream", cells)
        flux_directions.append(upstream < 0 < downstream)
        flux_errors.append(abs(upstream + downstream) / analytic_flux)
        solver_log = fields[f"{cells}/solve"]
        last_continuity = re.findall(r"sum local\s*=\s*([0-9.eE+-]+)", solver_log)
        if not last_continuity:
            raise ValueError("Không tìm thấy sai số liên tục trong báo cáo simpleFoam.")
        continuity_errors.append(abs(float(last_continuity[-1])))
        mesh_reports.append("Mesh OK." in fields[f"{cells}/mesh"] and solver_log.strip().endswith("End"))
        by_height: dict[float, list[float]] = {}
        for h, v in zip(y, axial):
            by_height.setdefault(h, []).append(v)
        if len(by_height) != cells or any(len(v) != 4 for v in by_height.values()):
            raise ValueError("Tọa độ tâm ô không tạo thành các hàng dự kiến.")
        profile = [[h, math.fsum(v) / len(v)] for h, v in sorted(by_height.items())]
        reference = [[h, acceleration / (2 * nu) * h * (gap - h)] for h, _ in profile]

    measured_speed = downstream / (gap * PARAMETERS["spanM"])
    measured_error = abs(measured_speed - analytic_speed) / analytic_speed
    refinement_ratios = [coarse / fine if fine else 0.0
                         for coarse, fine in zip(mesh_errors, mesh_errors[1:])]
    equivalence = acceleration * PARAMETERS["densityKgM3"] * PARAMETERS["lengthM"]

    def metric(label, value, unit):
        if isinstance(value, (int, float)) and not math.isfinite(value):
            raise ValueError(f"Giá trị {label} không hữu hạn.")
        return {"label": label, "value": value, "unit": unit}

    def check(identifier, label, passed, detail):
        return {"id": identifier, "label": label, "status": "pass" if passed else "fail", "detail": detail}

    return {
        "solver": "OpenFOAM",
        "solverVersion": version,
        "fixtureId": PARAMETERS["id"],
        "provenance": [
            {"title": "OpenFOAM v2512 and simpleFoam", "url": "https://api.openfoam.com/2512/files.html"},
            {"title": "OpenFOAM cyclic/source Poiseuille reference (non-Newtonian tutorial)",
             "url": "https://doc.openfoam.com/2312/examples/verification-validation/laminar/planar-poiseuille/"},
            {"title": "MIT OpenCourseWare · Couette & Poiseuille Flows",
             "url": "https://ocw.mit.edu/courses/2-25-advanced-fluid-mechanics-fall-2013/1a114d602956fa0dd328155f9b45f93d_MIT2_25F13_Couet_and_Pois.pdf"},
        ],
        "metrics": [
            metric("Vận tốc trung bình giải tích", analytic_speed, "m/s"),
            metric("Vận tốc trung bình OpenFOAM", measured_speed, "m/s"),
            metric("Lưu lượng thể tích OpenFOAM", downstream, "m³/s"),
            metric("Sai số tương đối vận tốc trung bình", measured_error * 100, "%"),
            metric("Sai số tương đối L2 của profile", mesh_errors[-1] * 100, "%"),
            metric("Chênh áp tương đương của lực thể tích", equivalence, "Pa"),
            metric("Reynolds theo khe và vận tốc trung bình", analytic_speed * gap / nu, "1"),
        ],
        "checks": [
            check("cfd.completed-meshes", "Lưới và thực thi", all(mesh_reports),
                  "Ba lưới 10/20/40 ô theo khe phải có báo cáo Mesh OK và kết thúc simpleFoam."),
            check("cfd.steady", "Ổn định theo vòng lặp", max(steady_errors) <= 1e-7,
                  f"Thay đổi lớn nhất của Ux giữa vòng 6000 và 12000 là {max(steady_errors):.3g} của vận tốc chuẩn. Giới hạn 1e-7."),
            check("cfd.conservation", "Bảo toàn dòng",
                  all(flux_directions) and max(flux_errors) <= 1e-8 and max(continuity_errors) <= 1e-10,
                  f"Hướng dòng đúng: {'có' if all(flux_directions) else 'không'}. "
                  f"|Q vào + Q ra|/Q chuẩn ≤ {max(flux_errors):.3g}; chuẩn sai số liên tục cục bộ ≤ "
                  f"{max(continuity_errors):.3g}. Giới hạn 1e-8 và 1e-10."),
            check("cfd.analytical", "Đối chiếu nghiệm giải tích", measured_error <= .0025 and mesh_errors[-1] <= .0025,
                  f"Sai số vận tốc trung bình {measured_error:.3%}; sai số L2 profile {mesh_errors[-1]:.3%}. Giới hạn mẫu 0,25%."),
            check("cfd.mesh-refinement", "Giảm sai số khi tinh lưới", all(ratio >= 3.5 for ratio in refinement_ratios),
                  f"Hệ số giảm sai số L2: {refinement_ratios[0]:.3g} và {refinement_ratios[1]:.3g}. Mỗi bước cần đạt từ 3,5."),
            {"id": "cfd.physical-validation", "label": "Xác nhận thực nghiệm và OEM", "status": "insufficient",
             "detail": "Ca kiểm số dùng mô hình kênh phẳng Newtonian và nghiệm giải tích. Cần số đo độc lập tại điều kiện vận hành của hình học thật."},
        ],
        "series": [
            {"id": "openfoam-velocity", "label": "Ux OpenFOAM · 40 ô", "xUnit": "m", "yUnit": "m/s", "points": profile},
            {"id": "analytic-velocity", "label": "Ux nghiệm giải tích", "xUnit": "m", "yUnit": "m/s", "points": reference},
            {"id": "mesh-error", "label": "Sai số L2 theo số ô qua khe", "xUnit": "ô", "yUnit": "%",
             "points": [[count, error * 100] for count, error in zip(PARAMETERS["crossGapCells"], mesh_errors)]},
        ],
    }


def main() -> int:
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = evaluate(run_container(case_archive(args.fixture.resolve(strict=True))))
    except KeyboardInterrupt:
        print("OpenFOAM: đã hủy.", file=sys.stderr)
        return 130
    except subprocess.TimeoutExpired:
        print("OpenFOAM: quá thời gian 45 giây.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f"OpenFOAM: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, allow_nan=False, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
