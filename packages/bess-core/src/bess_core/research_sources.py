"""Bounded retrieval for candidate official sources. Results require human review."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
from time import monotonic
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .research_jurisdictions import authority_host, profile


BRAVE_HOST = "api.search.brave.com"
BRAVE_URL = f"https://{BRAVE_HOST}/res/v1/web/search"
USER_AGENT = "BESS-Design-Studio/0.1"
MAX_BODY = 512 * 1024
MAX_CATALOG_FETCHES = 8
MAX_CATALOG_RECORDS = 80
MAX_SEARCH_FETCHES = 4
MAX_URL = 2048
READ_TIMEOUT = 4
RESPONSE_TIMEOUT = 8

OFFICIAL_DOMAINS = (
    "chinhphu.vn", "vbpl.vn", "vbpl.moj.gov.vn", "moc.gov.vn", "moit.gov.vn", "bocongan.gov.vn",
    "canhsatpccc.gov.vn", "tcvn.gov.vn", "vsqi.gov.vn", "hanoi.gov.vn", "hochiminhcity.gov.vn",
    "iso.org", "iec.ch", "nfpa.org", "ul.com", "shopulstandards.com", "asme.org", "nist.gov", "nasa.gov",
)
VN_CATALOG_PRIORITY = (
    "vn-pccc-law", "vn-pccc-decree", "vn-pccc-decree-amendment", "vn-building-fire",
    "vn-fire-equipment", "vn-electrical-safety", "vn-grid-bess", "tcvn-14499-5-2",
)
VN_FULL_TEXT = {
    "vn-pccc-law": "https://vbpl.moj.gov.vn/bocongan/Pages/vbpq-toanvan.aspx?ItemID=173974",
    "vn-pccc-decree": "https://vbpl.moj.gov.vn/dongthap/Pages/vbpq-toanvan.aspx?ItemID=177733",
}
AMENDMENT_PDF = "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/9/347_2026_nd-cp_08092026_7-signed.signed.pdf"
AMENDMENT_SHA256 = "9559542193426a0f7ab7f3bacb133cd37c810c418ad68616d6f349820bc3f550"
AMENDMENT_PAGE = 7
AMENDMENT_ARTICLE = "Điều 11. Trách nhiệm phối hợp trong thẩm định thiết kế về phòng cháy và chữa cháy"
LOCAL_PORTALS = (
    (
        {"ha noi", "hanoi", "thanh pho ha noi", "tp ha noi"},
        "vn-hanoi-portal", "Cổng tra cứu văn bản thành phố Hà Nội",
        "UBND thành phố Hà Nội", "https://vanban.hanoi.gov.vn/", "hanoi.gov.vn",
    ),
    (
        {"ho chi minh", "ho chi minh city", "thanh pho ho chi minh", "tp ho chi minh", "tp hcm", "tphcm", "hcm"},
        "vn-hcm-portal", "Hệ thống văn bản PCCC tại TP. Hồ Chí Minh",
        "Phòng Cảnh sát PCCC và CNCH, Công an TP. Hồ Chí Minh",
        "https://pccc-congan.hochiminhcity.gov.vn/he-thong-van-ban", "hochiminhcity.gov.vn",
    ),
)
CONTROL_OR_SPACE = re.compile(r"[\x00-\x20\x7f]")
DOCUMENT_MARKER = re.compile(
    r"\b(?:(?:QCVN|TCVN|IEC|NFPA|UL|ISO)\s+\d[\d.\-/:A-Z]{1,35}"
    r"|\d{1,4}/\d{4}/[A-ZĐ][A-ZĐ0-9-]{1,20}|\d{1,3}\.\d{1,3}(?:\.\d{1,3}){1,4})\b",
    re.IGNORECASE,
)
ARTICLE_HEADING = re.compile(r"\bĐiều\s+\d{1,3}[a-zđ]?\.(?=\s+[A-ZÀ-Ỹ])")
BATTERY_TOPIC = re.compile(r"\bbattery (?:energy )?(?:storage|systems?)\b|\bBESS\b|\bAS/NZS\s+5139\b", re.I)
SAFETY_TOPIC = re.compile(r"\b(?:electrical|fire|safety|installation|permitting|licensing|compliance)\b", re.I)
WA_LEGISLATION = "www.legislation.wa.gov.au"
WA_REGULATIONS = (
    ("wa-electrical", "4407", "Electricity (Licensing) Regulations 1991", (
        ("49", "Requirements for electrical work", "Indenta", "Khi công việc thuộc phạm vi quy định WA, đối chiếu quy tắc đi dây và WA Electrical Requirements theo r. 49(1), kể cả ngoại lệ."),
        ("49A", "Electrical installation designers, duties of", "Indenta", "Khi thiết kế lắp đặt điện tại WA, đối chiếu yêu cầu về thiết kế an toàn theo r. 49(1) và thông tin cần bàn giao để lắp đặt an toàn."),
    )),
    ("wa-workplace", "53267", "Work Health and Safety (General) Regulations 2022", (
        ("43", "Duty to prepare, maintain and implement emergency plan", "Subsection", "Đối chiếu nghĩa vụ lập, duy trì và thực hiện kế hoạch khẩn cấp nếu kho là nơi làm việc thuộc phạm vi quy định."),
    )),
    ("wa-building", "43955", "Building Regulations 2012", (
        ("31A", "Applicable building standards generally", "Subsection", "Nếu lắp đặt thuộc phạm vi công việc xây dựng, đối chiếu phân loại công trình, phiên bản Building Code theo thời điểm xin phép và các ngoại lệ hoặc điều khoản chuyển tiếp."),
    )),
)


def _clean(value, length: int) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).split())[:length]


def _plain(value) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value or "")).casefold().replace("đ", "d")
    decomposed = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", decomposed))


def _safe_https(url: str):
    if (not isinstance(url, str) or len(url) > MAX_URL or "\\" in url
            or CONTROL_OR_SPACE.search(url)):
        return None
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 443)
                or not re.fullmatch(r"[a-z0-9.-]+", parsed.hostname)):
            return None
    except ValueError:
        return None
    return parsed


def _official_url(url: str, domains=OFFICIAL_DOMAINS, state="") -> bool:
    parsed = _safe_https(url)
    return parsed is not None and authority_host(parsed.hostname, domains, state)


class _RestrictedRedirect(HTTPRedirectHandler):
    max_redirections = 3

    def __init__(self, allow_redirects: bool, domains=OFFICIAL_DOMAINS, state=""):
        self.allow_redirects = allow_redirects
        self.domains = domains
        self.state = state

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.allow_redirects or not _official_url(newurl, self.domains, self.state):
            raise HTTPError(req.full_url, code, "Đã chặn chuyển hướng ngoài miền nguồn được phép.", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener(*, source: bool, domains=OFFICIAL_DOMAINS, state=""):
    # Trust HTTPS directly. System proxies are not permitted to change the destination.
    return build_opener(ProxyHandler({}), _RestrictedRedirect(source, domains, state))


def _read_bounded(response, limit=None):
    limit = MAX_BODY if limit is None else limit
    started = monotonic()
    body = bytearray()
    while len(body) <= limit:
        if monotonic() - started > RESPONSE_TIMEOUT:
            raise TimeoutError("Quá thời gian đọc nguồn.")
        chunk = response.read1(min(16384, limit + 1 - len(body)))
        if not chunk:
            break
        body.extend(chunk)
    return bytes(body[:limit]), len(body) > limit


class _PageText(HTMLParser):
    hidden = {"script", "style", "nav", "footer", "noscript", "template", "svg", "head", "aside"}
    separators = {
        "main", "article", "section", "p", "br", "div", "li", "tr", "td", "th",
        "h1", "h2", "h3", "h4", "header", "dt", "dd",
    }
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.omit = []
        self.body = []
        self.main = []
        self.main_depth = 0

    def handle_starttag(self, tag, attrs):
        if self.omit or tag in self.hidden or any(key == "hidden" or (key == "aria-hidden" and val == "true")
                                                for key, val in attrs):
            if tag not in self.void:
                self.omit.append(tag)
            return
        if tag in {"main", "article"}:
            self.main_depth += 1
        if tag in self.separators:
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if self.omit:
            if tag in self.omit:
                index = len(self.omit) - 1 - self.omit[::-1].index(tag)
                del self.omit[index:]
            return
        if tag in self.separators:
            self.handle_data(" ")
        if tag in {"main", "article"} and self.main_depth:
            self.main_depth -= 1

    def handle_data(self, data):
        if not self.omit:
            self.body.append(data)
            if self.main_depth:
                self.main.append(data)

    def visible(self):
        return (" ".join("".join(self.main).split()), " ".join("".join(self.body).split()))


def _excerpt(document: str, html: bool, edition: str, *, require_marker: bool) -> tuple[str, str]:
    if html:
        page = _PageText()
        page.feed(document)
        preferred, body = page.visible()
    else:
        preferred, body = "", " ".join(document.split())
    known = DOCUMENT_MARKER.search(edition)
    if require_marker:
        identity = re.search(re.escape(known[0]), body, re.I) if known else DOCUMENT_MARKER.search(body)
        if identity:
            reference = ARTICLE_HEADING.search(body, identity.end())
            if reference:
                return " ".join(body[reference.start():].split()[:22])[:380], reference[0].rstrip(".")
        return "", ""
    return " ".join((preferred or body).split()[:22])[:380], ""


def _legal_html(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.hostname in {"vbpl.vn", "vbpl.moj.gov.vn"}
        and parsed.path.casefold().endswith("/pages/vbpq-toanvan.aspx")
        and bool(parsed.query)
    )


def _amendment_excerpt(raw: bytes) -> str:
    pdf = PdfReader(BytesIO(raw), strict=True)
    text = " ".join(pdf.pages[AMENDMENT_PAGE - 1].extract_text().split())
    start = text.index(AMENDMENT_ARTICLE)
    return " ".join(text[start:].split()[:22])[:380]


def _guidance_excerpt(raw, content_type, charset, truncated):
    if content_type == "application/pdf":
        if truncated or not raw.startswith(b"%PDF-"):
            return "", None
        pdf = PdfReader(BytesIO(raw), strict=True)
        candidates = ((index + 1, page.extract_text()) for index, page in enumerate(pdf.pages[:5]))
    else:
        page = _PageText()
        page.feed(raw.decode(charset, errors="replace"))
        main, body = page.visible()
        candidates = [(None, main or body)]
    for index, text in candidates:
        text = " ".join(text.split())
        for match in BATTERY_TOPIC.finditer(text):
            excerpt = " ".join(text[max(0, match.start() - 50):match.start() + 480].split()[:38])[:380]
            if len(excerpt) >= 110 and SAFETY_TOPIC.search(excerpt):
                return excerpt, index
    return "", None


def _fetch(candidate: dict, *, domains=OFFICIAL_DOMAINS, state="") -> dict:
    source = dict(candidate)
    source["official"] = _official_url(source["url"], domains, state)
    if not source["official"]:
        source.update(status="unavailable", detail="URL nằm ngoài danh sách nguồn chính thức được phép.")
        return source
    request = Request(source["url"], headers={
        "User-Agent": USER_AGENT, "Accept": "text/html, text/plain;q=0.9, application/pdf;q=0.5",
    })
    try:
        opener = _opener(source=True) if domains == OFFICIAL_DOMAINS else _opener(source=True, domains=domains, state=state)
        with opener.open(request, timeout=READ_TIMEOUT) as response:
            if not _official_url(response.geturl(), domains, state):
                raise ValueError("Đích không thuộc nguồn chính thức.")
            source.update(requestedUrl=source["url"], url=response.geturl(),
                          fetchedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            if source["category"] == "local-discovery":
                source.update(status="catalog", detail="Đã truy cập cổng địa phương để tra cứu. Cần văn bản và điều khoản cụ thể.")
                return source
            content_type = response.headers.get_content_type()
            if source["category"] == "official-guidance":
                if content_type in {"text/html", "text/plain", "application/xhtml+xml", "application/pdf"}:
                    raw, truncated = _read_bounded(response)
                    excerpt, page = _guidance_excerpt(raw, content_type, response.headers.get_content_charset() or "utf-8", truncated)
                    if excerpt:
                        source.update(status="fetched", excerpt=excerpt, sha256=sha256(raw).hexdigest(),
                                      digestScope="response-body-prefix" if truncated else "response-body",
                                      detail="Trích đoạn hướng dẫn công khai. Cần đối chiếu văn bản và phạm vi áp dụng.")
                        if page:
                            source["page"] = page
                        return source
                source.update(status="catalog", detail="Chưa đọc được trích đoạn hướng dẫn liên quan từ nguồn này.")
                return source
            if content_type == "application/pdf" and source["url"] == AMENDMENT_PDF:
                raw, truncated = _read_bounded(response)
                digest = sha256(raw).hexdigest()
                if not truncated and digest == AMENDMENT_SHA256:
                    excerpt = _amendment_excerpt(raw)
                    source.update(status="fetched", excerpt=excerpt, sha256=digest,
                                  digestScope="response-body", page=AMENDMENT_PAGE, locator="Điều 11",
                                  detail="Điều 11 được trích tại trang 7 của nghị định sửa đổi. Cần xác nhận phạm vi cho công trình.")
                else:
                    source.update(status="catalog", detail="Bản PDF tải về khác dấu vân tay đã xác minh. Cần đối chiếu thủ công.")
                return source
            if content_type not in {"text/html", "text/plain", "application/xhtml+xml"}:
                source.update(status="catalog", detail="Chỉ ghi nhận URL. Cần người phụ trách đối chiếu tài liệu gốc.")
                return source
            if source["category"] in {"international-standard", "vietnam-standard"}:
                source.update(status="catalog", detail="Đã truy cập trang thư mục. Cần bản tiêu chuẩn và điều khoản được phép sử dụng.")
                return source
            if not _legal_html(source["url"]):
                source.update(status="catalog", detail="Đã truy cập trang. Cần mở toàn văn chính thức để kiểm tra điều khoản.")
                return source
            raw, truncated = _read_bounded(response)
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                document = raw.decode(charset, errors="replace")
            except LookupError:
                document = raw.decode("utf-8", errors="replace")
            excerpt, locator = _excerpt(document, content_type != "text/plain", source["edition"],
                                        require_marker=True)
            if not excerpt:
                source.update(status="catalog", detail="Đã truy cập trang. Chưa xác định được nội dung hoặc số hiệu văn bản.")
                return source
            source.update(status="fetched", excerpt=excerpt, sha256=sha256(raw).hexdigest(),
                          digestScope="response-body-prefix" if truncated else "response-body",
                          detail="Trích đoạn nguồn bên ngoài để đối chiếu. Chưa thẩm tra điều khoản áp dụng.")
            if locator:
                source["locator"] = locator
    except (OSError, URLError, ValueError, LookupError, TimeoutError, PdfReadError) as error:
        if isinstance(error, HTTPError):
            detail = f"HTTP {error.code}. Không đọc được nội dung nguồn hoặc chuyển hướng bị chặn."
        else:
            detail = "Không xác minh được kết nối HTTPS hoặc nguồn không phản hồi trong thời hạn."
        source.update(status="unavailable", detail=detail)
    return source


def _brave_hits(query: str, key: str, *, vietnam: bool, country="ALL") -> list[dict]:
    args = {"q": query, "count": 8, "country": country, "result_filter": "web"}
    if vietnam:
        args["search_lang"] = "vi"
    request = Request(BRAVE_URL + "?" + urlencode(args), headers={
        "Accept": "application/json", "X-Subscription-Token": key, "User-Agent": USER_AGENT,
    })
    with _opener(source=False).open(request, timeout=READ_TIMEOUT) as response:
        if urlsplit(response.geturl()).hostname != BRAVE_HOST:
            raise ValueError("Đích Brave không hợp lệ.")
        raw, truncated = _read_bounded(response)
    payload = json.loads(raw) if not truncated else {}
    if not isinstance(payload, dict):
        return []
    web = payload.get("web", {})
    if not isinstance(web, dict) or not isinstance(web.get("results"), list):
        return []
    return [item for item in web["results"] if isinstance(item, dict)]


def _search_source(hit: dict, *, domains=OFFICIAL_DOMAINS, state="", guidance=False) -> dict | None:
    url = hit.get("url")
    if not isinstance(url, str) or not _official_url(url, domains, state):
        return None
    parsed = urlsplit(url)
    title = _clean(re.sub(r"<[^>]*>", "", unescape(str(hit.get("title") or ""))), 200)
    if not title:
        return None
    if guidance and not BATTERY_TOPIC.search(title + " " + str(hit.get("description") or "")):
        return None
    path = parsed.path.casefold().strip("/")
    is_landing = (not path and not parsed.query) or path.rsplit("/", 1)[-1] in {
        "he-thong-van-ban", "van-ban", "home", "index.html", "index.htm", "search", "tim-kiem",
    }
    return {
        "id": "official-" + sha256(url.encode()).hexdigest()[:20],
        "title": title,
        "url": url,
        "authority": parsed.hostname,
        "edition": "",
        "scope": "Nguồn phát hiện theo địa điểm và loại công trình.",
        "evidence": "Đối chiếu văn bản, điều khoản, hiệu lực và phạm vi trước khi sử dụng.",
        "category": "local-discovery" if is_landing else "official-guidance" if guidance else "official-search",
        "status": "catalog",
        "official": True,
    }


def _fetch_catalog(candidate: dict, *, domains=OFFICIAL_DOMAINS, state="") -> dict:
    if candidate["category"] in {"official-guidance", "local-discovery"} and domains != OFFICIAL_DOMAINS:
        return _fetch(candidate, domains=domains, state=state)
    alternative = AMENDMENT_PDF if candidate["id"] == "vn-pccc-decree-amendment" else VN_FULL_TEXT.get(candidate["id"])
    if alternative:
        full = _fetch({**candidate, "url": alternative, "catalogUrl": candidate["url"]})
        if full["status"] == "fetched":
            return full
    return _fetch(candidate)


def _wa_regulations(document: tuple) -> list[dict]:
    key, registry_id, title, provisions = document
    registry = f"https://{WA_LEGISLATION}/legislation/statutes.nsf/law_s{registry_id}.html"
    sources = [{
        "id": f"{key}-r{number.lower()}", "title": title, "url": registry, "catalogUrl": registry,
        "authority": "Western Australian Legislation", "category": "official-law",
        "locator": f"Regulation {number}", "scope": scope, "edition": "", "evidence": "",
        "official": True, "status": "catalog",
    } for number, _, _, scope in provisions]
    opener = _opener(source=True, domains=(WA_LEGISLATION,))
    try:
        with opener.open(Request(registry, headers={"User-Agent": USER_AGENT}), timeout=READ_TIMEOUT) as response:
            raw, truncated = _read_bounded(response)
        row = re.search(r"<tr><td>([^<]+)</td><td>([^<]+)</td><td[^>]*>Current</td>"
                        r"<td>([^<]+)</td>((?:(?!</tr>).)*)</tr>", raw.decode("utf-8"), re.S)
        if truncated or not row or unescape(row[1]) != title:
            raise ValueError("Current consolidation missing")
        link = re.search(r"href=['\"](RedirectURL\?OpenAgent&amp;query=mrdoc_\d+\.htm)['\"]", row[4])
        if not link:
            raise ValueError("Current text link missing")
        url = urljoin(registry, unescape(link[1]))
        with opener.open(Request(url, headers={"User-Agent": USER_AGENT}), timeout=READ_TIMEOUT) as response:
            final = response.geturl()
            raw, truncated = _read_bounded(response, 6 * 1024 * 1024)
            html = response.headers.get_content_type() == "text/html"
            charset = response.headers.get_content_charset() or "utf-8"
        if (truncated or not html or not _official_url(final, (WA_LEGISLATION,))
                or "/FileURL/" + urlsplit(url).query.split("query=")[-1] + "/" not in urlsplit(final).path
                or row[3] not in final):
            raise ValueError("Unverified consolidation")
        document_text = raw.decode(charset)
    except (URLError, OSError, ValueError, LookupError):
        return [{**source, "status": "unavailable", "detail": "Chưa xác minh được toàn văn bản hợp nhất hiện hành."}
                for source in sources]

    digest = sha256(raw).hexdigest()
    fetched = datetime.now(timezone.utc).isoformat()
    for source, (number, title_heading, paragraph_class, _) in zip(sources, provisions, strict=True):
        heading = re.search(
            r'<p class="Heading5-P"[^>]*>(?:(?!</p>).)*?<a name="(_Toc\d+)"></a>'
            + r'<span class="CharSectno-H">' + number + r'</span>\.\s*' + re.escape(title_heading)
            + r'(?:(?!</p>).)*?</p>\s*'
            + (r'<p class="Subsection-P"[^>]*>.*?</p>\s*' if paragraph_class == "Indenta" else "")
            + r'<p class="' + paragraph_class + r'-P"[^>]*>(.*?)</p>',
            document_text, re.S,
        )
        if not heading:
            source.update(status="unavailable", detail="Không tìm thấy nội dung điều khoản trong toàn văn.")
            continue
        text = unescape(re.sub(r"<[^>]+>", "", heading[2])).strip()
        text = re.sub(r"^(\([a-z0-9]+\))(?=\S)", r"\1 ", text)
        words = text.split()
        if not words:
            source.update(status="unavailable", detail="Điều khoản không có nội dung để trích.")
            continue
        limit = 12 if key == "wa-electrical" else 24
        excerpt = " ".join(words[:limit]) + (" …" if len(words) > limit else "")
        source.update(status="fetched", url=f"{final}#{heading[1]}", requestedUrl=url,
                      edition=f"{row[3]} · {row[2]}", fetchedAt=fetched, sha256=digest,
                      digestScope="response-body", excerpt=excerpt, evidence=title_heading)
    return sources


def collect_sources(site: dict, catalog: list[dict]) -> dict:
    """Discover public official sources. Email, addresses and project files stay local."""
    country = _clean(site.get("country"), 80)
    area = _clean(site.get("administrativeArea"), 100)
    locality = _clean(site.get("locality"), 100)
    facility = _clean(site.get("facilityType"), 100)
    vietnam = _plain(country) in {"vn", "vietnam", "viet nam", "vnm", "cong hoa xa hoi chu nghia viet nam"}
    local = next((item for item in LOCAL_PORTALS if _plain(area) in item[0]), None) if vietnam else None
    code, country_label, domains, state = profile(_plain(country), _plain(area))
    place = " ".join(f'"{item.replace(chr(34), "")}"' for item in (country, area, locality, facility) if item)
    if vietnam:
        queries = [f'{place} "hệ thống pin lưu trữ năng lượng" PCCC site:{local[5] if local else "gov.vn"}',
                   f'{place} BESS "an toàn điện" đấu nối site:gov.vn']
    elif domains:
        regional_domain = f"{state}.gov.au" if state else domains[0]
        national_domain = "(" + " OR ".join(f"site:{domain}" for domain in domains) + ")" if len(domains) > 1 else f"site:{domains[0]}"
        queries = [f"site:{regional_domain} {country_label} battery energy storage systems BESS fire safety installation commercial industrial",
                   f"{national_domain} {country_label} battery energy storage systems BESS electrical safety installation permitting"]
    else:
        queries = []
    warnings = ["Danh sách này phục vụ tra cứu. Cần xác nhận văn bản, điều khoản và phạm vi cho đúng công trình."]
    if not local and not state:
        warnings.append("Chưa có cổng địa phương trong danh mục cho địa điểm này. Cần xác minh cơ quan và văn bản của địa phương.")
    if not domains and not vietnam:
        warnings.append("Chưa cấu hình miền cơ quan có thẩm quyền cho quốc gia này. Danh mục chung chỉ là nguồn tham khảo.")

    records = []
    if local:
        _, identifier, title, authority, url, _ = local
        records.append({
            "id": identifier, "title": title, "url": url, "authority": authority,
            "edition": "", "scope": "Cổng tra cứu chính thức của địa phương.",
            "evidence": "Tìm văn bản và điều khoản có hiệu lực cho đúng loại công trình.",
            "category": "local-discovery", "status": "catalog", "official": True,
        })

    key_file = os.getenv("BRAVE_SEARCH_API_KEY_FILE")
    if key_file:
        try:
            key = Path(key_file).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            key = ""
            warnings.append("Không đọc được tệp khóa Brave. Đã tiếp tục với danh mục nguồn.")
    else:
        key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    catalog = catalog[:MAX_CATALOG_RECORDS]
    catalog_urls = {row.get("url") for row in catalog}
    found = []
    if key and (vietnam or domains):
        # Literal site fields stay in the local query record. Send only a recognized jurisdiction and fixed terms.
        if vietnam:
            regional_domain = local[5] if local else "gov.vn"
            external_queries = (
                f'"hệ thống pin lưu trữ năng lượng" PCCC site:{regional_domain}',
                'BESS "an toàn điện" đấu nối site:gov.vn',
            )
        else:
            external_queries = queries
        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(_brave_hits, query, key, vietnam=vietnam, country=code) for query in external_queries]
            for request in requests:
                try:
                    found.extend(request.result())
                except (URLError, OSError, ValueError, TimeoutError):
                    warnings.append("Một lượt tìm kiếm Brave không trả kết quả. Đã tiếp tục với danh mục nguồn.")
    elif not key:
        warnings.append("Chưa cấu hình BRAVE_SEARCH_API_KEY. Kết quả dùng danh mục nguồn và cổng địa phương có sẵn.")

    seen = set(catalog_urls) | {row["url"] for row in records}
    for hit in found:
        candidate = _search_source(hit, domains=domains or OFFICIAL_DOMAINS, state=state, guidance=bool(domains))
        if candidate and state == "wa" and urlsplit(candidate["url"]).hostname in {
            "legislation.wa.gov.au", WA_LEGISLATION
        }:
            continue
        if candidate and candidate["url"] not in seen:
            seen.add(candidate["url"])
            records.append(candidate)
            if len(records) == MAX_SEARCH_FETCHES + bool(local):
                break
    if key and (vietnam or domains) and not any(row["category"] in {"official-search", "official-guidance"} for row in records):
        warnings.append("Chưa tìm được văn bản từ các miền chính thức đã cấu hình cho truy vấn này.")

    eligible = [row for row in catalog if vietnam or not row["category"].startswith("vietnam-")]
    preferred = {identifier: index for index, identifier in enumerate(VN_CATALOG_PRIORITY)} if vietnam else {}
    eligible.sort(key=lambda row: preferred.get(row["id"], len(preferred)))
    for row in eligible:
        records.append({**row, "status": "catalog", "official": _official_url(row["url"]),
                        "detail": "Metadata trong danh mục nguồn. Cần mở văn bản gốc để đối chiếu."})
    count = len(records) - len(eligible)
    with ThreadPoolExecutor(max_workers=8) as pool:
        legal = [pool.submit(_wa_regulations, doc) for doc in WA_REGULATIONS] if state == "wa" else []
        checked = list(pool.map(lambda record: _fetch_catalog(record, domains=domains or OFFICIAL_DOMAINS, state=state),
                                records[:count + MAX_CATALOG_FETCHES]))
    records[:len(checked)] = checked
    verified_law = [row for result in legal for row in result.result()]
    records[:0] = verified_law
    if any(row["status"] == "unavailable" for row in checked + verified_law):
        warnings.append("Một số nguồn chính thức chưa truy cập được. Mở URL gốc và đối chiếu trước khi sử dụng.")
    return {"queries": queries, "sources": records, "warnings": list(dict.fromkeys(warnings))}
