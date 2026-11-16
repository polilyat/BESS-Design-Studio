from hashlib import sha256
import os
from uuid import uuid4

import pytest

from bess_core.chat_media import Attachment
from bess_core.server import oem_sources


def test_oem_resolution_checks_the_domain_and_prefers_the_exact_code(monkeypatch):
    domain = "manufacturer.example"
    product = f"https://{domain}/battery"
    drawing = f"https://{domain}/drawings/ABC-100.pdf"
    datasheet = f"https://{domain}/datasheet.pdf"
    photo = f"https://{domain}/images/Lithium%2012.8V%20100Ah.png"
    step = f"https://{domain}/drawings/ABC-100-Lithium-12.8V-100Ah.STEP"
    unrelated = "https://manufacturer.example.other.test/ABC-100.STEP"
    page = oem_sources._Product()
    page.feed(f"""
      <a href="{step}">STEP</a>
      <a href="/drawings/ABC-1000.STEP">Another SKU</a>
      <a href="{unrelated}">Exactly ABC-100</a>
      <a href="/drawings/Lithium-12.8V-100Ah.step">Same variant</a>
      <a href="{datasheet}">Datasheet</a>
      <img src="{photo}" alt="Lithium 12,8V 100Ah">
    """)
    monkeypatch.setattr(oem_sources, "_web", lambda _: ([{"url": url} for url in (product, drawing, unrelated)], None))
    monkeypatch.setattr(oem_sources, "_page", lambda url: page if url == product else None)
    monkeypatch.setattr(oem_sources, "_retrieve", lambda entry, **_: dict(
        entry, status="retrieved", excerpt="ABC-100 Lithium 12.8V 100Ah",
        sha256="a" * 64, page=2))
    monkeypatch.setattr(oem_sources, "_image", lambda _: Attachment(
        "oem.png", "image/png", b"\x89PNG\r\n\x1a\n"))

    request = oem_sources.request('dung tu bess. cum pin oem. oem cong khai: abc-100 hang manufacturer.example.'
                                  ' bien the: "Lithium 12.8V 100Ah".')
    assert request == {"model": "ABC-100", "domain": domain, "variant": "Lithium 12.8V 100Ah", "scope": "pack"}
    result = oem_sources.resolve(request["model"], domain, request["variant"])
    assert result["step"]["url"] == step and result["step"]["productUrl"] == product
    assert result["photo"]["name"] == "oem.png"
    assert {row["url"] for row in result["sources"]} == {step, photo, datasheet, product, drawing}
    assert result["warnings"] == []

    page.feed(f'<img src="https://{domain}/images/Lithium-12.8V-200Ah.png" alt="Other variant">')
    different_photo = oem_sources.resolve(request["model"], domain, "Lithium 12.8V 200Ah")
    assert different_photo["step"]["url"] == step and different_photo["photo"] is None

    page.feed('<a href="/drawings/ABC-100-CAD.step">ABC-100 second STEP</a>')
    ambiguous = oem_sources.resolve(request["model"], domain, request["variant"])
    assert ambiguous["step"] is None and not any(row["kind"] == "step" for row in ambiguous["sources"])


def test_layout_followup_reuses_bounded_oem_evidence():
    from bess_core.concept_design import ConceptBrief
    from bess_core.server.concept_workflow import _retained_oem

    origin = ('Dùng cụm pin OEM. OEM công khai: ABC-100 hãng manufacturer.example.'
              ' Biến thể: "Lithium 12.8V 100Ah".')
    part_id = "rack-01-pack-01"
    source = {"partId": part_id, "kind": "step", "url": "https://manufacturer.example/ABC-100.step"}
    previous = {part_id: (b"stored CAD bytes", {"oem": "ABC-100", "source": source["url"]})}
    row = {"id": "workflow", "origin_run_id": "origin", "manifest": {"review": {"sources": [source]}}}

    class Database:
        def execute(self, sql, _):
            self.value = {"text": origin} if "FROM runs" in sql else {"photo": {"name": "oem.png"}}
            return self

        def fetchone(self):
            return self.value

    conn = Database()
    selection, sources = _retained_oem(conn, row, previous, ConceptBrief(oem="ABC-100"), "Đổi kích thước khu vực")
    assert selection["scope"] == "pack" and selection["step"] == source
    assert selection["photo"]["name"] == "oem.png" and sources == [source]
    assert not _retained_oem(conn, row, previous, ConceptBrief(oem="ABC-101"), "OEM: ABC-101")
    assert not _retained_oem(conn, row, previous, ConceptBrief(oem="ABC-100"),
                             origin.replace("manufacturer.example", "other.example"))


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_oem_cad_remains_pinned_after_a_new_layout(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from bess_core.cad_geometry import box_shape
    from bess_core.powerstack_export import write_solids
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    product = "https://manufacturer.example/battery"
    source = {"id": "source-fixture", "title": "OEM drawing", "kind": "step", "model": "ABC-100",
              "status": "discovered", "url": product + "/ABC-100.step", "productUrl": product}
    downloads = []
    file = tmp_path / "fixture.step"
    write_solids([("OEM pack", box_shape([0., 0., 0.], [.306, .168, .216]))], file)
    raw = file.read_bytes()

    def download(url):
        assert url == source["url"]
        downloads.append(url)
        return raw, None

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", "oem-pin-test-bootstrap-token-isolated")
    monkeypatch.setattr("bess_core.server.concept_sources.search_concept_sources",
                        lambda _: {"sources": [], "warnings": []})
    monkeypatch.setattr(oem_sources, "resolve", lambda *_: {
        "sources": [source], "warnings": [], "step": source, "photo": None})
    monkeypatch.setattr("bess_core.integrations.concept_step.download", download)
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        headers = {"Authorization": "Bearer " + start_session(conn, admin)["token"]}
    client = TestClient(app, headers=headers)
    project = "/v1/projects/" + client.post("/v1/projects", json={}).json()["id"]

    def send(text):
        response = client.post(project + "/runs", json={"clientMessageId": str(uuid4()), "text": text})
        assert response.is_success, response.text
        while row := claim("graph"):
            process(row)
        return client.get(project + "/module").json()["workflow"]

    first = send("Dựng container BESS LFP 1,28 kWh. Dùng cụm pin OEM. OEM công khai: ABC-100 hãng manufacturer.example."
                 " Dung lượng 1,28 kWh/rack.")
    updated = send("Đổi bao bố trí thành 5 × 3 × 4 m")
    assert first["id"] != updated["id"] and first["draftHash"] != updated["draftHash"]
    assert len(downloads) == 1
    assert updated["concept"]["oemSelection"]["model"] == "ABC-100"
    before_asset, after_asset = (draft["concept"]["oemStepAssets"][0] for draft in (first, updated))
    assert after_asset["measuredSizeM"] == pytest.approx(before_asset["measuredSizeM"])
    for field in ("oem", "source", "productUrl", "sha256", "partId", "basis"):
        assert before_asset[field] == after_asset[field]
    assert updated["concept"]["sources"] == first["concept"]["sources"]
    assert updated["concept"]["oemStepAssets"][0]["sha256"] == sha256(raw).hexdigest()
    changed = send("Đổi mẫu pin. OEM: ABC-101")
    assert not changed["concept"].get("oemStepAssets")
