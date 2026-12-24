import json
from pathlib import Path

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


@pytest.mark.parametrize("fixture,complete", [("results-ab", True), ("results-ab-incomplete", False)])
def test_study_origin_scope_revision_and_missing_observations(tmp_path, fixture, complete):
    workspace = DesignWorkspace(tmp_path / "one.sqlite", "project-one")
    other = DesignWorkspace(tmp_path / "two.sqlite", "project-two")
    model = workspace.dispatch("import_design_fixture", {"expectedRevision": 0, "fixture": fixture})
    study = model["resultStudy"]
    fixture_path = Path(__file__).resolve().parents[3] / "specs/002-bess-commercial/contracts/demo-result.json"
    original = json.loads(fixture_path.read_bytes())
    data = study["data"]
    assert data["projectId"] == original["projectId"]
    if not complete:
        original["thermalC"]["B"][1][-1] = None
    assert data == original and data["solverRun"] is False
    assert study["runId"] == "project-one/study/1"
    assert model["design"]["routes"][0]["id"] == data["electrical"]["routeId"]
    assert model["design"]["thermalDataKind"] == "synthetic"
    assert model["technicalReady"] is False
    assert "resultStudy" not in other.dispatch("get_design_workspace", {})
    design = model["design"]
    design["routes"][0]["points"][1]["yMm"] += 100
    current = workspace.dispatch("save_design_workspace", {"expectedRevision": model["revision"], "design": design})
    assert current["cadRevision"] > study["boundCadRev"]
    assert current["resultStudy"] == study == workspace.dispatch("get_design_workspace", {"revision": 1})["resultStudy"]
    exported = workspace.dispatch("export_design_workspace", {"expectedRevision": current["revision"],"format":"json"})
    assert json.loads(exported["content"])["resultStudy"] == study
    with pytest.raises(DesignError, match="trống"):
        workspace.dispatch("import_design_fixture", {"expectedRevision": current["revision"], "fixture": fixture})
