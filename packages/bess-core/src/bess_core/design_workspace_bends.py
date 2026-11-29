"""Feasibility of declared tangent circular fillets on a cable route's waypoint polyline."""
from math import atan2, degrees, dist, hypot, isfinite
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, StringConstraints

from .models import Model


SourceText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)]
DeclaredRadius = Annotated[FiniteFloat, Field(ge=0, le=1e9)]
FIT_TOLERANCE_MM = 1e-6
RULE = "declared-centerline-bend-fit"
VERSION = "1"
SCOPE = ("Cung tròn tiếp tuyến trên đường tâm tại các đỉnh trong của polyline. "
         "Bán kính do thiết kế khai báo. Đoạn nối cổng và xác nhận lắp đặt nằm ngoài phép kiểm này. "
         "Chiều dài điện vẫn lấy theo đường gấp khúc.")


class BendRequirement(Model):
    minimum_radius_mm: Annotated[FiniteFloat, Field(gt=0, le=1e9)] | None = None
    document_id: SourceText = ""
    edition: SourceText = ""
    locator: SourceText = ""
    radius_basis: Literal["centerline", "unknown"] = "unknown"
    planar_assumption: Literal["xy"] | None = None


def classify_corner(index, radius, previous, current, following, minimum):
    corner = {"pointIndex": index, "declaredRadiusMm": radius, "turnDeg": None, "tangentMm": None,
              "status": "insufficient", "reasons": []}
    if previous is None or current is None or following is None:
        corner["reasons"].append("Chưa đủ tọa độ trong mặt phẳng hoặc không gian đã khai báo.")
        return corner
    a, b = dist(previous, current), dist(current, following)
    if not a or not b:
        corner.update(status="fail", reasons=["Đỉnh trùng nhau, không xác định hướng tiếp tuyến."])
        return corner
    u = [(q - p) / a for p, q in zip(previous, current)]
    v = [(q - p) / b for p, q in zip(current, following)]
    cross = hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    dot = sum(x * y for x, y in zip(u, v))
    angle = atan2(cross, dot)
    corner["turnDeg"] = degrees(angle)
    if cross == 0:
        if dot > 0:
            corner.update(status="straight", tangentMm=0)
        else:
            corner.update(status="fail", reasons=["Đổi hướng 180° tại một đỉnh không tạo được cung tròn tiếp tuyến hữu hạn."])
        return corner
    if radius is None:
        corner["reasons"].append("Chưa khai báo bán kính đường tâm tại đỉnh.")
        return corner
    # The intersection of the two tangents lies R*tan(deflection/2) from each tangency point.
    tangent = radius * (1 - dot) / cross if dot < 0 else radius * cross / (1 + dot)
    if not isfinite(tangent):
        corner.update(status="fail", reasons=["Đoạn tiếp tuyến cần dùng vượt phạm vi hình học của dự án."])
        return corner
    corner["tangentMm"] = tangent
    if minimum is None:
        corner["reasons"].append("Thiếu yêu cầu bán kính đường tâm có nguồn để so sánh.")
    elif radius < minimum:
        corner.update(status="fail", reasons=["Bán kính khai báo nhỏ hơn mức tối thiểu trong tài liệu."])
    else:
        corner["status"] = "pass"
    return corner


def evaluate_bends(route, geometry_mode):
    requirement = route.bend_requirement
    if requirement is None:
        if not any(p.bend_radius_mm is not None for p in route.points):
            return None
        requirement = BendRequirement()
    missing = [label for label, value in (("bán kính tối thiểu", requirement.minimum_radius_mm),
               ("mã tài liệu", requirement.document_id), ("ấn bản", requirement.edition), ("vị trí tra cứu", requirement.locator),
               ("quy ước bán kính đường tâm", requirement.radius_basis == "centerline")) if not value]
    minimum = None if missing else requirement.minimum_radius_mm
    reasons = ["Thiếu " + ", ".join(missing) + "."] if missing else []
    if geometry_mode == "incomplete-xyz":
        reasons.append("Một số cao độ của tuyến hoặc cổng chưa được khai báo.")
    if geometry_mode == "xy" and requirement.planar_assumption != "xy":
        reasons.append("Cần xác nhận tuyến nằm trong mặt phẳng XY để dùng tọa độ hai chiều.")
    vertices = []
    for point in route.points:
        if point.z_mm is not None:
            vertices.append((point.x_mm, point.y_mm, point.z_mm))
        elif geometry_mode == "xy" and requirement.planar_assumption == "xy":
            vertices.append((point.x_mm, point.y_mm, 0))
        else:
            vertices.append(None)
    corners = [classify_corner(i, route.points[i].bend_radius_mm, vertices[i-1], vertices[i], vertices[i+1], minimum)
               for i in range(1, len(vertices) - 1)]
    tangents = [0, *(c["tangentMm"] for c in corners), 0]
    segments = []
    for i, (start, end) in enumerate(zip(vertices, vertices[1:])):
        length = dist(start, end) if start is not None and end is not None else None
        pair = tangents[i:i+2]
        known = sum(value for value in pair if value is not None)
        demand = known if None not in pair else None
        if length == 0:
            status, notes = "fail", ["Hai đầu đoạn trùng nhau."]
        elif length is not None and known > length + FIT_TOLERANCE_MM:
            status, notes = "fail", ["Tổng đoạn tiếp tuyến cần dùng vượt chiều dài khả dụng."]
        elif length is None or demand is None:
            status, notes = "insufficient", ["Thiếu chiều dài đoạn hoặc bán kính tại đỉnh kề."]
        else:
            status, notes = "pass", []
        segments.append({"startIndex": i, "endIndex": i + 1, "lengthMm": length, "tangentDemandMm": demand,
                         "status": status, "reasons": notes})
    states = {f["status"] for f in (*corners, *segments)}
    status = "fail" if "fail" in states else "insufficient" if reasons or "insufficient" in states else "pass"
    if status != "pass":
        located = next((f"Đỉnh {c['pointIndex'] + 1} · {c['reasons'][0]}" for c in corners if c["status"] == status), None)
        if located is None:
            located = next((f"Đoạn {s['startIndex'] + 1}–{s['endIndex'] + 1} · {s['reasons'][0]}"
                            for s in segments if s["status"] == status), None)
        if located:
            reasons.insert(0, located)
    return {**requirement.model_dump(by_alias=True), "routeId": route.id, "status": status, "ruleId": RULE,
            "ruleVersion": VERSION, "scope": SCOPE, "geometryMode": geometry_mode, "fitToleranceMm": FIT_TOLERANCE_MM,
            "reasons": reasons, "corners": corners, "segments": segments}
