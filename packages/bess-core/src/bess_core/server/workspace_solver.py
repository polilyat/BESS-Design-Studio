"""Dispatch project solver jobs outside the API process when PostgreSQL is the queue."""

import logging
from time import sleep
from uuid import uuid4

from ..integrations.workspace_solver import cleanup_openfoam
from ..storage.postgres import ProjectDatabase
from ..storage.solver_jobs import SolverJobs
from ..storage import solver_queue
from .database import connect, dsn, setting
from .engineering import fixtures


CASES = ("illustrative", "import", "simscape", "openfoam")
ROUTES = {"graph": ("illustrative", "import"), "openfoam": ("openfoam",)}
logger = logging.getLogger(__name__)


def enabled():
    return setting("BESS_WORKSPACE_SOLVER_QUEUE") == "external"


def pending(cases, worker_id):
    with connect() as conn:
        ticket = solver_queue.expired(conn)
        expired = ticket is not None
        if not expired:
            ticket = solver_queue.claim(conn, cases, worker_id)
            if not ticket:
                return False
        allowed = expired or solver_queue.may_execute(conn, ticket)
    project = str(ticket["project_id"])
    run_id = ticket["run_id"]
    jobs = SolverJobs(ProjectDatabase(dsn(), project), project, fixtures(), external=True)
    if expired:
        if ticket["case_id"] == "openfoam" and ticket["worker_id"]:
            cleanup_openfoam(run_id)
        jobs.finish_external(run_id, "solver_timeout", "Quá thời gian chờ hoặc worker mất kết nối.")
        return True
    if not allowed:
        jobs.finish_external(run_id, "worker_permission_revoked", "Người yêu cầu không còn quyền chạy ca trong dự án.")
        return True
    jobs.work(run_id, worker_id=str(worker_id))
    return True


def serve(cases):
    worker_id = uuid4()
    logger.warning("Workspace solver worker %s started for %s", worker_id, ", ".join(cases))
    while True:
        try:
            if pending(cases, worker_id):
                continue
        except Exception:
            logger.exception("Workspace solver queue claim did not complete")
        sleep(0.35)
