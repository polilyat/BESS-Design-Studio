import csv
from hashlib import sha256
from shutil import copyfile

import pytest
from pypdf import PdfReader

from bess_core.rpc import Rpc
from test_core import DETOUR, FIXTURES, request, reroute


def test_custom_pack_cad_uses_the_same_box_dimensions_as_the_design():
    from bess_core.cad import Cad
    from bess_core.checks import evaluate
    from bess_core.pack_design import PackRequirements, compile_pack

    pack = PackRequirements.model_validate({"seriesCells": 1, "parallelCells": 1, "cellLabel": "LFP",
                                             "cellSizeMm": [21, 70, 27]})
    snapshot = evaluate(compile_pack("test-pack", "Pack", pack), "r1", 1)
    result, _ = Cad._evaluate(snapshot, 0, {})
    positions = result["meshes"][0]["positions"]
    assert len({(round(x, 8), round(z, 8)) for x, z in zip(positions[::3], positions[2::3])}) == 4
    assert max(positions[2::3]) - min(positions[2::3]) == pytest.approx(0.027)


def test_40hc_exact_clash_clear_and_export(tmp_path):
    db = tmp_path / "studio.sqlite3"
    rpc = Rpc(db, FIXTURES)
    study = request(rpc, "get_study")["result"]
    revision = {"expectedRevisionId": study["revisionId"]}
    expected = {**revision, "expectedCadVersion": 0}
    clash = request(rpc, "load_step_fixture", expected)["result"]
    assert clash["cadVersion"] == 1
    assert clash["cadPairs"] == clash["candidatePairs"] == 1
    issue, = clash["issues"]
    assert issue["ruleId"] == "cad.solid-overlap"
    assert issue["entityId"] == "pcs-01"
    assert issue["cad"]["obstacleId"] == "aux-01"
    assert issue["cad"]["volumeM3"] == pytest.approx(0.004)
    assert issue["revisionId"] == study["revisionId"]
    assert len(clash["meshes"]) == 2
    assert all(set(parts) == {"pcs-01", "aux-01"} for parts in clash["projections"].values())

    reopened = Rpc(db, FIXTURES)
    assert request(reopened, "get_cad", revision)["result"] == clash
    assert request(reopened, "load_step_fixture", expected)["error"]["code"] == "cad_version_conflict"
    current = {**revision, "expectedCadVersion": 1}
    for format in ("pdf", "dxf", "csv"):
        path = tmp_path / f"40hc.{format}"
        assert request(reopened, "export_cad_report", {**current, "format": format, "path": str(path)})["result"] == str(path)
    pdf = PdfReader(tmp_path / "40hc.pdf", strict=True)
    assert len(pdf.pages) == 3
    assert "CAD v1" in pdf.pages[0].extract_text()
    assert "40hc-pcs-clash.step" in (tmp_path / "40hc.dxf").read_text("ascii")
    with (tmp_path / "40hc.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert sum(int(row["quantity"]) for row in rows) == 43
    assert {row["cad_version"] for row in rows} == {"1"}

    clear = request(reopened, "load_step_fixture", {**current, "variant": "clear"})["result"]
    assert clear["cadVersion"] == 2
    assert clear["cadPairs"] == clear["candidatePairs"] == 1
    assert clear["contacts"] == 0
    assert clear["issues"] == []

    applied = request(reopened, "apply_design_change", reroute(study, DETOUR))["result"]["study"]
    assert request(reopened, "get_cad", revision)["error"]["code"] == "revision_conflict"
    next_result = request(reopened, "get_cad", {"expectedRevisionId": applied["revisionId"]})["result"]
    assert next_result["assets"] == clear["assets"]
    assert next_result["cadVersion"] == clear["cadVersion"]


def test_import_owns_bytes_validates_and_preserves_existing_asset_on_failure(tmp_path):
    rpc = Rpc(tmp_path / "studio.sqlite3", FIXTURES)
    study = request(rpc, "get_study")["result"]
    revision = {"expectedRevisionId": study["revisionId"]}
    params = {**revision, "expectedCadVersion": 0, "partId": "pcs-01"}
    local_step = tmp_path / "Thiết bị OEM.stp"
    copyfile(FIXTURES / "cad" / "40hc-pcs-clash.step", local_step)
    digest = sha256(local_step.read_bytes()).hexdigest()
    result = request(rpc, "import_step", {**params, "path": str(local_step), "rotationDeg": 0})["result"]
    assert result["assets"] == [{"partId": "pcs-01", "fileName": local_step.name, "sha256": digest, "rotationDeg": 0,
                                 "fixture": False}]
    local_step.write_text("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;")
    current = {**params, "expectedCadVersion": 1}
    failed = request(rpc, "import_step", {**current, "path": str(local_step)})
    assert failed["error"]["code"] == "invalid_step_geometry"
    assert request(rpc, "load_step_fixture", {**revision, "expectedCadVersion": 1})["error"]["code"] == "cad_fixture_would_replace_oem"
    local_step.unlink()
    reopened = Rpc(rpc.repository.path, FIXTURES)
    assert request(reopened, "get_cad", revision)["result"] == result
    removed = request(reopened, "remove_step", current)["result"]
    assert removed["assets"] == removed["issues"] == []
    assert removed["cadVersion"] == 2
