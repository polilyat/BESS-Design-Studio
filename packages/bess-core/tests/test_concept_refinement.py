import pytest
from pydantic import ValidationError

from bess_core.concept_design import ConceptBrief, compile_reference_concept
from bess_core.concept_refinement import Correction, PositionEvidence, apply_corrections
from bess_core.models import DesignError


@pytest.fixture
def concept():
    design, review, _, _ = compile_reference_concept("test", "Tủ", ConceptBrief(architecture="cabinet"))
    return design, review["layout"]


def evidence(part, position):
    return PositionEvidence(id="measure", partId=part.id, positionM=position,
                            sourceName="measurements.json", sourceSha256="a" * 64)


def correction(part_id):
    return Correction(partId=part_id, referenceName="reference.png", evidenceId="measure")


def _part(design, suffix):
    return next(part for part in design.parts if part.id == f"rack-01-pack-01-{suffix}")


def test_measured_position_rechecks_and_keeps_engineering_identity(concept):
    design, layout = concept
    bank = _part(design, "bank-1")
    target = [bank.position[0], bank.position[1], bank.position[2] + 0.004]
    repaired, checks, audit = apply_corrections(design, layout, [correction(bank.id)], [evidence(bank, target)],
                                               references={"reference.png"})
    assert _part(repaired, "bank-1").position == target
    assert _part(repaired, "bank-1").component_version == bank.component_version
    assert _part(repaired, "bank-1").cad == bank.cad
    assert (repaired.ports, repaired.connections, repaired.routes) == (design.ports, design.connections, design.routes)
    assert bank.position != target
    assert audit[0]["sourceSha256"] == "a" * 64
    assert all(check["status"] == "pass" for check in checks if check["id"].startswith("cad."))


def test_photo_only_centering_uses_parent_and_has_bounded_actions(concept):
    design, layout = concept
    bank = _part(design, "bank-1")
    bank.position[0] += 0.004
    proposal = Correction(partId=bank.id, referenceName="reference.png", action="center_in_parent", axis="x")
    repaired, _, _ = apply_corrections(design, layout, [proposal], [], references={"reference.png"})
    assert _part(repaired, "bank-1").position[0] == _part(repaired, "tray").position[0]
    with pytest.raises(ValidationError):
        Correction(partId=bank.id, referenceName="reference.png", action="center_in_parent", axis="x", sizeM=[1, 2, 3])


def test_refinement_cannot_create_clash_or_move_sourced_step(concept):
    design, layout = concept
    bank = _part(design, "bank-1")
    target = [bank.position[0], bank.position[1], bank.position[2] + 0.025]
    original = bank.position.copy()
    with pytest.raises(DesignError) as result:
        apply_corrections(design, layout, [correction(bank.id)], [evidence(bank, target)], references={"reference.png"})
    assert result.value.code == "cad_correction_check_failed"
    assert bank.position == original

    with pytest.raises(DesignError, match="STEP"):
        apply_corrections(design, layout, [correction(bank.id)], [evidence(bank, target)], references={"reference.png"},
                          fixed_part_ids=frozenset({bank.id}))
    with pytest.raises(DesignError, match="khác biệt"):
        apply_corrections(design, layout, [correction(bank.id)], [evidence(bank, target)], references=set())
