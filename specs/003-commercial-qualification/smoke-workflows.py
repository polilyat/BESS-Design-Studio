"""Exercise the built desktop through a disposable loopback workspace and Chromium."""
import argparse
from contextlib import contextmanager
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright


@contextmanager
def server(python, assets):
    with tempfile.TemporaryDirectory(prefix="bess-003-") as data:
        proc = subprocess.Popen([python, "-m", "bess_core.server.local_workspace", "--assets", str(assets),
                                 "--data", data, "--port", "0"], stdout=subprocess.PIPE, text=True)
        try:
            message = proc.stdout.readline().strip()
            match = re.fullmatch(r"BESS Design Studio (http://127\.0\.0\.1:\d+)", message)
            if not match:
                raise RuntimeError(f"Workspace failed to start: {message}")
            yield match[1]
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            proc.stdout.close()


def post(url, body):
    request = Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def seed(base, fixture):
    project = post(base + "/api/workspaces", {"title": "Spec 003 · " + fixture})

    def rpc(method, params=None):
        return post(f"{base}/api/workspaces/{project['id']}/rpc", {"method": method, "params": params or {}})

    head = rpc("import_design_fixture", {"expectedRevision": 0, "fixture": fixture})
    return f"{base}/?project={project['id']}", rpc, head


def twin(page, base):
    url, rpc, head = seed(base, "results-ab")
    source = rpc("get_design_twin")["replay"]
    binding = source["bindings"][1]
    stamp = source["frames"][-1]["timestamp"]
    rpc("import_design_twin", {
        "expectedRevision": head["revision"], "boundProjectId": head["projectId"],
        "designRevision": head["designRevision"], "cadRevision": head["cadRevision"],
        "id": "q04-gap", "label": "Q04 · một mẫu", "sourceKind": "synthetic",
        "measurementSource": "QA", "boundary": "Một cảm biến tại tâm cell", "bindings": [binding],
        "frames": [{"timestamp": stamp, "measurements": {binding["sensorId"]: {"quality": "good", "value": 35}}}],
    })
    page.goto(url)
    page.get_by_role("button", name="Nhiệt", exact=True).click()
    page.get_by_role("button", name="Replay", exact=True).click()
    panel = page.get_by_role("region", name="Replay digital twin")
    panel.get_by_label("Bộ replay").select_option("q04-gap")
    expect(panel.get_by_text("Replay thiếu khung tại thời điểm", exact=False)).to_be_visible()
    expect(panel.get_by_role("table")).to_have_count(0)
    panel.get_by_role("button", name="Xem khung đầu của replay").click()
    # The study initially has no explicit cell on some saved workspaces.
    # Select a cell missing from this replay to exercise the independent asset axis.
    page.get_by_role("button", name=re.compile(r"^C01\b")).first.click()
    expect(panel.get_by_text("Replay thiếu ánh xạ cho đối tượng C01.")).to_be_visible()
    expect(panel.get_by_role("table")).to_have_count(0)
    panel.get_by_label("Đối tượng và cảm biến").select_option(binding["assetId"])
    if panel.get_by_role("button", name="Xem khung đầu của replay").is_visible():
        panel.get_by_role("button", name="Xem khung đầu của replay").click()
    expect(panel.get_by_role("table")).to_contain_text(binding["sensorId"])
    expect(panel.get_by_role("table")).to_contain_text("35 °C")

    # Deliver the old backend response after the user has left and reopened Replay.
    held = []
    def delay_one(route):
        request = route.request.post_data_json
        if request["method"] == "get_design_twin" and request["params"].get("replayId") == "q04-gap" and not held:
            held.append((route, route.fetch()))
        else:
            route.continue_()
    rpc_pattern = "**/api/workspaces/*/rpc"
    page.route(rpc_pattern, delay_one)
    with page.expect_request(lambda req: req.url.endswith("/rpc") and req.post_data_json["method"] == "get_design_twin"):
        panel.get_by_role("button", name="Tải lại replay").click()
    page.get_by_role("button", name="Mở nguồn", exact=True).click()
    page.get_by_role("button", name="Replay", exact=True).click()
    expect(panel.get_by_label("Bộ replay")).to_have_value("study-ab")
    late, response = held.pop()
    late.fulfill(response=response)
    page.unroute(rpc_pattern, delay_one)
    expect(panel.get_by_role("table")).to_contain_text("DEMO-C01")

    page.goto(url)
    page.get_by_role("button", name="Digital twin", exact=True).click()
    panel = page.get_by_role("region", name="Replay digital twin")
    panel.get_by_label("Bộ replay").select_option("study-ab")
    panel.get_by_label("Đối tượng và cảm biến").select_option("C04")
    panel.get_by_role("button", name="60 s", exact=True).click()
    context = page.get_by_role("region", name="Ngữ cảnh kỹ thuật")
    expect(context).to_contain_text("DEMO-C04")
    expect(context.locator("time")).to_have_attribute("datetime", source["frames"][1]["timestamp"])
    page.get_by_role("button", name="Nguồn của C04").click()
    sources = page.get_by_role("region", name="Nguồn kỹ thuật theo dự án")
    sources.locator("li button").first.click()
    expect(sources.get_by_role("article", name="Đoạn nguồn")).to_contain_text("Vị trí")
    assert rpc("get_design_workspace")["revision"] == head["revision"]
    print("Q04 PASS: missing instant, missing asset, explicit manual choice, viewer/Chat/source and revision")


def review(page, base, fixture, ready):
    url, rpc, head = seed(base, fixture)
    design = head["design"]
    route = design["routes"][0]
    route["toPortId"] = route["expectedToPortId"]
    saved = rpc("save_design_workspace", {"expectedRevision": head["revision"], "design": design})
    checked = rpc("check_design_workspace", {"expectedRevision": saved["revision"]})
    assert checked["technicalReady"] is ready
    if ready:
        page.goto(url)
        assistant = page.get_by_role("region", name="Trợ lý thiết kế")
        assistant.get_by_role("button", name="Dời điểm neo").click()
        assistant.get_by_label("Tuyến cần dời").select_option(route["id"])
        assistant.get_by_label("Điểm giữa tuyến").select_option("1")
        point = route["points"][1]
        assistant.get_by_label("X đích (mm)").fill(str(point["xMm"] + 100))
        assistant.get_by_label("Y đích (mm)").fill(str(point["yMm"] + 100))
        assistant.get_by_role("button", name="Xem trước trên CAD").click()
        assistant.get_by_role("button", name="Hủy đề xuất").click()
        expect(assistant.get_by_text("Đã hủy đề xuất.", exact=False)).to_be_visible()
        assert rpc("get_design_workspace") == checked
    page.goto(url + "&tab=review")
    note = page.get_by_role("textbox", name="Ý kiến quyết định")
    note.fill("QA Q06 · kiểm hồ sơ theo revision")
    approve = page.get_by_role("button", name="Duyệt kỹ thuật", exact=True)
    accept = page.get_by_role("button", name="Chấp thuận", exact=True)
    expect(accept).to_be_disabled()
    if ready:
        approve.click()
        note.fill("QA Q06 · xác nhận hồ sơ đã duyệt kỹ thuật")
        expect(accept).to_be_enabled()
        accept.click()
        expected = ["approve", "accept"]
    else:
        expect(approve).to_be_disabled()
        page.get_by_role("button", name="Trả về bước 7", exact=True).click()
        expected = ["return"]
    # UI state and storage must both reflect the final acknowledgement before exporting.
    expect(page.get_by_text("Lịch sử quyết định", exact=True)).to_be_visible()
    expect(page.locator("details").filter(has=page.get_by_text("Lịch sử quyết định", exact=True)).locator("p strong")).to_have_count(len(expected))
    final = rpc("get_design_workspace")
    assert [row["action"] for row in final["decisions"]] == expected
    args = {"expectedRevision": final["revision"]}
    record = json.loads(rpc("export_design_workspace", args | {"format": "json"})["content"])
    html = rpc("export_design_workspace", args | {"format": "html"})["content"]
    assert json.loads(unescape(re.search(r"<pre>(.*?)</pre>", html, re.DOTALL)[1])) == record == final
    print(f"{fixture} PASS: project {final['projectId']}, revision {final['revision']}, {expected}, exports agree")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-python", required=True, help="Interpreter with the locked bess-core package")
    parser.add_argument("--assets", type=Path, required=True, help="Built apps/desktop/dist")
    parser.add_argument("--chromium", help="Optional system Chromium executable")
    args = parser.parse_args()
    with server(args.core_python, args.assets.resolve()) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        twin(page, base)
        review(page, base, "an-phu-ready", True)
        review(page, base, "an-phu-hold", False)
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
