"""Check two Windows WebViews using separate profiles against one TLS server."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from smoke_chat_ui import docking
from smoke_windows import select_panel


def ipc(page, method, params=None):
    return page.evaluate("([method, params]) => window.__TAURI_INTERNALS__.invoke('bess_request', {method, params})",
                         [method, params or {}])


def connect(page, url, credentials):
    return ipc(page, "studio_connect", {"serverUrl": url, **credentials})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor-port", type=int, required=True)
    parser.add_argument("--viewer-port", type=int, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--accounts", type=Path, required=True)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    accounts = json.loads(args.accounts.read_text(encoding="utf-8-sig"))
    with sync_playwright() as playwright:
        browsers = [playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}") for port in
                    (args.editor_port, args.viewer_port)]
        editor, viewer = [browser.contexts[0].pages[0] for browser in browsers]
        editor.set_default_timeout(30_000)
        viewer.set_default_timeout(30_000)
        docking(editor)
        assert connect(editor, args.url, accounts["editor"])["projectId"] == accounts["project"]
        assert connect(viewer, args.url, accounts["viewer"])["projectId"] == accounts["project"]
        editor.reload()
        viewer.reload()
        expect(editor.locator(".revision-label")).to_have_text("r0", timeout=30_000)
        expect(viewer.locator(".revision-label")).to_have_text("r0", timeout=30_000)
        select_panel(editor, "Thuộc tính")
        editor.get_by_role("button", name="Nâng tuyến 0,5 m").click()
        editor.get_by_role("button", name="Áp dụng", exact=True).click()
        expect(editor.locator(".revision-label")).to_have_text("r1", timeout=30_000)
        expect(viewer.locator(".revision-label")).to_have_text("r1", timeout=30_000)
        assert ipc(editor, "studio_project_version") == ipc(viewer, "studio_project_version")
        select_panel(editor, "Chat")
        chat = editor.get_by_role("region", name="Chat", exact=True)
        sequence = uuid4().hex[:10]
        question = "Đọc revision QA " + sequence
        composer = chat.get_by_role("textbox", name="Tin nhắn cho agent")
        composer.fill(question)
        composer.press("Enter")
        expect(viewer.get_by_text(question, exact=True)).to_be_visible(timeout=30_000)
        expect(viewer.get_by_role("button", name="Mở revision", exact=False)).to_be_visible(timeout=30_000)
        viewer.reload()
        expect(viewer.get_by_text(question, exact=True)).to_be_visible(timeout=30_000)
        expect(viewer.get_by_role("button", name="Mở revision", exact=False)).to_be_visible(timeout=30_000)
        if args.screenshot:
            viewer.screenshot(path=args.screenshot, animations="disabled")
        print("Two isolated Windows WebViews shared a revision and one Chat transcript over TLS.")


if __name__ == "__main__":
    main()
