"""Resolved aluminum plate and water channels for the PowerStack research case."""

import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from ..evidence_digest import canonical_digest as digest
from ..models import DesignError
from .openfoam_cooling import _array, _field, _foam_file, _foam_vector, _patches, _run

FOAM = "chtMultiRegionSimpleFoam"
WATER_RHO = 997.0
WATER_CP = 4181.0
INLET_K = 298.15
INLET_M_S = 0.1


def compile_case(design, manifest, exchange):
    pack = manifest["packId"]
    if not exchange or exchange.get("draftHash", manifest["draftHash"]) != manifest["draftHash"]:
        raise DesignError("invalid_result", "Cần nguồn nhiệt Simscape của cùng bản nháp.")
    parts = {part.id: part for part in design.parts}
    plate = parts[f"{pack}-cold-plate"]
    channels = [parts[f"{pack}-coolant-channel-{i}"] for i in range(1, 5)]
    times = exchange["timeS"]
    window = [i for i, moment in enumerate(times) if 45.0 <= moment <= 65.0]
    if len(window) < 2:
        raise DesignError("invalid_case", "Ca cold plate cần đoạn dữ liệu Simscape từ 45 đến 65 s.")
    elapsed = times[window[-1]] - times[window[0]]
    powers = {item["partId"]: math.fsum((times[j] - times[i]) * (item["powerW"][i] + item["powerW"][j]) / 2
              for i, j in zip(window, window[1:])) / elapsed for item in exchange["parts"]}
    if set(powers) != {part.id for part in design.parts if part.kind == "cell" and part.parent_id == pack}:
        raise DesignError("invalid_result", "Nguồn nhiệt CFD phải khớp toàn bộ cell của pack đã chạy.")
    if any(not math.isfinite(power) for power in powers.values()) or math.fsum(powers.values()) <= 0:
        raise DesignError("invalid_case", "Nguồn nhiệt CFD cần tổng công suất dương và hữu hạn.")
    # Spread each row of cell powers over the corresponding strip of the cold plate.
    x_centers = [channel.position[0] for channel in channels]
    mapped = [{"partId": part_id, "powerW": power,
               "channel": min(range(4), key=lambda i: abs(parts[part_id].position[0] - x_centers[i]))}
              for part_id, power in powers.items()]
    config = {"packId": pack, "revisionId": manifest["revisionId"], "draftHash": manifest["draftHash"],
              "simscapeSha256": manifest["inputSha256"], "plate": plate.model_dump(by_alias=True),
              "channels": [channel.model_dump(by_alias=True) for channel in channels], "sources": mapped,
              "inletMPerS": INLET_M_S, "inletK": INLET_K,
              "heatW": math.fsum(powers.values()), "heatWindowS": [times[window[0]], times[window[-1]]]}
    return config | {"inputSha256": digest(config)}


def _mesh(work, case, refinement):
    plate, channels = case["plate"], case["channels"]
    x, y, z = plate["position"]
    w, h, length = plate["size"]
    xs = [x - w / 2]
    for channel in channels:
        middle, width = channel["position"][0], channel["size"][0]
        xs.extend([middle - width / 2, middle + width / 2])
    xs.append(x + w / 2)
    depth = channels[0]["size"][1]
    ys = [y - h / 2, y - depth / 2, y + depth / 2, y + h / 2]
    vertices = [_foam_vector((xx, yy, zz)) for zz in (z - length / 2, z + length / 2)
                for yy in ys for xx in xs]
    stride = len(xs)
    layer = stride * len(ys)
    blocks, boundary = [], {name: [] for name in ("inlet", "outlet", "sides", *(f"heat{i}" for i in range(4)))}
    row_heat = [0.0] * 4
    heat_area = [0.0] * 4
    x_centers = [channel["position"][0] for channel in channels]
    for source in case["sources"]:
        row_heat[source["channel"]] += source["powerW"]
    for j in range(3):
        for i in range(len(xs)-1):
            a, b = j * stride + i, j * stride + i + 1
            c, d = b + stride, a + stride
            e, f, g, q = (node + layer for node in (a, b, c, d))
            water = j == 1 and i % 2 == 1
            nx = (4 if i % 2 else 5) * refinement
            ny = (3 if j == 1 else 2) * refinement
            nz = 24 * refinement
            blocks.append(f"hex ({a} {b} {c} {d} {e} {f} {g} {q}) "
                          f"{'coolant' if water else 'plate'} ({nx} {ny} {nz}) simpleGrading (1 1 1)")
            boundary["inlet" if water else "sides"].append(f"({a} {d} {c} {b})")
            boundary["outlet" if water else "sides"].append(f"({e} {f} {g} {q})")
            if i == 0:
                boundary["sides"].append(f"({a} {e} {q} {d})")
            if i == len(xs) - 2:
                boundary["sides"].append(f"({b} {c} {g} {f})")
            if j == 0:
                boundary["sides"].append(f"({a} {b} {f} {e})")
            if j == 2:
                i_heat = min(range(4), key=lambda k: abs((xs[i] + xs[i+1]) / 2 - x_centers[k]))
                heat_area[i_heat] += (xs[i+1] - xs[i]) * length
                boundary[f"heat{i_heat}"].append(f"({d} {q} {g} {c})")
    patches = " ".join(f"{name} {{type {'patch' if name in ('inlet', 'outlet') else 'wall'}; faces ({' '.join(faces)});}}"
                       for name, faces in boundary.items())
    _foam_file(work / "system/blockMeshDict", "dictionary",
               f"scale 1; vertices ({' '.join(vertices)}); blocks ({' '.join(blocks)}); boundary ({patches});")
    return [heat/area for heat, area in zip(row_heat, heat_area, strict=True)]


def _configure(work, heat_flux):
    systems = work / "system"
    const = work / "constant"
    _foam_file(systems / "controlDict", "dictionary",
               f"application {FOAM}; startFrom startTime; startTime 0; stopAt endTime; endTime 320; deltaT 1;"
               "writeControl timeStep; writeInterval 320; writeFormat ascii; writePrecision 12;")
    schemes = ("ddtSchemes {default steadyState;} gradSchemes {default Gauss linear;} "
               "interpolationSchemes {default linear;} snGradSchemes {default corrected;} "
               "laplacianSchemes {default Gauss linear corrected;} ")
    solution = ("solvers { p_rgh {solver GAMG; tolerance 1e-9; relTol 0.05; smoother GaussSeidel;} "
                '\"(U|h|e)\" {solver PBiCGStab; preconditioner DILU; tolerance 1e-9; relTol 0.02;} } '
                "SIMPLE {nNonOrthogonalCorrectors 0;} relaxationFactors {fields {p_rgh 0.7;} "
                'equations {U 0.7; \"(h|e)\" 0.8;}}')
    for region in ("", "plate", "coolant"):
        _foam_file(systems / region / "fvSchemes", "dictionary", schemes + (
            "divSchemes {default none; div(phi,U) bounded Gauss upwind; "
            "div(phi,h) bounded Gauss upwind; div(phi,K) Gauss linear; "
            "div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;}"))
        _foam_file(systems / region / "fvSolution", "dictionary", solution if region != "plate" else
                   "solvers { h {solver PCG; preconditioner DIC; tolerance 1e-10; relTol 0;} } SIMPLE {}")
    _foam_file(const / "regionProperties", "dictionary", "regions (fluid (coolant) solid (plate));")
    _foam_file(const / "g", "uniformDimensionedVectorField", "dimensions [0 1 -2 0 0 0 0]; value (0 0 0);")
    _foam_file(const / "coolant/turbulenceProperties", "dictionary", "simulationType laminar;")
    for region, model, transport, density, cp, data in (
        ("plate", "heSolidThermo", "constIso", 2700, 900, "kappa 170;"),
        ("coolant", "heRhoThermo", "const", WATER_RHO, WATER_CP, "mu 0.00089; Pr 6.13;"),
    ):
        _foam_file(const / region / "thermophysicalProperties", "dictionary",
                   f"thermoType {{type {model}; mixture pureMixture; transport {transport}; thermo hConst; "
                   "equationOfState rhoConst; specie specie; energy sensibleEnthalpy;} "
                   f"mixture {{specie {{molWeight 18;}} equationOfState {{rho {density};}} "
                   f"thermodynamics {{Cp {cp}; Hf 0;}} transport {{{data}}}}}")
        _foam_file(const / region / "radiationProperties", "dictionary", "radiationModel none;")
    _run(work, "blockMesh", timeout=45)
    _run(work, "splitMeshRegions", "-cellZonesOnly", "-overwrite", timeout=45)
    logs = {region: _run(work, "checkMesh", "-region", region, timeout=50) for region in ("coolant", "plate")}
    if any("Mesh OK" not in log for log in logs.values()):
        raise DesignError("invalid_result", "checkMesh không đạt trên cả hai miền cold plate.")
    solid = {"sides": "type zeroGradient;",
             "plate_to_coolant": "type compressible::turbulentTemperatureCoupledBaffleMixed; "
                                 "Tnbr T; kappaMethod solidThermo; value uniform 298.15;"}
    for i, flux in enumerate(heat_flux):
        solid[f"heat{i}"] = ("type externalWallHeatFluxTemperature; mode flux; kappaMethod solidThermo; "
                             f"q uniform {flux:.12g}; value uniform 298.15;")
    fluid = {"inlet": "type fixedValue; value uniform 298.15;", "outlet": "type inletOutlet; inletValue uniform 298.15; value uniform 298.15;",
             "coolant_to_plate": "type compressible::turbulentTemperatureCoupledBaffleMixed; "
                                 "Tnbr T; kappaMethod fluidThermo; value uniform 298.15;"}
    for region, boundary in (("plate", solid), ("coolant", fluid)):
        _foam_file(work / "0" / region / "T", "volScalarField", _field("0 0 0 1 0 0 0", INLET_K, boundary))
        _foam_file(work / "0" / region / "p", "volScalarField", _field("1 -1 -2 0 0 0 0", "0",
                   {name: "type calculated; value uniform 0;" for name in boundary}))
    _foam_file(work / "0/coolant/U", "volVectorField", _field("0 1 -1 0 0 0 0", "(0 0 0.1)",
               {"inlet": "type fixedValue; value uniform (0 0 0.1);", "outlet": "type zeroGradient;",
                "coolant_to_plate": "type noSlip;"}))
    _foam_file(work / "0/coolant/p_rgh", "volScalarField", _field("1 -1 -2 0 0 0 0", "0",
               {"inlet": "type fixedFluxPressure; value uniform 0;", "outlet": "type fixedValue; value uniform 0;",
                "coolant_to_plate": "type fixedFluxPressure; value uniform 0;"}))
    return {region: int(re.search(r"\bcells:\s+(\d+)", log)[1]) for region, log in logs.items()}


def _solve(case, refinement, *, ranks=1, solver_timeout=220):
    with TemporaryDirectory(prefix="bess-powerstack-cht-") as tmp:
        work = Path(tmp)
        counts = _configure(work, _mesh(work, case, refinement))
        if ranks == 1:
            log = _run(work, FOAM, timeout=solver_timeout)
        else:
            # Partition both regions along the channel so paired interface patches share a rank.
            for region in ("", *counts):
                _foam_file(work / "system" / region / "decomposeParDict", "dictionary",
                           f"numberOfSubdomains {ranks}; method simple; coeffs {{n (1 1 {ranks});}}")
            _run(work, "decomposePar", "-allRegions", timeout=120)
            log = _run(work, FOAM, "-parallel", timeout=solver_timeout,
                       launcher=("mpirun", "--allow-run-as-root", "--bind-to", "none", "-np", str(ranks)))
            _run(work, "reconstructPar", "-allRegions", "-latestTime", timeout=160)
        if "FOAM FATAL" in log:
            raise DesignError("invalid_result", "OpenFOAM CHT chưa hoàn tất.")
        result = work / "320"
        cells = {}
        for region in counts:
            _run(work, "postProcess", "-func", "writeCellCentres", "-region", region, "-latestTime", timeout=45)
            path = result / region
            series = [_array((path / name).read_text(), "internalField", counts[region])
                      for name in ("Cx", "Cy", "Cz", "T")]
            cells[region] = list(zip(*series, strict=True))
        boundary = (work / "constant/coolant/polyMesh/boundary").read_text()
        faces = {name: int(count) for name, count in re.findall(r"(inlet|outlet)\s*\{[^}]*nFaces\s+(\d+);", boundary)}
        phi, temp, pressure = (_patches(result / "coolant", field) for field in ("phi", "T", "p"))
        mass, heat, means = {}, {}, {}
        for name, count in faces.items():
            flux = _array(phi[name], "value", count)
            mass[name] = math.fsum(flux)
            heat[name] = math.fsum(f * WATER_CP * (t - INLET_K)
                                   for f, t in zip(flux, _array(temp[name], "value", count), strict=True))
            means[name] = math.fsum(f * p for f, p in zip(flux, _array(pressure[name], "value", count), strict=True)) / mass[name]
        peak = max(cells["plate"], key=lambda item: item[3])
        samples = [
            {"positionM": item[:3], "temperatureC": item[3] - 273.15, "region": region}
            for region, points in cells.items()
            for item in points[::max(1, math.ceil(len(points) / 700))]
        ]
        version = re.search(r"OPENFOAM=(\S+)", log)
        last = log.rsplit("\nTime = 320", 1)[-1]
        residuals = [float(value) for value in re.findall(r"Initial residual = ([\d.eE+\-]+)", last)]
        return {"solverVersion": version[1] if version else "OpenFOAM", "meshCells": sum(counts.values()),
                "maxFinalInitialResidual": max(residuals, default=1.0),
                "massResidualFraction": abs(mass["inlet"] + mass["outlet"]) / abs(mass["inlet"]),
                "energyResidualFraction": abs(heat["inlet"] + heat["outlet"] - case["heatW"]) / case["heatW"],
                "peakSolidTemperatureC": peak[3] - 273.15, "peakPositionM": peak[:3],
                "pressureDropPa": means["inlet"] - means["outlet"], "fieldSamples": samples}


def execute(case):
    expected = digest({key: value for key, value in case.items() if key != "inputSha256"})
    if case["inputSha256"] != expected:
        raise DesignError("invalid_case", "Mã băm ca cold plate không khớp.")
    coarse, fine = _solve(case, 1), _solve(case, 2)
    delta = abs(coarse["peakSolidTemperatureC"] - fine["peakSolidTemperatureC"])
    pressure_delta = abs(coarse["pressureDropPa"] - fine["pressureDropPa"]) / max(abs(fine["pressureDropPa"]), 1)
    checks = [
        {"id": "mesh", "status": "pass", "detail": "checkMesh đạt ở hai miền trên hai mức lưới."},
        {"id": "convergence", "status": "pass" if fine["maxFinalInitialResidual"] <= .001 else "fail",
         "detail": "Residual đầu của vòng lặp cuối ≤ 10⁻³."},
        {"id": "mass", "status": "pass" if fine["massResidualFraction"] <= .001 else "fail",
         "detail": "Sai lệch khối lượng chất lỏng ≤ 0,1%."},
        {"id": "energy", "status": "pass" if fine["energyResidualFraction"] <= .05 else "fail",
         "detail": "Chênh lệch tổng nguồn nhiệt và nhiệt chất lỏng mang đi ≤ 5%."},
        {"id": "refinement", "status": "pass" if delta <= .3 and pressure_delta <= .15 else "fail",
         "detail": f"Lưới tinh nhất lệch {delta:.3g} °C ở đỉnh nhiệt và {pressure_delta:.1%} ở chênh áp."},
        {"id": "validation", "status": "insufficient", "detail": "Thiếu nhiệt trở tiếp xúc, dữ liệu glycol, manifold và số đo OEM."},
    ]
    return {**fine, "revisionId": case["revisionId"], "draftHash": case["draftHash"], "packId": case["packId"],
            "inputSha256": case["inputSha256"], "simscapeSha256": case["simscapeSha256"],
            "profile": "research", "solver": FOAM, "fluid": "water", "heatW": case["heatW"], "heatWindowS": case["heatWindowS"],
            "coarseMeshCells": coarse["meshCells"], "checks": checks}
