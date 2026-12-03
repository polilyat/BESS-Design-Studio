"""Persist project-scoped runs and publish their versioned results transactionally."""
from contextlib import closing
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import StringIO
import json
import logging
import re
from pathlib import Path
from threading import Thread
from time import monotonic
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, StringConstraints, model_validator

from ..integrations import workspace_solver
from ..models import DesignError, Model
from ..simulations import SolverResult
from ..workspace_cases import CASES, CaseId
from .database import begin, connect, initialize
from . import solver_queue


SCHEMA = """
CREATE TABLE IF NOT EXISTS workspace_solver_job (
    id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    request_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    job_json TEXT NOT NULL,
    UNIQUE (actor, request_id)
);
CREATE INDEX IF NOT EXISTS workspace_solver_started ON workspace_solver_job(created_at DESC, id DESC);
"""
Token = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{8,80}$")]
Revision = Annotated[int, Field(ge=0)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Attribution = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Empty(Model):
    pass


class RunId(Model):
    run_id: Token


class ImportResult(Model):
    schema_version: Literal[1]
    source_locator: Attribution
    measurement_boundary: Attribution
    time_basis: Attribution
    coverage: Attribution
    result_sha256: Digest
    result_json: Annotated[str, StringConstraints(min_length=2, max_length=400_000)]


class Start(Model):
    request_id: Token
    design_revision: Revision
    cad_revision: Revision
    case_id: CaseId
    timeout_seconds: Annotated[int, Field(ge=1, le=240)] = 120
    imported: ImportResult | None = None

    @model_validator(mode="after")
    def source_is_explicit(self):
        if (self.case_id == "import") != (self.imported is not None):
            raise ValueError("Cần kết quả và nguồn khi nhập.")
        return self


class Retry(RunId):
    request_id: Token
    timeout_seconds: Annotated[int, Field(ge=1, le=240)] | None = None


class Export(RunId):
    format: Literal["json", "csv", "package"]


PARAMS = {"list_solver_jobs": Empty, "get_solver_job": RunId, "start_solver_job": Start,
          "cancel_solver_job": RunId, "retry_solver_job": Retry, "export_solver_job": Export}
READ = {"list_solver_jobs", "get_solver_job", "export_solver_job"}
ACTIVE = ("queued", "running")
QUOTA = 2


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def checksum(value):
    return sha256(encoded(value).encode("utf-8")).hexdigest()


def utc():
    return datetime.now(timezone.utc)


def head(conn):
    row = conn.execute("SELECT workspace_json FROM design_workspace_revision ORDER BY revision DESC LIMIT 1").fetchone()
    current = json.loads(row[0]) if row else {}
    return {"designRevision": current.get("designRevision", 0), "cadRevision": current.get("cadRevision", 0),
            "sha256": checksum(current["design"]) if "design" in current else None}


def csv_field(value):
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def export_files(result):
    source = encoded(result)
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("series_id", "x", "x_unit", "y", "y_unit"))
    for line in result["series"]:
        writer.writerows((csv_field(line["id"]), x, csv_field(line["xUnit"]), y, csv_field(line["yUnit"]))
                         for x, y in line["points"])
    return {"json": source, "csv": output.getvalue()}


class SolverJobs:
    def __init__(self, database, project_id, fixtures, *, external=False):
        self.external = external
        self.database = database
        self.project_id = project_id
        self.fixtures = fixtures or Path(__file__).resolve().parents[5] / "fixtures"
        initialize(database, SCHEMA)

    @staticmethod
    def read(conn, run_id):
        row = conn.execute("SELECT job_json FROM workspace_solver_job WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise DesignError("unknown_solver_job", "Không tìm thấy lượt tính trong dự án.")
        return json.loads(row[0])

    @staticmethod
    def save(conn, job):
        conn.execute("UPDATE workspace_solver_job SET job_json=? WHERE id=?", (encoded(job), job["runId"]))

    @staticmethod
    def fail(job, code, message):
        job.update(state="failed", finishedAt=utc().isoformat(), error={"code": code, "message": message})

    def current(self, job, current):
        applicable = current == job["snapshot"]
        return {key: value for key, value in job.items() if key not in {"input", "deadlineAt"}} | {
            "stale": not applicable,
            "currentRevision": current,
        }

    def dispatch(self, method, body, actor, role):
        if role not in {"viewer", "editor", "reviewer", "owner"} or not actor or (method not in READ and role == "viewer"):
            raise DesignError("forbidden", "Cần quyền thao tác lượt tính trong dự án.")
        params = PARAMS[method].model_validate(body)
        new = None
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=True)
            current = head(conn)
            rows = conn.execute("SELECT job_json FROM workspace_solver_job ORDER BY created_at DESC, id DESC LIMIT 100")
            recent = [json.loads(row[0]) for row in rows]
            for job in recent:
                if job["state"] in ACTIVE and job["deadlineAt"] <= utc().isoformat():
                    self.fail(job, "solver_timeout", "Quá thời gian chờ hoặc worker mất kết nối.")
                    self.save(conn, job)
            if method == "list_solver_jobs":
                return [self.current(job, current) for job in recent]
            if method in {"start_solver_job", "retry_solver_job"}:
                base, request = (None, params) if method == "start_solver_job" else (self.read(conn, params.run_id), None)
                if base:
                    if base["state"] not in {"failed", "cancelled"}:
                        raise DesignError("request_conflict", "Chỉ thử lại lượt đã lỗi hoặc đã hủy.")
                    request = Start.model_validate(base["input"] | {"requestId": params.request_id,
                            "timeoutSeconds": params.timeout_seconds or base["input"]["timeoutSeconds"]})
                response, created = self.submit(conn, current, recent, request, str(actor), base)
                new = response["runId"] if created else None
            else:
                job = self.read(conn, params.run_id)
                if method == "cancel_solver_job" and job["state"] in ACTIVE:
                    job.update(state="cancelled", finishedAt=utc().isoformat(), cancelledBy=str(actor))
                    self.save(conn, job)
                if method == "export_solver_job":
                    return self.export(job, params.format, current)
                response = job
        if new and not self.external:
            Thread(target=self.work, args=(new,), name="workspace-solver", daemon=True).start()
        return self.current(response, current)

    def submit(self, conn, current, recent, request, actor, base):
        values = request.model_dump(mode="json", by_alias=True, exclude_none=True)
        lineage = None if base is None else base["runId"]
        signature = checksum({"input": values, "retryOf": lineage})
        stored = conn.execute("SELECT request_hash,job_json FROM workspace_solver_job WHERE actor=? AND request_id=?",
                              (actor, request.request_id)).fetchone()
        if stored:
            if stored[0] != signature:
                raise DesignError("request_conflict", "Mã yêu cầu đã được dùng cho dữ liệu khác.")
            return json.loads(stored[1]), False
        if request.design_revision != current["designRevision"] or request.cad_revision != current["cadRevision"]:
            raise DesignError("revision_conflict", "Phiên bản thiết kế hoặc CAD đã thay đổi.", **current)
        active = [job for job in recent if job["state"] in ACTIVE]
        if len(active) >= QUOTA or any(job["caseId"] == request.case_id for job in active):
            raise DesignError("run_active", "Dự án đã có lượt ca này hoặc đã dùng hết hai chỗ chạy.")
        created = utc()
        case = CASES.get(request.case_id)
        source = "imported" if request.imported else "synthetic" if request.case_id == "illustrative" else "calculated"
        job = {"schemaVersion": 1, "runId": uuid4().hex, "projectId": self.project_id,
               "caseId": request.case_id, "title": case.title if case else "Kết quả khai báo", "sourceKind": source, "scope": "declared" if request.imported else "reference-fixture",
               "snapshot": current, "requestedBy": actor, "input": values, "state": "queued",
               "createdAt": created.isoformat(), "deadlineAt": (created + timedelta(seconds=request.timeout_seconds)).isoformat(),
               "timeoutSeconds": request.timeout_seconds, "retryOf": lineage, "measurementBoundary": case.boundary if case else "",
               "executionMode": "external-worker" if self.external else "inline",
               "rootRunId": base["rootRunId"] if base else None}
        if not job["rootRunId"]:
            job["rootRunId"] = job["runId"]
        conn.execute("INSERT INTO workspace_solver_job VALUES (?,?,?,?,?,?)",
                     (job["runId"], actor, request.request_id, signature, job["createdAt"], encoded(job)))
        if self.external:
            solver_queue.submit(conn, job)
        return job, True

    def finish_external(self, run_id, code, message):
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=True)
            job = self.read(conn, run_id)
            if job["state"] in ACTIVE:
                self.fail(job, code, message)
                self.save(conn, job)
            solver_queue.remove(conn, run_id)

    def work(self, run_id, *, worker_id=None):
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=True)
            job = self.read(conn, run_id)
            if job["state"] != "queued":
                if self.external:
                    solver_queue.remove(conn, run_id)
                return
            job.update(state="running", startedAt=utc().isoformat())
            if worker_id is not None:
                job["workerId"] = worker_id
            self.save(conn, job)
        remaining = (datetime.fromisoformat(job["deadlineAt"]) - utc()).total_seconds()
        deadline = monotonic() + remaining

        def interrupted():
            if monotonic() >= deadline:
                return True
            with closing(connect(self.database)) as conn:
                return self.read(conn, run_id)["state"] != "running"

        try:
            if interrupted():
                raise DesignError("solver_timeout", "Quá thời gian chờ.")
            candidate = job["input"].get("imported")
            if candidate:
                raw = candidate["resultJson"]
                if sha256(raw.encode("utf-8")).hexdigest() != candidate["resultSha256"]:
                    raise DesignError("artifact_hash_mismatch", "Mã SHA-256 của kết quả nhập không khớp.")
                result = SolverResult.model_validate_json(raw).model_dump(mode="json", by_alias=True)
                outcome = {key: candidate[key] for key in ("sourceLocator", "measurementBoundary", "timeBasis", "coverage")}
                outcome.update(inputSha256=checksum(candidate), solverRun=False)
            else:
                options = {"run_id": run_id} if self.external else {}
                output = workspace_solver.execute(job["caseId"], self.fixtures, interrupted, remaining, **options)
                result = SolverResult.model_validate(output["result"]).model_dump(mode="json", by_alias=True)
                case = CASES[job["caseId"]]
                if (result["solver"] != case.engine or result["fixtureId"] != case.fixture_id
                        or job["sourceKind"] == "calculated" and not re.fullmatch(r"[a-f0-9]{64}", output.get("inputSha256") or "")):
                    raise DesignError("invalid_result", "Kết quả hoặc mã đầu vào không khớp solver đã đăng ký.")
                outcome = {"inputSha256": output.get("inputSha256", checksum(result)),
                           "solverRun": job["sourceKind"] == "calculated",
                           "sourceLocator": "Studio registered fixture/" + result["fixtureId"],
                           "coverage": "Reference fixture channels only",
                           "timeBasis": case.axis}
            validate_series(result)
            if monotonic() >= deadline:
                raise DesignError("solver_timeout", "Lượt tính vượt thời gian chờ.")
            artifacts = [{"name": f"result.{fmt}", "sha256": sha256(content.encode("utf-8")).hexdigest(),
                          "bytes": len(content.encode("utf-8"))} for fmt, content in export_files(result).items()]
            outcome.update(result=result, artifactManifest=artifacts, state="succeeded", finishedAt=utc().isoformat())
        except Exception as error:
            if monotonic() >= deadline:
                error = DesignError("solver_timeout", "Lượt tính vượt thời gian chờ.")
            if isinstance(error, FileNotFoundError):
                error = DesignError("runtime_missing", "Không tìm thấy dữ liệu fixture hoặc runtime đã đăng ký.")
            if not isinstance(error, DesignError):
                logging.exception("Workspace solver failed")
                error = DesignError("invalid_result", "Solver không trả về kết quả có thể xác minh.")
            outcome = {}
            self.fail(outcome, error.code, str(error))
        with closing(connect(self.database)) as conn, conn:
            begin(conn, write=True)
            current = self.read(conn, run_id)
            if current["state"] == "running":
                self.save(conn, current | outcome)
            if self.external:
                solver_queue.remove(conn, run_id)

    @staticmethod
    def export(job, fmt, current):
        if job["state"] != "succeeded":
            raise DesignError("solver_result_unavailable", "Lượt tính chưa có dữ liệu để xuất.")
        files = export_files(job["result"])
        manifest = {record["name"]: record for record in job["artifactManifest"]}
        for extension, content in files.items():
            record = manifest.get(f"result.{extension}", {})
            raw = content.encode("utf-8")
            if sha256(raw).hexdigest() != record.get("sha256") or len(raw) != record.get("bytes"):
                raise DesignError("artifact_hash_mismatch", "Kết quả đã lưu không khớp manifest.")
        if fmt == "package":
            public = {key: value for key, value in job.items() if key not in {"input", "deadlineAt"}}
            content = encoded(public | {"stale": current != job["snapshot"], "currentRevision": current})
            name = f"{job['runId']}-evidence.json"
        else:
            content, name = files[fmt], f"{job['runId']}.{fmt}"
        raw = content.encode("utf-8")
        return {"filename": name, "sha256": sha256(raw).hexdigest(), "bytes": len(raw), "content": content}


def validate_series(result):
    ids = set()
    for series in result["series"]:
        coordinates = [row[0] for row in series["points"]]
        if series["id"] in ids or any(a >= b for a, b in zip(coordinates, coordinates[1:])):
            raise DesignError("invalid_result", "Mã chuỗi trùng hoặc trục mẫu không tăng.")
        ids.add(series["id"])
