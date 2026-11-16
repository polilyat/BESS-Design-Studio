"""Turn OCR-confirmed drawing callouts into revision-bound OEM records."""

import json
import re
from decimal import Decimal


_TITLES = {
    "DRAWING TYPE": "type", "MODEL": "model", "DEVICE MODEL": "model", "EQUIPMENT MODEL": "model",
    "HARDWARE REVISION": "revision", "HARDWARE REV": "revision",
    "DRAWING NO": "drawing", "DRAWING NUMBER": "drawing",
    "TIPO DE PLANO": "type", "MODELO": "model", "MODELO DEL EQUIPO": "model",
    "REVISIÓN DE HARDWARE": "revision", "REVISION DE HARDWARE": "revision",
    "NÚMERO DE PLANO": "drawing", "NUMERO DE PLANO": "drawing",
}
_DISCIPLINES = {
    "assembly": {"assembly", "assembly drawing", "mechanical assembly", "plano de montaje", "plano de conjunto"},
    "electrical": {"electrical", "electrical schematic", "wiring diagram", "esquema eléctrico", "esquema electrico",
                   "diagrama eléctrico", "diagrama electrico", "diagrama de cableado"},
    "cooling": {"cooling", "cooling schematic", "cooling diagram", "cooling loop diagram",
                "esquema de refrigeración", "esquema de refrigeracion", "diagrama de refrigeración",
                "diagrama de refrigeracion", "diagrama de enfriamiento"},
}
_SHEET_ROWS = {"assembly": ("PART", "PORT"), "electrical": ("WIRE", "PE"), "cooling": ("COOLANT",)}
_OPTIONAL_ROWS = {"electrical": ("CABLE", "ROUTE")}
_KINDS = "PART|PORT|WIRE|PE|COOLANT|CABLE|ROUTE"
_CALLOUT = re.compile(rf"({_KINDS})(?:\s+(.*))?", re.IGNORECASE)
_COUNT = re.compile(rf"({_KINDS})\s+COUNT\s*[:=]\s*([0-9]{{1,4}})", re.IGNORECASE)
_TITLE = re.compile(r"([A-ZÓÚ][A-ZÓÚ ]{0,30})\.?\s*[:=]\s*(\S.*)", re.IGNORECASE)
_IDENTIFIER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._/+\-]{0,119}")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")


def _fields(text, keys):
    names = "|".join(re.escape(key) for key in keys)
    marker = re.compile(rf"(?<![^\s;])({names})\s*=\s*", re.IGNORECASE)
    hits = list(marker.finditer(text))
    if not hits or hits[0].start() != 0:
        raise ValueError("thiếu trường có nhãn")
    values = {}
    for index, match in enumerate(hits):
        key = match[1].upper()
        stop = hits[index + 1].start() if index + 1 < len(hits) else len(text)
        value = text[match.end():stop].strip().removesuffix(";").strip()
        if key in values or not value or "=" in value or "|" in value:
            raise ValueError(f"trường {key} lặp lại hoặc không đọc được")
        values[key] = value
    return values


def _identifier(value):
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError("mã nhận dạng không đọc được")
    return value


def _number(value):
    if len(value) > 32 or not _NUMBER.fullmatch(value):
        raise ValueError("trị số không đọc được")
    return value


def _point(text, unit):
    axes = [_number(value.strip()) for value in text.split(",")]
    if len(axes) != 3:
        raise ValueError("thiếu tọa độ X, Y hoặc Z")
    if unit == "MM":
        axes = [str(Decimal(axis).scaleb(-3)) for axis in axes]
    return ",".join(axes)


def _coordinates(fields, name, *, route=False):
    units = [unit for unit in ("M", "MM") if f"{name} {unit}" in fields]
    if len(units) != 1:
        raise ValueError(f"cần đúng một trường {name} với đơn vị M hoặc MM")
    (unit,) = units
    text = fields[f"{name} {unit}"]
    return ";".join(_point(point, unit) for point in text.split(";")) if route else _point(text, unit)


def _record(kind, content, drawing):
    if kind == "PE":
        return [_identifier(content)]
    if kind == "CABLE":
        keys = ("RESISTIVITY", "AREA", "CONTACT", "CURRENT")
        fields = _fields(content, keys)
        return [_number(fields[key]) for key in keys]
    identifier, _, tail = content.partition(" ")
    identifier = _identifier(identifier)
    options = {
        "PART": ("TYPE", "CENTER M", "CENTER MM", "SIZE M", "SIZE MM", "SHAPE", "MATERIAL", "PARENT"),
        "PORT": ("PART", "DOMAIN", "ROLE", "POSITION M", "POSITION MM", "REQUIRED"),
        "WIRE": ("FROM", "TO", "DOMAIN"), "COOLANT": ("FROM", "TO"),
        "ROUTE": ("WIRE", "POINTS M", "POINTS MM"),
    }
    fields = _fields(tail.lstrip(), (*options[kind], "LABEL"))
    label = fields.get("LABEL", identifier)
    if kind == "PART":
        center = _coordinates(fields, "CENTER")
        size = _coordinates(fields, "SIZE")
        shape = fields["SHAPE"].lower()
        if shape == "none" and "MATERIAL" not in fields:
            cad = "-"
        elif shape in {"box", "cylinder"}:
            cad = json.dumps({"material": fields["MATERIAL"], "source": drawing,
                              "base": {"shape": shape, "offset": [0, 0, 0], "size": list(map(float, size.split(",")))}})
        else:
            raise ValueError("cần hình dạng BOX hoặc CYLINDER xác nhận từ bản vẽ, hoặc NONE cho nhóm phi vật lý")
        parent = _identifier(fields["PARENT"]) if "PARENT" in fields else "-"
        return [identifier, label, _identifier(fields["TYPE"]).lower(), center, size, parent, "-", cad]
    if kind == "PORT":
        required = {"YES": "true", "NO": "false", "TRUE": "true", "FALSE": "false"}
        return [identifier, _identifier(fields["PART"]), label, _identifier(fields["DOMAIN"]).lower(),
                _identifier(fields["ROLE"]).lower(), _coordinates(fields, "POSITION"), required[fields["REQUIRED"].upper()]]
    if kind == "ROUTE":
        return [identifier, _identifier(fields["WIRE"]), label, _coordinates(fields, "POINTS", route=True)]
    domain = "coolant" if kind == "COOLANT" else _identifier(fields["DOMAIN"]).lower()
    return [identifier, label, _identifier(fields["FROM"]), _identifier(fields["TO"]), domain]


def _sheet(text):
    titles = {}
    counts = {}
    callouts = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if count := _COUNT.fullmatch(line):
            kind = count[1].upper()
            if kind in counts:
                raise ValueError(f"tổng số {kind} bị lặp")
            counts[kind] = int(count[2])
        elif (title := _TITLE.fullmatch(line)) and (field := _TITLES.get(title[1].strip().upper())):
            if field in titles:
                raise ValueError(f"khung tên có nhiều giá trị cho {title[1]}")
            titles[field] = title[2]
        elif callout := _CALLOUT.fullmatch(line):
            callouts.append((callout[1].upper(), callout[2] or ""))
    if not {"type", "model", "revision", "drawing"} <= titles.keys():
        raise ValueError("chưa xác minh được khung tên từ ảnh gồm loại bản vẽ, MODEL, HARDWARE REVISION và DRAWING NO")
    discipline = next((key for key, labels in _DISCIPLINES.items() if titles["type"].lower() in labels), None)
    if discipline is None:
        raise ValueError("loại bản vẽ không khớp bản lắp, sơ đồ điện hoặc sơ đồ làm mát")
    required = _SHEET_ROWS[discipline]
    allowed = set(required + _OPTIONAL_ROWS.get(discipline, ()))
    expected = set(required)
    if "ROUTE" in counts or any(kind == "ROUTE" for kind, _ in callouts):
        expected.add("ROUTE")
    if "CABLE" in counts:
        expected.add("CABLE")
    if any(kind not in allowed for kind, _ in callouts) or not counts.keys() <= (expected & allowed):
        raise ValueError("loại chú dẫn không khớp bộ môn hoặc có tổng số không hợp lệ")
    for kind in sorted(expected):
        actual = sum(record == kind for record, _ in callouts)
        if counts.get(kind) != actual:
            raise ValueError(f"chưa xác minh đủ chú dẫn {kind} ({actual} đọc được, tổng trên bản vẽ {counts.get(kind, 'thiếu')})")
    return discipline, titles, callouts


def visual_records(pages: dict[int, str]) -> list[tuple[int, str, list[str]]]:
    """Extract explicit callouts corroborated by OCR. Identity and rows are verified per page."""
    # shortcut: explicit callouts only, trace graphical lines when junctions and endpoints can be independently verified.
    records = []
    for page, text in sorted(pages.items()):
        try:
            discipline, titles, callouts = _sheet(text)
        except ValueError as exc:
            raise ValueError(f"trang {page} · {exc}") from exc
        records.append((page, "OEM", [discipline, titles["model"], titles["revision"], titles["drawing"]]))
        for kind, content in callouts:
            try:
                fields = _record(kind, content, titles["drawing"])
            except KeyError as exc:
                raise ValueError(f"trang {page} · chú dẫn {kind} thiếu trường hoặc giá trị hợp lệ {exc}") from exc
            except ValueError as exc:
                identifier = content.split(maxsplit=1)[0][:120] if content and kind != "CABLE" else ""
                raise ValueError(f"trang {page} · chú dẫn {kind} {identifier} · {exc}") from exc
            records.append((page, kind, fields))
    return records
