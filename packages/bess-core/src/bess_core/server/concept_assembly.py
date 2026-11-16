"""Create a project draft from STEP components and a previously verified shell."""

from math import hypot, isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, FiniteFloat, StringConstraints, ValidationError, model_validator

from ..cad import Asset
from ..cad_geometry import bounds, load_step
from ..chat_media import AttachmentInput, STEP_MIME, decode_attachments
from ..models import CadPrimitive, Connection, DesignError, Fixture, Identifier, Model, Part, Point, Port
from ..repository import validate_fixture
from ..storage import concept_step
from . import chat, chat_attachments, concept_analysis, module_workflow
from .database import event
from .engineering import project


Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
PartId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,79}$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=180)]


class AssemblyAsset(Model):
    id: PartId
    label: ShortText
    kind: Literal["module", "fan-rotor", "component", "cell"]
    parent_id: PartId | None = None
    position_m: Point
    size_m: Point
    color: Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
    source_sha256: list[Digest] = Field(min_length=1, max_length=3)
    file: AttachmentInput


class ExplodedPart(Model):
    part_id: Identifier
    offset_m: Point
    start_at: FiniteFloat | None = Field(default=None, ge=0, lt=1)
    end_at: FiniteFloat | None = Field(default=None, gt=0, le=1)

    @model_validator(mode="after")
    def ordered(self):
        if self.start_at is not None and self.end_at is not None and self.start_at >= self.end_at:
            raise ValueError("An exploded stage must start before its end.")
        return self


class Motion(Model):
    part_id: Identifier
    kind: Literal["hinge", "spin", "slide", "explode"]
    pivot_m: Point
    axis: Point
    travel: Annotated[FiniteFloat, Field(gt=0, le=360)]
    label: ShortText
    status: Literal["pass", "fail", "unverified"]
    note: Annotated[str, StringConstraints(min_length=1, max_length=750)]
    hide_part_ids: list[Identifier] = Field(default_factory=list, max_length=32)
    exploded_parts: list[ExplodedPart] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def valid_motion(self):
        if not isclose(hypot(*self.axis), 1., abs_tol=1e-6) or (self.kind == "slide" and self.travel > 3.):
            raise ValueError("A motion requires a unit axis and a bounded travel.")
        if self.hide_part_ids and self.kind != "slide":
            raise ValueError("Only extraction may hide disconnected links.")
        if self.kind == "explode":
            if not self.exploded_parts or self.travel != 1. or any(
                not 0. < hypot(*item.offset_m) <= 3. for item in self.exploded_parts
            ):
                raise ValueError("An exploded pose requires bounded offsets and unit progress.")
        elif self.exploded_parts:
            raise ValueError("Part offsets require an exploded pose.")
        return self


class ThermalPoint(Model):
    position_m: Point
    temperature_c: FiniteFloat


class VelocitySample(Model):
    position_m: Point
    velocity_ms: Point = Field(alias="velocityMS")


class FlowField(Model):
    medium: Literal["air", "coolant"]
    samples: list[VelocitySample] = Field(min_length=1, max_length=800)


class PackTemperature(Model):
    part_id: Identifier
    min_c: FiniteFloat
    mean_c: FiniteFloat
    max_c: FiniteFloat

    @model_validator(mode="after")
    def ordered(self):
        if not self.min_c <= self.mean_c <= self.max_c:
            raise ValueError("Pack temperatures must be ordered minimum, mean, maximum.")
        return self


class ReferenceAnalysis(Model):
    type: Literal["openfoam", "simscape", "matlabThermal", "matlabControls"]
    label: ShortText
    basis: Annotated[str, StringConstraints(min_length=1, max_length=1200)]
    evidence_sha256: Digest
    part_id: Identifier | None = None
    receipt: concept_analysis.Receipt
    field_samples: list[ThermalPoint] | None = Field(default=None, max_length=800)
    flow_fields: list[FlowField] | None = Field(default=None, max_length=2)
    pack_temperatures: list[PackTemperature] | None = Field(default=None, max_length=32)


class SchematicPart(Model):
    id: PartId
    label: ShortText
    kind: Literal["electrical-device", "pcs", "protective-earth-reference"]


class AssemblyEvidence(Model):
    schematic_parts: list[SchematicPart] = Field(default_factory=list, max_length=40)
    ports: list[Port] = Field(max_length=300)
    connections: list[Connection] = Field(max_length=300)
    analyses: list[ReferenceAnalysis] = Field(max_length=12)


class AssemblyImport(module_workflow.ConceptScope):
    replace_part_ids: list[Identifier] = Field(min_length=1, max_length=32)
    originals: list[AttachmentInput] = Field(min_length=1, max_length=3)
    assets: list[AssemblyAsset] = Field(min_length=1, max_length=32)
    motions: list[Motion] = Field(min_length=1, max_length=32)
    motion_report: AttachmentInput
    evidence: AttachmentInput | None = None
    plinth_relief: tuple[Identifier, Point, Point] | None = Field(default=None, strict=False)
    door_relief: tuple[Identifier, Annotated[FiniteFloat, Field(gt=0, le=0.01)]] | None = Field(
        default=None, strict=False
    )


def check(id_, label, status, detail, part_ids=()):
    return {"id": id_, "label": label, "status": status, "detail": detail, "partIds": list(part_ids)}


def validate_analysis_links(design, motions, evidence):
    parts = {part.id: part for part in design.parts}
    allowed = {"hinge": "enclosure-door", "spin": "fan-rotor", "slide": "module", "explode": "module"}

    def belongs_to(child_id, subject):
        part = parts.get(child_id)
        while part and part.parent_id:
            if part.parent_id == subject:
                return True
            part = parts[part.parent_id]
        return False

    motion_ids = {(motion.part_id, motion.kind) for motion in motions}
    if len(motion_ids) != len(motions):
        raise DesignError("invalid_cad_asset", "Cơ cấu chuyển động bị lặp.")
    for motion in motions:
        subject = parts.get(motion.part_id)
        if not subject or subject.kind != allowed[motion.kind]:
            raise DesignError("invalid_cad_asset", "Cơ cấu chuyển động không khớp loại cụm STEP hoặc cửa.")
        hidden = set(motion.hide_part_ids)
        if any(id_ not in parts or parts[id_].kind != "component" or not parts[id_].cad
               or belongs_to(id_, motion.part_id) for id_ in hidden):
            raise DesignError("invalid_cad_asset", "Chi tiết tạm ẩn phải là cụm riêng nằm ngoài pack đang rút.")
        moved = {item.part_id for item in motion.exploded_parts}
        if len(moved) != len(motion.exploded_parts) or any(not belongs_to(id_, motion.part_id) for id_ in moved):
            raise DesignError("invalid_cad_asset", "Chi tiết tháo phải thuộc pack đang mở.")
    if evidence:
        for analysis in evidence.analyses:
            temperatures = [item.part_id for item in analysis.pack_temperatures or ()]
            media = [item.medium for item in analysis.flow_fields or ()]
            if ((analysis.part_id is not None and analysis.part_id not in parts)
                    or len(set(temperatures)) != len(temperatures) or len(set(media)) != len(media)
                    or any(id_ not in parts or parts[id_].kind != "module" for id_ in temperatures)):
                raise DesignError("invalid_cad_asset", "Kết quả mô hình tham chiếu sai pack hoặc lặp miền dòng chảy.")


def measured_assets(body):
    files = decode_attachments([*body.originals, body.motion_report, *(item.file for item in body.assets),
                                *([body.evidence] if body.evidence else [])])
    originals = files[:len(body.originals)]
    report = files[len(body.originals)]
    assets = files[len(body.originals) + 1:len(body.originals) + 1 + len(body.assets)]
    evidence = None
    if body.evidence:
        try:
            if files[-1].mime != "application/json":
                raise ValueError("JSON required")
            evidence = AssemblyEvidence.model_validate_json(files[-1].data)
        except (ValueError, ValidationError):
            raise DesignError("invalid_cad_asset", "Hồ sơ đấu nối và mô phỏng phải theo schema JSON của Studio.") from None
    if report.mime not in {"text/plain", "application/json"} or any(
        item.mime != STEP_MIME for item in [*originals, *assets]
    ):
        raise DesignError("invalid_cad_asset", "Cụm lắp yêu cầu tệp STEP và biên bản chuyển động dạng văn bản.")
    known = {file.metadata()["sha256"] for file in originals}
    if len(known) != len(originals) or len({item.id for item in body.assets}) != len(body.assets):
        raise DesignError("invalid_cad_asset", "Tệp nguồn hoặc mã cụm STEP bị trùng.")

    result = {}
    with TemporaryDirectory(prefix="studio-assembly-") as directory:
        path = Path(directory) / "assembly.step"
        for item, file in zip(body.assets, assets, strict=True):
            if not set(item.source_sha256) <= known:
                raise DesignError("invalid_cad_asset", "Cụm STEP thiếu tệp nguồn tương ứng.", partId=item.id)
            path.write_bytes(file.data)
            try:
                low, high = bounds(load_step(path, item.position_m))
            except ValueError as exc:
                raise DesignError("invalid_cad_asset", f"Không thể đọc {file.name}: {exc}", partId=item.id) from exc
            if any(not isclose(hi - lo, size, abs_tol=0.00005) for lo, hi, size in zip(low, high, item.size_m)):
                raise DesignError("invalid_cad_asset", "Kích thước STEP không khớp vị trí khai báo.", partId=item.id)
            result[item.id] = Asset(item.id, file.name, file.metadata()["sha256"], 0.0, False, file.data)
    return [*originals, report, *([files[-1]] if evidence else [])], result, evidence


def publish(conn, project_id, user, body):
    parts_files, assets, evidence = measured_assets(body)
    module_workflow.module_project(conn, project_id, lock=True)
    repo = project(project_id).repository
    with repo.path.in_transaction(conn, write=True) as technical:
        revision = technical.execute("SELECT head_id FROM study WHERE id=?", (repo.study_id,)).fetchone()[0]
    source = module_workflow.latest(conn, project_id, lock=True)
    if (revision != body.expected_revision_id or not source or source["id"] != body.workflow_id
            or source["draft_hash"] != body.draft_hash or source["requirements"].get("layout") != "concept"):
        raise DesignError("workflow_conflict", "Bản vỏ đang mở đã thay đổi. Tải lại trước khi ghép cụm STEP.")
    if conn.execute("SELECT 1 FROM runs WHERE project_id=%s AND status=ANY(%s)",
                    (project_id, list(chat.ACTIVE))).fetchone():
        raise DesignError("run_active", "Dự án đang xử lý một tác vụ.")

    previous = source["manifest"]
    design = Fixture.model_validate(previous["design"])
    old_review = previous["review"]
    prior_assets = concept_step.assets_for(conn, source)
    imported = {row["partId"] for row in old_review.get("oemStepAssets", []) if row.get("basis") == "STEP assembly"}
    removed = set(body.replace_part_ids)
    by_id = {item.id: item for item in design.parts}
    if (len(removed) != len(body.replace_part_ids) or not removed <= by_id.keys()
            or any(by_id[id_].kind != "module" and id_ not in imported for id_ in removed)
            or not evidence and removed.intersection(port.part_id for port in design.ports)
            or set(assets).intersection(by_id.keys() - removed)):
        raise DesignError("invalid_cad_asset", "Chỉ được thay bao module hoặc cụm STEP đã nhập trước đó.")
    design.parts = [item for item in design.parts if item.id not in removed]
    if body.plinth_relief:
        id_, center, size = body.plinth_relief
        plinth = by_id.get(id_)
        if not plinth or plinth.kind != "enclosure-plinth" or not plinth.cad or not all(
            0 < length < outer and abs(origin - middle) < outer / 2
            for origin, middle, length, outer in zip(center, plinth.position, size, plinth.size)
        ):
            raise DesignError("invalid_cad_asset", "Hốc đế không khớp bao đế hiện tại.")
        plinth.cad.cutouts.append(CadPrimitive(shape="box", size=size,
                                              offset=[a - b for a, b in zip(center, plinth.position)]))
    if body.door_relief:
        id_, edge_clearance = body.door_relief
        door = by_id.get(id_)
        if not door or door.kind != "enclosure-door" or not door.cad or door.cad.base.shape != "box":
            raise DesignError("invalid_cad_asset", "Khe cạnh không khớp cánh cửa hiện tại.")
        door.size[0] -= 2 * edge_clearance
        door.cad.base.size[0] -= 2 * edge_clearance
        if min(door.size[0], door.cad.base.size[0]) <= 0:
            raise DesignError("invalid_cad_asset", "Khe cạnh lớn hơn chiều rộng cánh cửa.")
    records = []
    for item in body.assets:
        source_note = "Cụm STEP concept do người dùng nhập, giữ theo kích thước đo"
        design.parts.append(Part.model_validate({
            "id": item.id, "label": item.label, "kind": item.kind, "position": item.position_m, "size": item.size_m,
            "parentId": item.parent_id,
            "cad": {"material": f"STEP concept render={item.color}", "source": source_note,
                    "base": {"shape": "box", "offset": [0.0, 0.0, 0.0], "size": item.size_m}},
        }))
        records.append({**assets[item.id].describe(), "source": source_note, "basis": "STEP assembly",
                        "measuredSizeM": item.size_m, "sourceStepSha256": item.source_sha256, "oem": False})
    if evidence:
        prior_schematic = set(old_review.get("schematicPartIds", []))
        design.parts = [item for item in design.parts if item.id not in prior_schematic]
        design.parts.extend(Part.model_validate({**item.model_dump(), "position": [0., 0., 0.],
                                                 "size": [.01, .01, .01]}) for item in evidence.schematic_parts)
        design.ports = evidence.ports
        design.connections = evidence.connections
        design.routes = []
    try:
        validate_fixture(design)
    except ValueError as exc:
        raise DesignError("invalid_cad_asset", f"Bản lắp hoặc sơ đồ không hợp lệ: {exc}") from exc
    validate_analysis_links(design, body.motions, evidence)

    assets = {id_: asset for id_, asset in prior_assets.items() if id_ not in removed} | assets
    records = [*[record for record in old_review.get("oemStepAssets", []) if record["partId"] not in removed], *records]
    proof = parts_files[len(body.originals)].metadata()
    review = {**old_review, "oemStepAssets": records,
              "assemblySources": [file.metadata() for file in parts_files[:len(body.originals)]], "importedMotionReport": proof,
              "visualMotion": [motion.model_dump(by_alias=True, exclude_none=True) for motion in body.motions],
              "checks": [check("assembly.step", "Cụm STEP", "pass", f"Đã đo và đặt {len(body.assets)} cụm trong bản nháp."),
                         *[check(f"assembly.motion.{index}", motion.label,
                                 "insufficient" if motion.status == "unverified" else motion.status,
                                 motion.note + " · Biên bản hình học đính kèm.", [motion.part_id])
                           for index, motion in enumerate(body.motions, 1)],
                         check("assembly.release", "Hồ sơ chế tạo", "insufficient",
                               "Chuyển động tham chiếu theo hình học. Cần xác minh cơ cấu, liên động và các điều kiện bảo trì.")]}
    review.pop("referenceAnalyses", None)
    if evidence:
        review["schematicPartIds"] = [part.id for part in evidence.schematic_parts]
        review["referenceAnalyses"] = [analysis.model_dump(by_alias=True, exclude_none=True) for analysis in evidence.analyses]
        review["importedAssemblyEvidence"] = parts_files[-1].metadata()
    else:
        review.pop("importedAssemblyEvidence", None)
    manifest = module_workflow.pack_manifest(revision, design, review, previous.get("components"),
                                             previous.get("facts"), canonical=True)
    run_id, workflow_id = uuid4(), uuid4()
    request_text = "Nhập cụm STEP và ghép với bản vỏ hiện tại."
    run = conn.execute("""INSERT INTO runs(id,project_id,user_id,client_message_id,text,status,prompt_version)
                        VALUES (%s,%s,%s,%s,%s,'running','assembly-import') RETURNING *""",
                       (run_id, project_id, user["id"], uuid4(), request_text)).fetchone()
    conn.execute("INSERT INTO messages(project_id,run_id,role,text) VALUES (%s,%s,'user',%s)",
                 (project_id, run_id, request_text))
    chat_attachments.store(conn, run_id, parts_files[:len(body.originals) + 1])
    conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,
                    status,origin_run_id,draft_hash,refined_from) VALUES (%s,%s,%s,%s,%s,%s,'proposed',%s,%s,%s)""",
                 (workflow_id, project_id, revision, user["id"], Jsonb({"layout": "concept"}), Jsonb(manifest),
                  run_id, manifest["inputSha256"], source["id"]))
    concept_step.save(conn, workflow_id, assets)
    event(conn, run, "artifact", {"type": "module", "id": str(workflow_id), "revisionId": revision,
                                  "label": "Mở bản lắp STEP và cơ cấu"})
    chat.close(conn, run, "completed", text="Đã ghép tệp STEP với vỏ và lưu cơ cấu cùng biên bản kiểm tra.")
    return {"runId": run_id, "workflowId": workflow_id, "revisionId": revision, "draftHash": manifest["inputSha256"]}
