"""Run the nine reference jobs and export a saved CAD model through the built renderer."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import runpy
import subprocess

from playwright.sync_api import expect, sync_playwright


CASES = {
    "scipy-thermal": "scipy", "scipy-structural": "scipy", "scipy-3cell": "scipy",
    "scipy-coldplate": "scipy", "scipy-64s1p": "scipy", "ngspice-3s2p": "ngspice",
    "ngspice-4s2p": "ngspice", "pybamm-2s1p": "pybamm", "ngspice-openfoam": "ngspice-openfoam",
}


def download(page, button, destination):
    with page.expect_download() as pending:
        button.click()
    pending.value.save_as(destination)
    return pending.value.suggested_filename, destination.read_bytes()


def run_case(page, rpc, head, case_id, engine, output):
    panel = page.get_by_role("region", name="Lượt tính điện và nhiệt")
    panel.get_by_role("combobox", name=re.compile("^Ca tính")).select_option(case_id)
    panel.get_by_label("Thời gian chờ (s)").fill("240")

    def started(response):
        req = response.request
        return req.method == "POST" and req.url.endswith("/rpc") and req.post_data_json.get("method") == "start_solver_job"

    with page.expect_response(started) as response:
        panel.get_by_role("button", name="Chạy ca đã chọn").click()
    submitted = response.value.json()
    assert response.value.ok and submitted["caseId"] == case_id, submitted
    run_id = submitted["runId"]
    details = panel.locator(".solver-job-details", has=panel.get_by_text(run_id, exact=True))
    state = details.locator("p strong").first
    expect(state).to_have_text(re.compile(r"^(Có kết quả|Lỗi|Đã hủy)$"), timeout=250_000)
    job = rpc("get_solver_job", {"runId": run_id})
    assert job["state"] == "succeeded" and job["solverRun"] and job["sourceKind"] == "calculated", job.get("error")
    assert job["projectId"] == head["projectId"] and job["scope"] == "reference-fixture" and not job["stale"]
    assert all(job["snapshot"][key] == head[key] for key in ("cadRevision", "designRevision"))
    assert re.fullmatch("[0-9a-f]{64}", job["inputSha256"]) and re.fullmatch("[0-9a-f]{64}", job["snapshot"]["sha256"])
    assert job["result"]["solver"] == engine and job["result"]["fixtureId"] == case_id
    assert len(job["result"]["metrics"]) and len(job["result"]["series"])
    statuses = {c["status"] for c in job["result"]["checks"]}
    assert "pass" in statuses and "fail" not in statuses, job["result"]["checks"]
    filename, raw = download(page, details.get_by_role("button", name="JSON dữ liệu"), output / (case_id + ".json"))
    manifest = next(row for row in job["artifactManifest"] if row["name"] == "result.json")
    assert filename == run_id + ".json" and json.loads(raw) == job["result"]
    assert sha256(raw).hexdigest() == manifest["sha256"] and len(raw) == manifest["bytes"]
    return {"caseId": case_id, "runId": run_id, "inputSha256": job["inputSha256"], "snapshot": job["snapshot"],
            "solverVersion": job["result"]["solverVersion"], "export": manifest, "sourceKind": job["sourceKind"]}


def verify_box(stl):
    vertices = [tuple(map(float, line.split()[1:])) for line in stl.read_text("ascii").splitlines()
                if line.lstrip().startswith("vertex ")]
    assert len(vertices) == 36, "Expected 12 triangles from the saved box"
    bounds = [f(row[k] for row in vertices) for f in (min, max) for k in range(3)]
    assert bounds == [-20, 20, 3, 10, 40, 8], bounds
    edges = Counter()
    volume = 0
    for i in range(0, len(vertices), 3):
        a, b, c = vertices[i:i + 3]
        for pair in ((a, b), (b, c), (c, a)):
            edges[tuple(sorted(pair))] += 1
        volume += (a[0] * (b[1]*c[2] - b[2]*c[1]) + a[1] * (b[2]*c[0] - b[0]*c[2])
                   + a[2] * (b[0]*c[1] - b[1]*c[0])) / 6
    assert set(edges.values()) == {2} and math.isclose(abs(volume), 3000, abs_tol=1e-6)
    return {"boundsMm": bounds, "volumeMm3": abs(volume), "triangles": len(vertices) // 3, "closed": True}


def exercise(page, base, post, output):
    project = post(base + "/api/workspaces", {"title": "Spec 003 · solver và CAD"})

    def rpc(method, params):
        return post(f"{base}/api/workspaces/{project['id']}/rpc", {"method": method, "params": params})

    model = {"definitions": [{"id": "case", "label": "Tray", "kind": "part", "sizeMm": [20, 30, 5]}],
             "instances": [{"id": "tray", "definitionId": "case", "positionMm": [10, 20, 3], "yawDeg": 90}]}
    head = rpc("save_design_workspace", {"expectedRevision": 0, "design": {"cadModel": model}})
    page.goto(f"{base}/?project={project['id']}")
    page.get_by_role("button", name="Job mô phỏng", exact=True).click()
    jobs = []
    for case_id, engine in CASES.items():
        jobs.append(run_case(page, rpc, head, case_id, engine, output))
        print(case_id, jobs[-1]["runId"], jobs[-1]["export"]["sha256"], flush=True)
    page.get_by_role("button", name="Mặt bằng CAD", exact=True).click()
    filename, raw = download(page, page.get_by_role("button", name="Xuất OpenSCAD"), output / "workspace.scad")
    scad = rpc("export_design_workspace", {"expectedRevision": head["revision"], "format": "scad"})
    assert filename == scad["filename"] and sha256(raw).hexdigest() == scad["sha256"] and len(raw) == scad["byteLength"]
    stl = output / "workspace.stl"
    subprocess.run(["openscad", "--hardwarnings", "--export-format", "asciistl", "-o", str(stl),
                    str(output / "workspace.scad")], check=True, timeout=60)
    return {"projectId": project["id"], "jobs": jobs,
            "openscad": {"filename": filename, "sha256": scad["sha256"], **verify_box(stl)}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path, required=True)
    cli.add_argument("--core-python", required=True)
    cli.add_argument("--chromium")
    cli.add_argument("--output-dir", type=Path, required=True)
    args = cli.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    helpers = runpy.run_path(str(Path(__file__).with_name("smoke-workflows.py")))
    with helpers["server"](args.core_python, args.assets.resolve()) as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
        try:
            page = browser.new_page(accept_downloads=True)
            receipt = exercise(page, base, helpers["post"], args.output_dir)
            receipt["chromium"] = browser.version
        finally:
            browser.close()
    (args.output_dir / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("9 solver jobs, 9 verified JSON downloads and 3,000 mm³ OpenSCAD export passed.")


if __name__ == "__main__":
    main()
