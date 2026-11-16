"""Discover and retrieve public technical references for a BESS concept."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from http.client import HTTPException
from ipaddress import ip_address
import json
import re
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from ..chat_links import read_document
from ..models import DesignError
from ..research_sources import READ_TIMEOUT, USER_AGENT, _brave_hits, _opener, _read_bounded
from .database import setting
from .mcp_client import BRAVE_COMPOSE_ENDPOINT, call


MAX_RESULTS = 3
PUBLIC_TERM = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()/-]{0,47}")
CROSSREF = "https://api.crossref.org/works"


def _url(value):
    if not isinstance(value, str) or len(value) > 2048 or not value.isascii() or "\\" in value:
        return None
    if any(ord(char) <= 32 or ord(char) >= 127 for char in value):
        return None
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.username is None and url.password is None
                and url.port in (None, 443) and url.hostname and "." in url.hostname
                and re.fullmatch(r"[a-z0-9.-]+", url.hostname)):
            try:
                ip_address(url.hostname)
            except ValueError:
                return url._replace(fragment="").geturl()
    except ValueError:
        pass
    return None


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"<[^>]*>", " ", unescape(value[:1200])).split())[:250]


def _record(provider, title, value, **extra):
    url = _url(value)
    if not url or not (label := _text(title)):
        return None
    identity = extra.get("imageUrl") or url
    return {"id": "source-" + sha256(identity.encode()).hexdigest()[:24], "title": label, "url": url,
            "provider": provider, "status": "discovered",
            "discoveredAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), **extra}


def _mcp(query, *, images):
    if setting("BESS_CONCEPT_BRAVE_MCP_LOCAL") == "true":
        endpoint, token = BRAVE_COMPOSE_ENDPOINT, None
    else:
        endpoint = setting("BESS_CONCEPT_BRAVE_MCP_URL")
        token = setting("BESS_CONCEPT_BRAVE_MCP_TOKEN")
        if not _url(endpoint) or urlsplit(endpoint).query or urlsplit(endpoint).fragment:
            raise ValueError("Expected a configured HTTPS MCP endpoint.")
        if not (token and len(token) <= 8192 and token.isascii() and all(33 <= ord(c) <= 126 for c in token)):
            raise ValueError("Expected a configured bearer token.")
    tool = "brave_image_search" if images else "brave_web_search"
    parameters = {"query": query, "count": MAX_RESULTS, "safesearch": "strict", "spellcheck": False}
    if not images:
        parameters.update(result_filter=["web"], text_decorations=False)
    output = call(endpoint, tool, parameters, token=token)
    # The web tool emits one JSON string per result, joined with newlines by the MCP client.
    rows = []
    for line in output.splitlines():
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(value, dict):
            if not images:
                rows.append(value)
            elif isinstance(value.get("items"), list):
                rows.extend(value["items"])
    return [row for row in rows if isinstance(row, dict)][:MAX_RESULTS]


def _web(query):
    try:
        try:
            if _has_mcp():
                rows = _mcp(query, images=False)
                return [entry for row in rows if (entry := _record("brave-mcp", row.get("title"), row.get("url")))], None
            warning = "Brave MCP chưa cấu hình."
        except (DesignError, OSError, ValueError):
            warning = "Brave MCP chưa phản hồi hoặc cấu hình chưa hợp lệ."
        key = setting("BRAVE_SEARCH_API_KEY")
        if key:
            rows = _brave_hits(query, key, vietnam=False)[:MAX_RESULTS]
            return [entry for row in rows if (entry := _record("brave", row.get("title"), row.get("url")))], (
                warning + " Đã dùng Brave Search API.")
    except (OSError, HTTPException, ValueError, RecursionError):
        pass
    return [], warning + " Tra cứu web chưa có kết quả từ Brave."


def _images(query):
    try:
        if not _has_mcp():
            return [], None
        rows = _mcp(query, images=True)
    except (DesignError, OSError, ValueError):
        return [], "Chưa lấy được ảnh tham chiếu qua Brave MCP."
    result = []
    for row in rows:
        props = row.get("properties")
        image = _url(props.get("url")) if isinstance(props, dict) else None
        source = _record("brave-images-mcp", row.get("title"), row.get("url"), kind="image", imageUrl=image)
        if source and image:
            result.append(source)
    return result, None


def _has_mcp():
    return setting("BESS_CONCEPT_BRAVE_MCP_LOCAL") == "true" or setting("BESS_CONCEPT_BRAVE_MCP_URL")


def _crossref(query):
    params = {"query.bibliographic": query, "rows": MAX_RESULTS, "select": "DOI,title,publisher,published"}
    request = Request(CROSSREF + "?" + urlencode(params), headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with _opener(source=False).open(request, timeout=READ_TIMEOUT) as response:
            raw, truncated = _read_bounded(response)
        if truncated:
            raise ValueError("Crossref result exceeds the response limit.")
        rows = json.loads(raw)["message"]["items"]
        if not isinstance(rows, list):
            raise ValueError("Unexpected Crossref result.")
    except (OSError, HTTPException, ValueError, TypeError, KeyError, RecursionError):
        return [], "Crossref chưa trả tài liệu nghiên cứu."
    result = []
    for row in rows[:MAX_RESULTS]:
        if not isinstance(row, dict):
            continue
        title, doi = row.get("title"), row.get("DOI")
        if not (isinstance(title, list) and title and isinstance(doi, str)
                and re.fullmatch(r"10\.\d{4,9}/[^\s]+", doi) and len(doi) <= 180):
            continue
        published = row.get("published")
        date = published.get("date-parts", []) if isinstance(published, dict) else []
        edition = ""
        if isinstance(date, list) and date and isinstance(date[0], list) and date[0] and type(date[0][0]) is int:
            edition = str(date[0][0])
        entry = _record("crossref", title[0], "https://doi.org/" + quote(doi, safe="/"),
                        doi=doi, edition=edition, publisher=_text(row.get("publisher")))
        if entry:
            result.append(entry)
    return result, None


def _retrieve(source, *, exact_term=None):
    try:
        evidence, detail = (read_document(source["url"], exact_term=exact_term) if exact_term
                            else read_document(source["url"]))
    except (OSError, ValueError, RecursionError):
        evidence, detail = None, "Không đọc được tài liệu trong giới hạn cho phép."
    if evidence:
        return {**source, **evidence, "status": "retrieved",
                "retrievedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return {**source, "detail": detail}


def search_concept_sources(terms: list[str]) -> dict:
    """Accept only bounded public product/engineering terms, never a chat transcript."""
    if not isinstance(terms, list) or not 1 <= len(terms) <= 4 or any(
        not isinstance(term, str) or not PUBLIC_TERM.fullmatch(term) for term in terms
    ):
        return {"sources": [], "warnings": ["Từ khóa tra cứu công khai còn thiếu hoặc chưa hợp lệ."]}
    query = " ".join(dict.fromkeys(terms))
    with ThreadPoolExecutor(max_workers=3) as pool:
        work = (pool.submit(_web, query + " datasheet"), pool.submit(_images, query), pool.submit(_crossref, query))
        replies = [job.result() for job in work]
        web, images, papers = [rows for rows, _ in replies]
        retrieved = list(pool.map(_retrieve, web))
    sources = {}
    for item in (*retrieved, *images, *papers):
        sources.setdefault(item["id"], item)
    return {"sources": list(sources.values()), "warnings": [warning for _, warning in replies if warning]}
