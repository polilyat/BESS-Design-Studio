"""Compare the public LG M50 cell 04 discharge with SPMe and a radial thermal mesh."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.linalg import lu_factor, lu_solve

from bess_core.pybamm_worker import BatteryFixture, run_case

HERE = Path(__file__).resolve().parent
ORIGINAL_SHA = "e1cbb60e79911824d5559f12db8e8ecdd4781d077a45f5b1ecbcf103aa271d9e"
WINDOW_SHA = "4d575f8a4c91d9ad329d987023fa45b4cb4389a017625251f6323d49d4efb665"
DOI = "https://doi.org/10.5281/zenodo.4032561"
WINDOW = HERE / "LGM50_cell04_window.csv"
# Effective isotropic radial conductivity is an assumption for this cell-scale comparison.
CONDUCTIVITY = 0.5  # W/(m K)


def read_window(original):
    if sha256(WINDOW.read_bytes()).hexdigest() != WINDOW_SHA:
        raise ValueError("Cell 04 excerpt SHA-256 mismatch")
    lines = WINDOW.read_text().splitlines()
    if original:
        raw = original.read_bytes()
        if sha256(raw).hexdigest() != ORIGINAL_SHA:
            raise ValueError("Original Zenodo file SHA-256 mismatch")
        source = raw.decode("utf-8-sig").splitlines()
        first = next(i for i, line in enumerate(source) if line.startswith("Rec,"))
        selected = [
            line for line in source[first + 1 :] if line and 4739 <= int(line.split(",")[0]) <= 4779
        ]
        if lines != [source[first], *selected]:
            raise ValueError("Excerpt differs from the original records")
    rows = list(csv.DictReader(lines))
    if [int(row["Rec"]) for row in rows] != list(range(4739, 4780)):
        raise ValueError("Incomplete source window")
    if any((row["Cycle C"], row["Step"], row["Md"]) != ("4", "17", "D") for row in rows[1:]):
        raise ValueError("Selected data is outside the specified cycle/step")
    return rows


def surface_mesh(n, module, elapsed, initial, chamber, heat_curve):
    # Insulated ends and axial symmetry. Each shell receives heat proportional to volume.
    radius, height = module["radiusM"], module["heightM"]
    faces = np.linspace(0, radius, n + 1)
    volumes = np.pi * height * np.diff(faces**2)
    heat_fraction = volumes / volumes.sum()
    capacity = volumes * module["volumetricHeatCapacityJKM3"]
    dr = radius / n
    areas = 2 * np.pi * height * faces
    conductances = CONDUCTIVITY * areas[1:-1] / dr
    boundary = 1 / (module["thermalResistanceKW"] + dr / (2 * CONDUCTIVITY * areas[-1]))
    matrix = np.zeros((n, n))
    for i, g in enumerate(conductances):
        matrix[i, i] -= g
        matrix[i + 1, i + 1] -= g
        matrix[i, i + 1] += g
        matrix[i + 1, i] += g
    matrix[-1, -1] -= boundary
    heat = lambda time: np.interp(time, heat_curve[:, 0], heat_curve[:, 1])
    ambient = lambda time: np.interp(time, *chamber)

    def force(time):
        out = heat_fraction * heat(time)
        out[-1] += boundary * ambient(time)
        return out

    state = np.full(n, initial)
    mass_matrix = np.diag(capacity)
    start = 0.0
    outputs = []
    incoming = outgoing = 0.0
    for stop in elapsed:
        # Align the numerical endpoint with each observation; dt never exceeds one second.
        count = int(np.ceil(stop - start))
        dt = (stop - start) / count
        solver = lu_factor(mass_matrix - 0.5 * dt * matrix)
        rhs_matrix = mass_matrix + 0.5 * dt * matrix
        for i in range(count):
            t0, t1 = start + i * dt, start + (i + 1) * dt
            update = lu_solve(solver, rhs_matrix @ state + 0.5 * dt * (force(t0) + force(t1)))
            incoming += 0.5 * dt * (heat(t0) + heat(t1))
            outgoing += 0.5 * dt * boundary * (state[-1] - ambient(t0) + update[-1] - ambient(t1))
            state = update
        heat_loss = boundary * (state[-1] - ambient(stop))
        outputs.append(ambient(stop) + heat_loss * module["thermalResistanceKW"])
        start = stop
    stored = float(capacity @ (state - initial))
    return np.array(outputs), {
        "generatedJ": incoming,
        "removedJ": outgoing,
        "storedJ": stored,
        "residualJ": incoming - outgoing - stored,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--original", type=Path, help="Optionally verify the excerpt against the full Zenodo CSV"
    )
    parser.add_argument("--fixtures", type=Path, default=HERE.parents[2] / "fixtures")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = read_window(args.original)
    samples = rows[1:-1]
    secs = np.array([float(r["Step Time [s]"]) for r in samples])
    surface = np.array([float(r["Temperature Cell [degC]"]) for r in samples])
    voltage = np.array([float(r["Voltage [V]"]) for r in samples])
    ambient = np.array([float(r["Temperature Chamber [degC]"]) for r in rows])
    initial = float(rows[0]["Temperature Cell [degC]"])
    chamber = np.r_[0.0, secs, float(rows[-1]["Step Time [s]"])], ambient
    inputs = args.fixtures / "simulation"
    battery_file, module_file = inputs / "pybamm.json", inputs / "simscape-module-2s1p.json"
    battery = BatteryFixture.model_validate_json(battery_file.read_bytes())
    module = json.loads(module_file.read_bytes())
    if secs[-1] > battery.durationS:
        raise ValueError("Battery fixture does not cover this discharge")
    # Fix the initial and SPMe ambient temperatures from the pre-discharge record.
    solution = run_case(
        battery.model_copy(
            update={"initialTemperatureK": initial + 273.15, "ambientTemperatureK": ambient[0] + 273.15}
        )
    )
    if any(check["status"] == "fail" for check in solution["checks"]):
        raise RuntimeError("SPMe numerical verification failed")
    curves = {s["id"]: np.array(s["points"]) for s in solution["series"]}
    predicted_voltage = np.interp(secs, *curves["voltage"].T)
    meshes, balances = {}, {}
    for n in (8, 16, 32):
        meshes[n], balances[n] = surface_mesh(n, module, secs, initial, chamber, curves["heat"])
    mesh_deltas = [float(np.max(np.abs(meshes[b] - meshes[a]))) for a, b in ((8, 16), (16, 32))]
    if mesh_deltas[1] >= mesh_deltas[0] or max(abs(b["residualJ"]) for b in balances.values()) > 1e-5:
        raise RuntimeError("Mesh sensitivity or discrete energy balance did not converge")
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    comparison = [
        {
            "record": int(r["Rec"]),
            "elapsedS": float(t),
            "elapsedText": r["Step Time [s]"],
            "measuredSurfaceC": float(tm),
            "predictedSurfaceC": float(meshes[32][i]),
            "surfaceByRadialCells": {n: float(meshes[n][i]) for n in meshes},
            "measuredVoltageV": float(vm),
            "predictedVoltageV": float(predicted_voltage[i]),
            "measuredCurrentA": float(r["Current [A]"]),
            "chamberC": float(ambient[i + 1]),
        }
        for i, (r, t, tm, vm) in enumerate(zip(samples, secs, surface, voltage, strict=True))
    ]
    summary = {
        "scope": "Laboratory cell 04, cycle 4 step 17. Model parameters were fixed before comparison.",
        "thermalBoundary": "Adiabatic ends, uniform volumetric heat, observed variable chamber temperature.",
        "clock": "Measured Step Time [s]. The replay uses the Unix epoch as a reference origin.",
        "sourceDoi": DOI,
        "license": "CC BY 4.0",
        "sourceFile": "LGM50_cell04.csv",
        "originalSha256": ORIGINAL_SHA,
        "windowSha256": sha256(WINDOW.read_bytes()).hexdigest(),
        "fixtureDigests": {
            p.name: sha256(p.read_bytes()).hexdigest() for p in (battery_file, module_file)
        },
        "solver": solution["solver"],
        "solverVersion": solution["solverVersion"],
        "initialSurfaceC": initial,
        "initialChamberC": float(ambient[0]),
        "currentA": battery.currentA,
        "conductivityWmK": CONDUCTIVITY,
        "ambientResistanceKW": module["thermalResistanceKW"],
        "volumetricHeatCapacityJKM3": module["volumetricHeatCapacityJKM3"],
        "radiusM": module["radiusM"],
        "heightM": module["heightM"],
        "solverStepMaxS": 1,
        "meshDeltaMaxK": mesh_deltas,
        "energyByRadialCells": balances,
        "surfaceRmseK": float(np.mean((meshes[32] - surface) ** 2) ** 0.5),
        "maxSurfaceErrorK": float(np.max(np.abs(meshes[32] - surface))),
        "voltageRmseV": float(np.mean((predicted_voltage - voltage) ** 2) ** 0.5),
        "count": len(samples),
        "samples": comparison,
    }
    (output / "thermal-comparison.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    overview = {k: v for k, v in summary.items() if k != "samples"}
    overview["finalSample"] = comparison[-1]
    (output / "thermal-summary.json").write_text(json.dumps(overview, indent=2, allow_nan=False) + "\n")
    print(
        json.dumps(
            {k: summary[k] for k in ("count", "surfaceRmseK", "voltageRmseV", "meshDeltaMaxK")}, indent=2
        )
    )


if __name__ == "__main__":
    main()
