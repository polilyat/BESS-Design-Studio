"""User-bound SIWC credential storage for the Windows desktop runtime."""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile
from contextlib import contextmanager


class CredentialError(RuntimeError):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    if os.name != "nt":
        raise CredentialError("Protected ChatGPT storage is available on Windows.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, output = _Blob(len(data), buffer), _Blob()
    operation = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    operation.argtypes = [
        ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob),
    ]
    operation.restype = wintypes.BOOL
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise CredentialError("Windows could not unlock protected ChatGPT storage.")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        if not protect:
            ctypes.memset(output.data, 0, output.size)
        kernel.LocalFree(output.data)


class CredentialStore:
    def __init__(self, data_dir: Path):
        self.directory = data_dir / "chatgpt"
        self.path = self.directory / "connection.dpapi"

    @staticmethod
    def available() -> bool:
        return os.name == "nt"

    @contextmanager
    def lock(self):
        if not self.available():
            raise CredentialError("Protected ChatGPT storage is available on Windows.")
        import msvcrt

        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / "connection.lock").open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

    def load(self) -> dict:
        try:
            with self.path.open("rb") as handle:
                encoded = handle.read(1_048_577)
        except FileNotFoundError:
            return {}
        if not 0 < len(encoded) <= 1_048_576:
            raise CredentialError("The saved ChatGPT connection is unreadable.")
        try:
            record = json.loads(_dpapi(encoded, protect=False))
        except (UnicodeError, ValueError) as exc:
            raise CredentialError("The saved ChatGPT connection is unreadable.") from exc
        if not isinstance(record, dict) or record.get("version") != 1 or not isinstance(record.get("host"), str):
            raise CredentialError("The saved ChatGPT connection is unreadable.")
        return record

    def save(self, record: dict):
        protected = _dpapi(json.dumps({"version": 1, **record}, ensure_ascii=False).encode("utf-8"), protect=True)
        # Only encrypted bytes reach the temporary file and atomic replacement.
        with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as handle:
            temporary = Path(handle.name)
        try:
            with temporary.open("wb") as handle:
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
