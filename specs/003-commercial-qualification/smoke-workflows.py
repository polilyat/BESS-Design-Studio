"""Exercise the built desktop through a disposable loopback workspace and Chromium."""
import argparse
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright


@contextmanager
def server(python, assets, data_dir=None):
    with (tempfile.TemporaryDirectory(prefix="bess-003-") if data_dir is None else nullcontext(data_dir)) as data:
        proc = subprocess.Popen([python, "-m", "bess_core.server.local_workspace", "--assets", str(assets),
                                 "--data", str(data), "--port", "0"], stdout=subprocess.PIPE, text=True)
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


def review(page, base, fixture, ready, evidence_dir=None):
    page.goto(base)
    page.get_by_role("button", name="Dự án", exact=True).click()
    page.get_by_label("Tên dự án", exact=True).fill("Spec 003 · " + fixture)
    page.get_by_role("button", name="Tạo dự án", exact=True).click()
    identity = page.get_by_test_id("design-identity")
    expect(identity).to_be_visible()
    project_id = identity.locator("small").inner_text()
    url = base + "/?project=" + project_id

    def rpc(method, params=None):
        return post(f"{base}/api/workspaces/{project_id}/rpc", {"method": method, "params": params or {}})

    assert rpc("get_design_workspace")["revision"] == 0
    page.get_by_text("Nạp bộ dữ liệu hồi quy").click()
    page.get_by_label("Bộ dữ liệu mẫu").select_option(fixture)
    page.get_by_role("button", name="Nạp bộ dữ liệu", exact=True).click()
    expect(page.get_by_text("Đã nạp bộ dữ liệu mẫu.")).to_be_visible()
    head = rpc("get_design_workspace")
    route = head["design"]["routes"][0]
    page.get_by_role("button", name="Sơ đồ SLD", exact=True).click()
    page.get_by_role("button", name="Chạy kiểm tra", exact=True).click()
    finding = page.locator(".dw-finding").filter(has_text=route["id"]).filter(has_text=route["expectedToPortId"])
    finding.first.click()
    expect(page.get_by_role("navigation", name="Bảng kỹ thuật").get_by_role("button", name="Bảng cáp")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_label("Mã tuyến", exact=True)).to_have_value(route["id"])
    destination = page.get_by_label("Cổng đến thực tế")
    assert destination.input_value() != route["expectedToPortId"]
    destination.select_option(route["expectedToPortId"])
    page.get_by_role("button", name="Áp dụng thông số tuyến").click()
    page.get_by_role("button", name="Xem chênh lệch").click()
    expect(page.get_by_text("Đã tính chênh lệch bản nháp.")).to_be_visible()
    page.get_by_role("button", name="Lưu phiên bản", exact=True).click()
    expect(page.get_by_text("Đã lưu phiên bản thiết kế.")).to_be_visible()
    page.get_by_role("button", name="Chạy kiểm tra", exact=True).click()
    expect(page.get_by_role("heading", name="ERC · 0 lỗi kết nối")).to_be_visible()
    checked = rpc("get_design_workspace")
    assert checked["design"]["routes"][0]["toPortId"] == route["expectedToPortId"]
    assert checked["technicalReady"] is ready
    page.get_by_role("button", name=re.compile("^Tmax ")).click()
    expect(page.get_by_role("button", name="Trường nhiệt", exact=True)).to_have_attribute("aria-pressed", "true")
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
    exported = {fmt: rpc("export_design_workspace", args | {"format": fmt}) for fmt in ("json", "html", "dxf")}
    record = json.loads(exported["json"]["content"])
    html = exported["html"]["content"]
    assert json.loads(unescape(re.search(r"<pre>(.*?)</pre>", html, re.DOTALL)[1])) == record == final
    backup = rpc("backup_local_workspace", args)
    recovered = rpc("reopen_local_backup", {"reference": backup["reference"]})
    assert recovered["projectId"] == final["projectId"] and recovered["revision"] == final["revision"]
    assert recovered["decisionCount"] == len(expected) and recovered["sha256"] == backup["sha256"]
    restored = json.loads(unescape(re.search(r"<pre>(.*?)</pre>", recovered["report"], re.DOTALL)[1]))
    assert restored == final
    if evidence_dir:
        folder = evidence_dir / fixture
        folder.mkdir()
        for fmt, file in exported.items():
            content = file["content"].encode("utf-8")
            assert sha256(content).hexdigest() == file["sha256"] and len(content) == file["byteLength"]
            (folder / ("report." + fmt)).write_bytes(content)
        receipt = {"projectId": final["projectId"], "revision": final["revision"], "decisions": expected,
                   "restored": backup, "exports": {k: {a: v[a] for a in ("sha256", "byteLength")} for k, v in exported.items()}}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        page.screenshot(path=folder / "review.png")
    print(f"{fixture} PASS: project {final['projectId']}, revision {final['revision']}, {expected}, exports agree")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-python", required=True, help="Interpreter with the locked bess-core package")
    parser.add_argument("--assets", type=Path, required=True, help="Built apps/desktop/dist")
    parser.add_argument("--chromium", help="Optional system Chromium executable")
    parser.add_argument("--evidence-dir", type=Path, help="New directory for exports and reopenable test projects")
    args = parser.parse_args()
    if args.evidence_dir:
        args.evidence_dir.mkdir(parents=True, exist_ok=False)
    data = args.evidence_dir / "projects" if args.evidence_dir else None
    with server(args.core_python, args.assets.resolve(), data) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        twin(page, base)
        review(page, base, "an-phu-ready", True, args.evidence_dir)
        review(page, base, "an-phu-hold", False, args.evidence_dir)
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
