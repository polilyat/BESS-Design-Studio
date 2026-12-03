"""Printable proposal and review record rendered from one saved engineering snapshot."""
from html import escape

from .design_workspace import CURRENT_CONVENTION


STATES = {"draft": ("Bản dự thảo", "Lưu và kiểm lại phiên bản hiện hành trước khi trình kỹ sư trưởng."),
          "blocked": ("Chưa đủ điều kiện", "Hoàn thiện các mục còn mở, sau đó kiểm lại và trình kỹ sư trưởng."),
          "ready": ("Chờ kỹ sư trưởng", "Trình kỹ sư trưởng duyệt kỹ thuật trong phạm vi ca tính đã ghi."),
          "step7": ("Đã trả về bước 7", "Sửa theo ý kiến kỹ sư trưởng tại bước 7, lưu phiên bản mới và kiểm lại."),
          "approved": ("Đã duyệt kỹ thuật", "Trình chủ đầu tư quyết định trên đúng phiên bản kỹ sư trưởng đã duyệt."),
          "accepted": ("Chủ đầu tư đã chấp thuận", "Ghi nhận phương án đã chấp thuận trong phạm vi và ca tính dưới đây."),
          "declined": ("Chủ đầu tư đã từ chối", "Xem lý do của chủ đầu tư trước khi lập phiên bản đề xuất mới.")}
VERDICTS = {"pass": "Đạt", "fail": "Không đạt", "missing": "Thiếu dữ liệu", "stale": "Khác ca dữ liệu nguồn",
            "modeled": "Giá trị mô hình", "declared": "Đã khai báo", "blocked-erc": "Chặn bởi ERC", "out-of-scope": "Ngoài phạm vi"}
THERMAL_ASSESSMENTS = {"insufficient": "Chưa đủ cơ sở", "unchecked": "Chưa kiểm", "pass": "Đạt", "fail": "Không đạt"}
ACTIONS = {"approve": "Duyệt kỹ thuật", "return": "Trả về bước 7", "accept": "Chấp thuận phương án",
           "decline": "Từ chối phương án"}


def display(value):
    if isinstance(value, float):
        return format(value, ".12g").replace(".", ",")
    return "—" if value is None or value == "" else str(value)


def table(headers, rows):
    cells = "".join("<th scope='col'>" + escape(h) + "</th>" for h in headers)
    body = "".join("<tr>" + "".join("<td>" + escape(display(v)) + "</td>" for v in row) + "</tr>" for row in rows)
    return "<table><thead><tr>" + cells + "</tr></thead><tbody>" + body + "</tbody></table>" if body else "<p>Chưa có bản ghi.</p>"


def design_basis_section(basis):
    heading = "<h2>Cơ sở thiết kế</h2>"
    if basis is None:
        return heading + "<p>Chưa khai báo cơ sở thiết kế cho phiên bản này.</p>"
    source_kinds = {"declared": "Hồ sơ do dự án khai báo", "synthetic": "Hồ sơ mẫu / giả định",
                    "unknown": "Chưa xác định nguồn"}
    applicability = {"applies": "Áp dụng theo khai báo", "does-not-apply": "Ngoài phạm vi theo khai báo",
                     "pending": "Chưa xác định"}
    fields = (("Địa điểm công trình", "site"), ("Loại hệ thống", "systemKind"),
              ("Chế độ vận hành", "operatingMode"), ("Điểm đấu nối / đo đếm", "measurementPoint"),
              ("Yêu cầu chủ đầu tư", "ownerRequirement"), ("Nguồn yêu cầu chủ đầu tư", "ownerRequirementSource"),
              ("Thiết bị và cấu hình", "deviceConfiguration"), ("Nguồn thiết bị / cấu hình", "deviceSource"),
              ("Giới hạn vận hành, đơn vị và điều kiện", "operatingBoundaries"))
    conditions = table(("Hạng mục", "Khai báo dự án"),
                       [(label, basis[key] or "Chưa khai báo") for label, key in fields])
    standards = table(("Tiêu chuẩn / ấn bản / điều khoản", "Nguồn", "Phạm vi và lý do theo khai báo",
                       "Người có trách nhiệm duyệt", "Tham chiếu văn bản xác nhận"),
                      [(f'{r["standardId"]} / {r["edition"] or "chưa ghi ấn bản"} / {r["clause"] or "chưa ghi điều khoản"}',
                        r["source"] or "Chưa khai báo",
                        " · ".join(filter(None, (applicability[r["applicability"]], r["applicabilityNote"]))),
                        r["accountableApprover"] or "Chưa khai báo", r["declaration"] or "Chưa có tham chiếu")
                       for r in basis["standards"]])
    return (heading + f'<p>{source_kinds[basis["sourceKind"]]}</p>' + conditions
            + "<h3>Tiêu chuẩn theo công trình</h3>" + standards)


def survey_section(snapshot):
    imports = snapshot.get("surveyImports", [])
    if not imports:
        return ""
    site = snapshot["design"].get("siteSurvey") or {}
    fields = (("Hệ tọa độ cục bộ", "coordinateBasis"), ("Múi giờ khảo sát", "timeZone"),
              ("Công suất định mức (kW)", "powerKw"), ("Năng lượng định mức (kWh)", "energyKwh"),
              ("Công suất phụ tải (kW)", "loadKw"), ("Nhiệt độ môi trường (°C)", "ambientC"),
              ("Ranh giới đo", "measurementBoundary"))
    settings = table(("Điều kiện hiện trường", "Giá trị khai báo"),
                     [(label, site[key]) for label, key in fields if site.get(key) is not None and site[key] != ""])
    files = table(("Tệp khảo sát", "Phiên bản nguồn", "Revision nhập", "Số dòng", "Đơn vị gốc", "SHA-256 tệp gốc", "SHA-256 bảng đã nhập"),
                  [(entry["filename"], entry["sourceVersion"], entry["revision"], len(entry["rows"]),
                    ", ".join(entry["units"]), entry.get("originalSha256", entry["sha256"]), entry["sha256"]) for entry in imports])
    return "<h2>Khảo sát hiện trường</h2>" + settings + files


def oem_section(basis, qualification):
    labels = {"not-required": "Không yêu cầu trong phạm vi ca tính",
              "insufficient": "Chưa đủ bằng chứng", "unverified": "Chưa xác minh độc lập"}
    status = '<h2>Đối chiếu OEM</h2><p><strong>' + labels[qualification["status"]] + "</strong></p>"
    reasons = qualification["reasons"]
    if reasons:
        status += "<ul>" + "".join("<li>" + escape(reason) + "</li>" for reason in reasons) + "</ul>"
    if not basis:
        return status
    fields = (("Mã tài liệu", "documentId"), ("Ấn bản", "edition"),
              ("Vị trí tra cứu", "sourceLocator"), ("Căn cứ quyền sử dụng", "usePermission"),
              ("Điều kiện vận hành", "operatingConditions"), ("Ranh giới đo", "measurementBoundary"),
              ("Nguồn số đo", "measurementSource"), ("Thiết bị đo và hiệu chuẩn", "instrumentation"),
              ("Đơn vị nguồn và quy đổi", "measurementUnits"),
              ("Căn cứ dung sai chốt trước", "toleranceSource"), ("Dung sai sai lệch Tmax (K)", "maxTmaxErrorK"),
              ("Dung sai sai lệch ΔT (K)", "maxSpreadErrorK"), ("Người kiểm độc lập dự kiến", "independentReviewer"))
    return status + table(("Hạng mục", "Khai báo dự án"), [(label, basis[key]) for label, key in fields])


def cad_section(snapshot):
    geometry = snapshot.get("cadGeometry") or {}
    if not geometry.get("instances"):
        return ""
    placements = table(("Mã lắp", "Định nghĩa", "Cụm cha / cổng neo", "XYZ công trình (mm)", "Góc quanh Z (°)"),
                       [(row["id"], row["definitionId"], row["parentId"] or row["anchorPortId"] or "Gốc công trình",
                         " / ".join(display(axis) for axis in row["worldOriginMm"]), row["worldYawDeg"])
                        for row in geometry["instances"]])
    layers = (snapshot["design"].get("cadModel") or {}).get("layers") or []
    if layers:
        placements += table(("Lớp CAD", "Tên", "Trạng thái", "Mã cấu kiện"),
                            [(layer["id"], layer["label"], "Đã khóa" if layer["locked"] else "Có thể chỉnh",
                              ", ".join(row["id"] for row in geometry["instances"] if row.get("layerId") == layer["id"]))
                             for layer in layers])
    bill = table(("Định nghĩa", "Tên", "Số lượng lắp"), [(row["definitionId"], row["label"], row["quantity"])
                                                         for row in geometry["bom"]])
    hits = geometry["clashes"]
    collisions = (table(("Cấu kiện A", "Cấu kiện B"), [(row["firstId"], row["secondId"]) for row in hits])
                  if hits else "<p>Không phát hiện giao thể tích giữa các hình hộp đã đặt.</p>")
    return ("<h2>Bố trí CAD và vật tư</h2>" + placements + bill + "<h3>Kiểm tra giao thể tích</h3>"
            + "<p>Phạm vi kiểm là hình hộp tham số theo kích thước khai báo.</p>" + collisions)


def bends_section(snapshot):
    checks = snapshot["analysis"].get("bends") or []
    if not checks:
        return ""
    labels = {"pass":"Đạt", "fail":"Không đạt", "insufficient":"Thiếu dữ liệu", "straight":"Thẳng"}
    cases = table(("Tuyến", "R tối thiểu theo tim (mm)", "Tài liệu / ấn bản / vị trí", "Phạm vi", "Kết quả"),
                  [(b["routeId"], b["minimumRadiusMm"], " · ".join(filter(None,(b.get("documentId"),b.get("edition"),b.get("locator")))),
                    b["scope"], labels[b["status"]]) for b in checks])
    corners = table(("Tuyến", "Điểm uốn", "Góc đổi hướng (°)", "R khai báo (mm)", "Tiếp tuyến (mm)", "Kết quả"),
                    [(b["routeId"], f'P{c["pointIndex"]}', c["turnDeg"], c["declaredRadiusMm"], c["tangentMm"],
                      labels[c["status"]]) for b in checks for c in b["corners"]])
    return "<h2>Bán kính uốn cáp</h2>" + cases + corners


def report(snapshot, data):
    design, analysis = snapshot["design"], snapshot["analysis"]
    title, scope = escape(design["name"]), escape(design["scope"])
    state, action = STATES[snapshot["state"]]
    metadata = table(("Dự án", "Ca tính", "Phiên bản hồ sơ", "Thiết kế", "CAD", "Tiêu chí đang áp dụng"),
                     [(snapshot["projectId"], design["caseId"], snapshot["revision"], snapshot["designRevision"],
                       snapshot["cadRevision"], design["profileId"])])
    proposal = table(("Tuyến đề xuất", "Cổng đi dự kiến", "Cổng đến dự kiến", "Ranh giới tính điện"),
                     [(r["id"], r["expectedFromPortId"], r["expectedToPortId"], r["boundary"]) for r in design["routes"]])
    assistant = ""
    if changes := snapshot.get("assistantHistory"):
        assistant = "<h3>Chỉnh điểm uốn qua trợ lý</h3>" + table(
            ("Tuyến", "Điểm uốn", "X trước (mm)", "Y trước (mm)", "X sau (mm)", "Y sau (mm)",
             "Người xác nhận", "Thời điểm", "Hồ sơ nền → lưu", "Thiết kế / CAD"),
            [(change["routeId"], f'P{change["waypointIndex"]}', change["before"]["xMm"], change["before"]["yMm"],
              change["after"]["xMm"], change["after"]["yMm"], change["actorId"], change["at"],
              f'R{change["baseRevision"]} → R{change["revision"]}', f'{change["designRevision"]} / {change["cadRevision"]}')
             for change in changes])
    if requests := snapshot.get("assistantInputRequests"):
        axes = {"xMm": "X (mm)", "yMm": "Y (mm)"}
        assistant += "<h3>Yêu cầu bổ sung tọa độ</h3>" + table(
            ("Tuyến", "Điểm uốn", "Tọa độ cần bổ sung", "Người ghi", "Thời điểm", "Hồ sơ nền → ghi", "Thiết kế / CAD"),
            [(r["routeId"], f'P{r["waypointIndex"]}', ", ".join(axes[d] for d in r["missingDimensions"]), r["actorId"],
              r["at"], f'R{r["baseRevision"]} → R{r["revision"]}', f'{r["designRevision"]} / {r["cadRevision"]}')
             for r in requests])
    erc = table(("Tuyến", "Đầu", "Cổng yêu cầu", "Cổng đang nối", "Kết quả ERC"),
                [(r["routeId"], "Đi" if r["end"] == "from" else "Đến", r["portId"], r["actualPortId"],
                  VERDICTS[r["status"]]) for r in analysis["erc"]])
    electric_rows = []
    for r in analysis["electrical"]:
        electric_rows.append(("Đề xuất", r))
    for r in analysis["referenceCircuits"]:
        electric_rows.append((r["id"], r))
    electrical = table(("Phương án", "Tuyến", "Đi / về (m)", "Lõi (°C)", "Dòng (A)", "R vòng (mΩ)", "Sụt áp (V)", "Tổn hao (W)"),
                       [(label, r["routeId"], display(r["lengthM"]) + " / " + display(r["returnLengthM"]),
                         r["temperatureC"], r["currentA"], r["resistanceMilliohm"], r["voltageDropV"], r["lossW"])
                        for label, r in electric_rows])
    sources = table(("Phương án", "Tuyến", "Nguồn và vị trí tra cứu"),
                    [(label, r["routeId"], r["source"]) for label, r in electric_rows])
    ampacity = table(("Tuyến", "|I| (A)", "Giới hạn (A)", "Điều kiện lắp đặt", "Nguồn giới hạn", "So giới hạn"),
                     [(r["routeId"], a["demandA"], a.get("allowedA"), a.get("installationConditions"), a.get("source"),
                       VERDICTS[a["status"]] + (" · " + a["reason"] if a["status"] in {"missing", "out-of-scope"} else ""))
                      for r in analysis["electrical"] for a in (r["ampacity"],)])
    previous_rows = [(r["objectId"], r["id"], f'{display(p["value"])} {p["unit"]}',
                      f'{p["revision"]} / {p["designRevision"]} / {p["cadRevision"]}', p["at"])
                     for r in analysis["results"] if (p := r.get("previousCheck"))]
    previous = table(("Đối tượng", "Kết quả", "Giá trị phiên bản trước", "Hồ sơ / thiết kế / CAD", "Lúc kiểm"),
                     previous_rows) if previous_rows else ""
    thermal_assessment = analysis["thermal"]
    assessment = thermal_assessment["assessment"]
    thermal_summary = f"<p><strong>Kết luận nhiệt · {THERMAL_ASSESSMENTS[assessment]}</strong></p>"
    if thermal_assessment["reasons"]:
        thermal_summary += "<ul>" + "".join("<li>" + escape(reason) + "</li>"
                                            for reason in thermal_assessment["reasons"]) + "</ul>"
    therm_rows = []
    for r in analysis["results"]:
        if r["domain"] != "thermal":
            continue
        is_peak = r["unit"] == "°C"
        cells = r.get("cellId") if is_peak else " / ".join(v for v in (r.get("hotCellId"), r.get("coldCellId")) if v)
        therm_rows.append(("Tmax" if is_peak else "ΔT cùng nhóm", r.get("groupId"), cells, r.get("time"), r["value"],
                           r["unit"], "≤ " + display(r["threshold"]) if r["threshold"] is not None else None,
                           VERDICTS[r["status"]] if assessment in {"pass", "fail"} or r["status"] == "stale"
                           else "Chưa ghi kết luận"))
    thermal = table(("Đại lượng", "Nhóm", "Cell (nóng / lạnh)", "Thời điểm", "Giá trị", "Đơn vị", "Ngưỡng", "So tiêu chí"), therm_rows)
    criteria = table(("ID tiêu chí", "Phiên bản", "Căn cứ ngưỡng"),
                     [(p["id"], p["version"], p["source"]) for p in design["profiles"] if p["id"] == design["profileId"]])
    evidence = table(("ID bằng chứng", "Đối tượng / yêu cầu", "Tình trạng khai báo", "Nguồn khai báo"),
                     [(r["objectId"], r["boundary"], VERDICTS[r["status"]], r["source"])
                      for r in analysis["results"] if r["domain"] == "evidence"])
    check_scope = f'cho ca đã lưu ở R{snapshot["revision"]}' if "currentRevision" in snapshot and not snapshot["current"] else "cho ca hiện hành"
    counts = (f'{analysis["frameCount"]} khung, {analysis["sampleCount"]} giá trị đầu vào. '
              f'{analysis["checkedSampleCount"]} giá trị đã kiểm bằng mô hình {check_scope}. '
              f'{analysis["independentlyVerifiedSampleCount"]} giá trị có xác minh độc lập.')
    if analysis["blockers"]:
        blockers = "<ul>" + "".join("<li>" + escape(v) + "</li>" for v in analysis["blockers"]) + "</ul>"
    elif any(r["ampacity"].get("scopeAtIssue") == "undeclared" for r in analysis["electrical"]):
        blockers = "<p>Lượt kiểm được lưu theo phạm vi trước đây. Giới hạn dòng cho phép của cáp chưa được đánh giá.</p>"
    elif snapshot["checked"]:
        blockers = "<p>Các phép kiểm trong phạm vi khai báo đã đủ dữ liệu và đạt tiêu chí.</p>"
    else:
        blockers = "<p>Cần chạy kiểm tra bản hiện hành để ghi kết luận.</p>"
    check = snapshot["check"]
    inspection = (f'Lượt kiểm R{check["revision"]} · {escape(check["at"])} · {escape(check["actorId"])}'
                  if check else "Chưa ghi lượt kiểm.")
    if check and not snapshot["checked"]:
        inspection += " · Lượt cũ, cần kiểm lại."
    decisions = table(("Bước", "Quyết định", "Người ghi", "Thời điểm", "Hồ sơ / thiết kế / CAD", "Ý kiến"),
                      [("Kỹ sư trưởng" if d["action"] in {"approve", "return"} else "Chủ đầu tư", ACTIONS[d["action"]],
                        d["actorId"], d["at"], f'R{d["revision"]} / {d["designRevision"]} / {d["cadRevision"]}', d["note"])
                       for d in snapshot["decisions"]])
    if any(d["actorId"] in {"local:chief", "local:investor"} for d in snapshot["decisions"]):
        decisions += "<p>Các quyết định ghi bằng local:chief hoặc local:investor sử dụng vai diễn tập trên máy cục bộ.</p>"
    coverage = ("Nguồn chỉ cung cấp các cực trị theo nhóm." if design["frameCoverage"] == "reported-group-extrema"
                else "Độ phủ đánh giá trên danh sách cell khai báo tại từng khung.")
    kind = "Dữ liệu nhiệt giả định." if design.get("thermalDataKind") == "synthetic" else "Dữ liệu nhiệt do dự án cung cấp."
    css = """*{box-sizing:border-box}body{font:15px/1.45 'Segoe UI',Arial,sans-serif;color:#162e35;max-width:1080px;
margin:36px auto;padding:0 28px}h1{font-size:2rem;margin:.25em 0}h2{font-size:1.2rem;margin:1.5em 0 .45em;color:#124653}
h3{font-size:1rem;margin:1em 0 .25em}p{margin:.45em 0}.summary{background:#edf4f4;border-left:4px solid #347486;padding:12px}
table{width:100%;border-collapse:collapse;font-size:.9rem;margin:.55em 0 1em}td,th{text-align:left;
vertical-align:top;padding:6px 7px;overflow-wrap:anywhere;border-bottom:1px solid #c3cfd1}th{background:#edf2f3}
code,pre{overflow-wrap:anywhere;white-space:pre-wrap}summary{cursor:pointer}footer{margin-top:2em;color:#566668}
@page{size:A4 portrait;margin:14mm}@media print{body{max-width:none;margin:0;padding:0;font-size:9.5pt}
h1{font-size:19pt}h2,h3{break-after:avoid}tr,.summary{break-inside:avoid}thead{display:table-header-group}
details{display:none}table{font-size:8.5pt}td,th{padding:4px}body{print-color-adjust:exact}}"""
    audit = ("<details><summary>Bản ghi JSON đầy đủ để đối chiếu</summary><pre>" + escape(data) + "</pre></details>") if data is not None else ""
    archive = (f"<p>Bản lưu lịch sử R{snapshot['revision']} · Hồ sơ hiện hành R{snapshot['exportedAgainstRevision']}. "
               "Quyết định và kết quả dưới đây thuộc thời điểm lưu phiên bản.</p>"
               if "exportedAgainstRevision" in snapshot else "")
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hồ sơ đề xuất · {title}</title><style>{css}</style></head><body>
<header>Hồ sơ đề xuất kỹ thuật BESS<h1>{title}</h1><p>{scope}</p></header>
<div class="summary"><strong>{state}</strong><p>{action}</p>{archive}</div>{metadata}
{design_basis_section(design.get("designBasis"))}{survey_section(snapshot)}{cad_section(snapshot)}{bends_section(snapshot)}
<h2>Phương án trình duyệt</h2><p>Các tuyến dưới đây xác định kết nối và phạm vi của phương án trình duyệt.</p>{proposal}{assistant}
<h2>Kiểm tra sơ đồ và mạch điện</h2>{erc}{electrical}
<p>Điện trở, sụt áp và tổn hao vòng được tính tại dòng và nhiệt độ lõi ghi trong bảng. {escape(CURRENT_CONVENTION)}</p>{sources}{ampacity}
<h2>Nhiệt độ cell và tiêu chí</h2>{thermal_summary}<p>{kind} {coverage} {counts}</p>
<p>Ranh giới đo · {escape(design["thermalBoundary"])}<br>Múi giờ của dự án · {escape(design["timeZone"])}<br>
Nguồn giá trị cell · {escape(display(design["thermalSource"]))}</p>{thermal}{criteria}
<h2>Bằng chứng và việc cần xử lý</h2>{evidence}{blockers}
{oem_section(design.get("oemBasis"), analysis["oemQualification"])}
<h2>Thẩm tra và quyết định</h2><p>{inspection}</p>{previous}{decisions}
<p>{action}</p>{audit}
<footer>BESS Design Studio · Hồ sơ R{snapshot["revision"]}</footer></body></html>"""
