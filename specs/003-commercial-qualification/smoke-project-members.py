"""Drive the built admin renderer through its desktop RPC and a real PostgreSQL test database.

Chromium substitutes the Tauri WebView IPC channel. Authentication, account lookup,
project ACLs and deletion use the production Python desktop adapter and Studio API.
Run with the server dependencies, Playwright and BESS_TEST_POSTGRES_DSN.
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from bess_core.desktop import Desktop
from bess_core.server.api import app
from bess_core.server.auth import bootstrap, start_session
from bess_core.server.database import connect, migrate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    if not (args.assets / "index.html").is_file():
        parser.error("Build the desktop renderer first")
    os.environ["BESS_POSTGRES_DSN"] = os.environ["BESS_TEST_POSTGRES_DSN"]
    os.environ["BESS_BOOTSTRAP"] = uuid4().hex
    migrate()
    bootstrap()
    with connect() as conn:
        session = start_session(conn, conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    headers = {"Authorization": "Bearer " + session["token"]}
    with TestClient(app) as api, TemporaryDirectory() as data:
        title = "Q05 " + uuid4().hex[:8]
        project = api.post("/v1/projects", headers=headers, json={"title": title}).json()["id"]
        member = api.post("/v1/admin/users", headers=headers, json={
            "username": "reviewer-" + uuid4().hex[:10], "projectId": project, "role": "reviewer",
        }).json()
        token = api.post("/v1/auth/activate", json={"code": member["code"], "password": uuid4().hex}).json()["token"]
        reviewer = {"Authorization": "Bearer " + token}
        url = f"/v1/projects/{project}/engineering/get_design_workspace"
        assert api.post(url, json={}, headers=reviewer).status_code == 200
        broker = Desktop(Path(data))
        broker.http.close()
        broker.http = api
        broker.binding = {**session, "serverUrl": "http://testserver", "projectId": project}
        broker.user = session["user"]
        methods = []

        def rpc(command, payload):
            if command != "bess_request":
                return None
            method = payload["method"]
            if not method.startswith("studio_"):
                return None
            if method in {"studio_admin_remove_project_member", "studio_admin_project_members"}:
                methods.append(method)
            return broker.dispatch(method, payload.get("params", {}))

        with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=args.assets)) as web:
            thread = Thread(target=web.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=args.chromium, headless=True)
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.expose_function("qaInvoke", rpc)
                    page.add_init_script("window.isTauri=true;window.__TAURI_INTERNALS__={invoke:window.qaInvoke};")
                    page.goto(f"http://127.0.0.1:{web.server_port}")
                    page.get_by_role("button", name="Quản lý tài khoản").click()
                    page.get_by_text("Quản trị người dùng", exact=True).click()
                    panel = page.get_by_role("region", name="Thành viên dự án")
                    select = panel.get_by_label("Thành viên của " + title)
                    select.select_option(member["user"]["id"])
                    panel.get_by_role("button", name="Thu hồi quyền dự án").click()
                    panel.get_by_role("button", name="Hủy").click()
                    assert api.post(url, json={}, headers=reviewer).status_code == 200
                    panel.get_by_role("button", name="Thu hồi quyền dự án").click()
                    panel.get_by_role("button", name="Xác nhận thu hồi").click()
                    expect(panel.get_by_role("status")).to_contain_text(member["user"]["username"])
                    expect(select.locator(f'option[value="{member["user"]["id"]}"]')).to_have_count(0)
                    assert methods.count("studio_admin_remove_project_member") == 1
                    assert api.post(url, json={}, headers=reviewer).status_code == 403
                    assert api.get("/v1/auth/session", headers=reviewer).status_code == 200
                    browser.close()
            finally:
                web.shutdown()
                thread.join()
        print(json.dumps({"project": project, "cancelledAccess": 200, "revokedAccess": 403,
                          "accountSession": 200, "desktopRpc": methods}))


if __name__ == "__main__":
    main()
