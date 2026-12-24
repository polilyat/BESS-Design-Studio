from base64 import b64decode
import ctypes
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import sqlite3
import sys
from types import SimpleNamespace

from pypdf import PdfReader
import pytest

from bess_core import design_workspace_pdf
from bess_core.design_workspace_pdf import converter
from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace
from bess_core.storage.local_projects import LocalProjects


def test_archived_exports_keep_as_recorded_state_and_redact_diagnostics(tmp_path):
    call = DesignWorkspace(tmp_path / "design.sqlite", "warehouse-7", "PRIVATE-SITE").dispatch
    first = call("import_design_fixture", {"fixture":"an-phu-hold", "expectedRevision":0})
    returned = call("decide_design_workspace", {"action":"return", "note":"PRIVATE-NOTE", "expectedRevision":1}, "lead", "reviewer")
    result = call("export_design_workspace", {"format":"json", "sourceRevision":1, "expectedRevision":2})
    assert sha256(result["content"].encode()).hexdigest() == result["sha256"]
    snapshot = json.loads(result["content"])
    assert snapshot["state"] == first["state"] and snapshot["decisions"] == [] and not snapshot["current"]
    assert snapshot["exportedAgainstRevision"] == snapshot["currentRevision"] == 2
    assert snapshot["analysis"]["checkedCount"] == 0
    assert {row["validity"] for row in snapshot["analysis"]["results"]} == {"historical"}
    assert {row["validityAtIssue"] for row in snapshot["analysis"]["results"]} == {"unchecked"}
    diag = call("export_design_workspace", {"format":"diagnostic-json", "expectedRevision":2})
    summary = json.loads(diag["content"])
    assert summary["workflowState"] == returned["state"] == "step7"
    assert set(summary) == {"schema","revision","designRevision","cadRevision","workflowState","routeCount",
                            "resultCount","checkedCount","surveyImportCount","pdfRendererAvailable"}
    assert "PRIVATE-" not in diag["content"] and "warehouse-7" not in diag["content"]
    with pytest.raises(DesignError):
        call("export_design_workspace", {"format":"html", "expectedRevision":1, "sourceRevision":1})


def test_signed_historical_export_uses_the_as_issued_assessment_and_historical_rows(tmp_path):
    database = tmp_path / "historical.sqlite"
    call = DesignWorkspace(database, "QA-R5", "Hồ sơ thử").dispatch
    initial = call("import_design_fixture", {"fixture": "an-phu-ready", "expectedRevision": 0})
    design = deepcopy(initial["design"])
    route = design["routes"][0]
    route.update(toPortId=route["expectedToPortId"], bendRequirement={
        "minimumRadiusMm": 50, "documentId": "QA drawing", "edition": "1",
        "locator": "p. 2", "radiusBasis": "centerline", "planarAssumption": "xy",
    })
    for point in route["points"][1:-1]:
        point["bendRadiusMm"] = 70
    saved = call("save_design_workspace", {"expectedRevision": 1, "design": design})
    assert saved["analysis"]["bends"][0]["status"] == "pass"
    checked = call("check_design_workspace", {"expectedRevision": 2})
    assert checked["technicalReady"]
    call("decide_design_workspace", {"action": "approve", "note": "Duyệt R5", "expectedRevision": 3},
         "chief", "reviewer")
    issued = call("decide_design_workspace", {"action": "accept", "note": "Chấp thuận R5", "expectedRevision": 4},
                  "investor", "owner")
    with sqlite3.connect(database) as db:
        raw_signed = db.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=5").fetchone()[0]
    latest = call("save_design_workspace", {"expectedRevision": 5, "design": issued["design"] | {"profileId": "strict"}})
    assert latest["revision"] == 6 and not latest["checked"] and not latest["decisions"]

    historical = call("get_design_workspace", {"revision": 5}, "reader", "viewer")
    result = call("export_design_workspace", {"format": "json", "sourceRevision": 5, "expectedRevision": 6},
                  "reader", "viewer")
    content = result["content"]
    assert sha256(content.encode("utf-8")).hexdigest() == result["sha256"]
    exported = json.loads(content)
    assert exported == historical | {"exportedAgainstRevision": 6}
    assert not historical["current"] and historical["currentRevision"] == 6
    assert historical["state"] == "accepted" and historical["decisions"] == issued["decisions"]
    assert historical["check"] == issued["check"] and historical["checked"]
    for key in ("thermal", "checkedCount", "checkedSampleCount", "independentlyVerifiedSampleCount"):
        assert historical["analysis"][key] == issued["analysis"][key]
    assert historical["analysis"]["thermal"]["assessment"] == "pass"
    assert historical["analysis"]["checkedSampleCount"] == 4
    for key in ("results", "bends"):
        assert historical["analysis"][key] == [
            row | {"validity": "historical", "validityAtIssue": row["validity"]}
            for row in issued["analysis"][key]
        ]

    html = call("export_design_workspace", {"format": "html", "sourceRevision": 5, "expectedRevision": 6},
                "reader", "viewer")["content"]
    assert "Bản lưu lịch sử R5 · Hồ sơ hiện hành R6" in html
    assert "Kết luận nhiệt · Đạt" in html and "4 giá trị đã kiểm bằng mô hình" in html
    assert "Duyệt R5" in html and "Chấp thuận R5" in html
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=5").fetchone()[0] == raw_signed
    assert call("get_design_workspace", {}) == latest


@pytest.mark.skipif(not converter(), reason="LibreOffice renderer unavailable")
def test_real_pdf_report_preserves_unicode_id_and_revision(tmp_path):
    call = DesignWorkspace(tmp_path / "project.sqlite", "QA-PDF-013", "Công trình thử").dispatch
    result = call("export_design_workspace", {"format":"pdf", "expectedRevision":0})
    raw = b64decode(result["content"], validate=True)
    text = " ".join(p.extract_text() for p in PdfReader(BytesIO(raw)).pages)
    assert result["byteLength"] == len(raw) and sha256(raw).hexdigest() == result["sha256"]
    assert all(label in text for label in ("QA-PDF-013","Công trình thử","Thẩm tra","Hồ sơ R0"))


def test_frozen_windows_pdf_restores_dll_path_after_spawn_error(monkeypatch):
    calls = []

    def set_dll_directory(path):
        calls.append(path)
        return 1

    bundled = r"C:\qa\_MEI123"
    monkeypatch.setattr(sys, "_MEIPASS", bundled, raising=False)
    monkeypatch.setattr(design_workspace_pdf, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: SimpleNamespace(
        SetDllDirectoryW=set_dll_directory), raising=False)

    with pytest.raises(OSError, match="launch failed"):
        with design_workspace_pdf._system_dll_search():
            assert calls == [None]
            raise OSError("launch failed")

    assert calls == [None, bundled]


def test_checkpoint_restores_isolated_history_and_detects_corruption(tmp_path):
    store = LocalProjects(tmp_path)
    a, b = store.create_project("Site-A"), store.create_project("Site-B")
    def call(project, method, **params):
        return store.dispatch(project, method, params)
    call(a, "import_design_fixture", fixture="an-phu-ready", expectedRevision=0)
    receipt = call(a, "backup_local_workspace", expectedRevision=1)
    call(a, "decide_design_workspace", action="return", note="Rework", expectedRevision=1)
    restored = call(a, "reopen_local_backup", reference=receipt["reference"])
    assert restored["revision"] == 1 and restored["decisionCount"] == 0
    historical = call(a, "export_design_workspace", expectedRevision=2, sourceRevision=1, format="html")
    assert "<pre>" in restored["report"] and historical["revision"] == restored["revision"]
    assert call(a, "get_design_workspace")["state"] == "step7"
    assert call(b, "list_local_backups") == []
    with pytest.raises(DesignError):
        call(b, "reopen_local_backup", reference=receipt["reference"])
    with pytest.raises(DesignError):
        call(a, "backup_local_workspace", expectedRevision=1)
    (tmp_path / ".checkpoints" / a["id"] / receipt["reference"]).write_bytes(b"damaged")
    with pytest.raises(DesignError, match="SHA-256"):
        call(a, "reopen_local_backup", reference=receipt["reference"])
