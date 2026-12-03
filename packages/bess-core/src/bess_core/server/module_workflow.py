"""Project module drafts, publication and registered simulation results."""

from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, FiniteFloat

from ..models import DesignError, Fixture, Identifier, Model, SetEndpoint
from ..checks import evaluate
from ..control_design import control_artifacts
from ..electrical_design import bom_csv, netlist_artifact
from ..electrical_sample import bess_sample
from ..thermal_exchange import heat_exchange
from ..module_design import reference_module
from ..repository import apply_operation, validate_fixture
from ..simulations import SolverResult
from .engineering import fixtures, project
from .jobs import LEASE_SECONDS
from .chat import close
from .database import event


JsonUuid = Annotated[UUID, Field(strict=False)]


class Requirements(Model):
    initial_soc: Annotated[FiniteFloat, Field(gt=0.2, le=0.9)]
    discharge_current_a: Annotated[FiniteFloat, Field(gt=0, le=5)]
    ambient_temperature_c: Annotated[FiniteFloat, Field(ge=15, le=35)]
    duration_s: Annotated[int, Field(ge=10, le=1800)]


class Change(Model):
    action: Literal["propose", "approve", "run"]
    expected_revision_id: Identifier
    workflow_id: JsonUuid | None = None
    requirements: Requirements | None = None
    device: JsonUuid | None = None
    draft_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class SampleCreate(Model):
    expected_revision_id: Identifier


class SampleEdit(SampleCreate):
    workflow_id: JsonUuid
    draft_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    operation: SetEndpoint


class ConceptExport(Model):
    workflow_id: JsonUuid
    expected_revision_id: Identifier
    draft_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    format: Literal["step", "pdf", "dxf"]


class ConceptScope(Model):
    workflow_id: JsonUuid
    expected_revision_id: Identifier
    draft_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class WorkerClaim(Model):
    device: JsonUuid


class ConceptWorkerClaim(WorkerClaim):
    visual_only: bool = False


class WorkerResult(Model):
    input_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    result: SolverResult
    traces: Annotated[list[Annotated[list[FiniteFloat], Field(min_length=11, max_length=35)]],
                      Field(min_length=11, max_length=1801)]
    runtime: dict


class WorkerUpdate(Model):
    lease: JsonUuid
    status: Literal["heartbeat", "completed", "failed"]
    result: WorkerResult | None = None
    error: Annotated[str, Field(max_length=2000)] | None = None


def module_project(conn, project_id, *, lock=False):
    query = "SELECT title,kind FROM projects WHERE id=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (project_id,)).fetchone()
    if not row or row["kind"] not in {"module", "design"}:
        raise DesignError("not_module_project", "Hãy mở dự án Thiết kế module để sử dụng quy trình 2S1P.")
    return row


def latest(conn, project_id, *, lock=False):
    query = ("SELECT * FROM module_workflows WHERE project_id=%s "
             "ORDER BY sequence DESC LIMIT 1")
    return conn.execute(query + (" FOR UPDATE" if lock else ""), (project_id,)).fetchone()


def pack_manifest(revision, design, review=None, components=None, facts=None, *, canonical=False):
    data = {"kind": "pack", "revisionId": revision, "design": design.model_dump(by_alias=True)}
    if review is not None:
        data["review"] = review
    if components is not None:
        data["components"] = components
    if facts is not None:
        data["facts"] = facts
    if canonical:
        from ..evidence_digest import canonical_digest

        data["inputSha256"] = canonical_digest(data)
    else:
        data["inputSha256"] = sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return data


def workflow_design(repo, row, title):
    manifest = row["manifest"]
    if manifest.get("kind") in {"pack", "electrical-sample"}:
        return Fixture.model_validate(manifest["design"])
    return reference_module(repo.study_id, title, manifest["cells"])


def status(revision, row):
    workflow = None
    if row:
        case = (row["pack_simulation"] or {}).get("case", {})
        workflow = {"id": row["id"], "revisionId": row["revision_id"], "status": row["status"],
                    "requirements": row["requirements"], "kind": (row["manifest"] or {}).get("kind", "reference"),
                    "caseHash": (row["manifest"] or {}).get("inputSha256") if row["approved_by"] or row["origin_run_id"] else None,
                    "result": row["result"], "error": row["error"], "updatedAt": row["updated_at"],
                    "stale": row["revision_id"] != revision, "isDraft": bool(row["origin_run_id"] and not row["approved_by"]),
                    "draftHash": row["draft_hash"], "baseRevisionId": (row["manifest"] or {}).get("revisionId"),
                    "review": (row["manifest"] or {}).get("review"),
                    "components": (row["manifest"] or {}).get("components"),
                    "facts": (row["manifest"] or {}).get("facts"),
                    "simulationSha256": case.get("inputSha256"),
                    "simulationConditions": {key: case[key] for key in ("caseId", "currentA", "durationS", "initialSoc", "ambientK")} if case else None,
                    "simulationRunId": row.get("solver_run_id"),
                    "heatAvailable": row["heat_exchange"] is not None, "heatAudit": row["heat_audit"]}
        if workflow["kind"] == "electrical-sample":
            workflow["isDraft"] = True
        if row["requirements"].get("layout") == "concept":
            review = row["manifest"]["review"]
            review = {key: value for key, value in review.items() if key != "referenceAnalyses"}
            if "visualMotion" in review:
                review = {**review, "layout": {**(review.get("layout") or {}), "visualMotion": review["visualMotion"]}}
            workflow["concept"] = review
    return {"revisionId": revision, "workflow": workflow}


def latest_self_check(conn, row):
    manifest = row["manifest"] or {}
    if manifest.get("kind") != "pack" or not row["draft_hash"]:
        return None
    evidence = conn.execute("""SELECT data - ARRAY['stage','label'] AS report FROM events
        WHERE project_id=%s AND kind='stage' AND data->>'stage'='cad_review'
        AND data->>'workflowId'=%s AND data->>'revisionId'=%s AND data->>'draftHash'=%s
        ORDER BY seq DESC LIMIT 1""", (row["project_id"], str(row["id"]), manifest["revisionId"], row["draft_hash"])).fetchone()
    return evidence["report"] if evidence else None


def read(conn, project_id, workflow_id=None):
    description = module_project(conn, project_id)
    repo = project(project_id).repository
    # A single statement reads the head and latest proposal from the same committed snapshot.
    schema = repo.path.schema  # Derived from and restricted to a UUID.
    row = conn.execute(f"""SELECT s.head_id, w.* FROM {schema}.study s LEFT JOIN LATERAL (
                           SELECT * FROM module_workflows WHERE project_id=%s AND (%s::uuid IS NULL OR id=%s)
                           ORDER BY sequence DESC LIMIT 1) w ON true WHERE s.id=%s""",
                       (project_id, workflow_id, workflow_id, repo.study_id)).fetchone()
    current = status(row["head_id"], row if row["id"] else None)
    if row["id"]:
        workflow = current["workflow"]
        if row["requirements"].get("layout") == "concept":
            from .concept_analysis import for_workflow

            workflow["conceptAnalysis"] = for_workflow(conn, row["id"])
            for index, analysis in enumerate(row["manifest"]["review"].get("referenceAnalyses", []), 1):
                receipt = analysis["receipt"]
                workflow["conceptAnalysis"].append({
                    "id": f"reference-{index}", "status": "reference", "revisionId": row["revision_id"],
                    "draftHash": row["draft_hash"],
                    **{key: value for key, value in analysis.items() if key != "receipt"},
                    **{key: receipt[key] for key in ("metrics", "checks", "preview", "inputSha256") if key in receipt},
                })
        if row["requirements"].get("powerstackCellFirst"):
            from .powerstack_workflow import pipeline_for, runs_for

            workflow["packRuns"] = runs_for(conn, row["id"], stale=workflow["stale"])
            cht = conn.execute("""SELECT result FROM module_cooling_results WHERE workflow_id=%s AND result ? 'packId'
                                  ORDER BY created_at DESC LIMIT 1""", (row["id"],)).fetchone()
            workflow["cht"] = cht["result"] if cht else None
            workflow["cabinetControl"] = row["cabinet_control"]
            workflow["pipeline"] = pipeline_for(conn, project_id, row["id"], workflow["packRuns"], workflow["cht"])
        if self_check := latest_self_check(conn, row):
            workflow["selfCheck"] = self_check
        if workflow["isDraft"]:
            design = workflow_design(repo, row, description["title"])
            snapshot = evaluate(design, row["revision_id"], 0)
            workflow["snapshot"] = snapshot.model_dump(by_alias=True)
        elif row["approved_by"]:
            snapshot = repo.get_revision(row["revision_id"])
        else:
            snapshot = None
        if snapshot is not None:
            workflow["netlist"] = netlist_artifact(snapshot, row["revision_id"])
            workflow["bomCsv"] = bom_csv(workflow["netlist"])
        workflow["coolingRuns"] = conn.execute(
            """SELECT c.run_id AS id, c.result - ARRAY['fieldSamples', 'fluidProperties', 'adapterSha256'] AS result
           FROM module_cooling_results c WHERE c.workflow_id=%s AND NOT c.result ? 'packId'
               ORDER BY c.created_at DESC, c.run_id DESC LIMIT 30""", (row["id"],)
        ).fetchall()
    if workflow_id:
        if not row["id"]:
            raise DesignError("unknown_workflow", "Không tìm thấy ca 2S1P trong dự án này.")
        return current
    from .rack_harness import latest_library

    if library := latest_library(conn, project_id):
        current["componentLibrary"] = library
    current["history"] = conn.execute(
        """SELECT id,revision_id AS "revisionId",status,updated_at AS "updatedAt" FROM module_workflows
           WHERE project_id=%s AND id<>%s AND (status IN ('completed','failed') OR manifest->>'kind' IN ('pack','electrical-sample'))
           ORDER BY sequence DESC LIMIT 20""",
        (project_id, row["id"]),
    ).fetchall()
    requirements = row["requirements"] or {}
    if requirements.get("assembly"):
        baseline = conn.execute(
            """SELECT id FROM module_workflows WHERE project_id=%s AND sequence<%s AND result IS NOT NULL
               AND requirements @> %s ORDER BY sequence DESC LIMIT 1""",
            (project_id, row["sequence"], Jsonb({key: requirements[key] for key in
             ("assembly", "seriesCells", "parallelCells", "cellLabel")})),
        ).fetchone()
        current["comparisonWorkflowId"] = baseline["id"] if baseline else None
    return current


def _cad_draft(conn, project_id, workflow_id, revision):
    row = conn.execute("SELECT * FROM module_workflows WHERE project_id=%s AND id=%s",
                       (project_id, workflow_id)).fetchone()
    if (not row or not row["origin_run_id"] or not row["manifest"]
            or revision not in {row["revision_id"], row["manifest"].get("revisionId")}):
        raise DesignError("workflow_conflict", "Mô hình CAD không khớp với bản nháp đang mở.")
    return row


def draft_cad(conn, project_id, workflow_id, revision, *, mesh_only=False):
    from ..cad import Cad

    row = _cad_draft(conn, project_id, workflow_id, revision)
    repo = project(project_id).repository
    snapshot = evaluate(workflow_design(repo, row, ""), revision, 0)
    if row["requirements"].get("powerstackCellFirst"):
        from ..powerstack_export import detailed_meshes

        return detailed_meshes(snapshot)
    if row["requirements"].get("layout") == "concept":
        from ..storage.concept_step import assets_for

        geometry, _ = Cad._evaluate(snapshot, 0, assets_for(conn, row), procedural_only=True, mesh_only=mesh_only)
    else:
        geometry, _ = Cad._evaluate(snapshot, 0, {})
    return geometry


def reference_controls(conn, project_id, workflow_id):
    module_project(conn, project_id)
    workflow = conn.execute("SELECT id,revision_id,draft_hash,manifest FROM module_workflows WHERE project_id=%s AND id=%s",
                            (project_id, workflow_id)).fetchone()
    if not workflow:
        raise DesignError("unknown_workflow", "Không tìm thấy ca 2S1P trong dự án này.")
    manifest = workflow["manifest"] or {}
    if manifest.get("kind") == "pack":
        raise DesignError("unknown_workflow", "Bản thiết kế này chưa có bộ điều khiển tham chiếu.")
    return {"workflowId": workflow["id"], "revisionId": workflow["revision_id"],
            "draftHash": workflow["draft_hash"], "netlist": manifest.get("nets"),
            **(manifest.get("controls") or control_artifacts())}


def reference_heat(conn, project_id, workflow_id):
    module_project(conn, project_id)
    row = conn.execute("SELECT heat_exchange FROM module_workflows WHERE project_id=%s AND id=%s AND status='completed'",
                       (project_id, workflow_id)).fetchone()
    if not row or not row["heat_exchange"]:
        raise DesignError("unknown_workflow", "Lượt này chưa có dữ liệu nhiệt đã xác minh.")
    return row["heat_exchange"]


def cooling_result(conn, project_id, run_id):
    row = conn.execute("""SELECT c.run_id AS id, c.result, w.id AS "workflowId"
        FROM module_cooling_results c JOIN module_workflows w ON w.id=c.workflow_id
        WHERE w.project_id=%s AND c.run_id=%s""", (project_id, run_id)).fetchone()
    if not row:
        raise DesignError("unknown_run", "Không tìm thấy kết quả làm mát trong dự án này.")
    return row


def compile_requirements(revision, requirements):
    from ..integrations.simscape_module import compile_case

    return compile_case(fixtures(), revision_id=revision, current_a=requirements["dischargeCurrentA"],
                        duration_s=requirements["durationS"], initial_soc=requirements["initialSoc"],
                        ambient_k=requirements["ambientTemperatureC"] + 273.15)


def queue_draft(conn, run, requirements):
    project_id = run["project_id"]
    repo = project(project_id).repository
    with repo.path.in_transaction(conn, write=True) as technical:
        revision = technical.execute("SELECT head_id FROM study WHERE id=?", (repo.study_id,)).fetchone()[0]
    if existing := conn.execute("SELECT id FROM module_workflows WHERE origin_run_id=%s", (run["id"],)).fetchone():
        return existing["id"]
    active = latest(conn, project_id, lock=True)
    if active and active["status"] in {"queued", "running"}:
        raise DesignError("workflow_conflict", "Dự án đang có ca Simscape chưa hoàn tất.")
    manifest = compile_requirements(revision, requirements)
    workflow = uuid4()
    conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,status,
                    runner_id,device,origin_run_id,draft_hash) VALUES (%s,%s,%s,%s,%s,%s,'queued',%s,%s,%s,%s)""",
                 (workflow, project_id, revision, run["user_id"], Jsonb(requirements), Jsonb(manifest),
                  run["user_id"], run["device"], run["id"], manifest["inputSha256"]))
    return workflow


def queue_pack_draft(conn, run, requirements):
    from ..pack_design import PackRequirements, compile_pack
    from ..pack_review import verify_pack

    project_id = run["project_id"]
    description = module_project(conn, project_id, lock=True)
    repo = project(project_id).repository
    with repo.path.in_transaction(conn, write=True) as technical:
        revision = technical.execute("SELECT head_id FROM study WHERE id=?", (repo.study_id,)).fetchone()[0]
    if existing := conn.execute("SELECT id,manifest FROM module_workflows WHERE origin_run_id=%s", (run["id"],)).fetchone():
        return existing["id"], existing["manifest"].get("review")
    active = latest(conn, project_id, lock=True)
    if active and active["status"] in {"queued", "running"}:
        raise DesignError("workflow_conflict", "Dự án đang có ca Simscape chưa hoàn tất.")
    parameters = PackRequirements.model_validate(requirements)
    event(conn, run, "stage", {"stage": "cad", "label": "Dựng khối CAD và kiểm kích thước, đầu cực, tuyến dây"})
    attempts = []
    for lift in (False, True):
        design = compile_pack(repo.study_id, description["title"], parameters, lift_routes=lift)
        validate_fixture(design)
        checks = verify_pack(design, parameters, revision)
        failed = [check["id"] for check in checks if check["status"] == "fail"]
        attempts.append({"raisedRoutes": lift, "failed": failed})
        if failed != ["cad.routes"]:
            break
        if not lift:
            event(conn, run, "stage", {"stage": "cad", "label": "Tuyến chạm thân cell, đang tách tuyến khỏi mặt cell rồi kiểm lại"})
    manifest = pack_manifest(revision, design, {"version": 1, "attempts": attempts, "checks": checks})
    workflow = uuid4()
    conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,status,
                    origin_run_id,draft_hash) VALUES (%s,%s,%s,%s,%s,%s,'proposed',%s,%s)""",
                 (workflow, project_id, revision, run["user_id"], Jsonb(requirements), Jsonb(manifest),
                  run["id"], manifest["inputSha256"]))
    return workflow, manifest["review"]


def electrical_sample(conn, project_id, user_id, *, create_revision=None, edit=None, preview=False):
    description = module_project(conn, project_id, lock=not preview)
    repo = project(project_id).repository
    revision = repo.get_study().revision_id
    row = latest(conn, project_id, lock=not preview)
    expected_revision = create_revision if edit is None else edit.expected_revision_id
    if revision != expected_revision:
        raise DesignError("revision_conflict", "Revision đã thay đổi. Hãy tải lại thiết kế.", currentRevisionId=revision)
    if edit is None:
        if row:
            raise DesignError("workflow_conflict", "Dự án đã có bản thiết kế.")
        design = bess_sample(repo.study_id)
    else:
        if (not row or row["id"] != edit.workflow_id or row["revision_id"] != revision
                or row["manifest"].get("kind") != "electrical-sample" or row["draft_hash"] != edit.draft_hash):
            raise DesignError("workflow_conflict", "Bản mẫu đã thay đổi. Hãy tải lại thiết kế.")
        design = workflow_design(repo, row, description["title"])
        apply_operation(design, edit.operation)
    validate_fixture(design)
    if preview:
        return evaluate(design, revision, 0).model_dump(by_alias=True)
    manifest = {"kind": "electrical-sample", "revisionId": revision, "design": design.model_dump(by_alias=True)}
    from ..evidence_digest import canonical_digest

    draft_hash = canonical_digest(manifest)
    if edit is None:
        conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,status,draft_hash)
                        VALUES (%s,%s,%s,%s,%s,%s,'proposed',%s)""",
                     (uuid4(), project_id, revision, user_id, Jsonb({}), Jsonb(manifest), draft_hash))
    else:
        conn.execute("""UPDATE module_workflows SET manifest=%s,draft_hash=%s,updated_at=now()
                        WHERE project_id=%s AND id=%s""", (Jsonb(manifest), draft_hash, project_id, row["id"]))
    return read(conn, project_id)


def change(conn, project_id, user_id, body):
    description = module_project(conn, project_id, lock=True)
    repo = project(project_id).repository
    with repo.path.in_transaction(conn, write=True) as technical:
        revision = technical.execute("SELECT head_id FROM study WHERE id=?", (repo.study_id,)).fetchone()[0]
    if revision != body.expected_revision_id:
        raise DesignError("revision_conflict", "Revision đã thay đổi. Hãy tải lại thiết kế.", currentRevisionId=revision)
    row = latest(conn, project_id, lock=True)
    if body.action == "propose":
        return propose(conn, project_id, user_id, body, row, revision)
    if not row or row["id"] != body.workflow_id or row["revision_id"] != revision:
        raise DesignError("workflow_conflict", "Đề xuất này không còn là bản hiện hành.")
    if (row["manifest"] or {}).get("kind") == "electrical-sample":
        raise DesignError("workflow_conflict", "Bản mẫu sơ đồ điện chỉ dùng để kiểm tra đấu nối.")
    if body.action == "approve":
        return approve(conn, repo, description["title"], body, user_id, row, revision)
    return queue(conn, body, user_id, row, revision)


def propose(conn, project_id, user_id, body, row, revision):
    if body.requirements is None:
        raise DesignError("invalid_params", "Cần nhập yêu cầu chạy module 2S1P.")
    if row and row["status"] in {"queued", "running"}:
        raise DesignError("workflow_conflict", "Ca hiện tại đang chạy.")
    requirements = body.requirements.model_dump(by_alias=True)
    # Check the solver's registered domain before accepting a proposal.
    manifest = compile_requirements(revision, requirements)
    if row and row["manifest"] == manifest and row["status"] == "proposed":
        return status(revision, row)
    if row and row["status"] in {"proposed", "approved"}:
        conn.execute("UPDATE module_workflows SET status='superseded',updated_at=now() WHERE id=%s", (row["id"],))
    new = conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,status)
                          VALUES (%s,%s,%s,%s,%s,%s,'proposed') RETURNING *""",
                       (uuid4(), project_id, revision, user_id, Jsonb(requirements), Jsonb(manifest))).fetchone()
    return status(revision, new)


def approve(conn, repo, title, body, user_id, row, revision):
    if row["manifest"].get("kind") == "pack":
        design = workflow_design(repo, row, title)
        review = row["manifest"].get("review")
        if (row["status"] not in {"proposed", "completed"} or row["approved_by"] or body.draft_hash != row["draft_hash"]
                or pack_manifest(revision, design, review, row["manifest"].get("components"),
                                 row["manifest"].get("facts"),
                                 canonical=bool(row["requirements"].get("powerstackCadVersion")
                                                or row["requirements"].get("layout") == "concept")) != row["manifest"]):
            raise DesignError("workflow_conflict", "Bản nháp đã thay đổi. Hãy tải lại trước khi duyệt.")
        if row["requirements"].get("layout") == "concept" and conn.execute("""SELECT 1 FROM runs
                WHERE id=%s AND status IN ('queued','running','awaiting_model','awaiting_input')""",
                (row["origin_run_id"],)).fetchone():
            raise DesignError("workflow_conflict", "Chờ lượt kiểm bản concept kết thúc trước khi phát hành.")
        if row["requirements"].get("layout") == "concept" and conn.execute("""SELECT 1 FROM concept_analysis
                WHERE workflow_id=%s AND kind IN ('structuralStatic','thermalSteady','simscape','openfoam')
                AND result @> '{"checks":[{"status":"fail"}]}'::jsonb""", (row["id"],)).fetchone():
            raise DesignError("workflow_conflict", "Bản concept còn phép kiểm mô phỏng chưa đạt.")
        if row["requirements"].get("layout") == "rack-pack-photo":
            raise DesignError("workflow_conflict", "Cần xác nhận thông số linh kiện và sơ đồ điện trước khi phát hành pack dạng rack.")
        if row["requirements"].get("layout") == "st255cs-2h":
            raise DesignError("workflow_conflict", "Bản tham chiếu PowerStack cần hồ sơ thiết kế và kiểm chứng trước khi phát hành.")
        if review and any(item["status"] == "fail" for item in review["checks"]):
            raise DesignError("workflow_conflict", "Bản nháp còn lỗi kiểm CAD hoặc kết nối điện.")
        self_check = latest_self_check(conn, row)
        if self_check and any(item["status"] == "fail" for item in self_check["checks"]):
            raise DesignError("workflow_conflict", "Bước tự kiểm CAD mới nhất còn lỗi. Kiểm tra lại trước khi phát hành.")
        if conn.execute("""SELECT 1 FROM jobs j JOIN runs r ON r.id=j.run_id WHERE r.project_id=%s
                             AND j.kind='openfoam' AND j.payload->>'coolingWorkflow'=%s AND r.status='running'""",
                        (row["project_id"], str(row["id"]))).fetchone():
            raise DesignError("workflow_conflict", "Chờ chuỗi mô phỏng hoàn tất trước khi phát hành.")
        if row["result"] and any(item["status"] == "fail" for item in row["result"]["checks"]):
            raise DesignError("workflow_conflict", "Ca Simscape còn phép kiểm chưa đạt.")
        if row["requirements"].get("assembly"):
            cooling = conn.execute("""SELECT result FROM module_cooling_results WHERE workflow_id=%s
                                     ORDER BY created_at DESC,run_id DESC LIMIT 1""", (row["id"],)).fetchone()
            if cooling and any(item["status"] == "fail" for item in cooling["result"]["checks"]):
                raise DesignError("workflow_conflict", "Ca OpenFOAM còn phép kiểm chưa đạt.")
        with repo.path.in_transaction(conn, write=True) as technical:
            new_revision = repo.revise(technical, design, expected=revision, request_id=str(row["id"]),
                                       request_json=body.model_dump_json(by_alias=True))
        saved = conn.execute("""UPDATE module_workflows SET approved_by=%s, revision_id=%s,
                                status='approved', updated_at=now() WHERE id=%s RETURNING *""",
                             (user_id, new_revision, row["id"])).fetchone()
        return status(new_revision, saved)
    if row["origin_run_id"]:
        if row["status"] != "completed" or row["approved_by"] or not row["result"]:
            raise DesignError("workflow_conflict", "Bản nháp cần kết quả mô phỏng trước khi duyệt.")
        manifest = compile_requirements(revision, row["requirements"])
        if body.draft_hash != row["draft_hash"] or manifest != row["manifest"]:
            raise DesignError("workflow_conflict", "Bản nháp đã thay đổi. Hãy tải lại trước khi duyệt.")
        if any(item["status"] == "fail" for item in row["result"]["checks"]):
            raise DesignError("workflow_conflict", "Bản nháp có phép kiểm chưa đạt.")
        design = reference_module(repo.study_id, title, manifest["cells"])
        with repo.path.in_transaction(conn, write=True) as technical:
            new_revision = repo.revise(technical, design, expected=revision, request_id=str(row["id"]),
                                       request_json=body.model_dump_json(by_alias=True))
        saved = conn.execute("UPDATE module_workflows SET approved_by=%s,revision_id=%s,updated_at=now() "
                             "WHERE id=%s RETURNING *", (user_id, new_revision, row["id"])).fetchone()
        return status(new_revision, saved)
    if row["status"] != "proposed":
        raise DesignError("workflow_conflict", "Chỉ có thể duyệt đề xuất đang chờ duyệt.")
    proposed_case = compile_requirements(revision, row["requirements"])
    if row["manifest"] != proposed_case:
        raise DesignError("workflow_conflict", "Dữ liệu ca thử đã thay đổi. Hãy gửi đề xuất mới để duyệt.")
    design = reference_module(repo.study_id, title, proposed_case["cells"])
    with repo.path.in_transaction(conn, write=True) as technical:
        approved_revision = repo.revise(technical, design, expected=revision,
                                       request_id=str(row["id"]), request_json=body.model_dump_json(by_alias=True))
    manifest = compile_requirements(approved_revision, row["requirements"])
    if manifest["registeredFilesSha256"] != proposed_case["registeredFilesSha256"]:
        raise DesignError("workflow_conflict", "Dữ liệu ca thử thay đổi trong khi duyệt. Hãy tạo đề xuất mới.")
    saved = conn.execute("""UPDATE module_workflows SET status='approved',approved_by=%s,revision_id=%s,
                            manifest=%s,updated_at=now() WHERE id=%s RETURNING *""",
                         (user_id, approved_revision, Jsonb(manifest), row["id"])).fetchone()
    return status(approved_revision, saved)


def queue(conn, body, user_id, row, revision):
    if row["origin_run_id"]:
        raise DesignError("workflow_conflict", "Dùng nút Thử lại trong Chat để chạy lại bản nháp.")
    if body.device is None:
        raise DesignError("runtime_missing", "Chạy ca 2S1P từ Studio trên Windows có MATLAB.")
    if row["status"] in {"queued", "running"} and (row["runner_id"], row["device"]) == (user_id, body.device):
        return status(revision, row)
    if row["status"] not in {"approved", "failed"}:
        raise DesignError("workflow_conflict", "Ca này phải được duyệt và sẵn sàng chạy.")
    saved = conn.execute("""UPDATE module_workflows SET status='queued',runner_id=%s,device=%s,
                            lease=NULL,lease_until=NULL,attempts=0,error=NULL,updated_at=now()
                            WHERE id=%s RETURNING *""", (user_id, body.device, row["id"])).fetchone()
    return status(revision, saved)


def queue_pack_simulation(conn, run, operating, *, expected_workflow=None, cooling=None):
    from ..integrations.simscape_pack import compile_case

    project_id = run["project_id"]
    description = module_project(conn, project_id, lock=True)
    repo = project(project_id).repository
    with repo.path.in_transaction(conn, write=True) as technical:
        revision = technical.execute("SELECT head_id FROM study WHERE id=?", (repo.study_id,)).fetchone()[0]
    row = latest(conn, project_id, lock=True)
    if (not row or not row["requirements"].get("assembly") or row["approved_by"]
            or row["revision_id"] != revision or (expected_workflow and row["id"] != expected_workflow)):
        raise DesignError("workflow_conflict", "Cần bản nháp lắp ráp 4S2P hiện hành để chạy Simscape.")
    if row["status"] in {"queued", "running"}:
        raise DesignError("workflow_conflict", "Bản nháp đang chạy Simscape.")
    if any(check["status"] == "fail" for check in row["manifest"]["review"]["checks"]):
        raise DesignError("workflow_conflict", "Cần xử lý lỗi CAD và kết nối trước khi chạy Simscape.")
    if not run["device"]:
        raise DesignError("runtime_missing", "Mở Studio trên máy Windows có MATLAB để chạy Simscape.")
    manifest = compile_case(fixtures(), revision_id=revision, draft_hash=row["draft_hash"],
                            design=workflow_design(repo, row, description["title"]),
                            current_a=operating["dischargeCurrentA"], duration_s=operating["durationS"],
                            initial_soc=operating["initialSoc"], ambient_k=operating["ambientTemperatureC"] + 273.15)
    if row["status"] == "completed":
        previous = row["pack_simulation"]["case"] if row["pack_simulation"] else None
        if (not cooling or previous != manifest or not row["heat_exchange"]
                or any(item["status"] == "fail" for item in row["result"]["checks"])):
            raise DesignError("workflow_conflict", "Bản nháp đã có ca Simscape. Mở kết quả hoặc dựng bản nháp mới để đổi đầu vào.")
        from . import cooling_jobs

        event(conn, run, "artifact", {"type": "simulation", "id": str(row["id"]), "revisionId": revision,
                                     "label": "Mở kết quả Simscape 4S2P đã kiểm"})
        cooling_jobs.queue(conn, run, cooling, repo=repo, revision=revision, expected_workflow=row["id"])
        return row["id"]
    conn.execute("""UPDATE module_workflows SET status='queued', runner_id=%s, device=%s, solver_run_id=%s,
                  pack_simulation=%s, attempts=0, lease=NULL, lease_until=NULL,error=NULL,updated_at=now()
                  WHERE id=%s""", (run["user_id"], run["device"], run["id"], Jsonb({"case": manifest, "cooling": cooling}), row["id"]))
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
    event(conn, run, "stage", {"stage": "solver", "label": "Đang chờ Simscape chạy module 4S2P"})
    return row["id"]


def claim(conn, user_id, device):
    row = conn.execute("""SELECT w.* FROM module_workflows w JOIN members m
                          ON w.project_id=m.project_id AND w.runner_id=m.user_id
                          WHERE w.status IN ('queued','running') AND w.runner_id=%s AND w.device=%s
                          AND (w.lease_until IS NULL OR w.lease_until<now()) AND m.role<>'viewer' AND w.attempts<3
                          ORDER BY w.sequence LIMIT 1 FOR UPDATE OF w SKIP LOCKED""", (user_id, device)).fetchone()
    if row is None:
        return None
    lease = uuid4()
    conn.execute("""UPDATE module_workflows SET status='running',lease=%s,
                    lease_until=now()+(%s*interval '1 second'),attempts=attempts+1,updated_at=now()
                    WHERE id=%s""", (lease, LEASE_SECONDS, row["id"]))
    manifest = row["pack_simulation"]["case"] if row["pack_simulation"] else row["manifest"]
    return {"id": row["id"], "lease": lease, "manifest": manifest, "caseHash": manifest["inputSha256"]}


def expire(conn, seconds):
    conn.execute("""UPDATE module_workflows SET status='failed',error='Mất kết nối MATLAB. Có thể thử lại ca này.',
                 lease=NULL,lease_until=NULL,updated_at=now() WHERE origin_run_id IS NULL AND status='running'
                 AND attempts>=3 AND lease_until<now()""")
    rows = conn.execute("""SELECT r.id AS run_id,w.id,w.origin_run_id,w.solver_run_id,w.pack_simulation
        FROM module_workflows w JOIN runs r ON r.id=COALESCE(w.solver_run_id,w.origin_run_id)
        WHERE r.status='running' AND w.status IN ('queued','running') AND
        ((w.status='queued' AND w.updated_at<now()-(%s*interval '1 second')) OR
         (w.attempts>=3 AND w.lease_until<now())) FOR UPDATE OF r SKIP LOCKED""", (seconds,)).fetchall()
    message = "Máy gửi yêu cầu chưa hoàn tất kết nối MATLAB. Hãy mở Studio trên máy chạy rồi thử lại."
    for row in rows:
        replaced = conn.execute("""UPDATE module_workflows SET status='failed',error=%s,lease=NULL,lease_until=NULL,updated_at=now()
            WHERE id=%s AND ((status='queued' AND updated_at<now()-(%s*interval '1 second')) OR
            (status='running' AND attempts>=3 AND lease_until<now())) RETURNING origin_run_id""",
            (message, row["id"], seconds)).fetchone()
        if replaced:
            complete_chat(conn, row, error=message)


def update(conn, workflow_id, user_id, body):
    origin = conn.execute("SELECT COALESCE(solver_run_id,origin_run_id) run_id FROM module_workflows WHERE id=%s", (workflow_id,)).fetchone()
    if origin and origin["run_id"]:
        conn.execute("SELECT id FROM runs WHERE id=%s FOR UPDATE", (origin["run_id"],))
    row = conn.execute("""SELECT w.* FROM module_workflows w JOIN members m
                          ON w.project_id=m.project_id AND w.runner_id=m.user_id
                          WHERE w.id=%s AND w.runner_id=%s AND m.role<>'viewer'
                          FOR UPDATE OF w FOR SHARE OF m""", (workflow_id, user_id)).fetchone()
    if row is None:
        raise DesignError("forbidden", "Bạn không có quyền xử lý lượt chạy này.")
    if row["status"] in {"completed", "failed"} and row["lease"] == body.lease and row["status"] == body.status:
        return
    valid = conn.execute("SELECT 1 FROM module_workflows WHERE id=%s AND status='running' "
                         "AND lease=%s AND lease_until>now()", (workflow_id, body.lease)).fetchone()
    if not valid:
        raise DesignError("lease_lost", "Lượt chạy MATLAB đã được chuyển sang lần xử lý khác.")
    if body.status == "heartbeat":
        conn.execute("UPDATE module_workflows SET lease_until=now()+(%s*interval '1 second') WHERE id=%s",
                     (LEASE_SECONDS, workflow_id))
        return
    result = None
    heat = None
    error = None
    pack = row["pack_simulation"]
    if body.status == "completed":
        from ..integrations.simscape_module import verify

        candidate = body.result
        manifest = pack["case"] if pack else row["manifest"]
        if candidate is None or candidate.input_sha256 != manifest["inputSha256"]:
            raise DesignError("invalid_result", "Kết quả không khớp với đầu vào Simscape đã khóa.")
        if pack and (manifest["draftHash"] != row["draft_hash"] or manifest["revisionId"] != row["revision_id"]):
            raise DesignError("invalid_result", "Kết quả Simscape thuộc bản CAD hoặc revision khác.")
        verified = verify(fixtures(), manifest, candidate.traces, candidate.runtime)
        result = Jsonb({**verified, "runtime": candidate.runtime})
        if pack:
            from ..integrations.simscape_pack import heat_exchange as pack_heat_exchange

            heat = Jsonb(pack_heat_exchange(manifest, candidate.traces))
        else:
            heat = Jsonb(heat_exchange(manifest, candidate.traces))
    else:
        error = body.error or "MATLAB không hoàn tất ca Simscape."
    conn.execute("""UPDATE module_workflows SET status=%s,error=%s,result=%s,heat_exchange=%s,lease_until=NULL,
                    updated_at=now() WHERE id=%s""", (body.status, error, result, heat, workflow_id))
    complete_chat(conn, row, error=error, checks=verified["checks"] if result else ())


def complete_chat(conn, row, *, error, checks=()):
    pack = row.get("pack_simulation")
    run_id = row.get("solver_run_id") or row["origin_run_id"]
    if not run_id:
        return
    run = conn.execute("SELECT * FROM runs WHERE id=%s AND status='running'", (run_id,)).fetchone()
    if not run:
        return
    if error:
        close(conn, run, "failed", error=error)
        return
    topology = "4S2P" if pack else "2S1P"
    event(conn, run, "artifact", {"type": "simulation", "id": str(row["id"]), "revisionId": row["revision_id"],
                                  "label": f"Mở kết quả Simscape {topology}"})
    failed = any(item["status"] == "fail" for item in checks)
    if pack and pack["cooling"] and not failed:
        from . import cooling_jobs

        repo = project(run["project_id"]).repository
        cooling_jobs.queue(conn, run, pack["cooling"], repo=repo, revision=row["revision_id"], expected_workflow=row["id"])
        return
    review = ("Bản nháp có phép kiểm chưa đạt. Hãy mở kết quả để xem mục cần sửa."
              if failed
              else ("Mở kết quả để xem phép kiểm số và thông số cần số đo độc lập."
                    if pack else "Người có quyền duyệt có thể phát hành bản thiết kế này."))
    close(conn, run, "completed", text=f"Simscape đã chạy bản nháp {topology}. " + review)
def draft_step(conn, project_id, workflow_id, revision, pack_id):
    from base64 import b64encode
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from ..powerstack_export import neutral_step
    from .powerstack_workflow import PACKS

    row = _cad_draft(conn, project_id, workflow_id, revision)
    if not row["requirements"].get("powerstackCellFirst") or (pack_id is not None and pack_id not in PACKS):
        raise DesignError("invalid_params", "Chọn pack trong bản nháp PowerStack để xuất STEP.")
    repo = project(project_id).repository
    filename = f"st255-{pack_id or 'cabinet'}.step"
    with TemporaryDirectory(prefix="bess-powerstack-step-") as directory:
        output = Path(directory) / filename
        neutral_step(workflow_design(repo, row, ""), output, pack_id=pack_id)
        if output.stat().st_size > 12_000_000:
            raise DesignError("invalid_params", "Tệp STEP tủ vượt dung lượng xuất. Chọn một pack.")
        raw = output.read_bytes()
        content = b64encode(raw).decode("ascii")
    return {"filename": filename, "encoding": "base64", "content": content, "sha256": sha256(raw).hexdigest()}


def export_concept(conn, project_id, body):
    from base64 import b64encode
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from ..cad import Cad
    from ..cad_exports import export_design
    from ..integrations.concept_step import export_step
    from ..storage.concept_step import assets_for

    row = _cad_draft(conn, project_id, body.workflow_id, body.expected_revision_id)
    if row["requirements"].get("layout") != "concept" or row["draft_hash"] != body.draft_hash:
        raise DesignError("workflow_conflict", "Xuất tệp từ bản concept và mã băm đang mở.")
    design = workflow_design(project(project_id).repository, row, "")
    assets = assets_for(conn, row)
    filename = f"bess-concept-{body.draft_hash[:10]}.{body.format}"
    if body.format == "step":
        with TemporaryDirectory(prefix="bess-concept-") as directory:
            target = Path(directory) / filename
            export_step(design, target, assets)
            raw = target.read_bytes()
    else:
        snapshot = evaluate(design, row["revision_id"], 0)
        geometry, _ = Cad._evaluate(snapshot, 0, assets, procedural_only=True)
        raw = export_design(body.format, design.title, row["revision_id"], [],
                            [p.model_dump(by_alias=True) for p in design.parts], geometry["projections"], [], cad_version=0)
    return {"filename": filename, "encoding": "base64", "content": b64encode(raw).decode("ascii"),
            "sha256": sha256(raw).hexdigest()}


def concept_knowledge(conn, project_id, body):
    from ..concept_design import interface_compatibility
    from ..knowledge import KnowledgeGraph

    row = _cad_draft(conn, project_id, body.workflow_id, body.expected_revision_id)
    if row["requirements"].get("layout") != "concept" or row["draft_hash"] != body.draft_hash:
        raise DesignError("workflow_conflict", "Đồ thị không khớp bản concept đang mở.")
    snapshot = evaluate(workflow_design(project(project_id).repository, row, ""), row["revision_id"], 0)
    review = row["manifest"]["review"]
    graph = KnowledgeGraph(fixtures() / "knowledge.json")
    root = graph.add("concept:" + str(row["id"]), "revision", snapshot.title, status="concept")
    graph.design(root, snapshot, {}, provenance="Bản concept Studio", status="concept")
    for part in snapshot.parts:
        if part.cad:
            graph.nodes["part:" + part.id]["material"] = part.cad.material
    interfaces = {}
    for component in row["manifest"]["components"]:
        key = graph.add("component:" + component["version"], "component", component["name"],
                        detail=component["description"], size=component["sizeM"], material=component["material"],
                        partCode=component["code"], status=component.get("observation"))
        for interface in component.get("interfaces", []):
            tag = graph.add(key + ":" + interface["id"], "interface", interface["id"].upper(),
                            detail=interface.get("description", interface["domain"]), status="insufficient")
            graph.join(key, tag, "contains")
            for candidate, spec in interfaces.setdefault(interface["domain"], []):
                relation = {"compatible": "compatible_mate", "incompatible": "incompatible_mate",
                            "unknown": "candidate_mate"}[interface_compatibility(interface, spec)]
                graph.join(tag, candidate, relation)
            interfaces[interface["domain"]].append((tag, interface))
    for part in snapshot.parts:
        if part.component_version:
            graph.join("part:" + part.id, "component:" + part.component_version, "uses_version")
    for variant in review["variants"]:
        key = graph.add("variant:" + variant["id"], "variant", variant["label"],
                        status="selected" if variant["id"] == review["selectedVariant"] else "candidate")
        graph.join(key, root, "variant_of")
    for source in review["sources"]:
        key = graph.add("source:" + source["id"], "source", source["title"], url=source["url"],
                        provenance=source["provider"], status=source["status"], sha256=source.get("sha256"),
                        detail=source.get("locator") or source.get("excerpt"))
        graph.join(root, key, "cites")
        if part_id := source.get("partId"):
            graph.join("part:" + part_id, key, "cites")
        elif candidate_kinds := set(source.get("candidateKinds", [])):
            for component in row["manifest"]["components"]:
                if component["kind"] in candidate_kinds:
                    graph.join("component:" + component["version"], key, "reference_candidate")
    for check in review["checks"]:
        key = graph.add("check:" + check["id"], "check", check["label"],
                        detail=check["detail"], status=check["status"])
        graph.join(root, key, "checks")
        for part_id in check.get("partIds", []):
            graph.join(key, "part:" + part_id, "checks")
    rows = conn.execute("SELECT id,part_id,kind,status,result FROM concept_analysis WHERE workflow_id=%s",
                        (row["id"],)).fetchall()
    for entry in rows:
        result = entry["result"] or {}
        kind = {"visual": "Ảnh render và đối chiếu", "structuralStatic": "Phân tích ứng suất và biến dạng",
                "thermalSteady": "Phân tích dẫn nhiệt", "simscape": "Simscape điện–nhiệt",
                "openfoam": "OpenFOAM làm mát", "mujoco": "Động học MuJoCo",
                "matlabControls": "Điều khiển BMS/EMS trong MATLAB",
                "matlabThermal": "Lan nhiệt trong MATLAB"}[entry["kind"]]
        key = graph.add("analysis:" + str(entry["id"]), "check", kind, status=entry["status"],
                        sha256=result.get("inputSha256"), target={"type": "part", "id": entry["part_id"]})
        graph.join("part:" + entry["part_id"], key, "checks")
    return {"revisionId": row["revision_id"], "workflowId": str(row["id"]), "draftHash": row["draft_hash"],
            "rootId": root, "nodes": list(graph.nodes.values()), "edges": graph.edges}


