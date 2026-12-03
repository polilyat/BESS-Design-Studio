import sys
from time import monotonic

import pytest

from bess_core.chat_media import Attachment
from bess_core.server.oem_scan import _agree, _lines, _run, ocr_image, ocr_pdf_pages


def test_ocr_evidence_keeps_order_and_requires_agreement():
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    words = "5\t1\t1\t1\t1\t1\t10\t8\t28\t15\t94\tDEVICE\n5\t1\t1\t1\t1\t2\t48\t8\t29\t15\t98\tMODEL:\n"
    words += "5\t1\t1\t1\t1\t3\t87\t8\t24\t15\t96\tAX1\n"
    parsed = _lines((header + words).encode())
    assert parsed == [("DEVICE MODEL:AX1", True)]
    assert _agree(parsed + [("PE APE", True)], parsed + [("PE APE", True)]) == "DEVICE MODEL:AX1\nPE APE"
    for conflict in (["CABLE RESISTIVITY=1.3e-8", "ROWS|3"], ["OEM|electrical|AX1|R2|EL-1"], ["PE APE"]):
        with pytest.raises(ValueError, match="chưa xác minh"):
            _agree(parsed + [(line, True) for line in conflict], parsed)
    with pytest.raises(ValueError, match="chưa xác minh"):
        _agree(parsed + [("HARDWARE REVISION:R2", False)], parsed + [("HARDWARE REVISION:R2", True)])

    def read_row(words):
        records = (f"5\t1\t1\t1\t1\t{i}\t{i * 20}\t8\t28\t15\t{score}\t{word}\n"
                   for i, (word, score) in enumerate(words, 1))
        return _lines((header + "".join(records)).encode())

    numeric = read_row([("PORT", 95), ("A10", 95), ("CENTER", 95), ("=", 95), ("1000,", 0), ("0,", 95), ("1.5", 64)])
    assert numeric == [("PORT A10 CENTER=1000,0,1.5", True)]
    assert read_row([("PORT", 95), ("A10", 65), ("CENTER", 95), ("=", 95), ("0,0,1.5", 80)])[0][1] is False
    assert read_row([("PART", 95), ("COUNT:", 95), ("10", 60)])[0][1] is False


def test_ocr_rejects_oversized_image_and_keeps_original_pdf_page_numbers(monkeypatch):
    image = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (8192).to_bytes(4, "big") * 2
    with pytest.raises(ValueError, match="Số điểm ảnh"):
        ocr_image(Attachment("huge.png", "image/png", image))
    calls = []

    def rasterize(command, data, deadline, cancelled):
        assert data == b"%PDF-exact-original"
        assert deadline > monotonic()
        assert cancelled is None
        page = command[command.index("-f") + 1]
        assert command[command.index("-l") + 1] == page
        calls.append(page)
        return b"\x89PNG\r\n\x1a\n" + page.encode()

    monkeypatch.setattr("bess_core.server.oem_scan._run", rasterize)
    monkeypatch.setattr("bess_core.server.oem_scan._ocr", lambda data, *_: data[8:].decode())
    assert ocr_pdf_pages(Attachment("oem.pdf", "application/pdf", b"%PDF-exact-original"), [2, 5]) == {2: "2", 5: "5"}
    assert calls == ["2", "5"]


def test_scan_subprocess_can_start_reading_after_poll_interval():
    payload = b"scan" * 512_000
    command = [sys.executable, "-S", "-c",
               "import sys,time; time.sleep(.4); print(len(sys.stdin.buffer.read()))"]
    assert int(_run(command, payload, monotonic() + 4, None)) == len(payload)
