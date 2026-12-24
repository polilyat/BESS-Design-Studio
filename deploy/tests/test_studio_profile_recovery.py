from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from deploy import studio_profile_recovery as recovery


PROJECT = "e2f4e89c-9689-4209-b77c-e9c512c5e6bc"
ENGINEERING = recovery.CATALOG.parent / PROJECT / "engineering.sqlite"
DRAFT_TABLE = """
    CREATE TABLE design_survey_draft (
        project_id TEXT NOT NULL, actor_id TEXT NOT NULL, version INTEGER NOT NULL, base_revision INTEGER,
        saved_at TEXT, sheet_json TEXT, commit_signature TEXT, commit_revision INTEGER,
        PRIMARY KEY (project_id, actor_id)
    );
"""


class ProfileRecovery(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profile = self.root / "source"
        self.bundle = self.root / "before.zip"
        self.target = self.root / "restored"
        self.create_database(recovery.CATALOG, f"""
            CREATE TABLE projects (id TEXT PRIMARY KEY, title TEXT, created TEXT);
            CREATE TABLE notes (id TEXT PRIMARY KEY, project TEXT REFERENCES projects(id), text TEXT, created TEXT, author TEXT);
            INSERT INTO projects VALUES ('{PROJECT}', 'Engineering pilot', '2026-11-29');
            INSERT INTO projects VALUES ('77273920-86a3-47e8-90ba-c83d8f2fa57f', 'Unopened new project', '2026-11-29');
            INSERT INTO notes VALUES ('note-01','{PROJECT}','Retain this decision context','2026-11-29','QA');
        """)
        self.create_database(ENGINEERING, """
            CREATE TABLE design_workspace_revision (revision INTEGER PRIMARY KEY, workspace_json TEXT);
            INSERT INTO design_workspace_revision VALUES (1, '{"designRevision":1,"cadRevision":1,"decisions":[]}');
            INSERT INTO design_workspace_revision VALUES (2, '{"designRevision":1,"cadRevision":1,"decisions":["approve"]}');
            INSERT INTO design_workspace_revision VALUES (3, '{"designRevision":1,"cadRevision":1,"decisions":["approve","accept"]}');
        """)
        self.create_database(recovery.LEGACY, """
            CREATE TABLE c1_review_revision (revision INTEGER PRIMARY KEY, design_json TEXT, check_json TEXT, decision_json TEXT);
            INSERT INTO c1_review_revision VALUES (1, '{}', '{}', '{"decision":"hold"}');
        """)

    def create_database(self, relative, script):
        path = self.profile / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(script)

    def stored_rows(self, root, relative, table):
        with closing(sqlite3.connect(root / relative)) as db:
            return db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()

    def test_restore_carries_all_design_history_notes_and_legacy_but_no_account_or_webview(self):
        (self.profile / "studio-binding.json").write_text('{"token":"SECRET"}')
        (self.profile / "WebView2").mkdir()
        (self.profile / "WebView2" / "Cookies").write_text("SECRET")
        receipt = recovery.backup(self.profile, self.bundle)
        with ZipFile(self.bundle) as archive:
            self.assertEqual(set(archive.namelist()), {"manifest.json", recovery.LEGACY.as_posix(),
                                                     recovery.CATALOG.as_posix(), ENGINEERING.as_posix()})
        self.assertEqual(recovery.restore(self.bundle, receipt["sha256"])["databaseCount"], 3)
        recovery.restore(self.bundle, receipt["sha256"], self.target)
        for path, table in [(recovery.CATALOG, "projects"), (recovery.CATALOG, "notes"),
                            (ENGINEERING, "design_workspace_revision"), (recovery.LEGACY, "c1_review_revision")]:
            self.assertEqual(self.stored_rows(self.profile, path, table), self.stored_rows(self.target, path, table))
        self.assertFalse((self.target / "studio-binding.json").exists())
        self.assertFalse((self.target / "WebView2").exists())

    def test_wrong_checksum_bad_database_hash_and_wrong_target_leave_targets_untouched(self):
        receipt = recovery.backup(self.profile, self.bundle)
        self.target.mkdir()
        sentinel = self.target / "keep"
        sentinel.write_text("unchanged")
        with self.assertRaisesRegex(ValueError, "new path"):
            recovery.restore(self.bundle, receipt["sha256"], self.target)
        self.assertEqual(sentinel.read_text(), "unchanged")
        empty_target = self.root / "empty-target"
        with self.assertRaisesRegex(ValueError, "bundle SHA-256"):
            recovery.restore(self.bundle, "0" * 64, empty_target)
        self.assertFalse(empty_target.exists())

        changed = self.root / "changed.zip"
        with ZipFile(self.bundle) as original, ZipFile(changed, "x") as tampered:
            for name in original.namelist():
                payload = original.read(name)
                tampered.writestr(name, payload + b"tampered" if name == ENGINEERING.as_posix() else payload)
        with self.assertRaisesRegex(ValueError, "database SHA-256"):
            recovery.restore(changed, recovery.digest(changed), empty_target)
        self.assertFalse(empty_target.exists())

    def test_unknown_account_table_aborts_and_zip_cannot_escape_target(self):
        self.create_database(ENGINEERING, "CREATE TABLE credentials (token TEXT); INSERT INTO credentials VALUES ('SECRET');")
        with self.assertRaisesRegex(ValueError, "Unexpected SQLite schema"):
            recovery.backup(self.profile, self.bundle)
        self.assertFalse(self.bundle.exists())

        escaped = "../outside.sqlite"
        with ZipFile(self.bundle, "x") as archive:
            archive.writestr("manifest.json", json.dumps({"format": recovery.FORMAT, "files": {escaped: "0" * 64}}))
            archive.writestr(escaped, b"unauthorized file")
        with self.assertRaisesRegex(ValueError, "unexpected path"):
            recovery.restore(self.bundle, recovery.digest(self.bundle), self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse((self.root / "outside.sqlite").exists())

    def test_committed_wal_revision_survives_backup(self):
        with closing(sqlite3.connect(self.profile / ENGINEERING)) as source:
            source.execute("PRAGMA journal_mode=WAL")
            source.execute("INSERT INTO design_workspace_revision VALUES (4, '{}')")
            source.commit()
            self.assertTrue((self.profile / (str(ENGINEERING) + "-wal")).exists())
            receipt = recovery.backup(self.profile, self.bundle)
        recovery.restore(self.bundle, receipt["sha256"], self.target)
        self.assertEqual(self.stored_rows(self.target, ENGINEERING, "design_workspace_revision")[-1], (4, "{}"))

    def test_optional_survey_drafts_keep_actor_scope_after_restore(self):
        self.create_database(ENGINEERING, DRAFT_TABLE + f"""
            INSERT INTO design_survey_draft VALUES
                ('{PROJECT}', 'owner-a', 2, 3, '2026-11-29', '{{"filename":"a.csv"}}', NULL, NULL),
                ('{PROJECT}', 'editor-b', 3, NULL, NULL, NULL, 'saved signature', 2);
        """)
        receipt = recovery.backup(self.profile, self.bundle)
        recovery.restore(self.bundle, receipt["sha256"], self.target)
        self.assertEqual(self.stored_rows(self.target, ENGINEERING, "design_survey_draft"),
                         self.stored_rows(self.profile, ENGINEERING, "design_survey_draft"))

    def test_malformed_draft_schema_is_refused_before_backup_or_restore_publication(self):
        receipt = recovery.backup(self.profile, self.bundle)
        malformed = DRAFT_TABLE.replace("PRIMARY KEY (project_id, actor_id)", "PRIMARY KEY (project_id, version)")
        self.create_database(ENGINEERING, malformed)
        untrusted = self.root / "untrusted.zip"
        with self.assertRaisesRegex(ValueError, "Unexpected survey-draft schema"):
            recovery.backup(self.profile, untrusted)
        self.assertFalse(untrusted.exists())

        db = self.profile / ENGINEERING
        with ZipFile(self.bundle) as valid, ZipFile(untrusted, "x") as changed:
            manifest = json.loads(valid.read("manifest.json"))
            self.assertEqual(recovery.digest(self.bundle), receipt["sha256"])
            manifest["files"][ENGINEERING.as_posix()] = recovery.digest(db)
            changed.writestr("manifest.json", json.dumps(manifest))
            for name in manifest["files"]:
                changed.writestr(name, db.read_bytes() if name == ENGINEERING.as_posix() else valid.read(name))
        with self.assertRaisesRegex(ValueError, "Unexpected survey-draft schema"):
            recovery.restore(untrusted, recovery.digest(untrusted), self.target)
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
