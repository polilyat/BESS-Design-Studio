"""Read the built project catalog and exercise each available navigation control."""
import argparse
from collections import Counter
import csv
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
INVENTORY = HERE.parent / "002-bess-commercial" / "screen-inventory.csv"


def verify_target(page, destination):
    """Check a control outside the catalog after following its row."""
    if destination == "Danh sách dự án":
        expect(page.get_by_role("heading", name="Dự án thiết kế")).to_be_visible()
        return
    if destination == "Sao lưu và phục hồi hồ sơ kỹ thuật":
        expect(page.locator("details[open] > summary").filter(has_text=destination)).to_be_visible()
        return
    main = {"Digital twin": "Digital twin", "Kho tri thức": "Nguồn kỹ thuật"}
    if destination in main:
        expect(page.get_by_role("main", name=main[destination])).to_be_visible()
        return
    target = {
        "Sơ đồ SLD": ("Chế độ bản vẽ", "Sơ đồ SLD"),
        "Chat dự án": ("Chat cạnh viewer", "Chat dự án"),
        "Kết quả điện": ("Bộ môn", "Điện"),
        "Kết quả nhiệt": ("Bộ môn", "Nhiệt"),
        "Phê duyệt và bàn giao": ("Bảng kỹ thuật", "Phê duyệt"),
    }
    region, button = target.get(destination, ("Bảng kỹ thuật", destination))
    selected = page.get_by_role("navigation", name=region).get_by_role("button", name=button, exact=True)
    expect(selected).to_have_attribute("aria-pressed", "true")


def inspect(page, url, reference):
    summary = page.get_by_text("Danh mục nghiệp vụ", exact=True)
    scope = page.get_by_label("Phạm vi danh mục")
    rows = page.locator(".dw-catalog-list > div")

    def open_catalog():
        page.goto(url)
        summary.click()
        scope.select_option("all")

    open_catalog()
    expect(rows).to_have_count(len(reference))
    observed = rows.evaluate_all("""rows => rows.map(row => ({
        id: row.querySelector('b').textContent,
        title: [...row.querySelector('span').childNodes].filter(n => n.nodeType === Node.TEXT_NODE).map(n => n.textContent).join('').trim(),
        action: row.querySelector('span small').textContent,
        link: row.querySelector('button')?.textContent || null,
        missing: row.lastElementChild.textContent
    }))""")
    results = {}
    if {row["id"] for row in observed} != reference.keys():
        raise AssertionError("Catalog IDs differ from inventory")
    for row in observed:
        identity = row["id"]
        item = reference[identity]
        assert row["title"] == item["Màn hình"] and row["action"] == item["Thao tác trên mẫu"] + " · " + item["Nhóm"], (identity,row)
        result = {"action": item["Thao tác trên mẫu"], "route": "unavailable", "target": None,
                  "actionEvidence": "not-exercised-by-navigation-audit"}
        results[identity] = result
        if row["link"] is None:
            if row["missing"] != "Chưa có đường mở trong workspace này":
                raise AssertionError((identity, row["missing"]))
            continue
        open_catalog()
        control = rows.filter(has=page.get_by_text(identity, exact=True)).get_by_role("button")
        expect(control).to_have_text(row["link"])
        label, destination = row["link"].split(" · ", 1)
        control.click()
        verify_target(page, destination)
        result.update(route={"Mở": "direct", "Mở nghiệp vụ liên quan": "related"}[label],
                      target=destination, destinationVerified=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--core-python", type=Path, required=True)
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fixture = spec_from_file_location("workflows", HERE / "smoke-workflows.py")
    workflows = module_from_spec(fixture)
    fixture.loader.exec_module(workflows)
    with INVENTORY.open(encoding="utf-8-sig", newline="") as stream:
        reference = {r["Mã"]: r for r in csv.DictReader(stream)}
    with workflows.server(str(args.core_python.absolute()), args.assets.resolve()) as base, sync_playwright() as pw:
        url, _, head = workflows.seed(base, "results-ab")
        browser = pw.chromium.launch(executable_path=args.chromium)
        try:
            page = browser.new_page()
            page.goto(url)
            script = page.locator('script[type="module"]').get_attribute("src")
            response = page.request.get(base + script)
            assert response.ok
            digest = hashlib.sha256(response.body()).hexdigest()
            results = inspect(page, url, reference)
        finally:
            browser.close()
    counts = Counter(row["route"] for row in results.values())
    receipt = {"rendererSha256": digest, "projectId": head["projectId"], "revision": head["revision"],
               "fixture": "results-ab", "context": "local workspace", "routeCounts": counts, "screens": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"rendererSha256": digest, "routeCounts": counts, "screens": len(results)}))


if __name__ == "__main__":
    main()
