"""Project declarations carried with a single workspace design revision."""
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, StringConstraints, model_validator

from .models import Model

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
BasisText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)]
StandardId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Tolerance = Annotated[FiniteFloat, Field(ge=0)]


class StandardReference(Model):
    standard_id: StandardId
    edition: ShortText = ""
    clause: ShortText = ""
    source: BasisText = ""
    applicability: Literal["pending", "applies", "does-not-apply"] = "pending"
    applicability_note: BasisText = ""
    accountable_approver: ShortText = ""
    declaration: BasisText = ""


class DesignBasis(Model):
    source_kind: Literal["unknown", "synthetic", "declared"] = "unknown"
    site: BasisText = ""
    system_kind: ShortText = ""
    operating_mode: BasisText = ""
    measurement_point: BasisText = ""
    owner_requirement: BasisText = ""
    owner_requirement_source: BasisText = ""
    device_configuration: BasisText = ""
    device_source: BasisText = ""
    operating_boundaries: BasisText = ""
    standards: list[StandardReference] = Field(default_factory=list, max_length=128)

    @model_validator(mode="after")
    def distinct_references(self):
        references = {(row.standard_id.casefold(), row.edition.casefold(), row.clause.casefold()) for row in self.standards}
        if len(references) != len(self.standards):
            raise ValueError("Trùng mã tiêu chuẩn, ấn bản và điều khoản")
        return self

    def calculation_conditions(self):
        values = (self.site, self.system_kind, self.operating_mode, self.measurement_point,
                  self.device_configuration, self.device_source, self.operating_boundaries)
        return values if any(values) else None


class OemBasis(Model):
    required: bool = False
    document_id: ShortText = ""
    edition: ShortText = ""
    source_locator: BasisText = ""
    use_permission: BasisText = ""
    operating_conditions: BasisText = ""
    measurement_boundary: BasisText = ""
    measurement_source: BasisText = ""
    instrumentation: BasisText = ""
    measurement_units: ShortText = ""
    tolerance_source: BasisText = ""
    max_tmax_error_k: Tolerance | None = None
    max_spread_error_k: Tolerance | None = None
    independent_reviewer: ShortText = ""

    def qualification(self, synthetic):
        if not self.required:
            return {"status": "not-required", "reasons": []}
        missing = [
            label for value, label in (
                (self.document_id, "mã tài liệu"), (self.edition, "ấn bản"),
                (self.source_locator, "vị trí tra cứu"), (self.use_permission, "căn cứ quyền sử dụng"),
                (self.operating_conditions, "điều kiện vận hành"), (self.measurement_boundary, "ranh giới đo"),
                (self.measurement_source, "nguồn số đo"), (self.instrumentation, "thiết bị đo và hiệu chuẩn"),
                (self.measurement_units, "đơn vị nguồn và quy đổi"), (self.tolerance_source, "căn cứ dung sai chốt trước"),
                (self.independent_reviewer, "người kiểm độc lập"),
            ) if not value
        ]
        if self.max_tmax_error_k is None:
            missing.append("dung sai Tmax")
        if self.max_spread_error_k is None:
            missing.append("dung sai ΔT")
        reasons = ["Đối chiếu OEM · thiếu khai báo: " + ", ".join(missing) + "."] if missing else []
        if synthetic:
            reasons.append("Đối chiếu OEM · cần số đo phù hợp với ca tính. Dữ liệu đang dùng là dữ liệu mẫu.")
        if reasons:
            return {"status": "insufficient", "reasons": reasons}
        return {"status": "unverified", "reasons": [
            "Đối chiếu OEM · cần kết quả so với số đo và biên bản xác nhận độc lập trên phiên bản này."
        ]}
