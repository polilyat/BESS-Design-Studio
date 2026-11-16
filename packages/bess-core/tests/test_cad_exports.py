import codecs
import csv
import json
from io import BytesIO, StringIO

import pytest
from pypdf import PdfReader

from bess_core.cad_exports import export_design
from bess_core.models import DesignError


PROJECT = "BESS Đồ án (mẫu)"
REVISION = "revision-bess-01"
BOM = [{"code": "PCS-1", "label": "Bộ chuyển đổi", "material": "  =untrusted", "quantity": 2,
        "unit": "cái", "partIds": ["pcs", "rack"]}]
PARTS = [
    {"id": "pcs", "position": [0, 0, 0], "size": [0.2, 0.1, 0.1]},
    {"id": "rack", "position": [0.3, 0, 0], "size": [0.1, 0.05, 0.1]},
]
ASSETS = [{"partId": "pcs", "fileName": "@pcs.step", "sha256": "a" * 64, "rotationDeg": 25, "fixture": False}]
PATH = [(0, 0), (80, 0), (50, 30), (0, 0)]
PROJECTIONS = {view: {"pcs": [PATH]} for view in ("top", "front", "right")}


def exported(kind, *, projections=PROJECTIONS):
    return export_design(kind, PROJECT, REVISION, BOM, PARTS, projections, ASSETS, cad_version=5)


def test_pdf_is_vector_with_all_scaled_views_and_provenance():
    reader = PdfReader(BytesIO(exported("pdf")), strict=True)
    assert reader.metadata.title == PROJECT
    assert json.loads(reader.metadata["/BESSCADAssets"]) == ASSETS
    assert len(reader.pages) == 3
    for page, label in zip(reader.pages, ("TOP (X/Z)", "FRONT (X/Y)", "RIGHT (Z/Y)")):
        text = page.extract_text()
        assert label in text and "UNITS mm" in text and "SCALE 1:" in text
        assert REVISION in text and "CAD v5" in text and "CAD AND/OR FIXTURE GEOMETRY" in text
        assert "0.25 mm" in text
        operators = [operator for _, operator in page.get_contents().operations]
        assert b"m" in operators and b"l" in operators and b"S" in operators
        assert b"Do" not in operators


def test_dxf_preserves_projected_curve_coordinates_and_offsets_views():
    lines = exported("dxf").decode("ascii").splitlines()
    groups = list(zip(map(int, lines[::2]), lines[1::2], strict=True))
    assert groups[groups.index((9, "$INSUNITS")) + 1] == (70, "4")
    assert any(code == 1 and "CAD v5" in value for code, value in groups)
    assert any(code == 999 and json.loads(value.removeprefix("BESS CAD ASSET ")) == ASSETS[0]
               for code, value in groups)
    starts = [index for index, pair in enumerate(groups) if pair == (0, "LWPOLYLINE")]
    cad_entities = []
    for start in starts:
        end = next(index for index in range(start + 1, len(groups)) if groups[index][0] == 0)
        entity = groups[start + 1:end]
        layer = next(value for code, value in entity if code == 8)
        if not layer.endswith("_CAD"):
            continue
        assert (90, "3") in entity and (70, "1") in entity
        xs = [float(value) for code, value in entity if code == 10]
        ys = [float(value) for code, value in entity if code == 20]
        cad_entities.append((layer, xs[0]))
        assert [x - xs[0] for x in xs] == pytest.approx([0, 80, 50])
        assert [y - ys[0] for y in ys] == pytest.approx([0, 0, 30])
    assert [layer for layer, _ in cad_entities] == ["TOP_CAD", "FRONT_CAD", "RIGHT_CAD"]
    assert all(right - left >= 100 for (_, left), (_, right) in zip(cad_entities, cad_entities[1:]))


def test_bom_preserves_utf8_and_escapes_formula_cells():
    data = exported("csv")
    assert data.startswith(codecs.BOM_UTF8)
    row, = csv.DictReader(StringIO(data.decode("utf-8-sig")))
    assert row["label"] == "Bộ chuyển đổi"
    assert row["quantity"] == "2"
    assert row["material"] == "'  =untrusted"
    assert row["cad_file_names"] == "'@pcs.step"
    assert row["cad_sha256"] == "a" * 64
    assert row["cad_version"] == "5"
    assert row["cad_anchor_yaw_deg"] == "pcs:25"
    assert row["cad_provenance"] == "pcs:imported STEP; rack:fixture envelope"


def test_conceptual_exports_have_fixture_marker_and_unknown_format_is_rejected():
    assert "CONCEPT FIXTURE" in PdfReader(BytesIO(exported("pdf", projections={}))).pages[0].extract_text()
    assert b"CONCEPT FIXTURE" in exported("dxf", projections={})
    with pytest.raises(DesignError, match="Định dạng"):
        exported("svg")
