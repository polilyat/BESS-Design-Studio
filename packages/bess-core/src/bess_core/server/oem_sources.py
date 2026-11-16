"""Resolve exact model codes on a declared public manufacturer domain."""

from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
import re

from ..chat_links import _read, is_step_link
from ..chat_media import Attachment, MIME_TYPES, matches_type
from .concept_sources import _record, _retrieve, _url, _web


MAX_PRODUCT_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 512 * 1024
IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}


def _same_site(url, domain):
    host = urlsplit(url).hostname or ""
    return host == domain or host.endswith("." + domain)


def _exact(model, text):
    # A model code may be written with separators or without them in download names.
    pattern = r"[\s_.,/-]*".join(re.findall(r"[A-Za-z0-9]+", model))
    return bool(pattern and re.search(r"(?<![A-Za-z0-9])" + pattern + r"(?![A-Za-z0-9])", text, re.I))


def request(text):
    match = re.search(r"(?:oem cong khai|public oem)\s*[:=]?\s+([a-z0-9][a-z0-9._-]{2,39})"
                      r"\s*(?:\(|,)?\s+(?:hang\s+|manufacturer\s+)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", text, re.I)
    if not match:
        return None
    model, domain = match.groups()
    domain = domain.lower().removeprefix("www.")
    if not _url("https://" + domain):
        return None
    variant = re.search(r'\b(?:bien the|variant)\s*[:=]\s*"([A-Za-z0-9][A-Za-z0-9 .,/+-]{1,47})"', text, re.I)
    return {"model": model.upper(), "domain": domain, "variant": variant[1] if variant else None,
            "scope": "pack" if re.search(r"\b(?:cum pin oem|oem battery pack)\b", text, re.I) else "component"}


def _url_asset(raw, origin, domain):
    url = _url(urljoin(origin, raw))
    if not url or not _same_site(url, domain):
        return None
    parts = urlsplit(url)
    if parts.path.endswith("/_next/image"):
        target = _url(parse_qs(parts.query).get("url", [""])[0])
        return target if target and _same_site(target, domain) else None
    return url


class _Product(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = {}
        self.images = {}
        self.active = None
        self.labels = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and (link := values.get("href")):
            self.active = link
            self.labels = [values.get("aria-label") or values.get("title") or ""]
        if tag == "img" and (url := values.get("data-src") or values.get("data-lazy-src") or values.get("src")):
            for representation in (values.get("srcset") or "").split(","):
                candidate = representation.split()
                if (len(candidate) == 2 and "/_next/image?" in candidate[0]
                        and candidate[1].endswith("w") and candidate[1][:-1].isdigit()
                        and 320 <= int(candidate[1][:-1]) <= 640):
                    url = candidate[0]
                    break
            self.images[url] = values.get("alt") or ""

    def handle_endtag(self, tag):
        if tag == "a" and self.active:
            self.links[self.active] = " ".join(" ".join(self.labels).split())[:250]
            self.active = None

    def handle_data(self, data):
        if self.active:
            self.labels.append(data)


def _page(url):
    def parse(raw, headers, complete):
        if not complete:
            return None, "Trang sản phẩm vượt giới hạn."
        page = _Product()
        page.feed(raw.decode(headers.get_content_charset() or "utf-8", errors="replace"))
        return page, None

    return _read(url, "text/html", parse, None, limit=MAX_PRODUCT_BYTES)[0]


def _image(source):
    def parse(raw, headers, complete):
        mime = headers.get_content_type()
        if not complete or mime not in IMAGE_MIMES or not matches_type(mime, raw):
            return None, "Ảnh OEM vượt giới hạn hoặc sai định dạng."
        name = source.get("fileName") or "oem-reference" + next(
            extension for extension, media in MIME_TYPES.items() if media == mime)
        return Attachment(name, mime, raw), None

    return _read(source.get("previewUrl", source["imageUrl"]), ",".join(sorted(IMAGE_MIMES)),
                 parse, None, limit=MAX_IMAGE_BYTES)[0]


def _links(page, origin, domain, model, variant):
    for raw, label in page.links.items():
        if asset := _url_asset(raw, origin, domain):
            path = unquote(urlsplit(asset).path)
            if is_step_link(asset) and not urlsplit(asset).query and (
                _exact(model, path) or _exact(model, label) or (variant and _exact(variant, path))
            ):
                yield "step", asset, label or model
            elif path.lower().endswith(".pdf") and "datasheet" in (label + " " + path).lower():
                kind = "document" if "material-safety" in path.lower() else "datasheet"
                yield kind, asset, label or model
            elif path.lower().endswith(".pdf") and (_exact(model, path) or _exact(model, label)):
                yield "drawing" if "cad" in path.lower() else "document", asset, label or model
    for raw, label in page.images.items():
        if asset := _url_asset(raw, origin, domain):
            path = unquote(urlsplit(asset).path)
            if _exact(model, path) or _exact(model, label) or (variant and _exact(variant, path)):
                yield "image", asset, label or model, _url(urljoin(origin, raw))


def resolve(model, domain, variant=None):
    """Use search for candidates and retrieve the manufacturer's actual pages."""
    query = f'"{model}" site:{domain}'
    evidence, warning = _web(query + " CAD datasheet")
    direct, direct_warning = _web(query)
    warning = warning or direct_warning
    evidence.extend(direct)
    candidate_urls = [entry["url"] for entry in evidence if _same_site(entry["url"], domain)]
    if variant:
        variants, fallback_warning = _web(f'{variant} CAD datasheet site:{domain}')
        candidate_urls = [entry["url"] for entry in variants if _same_site(entry["url"], domain)] + candidate_urls
        warning = warning or fallback_warning
    results = {}
    step = None
    image_candidates = {}
    identity = False
    for candidate in list(dict.fromkeys(candidate_urls))[:6]:
        if page := _page(candidate):
            found = list(_links(page, candidate, domain, model, variant))
            for kind, url, label, *preview_urls in found:
                if url in results:
                    continue
                entry = _record("manufacturer", label, url, kind=kind, model=model, productUrl=candidate)
                if kind == "image":
                    image_candidates[url] = entry | {"imageUrl": url, "previewUrl": preview_urls[0] or url}
                elif kind == "step":
                    results[url] = entry
                elif kind != "image":
                    with_evidence = _retrieve(entry, exact_term=model)
                    matched = (_exact(model, with_evidence.get("excerpt", "")) and
                               (not variant or _exact(variant, with_evidence.get("excerpt", ""))))
                    if matched:
                        identity = True
                    if matched or kind == "datasheet" and with_evidence["status"] == "retrieved":
                        results[url] = with_evidence
        else:
            entry = _record("manufacturer", f"{model} · Tài liệu đối chiếu", candidate, kind="document", model=model)
            if entry:
                retrieved = _retrieve(entry, exact_term=model)
                excerpt = retrieved.get("excerpt", "")
                if _exact(model, excerpt) and (not variant or _exact(variant, excerpt)):
                    identity = True
                    results[candidate] = retrieved
    models = [entry for entry in results.values() if entry["kind"] == "step"]
    exact = [entry for entry in models if _exact(model, unquote(urlsplit(entry["url"]).path))]
    if len(exact) == 1:
        step = exact[0]
    elif not exact and len(models) == 1 and identity:
        step = models[0]
    photo = None
    if step:
        product_url = step["productUrl"]
        results[product_url] = _record("manufacturer", f"{model} · Trang hãng", product_url,
                                       kind="product", model=model)
        for url, image in image_candidates.items():
            if image["productUrl"] != product_url:
                continue
            if not (_exact(model, unquote(url) + " " + image["title"]) or
                    variant and _exact(variant, unquote(step["url"]))):
                continue
            if photo := _image(image):
                results[url] = image | {"status": "retrieved", **photo.metadata()}
                break
    warnings = [warning] if warning else []
    if not step:
        warnings.append(f"Chưa xác định được đúng một tệp STEP của hãng cho {model}.")
    return {"sources": [entry for entry in results.values() if entry["kind"] != "step" or entry == step],
            "warnings": warnings, "step": step,
            "photo": photo.wire() if photo else None}
