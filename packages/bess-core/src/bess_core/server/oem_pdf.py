"""Read revision-bound OEM drawing data from the original attachments."""

from io import BytesIO

from pydantic import ValidationError
from pypdf import PdfReader, apply_configuration
from pypdf.errors import PdfReadError

from ..models import Cable, Connection, DesignError, Part, PartCad, Port, Route
from ..oem_bundle import Assembly, Cooling, Electrical, OemBundle


DISCIPLINES = {"assembly": "bản vẽ lắp", "electrical": "sơ đồ điện và PE", "cooling": "sơ đồ làm mát"}
REQUIRED = {"assembly": ("PART", "PORT"), "electrical": ("WIRE", "PE", "CABLE"), "cooling": ("COOLANT",)}
ROW_TYPES = {
    "assembly": REQUIRED["assembly"],
    "electrical": (*REQUIRED["electrical"], "ROUTE"),
    "cooling": REQUIRED["cooling"],
}
RECORD_TYPES = {"OEM"}.union(*ROW_TYPES.values())
DRAWING_MIMES = frozenset({"application/pdf", "image/jpeg", "image/png", "image/webp"})


def _text_pages(attachment, *, extraction_mode="plain"):
    with apply_configuration(
        maximum_declared_stream_length=1_000_000, zlib_maximum_output_length=2_000_000,
        brotli_maximum_output_length=2_000_000, lzw_maximum_output_length=2_000_000,
        jbig2_maximum_output_length=2_000_000, run_length_maximum_output_length=2_000_000,
        array_based_stream_maximum_output_length=2_000_000, stream_decoding_work_maximum_length=8_000_000,
        stream_parsing_work_maximum_count=50_000, xform_maximum_invocations_per_extraction=50,
        page_tree_maximum_entries=500, page_tree_maximum_page_entries=500, jbig2dec_binary=None,
    ):
        pdf = PdfReader(BytesIO(attachment.data), strict=True, xref_stream_maximum_entries=20_000)
        if pdf.is_encrypted or len(pdf.pages) > 60:
            raise ValueError("chỉ hỗ trợ PDF không mã hóa, tối đa 60 trang")
        text_budget = 1_500_000
        for number, page in enumerate(pdf.pages, 1):
            content = page.extract_text(extraction_mode=extraction_mode)
            text_budget -= len(content)
            if text_budget < 0:
                raise ValueError("vượt giới hạn văn bản của mỗi PDF")
            yield number, content


def _pipe_rows(content, *, raster=False):
    types = RECORD_TYPES | {"ROWS"} if raster else RECORD_TYPES
    for line in content.splitlines():
        kind, separator, values = line.partition("|")
        if kind.strip() in types:
            yield kind.strip(), [field.strip() for field in values.split("|")] if separator else []


def _records(attachment, *, cancelled=None, inspect_text=None):
    from .oem_scan import ocr_image, ocr_pdf_pages
    from .oem_visual import visual_records

    pages = dict(_text_pages(attachment)) if attachment.mime == "application/pdf" else {1: ""}
    if inspect_text:
        inspect_text(pages)
    indexed = {page: list(_pipe_rows(text)) for page, text in pages.items()}
    # shortcut: pages with selectable schedule records bypass OCR, mixed text and image schedules need a single verified source.
    to_read = [page for page, rows in indexed.items() if not rows]
    raster = {}
    if to_read:
        raster = (ocr_pdf_pages(attachment, to_read, cancelled=cancelled) if attachment.mime == "application/pdf"
                  else {1: ocr_image(attachment, cancelled=cancelled)})
        if inspect_text:
            inspect_text(raster)
        visual_pages = {}
        for page, text in raster.items():
            rows = list(_pipe_rows(text, raster=True))
            counts = [fields for kind, fields in rows if kind == "ROWS"]
            if rows:
                data_count = sum(kind not in {"OEM", "ROWS"} for kind, _ in rows)
                if len(counts) != 1 or len(counts[0]) != 1 or counts[0][0] != str(data_count):
                    raise ValueError(f"trang {page} chưa xác minh được đủ dòng bảng kê (ROWS, đọc được {data_count} dòng)")
                indexed[page] = [(kind, fields) for kind, fields in rows if kind != "ROWS"]
            else:
                visual_pages[page] = text
        for page, kind, fields in visual_records(visual_pages):
            indexed[page].append((kind, fields))
    if sum(map(len, indexed.values())) > 10_000:
        raise ValueError("vượt giới hạn số dòng của mỗi bản vẽ")
    return [(page, kind, fields) for page, rows in indexed.items() for kind, fields in rows], raster.keys()


def _point(value):
    return [float(axis) for axis in value.split(",")]


def _item(kind, fields):
    if kind == "PART":
        part, label, category, position, size, parent, cell_shape, cad = fields
        return Part(id=part, label=label, kind=category, position=_point(position), size=_point(size),
                    parentId=None if parent == "-" else parent, cellShape=None if cell_shape == "-" else cell_shape,
                    cad=None if cad == "-" else PartCad.model_validate_json(cad))
    if kind == "PORT":
        port, part, label, domain, polarity, position, required = fields
        return Port(id=port, partId=part, label=label, domain=domain, polarity=polarity,
                    position=_point(position), required={"true": True, "false": False}[required])
    if kind in {"WIRE", "COOLANT"}:
        connection, label, start, end, domain = fields
        return Connection(id=connection, label=label, fromPortId=start, toPortId=end, domain=domain)
    if kind == "ROUTE":
        route, connection, label, points = fields
        return Route(id=route, connectionId=connection, label=label,
                     points=[_point(point) for point in points.split(";")])
    if kind == "CABLE":
        resistivity, area, contact, current = map(float, fields)
        return Cable(resistivityOhmM=resistivity, areaM2=area, contactResistanceOhm=contact, currentA=current)
    (port,) = fields
    return port


def _document(attachment, records, raster_pages, model, revision):
    def locate(page, label):
        return {"page": page, "locator": label, **({"method": "ocr"} if page in raster_pages else {})}

    headers = [(page, fields) for page, kind, fields in records if kind == "OEM"]
    if not headers:
        raise ValueError("thiếu khung tên OEM đọc được ghi mã, revision phần cứng và số bản vẽ")
    page, header = next(((page, header) for page, header in headers if page in raster_pages), headers[0])
    if len(header) != 4 or any(other != header for _, other in headers) or not all(header):
        raise ValueError("khung tên OEM sai định dạng hoặc xung đột giữa các trang")
    discipline, sheet_model, sheet_revision, drawing = header
    if discipline not in DISCIPLINES:
        raise ValueError("khung tên OEM thiếu loại bản vẽ hợp lệ")
    if any(value.lower() in {"-", "?", "n/a", "unknown", "tbd", "none"} for value in (sheet_model, sheet_revision, drawing)):
        raise ValueError("khung tên OEM chưa xác minh mã, revision phần cứng hoặc số bản vẽ")
    if (model is not None and sheet_model != model) or (revision is not None and sheet_revision != revision):
        expected = " và ".join(value for value in (f"mã {model}" if model else None,
                                                   f"revision phần cứng {revision}" if revision else None) if value)
        raise ValueError(f"{DISCIPLINES[discipline]} xác nhận {sheet_model} / {sheet_revision}, không khớp {expected}")
    header_pages = {number for number, _ in headers}
    document = {"name": attachment.name, "sha256": attachment.metadata()["sha256"],
                "model": sheet_model, "hardwareRevision": sheet_revision, "drawingNumber": drawing,
                "locator": locate(page, "OEM")}
    rows = {kind: [] for kind in ROW_TYPES[discipline]}
    for number, kind, fields in records:
        if kind == "OEM":
            continue
        if number not in header_pages:
            raise ValueError(f"trang {number} có dữ liệu nhưng thiếu khung tên OEM của revision")
        if kind not in rows:
            raise ValueError(f"trang {number} có dòng {kind} trong sai loại bản vẽ")
        identifier = "CABLE" if kind == "CABLE" else fields[0][:120] if fields else ""
        locator = f"{kind} {identifier}".strip() if kind != "CABLE" else "CABLE"
        if not fields or not all(fields):
            raise ValueError(f"trang {number} thiếu giá trị cho dòng {locator}")
        try:
            item = _item(kind, fields)
        except (ValidationError, ValueError, KeyError) as exc:
            raise ValueError(f"trang {number} có dòng {locator} sai định dạng hoặc sai đơn vị") from exc
        rows[kind].append({"item": item, "evidence": locate(number, locator)})
    missing = [kind for kind in REQUIRED[discipline] if not rows[kind]]
    if missing:
        raise ValueError("thiếu dữ liệu " + ", ".join(missing))
    if discipline == "assembly":
        return discipline, Assembly.model_validate({"document": document, "parts": rows["PART"], "ports": rows["PORT"]})
    if discipline == "cooling":
        return discipline, Cooling.model_validate({"document": document, "links": rows["COOLANT"]})
    if len(rows["CABLE"]) != 1:
        raise ValueError("cần đúng một dòng thông số cáp CABLE")
    return discipline, Electrical.model_validate({"document": document, "wires": rows["WIRE"], "routes": rows["ROUTE"],
                                                  "protectiveEarthPorts": rows["PE"], "cable": rows["CABLE"][0]})


def read_pdf_sources(attachments, *, model: str | None, hardware_revision: str | None, cancelled=None) -> OemBundle:
    sections = {}
    problems = []
    for attachment in attachments:
        if attachment.mime not in DRAWING_MIMES:
            continue
        try:
            records, raster_pages = _records(attachment, cancelled=cancelled)
        except (PdfReadError, KeyError, IndexError, TypeError, OverflowError, RecursionError):
            problems.append(f"{attachment.name} · bản vẽ không đọc được hoặc vượt giới hạn")
            continue
        except ValueError as exc:
            problems.append(f"{attachment.name} · {exc}")
            continue
        try:
            discipline, source = _document(attachment, records, raster_pages, model, hardware_revision)
        except ValidationError:
            problems.append(f"{attachment.name} · dữ liệu vượt giới hạn hoặc sai định dạng Studio")
            continue
        except ValueError as exc:
            problems.append(f"{attachment.name} · {exc}")
            continue
        if discipline in sections:
            problems.append(f"{attachment.name} · trùng tài liệu cho {DISCIPLINES[discipline]}")
        else:
            sections[discipline] = source
    missing = [label for discipline, label in DISCIPLINES.items() if discipline not in sections]
    if missing:
        problems.append("thiếu " + ", ".join(missing))
    identities = {(section.document.model, section.document.hardware_revision) for section in sections.values()}
    if len(identities) > 1:
        found = ", ".join(f"{section.document.name} ({section.document.model} / {section.document.hardware_revision})"
                          for section in sections.values())
        problems.append("mã thiết bị hoặc revision phần cứng không đồng nhất giữa các bản vẽ: " + found)
    if hardware_revision is None and (missing or len(identities) != 1):
        problems.append("chưa xác minh được một revision phần cứng chung từ cả ba bản vẽ OEM")
    if problems:
        raise DesignError("oem_pdf_evidence", ". ".join(problems) + ".")
    model, hardware_revision = next(iter(identities))
    return OemBundle(model=model, hardwareRevision=hardware_revision, **sections)
