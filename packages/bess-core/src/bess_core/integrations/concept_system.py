"""Compile registered cell-bank electrical and cooling cases from attributed inputs."""

import csv
import json
import math
import shutil
from hashlib import sha256
from itertools import combinations, pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, model_validator

from ..evidence_digest import canonical_digest
from ..models import DesignError, Fixture, Identifier, Model, Point
from . import openfoam_cooling, simscape_pack
from .simscape import run_matlab_batch


SIMSCAPE_CASE = "concept-cell-bank-ecm-v1"
OPENFOAM_CASE = "concept-cell-bank-cooling-v1"
REFERENCE_COOLING_CASE = "concept-water-channel-reference-v1"
REFERENCE_COOLING_LABEL = "Ca chuẩn kênh nước (miền lý tưởng)"
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Source = Annotated[str, Field(pattern=r"^attachment:[0-9a-f]{64}$")]
CellSize = Annotated[FiniteFloat, Field(ge=0.003, le=0.30)]


class Electrical(Model):
    capacity_ah: Annotated[FiniteFloat, Field(ge=0.1, le=800)]
    open_circuit_v: Annotated[FiniteFloat, Field(ge=0.5, le=5)]
    resistance_ohm: Annotated[FiniteFloat, Field(ge=0.00001, le=1)]
    cell_mass_kg: Annotated[FiniteFloat, Field(ge=0.005, le=50)]
    specific_heat_j_kg_k: Annotated[FiniteFloat, Field(ge=200, le=5000)]
    ambient_coefficient_wm2k: Annotated[FiniteFloat, Field(ge=0.1, le=250)] = Field(alias="ambientCoefficientWM2K")
    current_a: Annotated[FiniteFloat, Field(gt=0, le=800)]
    duration_s: Annotated[int, Field(ge=10, le=120)]
    initial_soc: Annotated[FiniteFloat, Field(ge=0.20, le=0.95)]
    ambient_k: Annotated[FiniteFloat, Field(ge=273.15, le=323.15)]


class Cooling(Model):
    fluid: Literal["air", "water"]
    inlet_velocity_ms: Annotated[FiniteFloat, Field(ge=0.015, le=0.8)] = Field(alias="inletVelocityMS")
    inlet_temperature_c: Annotated[FiniteFloat, Field(ge=18, le=32)]
    heat_w_per_cell: Annotated[FiniteFloat, Field(gt=0, le=20)] | None = None


class Request(Model):
    part_id: Identifier
    series_cells: Annotated[int, Field(ge=1, le=24)]
    parallel_cells: Annotated[int, Field(ge=1, le=24)]
    cell_size_m: Annotated[list[CellSize], Field(min_length=3, max_length=3)]
    cell_gap_m: Annotated[FiniteFloat, Field(ge=0.0005, le=0.1)]
    electrical: Electrical | None = None
    cooling: Cooling | None = None

    @model_validator(mode="after")
    def bounded_topology(self):
        if self.series_cells * self.parallel_cells > 24:
            raise ValueError("The registered cell bank accepts up to 24 cells.")
        if self.electrical is None and self.cooling is None:
            raise ValueError("Provide electrical or cooling inputs for the cell bank.")
        return self


class Bank(Model):
    id: Identifier
    position_m: list[FiniteFloat] = Field(min_length=3, max_length=3)
    size_m: list[Annotated[FiniteFloat, Field(gt=0)]] = Field(min_length=3, max_length=3)
    component_version: Digest


class CaseScope(Model):
    revision_id: Identifier
    draft_hash: Digest
    source_id: Source
    bank: Bank
    request: Request


class CoolingCell(Model):
    id: Identifier
    position: Point
    size: Annotated[list[CellSize], Field(min_length=3, max_length=3)]


class ReferenceCoolingScope(Model):
    revision_id: Identifier
    draft_hash: Digest
    tray_id: Identifier
    component_version: Digest
    cells: Annotated[list[CoolingCell], Field(min_length=2, max_length=2)]


def _freeze(manifest):
    return {**manifest, "inputSha256": canonical_digest(manifest)}


def _cells(scope):
    bank, request = scope.bank, scope.request
    x, y, z = request.cell_size_m
    pitch_x, pitch_z = x + request.cell_gap_m, z + request.cell_gap_m
    across = x + (request.series_cells - 1) * pitch_x
    depth = z + (request.parallel_cells - 1) * pitch_z
    if any(dimension > available for dimension, available in zip((across, y, depth), bank.size_m)):
        raise DesignError("invalid_case", "Lưới cell khai báo không vừa bao hình học của cụm pin.")
    cx, cy, cz = bank.position_m
    return [{"id": f"cell-{group + 1}-{branch + 1}", "position": [
        round(cx + (group - (request.series_cells - 1) / 2) * pitch_x, 10), cy,
        round(cz + (branch - (request.parallel_cells - 1) / 2) * pitch_z, 10)], "size": request.cell_size_m}
        for group in range(request.series_cells) for branch in range(request.parallel_cells)]


def _simscape(scope, script_hash):
    request = scope.request
    inputs = request.electrical
    branch_current = inputs.current_a / request.parallel_cells
    if (inputs.open_circuit_v <= inputs.resistance_ohm * branch_current or
            inputs.initial_soc - branch_current * inputs.duration_s / (3600 * inputs.capacity_ah) < 0.1):
        raise DesignError("invalid_case", "Tải và thời lượng khai báo làm điện áp không dương hoặc SOC xuống dưới 10%.")
    cells = _cells(scope)
    groups = [["module-pack-negative"], *[[] for _ in range(request.series_cells - 1)], ["module-pack-positive"]]
    for index, cell in enumerate(cells):
        group = index // request.parallel_cells
        groups[group].append(cell["id"] + "-negative")
        groups[group + 1].append(cell["id"] + "-positive")
    nets = [{"id": f"net-{index}", "terminals": sorted(terminals)} for index, terminals in enumerate(groups)]
    x, y, z = request.cell_size_m
    side_area = 2 * (x * y + y * z + x * z)
    return _freeze({**scope.model_dump(by_alias=True, exclude_none=True), "caseId": SIMSCAPE_CASE,
                    "scriptSha256": script_hash, "cells": cells, "nets": nets, "netlistSha256": canonical_digest(nets),
                    "thermalGeometry": {cell["id"]: {"sideAreaM2": side_area} for cell in cells},
                    **inputs.model_dump(by_alias=True)})


def _openfoam(scope, heat, simscape_sha=None):
    cooling = scope.request.cooling
    source = f"Nhiệt bình phương dòng từ ca Simscape {simscape_sha}" if simscape_sha else scope.source_id
    case = openfoam_cooling.compile_case(scope.revision_id, _cells(scope), fluid=cooling.fluid,
        inlet_velocity_m_s=cooling.inlet_velocity_ms, inlet_temperature_c=cooling.inlet_temperature_c,
        heat_w_by_part=heat, heat_source=source)
    return _freeze({**scope.model_dump(by_alias=True, exclude_none=True), "caseId": OPENFOAM_CASE,
                    "openfoam": case, "simscapeSha256": simscape_sha})


def _reference_openfoam(scope):
    inputs = scope.model_dump(by_alias=True)
    case = openfoam_cooling.compile_case(scope.revision_id, inputs["cells"], fluid="water",
        inlet_velocity_m_s=.04, inlet_temperature_c=25, heat_w_by_part=dict.fromkeys((cell.id for cell in scope.cells), 3.0),
        heat_source="Điều kiện biên giả định cho ca chuẩn: nước 25 °C ở 0,04 m/s và 3 W mỗi cell.")
    return _freeze({**inputs, "caseId": REFERENCE_COOLING_CASE, "label": REFERENCE_COOLING_LABEL, "openfoam": case})


def _cell_gap(left, right):
    if not math.isclose(left.position[1] - left.size[1] / 2, right.position[1] - right.size[1] / 2, abs_tol=1e-7):
        return math.inf
    gaps = [abs(left.position[i] - right.position[i]) - (left.size[i] + right.size[i]) / 2 for i in (0, 2)]
    return round(max(gaps), 10) if min(gaps) < 0 < max(gaps) else math.inf


def reference_cooling(design: Fixture, revision_id, draft_hash):
    """Bind the registered heated-wall case to a pair of adjacent CAD cell envelopes."""
    trays = sorted((part for part in design.parts if part.kind == "tray" and part.cad and part.component_version),
                   key=lambda part: part.id)
    for tray in trays:
        assembly = {tray.id, tray.parent_id} - {None}
        if not any(part.kind == "cold-plate" and part.cad and part.parent_id in assembly for part in design.parts):
            continue
        cells = sorted((part for part in design.parts if part.kind == "cell" and part.cad and part.parent_id in assembly),
                       key=lambda part: part.id)
        pair = min(combinations(cells, 2), key=lambda pair: _cell_gap(*pair), default=None)
        if pair is None or not math.isfinite(_cell_gap(*pair)):
            continue
        try:
            scope = ReferenceCoolingScope(revisionId=revision_id, draftHash=draft_hash, trayId=tray.id,
                componentVersion=tray.component_version,
                cells=[CoolingCell(id=part.id, position=part.position, size=part.size) for part in pair])
            case = _reference_openfoam(scope)
        except (DesignError, ValueError):
            continue
        return {"kind": "openfoam", "partId": tray.id, "manifest": case}
    return None


def _scope(manifest):
    keys = ("revisionId", "draftHash", "sourceId", "bank", "request")
    return CaseScope.model_validate({key: manifest[key] for key in keys})


def _script(fixtures):
    return Path(fixtures).resolve().parent / "simulation" / "simscape" / (simscape_pack.SCRIPT + ".m")


def select_cases(fixtures, design: Fixture, revision_id, draft_hash, request, *, source_id):
    request = Request.model_validate(request)
    part = next((part for part in design.parts if part.id == request.part_id), None)
    if not part or part.kind != "battery-bank" or not part.component_version or not part.cad:
        raise DesignError("invalid_case", "Chọn cụm pin có CAD và phiên bản linh kiện để biên dịch ca hệ thống.")
    scope = CaseScope.model_validate({"revisionId": revision_id, "draftHash": draft_hash, "sourceId": source_id,
        "bank": {"id": part.id, "positionM": part.position, "sizeM": part.size,
                 "componentVersion": part.component_version}, "request": request})
    cells = _cells(scope)
    jobs, gaps = [], []
    if request.electrical:
        try:
            script_hash = sha256(_script(fixtures).read_bytes()).hexdigest()
            jobs.append({"kind": "simscape", "partId": part.id, "manifest": _simscape(scope, script_hash)})
        except (DesignError, OSError) as error:
            gaps.append(str(error) if isinstance(error, DesignError) else "Thiếu chương trình Simscape đã đăng ký.")
    if request.cooling:
        if request.cooling.heat_w_per_cell:
            try:
                heat = dict.fromkeys((cell["id"] for cell in cells), request.cooling.heat_w_per_cell)
                jobs.append({"kind": "openfoam", "partId": part.id, "manifest": _openfoam(scope, heat)})
            except DesignError as error:
                gaps.append(str(error))
        elif not any(job["kind"] == "simscape" for job in jobs):
            gaps.append("Ca OpenFOAM cần nhiệt trên mỗi cell hoặc ca Simscape tương thích trên cụm pin này.")
    return jobs, gaps


def verify_simscape(manifest, runtime):
    if manifest.get("caseId") != SIMSCAPE_CASE or manifest != _simscape(_scope(manifest), manifest["scriptSha256"]):
        raise DesignError("invalid_case", "Manifest Simscape không khớp ca đã đăng ký.")
    meta, traces = (runtime or {}).get("engine", {}), (runtime or {}).get("traces", [])
    cells, nets = manifest["cells"], manifest["nets"]
    duration = manifest["durationS"]
    identities = ("revisionId", "draftHash", "inputSha256", "netlistSha256")
    if (not isinstance(meta, dict) or not isinstance(meta.get("version"), str) or not meta["version"]
            or meta.get("model") != simscape_pack.MODEL or meta.get("models") != len(cells)
            or meta.get("physicalNets") != len(nets) or any(meta.get(key) != manifest[key] for key in identities)
            or not isinstance(traces, list) or len(traces) != duration + 1
            or any(not isinstance(row, list) or len(row) != 3 + 4 * len(cells) or row[0] != t
                   or any(type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e6 for value in row)
                   for t, row in enumerate(traces))):
        raise DesignError("invalid_result", "Kết quả Simscape thiếu hoặc không khớp revision, cấu hình và thời gian đã khóa.")

    request = _scope(manifest).request
    inputs = request.electrical
    stride = 4 * request.parallel_cells
    indices = range(3, 3 + 4 * len(cells), 4)
    error_i = error_v = error_soc = 0.0
    branch_current = inputs.current_a / request.parallel_cells
    for row in traces:
        error_i = max(error_i, abs(row[2] - inputs.current_a), *[abs(row[i + 1] - branch_current) for i in indices])
        error_v = max(error_v, abs(row[1] - sum(row[3::stride])), *[
            abs(row[i] - (inputs.open_circuit_v - inputs.resistance_ohm * row[i + 1])) for i in indices])
        expected_soc = inputs.initial_soc - branch_current * row[0] / (3600 * inputs.capacity_ah)
        error_soc = max(error_soc, *[abs(row[i + 2] - expected_soc) for i in indices])
    heat = {}
    heat_residual = 0.0
    for cell, i in zip(cells, indices):
        watts = [row[i + 1] ** 2 * inputs.resistance_ohm for row in traces]
        heat[cell["id"]] = math.fsum((a + b) / 2 for a, b in pairwise(watts)) / duration
        conductance = inputs.ambient_coefficient_wm2k * manifest["thermalGeometry"][cell["id"]]["sideAreaM2"]
        net = [power - conductance * (row[i + 3] - inputs.ambient_k) for power, row in zip(watts, traces)]
        stored = inputs.cell_mass_kg * inputs.specific_heat_j_kg_k * (traces[-1][i + 3] - traces[0][i + 3])
        heat_residual = max(heat_residual, abs(stored - math.fsum((a + b) / 2 for a, b in pairwise(net))))

    def check(id_, label, passed, detail):
        return {"id": "concept.simscape." + id_, "label": label, "status": "pass" if passed else "fail", "detail": detail}

    checks = [check("electrical", "Cân bằng dòng và áp", error_i <= 0.001 and error_v <= 0.001,
                    f"Sai số tối đa {error_i:.4g} A và {error_v:.4g} V."),
              check("soc", "Cân bằng điện lượng", error_soc <= 0.0005, f"Sai số SOC tối đa {error_soc:.4g}."),
              check("thermal", "Cân bằng nhiệt", heat_residual <= max(0.02, sum(heat.values()) * duration * .002)
                    and all(abs(traces[0][i + 3] - inputs.ambient_k) <= .001 for i in indices),
                    f"Sai số năng lượng của mỗi cell tối đa {heat_residual:.4g} J."),
              {"id": "concept.simscape.experiment", "label": "Đối chứng cụm pin thật", "status": "insufficient",
               "detail": "Mô hình ECM hằng số với busbar lý tưởng. Cần dữ liệu đo độc lập theo SOC, nhiệt độ và tải."}]
    return {"metrics": {"Điện áp cuối (V)": traces[-1][1], "Dòng tải (A)": traces[-1][2],
                        "Nhiệt độ cell lớn nhất (°C)": max(row[i + 3] for row in traces for i in indices) - 273.15,
                        "Công suất nhiệt trung bình (W)": sum(heat.values())}, "checks": checks, "heatWByPart": heat}


def execute_simscape(fixtures, manifest, output=None, *, cancelled=None):
    script = _script(fixtures)
    if (manifest.get("caseId") != SIMSCAPE_CASE
            or manifest != _simscape(_scope(manifest), sha256(script.read_bytes()).hexdigest())):
        raise DesignError("invalid_case", "Manifest Simscape hoặc chương trình đã đăng ký sai dấu vân tay.")
    with TemporaryDirectory(prefix="bess-concept-ecm-") as directory:
        work = Path(directory)
        shutil.copyfile(script, work / script.name)
        (work / "manifest.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        run_matlab_batch(work, simscape_pack.SCRIPT, cancelled=cancelled)
        try:
            engine = json.loads((work / "status.json").read_bytes())
            with (work / "traces.csv").open(encoding="utf-8", newline="") as file:
                traces = [list(map(float, row)) for row in csv.reader(file)]
        except (ValueError, OSError) as error:
            raise DesignError("invalid_result", "MATLAB chưa ghi đủ dữ liệu đo cho ca cụm pin.") from error
        runtime = {"engine": engine, "traces": traces}
        verify_simscape(manifest, runtime)
        if output is not None:
            output.mkdir(parents=True, exist_ok=True)
            for item in ("status.json", "traces.csv", "batch.log", "manifest.json", simscape_pack.MODEL + ".slx"):
                shutil.copyfile(work / item, output / item)
    return {"runtime": runtime}


def cooling_after_simscape(manifest, verified_report):
    scope = _scope(manifest)
    if (not scope.request.cooling or scope.request.cooling.heat_w_per_cell is not None
            or any(check["status"] == "fail" for check in verified_report["checks"])):
        return None
    case = _openfoam(scope, verified_report["heatWByPart"], manifest["inputSha256"])
    return {"kind": "openfoam", "partId": scope.bank.id, "manifest": case}


def execute_openfoam(manifest, *, cancelled=None):
    case = manifest["openfoam"]
    reference = manifest.get("caseId") == REFERENCE_COOLING_CASE
    if reference:
        keys = ("revisionId", "draftHash", "trayId", "componentVersion", "cells")
        scope = ReferenceCoolingScope.model_validate({key: manifest[key] for key in keys})
        expected = _reference_openfoam(scope)
    else:
        scope = _scope(manifest)
        heat = {item["partId"]: item["heatW"] for item in case["geometry"]["parts"]}
        simscape = manifest["simscapeSha256"]
        if simscape is None and any(value != scope.request.cooling.heat_w_per_cell for value in heat.values()):
            raise DesignError("invalid_case", "Nguồn nhiệt khác dữ liệu đã được kỹ sư khai báo.")
        expected = _openfoam(scope, heat, simscape)
    if manifest != expected:
        raise DesignError("invalid_case", "Manifest OpenFOAM sai dấu vân tay hoặc cấu hình đã khóa.")
    report = openfoam_cooling.execute(case, cancelled=cancelled) if cancelled else openfoam_cooling.execute(case)
    if report["inputSha256"] != case["inputSha256"] or report["revisionId"] != scope.revision_id:
        raise DesignError("invalid_result", "Ca OpenFOAM trả kết quả của đầu vào hoặc revision khác.")
    labels = {"mesh": "Lưới CFD", "convergence": "Hội tụ", "mass": "Cân bằng khối lượng",
              "energy": "Cân bằng năng lượng", "validation": "Đối chiếu độc lập"}
    checks = [item | {"label": labels[item["id"]]} for item in report["checks"]]
    if reference:
        checks.append({"id": "cad-domain", "label": "CFD tấm làm mát và rack", "status": "insufficient",
                       "detail": "Ca chuẩn dùng diện tích đáy hai cell từ CAD và kênh lý tưởng. Cần miền chất lỏng "
                                 "từ rãnh, ống góp, đặc tuyến bơm và tải nhiệt có căn cứ để tính hệ làm mát thật."})
    return {"metrics": {"Nhiệt độ ra (°C)": report["outletTemperatureC"],
                        "Chênh áp (Pa)": report["pressureDropPa"], "Công suất nhiệt (W)": case["heatW"]},
            "checks": checks}
