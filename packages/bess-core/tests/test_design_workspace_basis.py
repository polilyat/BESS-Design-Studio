import json
from html import unescape

import pytest
from pydantic import ValidationError

from bess_core.storage.design_workspace import DesignWorkspace


def save(dispatch, snapshot, design):
    return dispatch("save_design_workspace", {"expectedRevision": snapshot["revision"], "design": design})


def test_basis_keeps_project_source_declaration_and_revision_in_sync(tmp_path):
    north = DesignWorkspace(tmp_path / "north.db", "north", "Xưởng Bắc")
    south = DesignWorkspace(tmp_path / "south.db", "south", "Kho Nam")
    empty_north = north.dispatch("get_design_workspace", {})
    empty_south = south.dispatch("get_design_workspace", {})
    assert "designBasis" not in empty_north["design"] and "designBasis" not in empty_south["design"]
    north_basis = {
        "sourceKind": "declared", "site": "Xưởng Bắc", "systemKind": "Nối lưới điện hóa",
        "operatingMode": "Cắt đỉnh", "measurementPoint": "PCC-N / AC",
        "ownerRequirement": "Dịch chuyển tải 1 h", "ownerRequirementSource": "BR-N / R2 / §3",
        "deviceConfiguration": "Rack N / CFG-A", "deviceSource": "OEM-N / R4 / p. 12",
        "operatingBoundaries": "35 °C môi trường tại đầu gió phòng thiết bị",
        "standards": [{"standardId": "REF-N", "edition": "2026", "clause": "§2.4",
                       "source": "<Bibliography> R3 / p. 14", "applicability": "applies",
                       "applicabilityNote": "Điểm đo của ca vận hành cắt đỉnh", "accountableApprover": "Trưởng bộ môn N",
                       "declaration": "DECL-N / R1 / §4"}],
    }
    proposed = empty_north["design"] | {"designBasis": north_basis}
    preview = north.dispatch("preview_design_workspace", {"expectedRevision": 0, "design": proposed})
    assert preview["design"]["designBasis"] == north_basis
    assert north.dispatch("get_design_workspace", {}) == empty_north
    new_north = save(north.dispatch, empty_north, proposed)
    new_south = save(south.dispatch, empty_south, empty_south["design"] | {
        "designBasis": {"sourceKind": "synthetic", "site": "Kho Nam", "measurementPoint": "DC-S",
                        "standards": [{"standardId": "REF-S"}]},
    })
    assert new_north["designRevision"] == new_south["designRevision"] == 1
    assert new_north["cadRevision"] == new_south["cadRevision"] == 0
    reopened = DesignWorkspace(north.database, "north").dispatch("get_design_workspace", {})
    assert reopened == new_north
    assert DesignWorkspace(south.database, "south").dispatch("get_design_workspace", {}) == new_south
    assert north.dispatch("get_design_workspace", {"revision": 0})["design"] == empty_north["design"]
    for project, saved in ((north, new_north), (south, new_south)):
        exports = {fmt: project.dispatch("export_design_workspace", {
            "expectedRevision": saved["revision"], "format": fmt,
        })["content"] for fmt in ("json", "html")}
        html, raw = exports["html"].split("<details>", 1)
        assert json.loads(unescape(raw.split("<pre>")[1].split("</pre>")[0])) == json.loads(exports["json"]) == saved
        assert "<h2>Cơ sở thiết kế</h2>" in html
        if project is north:
            for value in ("PCC-N / AC", "BR-N / R2 / §3", "OEM-N / R4 / p. 12", "REF-N / 2026 / §2.4",
                          "&lt;Bibliography&gt; R3 / p. 14", "DECL-N / R1 / §4", "Áp dụng theo khai báo"):
                assert value in html
            assert "REF-S" not in html
        else:
            for value in ("DC-S", "REF-S", "Hồ sơ mẫu / giả định", "Chưa xác định", "Chưa có tham chiếu"):
                assert value in html
            assert "REF-N" not in html
    legacy_payload = {key: value for key, value in new_north["design"].items() if key != "designBasis"}
    assert save(north.dispatch, new_north, legacy_payload) == new_north


def test_basis_source_change_invalidates_dependent_results_and_preserves_old_check(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "site.db").dispatch
    initial = dispatch("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    design = initial["design"]
    design["routes"][0]["toPortId"] = design["routes"][0]["expectedToPortId"]
    design["designBasis"] = {"sourceKind": "synthetic", "deviceConfiguration": "Rack A / two strings",
                             "deviceSource": "Mock OEM R1", "operatingBoundaries": "40 °C ambient"}
    design["thermalSource"] = "Mock frame for Rack A under OEM R1 limits"
    design["frames"] = [{**frame, "time": time} for frame, time in zip(design["frames"], ("15:42", "17:07"))]
    saved = dispatch("save_design_workspace", {"expectedRevision": initial["revision"], "design": design,
                                               "replaceThermalDataset": True})
    checked = dispatch("check_design_workspace", {"expectedRevision": saved["revision"]})
    assert checked["technicalReady"] and checked["analysis"]["thermal"]["sourceMatchesCase"]
    note = {"expectedRevision": checked["revision"], "action": "approve", "note": "Mock only"}
    signed = dispatch("decide_design_workspace", note, "reviewer", "reviewer")
    assert signed["state"] == "approved"

    design = signed["design"]
    design["designBasis"]["deviceSource"] = "Mock OEM R2"
    draft = dispatch("preview_design_workspace", {"expectedRevision": signed["revision"], "design": design})
    assert set(draft["analysis"]["affectedResultIds"]) == {
        row["id"] for row in draft["analysis"]["results"] if row["domain"] in {"electrical", "thermal"}
    }
    assert draft["analysis"]["thermal"]["sourceMatchesCase"] is False
    assert draft["cadRevision"] == signed["cadRevision"]
    changed = save(dispatch, signed, design)
    assert not changed["checked"] and changed["decisions"] == []
    historical = dispatch("get_design_workspace", {"revision": signed["revision"]})
    assert historical["design"]["designBasis"]["deviceSource"] == "Mock OEM R1"
    assert historical["checked"] and historical["state"] == "approved"
    assert {row["validity"] for row in historical["analysis"]["results"]} == {"historical"}
    rechecked = dispatch("check_design_workspace", {"expectedRevision": changed["revision"]})
    assert not rechecked["technicalReady"] and rechecked["analysis"]["checkedSampleCount"] == 0
    design["thermalSource"] = "Mock frame for Rack A under OEM R2 limits"
    design["frames"] = [{**frame, "time": time} for frame, time in zip(design["frames"], ("15:45", "17:10"))]
    updated = dispatch("save_design_workspace", {"expectedRevision": rechecked["revision"], "design": design,
                                                "replaceThermalDataset": True})
    assert dispatch("check_design_workspace", {"expectedRevision": updated["revision"]})["technicalReady"]


def test_basis_rejects_duplicate_standard_identity(tmp_path):
    dispatch = DesignWorkspace(tmp_path / "site.db").dispatch
    snapshot = dispatch("get_design_workspace", {})
    design = snapshot["design"] | {"designBasis": {
        "standards": [{"standardId": " REF-X ", "edition": "2026", "clause": "A"},
                      {"standardId": "ref-x", "edition": "2026 ", "clause": "a"}],
    }}
    with pytest.raises(ValidationError, match="Trùng mã tiêu chuẩn"):
        save(dispatch, snapshot, design)
    assert dispatch("get_design_workspace", {}) == snapshot
