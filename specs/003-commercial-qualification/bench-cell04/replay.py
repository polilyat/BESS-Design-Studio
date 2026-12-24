"""Exercise one measured cell 04 sample in the built viewer, chat, source viewer and export API."""

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
ORIGINAL = "e1cbb60e79911824d5559f12db8e8ecdd4781d077a45f5b1ecbcf103aa271d9e"


def reference_stamp(elapsed):
    return (
        (EPOCH + timedelta(microseconds=int(Decimal(elapsed) * 1_000_000)))
        .isoformat()
        .replace("+00:00", "Z")
    )


def register_measurements(rpc, head, raw):
    """Attach the licensed source and measured replay to a results-ab project."""
    data = json.loads(raw)
    records = data["samples"]
    if len(records) != 39 or records[-1]["record"] != 4778 or data["originalSha256"] != ORIGINAL:
        raise ValueError("Incorrect cell 04 source window")
    revision = head["revision"]
    cell, sensor = "C04", "LG-M50-cell04-T"
    assert cell in {item["id"] for item in head["design"]["cells"]}
    locator = (
        "https://doi.org/10.5281/zenodo.4032561 · LGM50_cell04.csv · cycle 4, step 17, Rec 4740–4778"
    )
    doc = {
        "expectedRevision": revision,
        "documentId": "chen2020-cell04",
        "editionKey": "zenodo-4032561",
        "edition": "Zenodo 4032561",
        "title": "LG M50 cell 04 · phép đo phòng thí nghiệm",
        "publisher": "C.-H. Chen, F. Brosa Planella, K. O’Regan, D. Gastol, W. D. Widanage, E. Kendrick",
        "locator": locator,
        "scope": "Cell 04 · xả 1C · nhiệt độ bề mặt và điện áp đầu cực",
        "license": "CC BY 4.0 · https://creativecommons.org/licenses/by/4.0/",
        "sourceSha256": ORIGINAL,
        "effectiveDate": "2020-05-15",
        "status": "active",
        "access": "project",
        "exportAllowed": True,
        "assetIds": [cell],
        "excerpt": "Rec 4778: t = 899.08002 s, T = 34.2139 °C.",
    }
    edition = rpc("save_design_source", doc)
    frames = [
        {
            "timestamp": reference_stamp(row["elapsedText"]),
            "sourceLocator": f"LGM50_cell04.csv · Rec {row['record']} · Step Time [s] = {row['elapsedText']}",
            "measurements": {sensor: {"quality": "good", "value": row["measuredSurfaceC"]}},
            "simulation": {cell: {"quality": "good", "value": row["predictedSurfaceC"]}},
        }
        for row in records
    ]
    recorded = rpc(
        "import_design_twin",
        {
            "id": "chen-cell04-holdout",
            "label": "LG M50 cell 04 · 39 mẫu đo",
            "sourceKind": "recorded",
            "sourceVersionId": edition["versionId"],
            "measurementSource": "Chen et al., Zenodo 4032561",
            "simulationSource": "PyBaMM SPMe + 32 radial finite volumes · " + sha256(raw).hexdigest(),
            "boundary": "Nhiệt độ bề mặt cell. Giờ replay quy ước bằng Unix epoch + Step Time [s] của thiết bị.",
            "boundProjectId": head["projectId"],
            "designRevision": head["designRevision"],
            "cadRevision": head["cadRevision"],
            "expectedRevision": revision,
            "bindings": [{"assetId": cell, "sensorId": sensor, "unit": "°C"}],
            "frames": frames,
        },
    )["replay"]
    return doc, recorded


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--comparison", type=Path, required=True)
    cli.add_argument("--assets", type=Path, required=True)
    cli.add_argument("--core-python", required=True)
    cli.add_argument("--chromium", required=True)
    cli.add_argument("--receipt", type=Path, required=True)
    args = cli.parse_args()
    shared = runpy.run_path(str(HERE.parent / "smoke-workflows.py"))
    raw = (args.comparison / "thermal-comparison.json").read_bytes()
    records = json.loads(raw)["samples"]
    with shared["server"](args.core_python, args.assets) as base, sync_playwright() as playwright:
        url, rpc, head = shared["seed"](base, "results-ab")
        doc, recorded = register_measurements(rpc, head, raw)
        revision = head["revision"]
        cell, sensor = recorded["bindings"][0]["assetId"], recorded["bindings"][0]["sensorId"]
        frames, locator = recorded["frames"], doc["locator"]
        browser = playwright.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(url)
        page.get_by_role("button", name="Digital twin", exact=True).click()
        panel = page.get_by_role("region", name="Replay digital twin")
        panel.get_by_label("Bộ replay").select_option(recorded["id"])
        panel.get_by_label("Tua replay").press("End")
        expected = frames[-1]
        context = page.get_by_role("region", name="Ngữ cảnh kỹ thuật")
        for area in (context, panel):
            expect(area.locator("time")).to_have_attribute("datetime", expected["timestamp"])
            expect(area).to_contain_text("34.2139 °C")
            expect(area).to_contain_text(sensor)
        page.get_by_role("button", name="Nguồn của C04").click()
        source = page.get_by_role("article", name="Đoạn nguồn")
        expect(source).to_contain_text(locator)
        sample = None
        for area in (panel, page.get_by_role("complementary", name="Chat cạnh viewer")):
            with page.expect_download() as download:
                area.get_by_role("button", name="Xuất mẫu đang chọn").click()
            actual = json.loads(download.value.path().read_bytes())
            if sample is not None:
                assert actual == sample
            sample = actual
        assert (
            sample["timestamp"] == expected["timestamp"]
            and sample["sampleLocator"] == expected["sourceLocator"]
        )
        assert (
            sample["measurement"] == expected["measurements"][sensor]
            and sample["simulation"] == expected["simulation"][cell]
        )
        assert sample["assetId"] == cell and sample["sensorId"] == sensor and sample["unit"] == "°C"
        assert sample["source"]["sourceSha256"] == ORIGINAL and sample["source"]["locator"] == locator
        assert sample["replaySha256"] == recorded["artifactSha256"] and sample["revision"] == revision
        # Restrict the edition on the server while the previous sample remains selected.
        rpc(
            "save_design_source",
            doc
            | {
                "editionKey": "restricted",
                "replacesVersionId": recorded["sourceVersionId"],
                "exportAllowed": False,
            },
        )
        with page.expect_response(
            lambda res: res.url.endswith("/rpc")
            and res.request.post_data_json["method"] == "export_design_twin_sample"
        ) as denial:
            panel.get_by_role("button", name="Xuất mẫu đang chọn").click()
        assert denial.value.status == 403
        expect(panel.get_by_role("alert")).to_be_visible()
        assert rpc("get_design_workspace")["revision"] == revision
        browser.close()
    receipt = {
        "selected": sample,
        "comparisonSha256": sha256(raw).hexdigest(),
        "observations": len(records),
        "viewerAndChatDownloadsMatch": True,
        "postRestrictionHttpStatus": 403,
        "replayClock": "1970-01-01T00:00:00Z + recorded Step Time [s], not acquisition UTC",
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    print(
        f"Cell 04 viewer, chat and JSON matched source record {records[-1]['record']}. Restricted export returned HTTP 403."
    )


if __name__ == "__main__":
    main()
