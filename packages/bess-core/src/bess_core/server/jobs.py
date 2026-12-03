import json
import logging
from time import sleep
from uuid import uuid4

from langsmith import tracing_context

from ..chat_links import links_in
from ..models import DesignError
from . import chat_attachments, graph, oem_import
from .chat import ACTIVE, close
from .database import connect, enqueue, event, notify, setting
from .engineering import fixtures, project

LEASE_SECONDS = 45
MODEL_WINDOW = 600
HIDDEN_MODEL_PURPOSES = {"design_brief", "harness_plan", "harness_review", "rack_specialist", "powerstack_research",
                         "concept_brief", "concept_layout", "concept_visual_review", "research_scope", oem_import.PURPOSE}


def require_solver(kind):
    if kind == "pybamm" and (setting("BESS_ENABLE_PYBAMM") or "true").lower() not in {"true", "1"}:
        raise DesignError("solver_disabled", "PyBaMM đang tắt. Bật chế độ nghiên cứu cell để chạy ca này.")


def claim(kind, user=None, device=None, profile=None, *, match_profile=True, visual_only=False):
    lease = uuid4()
    with connect() as conn:
        row = conn.execute(
            """SELECT j.*,r.project_id,r.user_id,r.model,r.effort,r.text,r.status,r.profile,r.device
               FROM jobs j JOIN runs r ON r.id=j.run_id
               WHERE j.kind=%s AND r.status=ANY(%s) AND (j.lease_until IS NULL OR j.lease_until<now())
               AND ((j.kind<>'concept_analysis' AND NOT j.payload ? 'conceptAnalysisId') OR NOT EXISTS (
                    SELECT 1 FROM jobs earlier WHERE earlier.run_id=j.run_id AND (
                    (earlier.id<j.id AND (earlier.kind='concept_analysis' OR earlier.payload ? 'conceptAnalysisId'))
                    OR earlier.payload->>'purpose'='concept_visual_review' OR earlier.payload->>'step'='concept_refine')))
               AND (NOT %s OR EXISTS (SELECT 1 FROM concept_analysis a WHERE a.id::text=j.payload->>'analysisId'
                    AND a.kind='visual'))
               AND (%s::uuid IS NULL OR (r.user_id=%s AND r.device=%s AND
                    (NOT %s OR r.profile IS NOT DISTINCT FROM %s::uuid) AND EXISTS
                    (SELECT 1 FROM members m WHERE m.project_id=r.project_id AND m.user_id=r.user_id
                         AND m.role IN ('editor','reviewer','owner'))))
               ORDER BY j.id LIMIT 1 FOR UPDATE OF j SKIP LOCKED""",
            (kind, list(ACTIVE), visual_only, user, user, device, match_profile, profile),
        ).fetchone()
        if row:
            conn.execute("UPDATE jobs SET lease=%s,lease_until=now()+(%s*interval '1 second'),attempts=attempts+1 WHERE id=%s",
                         (lease, LEASE_SECONDS, row["id"]))
            row.update(lease=lease, attempts=row["attempts"] + 1)
            if kind == "model" and user is not None and row["payload"].get("purpose") not in {
                "harness_review", "research_scope", "research_summary",
            }:
                files = [item for item in chat_attachments.files(conn, row["run_id"]) if item.mime != "model/step"]
                if row["payload"].get("purpose") == "rack_specialist":
                    from .rack_harness import ROLES, stage

                    reference = row["payload"]["reference"]["sha256"]
                    files = [item for item in files if item.metadata()["sha256"] == reference][:1]
                    stage(conn, row | {"id": row["run_id"]}, row["payload"], "running",
                          ROLES[row["payload"]["role"]][0] + " · đang đối chiếu ảnh")
                elif row["payload"].get("purpose") == "concept_visual_review":
                    files = [item for item in files if item.mime.startswith("image/")]
                elif row["payload"].get("purpose") in {"concept_brief", "concept_layout"}:
                    files = []
                elif row["payload"].get("purpose") == oem_import.PURPOSE:
                    approved = {(item["name"], item["sha256"]) for item in row["payload"]["request"]["files"]}
                    files = [item for item in files if item.mime in oem_import.DRAWING_MIMES
                             and (item.name, item.metadata()["sha256"]) in approved]
                else:
                    row["payload"]["links"] = row["payload"].get("sourceLinks") or links_in(row["text"])
                row["payload"]["attachments"] = [item.wire() for item in files]
                if row["payload"].get("purpose") == "concept_layout":
                    row["payload"]["attachments"].extend(row["payload"].pop("visualAttachments", []))
                if photo := row["payload"].pop("oemPhoto", None):
                    row["payload"]["attachments"].append(photo)
    if row and kind == "model" and row["attempts"] > 1:
        with connect() as conn:
            run, _ = owned_job(conn, row["run_id"], row["id"], lease, user=user)
            event(conn, run, "reset", {})
    return row


def owned_job(conn, run_id, job_id, lease, *, user=None, expected="model"):
    run = conn.execute("SELECT * FROM runs WHERE id=%s FOR UPDATE", (run_id,)).fetchone()
    if not run or (user is not None and run["user_id"] != user):
        raise DesignError("forbidden", "Không có quyền xử lý tác vụ.")
    job = conn.execute("SELECT * FROM jobs WHERE id=%s AND run_id=%s AND lease=%s AND lease_until>now() FOR UPDATE",
                       (job_id, run_id, lease)).fetchone()
    if not job or run["status"] not in ACTIVE:
        raise DesignError("lease_lost", "Tác vụ đã dừng hoặc được chuyển sang lần xử lý khác.")
    if user is not None and job["kind"] != expected:
        raise DesignError("forbidden", "Không có quyền xử lý tác vụ.")
    if user is not None and not conn.execute(
        "SELECT 1 FROM members WHERE project_id=%s AND user_id=%s AND role IN ('editor','reviewer','owner')",
        (run["project_id"], user),
    ).fetchone():
        raise DesignError("forbidden", "Bạn không còn quyền thao tác trong dự án.")
    return run, job


def renew(conn, job_id):
    conn.execute("UPDATE jobs SET lease_until=now()+(%s*interval '1 second') WHERE id=%s", (LEASE_SECONDS, job_id))


def model_update(conn, run_id, job_id, lease, user, action, text=None):
    from ..agent_prompts import MODEL_OUTPUT_LIMIT

    run, job = owned_job(conn, run_id, job_id, lease, user=user)
    if len(text or "") > MODEL_OUTPUT_LIMIT and (action != "completed" or job["payload"].get("purpose") != "concept_layout"):
        raise DesignError("invalid_params", "Phản hồi Codex vượt giới hạn cho tác vụ này.")
    if job["payload"].get("purpose") == oem_import.PURPOSE and action in {"completed", "failed"}:
        oem_import.accept(conn, run, job, text if action == "completed" else None)
        return
    if job["payload"].get("purpose") == "rack_specialist" and action in {"completed", "failed"}:
        from .rack_harness import finish_task

        finish_task(conn, run, job, text if action == "completed" else None)
        return
    if job["payload"].get("purpose") == "powerstack_research" and action in {"completed", "failed"}:
        from .powerstack_workflow import accept_model

        accept_model(conn, run, job, text if action == "completed" else None)
        return
    if job["payload"].get("purpose") == "concept_brief" and action in {"completed", "failed"}:
        accept_concept_brief(conn, run, job_id, job["payload"], text if action == "completed" else None)
        return
    if job["payload"].get("purpose") == "concept_layout" and action in {"completed", "failed"}:
        accept_concept_layout(conn, run, job_id, job["payload"], text if action == "completed" else None)
        return
    if job["payload"].get("purpose") == "concept_visual_review" and action in {"completed", "failed"}:
        from .concept_analysis import finish_visual_review

        finish_visual_review(conn, run, job_id, job["payload"], text if action == "completed" else None)
        return
    if action == "heartbeat":
        renew(conn, job_id)
    if action == "media":
        event(conn, run, "stage", {"stage": "media", "label": text})
        renew(conn, job_id)
    if action == "delta":
        if job["payload"].get("purpose") not in HIDDEN_MODEL_PURPOSES:
            event(conn, run, "delta", {"text": text})
        renew(conn, job_id)
    if action == "failed":
        if job["payload"].get("purpose") == "harness_review":
            finish_review(conn, run, job)
            return
        close(conn, run, "failed", error=text or "ChatGPT không hoàn tất yêu cầu.")
    if action == "completed":
        purpose = job["payload"].get("purpose")
        if purpose == "harness_review":
            finish_review(conn, run, job, text)
            return
        step = {"design_brief": "design_finish", "harness_plan": "harness_accept", "research_scope": "research_scope"}.get(purpose, "finish")
        payload = {"step": step, "text": text}
        if purpose == "harness_plan":
            payload["scope"] = job["payload"]["scope"]
        enqueue(conn, run, "graph", payload)
        conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
        conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (run_id,))


def finish_review(conn, run, job, text=None):
    enqueue(conn, run, "graph", {"step": "harness_finish", "text": text,
                                 "receipts": job["payload"]["receipts"], "scope": job["payload"]["scope"]})
    conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))


def accept_concept_brief(conn, run, job_id, payload, text):
    enqueue(conn, run, "graph", {"step": "concept_accept", "text": text,
                                  "scope": payload["scope"], "conceptBrief": payload["conceptBrief"]})
    conn.execute("DELETE FROM jobs WHERE id=%s", (job_id,))
    conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (run["id"],))


def accept_concept_layout(conn, run, job_id, payload, text):
    enqueue(conn, run, "graph", {"step": "concept_layout", "text": text, "context": payload["context"]})
    conn.execute("DELETE FROM jobs WHERE id=%s", (job_id,))
    conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (run["id"],))


def simscape_update(conn, run_id, job_id, body, user):
    run, job = owned_job(conn, run_id, job_id, body.lease, user=user, expected="simscape")
    if body.action == "heartbeat":
        renew(conn, job_id)
        return
    revision = job["payload"]["revision"]
    rpc = project(run["project_id"])
    record = {"id": str(run_id), "solver": "simscape", "studyRevisionId": revision,
              "startedAt": job["created_at"].isoformat()}
    from ..simulations import utc_now
    record["finishedAt"] = utc_now()
    if body.action == "failed":
        error = body.error or "MATLAB không hoàn tất ca Simscape."
        rpc.simulations.record_result(record | {"state": "failed", "error": error})
        close(conn, run, "failed", error=error)
        return
    from ..integrations.simscape import inputs, result as verify
    from ..simulations import input_digest

    directory = fixtures().resolve()
    paths = inputs(directory)
    data = json.loads(paths[0].read_bytes())
    candidate = body.result
    lines = candidate.series
    if (candidate.solver != "simscape" or candidate.fixture_id != data["id"]
            or input_digest(list(paths), directory.parent) != body.inputSha256
            or [line.id for line in lines] != ["cell-1", "cell-2", "cell-3"]
            or not all(line.x_unit == "s" and line.y_unit == "°C" for line in lines)
            or not (len(lines[0].points) == len(lines[1].points) == len(lines[2].points))):
        raise DesignError("invalid_result", "Kết quả không khớp ca Simscape đã đăng ký.")
    rows = []
    for a, b, c in zip(*(line.points for line in lines)):
        if a[0] != b[0] or a[0] != c[0]:
            raise DesignError("invalid_result", "Các chuỗi Simscape chưa dùng cùng mốc thời gian.")
        rows.append([a[0], a[1] + 273.15, b[1] + 273.15, c[1] + 273.15])
    result = verify(data, rows, {"version": candidate.solver_version}).model_dump(by_alias=True, exclude_none=True)
    rpc.simulations.record_result(record | {"state": "completed", "result": result, "inputSha256": body.inputSha256})
    event(conn, run, "artifact", {"type": "simulation", "id": str(run_id), "revisionId": revision,
                                   "label": "Mở kết quả Simscape"})
    enqueue(conn, run, "graph", {"step": "context", "context": {
        "description": "Đã chạy Simscape trên mẫu ba cell. Mở kết quả để xem truyền nhiệt và mô hình 3D.",
        "revisionId": revision, "metrics": result["metrics"], "checks": result["checks"], "inputSha256": body.inputSha256}})
    conn.execute("DELETE FROM jobs WHERE id=%s", (job_id,))


def context_for(run):
    from .powerstack_workflow import pending
    from .module_workflow import latest

    with connect() as conn:
        rows = conn.execute(
            """SELECT m.role,m.text FROM (SELECT id FROM runs WHERE project_id=%s AND status='completed'
                 ORDER BY created_at DESC LIMIT 12) r JOIN messages m ON m.run_id=r.id ORDER BY m.seq""",
            (run["project_id"],),
        ).fetchall()
        info = conn.execute("SELECT kind FROM projects WHERE id=%s", (run["project_id"],)).fetchone()
        has_brief = conn.execute("SELECT 1 FROM design_briefs WHERE project_id=%s", (run["project_id"],)).fetchone()
        attached = conn.execute("SELECT 1 FROM chat_attachments WHERE run_id=%s LIMIT 1", (run["id"],)).fetchone()
        waiting = info["kind"] == "design" and bool(pending(conn, run["project_id"]))
        workflow = latest(conn, run["project_id"]) if info["kind"] == "design" else None
        has_concept = bool(workflow and workflow["requirements"].get("layout") == "concept")
    question = run["text"] or "Hãy xem tài liệu đính kèm và tóm tắt những thông tin có thể xác định."
    fields = {"question": question, "model": run["model"], "history": rows,
              "project_kind": info["kind"], "has_reference": bool(attached or links_in(run["text"])),
              "powerstack_pending": waiting, "has_design_brief": bool(has_brief),
              "has_concept": has_concept,
              "powerstack_draft": bool(workflow and workflow["requirements"].get("powerstackCellFirst"))}
    return fields


def perform(conn, run, job, *, downloads=None):
    from ..models import Request

    payload = job["payload"]
    step = payload.get("step")
    if step == "start" and (command := oem_import.COMMAND.match(run["text"].lstrip())):
        oem_import.start(conn, run, run["text"].lstrip()[command.end():])
        return
    if step == "start" and oem_import.requested(run["text"]) and oem_import.start(conn, run, automatic=True):
        return
    if step == "research_scope":
        try:
            tool = graph.research_scope(run["text"], payload.get("text") or "")
        except ValueError:
            tool = None
        if tool is None:
            close(conn, run, "completed", text=graph.RESEARCH_CLARIFICATION)
        else:
            queue_research(conn, run, tool, project(run["project_id"]).repository.get_study().revision_id)
        return
    if step in {"concept_accept", "concept_layout", "concept_build", "concept_refine"}:
        from . import concept_workflow

        action = {"concept_accept": concept_workflow.accept, "concept_layout": concept_workflow.accept_layout,
                  "concept_build": concept_workflow.build, "concept_refine": concept_workflow.refine}[step]
        action(conn, run, payload | {"downloads": downloads} if downloads is not None else payload)
        return
    if step == "powerstack_build":
        from .powerstack_workflow import build

        build(conn, run, payload)
        return
    if step == "rack_assemble":
        from .rack_harness import assemble

        assemble(conn, run, payload)
        return
    if step in {"harness_accept", "harness_next", "harness_finish"}:
        from . import harness

        harness.resume(conn, run, payload)
        return
    if step == "design_finish":
        from .design_agent import accept_output

        accept_output(conn, run, payload["text"])
        return
    state = graph.execute(run, step, context_for(run) if step == "start" else
                          {"model_text": payload["text"]} if step == "finish" else {"context": payload["context"]})
    if state.get("research_request"):
        from ..agent_prompts import RESEARCH_SCOPE_PROMPT

        messages = [{"role": "developer", "content": RESEARCH_SCOPE_PROMPT + "\n" + json.dumps(graph.ResearchScope.model_json_schema())},
                    {"role": "user", "content": run["text"]}]
        conn.execute("UPDATE runs SET status='awaiting_model' WHERE id=%s", (run["id"],))
        event(conn, run, "stage", {"stage": "awaiting_model", "label": "Đang xác định phạm vi tra cứu"})
        enqueue(conn, run, "model", {"purpose": "research_scope", "messages": messages})
    elif state.get("concept_request"):
        from .concept_workflow import start

        start(conn, run)
    elif state.get("powerstack_request"):
        from .powerstack_workflow import start

        start(conn, run)
    elif state.get("rack_request"):
        from .rack_harness import start

        start(conn, run)
    elif state.get("harness_request"):
        from . import harness

        harness.start(conn, run)
    elif state.get("design_request"):
        from .design_agent import start

        start(conn, run)
    elif state.get("output"):
        close(conn, run, "completed", text=state["output"])
    elif state.get("prompt"):
        conn.execute("UPDATE runs SET status='awaiting_model' WHERE id=%s", (run["id"],))
        event(conn, run, "stage", {"stage": "awaiting_model", "label": "Đang chờ ChatGPT trên máy của người gửi"})
        enqueue(conn, run, "model", {"messages": state["prompt"]})
    elif tool := state.get("tool"):
        rpc = project(run["project_id"])
        snapshot = rpc.repository.get_study()
        revision = snapshot.revision_id
        name = tool["name"]
        if name == "knowledge":
            from ..knowledge import retrieve

            context = retrieve(rpc.knowledge(snapshot), run["text"])
            context["revisionId"] = revision
            if context["hits"]:
                event(conn, run, "artifact", {"type": "knowledge", "id": context["hits"][0],
                                               "revisionId": revision, "label": "Mở nút Tri thức"})
            enqueue(conn, run, "graph", {"step": "context", "context": context})
            return
        if name == "module":
            kind = conn.execute("SELECT kind FROM projects WHERE id=%s", (run["project_id"],)).fetchone()["kind"]
            if kind != "module":
                close(conn, run, "completed", text="Tạo hoặc mở dự án Thiết kế module để cấu hình và chạy ca Simscape 2S1P.")
                return
            from .module_workflow import latest

            workflow = latest(conn, run["project_id"])
            event(conn, run, "artifact", {"type": "module", "id": str(workflow["id"] if workflow else run["project_id"]),
                                           "revisionId": revision, "label": "Mở thiết kế module 2S1P"})
            close(conn, run, "completed", text="Mở Thiết kế module để xác nhận yêu cầu, duyệt revision và chạy Simscape. Ca cần SOC ban đầu, dòng xả, nhiệt độ môi trường và thời lượng.")
            return
        if name == "module_heat":
            from .module_workflow import latest

            workflow = latest(conn, run["project_id"])
            if not workflow or workflow["revision_id"] != revision or not workflow["heat_exchange"]:
                close(conn, run, "failed", error="Cần kết quả Simscape của bản thiết kế hiện hành để kiểm nguồn nhiệt.")
                return
            heat = workflow["heat_exchange"]
            if [part.get("partId") for part in heat.get("parts", [])] != ["cell-1", "cell-2"]:
                close(conn, run, "failed", error="Kiểm nguồn nhiệt cách nhiệt hiện dùng ca LG M50 2S1P đã đăng ký.")
                return
            event(conn, run, "stage", {"stage": "solver", "label": "Đã xếp hàng kiểm cân bằng nguồn nhiệt OpenFOAM"})
            conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
            enqueue(conn, run, "openfoam", {"revision": revision, "heatWorkflow": str(workflow["id"]),
                                             "heat": heat})
            return
        if name == "module_cooling":
            from . import cooling_jobs

            cooling_jobs.queue(conn, run, tool.get("command") or graph.folded(run["text"]), repo=rpc.repository, revision=revision)
            return
        if name in ("pybamm", "openfoam", "simscape"):
            if conn.execute("SELECT kind FROM projects WHERE id=%s", (run["project_id"],)).fetchone()["kind"] == "module":
                close(conn, run, "failed", error="Mở thiết kế module để nhập yêu cầu, duyệt và chạy ca 2S1P của revision.")
                return
            try:
                require_solver(name)
            except DesignError as exc:
                close(conn, run, "failed", error=str(exc))
                return
            if name == "simscape" and run["device"] is None:
                close(conn, run, "failed", error="Gửi yêu cầu Simscape từ Studio trên Windows có MATLAB.")
                return
            label = "Đang chờ MATLAB trên máy người gửi" if name == "simscape" else f"Đã xếp hàng {name}"
            event(conn, run, "stage", {"stage": "solver", "label": label})
            conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
            enqueue(conn, run, name, {"revision": revision})
        elif name == "research":
            queue_research(conn, run, tool, revision)
        elif name == "revision":
            study = rpc.dispatch(Request(id=1, method="get_study", params={}))
            description = f"Revision {revision}. Có {len(study.get('parts', []))} thiết bị và {len(study.get('issues', []))} vấn đề."
            event(conn, run, "artifact", {"type": "revision", "id": revision, "revisionId": revision, "label": "Mở revision " + revision})
            enqueue(conn, run, "graph", {"step": "context", "context": {
                "description": description, "revision": revision, "issues": study.get("issues", [])[:20],
                "cables": study.get("cables", [])[:10],
            }})
    else:
        close(conn, run, "failed", error="Studio không chọn được bước xử lý.")


def queue_research(conn, run, tool, revision):
    event(conn, run, "stage", {"stage": "research", "label": "Đang tra nguồn cơ quan ban hành"})
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
    enqueue(conn, run, "graph", {"step": "research", "tool": tool, "revision": revision})


def long_task(row, *, cancelled=None):
    payload = row["payload"]
    if row["kind"] == "openfoam" and payload.get("conceptAnalysisId"):
        from .concept_analysis import execute_openfoam

        return execute_openfoam(row, cancelled=cancelled)
    if row["kind"] == "openfoam" and payload.get("powerstackCHT"):
        from ..integrations.powerstack_cht import execute

        report = execute(payload["case"])
        return {"type": "module", "id": payload["powerstackCHT"], "panel": "simulation",
                "revisionId": payload["revision"], "label": "Mở trường nhiệt cold plate"}, report, None
    if row["kind"] == "graph":
        tool = payload["tool"]
        rpc = project(row["project_id"])
        revision = payload.get("revision") or rpc.repository.get_study().revision_id
        dossier = rpc.research.run_now({
            "country": tool["country"], "administrativeArea": tool["administrative_area"],
            "facilityType": tool["facility_type"], "useChatGPT": False, "question": row["text"][:2000],
        }, request_id=str(row["run_id"]))
        if dossier.get("status") not in ("reviewable", "approved", "applied"):
            raise DesignError("research_failed", "Không thể tra nguồn. Vui lòng thử lại.")
        sources = dossier["sources"]
        description = (f"Đã lưu {len(sources)} nguồn vào Hồ sơ áp dụng, chờ người phụ trách duyệt."
                       if sources else "Đã lưu hồ sơ tra cứu. Chưa tìm được nguồn đủ điều kiện để duyệt.")
        return {"type": "research", "id": dossier["id"], "revisionId": revision,
                "label": "Mở hồ sơ áp dụng"}, {"description": description, "bibliography": rpc.research.public_records(dossier)}, None
    if row["kind"] == "openfoam" and payload.get("coolingWorkflow"):
        from . import cooling_jobs

        output = cooling_jobs.execute(payload)
        fluid = "gió" if output["fluid"] == "air" else "nước"
        return {"type": "cooling", "id": str(row["run_id"]), "workflowId": payload["coolingWorkflow"],
                "revisionId": payload["revision"], "label": "Mở kết quả làm mát bằng " + fluid}, output, None
    if row["kind"] == "openfoam" and payload.get("heatWorkflow"):
        import subprocess
        import sys
        from tempfile import TemporaryDirectory
        from pathlib import Path

        script = fixtures().parent / "simulation/openfoam/verify_module_heat.py"
        if not script.is_file():
            raise DesignError("runtime_missing", "Bộ kiểm nguồn nhiệt LG M50 2S1P chưa có trong ảnh worker OpenFOAM.")
        try:
            with TemporaryDirectory(prefix="studio-heat-") as directory:
                source = Path(directory) / "heat.json"
                source.write_text(json.dumps(payload["heat"]), encoding="utf-8")
                completed = subprocess.run([sys.executable, script, source], capture_output=True, encoding="utf-8",
                                           timeout=45, check=True)
        except subprocess.TimeoutExpired as exc:
            raise DesignError("solver_timeout", "OpenFOAM chưa hoàn tất kiểm cân bằng nhiệt sau 45 giây.") from exc
        except subprocess.CalledProcessError as exc:
            logging.warning("Registered heat closure failed: %s", (exc.stderr or "")[-1600:])
            raise DesignError("solver_failed", "OpenFOAM không hoàn tất kiểm cân bằng nhiệt. Xem nhật ký worker.") from exc
        report = json.loads(completed.stdout)
        heat = payload["heat"]
        if (report.get("heatSha256") != heat["sha256"] or report.get("inputSha256") != heat["inputSha256"]
                or report.get("baseRevisionId") != heat["baseRevisionId"] or len(report.get("checks", [])) != 4):
            raise DesignError("invalid_result", "Kết quả OpenFOAM không khớp mã băm nguồn nhiệt.")
        return {"type": "simulation", "id": payload["heatWorkflow"], "revisionId": payload["revision"],
                "label": "Mở kiểm cân bằng nhiệt OpenFOAM"}, report, None

    from ..integrations.solvers import execute
    from ..simulations import utc_now

    output = execute(row["kind"], fixtures())
    result = output["result"]
    run_data = {"id": str(row["run_id"]), "solver": row["kind"], "studyRevisionId": payload["revision"],
                "state": "completed", "startedAt": row["created_at"].isoformat(), "finishedAt": utc_now(), **output}
    return ({"type": "simulation", "id": run_data["id"], "revisionId": payload["revision"], "label": "Mở kết quả " + row["kind"]},
            {"description": f"Đã chạy {row['kind']} trên fixture {result['fixtureId']}.",
             "checks": result["checks"], "metrics": result["metrics"], "inputSha256": output["inputSha256"]}, run_data)


def process(row):
    from threading import Event, Thread

    running = Event()
    invalid = Event()
    cancellable = row["kind"] == "openfoam" and bool(row["payload"].get("conceptAnalysisId"))
    oem = row["kind"] == "graph" and row["payload"].get("step") == oem_import.PURPOSE
    discovering = row["kind"] == "graph" and row["payload"].get("step") == oem_import.DISCOVERY

    def heartbeat():
        while not running.wait(1 if (cancellable or oem or discovering) else 10):
            try:
                with connect() as conn:
                    owned_job(conn, row["run_id"], row["id"], row["lease"])
                    renew(conn, row["id"])
            except DesignError:
                invalid.set()
                return
            except Exception:
                logging.exception("Could not renew task lease")

    thread = Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        with tracing_context(enabled=False):
            downloads = None
            if discovering:
                from .oem_discovery import discover

                payload = row["payload"]
                request = payload["request"]
                result = discover(request["model"], request["hardwareRevision"], domains=payload["domains"],
                                  source_urls=payload["sourceUrls"], cancelled=invalid.is_set)
                with connect() as conn:
                    run, job = owned_job(conn, row["run_id"], row["id"], row["lease"])
                    oem_import.accept_discovery(conn, run, job["payload"], result)
                    conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
                notify()
                return
            if oem:
                with connect() as conn:
                    run, _ = owned_job(conn, row["run_id"], row["id"], row["lease"])
                    files = chat_attachments.files(conn, run["id"])
                    event(conn, run, "stage", {"stage": "oem-verify", "status": "running",
                          "label": "Đang đối chiếu revision, đọc chữ trên ảnh khi cần và kiểm tra bản vẽ gốc",
                          "codexReviewed": row["payload"]["codexReviewed"]})
                design, evidence = oem_import.verify(row, files, cancelled=invalid.is_set)
                with connect() as conn:
                    run, job = owned_job(conn, row["run_id"], row["id"], row["lease"])
                    oem_import.finish(conn, run, job["payload"], design, evidence)
                notify()
                return
            if (row["kind"] == "graph" and row["payload"].get("step") == "concept_build"
                    and row["payload"]["brief"].get("architecture") != "cabinet"):
                from .concept_workflow import download_steps

                downloads = download_steps(row)
            if row["kind"] == "graph" and row["payload"].get("step") == "concept_sources":
                from .concept_workflow import accept_sources, run_sources

                brief = row["payload"]["brief"]
                urls = row["payload"].get("sourceUrls", ())
                exact = row["payload"].get("exactModel")
                cabinet = brief.get("architecture") in (None, "cabinet") and not exact
                with connect() as conn:
                    run, _ = owned_job(conn, row["run_id"], row["id"], row["lease"])
                    attachments = chat_attachments.files(conn, run["id"], submitted_only=True) if cabinet else ()
                    event(conn, run, "stage", {"taskId": "concept-sources", "stage": "concept-sources",
                              "status": "running", "label": "Đang tra nguồn công khai"})
                args = (row["project_id"], row["run_id"], row["payload"]["brief"], row["payload"].get("publicModel"))
                options = {}
                if oem := row["payload"].get("oemRequest"):
                    args += (oem,)
                if exact:
                    options = {"exact_model": exact, "source_urls": urls}
                result = run_sources(*args, **options)
                if cabinet and not invalid.is_set():
                    from .cabinet_evidence import collect_evidence

                    result["cabinetDocuments"] = collect_evidence(result["sources"], urls, attachments,
                                                                  include_visual=row["payload"].get("cabinetAppearance", False))
                with connect() as conn:
                    run, job = owned_job(conn, row["run_id"], row["id"], row["lease"])
                    accept_sources(conn, run, job["payload"], result)
                    conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
                notify()
                return
            if row["kind"] != "graph" or row["payload"].get("step") == "research":
                with connect() as conn:
                    run, _ = owned_job(conn, row["run_id"], row["id"], row["lease"])
                    event(conn, run, "stage", {"stage": "running", "label": "Đang xử lý " + ("tra cứu" if row["kind"] == "graph" else row["kind"])})
                artifact, context, simulation = (long_task(row, cancelled=invalid.is_set) if cancellable else long_task(row))
            else:
                artifact = None
            with connect() as conn:
                run, job = owned_job(conn, row["run_id"], row["id"], row["lease"])
                if artifact:
                    if simulation:
                        project(row["project_id"]).simulations.record_result(simulation)
                    event(conn, run, "artifact", artifact)
                    if job["payload"].get("conceptAnalysisId"):
                        from .concept_analysis import complete_openfoam

                        complete_openfoam(conn, run, job, context)
                    elif job["payload"].get("powerstackCHT"):
                        from .powerstack_workflow import finish_cht

                        finish_cht(conn, run, job["payload"], context)
                    elif job["payload"].get("coolingWorkflow"):
                        from . import cooling_jobs

                        cooling_jobs.complete(conn, run, job["payload"], context)
                    elif workflow_id := job["payload"].get("heatWorkflow"):
                        saved = conn.execute("""UPDATE module_workflows SET heat_audit=%s::jsonb
                            WHERE id=%s AND project_id=%s AND heat_exchange->>'sha256'=%s RETURNING id""",
                            (json.dumps(context), workflow_id, run["project_id"], context["heatSha256"])).fetchone()
                        if not saved:
                            raise DesignError("invalid_result", "Nguồn nhiệt từ ca Simscape đã thay đổi.")
                        close(conn, run, "completed", text="OpenFOAM đã kiểm cân bằng nguồn nhiệt trên hai cell cách nhiệt. "
                              "Mở kết quả để xem năng lượng và hai bước thời gian kiểm tra.")
                    elif job["payload"].get("design"):
                        from .design_agent import Brief, accept

                        accept(conn, run, Brief.model_validate(job["payload"]["brief"]), researched=True)
                    elif job["payload"].get("step") == "research" and run["model"]:
                        from ..agent_prompts import research_summary_messages

                        messages = research_summary_messages(context["bibliography"], [{"role": "user", "text": run["text"]}])
                        conn.execute("UPDATE runs SET status='awaiting_model' WHERE id=%s", (run["id"],))
                        event(conn, run, "stage", {"stage": "awaiting_model", "label": "Đang tóm tắt nguồn của lượt tra cứu"})
                        enqueue(conn, run, "model", {"purpose": "research_summary", "messages": messages})
                    elif job["payload"].get("step") == "research":
                        close(conn, run, "completed", text=context["description"])
                    else:
                        enqueue(conn, run, "graph", {"step": "context", "context": context})
                else:
                    if job["payload"].get("step") == "concept_refine":
                        # The completed refinement may close a run without scheduling another tool.
                        conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
                    perform(conn, run, job, downloads=downloads)
                conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
        notify()
    except Exception as exc:
        if isinstance(exc, DesignError) and exc.code == "lease_lost":
            return
        logging.exception("Worker task failed")
        try:
            with connect() as conn:
                run, _ = owned_job(conn, row["run_id"], row["id"], row["lease"])
                message = str(exc) if isinstance(exc, DesignError) else "Tác vụ không hoàn tất. Hãy thử lại."
                if row["payload"].get("conceptAnalysisId"):
                    from .concept_analysis import complete_openfoam

                    complete_openfoam(conn, run, row, None, error=message)
                    return
                if row["kind"] in ("pybamm", "openfoam") and not (
                    row["payload"].get("heatWorkflow") or row["payload"].get("coolingWorkflow") or row["payload"].get("powerstackCHT")
                ):
                    from ..simulations import utc_now

                    project(row["project_id"]).simulations.record_result({
                        "id": str(row["run_id"]), "solver": row["kind"], "state": "failed",
                        "startedAt": row["created_at"].isoformat(), "finishedAt": utc_now(),
                        "studyRevisionId": row["payload"]["revision"], "error": message[:3000],
                    })
                close(conn, run, "failed", error=message)
        except DesignError:
            pass
    finally:
        running.set()


def expire_waiting():
    from .module_workflow import expire
    from . import powerstack_workflow

    with connect() as conn:
        expire(conn, MODEL_WINDOW)
        powerstack_workflow.expire(conn, MODEL_WINDOW)
        rows = conn.execute(
            """SELECT r.*,j.kind,j.id AS job_id,j.payload FROM runs r JOIN jobs j ON j.run_id=r.id
               WHERE j.kind IN ('model','simscape','concept_analysis')
               AND j.created_at<now()-(%s*interval '1 second')
               AND (j.lease_until IS NULL OR j.lease_until<now()) FOR UPDATE OF r SKIP LOCKED""",
            (MODEL_WINDOW,),
        ).fetchall()
        for run in rows:
            if run["payload"].get("purpose") == "concept_visual_review":
                from .concept_analysis import finish_visual_review

                finish_visual_review(conn, run, run["job_id"], run["payload"], None)
                continue
            if run["kind"] == "concept_analysis":
                from .concept_analysis import finish

                entry = conn.execute("SELECT * FROM concept_analysis WHERE id=%s", (run["payload"]["analysisId"],)).fetchone()
                finish(conn, run, {"id": run["job_id"]}, entry, "insufficient", None,
                       "Máy Windows của người gửi chưa nhận hoặc đã mất kết nối với tác vụ.")
                continue
            if run["payload"].get("purpose") == "concept_brief":
                accept_concept_brief(conn, run, run["job_id"], run["payload"], None)
                continue
            if run["payload"].get("purpose") == "concept_layout":
                accept_concept_layout(conn, run, run["job_id"], run["payload"], None)
                continue
            if run["payload"].get("purpose") == "powerstack_research":
                powerstack_workflow.accept_model(conn, run, {"id": run["job_id"], "payload": run["payload"]}, None)
                continue
            if run["payload"].get("purpose") == "rack_specialist":
                from .rack_harness import finish_task

                finish_task(conn, run, {"id": run["job_id"], "payload": run["payload"]}, None)
                continue
            if run["payload"].get("purpose") == "harness_review":
                finish_review(conn, run, {"id": run["job_id"], "payload": run["payload"]})
                continue
            service = "MATLAB" if run["kind"] == "simscape" else "ChatGPT"
            close(conn, run, "failed", error=f"Máy của người gửi chưa kết nối để chạy {service}. Hãy kết nối và thử lại.")


def work(kind):
    from . import workspace_solver

    workspace_cases = workspace_solver.available_cases(workspace_solver.ROUTES.get(kind, ())) if workspace_solver.enabled() else ()
    workspace_worker_id = uuid4()
    redis_url = setting("BESS_REDIS_URL")
    wake = None
    while True:
        try:
            if kind == "graph":
                expire_waiting()
            if row := claim(kind):
                process(row)
                continue
            if workspace_cases and workspace_solver.pending(workspace_cases, workspace_worker_id):
                continue
            if redis_url:
                from redis import Redis

                if wake is None:
                    wake = Redis.from_url(redis_url, socket_connect_timeout=0.5, socket_timeout=2).pubsub()
                    wake.subscribe("bess:wake")
                wake.get_message(ignore_subscribe_messages=True, timeout=1)
            else:
                sleep(0.5)
        except Exception:
            if wake:
                wake.close()
                wake = None
            sleep(1)
