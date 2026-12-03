import json
import os
from hashlib import sha256
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace
from bess_core.storage.local_projects import LocalProjects
from bess_core.storage.solver_jobs import workspace_solver


def request(case="illustrative", **other):
    return {"requestId": uuid4().hex, "caseId": case, "designRevision": 0, "cadRevision": 0} | other


def wait(call, run, state=None):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        snapshot = call("get_solver_job", {"runId": run["runId"]})
        if snapshot["state"] == state or not state and snapshot["state"] not in {"queued", "running"}:
            return snapshot
        sleep(0.02)
    raise AssertionError(snapshot)


def test_local_solver_results_remain_bound_and_exportable(tmp_path):
    local = LocalProjects(tmp_path)
    first, second = local.create_project("Đông"), local.create_project("Tây")
    call = lambda method, body: local.dispatch(first, method, body)
    start = request()
    run = call("start_solver_job", start)
    result = wait(call, run)
    assert result["state"] == "succeeded" and result["sourceKind"] == "synthetic" and not result["solverRun"]
    assert result["result"]["metrics"][0]["value"] == 39.2
    assert call("start_solver_job", start)["runId"] == run["runId"]
    with pytest.raises(DesignError, match="dữ liệu khác"):
        call("start_solver_job", start | {"timeoutSeconds": 1})
    with pytest.raises(DesignError, match="Không tìm thấy"):
        local.dispatch(second, "get_solver_job", {"runId": run["runId"]})
    raw = call("export_solver_job", {"runId": run["runId"], "format": "json"})
    assert raw["sha256"] == sha256(raw["content"].encode()).hexdigest() == result["artifactManifest"][0]["sha256"]
    imported = {"schemaVersion": 1, "sourceLocator": "Test protocol 18, p. 2",
                "measurementBoundary": "Cell fixture A-B", "timeBasis": "Local onset t=0 s", "coverage": "2 of 2 cells",
                "resultSha256": raw["sha256"], "resultJson": raw["content"]}
    declared = wait(call, call("start_solver_job", request("import", imported=imported)))
    assert declared["sourceKind"] == "imported" and declared["solverRun"] is False
    assert declared["measurementBoundary"] == imported["measurementBoundary"]
    wrong = wait(call, call("start_solver_job", request("import", imported=imported | {"resultSha256": "0" * 64})))
    assert wrong["error"]["code"] == "artifact_hash_mismatch"
    saved = call("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    assert saved["designRevision"] == 1
    reopened = LocalProjects(tmp_path)
    stale = reopened.dispatch(first, "get_solver_job", {"runId": run["runId"]})
    assert stale["stale"] and stale["snapshot"]["designRevision"] == 0
    pkg = reopened.dispatch(first, "export_solver_job", {"runId": run["runId"], "format": "package"})
    assert json.loads(pkg["content"]) == stale
    with pytest.raises(DesignError, match="đã thay đổi"):
        call("start_solver_job", request())


def test_cancel_quota_timeout_retry_and_corrupt_artifact(tmp_path, monkeypatch):
    workspace = DesignWorkspace(tmp_path / "test.sqlite")
    call = workspace.dispatch
    saw_stop = Event()
    execute = workspace_solver.execute

    def hold(case, fixtures, interrupted, timeout):
        if case != "illustrative":
            while not interrupted():
                sleep(0.005)
            saw_stop.set()
        return execute("illustrative", fixtures, interrupted, timeout)

    monkeypatch.setattr(workspace_solver, "execute", hold)
    first = call("start_solver_job", request("openfoam", timeoutSeconds=6))
    wait(call, first, "running")
    with pytest.raises(DesignError, match="hai chỗ chạy"):
        call("start_solver_job", request("openfoam"))
    timed = call("start_solver_job", request("simscape", timeoutSeconds=1))
    with pytest.raises(DesignError, match="hai chỗ chạy"):
        call("start_solver_job", request())
    stopped = call("cancel_solver_job", {"runId": first["runId"]})
    assert stopped["state"] == "cancelled" and saw_stop.wait(2)
    assert call("get_solver_job", {"runId": first["runId"]})["state"] == "cancelled"
    assert wait(call, timed)["error"]["code"] == "solver_timeout"

    monkeypatch.setattr(workspace_solver, "execute", lambda *_: {"result": workspace_solver.illustrative() | {"fixtureId": "simscape-three-pouch-thermal"}, "inputSha256": "a" * 64})
    retry_body = {"runId": timed["runId"], "requestId": uuid4().hex}
    retried = wait(call, call("retry_solver_job", retry_body))
    assert retried["state"] == "succeeded" and retried["rootRunId"] == timed["runId"] == retried["retryOf"]
    assert call("retry_solver_job", retry_body)["runId"] == retried["runId"]
    import sqlite3
    with sqlite3.connect(workspace.database) as conn:
        row = conn.execute("SELECT job_json FROM workspace_solver_job WHERE id=?", (retried["runId"],)).fetchone()
        corrupted = json.loads(row[0])
        corrupted["artifactManifest"][0]["sha256"] = "0" * 64
        conn.execute("UPDATE workspace_solver_job SET job_json=? WHERE id=?", (json.dumps(corrupted), retried["runId"]))
    with pytest.raises(DesignError, match="không khớp"):
        call("export_solver_job", {"runId": retried["runId"], "format": "csv"})


@pytest.mark.skipif(not os.environ.get("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
@pytest.mark.parametrize("case_id", ["illustrative", "scipy-3cell"])
def test_solver_jobs_via_api_and_mcp_permissions(monkeypatch, case_id):
    from fastapi.testclient import TestClient

    from bess_core.desktop import api as invoke_api
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.c1_mcp import Session
    from bess_core.server.database import connect, migrate

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", uuid4().hex)
    if case_id == "scipy-3cell":
        pytest.importorskip("scipy")
        monkeypatch.setenv("BESS_WORKSPACE_SOLVER_QUEUE", "external")
    else:
        monkeypatch.setenv("BESS_WORKSPACE_SOLVER_QUEUE", "inline")
    migrate()
    bootstrap()
    with connect() as conn:
        admin = start_session(conn, conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    client = TestClient(app)
    auth = {"Authorization": "Bearer " + admin["token"]}

    def post(path, body, headers=auth, status=200):
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == status, (path, response.text)
        return response.json()

    first = post("/v1/projects", {"kind": "design", "title": "QA Jobs Đông"})["id"]
    second = post("/v1/projects", {"kind": "design", "title": "QA Jobs Tây"})["id"]

    def account(role):
        invite = post("/v1/admin/users", {"username": "qa-jobs-" + uuid4().hex, "role": role, "projectId": first})
        return post("/v1/auth/activate", {"code": invite["code"], "password": "qa-" + uuid4().hex}, {})["token"]

    viewer, editor = account("viewer"), account("editor")
    base = f"/v1/projects/{first}/engineering/"
    call = lambda method, body: post(base + method, body)
    post(base + "start_solver_job", request(), {"Authorization": "Bearer " + viewer}, 403)

    def mcp_call(token, name, args):
        session = Session(lambda method, body: invoke_api(client, "http://testserver", base + method, body, token))
        session.respond('{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}')
        session.respond('{"jsonrpc":"2.0","method":"notifications/initialized"}')
        return session.respond(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args}}))["result"]

    start = request(case_id)
    begun = mcp_call(editor, "start_solver_job", start)["structuredContent"]
    if case_id == "scipy-3cell":
        from bess_core.server.workspace_solver import pending
        assert begun["state"] == "queued" and pending((case_id,), uuid4())
    result = wait(call, begun)
    if case_id == "scipy-3cell":
        assert result["result"]["fixtureId"] == case_id and result["result"]["solver"] == "scipy"
        assert result["executionMode"] == "external-worker" and result["workerId"] and result["solverRun"]
        exported = mcp_call(viewer, "export_solver_job", {"runId": begun["runId"], "format": "json"})["structuredContent"]
        assert sha256(exported["content"].encode()).hexdigest() == exported["sha256"] == result["artifactManifest"][0]["sha256"]
    assert result["state"] == "succeeded"
    assert mcp_call(viewer, "get_solver_job", {"runId": begun["runId"]})["structuredContent"] == result
    assert mcp_call(viewer, "cancel_solver_job", {"runId": begun["runId"]})["structuredContent"]["code"] == "forbidden"
    post(f"/v1/projects/{second}/engineering/get_solver_job", {"runId": begun["runId"]}, status=404)
    post(f"/v1/projects/{second}/engineering/list_solver_jobs", {}, {"Authorization": "Bearer " + editor}, 403)
    assert post(base + "start_solver_job", start, {"Authorization": "Bearer " + editor})["runId"] == begun["runId"]

@pytest.mark.skipif(not os.environ.get("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
def test_workspace_queue_claims_once_and_expires_without_a_publish(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from fastapi.testclient import TestClient

    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.workspace_solver import pending
    from bess_core.storage.solver_queue import claim

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", uuid4().hex)
    monkeypatch.setenv("BESS_WORKSPACE_SOLVER_QUEUE", "external")
    migrate()
    bootstrap()
    with connect() as conn:
        admin = start_session(conn, conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    client = TestClient(app)
    auth = {"Authorization": "Bearer " + admin["token"]}
    project = client.post("/v1/projects", json={"title": "Queue regression", "kind": "design"}, headers=auth).json()["id"]

    def call(method, body):
        result = client.post(f"/v1/projects/{project}/engineering/{method}", json=body, headers=auth)
        assert result.status_code == 200, result.text
        return result.json()

    job = call("start_solver_job", request("openfoam", timeoutSeconds=20))
    assert call("get_solver_job", {"runId": job["runId"]})["state"] == "queued"

    def compete(_):
        with connect() as conn:
            return claim(conn, ("openfoam",), uuid4())

    with ThreadPoolExecutor(max_workers=2) as executor:
        tickets = list(executor.map(compete, range(2)))
    acquired = [ticket for ticket in tickets if ticket and ticket["project_id"] == UUID(project)]
    assert len(acquired) == 1 and acquired[0]["run_id"] == job["runId"]
    with connect() as conn:
        # Simulate expiry of a claimed ticket after the worker process disappears.
        conn.execute("UPDATE workspace_solver_dispatch SET deadline_at=now()-interval '1 second' WHERE run_id=%s",
                     (job["runId"],))
    assert pending(("openfoam",), uuid4())
    expired = call("get_solver_job", {"runId": job["runId"]})
    assert expired["state"] == "failed" and expired["error"]["code"] == "solver_timeout"
    assert not expired.get("artifactManifest")

    invite = client.post("/v1/admin/users", json={"username": "queue-" + uuid4().hex,
                         "projectId": project, "role": "editor"}, headers=auth).json()
    editor = client.post("/v1/auth/activate", json={"code": invite["code"], "password": "qa-" + uuid4().hex}).json()
    queued = client.post(f"/v1/projects/{project}/engineering/start_solver_job", json=request(),
                         headers={"Authorization": "Bearer " + editor["token"]})
    assert queued.status_code == 200, queued.text
    revoke = client.put(f"/v1/projects/{project}/members/{editor['user']['id']}", json={"role": "viewer"}, headers=auth)
    assert revoke.status_code == 200, revoke.text
    assert pending(("illustrative",), uuid4())
    denied = call("get_solver_job", {"runId": queued.json()["runId"]})
    assert denied["state"] == "failed" and denied["error"]["code"] == "worker_permission_revoked"
    assert not denied.get("artifactManifest")


@pytest.mark.parametrize(("case_id", "engine"), [
    ("scipy-thermal", "scipy"), ("scipy-structural", "scipy"), ("scipy-3cell", "scipy"),
    ("scipy-coldplate", "scipy"), ("scipy-64s1p", "scipy"), ("ngspice-3s2p", "ngspice"),
    ("ngspice-4s2p", "ngspice"), ("pybamm-2s1p", "pybamm"), ("ngspice-openfoam", "ngspice-openfoam"),
])
def test_workspace_reference_cases_export_only_the_bound_fixture(tmp_path, monkeypatch, case_id, engine):
    workspace = DesignWorkspace(tmp_path / "project.sqlite")
    output = workspace_solver.illustrative() | {"solver": engine, "fixtureId": case_id}
    monkeypatch.setattr(workspace_solver, "execute", lambda *_: {"result": output, "inputSha256": "f" * 64})
    call = workspace.dispatch
    job = wait(call, call("start_solver_job", request(case_id)))
    assert job["state"] == "succeeded" and job["solverRun"] and job["result"]["fixtureId"] == case_id
    assert job["sourceLocator"].endswith("/" + case_id)
    receipt = call("export_solver_job", {"runId": job["runId"], "format": "json"})
    assert json.loads(receipt["content"]) == job["result"]
    assert receipt["sha256"] == sha256(receipt["content"].encode()).hexdigest()


@pytest.mark.parametrize(("solver", "fixture", "digest"), [
    ("ngspice", "scipy-thermal", "a" * 64),
    ("scipy", "scipy-structural", "a" * 64),
    ("scipy", "scipy-thermal", "missing"),
])
def test_workspace_rejects_unbound_results(tmp_path, monkeypatch, solver, fixture, digest):
    workspace = DesignWorkspace(tmp_path / "project.sqlite")
    wrong = workspace_solver.illustrative() | {"solver": solver, "fixtureId": fixture}
    monkeypatch.setattr(workspace_solver, "execute", lambda *_: {"result": wrong, "inputSha256": digest})
    call = workspace.dispatch
    job = wait(call, call("start_solver_job", request("scipy-thermal")))
    assert job["error"]["code"] == "invalid_result" and "artifactManifest" not in job


@pytest.mark.skipif(os.name != "posix", reason="Native Linux OpenFOAM host")
def test_native_admission_requires_each_binary_and_solver_module(monkeypatch):
    from bess_core.server import workspace_solver as worker

    binaries = {"ngspice", "blockMesh", "checkMesh", "postProcess", "buoyantBoussinesqSimpleFoam"}
    modules = {"numpy", "scipy", "pybamm"}
    monkeypatch.setenv("WM_PROJECT_VERSION", "v2512")
    monkeypatch.setattr(worker.shutil, "which", lambda name: name if name in binaries else None)
    monkeypatch.setattr(os, "access", lambda *_: False)
    monkeypatch.setattr(worker, "find_spec", lambda module: module in modules)
    assert worker.available_cases(worker.ROUTES["openfoam"]) == ("ngspice-openfoam",)
    binaries.update(("bash", "simpleFoam"))
    assert worker.available_cases(worker.ROUTES["openfoam"]) == worker.ROUTES["openfoam"]
    binaries.remove("postProcess")
    assert worker.available_cases(worker.ROUTES["openfoam"]) == ()
    monkeypatch.setattr(os, "access", lambda path, mode: path == "/openfoam/run" and mode == os.X_OK)
    assert worker.available_cases(worker.ROUTES["openfoam"]) == worker.ROUTES["openfoam"]
    binaries.remove("ngspice")
    assert worker.available_cases(worker.ROUTES["openfoam"]) == ("openfoam",)
    assert "ngspice-3s2p" not in worker.available_cases(worker.ROUTES["pybamm"])
    modules.remove("pybamm")
    modules.remove("scipy")
    assert worker.available_cases(worker.ROUTES["pybamm"]) == ()


@pytest.mark.skipif(os.environ.get("BESS_TEST_NATIVE_OPENFOAM") != "1", reason="Configured OpenFOAM v2512")
def test_workspace_poiseuille_runs_native_without_docker(monkeypatch):
    from shutil import which
    monkeypatch.setattr(workspace_solver.shutil, "which", lambda name: None if name == "docker" else which(name))
    assert workspace_solver.native_poiseuille_available()
    output = workspace_solver.openfoam(Path(__file__).resolve().parents[3] / "fixtures", lambda: False, 120)
    assert output["result"]["fixtureId"] == "plane-poiseuille" and output["result"]["solver"] == "openfoam"
    checks = {row["id"]: row["status"] for row in output["result"]["checks"]}
    assert checks == {"cfd.completed-meshes": "pass", "cfd.steady": "pass", "cfd.conservation": "pass",
                      "cfd.analytical": "pass", "cfd.mesh-refinement": "pass", "cfd.physical-validation": "insufficient"}


@pytest.mark.skipif(not os.environ.get("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")
def test_unfiltered_worker_preserves_matlab_jobs_and_routes_imports(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    import sys
    from bess_core.server import __main__ as cli, workspace_solver as worker
    from bess_core.storage.solver_queue import PORTABLE_IMPORT

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", uuid4().hex)
    monkeypatch.setenv("BESS_WORKSPACE_SOLVER_QUEUE", "external")
    migrate()
    bootstrap()
    with connect() as conn:
        admin = start_session(conn, conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    client = TestClient(app)
    auth = {"Authorization": "Bearer " + admin["token"]}
    project = client.post("/v1/projects", json={"title": "Import routing", "kind": "design"}, headers=auth).json()["id"]

    def call(method, body):
        response = client.post(f"/v1/projects/{project}/engineering/{method}", headers=auth, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    # Default service handles ordinary jobs, leaving MATLAB tickets for a compatible host.
    monkeypatch.setenv("BESS_MATLAB_EXE", str(tmp_path / "missing-matlab"))

    class Idle(Exception):
        pass

    def stop_when_idle(_duration):
        raise Idle

    monkeypatch.setattr(worker, "sleep", stop_when_idle)
    monkeypatch.setattr(sys, "argv", ["worker", "workspace-solver-worker"])
    matlab = call("start_solver_job", request("simscape", timeoutSeconds=120))
    illustrative = call("start_solver_job", request("illustrative"))
    with pytest.raises(Idle):
        cli.main()
    assert call("get_solver_job", {"runId": illustrative["runId"]})["state"] == "succeeded"
    with connect() as conn:
        ticket = conn.execute("SELECT worker_id FROM workspace_solver_dispatch WHERE run_id=%s",
                              (matlab["runId"],)).fetchone()
        assert ticket and ticket["worker_id"] is None
    assert call("get_solver_job", {"runId": matlab["runId"]})["state"] == "queued"

    for engine, dispatch in (("scipy", PORTABLE_IMPORT), ("simscape", "import")):
        value = json.dumps(workspace_solver.illustrative() | {"solver": engine}, ensure_ascii=False)
        imported = {"schemaVersion": 1, "sourceLocator": "QA result", "measurementBoundary": "2 cells",
                    "timeBasis": "s", "coverage": "all", "resultJson": value,
                    "resultSha256": sha256(value.encode()).hexdigest()}
        started = call("start_solver_job", request("import", imported=imported))
        with connect() as conn:
            ticket = conn.execute("SELECT case_id FROM workspace_solver_dispatch WHERE run_id=%s",
                                  (started["runId"],)).fetchone()
            assert ticket["case_id"] == dispatch
            if engine == "scipy":
                # Older releases have a fixed SQL claim set.
                assert not conn.execute("SELECT 1 FROM workspace_solver_dispatch WHERE run_id=%s AND case_id=ANY(%s)",
                                        (started["runId"], ["illustrative", "import", "simscape", "openfoam"])).fetchone()
        with pytest.raises(Idle):
            cli.main()
        job = call("get_solver_job", {"runId": started["runId"]})
        assert job["state"] == "succeeded" and job["result"]["solver"] == engine and job["solverRun"] is False
        assert job["executionMode"] == "external-worker" and job["workerId"]

    # Explicit selection is also the diagnostic path on a host missing the toolbox or licence.
    monkeypatch.setattr(sys, "argv", ["worker", "workspace-solver-worker", "--cases", "simscape"])
    with pytest.raises(Idle):
        cli.main()
    job = call("get_solver_job", {"runId": matlab["runId"]})
    assert job["state"] == "failed" and job["error"]["code"] == "runtime_missing"
