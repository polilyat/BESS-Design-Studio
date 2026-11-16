"""Run registered homogeneous cuboid analyses with MATLAB PDE Toolbox."""

from hashlib import sha256
from math import hypot, prod
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, ValidationError, model_validator

from ..evidence_digest import canonical_digest
from ..models import DesignError, Identifier, Model, Part
from .simscape import run_matlab_batch


CASE_ID = "concept-cuboid-pde-v1"
SCRIPT = "bess_concept_pde.m"
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Size = Annotated[list[Annotated[FiniteFloat, Field(ge=0.001, le=10)]], Field(min_length=3, max_length=3)]
Positive = Annotated[FiniteFloat, Field(gt=0)]
Analysis = Literal["structuralStatic", "thermalSteady"]
Axis = Literal["x", "y", "z"]
Temperature = Annotated[FiniteFloat, Field(gt=0, le=2000)]


class Material(Model):
    source_id: Identifier
    youngs_modulus_pa: Annotated[FiniteFloat, Field(ge=1e5, le=1e13)] | None = None
    poisson_ratio: Annotated[FiniteFloat, Field(gt=0, lt=0.5)] | None = None
    yield_stress_pa: Positive | None = None
    conductivity_wm_k: Annotated[FiniteFloat, Field(ge=1e-4, le=10000)] | None = Field(default=None, alias="conductivityWmK")


class Load(Model):
    source_id: Identifier
    pressure_pa: Annotated[FiniteFloat, Field(gt=0, le=1e10)] | None = None
    fixed_temperature_k: Temperature | None = None
    loaded_temperature_k: Temperature | None = None


class Limits(Model):
    source_id: Identifier
    max_displacement_m: Positive | None = None
    max_stress_pa: Positive | None = None
    max_temperature_k: Temperature | None = None


class PdeRequest(Model):
    analysis: Analysis
    axis: Axis
    material: Material
    load: Load
    limits: Limits | None = None

    @model_validator(mode="after")
    def verify_case(self):
        material, load, limits = self.material, self.load, self.limits
        if self.analysis == "structuralStatic":
            if material.youngs_modulus_pa is None or material.poisson_ratio is None or load.pressure_pa is None:
                raise ValueError("Structural case requires modulus, Poisson ratio and pressure.")
            if load.fixed_temperature_k is not None or load.loaded_temperature_k is not None:
                raise ValueError("Temperatures are not structural case inputs.")
            if limits and (limits.max_temperature_k is not None or
                           (limits.max_displacement_m is None and limits.max_stress_pa is None)):
                raise ValueError("Structural limits require a displacement or stress limit.")
        else:
            if material.conductivity_wm_k is None or load.fixed_temperature_k is None or load.loaded_temperature_k is None:
                raise ValueError("Thermal case requires conductivity and two face temperatures.")
            if load.pressure_pa is not None or load.fixed_temperature_k == load.loaded_temperature_k:
                raise ValueError("Thermal case requires two distinct isothermal faces and no pressure.")
            if limits and (limits.max_temperature_k is None or limits.max_displacement_m is not None
                           or limits.max_stress_pa is not None):
                raise ValueError("Thermal limits require a maximum temperature.")
        return self


class Manifest(Model):
    case_id: Literal["concept-cuboid-pde-v1"]
    revision_id: Identifier
    draft_hash: Digest
    part_id: Identifier
    component_version: Digest
    geometry_sha256: Digest
    size_m: Size
    request: PdeRequest
    input_sha256: Digest | None = None

    @model_validator(mode="after")
    def bound_mesh(self):
        if max(self.size_m) / min(self.size_m) > 40:
            raise ValueError("The aspect ratio is outside the registered cuboid mesh range.")
        return self


def compile_case(part: Part, revision_id: str, draft_hash: str, request: PdeRequest | dict) -> dict:
    cad = part.cad
    if (not part.component_version or cad is None or cad.base.shape != "box" or cad.additions or cad.cutouts
            or cad.base.offset != [0, 0, 0] or part.size != cad.base.size):
        raise DesignError("unsupported_geometry", "Ca PDE hiện chỉ nhận part khối hộp đồng nhất có CAD đã gắn phiên bản.")
    manifest = Manifest.model_validate({"caseId": CASE_ID, "revisionId": revision_id, "draftHash": draft_hash,
                                        "partId": part.id, "componentVersion": part.component_version,
                                        "geometrySha256": canonical_digest(cad.base.model_dump(by_alias=True)),
                                        "sizeM": part.size, "request": request})
    data = manifest.model_dump(by_alias=True, exclude_none=True)
    return {**data, "inputSha256": canonical_digest(data)}


class MeshResult(Model):
    nodes: Annotated[int, Field(ge=8, le=1_000_000)]
    max_displacement_m: Annotated[FiniteFloat, Field(ge=0)] | None = None
    max_stress_pa: Annotated[FiniteFloat, Field(ge=0)] | None = None
    reaction_force_n: Annotated[list[FiniteFloat], Field(min_length=3, max_length=3)] | None = None
    min_temperature_k: Temperature | None = None
    max_temperature_k: Temperature | None = None
    mid_temperature_k: Temperature | None = None
    fixed_face_heat_w: FiniteFloat | None = None
    loaded_face_heat_w: FiniteFloat | None = None


class Runtime(Model):
    input_sha256: Digest
    version: Identifier
    fixed_face: Annotated[int, Field(ge=1, le=6)]
    loaded_face: Annotated[int, Field(ge=1, le=6)]
    meshes: Annotated[list[MeshResult], Field(min_length=2, max_length=2)]


def _validate(manifest):
    try:
        case = Manifest.model_validate(manifest)
    except ValidationError as error:
        raise DesignError("invalid_pde_case", "Đầu vào PDE không khớp ca đã đăng ký.") from error
    digest = canonical_digest(case.model_dump(by_alias=True, exclude_none=True, exclude={"input_sha256"}))
    geometry = canonical_digest({"shape": "box", "offset": [0.0, 0.0, 0.0], "size": case.size_m})
    if case.input_sha256 != digest or case.geometry_sha256 != geometry:
        raise DesignError("invalid_pde_case", "Mã băm đầu vào hoặc hình học PDE không khớp.")
    return case


def verify(manifest: dict, runtime: dict) -> dict:
    case = _validate(manifest)
    try:
        result = Runtime.model_validate(runtime)
    except ValidationError as error:
        raise DesignError("invalid_result", "Kết quả PDE thiếu giá trị hoặc giá trị không hợp lệ.") from error
    coarse, fine = result.meshes
    if (case.input_sha256 != result.input_sha256 or result.fixed_face == result.loaded_face or fine.nodes <= coarse.nodes):
        raise DesignError("invalid_result", "Kết quả PDE không đúng đầu vào, mặt biên hoặc hai kích thước lưới.")
    metrics, checks = [], []

    def add_check(code, label, passed, detail):
        checks.append({"id": "pde." + code, "label": label, "status": "insufficient" if passed is None else "pass" if passed else "fail",
                       "detail": detail, "partIds": [case.part_id]})

    def metric(label, value, unit):
        metrics.append({"label": label, "value": value, "unit": unit})

    pde = case.request
    limits = pde.limits
    axis = "xyz".index(pde.axis)
    cross_section = prod(value for i, value in enumerate(case.size_m) if i != axis)
    if pde.analysis == "structuralStatic":
        outputs = [coarse.max_displacement_m, coarse.max_stress_pa, fine.max_displacement_m, fine.max_stress_pa]
        if any(value is None or value <= 0 for value in outputs) or any(mesh.reaction_force_n is None for mesh in result.meshes):
            raise DesignError("invalid_result", "MATLAB chưa trả chuyển vị, ứng suất hoặc phản lực dưới tải.")
        delta = max(abs(a - b) / b for a, b in zip(outputs[:2], outputs[2:]))
        target = pde.load.pressure_pa * cross_section
        residuals = [hypot(*(value - (target if i == axis else 0.0) for i, value in enumerate(mesh.reaction_force_n))) / target
                     for mesh in result.meshes]
        metric("Chuyển vị lớn nhất", fine.max_displacement_m, "m")
        metric("Ứng suất von Mises lớn nhất", fine.max_stress_pa, "Pa")
        metric("Phản lực dọc trục ở mặt ngàm", fine.reaction_force_n[axis], "N")
        add_check("reaction", "Cân bằng lực tại ngàm", max(residuals) <= .1,
                  f"Tải dọc trục {target:.4g} N; sai lệch lớn nhất giữa lực tích phân và tải {max(residuals):.1%}.")
        max_stress = [value for value in (pde.material.yield_stress_pa, limits.max_stress_pa if limits else None) if value is not None]
        displacement_pass = fine.max_displacement_m <= limits.max_displacement_m if limits and limits.max_displacement_m else None
        stress_pass = fine.max_stress_pa <= min(max_stress) if max_stress else None
        add_check("displacement", "Giới hạn chuyển vị", displacement_pass,
                  f"Nguồn giới hạn: {limits.source_id}." if displacement_pass is not None else "Chưa có giới hạn chuyển vị từ nguồn.")
        add_check("stress", "Giới hạn ứng suất", stress_pass,
                  "So với giá trị nhỏ hơn giữa giới hạn thiết kế và ứng suất chảy đã cung cấp." if max_stress
                  else "Chưa có ứng suất chảy hoặc giới hạn thiết kế đã cung cấp.")
    else:
        temperatures = [value for mesh in result.meshes for value in
                        (mesh.min_temperature_k, mesh.max_temperature_k, mesh.mid_temperature_k)]
        fluxes = [value for mesh in result.meshes for value in (mesh.fixed_face_heat_w, mesh.loaded_face_heat_w)]
        if None in temperatures or None in fluxes or any(mesh.min_temperature_k > mesh.max_temperature_k for mesh in result.meshes):
            raise DesignError("invalid_result", "MATLAB chưa trả trường nhiệt và thông lượng qua hai mặt.")
        cold, hot = sorted((pde.load.fixed_temperature_k, pde.load.loaded_temperature_k))
        exact_rate = pde.material.conductivity_wm_k * cross_section * (hot - cold) / case.size_m[axis]
        delta = max(abs(a - b) / exact_rate for a, b in zip(fluxes[:2], fluxes[2:]))
        metric("Nhiệt độ giữa khối", fine.mid_temperature_k, "K")
        metric("Nhiệt độ lớn nhất", fine.max_temperature_k, "K")
        metric("Công suất nhiệt qua mặt đặt nhiệt độ", abs(fine.loaded_face_heat_w), "W")
        numerical_error = max(abs(abs(value) - exact_rate) for value in fluxes) / exact_rate
        balance = abs(fine.fixed_face_heat_w + fine.loaded_face_heat_w) / exact_rate
        bounded = all(abs(value - exact) <= 0.02 for value, exact in zip(temperatures, [cold, hot, (cold + hot) / 2] * 2))
        add_check("analytic", "Đối chiếu dẫn nhiệt 1D", numerical_error <= .05 and balance <= .05 and bounded,
                  f"Đối chiếu với {exact_rate:.4g} W; sai số {numerical_error:.1%}, mất cân bằng {balance:.1%}.")
        temperature_pass = fine.max_temperature_k <= limits.max_temperature_k if limits else None
        add_check("temperature", "Giới hạn nhiệt độ", temperature_pass,
                  f"Nguồn giới hạn: {limits.source_id}." if limits else "Chưa có giới hạn nhiệt độ từ nguồn.")
    add_check("mesh", "Độ nhạy lưới", delta <= .1,
              f"So lưới {coarse.nodes} và {fine.nodes} nút. Chênh lệch lớn nhất {delta:.1%}, ngưỡng 10%.")
    identity = {key: manifest[key] for key in ("caseId", "revisionId", "draftHash", "partId", "componentVersion",
                                               "geometrySha256", "inputSha256")}
    return {**identity, "analysis": pde.analysis, "axis": pde.axis, "solverVersion": result.version,
            "metrics": metrics, "checks": checks, "runtime": runtime}


def execute(fixtures: Path, manifest: dict, artifact_dir: Path | None, cancelled=None) -> dict:
    _validate(manifest)
    script = fixtures.resolve().parent / "simulation/concept" / SCRIPT
    if not script.is_file():
        raise DesignError("pde_unavailable", "Thiếu script MATLAB PDE đã đăng ký trong bản cài Studio.")
    with TemporaryDirectory(prefix="bess-pde-") as directory:
        work = Path(directory)
        copyfile(script, work / SCRIPT)
        (work / "manifest.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        try:
            run_matlab_batch(work, Path(SCRIPT).stem, cancelled=cancelled)
        except DesignError as error:
            if "BESS:PdeMissing" in str(error) or "Partial Differential Equation Toolbox is required" in str(error):
                raise DesignError("pde_unavailable", "Máy chạy cần MATLAB Partial Differential Equation Toolbox có license.") from error
            raise
        try:
            runtime = json.loads((work / "status.json").read_bytes())
        except (OSError, ValueError) as error:
            raise DesignError("invalid_result", "MATLAB chưa ghi kết quả PDE.") from error
        result = verify(manifest, runtime)
        result["scriptSha256"] = sha256((work / SCRIPT).read_bytes()).hexdigest()
        if artifact_dir is not None:
            output = artifact_dir / manifest["inputSha256"]
            output.mkdir(parents=True, exist_ok=True)
            for name in ("manifest.json", "status.json", "batch.log"):
                copyfile(work / name, output / name)
    return result
