from uuid import uuid4

import httpx
import pytest

from bess_core.desktop import Desktop, api
from bess_core.models import DesignError


def broker(project_id, monkeypatch):
    desktop = Desktop.__new__(Desktop)
    desktop.device = str(uuid4())
    desktop.binding = {"token": "session", "projectId": project_id}
    desktop.simscape_supported = True
    requests = []

    def call(path, data=None):
        requests.append((path, data))
        return {"revisionId": "r1"}

    monkeypatch.setattr(desktop, "call", call)
    return desktop, requests


def test_module_run_uses_bound_project_and_device(monkeypatch):
    project_id = str(uuid4())
    desktop, requests = broker(project_id, monkeypatch)
    desktop.dispatch("studio_change_module", {
        "projectId": project_id, "action": "run", "expectedRevisionId": "r1",
        "device": str(uuid4()),
    })
    assert requests == [(f"/v1/projects/{project_id}/module", {
        "action": "run", "expectedRevisionId": "r1", "device": desktop.device,
    })]


def test_module_request_from_closed_project_is_rejected(monkeypatch):
    desktop, requests = broker(str(uuid4()), monkeypatch)
    with pytest.raises(DesignError) as exc:
        desktop.dispatch("studio_get_module", {"projectId": str(uuid4())})
    assert exc.value.code == "project_changed"
    assert not requests


def test_project_create_and_reopen_keep_bound_session(monkeypatch):
    old_id, new_id, other_id = (str(uuid4()) for _ in range(3))
    desktop, _ = broker(old_id, monkeypatch)
    desktop.user = {"id": str(uuid4())}
    desktop.binding.update(serverUrl="https://studio.test", user=desktop.user)
    project = {"id": new_id, "title": "New", "kind": "design", "role": "owner"}
    projects = [{"id": old_id}, project]
    calls = []

    def call(path, data=None):
        calls.append((path, data))
        return project if data is not None else projects

    monkeypatch.setattr(desktop, "call", call)
    monkeypatch.setattr(desktop, "save", lambda binding: setattr(desktop, "binding", binding))
    assert desktop.dispatch("studio_create_project", {"title": "New"})["project"] == project
    assert desktop.binding["projectId"] == new_id
    assert calls == [("/v1/projects", {"title": "New"})]
    with pytest.raises(DesignError) as exc:
        desktop.dispatch("studio_select_project", {"projectId": other_id})
    assert exc.value.code == "forbidden"
    assert desktop.dispatch("studio_select_project", {"projectId": old_id})["projects"] == projects
    assert desktop.binding["projectId"] == old_id and desktop.binding["token"] == "session"

    calls.clear()
    with pytest.raises(DesignError) as exc:
        desktop.dispatch("studio_send", {"projectId": new_id, "text": "From the previous project"})
    assert exc.value.code == "project_changed"
    assert not calls


def test_studio_transport_preserves_errors_and_does_not_follow_redirects():
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path == "/v1/projects":
            return httpx.Response(403, json={"code": "forbidden", "message": "Denied"})
        return httpx.Response(302, headers={"Location": "https://other.test/"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(DesignError) as exc:
            api(client, "https://studio.test", "/v1/projects", token="session")
        assert exc.value.code == "forbidden"
        with pytest.raises(DesignError):
            api(client, "https://studio.test", "/redirect", token="session")

    assert [request.url.host for request in requests] == ["studio.test", "studio.test"]
    assert requests[0].headers["Authorization"] == "Bearer session"
