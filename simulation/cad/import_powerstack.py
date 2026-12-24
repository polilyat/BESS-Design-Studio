"""Preserve a verified neutral STEP assembly in a FreeCAD document."""

import hashlib
import json
import sys
from pathlib import Path

import FreeCAD
import Import


def main(step_path, output):
    project = FreeCAD.newDocument("PowerStack")
    Import.insert(str(step_path), project.Name)
    project.recompute()
    solids = [obj for obj in project.Objects if obj.isDerivedFrom("Part::Feature") and obj.Shape.Solids]
    if not solids or any(not obj.Shape.isValid() for obj in solids):
        raise ValueError("STEP assembly is empty or has invalid solids")
    output.mkdir(parents=True, exist_ok=True)
    document = output / "powerstack.FCStd"
    project.saveAs(str(document))
    receipt = {
        "engineVersion": ".".join(FreeCAD.Version()[:3]),
        "inputStepSha256": hashlib.sha256(step_path.read_bytes()).hexdigest(),
        "solids": sum(len(obj.Shape.Solids) for obj in solids),
        "artifactSha256": hashlib.sha256(document.read_bytes()).hexdigest(),
    }
    (output / "freecad.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
