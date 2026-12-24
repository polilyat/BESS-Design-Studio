"""Read a field CSV into a proposed change to project-local port coordinates."""
import csv
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from io import StringIO
import re
from typing import Annotated

from pydantic import Field, StringConstraints, ValidationError

from .design_workspace import Key, SiteSurvey, WorkspaceDesign
from .design_workspace_cad import CadConstraintError
from .design_workspace_layers import CadLayerLocked, enforce_layer_locks
from .models import Model


MAX_BYTES = 1024 * 1024
MAX_ROWS = 10_000
MM_PER_UNIT = {"mm": 1, "cm": 10, "m": 1000}
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
Header = Annotated[str, StringConstraints(max_length=240)]


class ColumnMapping(Model):
    equipment_id: Header
    port_id: Header
    x: Header
    y: Header
    unit: Header
    z: Header = Field(default="", exclude_if=lambda value: not value.strip())


class SurveySheet(Model):
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    csv_text: Annotated[str, Field(max_length=MAX_BYTES)]
    original_csv_text: Annotated[str, Field(max_length=MAX_BYTES)] | None = None
    source_version: Key
    mapping: ColumnMapping
    site_survey: SiteSurvey | None = None


def valid_id(text):
    return 0 < len(text) <= 120 and all(ch.isprintable() for ch in text)


def coordinate(text, scale):
    # Decimal conversion avoids adding a floating-point rounding step before scaling to mm.
    if not NUMBER.fullmatch(text):
        return None
    try:
        source = Decimal(text)
        if not source.is_finite() or source.copy_abs() > Decimal(10**9) / scale:
            return None
        mm = float(source * scale)
        return mm if mm or not source else None
    except (InvalidOperation, ValueError, OverflowError):
        return None


def survey_preview(project_id, saved, sheet, size_bytes, file_hash):
    design = deepcopy(saved["design"])
    mapping = sheet.mapping.model_dump(by_alias=True)
    issues, rows = [], []
    prior_site = design.get("siteSurvey")
    site = prior_site
    if sheet.site_survey is not None:
        patch = sheet.site_survey.model_dump(by_alias=True, exclude_unset=True)
        site = SiteSurvey.model_validate({**(prior_site or {}), **patch}).model_dump(by_alias=True)
        site = {k: (None if v == "" else v) for k, v in site.items()}
        if not any(v is not None for v in site.values()):
            site = None
    if site is not None:
        design["siteSurvey"] = site
    else:
        design.pop("siteSurvey", None)
    report = {"projectId": project_id, "baseRevision": saved["revision"], "filename": sheet.filename,
              "sourceVersion": sheet.source_version, "sha256": file_hash, "headers": [],
              "siteBefore": prior_site, "siteAfter": site, "rows": rows, "issues": issues, "valid": False}

    def issue(row, column, message):
        issues.append({"row": row, "column": column, "message": message})

    if any(c in sheet.filename for c in ("/", "\\")) or not sheet.filename.isprintable():
        issue(1, "$file", "Chỉ nhập tên tệp, không kèm đường dẫn.")
    if size_bytes > MAX_BYTES or "\0" in sheet.csv_text:
        issue(1, "$file", "Cần tệp văn bản UTF-8 tối đa 1 MiB.")
        return report, None
    reader = csv.reader(StringIO(sheet.csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    equipment = {eq["id"]: eq for eq in design["equipment"]}
    existing_equipment = set(equipment)
    owners = {p["id"]: eq["id"] for eq in equipment.values() for p in eq["ports"]}
    ports = {p["id"]: p for eq in equipment.values() for p in eq["ports"]}
    elevated = {key for key, port in ports.items() if port.get("zMm") is not None}
    seen = set()
    line = 1
    try:
        headers = next(reader, [])
        report["headers"] = headers
        if not headers or any(not h.strip() or len(h) > 240 for h in headers) or len(set(headers)) != len(headers):
            issue(1, "$file", "Tên cột phải duy nhất, có nội dung và dài tối đa 240 ký tự.")
        columns = {}
        for key, header in mapping.items():
            if header not in headers or not header:
                issue(1, key, "Chọn cột tương ứng trong tệp.")
            elif header in columns.values():
                issue(1, key, "Mỗi trường cần một cột riêng.")
            columns[key] = header
        if issues:
            return report, None
        indices = {key: headers.index(header) for key, header in mapping.items()}
        total = 0
        while True:
            line = reader.line_num + 1
            record = next(reader, None)
            if record is None:
                break
            if not record:
                continue
            total += 1
            if total > MAX_ROWS:
                issue(line, "$file", "Một lần nhập hỗ trợ tối đa 10.000 dòng dữ liệu.")
                break
            if len(record) != len(headers):
                column = headers[len(record)] if len(record) < len(headers) else "$file"
                issue(line, column, "Số ô không khớp số cột trong tiêu đề.")
                continue
            values = {key: record[idx].strip() for key, idx in indices.items()}
            eq_id, port_id = values["equipmentId"], values["portId"]
            before = len(issues)
            for key in ("equipmentId", "portId"):
                if not valid_id(values[key]):
                    issue(line, mapping[key], "Mã cần 1–120 ký tự in được.")
            if port_id in seen:
                issue(line, mapping["portId"], "Cổng xuất hiện nhiều lần trong tệp.")
            if port_id in owners and owners[port_id] != eq_id:
                issue(line, mapping["portId"], f"Cổng đã thuộc thiết bị {owners[port_id]}.")
            seen.add(port_id)
            unit = values["unit"]
            scale = MM_PER_UNIT.get(unit)
            if scale is None:
                issue(line, mapping["unit"], "Đơn vị chiều dài phải là mm, cm hoặc m.")
            coords = {}
            if scale is not None:
                for axis in ("x", "y", "z"):
                    if axis == "z" and not values.get("z"):
                        continue
                    mm = coordinate(values[axis], scale)
                    if mm is None:
                        issue(line, mapping[axis], "Cần số hữu hạn trong khoảng ±1.000.000.000 mm.")
                    coords[axis + "Mm"] = mm
            if len(issues) != before:
                continue
            eq = equipment.get(eq_id)
            port = ports.get(port_id)
            if eq is None:
                if len(equipment) >= 512:
                    issue(line, mapping["equipmentId"], "Dự án hỗ trợ tối đa 512 thiết bị.")
                    continue
                eq = equipment[eq_id] = {"id": eq_id, "ports": []}
                design["equipment"].append(eq)
            if port is None and len(eq["ports"]) >= 128:
                issue(line, mapping["portId"], "Một thiết bị hỗ trợ tối đa 128 cổng.")
                continue
            previous = None
            action = "add"
            if port is not None:
                previous = {key: port[key] for key in ("xMm", "yMm")}
                if "zMm" in coords or port.get("zMm") is not None:
                    previous["zMm"] = port.get("zMm")
                action = "update" if any(value != previous[key] for key, value in coords.items()) else "unchanged"
            rows.append({"row": line, "equipmentId": eq_id, "portId": port_id, "unit": unit,
                         "equipmentAction": "existing" if eq_id in existing_equipment else "new",
                         "sourceX": record[indices["x"]], "sourceY": record[indices["y"]],
                         **({"sourceZ": record[indices["z"]]} if "zMm" in coords else {}),
                         **coords, "previous": previous, "action": action})
            if port is None:
                eq["ports"].append({"id": port_id, **coords})
            else:
                port.update(coords)
        if not total:
            issue(2, "$file", "Tệp chưa có dòng thiết bị và cổng.")
    except csv.Error:
        issue(line, "$file", "Cú pháp CSV không hợp lệ hoặc ô quá dài.")
    old_basis = (prior_site or {}).get("coordinateBasis")
    new_basis = (site or {}).get("coordinateBasis")
    installed = (design.get("cadModel") or {}).get("instances")
    if old_basis and old_basis != new_basis and (installed or design["routes"] or owners.keys() - seen):
        issue(1, "coordinateBasis", "Đổi mốc tọa độ cần khảo sát lại toàn bộ cổng và chuyển hệ các tuyến, cụm CAD hiện có.")
    elif old_basis and old_basis != new_basis and elevated - {row["portId"] for row in rows if "zMm" in row}:
        issue(1, "coordinateBasis", "Đổi mốc tọa độ cần đo lại cao độ Z của các cổng đã có cao độ.")
    if issues:
        return report, None
    try:
        candidate = WorkspaceDesign.model_validate(design)
        enforce_layer_locks(saved["design"], candidate)
    except CadLayerLocked as failure:
        source = next((row for row in rows if row["portId"] == failure.details.get("anchorPortId") and row["previous"]), None)
        if source:
            axis = next(axis for axis in ("x", "y", "z")
                        if axis + "Mm" in source and source[axis + "Mm"] != source["previous"].get(axis + "Mm"))
            issue(source["row"], mapping[axis], str(failure))
        else:
            issue(1, "$file", str(failure))
        return report, None
    except CadConstraintError as failure:
        issue(1, "$file", str(failure))
        return report, None
    except ValidationError as failure:
        issue(1, "$file", "Tọa độ không phù hợp với mô hình hiện có: " + failure.errors()[0]["msg"])
        return report, None
    report["valid"] = True
    return report, candidate
