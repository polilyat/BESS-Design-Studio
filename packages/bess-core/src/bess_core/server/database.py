import os
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..storage.solver_queue import SCHEMA as SOLVER_QUEUE_SCHEMA

def setting(name: str) -> str | None:
    if path := os.getenv(name + "_FILE"):
        return Path(path).read_text(encoding="utf-8").strip()
    return os.getenv(name)


def dsn() -> str:
    value = setting("BESS_POSTGRES_DSN") or setting("BESS_DATABASE_URL")
    if not value:
        raise RuntimeError("BESS_POSTGRES_DSN_FILE is required")
    return value


@contextmanager
def connect():
    with psycopg.connect(dsn(), row_factory=dict_row, connect_timeout=5,
                         options="-c search_path=bess_studio,public") as conn:
        yield conn


def notify():
    url = setting("BESS_REDIS_URL")
    if url:
        from redis import Redis, RedisError

        try:
            with Redis.from_url(url, socket_timeout=0.25, socket_connect_timeout=0.25) as client:
                client.publish("bess:wake", "jobs")
        except (RedisError, OSError):
            pass


def event(conn, run, kind, data):
    # Hold event allocation through commit so a reconnect cursor never skips an unseen older event.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("bess:events:" + str(run["project_id"]),))
    conn.execute(
        "INSERT INTO events (project_id, run_id, kind, data) VALUES (%s,%s,%s,%s)",
        (run["project_id"], run["id"], kind, Jsonb(data)),
    )


def enqueue(conn, run, kind, payload):
    conn.execute("INSERT INTO jobs(run_id,kind,payload) VALUES (%s,%s,%s)",
                 (run["id"], kind, Jsonb(payload)))


SCHEMA = """
CREATE SCHEMA IF NOT EXISTS bess_studio;
CREATE TABLE IF NOT EXISTS users(
    id uuid PRIMARY KEY,
    username text UNIQUE NOT NULL,
    password_hash text,
    admin boolean NOT NULL DEFAULT false,
    password_epoch bigint NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions(
    token_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS codes(
    code_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users,
    purpose text NOT NULL CHECK (purpose IN ('activate','reset')),
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS projects(
    id uuid PRIMARY KEY,
    title text NOT NULL,
    summary text NOT NULL DEFAULT ''
);
ALTER TABLE projects ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'demo' CHECK(kind IN ('demo','module'));
ALTER TABLE projects ADD COLUMN IF NOT EXISTS title_pending boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS members(
    project_id uuid REFERENCES projects,
    user_id uuid REFERENCES users,
    role text NOT NULL CHECK(role IN ('viewer','editor','reviewer','owner')),
    PRIMARY KEY(project_id,user_id)
);
CREATE TABLE IF NOT EXISTS runs(
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects,
    user_id uuid NOT NULL REFERENCES users,
    client_message_id uuid NOT NULL,
    model text,
    effort text,
    profile uuid,
    device uuid,
    text text NOT NULL,
    error text,
    status text NOT NULL CHECK(status IN ('queued','running','awaiting_model','completed','failed','cancelled')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(project_id,user_id,client_message_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run ON runs(project_id)
    WHERE status IN ('queued','running','awaiting_model');
ALTER TABLE runs ADD COLUMN IF NOT EXISTS prompt_version text;
CREATE TABLE IF NOT EXISTS messages(
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects,
    run_id uuid NOT NULL REFERENCES runs,
    role text NOT NULL,
    text text NOT NULL,
    UNIQUE(run_id,role)
);
CREATE INDEX IF NOT EXISTS messages_project_seq ON messages(project_id,seq);
CREATE TABLE IF NOT EXISTS chat_attachments(
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    ordinal smallint NOT NULL CHECK(ordinal BETWEEN 0 AND 3),
    name text NOT NULL,
    mime text NOT NULL,
    sha256 text NOT NULL CHECK(char_length(sha256)=64),
    content bytea NOT NULL CHECK(octet_length(content) BETWEEN 1 AND 20971520),
    PRIMARY KEY(run_id,ordinal)
);
ALTER TABLE chat_attachments ADD COLUMN IF NOT EXISTS source_url text;
CREATE TABLE IF NOT EXISTS events(
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects,
    run_id uuid NOT NULL REFERENCES runs,
    kind text NOT NULL,
    data jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS events_project_seq ON events(project_id,seq);
CREATE TABLE IF NOT EXISTS jobs(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs,
    kind text NOT NULL CHECK(kind IN ('graph','model','pybamm','openfoam','simscape')),
    payload jsonb NOT NULL,
    lease uuid,
    lease_until timestamptz,
    attempts int NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS jobs_kind ON jobs(kind,id);
CREATE TABLE IF NOT EXISTS module_workflows(
    sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects,
    revision_id text NOT NULL,
    proposed_by uuid NOT NULL REFERENCES users,
    approved_by uuid REFERENCES users,
    requirements jsonb NOT NULL,
    manifest jsonb,
    status text NOT NULL CHECK(status IN ('proposed','approved','queued','running','completed','failed','superseded')),
    runner_id uuid REFERENCES users,
    device uuid,
    lease uuid,
    lease_until timestamptz,
    attempts int NOT NULL DEFAULT 0,
    result jsonb,
    error text,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS module_workflows_project ON module_workflows(project_id,sequence DESC);
CREATE INDEX IF NOT EXISTS module_workflows_claim ON module_workflows(runner_id,device,sequence)
    WHERE status IN ('queued','running');
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS origin_run_id uuid REFERENCES runs;
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS draft_hash text;
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS heat_exchange jsonb;
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS heat_audit jsonb;
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS pack_simulation jsonb;
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS solver_run_id uuid REFERENCES runs;
CREATE UNIQUE INDEX IF NOT EXISTS module_workflows_solver_run ON module_workflows(solver_run_id);
CREATE TABLE IF NOT EXISTS pack_runs (
    id uuid PRIMARY KEY,
    workflow_id uuid NOT NULL REFERENCES module_workflows ON DELETE CASCADE,
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    pack_id text NOT NULL,
    manifest jsonb NOT NULL,
    status text NOT NULL CHECK(status IN ('queued','running','completed','failed','cancelled')),
    lease uuid,
    lease_until timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    result jsonb,
    error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(workflow_id, pack_id)
);
CREATE INDEX IF NOT EXISTS pack_runs_active ON pack_runs(run_id, created_at)
    WHERE status IN ('queued','running');
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS cabinet_control jsonb;
CREATE TABLE IF NOT EXISTS module_cooling_results (
    run_id uuid PRIMARY KEY REFERENCES runs ON DELETE CASCADE,
    workflow_id uuid NOT NULL REFERENCES module_workflows ON DELETE CASCADE,
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS module_cooling_results_workflow ON module_cooling_results(workflow_id, created_at DESC);
CREATE TABLE IF NOT EXISTS design_briefs (
    project_id uuid PRIMARY KEY REFERENCES projects,
    brief jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS concept_questions (
    run_id uuid PRIMARY KEY REFERENCES runs ON DELETE CASCADE,
    question jsonb NOT NULL,
    context jsonb NOT NULL,
    answer jsonb
);
CREATE TABLE IF NOT EXISTS concept_briefs (
    project_id uuid PRIMARY KEY REFERENCES projects,
    brief jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS component_versions (
    project_id uuid NOT NULL REFERENCES projects,
    version text NOT NULL,
    definition jsonb NOT NULL,
    approved_by uuid REFERENCES users,
    PRIMARY KEY(project_id,version)
);
CREATE INDEX IF NOT EXISTS component_versions_approved ON component_versions(version) WHERE approved_by IS NOT NULL;
CREATE TABLE IF NOT EXISTS concept_step_assets (
    workflow_id uuid NOT NULL REFERENCES module_workflows(id) ON DELETE CASCADE,
    part_id text NOT NULL,
    sha256 text NOT NULL CHECK(char_length(sha256)=64),
    content bytea NOT NULL CHECK(octet_length(content) BETWEEN 1 AND 16777216),
    PRIMARY KEY(workflow_id,part_id)
);
CREATE TABLE IF NOT EXISTS concept_analysis (
    id uuid PRIMARY KEY,
    workflow_id uuid NOT NULL REFERENCES module_workflows ON DELETE CASCADE,
    part_id text NOT NULL,
    kind text NOT NULL CHECK(kind IN ('visual','structuralStatic','thermalSteady')),
    manifest jsonb NOT NULL,
    status text NOT NULL CHECK(status IN ('queued','running','completed','failed','insufficient')),
    result jsonb,
    error text,
    UNIQUE(workflow_id,part_id,kind)
);
CREATE TABLE IF NOT EXISTS concept_refinements (
    run_id uuid PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    previous_workflow uuid NOT NULL REFERENCES module_workflows(id),
    workflow_id uuid NOT NULL UNIQUE REFERENCES module_workflows(id)
);
ALTER TABLE module_workflows ADD COLUMN IF NOT EXISTS refined_from uuid REFERENCES module_workflows(id);
"""


def migrate():
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(85580293)")
        conn.execute(SCHEMA)
        conn.execute(SOLVER_QUEUE_SCHEMA)
        conn.execute("ALTER TABLE projects DROP CONSTRAINT IF EXISTS projects_kind_check")
        conn.execute("ALTER TABLE projects ADD CONSTRAINT projects_kind_check CHECK(kind IN ('demo','module','design'))")
        conn.execute("ALTER TABLE projects ALTER COLUMN kind SET DEFAULT 'design'")
        conn.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_status_check")
        conn.execute("ALTER TABLE runs ADD CONSTRAINT runs_status_check CHECK(status IN "
                     "('queued','running','awaiting_model','awaiting_input','completed','failed','cancelled'))")
        conn.execute("DROP INDEX IF EXISTS one_active_run")
        conn.execute("CREATE UNIQUE INDEX one_active_run ON runs(project_id) "
                     "WHERE status IN ('queued','running','awaiting_model','awaiting_input')")
        conn.execute("ALTER TABLE jobs DROP CONSTRAINT IF EXISTS jobs_kind_check")
        conn.execute("ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check "
                     "CHECK(kind IN ('graph','model','pybamm','openfoam','simscape','concept_analysis'))")
        conn.execute("ALTER TABLE concept_analysis DROP CONSTRAINT IF EXISTS concept_analysis_kind_check")
        conn.execute("ALTER TABLE concept_analysis ADD CONSTRAINT concept_analysis_kind_check "
                     "CHECK(kind IN ('visual','structuralStatic','thermalSteady','simscape','openfoam',"
                     "'mujoco','matlabControls','matlabThermal'))")
        conn.execute("DROP INDEX IF EXISTS module_workflows_origin")
        conn.execute("CREATE UNIQUE INDEX module_workflows_origin ON module_workflows(origin_run_id) WHERE refined_from IS NULL")
    from langgraph.checkpoint.postgres import PostgresSaver

    with PostgresSaver.from_conn_string(dsn()) as saver:
        saver.setup()
