"""Run the registered local renderer for a concept assembly and return bounded evidence."""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from hashlib import sha256
from pathlib import Path
from struct import unpack

from ..models import DesignError
from . import powerstack_visual


PNG = b"\x89PNG\r\n\x1a\n"
MAX_PREVIEW_BYTES = 600_000


def _preview(receipt):
    path = Path(receipt["previewPath"])
    expected = next((entry for entry in receipt["files"] if entry["name"] == path.name), None)
    if not expected or expected["sizeBytes"] > MAX_PREVIEW_BYTES:
        return None
    with path.open("rb") as stream:
        raw = stream.read(MAX_PREVIEW_BYTES + 1)
    if (len(raw) != expected["sizeBytes"] or sha256(raw).hexdigest() != expected["sha256"]
            or len(raw) < 45 or not raw.startswith(PNG + b"\0\0\0\rIHDR") or raw[-8:-4] != b"IEND"):
        raise DesignError("invalid_visual_asset", "Ảnh concept không khớp biên nhận của bộ render.")
    width, height = unpack(">II", raw[16:24])
    if not (0 < width <= 4096 and 0 < height <= 4096):
        raise DesignError("invalid_visual_asset", "Kích thước ảnh concept vượt giới hạn hiển thị.")
    return b64encode(raw).decode("ascii")


def execute(fixtures: Path, manifest: dict, output: Path, *, cancelled=None):
    visual = manifest.get("visual")
    if not isinstance(visual, dict):
        raise DesignError("invalid_visual_asset", "Manifest bản concept thiếu hình học render.")
    visual = {**visual, "concept": True}
    encoded_step = manifest.get("step")
    step_hash = manifest.get("stepSha256")
    step = None
    if encoded_step is not None or step_hash is not None:
        if (not isinstance(encoded_step, str) or len(encoded_step) > 4 * ((powerstack_visual.MAX_ASSET + 2) // 3)
                or not isinstance(step_hash, str)):
            raise DesignError("invalid_visual_asset", "Tệp STEP của bản concept thiếu hoặc vượt giới hạn.")
        try:
            step = b64decode(encoded_step, validate=True)
        except (ValueError, Base64Error) as error:
            raise DesignError("invalid_visual_asset", "Tệp STEP của bản concept có mã hóa không hợp lệ.") from error
    receipt = powerstack_visual.execute(fixtures, visual, step, output, step_sha256=step_hash, cancelled=cancelled)
    preview = _preview(receipt)
    checks = [{"id": "visual.render", "label": "Ảnh và mô hình thể hiện bản nháp", "status": "pass",
               "detail": "Đã kiểm mã part, bản nháp và dấu vân tay GLB, ảnh cùng biên nhận Blender."
                         + (" Ảnh xem nhanh vượt dung lượng chia sẻ." if preview is None else "")},
              {"id": "visual.reference", "label": "Đối chiếu ảnh thực", "status": "insufficient",
               "detail": "Cần ảnh hoặc bản vẽ đúng biến thể và nhận xét đối chiếu. Ảnh render là bằng chứng hình học của bản concept."}]
    result = {"metrics": {"artifactCount": len(receipt["files"]), "hasFreeCad": int(bool(receipt["freeCad"]))},
              "checks": checks, "artifactSha256": receipt["sha256"]}
    if mesh := receipt.get("openScad"):
        result["metrics"].update(meshComponents=mesh["meshComponents"], reopenedSolids=mesh["reopenedSolids"])
        result["checks"].append({"id": "visual.openscad", "label": "Mở lại hình học trong OpenSCAD",
                                 "status": mesh["status"],
                                 "detail": ("Lưới kín giữ kích thước bao, số thành phần và thể tích."
                                            if mesh["meshClosed"] else
                                            "Lưới có mặt hở. Đã kiểm kích thước bao và số thành phần; chưa đủ cơ sở tính thể tích.")})
    if preview:
        result["preview"] = preview
    return result
