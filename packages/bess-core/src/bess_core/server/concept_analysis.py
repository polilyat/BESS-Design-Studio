"""Claims and checked receipts for registered, sender-affine concept tools."""

from base64 import b64decode
from collections import Counter
from typing import Annotated, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from ..evidence_digest import canonical_digest
from ..models import DesignError
from .chat import close
from .database import connect, enqueue, event
from .jobs import claim as claim_job, owned_job, renew


class Check(BaseModel):
    id: str = Field(max_length=100)
    label: str = Field(max_length=160)
    detail: str = Field(max_length=1200)
    status: Literal["pass", "fail", "insufficient"]


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inputSha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    metrics: dict[str, FiniteFloat] = Field(default_factory=dict, max_length=30)
    checks: list[Check] = Field(default_factory=list, max_length=20)
    preview: str | None = Field(default=None, max_length=800_000)
    artifactSha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    runtime: dict | None = None


class Update(BaseModel):
    lease: UUID
    status: Literal["heartbeat", "completed", "failed"]
    result: Receipt | None = None
    error: Annotated[str, Field(max_length=1200)] | None = None


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    referenceName: str = Field(max_length=200)
    status: Literal["match", "difference", "unclear"]
    detail: str = Field(min_length=1, max_length=450)
    partId: str | None = Field(default=None, max_length=120)


class VisualReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observations: list[Observation] = Field(max_length=5)
    corrections: list[dict] = Field(default_factory=list, max_length=3)


LABELS = {"visual": "Render CAD", "structuralStatic": "Phân tích kết cấu MATLAB PDE",
          "thermalSteady": "Phân tích dẫn nhiệt MATLAB PDE", "simscape": "Simscape điện–nhiệt",
          "openfoam": "OpenFOAM làm mát", "mujoco": "Động học MuJoCo",
          "matlabControls": "Điều khiển BMS/EMS trong MATLAB", "matlabThermal": "Lan nhiệt trong MATLAB"}


def stage(conn, run, entry, status, label, **detail):
    envelope = entry["manifest"]
    case = envelope["case"].get("visual", envelope["case"])
    event(conn, run, "stage", {"taskId": str(entry["id"]), "stage": "concept-analysis", "status": status,
          "label": label, "partId": entry["part_id"], "workflowId": envelope["workflowId"],
          "revisionId": case["revisionId"], **detail})


def add(conn, run, workflow, part_id, kind, manifest):
    analysis_id = uuid4()
    envelope = {"projectId": str(run["project_id"]), "workflowId": str(workflow), "partId": part_id,
                "type": kind, "case": manifest}
    envelope["inputSha256"] = canonical_digest(envelope)
    server_worker = kind == "openfoam"
    active = server_worker or bool(run["device"])
    status = "queued" if active else "insufficient"
    error = None if active else "Mở lượt thiết kế từ Studio Windows để chạy công cụ đã đăng ký."
    conn.execute("""INSERT INTO concept_analysis(id,workflow_id,part_id,kind,manifest,status,error)
                     VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                 (analysis_id, workflow, part_id, kind, Jsonb(envelope), status, error))
    if server_worker:
        enqueue(conn, run, "openfoam", {"conceptAnalysisId": str(analysis_id)})
    elif active:
        enqueue(conn, run, "concept_analysis", {"analysisId": str(analysis_id)})
    stage(conn, run, {"id": analysis_id, "part_id": part_id, "manifest": envelope}, status,
          manifest.get("label", LABELS[kind]), error=error)
    return active


def claim(conn, user_id, device, *, visual_only=False):
    raw = claim_job("concept_analysis", user=user_id, device=device, match_profile=False, visual_only=visual_only)
    if not raw:
        return None
    run, job = owned_job(conn, raw["run_id"], raw["id"], raw["lease"], user=user_id, expected="concept_analysis")
    entry = conn.execute("""UPDATE concept_analysis SET status='running' WHERE id=%s
                          RETURNING id,part_id,kind,manifest""", (job["payload"]["analysisId"],)).fetchone()
    manifest = entry["manifest"]
    stage(conn, run, entry, "running", "Đang chạy " + manifest["case"].get("label", LABELS[entry["kind"]]))
    return {"runId": run["id"], "jobId": job["id"], "id": entry["id"], "lease": raw["lease"],
            "manifest": manifest, "caseHash": manifest["inputSha256"]}


def discard_waiting(conn, run, reason):
    conn.execute("""UPDATE concept_analysis a SET status='insufficient',error=%s FROM jobs j
                  WHERE j.run_id=%s AND a.status IN ('queued','running')
                    AND a.id::text=COALESCE(j.payload->>'analysisId',j.payload->>'conceptAnalysisId')""",
                 (reason, run["id"]))
    conn.execute("""DELETE FROM jobs WHERE run_id=%s AND (kind='concept_analysis' OR payload ? 'conceptAnalysisId')""",
                 (run["id"],))


def finish(conn, run, job, entry, status, result, error):
    blocking = next((check for check in (result or {}).get("checks", []) if check["status"] == "fail"), None)
    halt = status in {"failed", "insufficient"} or blocking is not None
    if blocking:
        status, error = "failed", blocking["detail"][:1200]
    conn.execute("UPDATE concept_analysis SET status=%s,result=%s,error=%s WHERE id=%s",
                 (status, Jsonb(result) if result else None, error, entry["id"]))
    conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
    stage(conn, run, entry, status, "Đã ghi kết quả kiểm định" if status == "completed" else "Công cụ chưa hoàn tất",
          error=error)
    if halt:
        discard_waiting(conn, run, "Dừng do bước kiểm trước chưa đạt.")
        close(conn, run, "failed", error=error or "Bước kiểm trước chưa hoàn tất.")
    else:
        finish_run(conn, run)


def concept_summary(workflow, analyses):
    review = workflow["review"]
    brief = review.get("brief", {})
    labels = {"cabinet": "tủ BESS", "container": "container BESS", "station": "nhà trạm BESS"}
    name = labels.get(brief.get("architecture"), "BESS")
    if brief.get("containerFormat"):
        name += " " + brief["containerFormat"]
    summary = f"Đã dựng bản nháp {name} với {workflow['part_count']} đối tượng CAD."
    if review.get("cabinetEvidence"):
        pack_count = next((check["detail"] for check in review["checks"] if check["id"] == "cabinet.pack-count"), "")
        summary = f"Đã dựng bố trí bao thiết bị với {workflow['part_count']} đối tượng CAD. {pack_count}"
    if review.get("exterior"):
        summary += " Vỏ được dựng từ các part riêng và lắp theo phương án bám ảnh tham chiếu."
    if review.get("refinement"):
        summary += " Đã cập nhật CAD sau đối chiếu ảnh."

    oem_model = review.get("oemSelection", {}).get("model")
    step_count = len(review.get("oemStepAssets", []))
    if step_count:
        summary += f" Đã gắn {step_count} STEP" + (f" cho mã OEM {oem_model}." if oem_model else ".")
        if oem_model:
            evidence = {item.get("kind") for item in review.get("sources", []) if item.get("status") == "retrieved"
                        and item.get("model") == oem_model and item.get("sha256")}
            if {"image", "datasheet"} <= evidence:
                summary += " Đã lưu ảnh và datasheet của hãng."
    elif brief.get("oem") and not review.get("cabinetEvidence"):
        summary += " Chưa gắn được STEP đúng mã OEM."

    checks = Counter(check["status"] for check in review.get("checks", []))
    checks.update(check["status"] for row in analyses for check in row["checks"] or [])
    counts = [f"{checks[status]} {label}" for status, label in
              (("pass", "đạt"), ("fail", "chưa đạt"), ("insufficient", "chưa đủ cơ sở")) if checks[status]]
    if counts:
        summary += "\n\nKiểm tra bản nháp: " + ", ".join(counts) + "."
    return summary


def finish_run(conn, run):
    if not conn.execute("""SELECT 1 FROM jobs j LEFT JOIN concept_analysis a ON a.id::text=j.payload->>'analysisId'
                          WHERE j.run_id=%s AND (a.kind='visual' OR j.payload->>'purpose'='concept_visual_review'
                            OR j.payload->>'step'='concept_refine')""", (run["id"],)).fetchone() and run["model"]:
        pending = conn.execute("""SELECT a.* FROM concept_analysis a JOIN module_workflows w ON w.id=a.workflow_id
            WHERE (w.origin_run_id=%s OR w.id IN (SELECT workflow_id FROM concept_refinements WHERE run_id=%s))
            AND a.kind='visual' AND a.status='completed' AND a.result ? 'preview'
            AND (a.part_id='concept-site' OR a.manifest->'case'->'visual'->>'reviewFocus'=a.part_id)
            AND NOT EXISTS (SELECT 1 FROM events e WHERE e.run_id=%s AND e.kind='stage'
            AND e.data ? 'visualReviewId' AND e.data->>'workflowId'=w.id::text)
            ORDER BY w.sequence DESC, (a.part_id='concept-site') LIMIT 1""",
            (run["id"], run["id"], run["id"])).fetchone()
        if pending and queue_visual_review(conn, run, pending, pending["result"]):
            return
    if not conn.execute("""SELECT 1 FROM jobs WHERE run_id=%s AND
                        (kind='concept_analysis' OR payload ? 'conceptAnalysisId'
                         OR payload->>'purpose'='concept_visual_review' OR payload->>'step'='concept_refine')""",
                        (run["id"],)).fetchone():
        workflow = conn.execute("""SELECT id, manifest->'review' AS review,
                 jsonb_array_length(manifest->'design'->'parts') AS part_count
                 FROM module_workflows WHERE project_id=%s AND origin_run_id=%s
                 ORDER BY sequence DESC LIMIT 1""", (run["project_id"], run["id"])).fetchone()
        if not workflow:
            close(conn, run, "completed", text="Đã xử lý yêu cầu thiết kế.")
            return
        analyses = conn.execute("""SELECT result->'checks' AS checks FROM concept_analysis
                            WHERE workflow_id=%s AND result IS NOT NULL""", (workflow["id"],)).fetchall()
        close(conn, run, "completed", text=concept_summary(workflow, analyses))


def execute_openfoam(row, *, cancelled=None):
    from ..integrations.concept_system import execute_openfoam as solve

    with connect() as conn:
        run, job = owned_job(conn, row["run_id"], row["id"], row["lease"])
        entry = conn.execute("UPDATE concept_analysis SET status='running' WHERE id=%s RETURNING *",
                             (job["payload"]["conceptAnalysisId"],)).fetchone()
        stage(conn, run, entry, "running", "Đang chạy " + entry["manifest"]["case"].get("label", LABELS["openfoam"]))
    result = solve(entry["manifest"]["case"], cancelled=cancelled)
    manifest = entry["manifest"]
    artifact = {"type": "module", "id": manifest["workflowId"], "revisionId": manifest["case"]["revisionId"],
                "panel": "simulation", "label": "Mở kết quả OpenFOAM"}
    return artifact, result, None


def complete_openfoam(conn, run, job, report, *, error=None):
    entry = conn.execute("SELECT * FROM concept_analysis WHERE id=%s", (job["payload"]["conceptAnalysisId"],)).fetchone()
    if not current(conn, run, entry["manifest"]):
        finish(conn, run, job, entry, "insufficient", None, "Bản nháp đã thay đổi trong khi chạy OpenFOAM.")
        return
    result = {"inputSha256": entry["manifest"]["inputSha256"], **report} if report else None
    finish(conn, run, job, entry, "completed" if report else "failed", result, error)


def queue_visual_review(conn, run, entry, result):
    import json

    from ..agent_prompts import CONCEPT_VISUAL_PROMPT
    from .chat_attachments import metadata

    refs = [item["name"] for item in metadata(conn, run["id"]) if item["mime"].startswith("image/")]
    case = entry["manifest"]["case"]
    photo = case.get("oemPhoto")
    if photo and not refs:
        refs.append(photo["name"])
    if not refs:
        return False
    context = case.get("reviewContext", {"candidateParts": [], "measuredPositions": []})
    prompt = CONCEPT_VISUAL_PROMPT + "\n" + json.dumps(VisualReview.model_json_schema())
    stage(conn, run, entry, "running", "Đang đối chiếu CAD với ảnh tham chiếu", visualReviewId=str(entry["id"]))
    enqueue(conn, run, "model", {"purpose": "concept_visual_review", "analysisId": str(entry["id"]), "references": refs,
                                  "renderPreview": result["preview"], **({"oemPhoto": photo} if photo and photo["name"] in refs else {}),
                                  "messages": [
        {"role": "developer", "content": prompt},
        {"role": "user", "content": json.dumps({"request": "Đối chiếu ảnh CAD với ảnh tham chiếu.",
                                                   "engineerRequest": run["text"], **context}, ensure_ascii=False)},
    ]})
    return True


def finish_visual_review(conn, run, job_id, payload, text):
    from pydantic import ValidationError

    entry = conn.execute("SELECT * FROM concept_analysis WHERE id=%s", (payload["analysisId"],)).fetchone()
    manifest = entry["manifest"]
    identity = entry["manifest"]["case"]["visual"]
    values = []
    corrections = []
    if text and current(conn, run, manifest):
        try:
            report = VisualReview.model_validate_json(text)
            values = [item for item in report.observations if item.referenceName in payload["references"]]
            differences = {(item.referenceName, item.partId) for item in values if item.status == "difference" and item.partId}
            corrections = [item for item in report.corrections
                           if (item.get("referenceName"), item.get("partId")) in differences]
        except ValidationError:
            pass
    if values:
        result = entry["result"]
        result["checks"] = [item for item in result["checks"] if item["id"] != "visual.reference"]
        result["checks"].extend({"id": f"visual.reference.{index}", "label": "Nhận xét ảnh · " + item.referenceName[:120],
                                 "detail": item.detail, "status": {"match": "pass", "unclear": "insufficient",
                                 "difference": "fail"}[item.status]} for index, item in enumerate(values))
        conn.execute("UPDATE concept_analysis SET result=%s WHERE id=%s", (Jsonb(result), entry["id"]))
    conn.execute("DELETE FROM jobs WHERE id=%s", (job_id,))
    if manifest["case"].get("exteriorReview"):
        stage(conn, run, entry, "completed" if values else "insufficient",
              "Đã ghi nhận xét ngoại thất" if values else "Chưa đủ cơ sở đối chiếu ngoại thất")
        finish_run(conn, run)
        return
    if corrections and not conn.execute("SELECT 1 FROM concept_refinements WHERE run_id=%s", (run["id"],)).fetchone():
        from .harness import pin

        enqueue(conn, run, "graph", {"step": "concept_refine", "fromWorkflow": identity["workflowId"],
                                     "scope": pin(conn, run), "corrections": corrections,
                                     "references": payload["references"]})
    elif gap := " · ".join(item.detail for item in values if item.status != "match"):
        error = gap[:1200]
        stage(conn, run, entry, "insufficient", "Dừng sau đối chiếu ảnh", error=error)
        discard_waiting(conn, run, "Chưa đủ căn cứ từ bước đối chiếu ảnh.")
        close(conn, run, "failed", error=error)
        return
    elif not values:
        error = "Chưa đủ cơ sở đối chiếu ảnh tham chiếu."
        stage(conn, run, entry, "insufficient", "Dừng sau đối chiếu ảnh", error=error)
        discard_waiting(conn, run, error)
        close(conn, run, "failed", error=error)
        return
    stage(conn, run, entry, "completed" if values else "insufficient",
          "Đã ghi nhận xét đối chiếu ảnh" if values else "Chưa đủ cơ sở đối chiếu ảnh")
    finish_run(conn, run)


def current(conn, run, manifest):
    from .harness import require_member

    project_id = run["project_id"]
    require_member(conn, run)
    head = conn.execute(f"SELECT head_id FROM project_{project_id.hex}.study WHERE id=%s", (str(project_id),)).fetchone()
    draft = conn.execute("""SELECT id,revision_id,draft_hash FROM module_workflows WHERE project_id=%s
                          ORDER BY sequence DESC LIMIT 1""", (project_id,)).fetchone()
    identity = manifest["case"].get("visual", manifest["case"])
    return bool(head and draft and str(draft["id"]) == manifest["workflowId"]
                and draft["draft_hash"] == identity["draftHash"]
                and head["head_id"] == draft["revision_id"] == identity["revisionId"])


def update(conn, user_id, run_id, job_id, body):

    run, job = owned_job(conn, run_id, job_id, body.lease, user=user_id, expected="concept_analysis")
    entry = conn.execute("SELECT * FROM concept_analysis WHERE id=%s", (job["payload"]["analysisId"],)).fetchone()
    manifest = entry["manifest"]
    if not current(conn, run, manifest):
        finish(conn, run, job, entry, "insufficient", None, "Bản nháp đã thay đổi trong khi công cụ chạy.")
        return
    if body.status == "heartbeat":
        renew(conn, job_id)
        return
    result = None
    if body.status == "completed":
        if not body.result or body.result.inputSha256 != manifest["inputSha256"]:
            raise DesignError("invalid_result", "Kết quả công cụ không khớp ca đã đăng ký.")
        if body.result.preview:
            try:
                png = b64decode(body.result.preview, validate=True)
            except ValueError as error:
                raise DesignError("invalid_result", "Ảnh kiểm định không hợp lệ.") from error
            if entry["kind"] != "visual" or not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise DesignError("invalid_result", "Ảnh kiểm định không hợp lệ.")
        if entry["kind"] == "visual":
            if not body.result.checks or not body.result.artifactSha256 or body.result.runtime is not None:
                raise DesignError("invalid_result", "Thiếu biên nhận kiểm ảnh.")
            result = body.result.model_dump(exclude_none=True)
        elif entry["kind"] == "simscape":
            from ..integrations.concept_system import cooling_after_simscape, verify_simscape

            verified = verify_simscape(manifest["case"], body.result.runtime)
            result = {"inputSha256": manifest["inputSha256"], "metrics": verified["metrics"], "checks": verified["checks"]}
            try:
                if cooling := cooling_after_simscape(manifest["case"], verified):
                    add(conn, run, entry["workflow_id"], cooling["partId"], "openfoam", cooling["manifest"])
            except (ValueError, DesignError) as error:
                result["checks"].append({"id": "system.cooling", "label": "Chọn ca OpenFOAM", "status": "insufficient",
                                         "detail": str(error)[:400]})
        elif entry["kind"] == "mujoco":
            from ..integrations.concept_motion import verify

            result = {"inputSha256": manifest["inputSha256"], **verify(manifest["case"], body.result.runtime)}
        elif entry["kind"] == "matlabControls":
            from ..integrations.concept_controls import verify

            result = {"inputSha256": manifest["inputSha256"], **verify(manifest["case"], body.result.runtime)}
        elif entry["kind"] == "matlabThermal":
            from ..integrations.concept_thermal_reference import verify

            result = {"inputSha256": manifest["inputSha256"], **verify(manifest["case"], body.result.runtime)}
        else:
            from ..integrations.concept_pde import verify

            verified = verify(manifest["case"], body.result.runtime)
            result = {"inputSha256": manifest["inputSha256"], "runtime": verified["runtime"],
                      "metrics": {f"{item['label']} ({item['unit']})": item["value"] for item in verified["metrics"]},
                      "checks": verified["checks"]}
    finish(conn, run, job, entry, body.status, result, body.error)


def for_workflow(conn, workflow):
    rows = conn.execute("""SELECT id,part_id AS "partId",kind AS type,status,result,error,manifest#>>'{case,label}' AS label
                          FROM concept_analysis WHERE workflow_id=%s ORDER BY kind,part_id""", (workflow,)).fetchall()
    return [{key: value for key, value in row.items() if key != "result"} |
            {key: value for key, value in (row["result"] or {}).items() if key != "runtime"} for row in rows]
