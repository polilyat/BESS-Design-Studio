import json
from contextlib import nullcontext
from uuid import uuid4

import pytest

from bess_core.desktop import Desktop
from bess_core.models import DesignError


def test_remote_model_request_has_no_local_profile(monkeypatch):
    desktop = Desktop.__new__(Desktop)
    desktop.device = str(uuid4())
    project = str(uuid4())
    desktop.binding = {"token": "fixture-token", "projectId": project}
    calls = []

    def call(path, data=None, **options):
        calls.append((path, data))
        if not data:
            return {"model": {"slug": "gpt-6.1-sol", "displayName": "gpt-6.1-sol"}, "nativeSolvers": True}
        return {"id": "run"}

    def local_chat():
        raise AssertionError("Using the worker must not unlock a local OAuth account")

    monkeypatch.setattr(desktop, "call", call)
    monkeypatch.setattr(desktop, "chat", local_chat)
    assert desktop.dispatch("studio_host_runtime", {})["nativeSolvers"]
    assert desktop.dispatch("studio_send", {
        "projectId": project, "clientMessageId": str(uuid4()), "text": "Lập mô hình",
        "model": "gpt-6.1-sol", "effort": "high", "useHostWorker": True,
    }) == {"id": "run"}
    assert calls[0] == (f"/v1/host-runtime?device={desktop.device}", None)
    path, request = calls[1]
    assert path == f"/v1/projects/{project}/runs"
    assert request["device"] == desktop.device
    assert request["useHostWorker"] is True
    assert set(request) == {"clientMessageId", "text", "model", "effort", "device", "useHostWorker"}
    assert request["effort"] == "high"


@pytest.fixture
def worker(monkeypatch):
    pytest.importorskip("psycopg")
    config = dict(userId=uuid4(), device=uuid4(), profile=uuid4(), model="gpt-6.1-sol", nativeSolvers=True)
    monkeypatch.delenv("BESS_HOST_WORKER_FILE", raising=False)
    monkeypatch.setenv("BESS_HOST_WORKER", json.dumps(config, default=str))
    return config


def test_host_affinity_enforced_before_studio_queue(worker):
    from bess_core.server import chat, host_worker

    remote = uuid4()
    request = chat.Send(clientMessageId=uuid4(), text="Lập concept", device=remote, useHostWorker=True)
    assigned = host_worker.assign_model(request, worker["userId"])
    assert (assigned.device, assigned.profile, assigned.model, assigned.effort) == (
        worker["device"], worker["profile"], worker["model"], "xhigh",
    )
    assert not assigned.useHostWorker
    assert (request.device, request.profile) == (remote, None)
    assert host_worker.native_device(worker["userId"], remote) == worker["device"]
    outsider = uuid4()
    assert host_worker.native_device(outsider, remote) == remote
    with pytest.raises(DesignError) as exc:
        host_worker.assign_model(request, outsider)
    assert exc.value.code == "host_worker_unavailable"
    with pytest.raises(DesignError) as exc:
        host_worker.assign_model(request.model_copy(update={"model": "other-model"}), worker["userId"])
    assert exc.value.code == "host_worker_model"
    local = chat.Send(clientMessageId=uuid4(), text="Cục bộ", device=remote)
    assert host_worker.assign_model(local, worker["userId"]) is local


def test_host_runtime_status_requires_session_and_keeps_affinity_private(worker, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from bess_core.server import api

    def authenticate(conn, authorization):
        if authorization is None:
            raise DesignError("unauthorized", "Hãy đăng nhập.")
        return {"id": worker["userId"] if authorization == "Bearer worker-user" else uuid4()}

    monkeypatch.setattr(api, "connect", nullcontext)
    monkeypatch.setattr(api.auth, "authenticate", authenticate)
    client = TestClient(api.app)
    remote = f"/v1/host-runtime?device={uuid4()}"
    assert client.get(remote).status_code == 401
    assert client.get(remote, headers={"Authorization": "Bearer other-user"}).json() is None
    header = {"Authorization": "Bearer worker-user"}
    assert client.get(f"/v1/host-runtime?device={worker['device']}", headers=header).json() is None
    result = client.get(remote, headers=header)
    assert result.status_code == 200
    assert result.json() == {"model": {"slug": "gpt-6.1-sol", "displayName": "gpt-6.1-sol"}, "nativeSolvers": True}
