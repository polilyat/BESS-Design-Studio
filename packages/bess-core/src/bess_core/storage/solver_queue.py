"""Persistent dispatch receipts for project solver jobs on shared PostgreSQL."""

import json

from ..workspace_cases import REGISTERED_CASES


# Old workers can still handle legacy result imports. Workers with the expanded result schema
# opt in to a separate dispatch key when claiming an import.
PORTABLE_IMPORT = "import-portable"
_DISPATCH_VALUES = ",".join("'" + case + "'" for case in (*REGISTERED_CASES, PORTABLE_IMPORT))
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS workspace_solver_dispatch (
    run_id TEXT PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects ON DELETE CASCADE,
    actor_id UUID NOT NULL REFERENCES users,
    case_id TEXT NOT NULL,
    queued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deadline_at TIMESTAMPTZ NOT NULL,
    worker_id UUID,
    claimed_at TIMESTAMPTZ,
    CHECK((worker_id IS NULL) = (claimed_at IS NULL))
);
ALTER TABLE workspace_solver_dispatch DROP CONSTRAINT IF EXISTS workspace_solver_dispatch_case_id_check;
ALTER TABLE workspace_solver_dispatch ADD CONSTRAINT workspace_solver_dispatch_case_id_check
    CHECK(case_id IN ({_DISPATCH_VALUES}));
CREATE INDEX IF NOT EXISTS workspace_solver_dispatch_pending
    ON workspace_solver_dispatch(case_id, queued_at, run_id) WHERE worker_id IS NULL;
CREATE INDEX IF NOT EXISTS workspace_solver_dispatch_expiry ON workspace_solver_dispatch(deadline_at);
"""


def dispatch_case(job):
    if job["caseId"] == "import":
        try:
            result = json.loads(job["input"]["imported"]["resultJson"])
        except (ValueError, RecursionError):
            return "import"  # The worker reports malformed artifacts through the job.
        if isinstance(result, dict) and result.get("solver") in ("scipy", "ngspice", "ngspice-openfoam"):
            return PORTABLE_IMPORT
    return job["caseId"]


def submit(conn, job):
    conn.execute(
        "INSERT INTO bess_studio.workspace_solver_dispatch(run_id,project_id,actor_id,case_id,deadline_at) "
        "VALUES (?,?::uuid,?::uuid,?,?::timestamptz)",
        (job["runId"], job["projectId"], job["requestedBy"], dispatch_case(job), job["deadlineAt"]),
    )


def remove(conn, run_id):
    conn.execute("DELETE FROM bess_studio.workspace_solver_dispatch WHERE run_id=?", (run_id,))


def claim(conn, cases, worker_id):
    accepted = [*cases, PORTABLE_IMPORT] if "import" in cases else list(cases)
    return conn.execute(
        """WITH next AS (
             SELECT run_id FROM workspace_solver_dispatch
             WHERE worker_id IS NULL AND deadline_at>now() AND case_id=ANY(%s)
             ORDER BY queued_at,run_id LIMIT 1 FOR UPDATE SKIP LOCKED
           )
           UPDATE workspace_solver_dispatch ticket
           SET worker_id=%s,claimed_at=now() FROM next WHERE ticket.run_id=next.run_id
           RETURNING ticket.*""",
        (accepted, worker_id),
    ).fetchone()

def expired(conn):
    return conn.execute(
        """SELECT * FROM workspace_solver_dispatch WHERE deadline_at<=now()
           ORDER BY deadline_at,run_id LIMIT 1""",
    ).fetchone()

def may_execute(conn, ticket):
    return bool(conn.execute(
        """SELECT 1 FROM members WHERE project_id=%s AND user_id=%s
           AND role IN ('editor','reviewer','owner')""",
        (ticket["project_id"], ticket["actor_id"]),
    ).fetchone())
