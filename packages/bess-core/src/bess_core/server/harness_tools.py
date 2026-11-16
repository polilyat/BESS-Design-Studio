"""Expose project-scoped capability grants and independent CAD verification to the harness."""

import json
import logging
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, field_validator

from ..models import DesignError
from .database import event, setting


CAD = {"name": "cad_review", "agent": "cad",
       "description": "Kiểm lại khối CAD, kích thước, khe hở, đầu cực và netlist của bản nháp pack hiện hành."}


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alias: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    description: str = Field(min_length=1, max_length=300)
    projectIds: list[UUID] = Field(min_length=1, max_length=100)
    endpoint: str = Field(max_length=500)
    tool: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,128}$")
    readOnly: Literal[True]
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    tokenFile: Path | None = None

    @field_validator("endpoint")
    @classmethod
    def https_endpoint(cls, endpoint):
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None
                or url.query or url.fragment or "\\" in endpoint or any(ord(char) < 33 for char in endpoint)
                or not endpoint.isascii() or url.port == 0):
            raise ValueError("Expected a fixed HTTPS endpoint")
        return endpoint

    @field_validator("arguments")
    @classmethod
    def bounded_arguments(cls, arguments):
        if len(json.dumps(arguments, allow_nan=False).encode()) > 8000:
            raise ValueError("MCP arguments exceed 8 KiB")
        return arguments


GRANTS = TypeAdapter(Annotated[list[Grant], Field(max_length=24)])


def _grants(project_id):
    try:
        configured = setting("BESS_STUDIO_MCP_GRANTS") or "[]"
        if len(configured) > 64_000:
            raise ValueError("MCP grants exceed size limit")
        grants = [grant for grant in GRANTS.validate_json(configured) if UUID(str(project_id)) in grant.projectIds]
        if len({grant.alias for grant in grants}) != len(grants):
            raise ValueError("Duplicate project MCP grant alias")
    except (OSError, ValueError, RecursionError):
        logging.warning("Ignoring invalid Studio MCP capability grants")
        return {}
    return {"mcp." + grant.alias: grant for grant in grants}


def _authorize(conn, run):
    row = conn.execute("""SELECT p.kind FROM members m JOIN projects p ON p.id=m.project_id
                         WHERE m.project_id=%s AND m.user_id=%s AND m.role IN ('editor','reviewer','owner')
                         FOR SHARE OF m""", (run["project_id"], run["user_id"])).fetchone()
    if row is None:
        raise DesignError("forbidden", "Bạn không còn quyền thao tác trong dự án.")
    return row["kind"]


def catalog(conn, run):
    kind = _authorize(conn, run)
    tools = [CAD.copy()] if kind == "design" else []
    tools.extend({"name": name, "agent": "integration", "description": grant.description}
                 for name, grant in _grants(run["project_id"]).items())
    return tools


def _cad_review(conn, run):
    from ..pack_design import PackRequirements
    from ..pack_review import verify_pack
    from .engineering import project
    from .module_workflow import latest, module_project, pack_manifest, workflow_design

    project_id = run["project_id"]
    description = module_project(conn, project_id, lock=True)
    repo = project(project_id).repository
    with repo.path.in_transaction(conn, write=True) as technical:
        revision = technical.execute("SELECT head_id FROM study WHERE id=?", (repo.study_id,)).fetchone()[0]
    if run.get("harness_revision") not in {None, revision}:
        raise DesignError("revision_conflict", "Revision đã đổi trước bước tự kiểm CAD.", currentRevisionId=revision)
    row = latest(conn, project_id, lock=True)
    if not row or (row["manifest"] or {}).get("kind") != "pack" or row["approved_by"]:
        return {"revisionId": revision, "blocked": True, "description": "Chưa có bản nháp pack hiện hành để kiểm CAD.",
                "checks": [{"id": "cad.draft", "label": "Bản nháp pack", "status": "insufficient",
                            "detail": "Cần tạo bản nháp pack trước."}]}
    workflow = str(row["id"])
    draft_hash = row["draft_hash"]
    if (row["revision_id"] != revision or not draft_hash
            or (run.get("harness_workflow") is not None and str(run["harness_workflow"]) != workflow)
            or run.get("harness_draft_hash") not in {None, draft_hash}):
        raise DesignError("workflow_conflict", "Bản nháp đã đổi trước bước tự kiểm CAD.")
    design = workflow_design(repo, row, description["title"])
    components = row["manifest"].get("components")
    manifest = pack_manifest(revision, design, row["manifest"].get("review"), components, row["manifest"].get("facts"),
                             canonical=bool(row["requirements"].get("powerstackCadVersion")
                                            or row["requirements"].get("layout") == "concept"))
    if manifest != row["manifest"] or manifest["inputSha256"] != draft_hash:
        raise DesignError("workflow_conflict", "Dữ liệu CAD không khớp mã băm của bản nháp.")
    if row["requirements"].get("layout") == "concept" and row["manifest"]["review"].get("cabinetEvidence"):
        from ..concept_refinement import recheck_concept

        review = row["manifest"]["review"]
        checks = [item for item in recheck_concept(design, review["layout"]) if item["id"].startswith("cad.")]
        checks.extend(item for item in review["checks"] if not item["id"].startswith("cad."))
    elif row["requirements"].get("layout") == "concept":
        from ..concept_refinement import recheck_concept

        checks = recheck_concept(design, row["manifest"]["review"]["layout"])
    elif row["requirements"].get("powerstackCellFirst"):
        from ..powerstack_verify import check_detailed

        checks = check_detailed(design, components)
    elif row["requirements"].get("layout") == "st255cs-2h":
        from ..powerstack import verify

        checks = verify(design, components)
    elif components is not None:
        from ..rack_pack import verify

        checks = verify(design, components)
    else:
        checks = verify_pack(design, PackRequirements.model_validate(row["requirements"]), revision)
    counts = {status: sum(check["status"] == status for check in checks) for status in ("pass", "fail", "insufficient")}
    summary = (f"Open CASCADE kiểm lại bản nháp CAD. {counts['pass']} đạt, {counts['fail']} chưa đạt, "
               f"{counts['insufficient']} chưa đủ cơ sở.")
    receipt = {"revisionId": revision, "workflowId": workflow, "draftHash": draft_hash,
               "description": summary, "checks": checks, "counts": counts}
    event(conn, run, "stage", {"stage": "cad_review", "label": summary, **receipt})
    event(conn, run, "artifact", {"type": "module", "id": workflow, "revisionId": revision, "panel": "problems",
                                   "label": "Mở CAD và kết quả tự kiểm"})
    return receipt


def _token(grant):
    if grant.tokenFile is None:
        return None
    try:
        with grant.tokenFile.open(encoding="utf-8") as stream:
            value = stream.read(8193).strip()
        if 0 < len(value) <= 8192 and value.isascii() and all(33 <= ord(char) <= 126 for char in value):
            return value
    except (OSError, UnicodeError):
        pass
    raise DesignError("mcp_unavailable", "Không đọc được khóa truy cập của máy chủ MCP đã cấp quyền.")


def invoke(conn, run, name):
    kind = _authorize(conn, run)
    if name == CAD["name"] and kind == "design":
        return _cad_review(conn, run)
    grant = _grants(run["project_id"]).get(name)
    if grant is None:
        raise DesignError("mcp_forbidden", "Công cụ chưa được cấp quyền cho dự án này.")
    from .mcp_client import call

    reference = call(grant.endpoint, grant.tool, grant.arguments, token=_token(grant))
    summary = f"MCP {grant.alias} đã trả dữ liệu tham khảo."
    revision = run.get("harness_revision")
    event(conn, run, "stage", {"stage": "mcp", "label": summary, "tool": name, "revisionId": revision})
    return {"description": summary, "tool": name, "revisionId": revision, "reference": reference}
