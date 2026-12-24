"""Render the Studio-authored proposal with an isolated LibreOffice profile."""
from contextlib import contextmanager
from pathlib import Path
from html import escape
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from xml.etree.ElementTree import fromstring

from .models import DesignError


_slots = BoundedSemaphore(2)
_windows_dll_search = Lock()


def converter():
    if os.name == "nt":
        installed = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LibreOffice/program/soffice.com"
        if installed.is_file():
            return str(installed)
    return shutil.which("soffice")


def print_layout(html):
    """Lay wide engineering rows out vertically so IDs and quantities fit A4."""
    def field_rows(match):
        grid = fromstring(match[0])
        labels = [cell.text or "" for cell in grid.findall("thead/tr/th")]
        records = []
        for row in grid.findall("tbody/tr"):
            values = [cell.text or "" for cell in row.findall("td")]
            fields = [f"<b>{escape(label)}</b> · {escape(value)}" for label, value in zip(labels, values, strict=True)]
            records.append("<p>" + "<br>".join(fields) + "</p>")
        return "".join(records)

    # Only consumes tables made by the report's table() helper. Cell values already
    # passed through HTML escaping, and are escaped again after XML text decoding.
    html = re.sub(r"<table>.*?</table>", field_rows, html, flags=re.DOTALL)
    style = ("body{font:10pt 'Segoe UI',sans-serif;color:#162e35}h1{font-size:19pt}"
             "h2{font-size:14pt;color:#124653;page-break-after:avoid}h3{page-break-after:avoid}"
             "p{margin:0 0 7pt}footer{font-size:9pt}@page{size:A4;margin:16mm}")
    return re.sub(r"<style>.*?</style>", "<style>" + style + "</style>", html, flags=re.DOTALL)


@contextmanager
def _system_dll_search():
    bundled = getattr(sys, "_MEIPASS", None)
    if os.name != "nt" or bundled is None:
        yield
        return

    # LibreOffice must use its installed runtime instead of inheriting the
    # PyInstaller DLL search directory from the Windows sidecar.
    import ctypes

    set_directory = ctypes.WinDLL("kernel32", use_last_error=True).SetDllDirectoryW
    set_directory.argtypes = (ctypes.c_wchar_p,)
    set_directory.restype = ctypes.c_int
    with _windows_dll_search:
        if not set_directory(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            if not set_directory(bundled):
                raise ctypes.WinError(ctypes.get_last_error())


def render_proposal(html):
    program = converter()
    if not program:
        raise DesignError("pdf_renderer_missing", "Máy xuất thiếu LibreOffice. Có thể xuất báo cáo HTML để in.")
    if not _slots.acquire(blocking=False):
        raise DesignError("pdf_renderer_busy", "Hai báo cáo đang được kết xuất. Hãy thử lại sau.")
    try:
        with TemporaryDirectory(prefix="bess-report-") as directory:
            folder = Path(directory)
            source = folder / "proposal.html"
            source.write_text(print_layout(html), encoding="utf-8")
            command = [program, "-env:UserInstallation=" + (folder / "profile").as_uri(), "--headless",
                       "--convert-to", "pdf:writer_web_pdf_Export", "--outdir", str(folder), str(source)]
            try:
                with _system_dll_search():
                    process = subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                with process:
                    try:
                        exit_code = process.wait(timeout=45)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                        raise
                if exit_code:
                    raise subprocess.CalledProcessError(exit_code, command)
                pdf = source.with_suffix(".pdf").read_bytes()
            except subprocess.TimeoutExpired:
                raise DesignError("pdf_timeout", "Kết xuất PDF quá 45 giây. Có thể tải bản HTML.") from None
            except (OSError, subprocess.CalledProcessError):
                raise DesignError("pdf_render_failed", "Không tạo được PDF. Hãy kiểm tra dịch vụ LibreOffice.") from None
            if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
                raise DesignError("pdf_render_failed", "Bộ kết xuất trả về tệp PDF chưa hoàn chỉnh.")
            return pdf
    finally:
        _slots.release()
