"""Bind cabinet geometry facts to quotations from retrieved documents."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from math import isclose
import re
from typing import Annotated, Literal
from unicodedata import normalize
from urllib.parse import urlsplit

from pydantic import Field, FiniteFloat
from pypdf.errors import PdfReadError

from ..chat_links import _excerpt, _read
from ..chat_media import Attachment, MAX_FILE_BYTES, matches_type
from ..models import DesignError, Identifier, Model
from .cabinet_media import IMAGE_SUFFIXES, MAX_BYTES, MAX_REFERENCES, image_usable, pdf_images, visual_records
from .concept_sources import _url
from .oem_pdf import _text_pages


Size = Annotated[list[Annotated[FiniteFloat, Field(gt=0, le=100)]], Field(min_length=3, max_length=3)]
Equipment = Literal["pcs", "bms", "cooling"]
ProofField = Literal["model", "cabinetSizeM", "packSizeM", "packCount", "pcs", "bms", "cooling",
                     "packEnergyKwh", "systemEnergyKwh", "ratedPowerKw"]
MAX_SOURCES = 4
PAGE_CHARS = 10_000
SOURCE_CHARS = 26_000
MEDIA = "text/html,text/plain,application/pdf,application/octet-stream"
READ_ERRORS = (PdfReadError, KeyError, IndexError, TypeError, ValueError, OverflowError, RecursionError)


class Quote(Model):
    page: Annotated[int, Field(ge=1, le=60)]
    quote: Annotated[str, Field(min_length=1, max_length=2400)]
    source_id: Identifier | None = None


class CabinetEvidenceClaim(Model):
    source_id: Identifier
    model: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._/-]*$")]
    cabinet_size_m: Size
    pack_size_m: Size
    pack_count: Annotated[int, Field(ge=1, le=32)]
    equipment_sizes_m: dict[Equipment, Size] = Field(default_factory=dict)
    pack_energy_kwh: Annotated[FiniteFloat, Field(gt=0, le=100_000)] | None = None
    system_energy_kwh: Annotated[FiniteFloat, Field(gt=0, le=1_000_000)] | None = None
    rated_power_kw: Annotated[FiniteFloat, Field(gt=0, le=1_000_000)] | None = None
    proof: dict[ProofField, Quote] = Field(max_length=10)


def _normalized(value):
    return " ".join(normalize("NFKC", value).replace("\u2212", "-").split())


def _pages(attachment):
    tables = {}
    if attachment.mime == "application/pdf":
        candidates = [(number, _normalized(text)[:PAGE_CHARS]) for number, text in _text_pages(attachment)]
        for number, text in _text_pages(attachment, extraction_mode="layout"):
            if any(DIMENSION_LINE.search(row) for row in text.splitlines()):
                tables[number] = _normalized(text)[:PAGE_CHARS]
        candidates.sort(key=lambda item: (item[0] > 2, -len(PAGE_TERMS.findall(item[1]))))
    elif attachment.mime in {"text/plain", "text/markdown", "text/csv"}:
        candidates = [(1, _normalized(attachment.data.decode("utf-8-sig"))[:PAGE_CHARS])]
    else:
        return []
    budget = SOURCE_CHARS
    pages = []
    for page, text in candidates:
        if text:
            table = tables.get(page)
            row = {"page": page, "text": text[:budget]}
            budget -= len(row["text"])
            if table and table != text and len(table) <= budget:
                row["tableText"] = table
                budget -= len(table)
            pages.append(row)
            if budget <= 0:
                break
    return sorted(pages, key=lambda page: page["page"])


PAGE_TERMS = re.compile(r"dimension|pack|dimensionnement|cabinet|rated energy|rated power", re.I)


def _remote(url, *, include_visual=False):
    def parse(raw, headers, complete):
        if not complete:
            return None, "Tài liệu vượt giới hạn tải."
        mime = headers.get_content_type()
        images = []
        if mime in {"text/html", "text/plain"}:
            text, detail = _excerpt(raw, headers, complete)
            pages = [{"page": 1, "text": _normalized(text)}] if text else []
        elif matches_type("application/pdf", raw):
            pages, images = _source_content(Attachment("Tài liệu OEM.pdf", "application/pdf", raw), include_visual)
            detail = "PDF thiếu lớp văn bản có thể kiểm tra."
        elif include_visual and image_usable(mime, raw):
            pages, images, detail = [], [(1, mime, raw)], ""
        else:
            return None, "Nguồn không trả tài liệu đọc được."
        if not pages and not images:
            return None, detail
        return {"sha256": sha256(raw).hexdigest(), "pages": pages, **({"_images": images} if images else {})}, ""

    try:
        media = MEDIA + "," + ",".join(IMAGE_SUFFIXES) if include_visual else MEDIA
        return _read(url, media, parse, None, limit=MAX_FILE_BYTES)[0]
    except READ_ERRORS:
        return None


def _source_content(attachment, include_visual):
    try:
        pages = _pages(attachment)
    except READ_ERRORS:
        pages = []
    if include_visual:
        if attachment.mime == "application/pdf" and matches_type(attachment.mime, attachment.data):
            return pages, pdf_images(attachment.data)
        if image_usable(attachment.mime, attachment.data):
            return pages, [(1, attachment.mime, attachment.data)]
    return pages, []


def collect_evidence(sources, urls, attachments=(), *, include_visual=False):
    """Read original bytes from supplied inputs and the resolved manufacturer search."""
    supplied = dict.fromkeys(url for value in urls if (url := _url(value)))
    candidates = {url: ("specified-url", urlsplit(url).netloc) for url in supplied}
    for row in sources:
        if row.get("provider") != "manufacturer" or not row.get("model") or row.get("kind") not in {
            "document", "datasheet", "drawing", "product",
        }:
            continue
        if url := _url(row.get("url")):
            candidates.setdefault(url, ("manufacturer", row.get("title") or urlsplit(url).netloc))

    records = []
    for attachment in attachments[:MAX_SOURCES]:
        if len(attachment.data) > MAX_FILE_BYTES:
            continue
        pages, images = _source_content(attachment, include_visual)
        if pages or images:
            digest = sha256(attachment.data).hexdigest()
            records.append({"id": "document-" + digest[:24], "name": attachment.name, "sha256": digest,
                            "origin": "attachment", "pages": pages, **({"_images": images} if images else {})})
    selected = list(candidates)[:MAX_SOURCES - len(records)]
    if selected:
        load = partial(_remote, include_visual=True) if include_visual else _remote
        with ThreadPoolExecutor(max_workers=len(selected)) as pool:
            for url, data in zip(selected, pool.map(load, selected)):
                if not data:
                    continue
                origin, name = candidates[url]
                identity = sha256(url.encode()).hexdigest()[:24]
                records.append({"id": "document-" + identity, "name": name, "url": url, "origin": origin, **data})
    if include_visual:
        remaining = MAX_BYTES
        count = 0
        for record in sorted(records, key=lambda item: bool(item["pages"])):
            selected_images = []
            for image in record.pop("_images", []):
                if count < MAX_REFERENCES and len(image[2]) <= remaining:
                    selected_images.append(image)
                    count += 1
                    remaining -= len(image[2])
            if selected_images:
                record["visuals"] = list(visual_records(record["id"], selected_images))
    return records


NUMBER = r"\d+(?:[.,]\d+)?"
AXIS = r"[WHDL]"
X = r"\s*[x×*]\s*"
UNIT = r"(?<![a-z])m(?:m)?(?![\w²³])"
TUPLE = re.compile(rf"(?<!\w)({NUMBER}){X}({NUMBER}){X}({NUMBER})(?![\d.,])", re.I)
ORDER = re.compile(rf"\b({AXIS}){X}({AXIS}){X}({AXIS})\b", re.I)
DIMENSION_LINE = re.compile(rf"\bdimensions?[^\r\n]*(?:{NUMBER}{X}{NUMBER}{X}{NUMBER})", re.I)
LABELED = (
    re.compile(rf"\b({AXIS})\s*[:=]?\s*({NUMBER})\s*({UNIT})", re.I),
    re.compile(rf"\b({NUMBER})\s*({UNIT})?\s*\(({AXIS})\)", re.I),
)
ROLES = {
    "cabinetSizeM": re.compile(r"\b(?:cabinet|enclosure|rack|physical specifications|fully equipped|system\s+(?:item|dimensions?))\b", re.I),
    "packSizeM": re.compile(r"\b(?:battery\s+(?:module|block|box)|pack(?:\s+parameters)?|module\s+[A-Z][A-Z0-9-]*\d[A-Z0-9-]*)\b", re.I),
    "pcs": re.compile(r"\b(?:pcs|power conversion system|inverter)\b", re.I),
    "bms": re.compile(r"\b(?:bms|battery management system)\b", re.I),
    "cooling": re.compile(r"\b(?:chiller|hvac|cooling\s+(?:unit|module|system))\b", re.I),
}
WORDS = {word: value for value, word in enumerate(("one", "two", "three", "four", "five", "six", "seven", "eight",
                                                   "nine", "ten"), 1)}
COUNT = rf"(?:\d{{1,2}}|{'|'.join(WORDS)})"
PACK = r"(?:lfp\s+)?(?:battery\s+)?(?:packs?|modules?|boxes)"
PACK_COUNT = re.compile(rf"\b(?:(?:number|count)\s+of\s+{PACK}|{PACK}\s+(?:quantity|count))"
                        rf"\s*(?:[:=|]\s*)?({COUNT})\b(?!\s*[.,]\s*\d)", re.I)
PACK_MULTIPLE = re.compile(rf"\b{PACK}\s*[×x]\s*({COUNT})\b|(?<![\w.,])({COUNT})\s*(?:[×x]\s*)?{PACK}\b", re.I)
UP_TO = re.compile(rf"\b(?:up to|max(?:imum)?\.?\s+(?:of\s+)?)\s*{COUNT}\s+{PACK}\b", re.I)
BEFORE_MAX = re.compile(r"\b(?:up to|max(?:imum)?\.?(?:\s+of)?)\s*$", re.I)
EACH = re.compile(rf"\b({NUMBER})\s*kwh\s+(?:each|per\s+{PACK})\b", re.I)
ENERGY = re.compile(rf"\b(?:(?:rated|nominal|total|usable|pack|module|system|battery)\s+)*(?:energy(?:\s+capacity)?|capacity)"
                    rf"\s*(?:\[\s*(kwh)\s*\])?\s*(?:of\s+)?[:=|]?\s*({NUMBER})\s*(kwh)?\b", re.I)
POWER = re.compile(rf"\b(?:rated|nominal|pcs)(?:\s+ac)?(?:\s+output)?\s+power"
                   rf"\s*(?:\[\s*(kw)\s*\])?\s*[:=|]?\s*({NUMBER})\s*(kw)?\b", re.I)
SYSTEM_CONFIGURATION = re.compile(r"\b(?:configuration|battery packing method)\s*(?:[:=|]\s*)?(\d+P\d+S)\b", re.I)
CELL_MODEL = re.compile(r"\b(?:cell model|battery type)\s*(?:[:=|]\s*)?([A-Z][A-Z0-9._-]*\d[A-Z0-9._-]*)\b", re.I)


def _number(text):
    return float(text.replace(",", "."))


def _size(values, unit, order):
    axes = dict(zip(order.upper().replace("L", "D"), map(_number, values)))
    if set(axes) == {"W", "H", "D"}:
        factor = .001 if unit.lower() == "mm" else 1
        return tuple(axes[axis] * factor for axis in "WHD")


def _dimensions(quote):
    values = set()
    dimensions = list(TUPLE.finditer(quote))
    for index, match in enumerate(dimensions):
        start = dimensions[index - 1].end() if index else 0
        end = dimensions[index + 1].start() if index + 1 < len(dimensions) else len(quote)
        before = quote[max(start, match.start() - 48):match.start()]
        after = quote[match.end():min(end, match.end() + 36)]
        order = next(iter(ORDER.finditer(before)), None) or ORDER.search(after)
        unit = re.match(rf"\s*\[?\s*({UNIT})\b", after, re.I) or re.search(rf"[\[(]\s*({UNIT})\s*[\])]\s*[:=|]?\s*$", before, re.I)
        if order and unit and (size := _size(match.groups(), unit[1], "".join(order.groups()))):
            values.add(size)
    for index, pattern in enumerate(LABELED):
        matches = [match.groups() for match in pattern.finditer(quote)]
        if len(matches) != 3:
            continue
        pairs = matches if index == 0 else [(axis, value, unit) for value, unit, axis in matches]
        axes, numbers, units = zip(*pairs)
        declared = {unit.casefold() for unit in units if unit}
        if len(declared) == 1 and (size := _size(numbers, next(iter(declared)), "".join(axes))):
            values.add(size)
    return values


def _component_row(field, quote):
    triples = list(TUPLE.finditer(quote))
    if len(triples) <= 1:
        return quote
    rows = []
    for index, triple in enumerate(triples):
        start = max(0, triple.start() - 84, triples[index - 1].end() if index else 0)
        end = min(len(quote), triple.end() + 58, triples[index + 1].start() if index + 1 < len(triples) else len(quote))
        row = quote[start:end].strip()
        if ROLES[field].search(row) and len(_dimensions(row)) == 1:
            rows.append(row)
    return rows[0] if len(rows) == 1 else quote


def _unique_number(matches, value):
    return len(matches) == 1 and isclose(next(iter(matches)), value, rel_tol=0, abs_tol=1e-9)


def _agrees(field, claim, quote, before, after):
    if field == "model":
        return bool(re.search(r"(?<![\w.-])" + re.escape(claim.model) + r"(?![\w.-])", quote, re.I))
    if field == "packCount":
        if BEFORE_MAX.search(before) or PACK_COUNT.fullmatch(quote) and re.match(r"\s+\d+\b", after):
            return False
        tokens = {match[1].lower() for match in PACK_COUNT.finditer(quote)}
        tokens |= {(match[1] or match[2]).lower() for match in PACK_MULTIPLE.finditer(quote)}
        if {int(token) if token.isdigit() else WORDS[token] for token in tokens} != {claim.pack_count}:
            return False
        if UP_TO.search(quote):
            each = EACH.findall(quote)
            totals = {_number(match[2]) for match in ENERGY.finditer(quote) if match[1] or match[3]}
            return len(each) == 1 and _unique_number(totals, _number(each[0]) * claim.pack_count)
        return True
    if field in {"packEnergyKwh", "systemEnergyKwh", "ratedPowerKw"}:
        pattern = POWER if field == "ratedPowerKw" else ENERGY
        target = {"packEnergyKwh": claim.pack_energy_kwh, "systemEnergyKwh": claim.system_energy_kwh,
                  "ratedPowerKw": claim.rated_power_kw}[field]
        if field == "packEnergyKwh" and not ROLES["packSizeM"].search(quote):
            return False
        return _unique_number({_number(match[2]) for match in pattern.finditer(quote) if match[1] or match[3]}, target)
    expected = {"cabinetSizeM": claim.cabinet_size_m, "packSizeM": claim.pack_size_m, **claim.equipment_sizes_m}[field]
    found = _dimensions(quote)
    if len(found) != 1 or not all(isclose(a, b, rel_tol=0, abs_tol=1e-9) for a, b in zip(next(iter(found)), expected)):
        return False
    if field == "cabinetSizeM" and re.search(r"(?<![\w.-])" + re.escape(claim.model) + r"(?![\w.-])", quote, re.I):
        return True
    return bool(ROLES[field].search(quote))


def _quote_location(record, item):
    quote = _normalized(item.quote) if item else ""
    for row in record["pages"]:
        if not item or row["page"] != item.page:
            continue
        for key in ("tableText", "text"):
            page = _normalized(row.get(key, ""))
            if quote and (match := re.search(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", page)):
                return quote, page, match
    return quote, "", None


def _same_system(claim, specification, identity, model_item):
    if identity.get("origin") not in {"specified-url", "manufacturer"} or not _url(identity.get("url")):
        return False
    cabinet_item = claim.proof.get("cabinetSizeM")
    _, spec_page, spec_match = _quote_location(specification, cabinet_item)
    _, identity_page, identity_match = _quote_location(identity, model_item)
    if not (spec_match and identity_match):
        return False
    spec_section = spec_page[spec_match.start():spec_match.end() + 240]
    identity_section = identity_page[max(0, identity_match.start() - 80):identity_match.end() + 450]
    spec_configs = {item.upper() for item in SYSTEM_CONFIGURATION.findall(spec_section)}
    identity_configs = {item.upper() for item in SYSTEM_CONFIGURATION.findall(identity_section)}
    if len(spec_configs & identity_configs) != 1:
        return False
    spec_cells = {item.upper() for item in CELL_MODEL.findall(spec_page)}
    identity_cells = {item.upper() for item in CELL_MODEL.findall(identity_section)}
    if len(spec_cells) != 1 or spec_cells != identity_cells:
        return False
    expected = sorted(claim.cabinet_size_m)
    # Product pages can omit the axis order. Only the dimensioned drawing supplies the XYZ mapping.
    for match in TUPLE.finditer(identity_section):
        if not (unit := re.match(rf"\s*({UNIT})\b", identity_section[match.end():], re.I)):
            continue
        scale = .001 if unit[1].lower() == "mm" else 1
        if all(isclose(a, b * scale, rel_tol=0, abs_tol=1e-9)
               for a, b in zip(expected, sorted(map(_number, match.groups())))):
            return True
    return False


def verify_evidence(claim, records):
    """Check the quoted facts against the dimensioned source and its product identity."""
    indexed = {candidate["id"]: candidate for candidate in records}
    record = indexed.get(claim.source_id)
    if record is None:
        raise DesignError("cabinet_evidence_source", "Chưa tìm thấy tài liệu gốc có thể đọc cho cấu hình tủ.")
    required = {"model", "cabinetSizeM", "packSizeM", "packCount", *claim.equipment_sizes_m}
    for alias, value in (("packEnergyKwh", claim.pack_energy_kwh), ("systemEnergyKwh", claim.system_energy_kwh),
                         ("ratedPowerKw", claim.rated_power_kw)):
        if value is not None:
            required.add(alias)
    model_item = claim.proof.get("model")
    linked_identity = model_item and model_item.source_id not in (None, claim.source_id)
    identity = indexed.get(model_item.source_id) if linked_identity else record
    if linked_identity and (not identity or not _same_system(claim, record, identity, model_item)):
        raise DesignError("cabinet_evidence_identity", "Nguồn ghi mã tủ và tài liệu kích thước chưa khớp cấu hình hệ và bao ngoài.")
    model = re.compile(r"(?<![\w.-])" + re.escape(claim.model) + r"(?![\w.-])", re.I)
    proof = {}
    for field in sorted(required):
        item = claim.proof.get(field)
        source = identity if field == "model" else record
        quote, page, located = _quote_location(source, item)
        if located and field in ROLES:
            if not ROLES[field].search(quote):
                suffix = re.match(r"\s+(?:net\.?\s+)?(?:weight|mass)\s*\([^)]{1,48}\)", page[located.end():], re.I)
                if suffix and ROLES[field].search(suffix[0]):
                    quote += suffix[0]
            quote = _component_row(field, quote)
        if (not located or item.source_id not in (None, source["id"])
                or (field == "model" or not linked_identity) and not model.search(page) or not _agrees(
            field, claim, quote, page[max(0, located.start() - 32):located.start()], page[located.end():located.end() + 24],
        )):
            raise DesignError("cabinet_evidence_field", f"Chưa xác minh được {field} bằng trích dẫn đúng trang, giá trị và đơn vị.")
        proof[field] = {"page": item.page, "quote": quote}
        if item.source_id is not None:
            proof[field]["sourceId"] = source["id"]
    return {key: record[key] for key in ("name", "url", "sha256", "origin") if key in record} | {
        "model": claim.model, "page": proof["cabinetSizeM"]["page"], "proof": proof,
        **({"modelSource": {key: identity[key] for key in ("id", "name", "url", "sha256")}} if linked_identity else {}),
    }
