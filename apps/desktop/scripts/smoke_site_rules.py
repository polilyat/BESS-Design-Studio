"""Verify site rules and their live diagnostics in the Windows desktop fixture."""

import argparse
import math
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from smoke_research import browse_dossier
from smoke_windows import select_panel, select_wire


SOURCE = "vn-pccc-decree-amendment"
RULE = "site.pccc-design-packet"


def open_dossier(page, city, host, *, create=False):
    select_panel(page, "Hồ sơ áp dụng")
    panel = page.get_by_role("region", name="Hồ sơ áp dụng").get_by_role("tabpanel")
    if create:
        panel.get_by_label("Tỉnh hoặc thành phố").fill(city)
        panel.get_by_role("button", name="Tra cứu quy chuẩn và PCCC").click()
    browse_dossier(panel, city, host)
    panel.get_by_label("Chọn nguồn").select_option(SOURCE)
    return panel


def review_source(panel):
    expect(panel.get_by_role("button", name="Ghi vào hồ sơ áp dụng", exact=True)).to_have_count(0)
    panel.get_by_label("Điều khoản đã đối chiếu").fill("Điều 11")
    panel.get_by_label("Ghi chú duyệt").fill("Chỉ dùng để nghiệm thu mẫu 40HC.")
    panel.get_by_role("button", name="Duyệt điều khoản", exact=True).click()
    panel.get_by_role("button", name="Ghi vào hồ sơ áp dụng", exact=True).click()


def problems(page):
    return page.locator(".problem-record").filter(has_text=RULE)


def run(page, screenshot):
    expect(page.locator(".revision-label")).to_have_text("r0")
    panel = open_dossier(page, "Hà Nội", "hanoi.gov.vn", create=True)
    review_source(panel)
    select = panel.get_by_role("button", name="Chọn hồ sơ này cho dự án")
    select.click()
    panel.get_by_role("button", name="Bật phép kiểm", exact=False).click()
    issue = problems(page)
    expect(issue).to_contain_text("Chưa đủ cơ sở")
    expect(issue).to_contain_text("Điều 11")
    expect(issue).to_contain_text("Điều 15")
    expect(issue).to_contain_text("trang 7")
    expect(issue.get_by_role("button", name="Mở nguồn Điều 11", exact=False)).to_be_visible()
    issue.locator(".issue-row").press("Enter")
    expect(page.locator(".inspector-heading .mono")).to_have_text("container-40hc")
    panel.get_by_role("button", name="Ghi bộ hồ sơ mẫu").click()
    expect(issue).to_have_count(0)
    select_panel(page, "Mô hình 3D")
    select_wire(page)
    page.get_by_role("button", name="Nâng tuyến 0,5 m").click()
    expect(issue).to_contain_text("bố trí trước")
    expect(page.locator(".revision-label")).to_have_text("r0")

    # Each edit crosses the recorded geometry, producing or clearing the site issue.
    y = page.get_by_role("textbox", name="Điểm 1, Y")
    times = page.evaluate("""async () => {
      const remove = count => {
        for (let i = 0; i < count; ++i)
          document.querySelector('button[aria-label="Xóa điểm 1"]').click();
      };
      const cycle = (expected, mutate) => new Promise((resolve, reject) => {
        const start = performance.now();
        const observer = new MutationObserver(() => {
          const status = document.querySelector('.statusbar').textContent;
          const found = [...document.querySelectorAll('.issue-row')]
            .some((row) => row.textContent.includes('site.pccc-design-packet'));
          if (!status.includes('ĐANG KIỂM') && found === expected) {
            observer.disconnect();
            clearTimeout(deadline);
            resolve(performance.now() - start);
          }
        });
        const deadline = setTimeout(() => { observer.disconnect(); reject(Error('Site rule timed out')); }, 3000);
        observer.observe(document.querySelector('.studio'), {subtree:true, childList:true, characterData:true});
        mutate();
      });
      const times = [];
      for (let i = 0; i < 12; ++i) {
        times.push(await cycle(false, () => {
          remove(1);
          return queueMicrotask(() => remove(1));
        }));
        times.push(await cycle(true, () =>
          [...document.querySelectorAll('button')].find(b => b.textContent.includes('Nâng tuyến 0,5 m')).click()));
      }
      return times;
    }""")
    p95 = sorted(times)[math.ceil(.95 * len(times)) - 1]
    print(f"Site-rule diagnostic latency: n={len(times)}, p95 {p95:.1f} ms, max {max(times):.1f} ms")
    assert p95 < 300
    expect(y).to_have_value("1.75")
    if screenshot:
        page.screenshot(path=screenshot, animations="disabled")
    page.get_by_role("button", name="Áp dụng", exact=True).click()
    expect(page.locator(".revision-label")).to_have_text("r1")
    expect(issue).to_contain_text("bố trí trước")

    hcmc = open_dossier(page, "Hồ Chí Minh", "hochiminhcity.gov.vn", create=True)
    review_source(hcmc)
    hcmc.get_by_role("button", name="Chọn hồ sơ này cho dự án").click()
    expect(issue).to_have_count(0)
    hcmc.get_by_role("button", name="Bật phép kiểm", exact=False).click()
    expect(issue).to_contain_text("Chưa ghi hồ sơ mẫu")
    hcmc.get_by_role("button", name="Ghi bộ hồ sơ mẫu").click()
    expect(issue).to_have_count(0)
    hcmc.get_by_role("button", name="Loại nguồn", exact=True).click()
    expect(hcmc.get_by_text("Tạm dừng", exact=True)).to_be_visible()
    expect(issue).to_have_count(0)


def verify(page):
    expect(page.locator(".revision-label")).to_have_text("r1")
    panel = open_dossier(page, "Hồ Chí Minh", "hochiminhcity.gov.vn")
    expect(panel.get_by_text("Tạm dừng", exact=True)).to_be_visible()
    expect(panel.locator(".research-verdict")).to_contain_text("Đã loại")
    expect(problems(page)).to_have_count(0)
    panel = open_dossier(page, "Hà Nội", "hanoi.gov.vn")
    panel.get_by_role("button", name="Chọn hồ sơ này cho dự án").click()
    panel.get_by_role("button", name="Bật phép kiểm", exact=False).click()
    expect(problems(page)).to_contain_text("bố trí trước")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("--port", default=9340, type=int)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        (page,) = browser.contexts[0].pages
        if args.mode == "run":
            run(page, args.screenshot)
        else:
            verify(page)
        print(f"Phase 4 Windows {args.mode}: passed")
