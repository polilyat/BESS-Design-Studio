"""Check the 40HC engineering views and collision simulation in Windows WebView2."""

import argparse
import math
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from smoke_windows import select_panel


def inspect_part(page, part_id):
    expect(page.locator(".inspector-heading .mono")).to_have_text(part_id)
    expect(page.locator(".tree-row[aria-pressed=true]").first).to_be_visible()


def select_pcs_in_3d(page):
    bounds = page.get_by_test_id("container-scene").locator("canvas").bounding_box()
    assert bounds is not None
    horizontal = math.hypot(13, 15)
    distance = math.hypot(horizontal, 9)
    right = (15 / horizontal, 0, -13 / horizontal)
    up = (-9 * 13 / (distance * horizontal), horizontal / distance, -9 * 15 / (distance * horizontal))
    offset = (6.65, 0.10, 0.73)
    scale = bounds["height"] / (2 * max(4, 7 * bounds["height"] / bounds["width"]))
    page.mouse.click(
        bounds["x"] + bounds["width"] / 2 + scale * math.sumprod(right, offset),
        bounds["y"] + bounds["height"] / 2 - scale * math.sumprod(up, offset),
    )


def exercise(page, output=None):
    expect(page.locator(".titlebar h1")).to_contain_text("40HC", timeout=15_000)
    expect(page.locator(".titlebar .project-id")).to_have_text("40hc-concept")
    expect(page.locator(".project-bar")).to_have_count(0)
    expect(page.get_by_test_id("container-scene").locator("canvas")).to_be_visible()
    expect(page.locator(".revision-label")).to_have_text("r0")

    select_panel(page, "Bản vẽ")
    drawing = page.locator(".engineering-panel")
    expect(drawing.get_by_role("button", name="Mặt bằng", exact=True)).to_be_visible()
    drawing.get_by_role("group", name="Mặt bằng", exact=True).get_by_role("button", name="Rack 05", exact=True).press("Enter")
    inspect_part(page, "rack-05")
    expect(drawing.locator(".engineering-detail")).to_contain_text("1,3 × 2,1 × 0,94 m")
    drawing.get_by_role("button", name="Mặt đứng", exact=True).click()
    expect(drawing.get_by_role("group", name="Mặt đứng", exact=True)).to_be_visible()
    page.get_by_role("button", name="Đặt lại góc nhìn").click()
    select_pcs_in_3d(page)
    inspect_part(page, "pcs-01")
    expect(drawing.locator(".engineering-detail")).to_contain_text("pcs-01")

    select_panel(page, "BOM")
    table = page.locator(".engineering-bom")
    expect(table.locator("caption")).to_contain_text("5 nhóm · 43 mục")
    expect(table.get_by_role("row").filter(has_text="PACK-DEMO")).to_contain_text("35 cái")
    pcs = table.get_by_role("row").filter(has_text="PCS-EXT")
    pcs.locator("summary").click()
    pcs.get_by_role("button", name="pcs-01").click()
    inspect_part(page, "pcs-01")
    expect(drawing.locator(".engineering-detail")).to_contain_text("pcs-01")

    select_panel(page, "Vấn đề")
    select_panel(page, "Lắp đặt")
    panel = page.locator(".engineering-panel")
    stages = panel.locator(".engineering-step-state")
    expect(stages).to_have_text(["Sẵn sàng"] * 3)
    panel.get_by_role("button", name="Phát trình tự").click()
    expect(panel.locator(".engineering-step-button[aria-current=step]")).to_contain_text("PCS", timeout=12_000)
    expect(panel.locator('input[type="range"]')).to_have_value("100", timeout=6000)
    panel.get_by_role("combobox", name="Kịch bản cơ khí").select_option("pcs-first")
    expect(stages).to_have_text(["Sẵn sàng", "Có va chạm", "Chờ bước trước"])
    issue = page.locator(".problem-record").filter(has_text="mechanical.installation-collision")
    expect(issue).to_contain_text("Exterior PCS")
    issue.locator(".issue-row").press("Enter")
    inspect_part(page, "rack-05")
    expect(page.get_by_text("Dừng tại vật cản", exact=True)).to_be_visible()
    if output:
        page.screenshot(path=output / "phase5-installation.png", animations="disabled")
    page.get_by_role("button", name="Thoát mô phỏng", exact=True).click()
    expect(page.get_by_role("button", name="Mở cửa", exact=True)).to_be_visible()
    panel.get_by_role("button", name="Đưa Đưa Rack 05 và 7 pack vào lên").click()
    expect(stages).to_have_text(["Sẵn sàng", "Sẵn sàng", "Có va chạm"])
    expect(panel.get_by_text("Đang xem thứ tự thử trong phiên làm việc.")).to_be_visible()
    expect(issue).to_contain_text("Đặt khoang phụ trợ")
    panel.get_by_role("button", name="Đưa Đặt khoang phụ trợ lên").click()
    expect(stages).to_have_text(["Sẵn sàng"] * 3)
    expect(issue).to_have_count(0)

    panel.get_by_role("combobox", name="Kịch bản cơ khí").select_option("service-conflict")
    maintenance = page.locator(".problem-record").filter(has_text="mechanical.maintenance-overlap")
    expect(maintenance).to_contain_text("Exterior PCS")
    maintenance.locator(".issue-row").press("Enter")
    inspect_part(page, "aux-01")
    expect(page.get_by_role("checkbox", name="Vùng bảo trì")).to_be_checked()
    expect(page.get_by_text("Vùng tháo khoang phụ trợ mở rộng (ca thử)", exact=True)).to_be_visible()
    maintenance.get_by_role("button", name="Exterior PCS", exact=True).click()
    inspect_part(page, "pcs-01")
    expect(page.locator(".revision-label")).to_have_text("r0")
    if output:
        page.screenshot(path=output / "phase5-maintenance.png", animations="disabled")
        select_panel(page, "Bản vẽ")
        select_panel(page, "BOM")
        page.screenshot(path=output / "phase5-drawings.png", animations="disabled")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9341)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        (page,) = browser.contexts[0].pages
        exercise(page, args.output)
        print("Phase 5 Windows: passed")
