"""Run the registered 2S1P insulated heat-source closure check with OpenFOAM v2512."""

import argparse
from hashlib import sha256
from itertools import pairwise
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic


# Registered by fixtures/simulation/simscape-module-2s1p.json.
RADIUS_M = 0.0105
HEIGHT_M = 0.07
GAP_M = 0.004
CAPACITY_J_K_M3 = 2_850_000
CAPACITY_SOURCE = "https://doi.org/10.1016/j.electacta.2021.138524"
VOLUME_M3 = math.pi * RADIUS_M**2 * HEIGHT_M
CELL_IDS = ("cell-1", "cell-2")
STEPS_S = (1.0, 0.5)
CASE = "module-lg-m50-2s1p-adiabatic-heat-closure-v1"
ENTRYPOINT = Path("/openfoam/run")
NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"


def numeric(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi


def checksum(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def close(actual, expected):
    return numeric(actual, -1e10, 1e10) and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12)


def validate(payload):
    keys = {"schemaVersion", "inputSha256", "baseRevisionId", "timeS", "parts", "ambientK", "totalEnergyJ", "sha256"}
    if not isinstance(payload, dict) or payload.keys() != keys or type(payload["schemaVersion"]) is not int or payload["schemaVersion"] != 1:
        raise ValueError("Expected the registered 2S1P heat-exchange schema v1.")
    digest = sha256(json.dumps({k: v for k, v in payload.items() if k != "sha256"},
                               sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    if payload["sha256"] != digest or not checksum(payload["inputSha256"]):
        raise ValueError("Heat exchange SHA-256 or Simscape input SHA-256 is invalid.")
    revision = payload["baseRevisionId"]
    if not isinstance(revision, str) or not revision.strip() or len(revision) > 120 or not numeric(payload["ambientK"], 288.15, 308.15):
        raise ValueError("Heat exchange needs the source revision and a registered ambient temperature in K.")
    times = payload["timeS"]
    if (not isinstance(times, list) or not 11 <= len(times) <= 1801
            or any(not numeric(value, index, index) for index, value in enumerate(times))):
        raise ValueError("Expected the complete 1 s source grid from 0 to 10–1800 s.")
    parts = payload["parts"]
    if (not isinstance(parts, list) or len(parts) != 2 or any(not isinstance(part, dict) for part in parts)
            or tuple(part.get("partId") for part in parts) != CELL_IDS):
        raise ValueError("The insulated fixture requires the registered cell-1 and cell-2 in order.")

    for index, part in enumerate(parts, 1):
        geometry = {"shape": "cylinder", "axis": "y", "id": f"cell-{index}", "label": f"Cell {index}",
                    "position": [(2 * index - 3) * (2 * RADIUS_M + GAP_M) / 2, HEIGHT_M / 2, 0],
                    "size": [2 * RADIUS_M, HEIGHT_M, 2 * RADIUS_M]}
        material = {"volumetricHeatCapacityJKM3": CAPACITY_J_K_M3, "source": CAPACITY_SOURCE}
        if (part.keys() != {"partId", "geometry", "volumeM3", "powerW", "powerDensityWM3", "energyJ", "effectiveMaterial"}
                or part["geometry"] != geometry or part["effectiveMaterial"] != material or not close(part["volumeM3"], VOLUME_M3)):
            raise ValueError("Cell geometry, volume or effective heat capacity differs from the registered fixture.")
        watts, density = part["powerW"], part["powerDensityWM3"]
        if (not isinstance(watts, list) or not isinstance(density, list) or len(watts) != len(times) or len(density) != len(times)
                or not all(numeric(w, 0, 20) and numeric(q, 0, 20 / VOLUME_M3) and close(q * part["volumeM3"], w)
                           for w, q in zip(watts, density, strict=True))):
            raise ValueError("Heat power in W and density in W/m³ must agree at every source time.")
        if not close(part["energyJ"], math.fsum((a + b) / 2 for a, b in pairwise(watts))):
            raise ValueError("Cell heat energy in J does not match the integrated source history.")
    if not close(payload["totalEnergyJ"], math.fsum(part["energyJ"] for part in parts)):
        raise ValueError("Total energy in J does not match the registered cell histories.")


def foam_file(case, name, body, kind="dictionary"):
    path = case / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"FoamFile {{ version 2.0; format ascii; class {kind}; object {path.name}; }}\n{body}\n", encoding="ascii")


def step_rates(density, step_s):
    """Use the exact interval-average rate of the piecewise-linear input at each Euler end time."""
    rates = [(0, density[0] / CAPACITY_J_K_M3)]
    segments = round(1 / step_s)
    for second, (a, b) in enumerate(pairwise(density)):
        rates.extend((second + j * step_s, (a + (b - a) * (j - 0.5) * step_s) / CAPACITY_J_K_M3)
                     for j in range(1, segments + 1))
    return rates


def write_case(case, ambient, density, step, duration):
    side = math.sqrt(VOLUME_M3 / HEIGHT_M)
    foam_file(case, "system/blockMeshDict", f"""convertToMeters 1;
vertices ((0 0 0) ({side:.17g} 0 0) ({side:.17g} {HEIGHT_M:.17g} 0) (0 {HEIGHT_M:.17g} 0)
          (0 0 {side:.17g}) ({side:.17g} 0 {side:.17g}) ({side:.17g} {HEIGHT_M:.17g} {side:.17g}) (0 {HEIGHT_M:.17g} {side:.17g}));
blocks (hex (0 1 2 3 4 5 6 7) (2 2 2) simpleGrading (1 1 1));
boundary (insulated {{ type wall; faces ((0 4 7 3) (1 2 6 5) (0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7)); }});""")
    foam_file(case, "0/T", f"dimensions [0 0 0 1 0 0 0]; internalField uniform {ambient:.17g}; "
              "boundaryField { insulated { type zeroGradient; } }", "volScalarField")
    foam_file(case, "constant/transportProperties", "DT [0 2 -1 0 0 0 0] 1e-6;")
    table = " ".join(f"({time:.17g} {rate:.17g})" for time, rate in step_rates(density, step))
    foam_file(case, "constant/fvOptions", "heat { type scalarSemiImplicitSource; selectionMode all; volumeMode specific; "
              f"sources {{ T {{ explicit table ({table}); implicit 0; }} }} }}")
    foam_file(case, "system/controlDict", f"""application laplacianFoam;
startFrom startTime; startTime 0; stopAt endTime; endTime {duration}; deltaT {step};
writeControl timeStep; writeInterval {round(duration / step)}; writeFormat ascii; writePrecision 16;
writeCompression off; timeFormat general; timePrecision 12; runTimeModifiable false;""")
    foam_file(case, "system/fvSchemes", """ddtSchemes { default Euler; } gradSchemes { default Gauss linear; }
divSchemes { default none; } laplacianSchemes { default Gauss linear orthogonal; }
interpolationSchemes { default linear; } snGradSchemes { default orthogonal; }""")
    foam_file(case, "system/fvSolution", "solvers { T { solver PCG; preconditioner DIC; tolerance 1e-13; relTol 0; } } "
              "SIMPLE { nNonOrthogonalCorrectors 0; }")


def command(case, deadline, program, *args):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise RuntimeError("OpenFOAM heat closure exceeded its 40 s runtime budget.")
    cmd = [str(ENTRYPOINT), program] if ENTRYPOINT.is_file() else [program]
    completed = subprocess.run([*cmd, "-case", str(case), *args], capture_output=True, encoding="utf-8",
                               errors="replace", timeout=remaining, check=False)
    if completed.returncode:
        diagnostic = completed.stdout + completed.stderr
        raise RuntimeError(f"{program} failed (exit {completed.returncode}):\n{diagnostic[-1500:]}")
    return completed.stdout


def mean_temperature(field):
    if match := re.search(rf"\binternalField\s+uniform\s+({NUMBER})\s*;", field):
        values = [float(match[1])] * 8
    elif match := re.search(r"\binternalField\s+nonuniform\s+List<scalar>\s+8\s*\(([^()]*)\)\s*;", field, re.S):
        values = [float(value) for value in match[1].split()]
    else:
        raise ValueError("OpenFOAM did not produce a temperature field for the registered mesh.")
    if len(values) != 8 or any(not math.isfinite(value) for value in values):
        raise ValueError("OpenFOAM returned an invalid temperature field.")
    return math.fsum(values) / len(values)


def audit(payload):
    validate(payload)
    ambient = payload["ambientK"]
    duration = len(payload["timeS"]) - 1
    deadline = monotonic() + 40
    checks = []
    with TemporaryDirectory(prefix="bess-heat-closure-") as workspace:
        for index, part in enumerate(payload["parts"]):
            for step in STEPS_S:
                case = Path(workspace) / f"cell{index}-step{step:g}"
                write_case(case, ambient, part["powerDensityWM3"], step, duration)
                command(case, deadline, "blockMesh")
                mesh_log = command(case, deadline, "checkMesh")
                volume = re.search(rf"\bTotal volume\s*=\s*({NUMBER})", mesh_log)
                if "Mesh OK." not in mesh_log or not volume or not math.isclose(float(volume[1]), VOLUME_M3, rel_tol=1e-5):
                    raise RuntimeError("OpenFOAM mesh failed or changed the registered control volume.")
                solve_log = command(case, deadline, "laplacianFoam")
                if not re.search(r"version=v?2512\b|OpenFOAM-v?2512\b", solve_log):
                    raise RuntimeError("The registered heat closure requires OpenFOAM v2512.")
                final_temperature = mean_temperature((case / str(duration) / "T").read_text(encoding="ascii"))
                stored = (final_temperature - ambient) * VOLUME_M3 * CAPACITY_J_K_M3
                expected = part["energyJ"]
                error = abs(stored - expected)
                tolerance = max(1e-6, expected * 1e-5)
                if error > tolerance:
                    raise RuntimeError(f"Heat-energy closure exceeded tolerance for {part['partId']} at {step:g} s.")
                checks.append({"partId": part["partId"], "stepS": step, "meanK": final_temperature,
                               "energyJ": stored, "expectedEnergyJ": expected, "absoluteErrorJ": error, "toleranceJ": tolerance})
    return {"schemaVersion": 1, "case": CASE, "solverVersion": "OpenFOAM v2512 · laplacianFoam",
            "baseRevisionId": payload["baseRevisionId"], "inputSha256": payload["inputSha256"],
            "heatSha256": payload["sha256"], "durationS": duration, "checks": checks,
            "scope": "Conservative heat-source closure in independent equal-volume insulated control volumes."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("heat_exchange", type=Path)
    args = parser.parse_args()
    try:
        with args.heat_exchange.open("rb") as source:
            raw = source.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("Heat exchange exceeds the 1 MB reference-fixture limit.")
        print(json.dumps(audit(json.loads(raw)), ensure_ascii=True, allow_nan=False))
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Heat closure failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
