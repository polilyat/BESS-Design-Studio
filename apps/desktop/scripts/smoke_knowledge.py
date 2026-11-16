"""Confirm the native Knowledge panel and agent artifact on the local Studio stack."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    password = args.password_file.read_text(encoding="utf-8").splitlines()[-1].partition(": ")[2]
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        page = browser.contexts[0].pages[0]
        page.set_default_timeout(30_000)
        page.evaluate("args => window.__TAURI_INTERNALS__.invoke('bess_request', {method:'studio_connect',params:args})",
                      {"serverUrl": "https://localhost:8443", "username": "admin", "password": password})
        page.reload()
        navigation = page.get_by_role("navigation", name="Các bảng kỹ thuật")
        navigation.get_by_role("button", name="Tri thức", exact=True).click()
        graph = page.get_by_role("region", name="Đồ thị tri thức")
        search = graph.get_by_role("searchbox", name="Tìm trong đồ thị")
        search.fill("QCVN 06")
        graph.get_by_role("button", name="An toàn cháy cho nhà và công trình").click()
        details = graph.get_by_role("complementary", name="Chi tiết nút")
        expect(details).to_contain_text("QCVN 06:2022/BXD")
        expect(details.get_by_role("button", name="Mở nguồn")).to_be_visible()
        search.fill("Thiết kế hệ thống BESS")
        graph.get_by_role("button", name="Thiết kế hệ thống BESS").press("Enter")
        details.get_by_role("button", name="Đọc tài liệu").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("40HC", timeout=35000)
        dialog.get_by_role("button", name="Đóng tài liệu").click()
        search.fill("")
        navigation.get_by_role("button", name="Chat", exact=True).click()
        chat = page.get_by_role("region", name="Chat", exact=True)
        composer = chat.get_by_role("textbox", name="Tin nhắn cho agent")
        composer.fill("/knowledge Rack 05")
        expect(chat.get_by_role("button", name="Gửi tin nhắn")).to_be_enabled(timeout=30000)
        composer.press("Enter")
        chat.get_by_role("button", name="Mở nút Tri thức").last.click()
        expect(details).to_contain_text("RACK-7", timeout=30000)
        expect(details).to_contain_text("Chưa xác nhận")
        expect(graph.get_by_role("combobox", name="Phạm vi đồ thị")).to_have_value("1")
        graph.get_by_role("combobox", name="Phạm vi đồ thị").select_option("2")
        if args.screenshot:
            graph.get_by_role("button", name="Fit View").click()
            page.wait_for_timeout(350)
            page.screenshot(path=args.screenshot, animations="disabled")
        details.get_by_role("button", name="Mở trong Studio").click()
        expect(page.get_by_role("tab", name="Mô hình 3D")).to_have_attribute("aria-selected", "true")
        page.evaluate("window.__TAURI_INTERNALS__.invoke('bess_request', {method:'studio_sign_out',params:{forgetServer:true}})")
        print("Knowledge panel, source details, local document and native Chat traversal passed.")


if __name__ == "__main__":
    main()
