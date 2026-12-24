"""Parametric rectangular parts in project-local, right-handed millimetre coordinates."""
from math import cos, radians, sin
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, StringConstraints, field_validator, model_validator

from .models import DesignError, Model


CadId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Coord = Annotated[FiniteFloat, Field(ge=-1e9, le=1e9)]
Length = Annotated[FiniteFloat, Field(gt=0, le=1e9)]
Vector = Annotated[list[Coord], Field(min_length=3, max_length=3)]
Size = Annotated[list[Length], Field(min_length=3, max_length=3)]
# Numeric tolerance in mm for classifying a shared face or edge as contact.
CONTACT_MM = 1e-6


class CadConstraintError(DesignError):
    def __init__(self, object_id, message):
        super().__init__("invalid_cad_constraint", f"{object_id} · {message}", objectId=object_id)


class CadDefinition(Model):
    id: CadId
    label: CadId
    kind: Literal["part", "assembly"]
    size_mm: Size | None = None
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)] = ""

    @model_validator(mode="after")
    def dimensions_match_kind(self):
        if (self.kind == "part") != (self.size_mm is not None):
            raise CadConstraintError(self.id, "Part cần kích thước XYZ dương; assembly dùng hệ trục không có khối.")
        return self


class CadInstance(Model):
    id: CadId
    definition_id: CadId
    position_mm: Vector
    yaw_deg: Annotated[FiniteFloat, Field(ge=-360, le=360)] = 0
    parent_id: CadId | None = None
    anchor_port_id: CadId | None = None
    layer_id: CadId | None = Field(default=None, exclude_if=lambda value: value is None)


class CadLayer(Model):
    id: CadId
    label: CadId
    locked: bool = False

    @field_validator("id", "label")
    @classmethod
    def printable_name(cls, value):
        if not value.isprintable():
            raise ValueError("ID và tên lớp CAD cần dùng ký tự hiển thị.")
        return value


class WorkspaceCad(Model):
    definitions: list[CadDefinition] = Field(default_factory=list, max_length=256)
    instances: list[CadInstance] = Field(default_factory=list, max_length=512)
    layers: list[CadLayer] = Field(default_factory=list, max_length=256, exclude_if=lambda value: not value)


def keyed(rows):
    result = {}
    for item in rows:
        if item.id in result:
            raise CadConstraintError(item.id, "Trùng ID CAD.")
        result[item.id] = item
    return result


def transform(local, origin, angle):
    x, y, z = local
    if angle % 90 == 0:
        c, s = ((1, 0), (0, 1), (-1, 0), (0, -1))[int(angle // 90) % 4]
    else:
        c, s = cos(radians(angle)), sin(radians(angle))
    return [origin[0] + x * c - y * s, origin[1] + x * s + y * c, origin[2] + z]


def world_instances(model, ports, *, pending_layers=False):
    if model is None:
        return []
    definitions, instances = keyed(model.definitions), keyed(model.instances)
    layers = keyed(model.layers)
    world, visiting = {}, set()

    def resolve(instance):
        if instance.id in world:
            return world[instance.id]
        if instance.id in visiting:
            raise CadConstraintError(instance.id, "Phát hiện vòng lặp trong assembly.")
        if instance.layer_id and instance.layer_id not in layers and not pending_layers:
            raise CadConstraintError(instance.id, f"Không có lớp CAD {instance.layer_id}.")
        visiting.add(instance.id)
        definition = definitions.get(instance.definition_id)
        if definition is None:
            raise CadConstraintError(instance.id, f"Không có định nghĩa {instance.definition_id}.")
        origin, angle = instance.position_mm, instance.yaw_deg
        if instance.parent_id:
            if instance.anchor_port_id:
                raise CadConstraintError(instance.id, "Chọn một ràng buộc: assembly cha hoặc cổng.")
            parent = instances.get(instance.parent_id)
            if parent is None:
                raise CadConstraintError(instance.id, f"Thiếu assembly cha {instance.parent_id}.")
            frame = resolve(parent)
            if frame["kind"] != "assembly":
                raise CadConstraintError(instance.id, f"{parent.id} phải là một assembly.")
            origin = transform(origin, frame["worldOriginMm"], frame["worldYawDeg"])
            angle += frame["worldYawDeg"]
        elif instance.anchor_port_id:
            port = ports.get(instance.anchor_port_id)
            if port is None:
                raise CadConstraintError(instance.id, f"Không tìm thấy cổng neo {instance.anchor_port_id}.")
            if origin[:2] != [0, 0]:
                raise CadConstraintError(instance.id, "Cổng neo khóa tọa độ cục bộ X/Y bằng 0 mm.")
            origin = [port.x_mm, port.y_mm, origin[2]]
        angle %= 360
        size = definition.size_mm
        corners = []
        if size:
            w, d, h = size
            corners = [transform(local, origin, angle) for local in ((0, 0, 0), (w, 0, 0), (w, d, 0), (0, d, 0))]
        if any(abs(axis) > 1e9 for point in [origin, *corners] for axis in point) or (size and origin[2] + h > 1e9):
            raise CadConstraintError(instance.id, "Hình học thế giới vượt phạm vi ±1.000.000.000 mm.")
        world[instance.id] = {"id": instance.id, "definitionId": definition.id, "label": definition.label,
                              "kind": definition.kind, "parentId": instance.parent_id, "anchorPortId": instance.anchor_port_id,
                              "worldOriginMm": origin, "worldYawDeg": angle, "outlineMm": corners, "sizeMm": size}
        if instance.layer_id in layers:
            world[instance.id].update(layerId=instance.layer_id, layerLocked=layers[instance.layer_id].locked)
        visiting.remove(instance.id)
        return world[instance.id]

    return [resolve(instance) for instance in model.instances]


def boxes_overlap(a, b):
    az, bz = a["worldOriginMm"][2], b["worldOriginMm"][2]
    if min(az + a["sizeMm"][2], bz + b["sizeMm"][2]) - max(az, bz) <= CONTACT_MM:
        return False
    # A separating axis of either rectangular footprint excludes an XY overlap.
    for box in (a, b):
        angle = radians(box["worldYawDeg"])
        for ux, uy in ((cos(angle), sin(angle)), (-sin(angle), cos(angle))):
            left = [x * ux + y * uy for x, y, _ in a["outlineMm"]]
            right = [x * ux + y * uy for x, y, _ in b["outlineMm"]]
            if min(max(left), max(right)) - max(min(left), min(right)) <= CONTACT_MM:
                return False
    return True


def clash_pairs(instances):
    bounds = []
    for item in instances:
        if item["kind"] == "part":
            x, y, _ = zip(*item["outlineMm"])
            bounds.append((min(x), max(x), min(y), max(y), item))
    bounds.sort(key=lambda b: b[0])
    pairs = []
    for i, (_, xmax, ymin, ymax, left) in enumerate(bounds):
        for j in range(i + 1, len(bounds)):
            xmin, _, low, high, right = bounds[j]
            if xmax - xmin <= CONTACT_MM:
                break
            if min(ymax, high) - max(ymin, low) > CONTACT_MM and boxes_overlap(left, right):
                pairs.append(sorted((left["id"], right["id"])))
    return [{"firstId": a, "secondId": b} for a, b in sorted(pairs)]


def evaluate_cad_model(cad_model, port_map):
    instances = world_instances(cad_model, port_map)
    bom = {}
    for item in instances:
        entry = bom.setdefault(item["definitionId"], {key: item[key] for key in ("definitionId", "label", "kind")})
        entry["quantity"] = entry.get("quantity", 0) + 1
    return {"unit": "mm", "instances": instances, "bom": [bom[k] for k in sorted(bom)], "clashes": clash_pairs(instances),
            "clashRule": {"id": "oriented-box-overlap", "version": "1", "contactToleranceMm": CONTACT_MM}}
