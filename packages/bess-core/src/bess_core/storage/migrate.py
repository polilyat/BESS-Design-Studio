"""Copy a local engineering database to an empty project schema atomically."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from .. import cad, repository, research, simulations, site_rules
from ..evidence_digest import canonical_digest
from .c1_review import SCHEMA as C1_SCHEMA
from .design_workspace import SCHEMA as WORKSPACE_SCHEMA
from .database import begin, create_tables
from .postgres import ProjectDatabase
from .solver_jobs import SCHEMA as JOB_SCHEMA


SCHEMAS = (repository.SCHEMA, research.SCHEMA, site_rules.SCHEMA, cad.SCHEMA, simulations.SCHEMA, C1_SCHEMA, WORKSPACE_SCHEMA, JOB_SCHEMA)
# Ordered by foreign-key dependency. Unknown tables, including credentials, are excluded.
TABLES = {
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
    "design_workspace_revision": ("revision", "workspace_json"),
    "design_twin_replay": ("id", "payload", "supersedes"),
    "design_source_version": ("id", "document_id", "payload", "replaced_by"),
    "design_protection_receipt": ("project_id", "receipt_id", "revision", "title", "created_at", "record_json"),
    "design_survey_draft": ("project_id", "actor_id", "version", "base_revision", "saved_at", "sheet_json",
                            "commit_signature", "commit_revision"),
    "workspace_solver_job": ("id", "actor", "request_id", "request_hash", "created_at", "job_json"),
}
OPTIONAL_TABLES = {"c1_review_revision", "design_workspace_revision", "design_twin_replay", "design_source_version",
                   "design_protection_receipt", "design_survey_draft", "workspace_solver_job"}
ACTOR_BOUND = {
    "design_survey_draft": "Local survey drafts are private to their authors. Keep the profile backup and recreate "
                           "drafts under the corresponding LAN accounts before moving this workflow.",
    "workspace_solver_job": "Local solver jobs bind requests, artifacts and leases to a local actor. Keep the profile "
                            "backup, export the job artifacts and start new jobs under the corresponding LAN accounts.",
}
SINGLETON_SEEDS = {"cad_workspace": [(1, 0)], "site_rule_settings": [(1, None, None, 0)]}


def _source_rows(conn: sqlite3.Connection, table: str, columns: tuple[str, ...]):
    # Composite keys must sort identically on both databases, independent of row insertion order.
    ordering = {"revision": "number", "site_rule_packet": "dossier_id, binding, study_id",
                "design_protection_receipt": "project_id, receipt_id",
                "design_survey_draft": "project_id, actor_id"}.get(table, columns[0])
    return conn.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY {ordering}")


def _check_protection(row, destination_id):
    project, receipt_id, revision, title, _, raw = row
    try:
        record = json.loads(raw)
        artifact = record["artifact"]
        valid = (record["receiptId"] == receipt_id == canonical_digest(artifact)
                 and artifact["inputSha256"] == canonical_digest(artifact["inputs"])
                 and artifact["projectId"] == project and artifact["revision"] == revision
                 and artifact["inputs"]["title"] == title)
    except (TypeError, ValueError, KeyError, RecursionError) as exc:
        raise ValueError("Invalid protection receipt in engineering snapshot") from exc
    if not valid:
        raise ValueError("Protection receipt hash or project/revision metadata differs from its artifact")
    if destination_id is not None and project != destination_id:
        raise ValueError(f"Protection receipt belongs to project {project}. Use its original project UUID as "
                         "--project-id to preserve the immutable artifact and its input identity.")


def _manifest(conn, source_tables: set[str], destination_id=None) -> tuple[str, dict[str, int]]:
    counts = {}
    digest = sha256(b"bess-engineering-import-v1\n")
    for table, columns in TABLES.items():
        if table not in source_tables:
            continue
        # Optional empty tables leave the imported engineering snapshot unchanged.
        if table in OPTIONAL_TABLES and not conn.execute(
                f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            continue
        digest.update(f"{table}\n".encode())
        counts[table] = 0
        for row in _source_rows(conn, table, columns):
            if table == "design_protection_receipt":
                _check_protection(row, destination_id)
            values = [dict(sha256=sha256(value).hexdigest()) if isinstance(value, bytes) else value for value in row]
            digest.update(json.dumps(values, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
            digest.update(b"\n")
            counts[table] += 1
    if counts.get("study") != 1 or counts.get("revision", 0) < 1:
        raise ValueError("Source must contain one BESS engineering study and its revision history")
    return digest.hexdigest(), counts


def migrate(source: Path, destination: ProjectDatabase) -> dict:
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as local:
        local.execute("BEGIN")
        source_tables = {name for (name,) in local.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
        digest, counts = _manifest(local, source_tables, str(destination.project_id))
        blockers = {table: reason for table, reason in ACTOR_BOUND.items() if counts.get(table)}
        if blockers:
            raise ValueError("Source has actor-bound engineering data. " + " ".join(
                f"{table}: {reason}" for table, reason in blockers.items()))
        destination.ensure_schema()
        with closing(destination.connect()) as remote, remote:
            begin(remote, write=True)
            for schema in SCHEMAS:
                create_tables(remote, schema)
            remote.execute("CREATE TABLE IF NOT EXISTS legacy_migration ("
                           "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), digest TEXT NOT NULL)")
            prior = remote.execute("SELECT digest FROM legacy_migration WHERE singleton = 1").fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("This project already imported a different engineering snapshot")
                return {"state": "already_imported", "digest": digest, "counts": counts}
            for table, columns in TABLES.items():
                seed = SINGLETON_SEEDS.get(table)
                existing = remote.execute(f"SELECT {', '.join(columns)} FROM {table} LIMIT 1").fetchall()
                if existing and existing != seed:
                    raise ValueError("Destination project already contains engineering data")
                if table not in counts:
                    continue
                if seed is not None:
                    remote.execute(f"DELETE FROM {table}")
                placeholders = ", ".join("?" for _ in columns)
                rows = _source_rows(local, table, columns)
                while batch := rows.fetchmany(32):
                    remote.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", batch)
                if columns[0] == "sequence" and counts[table]:
                    # Transactional restart keeps the next audit ID above the imported records.
                    (maximum,) = remote.execute(f"SELECT MAX(sequence) FROM {table}").fetchone()
                    remote.execute(f"ALTER TABLE {table} ALTER COLUMN sequence RESTART WITH {maximum + 1}")
            restored_digest, restored_counts = _manifest(remote, set(counts))
            if (restored_digest, restored_counts) != (digest, counts):
                raise ValueError("Imported project does not match the SQLite snapshot")
            remote.execute("INSERT INTO legacy_migration VALUES (1, ?)", (digest,))
            return {"state": "imported", "digest": digest, "counts": counts}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--project-id")
    parser.add_argument("--dsn")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--backup", type=Path, help="Write a consistent SQLite copy before importing")
    args = parser.parse_args()
    try:
        source = args.source.resolve(strict=True)
        if args.backup:
            handle = args.backup.open("xb")
            handle.close()
            try:
                with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original, \
                     closing(sqlite3.connect(args.backup)) as saved:
                    original.backup(saved)
            except BaseException:
                args.backup.unlink()
                raise
            source = args.backup
        if args.preview:
            with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                conn.execute("BEGIN")
                tables = {name for (name,) in conn.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                digest, counts = _manifest(conn, tables, str(UUID(args.project_id)) if args.project_id else None)
            result = {"state": "preview", "digest": digest, "counts": counts}
            blockers = {table: reason for table, reason in ACTOR_BOUND.items() if counts.get(table)}
            if blockers:
                result["blockers"] = blockers
            print(json.dumps(result))
            return
        if not args.project_id:
            parser.error("--project-id is required unless --preview is used")
        from ..server.database import dsn

        result = migrate(source, ProjectDatabase(args.dsn or dsn(), args.project_id))
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
