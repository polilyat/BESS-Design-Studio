"""Project declarations carried with a single workspace design revision."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .models import Model

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
BasisText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)]
StandardId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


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
