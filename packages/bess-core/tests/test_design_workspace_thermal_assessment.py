import json
import sqlite3
from html import unescape

import pytest

from bess_core.storage.design_workspace import DesignWorkspace


MISSING_PROFILE = "Chưa chọn tiêu chí nhiệt có ngưỡng Tmax và ΔT."
MISSING_SOURCE = "Chưa khai báo nguồn dữ liệu nhiệt."
MISSING_RULE_SOURCE = "Thiếu căn cứ ngưỡng của tiêu chí nhiệt."
MISSING_COVERAGE = "Thiếu độ phủ cell trong khung 15:40"
NO_FRAMES = "Chưa có khung nhiệt."
UNCHECKED = "Chưa kiểm nhiệt trên phiên bản hiện hành."
STALE = "Cơ sở tính đã đổi. Hãy thay bộ dữ liệu nhiệt bằng nguồn và các khung của ca hiện tại."
NONCURRENT = "Kết quả nhiệt thuộc phiên bản chưa hiện hành."
BREACHES = ["Tmax · 43.1 °C > 42.0 °C", "ΔT · 4.7 K > 4.0 K"]
LABELS = {"insufficient": "Chưa đủ cơ sở", "unchecked": "Chưa kiểm", "fail": "Không đạt", "pass": "Đạt"}


def assert_assessment(dispatch, snapshot, assessment, reasons, checked_samples):
    analysis = snapshot["analysis"]
    assert analysis["thermal"]["assessment"] == assessment
    assert analysis["thermal"]["reasons"] == reasons
    assert analysis["checkedSampleCount"] == checked_samples
    assert analysis["independentlyVerifiedSampleCount"] == 0
    args = {"expectedRevision": snapshot["revision"]}
    archived = json.loads(dispatch("export_design_workspace", args | {"format": "json"})["content"])
    assert archived == snapshot
    report = dispatch("export_design_workspace", args | {"format": "html"})["content"]
    visible = report.split("<h2>Nhiệt độ cell và tiêu chí</h2>")[1].split("<h2>Bằng chứng và việc cần xử lý</h2>")[0]
    assert f"Kết luận nhiệt · {LABELS[assessment]}" in visible
    assert f"{checked_samples} giá trị đã kiểm bằng mô hình" in visible
    for reason in reasons:
        assert reason in unescape(visible)
    if assessment in {"insufficient", "unchecked"}:
        assert "<td>Đạt</td>" not in visible and "<td>Không đạt</td>" not in visible
    if assessment == "fail":
        assert "<td>Không đạt</td>" in visible


@pytest.mark.parametrize(("case", "sample_count", "checked_assessment", "reasons"), [
    ("missing-profile", 4, "insufficient", [MISSING_PROFILE]),
    ("missing-source", 4, "insufficient", [MISSING_SOURCE]),
    ("missing-rule-source", 4, "insufficient", [MISSING_RULE_SOURCE]),
    ("incomplete-coverage", 3, "insufficient", [MISSING_COVERAGE]),
    ("no-frames", 0, "insufficient", [NO_FRAMES]),
    ("exceeded", 4, "fail", BREACHES),
    ("ready", 4, "pass", []),
])
def test_saved_thermal_assessment_matches_visible_export(tmp_path, case, sample_count,
                                                        checked_assessment, reasons):
    dispatch = DesignWorkspace(tmp_path / "design.db").dispatch
    b0 = dispatch("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    design = b0["design"]
    # Leave the electrical endpoint open so thermal reasons are demonstrably discipline-specific.
    if case == "missing-profile":
        design["profileId"] = ""
    elif case == "missing-source":
        design["thermalSource"] = ""
    elif case == "missing-rule-source":
        next(p for p in design["profiles"] if p["id"] == design["profileId"])["source"] = ""
    elif case == "incomplete-coverage":
        del design["frames"][0]["temperatures"]["C04"]
    elif case == "no-frames":
        design["frames"] = []
    elif case == "exceeded":
        design["profileId"] = "strict"

    saved = dispatch("save_design_workspace", {"expectedRevision": b0["revision"], "design": design})
    assert saved["analysis"]["sampleCount"] == sample_count
    pending = "insufficient" if checked_assessment == "insufficient" else "unchecked"
    assert_assessment(dispatch, saved, pending, reasons if pending == "insufficient" else reasons + [UNCHECKED], 0)
    checked = dispatch("check_design_workspace", {"expectedRevision": saved["revision"]})
    assert checked["checked"]
    assert_assessment(dispatch, checked, checked_assessment, reasons,
                      0 if checked_assessment == "insufficient" else sample_count)


def test_stale_and_historical_thermal_displays_keep_review_fingerprints(tmp_path):
    path = tmp_path / "design.db"
    dispatch = DesignWorkspace(path).dispatch
    b0 = dispatch("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    checked = dispatch("check_design_workspace", {"expectedRevision": b0["revision"]})
    assert_assessment(dispatch, checked, "pass", [], 4)
    with sqlite3.connect(path) as conn:
        payload = conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=?",
                               (checked["revision"],)).fetchone()

    design = checked["design"]
    design["routes"][0]["currentA"] = 800
    change = {"expectedRevision": checked["revision"], "design": design}
    preview = dispatch("preview_design_workspace", change)
    assert preview["analysis"]["thermal"]["assessment"] == "insufficient"
    assert preview["analysis"]["thermal"]["reasons"] == [STALE, NONCURRENT]
    saved = dispatch("save_design_workspace", change)
    rerun = dispatch("check_design_workspace", {"expectedRevision": saved["revision"]})
    assert_assessment(dispatch, rerun, "insufficient", [STALE], 0)

    historical = dispatch("get_design_workspace", {"revision": checked["revision"]})
    assert not historical["current"] and historical["checked"]
    assert historical["currentRevision"] == rerun["revision"]
    assert historical["analysis"]["thermal"] == checked["analysis"]["thermal"]
    assert historical["analysis"]["thermal"]["assessment"] == "pass"
    assert historical["analysis"]["checkedSampleCount"] == 4
    assert {row["validity"] for row in historical["analysis"]["results"]} == {"historical"}
    assert {row["validityAtIssue"] for row in historical["analysis"]["results"]} == {"current"}
    assert [(row["id"], row["fingerprint"], row["checkedAt"]) for row in historical["analysis"]["results"]] == [
        (row["id"], row["fingerprint"], row["checkedAt"]) for row in checked["analysis"]["results"]
    ]
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT workspace_json FROM design_workspace_revision WHERE revision=?",
                            (checked["revision"],)).fetchone() == payload
