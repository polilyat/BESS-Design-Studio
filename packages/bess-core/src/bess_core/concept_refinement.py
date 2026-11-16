"""Apply bounded, evidence-selected CAD placement corrections to a concept."""

from math import dist
from typing import Literal

from pydantic import Field, model_validator

from .concept_design import TOLERANCE, _edges, _verify
from .models import DesignError, Fixture, Identifier, Model, Point
from .repository import validate_fixture


PASSIVE_KINDS = {"battery-bank", "lid", "panel", "rail", "tray"}
CENTER_AXES = {"battery-bank": {"x"}, "lid": {"x", "z"}, "tray": {"x", "z"}}
STATUS_RANK = {"pass": 0, "insufficient": 1, "fail": 2}


class PositionEvidence(Model):
    id: Identifier
    part_id: Identifier
    position_m: Point
    source_name: str | None = Field(default=None, max_length=200)
    source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class MeasuredPositions(Model):
    cad_corrections: list[PositionEvidence] = Field(min_length=1, max_length=12)


class Correction(Model):
    part_id: Identifier
    reference_name: str = Field(min_length=1, max_length=200)
    action: Literal["use_measured_position", "center_in_parent"] = "use_measured_position"
    evidence_id: Identifier | None = None
    axis: Literal["x", "z"] | None = None

    @model_validator(mode="after")
    def action_parameters(self):
        if self.action == "use_measured_position" and (self.evidence_id is None or self.axis is not None):
            raise ValueError("Measured position requires an evidence ID.")
        if self.action == "center_in_parent" and (self.axis is None or self.evidence_id is not None):
            raise ValueError("Centering requires an axis.")
        return self


def recheck_concept(design: Fixture, layout: dict) -> list[dict]:
    validate_fixture(design)
    parts = {part.id: part for part in design.parts}
    site = parts["concept-site"]
    zones = layout["maintenance"]
    paths = {item["partId"]: item for item in layout["installation"]}
    return _verify(design, _edges(site.position, site.size), [parts[zone["partId"]] for zone in zones], zones,
                   [paths[zone["partId"]] for zone in zones], layout.get("access"))


def _error(message):
    return DesignError("invalid_cad_correction", message)


def _position(part, parent, proposal, evidence):
    if proposal.action == "center_in_parent":
        if proposal.axis not in CENTER_AXES.get(part.kind, set()):
            raise _error("Trục căn giữa không phù hợp với kiểu chi tiết này.")
        axis = "xyz".index(proposal.axis)
        target = part.position.copy()
        target[axis] = parent.position[axis]
        return target, {}
    source = evidence.get(proposal.evidence_id)
    if source is None or source.part_id != part.id or not source.source_sha256 or not source.source_name:
        raise _error("Cần tọa độ đo đã xác nhận cho đúng chi tiết trong tệp tham chiếu.")
    return source.position_m, {"evidenceId": source.id, "sourceName": source.source_name, "sourceSha256": source.source_sha256}


def eligible_parts(design: Fixture, fixed_part_ids: frozenset[str] = frozenset()):
    excluded = {part.parent_id for part in design.parts} | {port.part_id for port in design.ports} | fixed_part_ids
    return {part.id: part for part in design.parts if part.id not in excluded and part.kind in PASSIVE_KINDS
            and part.cad and part.parent_id}


def apply_corrections(design: Fixture, layout: dict, proposals: list[Correction], evidence: list[PositionEvidence], *,
                      references: set[str], fixed_part_ids: frozenset[str] = frozenset()) -> tuple[Fixture, list[dict], list[dict]]:
    """Apply placements atomically. References are names of attached images with an observed difference."""
    targets = {item.part_id for item in proposals}
    if not 1 <= len(proposals) <= 3 or len(targets) != len(proposals):
        raise _error("Chọn từ một đến ba chi tiết khác nhau cho một lần sửa CAD.")
    if len({item.id for item in evidence}) != len(evidence):
        raise _error("Mã bằng chứng vị trí bị trùng.")
    precheck = {item["id"]: item for item in recheck_concept(design, layout)}
    candidate = design.model_copy(deep=True)
    by_id = {part.id: part for part in candidate.parts}
    eligible = eligible_parts(candidate, fixed_part_ids)
    sources = {item.id: item for item in evidence}
    audit = []
    for proposal in proposals:
        if proposal.reference_name not in references:
            raise _error("Ảnh này chưa ghi nhận khác biệt cho lần đối chiếu hiện tại.")
        part = eligible.get(proposal.part_id)
        if part is None:
            raise _error("Chỉ được dịch chi tiết CAD con không có đầu nối hoặc STEP cố định.")
        parent = by_id[part.parent_id]
        target, record = _position(part, parent, proposal, sources)
        if dist(part.position, target) <= TOLERANCE or dist(part.position, target) > min(0.25, min(parent.size) / 2):
            raise _error("Chi tiết đã ở đúng vị trí hoặc yêu cầu vượt giới hạn dịch chuyển của cụm cha.")
        low, high = _edges(target, part.size)
        parent_low, parent_high = _edges(parent.position, parent.size)
        if any(a < b - TOLERANCE or c > d + TOLERANCE for a, b, c, d in zip(low, parent_low, high, parent_high)):
            raise _error("Vị trí sửa làm chi tiết vượt khỏi bao của cụm cha.")
        audit.append({"partId": part.id, "referenceName": proposal.reference_name, "action": proposal.action,
                      "beforePositionM": part.position, "afterPositionM": target.copy(), **record})
        part.position = target.copy()

    checked = recheck_concept(candidate, layout)
    for result in checked:
        if result["id"] not in {"data.specification", "concept.ratings", "concept.pccc"}:
            old = precheck[result["id"]]
            affected = set(result["partIds"])
            if (STATUS_RANK[result["status"]] > STATUS_RANK[old["status"]]
                    or (result["status"] != "pass" and (affected & targets or affected - set(old["partIds"])))):
                raise DesignError("cad_correction_check_failed", "Phương án sửa làm hỏng kiểm tra CAD hoặc lắp đặt.",
                                  check=result)
    return candidate, checked, audit
