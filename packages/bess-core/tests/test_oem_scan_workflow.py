from io import BytesIO
from shutil import which
from subprocess import run
from types import SimpleNamespace

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from bess_core.chat_media import Attachment
from bess_core.models import DesignError
from bess_core.oem_bundle import map_oem_bundle
from bess_core.server import oem_import, oem_scan
from bess_core.server.oem_pdf import read_pdf_sources
from test_oem_pdf import _drawings, _pdf


pytestmark = pytest.mark.skipif(not (which("pdftoppm") and which("tesseract")), reason="OEM OCR tools required")


def _image_only(source):
    image_data = run(["pdftoppm", "-gray", "-singlefile", "-scale-to", "3600", "-"],
                     input=source.data, capture_output=True, timeout=10, check=True).stdout
    signature, shape, depth, pixels = image_data.split(b"\n", 3)
    width, height = map(int, shape.split())
    assert signature == b"P5" and depth == b"255" and len(pixels) == width * height
    pdf = PdfWriter()
    page = pdf.add_blank_page(width=1000, height=400)
    raster = DecodedStreamObject()
    raster.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(width),
        NameObject("/Height"): NumberObject(height),
        NameObject("/ColorSpace"): NameObject("/DeviceGray"),
        NameObject("/BitsPerComponent"): NumberObject(8),
    })
    raster.set_data(pixels)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject("/Image"): pdf._add_object(raster.flate_encode())}),
    })
    content = DecodedStreamObject()
    content.set_data(b"q 1000 0 0 400 0 0 cm /Image Do Q")
    page[NameObject("/Contents")] = pdf._add_object(content)
    result = BytesIO()
    pdf.write(result)
    return Attachment(source.name, source.mime, result.getvalue())


def _image_schedules(electrical_revision="REV-K", *, cooling_png=False):
    def drawing(discipline, number, rows, revision="REV-K"):
        source = _pdf(discipline.lower(), [
            f"DRAWING TYPE: {discipline}", "MODEL: SAMPLE-X", f"HARDWARE REVISION: {revision}",
            f"DRAWING NO: CAD-{number}", *(row.upper().replace("=", " = ").replace(",", ", ") for row in rows),
        ])
        if cooling_png and discipline == "COOLING":
            data = run(["pdftoppm", "-gray", "-singlefile", "-scale-to", "4000", "-png", "-"],
                       input=source.data, capture_output=True, timeout=10, check=True).stdout
            return Attachment("cooling.png", "image/png", data)
        return _image_only(source)

    assembly = drawing("ASSEMBLY", "AA", [
        "PART COUNT: 4", "PORT COUNT: 11",
        "PART PACKA TYPE=pack CENTER MM=0,0,0 SIZE MM=400,400,400 SHAPE=BOX MATERIAL=STEEL",
        "PART PCSA TYPE=pcs CENTER MM=1000,0,0 SIZE MM=400,400,400 SHAPE=BOX MATERIAL=STEEL",
        "PART PUMPA TYPE=cooling CENTER MM=2000,0,0 SIZE MM=400,400,400 SHAPE=BOX MATERIAL=STEEL",
        "PART EARTH TYPE=protective-earth-reference CENTER MM=3000,0,0 SIZE MM=100,100,100 SHAPE=NONE",
        "PORT APOS PART=PACKA DOMAIN=dc ROLE=positive POSITION MM=200,0,0 REQUIRED=YES",
        "PORT ANEG PART=PACKA DOMAIN=dc ROLE=negative POSITION MM=0,0,0 REQUIRED=YES",
        "PORT APE PART=PACKA DOMAIN=pe ROLE=earth POSITION MM=0,0,0 REQUIRED=YES",
        "PORT BPOS PART=PCSA DOMAIN=dc ROLE=positive POSITION MM=800,0,0 REQUIRED=YES",
        "PORT BNEG PART=PCSA DOMAIN=dc ROLE=negative POSITION MM=1000,0,0 REQUIRED=YES",
        "PORT BPE PART=PCSA DOMAIN=pe ROLE=earth POSITION MM=1000,0,0 REQUIRED=YES",
        "PORT GPE PART=EARTH DOMAIN=pe ROLE=earth POSITION MM=3000,0,0 REQUIRED=YES",
        "PORT PACKIN PART=PACKA DOMAIN=coolant ROLE=inlet POSITION MM=0,0,0 REQUIRED=YES",
        "PORT AOUT PART=PACKA DOMAIN=coolant ROLE=outlet POSITION MM=200,0,0 REQUIRED=YES",
        "PORT CIN PART=PUMPA DOMAIN=coolant ROLE=inlet POSITION MM=2000,0,0 REQUIRED=YES",
        "PORT COUT PART=PUMPA DOMAIN=coolant ROLE=outlet POSITION MM=2200,0,0 REQUIRED=YES",
    ])
    electrical = drawing("ELECTRICAL", "BB", [
        "WIRE COUNT: 4", "PE COUNT: 2",
        "WIRE WPOS FROM=APOS TO=BPOS DOMAIN=dc",
        "WIRE WNEG FROM=ANEG TO=BNEG DOMAIN=dc",
        "WIRE WAPE FROM=APE TO=GPE DOMAIN=pe",
        "WIRE WBPE FROM=BPE TO=GPE DOMAIN=pe",
        "PE APE", "PE BPE",
        "CABLE RESISTIVITY=2E-8 AREA=1E-5 CONTACT=2E-4 CURRENT=10",
    ], revision=electrical_revision)
    cooling = drawing("COOLING", "CC", [
        "COOLANT COUNT: 2",
        "COOLANT FLOWA FROM=COUT TO=PACKIN",
        "COOLANT FLOWB FROM=AOUT TO=CIN",
    ])
    return assembly, electrical, cooling


@pytest.fixture(scope="module")
def scanned_bundle():
    sources = _image_schedules(cooling_png=True)
    return sources, read_pdf_sources(sources, model="SAMPLE-X", hardware_revision="REV-K")


def test_maps_scan_only_drawings_through_cad_electrical_and_cooling_checks(scanned_bundle):
    sources, bundle = scanned_bundle
    assert all(not PdfReader(BytesIO(att.data)).pages[0].extract_text() for att in sources[:2])
    assert sources[2].data.startswith(b"\x89PNG")
    fixture, evidence = map_oem_bundle(bundle, sources, title="OEM OCR QA", study_id="scan-test",
                                       model="SAMPLE-X", hardware_revision="REV-K")

    assert len(fixture.parts) == 4
    assert len(fixture.ports) == 11
    assert {row.id: (row.from_port_id, row.to_port_id) for row in fixture.connections} == {
        "WPOS": ("APOS", "BPOS"), "WNEG": ("ANEG", "BNEG"), "WAPE": ("APE", "GPE"), "WBPE": ("BPE", "GPE"),
        "FLOWA": ("COUT", "PACKIN"), "FLOWB": ("AOUT", "CIN"),
    }
    assert evidence["documents"]["electrical"]["sha256"] == sources[1].metadata()["sha256"]
    assert evidence["documents"]["electrical"]["locator"]["method"] == "ocr"
    assert evidence["documents"]["cooling"]["name"] == "cooling.png"
    assert all(item["method"] == "ocr" for item in evidence["rowEvidence"]["protectiveEarthPorts"])
    assert evidence["geometry"]["solidCount"] == 3


def test_reports_the_revision_mismatch_from_a_scan_only_electrical_document():
    _, electrical, _ = _image_schedules(electrical_revision="REV-B")
    with pytest.raises(DesignError, match=r"electrical\.pdf.*REV-K"):
        read_pdf_sources([electrical], model="SAMPLE-X", hardware_revision="REV-K")


def test_verifies_the_complete_number_of_ocr_schedule_rows(monkeypatch):
    assembly, electrical, _ = _drawings()
    lines = [
        "OEM | cooling | SAMPLE-A | R1 | DWG-3",
        "COOLANT | HOSEA | Supply | pump-out | battery-in | coolant",
        "COOLANT | HOSEB | Return | battery-out | pump-in | coolant",
    ]
    args = {"model": "SAMPLE-A", "hardware_revision": "R1"}
    cooling = _image_only(_pdf("cooling", [lines[0], "ROWS | 2", *lines[1:]]))
    bundle = read_pdf_sources([assembly, electrical, cooling], **args)
    assert [link.item.id for link in bundle.cooling.links] == ["HOSEA", "HOSEB"]
    monkeypatch.setattr(oem_scan, "ocr_pdf_pages", lambda *_args, **_kwargs: {1: "\n".join([lines[0], "ROWS | 3", *lines[1:]])})
    with pytest.raises(DesignError, match=r"cooling\.pdf.*ROWS.*2"):
        read_pdf_sources([assembly, electrical, cooling], **args)


def test_requires_codex_and_ocr_to_agree_on_the_hardware_revision(monkeypatch, scanned_bundle):
    sources, bundle = scanned_bundle
    args = {
        "model": "SAMPLE-X", "hardwareRevision": "REV-K", "title": "OEM OCR QA",
        "files": [{"name": att.name, "sha256": att.metadata()["sha256"]} for att in sources],
    }
    reviews = {section.document.name: {"kind": kind, "model": "SAMPLE-X", "revision": "REV-K",
                                       "drawing": section.document.drawing_number} for kind, section in bundle.sections()}
    task = {"project_id": "qa", "payload": {"request": args, "codexReviewed": True, "codexDrawings": reviews}}
    monkeypatch.setattr(oem_import, "read_pdf_sources", lambda *_, **__: bundle)
    monkeypatch.setattr(oem_import, "project", lambda _: SimpleNamespace(repository=SimpleNamespace(study_id="scan-test")))

    fixture, evidence = oem_import.verify(task, sources)
    assert fixture is not None and evidence["hardwareRevision"] == "REV-K"
    reviews["electrical.pdf"]["revision"] = "REV-B"
    fixture, evidence = oem_import.verify(task, sources)
    assert fixture is None
    assert "electrical.pdf" in evidence["message"]
    assert evidence["code"] == "oem_revision_mismatch"
