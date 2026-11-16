"""Map verified OEM drawing rows to a Studio fixture; drawing extraction is separate."""

from collections import Counter
from collections.abc import Sequence
from hashlib import sha256
from itertools import chain
from math import isfinite
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import Field, StringConstraints

from .cad_geometry import MAX_COORDINATE_MM, MM_PER_M, bounds, clash, part_shape
from .chat_media import Attachment
from .checks import PE_DOMAINS, POLARITIES, evaluate
from .models import Cable, Connection, DesignError, Fixture, Identifier, Model, Part, Port, Route
from .repository import validate_fixture


Label = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=r"\S")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
POWER_DOMAINS = {"ac", "dc", "battery-series"}
COOLANT_DOMAIN = "coolant"
CLASH_LIMIT_M3 = 1e-12
FIT_TOLERANCE_M = 1e-6
MAX_COORDINATE_M = MAX_COORDINATE_MM / MM_PER_M
MAX_CLASH_CANDIDATES = 3000
T = TypeVar("T")


class Locator(Model):
    page: int = Field(ge=1, le=5000)
    locator: Label
    method: Literal["ocr"] | None = Field(default=None, exclude_if=lambda value: value is None)


class OemDocument(Model):
    name: Label
    sha256: Digest
    model: Label
    hardware_revision: Label
    drawing_number: Label
    locator: Locator


class EvidenceRow(Model, Generic[T]):
    item: T
    evidence: Locator


class Assembly(Model):
    document: OemDocument
    parts: list[EvidenceRow[Part]] = Field(min_length=1, max_length=500)
    ports: list[EvidenceRow[Port]] = Field(min_length=1, max_length=3000)


class Electrical(Model):
    document: OemDocument
    wires: list[EvidenceRow[Connection]] = Field(min_length=1, max_length=4000)
    protective_earth_ports: list[EvidenceRow[Identifier]] = Field(min_length=1, max_length=1000)
    cable: EvidenceRow[Cable]
    routes: list[EvidenceRow[Route]] = Field(default_factory=list, max_length=1000)


class Cooling(Model):
    document: OemDocument
    links: list[EvidenceRow[Connection]] = Field(min_length=1, max_length=1000)


class OemBundle(Model):
    model: Label
    hardware_revision: Label
    assembly: Assembly
    electrical: Electrical
    cooling: Cooling

    def sections(self) -> tuple[tuple[str, Assembly | Electrical | Cooling], ...]:
        return (("assembly", self.assembly), ("electrical", self.electrical), ("cooling", self.cooling))


def _require_source(bundle: OemBundle, attachments: Sequence[Attachment], model: str, revision: str) -> None:
    if not model or not revision or model != model.strip() or revision != revision.strip():
        raise DesignError("oem_identity_required", "Cần khai báo mã OEM và revision phần cứng chính xác của dự án.")
    if (bundle.model, bundle.hardware_revision) != (model, revision):
        raise DesignError("oem_revision_mismatch", f"Bộ ánh xạ không khớp mã {model}, revision phần cứng {revision}.")
    names = Counter(att.name for att in attachments)
    received = {att.name: att for att in attachments if names[att.name] == 1}
    known: set[str] = set()
    for kind, section in bundle.sections():
        document = section.document
        if (document.model, document.hardware_revision) != (model, revision):
            raise DesignError("oem_revision_mismatch",
                              f"Bản vẽ {kind} ({document.drawing_number}) không khớp mã {model}, revision {revision}.")
        if document.sha256 in known:
            raise DesignError("oem_source_duplicate", f"Bản vẽ {kind} dùng lại nội dung của tài liệu OEM khác.")
        known.add(document.sha256)
        original = received.get(document.name)
        if original is None:
            raise DesignError("oem_source_missing", f"Thiếu bản gốc duy nhất cho bản vẽ {kind}: {document.name}.")
        if sha256(original.data).hexdigest() != document.sha256:
            raise DesignError("oem_source_digest_mismatch", f"Tệp {document.name} không khớp SHA-256 của bản ánh xạ.")


def _check_topology(fixture: Fixture, bundle: OemBundle) -> None:
    ports = {port.id: port for port in fixture.ports}
    electrical = [row.item for row in bundle.electrical.wires]
    cooling = [row.item for row in bundle.cooling.links]
    connected: Counter[str] = Counter()
    for connection, is_cooling in chain(((wire, False) for wire in electrical), ((link, True) for link in cooling)):
        start = ports.get(connection.from_port_id) if connection.from_port_id is not None else None
        end = ports.get(connection.to_port_id) if connection.to_port_id is not None else None
        if start is None or end is None or start.id == end.id:
            raise DesignError("oem_connection_invalid", f"Kết nối {connection.id} có cổng thiếu, lạ hoặc trùng.")
        if (is_cooling != (connection.domain == COOLANT_DOMAIN) or
                not connection.domain.strip() or not start.domain == end.domain == connection.domain):
            raise DesignError("oem_connection_domain", f"Kết nối {connection.id} không khớp miền của hai cổng.")
        if is_cooling and (start.polarity, end.polarity) != ("outlet", "inlet"):
            raise DesignError("oem_cooling_direction", f"Đường làm mát {connection.id} phải nối cổng ra tới cổng vào.")
        # The OEM importer reserves this domain for an explicit inter-device series jumper.
        # Same-polarity feeders and branches use the ordinary `dc` domain.
        if connection.domain == "battery-series" and (start.part_id == end.part_id or
                                                       {start.polarity, end.polarity} != POLARITIES):
            raise DesignError("oem_electrical_check", f"Dây nối tiếp {connection.id} phải nối hai cực khác dấu của hai thiết bị.")
        connected.update((start.id, end.id))

    pe_parts = {part.id for part in fixture.parts if part.kind == "protective-earth-reference"}
    pe_ports = {port.id for port in fixture.ports if port.domain in PE_DOMAINS}
    pe_references = {port_id for port_id in pe_ports if ports[port_id].part_id in pe_parts}
    required_earth = {row.item for row in bundle.electrical.protective_earth_ports}
    if len(required_earth) != len(bundle.electrical.protective_earth_ports):
        raise DesignError("oem_pe_evidence", "Danh sách cổng PE trong sơ đồ điện có dòng trùng.")
    if not pe_references or not required_earth:
        raise DesignError("oem_pe_evidence", "Thiếu điểm tiếp địa tham chiếu hoặc danh sách cổng bắt buộc nối PE.")
    if required_earth != pe_ports - pe_references:
        mismatched = sorted(required_earth ^ (pe_ports - pe_references))
        raise DesignError("oem_pe_evidence", f"Danh sách PE không khớp bản vẽ lắp ở cổng {mismatched[0]}.")

    for port in fixture.ports:
        if not port.domain.strip() or not port.polarity.strip() or not port.label.strip():
            raise DesignError("oem_port_unclassified", f"Thiếu nhãn, miền hoặc vai trò của cổng {port.id}.")
        if port.domain in PE_DOMAINS and port.polarity in POLARITIES:
            raise DesignError("oem_pe_evidence", f"Cổng PE {port.id} bị đánh dấu là cực điện nguồn.")
        if port.id in required_earth and not port.required:
            raise DesignError("oem_pe_evidence", f"Cổng PE {port.id} phải được khai báo là bắt buộc.")
        if port.domain in {"dc", "battery-series"} and port.polarity not in POLARITIES:
            raise DesignError("oem_electrical_check", f"Chưa xác định được cực tính của cổng DC {port.id}.")
        if port.domain == COOLANT_DOMAIN and connected[port.id] != 1:
            raise DesignError("oem_cooling_coverage", f"Cổng làm mát {port.id} phải có đúng một đường ống trong sơ đồ.")
        if (port.required or port.domain in POWER_DOMAINS or port.polarity in POLARITIES) and not connected[port.id]:
            raise DesignError("oem_open_port", f"Cổng {port.id} chưa có kết nối trong sơ đồ OEM.")
    if not any(wire.domain in POWER_DOMAINS for wire in electrical):
        raise DesignError("oem_electrical_check", "Sơ đồ điện chưa ánh xạ đường điện nguồn.")
    wired = {wire.id for wire in electrical}
    route_ids: set[str] = set()
    for route in fixture.routes:
        if route.connection_id not in wired or route.connection_id in route_ids:
            raise DesignError("oem_electrical_route", f"Tuyến {route.id} không khớp duy nhất với một dây trong sơ đồ điện.")
        if any(abs(coordinate) > MAX_COORDINATE_M for point in route.points for coordinate in point):
            raise DesignError("oem_electrical_route", f"Tuyến {route.id} vượt miền tọa độ CAD của Studio.")
        route_ids.add(route.connection_id)

    result = evaluate(fixture, "oem-preflight", 0)
    if result.issues:
        issue = result.issues[0]
        entity = issue.entity_id if not issue.port_id else f"{issue.entity_id}/{issue.port_id}"
        raise DesignError("oem_electrical_check", f"{issue.rule_id} · {entity}: {issue.message}")


def _check_geometry(fixture: Fixture) -> tuple[int, int]:
    parent_ids = {part.parent_id for part in fixture.parts}
    solids = {}
    for part in fixture.parts:
        if any(abs(value) + size / 2 > MAX_COORDINATE_M for value, size in zip(part.position, part.size, strict=True)):
            raise DesignError("oem_cad_invalid", f"Chi tiết {part.id} vượt miền tọa độ CAD của Studio.")
        if part.cad is None:
            if part.id in parent_ids or part.kind == "protective-earth-reference":
                continue  # Assembly groups and electrical reference nodes have no physical volume.
            raise DesignError("oem_cad_missing", f"Bản vẽ lắp thiếu hình học CAD của chi tiết {part.id}.")
        if not part.cad.material.strip() or not part.cad.source.strip():
            raise DesignError("oem_cad_missing", f"Bản vẽ lắp thiếu vật liệu hoặc nguồn của chi tiết {part.id}.")
        try:
            shape = part_shape(part)
            low, high = bounds(shape)
        except ValueError as exc:
            raise DesignError("oem_cad_invalid", f"Không dựng được khối CAD hợp lệ của chi tiết {part.id}.") from exc
        if any(abs(hi - lo - size) > FIT_TOLERANCE_M for lo, hi, size in zip(low, high, part.size, strict=True)):
            raise DesignError("oem_cad_dimension", f"Kích thước CAD không khớp bản vẽ lắp ở chi tiết {part.id}.")
        solids[part.id] = shape, low, high
    if len(solids) < 2:
        raise DesignError("oem_cad_missing", "Cần ít nhất hai chi tiết vật lý để kiểm va chạm cụm lắp.")
    for port in fixture.ports:
        if any(abs(coordinate) > MAX_COORDINATE_M for coordinate in port.position):
            raise DesignError("oem_port_position", f"Cổng {port.id} vượt miền tọa độ CAD của Studio.")
        solid = solids.get(port.part_id)
        if solid is None:
            continue
        _, low, high = solid
        if any(point < lo - FIT_TOLERANCE_M or point > hi + FIT_TOLERANCE_M
               for point, lo, hi in zip(port.position, low, high, strict=True)):
            raise DesignError("oem_port_position", f"Cổng {port.id} nằm ngoài bao CAD của chi tiết {port.part_id}.")

    pending: list[str] = []
    tested = 0
    for right in sorted(solids, key=lambda identifier: solids[identifier][1][0]):
        shape, low, high = solids[right]
        pending = [left for left in pending if solids[left][2][0] > low[0]]
        for left in pending:
            shape_left, low_left, high_left = solids[left]
            if any(min(a, b) <= max(c, d) for a, b, c, d in zip(high, high_left, low, low_left, strict=True)):
                continue
            tested += 1
            if tested > MAX_CLASH_CANDIDATES:
                raise DesignError("oem_cad_unresolved", "Số cặp CAD giao bao vượt giới hạn kiểm tra tự động.")
            try:
                _, intersection = clash(shape_left, shape)
            except ValueError as exc:
                raise DesignError("oem_cad_unresolved", f"Không tính được giao khối giữa {left} và {right}.") from exc
            if not isfinite(intersection):
                raise DesignError("oem_cad_unresolved", f"Giao khối giữa {left} và {right} không hữu hạn.")
            if intersection > CLASH_LIMIT_M3:
                raise DesignError("oem_cad_clash", f"Hai chi tiết {left} và {right} giao thể tích ({intersection:.3g} m³).")
        pending.append(right)
    return len(solids), tested


def map_oem_bundle(bundle: OemBundle, attachments: Sequence[Attachment], *, model: str, hardware_revision: str,
                   title: str, study_id: str) -> tuple[Fixture, dict]:
    """Validate a revision-pinned bundle. The caller must first verify the rows against their source drawings."""
    _require_source(bundle, attachments, model, hardware_revision)
    fixture = Fixture(studyId=study_id, title=title, parts=[row.item for row in bundle.assembly.parts],
                      ports=[row.item for row in bundle.assembly.ports],
                      connections=[row.item for row in (*bundle.electrical.wires, *bundle.cooling.links)],
                      routes=[row.item for row in bundle.electrical.routes], cable=bundle.electrical.cable.item)
    try:
        validate_fixture(fixture)
    except ValueError as exc:
        raise DesignError("oem_fixture_invalid", f"Ánh xạ OEM không hợp lệ: {exc}.") from None
    _check_topology(fixture, bundle)
    solids, candidates = _check_geometry(fixture)
    def row_proof(row):
        return {**row.evidence.model_dump(by_alias=True), "id": getattr(row.item, "id", row.item if isinstance(row.item, str) else "cable")}

    evidence = {"model": model, "hardwareRevision": hardware_revision,
                "documents": {key: section.document.model_dump(by_alias=True) for key, section in bundle.sections()},
                "rowEvidence": {key: [row_proof(row) for row in rows]
                                for key, rows in (("parts", bundle.assembly.parts), ("ports", bundle.assembly.ports),
                                                  ("wires", bundle.electrical.wires), ("links", bundle.cooling.links),
                                                  ("protectiveEarthPorts", bundle.electrical.protective_earth_ports),
                                                  ("routes", bundle.electrical.routes),
                                                  ("cable", [bundle.electrical.cable]))},
                "topology": {"portCount": len(fixture.ports), "wireCount": len(bundle.electrical.wires),
                             "coolingLinkCount": len(bundle.cooling.links),
                             "protectiveEarthPortCount": len(bundle.electrical.protective_earth_ports),
                             "unroutedElectricalWires": sorted({row.item.id for row in bundle.electrical.wires} -
                                                               {route.connection_id for route in fixture.routes})},
                "geometry": {"solidCount": solids, "overlapCandidates": candidates,
                             "scope": "static-oem-rows", "collisionVolumeToleranceM3": CLASH_LIMIT_M3}}
    return fixture, evidence
