import pytest
from pydantic import ValidationError

from bess_core import concept_design
from bess_core.concept_design import ConceptBrief, compile_concept, compile_reference_concept, interface_compatibility, reference_query
from bess_core.electrical_design import netlist_artifact
from bess_core.evidence_digest import canonical_digest


@pytest.mark.parametrize(("architecture", "capacity", "racks"), [
    ("cabinet", 80, 1), ("container", 600, 3), ("station", 1050, 3),
])
def test_concept_compiles_nested_parts_and_verified_topology(architecture, capacity, racks):
    brief = ConceptBrief.model_validate({"architecture": architecture, "capacityKwh": capacity,
                                         "powerKw": 50, "chemistry": "LFP"})
    design, review, entries, _ = compile_reference_concept("project", "Study", brief)
    by_id = {part.id: part for part in design.parts}
    assert len([part for part in by_id.values() if part.kind == "rack"]) == racks
    assert all(part.component_version in {item["version"] for item in entries} for part in by_id.values())
    assert all(item["version"] == canonical_digest({k: v for k, v in item.items() if k != "version"}) for item in entries)
    assert by_id[by_id["rack-01-pack-01-tray"].parent_id].parent_id == "rack-01"
    assert all(net["complete"] for net in netlist_artifact(design, "r1")["nets"])
    checks = {item["id"]: item["status"] for item in review["checks"]}
    assert checks["cad.solid"] == checks["cad.clash"] == checks["concept.topology"] == "pass"
    assert checks["concept.pccc"] == checks["concept.ratings"] == "insufficient"
    assert review["variants"][0]["id"] == review["selectedVariant"]
    if architecture == "station":
        assert checks["concept.access"] == "pass"
        assert review["layout"]["access"]["sizeM"][0] == 1.2


def test_20dv_enclosure_has_source_dimensions_and_verified_nested_solids():
    from bess_core.cad_geometry import bounds, part_shape

    design, review, _, facts = compile_concept("project", "Study", ConceptBrief(containerFormat="20DV"))
    parts = {part.id: part for part in design.parts}
    assert parts["concept-site"].size == [6.058, 2.591, 2.438]
    assert parts["rack-01"].size == [0.78, 2.0, 0.82]
    assert len(parts["shell-roof"].cad.additions) > 10
    deck_bottom = bounds(part_shape(parts["shell-floor"]))[0][1]
    joist_top = bounds(part_shape(parts["shell-floor-joist-01"]))[1][1]
    assert joist_top == pytest.approx(deck_bottom)
    lock = parts["shell-left-end-01-left-lock-near"]
    assert parts[lock.parent_id].kind == "enclosure-door"
    assert any(item.get("url") and item["value"] == "20DV" for item in facts)
    assert not [check for check in review["checks"] if check["status"] == "fail"]


def test_oem_pack_uses_measured_envelope_without_synthetic_banks():
    oem = {"sizeM": [0.73, 0.19, 0.47], "label": "Public A100", "model": "A100", "energyKwh": 5.1,
           "sourceUrl": "https://example.com/a100.step"}
    brief = ConceptBrief(architecture="cabinet", capacityKwh=5.1)
    design, review, catalog, _ = compile_reference_concept("project", "Study", brief, oem_pack=oem)
    packs = [part for part in design.parts if part.kind == "module"]
    assert len(packs) == 1 and packs[0].id == "rack-01-pack-01"
    assert packs[0].size == oem["sizeM"] and packs[0].cad.source == oem["sourceUrl"]
    assert not any(part.parent_id == packs[0].id for part in design.parts)
    shelf = next(part for part in design.parts if part.id == packs[0].id + "-shelf")
    assert shelf.position[1] + shelf.size[1] / 2 == pytest.approx(packs[0].position[1] - packs[0].size[1] / 2)
    assert any(item["version"] == packs[0].component_version and item["provenance"]["kind"] == "oem"
               for item in catalog)
    assert not [check for check in review["checks"] if check["status"] == "fail"]


def test_oem_accessory_reserves_space_without_entering_electrical_topology():
    brief = ConceptBrief(containerFormat="20DV", capacityKwh=200)
    oem = {"sizeM": [0.24, 0.26, 0.14], "label": "OEM selector", "model": "S1",
           "sourceUrl": "https://example.com/selector.step"}
    design, review, _, _ = compile_concept("project", "Study", brief, oem_component=oem)
    accessory = next(part for part in design.parts if part.kind == "oem-component")
    assert accessory.parent_id == "concept-site" and accessory.size == oem["sizeM"]
    assert all(port.part_id != accessory.id for port in design.ports)
    assert not [check for check in review["checks"] if check["status"] == "fail"]


def test_concept_reports_space_conflict_and_does_not_forward_free_text():
    with pytest.raises(ValidationError):
        ConceptBrief.model_validate({"architecture": "cabinet", "instructions": "unsupported"})
    brief = ConceptBrief.model_validate({"architecture": "station", "availableSizeM": [0.5, 1.0, 0.5],
                                         "chemistry": "Confidential chemistry", "oem": "Private vendor",
                                         "site": "Private site"})
    design, review, _, _ = compile_concept("project", "Study", brief)
    checks = {item["id"]: item["status"] for item in review["checks"]}
    assert design.parts[0].size == [0.5, 1.0, 0.5]
    assert not review["variants"][0]["fits"]
    assert checks["cad.fit"] == checks["concept.layout"] == checks["concept.access"] == "fail"
    assert reference_query(brief) == ["indoor battery energy storage facility"]


def test_approved_reviewed_component_keeps_compatible_cad_and_provenance():
    brief = ConceptBrief(architecture="cabinet")
    _, _, entries, _ = compile_reference_concept("project", "Study", brief)
    original = next(item for item in entries if item["code"] == "tray")
    referenced = {k: v for k, v in original.items() if k != "version"}
    referenced.update(material="Material from datasheet", provenance={"kind": "oem", "name": "Datasheet",
                      "url": "https://example.com/datasheet", "dimensionBasis": "Drawing 3"})
    referenced["version"] = canonical_digest(referenced)
    design, review, used, _ = compile_reference_concept("project", "Study", brief, catalog=[referenced])
    trays = [part for part in design.parts if part.kind == "tray"]
    assert all(part.component_version == referenced["version"] for part in trays)
    assert all(part.cad.material == referenced["material"] for part in trays)
    assert referenced in used and original not in used
    assert review["reusedComponents"] == [referenced["version"]]
    assert next(item for item in review["checks"] if item["id"] == "data.specification")["status"] == "insufficient"
    changed = {k: v for k, v in referenced.items() if k != "version"} | {"sizeM": [0.1, 0.1, 0.1]}
    changed["version"] = canonical_digest(changed)
    assert not compile_reference_concept("project", "Study", brief, catalog=[changed])[1]["reusedComponents"]


def test_component_mate_requires_ratings_and_correct_interface():
    source = {"domain": "dc", "role": "source", "connectorStandard": "test", "polarity": "positive",
              "minVoltageV": 500, "maxVoltageV": 600, "maxCurrentA": 20, "sourceId": "a"}
    sink = {**source, "role": "sink", "minVoltageV": 400, "maxVoltageV": 700, "maxCurrentA": 25, "sourceId": "b"}
    assert interface_compatibility(source, sink) == interface_compatibility(sink, source) == "compatible"
    assert interface_compatibility(source, {**sink, "maxVoltageV": 550}) == "incompatible"
    assert interface_compatibility(source, {**sink, "polarity": "negative"}) == "incompatible"
    assert interface_compatibility(source, {**sink, "connectorStandard": "different"}) == "incompatible"
    assert interface_compatibility(source, {**sink, "maxCurrentA": None}) == "unknown"


def test_layout_retries_a_fitting_variant_when_geometry_reports_clash(monkeypatch):
    verify = concept_design._verify

    def verify_with_first_clash(fixture, *args):
        checks = verify(fixture, *args)
        rack_depths = {part.position[2] for part in fixture.parts if part.kind == "rack"}
        # Simulate a fixture-specific detail not represented by the row estimate.
        clash = next(item for item in checks if item["id"] == "cad.clash")
        if len(rack_depths) == 1:
            clash["status"] = "fail"
        return checks

    monkeypatch.setattr(concept_design, "_verify", verify_with_first_clash)
    brief = ConceptBrief.model_validate({"architecture": "station", "capacityKwh": 2100})
    design, review, _, _ = compile_concept("project", "Study", brief)
    assert review["attempts"][0]["failed"] == ["cad.clash"]
    assert review["attempts"][-1] == {"variantId": review["selectedVariant"], "failed": [], "raisedRoutes": False}
    assert len({part.position[2] for part in design.parts if part.kind == "rack"}) > 1


def test_industrial_cabinet_has_discrete_cells_cooled_by_connected_plates():
    from bess_core.cad_geometry import bounds, part_shape

    brief = ConceptBrief(architecture="cabinet", chemistry="LiFePO4", batteryFormat="prismatic-cells",
                         batteryCooling="liquid", controlsCooling="air")
    design, review, entries, _ = compile_reference_concept("project", "Study", brief)
    by_id = {part.id: part for part in design.parts}
    module = "rack-01-pack-01"
    a, b = (by_id[f"{module}-cell-{index:02d}"] for index in (1, 2))
    assert a.parent_id == b.parent_id == module
    assert a.size == b.size == [.0717, .2072, .1739]
    assert b.position[0] - a.position[0] == pytest.approx(.0747)
    assert a.position[1:] == b.position[1:]
    provenance = next(item["provenance"] for item in entries if item["version"] == a.component_version)
    assert provenance["kind"] == "reference" and provenance["url"].startswith("https://www.catl.com/")
    assert not a.cad.source.startswith("https://")
    plate, lid = (by_id[module + suffix] for suffix in ("-plate", "-plate-cover"))
    assert len(plate.cad.cutouts) >= 6
    assert bounds(part_shape(plate))[1][1] == pytest.approx(bounds(part_shape(lid))[0][1])
    branches = [branch for branch in review["layout"]["coolant"] if branch["plateId"] == plate.id]
    assert {branch["direction"] for branch in branches} == {"supply", "return"}
    for branch in branches:
        assert branch["centerlineM"][-1][2] == pytest.approx(bounds(part_shape(plate))[0][2])
        assert by_id[branch["partId"]].cad.cutouts
    assert any(part_id == "concept-controls-fan-rotor" for part_id in by_id)
    for part_id in ("concept-pcs-heatsink-1", "concept-controls-bms", "concept-controls-ems"):
        assert part_id in by_id
    assert {item["kind"] for item in review["layout"]["motion"]} == {"hinge", "slide", "spin", "screw"}
    assert not [check for check in review["checks"] if check["status"] == "fail"]
    checks = {item["id"]: item["status"] for item in review["checks"]}
    assert checks["concept.ratings"] == checks["concept.coolant"] == "insufficient"
    artifact = netlist_artifact(design, "revision")
    assert all(net["complete"] for net in artifact["nets"])
    assert any(net["id"] == f"{module}-series-01" for net in artifact["nets"])
