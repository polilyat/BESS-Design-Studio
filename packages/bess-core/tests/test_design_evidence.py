import json

import pytest
from pydantic import ValidationError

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


@pytest.mark.parametrize("stamp", [
    "2026-03-01T01:00:00+00:60", "2026-03-01T00:00:00-24:00",
    "0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00",
])
def test_replay_import_and_sample_export_reject_invalid_utc_timestamps(stamp):
    from bess_core.design_evidence import TwinFrame, TwinSampleExport

    with pytest.raises(ValidationError):
        TwinFrame.model_validate({"timestamp": stamp, "measurements": {}})
    with pytest.raises(ValidationError):
        TwinSampleExport.model_validate({"timestamp": stamp, "expectedRevision": 0,
            "replayId": "test", "replaySha256": "a" * 64, "assetId": "C01"})


def test_source_bound_sample_export_rechecks_exact_identity_and_rights(tmp_path):
    db = DesignWorkspace(tmp_path / "replay.sqlite", "alpha")
    head = call(db, "import_design_fixture", {"expectedRevision": 0, "fixture": "results-ab"})
    first, other = [cell["id"] for cell in head["design"]["cells"][:2]]
    edition = call(db, "save_design_source", doc(first) | {"sourceSha256": "a" * 64})
    args = replay("record", first) | {"sourceVersionId": edition["versionId"], "sourceKind": "recorded"}
    args["frames"][0]["sourceLocator"] = "Rec 42"
    args["frames"][0]["timestamp"] = "2026-11-29T15:00:00.000001+07:00"
    with pytest.raises(DesignError, match="Ấn bản"):
        call(db, "import_design_twin", replay("wrong", other) | {"sourceVersionId": edition["versionId"]})
    item = call(db, "import_design_twin", args)["replay"]
    selection = {"expectedRevision": 1, "replayId": item["id"], "replaySha256": item["artifactSha256"],
                 "assetId": first, "timestamp": args["frames"][0]["timestamp"]}
    sample = call(db, "export_design_twin_sample", selection, role="viewer")
    assert sample["measurement"] == {"value": 35.0, "quality": "good"}
    assert sample["timestamp"] == "2026-11-29T08:00:00.000001Z"
    assert sample["source"]["artifactSha256"] == edition["artifactSha256"]
    assert sample["sampleLocator"] == "Rec 42" and sample["source"]["sourceSha256"] == "a"*64
    assert sample["source"]["locator"] == "p. 14" and sample["sensorId"] == "record-T"
    for change in ({"expectedRevision": 0}, {"replaySha256": "1"*64}, {"assetId": other},
                   {"timestamp": "2026-11-29T08:00:00.000002Z"}):
        with pytest.raises(DesignError):
            call(db, "export_design_twin_sample", selection | change)
    call(db, "save_design_source", doc(first, edition="b", replaces=edition["versionId"], export=False))
    with pytest.raises(DesignError) as denied:
        call(db, "export_design_twin_sample", selection)
    assert denied.value.code == "forbidden"
    call(db, "save_design_source", doc(first, edition="c", replaces="QA-OEM:b", access="engineering", export=False))
    with pytest.raises(DesignError):
        call(db, "get_design_twin", {"replayId": item["id"]}, role="viewer")
    assert all(r["id"] != item["id"] for r in call(db, "get_design_twin", role="viewer")["items"])
    unbound = call(db, "import_design_twin", replay("legacy", first) | {"sourceKind": "recorded"})["replay"]
    with pytest.raises(DesignError, match="ấn bản"):
        call(db, "export_design_twin_sample", selection | {"replayId": "legacy", "replaySha256": unbound["artifactSha256"],
                                                          "timestamp": unbound["frames"][0]["timestamp"]})


def test_mcp_exports_same_immutable_fixture_sample_as_viewer(tmp_path):
    from bess_core.server.c1_mcp import Session

    db = DesignWorkspace(tmp_path / "mcp.sqlite", "alpha")
    call(db, "import_design_fixture", {"expectedRevision": 0, "fixture": "results-ab"})
    twin = call(db, "get_design_twin", role="viewer")["replay"]
    args = {"expectedRevision": 1, "replayId": twin["id"], "replaySha256": twin["artifactSha256"],
            "timestamp": twin["frames"][0]["timestamp"], "assetId": twin["bindings"][0]["assetId"]}
    session = Session(lambda name, params: call(db, name, params, role="viewer"))

    def rpc(method, params=None, identifier=1):
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if identifier is not None:
            payload["id"] = identifier
        return session.respond(json.dumps(payload))

    rpc("initialize", {"protocolVersion": "2025-06-18"})
    rpc("notifications/initialized", identifier=None)
    tool = next(item for item in rpc("tools/list")["result"]["tools"] if item["name"] == "export_design_twin_sample")
    assert tool["annotations"]["readOnlyHint"]
    response = rpc("tools/call", {"name": tool["name"], "arguments": args})
    assert response["result"]["structuredContent"] == call(db, tool["name"], args, role="viewer")
    denied = rpc("tools/call", {"name": tool["name"], "arguments": args | {"replaySha256": "0"*64}})
    assert denied["result"]["isError"] and denied["result"]["structuredContent"]["code"] == "replay_conflict"
