from io import BytesIO
from os import getenv
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from bess_core.chat_media import Attachment
from bess_core.electrical_design import netlist_artifact
from bess_core.models import DesignError
from bess_core.oem_bundle import map_oem_bundle
from bess_core.server.oem_pdf import read_pdf_sources


def _pdf(name, *pages):
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for lines in pages:
        page = writer.add_blank_page(width=1000, height=400)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        content = DecodedStreamObject()
        records = b" Tj T* ".join(b"(" + line.encode("ascii") + b")" for line in lines)
        content.set_data(b"BT /F1 10 Tf 12 TL 20 350 Td " + records + b" Tj ET")
        page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    return Attachment(name + ".pdf", "application/pdf", output.getvalue())


def _drawings():
    def part(id_, kind, x, material=True):
        cad = ('{"material":"steel","source":"DWG-1",'
               '"base":{"shape":"box","offset":[0,0,0],"size":[0.4,0.4,0.4]}}')
        return f"PART | {id_} | {id_} | {kind} | {x},0,0 | 0.4,0.4,0.4 | - | - | {cad if material else '-'}"

    assembly = _pdf("assembly", [
        "OEM | assembly | SAMPLE-A | R1 | DWG-1",
        part("battery", "battery-bank", 0),
        part("pcs", "pcs", 1),
        part("pump", "cooling", 2),
        part("earth", "protective-earth-reference", 3, material=False),
        "PORT | battery-pos | battery | B+ | dc | positive | 0.2,0,0 | true",
        "PORT | battery-neg | battery | B- | dc | negative | 0,0,0 | true",
        "PORT | pcs-pos | pcs | B+ | dc | positive | 0.8,0,0 | true",
        "PORT | pcs-neg | pcs | B- | dc | negative | 1,0,0 | true",
        "PORT | battery-pe | battery | PE | pe | earth | 0,0,0 | true",
        "PORT | pcs-pe | pcs | PE | pe | earth | 1,0,0 | true",
        "PORT | reference-pe | earth | PE | pe | earth | 3,0,0 | true",
        "PORT | battery-in | battery | In | coolant | inlet | 0,0,0 | true",
        "PORT | battery-out | battery | Out | coolant | outlet | 0.2,0,0 | true",
        "PORT | pump-in | pump | In | coolant | inlet | 2,0,0 | true",
        "PORT | pump-out | pump | Out | coolant | outlet | 2.2,0,0 | true",
    ])
    electrical = _pdf("electrical", [
        "OEM | electrical | SAMPLE-A | R1 | DWG-2",
        "WIRE | w1 | Bond | battery-pe | reference-pe | pe",
        "WIRE | w2 | Bond | pcs-pe | reference-pe | pe",
        "WIRE | dc1 | Positive | battery-pos | pcs-pos | dc",
        "WIRE | dc2 | Negative | battery-neg | pcs-neg | dc",
        "PE | battery-pe",
        "PE | pcs-pe",
        "CABLE | 1.68e-8 | 0.00001 | 0.0002 | 10",
        "ROUTE | route-dc1 | dc1 | Positive routing | 0.2,0,0;0.8,0,0",
    ])
    cooling = _pdf("cooling", [
        "OEM | cooling | SAMPLE-A | R1 | DWG-3",
        "COOLANT | h1 | Supply | pump-out | battery-in | coolant",
        "COOLANT | h2 | Return | battery-out | pump-in | coolant",
    ])
    return assembly, electrical, cooling


def test_reads_engineering_values_and_source_locations_from_the_pdfs():
    sources = _drawings()
    bundle = read_pdf_sources(sources, model="SAMPLE-A", hardware_revision="R1")

    assert bundle.assembly.parts[0].item.cad.material == "steel"
    assert bundle.assembly.ports[0].item.required
    assert bundle.electrical.wires[0].item.to_port_id == "reference-pe"
    assert bundle.electrical.routes[0].item.points[-1] == [0.8, 0, 0]
    assert bundle.electrical.protective_earth_ports[0].evidence.locator == "PE battery-pe"
    assert bundle.electrical.document.sha256 == sources[1].metadata()["sha256"]
    assert bundle.cooling.links[0].item.from_port_id == "pump-out"
    fixture, report = map_oem_bundle(bundle, sources, model="SAMPLE-A", hardware_revision="R1",
                                     title="PDF pipeline test", study_id="pdf-test")
    assert len(fixture.connections) == 6
    assert report["geometry"]["solidCount"] == 3
    bom = netlist_artifact(fixture, "pdf-test")["bom"]
    assert {row["code"] for row in bom if row["description"].startswith("Đường làm mát ·")} == {"pipe-h1", "pipe-h2"}


def test_refuses_different_revision_and_reports_missing_disciplines():
    assembly, _, _ = _drawings()
    wrong = _pdf("wrong", [
        "OEM | electrical | SAMPLE-A | R11 | DWG-2",
        "WIRE | w1 | Bond | shell-pe | reference-pe | pe",
    ])
    with pytest.raises(DesignError, match="wrong.pdf.*không khớp mã SAMPLE-A.*R1.*thiếu sơ đồ điện và PE, sơ đồ làm mát"):
        read_pdf_sources([assembly, wrong], model="SAMPLE-A", hardware_revision="R1")


def test_refuses_rows_on_a_page_without_a_matching_title_block():
    assembly, electrical, _ = _drawings()
    cooling = _pdf("cooling", ["OEM | cooling | SAMPLE-A | R1 | DWG-3"], [
        "COOLANT | h1 | Supply | pump-out | system-in | coolant",
    ])
    with pytest.raises(DesignError, match="trang 2 có dữ liệu nhưng thiếu khung tên OEM"):
        read_pdf_sources([assembly, electrical, cooling], model="SAMPLE-A", hardware_revision="R1")


@pytest.mark.skipif(not getenv("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
def test_oem_chat_uses_current_pdfs_and_commits_only_a_checked_draft(monkeypatch):
    import json

    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.delenv("BESS_POSTGRES_DSN_FILE", raising=False)
    monkeypatch.delenv("BESS_REDIS_URL_FILE", raising=False)
    monkeypatch.setenv("BESS_POSTGRES_DSN", getenv("BESS_TEST_POSTGRES_DSN"))
    migrate()
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *",
                            (uuid4(), "oem-qa-" + uuid4().hex)).fetchone()
        session = start_session(conn, user)
    client = TestClient(app, headers={"Authorization": "Bearer " + session["token"]})

    def checked(response):
        assert response.status_code == 200, response.text
        return response.json()

    project = checked(client.post("/v1/projects", json={"title": "OEM PDF QA"}))["id"]
    base = f"/v1/projects/{project}"
    before = checked(client.get(base + "/module"))
    sources = _drawings()
    affinity = {key: str(uuid4()) for key in ("profile", "device")}
    run = checked(client.post(base + "/runs", json={"clientMessageId": str(uuid4()),
                  "text": "Hãy dựng thiết bị đúng mã OEM SAMPLE-A từ các bản vẽ đính kèm.",
                  "model": "gpt-6.1-sol", **affinity,
                  "attachments": [*(pdf.wire() for pdf in sources), Attachment("ignore.json", "application/json", b"{}").wire()]}))
    process(claim("graph"))
    job = checked(client.post("/v1/model/claim", json=affinity))
    assert job["run_id"] == run["id"]
    assert job["payload"]["purpose"] == "oem_mapping"
    assert job["payload"]["attachments"] == [pdf.wire() for pdf in sources]
    assert checked(client.get(base + "/module"))["workflow"] is None
    files = [{"name": pdf.name, "kind": pdf.name.removesuffix(".pdf"), "model": "SAMPLE-A", "revision": "R1",
              "drawing": f"DWG-{index}"} for index, pdf in enumerate(sources, 1)]
    checked(client.post(f"/v1/model/{run['id']}/{job['id']}", json={"lease": job["lease"], "action": "completed",
                        "text": json.dumps({"files": files})}))
    process(claim("graph"))
    result = checked(client.get(base + "/module"))
    draft = result["workflow"]
    assert result["revisionId"] == before["revisionId"]
    assert draft["isDraft"] and draft["status"] == "proposed"
    assert len(draft["snapshot"]["connections"]) == 6
    assert draft["review"]["oemBundle"]["hardwareRevision"] == "R1"
    assert not draft["conceptAnalysis"]
