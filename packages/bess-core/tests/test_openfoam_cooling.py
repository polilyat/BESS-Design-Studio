"""Regression coverage for project geometry and the registered OpenFOAM case."""

import os
import json
from pathlib import Path
import subprocess

import pytest

from bess_core.integrations.openfoam_cooling import compile_case, execute
from bess_core.models import DesignError


CELLS = [
    {"id": f"cell-{i}-{j}", "position": [i * 0.025, 0.035, j * 0.025], "size": [0.021, 0.070, 0.021]}
    for i in range(3)
    for j in range(2)
]


def settings(fluid="air", velocity=0.2):
    return {"fluid": fluid, "inlet_velocity_m_s": velocity, "inlet_temperature_c": 25,
            "heat_w_by_part": {cell["id"]: 0.20 for cell in CELLS}, "heat_source": "Reference estimate"}


def test_compiler_hash_reacts_to_geometry_and_boundary_conditions():
    original = compile_case("r1", CELLS, **settings())
    assert original == compile_case("r1", list(reversed(CELLS)), **settings())
    assert original["inputSha256"] != compile_case("r2", CELLS, **settings())["inputSha256"]
    moved = [dict(cell, position=[*cell["position"][:2], cell["position"][2] + .002]) for cell in CELLS]
    assert original["inputSha256"] != compile_case("r1", moved, **settings())["inputSha256"]
    assert original["heatW"] == pytest.approx(1.2)
    with pytest.raises(DesignError, match="đã chốt"):
        execute(original | {"inletVelocityMS": 0.201})


def test_compiler_rejects_unmapped_heat_and_unsupported_water_flow():
    params = settings()
    params["heat_w_by_part"].pop("cell-0-0")
    with pytest.raises(DesignError, match="công suất nhiệt"):
        compile_case("r1", CELLS, **params)
    with pytest.raises(DesignError, match="chảy tầng"):
        compile_case("r1", CELLS, **settings("water", .8))


def test_cad_case_binds_closed_surfaces_and_rejects_missing_geometry():
    from bess_core.cad_geometry import box_shape, cylinder_shape, mesh

    surfaces = [{"partId": x["id"], **mesh(cylinder_shape(x["position"], x["size"]))} for x in CELLS]
    tray = {"partId": "tray", **mesh(box_shape([.025, -.003, .0125], [.07, .003, .045]))}
    result = compile_case("r1", CELLS, cad_surfaces=[*surfaces, tray], **settings())
    assert result["thermalModel"] == "cad-air-convection"
    assert result["geometry"]["cadParts"][-1] == "tray"
    assert result["geometry"]["boundsM"][0][1] < -.01
    assert result == compile_case("r1", CELLS, cad_surfaces=[tray, *reversed(surfaces)], **settings())
    assert result["inputSha256"] != compile_case("r1", CELLS, cad_surfaces=surfaces, **settings())["inputSha256"]
    with pytest.raises(DesignError, match="không khớp"):
        execute(result | {"geometry": result["geometry"] | {"cadSha256": "wrong"}})
    with pytest.raises(DesignError, match="cần kín"):
        compile_case("r1", CELLS, cad_surfaces=[*surfaces, tray | {"indices": tray["indices"][3:]}], **settings())
    with pytest.raises(DesignError, match="Thiếu bề mặt CAD"):
        compile_case("r1", CELLS, cad_surfaces=surfaces[:-1], **settings())
    with pytest.raises(DesignError, match="kênh và cổng"):
        compile_case("r1", CELLS, cad_surfaces=surfaces, **settings("water", .05))


@pytest.mark.skipif(not os.getenv("BESS_TEST_CAD_OPENFOAM_IMAGE"), reason="needs the CAD OpenFOAM worker image")
def test_actual_openfoam_uses_all_topwell_assembly_solids():
    from bess_core.cad_geometry import mesh, part_shape
    from bess_core.pack_assembly import (
        TOPWELL_ASSEMBLY, TOPWELL_CELL_LABEL, TOPWELL_SIZE_MM, TOPWELL_SOURCE,
    )
    from bess_core.pack_design import PackRequirements, compile_pack

    design = compile_pack("qa", "CAD 4S2P", PackRequirements(
        assembly=TOPWELL_ASSEMBLY, seriesCells=4, parallelCells=2,
        cellLabel=TOPWELL_CELL_LABEL, cellSizeMm=list(TOPWELL_SIZE_MM),
        cellShape="cylinder", dimensionSource=TOPWELL_SOURCE))
    cells = [part.model_dump(by_alias=True) for part in design.parts if part.kind == "cell"]
    surfaces = [{"partId": part.id, **mesh(part_shape(part))} for part in design.parts if part.cad]
    case = compile_case("r0", cells, cad_surfaces=surfaces, fluid="air", inlet_velocity_m_s=.1,
                        inlet_temperature_c=25, heat_w_by_part=dict.fromkeys((cell["id"] for cell in cells), .1),
                        heat_source="Numerical smoke case")
    solver = ("import json,sys; from bess_core.integrations.openfoam_cooling import execute; "
              "print(json.dumps(execute(json.load(sys.stdin))))")
    source = Path(__file__).resolve().parents[1] / "src"
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--memory", "768m", "--cpus", "1", "-i",
         "--mount", f"type=bind,source={source},target=/src,readonly", "-e", "PYTHONPATH=/src",
         os.environ["BESS_TEST_CAD_OPENFOAM_IMAGE"], "python", "-c", solver],
        input=json.dumps(case), capture_output=True, text=True, encoding="utf-8", timeout=760,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    geometry = report["geometry"]
    assert geometry["cadSha256"] == case["geometry"]["cadSha256"]
    assert len(geometry["cadParts"]) == len(geometry["exposedAreaM2ByPart"]) == 24
    assert all(area > 0 for area in geometry["exposedAreaM2ByPart"].values())
    assert "cadSurfaces" not in geometry
    assert report["outletTemperatureC"] > 25 and report["pressureDropPa"] > 0
    assert all(check["status"] == "pass" for check in report["checks"][:-1]), report["checks"]
    assert "residual U" in report["checks"][1]["detail"]


@pytest.mark.skipif(os.getenv("BESS_TEST_OPENFOAM_COOLING") != "1", reason="needs OpenFOAM v2512")
@pytest.mark.parametrize(("fluid", "speed"), [("air", 0.2), ("water", 0.05)])
def test_actual_openfoam_reports_conserved_flow_and_heat(fluid, speed):
    case = compile_case("r1", CELLS, **settings(fluid, speed))
    report = execute(case)
    assert report["solverVersion"] == "v2512"
    assert report["inputSha256"] == case["inputSha256"]
    assert [item["status"] for item in report["checks"]] == ["pass"] * 4 + ["insufficient"]
    assert report["outletTemperatureC"] > report["inletTemperatureC"]
    assert report["pressureDropPa"] > 0
    assert report["energyResidualFraction"] < 0.001
    assert report["massResidualFraction"] < 0.001
    assert max(item["temperatureC"] for item in report["fieldSamples"]) == report["peakFluidTemperatureC"]
