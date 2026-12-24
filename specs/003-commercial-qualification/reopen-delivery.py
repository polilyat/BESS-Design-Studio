"""Restore a verified qualification profile into an empty directory and re-export the two decisions."""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

import ezdxf


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence-dir", type=Path, required=True, help="Completed smoke-workflows.py evidence")
    cli.add_argument("--output", type=Path, required=True, help="New private verification directory")
    cli.add_argument("--core-python", required=True)
    cli.add_argument("--assets", type=Path, required=True)
    args = cli.parse_args()
    root = Path(__file__).resolve().parents[2]
    qa = load("workflow", Path(__file__).with_name("smoke-workflows.py"))
    recovery = load("profile_recovery", root / "deploy/studio_profile_recovery.py")
    args.output.mkdir(parents=True, exist_ok=False)
    files = []
    with TemporaryDirectory() as scratch:
        profile = Path(scratch) / "original"
        copytree(args.evidence_dir / "projects", profile / "local-workspaces")
        bundle = args.output / "engineering-profile.zip"
        backup = recovery.backup(profile, bundle)
        restored = Path(scratch) / "new-profile"
        recovery.restore(bundle, backup["sha256"], restored)
        with qa.server(args.core_python, args.assets.resolve(), restored / "local-workspaces") as base:
            for fixture in ("an-phu-ready", "an-phu-hold"):
                folder = args.evidence_dir / fixture
                receipt = json.loads((folder / "receipt.json").read_bytes())
                url = f"{base}/api/workspaces/{receipt['projectId']}/rpc"
                for fmt, expected in receipt["exports"].items():
                    artifact = qa.post(url, {"method": "export_design_workspace",
                                             "params": {"expectedRevision": receipt["revision"], "format": fmt}})
                    raw = artifact["content"].encode("utf-8")
                    assert raw == (folder / ("report." + fmt)).read_bytes()
                    assert artifact["projectId"] == receipt["projectId"] and artifact["revision"] == receipt["revision"]
                    assert sha256(raw).hexdigest() == expected["sha256"] == artifact["sha256"]
                    files.append({"project": fixture, "format": fmt, "sha256": artifact["sha256"]})
                drawing = ezdxf.readfile(folder / "report.dxf")
                audit = drawing.audit()
                assert not audit.errors and not audit.fixes and drawing.units == 4
                assert any(entity.dxftype() in {"POLYLINE", "LWPOLYLINE", "LINE"} for entity in drawing.modelspace())
    summary = {"bundle": bundle.name, "sha256": backup["sha256"], "databases": backup["databaseCount"],
               "exports": files, "dxfMillimetresAndGeometryVerified": True}
    (args.output / "reopen.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
