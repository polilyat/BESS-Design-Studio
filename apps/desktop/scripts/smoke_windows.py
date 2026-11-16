"""Exercise an isolated Studio WebView2 instance via its loopback CDP port."""
import argparse
import math
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright


def expect_cable(page: Page, values: tuple[str, ...]) -> None:
    metrics = page.locator(".metrics dd")
    expect(metrics).to_have_text(list(values))


def select_panel(page: Page, name: str) -> None:
    nav = page.get_by_role("navigation", name="Các bảng kỹ thuật")
    button = nav.get_by_role("button", name=name, exact=True)
    if not button.is_visible():
        nav.get_by_role("button", name="Thêm công cụ", exact=True).click()
    button.click()


def select_wire(page: Page) -> None:
    edge = page.get_by_test_id("schematic-edge-dc-link-01")
    box = edge.bounding_box()
    assert box is not None
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page.locator(".inspector-heading .mono")).to_have_text("dc-link-01")


def select_3d_wire(page: Page) -> None:
    page.get_by_role("button", name="Đặt lại góc nhìn").click()
    bounds = page.get_by_test_id("container-scene").locator("canvas").bounding_box()
    assert bounds is not None
    # Project the reference cable midpoint from the default orthographic view.
    horizontal = math.hypot(13, 15)
    depth = math.hypot(horizontal, 9)
    camera_right = (15 / horizontal, 0, -13 / horizontal)
    camera_up = (-9 * 13 / (depth * horizontal), horizontal / depth, -9 * 15 / (depth * horizontal))
    target_offset = (5.5, 0.25, 1.2)
    scale = bounds["height"] / (2 * max(4, 7 * bounds["height"] / bounds["width"]))
    page.mouse.click(
        bounds["x"] + bounds["width"] / 2 + scale * math.sumprod(camera_right, target_offset),
        bounds["y"] + bounds["height"] / 2 - scale * math.sumprod(camera_up, target_offset),
    )
    expect(page.locator(".inspector-heading .mono")).to_have_text("dc-route-01")


def exercise(page: Page) -> None:
    expect(page.locator(".revision-label")).to_have_text("r0")
    select_panel(page, "Thuộc tính")
    expect_cable(page, ("2 m", "3,648 mΩ", "0,07296 V", "1,4592 W"))
    page.get_by_role("button", name="Rack 01", exact=True).click()
    select_panel(page, "Sơ đồ điện")
    select_wire(page)
    select_3d_wire(page)
    select_panel(page, "Bảng cáp")
    selected_row = page.locator(".data-table tbody tr.selected")
    expect(selected_row).to_contain_text("3,648 mΩ")
    cable = selected_row.get_by_role("button", name="DC+ cable route")
    cable.focus()
    cable.press("Enter")
    expect(page.locator(".inspector-heading .mono")).to_have_text("dc-route-01")
    select_panel(page, "Vấn đề")
    select_panel(page, "Quy chuẩn")
    expect(page.locator(".standard-record")).to_have_count(29)
    select_panel(page, "Thuộc tính")

    endpoint = page.get_by_role("combobox", name="Đầu đến")
    endpoint.select_option("pcs-01-dc-minus")
    issue = page.locator(".issue-row").filter(has_text="erc.polarity")
    expect(issue).to_contain_text("Không đạt")
    expect(page.locator(".revision-label")).to_have_text("r0")
    issue.focus()
    issue.press("Enter")
    expect(page.locator(".inspector-heading .mono")).to_have_text("pcs-01-dc-minus")
    select_wire(page)
    endpoint.select_option("pcs-01-dc-plus")
    expect(issue).to_have_count(0)

    page.get_by_role("button", name="Nâng tuyến 0,5 m").click()
    expect_cable(page, ("3 m", "5,372 mΩ", "0,10744 V", "2,1488 W"))
    y = page.get_by_role("textbox", name="Điểm 1, Y")
    y.fill("bad")
    expect(page.get_by_role("alert").filter(has_text="tọa độ hữu hạn")).to_be_visible()
    expect(page.get_by_role("button", name="Áp dụng", exact=True)).to_be_disabled()
    y.fill("1.31")
    y.fill("1.29")
    y.fill("1.25")
    expect(page.locator(".issue-row").filter(has_text="route.coincident-points")).to_contain_text("Chưa đủ cơ sở")
    expect(page.locator(".revision-label")).to_have_text("r0")

    samples = measure_diagnostics(page)
    p95 = sorted(samples)[math.ceil(len(samples) * 0.95) - 1]
    print(f"Windows WebView2: {len(samples)} samples, p95 {p95:.1f} ms, max {max(samples):.1f} ms")
    assert p95 <= 300
    y.fill("1.75")
    expect_cable(page, ("3 m", "5,372 mΩ", "0,10744 V", "2,1488 W"))
    page.get_by_role("button", name="Áp dụng", exact=True).click()
    verify_saved(page)
    expect(page.locator(".inspector-heading .mono")).to_have_text("dc-link-01")


def measure_diagnostics(page: Page) -> list[float]:
    # Start at the DOM input event and stop when the new diagnosis is rendered.
    return page.get_by_role("textbox", name="Điểm 1, Y").evaluate("""async (input) => {
      const times = [];
      const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      for (let i = 0; i < 24; i++) {
        const wantIssue = i % 2 === 1;
        times.push(await new Promise((resolve, reject) => {
          const started = performance.now();
          const observer = new MutationObserver(() => {
            const currentIssue = [...document.querySelectorAll('.issue-row')]
              .some(row => row.textContent.includes('route.coincident-points'));
            if (currentIssue === wantIssue && !document.querySelector('.statusbar').textContent.includes('ĐANG KIỂM')) {
              observer.disconnect();
              clearTimeout(deadline);
              resolve(performance.now() - started);
            }
          });
          const deadline = setTimeout(() => { observer.disconnect(); reject(Error('Diagnostic timed out')); }, 3000);
          observer.observe(document.querySelector('.studio'), { subtree: true, childList: true, characterData: true });
          set.call(input, wantIssue ? '1.25' : '1.75');
          input.dispatchEvent(new InputEvent('input', { bubbles: true }));
        }));
      }
      return times;
    }""")


def verify_saved(page: Page) -> None:
    expect(page.locator(".revision-label")).to_have_text("r1")
    expect_cable(page, ("3 m", "5,372 mΩ", "0,10744 V", "2,1488 W"))
    expect(page.locator(".issues-total")).to_contain_text("0 mục")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("exercise", "verify"))
    parser.add_argument("--port", type=int, default=9337)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        (page,) = browser.contexts[0].pages
        select_panel(page, "Mô hình 3D")
        expect(page.get_by_test_id("container-scene").locator("canvas")).to_be_visible(timeout=15000)
        exercise(page) if args.mode == "exercise" else verify_saved(page)
        if args.screenshot:
            page.screenshot(path=args.screenshot, animations="disabled")
        print(f"{args.mode}: passed")
