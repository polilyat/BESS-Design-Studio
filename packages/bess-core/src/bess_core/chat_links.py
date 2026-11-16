"""Bounded reads of public HTTPS references supplied in a chat turn."""

from http.client import HTTPException, HTTPSConnection
from hashlib import sha256
from io import BytesIO
from ipaddress import ip_address
import re
import socket
from time import monotonic
from urllib.parse import quote, urlsplit

LINK = re.compile(r"https://[^\s<>\x00-\x1f]+", re.I)
MAX_LINKS = 2
MAX_LINK_BYTES = 512 * 1024


def links_in(prompt, *, limit=MAX_LINKS):
    values = (match.group().rstrip(".,;:!?)\"'”’]}") for match in LINK.finditer(prompt))
    return list(dict.fromkeys(value for value in values if len(value) <= 2048))[:limit]


def strip_links(prompt):
    return LINK.sub(" ", prompt)


def is_step_link(link):
    try:
        return urlsplit(link).path.lower().endswith((".step", ".stp"))
    except ValueError:
        return False


def public(ip):
    addr = ip_address(ip)
    # Transition addresses can contain the private address of their destination.
    return (addr.is_global and not addr.is_multicast and not addr.is_reserved
            and getattr(addr, "ipv4_mapped", None) is None and getattr(addr, "sixtofour", None) is None
            and getattr(addr, "teredo", None) is None
            and (addr.version == 4 or str(addr).startswith(("2", "3"))))


class _PinnedHTTPS(HTTPSConnection):
    def __init__(self, hostname, peer, timeout):
        super().__init__(hostname, timeout=timeout)
        self.peer = peer

    def connect(self):
        sock = socket.create_connection((self.peer, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def read_link(link):
    return _read(link, "text/html,text/plain", _excerpt, "")


def read_document(link, *, exact_term=None):
    """Retrieve public source evidence with a digest and an excerpt or PDF page locator."""
    if exact_term is None:
        return _read(link, "text/html,text/plain,application/pdf", _document, None)
    return _read(link, "text/html,text/plain,application/pdf",
                 lambda raw, headers, complete: _document(raw, headers, complete, exact_term=exact_term),
                 None, limit=2 * 1024 * 1024)


def _read(link, accept, parse, empty, *, limit=MAX_LINK_BYTES):
    """No redirect, auth, cookies, proxies, or access to privately routed host addresses."""
    try:
        parts = urlsplit(link)
        if (parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443)
                or parts.username is not None or parts.password is not None
                or "\\" in link or any(ord(char) < 33 for char in link)):
            return empty, "Chỉ đọc được liên kết HTTPS công khai."
        host = parts.hostname.rstrip(".").encode("idna").decode("ascii")
        if "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host, re.I):
            return empty, "Chỉ đọc được tên miền HTTPS công khai."
        try:
            ip_address(host)
        except ValueError:
            pass
        else:
            return empty, "Studio chỉ đọc liên kết từ tên miền công khai."
        peers = {row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        if not peers or not all(public(peer) for peer in peers):
            return empty, "Tên miền này trỏ tới địa chỉ mạng riêng hoặc bị hạn chế."
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parts.query:
            path += "?" + quote(parts.query, safe="/%?:@!$&'()*+,;=-._~")
        deadline = monotonic() + 5
        for peer in sorted(peers, key=lambda value: (":" in value, value)):
            if monotonic() >= deadline:
                break
            conn = _PinnedHTTPS(host, peer, max(deadline - monotonic(), .1))
            try:
                conn.request("GET", path, headers={"Accept": accept, "Accept-Encoding": "identity"})
                response = conn.getresponse()
                if response.status != 200:
                    return empty, f"Trang trả mã HTTP {response.status}. Studio đọc liên kết trực tiếp."
                if response.headers.get_content_type() not in accept.split(",") or (
                    response.headers.get("Content-Encoding", "identity") != "identity"
                ):
                    return empty, "Nguồn trả định dạng chưa hỗ trợ."
                raw, complete = _body(response, deadline, limit)
                return parse(raw, response.headers, complete)
            except (OSError, HTTPException):
                continue
            finally:
                conn.close()
    except (ValueError, UnicodeError, OSError):
        pass
    return empty, "Không mở được liên kết HTTPS."


def _body(response, deadline, limit=MAX_LINK_BYTES):
    raw = bytearray()
    while len(raw) <= limit and monotonic() < deadline:
        block = response.read1(min(8192, limit + 1 - len(raw)))
        if not block:
            return bytes(raw), response.length in (None, 0)
        raw.extend(block)
    return bytes(raw[:limit]), False


def _excerpt(raw, headers, _complete):
    from .research_sources import _PageText

    try:
        page = raw.decode(headers.get_content_charset() or "utf-8", errors="replace")
    except LookupError:
        page = raw.decode("utf-8", errors="replace")
    if headers.get_content_type() == "text/html":
        parser = _PageText()
        parser.feed(page)
        main, body = parser.visible()
        page = main or body
    excerpt = page.strip()[:10_000]
    return excerpt, "Đã đọc trích đoạn trang." if excerpt else "Trang không trả văn bản có thể đọc."


def _document(raw, headers, complete, *, exact_term=None):
    def excerpt_at_match(value):
        if not exact_term:
            return value[:4000]
        position = value.casefold().find(exact_term.casefold())
        start = max(0, position - 300) if position >= 0 else 0
        return value[start:start + 4000]

    mime = headers.get_content_type()
    if mime == "application/pdf":
        if not complete or not raw.startswith(b"%PDF-"):
            return None, "PDF vượt giới hạn tải hoặc sai định dạng."
        from pypdf import PdfReader, apply_configuration
        from pypdf.errors import PdfReadError

        try:
            with apply_configuration(
                maximum_declared_stream_length=1_000_000, zlib_maximum_output_length=2_000_000,
                brotli_maximum_output_length=2_000_000, lzw_maximum_output_length=2_000_000,
                jbig2_maximum_output_length=2_000_000, run_length_maximum_output_length=2_000_000,
                array_based_stream_maximum_output_length=2_000_000, stream_decoding_work_maximum_length=8_000_000,
                stream_parsing_work_maximum_count=50_000, xform_maximum_invocations_per_extraction=50,
                page_tree_maximum_entries=500, page_tree_maximum_page_entries=500, jbig2dec_binary=None,
            ):
                pdf = PdfReader(BytesIO(raw), strict=True, xref_stream_maximum_entries=20_000)
                if pdf.is_encrypted:
                    return None, "PDF cần mật khẩu hoặc quyền truy cập riêng."
                pages = [(index, excerpt_at_match(pdf.pages[index].extract_text().strip()))
                         for index in range(min(3, len(pdf.pages)))]
        except (PdfReadError, KeyError, IndexError, TypeError, ValueError, RecursionError):
            pages = []
        if exact_term:
            pages.sort(key=lambda item: exact_term.casefold() not in item[1].casefold())
        page, excerpt = next(((index + 1, value) for index, value in pages if value), (None, ""))
        if not excerpt:
            return None, "PDF chưa có trích đoạn văn bản đọc được."
        locator = {"page": page, "locator": f"Trang {page}"}
    else:
        excerpt, status = _excerpt(raw, headers, complete)
        if not excerpt:
            return None, status
        locator = {"locator": "Trang web"}
    evidence = {"excerpt": excerpt_at_match(excerpt), "sha256": sha256(raw).hexdigest(),
                "digestScope": "response-body" if complete else "response-body-prefix", **locator}
    return evidence, "Đã tải và lưu dấu vân tay nguồn tham khảo."
