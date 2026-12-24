import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


def call(db, name, params=None, role="editor"):
    return db.dispatch(name, params or {}, "test-member", role)


def replay(name, asset, *, project_id="alpha", revision=1, supersedes=None):
    return {"id": name, "label": name, "sourceKind": "synthetic", "measurementSource": "QA replay",
            "simulationSource": "QA synthetic calculation", "boundary": "Cross section Z=100 mm",
            "boundProjectId": project_id, "expectedRevision": revision, "designRevision": revision,
            "cadRevision": revision, "supersedes": supersedes,
            "bindings": [{"assetId": asset, "sensorId": name + "-T", "unit": "°C"}],
            "frames": [{"timestamp": stamp, "measurements": {name + "-T": measure},
                        "simulation": {asset: {"value": 36 + i, "quality": "good"}}}
                       for i, (stamp, measure) in enumerate([
                           ("2026-11-29T15:00:00+07:00", {"value": 35, "quality": "good"}),
                           ("2026-11-29T15:01:00+07:00", {"value": None, "quality": "missing"}),
                           ("2026-11-29T15:02:00+07:00", {"value": 39, "quality": "suspect"}),
                       ])]}


def doc(asset, *, edition="a", replaces=None, access="project", export=True, status="active"):
    return {"expectedRevision": 1, "documentId": "QA-OEM", "editionKey": edition, "edition": "Rev " + edition,
            "title": "QA Cell Handbook", "publisher": "QA", "locator": "p. " + ("14" if edition == "a" else "23"),
            "scope": "Temperature sensor placement", "license": "Engineering QA only",
            "effectiveDate": "2025-01-01", "status": status, "replacesVersionId": replaces, "access": access,
            "exportAllowed": export, "assetIds": [asset], "excerpt": "QA document wording " + edition}


def test_replay_revisions_gap_mapping_and_project_isolation(tmp_path):
    db = DesignWorkspace(tmp_path / "a.sqlite", "alpha")
    other = DesignWorkspace(tmp_path / "b.sqlite", "beta")
    head = call(db, "import_design_fixture", {"expectedRevision": 0, "fixture": "results-ab-incomplete"})
    cell = head["design"]["cells"][-1]["id"]
    builtin = call(db, "get_design_twin", role="viewer")["replay"]
    assert builtin["frames"][1]["measurements"]["DEMO-" + cell] == {"value": None, "quality": "missing"}
    assert builtin["sourceKind"] == "synthetic"

    args = replay("v1", cell)
    with pytest.raises(DesignError, match="quyền chỉnh sửa"):
        call(db, "import_design_twin", args, role="viewer")
    first = call(db, "import_design_twin", args)["replay"]
    assert first["frames"][0]["timestamp"] == "2026-11-29T08:00:00Z"
    assert first["frames"][1]["measurements"]["v1-T"]["value"] is None
    assert first["frames"][2]["measurements"]["v1-T"]["quality"] == "suspect"
    assert call(db, "import_design_twin", args)["replay"] == first
    replacement = call(db, "import_design_twin", replay("a2", cell, supersedes="v1"))["replay"]
    assert replacement["bindings"][0]["sensorId"] == "a2-T"
    historic = call(db, "get_design_twin", {"replayId": "v1"}, role="viewer")["replay"]
    assert historic["mappingState"] == "replaced" and historic["bindings"] == first["bindings"]
    assert call(db, "get_design_workspace")["revision"] == 1

    other_head = call(other, "import_design_fixture", {"expectedRevision": 0, "fixture": "results-ab-incomplete"})
    assert other_head["design"]["cells"][-1]["id"] == cell
    with pytest.raises(DesignError, match="đúng dự án"):
        call(other, "import_design_twin", args)
    with pytest.raises(DesignError, match="Không tìm thấy"):
        call(other, "get_design_twin", {"replayId": "v1"})
    reopened = DesignWorkspace(tmp_path / "a.sqlite", "alpha")
    assert call(reopened, "get_design_twin", {"replayId": "a2"})["replay"] == replacement
    design = head["design"]
    design["routes"][0]["points"][1]["yMm"] = 35
    updated = call(db, "save_design_workspace", {"expectedRevision": 1, "design": design})
    assert updated["cadRevision"] == 2
    assert call(db, "get_design_twin", {"replayId": "a2"})["replay"]["stale"]


def test_source_locator_edition_permissions_and_withdrawal(tmp_path):
    db = DesignWorkspace(tmp_path / "a.sqlite", "alpha")
    other = DesignWorkspace(tmp_path / "b.sqlite", "beta")
    head = call(db, "import_design_fixture", {"expectedRevision": 0, "fixture": "results-ab"})
    cells = [cell["id"] for cell in head["design"]["cells"]]
    args = doc(cells[0])
    first = call(db, "save_design_source", args)
    assert first["locator"] == "p. 14"
    assert call(db, "save_design_source", args) == first
    selector = {"assetIds": [cells[0]]}
    assert [r["documentId"] for r in call(db, "find_design_sources", selector, role="viewer")["items"]] == [
        "QA-OEM", "studio-fixture-thermal",
    ]
    assert all(r["documentId"] != "QA-OEM"
               for r in call(db, "find_design_sources", {"assetIds": [cells[1]]})["items"])
    assert call(db, "open_design_source", {"versionId": "QA-OEM:a", "export": True})["excerpt"] == args["excerpt"]
    assert call(other, "find_design_sources")["items"] == []
    registered = call(db, "open_design_source", {"versionId": "studio-fixture-thermal:results-ab"})
    assert registered["sourceSha256"] == head["resultStudy"]["sourceSha256"]
    assert registered["studyArtifactSha256"] == head["resultStudy"]["artifactSha256"]

    latest = doc(cells[0], edition="b", replaces="QA-OEM:a", access="engineering", export=False)
    new = call(db, "save_design_source", latest)
    assert new["locator"] == "p. 23"
    for key in ("QA-OEM:a", "QA-OEM:b"):
        with pytest.raises(DesignError, match="không có quyền"):
            call(db, "open_design_source", {"versionId": key}, role="viewer")
        with pytest.raises(DesignError, match="không cho phép xuất"):
            call(db, "open_design_source", {"versionId": key, "export": True})
    assert all(r["documentId"] != "QA-OEM" for r in call(
        db, "find_design_sources", {**selector, "includeHistorical": True}, role="viewer")["items"])
    old = call(db, "open_design_source", {"versionId": "QA-OEM:a"})
    assert old["locator"] == "p. 14" and old["validity"] == "replaced"
    withdrawn = doc(cells[0], edition="c", replaces="QA-OEM:b", status="withdrawn", access="engineering", export=False)
    call(db, "save_design_source", withdrawn)
    assert call(db, "open_design_source", {"versionId": "QA-OEM:a"})["validity"] == "withdrawn"
    assert all(r["documentId"] != "QA-OEM" for r in call(db, "find_design_sources", selector)["items"])
    assert call(db, "get_design_workspace")["revision"] == 1
