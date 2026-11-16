"""Bind a self-contained OEM STEP to one exact part in a concept."""

import json
import re
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from pydantic import Field, ValidationError, model_validator

from ..cad import MAX_STEP_BYTES, Asset
from ..cad_geometry import bounds, load_step, part_shape
from ..chat_links import LINK, _read, is_step_link
from ..chat_media import STEP_MIME, matches_type
from ..concept_design import _edges, _verify
from ..models import Identifier, Model


SOURCE_FORMATS = "model/step,application/step,application/x-step,application/octet-stream,text/plain"
PUBLIC_STEP = re.compile(r"(?:OEM\s+STEP|STEP\s+OEM)\s+(?:cho\s+|for\s+)?([A-Za-z0-9][A-Za-z0-9._-]{0,119})\s*[:=]\s*$", re.I)
MAX_ASSETS = 4


class StepSpec(Model):
    part_id: Identifier
    file_name: str | None = Field(default=None, min_length=1, max_length=200)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    rotation_deg: float = Field(default=0, ge=-360, le=360, allow_inf_nan=False)

    @model_validator(mode="after")
    def source(self):
        if (self.file_name is None) == (self.url is None):
            raise ValueError("Provide exactly one STEP source.")
        if self.file_name and (not self.file_name.isprintable() or any(c in self.file_name for c in "/\\:")
                               or Path(self.file_name).suffix.lower() not in {".step", ".stp"}):
            raise ValueError("Use the attached STEP file name.")
        if self.url:
            parts = urlsplit(self.url)
            if (parts.scheme.lower() != "https" or parts.username or parts.password or parts.query or parts.fragment
                    or not is_step_link(self.url) or not parts.hostname):
                raise ValueError("Use a direct public HTTPS STEP URL without query parameters.")
        return self


def requested_in(text):
    """Read explicit part-to-URL bindings in the engineer's request."""
    results = []
    for match in LINK.finditer(text):
        target = PUBLIC_STEP.search(text[max(0, match.start() - 150):match.start()])
        url = match.group().rstrip(".,;!?)\"'”’]}")
        if target and is_step_link(url):
            results.append({"partId": target[1], "url": url})
    return results[:MAX_ASSETS]


def _read_body(raw, _headers, complete):
    if not complete:
        return None, "Tệp STEP vượt giới hạn tải hoặc chưa tải đầy đủ."
    return raw, None


def download(url):
    """Fetch one exact public source with the Studio's pinned HTTPS reader."""
    return _read(url, SOURCE_FORMATS, _read_body, None, limit=MAX_STEP_BYTES)


def measure(raw):
    if len(raw) > MAX_STEP_BYTES or not matches_type(STEP_MIME, raw):
        raise ValueError("Tệp vượt giới hạn 16 MiB hoặc không phải STEP Part 21.")
    with TemporaryDirectory(prefix="bess-oem-measure-") as directory:
        path = Path(directory) / "part.step"
        path.write_bytes(raw)
        low, high = bounds(load_step(path, [0.0, 0.0, 0.0]))
    return [round(right - left, 7) for left, right in zip(low, high)]


def _check(part_id, status, detail):
    return {"id": "oem.step:" + part_id, "label": "Nhập hình học STEP OEM", "status": status,
            "detail": detail, "partIds": [part_id] if part_id not in {"request", "unbound"} else []}


def _shape(path, part, asset):
    path.write_bytes(asset.step)
    return load_step(path, part.position, asset.rotation_deg)


def step_shapes(design, assets):
    parts = {part.id: part for part in design.parts}
    with TemporaryDirectory(prefix="bess-concept-step-") as directory:
        path = Path(directory) / "part.step"
        return {key: _shape(path, parts[key], asset) for key, asset in assets.items()}


def export_step(design, output, assets):
    from ..powerstack_export import write_solids

    shapes = step_shapes(design, assets)
    part_solids = ((part.id, shapes[part.id] if part.id in shapes else part_shape(part))
                   for part in design.parts if part.cad and part.kind != "coolant-channel")
    write_solids(part_solids, output)


def _specs(attachments, extra_specs):
    raw_specs = list(extra_specs)
    for file in attachments:
        if file.mime != "application/json" or len(file.data) > 32768:
            continue
        try:
            content = json.loads(file.data)
        except (ValueError, RecursionError):
            continue
        values = content.get("oemStep") if isinstance(content, dict) else None
        if isinstance(values, list):
            raw_specs.extend(values[:MAX_ASSETS])
    return raw_specs[:MAX_ASSETS]


def requested_urls(attachments, extra_specs=()):
    urls = {}
    for record in _specs(attachments, extra_specs):
        try:
            spec = StepSpec.model_validate(record)
        except (ValidationError, ValueError):
            continue
        if spec.url:
            urls[spec.url] = None
    return list(urls)


def intake(design, attachments, *, extra_specs=(), previous=None, downloaded=None):
    """Validate and measure exact part-bound STEP sources. Return assets, provenance and checks."""
    parts = {part.id: part for part in design.parts if part.cad is not None}
    files, duplicate_names = {}, set()
    for file in attachments:
        if file.mime == STEP_MIME:
            if file.name in files:
                duplicate_names.add(file.name)
            files[file.name] = file
    specs, checks, used_files, blocked, attempted = {}, [], set(), set(), set()
    for record in _specs(attachments, extra_specs):
        if isinstance(record, dict) and isinstance(record.get("fileName"), str):
            used_files.add(record["fileName"])
        try:
            spec = StepSpec.model_validate(record)
        except (ValidationError, ValueError):
            checks.append(_check("request", "insufficient", "Liên kết STEP cần ID chi tiết và đúng một tệp đính kèm hoặc URL HTTPS trực tiếp."))
            continue
        if spec.part_id in specs and specs[spec.part_id] != spec:
            blocked.add(spec.part_id)
        specs[spec.part_id] = spec
    for name in sorted(files.keys() - used_files):
        stem = Path(name).stem
        if stem not in parts:
            checks.append(_check("unbound", "insufficient", f"Chưa xác định chi tiết cho {name}. Đặt tên theo ID chi tiết hoặc khai báo oemStep."))
        elif stem in specs:
            blocked.add(stem)
        else:
            specs[stem] = StepSpec.model_validate({"partId": stem, "fileName": name})

    assets, evidence = {}, []
    with TemporaryDirectory(prefix="bess-concept-step-") as directory:
        path = Path(directory) / "part.step"
        for part_id, spec in sorted(specs.items())[:MAX_ASSETS]:
            attempted.add(part_id)
            part = parts.get(part_id)
            if part is None or part_id in blocked:
                reason = "Mã chi tiết không có hình học riêng." if part is None else "Có nhiều nguồn STEP khác nhau cho cùng một chi tiết."
                checks.append(_check(part_id, "insufficient", reason))
                continue
            if spec.url:
                raw, error = ((downloaded or {}).get(spec.url) or (None, "Chưa tải nguồn STEP.")) if downloaded is not None else download(spec.url)
                name = PurePosixPath(urlsplit(spec.url).path).name
                source, basis = spec.url, "Tệp STEP từ URL do kỹ sư chỉ định"
            else:
                file = files.get(spec.file_name)
                name, raw = spec.file_name, file.data if file and spec.file_name not in duplicate_names else None
                source, basis = "Tệp đính kèm", "Tệp STEP do kỹ sư cung cấp"
                error = ("Có nhiều tệp STEP đính kèm cùng tên." if spec.file_name in duplicate_names else
                         "Không tìm thấy tệp STEP được chỉ định.")
            if not raw:
                checks.append(_check(part_id, "insufficient", error))
                continue
            digest = sha256(raw).hexdigest()
            if len(raw) > MAX_STEP_BYTES or not matches_type(STEP_MIME, raw) or (spec.sha256 and digest != spec.sha256):
                checks.append(_check(part_id, "fail", "Tệp STEP sai định dạng, vượt giới hạn hoặc không khớp SHA-256 của nguồn."))
                continue
            original = Asset(part_id, unquote(name)[:200], digest, spec.rotation_deg, False, raw)
            _accept(path, part, original, source, basis, assets, evidence, checks)
        for key, (original, record) in sorted((previous or {}).items()):
            if key in parts and key not in attempted and len(assets) < MAX_ASSETS:
                _accept(path, parts[key], original, record["source"], record["basis"], assets, evidence, checks)
    return assets, evidence, list({check["id"]: check for check in checks}.values())


def _accept(path, part, asset, source, basis, assets, evidence, checks):
    try:
        low, high = bounds(_shape(path, part, asset))
    except (OSError, ValueError) as error:
        checks.append(_check(part.id, "fail", "Open CASCADE từ chối STEP: " + str(error)))
        return
    actual = [hi - lo for lo, hi in zip(low, high)]
    # Measure in the normalized concept axes. Never resize the OEM shape to force acceptance.
    if any(abs(got - expected) > max(0.00025, 0.001 * expected) for got, expected in zip(actual, part.size)):
        dimensions = " × ".join(f"{value:.6g}" for value in actual)
        checks.append(_check(part.id, "fail", f"Bao STEP đo được {dimensions} m, khác kích thước đã dùng trong bản lắp."))
        return
    assets[part.id] = asset
    evidence.append({**asset.describe(), "source": source, "basis": basis, "measuredSizeM": actual})
    checks.append(_check(part.id, "pass", f"Đã nhập {asset.file_name}, đo theo mét trên ba trục và lưu SHA-256 {asset.sha256}."))


def geometry_checks(design, assets, review, revision="concept"):
    if not assets:
        return []
    parts = {part.id: part for part in design.parts}
    shell, layout = parts["concept-site"], review["layout"]
    zones = layout["maintenance"]
    checks = _verify(design, _edges(shell.position, shell.size), [parts[zone["partId"]] for zone in zones], zones,
                     layout["installation"], layout.get("access"), imported_shapes=step_shapes(design, assets))
    ids = {"cad.solid", "cad.dimensions", "cad.fit", "cad.clash", "concept.maintenance", "concept.installation", "concept.access"}
    return [{**item, "id": "oem.step." + item["id"], "label": "STEP OEM · " + item["label"]}
            for item in checks if item["id"] in ids]
