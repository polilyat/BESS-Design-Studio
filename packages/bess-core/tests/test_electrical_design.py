import csv
from io import StringIO

from bess_core.checks import evaluate
from bess_core.electrical_design import bom_csv, netlist_artifact
from bess_core.models import Connection
from bess_core.module_design import reference_module, testbench_nets as reference_testbench_nets
from bess_core.pack_design import PackRequirements, compile_pack


def test_draft_and_revision_produce_the_same_electrical_projection():
    requirements = PackRequirements(
        seriesCells=4, parallelCells=2, cellLabel="＠QA cell", cellSizeMm=[20., 65., 20.],
    )
    draft = compile_pack("study", "Pack", requirements)
    published = evaluate(draft, "r1", 1)
    assert not published.issues
    netlist = netlist_artifact(draft, "r1")
    assert netlist == netlist_artifact(published, "r1")
    published.connections.reverse()
    published.parts.reverse()
    assert netlist == netlist_artifact(published, "r1")

    nets = {net["id"]: net for net in netlist["nets"]}
    assert set(nets) == {"pack-negative", "series-1", "series-2", "series-3", "pack-positive"}
    assert nets["series-1"]["terminals"] == [
        "cell-1-1-positive", "cell-1-2-positive", "cell-2-1-negative", "cell-2-2-negative",
    ]
    assert nets["pack-positive"]["connectionIds"] == ["pack-positive-1", "pack-positive-2"]
    assert {wire["netId"] for wire in netlist["wires"]} == set(nets)
    assert sum(len(wire["routeIds"]) for wire in netlist["wires"]) == len(draft.routes)

    csv_rows = list(csv.DictReader(StringIO(bom_csv(netlist))))
    cell = next(row for row in csv_rows if row["code"].startswith("cell-"))
    assert cell["description"] == "'＠QA cell"
    assert cell["quantity"] == "8"
    assert set(cell["part_ids"].split()) == {part.id for part in draft.parts if part.kind == "cell"}
    assert set(cell["net_ids"].split()) == set(nets)
    assert all(row["revision_id"] == "r1" and row["netlist_sha256"] == netlist["sha256"] for row in csv_rows)
    assert sum(int(row["quantity"]) for row in csv_rows if row["unit"] == "nhánh") == len(draft.connections)


def test_invalid_branch_is_reported_without_merging_electrical_nets():
    requirements = PackRequirements(
        seriesCells=2, parallelCells=1, cellLabel="QA cell", cellSizeMm=[20., 65., 20.],
    )
    draft = compile_pack("study", "Pack", requirements)
    draft.connections.append(Connection(id="wrong-domain", label="Bad branch", domain="dc",
        fromPortId="cell-1-1-negative", toPortId="cell-2-1-positive"))
    netlist = netlist_artifact(draft, "draft")
    nets = {net["id"]: net for net in netlist["nets"]}
    assert not nets["wrong-domain"]["complete"]
    assert nets["pack-positive"]["terminals"] == ["cell-2-1-positive", "module-pack-positive"]
    assert nets["pack-negative"]["terminals"] == ["cell-1-1-negative", "module-pack-negative"]


def test_reference_module_preserves_series_wire_and_exposes_both_pack_terminals():
    cells = [
        {"id": f"cell-{index}", "label": f"Cell {index}", "position": [x, .035, 0.], "size": [.021, .07, .021]}
        for index, x in enumerate((-.0125, .0125), start=1)
    ]
    fixture = reference_module("study", "Reference", cells)
    snapshot = evaluate(fixture, "r1", 1)
    assert not snapshot.issues
    nets = {net["id"]: net for net in netlist_artifact(snapshot, "r1")["nets"]}
    physical = {net["id"]: net for net in reference_testbench_nets(cells)}
    assert nets["series-jumper"]["terminals"] == sorted(physical["series-jumper"]["terminals"])
    for polarity in ("negative", "positive"):
        name = f"pack-{polarity}"
        assert nets[name]["terminals"] == [physical[name]["terminals"][0], f"module-2s1p-{polarity}"]
