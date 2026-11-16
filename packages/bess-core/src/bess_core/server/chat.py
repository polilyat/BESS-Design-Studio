from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from ..chat_media import AttachmentInput, MAX_FILES, decode_attachments
from ..models import DesignError
from ..agent_prompts import BASE_VERSION
from . import chat_attachments, host_worker
from .database import enqueue, event

ACTIVE = ("queued", "running", "awaiting_model", "awaiting_input")
DEFAULT_MODEL = "gpt-6.1-sol"


class Send(BaseModel):
    clientMessageId: UUID
    text: str = Field(default="", max_length=8000)
    attachments: list[AttachmentInput] = Field(default_factory=list, max_length=MAX_FILES)
    model: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    effort: str | None = Field(default=None, pattern=r"^(low|medium|high|xhigh|max)$")
    profile: UUID | None = None
    device: UUID | None = None
    useHostWorker: bool = False

    @model_validator(mode="after")
    def affinity(self):
        self.text = self.text.strip()
        if not (self.text or self.attachments):
            raise ValueError("Missing message text or attachment")
        if self.useHostWorker:
            if self.profile:
                raise ValueError("A host run cannot select a local account profile")
        elif bool(self.model) != bool(self.profile) or (self.model and not self.device) or (not self.model and self.effort):
            raise ValueError("Incomplete model or device selection")
        if self.model == DEFAULT_MODEL and self.effort is None:
            self.effort = "xhigh"
        return self


class Retry(BaseModel):
    model: str | None = None
    effort: str | None = None
    profile: UUID | None = None
    device: UUID | None = None
    useHostWorker: bool = False


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questionId: UUID
    optionId: str | None = Field(default=None, max_length=80)
    value: str | FiniteFloat | None = None

    @model_validator(mode="after")
    def validate_choice(self):
        if isinstance(self.value, str):
            self.value = self.value.strip()
            if not 1 <= len(self.value) <= 240:
                raise ValueError("Expected a non-empty answer of at most 240 characters")
        if (self.optionId is None) == (self.value is None):
            raise ValueError("Select one option or provide a value")
        return self


def display(run):
    result = {key: run[key] for key in ("id", "status", "model", "effort", "author", "text", "error")}
    if run.get("attachments"):
        result["attachments"] = run["attachments"]
    return result


def get_run(conn, project_id, run_id, *, lock=False):
    run = conn.execute(
        """SELECT r.*,u.username author FROM runs r JOIN users u ON u.id=r.user_id
           WHERE r.project_id=%s AND r.id=%s""" + (" FOR UPDATE OF r" if lock else ""),
        (project_id, run_id),
    ).fetchone()
    if not run:
        raise DesignError("unknown_run", "Không tìm thấy lượt chat.")
    return run


def history(conn, project_id, before):
    # One MVCC snapshot for messages, the active run, and the event cursor.
    data = conn.execute(
        """SELECT
           (SELECT COALESCE(MAX(seq),0) FROM events WHERE project_id=%(id)s) latest,
           (SELECT to_jsonb(t) FROM (SELECT r.*,u.username author, COALESCE(
                (SELECT jsonb_agg(jsonb_build_object('name',a.name,'mime',a.mime,
                   'size',octet_length(a.content),'sha256',a.sha256) ORDER BY a.ordinal)
                 FROM chat_attachments a WHERE a.run_id=r.id),'[]') attachments
                FROM runs r JOIN users u ON u.id=r.user_id
                WHERE r.project_id=%(id)s AND r.status=ANY(%(active)s)) t) active,
           ARRAY(SELECT to_jsonb(t) FROM (SELECT m.seq,m.role,m.text,m.run_id "runId",
                CASE WHEN m.role='user' THEN u.username ELSE 'Studio' END author,r.model,r.effort,
                CASE WHEN m.role='user' THEN COALESCE(
                    (SELECT jsonb_agg(jsonb_build_object('name',a.name,'mime',a.mime,
                       'size',octet_length(a.content),'sha256',a.sha256) ORDER BY a.ordinal)
                     FROM chat_attachments a WHERE a.run_id=r.id AND a.source_url IS NULL),'[]') ELSE '[]' END attachments
                FROM messages m JOIN runs r ON r.id=m.run_id JOIN users u ON u.id=r.user_id
                WHERE m.project_id=%(id)s AND (%(before)s::bigint IS NULL OR m.seq<%(before)s)
                ORDER BY m.seq DESC LIMIT 41) t) messages,
           COALESCE((SELECT jsonb_agg(to_jsonb(a) ORDER BY a.seq) FROM
                (SELECT e.seq,e.run_id "runId",e.kind,e.data FROM events e JOIN runs r ON r.id=e.run_id
                WHERE e.project_id=%(id)s AND r.status=ANY(%(active)s)
                AND e.kind IN ('stage','artifact','delta','reset','clarification','clarification_answered')
                ORDER BY e.seq LIMIT 5000) a),'[]') active_events""",
        {"id": project_id, "before": before, "active": list(ACTIVE)},
    ).fetchone()
    rows = data["messages"]
    return {"messages": list(reversed(rows[:40])), "activeRun": display(data["active"]) if data["active"] else None,
            "latestSeq": data["latest"], "nextBeforeSeq": rows[39]["seq"] if len(rows) > 40 else None,
            "activeEvents": data["active_events"]}


def events(conn, project_id, after):
    return conn.execute('SELECT seq,run_id "runId",kind,data FROM events WHERE project_id=%s AND seq>%s '
                        'ORDER BY seq LIMIT 150', (project_id, after)).fetchall()


def send(conn, project_id, user, params):
    params = host_worker.assign_model(params, user["id"])
    attachments = decode_attachments(params.attachments)
    manifest = [item.metadata() for item in attachments]
    conn.execute("SELECT id FROM projects WHERE id=%s FOR UPDATE", (project_id,))
    existing = conn.execute(
        """SELECT r.*,u.username author FROM runs r JOIN users u ON u.id=r.user_id
           WHERE project_id=%s AND user_id=%s AND client_message_id=%s""",
        (project_id, user["id"], params.clientMessageId),
    ).fetchone()
    if existing:
        if (any(existing[key] != getattr(params, key) for key in ("text", "model", "effort", "profile", "device"))
                or manifest != chat_attachments.metadata(conn, existing["id"], submitted_only=True)):
            raise DesignError("request_conflict", "Mã gửi đã được dùng với nội dung khác.")
        return display(existing | {"attachments": manifest})
    if conn.execute("SELECT 1 FROM runs WHERE project_id=%s AND status=ANY(%s)",
                    (project_id, list(ACTIVE))).fetchone():
        raise DesignError("run_active", "Dự án đang xử lý một lượt chat.")
    run = conn.execute(
        """INSERT INTO runs(id,project_id,user_id,client_message_id,model,effort,profile,device,text,status,prompt_version)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'queued',%s) RETURNING *""",
        (uuid4(), project_id, user["id"], params.clientMessageId, params.model, params.effort,
         params.profile, params.device, params.text, BASE_VERSION),
    ).fetchone()
    conn.execute("INSERT INTO messages(project_id,run_id,role,text) VALUES (%s,%s,'user',%s)",
                 (project_id, run["id"], run["text"]))
    chat_attachments.store(conn, run["id"], attachments)
    run["author"] = user["username"]
    run["attachments"] = manifest
    event(conn, run, "queued", display(run) | {"id": str(run["id"])})
    enqueue(conn, run, "graph", {"step": "start"})
    return display(run)


def stop(conn, project_id, user, run_id):
    run = own_run(conn, project_id, user, run_id)
    if run["status"] in ACTIVE:
        conn.execute("""UPDATE concept_analysis a SET status='insufficient',error='Người gửi đã dừng tác vụ.'
                     FROM jobs j WHERE j.run_id=%s AND a.status IN ('queued','running')
                     AND a.id::text=COALESCE(j.payload->>'analysisId',j.payload->>'conceptAnalysisId')""", (run_id,))
        conn.execute("UPDATE pack_runs SET status='cancelled',lease_until=NULL WHERE run_id=%s AND status IN ('queued','running')",
                     (run_id,))
        conn.execute("UPDATE module_workflows SET status='failed',error=%s,lease=NULL,lease_until=NULL,updated_at=now() "
                     "WHERE COALESCE(solver_run_id,origin_run_id)=%s AND status IN ('queued','running')",
                     ("Người gửi đã dừng ca.", run_id))
        close(conn, run, "cancelled")
    return display(run)


def own_run(conn, project_id, user, run_id, *, lock=True):
    run = get_run(conn, project_id, run_id, lock=lock)
    if run["user_id"] != user["id"]:
        raise DesignError("forbidden", "Chỉ người gửi có quyền thực hiện thao tác này.")
    return run


def retry(conn, project_id, user, run_id, params):
    run = own_run(conn, project_id, user, run_id, lock=False)
    if run["status"] not in ("failed", "cancelled"):
        raise DesignError("request_conflict", "Chỉ có thể thử lại lượt đã lỗi hoặc đã dừng.")
    return send(conn, project_id, user,
                Send(clientMessageId=uuid4(), text=run["text"], **params.model_dump(),
                     attachments=[item.wire() for item in chat_attachments.files(conn, run_id, submitted_only=True)]))


def close(conn, run, status, *, text=None, error=None):
    if status == "completed":
        conn.execute("INSERT INTO messages(project_id,run_id,role,text) VALUES (%s,%s,'assistant',%s)",
                     (run["project_id"], run["id"], text))
    conn.execute("UPDATE runs SET status=%s,error=%s WHERE id=%s", (status, error, run["id"]))
    conn.execute("DELETE FROM jobs WHERE run_id=%s", (run["id"],))
    run.update(status=status, error=error)
    event(conn, run, status, {"text": text} if text is not None else {"message": error} if error else {})
