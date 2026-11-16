"""Exercise phase 3 using a fresh Windows Studio data directory and loopback CDP."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from smoke_windows import select_panel


def open_research(page):
    select_panel(page, "Hồ sơ áp dụng")
    panel = page.get_by_role("region", name="Hồ sơ áp dụng")
    expect(page.get_by_role("button", name="Quản lý tài khoản", exact=True)).to_be_visible()
    return panel


def browse_dossier(panel, region, host):
    picker = panel.get_by_label("Hồ sơ đã tạo")
    options = picker.locator("option").filter(has_text=region)
    expect(options).to_have_count(1)
    picker.select_option(options.get_attribute("value"))
    expect(panel.get_by_text("Sẵn sàng duyệt", exact=True)).to_be_visible(timeout=120_000)
    sources = panel.get_by_label("Chọn nguồn")
    local = sources.locator("option").filter(has_text=region)
    expect(local.first).to_be_attached()
    for item in local.all():
        sources.select_option(item.get_attribute("value"))
        if host in panel.get_by_label("Địa chỉ nguồn").input_value():
            break
    else:
        raise AssertionError(f"Missing expected official local portal {host}")
    expect(panel.get_by_role("button", name="Duyệt điều khoản")).to_be_disabled()
    expect(panel.get_by_role("button", name="Ghi vào hồ sơ áp dụng")).to_have_count(0)


def verify_applied(panel, exercise):
    sources = panel.get_by_label("Chọn nguồn")
    sources.select_option("vn-pccc-decree-amendment")
    assert "datafiles.chinhphu.vn" in panel.get_by_label("Địa chỉ nguồn").input_value()
    expect(panel.get_by_text("Điều 11", exact=False).filter(has_text="trang 7").first).to_be_visible()
    if exercise:
        expect(panel.get_by_role("button", name="Ghi vào hồ sơ áp dụng")).to_have_count(0)
        panel.get_by_label("Điều khoản đã đối chiếu").fill("Điều 11")
        panel.get_by_label("Ghi chú duyệt").fill("Nghiệm thu luồng duyệt trên hồ sơ thử nghiệm.")
        panel.get_by_role("button", name="Duyệt điều khoản").click()
        expect(panel.get_by_text("Đã duyệt ·", exact=False).last).to_be_visible()
        panel.get_by_role("button", name="Ghi vào hồ sơ áp dụng").click()
    expect(panel.get_by_text("Đã ghi vào hồ sơ áp dụng ·", exact=False)).to_be_visible()
    expect(panel.get_by_role("heading", name="Điều khoản trong hồ sơ áp dụng")).to_be_visible()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("exercise", "verify"))
    parser.add_argument("--port", type=int, default=9338)
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--verify-clause", action="store_true")
    args = parser.parse_args()
    sites = [("Hà Nội", "hanoi.gov.vn"), ("Hồ Chí Minh", "hochiminhcity.gov.vn")]

    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        (page,) = browser.contexts[0].pages
        expect(page.locator(".revision-label")).to_have_text("r0", timeout=15_000)
        panel = open_research(page)
        for city, domain in sites:
            if args.mode == "exercise":
                panel.get_by_label("Tỉnh hoặc thành phố").fill(city)
                panel.get_by_role("button", name="Tra cứu quy chuẩn và PCCC").click()
            browse_dossier(panel, city, domain)
        if args.mode == "exercise":
            panel.get_by_label("Ghi chú duyệt").fill("Đầu mối kiểm thử, cần văn bản chính thức.")
            panel.get_by_role("button", name="Loại nguồn", exact=True).click()
        expect(panel.get_by_text("Đã loại", exact=False).filter(has_text="·").last).to_be_visible()
        if args.verify_clause:
            verify_applied(panel, args.mode == "exercise")
        expect(page.locator(".revision-label")).to_have_text("r0")
        if args.screenshot:
            page.screenshot(path=args.screenshot, animations="disabled")
        print(f"Phase 3 Windows {args.mode}: passed")
