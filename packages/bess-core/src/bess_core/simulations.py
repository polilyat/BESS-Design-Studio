import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import gettempdir
from threading import Lock, Thread
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, FiniteFloat, StringConstraints

from .models import DesignError, Identifier, Model, Point, PositiveNumber
from .storage.database import Database, begin, connect, initialize
from .storage.postgres import ProjectDatabase


Solver = Literal["pybamm", "openfoam", "simscape"]
Label = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Detail = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
Sample = Annotated[list[FiniteFloat], Field(min_length=2, max_length=2)]
SCHEMA = """
CREATE TABLE IF NOT EXISTS simulation_run (
    solver TEXT PRIMARY KEY,
    run_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS simulation_history (
    id TEXT PRIMARY KEY,
    solver TEXT NOT NULL,
    started_at TEXT NOT NULL,
    run_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS simulation_history_started ON simulation_history (started_at DESC, id DESC);
"""


class Source(Model):
    title: Label
    url: Annotated[str, StringConstraints(max_length=2048, pattern=r"^https://[^\s]+$")]


class Metric(Model):
    label: Label
    value: FiniteFloat | Label
    unit: Annotated[str, StringConstraints(max_length=40)]


class Check(Model):
    id: Identifier
    label: Label
    status: Literal["pass", "fail", "insufficient"]
    detail: Detail


class Series(Model):
    id: Identifier
    label: Label
    x_unit: Label
    y_unit: Label
    points: Annotated[list[Sample], Field(min_length=2, max_length=300)]


class ThermalCell(Model):
    id: Identifier
    label: Label
    position: Point
    size: Annotated[list[PositiveNumber], Field(min_length=3, max_length=3)]


class SolverResult(Model):
    solver: Literal["pybamm", "openfoam", "simscape", "scipy", "ngspice", "ngspice-openfoam"]
    solver_version: Label
    fixture_id: Identifier
    provenance: Annotated[list[Source], Field(min_length=1, max_length=16)]
    metrics: Annotated[list[Metric], Field(min_length=1, max_length=40)]
    checks: Annotated[list[Check], Field(min_length=1, max_length=40)]
    series: Annotated[list[Series], Field(min_length=1, max_length=12)]
    thermal_cells: Annotated[list[ThermalCell], Field(max_length=12)] | None = None


class StartSimulation(Model):
    solver: Solver


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def input_digest(paths: list[Path], root: Path) -> str:
    manifest = sorted((path.relative_to(root).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest())
                      for path in paths)
    return hashlib.sha256(json.dumps(manifest, separators=(",", ":")).encode()).hexdigest()


class Simulations:
    """Runs reference fixtures outside the design request loop."""

    def __init__(self, db: Database, fixtures: Path, *, work_dir: Path | None = None) -> None:
        self.db = db
        if work_dir is None:
            work_dir = (Path(gettempdir()) / "bess-studio" / db.schema if isinstance(db, ProjectDatabase)
                        else db.resolve().parent)
        self.work_dir = work_dir
        self.root = fixtures.resolve().parent
        self.fixtures = fixtures.resolve() / "simulation"
        self.guard = Lock()
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            # The bundled DLL search directory must not be inherited by uv and Docker.
            from ctypes import windll
            windll.kernel32.SetDllDirectoryW(None)
        self.running: dict[Solver, dict] = {}
        initialize(db, SCHEMA)
        with self._connect() as conn, conn:
            begin(conn, write=True)
            legacy = conn.execute("SELECT run_json FROM simulation_run AS latest WHERE NOT EXISTS ("
                                  "SELECT 1 FROM simulation_history AS history WHERE history.solver = latest.solver)")
            for (stored,) in legacy.fetchall():
                run = json.loads(stored)
                conn.execute("INSERT INTO simulation_history VALUES (?, ?, ?, ?)",
                             (run["id"], run["solver"], run["startedAt"], stored))

    def _connect(self):
        return closing(connect(self.db))

    def status(self) -> list[dict]:
        with self.guard, self._connect() as conn:
            latest = {solver: json.loads(run) for solver, run in conn.execute(
                "SELECT solver, run_json FROM simulation_run")}
            latest.update(self.running)
            return list(latest.values())

    def get_result(self, run_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT run_json FROM simulation_history WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise DesignError("unknown_simulation", "Không tìm thấy kết quả mô phỏng.")
            return json.loads(row[0])

    def list_results(self) -> list[dict]:
        with self._connect() as conn:
            return [json.loads(row[0]) for row in conn.execute(
                "SELECT run_json FROM simulation_history ORDER BY started_at DESC, id DESC LIMIT 100")]

    def start(self, solver: Solver, study_revision_id: str) -> dict:
        with self.guard:
            if solver in self.running:
                return self.running[solver]
            run = {"id": uuid4().hex, "solver": solver, "state": "running",
                   "startedAt": utc_now(), "studyRevisionId": study_revision_id}
            self.running[solver] = run
            Thread(target=self._finish, args=(solver, run), daemon=True).start()
            return run

    def _finish(self, solver: Solver, run: dict) -> None:
        finished = {**run}
        try:
            result, digest = self._execute(solver)
            finished.update(state="completed", result=result.model_dump(by_alias=True),
                            inputSha256=digest)
        except (DesignError, OSError, ValueError, subprocess.TimeoutExpired) as failure:
            message = str(failure)
            if isinstance(failure, subprocess.TimeoutExpired):
                message = "Ca mô phỏng vượt quá thời gian chờ."
            finished.update(state="failed", error=message[-3000:])
        except Exception:
            logging.exception("Simulation worker failed")
            finished.update(state="failed", error="Không thể đọc kết quả mô phỏng.")
        finished["finishedAt"] = utc_now()
        with self.guard:
            try:
                self.record_result(finished)
            except Exception:
                logging.exception("Cannot save simulation result")
                self.running[solver] = {**finished, "state": "failed", "error": "Không lưu được kết quả mô phỏng."}
                return
            self.running.pop(solver)

    def record_result(self, run: dict) -> dict:
        solver = StartSimulation.model_validate({"solver": run["solver"]}).solver
        if run["state"] not in ("completed", "failed") or not run.get("finishedAt"):
            raise ValueError("A simulation result must be terminal")
        payload = json.dumps(run, ensure_ascii=False, allow_nan=False)
        with self._connect() as conn, conn:
            begin(conn, write=True)
            prior = conn.execute("SELECT run_json FROM simulation_history WHERE id = ?", (run["id"],)).fetchone()
            if prior:
                return json.loads(prior[0])
            conn.execute("INSERT INTO simulation_history VALUES (?, ?, ?, ?)",
                         (run["id"], solver, run["startedAt"], payload))
            row = conn.execute("SELECT run_json FROM simulation_run WHERE solver = ?", (solver,)).fetchone()
            current = json.loads(row[0]) if row else None
            if current is None or (current["startedAt"], current["id"]) < (run["startedAt"], run["id"]):
                conn.execute("INSERT INTO simulation_run VALUES (?, ?) "
                             "ON CONFLICT(solver) DO UPDATE SET run_json=excluded.run_json", (solver, payload))
        return run

    def _execute(self, solver: Solver) -> tuple[SolverResult, str]:
        if solver == "simscape":
            from .integrations.simscape import execute

            output = execute(self.root / "fixtures", self.work_dir / "simscape-artifacts")
            return SolverResult.model_validate(output["result"]), output["inputSha256"]
        self.work_dir.mkdir(parents=True, exist_ok=True)
        uv = shutil.which("uv")
        if uv is None:
            raise DesignError("runtime_missing", "Không tìm thấy uv trong PATH. Cài uv rồi mở lại Studio.")
        env = {**os.environ, "PYTHONUTF8": "1"}
        env.pop("PYTHONPATH", None)
        if solver == "pybamm":
            project = self.root / "packages" / "bess-core"
            fixture = self.fixtures / "pybamm.json"
            inputs = [fixture, project / "uv.lock", project / "pyproject.toml",
                      project / "src" / "bess_core" / "pybamm_worker.py"]
            env.update(PYTHONPATH=str(project / "src"),
                       UV_PROJECT_ENVIRONMENT=str(self.work_dir / ".venv-battery"))
            args = ["--project", str(project), "--locked", "--group", "battery",
                    "--no-default-groups", "--python", "3.12",
                    "python", "-m", "bess_core.pybamm_worker"]
        else:
            if shutil.which("docker") is None:
                raise DesignError("runtime_missing", "Không tìm thấy Docker trong PATH. Mở Docker Desktop rồi thử lại.")
            adapter = self.root / "simulation" / "openfoam" / "run.py"
            fixture = self.fixtures / "openfoam"
            inputs = [adapter, *(path for path in fixture.rglob("*") if path.is_file())]
            args = ["--no-project", "--python", "3.12", "python", str(adapter)]
        digest = input_digest(inputs, self.root)
        process = subprocess.run(
            [uv, "run", *args, "--fixture", str(fixture)], cwd=self.work_dir, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
            timeout=900, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if process.returncode:
            raise DesignError("solver_failed", process.stderr.strip()[-2300:] or f"Mã thoát: {process.returncode}")
        payload = json.loads(process.stdout)
        if not isinstance(payload, dict) or str(payload.get("solver", "")).lower() != solver:
            raise DesignError("invalid_result", "Kết quả không khớp solver đã yêu cầu.")
        result = SolverResult.model_validate({**payload, "solver": solver})
        if digest != input_digest(inputs, self.root):
            raise DesignError("invalid_result", "Không thể xác nhận solver hoặc đầu vào của kết quả.")
        return result, digest
