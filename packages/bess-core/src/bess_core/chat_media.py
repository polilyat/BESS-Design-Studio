"""The file types accepted by Studio Chat and their size limits."""

from base64 import b64decode, b64encode
from binascii import Error
from hashlib import sha256
from pathlib import PurePath
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from .models import DesignError

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 25 * 1024 * 1024
MAX_FILES = 4
STEP_MIME = "model/step"
MIME_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown", ".csv": "text/csv",
    ".json": "application/json",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".step": STEP_MIME, ".stp": STEP_MIME,
}


class AttachmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    mime: str = Field(default="", max_length=120)
    dataBase64: str = Field(min_length=4, max_length=((MAX_FILE_BYTES + 2) // 3) * 4)


class Attachment(NamedTuple):
    name: str
    mime: str
    data: bytes

    def metadata(self):
        return {"name": self.name, "mime": self.mime, "size": len(self.data),
                "sha256": sha256(self.data).hexdigest()}

    def wire(self):
        return {"name": self.name, "mime": self.mime, "dataBase64": b64encode(self.data).decode("ascii")}


def matches_type(mime: str, data: bytes) -> bool:
    if mime == STEP_MIME:
        return data.lstrip().startswith(b"ISO-10303-21;") and data.rstrip().endswith(b"END-ISO-10303-21;")
    if mime in {"video/mp4", "video/quicktime"}:
        return len(data) >= 12 and data[4:8] == b"ftyp"
    if mime == "image/webp":
        return data.startswith(b"RIFF") and data[8:12] == b"WEBP"
    signatures = {
        "image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "application/pdf": b"%PDF-",
        "video/webm": b"\x1a\x45\xdf\xa3",
        MIME_TYPES[".docx"]: b"PK\x03\x04",
    }
    if mime in signatures:
        return data.startswith(signatures[mime])
    try:
        return "\x00" not in data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False


def decode_attachments(inputs: list[AttachmentInput]) -> list[Attachment]:
    attachments = []
    total = 0
    for item in inputs:
        name = item.name.strip()
        if not name.isprintable() or any(char in name for char in "/\\:") or not name:
            raise DesignError("invalid_attachment", "Tên tệp đính kèm không hợp lệ.")
        mime = MIME_TYPES.get(PurePath(name).suffix.lower())
        if not mime:
            raise DesignError("invalid_attachment", f"Studio chưa hỗ trợ định dạng của {name}.")
        try:
            data = b64decode(item.dataBase64, validate=True)
        except (Error, ValueError):
            raise DesignError("invalid_attachment", f"Dữ liệu của {name} không hợp lệ.") from None
        total += len(data)
        if not 0 < len(data) <= MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise DesignError("invalid_attachment", "Mỗi tệp tối đa 20 MiB và mỗi lượt tối đa 25 MiB.")
        if mime == STEP_MIME and len(data) > 16 * 1024 * 1024:
            raise DesignError("step_too_large", "Mỗi tệp STEP tối đa 16 MiB.")
        if not matches_type(mime, data):
            raise DesignError("invalid_attachment", f"Nội dung của {name} không khớp định dạng được hỗ trợ.")
        attachments.append(Attachment(name, mime, data))
    return attachments
