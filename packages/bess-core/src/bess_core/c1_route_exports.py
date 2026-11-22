"""Revision-bound DXF and HTML projections of one evaluated C1 route."""

import math
import re
from html import escape

from .models import DesignError


def _num(value, digits=3):
    return "—" if value is None else f"{value:.{digits}f}"


def _dxf_text(value):
    return re.sub(r"[^a-zA-Z0-9 ._+:/-]", "_", str(value))[:180]


def _stamp(revision, study_id):
    if type(revision) is not int or revision < 0 or not isinstance(study_id, str) or not study_id.strip():
        raise DesignError("invalid_c1_input", "Cần mã hồ sơ và số phiên bản hợp lệ.", field="revision")
    return f"{study_id} / r{revision}"


def export_c1_dxf(result: dict, revision: int, study_id: str) -> str:
    """Write the evaluated XYZ points, marker entities, and concept status in mm."""
    stamp = _stamp(revision, study_id)
    route = result["route"]
    vertices = route["vertices"]
    if not (result["registration"]["verified"] and route["connected"] and route["polarityPass"]
            and len(vertices) >= 2 and len(vertices) == len(route["vertexIds"])
            and all(len(point) == 3 and all(math.isfinite(v) for v in point) for point in vertices)):
        raise DesignError("c1_route_unexportable", "Cần gán đúng hai điểm neo DC+ trong hệ C1 để xuất DXF.")

    groups = []
    handle = 0x100

    def add(*pairs):
        groups.extend(f"{code}\r\n{value}\r\n" for code, value in pairs)

    def coordinates(point):
        add(*zip((10, 20, 30), point, strict=True))

    layer = f"ROUTE_DC_R{revision}"
    layers = ((layer, 5), ("POINT_LABELS", 7), ("CONFLICTS", 1), ("ANNEX_STATUS", 7))
    add((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"),
        (9, "$INSUNITS"), (70, 4), (9, "$MEASUREMENT"), (70, 1),
        (0, "ENDSEC"), (0, "SECTION"), (2, "TABLES"),
        (0, "TABLE"), (2, "LAYER"), (70, len(layers)))
    for name, color in layers:
        add((0, "LAYER"), (100, "AcDbSymbolTableRecord"), (100, "AcDbLayerTableRecord"),
            (2, name), (70, 0), (62, color), (6, "CONTINUOUS"))
    add((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"),
        (999, "BESS C1 design review / millimetres"))

    def entity(kind, on_layer, owner=None):
        nonlocal handle
        entity_handle = f"{handle:X}"
        handle += 1
        add((0, kind), (5, entity_handle))
        if owner is not None:
            add((330, owner))
        add((100, "AcDbEntity"), (8, on_layer))
        return entity_handle

    def text(on_layer, point, label):
        entity("TEXT", on_layer)
        add((100, "AcDbText"))
        coordinates(point)
        add((40, 42), (1, _dxf_text(label)), (7, "STANDARD"), (100, "AcDbText"), (73, 0))

    poly = entity("POLYLINE", layer)
    add((100, "AcDb3dPolyline"), (66, 1))
    coordinates([0, 0, 0])
    add((70, 8))
    for point in vertices:
        entity("VERTEX", layer, poly)
        add((100, "AcDbVertex"), (100, "AcDb3dPolylineVertex"))
        coordinates(point)
        add((70, 32))
    entity("SEQEND", layer, poly)
    for (x, y, z), id_ in zip(vertices, route["vertexIds"], strict=True):
        text("POINT_LABELS", (x, y + 70, z), id_)
    for conflict in result["conflicts"]:
        entity("POINT", "CONFLICTS")
        add((100, "AcDbPoint"))
        coordinates(conflict["point"])
        text("CONFLICTS", conflict["point"], conflict["objectId"])
    status = "PASS" if result["geometryPass"] else "BLOCKED"
    annotations = [
        f"{stamp} / {route['id']}",
        f"{result['frameId']} / mm / CONCEPT / DESIGN PORTS",
        f"LENGTH {route['lengthMm']:.3f} mm / GEOMETRY {status} / FIELD RELEASE ON HOLD",
    ]
    if route["opening"]:
        annotations.append("PROPOSED WALL OPENING 120 x 120 mm - NOT APPROVED")
    for index, label in enumerate(annotations):
        text("ANNEX_STATUS", (min(p[0] for p in vertices), min(p[1] for p in vertices) - 150 - 90 * index, vertices[0][2]), label)
    add((0, "ENDSEC"), (0, "EOF"))
    return "".join(groups)


def export_c1_report(result: dict, revision: int, study_id: str, *, review: dict | None = None) -> str:
    """Render the same evaluation together with the supplied saved review metadata."""
    stamp = _stamp(revision, study_id)
    review = review or {}
    route, electrical, thermal, registration = (result[key] for key in ("route", "electrical", "thermal", "registration"))
    opening = route["opening"]

    def e(value):
        return "—" if value is None else escape(str(value))

    def row(*cells):
        return "<tr>" + "".join(f"<td>{e(cell)}</td>" for cell in cells) + "</tr>"

    def table(labels, body):
        headings = "".join(f'<th scope="col">{e(label)}</th>' for label in labels)
        return f"<table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table>"

    def status(passes):
        return "Đạt" if passes else "Cần xử lý"

    point_rows = "".join(row(id_, *point) for id_, point in zip(route["vertexIds"], route["vertices"], strict=True))
    point_table = table(("Điểm", "X (mm)", "Y (mm)", "Z (mm)"), point_rows)
    rule_rows = "".join(
        row(rule["label"], _num(rule["value"], 2 if rule["unit"] == "mm" else 0),
            f"≤ {rule['max']} {rule['unit']}" if "max" in rule else f"≥ {rule['min']} {rule['unit']}",
            status(rule["pass"]), rule.get("detail"))
        for rule in result["rules"]
    )
    rules = table(("Điều kiện", "Giá trị", "Giới hạn mẫu", "Kết quả", "Vị trí / Nguồn"), rule_rows)
    electrical_rows = table(("Đại lượng", "Giá trị", "Đơn vị"), "".join(
        row(name, _num(value, digits), unit) for name, value, digits, unit in (
            ("Chiều dài", route["lengthMm"], 3, "mm"),
            ("Dòng thử", electrical["currentA"], 2, "A"),
            ("Điện trở", electrical["resistanceMilliOhm"], 6, "mΩ"),
            ("Sụt áp", electrical["dropV"], 6, "V"),
            ("Tổn hao", electrical["lossW"], 6, "W"),
        )
    ))
    route_status = {"connected": "Đúng cực DC+", "wrong-polarity": "Sai cực tính", "open": "Đầu dây hở"}[electrical["status"]]
    thermal_rows = table(("Đại lượng", "Giá trị", "Giới hạn", "Vị trí", "Kết quả"), (
        row("Tmax", _num(thermal["tMaxC"], 2) + " °C", f"≤ {thermal['maxLimitC']} °C", thermal["maxCell"], status(thermal["maxPass"])) +
        row("ΔT", _num(thermal["deltaTK"], 2) + " K", f"≤ {thermal['deltaLimitK']} K",
            f"{thermal['maxCell']} / {thermal['minCell']}", status(thermal["deltaPass"]))
    ))
    survey = review.get("survey") or {}
    survey_fields = (
        ("site", "Địa điểm"), ("service", "Mục tiêu vận hành"), ("demand", "Phụ tải / PV"),
        ("layout", "Mặt bằng / cao độ"), ("equipment", "Thiết bị / bảo vệ"), ("pe", "Tiếp địa PE"),
        ("ambient", "Nhiệt độ môi trường (°C)"),
    )
    survey_rows = []
    for key, label in survey_fields:
        value = survey.get(key) or ""
        evidence = "Giả lập" if value.startswith("MOCK-") else "Khai báo, chờ xác minh" if value else "Chưa khai"
        survey_rows.append(row(label, value or None, evidence))
    check, decision = review.get("check") or {}, review.get("decision") or {}
    checked = review.get("checked") is True
    decision_label = {"approve": "Duyệt concept", "hold": "Giữ hồ sơ"}.get(decision.get("decision"), "Chưa ghi quyết định")
    review_rows = "".join((
        row("Kiểm tra bản lưu", "Đã kiểm" if checked else "Cần chạy kiểm", check.get("reviewerId"), check.get("at"), check.get("revision")),
        row("Quyết định", decision_label, decision.get("reviewerId"), decision.get("at"), decision.get("revision")),
    ))
    decision_details = f"<p>Ghi chú duyệt · {e(decision.get('note'))}. Dấu thời gian lần kiểm · {e(decision.get('checkAt'))}.</p>" if decision else ""
    aperture = (
        f"<p>Lỗ xuyên vách đề xuất 120 × 120 mm. X {opening['x0']}–{opening['x1']} mm, "
        f"Y {opening['y0']}–{opening['y1']} mm, Z {opening['z0']}–{opening['z1']} mm. Chờ phê duyệt xuyên vách.</p>"
        if opening else ""
    )
    source = route["sourcePort"]
    target = route["targetPort"]
    port_details = "".join(f"<li><b>{e(port['id'])}</b> · {e(port['provenance'])}</li>" for port in (source, target) if port)
    approval = "Đủ điều kiện xét duyệt concept" if review.get("conceptReady") is True else "Chưa đủ điều kiện xét duyệt concept"
    return f"""<!doctype html>
<html lang="vi"><meta charset="utf-8"><title>Hồ sơ tuyến C1 · {e(stamp)}</title>
<style>body{{background:#efeee9;color:#282c29;font:15px/1.5 system-ui;margin:26px auto;max-width:960px;padding:0 18px}}
main{{background:white;padding:26px;border-radius:8px}}h2{{margin-top:24px}}table{{border-collapse:collapse;width:100%}}
td,th{{text-align:left;border-bottom:1px solid #d8d8d2;padding:7px;vertical-align:top}}p,td{{overflow-wrap:anywhere}}</style>
<main><h1>Hồ sơ tuyến C1</h1><p>{e(stamp)} · {e(route['id'])} · {e(result['frameId'])}</p>
<h2>Rà soát bản lưu</h2><p>{approval}. <strong>Tạm giữ phát hành kỹ thuật.</strong></p>
{table(("Bước", "Trạng thái", "Người thực hiện", "Thời điểm", "Phiên bản"), review_rows)}{decision_details}
<h2>Khảo sát</h2>{table(("Đầu vào", "Giá trị", "Bằng chứng"), "".join(survey_rows))}
<h2>Tuyến và điểm neo thiết kế</h2><p>{e(source['label'])} → {e(target['label'] if target else 'Hở')} · {e(route_status)}.</p>
{point_table}{aperture}<ul>{port_details}</ul>
<h2>Kiểm tra hình học</h2><p>Kết quả mô hình · {status(result['geometryPass'])}.</p>{rules}
<h2>Mô hình điện M01</h2>{electrical_rows}
<p>R = 1,724 mΩ/m × L + 0,2 mΩ. ΔV = IR. P = I²R. Kết quả áp dụng cho mô hình một dây ở dòng thử.</p>
<p>{e(electrical['source'])}</p>
<h2>Ca nhiệt E38</h2>{thermal_rows}
<p>Ảnh chụp trạng thái mô phỏng ba pouch tại {thermal['timeS']} s. Ngưỡng kịch bản {e(thermal['profile'])}. {e(thermal['source'])}.</p>
<h2>Đăng ký tọa độ và giới hạn phát hành</h2>
<p>{e(registration['source'])}. SHA-256 <code>{e(registration['sha256'])}</code>. {e(registration['locator'])}.</p>
<p>{e(registration['origin'])}. {e(registration['axes'])}. {e(registration['transform'])}.
Sai số kiểm mốc {_num(registration['maxResidualMm'], 6)} mm. {e(registration['limits'])}</p>
<ul><li>Đối chiếu tọa độ lắp đặt, vị trí đầu cốt OEM và hồ sơ kết cấu xuyên vách.</li>
<li>Xác nhận tiết diện, điều kiện định mức cáp và bảo vệ DC, đo liên tục PE.</li>
<li>Ánh xạ ca nhiệt với cấu hình pin và dữ liệu đo của công trình.</li></ul>
</main></html>"""
