from pathlib import Path

import pytest

from bess_core.cad_geometry import box_shape, bounds, load_step
from bess_core.cad_maintenance import maintenance_intersection
from bess_core.mechanical import MechanicalFixture
from bess_core.models import Fixture


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


@pytest.mark.parametrize(("variant", "expected_state", "expected_volume"), [
    ("clear", "clear", 0.0),
    ("clash", "clash", 0.0136),
    ("contact", "clash", 0.0136),
])
def test_existing_aux_maintenance_zone_uses_step_solid(variant, expected_state, expected_volume, pcs_contact_step):
    design = Fixture.model_validate_json((FIXTURES / "40hc.json").read_bytes())
    mechanical = MechanicalFixture.model_validate_json((FIXTURES / "40hc-mechanical.json").read_bytes())
    parts = {part.id: part for part in design.parts}
    zone = next(zone for zone in mechanical.maintenance if zone.id == "aux-east-clear")
    center = [a + b for a, b in zip(parts[zone.part_id].position, zone.offset, strict=True)]
    source = pcs_contact_step if variant == "contact" else FIXTURES / "cad" / f"40hc-pcs-{variant}.step"
    pcs = load_step(source, parts["pcs-01"].position)
    low, high = bounds(pcs)
    zone_low = [a - b / 2 for a, b in zip(center, zone.size, strict=True)]
    zone_high = [a + b / 2 for a, b in zip(center, zone.size, strict=True)]
    if variant in {"clear", "clash"}:
        assert all(a < d and c < b for a, b, c, d in zip(low, high, zone_low, zone_high, strict=True))
        assert low[0] == pytest.approx(5.75)
    state, volume = maintenance_intersection(center, zone.size, pcs)
    assert state == expected_state
    assert volume == pytest.approx(expected_volume, abs=1e-10)


def test_zone_face_tangency_has_no_solid_volume(pcs_contact_step):
    # The STEP protrusion begins at X=5.85 m in the default placement; move to the zone's far face.
    obstacle = load_step(pcs_contact_step, [6.99, 1.1, 0.73])
    assert maintenance_intersection([6.02, 1, 0.5], [0.34, 1.8, 0.8], obstacle) == ("contact", 0.0)


def test_box_mixed_intersection_measures_common_volume():
    obstacle = box_shape([0.6, 0.7, 0], [1, 1, 1])
    state, volume = maintenance_intersection([0, 0, 0], [1, 1, 1], obstacle)
    assert state == "clash"
    assert volume == pytest.approx(0.4 * 0.3 * 1.0)
    with pytest.raises(ValueError, match="positive"):
        maintenance_intersection([0, 0, 0], [1, 0, 1], obstacle)
