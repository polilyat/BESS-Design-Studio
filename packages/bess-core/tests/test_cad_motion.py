from pathlib import Path

import pytest
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.TopoDS import TopoDS_Compound

from bess_core import cad_motion
from bess_core.cad_geometry import box_shape, load_step
from bess_core.cad_motion import CONTACT_RESOLUTION_M, first_contact


def test_analytical_face_contact_with_negative_travel_and_world_marker():
    moving = box_shape((2, 0, 0), (0.4, 0.4, 0.4))
    obstacle = box_shape((0, 0, 0), (0.6, 1, 1))
    start, end = (0.5, 0.2, 0), (-4, 0.2, 0)
    contact = first_contact(moving, obstacle, start, end)
    assert contact is not None
    assert 0 <= 2.0 - contact.fraction * 4.5 <= CONTACT_RESOLUTION_M
    assert contact.point[0] == pytest.approx(0.3, abs=1e-8)


def test_detects_thin_obstacle_between_clear_poses():
    moving = box_shape((0, 0, 0), (0.00001, 0.1, 0.1))
    obstacle = box_shape((0.337379, 0, 0), (0.00001, 0.1, 0.1))
    contact = first_contact(moving, obstacle, (0, 0, 0), (1, 0, 0))
    assert contact is not None
    expected = 0.337369
    assert 0 <= expected - contact.fraction <= CONTACT_RESOLUTION_M
    assert contact.point[0] == pytest.approx(0.337374, abs=1e-8)


def test_intersecting_aabbs_do_not_block_solids_in_a_bored_opening():
    outer = box_shape((0.15, 0, 0), (0.3, 0.2, 0.2))
    bore = box_shape((0.15, 0, 0), (0.32, 0.08, 0.08))
    obstacle = BRepAlgoAPI_Cut(outer, bore).Shape()
    moving = box_shape((0, 0, 0), (0.03, 0.03, 0.03))
    assert first_contact(moving, obstacle, (-0.1, 0, 0), (0.4, 0, 0)) is None


def test_tangent_boundary_only_contact():
    pin = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -5), gp_Dir(0, 0, 1)), 10, 10).Shape()
    other = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 20, -5), gp_Dir(0, 0, 1)), 10, 10).Shape()
    half_travel = 0.00015
    contact = first_contact(pin, other, (-half_travel, 0, 0), (half_travel, 0, 0))
    assert contact is not None
    assert 0 <= (0.5 - contact.fraction) * (2 * half_travel) <= CONTACT_RESOLUTION_M
    assert contact.point[1] == pytest.approx(0.01, abs=CONTACT_RESOLUTION_M)


@pytest.mark.parametrize("obstacle_x", [0.2, 0.5])
def test_start_touch_or_penetration_stops_a_motion_away(obstacle_x):
    moving = box_shape((0, 0, 0), (0.5, 0.5, 0.5))
    obstacle = box_shape((obstacle_x, 0, 0), (0.5, 0.5, 0.5))
    contact = first_contact(moving, obstacle, (0, 0, 0), (-1, 0, 0))
    assert contact is not None
    assert contact.fraction == 0


def test_start_containment_in_step_compound():
    moving = box_shape((0.1, 0.1, 0.1), (0.1, 0.1, 0.1))
    obstacle = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(obstacle)
    builder.Add(obstacle, box_shape((0, 0, 0), (1, 1, 1)))
    builder.Add(obstacle, box_shape((2, 0, 0), (1, 1, 1)))
    contact = first_contact(moving, obstacle, (0, 0, 0), (0, 0.1, 0))
    assert contact is not None
    assert contact.fraction == 0
    assert max(abs(coordinate) for coordinate in contact.point) == pytest.approx(0.5)


def test_endpoint_contact_and_short_of_endpoint():
    moving = box_shape((0, 0, 0), (1, 1, 1))
    obstacle = box_shape((0, 0, 2), (1, 1, 1))
    contact = first_contact(moving, obstacle, (0, 0, 0), (0, 0, 1))
    assert contact is not None
    assert 0 <= 1 - contact.fraction <= CONTACT_RESOLUTION_M
    assert contact.point[2] == pytest.approx(1.5, abs=1e-8)
    assert first_contact(moving, obstacle, (0, 0, 0), (0, 0, 0.999999)) is None


def test_cannot_return_clear_when_kernel_fails_or_budget_is_empty(monkeypatch):
    moving = box_shape((0, 0, 0), (0.5, 0.5, 0.5))
    obstacle = box_shape((1, 0, 0), (0.5, 0.5, 0.5))
    monkeypatch.setattr(cad_motion, "_MAX_DISTANCE_QUERIES", 0)
    with pytest.raises(ValueError, match="query budget"):
        first_contact(moving, obstacle, (0, 0, 0), (2, 0, 0))

    def failed_distance(*_args):
        raise RuntimeError("kernel failed")

    monkeypatch.setattr(cad_motion, "_MAX_DISTANCE_QUERIES", 10)
    monkeypatch.setattr(cad_motion, "BRepExtrema_DistShapeShape", failed_distance)
    with pytest.raises(ValueError, match="verify continuous CAD contact"):
        first_contact(moving, obstacle, (0, 0, 0), (2, 0, 0))


def test_actual_40hc_pcs_step_translated_to_aux_find_contact_and_clear_control():
    fixtures = Path(__file__).resolve().parents[3] / "fixtures" / "cad"
    aux = load_step(fixtures / "40hc-aux.step", (5.4, 1.0, 0.5))
    clash_pcs = load_step(fixtures / "40hc-pcs-clash.step", (6.65, 1.1, 0.73))
    clear_pcs = load_step(fixtures / "40hc-pcs-clear.step", (6.65, 1.1, 0.73))
    contact = first_contact(clash_pcs, aux, (1, 0, 0), (0, 0, 0))
    assert contact is not None
    assert 0 <= 0.9 - contact.fraction <= CONTACT_RESOLUTION_M
    assert contact.point[0] == pytest.approx(5.85, abs=1e-8)
    assert first_contact(clear_pcs, aux, (1, 0, 0), (0, 0, 0)) is None
