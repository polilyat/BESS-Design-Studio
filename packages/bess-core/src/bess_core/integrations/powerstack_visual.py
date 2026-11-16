"""Run the registered local PowerStack render and STEP import scripts."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from ..models import DesignError


MAX_ASSET = 80_000_000
MAX_RECEIPT = 500_000
MAX_BUNDLE = 150_000_000
IDENTITY = ("projectId", "revisionId", "workflowId", "draftHash")
PACKS = ("pack-1", "pack-2", "pack-3", "pack-4")
RENDER_ASSETS = ("powerstack.glb", "powerstack.png", "powerstack-cutaway.png")
SYSTEM_ENV = frozenset(("APPDATA", "LOCALAPPDATA", "PATH", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES",
                        "PROGRAMFILES(X86)", "PROGRAMW6432", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP",
                        "TMP", "USERPROFILE", "WINDIR"))


def _invalid(detail):
    return DesignError("invalid_visual_asset", detail)


def _input(manifest, pack_id):
    if (not isinstance(manifest, dict) or type(manifest.get("schemaVersion")) is not int
            or manifest["schemaVersion"] != 1 or not all(
                isinstance(manifest.get(key), str) and len(manifest[key]) <= 120 and manifest[key]
                for key in IDENTITY) or not re.fullmatch(r"[a-f0-9]{64}", manifest["draftHash"])
            or (pack_id is not None and pack_id not in PACKS)):
        raise _invalid("Manifest bản render hoặc định danh pack không hợp lệ.")
    try:
        parts = manifest["parts"]
        meshes = manifest["meshes"]
        ids = {item["id"] for item in parts}
        mesh_ids = {item["partId"] for item in meshes}
        if (not isinstance(parts, list) or not isinstance(meshes, list)
                or not 1 <= len(parts) <= 5000 or len(ids) != len(parts)
                or len(mesh_ids) != len(meshes) or not mesh_ids <= ids
                or not all(isinstance(item, str) and 0 < len(item) <= 120 for item in ids)
                or pack_id and pack_id not in ids):
            raise ValueError("Invalid part IDs")
        supported = [item["partId"] for item in meshes if item["indices"]
                     and (pack_id is None or item["partId"].startswith(pack_id + "-") or item["partId"] == pack_id)]
        raw = json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (KeyError, TypeError, ValueError) as exc:
        raise _invalid("Manifest thiếu định danh chi tiết hoặc dữ liệu lưới CAD hợp lệ.") from exc
    if not supported or len(raw) > MAX_ASSET:
        raise _invalid("Manifest vượt giới hạn 80 MB hoặc chưa có hình học để render.")
    return raw, sorted(supported)


def _tool(launch_root, pattern, filename, label):
    def version(path):
        return tuple(map(int, re.findall(r"\d+", path.relative_to(launch_root).parts[0])))

    if launch_root.is_dir():
        for candidate in sorted(launch_root.glob(pattern), key=version, reverse=True):
            target = candidate / filename
            if target.is_file() and target.resolve().is_relative_to(launch_root.resolve()):
                return target.resolve()
    raise DesignError("runtime_missing", f"Không tìm thấy {label} trong Program Files.")


def _run(args, work, name, *, cancelled, timeout):
    log = work / f"{name}.log"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    deadline = monotonic() + timeout
    env = {key: value for key, value in os.environ.items() if key.upper() in SYSTEM_ENV}
    with log.open("wb") as stream, subprocess.Popen(
        [str(value) for value in args], cwd=work, env=env, stdout=stream, stderr=subprocess.STDOUT, creationflags=flags,
    ) as process:
        while process.poll() is None:
            if (cancelled and cancelled()) or monotonic() >= deadline:
                process.kill()
                process.wait(timeout=15)
                raise DesignError("visual_interrupted", f"Lượt {name} đã dừng hoặc vượt {timeout} giây.")
            try:
                process.wait(0.5)
            except subprocess.TimeoutExpired:
                continue
    if process.returncode:
        raise DesignError("visual_failed", f"{name} không hoàn tất tác vụ render đã đăng ký.")


def _checked_file(path, limit):
    size = path.stat().st_size
    if not 0 < size <= limit or path.is_symlink():
        raise _invalid("Artifact không hợp lệ hoặc vượt giới hạn dung lượng.")
    with path.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"name": path.name, "sha256": digest.hexdigest(), "sizeBytes": size}


def _receipt(path, files):
    files.append(_checked_file(path, MAX_RECEIPT))
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise _invalid("Biên nhận render không hợp lệ.")
    return data


def _glb_parts(path, expect):
    with path.open("rb") as stream:
        header = struct.unpack("<4sIII4s", stream.read(20))
        magic, version, total, size, kind = header
        if (magic != b"glTF" or version != 2 or total != path.stat().st_size
                or kind != b"JSON" or not 0 < size <= total - 20):
            raise _invalid("Artifact GLB không hợp lệ.")
        data = json.loads(stream.read(size))
    assets = [*data.get("buffers", []), *data.get("images", [])]
    ids = [node.get("extras", {}).get("partId") for node in data.get("nodes", [])]
    if any("uri" in item for item in assets) or sorted(part for part in ids if part) != expect:
        raise _invalid("GLB chứa tài nguyên hoặc mã linh kiện không thuộc bản nháp.")


def execute(fixtures: Path, manifest: dict, step: bytes | None, output: Path, *, pack_id=None,
            step_sha256=None, cancelled=None):
    """Generate locally and only publish a bundle after verifying tool receipts."""
    raw, part_ids = _input(manifest, pack_id)
    step_hash = None
    if step is not None:
        if (not isinstance(step, bytes) or not 0 < len(step) <= MAX_ASSET
                or not step.lstrip().startswith(b"ISO-10303-21;")):
            raise _invalid("Tệp STEP trống, sai định dạng hoặc vượt giới hạn 80 MB.")
        step_hash = sha256(step).hexdigest()
        if step_sha256 != step_hash:
            raise _invalid("Tệp STEP không khớp mã băm của bản nháp.")
    if os.name != "nt":
        raise DesignError("runtime_missing", "Tác vụ FreeCAD và Blender này cần máy Windows.")

    system = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    blender = _tool(system / "Blender Foundation", "Blender *", "blender.exe", "Blender")
    freecad = _tool(system, "FreeCAD *", "bin/python.exe", "FreeCAD") if step_hash else None
    cad = fixtures.resolve().parent / "simulation/cad"
    render_script = (cad / "render_powerstack.py").resolve()
    import_script = (cad / "import_powerstack.py").resolve()
    if (not render_script.is_relative_to(cad) or not render_script.is_file()
            or (freecad and (not import_script.is_relative_to(cad) or not import_script.is_file()))):
        raise DesignError("runtime_missing", "Bản Studio này thiếu script render đã đăng ký.")
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="powerstack-render-", dir=output) as directory:
        work = Path(directory)
        source = work / "manifest.json"
        source.write_bytes(raw)
        artifacts = work / "artifacts"
        options = ["--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                   "--python", render_script, "--", source, artifacts]
        if pack_id:
            options.append(pack_id)
        _run([blender, *options], work, "Blender", cancelled=cancelled, timeout=720)
        try:
            files = [_checked_file(artifacts / name, MAX_ASSET) for name in RENDER_ASSETS]
            hashes = {item["name"]: item["sha256"] for item in files}
            _glb_parts(artifacts / "powerstack.glb", part_ids)
            render = _receipt(artifacts / "render.json", files)
            if (any(render.get(key) != manifest[key] for key in IDENTITY)
                    or render.get("inputSha256") != sha256(raw).hexdigest()
                    or render.get("partIds") != part_ids or render.get("packId") != pack_id
                    or render.get("artifacts") != hashes):
                raise _invalid("Biên nhận Blender không khớp đầu vào hoặc artifact.")
            freecad_report = None
            if freecad:
                step_path = work / "powerstack.step"
                step_path.write_bytes(step)
                _run([freecad, "-s", "-E", import_script, step_path, artifacts],
                     work, "FreeCAD", cancelled=cancelled, timeout=240)
                document = _checked_file(artifacts / "powerstack.FCStd", MAX_ASSET)
                files.append(document)
                freecad_report = _receipt(artifacts / "freecad.json", files)
                if (freecad_report.get("inputStepSha256") != step_hash
                        or freecad_report.get("artifactSha256") != document["sha256"]
                        or type(freecad_report.get("solids")) is not int or freecad_report["solids"] <= 0):
                    raise _invalid("Biên nhận FreeCAD không khớp tệp STEP hoặc tài liệu FCStd.")
            if sum(item["sizeBytes"] for item in files) > MAX_BUNDLE:
                raise _invalid("Gói artifact vượt giới hạn 150 MB.")
            archive = artifacts / "powerstack-visual.zip"
            with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
                for item in files:
                    package.write(artifacts / item["name"], item["name"])
            bundle = _checked_file(archive, MAX_BUNDLE)
            target = output / uuid4().hex
            shutil.move(artifacts, target)
        except (OSError, AttributeError, ValueError, TypeError, struct.error) as exc:
            raise _invalid("Không kiểm được tệp render và biên nhận từ công cụ.") from exc
    return {**{key: manifest[key] for key in IDENTITY}, "packId": pack_id, "files": files,
            "artifactPath": str(target / archive.name), "sha256": bundle["sha256"],
            "previewPath": str(target / "powerstack.png"),
            "engineVersion": render.get("engineVersion"), "freeCad": freecad_report}
