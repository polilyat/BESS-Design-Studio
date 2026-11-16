from types import SimpleNamespace

import pytest


def test_explosion_and_selective_hiding_are_bound_to_the_pack():
    pytest.importorskip("psycopg")
    from bess_core.models import DesignError
    from bess_core.server.concept_assembly import Motion, validate_analysis_links

    def part(id_, kind, parent=None):
        return SimpleNamespace(id=id_, kind=kind, parent_id=parent, cad=True)

    assembly = SimpleNamespace(parts=[part("pack", "module"), part("cover", "component", "pack"),
                                      part("cell", "cell", "pack"), part("links", "component"),
                                      part("door", "enclosure-door")])
    common = {"partId": "pack", "pivotM": [0., 0., 0.], "axis": [0., 0., 1.], "travel": 1.,
              "label": "Pack", "status": "pass", "note": "Reference."}
    slide = Motion.model_validate({**common, "kind": "slide", "hidePartIds": ["links"]})
    explode = Motion.model_validate({**common, "kind": "explode", "explodedParts": [
        {"partId": "cover", "offsetM": [0., .38, 0.], "endAt": .5},
        {"partId": "cell", "offsetM": [0., .24, 0.], "startAt": .5},
    ]})
    validate_analysis_links(assembly, [slide, explode], None)
    with pytest.raises(DesignError, match="ngoài pack"):
        validate_analysis_links(assembly, [slide.model_copy(update={"hide_part_ids": ["cover"]})], None)
    with pytest.raises(DesignError, match="thuộc pack"):
        validate_analysis_links(assembly, [explode.model_copy(update={"part_id": "pack", "exploded_parts": [
            explode.exploded_parts[0].model_copy(update={"part_id": "links"}),
        ]})], None)


def test_pack_temperature_rejects_inverted_ranges():
    pytest.importorskip("psycopg")
    from pydantic import ValidationError
    from bess_core.server.concept_assembly import PackTemperature

    with pytest.raises(ValidationError, match="ordered"):
        PackTemperature.model_validate({"partId": "pack", "minC": 22., "meanC": 31., "maxC": 29.})
