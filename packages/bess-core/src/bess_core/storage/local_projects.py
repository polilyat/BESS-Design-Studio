"""Catalog, review notes and engineering data for a personal BESS Studio workspace."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from .design_workspace import DesignWorkspace, PARAMS
from .solver_jobs import PARAMS as SOLVER_JOB_METHODS


class InputError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class LocalProjects:
    def __init__(self, directory: Path, fixtures: Path | None = None):
        self.fixtures = fixtures
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.index = self.directory / "projects.sqlite"
        with closing(sqlite3.connect(self.index)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, title TEXT NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
                    text TEXT NOT NULL, created TEXT NOT NULL, author TEXT NOT NULL);
            """)

    def connection(self):
        db = sqlite3.connect(self.index, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def public(row):
        return {"id": row["id"], "title": row["title"], "role": "owner"}

    def list_projects(self):
        with closing(self.connection()) as db:
            return [self.public(r) for r in db.execute("SELECT id,title FROM projects ORDER BY created DESC,id")]

    def create_project(self, title: str):
        project = {"id": str(uuid4()), "title": title, "created": datetime.now(timezone.utc).isoformat()}
        with closing(self.connection()) as db, db:
            db.execute("INSERT INTO projects(id,title,created) VALUES(:id,:title,:created)", project)
        return self.public(project)

    def require_project(self, key: str):
        try:
            key = str(UUID(key))
        except ValueError:
            raise InputError(404, "Không tìm thấy dự án.") from None
        with closing(self.connection()) as db:
            row = db.execute("SELECT id,title FROM projects WHERE id=?", (key,)).fetchone()
        if row is None:
            raise InputError(404, "Không tìm thấy dự án.")
        return self.public(row)

    def notes(self, project, text=None):
        with closing(self.connection()) as db, db:
            if text is None:
                return [dict(r) for r in db.execute(
                    "SELECT id,text,created AS createdAt,author FROM notes WHERE project=? ORDER BY created,id", (project,)
                )]
            entry = {"id": str(uuid4()), "text": text, "createdAt": datetime.now(timezone.utc).isoformat(),
                     "author": "Kỹ sư cục bộ"}
            db.execute("INSERT INTO notes(id,project,text,created,author) VALUES(?,?,?,?,?)",
                       (entry["id"], project, text, entry["createdAt"], entry["author"]))
            return entry

    def dispatch(self, project, method: str, params: dict):
        from .local_recovery import METHODS as RECOVERY_METHODS, local_recovery
        if method in RECOVERY_METHODS:
            return local_recovery(self.directory, project, method, params)
        if method not in PARAMS and method not in SOLVER_JOB_METHODS:
            raise InputError(404, "Lệnh workspace không được hỗ trợ.")
        # A personal workstation rehearses two roles. The shared service binds actual account identities.
        identity, role = "local:engineer", "editor"
        if method == "decide_design_workspace":
            if params.get("action") in ("accept", "decline"):
                identity, role = "local:investor", "owner"
            else:
                identity, role = "local:chief", "reviewer"
        workspace = DesignWorkspace(self.directory / project["id"] / "engineering.sqlite",
                                    project_id=project["id"], project_name=project["title"], fixtures=self.fixtures)
        return workspace.dispatch(method, params, actor_id=identity, role=role)


def text_field(payload, key, size):
    value = payload.get(key)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= size:
        raise InputError(422, f"Trường {key} cần từ 1 đến {size} ký tự.")
    return value.strip()
