"""Exercise phase 6 in an isolated Windows WebView2 session, including native dialogs."""

import argparse
import csv
import re
from pathlib import Path
from shutil import copyfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from pywinauto import Desktop

from smoke_mechanical import inspect_part
from smoke_windows import select_panel


def native_file(button, title, path):
    errors = []

    def pick():
        try:
            dialog = Desktop(backend="uia").window(title=title, class_name="#32770")
            dialog.wait("visible enabled", timeout=20)
            field = dialog.child_window(auto_id="1148", control_type="Edit")
            if not field.exists(timeout=1):
                field = dialog.child_window(auto_id="1001", control_type="Edit")
            field.set_edit_text(str(path))
            Desktop(backend="win32").window(handle=dialog.wrapper_object().handle).child_window(
                control_id=1, class_name="Button"
            ).click()
            dialog.wait_not("visible", timeout=15)
        except Exception as error:
            errors.append(error)

    action = Thread(target=pick, daemon=True)
    action.start()
    button.click()
    action.join(25)
    if errors:
        raise errors[0]
    assert not action.is_alive()


def reports(page, drawing, output):
    for label, extension in (("Xuất PDF", "pdf"), ("Xuất DXF", "dxf"), ("Xuất BOM CSV", "csv")):
        path = output / ("40HC-CAD." + extension)
        if extension == "csv":
            select_panel(page, "BOM")
            panel = page.get_by_role("region", name="Danh mục vật tư")
        else:
            panel = drawing
        button = panel.get_by_role("button", name=label, exact=True)
        native_file(button, "Xuất hồ sơ kỹ thuật", path)
        expect(panel.get_by_role("status").filter(has_text=f"Đã xuất {extension.upper()}.")).to_be_visible(timeout=15_000)
        assert path.is_file()
    pdf = PdfReader(output / "40HC-CAD.pdf", strict=True)
    assert len(pdf.pages) == 3 and "CAD v1" in pdf.pages[0].extract_text()
    assert "TOP_CAD" in (output / "40HC-CAD.dxf").read_text("ascii")
    with (output / "40HC-CAD.csv").open(encoding="utf-8-sig", newline="") as stream:
        assert sum(int(row["quantity"]) for row in csv.DictReader(stream)) == 43


def exercise(page, output):
    select_panel(page, "Bản vẽ")
    drawing = page.get_by_role("region", name="Mô hình CAD STEP")
    exact = page.locator(".issue-row").filter(has_text="cad.solid-overlap")
    drawing.get_by_role("button", name="Nạp mẫu có giao nhau").click()
    expect(exact).to_contain_text("4 L", timeout=20_000)
    exact.click()
    inspect_part(page, "pcs-01")
    exact.locator("..").get_by_role("button", name="Auxiliary compartment", exact=True).click()
    inspect_part(page, "aux-01")
    expect(page.get_by_test_id("container-scene").locator("canvas")).to_be_visible()
    expect(page.locator(".panel-caption").get_by_text("2 STEP", exact=True)).to_be_visible()
    select_panel(page, "Bản vẽ")
    expect(page.get_by_role("group", name="Mặt bằng", exact=True).locator(".engineering-cad-wire")).to_have_count(2)
    page.screenshot(path=output / "40HC-CAD.png")
    reports(page, drawing, output)

    select_panel(page, "Bản vẽ")
    drawing.get_by_role("button", name="Nạp mẫu không giao nhau").click()
    expect(drawing.get_by_text("Không phát hiện giao thể tích", exact=False)).to_be_visible(timeout=15_000)
    expect(exact).to_have_count(0)
    assert "1 phép kiểm giao khối OCCT" in drawing.inner_text()

    drawing.get_by_label("Vị trí gắn STEP").select_option("pcs-01")
    drawing.get_by_label("Yaw quanh Y (°)").fill("15")
    sample = output / "Tệp mẫu PCS.stp"
    copyfile(Path(__file__).resolve().parents[3] / "fixtures/cad/40hc-pcs-clash.step", sample)
    native_file(drawing.get_by_role("button", name="Nhập STEP", exact=True), "Chọn mô hình STEP", sample)
    expect(drawing.get_by_role("button", name=sample.name)).to_be_visible(timeout=15_000)
    expect(drawing.get_by_label("Yaw quanh Y (°)")).to_have_value("15")
    sample.unlink()


def verify(page):
    select_panel(page, "Bản vẽ")
    drawing = page.get_by_role("region", name="Mô hình CAD STEP")
    expect(drawing.get_by_text(re.compile("CAD v3"))).to_be_visible(timeout=15_000)
    drawing.get_by_label("Vị trí gắn STEP").select_option("pcs-01")
    expect(drawing.get_by_role("button", name="Tệp mẫu PCS.stp")).to_be_visible()
    expect(drawing.get_by_label("Yaw quanh Y (°)")).to_have_value("15")
    drawing.get_by_role("button", name="Gỡ STEP", exact=True).click()
    expect(drawing.get_by_text(re.compile("CAD v4"))).to_be_visible(timeout=15_000)
    expect(drawing.get_by_role("button", name="Tệp mẫu PCS.stp")).to_have_count(0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("exercise", "verify"))
    parser.add_argument("--port", type=int, default=9346)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        page = browser.contexts[0].pages[0]
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        expect(page.locator(".titlebar h1")).to_contain_text("40HC", timeout=20_000)
        if args.mode == "exercise":
            exercise(page, args.output)
        else:
            verify(page)
        assert not errors, errors
        print(f"Windows WebView2 CAD {args.mode} passed.")


if __name__ == "__main__":
    main()
