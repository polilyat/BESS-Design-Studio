"""Back up and restore a standalone Studio engineering profile on Windows."""

import argparse
from contextlib import closing, contextmanager
import ctypes
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from tempfile import TemporaryDirectory
from uuid import UUID
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


FORMAT = "bess-studio-engineering-profile-v1"
CATALOG = Path("local-workspaces/projects.sqlite")
LEGACY = Path("studio.sqlite3")
CATALOG_TABLES = {"projects": ("id", "title", "created"), "notes": ("id", "project", "text", "created", "author")}
PROJECT_REQUIRED_TABLES = {"design_workspace_revision"}
SURVEY_DRAFT_TABLE = "design_survey_draft"
# Columns, types, nullability and primary-key order match the per-actor draft store.
SURVEY_DRAFT_SCHEMA = (
    ("project_id", "TEXT", 1, 1), ("actor_id", "TEXT", 1, 2), ("version", "INTEGER", 1, 0),
    ("base_revision", "INTEGER", 0, 0), ("saved_at", "TEXT", 0, 0), ("sheet_json", "TEXT", 0, 0),
    ("commit_signature", "TEXT", 0, 0), ("commit_revision", "INTEGER", 0, 0),
)
PROTECTION_TABLE = "design_protection_receipt"
PROTECTION_SCHEMA = (
    ("project_id", "TEXT", 1, 1), ("receipt_id", "TEXT", 1, 2), ("revision", "INTEGER", 1, 0),
    ("title", "TEXT", 1, 0), ("created_at", "TEXT", 1, 0), ("record_json", "TEXT", 1, 0),
)
PROJECT_TABLES = {
    PROTECTION_TABLE: tuple(column[0] for column in PROTECTION_SCHEMA),
    "design_workspace_revision": ("revision", "workspace_json"),
    "design_twin_replay": ("id", "payload", "supersedes"),
    "design_source_version": ("id", "document_id", "payload", "replaced_by"),
    "workspace_solver_job": ("id", "actor", "request_id", "request_hash", "created_at", "job_json"),
    SURVEY_DRAFT_TABLE: tuple(column[0] for column in SURVEY_DRAFT_SCHEMA),
}
# Legacy desktop stores can initialize these engineering schemas independently.
LEGACY_TABLES = {
    "revision": ("id", "number", "parent_id", "design_json", "input_sha256", "checks_version", "evidence_json"),
    "study": ("id", "head_id"),
    "receipt": ("id", "request_json", "revision_id"),
    "audit": ("sequence", "recorded_at", "request_id", "request_json", "active_revision_id", "applied_revision_id", "outcome"),
    "research_dossier": ("id", "status", "dossier_json"),
    "research_audit": ("sequence", "dossier_id", "version", "action", "recorded_at", "detail_json"),
    "research_request": ("id", "input_json", "dossier_id"),
    "site_rule_settings": ("singleton", "dossier_id", "enabled_binding", "generation"),
    "site_rule_packet": ("dossier_id", "binding", "study_id", "revision_id", "geometry_hash", "recorded_at"),
    "site_rule_audit": ("sequence", "action", "dossier_id", "rule_id", "recorded_at", "detail_json"),
    "cad_workspace": ("id", "version"),
    "cad_asset": ("part_id", "file_name", "sha256", "rotation_deg", "fixture", "step"),
    "simulation_run": ("solver", "run_json"),
    "simulation_history": ("id", "solver", "started_at", "run_json"),
    "c1_review_revision": ("revision", "design_json", "check_json", "decision_json"),
    **PROJECT_TABLES,
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def assert_regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or is_reparse(info):
        raise ValueError(f"Expected a regular file: {path}")


def is_reparse(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def assert_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or is_reparse(info):
        raise ValueError(f"Expected a regular directory: {path}")


def absent(path):
    if os.path.lexists(path):
        raise ValueError(f"The destination must be a new path: {path}")


def running_studio(record):
    if os.name != "nt":
        raise ValueError("Check a Windows launcher profile on Windows.")
    handle = ctypes.c_void_p
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    kernel.OpenProcess.restype = handle
    kernel.CloseHandle.argtypes = (handle,)
    kernel.GetProcessTimes.argtypes = (handle,) + (ctypes.POINTER(ctypes.c_uint64),) * 4
    kernel.WaitForSingleObject.argtypes = (handle, ctypes.c_ulong)
    kernel.WaitForSingleObject.restype = ctypes.c_ulong
    process = kernel.OpenProcess(0x101000, False, record["processId"])
    if not process:
        if ctypes.get_last_error() == 87:  # The recorded PID has exited.
            return False
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        status = kernel.WaitForSingleObject(process, 0)
        if status == 0:
            return False
        if status != 258:
            raise ctypes.WinError(ctypes.get_last_error())
        times = [ctypes.c_uint64() for _ in range(4)]
        if not kernel.GetProcessTimes(process, *map(ctypes.byref, times)):
            raise ctypes.WinError(ctypes.get_last_error())
        return times[0].value + 504911232000000000 == record["startTicks"]
    finally:
        kernel.CloseHandle(process)


@contextmanager
def offline(profile):
    lock_path = profile / ".studio-launch.lock"
    record_path = profile / ".studio-process.json"
    if not os.path.lexists(lock_path) and not os.path.lexists(record_path):
        # Installed or localhost profiles have no portable process record. Close those apps before backing up.
        yield
        return
    assert_regular(lock_path)
    # The launcher's exclusive open cannot succeed while this handle is open on Windows.
    with lock_path.open("rb"):
        if os.path.lexists(record_path):
            assert_regular(record_path)
            record = json.loads(record_path.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or any(type(record.get(key)) is not int or record[key] <= 0
                                                  for key in ("processId", "startTicks")):
                raise ValueError("Invalid portable process record. Close Studio and restart the launcher to refresh it.")
            if running_studio(record):
                raise ValueError("Close the portable Studio window before making a backup.")
        yield


def check_database(connection, expected, *, required):
    connection.execute("PRAGMA trusted_schema=OFF")
    result = connection.execute("PRAGMA quick_check").fetchall()
    if result != [("ok",)] or connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("SQLite integrity or foreign-key check failed.")
    actual = {name for (name,) in connection.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    unexpected = (actual - {"sqlite_sequence"}) - expected.keys()
    extra_objects = connection.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('view','trigger') LIMIT 1").fetchone()
    if unexpected or extra_objects or set(required) - actual:
        raise ValueError("Unexpected SQLite schema. Use the matching Studio recovery tool.")
    for name in expected.keys() & actual:
        columns = connection.execute("SELECT * FROM pragma_table_xinfo(?)", (name,)).fetchall()
        if tuple(row[1] for row in columns) != expected[name]:
            raise ValueError(f"Unexpected columns in SQLite table {name}. Use the matching Studio recovery tool.")
        if name == SURVEY_DRAFT_TABLE and (any(row[6] for row in columns)
                or tuple((row[1], row[2], row[3], row[5]) for row in columns) != SURVEY_DRAFT_SCHEMA):
            raise ValueError("Unexpected survey-draft schema. Use the matching Studio recovery tool.")
        if name == PROTECTION_TABLE and (any(row[6] for row in columns)
                or tuple((row[1], row[2], row[3], row[5]) for row in columns) != PROTECTION_SCHEMA):
            raise ValueError("Unexpected protection-receipt schema. Use the matching Studio recovery tool.")


def read_database(path):
    assert_regular(path)
    return closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True))


def databases(profile):
    """Locate only data owned by the standalone workspace and its legacy desktop tools."""
    local = profile / CATALOG.parent
    if os.path.lexists(local):
        assert_directory(local)
        with read_database(profile / CATALOG) as connection:
            check_database(connection, CATALOG_TABLES, required=CATALOG_TABLES)
            projects = [project for (project,) in connection.execute("SELECT id FROM projects ORDER BY id")]
        yield CATALOG, CATALOG_TABLES, CATALOG_TABLES
        for project in projects:
            if not isinstance(project, str) or str(UUID(project)) != project:
                raise ValueError("Invalid project ID in the Studio catalog.")
            folder = local / project
            if os.path.lexists(folder):
                assert_directory(folder)
                yield CATALOG.parent / project / "engineering.sqlite", PROJECT_TABLES, PROJECT_REQUIRED_TABLES
        if any(path.parent.name not in projects for path in local.glob("*/engineering.sqlite")):
            raise ValueError("Found an engineering database outside the project catalog.")
    if os.path.lexists(profile / LEGACY):
        yield LEGACY, LEGACY_TABLES, ()


def snapshot(source, destination, expected, required):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with read_database(source) as original, closing(sqlite3.connect(destination)) as saved:
        original.backup(saved)
        check_database(saved, expected, required=required)
        # Rebuild free pages, keeping only the live engineering rows.
        saved.execute("PRAGMA journal_mode=DELETE")
        saved.execute("VACUUM")


def backup(profile, bundle):
    assert_directory(profile)
    assert_directory(bundle.parent)
    absent(bundle)
    with TemporaryDirectory(dir=bundle.parent) as temporary_directory:
        stage = Path(temporary_directory)
        files = {}
        with offline(profile):
            for path, expected, required in databases(profile):
                snapshot(profile / path, stage / path, expected, required)
                files[path.as_posix()] = digest(stage / path)
        if not files:
            raise ValueError("No Studio engineering databases were found in the profile.")
        if {path.as_posix() for path, _, _ in databases(stage)} != files.keys():
            raise ValueError("The project catalog changed during backup. Close Studio and retry.")
        package = stage / "package.zip"
        with ZipFile(package, "x", compression=ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps({"format": FORMAT,
                "createdAt": datetime.now(timezone.utc).isoformat(), "files": files}, indent=2))
            for path in files:
                archive.write(stage / path, path)
        checksum = digest(package)
        # Both publication methods fail if another operation creates the destination first.
        if os.name == "nt":
            package.rename(bundle)
        else:
            os.link(package, bundle)
    return {"state": "backup", "bundle": str(bundle), "sha256": checksum, "databaseCount": len(files)}


def unpack(bundle, sha256, stage):
    assert_regular(bundle)
    if not re.fullmatch(r"[a-fA-F0-9]{64}", sha256):
        raise ValueError("Provide the expected SHA-256 from the backup receipt.")
    with bundle.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != sha256.lower():
            raise ValueError("The bundle SHA-256 differs from the backup receipt.")
        stream.seek(0)
        with ZipFile(stream) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or not isinstance(manifest.get("files"), dict):
                raise ValueError("Unknown backup format.")
            files = manifest["files"]
            names = archive.namelist()
            if not files or len(names) != len(files) + 1 or set(names) != {"manifest.json", *files}:
                raise ValueError("Unexpected entries in the recovery bundle.")
            for path, checksum in files.items():
                if (path not in {CATALOG.as_posix(), LEGACY.as_posix()}
                    and not re.fullmatch(r"local-workspaces/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/engineering\.sqlite", path)):
                    raise ValueError("The backup contains an unexpected path.")
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(path) as original, target.open("xb") as saved:
                    shutil.copyfileobj(original, saved)
                if digest(target) != checksum:
                    raise ValueError("A database SHA-256 differs from the backup manifest.")
    verified = list(databases(stage))
    if {path.as_posix() for path, _, _ in verified} != files.keys():
        raise ValueError("The recovery bundle does not match its project catalog.")
    for path, expected, required in verified:
        with read_database(stage / path) as connection:
            check_database(connection, expected, required=required)
    return len(verified)


def restore(bundle, sha256, profile=None):
    if profile is not None:
        assert_directory(profile.parent)
        absent(profile)
    with TemporaryDirectory(dir=profile.parent if profile else None) as temporary_directory:
        stage = Path(temporary_directory) / "profile"
        stage.mkdir()
        count = unpack(bundle, sha256, stage)
        if profile is not None:
            absent(profile)
            # Windows rename fails if a concurrent operation has already created the destination.
            stage.rename(profile)
    return {"state": "restore" if profile else "verify", "profile": str(profile) if profile else None,
            "bundle": str(bundle), "sha256": sha256.lower(), "databaseCount": count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("backup", "verify", "restore"):
        operation = commands.add_parser(command)
        operation.add_argument("--bundle", type=Path, required=True)
        if command in {"backup", "restore"}:
            operation.add_argument("--profile", type=Path, required=True)
        if command in {"verify", "restore"}:
            operation.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        result = (backup(args.profile, args.bundle) if args.command == "backup"
                  else restore(args.bundle, args.sha256, getattr(args, "profile", None)))
    except (ValueError, OSError, sqlite3.Error, BadZipFile, KeyError) as error:
        parser.exit(1, f"Studio profile recovery failed: {error}\n")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
