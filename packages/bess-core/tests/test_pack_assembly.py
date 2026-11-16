from collections import Counter

import pytest
from pydantic import ValidationError

from bess_core.cad import Cad
from bess_core.cad_geometry import part_shape
from bess_core.checks import evaluate
from bess_core.models import Fixture
from bess_core.pack_design import (
    TOPWELL_ASSEMBLY, TOPWELL_CELL_LABEL, TOPWELL_GAP_MM, TOPWELL_SIZE_MM, TOPWELL_SOURCE,
    PackRequirements, compile_pack,
)
from bess_core.pack_review import verify_pack


def test_topwell_4s2p_assembly_persists_geometry_and_checks_physical_nets():
    values = dict(assembly=TOPWELL_ASSEMBLY, seriesCells=4, parallelCells=2, cellLabel=TOPWELL_CELL_LABEL,
                  cellSizeMm=list(TOPWELL_SIZE_MM), gapMm=TOPWELL_GAP_MM, cellShape="cylinder", dimensionSource=TOPWELL_SOURCE)
    with pytest.raises(ValidationError, match="Topwell"):
        PackRequirements.model_validate({**values, "dimensionSource": "https://example.org/other"})
    requirements = PackRequirements.model_validate(values)
    design = compile_pack("test", "Module", requirements)
    design = Fixture.model_validate_json(design.model_dump_json(by_alias=True))
    assert Counter(part.kind for part in design.parts) == dict(module=1, cell=8, tray=1, busbar=5, insulator=10)
    assert not design.routes
    cells = [part for part in design.parts if part.kind == "cell"]
    assert [part.cad.terminal_up for part in cells] == ["positive", "positive", "negative", "negative"] * 2
    assert {part.cad.source for part in cells} == {TOPWELL_SOURCE}
    bar = next(part for part in design.parts if part.id == "busbar-series-2")
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_OUT

    x, y, z = bar.position
    opening = gp_Pnt(1000 * x + 8, 1000 * y, 1000 * z)
    assert BRepClass3d_SolidClassifier(part_shape(bar), opening, 1e-6).State() == TopAbs_OUT
    cad, _ = Cad._evaluate(evaluate(design, "r0", 0), 0, {})
    assert len(cad["meshes"]) == 24 and all(len(view) == 24 for view in cad["projections"].values())
    checks = {item["id"]: item for item in verify_pack(design, requirements, "r0")}
    assert not [key for key, item in checks.items() if item["status"] == "fail"]
    assert all(checks[check]["status"] == "pass" for check in
               ("cad.assembly", "cad.holder-fit", "electrical.busbar-contacts", "electrical.netlist"))
    assert "25 tiếp xúc" in checks["cad.assembly"]["detail"]
    assert checks["physics.inputs"]["status"] == "insufficient"
    assert checks["standards.insulation"]["status"] == "insufficient"
    assert "khoảng cách hình học nhỏ nhất" in checks["standards.insulation"]["detail"]

    bar.position[1] -= 0.001
    moved = {item["id"]: item for item in verify_pack(design, requirements, "r0")}
    assert moved["electrical.busbar-contacts"]["status"] == "fail"
    assert moved["electrical.netlist"]["status"] == "pass"
