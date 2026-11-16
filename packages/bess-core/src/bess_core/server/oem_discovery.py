"""Retrieve public OEM drawings and qualify their original title blocks."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from re import compile, fullmatch, IGNORECASE
from time import monotonic
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlsplit

from pypdf.errors import PdfReadError

from ..chat_links import _read
from ..chat_media import Attachment, MAX_FILE_BYTES, MAX_TOTAL_BYTES, matches_type
from .concept_sources import _url, _web
from .oem_pdf import DISCIPLINES, _document, _records
from .oem_sources import _Product, _exact, _same_site


MAX_PAGES = 8
MAX_CANDIDATES = 8
MAX_HTML_BYTES = 1024 * 1024
SEARCH_SECONDS = 100
SCOPE = compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,119}")
RESTRICTED = compile(r"\b(?:confidential|confidencial|restricted|internal use only|no spreading|do not distribute|NDA)\b|商业秘密|未经允许", IGNORECASE)
LOGIN = compile(r"(?:^|/)(?:sign[-_]?in|log[-_]?in|register|auth)(?:/|\.|$)", IGNORECASE)
DOCUMENT = compile(r"\b(?:drawings?|schematics?|diagrama|plano|data[ -]?sheet|ficha|brochure|manual|download)\b", IGNORECASE)
TERMS = ('("assembly drawing" OR "mechanical layout" OR "plano de montaje")',
         '("protective earth" OR "wiring diagram" OR "diagrama eléctrico")',
         '("cooling schematic" OR "coolant loop" OR "diagrama de refrigeración")')


class Discovery(NamedTuple):
    drawings: list[Attachment]
    sources: list[dict]
    warnings: list[str]


class RestrictedDocument(ValueError):
    pass


def _public_file(url, label):
    path = unquote(urlsplit(url).path).lower()
    return (path.endswith(".pdf") or "/article_attachments/" in path or DOCUMENT.search(label)
            and any(term in path for term in ("download", "document", "manual")))


def _read_oem(url):
    def parse(raw, headers, complete):
        if not complete:
            return None, "Tài liệu OEM vượt giới hạn tải."
        mime = headers.get_content_type()
        if mime == "text/html":
            if len(raw) > MAX_HTML_BYTES:
                return None, "Trang OEM vượt giới hạn tải."
            page = _Product()
            try:
                page.feed(raw.decode(headers.get_content_charset() or "utf-8", errors="replace"))
            except (LookupError, ValueError):
                return None, "Không đọc được mã hóa trang OEM."
            return page, ""
        if mime in {"application/pdf", "application/octet-stream"} and matches_type("application/pdf", raw):
            fingerprint = sha256(raw).hexdigest()
            return Attachment("oem-" + fingerprint[:16] + ".pdf", "application/pdf", raw), ""
        return None, "Nguồn không trả tệp PDF gốc."

    limit = MAX_FILE_BYTES if _public_file(url, "download") else MAX_HTML_BYTES
    return _read(url, "text/html,application/pdf,application/octet-stream", parse, None, limit=limit)


def _links(page, origin, domains):
    for raw, label in page.links.items():
        if not (url := _url(urljoin(origin, raw))) or url == origin:
            continue
        path = unquote(urlsplit(url).path)
        owned = any(_same_site(url, domain) for domain in domains)
        # Cross-host downloads need a named document link from the OEM page or a scoped support attachment.
        is_document = DOCUMENT.search(label)
        if (owned and (_public_file(url, label) or is_document)
                or is_document and (_public_file(url, label) or "/articles/" in path)
                or "/article_attachments/" in path):
            yield url, label or "Tệp OEM được liên kết", origin


def _check(attachment, row, model, revision, cancelled):
    sample = ""
    exact_sample = False

    def inspect(pages):
        nonlocal sample, exact_sample
        for page in pages.values():
            if RESTRICTED.search(page):
                raise RestrictedDocument
            if page.strip() and (not sample or not exact_sample and _exact(model, page)):
                sample = " ".join(page.split())[:1000]
                exact_sample = _exact(model, page)

    try:
        records, raster = _records(attachment, cancelled=cancelled, inspect_text=inspect)
        kind, section = _document(attachment, records, raster, model, revision)
    except RestrictedDocument:
        return row | {"status": "restricted", "detail": "Tài liệu có dấu hạn chế phân phối."}
    except (PdfReadError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError) as exc:
        return row | {"status": "reference", "detail": str(exc)[:300] or "Chưa xác minh được bản vẽ OEM.",
                      **({"excerpt": sample} if sample else {})}
    return row | {"status": "downloaded", "kind": kind, **section.document.model_dump(by_alias=True)}


def discover(model: str, revision: str | None, *, domains: list[str], source_urls: list[str], cancelled=None) -> Discovery:
    if not isinstance(model, str) or not SCOPE.fullmatch(model) or revision and not SCOPE.fullmatch(revision):
        return Discovery([], [], ["Cần mã thiết bị hợp lệ để tìm bản vẽ OEM."])
    deadline = monotonic() + SEARCH_SECONDS
    domains = [domain.lower().removeprefix("www.") for domain in domains
               if fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", domain) and _url("https://" + domain)][:4]
    anchors = list(dict.fromkeys(url for value in source_urls if (url := _url(value))))[:4]
    domains.extend(urlsplit(url).hostname for url in anchors)
    sites = " (" + " OR ".join("site:" + domain for domain in dict.fromkeys(domains)) + ")" if domains else ""
    revision_term = f' "{revision}"' if revision else ""
    queries = [f'"{model}"{sites}', *(f'"{model}"{revision_term} {term}{sites}' for term in TERMS)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        searches = list(pool.map(_web, queries))
    warnings = list(dict.fromkeys(warning for _, warning in searches if warning))
    sources = {}
    candidates = {url: ("Trang OEM đã cung cấp", None) for url in anchors}
    for entries, _ in searches:
        for entry in entries:
            if not (url := _url(entry["url"])):
                continue
            label = entry["title"]
            if any(_same_site(url, domain) for domain in domains):
                candidates.setdefault(url, (label, None))
            elif url not in sources:
                sources[url] = {"url": url, "title": label, "status": "reference",
                                "detail": "Kết quả tìm kiếm chưa có liên kết chứng thực từ OEM."}

    files = {}
    checked = set()
    visited = 0
    fetched = 0

    def interrupted():
        return (cancelled and cancelled()) or monotonic() >= deadline

    while candidates and (visited < MAX_PAGES or fetched < MAX_CANDIDATES):
        if cancelled and cancelled():
            raise InterruptedError("Studio đã dừng tra cứu bản vẽ OEM.")
        if monotonic() >= deadline:
            warnings.append("Đã đến giới hạn thời gian đọc nguồn OEM.")
            break
        url = next(iter(candidates))
        label, parent = candidates.pop(url)
        if url in checked:
            continue
        checked.add(url)
        row = {"url": url, "title": label}
        if parent:
            row["productUrl"] = parent
        path = unquote(urlsplit(url).path)
        if LOGIN.search(path) or RESTRICTED.search(label + " " + path):
            sources[url] = row | {"status": "restricted", "detail": "Nguồn yêu cầu đăng nhập hoặc hạn chế phân phối."}
            continue
        is_pdf = _public_file(url, label)
        if is_pdf and fetched >= MAX_CANDIDATES or not is_pdf and visited >= MAX_PAGES:
            continue
        if is_pdf:
            fetched += 1
        else:
            visited += 1
        content, detail = _read_oem(url)
        if isinstance(content, _Product):
            sources[url] = row | {"status": "reference", "detail": "Trang công khai của OEM."}
            owned = any(_same_site(url, domain) for domain in domains)
            for link, title, origin in _links(content, url, domains):
                if (owned or _same_site(link, urlsplit(url).hostname)) and link not in checked:
                    candidates.setdefault(link, (title, origin))
        elif isinstance(content, Attachment):
            row |= content.metadata()
            try:
                result = _check(content, row, model, revision, interrupted)
            except InterruptedError:
                if cancelled and cancelled():
                    raise
                result = row | {"status": "reference", "detail": "Hết thời gian đọc bằng chứng từ tệp OEM."}
            sources[url] = result
            if result["status"] == "downloaded":
                files.setdefault(row["sha256"], (content, result))
        else:
            sources[url] = row | {"status": "reference", "detail": detail}

    by_revision = {}
    for attachment, source in files.values():
        by_revision.setdefault(source["hardwareRevision"], {}).setdefault(source["kind"], []).append(attachment)
    complete = [sheet for sheet in by_revision.values() if set(DISCIPLINES) <= sheet.keys()]
    sheets = complete or list(by_revision.values())
    drawings = []
    if len(sheets) == 1 and all(len(group) == 1 for group in sheets[0].values()):
        drawings = [sheets[0][kind][0] for kind in DISCIPLINES if kind in sheets[0]]
    elif files:
        warnings.append("Hồ sơ OEM có nhiều revision hoặc nhiều bản vẽ cùng loại, chưa thể chọn duy nhất một cấu hình.")
    if sum(len(drawing.data) for drawing in drawings) > MAX_TOTAL_BYTES:
        drawings = []
        warnings.append("Bộ bản vẽ OEM vượt giới hạn tệp của một lượt nhập.")
    receipts = sorted(sources.values(), key=lambda source: (
        source["status"] != "downloaded", source["url"] not in checked, source["status"] != "restricted",
    ))
    return Discovery(drawings, receipts, warnings)
