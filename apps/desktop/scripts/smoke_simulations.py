"""Check phase 2 on an isolated Studio instance with loopback CDP enabled."""
import argparse
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright
from smoke_windows import select_panel as panel



def exercise_door(page: Page) -> None:
    page.get_by_role("button", name="Mở cửa", exact=True).press("Enter")
    expect(page.get_by_label("Góc cửa")).to_have_text("105°", timeout=8000)
    page.get_by_role("button", name="Đóng cửa", exact=True).click()
    expect(page.get_by_text("Cửa đã đóng.", exact=True)).to_be_visible(timeout=8000)
    page.get_by_role("checkbox", name="Vật cản mẫu").check()
    page.get_by_role("button", name="Mở cửa", exact=True).click()
    expect(page.get_by_text("Dừng vì chạm vật cản.", exact=True)).to_be_visible(timeout=8000)
    angle = int(page.get_by_label("Góc cửa").inner_text().rstrip("°"))
    assert 0 < angle < 105, angle


def simulations(page: Page, run: bool, output: Path | None) -> None:
    panel(page, "Mô phỏng")
    if run:
        for label in ("PyBaMM", "OpenFOAM"):
            page.get_by_role("button", name=f"Chạy {label}", exact=True).click()
        # The design workbench is usable while the external solvers run.
        panel(page, "Mô hình 3D")
        exercise_door(page)
        if output:
            page.screenshot(path=output / "phase2-door.png", animations="disabled")
        panel(page, "Mô phỏng")

    for label in ("PyBaMM", "OpenFOAM"):
        page.get_by_role("button", name=label).filter(has_not_text="Chạy").click()
        result = page.get_by_test_id(f"result-{label.lower()}")
        expect(result.or_(page.get_by_text("Chạy solver thất bại", exact=True))).to_be_visible(timeout=180_000)
        if not result.is_visible():
            raise AssertionError(page.locator(".simulation-message.failed").inner_text())
        expect(result.locator('[data-status="pass"]').first).to_be_visible()
        expect(result.locator('[data-status="fail"]')).to_have_count(0)
        expect(result.locator('[data-status="insufficient"]').first).to_contain_text("Chưa đủ cơ sở")
        expect(result.get_by_role("img").first).to_be_visible()
        result.locator("summary").click()
        expect(result.locator("details")).to_contain_text("SHA-256 đầu vào:")
        if output:
            page.screenshot(path=output / f"phase2-{label.lower()}.png", animations="disabled")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("exercise", "verify"))
    parser.add_argument("--port", default=9338, type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        (page,) = browser.contexts[0].pages
        revision = page.locator(".revision-label")
        expect(revision).to_have_text("r0", timeout=15_000)
        simulations(page, args.mode == "exercise", args.output)
        expect(revision).to_have_text("r0")
        print(f"Phase 2 Windows {args.mode}: passed")
