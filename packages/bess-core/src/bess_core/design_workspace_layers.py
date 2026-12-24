"""Revision-scoped mechanical CAD layer declarations and transition checks."""
from .design_workspace import WorkspaceDesign
from .design_workspace_cad import CadLayer, world_instances
from .models import DesignError


class CadLayerLocked(DesignError):
    def __init__(self, layer_id, object_id, anchor=None):
        details = {"layerId": layer_id, "objectId": object_id}
        if anchor:
            details["anchorPortId"] = anchor
        super().__init__("cad_layer_locked", f"{object_id} · lớp {layer_id} đang khóa. Lưu thao tác mở khóa rồi sửa CAD.", **details)


def retain_layer_declarations(model, previous_design):
    previous = previous_design.get("cadModel") or {}
    if model is None or not previous.get("layers"):
        return
    known = {layer["id"]: layer for layer in previous["layers"]}
    if "layers" not in model.model_fields_set:
        model.layers = [CadLayer.model_validate(layer) for layer in known.values()]
    for layer in model.layers:
        if "locked" not in layer.model_fields_set and layer.id in known:
            layer.locked = known[layer.id]["locked"]
    members = {i["id"]: i["layerId"] for i in previous["instances"] if i.get("layerId")}
    for instance in model.instances:
        if "layer_id" not in instance.model_fields_set and instance.id in members:
            instance.layer_id = members[instance.id]


def _world(design):
    ports = {p.id: p for eq in design.equipment for p in eq.ports}
    return {row["id"]: row for row in world_instances(design.cad_model, ports)}


def enforce_layer_locks(previous, candidate):
    locked = {layer["id"] for layer in (previous.get("cadModel") or {}).get("layers", []) if layer["locked"]}
    if not locked:
        return
    prior = WorkspaceDesign.model_validate(previous)
    old = {i.id: i for i in prior.cad_model.instances}
    current = {i.id: i for i in candidate.cad_model.instances} if candidate.cad_model else {}
    for item in current.values():
        if item.layer_id in locked and (item.id not in old or old[item.id].layer_id != item.layer_id):
            raise CadLayerLocked(item.layer_id, item.id)
    candidate_layers = {layer.id for layer in candidate.cad_model.layers} if candidate.cad_model else set()
    if removed := sorted(locked - candidate_layers):
        raise CadLayerLocked(removed[0], removed[0])
    before, after = _world(prior), _world(candidate)
    for item in old.values():
        if item.layer_id not in locked:
            continue
        if current.get(item.id) != item:
            raise CadLayerLocked(item.layer_id, item.id)
        # Shared definition size, ancestor transforms and surveyed anchors can move an unedited occurrence.
        keys = ("kind", "sizeMm", "worldOriginMm", "worldYawDeg")
        if any(before[item.id][key] != after[item.id][key] for key in keys):
            frame = item
            while frame.parent_id:
                frame = old[frame.parent_id]
            raise CadLayerLocked(item.layer_id, item.id, frame.anchor_port_id)
