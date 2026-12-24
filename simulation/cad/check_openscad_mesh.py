"""Reopen a FreeCAD document and verify an OpenSCAD STL round trip in millimetres."""
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import FreeCAD
import Mesh
import Part


def bounds(mesh):
    box = mesh.BoundBox
    return [box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax]


def main(step, document, work, openscad):
    project = FreeCAD.openDocument(str(document))
    solids = [solid for obj in project.Objects if obj.isDerivedFrom("Part::Feature")
              for solid in obj.Shape.Solids]
    if not solids or any(not solid.isValid() for solid in solids):
        raise ValueError("Reopened FCStd has no solids or contains invalid geometry")
    FreeCAD.closeDocument(project.Name)
    shape = Part.read(str(step))
    if shape.isNull() or not shape.isValid():
        raise ValueError("Invalid reference STEP")
    source = work / "reference.stl"
    shape.exportStl(str(source))
    if not 84 <= source.stat().st_size <= 80_000_000:
        raise ValueError("Reference STL exceeds size limits or is empty")
    script = work / "verify.scad"
    script.write_text('render() import("reference.stl");\n', encoding="ascii")
    output = work / "roundtrip.stl"
    subprocess.run([openscad, "--hardwarnings", "-o", output, script], cwd=work, check=True)
    if not 84 <= output.stat().st_size <= 80_000_000:
        raise ValueError("OpenSCAD STL exceeds size limits or is empty")
    incoming, outgoing = Mesh.Mesh(str(source)), Mesh.Mesh(str(output))
    components = [m.countComponents() for m in (incoming, outgoing)]
    bb = [bounds(m) for m in (incoming, outgoing)]
    if (components[0] != components[1] or not all(math.isclose(x, y, abs_tol=.02, rel_tol=1e-5)
                                                    for x, y in zip(*bb))):
        raise ValueError("OpenSCAD failed to preserve bounds or mesh components")
    closed = outgoing.isSolid()
    if incoming.isSolid() != closed:
        raise ValueError("OpenSCAD changed the closure of the input mesh")
    volume = abs(outgoing.Volume) if closed else None
    if closed and not math.isclose(abs(incoming.Volume), volume, rel_tol=1e-4, abs_tol=.01):
        raise ValueError("OpenSCAD failed to preserve closed mesh volume")
    report = {"inputStepSha256": hashlib.sha256(step.read_bytes()).hexdigest(),
              "fcstdSha256": hashlib.sha256(document.read_bytes()).hexdigest(),
              "reopenedSolids": len(solids), "status": "pass" if closed else "insufficient",
              "meshClosed": bool(closed), "meshComponents": components[1], "volumeMm3": volume,
              "boundsMm": bb[1], "facets": outgoing.CountFacets,
              "engineVersion": subprocess.run([openscad, "--version"], capture_output=True, text=True,
                                              check=True).stderr.strip()}
    (document.parent / "openscad.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
