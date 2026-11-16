"""Continuous fixed-orientation translation checks on OCCT solids."""

from collections.abc import Callable, Sequence
from math import hypot, isfinite
from typing import NamedTuple

from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Trsf, gp_Vec
from OCP.Standard import Standard_Failure
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS_Compound, TopoDS_Shape

from .cad_geometry import CONTACT_TOLERANCE_M, MAX_COORDINATE_MM, MM_PER_M, Vector, _shapes, _solid_leaves, bounds, clash


CONTACT_RESOLUTION_M = 0.0001
_AXIS_TOLERANCE_M = 1e-8
_DISTANCE_DEFLECTION_M = CONTACT_TOLERANCE_M
_CLEARANCE_PAD_M = CONTACT_TOLERANCE_M + _DISTANCE_DEFLECTION_M
_MIN_INTERVAL_M = 4 * _CLEARANCE_PAD_M
_MAX_DISTANCE_QUERIES = 4096
_MAX_SOLID_PAIRS = 100_000


class Contact(NamedTuple):
    fraction: float
    point: Vector


class _Sample(NamedTuple):
    fraction: float
    distance_m: float
    point: Vector

    @property
    def touching(self) -> bool:
        return self.distance_m <= CONTACT_TOLERANCE_M

    @property
    def clear_radius_m(self) -> float:
        return max(0.0, self.distance_m - _CLEARANCE_PAD_M)


class _Body(NamedTuple):
    shape: TopoDS_Shape
    bounds: tuple[Vector, Vector]


def _swept_window(
    moving: tuple[Vector, Vector],
    obstacle: tuple[Vector, Vector],
    start: Vector,
    change: Vector,
) -> tuple[float, float] | None:
    begin, end = 0.0, 1.0
    moving_low, moving_high = moving
    obstacle_low, obstacle_high = obstacle
    for axis, displacement in enumerate(change):
        gap_to_low = obstacle_low[axis] - moving_high[axis] - start[axis] - _CLEARANCE_PAD_M
        gap_to_high = obstacle_high[axis] - moving_low[axis] - start[axis] + _CLEARANCE_PAD_M
        if displacement == 0:
            if gap_to_low > 0 or gap_to_high < 0:
                return None
            continue
        axis_begin, axis_end = sorted((gap_to_low / displacement, gap_to_high / displacement))
        begin = max(begin, axis_begin)
        end = min(end, axis_end)
        if begin > end:
            return None
    return begin, end


def _measure(
    moving: _Body,
    obstacle: _Body,
    start: Vector,
    change: Vector,
    fraction: float,
) -> _Sample:
    offset = [origin + delta * fraction for origin, delta in zip(start, change)]
    transform = gp_Trsf()
    transform.SetTranslation(gp_Vec(*(value * MM_PER_M for value in offset)))
    positioned = BRepBuilderAPI_Transform(moving.shape, transform, False).Shape()
    distance = BRepExtrema_DistShapeShape(positioned, obstacle.shape, _DISTANCE_DEFLECTION_M * MM_PER_M)
    if not distance.IsDone() or distance.NbSolution() == 0:
        raise ValueError("OCCT could not calculate a continuous CAD clearance.")
    gap_m = distance.Value() / MM_PER_M
    if gap_m < 0 or not isfinite(gap_m):
        raise ValueError("OCCT returned invalid continuous CAD clearance.")
    if gap_m > CONTACT_TOLERANCE_M and all(
        min(moving.bounds[1][axis] + shift, obstacle.bounds[1][axis])
        > max(moving.bounds[0][axis] + shift, obstacle.bounds[0][axis])
        for axis, shift in enumerate(offset)
    ):
        # An Extrema query on boundaries alone does not establish positive-volume
        # separation for every arrangement of trimmed faces.
        state, _ = clash(positioned, obstacle.shape)
        if state != "clear":
            gap_m = 0.0
    if distance.InnerSolution():
        surface = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(surface)
        for face in _shapes(obstacle.shape, TopAbs_FACE):
            builder.Add(surface, face)
        distance = BRepExtrema_DistShapeShape(positioned, surface, _DISTANCE_DEFLECTION_M * MM_PER_M)
        if not distance.IsDone() or distance.NbSolution() == 0:
            raise ValueError("OCCT could not locate a point on the obstructing CAD surface.")
    point = distance.PointOnShape2(1)
    marker = point.X() / MM_PER_M, point.Y() / MM_PER_M, point.Z() / MM_PER_M
    if not all(isfinite(value) for value in marker):
        raise ValueError("OCCT returned an invalid CAD contact marker.")
    return _Sample(fraction, gap_m, marker)


def _first_pair_contact(
    measure: Callable[[float], _Sample], begin: float, end: float, length: float
) -> Contact | None:
    left = measure(begin)
    if left.touching:
        return Contact(left.fraction, left.point)
    if begin == end or length == 0:
        if left.clear_radius_m == 0:
            raise ValueError("OCCT could not distinguish contact from numerical clearance.")
        return None

    pending = [(left, measure(end))]
    unresolved_from = None
    while pending:
        left, right = pending.pop()
        origin = left.fraction if unresolved_from is None else unresolved_from
        if (left.fraction - origin) * length > CONTACT_RESOLUTION_M:
            raise ValueError("OCCT could not resolve a possible earlier CAD contact.")
        if left.touching:
            return Contact(origin, left.point)

        width_m = (right.fraction - left.fraction) * length
        # Distance between the two closed sets is 1-Lipschitz in travel distance.
        # If the endpoint clearance radii strictly overlap, every pose is clear.
        if not right.touching and left.clear_radius_m + right.clear_radius_m > width_m:
            continue
        if right.touching and (right.fraction - origin) * length <= CONTACT_RESOLUTION_M:
            return Contact(origin, left.point)

        midpoint = (left.fraction + right.fraction) / 2
        if width_m <= _MIN_INTERVAL_M or midpoint in (left.fraction, right.fraction):
            # Carry the earliest uncertain interval forward only until a contact
            # witness can bound it within the requested positional resolution.
            unresolved_from = origin
            continue
        middle = measure(midpoint)
        pending.append((middle, right))
        pending.append((left, middle))

    if unresolved_from is not None:
        raise ValueError("OCCT could not distinguish a possible CAD contact from a near miss.")
    return None


def first_contact(
    moving: TopoDS_Shape,
    obstacle: TopoDS_Shape,
    start_offset_m: Sequence[float],
    end_offset_m: Sequence[float],
) -> Contact | None:
    """Return the earliest contact bracketed within 0.1 mm, or fail closed.

    Offsets are applied to the supplied world-space moving BRep in metres.
    The fraction is the conservative start of the contact bracket. The marker
    is an obstacle-side closest point from a nearby pose in that bracket.
    """
    if len(start_offset_m) != 3 or len(end_offset_m) != 3:
        raise ValueError("CAD motion offsets must contain three components.")
    start = tuple(start_offset_m)
    change = tuple(end - origin for origin, end in zip(start, end_offset_m))
    if not all(isfinite(value) and abs(value) * MM_PER_M <= MAX_COORDINATE_MM for value in (*start, *end_offset_m)):
        raise ValueError("CAD motion offsets must be finite and within the supported study extent.")
    if sum(abs(value) > _AXIS_TOLERANCE_M for value in change) > 1:
        raise ValueError("CAD motion requires a fixed-orientation single-axis translation.")
    length = hypot(*change)
    try:
        if _swept_window(bounds(moving), bounds(obstacle), start, change) is None:
            return None
        moving_solids = [_Body(solid, bounds(solid)) for solid in _solid_leaves(moving)]
        obstacle_solids = [_Body(solid, bounds(solid)) for solid in _solid_leaves(obstacle)]
        if len(moving_solids) * len(obstacle_solids) > _MAX_SOLID_PAIRS:
            raise ValueError("CAD motion exceeds the supported number of solid pairs.")
        candidates = []
        for moving_body in moving_solids:
            for obstacle_body in obstacle_solids:
                window = _swept_window(moving_body.bounds, obstacle_body.bounds, start, change)
                if window is not None:
                    candidates.append((*window, moving_body, obstacle_body))
        candidates.sort(key=lambda pair: pair[0])

        queries = 0
        result = None
        for begin, end, moving_body, obstacle_body in candidates:
            if result is not None:
                if begin >= result.fraction:
                    break
                end = min(end, result.fraction)

            def measure(fraction: float) -> _Sample:
                nonlocal queries
                queries += 1
                if queries > _MAX_DISTANCE_QUERIES:
                    raise ValueError("CAD motion exceeded its continuous clearance query budget.")
                return _measure(moving_body, obstacle_body, start, change, fraction)

            contact = _first_pair_contact(measure, begin, end, length)
            if contact is not None:
                result = contact
        return result
    except (RuntimeError, Standard_Failure) as exc:
        raise ValueError("OCCT could not verify continuous CAD contact.") from exc
