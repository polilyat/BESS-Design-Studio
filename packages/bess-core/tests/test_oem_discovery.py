from email.message import Message

from bess_core.server import oem_discovery

from test_oem_pdf import _drawings, _pdf


def _site(monkeypatch, inventory, search=()):
    visited = []
    monkeypatch.setattr(oem_discovery, "_web", lambda _: (search, None))

    def read(url, accept, parse, empty, *, limit):
        visited.append(url)
        if url not in inventory:
            return empty, "Không mở được liên kết HTTPS."
        mime, raw = inventory[url]
        headers = Message()
        headers["Content-Type"] = mime
        return parse(raw, headers, len(raw) <= limit)

    monkeypatch.setattr(oem_discovery, "_read", read)
    return visited


def test_discover_imports_exact_originals_linked_by_oem(monkeypatch):
    product = "https://maker.example/product/SAMPLE-A"
    assembly, electrical, cooling = _drawings()
    support = "https://maker-support.example/hc/articles/123"
    downloads = {
        "https://maker.example/assembly.pdf": assembly,
        "https://maker.example/electrical.pdf": electrical,
        "https://maker-support.example/hc/article_attachments/457": cooling,
    }
    inventory = {url: (attachment.mime, attachment.data) for url, attachment in downloads.items()}
    inventory[product] = ("text/html", f'<a href="/assembly.pdf">Assembly drawing</a><a href="/electrical.pdf">Wiring schematic</a>'
                            f'<a href="{support}">Cooling schematic</a>'.encode())
    inventory[support] = ("text/html", b'<a href="/hc/article_attachments/457">The cooling drawing</a>')
    third_party = "https://maker.example.evil.example/stolen.pdf"
    visited = _site(monkeypatch, inventory, [{"url": third_party, "title": "SAMPLE-A OEM drawings"}])

    result = oem_discovery.discover("SAMPLE-A", "R1", domains=["maker.example"], source_urls=[product])

    assert [entry.data for entry in result.drawings] == [assembly.data, electrical.data, cooling.data]
    originals = [entry for entry in result.sources if entry["status"] == "downloaded"]
    assert {entry["url"]: entry["sha256"] for entry in originals} == {
        url: attachment.metadata()["sha256"] for url, attachment in downloads.items()
    }
    assert next(row for row in originals if row["kind"] == "cooling")["productUrl"] == support
    assert third_party not in visited


def test_discover_excludes_explicitly_restricted_links_and_mixed_revision(monkeypatch):
    assembly, electrical, cooling = _drawings()
    assembly_url = "https://maker.example/assembly.pdf"
    electrical_url = "https://maker.example/electrical.pdf"
    cooling_url = "https://maker.example/cooling.pdf"
    login = "https://maker.example/users/login?download=9"
    search = [{"url": url, "title": "SAMPLE-A"} for url in (assembly_url, electrical_url, cooling_url, login)]
    wrong = cooling.data.replace(b"SAMPLE-A | R1", b"SAMPLE-A | R2")
    visited = _site(monkeypatch, {assembly_url: (assembly.mime, assembly.data), electrical_url: (electrical.mime, electrical.data),
                                 cooling_url: (cooling.mime, wrong)}, search)

    result = oem_discovery.discover("SAMPLE-A", None, domains=["maker.example"], source_urls=[])
    assert not result.drawings
    assert any("nhiều revision" in warning for warning in result.warnings)
    assert login not in visited

    fixed = oem_discovery.discover("SAMPLE-A", "R1", domains=["maker.example"], source_urls=[])
    assert [item.data for item in fixed.drawings] == [assembly.data, electrical.data]
    assert next(entry for entry in fixed.sources if entry["url"] == cooling_url)["status"] == "reference"

    marked = _pdf("marked", ["OEM | cooling | SAMPLE-A | R1 | DWG-R", "CONFIDENTIAL", "COOLANT | ch | Ch | pump | battery | coolant"])
    _site(monkeypatch, {cooling_url: (marked.mime, marked.data)}, search)
    result = oem_discovery.discover("SAMPLE-A", "R1", domains=["maker.example"], source_urls=[])
    assert not result.drawings
    assert next(entry for entry in result.sources if entry["url"] == cooling_url)["status"] == "restricted"
