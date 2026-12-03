"""Registered ngspice, PyBaMM, and one-way electrical-to-CFD studies."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import scipy
from scipy.integrate import solve_ivp

from ..models import DesignError
from .portable_report import check, metric, series, source


SPICE = source("ngspice · DC operating point", "https://ngspice.sourceforge.io/docs.html")


def circuit(cfg):
    executable = shutil.which("ngspice")
    if not executable:
        raise DesignError("runtime_missing", "Thiếu ngspice CLI cho ca mạch điện.")
    version_output = subprocess.check_output([executable, "--version"], text=True, timeout=10)
    match = re.search(r"ngspice[- ]([\d.]+)", version_output, re.I)
    if not match:
        raise DesignError("invalid_result", "Không đọc được phiên bản ngspice.")
    version = "ngspice " + match[1]
    cells = cfg["cells"]
    resistance, ocv, load = cfg["resistanceOhm"], cfg["openCircuitV"], cfg["currentA"]
    nodes = {terminal: ("0" if "module-pack-negative" in net["terminals"] else f"n{i}")
             for i, net in enumerate(cfg["nets"]) for terminal in net["terminals"]}
    load_node = nodes["module-pack-positive"]
    lines = ["Studio fixed ECM operating point"]
    vectors = [f"v({load_node})"]
    for i, cell in enumerate(cells):
        positive, negative = (nodes[cell["id"] + suffix] for suffix in ("-positive", "-negative"))
        lines += [f"VE{i} s{i} {negative} {ocv}", f"R{i} s{i} {positive} {resistance}"]
        vectors.append(f"i(VE{i})")
    lines += [f"Iload {load_node} 0 {load}", ".control", "set numdgt=15", "set wr_singlescale",
              "op", "wrdata values.dat " + " ".join(vectors), "quit", ".endc", ".end"]
    with TemporaryDirectory(prefix="bess-ngspice-") as directory:
        work = Path(directory)
        (work / "reference.cir").write_text("\n".join(lines) + "\n", encoding="ascii")
        process = subprocess.run([executable, "-n", "-b", "reference.cir"], cwd=work,
                                 capture_output=True, text=True, timeout=15)
        output = work / "values.dat"
        if process.returncode or not output.is_file():
            raise DesignError("solver_failed", "ngspice chưa ghi kết quả điện áp và dòng nhánh. " + process.stderr[-450:])
        values = np.loadtxt(output)
    if values.shape != (len(cells) + 2,) or not np.isfinite(values).all():
        raise DesignError("invalid_result", "Giá trị điểm làm việc ngspice không hợp lệ.")
    volts, currents = values[1], -values[2:]
    power = currents**2 * resistance
    return version, volts, currents, power


def electric_report(cfg, case_id):
    version, volts, currents, power = circuit(cfg)
    series_count = len(cfg["nets"]) - 1
    parallel_count = len(currents) // series_count
    target = cfg["currentA"] / parallel_count
    current_error = np.max(np.abs(currents - target))
    voltage_error = abs(volts - series_count * (cfg["openCircuitV"] - cfg["resistanceOhm"] * target))
    conductance = np.array([cfg["ambientCoefficientWM2K"] * cfg["thermalGeometry"][c["id"]]["sideAreaM2"]
                            for c in cfg["cells"]])
    capacity = cfg["cellMassKg"] * cfg["specificHeatJKgK"]
    times = np.arange(cfg["durationS"] + 1)
    sol = solve_ivp(lambda t, rise: (power - conductance * rise) / capacity, (0, times[-1]), np.zeros(len(currents)),
                    t_eval=times, rtol=1e-9, atol=1e-11)
    if not sol.success:
        raise DesignError("solver_failed", sol.message)
    expected_rise = -power / conductance * np.expm1(-conductance * times[-1] / capacity)
    heat = power.sum() * times[-1]
    metrics = [metric("Điện áp pack", volts, "V"), metric("Tổng nhiệt Joule", heat, "J"),
               metric("Công suất tổn hao", power.sum(), "W"), metric("Sai số dòng nhánh", current_error, "A"),
               metric("Nhiệt độ cell cuối", cfg["ambientK"] + sol.y[:, -1].max(), "K")]
    checks = [check("topology", "Điện áp và dòng nhánh", voltage_error < 1e-8 and current_error < 1e-8,
                    f"Đối chiếu nghiệm ngspice với mạch {series_count}S{parallel_count}P cân bằng."),
              check("temperature", "Đáp ứng nhiệt", np.max(np.abs(sol.y[:, -1] - expected_rise)) < 1e-7,
                    "Đối chiếu tích phân SciPy với nghiệm nhiệt dung tập trung cho từng cell."),
              check("model", "Đối chiếu phần cứng", None, "Nguồn OCV và điện trở cell cố định trong khoảng tải.")]
    versions = f"{version} + SciPy {scipy.__version__}"
    thermal_source = source("SciPy · tích phân nhiệt theo thời gian", "https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html")
    curves = [series("temperature", "Cell nóng nhất", times, sol.y.max(axis=0) + cfg["ambientK"], "s", "K")]
    return versions, metrics, checks, curves, [SPICE, thermal_source]


def coupled(cfg, electrical):
    from . import openfoam_cooling

    needed = ("blockMesh", "checkMesh", openfoam_cooling.SOLVER, "postProcess")
    missing = [name for name in needed if not shutil.which(name)]
    if missing:
        raise DesignError("runtime_missing", "Thiếu công cụ OpenFOAM " + ", ".join(missing))
    version, volts, _, power = circuit(electrical)
    parts = electrical["cells"]
    loads = {part["id"]: float(watts) for part, watts in zip(parts, power, strict=True)}
    case = openfoam_cooling.compile_case(electrical["revisionId"], parts, fluid=cfg["fluid"],
            inlet_velocity_m_s=cfg["inletVelocityMS"], inlet_temperature_c=cfg["inletTemperatureC"],
            heat_w_by_part=loads, heat_source="Tổn hao I²R từng nhánh ngspice của ca 3S2P đã đăng ký.")
    result = openfoam_cooling.execute(case)
    metrics = [metric("Điện áp pack", volts, "V"), metric("Công suất nhiệt", result["heatW"], "W"),
               metric("Số ô lưới", result["meshCells"], "ô"), metric("Nhiệt độ khí ra", result["outletTemperatureC"], "°C"),
               metric("Sai số cân bằng nhiệt", result["energyResidualFraction"] * 100, "%")]
    labels = {"mesh": "Kiểm tra lưới", "convergence": "Hội tụ", "mass": "Bảo toàn khối lượng",
              "energy": "Bảo toàn năng lượng", "validation": "Đối chiếu thực nghiệm"}
    checks = [row | {"label": labels[row["id"]]} for row in result["checks"]]
    checks.insert(0, check("transfer", "Truyền công suất từng cell", abs(result["heatW"] - power.sum()) < 1e-9,
                           "Công suất bề mặt từng cell lấy từ dòng nhánh ngspice và điện trở tương ứng."))
    chart = series("power", "Nguồn nhiệt theo cell", range(1, len(power) + 1), power, "cell", "W")
    return version + " + OpenFOAM " + result["solverVersion"], metrics, checks, [chart], [
        SPICE, source("OpenFOAM · buoyantBoussinesqSimpleFoam", "https://www.openfoam.com/documentation/")]


def pybamm_pack(cfg):
    os.environ["PYBAMM_DISABLE_TELEMETRY"] = "true"
    import pybamm

    times = np.arange(cfg["durationS"] + 1)
    results = []
    for count in (1, cfg["series"]):
        parameters = pybamm.ParameterValues(cfg["parameterSet"])
        parameters.update({"Current function [A]": cfg["currentA"], "Ambient temperature [K]": cfg["ambientK"],
                           "Initial temperature [K]": cfg["ambientK"], "Number of cells connected in series to make a battery": count})
        model = pybamm.lithium_ion.SPMe(options={"thermal": cfg["thermal"]})
        simulation = pybamm.Simulation(model, parameter_values=parameters, solver=pybamm.IDAKLUSolver(rtol=1e-8, atol=1e-10))
        solved = simulation.solve([0, cfg["durationS"]], t_interp=times, initial_soc=cfg["initialSoc"])
        if solved.termination != "final time":
            raise DesignError("solver_failed", f"PyBaMM dừng trước thời hạn: {solved.termination}")
        results.append(solved)
    cell_voltage, pack_voltage = (s["Battery voltage [V]"](times) for s in results)
    temperature = results[-1]["Volume-averaged cell temperature [K]"](times)
    current = results[-1]["Current [A]"](times)
    capacity = results[-1]["Discharge capacity [A.h]"](times)
    discharged = capacity[-1] - capacity[0]
    error = np.max(np.abs(pack_voltage - cfg["series"] * cell_voltage))
    metrics = [metric("Điện áp pack cuối", pack_voltage[-1], "V"), metric("Điện lượng xả", discharged, "Ah"),
               metric("Nhiệt độ cell cuối", temperature[-1], "K"), metric("Sai số điện áp nối tiếp", error, "V")]
    checks = [check("series", "Điện áp của hai cell đồng nhất", error < 1e-5, "Giải độc lập ca 1 cell và 2 cell nối tiếp."),
              check("charge", "Điện lượng xả", abs(discharged - cfg["currentA"] * cfg["durationS"] / 3600) < 1e-6
                    and np.max(abs(current - cfg["currentA"])) < 1e-6, "Đối chiếu điện lượng với tích phân dòng tải."),
              check("calibration", "Hiệu chuẩn module", None, "Hai cell LG M50 đồng nhất, tham số Chen2020 và nhiệt tập trung.")]
    return "PyBaMM " + pybamm.__version__, metrics, checks, [
        series("voltage", "Điện áp pack", times, pack_voltage, "s", "V"),
        series("temperature", "Nhiệt độ cell", times, temperature, "s", "K")], [
        source("Chen et al. · LG M50", "https://doi.org/10.1149/1945-7111/ab9050"),
        source("PyBaMM · SPMe", "https://docs.pybamm.org/")]


def run(case_id, inputs):
    if case_id == "pybamm-2s1p":
        return pybamm_pack(inputs[0])
    if case_id == "ngspice-openfoam":
        return coupled(*inputs)
    return electric_report(inputs[0], case_id)
