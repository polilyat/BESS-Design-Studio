"""Fixed FEM and transient electrical/thermal reference cases using SciPy."""

import numpy as np
import scipy
from scipy.integrate import solve_ivp
from scipy.interpolate import RegularGridInterpolator

from ..models import DesignError
from . import concept_pde, concept_thermal_reference, portable_cuboid
from .portable_report import check, metric, series, source


SCIPY = source("SciPy · sparse linear algebra and integration", "https://docs.scipy.org/doc/scipy/")


def cuboid(cfg):
    meshes = [portable_cuboid.solve(cfg, level) for level in (2, 3)]
    runtime = {"inputSha256": cfg["inputSha256"], "version": "SciPy " + scipy.__version__,
               "fixedFace": 1, "loadedFace": 2, "meshes": meshes}
    verified = concept_pde.verify(cfg, runtime)
    checks = [{k: v for k, v in row.items() if k != "partIds"} for row in verified["checks"]]
    if cfg["request"]["analysis"] == "structuralStatic":
        quantity, label, unit = "maxDisplacementM", "Chuyển vị lớn nhất", "m"
    else:
        quantity, label, unit = "midTemperatureK", "Nhiệt độ giữa khối", "K"
    sensitivity = series("mesh", label, [m["nodes"] for m in meshes], [m[quantity] for m in meshes], "nút", unit)
    return verified["metrics"], checks, [sensitivity], [SCIPY]


def thermal(cfg, case_id):
    if case_id == "scipy-3cell":
        ambient = cfg["ambientK"] - 273.15
        capacity = np.full(3, cfg["massKg"] * cfg["specificHeatJKgK"])
        to_ambient = np.full(3, 1 / cfg["toAmbientKW"])
        coupling = [(0, 1, 1 / cfg["betweenCellsKW"]), (1, 2, 1 / cfg["betweenCellsKW"])]
        duration, watts = cfg["durationS"], cfg["heatW"]
        labels = ["Cell gia nhiệt", "Cell giữa", "Cell cuối"]
    else:
        ambient = concept_thermal_reference.AMBIENT_C
        duration, watts = concept_thermal_reference.DURATION_S, concept_thermal_reference.HEAT_W
        capacity = np.array(cfg["capacities"])
        contact, plate, coolant = cfg["conductances"]
        to_ambient = np.array([0, 0, coolant])
        coupling = [(0, 1, contact), (0, 2, plate), (1, 2, plate)]
        labels = ["Cell gia nhiệt", "Cell kề", "Tấm lạnh"]
    conductance = np.diag(to_ambient)
    for i, j, value in coupling:
        incidence = np.eye(3)[i] - np.eye(3)[j]
        conductance += value * np.outer(incidence, incidence)
    power = np.array([watts, 0, 0])
    times = np.arange(duration + 1)
    sol = solve_ivp(lambda t, rise: (power - conductance @ rise) / capacity, (0, duration), np.zeros(3),
                    t_eval=times, rtol=1e-10, atol=1e-12)
    if not sol.success:
        raise DesignError("solver_failed", sol.message)
    temperatures = sol.y + ambient
    removed = np.trapezoid(to_ambient @ sol.y, times)
    residual = abs(watts * duration - capacity @ sol.y[:, -1] - removed)
    metrics = [metric(label, values[-1], "°C") for label, values in zip(labels, temperatures)]
    metrics.append(metric("Sai số cân bằng nhiệt", residual, "J"))
    checks = [check("balance", "Cân bằng năng lượng", residual <= 0.5, "So sánh nhiệt cấp, nhiệt tích lũy và nhiệt thải."),
              check("calibration", "Hiệu chuẩn truyền nhiệt", None, "Nhiệt dung và điện trở nhiệt dùng cho ca tham chiếu.")]
    if case_id == "scipy-coldplate":
        verified = concept_thermal_reference.verify(cfg, {"solverVersion": scipy.__version__, "delta": sol.y.T.tolist()})
        checks[0]["status"] = verified["checks"][0]["status"]
    else:
        checks.append(check("ordering", "Thứ tự nhiệt độ cell", all(np.diff(temperatures[:, -1]) < 0),
                            "Cell nhận nhiệt cao nhất, nhiệt độ giảm theo khoảng cách đến nguồn."))
    charts = [series("node-" + str(i + 1), label, times, values, "s", "°C")
              for i, (label, values) in enumerate(zip(labels, temperatures))]
    return metrics, checks, charts, [SCIPY]


def pack(cfg, data):
    # Sixty-four series cells share the current. Each cell has an independent polarization and thermal state.
    conductance = np.array(cfg["thermalConductanceWK"])
    count = len(conductance)
    profile = np.array(cfg["profile"])
    capacity = 3600 * data["capacityAh"]
    tables = {key: RegularGridInterpolator((data[grid], data["temperatureK"]), data[key])
              for key, grid in (("ocvV", "ocvSoc"), ("r0Ohm", "resistanceSoc"),
                                ("r1Ohm", "resistanceSoc"), ("tau1S", "resistanceSoc"))}

    def electrical(t, state):
        soc, polarization, temperature = state[0], state[1:1 + count], state[1 + count:]
        query = np.column_stack((np.full(count, soc), temperature))
        current = np.interp(t, profile[:, 0], profile[:, 1])
        r0, r1, tau = (tables[key](query) for key in ("r0Ohm", "r1Ohm", "tau1S"))
        cell_voltage = tables["ocvV"](query) - current * r0 - polarization
        irreversible = current**2 * r0 + polarization**2 / r1
        entropic = -current * temperature * np.interp(soc, data["ocvSoc"], data["entropyVK"])
        dtemp = (irreversible + entropic - conductance * (temperature - cfg["coolantK"])) / cfg["thermalMassJK"]
        derivative = np.r_[-current / capacity, (current * r1 - polarization) / tau, dtemp]
        return derivative, float(cell_voltage.sum() - current * cfg["fuseOhm"]), current

    times = np.arange(cfg["durationS"] + 1)
    initial = np.r_[cfg["initialSoc"], np.zeros(count), np.full(count, cfg["coolantK"])]
    sol = solve_ivp(lambda t, y: electrical(t, y)[0], (0, times[-1]), initial, t_eval=times,
                    rtol=1e-9, atol=1e-10, max_step=0.5)
    if not sol.success:
        raise DesignError("solver_failed", sol.message)
    samples = [electrical(t, state) for t, state in zip(times, sol.y.T)]
    volts = np.array([row[1] for row in samples])
    amps = np.array([row[2] for row in samples])
    expected_soc = cfg["initialSoc"] - np.trapezoid(amps, times) / capacity
    metrics = [metric("Điện áp nhỏ nhất", volts.min(), "V"), metric("Điện áp lớn nhất", volts.max(), "V"),
               metric("SOC cuối", sol.y[0, -1] * 100, "%"), metric("Số cell nối tiếp", count, "cell")]
    checks = [check("charge", "Cân bằng điện lượng", abs(sol.y[0, -1] - expected_soc) < 1e-7,
                    "Đối chiếu SOC với tích phân dòng điện qua chu kỳ xả và sạc."),
              check("limits", "Xác nhận pack thực", None, "Cell Bath LIC 280 Ah, nhiệt dung, cầu chì và làm mát giả định.")]
    return metrics, checks, [series("voltage", "Điện áp pack", times, volts, "s", "V"),
                             series("current", "Dòng pack", times, amps, "s", "A")], [
                                 source(data["source"]["title"], data["source"]["url"]), SCIPY]


def run(case_id, inputs):
    cfg = inputs[0]
    if case_id in ("scipy-thermal", "scipy-structural"):
        result = cuboid(cfg)
    elif case_id == "scipy-64s1p":
        result = pack(cfg, inputs[1])
    else:
        result = thermal(cfg, case_id)
    return "SciPy " + scipy.__version__, *result
