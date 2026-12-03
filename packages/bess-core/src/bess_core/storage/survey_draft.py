"""Private survey work in progress; separate from the engineering revision and export history."""
from hashlib import sha256
import json
from typing import Annotated

from pydantic import Field, StringConstraints

from ..design_workspace_survey import MAX_BYTES, SurveySheet
from ..models import DesignError, Model
from .c1_review import AtRevision, encoded, now


SCHEMA = """
CREATE TABLE IF NOT EXISTS design_survey_draft (
    project_id TEXT NOT NULL, actor_id TEXT NOT NULL, version INTEGER NOT NULL, base_revision INTEGER,
    saved_at TEXT, sheet_json TEXT, commit_signature TEXT, commit_revision INTEGER,
    PRIMARY KEY (project_id, actor_id)
);
"""


class ReadDraft(Model):
    pass


class DraftVersion(Model):
    expected_draft_version: Annotated[int, Field(ge=0)]


class SaveDraft(DraftVersion, AtRevision, SurveySheet):
    # A field engineer can expressly save unfinished work with a missing source.
    filename: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] = ""
    source_version: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


METHODS = {"get_design_survey_draft": ReadDraft, "save_design_survey_draft": SaveDraft,
           "discard_design_survey_draft": DraftVersion}


def sheet_json(params):
    content = params.model_dump(by_alias=True, exclude_unset=True, include=set(SurveySheet.model_fields))
    content.update(filename=params.filename, sourceVersion=params.source_version)
    # An empty patch and no site declarations have identical survey semantics across clients.
    if not content.get("siteSurvey"):
        content.pop("siteSurvey", None)
    try:
        if any(len((content.get(field) or "").encode("utf-8")) > MAX_BYTES for field in ("csvText", "originalCsvText")):
            raise DesignError("invalid_survey", "Tệp CSV vượt quá 1 MiB.")
        data = encoded(content)
        data.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise DesignError("invalid_survey", "Tệp và các trường phải là văn bản UTF-8 hợp lệ.") from exc
    return data


class SurveyDraft:
    def __init__(self, conn, project_id, actor_id, head_revision):
        self.conn = conn
        self.project_id = project_id
        self.actor_id = actor_id
        self.head_revision = head_revision
        row = conn.execute("SELECT version,base_revision,saved_at,sheet_json,commit_signature,commit_revision "
                           "FROM design_survey_draft WHERE project_id=? AND actor_id=?", (project_id, actor_id)).fetchone()
        (self.version, self.base, self.saved_at, self.sheet, self.signature, self.commit_revision) = (
            row or (0, None, None, None, None, None))

    def status(self, include_sheet=False):
        result = {"projectId": self.project_id, "headRevision": self.head_revision, "draftVersion": self.version,
                  "hasDraft": self.sheet is not None, "baseRevision": self.base}
        if include_sheet:
            result["draft"] = (json.loads(self.sheet) | {"baseRevision": self.base, "savedAt": self.saved_at}
                               if self.sheet is not None else None)
        return result

    def conflict(self):
        return DesignError("survey_draft_conflict", "Bản nháp hoặc phiên bản dự án đã thay đổi. Mở lại bản nháp và xem trước.",
                           actualDraftVersion=self.version, actualRevision=self.head_revision)

    def write(self, sheet=None, base=None, signature=None, commit_revision=None):
        self.version += 1
        self.sheet, self.base = sheet, base
        self.saved_at = now() if sheet is not None else None
        # Keep a version-only row after deletion to prevent an old editor overwriting the next draft.
        self.conn.execute("INSERT INTO design_survey_draft "
                          "(project_id,actor_id,version,base_revision,saved_at,sheet_json,commit_signature,commit_revision) "
                          "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(project_id,actor_id) DO UPDATE SET "
                          "version=excluded.version,base_revision=excluded.base_revision,saved_at=excluded.saved_at,"
                          "sheet_json=excluded.sheet_json,commit_signature=excluded.commit_signature,commit_revision=excluded.commit_revision",
                          (self.project_id, self.actor_id, self.version, base, self.saved_at, sheet, signature, commit_revision))
        return self.status()

    def dispatch(self, params):
        if isinstance(params, ReadDraft):
            return self.status(include_sheet=True)
        expected = params.expected_draft_version
        if isinstance(params, SaveDraft):
            if params.expected_revision != self.head_revision:
                raise self.conflict()
            data = sheet_json(params)
            if self.sheet == data and self.base == self.head_revision and expected in {self.version, self.version - 1}:
                return self.status()
            if expected != self.version:
                raise self.conflict()
            return self.write(data, self.head_revision)
        if self.sheet is None and expected in {self.version, self.version - 1}:
            return self.status()
        if expected != self.version:
            raise self.conflict()
        return self.write()

    def verify_commit(self, params):
        sheet = sheet_json(params)
        signature = sha256(encoded([params.draft_version, params.expected_revision, sheet]).encode()).hexdigest()
        if self.sheet is None and self.signature == signature and self.commit_revision == self.head_revision:
            return signature, True
        if (params.draft_version != self.version or self.base != params.expected_revision
                or self.head_revision != self.base or self.sheet != sheet):
            raise self.conflict()
        return signature, False
