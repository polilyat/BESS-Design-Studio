from copy import deepcopy
import json

import pytest
from pydantic import ValidationError

from bess_core.design_protection import Study, compare
from bess_core.evidence_digest import canonical_digest
from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


def inputs():
    down = {"device": "F2", "source": "Synthetic fuse curve", "edition": "test-1", "characteristic": "total-clearing",
            "interpolation": "log-log", "currentUnit": "kA", "timeUnit": "ms",
            "points": [{"current": 1, "earliest": 120, "latest": 150}, {"current": 4, "earliest": 30, "latest": 50}]}
    up = {"device": "Q1", "source": "Synthetic upstream curve", "edition": "test-1", "characteristic": "initial-operation",
          "interpolation": "log-log", "currentUnit": "A", "timeUnit": "s",
          "points": [{"current": 1000, "earliest": .38, "latest": .5}, {"current": 4000, "earliest": .12, "latest": .18}]}
    return {"title": "Series test", "basis": "synthetic", "circuit": "Q1 -> F2", "faultBasis": "same-series-current",
            "downstream": down, "upstream": up, "requiredMargin": 100, "marginUnit": "ms", "marginSource": "test limit",
            "faults": [{"location": "load", "current": 2, "currentUnit": "kA", "source": "test current"},
                       {"location": "branch", "current": 4000, "currentUnit": "A", "source": "test current"}]}


def test_time_current_envelopes_and_units():
    src = inputs()
    result = compare(Study.model_validate(src))
    a, b = result["rows"]
    assert a["status"] == "pass"
    assert a["currentA"] == 2000
    assert a["downstreamS"] == pytest.approx([.06, (.15 * .05)**.5])
    assert a["upstreamS"] == pytest.approx([(.38 * .12)**.5, (.5 * .18)**.5])
    assert b["status"] == result["status"] == "uncertain"
    assert [b["minimumMarginS"], b["maximumMarginS"]] == pytest.approx([.07, .15])
    src["requiredMargin"] = 151
    result = compare(Study.model_validate(src))
    assert result["rows"][1]["status"] == result["status"] == "fail"


@pytest.mark.parametrize("change", ["missing_source", "no_fault", "outside", "unregistered_point", "missing_bound",
                                    "unknown_path", "missing_margin", "wrong_characteristic", "same_device"])
def test_unknowns_remain_insufficient(change):
    src = inputs()
    if change == "missing_source":
        src["downstream"]["source"] = ""
    elif change == "no_fault":
        src["faults"] = []
    elif change == "outside":
        src["faults"][0]["current"] = 7
    elif change == "unregistered_point":
        src["upstream"]["interpolation"] = "tabulated"
    elif change == "missing_bound":
        src["upstream"]["points"][0]["latest"] = None
    elif change == "unknown_path":
        src["faultBasis"] = "unknown"
    elif change == "missing_margin":
        src["requiredMargin"] = None
    elif change == "wrong_characteristic":
        src["downstream"]["characteristic"] = "initial-operation"
    else:
        src["downstream"]["device"] = src["upstream"]["device"]
    result = compare(Study.model_validate(src))
    assert result["status"] == "insufficient"
    assert result["missing"] or result["rows"][0]["missing"]


def test_invalid_and_reversed_points_are_rejected():
    src = inputs()
    for points in ([{"current": -1}], [{"current": 1, "earliest": 2, "latest": 1}], [{"current": 5}, {"current": 3}]):
        src["upstream"]["points"] = points
        with pytest.raises(ValidationError):
            Study.model_validate(src)


def test_normal_project_rpc_persists_and_reopens_revision_bound_receipts(tmp_path):
    path = tmp_path / "project.sqlite"
    call = DesignWorkspace(path, "study-a").dispatch
    body = {"study": inputs(), "expectedRevision": 0}
    receipt = call("calculate_design_protection", body, role="viewer")
    assert call("list_design_protection", {}) == []
    with pytest.raises(DesignError, match="quyền"):
        call("save_design_protection", body, role="viewer")
    assert call("save_design_protection", body) == call("save_design_protection", body) == receipt
    assert len(call("list_design_protection", {})) == 1
    changed = deepcopy(body)
    changed["study"]["requiredMargin"] += 1
    other = call("save_design_protection", changed)
    assert other["artifact"]["inputSha256"] != receipt["artifact"]["inputSha256"]
    first = call("get_design_workspace", {})["design"]
    call("save_design_workspace", {"expectedRevision": 0, "design": first | {"name": "Updated"}})
    with pytest.raises(DesignError) as exc:
        call("save_design_protection", body)
    assert exc.value.code == "revision_conflict"
    reopened = DesignWorkspace(path, "study-a").dispatch("get_design_protection", {"receiptId": receipt["receiptId"]}, role="viewer")
    assert json.loads(json.dumps(reopened)) == receipt
    assert canonical_digest(receipt["artifact"]) == receipt["receiptId"]
    assert receipt["artifact"]["revision"] == 0
    foreign = DesignWorkspace(path, "study-b").dispatch
    assert foreign("list_design_protection", {}) == []
    with pytest.raises(DesignError) as exc:
        foreign("get_design_protection", {"receiptId": receipt["receiptId"]})
    assert exc.value.code == "unknown_receipt"


def test_profile_backup_restores_and_reopens_actual_project_receipt(tmp_path):
    from pathlib import Path
    from runpy import run_path

    from bess_core.storage.local_projects import LocalProjects

    recovery = run_path(str(Path(__file__).resolve().parents[3] / "deploy/studio_profile_recovery.py"))
    profile = tmp_path / "profile"
    projects = LocalProjects(profile / "local-workspaces")
    project = projects.create_project("Protection recovery")
    stored = projects.dispatch(project, "save_design_protection", {"expectedRevision": 0, "study": inputs()})
    bundle, restored = tmp_path / "engineering.zip", tmp_path / "reopened"
    backup = recovery["backup"](profile, bundle)
    recovery["restore"](bundle, backup["sha256"], restored)
    copy = LocalProjects(restored / "local-workspaces")
    reopened = copy.dispatch(copy.require_project(project["id"]), "get_design_protection", {"receiptId": stored["receiptId"]})
    assert reopened == stored


def test_recovery_rejects_wrong_protection_primary_key_on_project_and_legacy_stores():
    import sqlite3
    from contextlib import closing
    from pathlib import Path
    from runpy import run_path

    from bess_core.design_protection import SCHEMA

    recovery = run_path(str(Path(__file__).resolve().parents[3] / "deploy/studio_profile_recovery.py"))
    for allowed in (recovery["PROJECT_TABLES"], recovery["LEGACY_TABLES"]):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.executescript(SCHEMA.replace("PRIMARY KEY(project_id,receipt_id)", "PRIMARY KEY(receipt_id)"))
            with pytest.raises(ValueError, match="protection-receipt schema"):
                recovery["check_database"](conn, allowed, required=())
