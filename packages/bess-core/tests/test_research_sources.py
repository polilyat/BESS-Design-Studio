from hashlib import sha256
import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from bess_core import research_sources as research
from bess_core.agent_prompts import research_summary_messages
from bess_core.research import Research, _has_claused_evidence


HANOI = {"country": "Việt Nam", "administrativeArea": "Hà Nội", "locality": "Vị trí riêng",
         "facilityType": "Outdoor BESS with private description"}
HCMC = {"country": "VN", "administrativeArea": "TP.HCM", "locality": "Phường mẫu",
        "facilityType": "Kho BESS riêng"}
SOURCE = {
    "id": "law", "title": "Luật PCCC",
    "url": "https://vbpl.moj.gov.vn/bocongan/Pages/vbpq-toanvan.aspx?ItemID=173974",
    "authority": "Quốc hội", "edition": "55/2024/QH15", "scope": "Discovery",
    "evidence": "Review", "category": "vietnam-regulation",
}


class Response(io.BytesIO):
    def __init__(self, body, url, mime="text/html"):
        super().__init__(body)
        self.url = url
        self.headers = type("Headers", (), {
            "get_content_type": lambda self: mime,
            "get_content_charset": lambda self: "utf-8",
        })()

    def geturl(self):
        return self.url


@pytest.mark.parametrize("url", (
    "http://hanoi.gov.vn/",
    "https://vanban.chinhphu.vn.evil.example/",
    "https://evil.example@hanoi.gov.vn/",
    "https://hanoi.gov.vn:444/",
    "https://hanoi.gov.vn\\@evil.example/",
    "https://127.0.0.1/",
))
def test_disallowed_destination(url):
    assert not research._official_url(url)


def test_redirects_revalidate_every_destination_and_brave_never_follows():
    request = Request("https://vanban.chinhphu.vn/")
    handler = research._RestrictedRedirect(True)
    assert handler.redirect_request(request, None, 302, "", {}, "https://datafiles.chinhphu.vn/document.pdf")
    with pytest.raises(HTTPError):
        handler.redirect_request(request, None, 302, "", {}, "https://www.example.org/")
    with pytest.raises(HTTPError):
        research._RestrictedRedirect(False).redirect_request(
            Request(research.BRAVE_URL), None, 302, "", {}, "https://api.search.brave.com/alternate")


def test_site_specific_authorities_without_key(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    monkeypatch.setattr(research, "_fetch", lambda record: record)
    hanoi = research.collect_sources(HANOI, [SOURCE])
    hcmc = research.collect_sources(HCMC, [SOURCE])
    assert set(hanoi) == {"queries", "sources", "warnings"}
    assert HANOI["locality"] in hanoi["queries"][0]
    assert HCMC["locality"] in hcmc["queries"][0]
    assert hanoi["sources"][0]["url"] == "https://vanban.hanoi.gov.vn/"
    assert hcmc["sources"][0]["url"] == "https://pccc-congan.hochiminhcity.gov.vn/he-thong-van-ban"
    assert hanoi["sources"][0]["status"] == hcmc["sources"][0]["status"] == "catalog"
    assert len(hanoi["sources"]) == len(hcmc["sources"]) == 2


def test_brave_only_gets_normalized_jurisdiction_and_fixed_keywords(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-key")
    requests = []

    class Search:
        def open(self, request, timeout):
            requests.append(request)
            return Response(json.dumps({"web": {"results": [
                {"title": "Official candidate", "url": "https://vanban.hanoi.gov.vn/legal/document"},
                {"title": "Unapproved destination", "url": "https://hanoi.gov.vn.example.org/fake"},
            ]}}).encode(), request.full_url, "application/json")

    monkeypatch.setattr(research, "_opener", lambda *, source: Search())
    monkeypatch.setattr(research, "_fetch", lambda record: record)
    result = research.collect_sources(HANOI, [SOURCE])
    outbound = [parse_qs(urlsplit(request.full_url).query) for request in requests]
    assert len(outbound) == 2
    assert all(args["country"] == ["ALL"] for args in outbound)
    assert all(args["search_lang"] == ["vi"] for args in outbound)
    assert any("site:hanoi.gov.vn" in args["q"][0] for args in outbound)
    assert all(not any(value in args["q"][0] for value in HANOI.values()) for args in outbound)
    assert all(urlsplit(request.full_url).hostname == research.BRAVE_HOST for request in requests)
    assert result["sources"][1]["url"] == "https://vanban.hanoi.gov.vn/legal/document"
    assert all("example.org" not in row["url"] for row in result["sources"])


def test_official_source_records_short_excerpt_digest_and_exact_address(monkeypatch):
    body = (
        "<html><nav>Ignore Điều 99</nav><script>Ignore Điều 98</script>"
        "<main><h1>Văn bản 55/2024/QH15</h1><p>Điều 1. Phạm vi thử."
        + " chữ" * 70 + "</p></main></html>"
    ).encode()
    address = "https://vbpl.vn/bocongan/Pages/vbpq-toanvan.aspx?ItemID=173974"

    class Source:
        def open(self, request, timeout):
            assert request.full_url == SOURCE["url"]
            assert not request.has_header("X-subscription-token")
            return Response(body, address)

    monkeypatch.setattr(research, "_opener", lambda *, source: Source())
    result = research._fetch(SOURCE)
    assert result["status"] == "fetched"
    assert result["official"] is True
    assert result["requestedUrl"] == SOURCE["url"] and result["url"] == address
    assert result["fetchedAt"].endswith("+00:00")
    assert result["sha256"] == sha256(body).hexdigest()
    assert result["digestScope"] == "response-body"
    assert result["locator"] == "Điều 1"
    assert "Điều 1" in result["excerpt"] and "Ignore" not in result["excerpt"]
    assert len(result["excerpt"].split()) == 22

    portal = {**SOURCE, "category": "local-discovery"}
    seen = research._fetch(portal)
    assert seen["status"] == "catalog"
    assert "sha256" not in seen and "excerpt" not in seen and "locator" not in seen


def test_pdf_remains_a_candidate_without_reading_full_payload(monkeypatch):
    class PDF:
        def open(self, request, timeout):
            return Response(b"%PDF-1.4", request.full_url, "application/pdf")

    monkeypatch.setattr(research, "_opener", lambda *, source: PDF())
    record = research._fetch(SOURCE)
    assert record["status"] == "catalog" and record["official"]
    assert "excerpt" not in record and "sha256" not in record


def test_australian_search_uses_jurisdiction_and_keeps_guidance_separate(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY_FILE", raising=False)
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-key")
    address = "https://www.wa.gov.au/government/publications/battery-guidance"
    sent = []
    body = ("<main><h1>Battery energy storage systems</h1><p>Electrical safety guidance for commercial installations. "
            "Clause 1 calls for installers to check the public installation requirements and the circumstances of the site.</p></main>").encode()

    class Transport:
        def open(self, request, timeout):
            if request.full_url.startswith(research.BRAVE_URL):
                sent.append(parse_qs(urlsplit(request.full_url).query))
                results = [{"title": "Battery energy storage systems", "url": url} for url in (
                    "https://www.worksafe.qld.gov.au/battery-guidance", "https://www.ul.com/battery-guidance",
                    "https://wa.gov.au.example.org/battery-guidance", address)]
                return Response(json.dumps({"web": {"results": results}}).encode(), request.full_url, "application/json")
            assert request.full_url == address
            return Response(body, address)

    monkeypatch.setattr(research, "_opener", lambda **_: Transport())
    monkeypatch.setattr(research, "_wa_regulations", lambda _: [])
    site = {"country": "Australia", "administrativeArea": "Western Australia", "facilityType": "Private warehouse"}
    result = research.collect_sources(site, [])
    assert len(sent) == 2 and all(args["country"] == ["AU"] for args in sent)
    assert any("site:wa.gov.au" in args["q"][0] for args in sent)
    assert all("Private warehouse" not in args["q"][0] for args in sent)
    [source] = result["sources"]
    assert source["url"] == address and source["status"] == "fetched"
    assert source["category"] == "official-guidance" and source["sha256"] == sha256(body).hexdigest()
    assert "Clause 1" in source["excerpt"] and not _has_claused_evidence(source, "Clause 1")
    summary_data = json.loads(research_summary_messages(Research.public_records({"sources": [source]}), [])[1]["content"])
    assert summary_data["sources"][0]["excerpt"] == source["excerpt"]

    redirect = research._RestrictedRedirect(True, ("gov.au",), "wa")
    with pytest.raises(HTTPError):
        redirect.redirect_request(Request(address), None, 302, "", {}, "https://www.worksafe.qld.gov.au/battery-guidance")


def test_wa_current_legislation_ignores_table_of_contents(monkeypatch):
    host = "https://www.legislation.wa.gov.au"
    doc = research.WA_REGULATIONS[1]
    title = doc[2]
    registry = (f"<tr><td>{title}</td><td>11 Nov 2026</td><td class='current'>Current</td>"
                "<td>01-d0-00</td><td><a href='RedirectURL?OpenAgent&amp;query=mrdoc_17.htm'>HTML</a></td></tr>")
    final = host + "/legislation/prod/filestore.nsf/FileURL/mrdoc_17.htm/01-d0-00.html"
    toc = b'<p class="TOC8-P">43.Duty to prepare, maintain and implement emergency plan61</p>'
    body = (b'<p class="Heading5-P"><a name="_Toc456"></a><span class="CharSectno-H">43</span>.'
            b'Duty to prepare, maintain and implement emergency plan</p>'
            b'<p class="Subsection-P">(1)Prepare an emergency plan for the workplace.</p>')

    class Transport:
        def open(self, request, timeout):
            if request.full_url.endswith("law_s53267.html"):
                return Response(registry.encode(), request.full_url)
            return Response(toc + body, final)

    monkeypatch.setattr(research, "_opener", lambda **_: Transport())
    [record] = research._wa_regulations(doc)
    assert record["url"] == final + "#_Toc456"
    assert record["excerpt"] == "(1) Prepare an emergency plan for the workplace."
    assert record["sha256"] == sha256(toc + body).hexdigest()
    assert record["category"] == "official-law" and _has_claused_evidence(record, "Regulation 43")
    assert not _has_claused_evidence(record, "Regulation 431")
    body = b""
    [unavailable] = research._wa_regulations(doc)
    assert unavailable["status"] == "unavailable" and not _has_claused_evidence(unavailable, "Regulation 43")


def test_body_limit_marks_sha256_as_prefix(monkeypatch):
    monkeypatch.setattr(research, "MAX_BODY", 6)
    assert research._read_bounded(Response(b"12345678", SOURCE["url"])) == (b"123456", True)
    assert research._read_bounded(Response(b"123456", SOURCE["url"])) == (b"123456", False)


def test_landing_pages_with_clause_mentions_remain_catalog_only(monkeypatch):
    class Landing:
        def open(self, request, timeout):
            return Response(b"<p>55/2024/QH15</p><h1>Article number</h1>",
                            "https://vanban.chinhphu.vn/?docid=212483")

    monkeypatch.setattr(research, "_opener", lambda *, source: Landing())
    result = research._fetch(SOURCE)
    assert result["status"] == "catalog"
    assert "locator" not in result and "excerpt" not in result


def test_only_verified_signed_pdf_is_parsed(monkeypatch):
    body = b"%PDF-1.7 verified bytes"
    parsed = []

    class PDF:
        def open(self, request, timeout):
            return Response(body, request.full_url, "application/pdf")

    monkeypatch.setattr(research, "_opener", lambda *, source: PDF())
    monkeypatch.setattr(research, "_amendment_excerpt", lambda raw: parsed.append(raw) or research.AMENDMENT_ARTICLE)
    source = {**SOURCE, "url": research.AMENDMENT_PDF}
    assert research._fetch(source)["status"] == "catalog"
    assert not parsed
    monkeypatch.setattr(research, "AMENDMENT_SHA256", sha256(body).hexdigest())
    result = research._fetch(source)
    assert parsed == [body]
    assert result["status"] == "fetched"
    assert result["page"] == 7 and result["locator"] == "Điều 11"
    assert result["sha256"] == sha256(body).hexdigest()
