"""Capture bounded reference images from the cabinet source bytes."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from ..chat_media import Attachment, matches_type
from .oem_scan import _image_size, _run


IMAGE_SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
MAX_BYTES = 720 * 1024
MAX_PIXELS = 8_000_000
MAX_REFERENCES = 2


def image_usable(mime, data):
    if mime not in IMAGE_SUFFIXES or not 0 < len(data) <= MAX_BYTES or not matches_type(mime, data):
        return False
    try:
        width, height = _image_size(data, mime)
    except ValueError:
        return False
    return 0 < width <= 6000 and 0 < height <= 6000 and width * height <= MAX_PIXELS


def _embedded_images(raw, deadline):
    command = ["pdfimages", "-f", "1", "-l", "2"]
    listing = _run([*command, "-list", "-"], raw, deadline, None).decode("ascii", errors="replace")
    rows = [line.split() for line in listing.splitlines()[2:] if line.strip()]
    if not 1 <= len(rows) <= 16:
        return []
    index = [(int(page), int(number), kind, int(width), int(height)) for page, number, kind, width, height, *_ in rows]
    if any(not 0 < width <= 6000 or not 0 < height <= 6000 for _, _, _, width, height in index):
        return []
    if sum(width * height for _, _, _, width, height in index) > MAX_PIXELS:
        return []
    photos = [(page, number) for page, number, kind, width, height in index
              if kind == "image" and min(width, height) >= 240]
    if not photos:
        return []
    with TemporaryDirectory(prefix="cabinet-reference-") as directory:
        prefix = Path(directory) / "reference"
        _run([*command, "-png", "-", str(prefix)], raw, deadline, None)
        result = []
        remaining = MAX_BYTES
        for page, number in photos:
            image = prefix.with_name(f"{prefix.name}-{number:03}.png")
            if not image.is_file() or not 0 < image.stat().st_size <= remaining:
                continue
            data = image.read_bytes()
            if image_usable("image/png", data):
                result.append((page, "image/png", data))
                remaining -= len(data)
                if len(result) == MAX_REFERENCES:
                    break
        return result


def pdf_images(raw):
    # shortcut: inspect cover/product pages only, add targeted page selection for long drawing sets.
    deadline = monotonic() + 8
    try:
        if embedded := _embedded_images(raw, deadline):
            return embedded
    except (OSError, ValueError):
        pass
    try:
        data = _run(["pdftoppm", "-f", "1", "-l", "1", "-singlefile", "-scale-to", "1560", "-cropbox",
                     "-hide-annotations", "-jpeg", "-jpegopt", "quality=82", "-"], raw, deadline, None)
    except (OSError, ValueError):
        return []
    return [(1, "image/jpeg", data)] if image_usable("image/jpeg", data) else []


def visual_records(document_id, images):
    for page, mime, data in images:
        digest = sha256(data).hexdigest()
        reference_id = "visual-" + sha256(f"{document_id}:{page}:{digest}".encode()).hexdigest()[:24]
        attachment = Attachment(reference_id + IMAGE_SUFFIXES[mime], mime, data)
        yield {"id": reference_id, "documentId": document_id, "page": page, "sha256": digest,
               "name": attachment.name, "attachment": attachment.wire()}
