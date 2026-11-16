"""Check a declared service cuboid against a placed CAD solid."""

from collections.abc import Sequence

from OCP.TopoDS import TopoDS_Shape

from .cad_geometry import box_shape, clash


def maintenance_intersection(
    center_m: Sequence[float], size_m: Sequence[float], obstacle_shape: TopoDS_Shape
) -> tuple[str, float]:
    """Return clear, contact or clash with the common solid volume in m³."""
    return clash(box_shape(center_m, size_m), obstacle_shape)
