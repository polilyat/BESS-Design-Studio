import pytest

from bess_core.cad_geometry import _read_step, bounds
from bess_core.checks import evaluate
from bess_core.electrical_design import netlist_artifact
from bess_core.powerstack import detailed
from bess_core.powerstack_export import detailed_meshes, neutral_step
from bess_core.powerstack_pack import PACKS, cell_ids, dc_links
from bess_core.powerstack_verify import check_detailed
from bess_core.repository import validate_fixture


@pytest.fixture(scope="module")
def assembly():
    return detailed("st255-detail", "PowerStack · detailed")


def test_pack_cells_link_to_exact_mechanical_parts(assembly):
    design, entries, checks = assembly
    validate_fixture(design)
    assert len({item["version"] for item in entries}) == len(entries)
    assert {cell for pack in PACKS for cell in cell_ids(pack)} == {part.id for part in design.parts if part.kind == "cell"}
    assert {item["id"] for item in checks if item["status"] == "fail"} == set()
    assert {item["id"] for item in checks if item["status"] == "insufficient"} >= {"safety.ingress", "safety.insulation"}
    netlist = netlist_artifact(design, "revision-1")
    wires = {wire["id"]: wire for wire in netlist["wires"]}
    for pack in PACKS:
        links = dc_links(pack)
        assert len(links) == 66
        for wire, left, right in links:
            assert (wires[wire]["fromPortId"], wires[wire]["toPortId"]) == (left, right)
    assert len([part for part in design.parts if part.kind == "coolant-channel"]) == 16


def test_front_service_interfaces_match_sungrow_reference(assembly):
    design, entries, _ = assembly
    parts = {part.id: part for part in design.parts}
    ports = {port.id: port for port in design.ports}
    for i, pack in enumerate(PACKS, 1):
        positive = parts[f"{pack}-dc-positive"]
        negative = parts[f"{pack}-dc-negative"]
        assert (positive.position[0] < negative.position[0]) == (i % 2 == 1)
        assert ports[f"{pack}-BAT+"].position[:2] == positive.position[:2]
        assert ports[f"{pack}-BAT−"].position[:2] == negative.position[:2]
        assert parts[f"{pack}-communication-left"].position[1] < positive.position[1]
        assert ports[f"{pack}-COOL-IN"].position[:2] == parts[f"{pack}-coolant-in"].position[:2]
        assert parts[f"{pack}-pull-fixture"].parent_id == f"{pack}-lid"
        assert sum(part.parent_id == f"{pack}-bmu-cover" for part in parts.values()) == 8
        assert sum(part.kind == "roller" and part.parent_id == pack for part in parts.values()) == 4
    cover = next(item for item in entries if item["code"] == "st255-bmu-cover")
    assert "5-30" in cover["provenance"]["name"] and "chưa đo xác nhận" in cover["provenance"]["dimensionBasis"]
    assert parts["door-handle"].position[0] < 0 < parts["door-hinge-lower"].position[0]


def test_check_detects_moved_cell_and_wrong_polarity(assembly):
    fixture, entries, _ = assembly
    design = fixture.model_copy(deep=True)
    parts = {part.id: part for part in design.parts}
    parts["pack-2-cell-01"].position = parts["pack-2-cell-02"].position.copy()
    port = next(port for port in design.ports if port.id == "pack-2-cell-03-N")
    port.polarity = "positive"
    checks = {item["id"]: item for item in check_detailed(design, entries)}
    assert checks["cad.clash"]["status"] == "fail"
    assert {"pack-2-cell-01", "pack-2-cell-02"} <= set(checks["cad.clash"]["partIds"])
    assert "pack-2-cell-03" in checks["powerstack.topology"]["partIds"]


def test_viewport_and_step_preserve_part_id_and_scale(assembly, tmp_path):
    design, _, _ = assembly
    result = detailed_meshes(evaluate(design, "revision-1", 0))
    assert result["revisionId"] == "revision-1"
    cell = next(mesh for mesh in result["meshes"] if mesh["partId"] == "pack-1-cell-01")
    assert max(cell["positions"][::3]) - min(cell["positions"][::3]) == pytest.approx(.1747)
    out = tmp_path / "pack-1.step"
    neutral_step(design, out, "pack-1")
    payload = out.read_bytes()
    assert b"'pack-1-cell-01'" in payload and b"'pack-1-coolant-channel-1'" not in payload
    low, high = bounds(_read_step(out))
    assert [b - a for a, b in zip(low, high, strict=True)] == pytest.approx([.868, 1.427, .247])
