import json
import sqlite3
from copy import deepcopy
from html import unescape
from re import DOTALL, search

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


def check(dispatch, snapshot):
    return dispatch("check_design_workspace", {"expectedRevision": snapshot["revision"]})


def save(dispatch, snapshot, design):
    return dispatch("save_design_workspace", {"expectedRevision": snapshot["revision"], "design": design})


def approve(dispatch, snapshot):
    return dispatch("decide_design_workspace", {
        "expectedRevision": snapshot["revision"], "action": "approve", "note": "QA only",
    }, "qa-chief", "reviewer")


def ready_design(dispatch):
    initial = dispatch("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    design = initial["design"]
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    return initial, design


def verify_exports(dispatch, snapshot):
    args = {"expectedRevision": snapshot["revision"]}
    archived = json.loads(dispatch("export_design_workspace", args | {"format": "json"})["content"])
    report = dispatch("export_design_workspace", args | {"format": "html"})["content"]
    assert archived == json.loads(unescape(search(r"<pre>(.*?)</pre>", report, flags=DOTALL)[1])) == snapshot
    return report.split("<details><summary>Bản ghi JSON")[0]


def test_oem_qualification_is_separate_from_checked_model_and_declared_document(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "oem.db").dispatch
    initial, design = ready_design(dispatch)
    design["evidence"].append({"id": "QA-OEM", "available": True, "label": "Đối chiếu độc lập OEM",
                               "source": "QA placeholder, no document or measurement"})
    ordinary = check(dispatch, save(dispatch, initial, design))
    assert ordinary["technicalReady"]
    assert ordinary["analysis"]["oemQualification"] == {"status": "not-required", "reasons": []}
    evidence = next(row for row in ordinary["analysis"]["results"] if row["objectId"] == "QA-OEM")
    assert evidence["status"] == "declared"
    assert "Đối chiếu độc lập OEM</td><td>Đã khai báo" in verify_exports(dispatch, ordinary)
    signed = approve(dispatch, ordinary)
    assert signed["state"] == "approved"

    design["oemBasis"] = {"required": True}
    missing = check(dispatch, save(dispatch, signed, design))
    assert missing["analysis"]["thermal"]["assessment"] == "pass"
    assert missing["analysis"]["oemQualification"]["status"] == "insufficient"
    assert missing["analysis"]["checkedSampleCount"] == 4
    assert not missing["technicalReady"]
    assert "Chưa đủ bằng chứng" in verify_exports(dispatch, missing)
    with pytest.raises(DesignError, match="Chưa đủ kết quả đạt và bằng chứng"):
        approve(dispatch, missing)

    excluded_basis = {key: value for key, value in missing["design"].items() if key != "oemBasis"}
    assert save(dispatch, missing, excluded_basis) == missing
    assert save(dispatch, missing, excluded_basis | {"oemBasis": None}) == missing

    design = deepcopy(missing["design"])
    design["oemBasis"] |= {
        "documentId": "QA-OEM-1", "edition": "R2", "sourceLocator": "QA source § 4",
        "usePermission": "QA scope receipt", "operatingConditions": "QA test profile",
        "measurementBoundary": "QA cell surface, group R3", "measurementSource": "QA report",
        "instrumentation": "QA calibration receipt", "measurementUnits": "QA °C",
        "toleranceSource": "QA protocol § 1", "maxTmaxErrorK": 0.0,
        "maxSpreadErrorK": 0.0, "independentReviewer": "QA reviewer placeholder",
    }
    synthetic = check(dispatch, save(dispatch, missing, design))
    assert synthetic["analysis"]["oemQualification"]["status"] == "insufficient"
    assert not synthetic["technicalReady"]
    design["thermalDataKind"] = "supplied"
    declared = check(dispatch, save(dispatch, synthetic, design))
    assert declared["analysis"]["oemQualification"]["status"] == "unverified"
    assert declared["analysis"]["independentlyVerifiedSampleCount"] == 0
    assert declared["analysis"]["checkedSampleCount"] == 4 and not declared["technicalReady"]
    report = verify_exports(dispatch, declared)
    assert "Chưa xác minh độc lập" in report and "QA protocol § 1" in report
    assert "QA-OEM-1" in report and "QA reviewer placeholder" in report
    with pytest.raises(DesignError, match="Chưa đủ kết quả đạt và bằng chứng"):
        approve(dispatch, declared)
    historic = dispatch("get_design_workspace", {"revision": signed["revision"]})
    assert historic["state"] == "approved" and historic["decisions"] == signed["decisions"]
    assert historic["analysis"]["oemQualification"]["status"] == "not-required"


def test_changed_measurement_boundary_requires_current_thermal_source_even_for_legacy_projects(tmp_path):
    path = tmp_path / "legacy.db"
    dispatch = DesignWorkspace(path).dispatch
    initial, design = ready_design(dispatch)
    signed = approve(dispatch, check(dispatch, save(dispatch, initial, design)))
    with sqlite3.connect(path) as db:
        for number, payload in db.execute("SELECT revision, workspace_json FROM design_workspace_revision").fetchall():
            legacy = json.loads(payload)
            del legacy["thermalSourceBoundary"]
            db.execute("UPDATE design_workspace_revision SET workspace_json=? WHERE revision=?",
                       (json.dumps(legacy), number))
        prior_rows = db.execute("SELECT * FROM design_workspace_revision ORDER BY revision").fetchall()

    reopened = dispatch("get_design_workspace", {})
    assert reopened == signed
    changed = save(dispatch, reopened, reopened["design"] | {"thermalBoundary": "QA boundary from another probe"})
    rerun = check(dispatch, changed)
    thermal = rerun["analysis"]["thermal"]
    assert rerun["cadRevision"] == signed["cadRevision"]
    assert rerun["state"] == "blocked" and rerun["analysis"]["checkedSampleCount"] == 0
    assert not thermal["sourceMatchesCase"] and thermal["assessment"] == "insufficient"
    assert "Ranh giới đo nhiệt đã đổi" in verify_exports(dispatch, rerun)
    assert thermal["tmax"] == signed["analysis"]["thermal"]["tmax"]
    assert thermal["delta"] == signed["analysis"]["thermal"]["delta"]
    with pytest.raises(DesignError, match="Chưa đủ kết quả đạt và bằng chứng"):
        approve(dispatch, rerun)

    # Models saved by RC2 after the boundary edit also need to recover the original source boundary.
    with sqlite3.connect(path) as db:
        for number, payload in db.execute("SELECT revision, workspace_json FROM design_workspace_revision WHERE revision>?",
                                          (signed["revision"],)).fetchall():
            legacy = json.loads(payload)
            del legacy["thermalSourceBoundary"]
            db.execute("UPDATE design_workspace_revision SET workspace_json=? WHERE revision=?",
                       (json.dumps(legacy), number))
    assert dispatch("get_design_workspace", {}) == rerun
    updated = deepcopy(rerun["design"])
    updated["frames"][0]["temperatures"]["C12"] -= 0.1
    refreshed = check(dispatch, save(dispatch, rerun, updated))
    assert refreshed["state"] == "ready" and refreshed["analysis"]["checkedSampleCount"] == 4
    assert refreshed["analysis"]["thermal"]["sourceMatchesCase"]
    assert "Kết luận nhiệt · Đạt" in verify_exports(dispatch, refreshed)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT * FROM design_workspace_revision WHERE revision<=? ORDER BY revision",
                          (signed["revision"],)).fetchall() == prior_rows
