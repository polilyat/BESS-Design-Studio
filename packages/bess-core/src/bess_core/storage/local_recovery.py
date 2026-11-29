"""Personal project engineering checkpoints, separate from the full-profile recovery CLI."""
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
import os
import re
import sqlite3
from tempfile import TemporaryDirectory

from ..design_workspace_report import report
from ..models import DesignError
from .design_workspace import DesignWorkspace


METHODS = {"list_local_backups", "backup_local_workspace", "reopen_local_backup"}
REFERENCE = re.compile(r"r(0|[1-9][0-9]*)-([a-f0-9]{64})\.sqlite")


def fingerprint(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def backup_row(path):
    match = REFERENCE.fullmatch(path.name)
    return {"reference": path.name, "revision": int(match[1]), "sha256": match[2], "byteLength": path.stat().st_size}


def copy_sqlite(source, destination):
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(destination)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise DesignError("backup_invalid", "Bản sao không vượt qua kiểm tra SQLite.")
        return dst.execute("SELECT COALESCE(MAX(revision),0) FROM design_workspace_revision").fetchone()[0]


def local_recovery(directory, project, method, params):
    # Only called for a catalog-resolved project in the personal profile.
    folder = directory / ".checkpoints" / project["id"]
    if method == "list_local_backups":
        rows = [backup_row(path) for path in folder.glob("*.sqlite") if REFERENCE.fullmatch(path.name)]
        return sorted(rows, key=lambda row: (row["revision"], row["reference"]), reverse=True)
    if method == "backup_local_workspace":
        revision = params.get("expectedRevision")
        if type(revision) is not int or revision < 0:
            raise DesignError("invalid_revision", "Cần phiên bản hồ sơ đang mở.")
        database = directory / project["id"] / "engineering.sqlite"
        if not database.exists():
            DesignWorkspace(database, project["id"], project["title"])
        folder.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder) as temporary:
            copy = Path(temporary) / "checkpoint.sqlite"
            if copy_sqlite(database, copy) != revision:
                raise DesignError("workspace_conflict", "Hồ sơ đã đổi. Mở lại trước khi sao lưu.")
            target = folder / f"r{revision}-{fingerprint(copy)}.sqlite"
            os.replace(copy, target)
            return backup_row(target)
    reference = params.get("reference")
    if not isinstance(reference, str) or not REFERENCE.fullmatch(reference):
        raise DesignError("invalid_backup", "Mã bản sao không hợp lệ.")
    source = folder / reference
    if not source.is_file():
        raise DesignError("unknown_backup", "Không tìm thấy bản sao trong dự án này.")
    row = backup_row(source)
    if fingerprint(source) != row["sha256"]:
        raise DesignError("backup_hash_mismatch", "SHA-256 của bản sao đã thay đổi.")
    with TemporaryDirectory(dir=folder) as temporary:
        restored = Path(temporary) / "engineering.sqlite"
        if copy_sqlite(source, restored) != row["revision"]:
            raise DesignError("backup_invalid", "Phiên bản SQLite khác biên nhận.")
        workspace = DesignWorkspace(restored, project["id"], project["title"])
        snapshot = workspace.dispatch("get_design_workspace", {}, role="viewer")
        return {**row, "projectId": project["id"], "designRevision": snapshot["designRevision"],
                "cadRevision": snapshot["cadRevision"], "state": snapshot["state"],
                "decisionCount": len(snapshot["decisions"]), "report": report(snapshot, None)}
