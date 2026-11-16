"""Studio's registered cell-to-cabinet workflow and per-pack run receipts."""

import json
import re
from typing import Annotated, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, FiniteFloat

from ..agent_prompts import BASE_VERSION
from ..models import DesignError, Model
from ..repository import validate_fixture
from .chat import close
from .database import enqueue, event

LAYOUT = "st255cs-2h"
CAD_VERSION = 2
PURPOSE = "powerstack_research"
RESEARCH = "https://zenodo.org/records/20813753"
PACKS = tuple(f"pack-{i}" for i in range(1, 5))
CAD_ONLY = re.compile(r"\b(?:chi\s+(?:(?:dung|lam|can)\s+)?cad|(?:doi|cho)\s+(?:du lieu\s+)?oem|du lieu oem truoc)\b")


class ResearchPlan(Model):
    mode: Literal["clarify", "design", "research"]
    reviewFocus: list[Literal["cell_variant", "thermal_boundary", "insulation", "mechanical", "controls", "site"]] = Field(max_length=6)


class PackReceipt(Model):
    input_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    traces: Annotated[list[Annotated[list[FiniteFloat], Field(min_length=323, max_length=323)]],
                      Field(min_length=2, max_length=400)]
    runtime: dict


class PackUpdate(Model):
    lease: Annotated[UUID, Field(strict=False)]
    status: Literal["heartbeat", "completed", "failed"]
    result: PackReceipt | None = None
    error: Annotated[str, Field(max_length=2000)] | None = None


def research_prompt(state):
    instructions = (
        "Evaluate the requested work for the registered case supplied in this request. Return JSON matching the schema. "
        "Use design if the request is for CAD only or OEM evidence is unavailable for the requested OEM simulation. "
        "Use research only if the user explicitly asks for the separate research case or accepts its evidence basis. "
        "Use clarify when a simulation is requested and that distinction is unresolved. Prioritize verification gaps "
        "from reviewFocus supported by the current inputs. Use the supplied sources as evidence."
    )
    return {"prompt": [{"role": "developer", "content": instructions + "\n"
                        + json.dumps(ResearchPlan.model_json_schema())},
                       {"role": "user", "content": json.dumps(
                           {"request": state["question"], **state["powerstack_context"]}, ensure_ascii=False)}]}


def decision(text):
    from .graph import folded

    text = folded(text)
    if re.search(CAD_ONLY, text):
        return "design"
    if re.search(r"\b(?:nghien cuu|bath|tham so 280|280\s*ah|research)\b", text):
        return "research"
    if re.search(r"\b(?:chay|mo phong|simulate|simscape|openfoam|bms|ems)\b", text):
        return "clarify"
    return "design"


def pending(conn, project_id):
    row = conn.execute("""SELECT e.data FROM events e JOIN runs r ON r.id=e.run_id
        WHERE e.project_id=%s AND e.kind='stage' AND e.data->>'stage'='powerstack_intent'
        AND (e.data->>'status'='accepted' OR r.status='completed')
        ORDER BY e.seq DESC LIMIT 1""", (project_id,)).fetchone()
    return row["data"] if row and row["data"].get("status") == "waiting" else None


def stage(conn, run, key, role, status, label, **data):
    event(conn, run, "stage", {"stage": "subagent", "taskId": key, "role": role,
                               "status": status, "label": label, **data})


def start(conn, run):
    from .. import powerstack
    from . import graph
    from .harness import pin, require_member

    require_member(conn, run)
    scope = pin(conn, run)
    linked = pending(conn, run["project_id"])
    resumed = linked and linked.get("scope") == scope
    text = (linked["request"] + "\n" if resumed else "") + run["text"]
    mode = decision(run["text"])
    if resumed and mode == "design" and not re.search(r"\b(?:cad|oem)\b", graph.folded(run["text"])):
        mode = "clarify"
    sources = powerstack.facts() + [
        {"name": "Mặt kết nối và nắp BMU", "value": "Sungrow O&M · Hình 5-7, 5-30–5-35",
         "url": "https://www.memodo.it/mwdownloads/5fa02cb35fdc593a99b39b5a3d5edec9",
         "basis": "Bố trí quan sát từ tài liệu bảo trì"},
        {"name": "HPPC và entropy LFP 280 Ah · University of Bath", "value": "Zenodo v2 · 20813753",
         "url": RESEARCH, "basis": "Ca nghiên cứu trên cell khác"}]
    conn.execute("UPDATE runs SET prompt_version=%s WHERE id=%s", (BASE_VERSION + ".powerstack-1", run["id"]))
    stage(conn, run, "sources", "research", "completed", "Đã đối chiếu danh mục nguồn OEM và dữ liệu thử công khai", sources=sources)
    payload = {"scope": scope, "mode": mode, "registeredCase": LAYOUT, "sources": sources, "request": text[:8000],
               "designOnly": bool(CAD_ONLY.search(graph.folded(run["text"])))}
    if run["model"]:
        from ..chat_links import links_in

        messages = graph.execute(run, PURPOSE, {"powerstack_context": payload, "question": text})["prompt"]
        conn.execute("UPDATE runs SET status='awaiting_model' WHERE id=%s", (run["id"],))
        stage(conn, run, "plan", "research", "running", "Agent đang phân tích nguồn và chọn luồng CAD hoặc mô phỏng")
        enqueue(conn, run, "model", {"purpose": PURPOSE, "messages": messages,
                                     "sourceLinks": [powerstack.MANUAL, *links_in(run["text"])[:1]], **payload})
    else:
        advance(conn, run, payload)


def accept_model(conn, run, job, text):
    payload = {key: job["payload"][key] for key in ("scope", "mode", "sources", "request", "designOnly")}
    if text:
        try:
            value = text.strip()
            if value.startswith("```") and value.endswith("```"):
                value = value.partition("\n")[2][:-3].strip()
            plan = ResearchPlan.model_validate_json(value)
            payload["reviewFocus"] = plan.reviewFocus
            # Explicit user choice and evidence gates take precedence over a model recommendation.
            if payload["mode"] == "design" and plan.mode == "clarify" and not payload["designOnly"]:
                payload["mode"] = "clarify"
            stage(conn, run, "plan-model", "research", "completed", "Agent đã trả kế hoạch đúng schema",
                  focus=plan.reviewFocus)
        except ValueError:
            stage(conn, run, "plan-model", "research", "failed",
                  "Kế hoạch mô hình không khớp schema · dùng luồng đăng ký của Studio")
    else:
        stage(conn, run, "plan-model", "research", "failed",
              "Không nhận được kế hoạch từ ChatGPT · dùng luồng đăng ký của Studio")
    conn.execute("DELETE FROM jobs WHERE id=%s", (job["id"],))
    advance(conn, run, payload)


def advance(conn, run, payload):
    conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (run["id"],))
    enqueue(conn, run, "graph", {"step": "powerstack_build", **payload})


def build(conn, run, payload):
    from .. import powerstack
    from .engineering import project
    from .harness import pin, require_member
    from .module_workflow import latest, module_project, pack_manifest

    project_id = run["project_id"]
    description = module_project(conn, project_id, lock=True)
    require_member(conn, run)
    scope = pin(conn, run)
    if scope != payload["scope"]:
        raise DesignError("workflow_conflict", "Bản thiết kế đã đổi. Hãy yêu cầu lại trên bản hiện hành.")
    if payload["mode"] == "clarify":
        event(conn, run, "stage", {"stage": "powerstack_intent", "status": "waiting", "scope": scope, "request": payload["request"]})
        close(conn, run, "completed", text="Tôi có thể dựng thiết kế từ kích thước công bố. Anh muốn chạy ca nghiên cứu "
              "64S1P bằng dữ liệu LFP 280 Ah của University of Bath, hay chỉ dựng CAD và chờ dữ liệu OEM của cell Sungrow?")
        return

    event(conn, run, "stage", {"stage": "powerstack_intent", "status": "accepted", "scope": scope})
    stage(conn, run, "plan", "research", "completed", "Chốt phạm vi thiết kế từng cell và pack",
          focus=payload.get("reviewFocus", []))
    current = latest(conn, project_id)
    revision = scope["revisionId"]
    repo = project(project_id).repository
    if (current and current["revision_id"] == revision and current["draft_hash"]
            and current["requirements"].get("powerstackCadVersion") == CAD_VERSION and not current["approved_by"]):
        from .module_workflow import workflow_design
        workflow, manifest = current["id"], current["manifest"]
        design = workflow_design(repo, current, description["title"])
        checks = manifest["review"]["checks"]
    else:
        design, entries, checks = powerstack.detailed(repo.study_id, description["title"])
        validate_fixture(design)
        review = {"version": 1, "attempts": [{"raisedRoutes": False,
                  "failed": [check["id"] for check in checks if check["status"] == "fail"]}], "checks": checks}
        manifest = pack_manifest(revision, design, review, entries, payload["sources"], canonical=True)
        workflow = uuid4()
        conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,
                        status,origin_run_id,draft_hash) VALUES (%s,%s,%s,%s,%s,%s,'proposed',%s,%s)""",
                     (workflow, project_id, revision, run["user_id"],
                      Jsonb({"layout": LAYOUT, "powerstackCellFirst": True, "powerstackCadVersion": CAD_VERSION}),
                      Jsonb(manifest), run["id"], manifest["inputSha256"]))
        event(conn, run, "stage", {"stage": "components", "label": f"Đã tạo kho với {len(entries)} định nghĩa linh kiện",
                                   "components": entries})
    scope = {"revisionId": revision, "workflowId": str(workflow), "draftHash": manifest["inputSha256"]}
    stage(conn, run, "cells", "cad", "completed", "Dựng cell LFP và lắp bốn pack 64S1P", **scope)
    blocked = any(check["status"] == "fail" for check in checks)
    stage(conn, run, "cad", "cad", "failed" if blocked else "completed",
          "Kiểm Open CASCADE và đối chiếu netlist", **scope)
    event(conn, run, "artifact", {"type": "module", "id": str(workflow), "revisionId": revision,
                                  "label": "Mở PowerStack · từng cell và pack"})
    if blocked or payload["mode"] == "design" or not run["device"]:
        message = ("Bản nháp còn lỗi CAD hoặc netlist. Mở Vấn đề để xem chi tiết." if blocked else
                   "Mở Studio Windows có MATLAB để chạy ca nghiên cứu." if payload["mode"] == "research" else
                   "CAD và netlist chi tiết đã lưu theo bản nháp. Có thể yêu cầu tiếp: Chạy ca nghiên cứu Bath 280 Ah.")
        close(conn, run, "completed", text=message)
        return
    schedule(conn, run, workflow, scope, design)


def schedule(conn, run, workflow, scope, design):
    from ..integrations.powerstack_simscape import compile_case
    from .engineering import fixtures

    for pack_id in PACKS:
        manifest = compile_case(fixtures(), revision_id=scope["revisionId"], draft_hash=scope["draftHash"],
                                design=design, pack_id=pack_id)
        receipt = conn.execute("""INSERT INTO pack_runs(id,workflow_id,run_id,pack_id,manifest,status)
            VALUES (%s,%s,%s,%s,%s,'queued') ON CONFLICT(workflow_id,pack_id) DO UPDATE SET
                run_id=excluded.run_id, status='queued', error=NULL, lease=NULL, lease_until=NULL, attempts=0,
                created_at=now() WHERE pack_runs.status IN ('failed','cancelled')
                AND pack_runs.manifest=excluded.manifest RETURNING id""",
            (uuid4(), workflow, run["id"], pack_id, Jsonb(manifest))).fetchone()
        if receipt:
            stage(conn, run, pack_id, "solver", "queued", pack_id.upper() + " · chờ ca Simscape nghiên cứu", **scope)
    if not conn.execute("SELECT 1 FROM pack_runs WHERE run_id=%s AND status='queued'", (run["id"],)).fetchone():
        existing = conn.execute("SELECT count(*) FROM pack_runs WHERE workflow_id=%s AND status='completed'",
                                (workflow,)).fetchone()["count"]
        if existing != len(PACKS):
            raise DesignError("workflow_conflict", "Ca đã đăng ký thay đổi. Tạo bản nháp mới để chạy với đầu vào mới.")
        queue_cht(conn, run, workflow, scope)
        return
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))


def runs_for(conn, workflow, *, stale):
    rows = conn.execute("""SELECT id,pack_id AS "packId",status,manifest->>'inputSha256' AS "inputSha256",
                          result,error
                          FROM pack_runs WHERE workflow_id=%s ORDER BY pack_id""", (workflow,)).fetchall()
    return [row | {"stale": stale} for row in rows]


def pipeline_for(conn, project_id, workflow, pack_runs, cht):
    steps = [
        {"id": key, "role": role, "status": "completed", "label": label}
        for key, role, label in (
            ("sources", "research", "Đối chiếu nguồn"),
            ("cells", "cad", "Dựng cell và lắp pack"),
            ("cad", "cad", "Kiểm CAD và topology"),
        )
    ]
    steps.extend({"id": row["packId"], "role": "solver", "status": row["status"],
                  "label": f"{row['packId'].upper()} · điện–nhiệt và BMU"} for row in pack_runs)
    if cht:
        status = "failed" if any(item["status"] == "fail" for item in cht["checks"]) else "completed"
        steps.append({"id": "cht", "role": "solver", "status": status, "label": "OpenFOAM · cold plate PACK-1"})
    elif job := conn.execute("""SELECT j.lease_until>now() AS active FROM jobs j JOIN runs r ON r.id=j.run_id
                                WHERE r.project_id=%s AND j.payload->>'powerstackCHT'=%s""",
                             (project_id, str(workflow))).fetchone():
        steps.append({"id": "cht", "role": "solver", "status": "running" if job["active"] else "queued",
                      "label": "OpenFOAM · cold plate PACK-1"})
    return {"steps": steps}


def claim(conn, user, device):
    row = conn.execute("""SELECT p.* FROM pack_runs p JOIN runs r ON r.id=p.run_id JOIN members m
                ON m.project_id=r.project_id AND m.user_id=r.user_id
                WHERE r.user_id=%s AND r.device=%s AND m.role<>'viewer' AND r.status='running'
                  AND p.status IN ('queued','running') AND p.attempts<3
                  AND (p.lease_until IS NULL OR p.lease_until<now())
                ORDER BY p.created_at,p.pack_id LIMIT 1 FOR UPDATE OF p SKIP LOCKED""", (user, device)).fetchone()
    if not row:
        return None
    lease = uuid4()
    conn.execute("""UPDATE pack_runs SET status='running',lease=%s,lease_until=now()+interval '45 seconds',
                    attempts=attempts+1 WHERE id=%s""", (lease, row["id"]))
    return {"id": row["id"], "lease": lease, "manifest": row["manifest"], "caseHash": row["manifest"]["inputSha256"]}


def update(conn, pack_run, user, body):
    from .engineering import fixtures
    from .harness import pin, require_member

    run = conn.execute("""SELECT r.* FROM runs r JOIN pack_runs p ON p.run_id=r.id
        WHERE p.id=%s AND r.user_id=%s FOR UPDATE OF r""", (pack_run, user)).fetchone()
    if not run:
        raise DesignError("forbidden", "Bạn không có quyền xử lý ca pack này.")
    require_member(conn, run)
    row = conn.execute("""SELECT p.*,w.revision_id,w.draft_hash,p.lease_until>now() AS current
                          FROM pack_runs p JOIN module_workflows w ON w.id=p.workflow_id
                          WHERE p.id=%s FOR UPDATE OF p""", (pack_run,)).fetchone()
    if row["lease"] == body.lease and row["status"] == body.status and body.status in ("completed", "failed"):
        return
    if run["status"] != "running" or row["status"] != "running" or row["lease"] != body.lease or not row["current"]:
        raise DesignError("lease_lost", "Lượt pack đã dừng hoặc chuyển sang worker khác.")
    if body.status == "heartbeat":
        if not conn.execute("""SELECT 1 FROM events WHERE run_id=%s AND kind='stage'
                               AND data->>'taskId'=%s AND data->>'status'='running' LIMIT 1""",
                            (run["id"], row["pack_id"])).fetchone():
            stage(conn, run, row["pack_id"], "solver", "running", row["pack_id"].upper() + " · MATLAB đang chạy")
        conn.execute("UPDATE pack_runs SET lease_until=now()+interval '45 seconds' WHERE id=%s", (pack_run,))
        return
    error, result = body.error, None
    if body.status == "completed":
        from ..integrations.powerstack_simscape import verify

        candidate, manifest = body.result, row["manifest"]
        scope = pin(conn, run)
        if (not candidate or candidate.input_sha256 != manifest["inputSha256"]
                or scope != {"revisionId": manifest["revisionId"], "draftHash": manifest["draftHash"],
                             "workflowId": str(row["workflow_id"])}):
            raise DesignError("invalid_result", "Kết quả thuộc đầu vào hoặc bản nháp khác.")
        result = verify(fixtures(), manifest, candidate.traces, candidate.runtime)
    else:
        error = error or "MATLAB không hoàn tất ca pack."
    finish(conn, run, row, body.status, result, error)


def finish(conn, run, row, status, result, error):
    conn.execute("UPDATE pack_runs SET status=%s,result=%s,error=%s,lease_until=NULL WHERE id=%s",
                 (status, Jsonb(result) if result is not None else None, error, row["id"]))
    stage(conn, run, row["pack_id"], "solver", status, row["pack_id"].upper() +
          (" · đã lưu kết quả" if status == "completed" else " · không hoàn tất"), error=error)
    if conn.execute("SELECT 1 FROM pack_runs WHERE run_id=%s AND status IN ('queued','running')", (run["id"],)).fetchone():
        return
    counts = conn.execute("""SELECT count(*) FILTER(WHERE status='completed') AS completed,
        count(*) FILTER(WHERE status='failed') AS failed FROM pack_runs WHERE workflow_id=%s""",
        (row["workflow_id"],)).fetchone()
    revision = row["manifest"]["revisionId"]
    event(conn, run, "artifact", {"type": "module", "id": str(row["workflow_id"]), "revisionId": revision,
                                 "panel": "simulation", "label": "Mở kết quả điện–nhiệt từng pack"})
    if counts["failed"]:
        close(conn, run, "failed", error=f"Đã lưu {counts['completed']} ca, {counts['failed']} ca chưa hoàn tất. "
              "Thử lại để chạy tiếp các pack còn thiếu.")
    else:
        queue_cht(conn, run, row["workflow_id"], {"revisionId": revision, "draftHash": row["manifest"]["draftHash"]})


def queue_cht(conn, run, workflow_id, scope):
    from ..integrations.powerstack_cht import compile_case
    from ..integrations.powerstack_simscape import verify_cabinet
    from .engineering import project
    from .module_workflow import workflow_design

    if conn.execute("SELECT 1 FROM module_cooling_results WHERE workflow_id=%s AND result ? 'packId'",
                    (workflow_id,)).fetchone():
        finalize(conn, run, " · đã có kết quả OpenFOAM")
        return
    workflow = conn.execute("SELECT * FROM module_workflows WHERE id=%s", (workflow_id,)).fetchone()
    if not workflow["cabinet_control"]:
        packs = conn.execute("SELECT result FROM pack_runs WHERE workflow_id=%s ORDER BY pack_id", (workflow_id,)).fetchall()
        try:
            controls = verify_cabinet([pack["result"] for pack in packs])
        except DesignError as error:
            controls = {"checks": [{"id": "powerstack.ems", "status": "insufficient", "detail": str(error)}]}
        conn.execute("UPDATE module_workflows SET cabinet_control=%s,updated_at=now() WHERE id=%s",
                     (Jsonb(controls), workflow_id))
    first = conn.execute("SELECT manifest,result FROM pack_runs WHERE workflow_id=%s AND pack_id='pack-1'",
                         (workflow_id,)).fetchone()
    if any(check["status"] == "fail" for check in first["result"]["checks"]):
        finalize(conn, run, " · chưa xếp OpenFOAM vì nguồn nhiệt chưa qua kiểm")
        return
    try:
        repo = project(run["project_id"]).repository
        case = compile_case(workflow_design(repo, workflow, ""), first["manifest"], first["result"]["heatExchange"])
    except (ValueError, KeyError, DesignError) as error:
        stage(conn, run, "cht", "solver", "failed", "Chưa xếp ca cold plate", error=str(error))
        finalize(conn, run, " · chưa chạy OpenFOAM")
        return
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
    stage(conn, run, "cht", "solver", "queued", "OpenFOAM · kiểm truyền nhiệt cold plate của PACK-1")
    enqueue(conn, run, "openfoam", {"revision": scope["revisionId"], "powerstackCHT": str(workflow_id), "case": case})


def finalize(conn, run, cooling):
    stage(conn, run, "review", "review", "completed", "Tổng hợp biên nhận mô phỏng theo bản nháp")
    close(conn, run, "completed", text="Đã lưu bốn ca Simscape 64S1P từ dữ liệu LFP 280 Ah và kết quả kiểm điều khiển"
          + cooling + ". Mở Mô phỏng để xem bằng chứng từng pack.")


def finish_cht(conn, run, payload, report):
    case = payload["case"]
    project_id = run["project_id"]
    # This worker only needs the pinned revision and hash; loading CAD here requires the graphical OCCT runtime.
    conn.execute("SELECT id FROM projects WHERE id=%s FOR UPDATE", (project_id,))
    if not conn.execute("""SELECT 1 FROM members WHERE project_id=%s AND user_id=%s
                           AND role IN ('editor','reviewer','owner') FOR SHARE""", (project_id, run["user_id"])).fetchone():
        raise DesignError("forbidden", "Bạn không còn quyền thao tác trong dự án.")
    schema = f"project_{project_id.hex}"
    head = conn.execute(f"SELECT head_id FROM {schema}.study WHERE id=%s", (str(project_id),)).fetchone()
    draft = conn.execute("""SELECT id,draft_hash FROM module_workflows WHERE project_id=%s
                            ORDER BY sequence DESC LIMIT 1""", (project_id,)).fetchone()
    if (not head or head["head_id"] != case["revisionId"] or not draft or str(draft["id"]) != payload["powerstackCHT"]
            or draft["draft_hash"] != case["draftHash"]):
        raise DesignError("workflow_conflict", "Bản nháp đã đổi khi OpenFOAM đang chạy.")
    if any(report[key] != case[key] for key in ("revisionId", "draftHash", "inputSha256", "packId", "simscapeSha256")):
        raise DesignError("invalid_result", "OpenFOAM trả kết quả thuộc ca khác.")
    conn.execute("INSERT INTO module_cooling_results(run_id,workflow_id,result) VALUES (%s,%s,%s)",
                 (run["id"], payload["powerstackCHT"], Jsonb(report)))
    stage(conn, run, "cht", "solver", "completed", "OpenFOAM · đã lưu trường nhiệt và kiểm hai mức lưới")
    failed = any(check["status"] == "fail" for check in report["checks"])
    finalize(conn, run, " · OpenFOAM đã chạy, có phép kiểm chưa đạt" if failed else " · đã chạy OpenFOAM trên cold plate PACK-1")


def expire(conn, seconds):
    rows = conn.execute("""SELECT p.*,r.project_id FROM pack_runs p JOIN runs r ON r.id=p.run_id
        WHERE r.status='running' AND ((p.status='queued' AND p.created_at<now()-(%s*interval '1 second')
                 AND NOT EXISTS(SELECT 1 FROM pack_runs active WHERE active.run_id=p.run_id AND active.status='running'
                                                                      AND active.lease_until>now()))
             OR (p.status='running' AND p.lease_until<now() AND p.attempts>=3))
        FOR UPDATE OF r,p SKIP LOCKED""", (seconds,)).fetchall()
    for row in rows:
        if not conn.execute("SELECT 1 FROM runs WHERE id=%s AND status='running'", (row["run_id"],)).fetchone():
            continue
        finish(conn, {"project_id": row["project_id"], "id": row["run_id"]}, row, "failed", None,
               "Máy Windows chưa nhận hoặc hoàn tất ca MATLAB. Mở Studio và thử lại.")
