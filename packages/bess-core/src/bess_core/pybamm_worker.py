"""Solve one sourced cell fixture. Results cover the cell and declared scenario only."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, HttpUrl


class FixtureSource(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: Annotated[str, Field(min_length=1, max_length=180)]
    url: HttpUrl


class BatteryFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    fixtureId: Annotated[str, Field(min_length=1, max_length=120)]
    parameterSet: Literal["Chen2020"]
    model: Literal["SPMe"]
    thermal: Literal["lumped"]
    initialSoc: Annotated[FiniteFloat, Field(gt=0, le=1)]
    currentA: Annotated[FiniteFloat, Field(gt=0, le=7.5)]
    durationS: Annotated[int, Field(ge=10, le=3600)]
    ambientTemperatureK: Annotated[FiniteFloat, Field(ge=273.15, le=313.15)]
    initialTemperatureK: Annotated[FiniteFloat, Field(ge=273.15, le=313.15)]
    provenance: Annotated[list[FixtureSource], Field(min_length=1, max_length=8)]


def run_case(fixture: BatteryFixture) -> dict:
    os.environ["PYBAMM_DISABLE_TELEMETRY"] = "true"
    import numpy as np
    import pybamm

    variables = {
        "voltage": "Terminal voltage [V]",
        "temperature": "Volume-averaged cell temperature [K]",
        "current": "Current [A]",
        "capacity": "Discharge capacity [A.h]",
        "heat": "Total heating [W]",
        "cooling": "Surface total cooling [W]",
        "volume": "Cell thermal volume [m3]",
        "heat_capacity": "Volume-averaged effective heat capacity [J.K-1.m-3]",
    }

    def solve(grid_points: int, rtol: float, atol: float) -> tuple:
        params = pybamm.ParameterValues(fixture.parameterSet)
        params.update({
            "Current function [A]": fixture.currentA,
            "Ambient temperature [K]": fixture.ambientTemperatureK,
            "Initial temperature [K]": fixture.initialTemperatureK,
        })
        model = pybamm.lithium_ion.SPMe({"thermal": fixture.thermal})
        grid = dict.fromkeys(("x_n", "x_s", "x_p", "r_n", "r_p"), grid_points)
        simulation = pybamm.Simulation(
            model, parameter_values=params, var_pts=model.default_var_pts | grid,
            solver=pybamm.IDAKLUSolver(rtol=rtol, atol=atol, on_extrapolation="error"),
        )
        times = np.linspace(0, fixture.durationS, fixture.durationS + 1)
        solution = simulation.solve([0, fixture.durationS], t_interp=times, initial_soc=fixture.initialSoc)
        end = float(solution.t[-1])
        if abs(end - fixture.durationS) > 1e-6 or solution.termination != "final time":
            raise ValueError(f"Unexpected solver termination at {end:.3f} s: {solution.termination}")
        values = {name: np.asarray(solution[variable](times)) for name, variable in variables.items()}
        if any(value.shape != times.shape or not np.all(np.isfinite(value)) for value in values.values()):
            raise ValueError("Malformed or nonfinite solver series")
        return times, values

    _, coarse = solve(40, 1e-7, 1e-9)
    times, fine = solve(80, 1e-9, 1e-11)
    voltage, temperature, heat = (fine[key] for key in ("voltage", "temperature", "heat"))
    measured_ah = float(fine["capacity"][-1] - fine["capacity"][0])
    expected_ah = fixture.currentA * fixture.durationS / 3600
    current_error_a = float(np.max(np.abs(fine["current"] - fixture.currentA)))
    capacity_error_ah = abs(measured_ah - expected_ah)

    generated_heat_j = float(np.trapezoid(heat, times))
    removed_heat_j = -float(np.trapezoid(fine["cooling"], times))
    thermal_capacity_j_per_k = fine["heat_capacity"] * fine["volume"]
    # Integrate C(T)dT with sampled total heat capacity, including any temperature dependence.
    stored_heat_j = float(np.trapezoid(thermal_capacity_j_per_k, temperature))
    heat_residual_j = abs(generated_heat_j - removed_heat_j - stored_heat_j)
    heat_tolerance_j = max(0.05, 0.001 * abs(generated_heat_j))

    max_voltage_delta_v = float(np.max(np.abs(coarse["voltage"] - voltage)))
    max_temperature_delta_k = float(np.max(np.abs(coarse["temperature"] - temperature)))

    def check(key: str, label: str, passed: bool, detail: str) -> dict:
        return {"id": key, "label": label, "status": "pass" if passed else "fail", "detail": detail}

    samples = np.linspace(0, len(times) - 1, min(181, len(times)), dtype=int)
    series = [
        {"id": key, "label": label, "xUnit": "s", "yUnit": unit,
         "points": [[float(times[i]), float(fine[key][i])] for i in samples]}
        for key, label, unit in (
            ("voltage", "Điện áp đầu cực cell", "V"),
            ("temperature", "Nhiệt độ trung bình cell", "K"),
            ("heat", "Công suất nhiệt sinh ra", "W"),
        )
    ]

    return {
        "solver": "PyBaMM",
        "solverVersion": pybamm.__version__,
        "fixtureId": fixture.fixtureId,
        "provenance": [source.model_dump(mode="json") for source in fixture.provenance],
        "metrics": [
            {"label": label, "value": value, "unit": unit} for label, value, unit in (
                ("Mô hình cell", "LG M50 · Chen2020 · SPMe + lumped · IDAKLU", ""),
                ("Thời gian xả", fixture.durationS, "s"),
                ("Dòng xả", fixture.currentA, "A"),
                ("Điện áp ban đầu", float(voltage[0]), "V"),
                ("Điện áp cuối", float(voltage[-1]), "V"),
                ("Dung lượng đã xả", measured_ah, "Ah"),
                ("Nhiệt độ cực đại", float(np.max(temperature)), "K"),
                ("Nhiệt sinh ra", generated_heat_j, "J"),
                ("Sai số cân bằng nhiệt", heat_residual_j, "J"),
            )
        ],
        "checks": [
            check("battery.discharge-charge-balance", "Đối chiếu dòng và dung lượng",
                  current_error_a <= 1e-6 and capacity_error_ah <= 1e-6,
                  f"ΔI cực đại {current_error_a:.3g} A (≤ 1e-6 A), |Q − It| {capacity_error_ah:.3g} Ah (≤ 1e-6 Ah)."),
            check("battery.thermal-balance", "Cân bằng nhiệt của mô hình cell",
                  heat_residual_j <= heat_tolerance_j,
                  f"|Nhiệt sinh − nhiệt thải − nhiệt tích lũy| = {heat_residual_j:.4g} J (≤ {heat_tolerance_j:.4g} J)."),
            check("battery.refinement", "Độ nhạy lưới và dung sai solver",
                  max_voltage_delta_v <= 0.005 and max_temperature_delta_k <= 0.05,
                  f"40 → 80 điểm mỗi miền đã tinh chỉnh, rtol 1e-7 → 1e-9. ΔV cực đại {max_voltage_delta_v:.4g} V (≤ 0,005 V), "
                  f"ΔT cực đại {max_temperature_delta_k:.4g} K (≤ 0,05 K)."),
            {"id": "battery.measured-data", "label": "Xác nhận bằng số đo độc lập", "status": "insufficient",
             "detail": "Chưa đối chiếu chuỗi mẫu LG M50 đo được theo cùng điều kiện. Kết quả chỉ dùng cho ca cell mô phỏng."},
        ],
        "series": series,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.fixture.open("rb") as fixture_file:
            content = fixture_file.read(16_385)
        if len(content) > 16_384:
            raise ValueError("Battery fixture exceeds 16 KiB")
        payload = run_case(BatteryFixture.model_validate_json(content))
        result = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    except Exception as error:
        print(f"PyBaMM worker: {error}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(result.encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
