"""Parametric OpenSCAD source for the workspace's mechanical box instances."""
import json

from .design_workspace import WorkspaceDesign
from .design_workspace_cad import world_instances
from .models import DesignError


def export_workspace_scad(snapshot):
    data = snapshot["design"]
    design = WorkspaceDesign.model_validate({"equipment": data.get("equipment", []), "cadModel": data.get("cadModel")})
    ports = {p.id: p for equipment in design.equipment for p in equipment.ports}
    parts = [p for p in world_instances(design.cad_model, ports) if p["kind"] == "part"]
    if not parts:
        raise DesignError("empty_scad_model", "Cần ít nhất một instance part để xuất OpenSCAD.")
    # Keep all external identifiers inside single-line JSON comments. Only numbers
    # from validated, resolved geometry appear in the executable statements.
    source = ["// BESS Design Studio | mm | Z-up",
              "// " + json.dumps({key: snapshot[key] for key in ("projectId", "revision", "designRevision", "cadRevision")})]
    for part in parts:
        source.append("// " + json.dumps({key: part[key] for key in ("id", "definitionId", "parentId", "label")}))
        source.append(f"translate({json.dumps(part['worldOriginMm'])}) rotate([0, 0, {part['worldYawDeg']}])")
        source.append(f"    cube({json.dumps(part['sizeMm'])});")
    return "\n".join(source) + "\n"
