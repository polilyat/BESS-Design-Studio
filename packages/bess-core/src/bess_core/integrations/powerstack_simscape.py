"""The registered 64S1P research test is linked to Studio CAD by physical cell ID."""

import csv
import json
import math
import re
import shutil
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from ..evidence_digest import canonical_digest
from ..models import DesignError, Fixture
from ..powerstack_pack import PACK_DOMAIN, PACKS, cell_ids, dc_links
from ..simulations import input_digest
from .simscape import run_matlab_batch


CASE_ID = "simscape-powerstack-bath-lic-64s1p"
SCRIPT = "bess_powerstack_pack"
CONTROL = "bess_powerstack_control"
MODEL = "bess_lic_64s1p"
CONTROL_MODEL = "bess_pack_bmu_ems"
MODEL_SOURCE = "https://www.mathworks.com/help/simscape-battery/ref/batteryequivalentcircuit.html"
CELL_COUNT = 64
DURATION = 90
PROFILE = [[0, 0], [5, 56], [25, 56], [30, 0], [40, 0], [45, -56], [65, -56], [70, 0], [90, 0]]
LIMITS = {"minV": 2.7, "maxV": 3.55, "maxK": 313.15, "maxAgeS": 2.0, "balanceDeltaV": 0.015,
          "dischargeA": 84.0, "chargeA": 56.0}
CONTROL_SCENARIOS = ["Giới hạn dòng xả", "Quá áp", "Giữ khóa", "Reset sau quá áp", "Thấp áp",
                     "Reset sau thấp áp", "Quá nhiệt", "Reset sau quá nhiệt", "Lỗi cảm biến",
                     "Reset sau lỗi cảm biến", "Mất truyền thông", "Reset sau mất truyền thông",
                     "Dữ liệu quá hạn", "Reset sau dữ liệu quá hạn", "Cân bằng và giới hạn sạc", "Điều phối theo công suất"]
TRACE_WIDTH = 3 + 5 * CELL_COUNT


def _inputs(fixtures):
    directory = fixtures.resolve().parent / "simulation/simscape"
    return [fixtures.resolve() / "simulation/powerstack-bath-lic.json", directory / (SCRIPT + ".m"),
            directory / (CONTROL + ".m")]


def _pack(design, pack_id):
    part_ids = list(cell_ids(pack_id))
    parts = {part.id: part for part in design.parts}
    selected = sorted(part.id for part in design.parts if part.parent_id == pack_id and part.kind == "cell")
    if (pack_id not in parts or selected != part_ids or f"{pack_id}-fuse" not in parts
            or parts[f"{pack_id}-fuse"].parent_id != pack_id or parts[f"{pack_id}-fuse"].kind != "fuse"):
        raise DesignError("invalid_case", "Ca 64S1P cần đủ 64 cell và cầu chì thuộc pack.")
    cells = []
    terminals = {port.id: port for port in design.ports}
    for cell_id in part_ids:
        cell = parts[cell_id]
        if cell.cad is None or cell.cell_shape != "box":
            raise DesignError("invalid_case", f"Thiếu khối CAD lăng trụ cho {cell_id}.")
        for suffix, polarity in (("P", "positive"), ("N", "negative")):
            port = terminals.get(f"{cell_id}-{suffix}")
            if not port or port.part_id != cell_id or port.polarity != polarity or port.domain != PACK_DOMAIN:
                raise DesignError("invalid_case", f"Sai đầu cực {polarity} tại {cell_id}.")
        cells.append({"id": cell_id, "label": cell.label, "position": cell.position, "size": cell.size})

    expected = {ident: frozenset((start, end)) for ident, start, end in dc_links(pack_id)}
    own = [item for item in design.connections if item.domain == PACK_DOMAIN and item.id.startswith(pack_id + "-")]
    if len(own) != len(expected) or {item.id: frozenset((item.from_port_id, item.to_port_id))
                                     for item in own} != expected:
        raise DesignError("invalid_case", "Netlist CAD thiếu nối tiếp, cực ra hoặc mạch cầu chì của pack.")
    for suffix, owner in (("BAT−", pack_id), ("BAT+", pack_id),
                          ("fuse-in", f"{pack_id}-fuse"), ("fuse-out", f"{pack_id}-fuse")):
        port = terminals.get(f"{pack_id}-{suffix}")
        if not port or port.part_id != owner or port.domain != PACK_DOMAIN:
            raise DesignError("invalid_case", f"Sai đầu cực {suffix} của {pack_id}.")
    cell_ports = {f"{part_id}-{suffix}" for part_id in part_ids for suffix in ("P", "N")}
    if any(item.domain == PACK_DOMAIN and item.id not in expected
           and (item.from_port_id in cell_ports or item.to_port_id in cell_ports) for item in design.connections):
        raise DesignError("invalid_case", "Một đầu cực cell có nhánh DC ngoài topology 64S1P.")
    return cells, [{"id": ident, "terminals": [start, end]} for ident, start, end in dc_links(pack_id)]


def compile_case(fixtures: Path, *, revision_id, draft_hash, design: Fixture, pack_id):
    if (not isinstance(revision_id, str) or not revision_id or not isinstance(draft_hash, str)
            or not re.fullmatch(r"[0-9a-f]{64}", draft_hash) or not isinstance(design, Fixture)
            or pack_id not in PACKS):
        raise DesignError("invalid_case", "Ca Simscape phải khóa theo pack, revision và mã băm bản nháp.")
    cells, nets = _pack(design, pack_id)
    paths = _inputs(fixtures)
    number = int(pack_id[-1])
    channels = {f"{pack_id}-coolant-channel-{i}" for i in range(1, 5)}
    channel_x = sorted(part.position[0] for part in design.parts if part.id in channels and part.parent_id == pack_id)
    if len(channel_x) != 4 or len(set(channel_x)) != 4:
        raise DesignError("invalid_case", "Thiếu bốn kênh lạnh CAD để nhận dạng đường truyền nhiệt từng cell.")
    conductance = [0.6 + 0.05 * min(range(4), key=lambda index: abs(cell["position"][0] - channel_x[index]))
                   for cell in cells]
    data = {"caseId": CASE_ID, "templateVersion": 1, "packId": pack_id, "revisionId": revision_id,
            "draftHash": draft_hash, "caseType": "research", "netlistSha256": canonical_digest(nets),
            "design": design.model_dump(by_alias=True), "cells": cells, "nets": nets,
            "cellData": json.loads(paths[0].read_bytes()), "durationS": DURATION, "profile": PROFILE,
            "initialSoc": 0.5 + 0.005 * (number - 1), "coolantK": 298.15 + 0.25 * (number - 1),
            "thermalMassJK": 5000.0, "fuseOhm": 0.0001, "thermalConductanceWK": conductance,
            "valueBasis": "Dữ liệu điện Bath 280 Ah. Điều kiện làm mát, điện trở cầu chì và nhiệt dung là giả định nghiên cứu.",
            "controlLimits": LIMITS, "registeredFilesSha256": input_digest(paths, fixtures.resolve().parent)}
    data["inputSha256"] = canonical_digest(data)
    return data


def _validate(fixtures, manifest):
    try:
        expected = compile_case(fixtures, revision_id=manifest["revisionId"], draft_hash=manifest["draftHash"],
                                design=Fixture.model_validate(manifest["design"]), pack_id=manifest["packId"])
    except (KeyError, ValueError, TypeError) as error:
        raise DesignError("invalid_case", "Manifest ca 64S1P không đúng định dạng.") from error
    submitted = {key: item for key, item in manifest.items() if key != "inputSha256"}
    if manifest != expected or canonical_digest(submitted) != expected["inputSha256"]:
        raise DesignError("invalid_case", "Đầu vào ca 64S1P đã đổi sau khi biên dịch.")


def _sample(points, parameter):
    for (x1, y1), (x2, y2) in pairwise(points):
        if parameter <= x2:
            return y1 + (y2 - y1) * (parameter - x1) / (x2 - x1)
    return points[-1][1]


def _lookup(matrix, soc_grid, temp_grid, soc, temperature):
    # Runtime is checked inside the identified SOC and temperature ranges.
    soci = next(index for index in range(len(soc_grid) - 1) if soc <= soc_grid[index + 1])
    tempi = next(index for index in range(len(temp_grid) - 1) if temperature <= temp_grid[index + 1])
    a = (soc - soc_grid[soci]) / (soc_grid[soci + 1] - soc_grid[soci])
    b = (temperature - temp_grid[tempi]) / (temp_grid[tempi + 1] - temp_grid[tempi])
    low = (1 - b) * matrix[soci][tempi] + b * matrix[soci][tempi + 1]
    high = (1 - b) * matrix[soci + 1][tempi] + b * matrix[soci + 1][tempi + 1]
    return (1 - a) * low + a * high


def _ecm_error(data, traces, voltage_columns):
    residual_v = residual_w = 0.0
    for i in voltage_columns:
        rc = previous_target = 0.0
        for sample, row in enumerate(traces):
            voltage, current, soc, temp, heat = row[i:i + 5]
            r0, r1, tau = [_lookup(data[name], data["resistanceSoc"], data["temperatureK"], soc, temp)
                           for name in ("r0Ohm", "r1Ohm", "tau1S")]
            ocv = _lookup(data["ocvV"], data["ocvSoc"], data["temperatureK"], soc, temp)
            target = current * r1
            if sample:
                decay = math.exp(-1 / tau)
                rc = decay * rc + (1 - decay) * (previous_target + target) / 2
            previous_target = target
            entropy = _sample(list(zip(data["ocvSoc"], data["entropyVK"])), soc)
            residual_v = max(residual_v, abs(voltage - (ocv - current * r0 - rc)))
            residual_w = max(residual_w, abs(heat - (current**2 * r0 + rc**2 / r1 - current * temp * entropy)))
    return residual_v, residual_w


def _integral(values):
    return math.fsum((left + right) / 2 for left, right in pairwise(values))


def heat_exchange(manifest, traces):
    parts = []
    for index, cell in enumerate(manifest["cells"]):
        volume = math.prod(cell["size"])
        watts = [row[7 + 5 * index] for row in traces]
        parts.append({"partId": cell["id"], "geometry": {"shape": "box", **cell}, "volumeM3": volume,
                      "powerW": watts, "powerDensityWM3": [value / volume for value in watts],
                      "energyJ": _integral(watts), "temperatureC": [row[6 + 5 * index] - 273.15 for row in traces],
                      "effectiveMaterial": {"volumetricHeatCapacityJKM3": manifest["thermalMassJK"] / volume,
                                            "source": manifest["valueBasis"]}})
    data = {"schemaVersion": 1, "baseRevisionId": manifest["revisionId"], "draftHash": manifest["draftHash"],
            "inputSha256": manifest["inputSha256"], "packId": manifest["packId"], "ambientK": manifest["coolantK"],
            "timeS": [row[0] for row in traces], "parts": parts,
            "totalEnergyJ": math.fsum(item["energyJ"] for item in parts)}
    return {**data, "sha256": canonical_digest(data)}


def _expected_controls(voltage):
    # Script stimuli: healthy, overvoltage, latched, reset, undervoltage, reset,
    # overtemperature, reset, sensor loss, reset, comm loss, reset, stale, reset,
    # balance and charge clamp. Each stimulus has its own one-second scan.
    return [
        [84, 56, 84, 0, 0], [0, 0, 0, 1, 0], [0, 0, 0, 1, 0],
        [84, 56, 50, 0, 0], [0, 0, 0, 1, 0], [84, 56, 50, 0, 0],
        [0, 0, 0, 1, 0], [84, 56, 50, 0, 0], [0, 0, 0, 1, 0], [84, 56, 50, 0, 0],
        [0, 0, 0, 1, 0], [84, 56, 50, 0, 0], [0, 0, 0, 1, 0], [84, 56, 50, 0, 0],
        [84, 56, -56, 0, 1], [84, 56, -min(56, 2000 / voltage), 0, 0],
    ]


def _checks(manifest, traces, runtime):
    positive = [3 + i * 5 for i in range(CELL_COUNT)]
    error_i = max(max(abs(row[2] - _sample(PROFILE, row[0])),
                      *(abs(row[i + 1] - row[2]) for i in positive)) for row in traces)
    error_v = max(abs(row[1] + manifest["fuseOhm"] * row[2] - sum(row[i] for i in positive)) for row in traces)
    ecm_v, ecm_w = _ecm_error(manifest["cellData"], traces, positive)
    charge = 0.0
    error_soc = 0.0
    for old, row in pairwise(traces):
        charge += (old[2] + row[2]) / 2
        soc = manifest["initialSoc"] - charge / (3600 * manifest["cellData"]["capacityAh"])
        error_soc = max(error_soc, *(abs(soc - row[i + 2]) for i in positive))
    k = manifest["thermalConductanceWK"]
    ambient = manifest["coolantK"]
    error_energy = []
    for index, i in enumerate(positive):
        stored = manifest["thermalMassJK"] * (traces[-1][i + 3] - traces[0][i + 3])
        net = _integral(row[i + 4] - k[index] * (row[i + 3] - ambient) for row in traces)
        gross_heat = _integral(abs(row[i + 4]) for row in traces)
        error_energy.append((abs(net - stored), max(0.08, 0.01 * gross_heat)))
    controls = runtime["controls"]
    expected = _expected_controls(sum(traces[0][i] for i in positive))
    control_match = len(controls) == len(expected) and all(len(actual) == 5
        and all(math.isfinite(a) and abs(a - b) < 0.00001 for a, b in zip(actual, target))
        for actual, target in zip(controls, expected))
    initial_ok = all(abs(traces[0][i + 2] - manifest["initialSoc"]) <= 1e-6
                     and abs(traces[0][i + 3] - ambient) <= 1e-5 for i in positive)
    checks = [
        ("netlist", "KCL/KVL · 64S1P", error_i <= 0.002 and error_v <= 0.02,
         f"Sai số dòng tối đa {error_i:.4g} A và áp tối đa {error_v:.4g} V."),
        ("cell-model", "Đối chiếu mô hình điện–nhiệt theo dữ liệu Bath", ecm_v <= 0.004 and ecm_w <= 0.08,
         f"Kiểm ECM độc lập trên lưới 1 s. Sai khác lớn nhất {ecm_v:.4g} V và {ecm_w:.4g} W."),
        ("soc", "Cân bằng điện lượng", error_soc <= 0.0001 and initial_ok, f"Sai số SOC tối đa {error_soc:.4g}."),
        ("energy", "Cân bằng nhiệt", all(error <= tolerance for error, tolerance in error_energy),
         f"Sai số tích phân nhiệt từng cell tối đa {max(error for error, _ in error_energy):.4g} J. "
         "Ngưỡng lưới một giây bằng 1% tích phân trị tuyệt đối của nhiệt hoặc tối thiểu 0,08 J."),
        ("controls", "BMU và bộ thử EMS trong Simulink", control_match,
         "16 chu kỳ kiểm giới hạn, quá áp/thấp áp, quá nhiệt, lỗi cảm biến, mất liên lạc, dữ liệu cũ, reset và cân bằng.")
    ]
    return [{"id": f"powerstack.simscape.{ident}", "label": label, "status": "pass" if passed else "fail",
             "detail": detail} for ident, label, passed, detail in checks] + [
        {"id": "powerstack.simscape.oem", "label": "Đối chiếu độc lập với pack Sungrow", "status": "insufficient",
         "detail": manifest["valueBasis"] + " Cần đặc tính đúng mã cell, vòng làm mát và phép đo pack."}]


def verify(fixtures: Path, manifest, traces, runtime):
    _validate(fixtures, manifest)
    try:
        valid = (runtime.get("models") == CELL_COUNT and runtime.get("physicalNets") == CELL_COUNT + 2
                 and runtime.get("model") == MODEL and runtime.get("controlModel") == CONTROL_MODEL
                 and isinstance(runtime.get("version"), str) and len(runtime["version"]) < 120
                 and all(runtime.get(key) == manifest[key] for key in
                         ("revisionId", "draftHash", "inputSha256", "netlistSha256", "packId"))
                 and len(traces) == DURATION + 1
                 and all(len(row) == TRACE_WIDTH and row[0] == index and all(map(math.isfinite, row))
                         for index, row in enumerate(traces))
                 and all(2.0 <= row[3 + i * 5] <= 4.0 and 0.1 <= row[5 + i * 5] <= 0.9
                         and 288.15 <= row[6 + i * 5] <= 308.15 for row in traces for i in range(CELL_COUNT))
                 and isinstance(runtime["controls"], list) and all(isinstance(row, list) for row in runtime["controls"]))
        checks = _checks(manifest, traces, runtime) if valid else None
    except (TypeError, KeyError, ValueError) as error:
        raise DesignError("invalid_result", "Dữ liệu Simscape không đúng định dạng ca 64S1P.") from error
    if checks is None:
        raise DesignError("invalid_result", "Chuỗi Simscape 64S1P hoặc định danh runtime không khớp bản nháp.")
    heat = heat_exchange(manifest, traces)
    min_t = [min(row[6::5]) - 273.15 for row in traces]
    max_t = [max(row[6::5]) - 273.15 for row in traces]
    series = [{"id": key, "label": label, "xUnit": "s", "yUnit": unit,
               "points": [[row[0], value] for row, value in zip(traces, values)]}
              for key, label, unit, values in (
                  ("pack-voltage", "Điện áp pack", "V", [row[1] for row in traces]),
                  ("pack-current", "Dòng pack", "A", [row[2] for row in traces]),
                  ("pack-soc", "SOC cell trung bình", "%", [100 * sum(row[5::5]) / CELL_COUNT for row in traces]),
                  ("cell-min-t", "Nhiệt độ cell thấp nhất", "°C", min_t),
                  ("cell-max-t", "Nhiệt độ cell cao nhất", "°C", max_t))]
    electrical = []
    for index, cell in enumerate(manifest["cells"]):
        column = 3 + index * 5
        voltages = [row[column] for row in traces]
        electrical.append({"partId": cell["id"], "minVoltageV": min(voltages), "maxVoltageV": max(voltages),
                           "finalSoc": traces[-1][column + 2]})
    return {"solver": "simscape", "solverVersion": runtime["version"], "fixtureId": CASE_ID,
            "packId": manifest["packId"], "revisionId": manifest["revisionId"],
            "inputSha256": manifest["inputSha256"], "draftHash": manifest["draftHash"],
            "caseType": "research", "provenance": [{"title": manifest["cellData"]["source"]["title"],
                "url": manifest["cellData"]["source"]["url"]}, {"title": "MathWorks · Battery Equivalent Circuit", "url": MODEL_SOURCE}],
            "valueBasis": manifest["valueBasis"], "metrics": [
                {"label": "Số cell trong mô hình", "value": CELL_COUNT, "unit": "cell"},
                {"label": "Dung lượng cell nguồn", "value": manifest["cellData"]["capacityAh"], "unit": "Ah"},
                {"label": "Nhiệt độ cell đỉnh", "value": max(max_t), "unit": "°C"},
                {"label": "Chênh nhiệt lớn nhất", "value": max(a-b for a, b in zip(max_t,min_t)), "unit": "K"},
                {"label": "Nhiệt có dấu toàn pack", "value": heat["totalEnergyJ"], "unit": "J"}],
            "checks": checks, "series": series, "thermalCells": manifest["cells"], "heatExchange": heat,
            "cellElectrical": electrical,
            "controls": {"scanPeriodS": 1, "outputColumns": ["dischargeLimitA", "chargeLimitA", "dispatchA", "latched", "balanceCount"],
                         "scenarios": CONTROL_SCENARIOS, "scans": runtime["controls"], "limits": manifest["controlLimits"]}}


def verify_cabinet(results):
    """Replay a single EMS current command through the four series packs."""
    packs = sorted(results, key=lambda value: value["packId"])
    if (tuple(item["packId"] for item in packs) != PACKS
            or len({(item["revisionId"], item["draftHash"], item["caseType"]) for item in packs}) != 1
            or len({item["inputSha256"] for item in packs}) != 4
            or any(item["fixtureId"] != CASE_ID or any(check["status"] == "fail" for check in item["checks"])
                   for item in packs)):
        raise DesignError("invalid_result", "EMS cần bốn kết quả pack đã kiểm của cùng một bản nháp.")
    voltage_v = math.fsum(item["series"][0]["points"][0][1] for item in packs)
    # Exercise each physical pack independently as the limiting one, using the
    # measured control outputs from its own overvoltage scenario.
    healthy = [(item["packId"], *item["controls"]["scans"][0][:2]) for item in packs]
    cases = [("charge", -80_000., healthy), ("discharge", 100_000., healthy)]
    for index, item in enumerate(packs):
        limited = healthy.copy()
        limited[index] = (item["packId"], *item["controls"]["scans"][1][:2])
        cases.append((f"{item['packId']}-fault", 50_000., limited))
    scenarios = []
    for label, request_w, limits in cases:
        target_a = request_w / voltage_v
        limiting = min(limits, key=lambda item: item[1] if target_a >= 0 else item[2])
        applied_a = min(limiting[1], max(-min(item[2] for item in limits), target_a))
        comparisons = [(-charge <= applied_a <= discharge) for _, discharge, charge in limits]
        scenarios.append({"id": label, "requestW": request_w, "appliedW": applied_a * voltage_v,
                          "currentA": applied_a, "limitingPackId": limiting[0],
                          "status": "pass" if all(comparisons) and applied_a == (
                              84 if label == "discharge" else -56 if label == "charge" else 0) else "fail"})
    binding = packs[0]
    check = {"id": "powerstack.ems", "label": "Điều phối dòng chung qua bốn pack",
             "status": "pass" if all(row["status"] == "pass" for row in scenarios) else "fail",
             "detail": "Hai lệnh công suất chạm giới hạn và bốn ca lỗi riêng. Lỗi ở một pack khóa dòng toàn tủ."}
    data = {"revisionId": binding["revisionId"], "draftHash": binding["draftHash"], "caseType": binding["caseType"],
            "inputs": {item["packId"]: item["inputSha256"] for item in packs}, "initialVoltageV": voltage_v,
            "checks": [check], "scenarios": scenarios}
    return {**data, "sha256": canonical_digest(data)}


def execute(fixtures: Path, manifest, output=None, *, cancelled=None):
    _validate(fixtures, manifest)
    with TemporaryDirectory(prefix="bess-lic-64s-") as directory:
        work = Path(directory)
        for script in _inputs(fixtures)[1:]:
            shutil.copyfile(script, work / script.name)
        (work / "manifest.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        run_matlab_batch(work, SCRIPT, cancelled=cancelled)
        try:
            runtime = json.loads((work / "status.json").read_bytes())
            with (work / "traces.csv").open(encoding="utf-8", newline="") as file:
                traces = [list(map(float, row)) for row in csv.reader(file)]
        except (OSError, ValueError) as error:
            raise DesignError("invalid_result", "MATLAB chưa ghi đủ artifact của ca 64S1P.") from error
        verify(fixtures, manifest, traces, runtime)
        result = {"inputSha256": manifest["inputSha256"], "traces": traces, "runtime": runtime}
        if output is not None:
            output.mkdir(parents=True, exist_ok=True)
            archive = output / f"simscape-{manifest['packId']}-64s1p.zip"
            with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
                for name in ("manifest.json", "status.json", "traces.csv", "batch.log", MODEL + ".slx",
                             CONTROL_MODEL + ".slx", SCRIPT + ".m", CONTROL + ".m"):
                    package.write(work / name, name)
            result["artifactPath"] = str(archive.resolve())
        return result
