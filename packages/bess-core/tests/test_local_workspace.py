"""A second project must never inherit another local project's state or notes."""

from contextlib import contextmanager
from http import HTTPStatus
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from bess_core.server.local_workspace import LocalProjects, WorkspaceServer


@contextmanager
def desktop_service(root):
    assets = root / "dist"
    assets.mkdir()
    (assets / "index.html").write_text("<title>Studio</title>", encoding="utf-8")
    with WorkspaceServer(0, assets, LocalProjects(root / "projects")) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


class LocalWorkspaceTest(unittest.TestCase):
    def test_two_projects_have_independent_revisions_and_notes(self):
        with TemporaryDirectory() as tmp, desktop_service(Path(tmp)) as base:
            client = build_opener(ProxyHandler({}))

            def call(path, data=None):
                req = Request(base + path, data=None if data is None else json.dumps(data).encode(),
                              headers={"Content-Type": "application/json"})
                with client.open(req, timeout=5) as response:
                    return json.load(response)

            def rpc(project, method, **params):
                return call(f"/api/workspaces/{project}/rpc", {"method": method, "params": params})

            a = call("/api/workspaces", {"title": "Factory east"})["id"]
            b = call("/api/workspaces", {"title": "Battery lab"})["id"]
            self.assertNotEqual(a, b)
            self.assertEqual(len(call("/api/workspaces")), 2)
            sa = rpc(a, "get_design_workspace")
            sb = rpc(b, "get_design_workspace")
            self.assertEqual((sa["design"]["name"], sb["design"]["name"]), ("Factory east", "Battery lab"))
            changed = rpc(a, "import_design_fixture", expectedRevision=sa["revision"], fixture="an-phu-hold")
            self.assertGreater(changed["revision"], sa["revision"])
            self.assertEqual(rpc(b, "get_design_workspace")["design"]["equipment"], [])
            msg = call(f"/api/workspaces/{a}/notes", {"text": "Route needs a second look"})
            self.assertEqual(call(f"/api/workspaces/{a}/notes"), [msg])
            self.assertEqual(call(f"/api/workspaces/{b}/notes"), [])
            with self.assertRaises(HTTPError) as err:
                rpc(a, "check_design_workspace", expectedRevision=sa["revision"])
            self.assertEqual(err.exception.code, HTTPStatus.CONFLICT)
            route = changed["design"]["routes"][0]
            request = {"expectedRevision": changed["revision"], "routeId": route["id"], "waypointIndex": 1,
                       "xMm": route["points"][1]["xMm"], "yMm": route["points"][1]["yMm"] + 120}
            proposal = rpc(a, "preview_design_assistant_waypoint", **request)
            self.assertEqual(rpc(a, "get_design_workspace"), changed)
            saved = rpc(a, "confirm_design_assistant_waypoint", **request, token=proposal["token"])
            self.assertEqual(saved["assistantChange"]["actorId"], "local:engineer")
            self.assertEqual(rpc(a, "get_design_workspace"), saved)
            logged = rpc(a, "record_design_assistant_waypoint_input", expectedRevision=saved["revision"],
                         routeId=route["id"], waypointIndex=2, missingDimensions=["xMm"])
            self.assertEqual(logged["assistantInputRequests"][0]["missingDimensions"], ["xMm"])
            self.assertEqual(rpc(a, "get_design_workspace"), logged)
            self.assertEqual(rpc(b, "get_design_workspace"), sb)
