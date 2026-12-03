"""Compare supplied time-current envelopes at specified fault currents in a series path."""

from bisect import bisect_left
import json
import math
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .evidence_digest import canonical_digest
from .models import DesignError, Model
from .storage.c1_review import AtRevision, now, require_revision


Positive = Annotated[float, Field(gt=0, le=1e12, allow_inf_nan=False)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=180)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
CurrentUnit = Literal["A", "kA"]
TimeUnit = Literal["s", "ms"]


class Point(Model):
    current: Positive
    earliest: Positive | None = None
    latest: Positive | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.earliest is not None and self.latest is not None and self.earliest > self.latest:
            raise ValueError("Thời gian sớm nhất phải nhỏ hơn hoặc bằng thời gian muộn nhất.")
        return self


class Curve(Model):
    device: Label = ""
    source: Reference = ""
    edition: Label = ""
    characteristic: Literal["initial-operation", "total-clearing", "unknown"] = "unknown"
    current_unit: CurrentUnit
    time_unit: TimeUnit
    interpolation: Literal["log-log", "tabulated"] = "tabulated"
    points: list[Point] = Field(default_factory=list, max_length=128)

    @model_validator(mode="after")
    def ascending_currents(self):
        if any(b.current <= a.current for a, b in zip(self.points, self.points[1:])):
            raise ValueError("Sắp điểm đặc tuyến theo dòng tăng dần, mỗi dòng chỉ xuất hiện một lần.")
        return self


class Fault(Model):
    location: Label = ""
    current: Positive | None = None
    current_unit: CurrentUnit = "A"
    source: Reference = ""


class Study(Model):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
    basis: Literal["synthetic", "project"]
    circuit: Label = ""
    fault_basis: Literal["same-series-current", "unknown"] = "unknown"
    downstream: Curve
    upstream: Curve
    faults: list[Fault] = Field(max_length=64)
    required_margin: Annotated[float, Field(ge=0, le=1e12, allow_inf_nan=False)] | None = None
    margin_unit: TimeUnit = "s"
    margin_source: Reference = ""


class Calculate(AtRevision):
    study: Study


class ListStudies(Model):
    offset: Annotated[int, Field(ge=0, le=1_000_000)] = 0


class GetStudy(Model):
    receipt_id: Digest


METHODS = {"calculate_design_protection": Calculate, "save_design_protection": Calculate,
           "list_design_protection": ListStudies, "get_design_protection": GetStudy}
READS = {"calculate_design_protection", "list_design_protection", "get_design_protection"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS design_protection_receipt (
    project_id TEXT NOT NULL,
    receipt_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    record_json TEXT NOT NULL,
    PRIMARY KEY(project_id,receipt_id)
);
"""


def seconds(value, unit):
    return value / 1000 if unit == "ms" else value


def amperes(value, unit):
    return value * 1000 if unit == "kA" else value


def envelope(curve, current):
    grid = [amperes(p.current, curve.current_unit) for p in curve.points]
    index = bisect_left(grid, current)
    if index < len(grid) and math.isclose(current, grid[index], rel_tol=1e-12):
        a = b = curve.points[index]
        fraction = 0.0
    elif index and math.isclose(current, grid[index-1], rel_tol=1e-12):
        a = b = curve.points[index-1]
        fraction = 0.0
    elif index == 0 or index == len(grid) or curve.interpolation != "log-log":
        return None
    else:
        a, b = curve.points[index-1:index+1]
        lower, upper = grid[index-1:index+1]
        # Use log1p for adjacent tabulated currents; differences of logs avoid overflow over wide spans.
        if upper - lower <= lower:
            fraction = math.log1p((current - lower) / lower) / math.log1p((upper - lower) / lower)
        else:
            fraction = (math.log(current) - math.log(lower)) / (math.log(upper) - math.log(lower))
    if None in (a.earliest, a.latest, b.earliest, b.latest):
        return None
    return [seconds(math.exp((1-fraction)*math.log(first) + fraction*math.log(last)), curve.time_unit)
            if a is not b else seconds(first, curve.time_unit)
            for first, last in ((a.earliest, b.earliest), (a.latest, b.latest))]


def compare(study):
    margin = seconds(study.required_margin, study.margin_unit) if study.required_margin is not None else None
    missing = []
    if not study.circuit or study.fault_basis != "same-series-current":
        missing.append("Cần nhận dạng mạch và xác nhận cùng dòng qua hai thiết bị mắc nối tiếp.")
    if study.upstream.device and study.upstream.device.casefold() == study.downstream.device.casefold():
        missing.append("Cần hai thiết bị riêng biệt trên đường sự cố.")
    if margin is None or not study.margin_source:
        missing.append("Cần khoảng thời gian phối hợp yêu cầu và nguồn của giới hạn.")
    for curve, role, kind in [(study.downstream, "hạ lưu", "total-clearing"), (study.upstream, "thượng lưu", "initial-operation")]:
        if not curve.device or not curve.source or not curve.edition:
            missing.append(f"Cần mã thiết bị, nguồn và phiên bản đặc tuyến {role}.")
        if curve.characteristic != kind:
            missing.append(f"Cần đặc tuyến {'cắt hoàn toàn' if role == 'hạ lưu' else 'bắt đầu tác động'} của thiết bị {role}.")
    rows = []
    if not study.faults:
        missing.append("Cần ít nhất một vị trí và dòng sự cố có nguồn.")
    for fault in study.faults:
        problems = list(missing)
        current = amperes(fault.current, fault.current_unit) if fault.current is not None else None
        if current is None or not fault.location or not fault.source:
            problems.append("Thiếu vị trí, dòng sự cố hoặc nguồn tính dòng.")
        downstream = envelope(study.downstream, current) if current is not None else None
        upstream = envelope(study.upstream, current) if current is not None else None
        for band, label in [(downstream, "hạ lưu"), (upstream, "thượng lưu")]:
            if band is None:
                problems.append(f"Thiếu dải thời gian {label} tại dòng đã nhập.")
        low = high = None
        status = "insufficient"
        if not problems:
            low, high = upstream[0] - downstream[1], upstream[1] - downstream[0]
            if low >= margin or math.isclose(low, margin, rel_tol=1e-12):
                status = "pass"
            elif high < margin and not math.isclose(high, margin, rel_tol=1e-12):
                status = "fail"
            else:
                status = "uncertain"
        rows.append({"location": fault.location, "currentA": current, "downstreamS": downstream, "upstreamS": upstream,
                     "minimumMarginS": low, "maximumMarginS": high, "status": status, "missing": problems})
    statuses = {r["status"] for r in rows}
    overall = next((status for status in ("fail", "insufficient", "uncertain") if status in statuses),
                   "pass" if rows else "insufficient")
    return {"status": overall, "requiredMarginS": margin, "rows": rows, "missing": missing,
            "scope": "Kết quả áp dụng cho các dòng sự cố đã nhập trên mạch nối tiếp và các dải đặc tuyến có nguồn."}


def json_numbers(value):
    # JSON consumers such as Chromium emit 1 instead of 1.0. Hash the shared representation.
    if type(value) is float and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [json_numbers(x) for x in value]
    if isinstance(value, dict):
        return {key: json_numbers(item) for key, item in value.items()}
    return value


def dispatch(conn, project, method, params, saved):
    if method == "list_design_protection":
        rows = conn.execute("SELECT receipt_id,title,revision,created_at FROM design_protection_receipt WHERE project_id=? "
                            "ORDER BY created_at DESC,receipt_id DESC LIMIT 25 OFFSET ?", (project, params.offset)).fetchall()
        return [{"receiptId": r[0], "title": r[1], "revision": r[2], "createdAt": r[3]} for r in rows]
    if method == "get_design_protection":
        row = conn.execute("SELECT record_json FROM design_protection_receipt WHERE project_id=? AND receipt_id=?",
                           (project, params.receipt_id)).fetchone()
        if row is None:
            raise DesignError("unknown_receipt", "Không tìm thấy biên nhận bảo vệ trong dự án.")
        record = json.loads(row[0])
        if record["receiptId"] != params.receipt_id or canonical_digest(record["artifact"]) != params.receipt_id:
            raise DesignError("invalid_result", "Nội dung biên nhận bảo vệ không khớp SHA-256.")
        return record
    require_revision(params, saved["revision"])
    inputs = json_numbers(params.study.model_dump(by_alias=True))
    artifact = {"format": "bess-protection-study/1", "projectId": project, "revision": saved["revision"],
                "designRevision": saved["designRevision"], "cadRevision": saved["cadRevision"],
                "inputSha256": canonical_digest(inputs), "inputs": inputs, "result": json_numbers(compare(params.study))}
    record = {"receiptId": canonical_digest(artifact), "artifact": artifact}
    if method == "save_design_protection":
        conn.execute("INSERT INTO design_protection_receipt(project_id,receipt_id,revision,title,created_at,record_json) "
                     "VALUES (?,?,?,?,?,?) ON CONFLICT (project_id,receipt_id) DO NOTHING",
                     (project, record["receiptId"], saved["revision"], params.study.title, now(), json.dumps(record, allow_nan=False)))
    return record
