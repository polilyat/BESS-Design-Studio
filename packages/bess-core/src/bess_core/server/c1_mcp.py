"""Expose a configured project's C1 review and design workspace through MCP stdio."""

import argparse
import json
import os
import ssl
import sys
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import ValidationError

from ..desktop import api, server_url
from ..models import DesignError
from ..storage.solver_jobs import PARAMS as SOLVER_JOB_PARAMS, READ as SOLVER_JOB_READ
from ..storage.c1_review import PARAMS as C1_PARAMS
from ..storage.design_workspace import ASSISTANT_PREVIEW, PARAMS as WORKSPACE_PARAMS, READ as WORKSPACE_READ


PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
DESCRIPTIONS = {
    "calculate_design_protection": "Compare supplied time-current bands at stated series fault currents for the current revision.",
    "save_design_protection": "Persist a verified project and revision-bound protection study with inputs, units and sources.",
    "list_design_protection": "List up to 25 saved protection receipts in this project, newest first.",
    "get_design_protection": "Reopen a project protection receipt and verify its artifact hash.",
    "list_solver_jobs": "List this project's versioned solver jobs and current applicability.",
    "get_solver_job": "Read a project solver job, its provenance, and its artifact manifest.",
    "start_solver_job": "Queue a registered reference fixture or a declared import at the expected design and CAD revisions.",
    "cancel_solver_job": "Cancel an active project solver job.",
    "retry_solver_job": "Retry a cancelled or failed job with a new request ID.",
    "export_solver_job": "Read a hash-checked result or its versioned evidence package.",
    "get_c1_review": "Read the current saved C1 review, active calculation and approval limits.",
    "preview_c1_review": "Evaluate draft C1 inputs against the expected saved revision without saving or recording a check.",
    "save_c1_review": "Save concept inputs against the expected project revision and invalidate the previous check and decision.",
    "check_c1_review": "Record the CAD, electrical and thermal reference checks for the saved review revision.",
    "decide_c1_review": "Record or update a concept-only decision with a review note. Reviewer permission is required.",
    "export_c1_review": "Return an HTML report or draft DXF as content for the expected saved revision.",
    "export_design_twin_sample": "Export the exact selected replay sample with its authorized source edition.",
    "get_design_twin": "Read a project replay with mapping history, time-stamped samples and provenance.",
    "import_design_twin": "Store replay evidence bound to this project and revision. This does not control equipment.",
    "find_design_sources": "Find accessible project source editions by object IDs.",
    "open_design_source": "Read an authorized exact source edition and locator.",
    "save_design_source": "Register a source edition, locator, access and usage rights in this project.",
    "get_design_workspace": "Read the current saved design workspace or a specific workspace revision.",
    "measure_design_cad_clearance": "Measure surface-to-surface separation in mm of two installed upright CAD prisms on one saved revision.",
    "preview_design_workspace": "Evaluate a draft design against the expected workspace revision without saving it.",
    "save_design_workspace": "Save a design against the expected workspace revision.",
    "import_design_fixture": "Load a registered training fixture into an empty design workspace.",
    "preview_design_survey": "Preview a mapped UTF-8 survey CSV with per-cell errors and proposed port coordinates in mm.",
    "commit_design_survey": "Atomically import the mapped survey into this project at the expected revision.",
    "get_design_survey_draft": "Reopen the current account's explicitly saved, private survey draft in this project.",
    "save_design_survey_draft": "Save an unfinished field sheet privately, without changing the engineering design.",
    "discard_design_survey_draft": "Discard only the current account's survey draft at its expected version.",
    "check_design_workspace": "Record engineering checks against the expected workspace revision.",
    "decide_design_workspace": "Record a technical approval, return, or investor decision on the expected workspace revision.",
    "export_design_workspace": "Export a saved project revision as JSON, HTML, PDF (base64), DXF, STEP, OpenSCAD (scad), bom-csv or diagnostic-json. Supply expectedRevision for the current head and optional sourceRevision for history. Returns byte length and SHA-256.",
    ASSISTANT_PREVIEW: "Preview a waypoint change and return a confirmation token for the issuing account and revision.",
    "confirm_design_assistant_waypoint": "Apply a previously previewed waypoint change with its confirmation token.",
    "record_design_assistant_waypoint_input": "Record which dimensions an engineer must provide for a waypoint change.",
}
PARAMS = C1_PARAMS | WORKSPACE_PARAMS | SOLVER_JOB_PARAMS
READ_ONLY = {"get_c1_review", "preview_c1_review", "export_c1_review", ASSISTANT_PREVIEW} | WORKSPACE_READ | SOLVER_JOB_READ


def tools():
    return [
        {"name": name, "description": description, "inputSchema": PARAMS[name].model_json_schema(by_alias=True),
         "annotations": {"readOnlyHint": name in READ_ONLY, "openWorldHint": False}}
        for name, description in DESCRIPTIONS.items()
    ]


class Session:
    def __init__(self, invoke):
        self.invoke = invoke
        self.initialized = False
        self.negotiated = False

    def respond(self, line):
        request_id = None

        def error(code, message):
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            return error(-32700, "Parse error")
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)
                or ("id" in request and type(request["id"]) not in (int, str))):
            return error(-32600, "Invalid Request")
        method = request["method"]
        params = request.get("params", {})
        if "id" not in request:
            if self.negotiated and method == "notifications/initialized":
                self.initialized = True
            return None
        request_id = request["id"]
        if not isinstance(params, dict):
            return error(-32602, "Invalid params")
        if method == "initialize" and not self.negotiated:
            version = params.get("protocolVersion")
            if not isinstance(version, str):
                return error(-32602, "Invalid protocol version")
            self.negotiated = True
            result = {"protocolVersion": version if version in PROTOCOLS else PROTOCOLS[-1],
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "bess-c1-review", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return error(-32002, "Server not initialized")
        elif method == "tools/list":
            result = {"tools": tools()}
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if not isinstance(name, str) or name not in DESCRIPTIONS or not isinstance(args, dict):
                return error(-32602, "Invalid tool or arguments")
            try:
                validated = PARAMS[name].model_validate(args)
                data = self.invoke(name, validated.model_dump(by_alias=True, exclude_unset=True))
                result = {"structuredContent": data, "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
            except ValidationError:
                return error(-32602, "Invalid tool arguments")
            except DesignError as failure:
                data = {"code": failure.code, "message": str(failure), **failure.details}
                result = {"isError": True, "structuredContent": data,
                          "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        else:
            return error(-32601, "Method not found")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}


def origin(value):
    parts = urlsplit(value)
    if (parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}
            and not (parts.username or parts.password or parts.query or parts.fragment)
            and parts.path in ("", "/")):
        _ = parts.port
        return parts._replace(path="").geturl()
    return server_url(value)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="Studio HTTPS origin (HTTP is allowed on loopback)")
    parser.add_argument("--project", required=True, type=UUID, help="Studio project ID")
    parser.add_argument("--ca-file", help="PEM CA for an internal Studio HTTPS certificate")
    args = parser.parse_args(argv)
    token = os.environ.get("BESS_STUDIO_MCP_TOKEN", "").strip()
    try:
        server = origin(args.server)
        tls = ssl.create_default_context(cafile=args.ca_file)
    except (DesignError, ValueError, OSError) as failure:
        parser.error(str(failure))
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    with httpx.Client(verify=tls, trust_env=False, follow_redirects=False) as client:
        endpoint = f"/v1/projects/{args.project}/engineering/"

        def invoke(method, body):
            if not token:
                raise DesignError("unauthorized", "Set BESS_STUDIO_MCP_TOKEN to a Studio session token.")
            return api(client, server, endpoint + method, body, token)

        session = Session(invoke)
        for line in sys.stdin:
            response = session.respond(line)
            if response is not None:
                print(json.dumps(response, ensure_ascii=False, allow_nan=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
