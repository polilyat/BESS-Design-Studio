"""Compile and check the registered Simscape LG M50 2S1P reference case."""

import csv
import json
import math
import os
import shutil
from bisect import bisect_right
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from ..models import DesignError
from ..module_design import testbench_nets
from ..control_design import matlab_function, matlab_test, structured_text, control_artifacts
from ..simulations import SolverResult, input_digest
from .simscape import run_matlab_batch

CASE_ID = "simscape-lg-m50-2s1p"
MODULE_BLOCK = "bess_lgm50_lib/Module2S1P"
BREAKER_BLOCK = "ee_lib/Switches & Breakers/Circuit Breaker"


def _paths(fixtures):
    fixtures = fixtures.resolve()
    return (fixtures / "simulation/simscape-module-2s1p.json",
            fixtures.parent / "simulation/simscape/bess_module_2s1p.m")


def compile_case(fixtures: Path, *, revision_id: str, current_a: float, duration_s: int,
                 initial_soc: float, ambient_k: float) -> dict:
    if (type(duration_s) is not int or not 10 <= duration_s <= 1800
            or not 0 < current_a <= 5 or not 0.2 < initial_soc <= 0.9
            or not 288.15 <= ambient_k <= 308.15):
        raise DesignError("invalid_case", "Ca 2S1P hỗ trợ 0 < I ≤ 5 A, 10–1800 s, SOC > 20% đến 90% và 15–35 °C.")
    fixture, script = _paths(fixtures)
    reference = json.loads(fixture.read_bytes())
    if initial_soc - current_a * duration_s / (reference["capacityAh"] * 3600) < 0.2:
        raise DesignError("invalid_case", "SOC cuối ca phải nằm trong miền tham số từ 20% trở lên.")
    cells = []
    radius = reference["radiusM"]
    height = reference["heightM"]
    pitch = 2 * radius + reference["gapM"]
    for i, center_x in enumerate((-pitch / 2, pitch / 2), 1):
        cells.append({"id": f"cell-{i}", "label": f"Cell {i}", "position": [center_x, height / 2, 0],
                      "size": [2 * radius, height, 2 * radius]})
    manifest = {key: value for key, value in reference.items() if key != "holdout"}
    control_sha = sha256((matlab_function() + matlab_test() + structured_text()).encode()).hexdigest()
    manifest.update(templateVersion=2, revisionId=revision_id, currentA=float(current_a), durationS=duration_s,
                    initialSoc=float(initial_soc), ambientK=float(ambient_k), cells=cells, topology="2S1P", nets=testbench_nets(cells),
                    controls=control_artifacts(),
                    thermalCapacityJK=reference["volumetricHeatCapacityJKM3"] * math.pi * radius**2 * height,
                    registeredFilesSha256=input_digest([fixture, script, script.with_name("bess_control_scan.m")],
                                                       fixtures.resolve().parent), controlSha256=control_sha)
    manifest["inputSha256"] = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                                ensure_ascii=True, allow_nan=False).encode()).hexdigest()
    return manifest


def _validate_manifest(fixtures, manifest):
    try:
        expected = compile_case(fixtures, revision_id=manifest["revisionId"], current_a=manifest["currentA"],
                                duration_s=manifest["durationS"], initial_soc=manifest["initialSoc"],
                                ambient_k=manifest["ambientK"])
    except (KeyError, TypeError) as error:
        raise DesignError("invalid_case", "Manifest Simscape thiếu đầu vào đã đăng ký.") from error
    if manifest != expected:
        raise DesignError("invalid_case", "Manifest hoặc template Simscape đã thay đổi sau khi biên dịch.")


def _interpolate(x, points, values):
    i = min(len(points) - 1, max(1, bisect_right(points, x)))
    return values[i - 1] + (values[i] - values[i - 1]) * (x - points[i - 1]) / (points[i] - points[i - 1])


def _holdout_errors(reference, thermal_capacity):
    voltage_errors, temperature_errors = [], []
    first = reference["holdout"][0]
    estimate = first[4]
    previous_time = first[1]
    for soc, time_s, current, measured_v, measured_t, chamber_t in reference["holdout"]:
        resistance = _interpolate(soc, reference["soc"], reference["resistanceOhm"])
        ocv = _interpolate(soc, reference["soc"], reference["ocvV"])
        dt = time_s - previous_time
        previous_time = time_s
        rth = reference["thermalResistanceKW"]
        equilibrium = chamber_t + current**2 * resistance * rth
        estimate = equilibrium + (estimate - equilibrium) * math.exp(-dt / (rth * thermal_capacity))
        voltage_errors.append(abs(ocv - current * resistance - measured_v))
        temperature_errors.append(abs(estimate - measured_t))
    return sum(voltage_errors) / len(voltage_errors), sum(temperature_errors) / len(temperature_errors)


def verify(fixtures: Path, manifest: dict, traces: list[list[float]], runtime: dict) -> dict:
    from . import simscape_pack

    if manifest.get("caseId") == simscape_pack.CASE_ID:
        return simscape_pack.verify(fixtures, manifest, traces, runtime)
    _validate_manifest(fixtures, manifest)
    duration = manifest["durationS"]
    if (runtime.get("models") != 2 or runtime.get("moduleBlock") != MODULE_BLOCK
            or runtime.get("breakerBlock") != BREAKER_BLOCK or runtime.get("inputSha256") != manifest["inputSha256"]
            or not isinstance(runtime.get("version"), str)
            or len(traces) != duration + 1
            or any(len(row) != 11 or row[0] != i or not all(map(math.isfinite, row)) for i, row in enumerate(traces))):
        raise DesignError("invalid_result", "Thiếu bằng chứng runtime hoặc chuỗi dữ liệu Simscape không khớp manifest.")

    current = manifest["currentA"]
    ambient = manifest["ambientK"]
    thermal_cap = manifest["thermalCapacityJK"]
    rth = manifest["thermalResistanceKW"]
    v_error = max(abs(row[1] - row[3] - row[4]) for row in traces)
    i_error = max(abs(row[2] - current) for row in traces)
    soc_error = max(abs(row[i] - (manifest["initialSoc"] - current * row[0] / (3600 * manifest["capacityAh"])))
                    for row in traces for i in (5, 6))
    initial_temp_error = max(abs(traces[0][i] - ambient) for i in (7, 8))
    heat_errors = []
    net_heat = [[], []]
    gross_heat = [[], []]
    for row in traces:
        predicted = [row[2]**2 * _interpolate(row[i], manifest["soc"], manifest["resistanceOhm"]) for i in (5, 6)]
        for j, power in enumerate(predicted):
            temperature = row[7 + j]
            other_temperature = row[8 - j]
            heat_errors.append(abs(power - row[9 + j]))
            gross_heat[j].append(power)
            contact_heat = (temperature - other_temperature) / manifest["intercellResistanceKW"]
            net_heat[j].append(power - (temperature - ambient) / rth - contact_heat)
    residuals = []
    thermal_limits = []
    for j in range(2):
        stored = thermal_cap * (traces[-1][7 + j] - traces[0][7 + j])
        integrated_net = sum((a + b) / 2 for a, b in zip(net_heat[j], net_heat[j][1:]))
        generated = sum((a + b) / 2 for a, b in zip(gross_heat[j], gross_heat[j][1:]))
        residuals.append(abs(stored - integrated_net))
        thermal_limits.append(max(0.01 * generated, 0.01))
    thermal_passed = all(error <= limit for error, limit in zip(residuals, thermal_limits))
    voltage_mae, temperature_mae = _holdout_errors(json.loads(_paths(fixtures)[0].read_bytes()), thermal_cap)

    def check(rule, label, passed, detail):
        return {"id": f"simscape.module.{rule}", "label": label, "status": "pass" if passed else "fail", "detail": detail}

    checks = [
        check("series", "Tổng điện áp và dòng tải", v_error <= 1e-3 and i_error <= 1e-3,
              f"Sai số tối đa tổng áp {v_error:.3g} V và dòng {i_error:.3g} A. Ngưỡng 1 mV và 1 mA."),
        check("soc", "Cân bằng điện lượng", soc_error <= 5e-4,
              f"Lệch SOC tối đa {soc_error * 100:.3g} điểm phần trăm. Ngưỡng 0,05 điểm phần trăm."),
        check("thermal", "Cân bằng nhiệt", thermal_passed and initial_temp_error <= 1e-3 and max(heat_errors) <= 1e-5,
              f"Sai số tối đa theo cell {max(residuals):.4g} J, ngưỡng mỗi cell {thermal_limits[0]:.4g} J. "
              "Đối chiếu nhiệt độ đầu ca, tổn thất I²R và truyền nhiệt giữa hai cell."),
        {"id": "simscape.module.experimental", "label": "Đối chiếu thực nghiệm cấp module", "status": "insufficient",
         "detail": "Đối chiếu cell công khai 1C dùng nhiệt độ ban đầu và nhiệt độ buồng từ phép đo, với điện trở đối lưu giả định. Cần số đo độc lập cấp module."},
    ]
    columns = [
        (1, "module-voltage", "Điện áp module", "V"), (2, "module-current", "Dòng xả module", "A"),
        (3, "cell-1-voltage", "Điện áp Cell 1", "V"), (4, "cell-2-voltage", "Điện áp Cell 2", "V"),
        (5, "cell-1-soc", "SOC Cell 1", "%"), (6, "cell-2-soc", "SOC Cell 2", "%"),
        (7, "cell-1", "Nhiệt độ Cell 1", "°C"), (8, "cell-2", "Nhiệt độ Cell 2", "°C"),
        (9, "cell-1-heat", "Công suất nhiệt Cell 1", "W"), (10, "cell-2-heat", "Công suất nhiệt Cell 2", "W"),
    ]
    step = max(1, math.ceil(duration / 299))
    display_rows = traces[:-1:step] + [traces[-1]]
    series = [{"id": key, "label": label, "xUnit": "s", "yUnit": unit,
               "points": [[row[0], row[i] * 100 if unit == "%" else row[i] - 273.15 if unit == "°C" else row[i]]
                          for row in display_rows]} for i, key, label, unit in columns]
    metrics = [{"label": trace["label"], "value": trace["points"][-1][1], "unit": trace["yUnit"]} for trace in series]
    metrics.extend([{"label": "Sai số điện áp cell 1C giữ riêng (MAE)", "value": voltage_mae, "unit": "V"},
                    {"label": "Sai số nhiệt độ cell 1C giữ riêng (MAE)", "value": temperature_mae, "unit": "°C"}])
    sources = [{"title": "Chen et al. · Dữ liệu LG M50", "url": manifest["electricalSource"]},
               {"title": "Chen et al. · Đặc tính cell LG M50", "url": manifest["geometrySource"]},
               {"title": "Brosa Planella et al. · Nhiệt dung thể tích LG M50", "url": manifest["thermalSource"]}]
    return SolverResult.model_validate({"solver": "simscape", "solverVersion": runtime["version"], "fixtureId": CASE_ID,
        "provenance": sources, "metrics": metrics, "checks": checks, "series": series,
        "thermalCells": manifest["cells"]}).model_dump(by_alias=True, exclude_none=True)


def _bundle(work, output):
    output.mkdir(parents=True, exist_ok=True)
    names = ["manifest.json", "status.json", "traces.csv", "batch.log", "bess_lgm50_testbench.slx", "bess_lgm50_lib.slx",
             "studio_reference_control.m", "check_reference_control.m", "bess_control_scan.m", "bess_reference_control.slx",
             "StudioReferenceControl.st", "module-io.csv"]
    paths = [work / name for name in names]
    paths.extend(p for p in (work / "+bess_lgm50").rglob("*") if p.is_file())
    with TemporaryDirectory(dir=output, prefix=".simscape-") as temp:
        archive = Path(temp) / "artifacts.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
            for path in paths:
                package.write(path, path.relative_to(work))
        path = (output / "simscape-module-2s1p.zip").resolve()
        os.replace(archive, path)
    return str(path)


def execute(fixtures: Path, manifest: dict, output: Path | None = None, *, cancelled=None) -> dict:
    from . import simscape_pack

    if manifest.get("caseId") == simscape_pack.CASE_ID:
        return simscape_pack.execute(fixtures, manifest, output, cancelled=cancelled)
    _validate_manifest(fixtures, manifest)
    _, script = _paths(fixtures)
    with TemporaryDirectory(prefix="bess-simscape-module-") as directory:
        work = Path(directory)
        shutil.copyfile(script, work / script.name)
        control_scan = script.with_name("bess_control_scan.m")
        shutil.copyfile(control_scan, work / control_scan.name)
        (work / "manifest.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        (work / "studio_reference_control.m").write_text(matlab_function(), encoding="utf-8")
        (work / "check_reference_control.m").write_text(matlab_test(), encoding="utf-8")
        (work / "StudioReferenceControl.st").write_text(structured_text(), encoding="utf-8")
        (work / "module-io.csv").write_text(control_artifacts()["ioCsv"], encoding="utf-8")
        run_matlab_batch(work, "bess_module_2s1p", cancelled=cancelled)
        try:
            runtime = json.loads((work / "status.json").read_bytes())
            with (work / "traces.csv").open(encoding="utf-8", newline="") as file:
                traces = [[float(value) for value in row] for row in csv.reader(file)]
        except (OSError, ValueError) as error:
            raise DesignError("invalid_result", "MATLAB chưa ghi đủ artifact của ca 2S1P.") from error
        output_data = {"inputSha256": manifest["inputSha256"], "result": verify(fixtures, manifest, traces, runtime),
                       "traces": traces, "runtime": runtime}
        if output is not None:
            output_data["artifactPath"] = _bundle(work, output)
        return output_data
