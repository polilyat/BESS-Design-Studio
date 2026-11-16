"""Verify STEP contact stops, service volumes and issue navigation in Windows WebView2."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from smoke_mechanical import inspect_part
from smoke_windows import select_panel


def expect_contact_x(scene, x):
    field = scene.get_by_label("Điểm tiếp xúc XYZ")
    expect(field).to_be_visible()
    coordinate = field.inner_text().split(" · ")[0].replace(",", ".")
    assert abs(float(coordinate) - x) <= 0.00011


def exercise(page, output):
    select_panel(page, "Bản vẽ")
    drawing = page.get_by_role("region", name="Mô hình CAD STEP")
    drawing.get_by_role("button", name="Nạp mẫu có giao nhau").click()
    expect(drawing.get_by_text("CAD v1", exact=False).first).to_be_visible(timeout=20_000)

    select_panel(page, "Lắp đặt")
    panel = page.locator(".engineering-panel").filter(has=page.get_by_role("combobox", name="Kịch bản cơ khí"))
    stages = panel.locator(".engineering-step-state")
    scenario = page.get_by_role("combobox", name="Kịch bản cơ khí")
    expect(scenario).to_have_value("rack-first", timeout=20_000)
    expect(stages).to_have_text(["Sẵn sàng", "Sẵn sàng", "Có va chạm"])
    expect(panel.get_by_text("CAD v1", exact=False).first).to_be_visible()
    scene = page.get_by_test_id("container-scene")
    transport = panel.locator('input[type="range"]')
    panel.get_by_role("button", name="Phát trình tự").click()
    expect(scene).to_have_attribute("data-contact-marker", "visible", timeout=15_000)
    expect(scene.get_by_text("Dừng tại vật cản", exact=True)).to_be_visible()
    expect(panel.get_by_role("button", name="Phát trình tự")).to_be_visible()
    assert abs(float(transport.input_value()) - 92.59) < 0.02
    assert abs(float(transport.input_value()) - float(transport.get_attribute("max"))) < 1e-9
    expect_contact_x(scene, 5.85)
    issue = page.locator(".problem-record").filter(has_text="mechanical.installation-collision")
    expect(issue).to_contain_text("40hc-aux.step")
    expect(issue).to_contain_text("40hc-pcs-clash.step")
    issue.locator(".issue-row").press("Enter")
    inspect_part(page, "pcs-01")
    if output:
        page.screenshot(path=output / "phase7-first-contact.png", animations="disabled")

    maintenance = page.locator(".problem-record").filter(has_text="mechanical.maintenance-overlap")
    expect(maintenance).to_contain_text("13,6 L")
    maintenance.locator(".issue-row").click()
    inspect_part(page, "aux-01")
    expect(scene.get_by_role("checkbox", name="Vùng bảo trì")).to_be_checked()
    expect(scene.get_by_text("13,6 L", exact=False).first).to_be_visible()
    if output:
        page.screenshot(path=output / "phase7-maintenance.png", animations="disabled")
    maintenance.get_by_role("button", name="Exterior PCS", exact=True).click()
    inspect_part(page, "pcs-01")

    select_panel(page, "Bản vẽ")
    drawing.get_by_role("button", name="Nạp mẫu không giao nhau").click()
    expect(drawing.get_by_text("CAD v2", exact=False).first).to_be_visible(timeout=20_000)
    select_panel(page, "Lắp đặt")
    expect(stages).to_have_text(["Sẵn sàng", "Sẵn sàng", "Sẵn sàng"], timeout=20_000)
    expect(maintenance).to_have_count(0)
    expect(issue).to_have_count(0)
    expect(scene.get_by_label("Điểm tiếp xúc XYZ")).to_have_count(0)

    scenario.select_option("pcs-first")
    expect(stages).to_have_text(["Sẵn sàng", "Có va chạm", "Chờ bước trước"], timeout=20_000)
    panel.get_by_role("button", name="Phát trình tự").click()
    expect(scene).to_have_attribute("data-contact-marker", "visible", timeout=15_000)
    expect(issue).to_contain_text("Exterior PCS")
    assert abs(float(transport.input_value()) - 2.44) < 0.02
    assert abs(float(transport.input_value()) - float(transport.get_attribute("max"))) < 1e-9
    expect_contact_x(scene, 7.55)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9347)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        (page,) = browser.contexts[0].pages
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        expect(page.locator(".titlebar h1")).to_contain_text("40HC", timeout=20_000)
        exercise(page, args.output)
        assert not errors, errors
        print("Phase 7 Windows CAD motion: passed")
