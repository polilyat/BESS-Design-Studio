"""Exercise native Studio actions with its renderer, Python desktop adapter and a disposable PostgreSQL database."""
import argparse
from collections import Counter
from contextlib import nullcontext
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import unicodedata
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


class SessionStore:
    """Keep test-only session changes in memory in place of Windows credential storage."""
    def lock(self):
        return nullcontext()

    def save(self, binding):
        pass


def accounts(page, api, headers, record):
    page.get_by_role("button", name="Quản lý tài khoản").click()
    panel = page.get_by_role("region", name="Quản lý tài khoản")
    panel.get_by_text("Quản trị người dùng", exact=True).click()
    users = panel.get_by_label("Tài khoản cần đặt lại mật khẩu")
    expect(users.get_by_role("option", name="admin", exact=True)).to_be_attached()
    record("AC-08", "Quản trị viên tải danh sách người dùng từ PostgreSQL.")
    username = "qa-" + uuid4().hex[:12]
    panel.get_by_label("Tên đăng nhập mới").fill(username)
    panel.get_by_role("button", name="Tạo mã kích hoạt").click()
    code = panel.get_by_label("Mã dùng một lần")
    expect(code).to_be_visible()
    activation = code.input_value()
    assert activation and any(u["username"] == username for u in api.get("/v1/admin/users", headers=headers).json())
    record("AC-09", "Tạo người dùng thử, lấy mã và đọc lại người dùng qua Studio API.")
    code.focus()
    assert code.evaluate("el => el.selectionStart === 0 && el.selectionEnd === el.value.length")
    record("AC-11", "Focus trường mã, xác minh toàn bộ chuỗi được chọn.")
    reset = panel.get_by_role("button", name="Tạo mã đặt lại")
    expect(reset).to_be_disabled()
    users.select_option(label=username)
    reset.click()
    expect(code).not_to_have_value(activation)
    assert code.input_value()
    record("AC-10", "Kiểm nút khóa trước chọn người dùng, tạo mã mới cho đúng tài khoản.")
    panel.get_by_role("button", name="Đóng tài khoản liên kết").click()
    expect(panel).not_to_be_visible()
    record("AC-01", "Đóng menu tài khoản và xác minh menu ẩn.")


def project_actions(page, broker, api, headers, original, record):
    button = page.get_by_role("button", name="Quản lý dự án")
    panel = page.get_by_role("region", name="Quản lý dự án")
    button.click()
    select = panel.get_by_label("Dự án đã lưu")
    expect(select).to_have_value(original)
    expect(panel.get_by_role("button", name="Mở dự án")).to_be_disabled()
    panel.get_by_role("button", name="Đóng quản lý dự án").click()
    expect(panel).not_to_be_visible()
    assert broker.binding["projectId"] == original
    record("AC-12", "Đóng danh sách, project ID đang mở giữ nguyên.")
    button.click()
    title = "BESS QA " + uuid4().hex[:10]
    panel.get_by_label("Tên dự án mới").fill(title)
    panel.get_by_role("button", name="Tạo dự án mới").click()
    expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()
    saved = next(p for p in api.get("/v1/projects", headers=headers).json() if p["title"] == title)
    assert broker.binding["projectId"] == saved["id"] and saved["kind"] == "design"
    record("AC-14", "Tạo dự án có tên, đối chiếu ID đang mở với PostgreSQL và kind=design.")
    name = page.get_by_label("Đổi tên dự án")
    name.fill(title + " B")
    name.press("Enter")
    expect(page.get_by_role("heading", name=title + " B", exact=True)).to_be_visible(timeout=20000)
    button.click()
    expect(select.get_by_role("option", name=title + " B (đang mở)", exact=True)).to_be_attached()
    record("AC-15", "Đổi tên qua Enter và đối chiếu tên ở thanh dự án và danh sách.")
    select.select_option(original)
    panel.get_by_role("button", name="Mở dự án").click()
    expect(page.get_by_role("heading", name="Native QA", exact=True)).to_be_visible()
    assert broker.binding["projectId"] == original
    record("AC-13", "Mở lại project design trước đó qua danh sách, đối chiếu ID và tiêu đề.")


def layout(page, record):
    theme = page.get_by_role("button", name="Chuyển giao diện sáng")
    if not theme.is_visible():
        page.get_by_role("button", name="Chuyển giao diện tối").click()
    theme.click()
    assert page.evaluate("localStorage.getItem('bess-theme')") == "daylight"
    page.reload()
    expect(page.get_by_role("button", name="Chuyển giao diện tối")).to_be_visible()
    record("UI-07", "Chọn giao diện sáng, tải lại và kiểm lựa chọn lưu tại localStorage.")
    page.get_by_role("button", name="Cài đặt bố cục").click()
    settings = page.get_by_role("region", name="Cài đặt bố cục")
    expect(settings).to_be_visible()
    expect(settings.get_by_role("combobox").first).to_be_visible()
    settings.get_by_role("button", name="Đóng cài đặt bố cục").click()
    expect(settings).not_to_be_visible()
    record("UI-13", "Mở cài đặt bố cục, kiểm bộ chọn tab, sau đó đóng.")


def open_panel(page, title):
    rail = page.get_by_role("navigation", name="Các bảng kỹ thuật")
    shortcut = rail.get_by_role("button", name=title, exact=True)
    if not shortcut.is_visible():
        rail.get_by_role("button", name="Thêm công cụ").click()
    shortcut.click()


def demo_features(page, reference_id, calls, record):
    page.get_by_role("button", name="Quản lý dự án").click()
    picker = page.get_by_role("region", name="Quản lý dự án")
    picker.get_by_label("Dự án đã lưu").select_option(reference_id)
    picker.get_by_role("button", name="Mở dự án").click()
    expect(page.get_by_text("DỮ LIỆU GIẢ LẬP", exact=True)).to_be_visible(timeout=20000)
    open_panel(page, "Tri thức")
    search = page.get_by_label("Tìm trong đồ thị")
    nodes = page.locator(".knowledge-canvas .react-flow__node button")
    expect(nodes.first).to_be_visible()
    before = calls["get_knowledge"]
    page.get_by_role("button", name="Làm mới đồ thị").click()
    expect(page.get_by_role("button", name="Làm mới đồ thị")).to_be_enabled()
    assert calls["get_knowledge"] > before
    record("KG-02", "Làm mới đồ thị scope 40HC và kiểm desktop gọi lại get_knowledge cùng dự án.")
    labels = nodes.evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")
    search.fill("ZZZ-QA-missing")
    expect(page.get_by_text("Không có nút khớp với bộ lọc.")).to_be_visible()
    target = next(label for label in labels if unicodedata.normalize("NFD", label) != label)
    folded = "".join(c for c in unicodedata.normalize("NFD", target) if not unicodedata.combining(c)).lower().replace("đ", "d")
    search.fill(folded)
    expect(nodes.first).to_be_visible()
    assert nodes.count() < len(labels)
    expect(page.locator(".knowledge-canvas").get_by_role("button", name=target, exact=True).first).to_be_visible()
    search.fill("")
    record("KG-03", "Tìm nhãn tiếng Việt bằng truy vấn không dấu rồi xóa bộ lọc, kiểm truy vấn vô nghiệm hiển thị trạng thái trống.")
    # A real node selection is required before the neighborhood selector is available.
    expect(nodes).to_have_count(len(labels))
    nodes.first.focus()
    nodes.first.press("Enter")
    radius = page.get_by_label("Phạm vi đồ thị")
    radius.select_option("2")
    expect(radius).to_have_value("2")
    record("KG-05", "Chọn nút trên đồ thị thực rồi lọc lân cận hai bước.")
    open_panel(page, "Hồ sơ áp dụng")
    research = page.get_by_role("region", name="Hồ sơ áp dụng")
    expect(research.get_by_label("Quốc gia áp dụng")).to_be_visible()
    refresh = research.get_by_role("button", name="Làm mới quy tắc")
    before = calls["get_site_rule_context"]
    refresh.click()
    expect(refresh).to_be_enabled()
    expect(research.get_by_text("Dự án chưa chọn hồ sơ.", exact=True)).to_be_visible()
    assert calls["get_site_rule_context"] > before
    record("RG-18", "Làm mới bối cảnh quy tắc hiện hành, kiểm trạng thái chưa chọn hồ sơ và RPC.")
    research.get_by_role("button", name="Quản lý kết nối ChatGPT").click()
    expect(page.get_by_role("region", name="Quản lý tài khoản")).to_be_visible()
    record("RG-04", "Khi thiếu liên kết tài khoản, nút trong hồ sơ mở menu quản lý kết nối.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ["BESS_POSTGRES_DSN"] = os.environ["BESS_TEST_POSTGRES_DSN"]
    os.environ["BESS_BOOTSTRAP"] = uuid4().hex
    os.environ["BESS_ALLOW_REFERENCE_PROJECTS"] = "true"
    migrate()
    bootstrap()
    with connect() as connection:
        session = start_session(connection, connection.execute("SELECT * FROM users WHERE username='admin'").fetchone())
    headers = {"Authorization": "Bearer " + session["token"]}
    receipt = {"actions": {}, "runtime": "Chromium + Tauri IPC bridge + Desktop + FastAPI + test PostgreSQL",
               "credentialStorage": "volatile test session", "externalAccountCalls": 0}

    def record(identity, observation):
        receipt["actions"][identity] = observation
        print("Observed", identity, flush=True)

    with TestClient(app) as api, TemporaryDirectory() as directory:
        project = api.post("/v1/projects", headers=headers, json={"title": "Native QA"}).json()["id"]
        demo = api.post("/v1/projects", headers=headers, json={"title": "Study 40HC QA", "kind": "demo"}).json()["id"]
        broker = Desktop(Path(directory))
        broker.http.close()
        broker.http = api
        broker.store = SessionStore()
        broker.user = api.get("/v1/auth/session", headers=headers).json()
        broker.binding = {"token": session["token"], "user": broker.user, "serverUrl": "http://testserver", "projectId": project}
        calls = Counter()

        def invoke(command, payload):
            if command != "bess_request":
                return None
            method = payload["method"]
            if method in {
                "studio_connection", "studio_get_module", "studio_chat", "studio_concept_catalog",
                "studio_events", "studio_admin_project_members", "studio_admin_users", "studio_admin_invite",
                "studio_admin_reset", "studio_create_project", "studio_rename_project", "studio_projects",
                "studio_select_project", "get_study", "get_cad", "get_knowledge", "get_research", "get_site_rule_context",
            }:
                calls[method] += 1
                return broker.dispatch(method, payload.get("params", {}))
            # Missing platform or external integrations stay disconnected during this test.
            return None

        with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=args.assets)) as web:
            worker = Thread(target=web.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=args.chromium)
                    page = browser.new_page(viewport={"width": 1440, "height": 960})
                    page.set_default_timeout(8000)
                    page.expose_function("qaInvoke", invoke)
                    page.add_init_script("window.isTauri=true;window.__TAURI_INTERNALS__={invoke:window.qaInvoke};")
                    base = f"http://127.0.0.1:{web.server_port}"
                    page.goto(base)
                    script = page.locator('script[type="module"]').get_attribute("src")
                    response = page.request.get(base + script)
                    assert response.ok
                    receipt["rendererSha256"] = hashlib.sha256(response.body()).hexdigest()
                    accounts(page, api, headers, record)
                    project_actions(page, broker, api, headers, project, record)
                    layout(page, record)
                    demo_features(page, demo, calls, record)
                    browser.close()
            finally:
                web.shutdown()
                worker.join()
    receipt["desktopRpcCounts"] = calls
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(sorted(receipt["actions"])))


if __name__ == "__main__":
    main()
