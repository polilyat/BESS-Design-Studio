"""Dispatch project solver jobs outside the API process when PostgreSQL is the queue."""

import logging
import os
import shutil
import subprocess
from importlib.util import find_spec
from time import sleep
from uuid import uuid4

from ..integrations.simscape import thermal_runtime_available
from ..integrations.workspace_solver import cleanup_openfoam, native_poiseuille_available
from ..workspace_cases import CASES as REFERENCES, REGISTERED_CASES
from ..storage.postgres import ProjectDatabase
from ..storage.solver_jobs import SolverJobs
from ..storage import solver_queue
from .database import connect, dsn, setting
from .engineering import fixtures


CASES = REGISTERED_CASES
ROUTES = {
    "graph": ("illustrative", "import"),
    "pybamm": tuple(case for case, spec in REFERENCES.items() if spec.engine in {"pybamm", "scipy", "ngspice"}),
    "openfoam": ("openfoam", "ngspice-openfoam"),
}
logger = logging.getLogger(__name__)


def enabled():
    return setting("BESS_WORKSPACE_SOLVER_QUEUE") == "external"


def docker_image_available(image):
    docker = shutil.which("docker")
    if not docker:
        return False
    try:
        probe = subprocess.run([docker, "image", "inspect", "--", image], capture_output=True, timeout=5)
        return probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def available_cases(requested=CASES, *, diagnose_matlab=False):
    engines = {REFERENCES[case].engine for case in requested if case in REFERENCES}
    available = set()
    if "simscape" in requested and (diagnose_matlab or thermal_runtime_available()):
        available.add("simscape")
    if engines & {"scipy", "ngspice", "ngspice-openfoam"}:
        if find_spec("scipy") and find_spec("numpy"):
            available.add("scipy")
            if shutil.which("ngspice"):
                available.add("ngspice")
                cooling = ("blockMesh", "checkMesh", "postProcess", "buoyantBoussinesqSimpleFoam")
                if all(shutil.which(tool) for tool in cooling) or os.access("/openfoam/run", os.X_OK):
                    available.add("ngspice-openfoam")
    if "pybamm" in engines and find_spec("pybamm") and find_spec("numpy"):
        available.add("pybamm")
    if "openfoam" in engines and (native_poiseuille_available() or os.access("/openfoam/run", os.X_OK)
                                  or docker_image_available("bess-studio-openfoam:local")):
        available.add("openfoam")
    return tuple(case for case in requested if case in {"illustrative", "import"} or REFERENCES[case].engine in available)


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


def serve(cases=None):
    cases = available_cases(CASES if cases is None else cases, diagnose_matlab=cases is not None)
    worker_id = uuid4()
    logger.warning("Workspace solver worker %s started for %s", worker_id, ", ".join(cases))
    while True:
        try:
            if pending(cases, worker_id):
                continue
        except Exception:
            logger.exception("Workspace solver queue claim did not complete")
        sleep(0.35)
