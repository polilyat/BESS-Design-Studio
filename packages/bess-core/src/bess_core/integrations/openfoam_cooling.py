"""Compile and run the registered module forced-flow cooling case."""

from bisect import bisect_right
from hashlib import sha256
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from functools import partial
from time import monotonic
from tempfile import TemporaryDirectory

from ..models import DesignError
from . import openfoam_cad


SOLVER = "buoyantBoussinesqSimpleFoam"
CAD_ITERATIONS = 650
CAD_SOLVER_TIMEOUT_S = 520
FLUIDS = {
    "air": {"densityKgM3": 1.184, "kinematicViscosityM2S": 1.56e-5, "conductivityWMK": 0.0257, "specificHeatJKgK": 1006,
            "source": "https://www.nist.gov/publications/viscosity-and-thermal-conductivity-equations-nitrogen-oxygen-argon-and-air"},
    "water": {"densityKgM3": 997.0, "kinematicViscosityM2S": 8.93e-7, "conductivityWMK": 0.607, "specificHeatJKgK": 4181,
              "source": "https://www.nist.gov/publications/reference-correlations-thermophysical-properties-liquid-water-01-mpa"},
}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def compile_case(revision_id, cells, *, fluid, inlet_velocity_m_s, inlet_temperature_c, heat_w_by_part, heat_source,
                 cad_surfaces=None):
    if not isinstance(fluid, str) or fluid not in FLUIDS or not _number(inlet_velocity_m_s) or not 0.015 <= inlet_velocity_m_s <= 0.8:
        raise DesignError("invalid_cooling", "Chọn không khí hoặc nước và vận tốc đầu vào từ 0,015 đến 0,8 m/s.")
    if not _number(inlet_temperature_c) or not 18 <= inlet_temperature_c <= 32:
        raise DesignError("invalid_cooling", "Ca tính với tính chất lưu chất cố định ở 25 °C hỗ trợ đầu vào từ 18 đến 32 °C.")
    if not isinstance(revision_id, str) or not revision_id or not isinstance(cells, list) or not 1 <= len(cells) <= 24:
        raise DesignError("invalid_cooling", "Ca làm mát cần revision và hình học của 1 đến 24 cell.")
    if not isinstance(heat_source, str) or not heat_source.strip() or len(heat_source) > 500 or not isinstance(heat_w_by_part, dict):
        raise DesignError("invalid_cooling", "Ghi nguồn công suất nhiệt cho ca làm mát.")
    if cad_surfaces is not None and fluid != "air":
        raise DesignError("invalid_cooling", "Ca CAD hiện hỗ trợ gió. Làm mát bằng nước cần hình học kênh và cổng chất lỏng.")

    parts = []
    used = set()
    for cell in cells:
        if not isinstance(cell, dict):
            raise DesignError("invalid_cooling", "Hình học chứa cell không hợp lệ.")
        part_id, position, size = (cell.get(key) for key in ("id", "position", "size"))
        if not isinstance(part_id, str) or not part_id or part_id in used:
            raise DesignError("invalid_cooling", "Mỗi cell cần có ID riêng trong hình học dự án.")
        if not all(isinstance(vector, (tuple, list)) and len(vector) == 3 and all(_number(x) for x in vector)
                   for vector in (position, size)):
            raise DesignError("invalid_cooling", "Hình học cell cần tọa độ và kích thước theo mét trên ba trục.")
        if not all(0.003 <= value <= 0.30 for value in size) or not all(abs(value) <= 12 for value in position):
            raise DesignError("invalid_cooling", "Kích thước hoặc tọa độ cell ngoài miền mô hình làm mát module.")
        power = heat_w_by_part.get(part_id)
        if not _number(power) or not 0 <= power <= 20:
            raise DesignError("invalid_cooling", f"Cell {part_id} cần công suất nhiệt đã biết trong khoảng 0–20 W.")
        x, y, z = size
        area = x * z if fluid == "water" else 2 * (x * y + x * z + y * z)
        parts.append({"partId": part_id, "positionM": [float(x) for x in position], "sizeM": [float(x) for x in size],
                      "heatedAreaM2": area, "heatW": float(power)})
        used.add(part_id)
    if used != heat_w_by_part.keys() or (total := math.fsum(part["heatW"] for part in parts)) <= 0:
        raise DesignError("invalid_cooling", "Nguồn nhiệt cần khớp đủ ID của các cell và có tổng công suất dương.")
    parts.sort(key=lambda part: part["partId"])
    boxes = [_bounds(part) for part in parts]
    bottom = min(lower[1] for lower, _ in boxes)
    if fluid == "water" and any(abs(lo[1] - bottom) > 1e-7 for lo, _ in boxes):
        raise DesignError("invalid_cooling", "Kênh nước tham chiếu yêu cầu đáy các cell trên cùng một mặt phẳng.")
    if cad_surfaces is None:
        for index, (lo, hi) in enumerate(boxes):
            for other_lo, other_hi in boxes[:index]:
                axes = (0, 2) if fluid == "water" else (0, 1, 2)
                if all(min(hi[a], other_hi[a]) - max(lo[a], other_lo[a]) > -1e-8 for a in axes):
                    raise DesignError("invalid_cooling", "Kênh tham chiếu cần các hộp cell có mặt thoáng và không chạm nhau.")

    smallest = min(min(part["sizeM"]) for part in parts)
    clearance = min(0.010, smallest / 2)
    lower = [min(lo[0] for lo, _ in boxes) - 3 * smallest, bottom - clearance, min(lo[2] for lo, _ in boxes) - clearance]
    upper = [max(hi[0] for _, hi in boxes) + 3 * smallest,
             bottom if fluid == "water" else max(hi[1] for _, hi in boxes) + clearance,
             max(hi[2] for _, hi in boxes) + clearance]
    if cad_surfaces is not None:
        cad_surfaces = openfoam_cad.validate_surfaces(cad_surfaces, used)
        for axis, padding in enumerate((3 * smallest, clearance, clearance)):
            low = min(min(surface["positions"][axis::3]) for surface in cad_surfaces)
            high = max(max(surface["positions"][axis::3]) for surface in cad_surfaces)
            lower[axis], upper[axis] = low - padding, high + padding
        openfoam_cad.background_counts(lower, upper)
    span = [upper[a] - lower[a] for a in range(3)]
    if max(span) > 1.5:
        raise DesignError("invalid_cooling", "Kênh tham chiếu hỗ trợ module dài, rộng và cao tối đa 1,5 m.")
    diameter = 2 * span[1] * span[2] / (span[1] + span[2])
    properties = FLUIDS[fluid]
    reynolds = inlet_velocity_m_s * diameter / properties["kinematicViscosityM2S"]
    if reynolds > 2000:
        limit = 2000 * properties["kinematicViscosityM2S"] / diameter
        raise DesignError("invalid_cooling", f"Giảm vận tốc đầu vào xuống tối đa {limit:.3g} m/s cho kênh chảy tầng này.")
    bulk_rise = total / (properties["densityKgM3"] * properties["specificHeatJKgK"] * inlet_velocity_m_s * span[1] * span[2])
    if bulk_rise > 18:
        raise DesignError("invalid_cooling", "Mức tăng nhiệt ước tính vượt 18 °C. Giảm tải nhiệt hoặc tăng lưu lượng trong miền chảy tầng.")
    model = "cell-box-convection" if fluid == "air" else "ideal-heated-wall"
    case = {"case": "module-forced-cooling-v1", "revisionId": revision_id, "fluid": fluid,
            "inletVelocityMS": float(inlet_velocity_m_s), "inletTemperatureC": float(inlet_temperature_c),
            "heatW": total, "heatSource": heat_source.strip(), "thermalModel": model,
            "geometry": {"boundsM": [lower, upper], "flowAxis": "x",
                         "cellEnvelope": "box" if fluid == "air" else "heated-wall-footprint",
                         "parts": parts, "hydraulicDiameterM": diameter, "reynolds": reynolds},
            "fluidProperties": dict(properties), "adapterSha256": sha256(Path(__file__).read_bytes()).hexdigest()}
    if cad_surfaces is not None:
        case.update(case=openfoam_cad.CASE, thermalModel=openfoam_cad.MODEL,
                    meshAdapterSha256=sha256(Path(openfoam_cad.__file__).read_bytes()).hexdigest())
        case["geometry"].update(cadSurfaces=cad_surfaces, cadSha256=_digest(cad_surfaces),
                                cadParts=[surface["partId"] for surface in cad_surfaces], cellEnvelope="cad-surface")
        for part in parts:
            del part["heatedAreaM2"]
    case["inputSha256"] = _digest(case)
    return case


def _bounds(part):
    position, size = part["positionM"], part["sizeM"]
    return [[round(center + sign * length / 2, 10) for center, length in zip(position, size, strict=True)] for sign in (-1, 1)]


_NEIGHBORS = (
    ((-1, 0, 0), (0, 4, 7, 3)), ((1, 0, 0), (1, 2, 6, 5)),
    ((0, -1, 0), (0, 1, 5, 4)), ((0, 1, 0), (3, 7, 6, 2)),
    ((0, 0, -1), (0, 3, 2, 1)), ((0, 0, 1), (4, 5, 6, 7)),
)
_CORNERS = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))


def _mesh(case):
    geometry = case["geometry"]
    outer_lower, outer_upper = geometry["boundsM"]
    boxes = [_bounds(part) for part in geometry["parts"]]
    air = case["fluid"] == "air"
    cuts = [[outer_lower[a], *sorted({end[a] for box in boxes for end in box}), outer_upper[a]]
            if air or a != 1 else [outer_lower[a], outer_upper[a]] for a in range(3)]
    widths = [[right - left for left, right in zip(p, p[1:])] for p in cuts]
    if any(min(axis) < 1e-7 for axis in widths) or math.prod(map(len, widths)) > 15000:
        raise DesignError("invalid_cooling", "Các mặt cell tạo khoảng lưới quá nhỏ hoặc lưới vượt giới hạn ca tham chiếu.")
    target = min(0.012, min(min(part["sizeM"]) for part in geometry["parts"]) / 3)
    counts = [[max(2, math.ceil(width / target)) for width in axis] for axis in widths]
    if math.prod(map(sum, counts)) > 100000:
        raise DesignError("invalid_cooling", "Lưới hình học dự án vượt giới hạn 100.000 ô.")
    indexes = list(product(*(range(len(axis)) for axis in widths)))
    owners = {}
    for index in indexes:
        mid = [(cuts[a][i] + cuts[a][i + 1]) / 2 for a, i in enumerate(index)]
        for part, (lo, hi) in enumerate(boxes):
            if all(lo[a] < mid[a] < hi[a] for a in ((0, 1, 2) if air else (0, 2))):
                owners[index] = part
                break
    active = [index for index in indexes if not air or index not in owners]
    mesh_cells = sum(math.prod(counts[a][i] for a, i in enumerate(index)) for index in active)
    vertices = {}
    blocks = []
    patches = {name: [] for name in ("inlet", "outlet", "walls", *(f"heated{i}" for i in range(len(boxes))))}
    heat_areas = [0.0 for _ in boxes]
    for index in active:
        point_ids = []
        for corner in _CORNERS:
            point = tuple(cuts[a][i + corner[a]] for a, i in enumerate(index))
            point_ids.append(vertices.setdefault(point, len(vertices)))
        block_counts = tuple(counts[a][i] for a, i in enumerate(index))
        blocks.append(f"hex {_foam_vector(point_ids)} {_foam_vector(block_counts)} simpleGrading (1 1 1)")
        for face, (offset, order) in enumerate(_NEIGHBORS):
            neighbor = tuple(i + step for i, step in zip(index, offset, strict=True))
            axis = face // 2
            owner = owners.get(neighbor) if air else owners.get(index)
            if owner is not None and (air or face == 3):
                name = f"heated{owner}"
                heat_areas[owner] += math.prod(widths[a][index[a]] for a in range(3) if a != axis)
            elif neighbor[axis] < 0 or neighbor[axis] == len(widths[axis]):
                name = {0: "inlet", 1: "outlet"}.get(face, "walls")
            else:
                continue
            patches[name].append(_foam_vector(point_ids[i] for i in order))
    boundaries = []
    for name, faces in patches.items():
        if faces:
            patch_type = "patch" if name in {"inlet", "outlet"} else "wall"
            boundaries.append(f"{name} {{ type {patch_type}; faces ({' '.join(faces)}); }}")
    if any(area <= 0 or not math.isclose(area, part["heatedAreaM2"], rel_tol=1e-6)
           for area, part in zip(heat_areas, geometry["parts"], strict=True)):
        raise DesignError("invalid_cooling", "Không ánh xạ đủ diện tích trao đổi nhiệt của từng cell lên lưới.")
    mesh = (f"scale 1; vertices ({' '.join(_foam_vector(v) for v in vertices)}); "
            f"blocks ({' '.join(blocks)}); boundary ({' '.join(boundaries)});")
    return mesh, mesh_cells, heat_areas, cuts, counts


def _foam_vector(values):
    return "(" + " ".join(f"{x:.12g}" for x in values) + ")"


def _field(dimensions, internal, boundaries):
    patches = "".join(f"{name} {{ {entries} }}\n" for name, entries in boundaries.items())
    return f"dimensions [{dimensions}]; internalField uniform {internal}; boundaryField {{ {patches} }}"


def _foam_file(path, kind, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"FoamFile {{version 2.0; format ascii; class {kind}; object {path.name};}}\n{body}\n", encoding="ascii")


def _control(end_time):
    return f"""
        application {SOLVER};
        startFrom startTime; startTime 0; stopAt endTime; endTime {end_time}; deltaT 1;
        writeControl timeStep; writeInterval {end_time}; writeFormat ascii; writePrecision 12; writeCompression off;
    """


def _write_case(work, case, *, cad_areas=None):
    is_cad = case["case"] == openfoam_cad.CASE
    if not is_cad:
        block_dict, mesh_cells, areas, cuts, counts = _mesh(case)
        _foam_file(work / "system/blockMeshDict", "dictionary", block_dict)
        conductive_walls = ["walls"]
    else:
        mesh_cells = cuts = counts = None
        areas = ([math.fsum(cad_areas[f"heated{i}"]) for i in range(len(case["geometry"]["parts"]))]
                 if cad_areas is not None else [])
        conductive_walls = ["walls", *(name for name in (cad_areas or {}) if name.startswith("solid"))]
    labels = [f"heated{i}" for i in range(len(areas))]
    props = case["fluidProperties"]
    nu = props["kinematicViscosityM2S"]
    conductivity = props["conductivityWMK"]
    prandtl = nu * props["densityKgM3"] * props["specificHeatJKgK"] / conductivity
    temp = case["inletTemperatureC"] + 273.15
    inlet = _foam_vector((case["inletVelocityMS"], 0, 0))
    no_flux = "type zeroGradient;"
    velocity = dict.fromkeys([*conductive_walls, *labels], "type noSlip;")
    velocity.update(inlet=f"type fixedValue; value uniform {inlet};",
                    outlet="type pressureInletOutletVelocity; value uniform (0 0 0);")
    pressure = dict.fromkeys([*conductive_walls, *labels, "inlet"], "type fixedFluxPressure; value uniform 0;")
    pressure["outlet"] = "type fixedValue; value uniform 0;"
    temperature = {**dict.fromkeys(conductive_walls, no_flux), "inlet": f"type fixedValue; value uniform {temp};",
                   "outlet": f"type inletOutlet; inletValue uniform {temp}; value uniform {temp};"}
    for label, area, part in zip(labels, areas, case["geometry"]["parts"]):
        gradient = part["heatW"] / (area * conductivity)
        temperature[label] = f"type fixedGradient; gradient uniform {gradient:.12g}; value uniform {temp};"
    turbulence = dict.fromkeys(["inlet", "outlet", *conductive_walls, *labels], "type fixedValue; value uniform 0;")
    files = {
        "0/U": ("volVectorField", _field("0 1 -1 0 0 0 0", inlet, velocity)),
        "0/p_rgh": ("volScalarField", _field("0 2 -2 0 0 0 0", "0", pressure)),
        "0/T": ("volScalarField", _field("0 0 0 1 0 0 0", str(temp), temperature)),
        "0/alphat": ("volScalarField", _field("0 2 -1 0 0 0 0", "0", turbulence)),
        "constant/g": ("uniformDimensionedVectorField", "dimensions [0 1 -2 0 0 0 0]; value (0 0 0);"),
        "constant/turbulenceProperties": ("dictionary", "simulationType laminar;"),
        "constant/transportProperties": (
            "dictionary",
            f"transportModel Newtonian; nu {nu}; beta 0; TRef {temp}; Pr {prandtl}; Prt 0.85;",
        ),
        "system/controlDict": ("dictionary", _control(CAD_ITERATIONS if is_cad else 1200)),
        "system/fvSchemes": ("dictionary", """
            ddtSchemes {default steadyState;} gradSchemes {default Gauss linear;}
            divSchemes {
                default none; div(phi,U) bounded Gauss upwind; div(phi,T) Gauss upwind;
                div((nuEff*dev2(T(grad(U))))) Gauss linear;
            }
            laplacianSchemes {default Gauss linear corrected;}
            interpolationSchemes {default linear;} snGradSchemes {default corrected;}
        """),
        "system/fvSolution": ("dictionary", f"""
            solvers {{
                p_rgh {{solver GAMG; smoother GaussSeidel; tolerance 1e-10; relTol {0.02 if is_cad else 0.001};}}
                "(U|T)" {{solver PBiCGStab; preconditioner DILU; tolerance 1e-10; relTol 0.01;}}
                {"Phi {solver GAMG; smoother GaussSeidel; tolerance 1e-8; relTol 0;}" if is_cad else ""}
            }}
            SIMPLE {{
                nNonOrthogonalCorrectors {1 if is_cad else 0};
                residualControl {{p_rgh 1e-4; U 1e-4; T 1e-5;}}
            }}
            relaxationFactors {{
                fields {{p_rgh {0.35 if is_cad else 0.3};}}
                equations {{U {0.55 if is_cad else 0.5}; T {0.95 if is_cad else 0.85};}}
            }}
            {"potentialFlow {nNonOrthogonalCorrectors 4; PhiRefCell 0; PhiRefValue 0;}" if is_cad else ""}
        """),
    }
    for name, (kind, body) in files.items():
        if name.startswith("system/") or not is_cad or cad_areas is not None:
            _foam_file(work / name, kind, body)
    return mesh_cells, cuts, counts


def _initialize_cad_flow(work, run):
    velocity = work / "0/U"
    original = "type pressureInletOutletVelocity; value uniform (0 0 0);"
    relaxed = "type zeroGradient;"
    velocity.write_text(velocity.read_text().replace(original, relaxed, 1), encoding="ascii")
    run(work, "potentialFoam", timeout=35)
    data = velocity.read_text()
    # The potential solve seeds the interior; restore the physical outlet law for the steady thermal solve.
    data, count = re.subn(r"(\boutlet\s*\{)\s*type\s+zeroGradient\s*;", r"\g<1>" + "\n" + original, data, count=1)
    if count != 1:
        raise DesignError("invalid_cooling", "Không khôi phục được điều kiện biên vận tốc tại cửa ra.")
    velocity.write_text(data, encoding="ascii")


def _run(work, command, *options, timeout, cancelled=None, launcher=()):
    # Native packages can be activated outside the login profile used by the worker image.
    binary = shutil.which(command) if not launcher else None
    prefix = [binary] if binary else ["bash", "-lc", 'exec "$@"', "openfoam", *launcher, command]
    args = [*prefix, "-case", str(work), *options]
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              env={**os.environ, "LC_ALL": "C"}) as child:
            deadline = monotonic() + timeout
            try:
                while True:
                    if cancelled and cancelled():
                        raise DesignError("lease_lost", "Đã dừng tiến trình OpenFOAM.")
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(args, timeout)
                    try:
                        stdout, stderr = child.communicate(timeout=min(0.25, remaining) if cancelled else remaining)
                        break
                    except subprocess.TimeoutExpired:
                        continue
            except BaseException:
                child.kill()
                child.communicate()
                raise
            exit_code = child.returncode
    except subprocess.TimeoutExpired as exc:
        raise DesignError("solver_timeout", f"OpenFOAM vượt thời gian cho bước {command}.") from exc
    if exit_code:
        tail = "\n".join((stdout + stderr).splitlines()[-16:])
        raise DesignError("solver_failed", f"OpenFOAM lỗi ở bước {command}. {tail}")
    return stdout


def _array(raw, field, count):
    marker = re.search(rf"\b{field}\s+(uniform|nonuniform\s+List<scalar>)\s+", raw)
    if marker and marker[1] == "uniform":
        value = float(raw[marker.end():].split(";", 1)[0])
        if math.isfinite(value):
            return [value] * count
    if marker:
        data = re.match(rf"{count}\s*\(([^)]*)\)", raw[marker.end():])
        if data:
            values = [float(value) for value in data[1].split()]
            if len(values) == count and all(math.isfinite(value) for value in values):
                return values
    raise ValueError(f"Missing scalar values for {field}")


def _patches(work, field):
    data = (work / field).read_text()
    return dict(re.findall(r"\b(\w+)\s*\{([^{}]*)\}", data.partition("boundaryField")[2]))


def _result(work, case, log, mesh_cells, cuts, counts, solution, *, cad_areas=None, cad_surfaces=None):
    mesh_folder = work / "constant/polyMesh"
    patches = dict(re.findall(r"\b(\w+)\s*\{([^{}]*)\}", (mesh_folder / "boundary").read_text()))
    geometry = case["geometry"]
    props = case["fluidProperties"]
    density, cp = props["densityKgM3"], props["specificHeatJKgK"]
    t_in = case["inletTemperatureC"] + 273.15
    phi, temp, pressure = (_patches(solution, field) for field in ("phi", "T", "p"))
    field_temp = _array((solution / "T").read_text(), "internalField", mesh_cells)
    center_axes = [_array((solution / field).read_text(), "internalField", mesh_cells) for field in ("Cx", "Cy", "Cz")]
    centers = list(zip(*center_axes, strict=True))
    # The final boundary values carry the discrete face fluxes, so these balances use the solver mesh.
    kinematic_pressure = {}
    flow = {}
    heat_flow = {}
    for name in ("inlet", "outlet"):
        n = int(re.search(r"nFaces\s+(\d+);", patches[name])[1])
        fluxes = _array(phi[name], "value", n)
        flow[name] = math.fsum(fluxes)
        if name == "inlet":
            n_internal = int(re.search(r"startFace\s+(\d+);", patches[name])[1])
            owner_raw = (mesh_folder / "owner").read_text()
            owners = re.search(r"\n\s*\d+\s*\(([^)]*)\)", owner_raw)[1].split()
            indexes = [int(owner) for owner in owners[n_internal:n_internal + n]]
            conductances = []
            if cad_areas is not None:
                inlet_plane = geometry["boundsM"][0][0]
                conductances = [props["conductivityWMK"] * area / (centers[i][0] - inlet_plane) * (field_temp[i] - t_in)
                                for i, area in zip(indexes, cad_areas["inlet"], strict=True)]
            else:
                inlet_distance = (cuts[0][1] - cuts[0][0]) / counts[0][0] / 2
                for i in indexes:
                    bands = [bisect_right(cuts[a], centers[i][a]) - 1 for a in (1, 2)]
                    face_area = math.prod((cuts[a][j + 1] - cuts[a][j]) / counts[a][j] for a, j in zip((1, 2), bands, strict=True))
                    conductances.append(props["conductivityWMK"] * face_area / inlet_distance * (field_temp[i] - t_in))
            conductive_loss = math.fsum(conductances)
        patch_temp = _array(temp[name], "value", n)
        heat_flow[name] = math.fsum(flux * (temperature - t_in) for flux, temperature in zip(fluxes, patch_temp, strict=True))
        kinematic_pressure[name] = math.fsum(
            flux * value for flux, value in zip(fluxes, _array(pressure[name], "value", n), strict=True)
        ) / flow[name]
    inlet_mass, outlet_mass = -flow["inlet"] * density, flow["outlet"] * density
    if inlet_mass <= 0 or outlet_mass <= 0:
        raise ValueError("Invalid inlet or outlet flow")
    mass_error = abs(inlet_mass - outlet_mass) / inlet_mass
    sensible = density * cp * math.fsum(heat_flow.values())
    energy_error = abs(sensible + conductive_loss - case["heatW"]) / case["heatW"]
    out_temp = case["inletTemperatureC"] + heat_flow["outlet"] / flow["outlet"]
    version = re.search(r"^Build\s*:\s*.*?(?:OPENFOAM=|patch=)(\S+)", log, re.MULTILINE)
    runtime = re.search(r"^\|.*?Version:\s*(\S+)", log, re.MULTILINE)
    converged = "SIMPLE solution converged" in log
    final_sweep = log.rsplit(f"\nTime = {solution.name}\n", 1)[-1]
    residuals = {}
    for field, value in re.findall(r"Solving for (Ux|Uy|Uz|p_rgh|T), Initial residual = ([+\-0-9.eE]+)", final_sweep):
        residuals.setdefault(field, float(value))
    convergence_detail = "SIMPLE đạt residual 10⁻⁴ cho U và p_rgh, 10⁻⁵ cho T."
    if len(residuals) == 5 and all(math.isfinite(value) for value in residuals.values()):
        velocity = max(residuals[axis] for axis in ("Ux", "Uy", "Uz"))
        convergence_detail = (f"SIMPLE sau {solution.name} vòng: residual U {velocity:.3g}, "
                              f"p_rgh {residuals['p_rgh']:.3g}, T {residuals['T']:.3g}; "
                              "ngưỡng 10⁻⁴ cho U và p_rgh, 10⁻⁵ cho T.")
    peak_index = max(range(mesh_cells), key=field_temp.__getitem__)
    peak_temp = field_temp[peak_index] - 273.15
    sample_indices = sorted({peak_index, *range(0, mesh_cells, max(1, math.ceil(mesh_cells / 1600)))})
    checks = [
        {"id": "mesh", "status": "pass", "detail": f"{mesh_cells} phần tử, checkMesh đạt."},
        {"id": "convergence", "status": "pass" if converged else "fail", "detail": convergence_detail},
        {"id": "mass", "status": "pass" if mass_error <= 0.001 else "fail", "detail": "Sai lệch lưu lượng khối lượng vào và ra ≤ 0,1%."},
        {"id": "energy", "status": "pass" if energy_error <= 0.02 else "fail", "detail": "Sai lệch công suất gia nhiệt và nhiệt thoát qua hai đầu ≤ 2%."},
        {"id": "validation", "status": "insufficient", "detail": "Cần lưới tinh hơn và phép đo độc lập để xác nhận hiệu suất làm mát."},
    ]
    detected_version = runtime[1] if runtime else version[1] if version else None
    if not detected_version:
        raise ValueError("Missing OpenFOAM version")
    result = case | {"solverVersion": "v" + detected_version.removeprefix("v"), "meshCells": mesh_cells,
                   "inletMassKgS": inlet_mass, "outletMassKgS": outlet_mass, "massResidualFraction": mass_error,
                   "inletConductiveHeatW": conductive_loss, "sensibleHeatW": sensible, "energyResidualFraction": energy_error,
                   "outletTemperatureC": out_temp, "peakFluidTemperatureC": peak_temp,
                   "pressureDropPa": density * (kinematic_pressure["inlet"] - kinematic_pressure["outlet"]),
                   "fieldSamples": [{"positionM": centers[i], "temperatureC": field_temp[i] - 273.15} for i in sample_indices],
                   "checks": checks}
    if cad_areas is not None:
        geometry = {key: value for key, value in geometry.items() if key != "cadSurfaces"}
        geometry["parts"] = [part | {"heatedAreaM2": math.fsum(cad_areas[f"heated{i}"])}
                             for i, part in enumerate(geometry["parts"])]
        geometry["exposedAreaM2ByPart"] = {part_id: math.fsum(cad_areas[name]) for name, part_id in cad_surfaces.items()}
        result["geometry"] = geometry
        checks[0]["detail"] = f"{mesh_cells} phần tử, snappyHexMesh từ {len(geometry['cadParts'])} khối CAD và checkMesh đạt."
        checks[-1]["detail"] += " Mô hình đơn pha với tải nhiệt qua vỏ cell và các chi tiết còn lại cách nhiệt."
    return result


def execute(case, *, cancelled=None):
    try:
        parts = case["geometry"]["parts"]
        expected = compile_case(
            case["revisionId"], [{"id": x["partId"], "position": x["positionM"], "size": x["sizeM"]} for x in parts],
            fluid=case["fluid"], inlet_velocity_m_s=case["inletVelocityMS"], inlet_temperature_c=case["inletTemperatureC"],
            heat_w_by_part={x["partId"]: x["heatW"] for x in parts}, heat_source=case["heatSource"],
            cad_surfaces=case["geometry"].get("cadSurfaces"),
        )
        if expected != case:
            raise ValueError("Case hash failed")
    except (KeyError, TypeError, ValueError) as exc:
        raise DesignError("invalid_cooling", "Manifest ca làm mát không khớp đầu vào đã chốt.") from exc
    run = partial(_run, cancelled=cancelled) if cancelled else _run
    with TemporaryDirectory(prefix="studio-cooling-") as tmp:
        work = Path(tmp)
        cad_areas = cad_surfaces = None
        if expected["case"] == openfoam_cad.CASE:
            try:
                # Control dictionary is read by OpenFOAM utilities before fields are constructed.
                _write_case(work, expected)
                mesh_cells, cad_areas, cad_surfaces = openfoam_cad.mesh_case(
                    work, expected["geometry"], _CORNERS, _NEIGHBORS, _foam_vector, _foam_file, run)
                _, cuts, counts = _write_case(work, expected, cad_areas=cad_areas)
                _initialize_cad_flow(work, run)
            except (KeyError, TypeError, ValueError, OSError, IndexError) as exc:
                raise DesignError("invalid_cooling", f"Không ánh xạ được bề mặt CAD vào lưới OpenFOAM. {exc}") from exc
        else:
            mesh_cells, cuts, counts = _write_case(work, expected)
            run(work, "blockMesh", timeout=10)
            checked_mesh = run(work, "checkMesh", timeout=10)
            if "Mesh OK." not in checked_mesh:
                raise DesignError("solver_failed", "OpenFOAM phát hiện lưới không đạt.")
        logs = run(work, SOLVER, timeout=CAD_SOLVER_TIMEOUT_S if cad_areas is not None else 80)
        time_steps = [item for item in work.iterdir() if item.is_dir() and re.fullmatch(r"[1-9]\d*", item.name)]
        if not time_steps:
            raise DesignError("invalid_result", "OpenFOAM chưa ghi trường nghiệm cuối.")
        solution = max(time_steps, key=lambda path: int(path.name))
        run(work, "postProcess", "-func", "writeCellCentres", "-latestTime", timeout=10)
        try:
            result = _result(work, expected, logs, mesh_cells, cuts, counts, solution,
                             cad_areas=cad_areas, cad_surfaces=cad_surfaces)
        except (IndexError, TypeError, ValueError, OSError, KeyError, ZeroDivisionError) as exc:
            raise DesignError("invalid_result", f"Không đọc được cân bằng và trường nhiệt OpenFOAM. {exc}") from exc
    return result
