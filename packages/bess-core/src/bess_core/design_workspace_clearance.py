"""Shortest Euclidean separation between two placed, upright rectangular prisms in mm."""
from math import hypot

from .models import DesignError


def edge_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2)) if length2 else 0
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def footprint_gap(a, b):
    # A separating edge normal exists for any disjoint pair of convex polygons.
    def outside_outline(outline, other):
        for p, q in zip(outline, outline[1:] + outline[:1]):
            dx, dy = q[0] - p[0], q[1] - p[1]
            if all(dx * (r[1] - p[1]) - dy * (r[0] - p[0]) < 0 for r in other):
                return True
        return False

    if not (outside_outline(a, b) or outside_outline(b, a)):
        return 0.0
    return min(edge_distance(p, v, w) for src, dst in ((a, b), (b, a)) for p in src
               for v, w in zip(dst, dst[1:] + dst[:1]))


def measure_clearance(snapshot, first_id, second_id):
    geometry = snapshot.get("cadGeometry") or {}
    solids = {row["id"]: row for row in geometry.get("instances", []) if row["kind"] == "part"}
    if first_id == second_id or first_id not in solids or second_id not in solids:
        raise DesignError("invalid_cad_pair", "Chọn hai cấu kiện có thể tích khác nhau trong phiên bản CAD này.")
    a, b = solids[first_id], solids[second_id]
    xy = footprint_gap(a["outlineMm"], b["outlineMm"])
    az, bz = a["worldOriginMm"][2], b["worldOriginMm"][2]
    z = max(0, az - bz - b["sizeMm"][2], bz - az - a["sizeMm"][2])
    clash = any({c["firstId"], c["secondId"]} == {first_id, second_id} for c in geometry["clashes"])
    return {key: snapshot[key] for key in ("projectId", "revision", "cadRevision")} | {
        "firstId": first_id, "secondId": second_id, "horizontalMm": xy, "verticalMm": z,
        "distanceMm": hypot(xy, z), "clash": clash, "unit": "mm", "method": "upright-prism-v1"}
