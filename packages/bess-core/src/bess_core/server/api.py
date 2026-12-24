from base64 import b64decode, b64encode
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, Path as ApiPath, Query
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..agent_prompts import CAD_LAYOUT_OUTPUT_LIMIT
from ..models import DesignError, Request
from ..simulations import SolverResult
from ..storage.c1_review import C1Review, PARAMS as C1_METHODS
from ..storage.design_workspace import DesignWorkspace, PARAMS as WORKSPACE_METHODS, READ as WORKSPACE_READ
from ..storage.postgres import ProjectDatabase
from ..storage.solver_jobs import PARAMS as SOLVER_JOB_METHODS, READ as SOLVER_JOB_READ, SolverJobs
from . import auth, chat, host_worker, jobs, module_workflow, powerstack_workflow
from . import concept_analysis, concept_assembly, workspace_solver
from .database import connect, dsn, notify, setting
from .engineering import fixtures, project

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
Authorization = Annotated[str | None, Header()]
Role = Literal["viewer", "editor", "reviewer", "owner"]
EDIT = {"editor", "reviewer", "owner"}
REVIEW = {"reviewer", "owner"}
READ_METHODS = {
    "get_study", "get_engineering", "get_cad", "get_standards", "get_research", "get_research_activity",
    "get_simulations", "get_simulation_result", "get_revision", "get_site_rule_context",
    "open_research_source", "get_knowledge", "get_knowledge_document", "open_knowledge_source",
    "preview_route", "export_cad_report", "export_module_step", "get_c1_review", "preview_c1_review", "export_c1_review",
}
EDIT_METHODS = {"apply_design_change", "start_research", "send_research_message", "start_simulation",
                "import_step", "remove_step", "load_step_fixture", "save_c1_review", "check_c1_review"}
REVIEW_METHODS = {"review_research", "apply_research", "set_site_rule_dossier", "set_site_rule_enabled",
                  "record_site_rule_packet", "decide_c1_review"}
READ_METHODS.update(WORKSPACE_READ)
EDIT_METHODS.update(WORKSPACE_METHODS.keys() - WORKSPACE_READ - {"decide_design_workspace"})
REVIEW_METHODS.add("decide_design_workspace")
READ_METHODS.update(SOLVER_JOB_READ)
EDIT_METHODS.update(SOLVER_JOB_METHODS.keys() - SOLVER_JOB_READ)


class Invite(BaseModel):
    username: str = Field(max_length=64)
    admin: bool = False
    projectId: UUID | None = None
    role: Role | None = None


class Membership(BaseModel):
    role: Role


class NewProject(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    kind: Literal["demo", "module", "design"] | None = None


class ProjectTitle(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class Claim(BaseModel):
    device: UUID
    profile: UUID


class ModelEvent(BaseModel):
    lease: UUID
    action: Literal["heartbeat", "media", "delta", "failed", "completed"]
    text: str | None = Field(default=None, max_length=CAD_LAYOUT_OUTPUT_LIMIT)


class SimscapeClaim(BaseModel):
    device: UUID
    profile: UUID | None = None


class SimscapeEvent(BaseModel):
    lease: UUID
    action: Literal["heartbeat", "failed", "completed"]
    result: SolverResult | None = None
    inputSha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    error: str | None = Field(default=None, max_length=2000)


@app.exception_handler(RequestValidationError)
async def invalid_body(_, failure):
    return JSONResponse({"code": "invalid_params", "message": "Dữ liệu yêu cầu không hợp lệ.",
                         "fields": [list(item["loc"]) for item in failure.errors()]}, status_code=422)


@app.exception_handler(DesignError)
async def design_error(_, exc):
    status = {"unauthorized": 401, "forbidden": 403, "unknown_run": 404, "unknown_method": 404,
              "run_active": 409, "lease_lost": 409, "request_conflict": 409, "revision_conflict": 409, "proposal_conflict": 409,
              "cad_version_conflict": 409, "unknown_solver_job": 404, "survey_draft_conflict": 409, "workflow_conflict": 409, "unknown_workflow": 404}.get(exc.code, 400)
    return JSONResponse(jsonable_encoder({"code": exc.code, "message": str(exc), **exc.details}), status_code=status)


@app.exception_handler(Exception)
async def unexpected(_, exc):
    logging.error("Studio request failed", exc_info=exc)
    return JSONResponse({"code": "internal_error", "message": "Máy chủ không thể hoàn tất yêu cầu."}, status_code=500)


def member(conn, project_id, authorization, roles=None):
    user = auth.authenticate(conn, authorization)
    row = conn.execute("SELECT role FROM members WHERE project_id=%s AND user_id=%s FOR SHARE",
                       (project_id, user["id"])).fetchone()
    if not row or (roles and row["role"] not in roles):
        raise DesignError("forbidden", "Bạn không có quyền cho thao tác này trong dự án.")
    return {**user, "projectRole": row["role"]}


def administrator(conn, authorization):
    if not auth.authenticate(conn, authorization)["admin"]:
        raise DesignError("forbidden", "Cần quyền quản trị máy chủ.")


@app.get("/health")
def health():
    with connect() as conn:
        conn.execute("SELECT 1 FROM projects LIMIT 1")
    return {"status": "ok"}


@app.post("/v1/auth/login")
def login(body: auth.Login):
    return auth.login(body)


@app.post("/v1/auth/activate")
def activate(body: auth.Redeem):
    return auth.redeem(body, "activate")


@app.post("/v1/auth/reset")
def reset(body: auth.Redeem):
    return auth.redeem(body, "reset")


@app.get("/v1/auth/session")
def session(authorization: Authorization = None):
    with connect() as conn:
        return auth.public(auth.authenticate(conn, authorization))


@app.get("/v1/host-runtime")
def host_runtime(device: UUID, authorization: Authorization = None):
    with connect() as conn:
        return host_worker.describe(auth.authenticate(conn, authorization)["id"], device)


@app.post("/v1/auth/logout")
def logout(authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        conn.execute("DELETE FROM sessions WHERE token_hash=%s", (user["token_hash"],))
    return {}


@app.post("/v1/auth/password")
def password(body: auth.PasswordChange, authorization: Authorization = None):
    with connect() as conn:
        auth.change_password(conn, auth.authenticate(conn, authorization), body)
    return {}


@app.post("/v1/admin/users")
def invite(body: Invite, authorization: Authorization = None):
    key = auth.username_key(body.username)
    with connect() as conn:
        administrator(conn, authorization)
        user = conn.execute("INSERT INTO users(id,username,admin) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *",
                            (uuid4(), key, body.admin)).fetchone()
        if not user:
            raise DesignError("request_conflict", "Tên tài khoản đã tồn tại.")
        if body.projectId and body.role:
            conn.execute("INSERT INTO members VALUES (%s,%s,%s)", (body.projectId, user["id"], body.role))
        return {"user": auth.public(user), "code": auth.issue_code(conn, user["id"], "activate")}


@app.get("/v1/admin/users")
def users(authorization: Authorization = None):
    with connect() as conn:
        administrator(conn, authorization)
        return conn.execute("SELECT id,username,admin FROM users ORDER BY username").fetchall()


@app.post("/v1/admin/users/{user_id}/reset")
def reset_code(user_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        administrator(conn, authorization)
        user = conn.execute("SELECT * FROM users WHERE id=%s FOR UPDATE", (user_id,)).fetchone()
        if not user:
            raise DesignError("invalid_params", "Không tìm thấy tài khoản.")
        return {"code": auth.issue_code(conn, user_id, "reset" if user["password_hash"] else "activate")}


@app.get("/v1/projects")
def projects(authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        return conn.execute("SELECT p.id,p.title,p.kind,m.role FROM members m JOIN projects p ON p.id=m.project_id "
                            "WHERE m.user_id=%s ORDER BY p.title,p.id", (user["id"],)).fetchall()


@app.post("/v1/projects")
def make_project(body: NewProject, authorization: Authorization = None):
    kind = body.kind or "design"
    title = body.title.strip() if body.title is not None else None
    if title == "" or (title is None and kind != "design"):
        raise DesignError("invalid_params", "Nhập tên dự án.")
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        if kind != "design" and setting("BESS_ALLOW_REFERENCE_PROJECTS") != "true":
            raise DesignError("invalid_params", "Tạo dự án từ thiết kế mới trong Chat.")
        data = conn.execute("INSERT INTO projects(id,title,kind,title_pending) VALUES (%s,%s,%s,%s) RETURNING id,title,kind",
                            (uuid4(), title or "Dự án mới", kind, title is None)).fetchone()
        conn.execute("INSERT INTO members VALUES (%s,%s,'owner')", (data["id"], user["id"]))
    return {**data, "role": "owner"}


@app.post("/v1/projects/{project_id}/title")
def rename_project(project_id: UUID, body: ProjectTitle, authorization: Authorization = None):
    title = body.title.strip()
    if not title:
        raise DesignError("invalid_params", "Nhập tên dự án.")
    with connect() as conn:
        member(conn, project_id, authorization, EDIT)
        conn.execute("UPDATE projects SET title=%s,title_pending=false WHERE id=%s", (title, project_id))
    return {"title": title}


@app.get("/v1/projects/{project_id}/module")
def get_module(project_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.read(conn, project_id)


@app.get("/v1/projects/{project_id}/module/{workflow_id}")
def get_historical_module(project_id: UUID, workflow_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.read(conn, project_id, workflow_id)


@app.get("/v1/projects/{project_id}/module/{workflow_id}/controls")
def module_controls(project_id: UUID, workflow_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.reference_controls(conn, project_id, workflow_id)


@app.get("/v1/projects/{project_id}/module/{workflow_id}/heat")
def module_heat(project_id: UUID, workflow_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.reference_heat(conn, project_id, workflow_id)


@app.get("/v1/projects/{project_id}/cooling/{run_id}")
def get_cooling(project_id: UUID, run_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.cooling_result(conn, project_id, run_id)


@app.post("/v1/projects/{project_id}/module")
def change_module(project_id: UUID, body: module_workflow.Change, authorization: Authorization = None):
    with connect() as conn:
        user = member(conn, project_id, authorization, REVIEW if body.action == "approve" else EDIT)
        if body.action == "run":
            body = body.model_copy(update={"device": host_worker.native_device(user["id"], body.device)})
        return module_workflow.change(conn, project_id, user["id"], body)


@app.post("/v1/projects/{project_id}/electrical-sample")
def create_electrical_sample(project_id: UUID, body: module_workflow.SampleCreate, authorization: Authorization = None):
    with connect() as conn:
        user = member(conn, project_id, authorization, EDIT)
        return module_workflow.electrical_sample(conn, project_id, user["id"], create_revision=body.expected_revision_id)


@app.post("/v1/projects/{project_id}/electrical-sample/{mode}")
def edit_electrical_sample(project_id: UUID, mode: Literal["preview", "apply"], body: module_workflow.SampleEdit,
                           authorization: Authorization = None):
    with connect() as conn:
        user = member(conn, project_id, authorization, EDIT)
        return module_workflow.electrical_sample(conn, project_id, user["id"], edit=body, preview=mode == "preview")


@app.post("/v1/module/claim")
def claim_module(body: module_workflow.WorkerClaim, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        return module_workflow.claim(conn, user["id"], body.device)


@app.post("/v1/module/{workflow_id}/update")
def update_module(workflow_id: UUID, body: module_workflow.WorkerUpdate, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        module_workflow.update(conn, workflow_id, user["id"], body)
    return {}


@app.post("/v1/pack-runs/claim")
def claim_pack(body: module_workflow.WorkerClaim, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        return powerstack_workflow.claim(conn, user["id"], body.device)


@app.post("/v1/pack-runs/{pack_run_id}/update")
def update_pack(pack_run_id: UUID, body: powerstack_workflow.PackUpdate, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        powerstack_workflow.update(conn, pack_run_id, user["id"], body)
    return {}


def lock_membership_project(conn, project_id):
    if not conn.execute("SELECT id FROM projects WHERE id=%s FOR UPDATE", (project_id,)).fetchone():
        raise DesignError("invalid_params", "Không tìm thấy dự án.")


def protect_last_owner(conn, project_id, user_id):
    owners = conn.execute("SELECT user_id FROM members WHERE project_id=%s AND role='owner'", (project_id,)).fetchall()
    if len(owners) == 1 and owners[0]["user_id"] == user_id:
        raise DesignError("request_conflict", "Dự án cần ít nhất một chủ sở hữu.")


@app.get("/v1/projects/{project_id}/members")
def project_members(project_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        administrator(conn, authorization)
        return conn.execute("SELECT u.id,u.username,m.role FROM members m JOIN users u ON m.user_id=u.id "
                            "WHERE m.project_id=%s ORDER BY u.username", (project_id,)).fetchall()


@app.delete("/v1/projects/{project_id}/members/{user_id}")
def remove_membership(project_id: UUID, user_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        administrator(conn, authorization)
        lock_membership_project(conn, project_id)
        protect_last_owner(conn, project_id, user_id)
        removed = conn.execute("DELETE FROM members WHERE project_id=%s AND user_id=%s", (project_id, user_id))
        return {"removed": removed.rowcount > 0}


@app.put("/v1/projects/{project_id}/members/{user_id}")
def set_membership(project_id: UUID, user_id: UUID, body: Membership, authorization: Authorization = None):
    with connect() as conn:
        administrator(conn, authorization)
        lock_membership_project(conn, project_id)
        if body.role != "owner":
            protect_last_owner(conn, project_id, user_id)
        if not conn.execute("SELECT 1 FROM users WHERE id=%s", (user_id,)).fetchone():
            raise DesignError("invalid_params", "Không tìm thấy tài khoản hoặc dự án.")
        conn.execute("INSERT INTO members VALUES (%s,%s,%s) ON CONFLICT (project_id,user_id) DO UPDATE SET role=EXCLUDED.role",
                     (project_id, user_id, body.role))
    return {}


@app.get("/v1/projects/{project_id}/chat")
def history(project_id: UUID, beforeSeq: Annotated[int | None, Query(ge=1)] = None, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return chat.history(conn, project_id, beforeSeq)


@app.get("/v1/projects/{project_id}/version")
def version(project_id: UUID, authorization: Authorization = None):
    from contextlib import closing
    from ..storage.database import begin

    with connect() as conn:
        member(conn, project_id, authorization)
        rpc = project(project_id)
        with closing(rpc.repository.path.connect()) as technical:
            begin(technical)
            revision = technical.execute("SELECT head_id FROM study").fetchone()[0]
            cad_version = technical.execute("SELECT version FROM cad_workspace WHERE id=1").fetchone()[0]
            context = rpc.site_rules.context(conn=technical)
    return {"revisionId": revision, "cadVersion": cad_version, "contextVersion": context["contextVersion"]}


@app.get("/v1/projects/{project_id}/events")
def events(project_id: UUID, afterSeq: Annotated[int, Query(ge=0)] = 0, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return chat.events(conn, project_id, afterSeq)


@app.post("/v1/projects/{project_id}/runs")
def send(project_id: UUID, body: chat.Send, authorization: Authorization = None):
    with connect() as conn:
        user = member(conn, project_id, authorization, EDIT)
        run = chat.send(conn, project_id, user, body)
    notify()
    return run


@app.post("/v1/projects/{project_id}/runs/{run_id}/stop")
def stop(project_id: UUID, run_id: UUID, authorization: Authorization = None):
    with connect() as conn:
        return chat.stop(conn, project_id, member(conn, project_id, authorization, EDIT), run_id)


@app.post("/v1/projects/{project_id}/runs/{run_id}/clarification")
def clarify(project_id: UUID, run_id: UUID, body: chat.Answer, authorization: Authorization = None):
    from .concept_workflow import answer

    with connect() as conn:
        run = answer(conn, project_id, member(conn, project_id, authorization, EDIT), run_id, body)
    notify()
    return chat.display(run)


@app.get("/v1/projects/{project_id}/catalog")
def component_catalog(project_id: UUID, query: Annotated[str, Query(max_length=120)] = "",
                      authorization: Authorization = None):
    from ..storage.component_catalog import search

    with connect() as conn:
        member(conn, project_id, authorization)
        return {"items": search(conn, project_id, query.strip())}


@app.post("/v1/projects/{project_id}/catalog/{version}/publish")
def publish_component(project_id: UUID, version: Annotated[str, ApiPath(pattern=r"^[0-9a-f]{64}$")],
                      authorization: Authorization = None):
    from ..storage.component_catalog import publish

    with connect() as conn:
        return publish(conn, project_id, version, member(conn, project_id, authorization, REVIEW)["id"])


@app.get("/v1/projects/{project_id}/catalog/{version}/geometry")
def component_geometry(project_id: UUID, version: Annotated[str, ApiPath(pattern=r"^[0-9a-f]{64}$")],
                       authorization: Authorization = None):
    from ..component_preview import preview_geometry
    from ..storage.component_catalog import find

    with connect() as conn:
        member(conn, project_id, authorization)
        definition = find(conn, project_id, version)
    return {"mesh": preview_geometry(definition)}


@app.post("/v1/projects/{project_id}/concept-export")
def export_concept(project_id: UUID, body: module_workflow.ConceptExport, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.export_concept(conn, project_id, body)


@app.post("/v1/projects/{project_id}/concept-assembly")
def import_concept_assembly(project_id: UUID, body: concept_assembly.AssemblyImport, authorization: Authorization = None):
    with connect() as conn:
        user = member(conn, project_id, authorization, EDIT)
        return concept_assembly.publish(conn, project_id, user, body)


@app.post("/v1/projects/{project_id}/concept-knowledge")
def concept_knowledge(project_id: UUID, body: module_workflow.ConceptScope, authorization: Authorization = None):
    with connect() as conn:
        member(conn, project_id, authorization)
        return module_workflow.concept_knowledge(conn, project_id, body)


@app.post("/v1/concept-analysis/claim")
def claim_concept_analysis(body: module_workflow.ConceptWorkerClaim, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        return concept_analysis.claim(conn, user["id"], body.device, visual_only=body.visual_only)


@app.post("/v1/concept-analysis/{run_id}/{job_id}/update")
def update_concept_analysis(run_id: UUID, job_id: int, body: concept_analysis.Update,
                            authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
        concept_analysis.update(conn, user["id"], run_id, job_id, body)
    notify()
    return {"ok": True}


@app.post("/v1/projects/{project_id}/runs/{run_id}/retry")
def retry(project_id: UUID, run_id: UUID, body: chat.Retry, authorization: Authorization = None):
    with connect() as conn:
        try:
            run = chat.retry(conn, project_id, member(conn, project_id, authorization, EDIT), run_id, body)
        except ValueError:
            raise DesignError("invalid_params", "Lựa chọn mô hình không hợp lệ.") from None
    notify()
    return run


@app.post("/v1/model/claim")
def claim(body: Claim, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
    row = jobs.claim("model", user["id"], body.device, body.profile)
    return {key: row[key] for key in ("id", "run_id", "profile", "model", "effort", "payload", "lease", "attempts")} if row else None


@app.post("/v1/model/{run_id}/{job_id}")
def update(run_id: UUID, job_id: int, body: ModelEvent, authorization: Authorization = None):
    if body.action in {"media", "delta", "completed"} and not body.text:
        raise DesignError("invalid_params", "Nội dung kết quả bị thiếu.")
    with connect() as conn:
        jobs.model_update(conn, run_id, job_id, body.lease, auth.authenticate(conn, authorization)["id"],
                          body.action, body.text)
    if body.action == "completed":
        notify()
    return {}


@app.post("/v1/projects/{project_id}/engineering/{method}")
def engineering(project_id: UUID, method: str, body: dict, authorization: Authorization = None):
    if method not in READ_METHODS | EDIT_METHODS | REVIEW_METHODS:
        raise DesignError("unknown_method", "Phương thức không được hỗ trợ.")
    with connect() as conn:
        user = member(conn, project_id, authorization, EDIT if method in EDIT_METHODS else REVIEW if method in REVIEW_METHODS else None)
        if method == "preview_c1_review":
            return invoke_validated(C1Review.preview, ProjectDatabase(dsn(), project_id), body)
        if method in C1_METHODS:
            return invoke_validated(project(project_id).c1_review.dispatch, method, body, str(user["id"]))
        if method in SOLVER_JOB_METHODS:
            technical_db = ProjectDatabase(dsn(), project_id)
            # Ensure the design schema exists even when the first action opens solver history.
            DesignWorkspace(technical_db, fixtures=fixtures())
            solver = SolverJobs(technical_db, str(project_id), fixtures(), external=workspace_solver.enabled())
            return invoke_validated(solver.dispatch, method, body, str(user["id"]), user["projectRole"])
        if method in WORKSPACE_METHODS:
            return invoke_validated(project(project_id).design_workspace.dispatch, method, body,
                                    str(user["id"]), user["projectRole"])
        if method == "export_module_step" or (method == "get_cad" and "workflowId" in body):
            try:
                workflow_id = UUID(body["workflowId"])
            except (ValueError, TypeError, AttributeError):
                raise DesignError("invalid_params", "Mã bản nháp CAD không hợp lệ.") from None
            if method == "export_module_step":
                return module_workflow.draft_step(conn, project_id, workflow_id, body.get("expectedRevisionId"), body.get("packId"))
            return module_workflow.draft_cad(conn, project_id, workflow_id, body.get("expectedRevisionId"),
                                             mesh_only=body.get("meshOnly") is True)
        if method in {"apply_design_change", "preview_route", "load_step_fixture", "start_simulation"} and conn.execute(
            "SELECT kind FROM projects WHERE id=%s", (project_id,)
        ).fetchone()["kind"] in {"module", "design"}:
            raise DesignError("not_module_case", "Mở thiết kế module để tạo, duyệt và chạy ca 2S1P của revision.")
        if method == "start_simulation":
            from ..simulations import StartSimulation, utc_now
            try:
                solver = StartSimulation.model_validate({key: val for key, val in body.items() if key != "device"}).solver
            except ValueError:
                raise DesignError("invalid_params", "Chọn ca mô phỏng đã đăng ký.") from None
            jobs.require_solver(solver)
            revision = project(project_id).repository.get_study().revision_id
            device = None
            if solver == "simscape":
                try:
                    requested = UUID(str(body["device"])) if body.get("device") else None
                except ValueError:
                    raise DesignError("invalid_params", "Mã máy chạy Simscape không hợp lệ.") from None
                device = host_worker.native_device(user["id"], requested)
                if not device:
                    raise DesignError("runtime_missing", "Chạy Simscape từ desktop Windows có MATLAB.")
            run = chat.send(conn, project_id, user, chat.Send(clientMessageId=uuid4(), text=f"/{solver}", device=device))
        elif method == "get_simulations":
            latest = {item["solver"]: item for item in project(project_id).simulations.status()}
            rows = conn.execute("""SELECT r.id,r.created_at,j.kind,j.payload FROM runs r JOIN jobs j ON r.id=j.run_id
                                   WHERE r.project_id=%s AND r.status IN ('queued','running')
                                   AND j.kind IN ('pybamm','openfoam','simscape')""", (project_id,)).fetchall()
            for row in rows:
                latest[row["kind"]] = {"id": row["id"], "solver": row["kind"], "state": "running",
                                       "startedAt": row["created_at"], "studyRevisionId": row["payload"]["revision"]}
            return list(latest.values())
        else:
            return technical(project_id, method, body)
    notify()
    return {"id": run["id"], "solver": solver, "state": "running", "startedAt": utc_now(), "studyRevisionId": revision}


@app.post("/v1/simscape/claim")
def claim_simscape(body: SimscapeClaim, authorization: Authorization = None):
    with connect() as conn:
        user = auth.authenticate(conn, authorization)
    row = jobs.claim("simscape", user["id"], body.device, body.profile)
    return {key: row[key] for key in ("id", "run_id", "lease")} if row else None


@app.post("/v1/simscape/{run_id}/{job_id}")
def update_simscape(run_id: UUID, job_id: int, body: SimscapeEvent, authorization: Authorization = None):
    if body.action == "completed" and not body.result:
        raise DesignError("invalid_params", "Thiếu kết quả mô phỏng.")
    with connect() as conn:
        jobs.simscape_update(conn, run_id, job_id, body, auth.authenticate(conn, authorization)["id"])
    if body.action == "completed":
        notify()
    return {}


def technical(project_id, method, body):
    rpc = project(project_id)
    if method in {"start_research", "send_research_message"}:
        body = {**body, "useChatGPT": False} if method == "start_research" else body
    if method in {"import_step", "export_cad_report"}:
        with TemporaryDirectory(prefix="studio-cad-") as workspace:
            work = Path(workspace)
            if method == "export_cad_report":
                fmt = body.get("format")
                if fmt not in ("pdf", "dxf", "csv"):
                    raise DesignError("invalid_params", "Chọn PDF, DXF hoặc CSV.")
                target = work / ("report." + fmt)
                invoke(rpc, method, {**body, "path": str(target)})
                return {"bytes": b64encode(target.read_bytes()).decode("ascii")}
            name, encoded = body.get("name"), body.get("bytes")
            if (not isinstance(name, str) or not isinstance(encoded, str) or len(encoded) > 22_369_624
                    or not 1 <= len(name) <= 250 or any(c in name for c in '\\/:<>|"?*')):
                raise DesignError("invalid_params", "Tệp STEP không hợp lệ hoặc vượt quá 16 MiB.")
            try:
                step = b64decode(encoded, validate=True)
            except ValueError:
                raise DesignError("invalid_params", "Tệp STEP không hợp lệ.") from None
            target = work / name
            if target.suffix.lower() not in (".step", ".stp"):
                raise DesignError("invalid_step_extension", "Chọn tệp .step hoặc .stp.")
            target.write_bytes(step)
            return invoke(rpc, method, {k: v for k, v in body.items() if k not in ("name", "bytes")} | {"path": str(target)})
    return invoke(rpc, method, body)


def invoke(rpc, method, params):
    return invoke_validated(rpc.dispatch, Request(id=1, method=method, params=params))


def invoke_validated(function, *args):
    from pydantic import ValidationError

    try:
        return function(*args)
    except ValidationError:
        raise DesignError("invalid_params", "Dữ liệu kỹ thuật không hợp lệ.") from None
