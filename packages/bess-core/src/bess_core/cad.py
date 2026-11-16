import math
import os
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Annotated, Literal

from pydantic import Field

from .cad_exports import export_design
from .mechanical import Mechanical, MechanicalParams
from .models import DesignError, Identifier, Model, Snapshot
from .storage.database import Connection, Database, begin, connect, initialize


MAX_STEP_BYTES = 16 * 1024 * 1024
MAX_STUDY_STEP_BYTES = 64 * 1024 * 1024
MAX_DISPLAY_VALUES = 2_000_000
VIEWS = ("top", "front", "right")

SCHEMA = """
CREATE TABLE IF NOT EXISTS cad_workspace (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    version INTEGER NOT NULL
);
INSERT INTO cad_workspace VALUES (1, 0) ON CONFLICT(id) DO NOTHING;
CREATE TABLE IF NOT EXISTS cad_asset (
    part_id TEXT PRIMARY KEY,
    file_name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    rotation_deg REAL NOT NULL,
    fixture INTEGER NOT NULL CHECK (fixture IN (0, 1)),
    step BLOB NOT NULL
);
"""


class ReadCad(Model):
    expected_revision_id: Identifier


class ChangeCad(ReadCad):
    expected_cad_version: Annotated[int, Field(ge=0)]


class RemoveStep(ChangeCad):
    part_id: Identifier


class ImportStep(RemoveStep):
    path: Annotated[str, Field(min_length=1, max_length=32768)]
    rotation_deg: Annotated[float, Field(ge=-360, le=360, allow_inf_nan=False)] = 0


class LoadStepFixture(ChangeCad):
    variant: Literal["clash", "clear"] = "clash"


class ExportCad(ChangeCad):
    format: Literal["pdf", "dxf", "csv"]
    path: Annotated[str, Field(min_length=1, max_length=32768)]


class EngineeringCad(ChangeCad, MechanicalParams):
    pass


@dataclass(frozen=True)
class Asset:
    part_id: str
    file_name: str
    sha256: str
    rotation_deg: float
    fixture: bool
    step: bytes

    def describe(self) -> dict:
        return {"partId": self.part_id, "fileName": self.file_name, "sha256": self.sha256,
                "rotationDeg": self.rotation_deg, "fixture": self.fixture}


def read_asset(path: Path, part_id: str, rotation_deg: float = 0, fixture: bool = False) -> Asset:
    if path.suffix.lower() not in (".step", ".stp"):
        raise DesignError("invalid_step_extension", "Chọn tệp .step hoặc .stp.")
    try:
        if not path.is_file():
            raise OSError
        with path.open("rb") as file:
            step = file.read(MAX_STEP_BYTES + 1)
    except (OSError, ValueError) as exc:
        raise DesignError("step_read_failed", "Không đọc được tệp STEP.") from exc
    if len(step) > MAX_STEP_BYTES:
        raise DesignError("step_too_large", "Mỗi tệp STEP tối đa 16 MiB.")
    if not step.lstrip().startswith(b"ISO-10303-21;") or not step.rstrip().endswith(b"END-ISO-10303-21;"):
        raise DesignError("invalid_step_file", "Tệp cần có nội dung STEP Part 21 đầy đủ.")
    return Asset(part_id, path.name, sha256(step).hexdigest(), rotation_deg, fixture, step)


class Cad:
    def __init__(self, db: Database, fixtures: Path, mechanical: Mechanical) -> None:
        self.db = db
        self.fixtures = fixtures / "cad"
        self.mechanical = mechanical
        self.cache: tuple[dict, dict] | None = None
        initialize(db, SCHEMA)

    @staticmethod
    def _require_current(conn: Connection, snapshot: Snapshot, params: ReadCad) -> int:
        revision = conn.execute("SELECT head_id FROM study WHERE id = ?", (snapshot.study_id,)).fetchone()[0]
        if revision != params.expected_revision_id or revision != snapshot.revision_id:
            raise DesignError("revision_conflict", "Thiết kế đã thay đổi. Hãy tải lại phiên bản hiện tại.",
                              currentRevisionId=revision)
        version = conn.execute("SELECT version FROM cad_workspace WHERE id = 1").fetchone()[0]
        if isinstance(params, ChangeCad) and version != params.expected_cad_version:
            raise DesignError("cad_version_conflict", "Mô hình CAD đã thay đổi. Hãy tải lại.",
                              currentCadVersion=version)
        return version

    def _read(self, snapshot: Snapshot, params: ReadCad) -> tuple[int, dict[str, Asset]]:
        with closing(connect(self.db)) as conn:
            begin(conn)
            version = self._require_current(conn, snapshot, params)
            assets = {
                part_id: Asset(part_id, file_name, digest, angle, bool(fixture), step)
                for part_id, file_name, digest, angle, fixture, step in conn.execute(
                    "SELECT part_id, file_name, sha256, rotation_deg, fixture, step FROM cad_asset ORDER BY part_id"
                )
            }
        return version, assets

    def get(self, snapshot: Snapshot, params: ReadCad) -> dict:
        return self._get_geometry(snapshot, params)[0]

    def _get_geometry(self, snapshot: Snapshot, params: ReadCad) -> tuple[dict, dict]:
        with closing(connect(self.db)) as conn:
            begin(conn)
            version = self._require_current(conn, snapshot, params)
        cached = self.cache
        if cached is not None and (cached[0]["revisionId"], cached[0]["cadVersion"]) == (snapshot.revision_id, version):
            return cached
        version, assets = self._read(snapshot, params)
        geometry = self._evaluate(snapshot, version, assets)
        self.cache = geometry
        return geometry

    def engineering(self, snapshot: Snapshot, params: EngineeringCad) -> dict:
        cad, step_shapes = self._get_geometry(snapshot, params)
        scenario = params.model_dump(by_alias=True, include={"scenario_id", "installation_order"})
        result = self.mechanical.evaluate(snapshot, scenario, cad_version=cad["cadVersion"],
                                          step_shapes=step_shapes, assets=cad["assets"])
        with closing(connect(self.db)) as conn:
            begin(conn)
            self._require_current(conn, snapshot, params)
        return result

    def change(self, snapshot: Snapshot, params: ChangeCad) -> dict:
        version, assets = self._read(snapshot, params)
        updated = assets.copy()
        if isinstance(params, ImportStep):
            if all(part.id != params.part_id for part in snapshot.parts):
                raise DesignError("unknown_part", "Không tìm thấy thiết bị để gán STEP.")
            updated[params.part_id] = read_asset(Path(params.path), params.part_id, params.rotation_deg)
        elif isinstance(params, LoadStepFixture):
            for part_id, filename in (("aux-01", "40hc-aux.step"), ("pcs-01", f"40hc-pcs-{params.variant}.step")):
                if part_id in updated and not updated[part_id].fixture:
                    raise DesignError("cad_fixture_would_replace_oem", "Gỡ STEP đã nhập ở PCS và khoang phụ trợ trước khi nạp mẫu.")
                updated[part_id] = read_asset(self.fixtures / filename, part_id, fixture=True)
        elif isinstance(params, RemoveStep):
            updated.pop(params.part_id, None)
        if updated == assets:
            return self.get(snapshot, params)
        if sum(len(asset.step) for asset in updated.values()) > MAX_STUDY_STEP_BYTES:
            raise DesignError("cad_workspace_too_large", "Tổng dữ liệu STEP của hồ sơ tối đa 64 MiB.")
        result, step_shapes = self._evaluate(snapshot, version + 1, updated)
        with closing(connect(self.db)) as conn, conn:
            begin(conn, write=True)
            self._require_current(conn, snapshot, params)
            conn.executemany("DELETE FROM cad_asset WHERE part_id = ?", [(key,) for key in assets.keys() - updated.keys()])
            conn.executemany(
                "INSERT INTO cad_asset VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(part_id) DO UPDATE SET "
                "file_name=excluded.file_name, sha256=excluded.sha256, rotation_deg=excluded.rotation_deg, "
                "fixture=excluded.fixture, step=excluded.step",
                [(key, asset.file_name, asset.sha256, asset.rotation_deg, int(asset.fixture), asset.step)
                 for key, asset in updated.items() if assets.get(key) != asset],
            )
            conn.execute("UPDATE cad_workspace SET version = ? WHERE id = 1", (version + 1,))
        self.cache = (result, step_shapes)
        return result

    @staticmethod
    def _evaluate(snapshot: Snapshot, version: int, assets: dict[str, Asset], *, procedural_only=False,
                  mesh_only=False) -> tuple[dict, dict]:
        result = {"revisionId": snapshot.revision_id, "cadVersion": version, "assets": [], "meshes": [],
                  "projections": {view: {} for view in VIEWS}, "issues": [], "checkedPairs": 0, "candidatePairs": 0,
                  "cadPairs": 0, "contacts": 0}
        procedural_parts = [part for part in snapshot.parts if (part.kind == "cell" or part.cad) and part.id not in assets]
        if not assets and not procedural_parts:
            return result, {}
        from .cad_geometry import CONTACT_TOLERANCE_M, bounds, clash, load_step_with_mesh, mesh, part_shape, projected_edges

        projections = () if mesh_only else VIEWS
        for part in procedural_parts:
            shape = part_shape(part)
            result["meshes"].append({"partId": part.id, **mesh(shape)})
            for view in projections:
                result["projections"][view][part.id] = projected_edges(shape, view)
        if not assets:
            return result, {}

        parts = {part.id: part for part in snapshot.parts}
        shapes = {}
        extents = {}
        display_values = 0
        with TemporaryDirectory(prefix="bess-cad-") as directory:
            for part_id, asset in sorted(assets.items()):
                if part_id not in parts or sha256(asset.step).hexdigest() != asset.sha256:
                    raise DesignError("invalid_cad_asset", "Liên kết CAD hoặc mã băm STEP không hợp lệ.")
                # The STEP reader gets an ASCII basename independent of the OEM filename.
                path = Path(directory) / "model.step"
                path.write_bytes(asset.step)
                try:
                    shape, triangles = load_step_with_mesh(path, parts[part_id].position, asset.rotation_deg)
                    outline = {view: projected_edges(shape, view) for view in projections}
                    extents[part_id] = bounds(shape)
                except (ValueError, RuntimeError) as exc:
                    raise DesignError("invalid_step_geometry", f"{parts[part_id].label}: {exc}") from exc
                display_values += len(triangles["positions"]) + len(triangles["indices"])
                display_values += sum(len(line) * 2 for lines in outline.values() for line in lines)
                if display_values > MAX_DISPLAY_VALUES:
                    raise DesignError("cad_display_too_large", "Mô hình vượt giới hạn hiển thị CAD. Hãy giản lược STEP rồi nhập lại.")
                shapes[part_id] = shape
                for view, lines in outline.items():
                    result["projections"][view][part_id] = lines
                result["assets"].append(asset.describe())
                result["meshes"].append({"partId": part_id, **triangles})

        if mesh_only:
            return result, shapes

        def parents(part_id: str) -> set[str]:
            ancestors = set()
            while (parent_id := parts[part_id].parent_id) is not None:
                ancestors.add(parent_id)
                part_id = parent_id
            return ancestors

        ancestors = {part_id: parents(part_id) for part_id in parts}
        step_shapes = shapes.copy()
        for part_id, part in parts.items():
            if part_id not in shapes and part.kind != "container" and (part.cad or not procedural_only):
                shapes[part_id] = part_shape(part)
                extents[part_id] = bounds(shapes[part_id])
        for left, right in combinations(sorted(shapes), 2):
            left_cad, right_cad = left in assets, right in assets
            if not (left_cad or right_cad):
                continue
            if (left in ancestors[right] and parts[left].kind != "container" or
                    right in ancestors[left] and parts[right].kind != "container"):
                continue
            result["checkedPairs"] += 1
            result["cadPairs"] += int(left_cad and right_cad)
            a_min, a_max = extents[left]
            b_min, b_max = extents[right]
            if any(high_a + CONTACT_TOLERANCE_M < low_b or high_b + CONTACT_TOLERANCE_M < low_a
                   for low_a, high_a, low_b, high_b in zip(a_min, a_max, b_min, b_max)):
                continue
            result["candidatePairs"] += 1
            try:
                state, volume = clash(shapes[left], shapes[right])
                if not math.isfinite(volume) or state not in ("clear", "contact", "clash"):
                    raise ValueError
            except (ValueError, RuntimeError) as exc:
                raise DesignError("cad_boolean_failed",
                                  f"Không xác minh được giao hình học giữa {parts[left].label} và {parts[right].label}.") from exc
            if state == "contact":
                result["contacts"] += 1
            if state != "clash":
                continue
            subject, obstacle = (right, left) if not left_cad or (right_cad and parts[right].kind == "pcs") else (left, right)
            representation = "solid concept" if procedural_only else "khối minh họa 40HC"
            sources = [f"{assets[key].file_name} (SHA-256 {assets[key].sha256})" if key in assets
                       else f"{parts[key].label} ({representation})" for key in (subject, obstacle)]
            result["issues"].append({
                "id": sha256(f"cad.solid-overlap\0{left}\0{right}".encode()).hexdigest()[:24],
                "ruleId": "cad.solid-overlap", "severity": "error", "entityId": subject,
                "message": f"{parts[subject].label} giao với {parts[obstacle].label}: {volume * 1000:.6g} L.",
                "source": " · ".join(sources), "revisionId": snapshot.revision_id, "verdict": "fail",
                "cad": {"obstacleId": obstacle, "volumeM3": volume},
            })
        return result, step_shapes

    def export(self, snapshot: Snapshot, params: ExportCad) -> str:
        result = self.get(snapshot, params)
        path = Path(params.path)
        if path.suffix.lower() != f".{params.format}":
            raise DesignError("invalid_report_extension", f"Định dạng yêu cầu phần mở rộng .{params.format}.")
        mechanical = self.mechanical.evaluate(snapshot)
        contents = export_design(params.format, snapshot.title, snapshot.revision_id, mechanical["bom"],
                                 [part.model_dump(by_alias=True) for part in snapshot.parts],
                                 result["projections"], result["assets"], cad_version=result["cadVersion"])
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix=".bess-export-", delete=False) as file:
                temporary = Path(file.name)
                file.write(contents)
            os.replace(temporary, path)
        except (OSError, ValueError) as exc:
            raise DesignError("cad_export_failed", "Không thể lưu báo cáo vào vị trí đã chọn.") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return str(path)
