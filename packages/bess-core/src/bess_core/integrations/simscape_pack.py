"""Registered 4S2P Simscape case bound to a Topwell assembly draft."""

import csv
from itertools import pairwise
import json
import math
import re
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from ..electrical_design import netlist_artifact
from ..models import DesignError, Fixture
from ..pack_assembly import TOPWELL_CELL_LABEL, TOPWELL_SIZE_MM, TOPWELL_SOURCE
from ..simulations import SolverResult, input_digest
from .simscape import run_matlab_batch


CASE_ID = "simscape-topwell-ifr21700-4s2p"
OEM_SOURCE = TOPWELL_SOURCE
MODEL_SOURCE = "https://www.mathworks.com/help/simscape-battery/ref/batteryequivalentcircuit.html"
SCRIPT = "bess_module_4s2p"
MODEL = "bess_topwell_4s2p"
CELL_IDS = [f"cell-{group}-{branch}" for group in range(1, 5) for branch in (1, 2)]
TRACE_COLUMNS = 3 + 4 * len(CELL_IDS)


def _script(fixtures: Path) -> Path:
    return fixtures.resolve().parent / "simulation" / "simscape" / (SCRIPT + ".m")


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _cells_and_nets(design, revision_id):
    cells = sorted((part for part in design.parts if part.kind == "cell"), key=lambda part: part.id)
    hardware = [part for part in design.parts if part.kind in {"tray", "insulator", "busbar"}]
    if ([cell.id for cell in cells] != CELL_IDS or any(part.cad is None for part in hardware)
            or {part.kind for part in hardware} != {"tray", "insulator", "busbar"}
            or sum(part.kind == "busbar" for part in hardware) != 5
            or any(cell.parent_id != "module-pack" or cell.cell_shape != "cylinder"
                   or cell.label != TOPWELL_CELL_LABEL or not cell.cad or cell.cad.source != TOPWELL_SOURCE
                   or any(abs(1000 * size - target) > 1e-4 for size, target in zip(cell.size, TOPWELL_SIZE_MM))
                   for cell in cells)):
        raise DesignError("invalid_case", "Ca Simscape 4S2P cần khay, cách điện, 5 busbar và 8 cell Topwell TWE0501 đã đăng ký.")
    netlist = netlist_artifact(design, revision_id)
    expected = [{"module-pack-negative"}, set(), set(), set(), {"module-pack-positive"}]
    for index, part_id in enumerate(CELL_IDS):
        expected[index // 2].add(part_id + "-negative")
        expected[index // 2 + 1].add(part_id + "-positive")
    nets = {frozenset(net["terminals"]): net["id"] for net in netlist["nets"] if net["complete"]}
    if (len(netlist["nets"]) != 5 or set(nets) != set(map(frozenset, expected))
            or {part.cad.net_id for part in hardware if part.kind == "busbar"} != set(nets.values())):
        raise DesignError("invalid_case", "Netlist của bản nháp không khớp topology 4S2P đã đăng ký.")
    terminals = {port.id: port for port in design.ports}
    for cell in cells:
        for polarity in ("negative", "positive"):
            port = terminals.get(f"{cell.id}-{polarity}")
            if port is None or port.part_id != cell.id or port.polarity != polarity:
                raise DesignError("invalid_case", "Định danh hoặc cực tính cell trong netlist không hợp lệ.")
    thermal_geometry = {}
    for cell in cells:
        primitives = [cell.cad.base, *cell.cad.additions]
        if (cell.cad.cutouts or len(primitives) != 2 or any(item.shape != "cylinder" for item in primitives)
                or any(item.size[0] != item.size[2] for item in primitives)):
            raise DesignError("invalid_case", "Thân và nút cực cell phải khớp hình trụ CAD của ca đã đăng ký.")
        body, button = primitives
        direction = 1 if cell.cad.terminal_up == "positive" else -1
        if (cell.cad.terminal_up is None or any(item.offset[0] != 0 or item.offset[2] != 0 for item in primitives)
                or not math.isclose(body.offset[1] + direction * body.size[1] / 2,
                                    button.offset[1] - direction * button.size[1] / 2, abs_tol=1e-8)):
            raise DesignError("invalid_case", "Thân và nút cực cell phải khớp hình trụ CAD của ca đã đăng ký.")
        thermal_geometry[cell.id] = {
            "volumeM3": math.fsum(math.pi / 4 * item.size[0]**2 * item.size[1] for item in primitives),
            "sideAreaM2": math.fsum(math.pi * item.size[0] * item.size[1] for item in primitives),
        }
    return ([{"id": part.id, "label": part.label, "position": part.position, "size": part.size} for part in cells],
            [{"id": nets[frozenset(group)], "terminals": sorted(group)} for group in expected], netlist["sha256"],
            thermal_geometry)


def compile_case(fixtures: Path, *, revision_id: str, draft_hash: str, design: Fixture, current_a: float,
                 duration_s: int, initial_soc: float, ambient_k: float) -> dict:
    if (not isinstance(revision_id, str) or not revision_id
            or not isinstance(draft_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", draft_hash)
            or not isinstance(design, Fixture)):
        raise DesignError("invalid_case", "Ca Simscape phải được khóa theo revision và mã băm bản nháp.")
    if (type(duration_s) is not int or not 10 <= duration_s <= 600
            or not 0 < current_a <= 6 or not 0.3 <= initial_soc <= 0.8 or not 288.15 <= ambient_k <= 308.15
            or initial_soc - current_a * duration_s / (6 * 3600) < 0.2):
        raise DesignError("invalid_case", "Ca Topwell tham chiếu cần dòng > 0 đến 6 A, 10–600 s, SOC 30–80% và 15–35 °C.")
    cells, nets, net_sha, thermal_geometry = _cells_and_nets(design, revision_id)
    manifest = {"caseId": CASE_ID, "templateVersion": 1, "revisionId": revision_id, "draftHash": draft_hash,
                "netlistSha256": net_sha, "design": design.model_dump(by_alias=True), "cells": cells, "nets": nets,
                "currentA": float(current_a), "durationS": duration_s, "initialSoc": float(initial_soc),
                "ambientK": float(ambient_k), "capacityAh": 3.0, "openCircuitV": 3.2,
                "resistanceOhm": 0.025, "cellMassKg": 0.063, "specificHeatJKgK": 1000.0,
                "ambientCoefficientWM2K": 8.0, "thermalGeometry": thermal_geometry, "topology": "4S2P", "oemSource": OEM_SOURCE,
                "thermalAssumptions": "Nhiệt dung riêng 1000 J/(kg·K), đối lưu 8 W/(m²·K) trên mặt trụ CAD. "
                                      "Busbar lý tưởng; không tính dẫn nhiệt qua gá/cách điện trong ECM.",
                "registeredFilesSha256": input_digest([_script(fixtures)], fixtures.resolve().parent)}
    manifest["inputSha256"] = _digest(manifest)
    return manifest


def _validate_manifest(fixtures, manifest):
    try:
        expected = compile_case(fixtures, revision_id=manifest["revisionId"], draft_hash=manifest["draftHash"],
                                design=Fixture.model_validate(manifest["design"]), current_a=manifest["currentA"],
                                duration_s=manifest["durationS"], initial_soc=manifest["initialSoc"], ambient_k=manifest["ambientK"])
    except (KeyError, TypeError, ValueError) as error:
        raise DesignError("invalid_case", "Manifest Simscape 4S2P thiếu đầu vào đã đăng ký.") from error
    if manifest != expected:
        raise DesignError("invalid_case", "Manifest Simscape 4S2P đã thay đổi sau khi biên dịch.")


def heat_exchange(manifest, traces):
    parts = []
    for index, cell in enumerate(manifest["cells"]):
        volume = manifest["thermalGeometry"][cell["id"]]["volumeM3"]
        watt = [row[4 + 4 * index] ** 2 * manifest["resistanceOhm"] for row in traces]
        energy = math.fsum((a + b) / 2 * (right[0] - left[0]) for (a, b), (left, right) in zip(pairwise(watt), pairwise(traces)))
        parts.append({"partId": cell["id"], "geometry": {"shape": "cylinder", "axis": "y", **cell},
                      "volumeM3": volume, "powerW": watt, "powerDensityWM3": [power / volume for power in watt],
                      "energyJ": energy, "effectiveMaterial": {"volumetricHeatCapacityJKM3":
                          manifest["cellMassKg"] * manifest["specificHeatJKgK"] / volume, "source": manifest["thermalAssumptions"]}})
    payload = {"schemaVersion": 1, "inputSha256": manifest["inputSha256"], "draftHash": manifest["draftHash"],
               "baseRevisionId": manifest["revisionId"], "timeS": [row[0] for row in traces], "parts": parts,
               "ambientK": manifest["ambientK"], "totalEnergyJ": math.fsum(part["energyJ"] for part in parts)}
    payload["sha256"] = _digest(payload)
    return payload


def verify(fixtures: Path, manifest: dict, traces: list[list[float]], runtime: dict) -> dict:
    _validate_manifest(fixtures, manifest)
    length = manifest["durationS"]
    if (runtime.get("models") != len(CELL_IDS) or runtime.get("physicalNets") != 5 or runtime.get("model") != MODEL
            or not isinstance(runtime.get("version"), str)
            or any(runtime.get(key) != manifest[key] for key in ("revisionId", "draftHash", "inputSha256", "netlistSha256"))
            or len(traces) != length + 1
            or any(len(row) != TRACE_COLUMNS or row[0] != index or not all(map(math.isfinite, row))
                   for index, row in enumerate(traces))):
        raise DesignError("invalid_result", "Chuỗi Simscape 4S2P hoặc định danh runtime không khớp bản nháp.")

    current = manifest["currentA"]
    ambient = manifest["ambientK"]
    resistance = manifest["resistanceOhm"]
    thermal_mass = manifest["cellMassKg"] * manifest["specificHeatJKgK"]
    error_i = max(max(abs(row[2] - current), *(abs(sum(row[i:i + 5:4]) - current) for i in range(4, 36, 8)))
                  for row in traces)
    error_v = max(max(abs(row[1] - sum(row[3:32:8])),
                      *(abs(row[i] - row[i + 4]) for i in range(3, 35, 8)),
                      *(abs(row[i] - (manifest["openCircuitV"] - resistance * row[i + 1])) for i in range(3, 35, 4)))
                  for row in traces)
    error_soc = max(abs(row[i] - (manifest["initialSoc"]
                    - current * row[0] / (3600 * 2 * manifest["capacityAh"]))) for row in traces for i in range(5, 35, 4))
    energy_error = []
    for index, i in enumerate(range(6, 35, 4)):
        stored = thermal_mass * (traces[-1][i] - traces[0][i])
        side_area = manifest["thermalGeometry"][CELL_IDS[index]]["sideAreaM2"]
        conductance = manifest["ambientCoefficientWM2K"] * side_area
        net_power = (row[i - 2] ** 2 * resistance - (row[i] - ambient) * conductance for row in traces)
        energy_error.append(abs(stored - math.fsum((a + b) / 2 for a, b in pairwise(net_power))))
    initial_thermal_error = max(abs(traces[0][i] - ambient) for i in range(6, 35, 4))

    def check(rule, label, passed, detail):
        return {"id": f"simscape.pack.{rule}", "label": label, "status": "pass" if passed else "fail", "detail": detail}

    checks = [
        check("netlist", "Cân bằng dòng và áp", error_i <= 0.001 and error_v <= 0.001,
              f"Đối chiếu KCL/KVL và ECM trên 5 net. Sai số tối đa {error_i:.4g} A và {error_v:.4g} V."),
        check("soc", "Cân bằng điện lượng", error_soc <= 0.0005,
              f"Sai số SOC tối đa {error_soc:.4g}."),
        check("energy", "Cân bằng nhiệt", max(energy_error) <= 0.02 and initial_thermal_error <= 0.001,
              f"Sai số cân bằng tích phân lớn nhất {max(energy_error):.4g} J, dùng nhiệt Joule và trao đổi môi trường."),
        {"id": "simscape.pack.experimental", "label": "Đối chiếu OEM và thực nghiệm", "status": "insufficient",
         "detail": "OEM công bố điện áp danh nghĩa, dung lượng và giới hạn trở kháng. "
                   "Ca dùng OCV hằng 3,2 V, R = 25 mΩ minh họa, chưa có OCV(SOC), DCIR(SOC,T), "
                   "thông số nhiệt/tiếp xúc hoặc số đo module. " + manifest["thermalAssumptions"]},
    ]
    step = max(1, math.ceil(length / 299))
    display = traces[:-1:step] + traces[-1:]
    columns = [(1, "module-voltage", "Điện áp module", "V"), (2, "module-current", "Dòng xả module", "A")]
    columns.extend((6 + 4 * i, cell["id"], cell["id"] + " · Nhiệt độ", "°C") for i, cell in enumerate(manifest["cells"]))
    series = [{"id": identifier, "label": label, "xUnit": "s", "yUnit": unit,
               "points": [[row[0], row[index] - 273.15 if unit == "°C" else row[index]] for row in display]}
              for index, identifier, label, unit in columns]
    metrics = [{"label": trace["label"], "value": trace["points"][-1][1], "unit": trace["yUnit"]} for trace in series]
    for index, cell in enumerate(manifest["cells"]):
        metrics.extend((
            {"label": cell["id"] + " · Dòng xả", "value": traces[-1][4 + 4 * index], "unit": "A"},
            {"label": cell["id"] + " · SOC", "value": traces[-1][5 + 4 * index] * 100, "unit": "%"},
        ))
    metrics.append({"label": "Năng lượng nhiệt toàn module", "value": heat_exchange(manifest, traces)["totalEnergyJ"], "unit": "J"})
    return SolverResult.model_validate({"solver": "simscape", "solverVersion": runtime["version"], "fixtureId": CASE_ID,
        "provenance": [{"title": "Topwell IFR21700 TWE0501", "url": OEM_SOURCE},
                       {"title": "MathWorks · Battery Equivalent Circuit", "url": MODEL_SOURCE}],
        "metrics": metrics, "checks": checks, "series": series, "thermalCells": manifest["cells"],
    }).model_dump(by_alias=True, exclude_none=True)


def execute(fixtures: Path, manifest: dict, output: Path | None = None, *, cancelled=None) -> dict:
    _validate_manifest(fixtures, manifest)
    script = _script(fixtures)
    with TemporaryDirectory(prefix="bess-simscape-pack-") as directory:
        work = Path(directory)
        shutil.copyfile(script, work / script.name)
        (work / "manifest.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        run_matlab_batch(work, SCRIPT, cancelled=cancelled)
        try:
            runtime = json.loads((work / "status.json").read_bytes())
            with (work / "traces.csv").open(encoding="utf-8", newline="") as file:
                traces = [list(map(float, row)) for row in csv.reader(file)]
        except (OSError, ValueError) as error:
            raise DesignError("invalid_result", "MATLAB chưa ghi đủ artifact của ca 4S2P.") from error
        result = {"inputSha256": manifest["inputSha256"], "result": verify(fixtures, manifest, traces, runtime),
                  "traces": traces, "runtime": runtime}
        if output is not None:
            output.mkdir(parents=True, exist_ok=True)
            archive = output / "simscape-module-4s2p.zip"
            with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
                for name in ("manifest.json", "status.json", "traces.csv", "batch.log", MODEL + ".slx", script.name):
                    package.write(work / name, name)
            result["artifactPath"] = str(archive.resolve())
        return result
