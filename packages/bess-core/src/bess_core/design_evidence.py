"""Validate project replay datasets and their source-document locators."""
from datetime import datetime, timedelta, timezone
import re
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, FiniteFloat, StringConstraints, field_validator, model_validator

from .design_workspace import Key
from .models import DesignError, Model


Revision = Annotated[int, Field(ge=0)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
DocText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24000)]
Reference = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")]
VersionId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}:[A-Za-z0-9_.-]{1,80}$")]
Quality = Literal["good", "suspect", "missing"]
Unit = Literal["°C", "K", "A", "V", "W", "kW", "%", "rpm"]


class TwinRead(Model):
    replay_id: Reference | None = None


class Reading(Model):
    value: FiniteFloat | None
    quality: Quality

    @model_validator(mode="after")
    def value_matches_quality(self):
        if (self.quality == "missing") != (self.value is None):
            raise ValueError("Mẫu thiếu phải có giá trị null; mẫu khác cần có số đo hữu hạn.")
        return self


def normalized_stamp(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value):
        raise ValueError("Thời điểm cần ngày, giờ và múi giờ ISO 8601.")
    try:
        utc = datetime.fromisoformat(value).astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("Thời điểm UTC phải thuộc các năm 0001 đến 9999.") from exc
    return utc.isoformat().replace("+00:00", "Z")


Stamp = Annotated[Key, AfterValidator(normalized_stamp)]


class TwinFrame(Model):
    timestamp: Stamp
    source_locator: Text | None = None
    measurements: dict[Key, Reading] = Field(max_length=128)
    simulation: dict[Key, Reading] = Field(default_factory=dict, max_length=128)


class TwinSampleExport(Model):
    expected_revision: Revision
    replay_id: Reference
    replay_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    asset_id: Key
    timestamp: Stamp


class Binding(Model):
    asset_id: Key
    sensor_id: Key
    unit: Unit


class Replay(Model):
    id: Reference
    label: Text
    source_kind: Literal["recorded", "synthetic"]
    measurement_source: Text
    source_version_id: VersionId | None = None
    simulation_source: Text | None = None
    boundary: Text
    supersedes: Reference | None = None
    bindings: list[Binding] = Field(min_length=1, max_length=128)
    frames: list[TwinFrame] = Field(min_length=1, max_length=1024)

    @model_validator(mode="after")
    def references(self):
        sensors = {item.sensor_id for item in self.bindings}
        if len(sensors) != len(self.bindings) or len({item.asset_id for item in self.bindings}) != len(self.bindings):
            raise ValueError("Mỗi cảm biến và đối tượng cần định danh riêng trong bộ replay.")
        stamps = [datetime.fromisoformat(frame.timestamp) for frame in self.frames]
        if any(left >= right for left, right in zip(stamps, stamps[1:])):
            raise ValueError("Thời điểm replay phải duy nhất và tăng dần.")
        assets = {item.asset_id for item in self.bindings}
        for frame in self.frames:
            if not frame.measurements.keys() <= sensors or not frame.simulation.keys() <= assets:
                raise ValueError("Mẫu có cảm biến hoặc đối tượng không nằm trong ánh xạ.")
            if frame.simulation and not self.simulation_source:
                raise ValueError("Cần nguồn khai báo cho mẫu so sánh mô phỏng.")
        return self


class TwinImport(Replay):
    bound_project_id: Key
    design_revision: Revision
    cad_revision: Revision
    expected_revision: Revision


class SourceLookUp(Model):
    asset_ids: list[Key] = Field(default_factory=list, max_length=32)
    include_historical: bool = False


class SourceOpen(Model):
    version_id: VersionId
    export: bool = False


class SourceVersion(Model):
    document_id: Reference
    source_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    edition_key: Reference
    edition: Text
    title: Text
    publisher: Text
    locator: Text
    scope: Text
    license: Text
    effective_date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    replaces_version_id: VersionId | None = None
    status: Literal["active", "withdrawn"] = "active"
    access: Literal["project", "engineering"] = "project"
    export_allowed: bool = False
    asset_ids: list[Key] = Field(default_factory=list, max_length=128)
    excerpt: DocText | None = None

    @field_validator("effective_date")
    @classmethod
    def calendar_date(cls, value):
        return datetime.fromisoformat(value).date().isoformat()

    @model_validator(mode="after")
    def excerpt_required(self):
        if self.status == "active" and self.excerpt is None:
            raise ValueError("Cần đoạn trích có quyền sử dụng cho phiên bản đang áp dụng.")
        if self.status == "withdrawn" and not self.replaces_version_id:
            raise ValueError("Chọn phiên bản nguồn cần thu hồi.")
        return self


class SourceSave(SourceVersion):
    expected_revision: Revision


def object_ids(design):
    return {item["id"]
            for items in (design["cells"], design["routes"], design["equipment"],
                          [port for item in design["equipment"] for port in item["ports"]],
                          (design.get("cadModel") or {}).get("instances", []))
            for item in items}


def require_objects(ids, workspace):
    if missing := sorted(set(ids) - object_ids(workspace["design"])):
        raise DesignError("unknown_evidence_object", "Đối tượng chưa có trong thiết kế hiện tại: " + ", ".join(missing))


def result_study_replay(study):
    if not study:
        return None
    data = study["data"]
    origin = datetime.fromisoformat(data["timeOrigin"])
    cells = data["cellIds"]

    def readings(values, prefix=""):
        return {prefix + cell: {"value": value, "quality": "missing" if value is None else "good"}
                for cell, value in zip(cells, values, strict=True)}

    return Replay.model_validate({
        "id": "study-ab",
        "label": "Replay minh họa A/B",
        "sourceKind": "synthetic",
        "sourceVersionId": "studio-fixture-thermal:" + study["fixtureId"],
        "measurementSource": "Ca B · tín hiệu đo giả lập",
        "simulationSource": "Ca A · kết quả so sánh giả lập",
        "boundary": "Tâm cell mặt cắt Z = " + str(data["slice"]["positionMm"]) + " mm",
        "bindings": [{"assetId": cell, "sensorId": "DEMO-" + cell, "unit": "°C"} for cell in cells],
        "frames": [{"timestamp": (origin + timedelta(seconds=elapsed)).isoformat(),
                    "measurements": readings(data["thermalC"]["B"][index], "DEMO-"),
                    "simulation": readings(data["thermalC"]["A"][index])}
                   for index, elapsed in enumerate(data["frameSeconds"])],
    }).model_dump(by_alias=True) | {
        "sourceSha256": study["artifactSha256"], "runId": study["runId"],
        "designRevision": study["boundDesignRev"], "cadRevision": study["boundCadRev"],
    }
