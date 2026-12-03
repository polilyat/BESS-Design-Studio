import hashlib
import shutil
import subprocess

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


def test_scad_export_resolves_saved_placements_and_revision(tmp_path):
    workspace = DesignWorkspace(tmp_path / "cad.sqlite", "qa")
    model = {"cadModel": {
        "definitions": [{"id": "assembly", "label": "rack", "kind": "assembly"},
                        {"id": "case", "label": "Tray\ninclude <not-a-file>", "kind": "part",
                         "sizeMm": [10, 20, 30]}],
        "instances": [{"id": "outer", "definitionId": "assembly", "positionMm": [40, 50, 5], "yawDeg": 90},
                      {"id": "inner", "parentId": "outer", "definitionId": "case",
                       "positionMm": [2, 3, 4], "yawDeg": 15}]}}
    workspace.dispatch("save_design_workspace", {"expectedRevision": 0, "design": model})
    args = {"format": "scad", "expectedRevision": 1}
    result = workspace.dispatch("export_design_workspace", args)
    assert result["filename"].endswith("-CAD1.scad")
    data = result["content"].encode()
    assert result["sha256"] == hashlib.sha256(data).hexdigest() and result["byteLength"] == len(data)
    statements = [s.strip() for s in data.decode().splitlines() if not s.startswith("//")]
    assert statements == ["translate([37.0, 52.0, 9.0]) rotate([0, 0, 105.0])", "cube([10.0, 20.0, 30.0]);"]
    with pytest.raises(DesignError) as conflict:
        workspace.dispatch("export_design_workspace", {**args, "expectedRevision": 0})
    assert conflict.value.code == "revision_conflict"
    with pytest.raises(DesignError) as exc:
        workspace.dispatch("export_design_workspace", {**args, "sourceRevision": 0})
    assert exc.value.code == "empty_scad_model"
    if shutil.which("openscad"):
        scad, stl = tmp_path / "tray.scad", tmp_path / "tray.stl"
        scad.write_bytes(data)
        subprocess.run(["openscad", "--hardwarnings", "-o", stl, scad], check=True, timeout=30)
        assert stl.stat().st_size > 84
