"""Read revision and mapping evidence from raster drawing pages."""

import csv
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from io import StringIO
from os import environ
from shutil import which
from sys import platform
from tempfile import TemporaryFile
from time import monotonic

from ..chat_media import Attachment


MAX_SCAN_PAGES = 16
MAX_SCAN_BYTES = 20 * 1024 * 1024
MAX_SCAN_PIXELS = 28_000_000
MAX_RASTER_SIDE = 4000
MIN_WORD_CONFIDENCE = 80
SCAN_TIMEOUT_S = 90
OCR_LANGUAGES = "eng+spa"
_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_COORDINATES = re.compile(rf"{_NUMBER}(?:[,;]{_NUMBER})*[,;]?")
_CRITICAL_LINE = re.compile(
    r"^(?:(?:OEM|ROWS)\s*\||(?:DRAWING (?:TYPE|NO\.?|NUMBER)|(?:(?:DEVICE|EQUIPMENT) )?MODEL"
    r"|HARDWARE REV(?:ISION)?|TIPO DE PLANO|MODELO(?: DEL EQUIPO)?|REVISI[ÓO]N DE HARDWARE"
    r"|N[ÚU]MERO DE PLANO|(?:PART|PORT|WIRE|PE|CABLE|COOLANT|ROUTE) COUNT)\s*[:=])",
    re.IGNORECASE,
)
_DATA_LINE = re.compile(
    r"^(?:(?:PART|PORT|WIRE|PE|CABLE|COOLANT|ROUTE)\s*\|"
    r"|(?:PART|PORT|WIRE|COOLANT|ROUTE)\s+\S+.*=|PE\s+\S+$|CABLE\s+\w+\s*=)",
    re.IGNORECASE,
)


class OcrUnavailable(ValueError):
    pass


def _run(command, data, deadline, cancelled):
    if not which(command[0]):
        raise OcrUnavailable(f"Máy chủ chưa có công cụ đọc bản scan ({command[0]}).")
    invocation = ["prlimit", "--as=402653184", "--", *command] if platform.startswith("linux") else command
    try:
        # A pipe can stall here: retrying communicate() without input stops feeding a tool that has not read it all.
        with TemporaryFile() as source:
            source.write(data)
            source.seek(0)
            proc = subprocess.Popen(invocation, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env=environ | {"OMP_THREAD_LIMIT": "1"})
        with proc:
            try:
                while True:
                    remaining = deadline - monotonic()
                    if cancelled and cancelled():
                        raise InterruptedError("Lượt nhập OEM đã dừng.")
                    if remaining <= 0:
                        raise ValueError("Hết thời gian nhận dạng bản scan.")
                    try:
                        output, _ = proc.communicate(timeout=min(0.25, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode != 0:
                raise ValueError(f"Công cụ {command[0]} không đọc được bản scan.")
            return output
    except FileNotFoundError as exc:
        raise OcrUnavailable(f"Máy chủ chưa có công cụ đọc bản scan ({invocation[0]}).") from exc


def _image_size(data, mime):
    if mime == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if mime == "image/webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP" and len(data) >= 30:
        if data[12:16] == b"VP8X" and data[20] & 2 == 0:
            return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
        if data[12:16] == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
            return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
        if data[12:16] == b"VP8L" and data[20] == 0x2F:
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if mime == "image/jpeg" and data.startswith(b"\xff\xd8"):
        offset = 2
        while offset + 3 < len(data) and data[offset] == 0xFF:
            offset += 1
            while offset < len(data) and data[offset] == 0xFF:
                offset += 1
            if offset + 3 >= len(data):
                break
            marker = data[offset]
            length = int.from_bytes(data[offset + 1:offset + 3], "big")
            if marker in (0xD9, 0xDA) or length < 2 or offset + 1 + length > len(data):
                break
            if 0xC0 <= marker <= 0xCF and marker not in {0xC4, 0xC8, 0xCC} and length >= 8:
                return int.from_bytes(data[offset + 6:offset + 8], "big"), int.from_bytes(data[offset + 4:offset + 6], "big")
            offset += length + 1
    raise ValueError("Không đọc được kích thước ảnh bản vẽ PNG, JPEG hoặc WebP tĩnh.")


def _lines(output):
    words = defaultdict(list)
    for row in csv.DictReader(StringIO(output.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"]:
            key = tuple(int(row[field]) for field in ("block_num", "par_num", "line_num"))
            words[key].append((int(row["left"]), int(row["top"]), row["text"], float(row["conf"])))
    lines = []
    for line in words.values():
        ordered = sorted(line)
        value = " ".join(word[2] for word in ordered)
        value = re.sub(r"\s*([|=,:;])\s*", r"\1", value)
        # OCR word confidence underweights numeric punctuation; both complete readings must still agree.
        scores = [confidence for _, _, token, confidence in ordered if any(ch.isalnum() for ch in token)
                  and (not _DATA_LINE.match(value) or not _COORDINATES.fullmatch(token))]
        confident = bool(scores) and min(scores) >= MIN_WORD_CONFIDENCE
        lines.append((min(word[1] for word in line), ordered[0][0], value, confident))
    return [(value, confident) for _, _, value, confident in sorted(lines)]


def _agree(first, second):
    def drawing(value):
        return _CRITICAL_LINE.match(value) or _DATA_LINE.match(value)

    def evidence(lines):
        return Counter(value for value, _ in lines if drawing(value))

    if evidence(first) != evidence(second) or any(not confident for value, confident in (*first, *second) if drawing(value)):
        raise ValueError("Hai lượt OCR chưa xác minh được cùng mã, revision hoặc dòng ánh xạ. Cần bản scan rõ hơn.")
    confirmed = Counter(value for value, confident in second if confident)
    result = []
    for value, confident in first:
        if confident and confirmed[value]:
            result.append(value)
            confirmed[value] -= 1
    return "\n".join(result)


def _ocr(image, deadline, cancelled):
    readings = [_run(["tesseract", "stdin", "stdout", "-l", OCR_LANGUAGES, "--oem", "1", "--psm", str(mode),
                      "-c", "load_system_dawg=0", "-c", "load_freq_dawg=0", "tsv"],
                     image, min(deadline, monotonic() + 25), cancelled) for mode in (3, 6)]
    try:
        return _agree(*(_lines(output) for output in readings))
    except (KeyError, TypeError, UnicodeError) as exc:
        raise ValueError("Không đọc được bằng chứng chữ từ OCR.") from exc


def ocr_pdf_pages(attachment: Attachment, pages: Sequence[int], *,
                  cancelled: Callable[[], bool] | None = None) -> dict[int, str]:
    """Rasterize the exact attached PDF, read selected 1-based pages and preserve their numbers."""
    if not pages:
        return {}
    if len(pages) > MAX_SCAN_PAGES or any(not 1 <= page <= 60 for page in pages):
        raise ValueError(f"Chỉ nhận dạng tối đa {MAX_SCAN_PAGES} trang scan trong một PDF.")
    if len(attachment.data) > MAX_SCAN_BYTES or not attachment.data.startswith(b"%PDF-"):
        raise ValueError("Tệp PDF sai định dạng hoặc vượt giới hạn bản scan.")
    deadline = monotonic() + SCAN_TIMEOUT_S
    result = {}
    for page in pages:
        try:
            image = _run(["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile", "-scale-to", str(MAX_RASTER_SIDE),
                          "-cropbox", "-hide-annotations", "-gray", "-png", "-"],
                         attachment.data, min(deadline, monotonic() + 10), cancelled)
            if not image.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Không kết xuất được ảnh gốc của trang.")
            result[page] = _ocr(image, deadline, cancelled)
        except ValueError as exc:
            raise type(exc)(f"Trang {page} · {exc}") from exc
    return result


def ocr_image(attachment: Attachment, *, cancelled: Callable[[], bool] | None = None) -> str:
    """Read a standalone PNG, JPEG or WebP drawing as a single page."""
    if len(attachment.data) > MAX_SCAN_BYTES:
        raise ValueError("Tệp ảnh vượt giới hạn bản scan.")
    width, height = _image_size(attachment.data, attachment.mime)
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= MAX_SCAN_PIXELS):
        raise ValueError("Số điểm ảnh bản scan vượt giới hạn nhận dạng.")
    return _ocr(attachment.data, monotonic() + SCAN_TIMEOUT_S, cancelled)
