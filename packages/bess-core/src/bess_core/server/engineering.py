import os
from functools import lru_cache
from pathlib import Path

from ..models import DesignError
from ..module_design import blank_module
from ..rpc import Rpc
from ..storage.postgres import ProjectDatabase
from .database import connect, dsn


def fixtures():
    return Path(os.environ.get("BESS_FIXTURES", Path(__file__).resolve().parents[5] / "fixtures"))


@lru_cache(maxsize=32)
def project(project_id):
    with connect() as conn:
        saved = conn.execute("SELECT kind,title FROM projects WHERE id=%s", (project_id,)).fetchone()
    if saved is None:
        raise DesignError("forbidden", "Dự án không tồn tại hoặc bạn không có quyền truy cập.")
    db = ProjectDatabase(dsn(), project_id)
    seed = blank_module(str(project_id), saved["title"]) if saved["kind"] in {"design", "module"} else None
    return Rpc(db, fixtures(), server=True, module_seed=seed)
