from contextlib import contextmanager
from email.message import Message
from hashlib import sha256
from io import BytesIO
import json

from bess_core.chat_links import _document, read_document
from bess_core.models import DesignError
from bess_core.server import concept_sources


def test_public_reference_search_keeps_discovery_and_retrieval_separate(monkeypatch):
    monkeypatch.setenv("BESS_CONCEPT_BRAVE_MCP_URL", "https://brave.example/mcp")
    monkeypatch.setenv("BESS_CONCEPT_BRAVE_MCP_TOKEN", "example-test-token")

    def call(endpoint, tool, args, *, token):
        assert endpoint == "https://brave.example/mcp"
        assert token == "example-test-token"
        if tool == "brave_web_search":
            assert args["query"] == "Example M1 LFP datasheet"
            return "\n".join(json.dumps(row) for row in [
                {"title": "<em>Datasheet M1</em>", "url": "https://oem.example/docs#m1"},
                {"title": "Search snippet", "url": "https://vendor.example/preview"},
                {"title": "Invalid", "url": "https://127.0.0.1/private"},
            ])
        assert tool == "brave_image_search" and args["query"] == "Example M1 LFP"
        return json.dumps({"items": [{"title": "M1 review", "url": "https://oem.example/docs",
                                      "properties": {"url": "https://oem.example/m1.png"}}]})

    def read(url):
        if url.startswith("https://oem.example/"):
            return {"excerpt": "Public datasheet excerpt", "sha256": "a" * 64, "locator": "Trang 2"}, ""
        return None, "Could not retrieve source"

    paper = {"DOI": "10.1234/example", "title": ["Thermal study"], "publisher": "Test publisher",
             "published": {"date-parts": [[2024]]}}

    @contextmanager
    def open_crossref(request, *, timeout):
        assert "api.crossref.org/works?" in request.full_url
        assert "Example+M1+LFP" in request.full_url
        yield None

    class Opener:
        open = staticmethod(open_crossref)

    monkeypatch.setattr(concept_sources, "call", call)
    monkeypatch.setattr(concept_sources, "read_document", read)
    monkeypatch.setattr(concept_sources, "_opener", lambda **_: Opener())
    monkeypatch.setattr(concept_sources, "_read_bounded", lambda _: (
        json.dumps({"message": {"items": [paper]}}).encode(), False))
    result = concept_sources.search_concept_sources(["Example M1", "LFP"])
    document, snippet, image, study = result["sources"]
    assert result["warnings"] == []
    assert document["status"] == "retrieved" and document["title"] == "Datasheet M1"
    assert document["url"] == "https://oem.example/docs" and document["sha256"] == "a" * 64
    assert snippet["status"] == "discovered" and "excerpt" not in snippet
    assert image["imageUrl"] == "https://oem.example/m1.png" and image["id"] != document["id"]
    assert study["url"] == "https://doi.org/10.1234/example" and study["edition"] == "2024"


def test_search_blocks_unvalidated_term_and_keeps_remaining_providers(monkeypatch):
    monkeypatch.setenv("BESS_CONCEPT_BRAVE_MCP_URL", "https://brave.example/mcp")
    monkeypatch.setenv("BESS_CONCEPT_BRAVE_MCP_TOKEN", "example-test-token")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "")
    monkeypatch.setattr(concept_sources, "_crossref", lambda _: ([{"id": "paper"}], None))

    def unavailable(*_args, **_kwargs):
        raise DesignError("mcp_unavailable", "provider offline")

    monkeypatch.setattr(concept_sources, "call", unavailable)
    result = concept_sources.search_concept_sources(["LFP"])
    assert result["sources"] == [{"id": "paper"}]
    assert len(result["warnings"]) == 2
    result = concept_sources.search_concept_sources(["https://internal.example/project"])
    assert result["sources"] == []


def test_document_digest_and_private_destination(monkeypatch):
    text = b"<html><main>Read the public datasheet</main></html>"
    headers = Message()
    headers["Content-Type"] = "text/html; charset=utf-8"
    document, _ = _document(text, headers, True)
    assert document == {"excerpt": "Read the public datasheet", "sha256": sha256(text).hexdigest(),
                        "locator": "Trang web", "digestScope": "response-body"}

    monkeypatch.setattr("bess_core.chat_links.socket.getaddrinfo",
                        lambda *_a, **_kw: [(None, None, None, "", ("127.0.0.1", 443))])
    evidence, status = read_document("https://oem.example/catalog.pdf")
    assert evidence is None and "mạng riêng" in status


def test_pdf_evidence_uses_page_and_body_hash():
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, DecodedStreamObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=150, height=150)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 30 30 Td (Rated power 125 kW) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    raw = output.getvalue()
    headers = Message()
    headers["Content-Type"] = "application/pdf"
    document, _ = _document(raw, headers, True)
    assert document["page"] == 1 and document["locator"] == "Trang 1"
    assert document["excerpt"] == "Rated power 125 kW" and document["sha256"] == sha256(raw).hexdigest()
    assert _document(raw, headers, False)[0] is None
