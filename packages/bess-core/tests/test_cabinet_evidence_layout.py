from hashlib import sha256
import json
from math import pi

import pytest
from pydantic import ValidationError

from bess_core.cabinet_layout import CabinetLayout, CabinetSpec, compile_cabinet
from bess_core.cabinet_exterior import CabinetExterior, ExteriorPart
from bess_core.cad_geometry import bounds, box_shape, clash, part_shape
from bess_core.concept_design import ConceptBrief, compile_concept
from bess_core.models import DesignError
from bess_core.server import concept_workflow


def proposal():
    return {
        "evidence": {
            "sourceId": "test-document", "model": "TEST-100",
            "cabinetSizeM": [1.0, 2.0, 1.4], "packSizeM": [.8, .2, 1.0], "packCount": 5,
            "proof": {key: {"page": 1, "quote": quote} for key, quote in {
                "model": "TEST-100",
                "cabinetSizeM": "TEST-100 cabinet dimensions (W x H x D) 1000 x 2000 x 1400 mm",
                "packSizeM": "Battery pack dimensions (W x D x H) 800 x 1000 x 200 mm",
                "packCount": "Number of Packs 5",
            }.items()},
        },
        "layout": {"packPositionsM": [[.05, height, 0.0] for height in [.25, .5, .75, 1.0, 1.25]]},
    }


def test_cabinet_preserves_confirmed_dimensions_and_codex_layout():
    plan = concept_workflow.CabinetPlan.model_validate(proposal())
    evidence = plan.evidence.model_dump(by_alias=True, include=set(CabinetSpec.model_fields))
    spec = CabinetSpec.model_validate(evidence)
    source = {"name": "Test document", "url": "https://manufacturer.example/layout.pdf", "sha256": "a" * 64}
    design, review, *_ = compile_cabinet("qa", "Cabinet", spec, plan.layout, source=source)
    packs = [part for part in design.parts if part.kind == "module"]
    assert len(packs) == 5
    assert [part.position for part in packs] == plan.layout.pack_positions_m
    assert all(part.size == spec.pack_size_m for part in packs)
    assert design.parts[0].size == spec.cabinet_size_m
    assert review["selectedVariant"] == "evidence-layout"
    assert not design.ports and not design.connections

    invalid = CabinetLayout(packPositionsM=[plan.layout.pack_positions_m[0]] * 5)
    with pytest.raises(DesignError) as caught:
        compile_cabinet("qa", "Cabinet", spec, invalid, source=source)
    assert caught.value.code == "cabinet_layout_clash"
    with pytest.raises(DesignError) as missing:
        compile_concept("qa", "Cabinet", ConceptBrief(architecture="cabinet"))
    assert missing.value.code == "cabinet_evidence_missing"


def test_cabinet_rejects_missing_false_and_incompatible_evidence(monkeypatch):
    queued, stopped = [], []
    monkeypatch.setattr(concept_workflow, "_ensure_pin", lambda *_: None)
    monkeypatch.setattr(concept_workflow, "_stage", lambda *_: None)
    monkeypatch.setattr(concept_workflow, "enqueue", lambda *args: queued.append(args[-1]))
    monkeypatch.setattr(concept_workflow, "_stop", lambda *args, **kwargs: stopped.append(args[-1]))
    request = "Thiết kế tủ BESS 5 module, vỏ tủ: 1000 × 2000 × 1400 mm, pack: 800 × 200 × 1000 mm."
    fields = concept_workflow.extract(request)
    assert fields == {"architecture": "cabinet", "packCount": 5,
                      "cabinetSizeM": [1, 2, 1.4], "packSizeM": [.8, .2, 1]}
    answer = proposal()
    document = "\n".join(item["quote"] for item in answer["evidence"]["proof"].values())
    record = {"id": "test-document", "name": "Test document", "url": "https://manufacturer.example/spec.pdf",
              "origin": "specified-url", "sha256": sha256(document.encode()).hexdigest(),
              "pages": [{"page": 1, "text": document}]}
    payload = {"context": {"brief": fields, "scope": {}, "sources": {"cabinetDocuments": [record], "sources": []}}}
    run = {"text": request}
    concept_workflow.accept_layout(None, run, payload | {"text": json.dumps({"missingFields": ["packSizeM"]})})
    wrong = proposal()
    wrong["evidence"]["packSizeM"] = [.7, .2, 1.0]
    concept_workflow.accept_layout(None, run, payload | {"text": json.dumps(wrong)})
    wrong = {**payload, "context": {**payload["context"], "brief": {**fields, "packCount": 6}}}
    concept_workflow.accept_layout(None, run, wrong | {"text": json.dumps(answer)})
    assert len(stopped) == 3 and not queued
    concept_workflow.accept_layout(None, run, payload | {"text": json.dumps(answer)})
    assert len(queued) == 1 and queued[0]["cabinetSpec"]["packCount"] == 5
    assert "cabinetDocuments" not in queued[0]["sources"]


def test_dimension_quote_can_keep_its_adjoining_pack_label():
    raw = proposal()["evidence"]
    row = "Dimensions (W x D x H) 800 x 1000 x 200 mm"
    raw["proof"]["packSizeM"]["quote"] = row
    claim = concept_workflow.CabinetEvidenceClaim.model_validate(raw)
    text = " ".join(item["quote"] for item in raw["proof"].values()).replace(row, row + " Net. weight (battery block)")
    record = {"id": "test-document", "name": "Source", "sha256": "a" * 64,
              "pages": [{"page": 1, "text": text}]}
    verified = concept_workflow.verify_evidence(claim, [record])
    assert verified["proof"]["packSizeM"]["quote"].endswith("weight (battery block)")


def test_wide_quote_selects_component_row_only_when_unambiguous():
    raw = proposal()["evidence"]
    cabinet = raw["proof"]["cabinetSizeM"]["quote"]
    pack = raw["proof"]["packSizeM"]["quote"]
    middle = " " + "other specifications " * 10
    raw["proof"]["cabinetSizeM"]["quote"] = pack + middle + cabinet
    text = " ".join(item["quote"] for item in raw["proof"].values())
    record = {"id": "test-document", "name": "Source", "sha256": "a" * 64,
              "pages": [{"page": 1, "text": text}]}
    claim = concept_workflow.CabinetEvidenceClaim.model_validate(raw)
    assert cabinet in concept_workflow.verify_evidence(claim, [record])["proof"]["cabinetSizeM"]["quote"]
    other = "cabinet dimensions (W x H x D) 900 x 1800 x 1200 mm"
    quote = cabinet + middle + other
    raw["proof"]["cabinetSizeM"]["quote"] = quote
    claim = concept_workflow.CabinetEvidenceClaim.model_validate(raw)
    record["pages"][0]["text"] = text + " " + quote
    with pytest.raises(DesignError, match="cabinetSizeM"):
        concept_workflow.verify_evidence(claim, [record])


def test_visual_shell_assembles_trim_repeats_and_badge_around_verified_packs():
    plan = concept_workflow.CabinetPlan.model_validate(proposal())
    spec = CabinetSpec.model_validate(plan.evidence.model_dump(by_alias=True, include=set(CabinetSpec.model_fields)))

    def part(id, kind, pos, size, color, **options):
        return {"id": id, "label": id, "kind": kind, "positionM": pos, "sizeM": size, "finishHex": color, **options}

    parts = [part("base", "plinth", [0, .05, 0], [1, .1, 1.4], "#171E26"),
             part("roof", "roof", [0, 1.99, 0], [1, .02, 1.4], "#CCCED0"),
             part("left", "panel", [-.495, 1.04, 0], [.01, 1.88, 1.38], "#375866"),
             part("right", "panel", [.495, 1.04, 0], [.01, 1.88, 1.38], "#375866"),
             part("rear", "panel", [0, 1.04, -.69], [.98, 1.88, .02], "#CCCED0"),
             part("face", "door", [0, 1.04, .675], [.96, 1.86, .016], "#CCCED0"),
             part("badge", "badge", [0, 1.8, .684], [.15, .05, .002], "#CCCED0", text="TEST", inkHex="#c3272b",
                  parentId="face"),
             part("vent", "grille", [0, .4, .685], [.5, .24, .004], "#17202A", texture="perforated-triangles",
                  parentId="face"),
             part("pull", "handle", [-.42, .88, .687], [.025, .1, .008], "#17202A", profile="front-capsule",
                  parentId="face"),
             part("marker", "trim", [.2, 1.35, .685], [.075, .07, .004], "#F4D85E", profile="front-triangle",
                  parentId="face"),
             part("relief", "rib", [-.36, 1.2, .684], [.012, .45, .002], "#CCCED0", parentId="face",
                  repeat={"axis": "x", "count": 3, "pitchM": .04})]
    exterior = CabinetExterior.model_validate({"referenceId": "visual-test", "parts": parts})
    source = {"name": "Test spec", "url": "https://example.test/spec.pdf", "sha256": "a" * 64}
    ref = {"id": "visual-test", "sha256": "b" * 64, "name": "Test image"}
    design, review, *_ = compile_cabinet("qa", "Cabinet", spec, plan.layout, source=source,
                                         exterior=exterior, exterior_source=ref)
    by_id = {value.id: value for value in design.parts}
    assert len(review["exterior"]["partIds"]) == 13
    assert by_id["cabinet-exterior-badge-badge"].parent_id == "cabinet-exterior-door-face"
    assert by_id["cabinet-exterior-badge-badge"].label == "TEST"
    assert by_id["cabinet-exterior-badge-badge"].cad.material.endswith("#CCCED0 ink=#C3272B")
    assert "texture=perforated-triangles" in by_id["cabinet-exterior-grille-vent"].cad.material
    assert "inkHex" not in exterior.parts[0].model_dump(by_alias=True)
    assert [p.size for p in design.parts if p.kind == "module"] == [spec.pack_size_m] * 5
    assert all(check["status"] == "pass" for check in review["checks"] if check["id"].startswith("cad."))

    door = part_shape(by_id["cabinet-exterior-door-face"])
    for identifier, profile, section_area in (
        ("cabinet-exterior-handle-pull", "front-capsule", .025 * (.1 - .025) + pi * (.025 / 2)**2),
        ("cabinet-exterior-trim-marker", "front-triangle", .075 * .07 / 2),
    ):
        detail = by_id[identifier]
        assert detail.cad.base.shape == profile
        solid = part_shape(detail)
        for actual, expected in zip(bounds(solid), bounds(box_shape(detail.position, detail.size))):
            assert actual == pytest.approx(expected, abs=1e-12)
        assert clash(solid, door) == ("contact", 0)
        status, volume = clash(solid, box_shape(detail.position, detail.size))
        assert status == "clash"
        assert volume == pytest.approx(section_area * detail.size[2], rel=1e-8)

    with pytest.raises(ValidationError, match="requires X width no greater than Y height"):
        ExteriorPart.model_validate(parts[-3] | {"sizeM": [.2, .1, .008]})
    with pytest.raises(ValidationError, match="Ink color applies only to a badge"):
        CabinetExterior.model_validate({"referenceId": "visual-test", "parts": [parts[0] | {"inkHex": "#000000"}, *parts[1:]]})

    parts[-1]["positionM"][2] = .68
    overlapping = CabinetExterior.model_validate({"referenceId": "visual-test", "parts": parts})
    with pytest.raises(DesignError) as failure:
        compile_cabinet("qa", "Cabinet", spec, plan.layout, source=source, exterior=overlapping, exterior_source=ref)
    assert failure.value.code == "cabinet_layout_clash"
