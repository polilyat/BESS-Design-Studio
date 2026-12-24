"""Reproduce synthetic mechanical, CAD exchange and wire-loss checks with native tools."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from bess_core.cad_geometry import _read_step, mesh
from bess_core.checks import evaluate
from bess_core.integrations.powerstack_visual import execute
from bess_core.powerstack import detailed
from bess_core.powerstack_export import detailed_meshes, neutral_step
from bess_core.storage.design_workspace import DesignWorkspace


HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[2] / "fixtures"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def native_reader(python, mode, directory, *, library=None):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("PYTHONPATH", None)
    if library:
        env["PYTHONPATH"] = str(library)
    result = subprocess.run([python, HERE / "inspect_files.py", mode, directory], env=env,
                            check=True, timeout=120, capture_output=True, text=True)
    return json.loads(result.stdout.splitlines()[-1])


def placement(identifier, position, yaw=0, **kwargs):
    return {"id": identifier, "definitionId": "tray", "positionMm": position, "yawDeg": yaw, **kwargs}


def rig():
    def point(x, y):
        return {"xMm": x, "yMm": y, "zMm": 0}

    design = {"equipment": [{"id": "rig", "ports": [{"id": "start", **point(0, 0)},
                                                    {"id": "end", **point(3000, 4000)},
                                                    {"id": "anchor", **point(310, 1420)}]}],
              "routes": [{"id": "wire", "expectedFromPortId": "start", "expectedToPortId": "end",
                          "fromPortId": "start", "toPortId": "end",
                          "points": [point(0, 0), point(3000, 4000)],
                          "baseLengthM": 0, "referenceGeometryMm": 0, "currentA": 10,
                          "temperatureC": 20, "conductorMilliohmPerM": 2, "fixedMilliohm": 1,
                          "source": "Synthetic wire fixture, 2 mΩ/m and 1 mΩ contacts at 20 °C."}],
              "cadModel": {"definitions": [{"id": "tray", "label": "Rig tray", "kind": "part",
                                            "sizeMm": [100, 200, 50]}],
                           "instances": [placement("a", [0, 0, 30], 90, anchorPortId="anchor"),
                                         placement("b", [310, 1420, 130], 90),
                                         placement("c", [-2100, 0, -20], 180)]}}
    return design, point(3000, 0)


def check_spice(output, route):
    netlist = """Reference DC route, length 3 m + 4 m, supplied with 10 A
Itest 0 supply DC 10
Rcable supply contact 0.014
Rcontact contact 0 0.001
.control
op
wrdata measured.tsv v(supply)
quit
.endc
.end
"""
    (output / "reference.cir").write_text(netlist, encoding="ascii")
    with (output / "ngspice.log").open("w") as log:
        subprocess.run(["ngspice", "-b", "reference.cir"], cwd=output, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=30)
    voltage = float((output / "measured.tsv").read_text().split()[-1])
    assert math.isclose(voltage, .150, abs_tol=1e-8)
    for field, expected in (("lengthM", 7), ("resistanceMilliohm", 15), ("voltageDropV", voltage),
                            ("lossW", voltage * 10)):
        assert math.isclose(route[field], expected, abs_tol=1e-8)
    return {"lengthM": route["lengthM"], "dropV": voltage, "currentA": 10, "lossW": route["lossW"]}


def render_bundle(output, manifest, step, reader, pack_id=None):
    receipt = execute(FIXTURES, manifest, step, output, pack_id=pack_id, step_sha256=digest(step))
    artifact = Path(receipt["artifactPath"])
    with ZipFile(artifact) as bundle:
        assert bundle.testzip() is None
        for item in receipt["files"]:
            assert digest(bundle.read(item["name"])) == item["sha256"]
        assert digest(artifact.read_bytes()) == receipt["sha256"]
        record = json.loads(bundle.read("render.json"))
    images = native_reader(reader, "png", artifact.parent)
    return {"zip": str(artifact.relative_to(output)), "sha256": receipt["sha256"], "blender": record["engineVersion"],
            "glbPartIds": len(record["partIds"]), "mesh": receipt["openScad"], **images}


def visual_manifest(kind, parts, meshes, source):
    return {"schemaVersion": 1, "projectId": "reference-rig", "workflowId": kind, "revisionId": "r2",
            "draftHash": digest(source), "parts": parts, "meshes": meshes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dxf-python", default=sys.executable, help="Python with ezdxf and Pillow")
    parser.add_argument("--freecad-python", default="/usr/bin/python3")
    parser.add_argument("--freecad-lib", default="/usr/lib/freecad-python3/lib")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        call = DesignWorkspace(Path(temp) / "rig.sqlite", "reference-rig").dispatch
        design, bend = rig()
        old = call("save_design_workspace", {"expectedRevision": 0, "design": design})
        assert old["analysis"]["electrical"][0]["lengthM"] == 5
        design["routes"][0]["points"].insert(1, bend)
        head = call("save_design_workspace", {"expectedRevision": old["revision"], "design": design})
        clearance = call("measure_design_cad_clearance", {"expectedRevision": head["revision"],
                                                         "firstId": "a", "secondId": "b"})
        assert clearance["distanceMm"] == clearance["verticalMm"] == 50
        assert clearance["horizontalMm"] == 0 and not clearance["clash"]
        sources = {}
        for fmt, name in (("dxf", "studio.dxf"), ("step", "studio.step"), ("scad", "studio.scad"),
                          ("bom-csv", "bom.csv"), ("json", "snapshot.json")):
            exported = call("export_design_workspace", {"expectedRevision": head["revision"], "format": fmt})
            raw = exported["content"].encode()
            assert digest(raw) == exported["sha256"]
            (output / name).write_bytes(raw)
            sources[name] = exported["sha256"]
    with (output / "bom.csv").open(newline="", encoding="utf-8-sig") as stream:
        tray, = csv.DictReader(stream)
    assert int(tray["quantity"]) == 3 and sorted(json.loads(tray["instanceIdsJson"])) == ["a", "b", "c"]
    subprocess.run(["openscad", "--hardwarnings", "-o", "parametric.stl", "studio.scad"], cwd=output,
                   check=True, timeout=60)
    dxf = native_reader(args.dxf_python, "dxf", output)
    solids = native_reader(args.freecad_python, "solids", output, library=args.freecad_lib)
    electrical = check_spice(output, head["analysis"]["electrical"][0])
    step_path = output / "studio.step"
    step = step_path.read_bytes()
    closed = visual_manifest("closed", [{"id": "tray-assembly", "label": "Rig trays", "kind": "case"}],
                             [{"partId": "tray-assembly", **mesh(_read_step(step_path))}], step)
    closed = render_bundle(output / "closed", closed, step, args.dxf_python)
    proof = closed["mesh"]
    assert proof["status"] == "pass" and proof["meshClosed"] and proof["meshComponents"] == 3
    assert math.isclose(proof["volumeMm3"], 3_000_000, abs_tol=.01) and proof["boundsMm"] == solids["boundsMm"]
    fixture, _, _ = detailed("st255-rig", "PowerStack pack 1")
    parts = [{"id": p.id, "kind": p.kind, "label": p.label, "parentId": p.parent_id,
              "material": p.cad.material if p.cad else None}
             for p in fixture.parts if p.id == "pack-1" or p.id.startswith("pack-1-")]
    ids = {p["id"] for p in parts}
    meshes = [m for m in detailed_meshes(evaluate(fixture, "r2", 0))["meshes"] if m["partId"] in ids]
    neutral_step(fixture, output / "pack-1.step", "pack-1")
    pack = visual_manifest("pack-1", parts, meshes, fixture.model_dump_json(by_alias=True).encode())
    pack = render_bundle(output / "pack-1", pack, (output / "pack-1.step").read_bytes(), args.dxf_python, "pack-1")
    mesh_check = pack["mesh"]
    assert pack["glbPartIds"] == 563 and mesh_check["reopenedSolids"] == 559
    assert mesh_check["status"] == "insufficient" and not mesh_check["meshClosed"]
    assert mesh_check["volumeMm3"] is None and mesh_check["meshComponents"] == 819
    report = {"fixture": "Synthetic CAD and conductor reference", "revision": head["revision"], "sources": sources,
              "dxf": dxf, "clearanceMm": clearance["distanceMm"], "solids": solids, "spice": electrical, "closed": closed, "pack-1": pack}
    (output / "rig-receipt.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(output / "rig-receipt.json")


if __name__ == "__main__":
    main()
