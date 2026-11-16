from uuid import uuid4

import pytest


@pytest.mark.parametrize("question", [
    "Giai đoạn 1, chỉ đọc PDF BESS và ảnh. Liệt kê điều kiện để dựng concept.",
    "Chỉ đối chiếu ảnh của tủ BESS và kiểm tra chi tiết bên ngoài.",
    "Only review the BESS drawings and explain how to build the layout.",
])
def test_explicit_review_does_not_start_cad(question):
    pytest.importorskip("psycopg")
    from bess_core.server.graph import route

    assert route({"question": question, "project_kind": "design", "has_concept": True,
                  "has_reference": True, "model": "gpt-6.1-sol"}) == {}


def test_failed_analysis_keeps_receipt_and_stops_later_jobs(monkeypatch):
    pytest.importorskip("psycopg")
    from bess_core.server import concept_analysis

    class Connection:
        queries = []

        def execute(self, sql, args):
            self.queries.append((sql, args))

    stage = []
    closed = []
    monkeypatch.setattr(concept_analysis, "stage", lambda *args, **kwargs: stage.append((args[3], kwargs)))
    monkeypatch.setattr(concept_analysis, "close", lambda *args, **kwargs: closed.append((args[2], kwargs["error"])))
    monkeypatch.setattr(concept_analysis, "finish_run", lambda *_: pytest.fail("Advanced a failed analysis"))
    conn = Connection()
    concept_analysis.finish(conn, {"id": uuid4()}, {"id": 1}, {"id": uuid4()}, "completed",
                            {"checks": [{"status": "fail", "detail": "Đường PE bị gián đoạn."}]}, None)
    assert conn.queries[0][1][0] == "failed"
    assert conn.queries[0][1][1].obj["checks"][0]["status"] == "fail"
    assert "FROM jobs" in conn.queries[-2][0] and "DELETE FROM jobs" in conn.queries[-1][0]
    assert stage == [("failed", {"error": "Đường PE bị gián đoạn."})]
    assert closed == [("failed", "Đường PE bị gián đoạn.")]


def test_cancelled_openfoam_kills_child_before_return(monkeypatch, tmp_path):
    from bess_core.integrations import openfoam_cooling as foam
    from bess_core.models import DesignError

    class Child:
        killed = False
        reaped = False

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def communicate(self, timeout=None):
            if self.killed:
                self.reaped = True
                return "", ""
            raise foam.subprocess.TimeoutExpired("solver", timeout)

        def kill(self):
            self.killed = True

    child = Child()
    status = iter([False, True])
    monkeypatch.setattr(foam.subprocess, "Popen", lambda *_, **__: child)
    with pytest.raises(DesignError, match="Đã dừng") as stopped:
        foam._run(tmp_path, "solver", timeout=30, cancelled=lambda: next(status))
    assert stopped.value.code == "lease_lost" and child.killed and child.reaped
