"""Create, approve and solve a 2S1P module using the native Windows application."""

import argparse
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from smoke_studio_lan import ipc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9361)
    parser.add_argument("--url", default="https://localhost:8443")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--login-file", type=Path, required=True)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    password = args.login_file.read_text(encoding="utf-8-sig").splitlines()[-1].partition(": ")[2]
    assert password, "Missing password in local login file"

    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        page = browser.contexts[0].pages[0]
        page.set_default_timeout(30_000)
        ipc(page, "studio_connect", {"serverUrl": args.url, "username": args.username, "password": password})
        page.reload()
        title = "Module 2S1P · " + uuid4().hex[:8]
        page.get_by_role("button", name="Mẫu tham khảo", exact=True).click()
        dialog = page.get_by_role("dialog", name="Mở mẫu tham khảo")
        dialog.get_by_role("textbox", name="Tên dự án").fill(title)
        dialog.get_by_role("button", name="Tạo dự án", exact=True).click()
        page.get_by_role("button", name="Tạo đề xuất", exact=True).click()
        project_id = ipc(page, "studio_connection")["projectId"]
        request = {"projectId": project_id}
        page.get_by_role("button", name="Duyệt thiết kế", exact=True).click()
        page.get_by_role("button", name="Chạy Simscape", exact=True).click()
        deadline = monotonic() + 270
        while monotonic() < deadline:
            state = ipc(page, "studio_get_module", request)
            if state["workflow"]["status"] in ("completed", "failed"):
                break
            sleep(1)
        else:
            raise AssertionError("MATLAB worker did not finish within 270 seconds")
        state = ipc(page, "studio_get_module", request)
        workflow = state["workflow"]
        assert workflow["status"] == "completed", workflow.get("error")
        assert workflow["revisionId"] == state["revisionId"] != "r0"
        result = workflow["result"]
        assert len(result["thermalCells"]) == 2
        assert any(item["status"] == "pass" for item in result["checks"])
        assert all(item["status"] != "fail" for item in result["checks"]), result["checks"]
        report = page.get_by_test_id("result-simscape")
        expect(report).to_be_visible()
        expect(report.locator('[data-status="insufficient"]')).to_contain_text("Chưa đủ cơ sở")
        expect(report.get_by_role("img", name="Điện áp module (V) theo s")).to_be_visible()
        page.reload()
        expect(page.get_by_test_id("result-simscape")).to_be_visible()
        assert ipc(page, "studio_get_module", request)["workflow"]["id"] == workflow["id"]
        if args.screenshot:
            page.screenshot(path=args.screenshot, animations="disabled")
        page.get_by_role("button", name="Sửa yêu cầu", exact=True).click()
        page.get_by_label("Thời gian xả (s)").fill("130")
        page.get_by_role("button", name="Tạo đề xuất", exact=True).click()
        page.get_by_role("button", name="Duyệt thiết kế", exact=True).click()
        page.get_by_role("button", name="Chạy Simscape", exact=True).wait_for()
        page.get_by_label("Lượt chạy").select_option(workflow["id"])
        expect(page.get_by_text(f"Kết quả thuộc revision {workflow['revisionId']}.", exact=False)).to_be_visible()
        print(f"{title} | {workflow['revisionId']} | {workflow['caseHash']}", flush=True)
        print([(item["label"], item["value"], item["unit"]) for item in result["metrics"]], flush=True)


if __name__ == "__main__":
    main()
