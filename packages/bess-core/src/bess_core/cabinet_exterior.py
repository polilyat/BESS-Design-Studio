"""Part-level cabinet styling, measured against the verified cabinet envelope."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, StringConstraints, model_validator

from .models import DesignError, Identifier, Model, Point


ExteriorId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
ExteriorColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
ExteriorSize = Annotated[list[Annotated[FiniteFloat, Field(ge=.0001, le=100)]], Field(min_length=3, max_length=3)]
ExteriorKind = Literal["panel", "door", "plinth", "rib", "handle", "hinge", "trim", "grille", "badge", "indicator", "roof"]


class ExteriorRepeat(Model):
    axis: Literal["x", "y", "z"]
    count: Annotated[int, Field(ge=2, le=24)]
    pitch_m: Annotated[FiniteFloat, Field(gt=0, le=100)]


class ExteriorCutout(Model):
    shape: Literal["box", "cylinder"]
    offset_m: Point
    size_m: ExteriorSize

    @model_validator(mode="after")
    def validate_cylinder(self):
        if self.shape == "cylinder" and self.size_m[0] != self.size_m[2]:
            raise ValueError("A vertical cylinder cutout requires equal X and Z diameters.")
        return self


class ExteriorPart(Model):
    id: ExteriorId
    label: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    kind: ExteriorKind
    position_m: Point
    size_m: ExteriorSize
    finish_hex: ExteriorColor
    parent_id: ExteriorId | None = None
    text: Annotated[str, StringConstraints(min_length=1, max_length=40)] | None = None
    ink_hex: ExteriorColor | None = Field(default=None, exclude_if=lambda value: value is None)
    repeat: ExteriorRepeat | None = None
    cutouts: list[ExteriorCutout] = Field(default_factory=list, max_length=12)
    texture: Literal["diamond-mesh", "horizontal-louvers", "triangle-mesh", "perforated-triangles"] | None = None
    profile: Literal["box", "front-round", "front-capsule", "front-triangle"] = Field(
        default="box", exclude_if=lambda value: value == "box"
    )

    @model_validator(mode="after")
    def validate_details(self):
        if (self.kind == "badge" and self.text is None) or (
            self.text is not None and (self.kind != "badge" or not self.text.isprintable() or not self.text.strip())
        ):
            raise ValueError("Visible text belongs on a badge and must be one printable line.")
        if self.ink_hex is not None and self.kind != "badge":
            raise ValueError("Ink color applies only to a badge.")
        if self.repeat is not None and self.kind not in {"rib", "hinge", "trim", "grille", "indicator", "plinth"}:
            raise ValueError("Only feet, repeated hardware and surface details may use repeat.")
        if self.texture is not None and self.kind != "grille":
            raise ValueError("Grille textures apply only to a grille.")
        if self.profile == "front-round" and self.size_m[0] != self.size_m[1]:
            raise ValueError("A front-round profile requires equal X and Y diameters.")
        if self.profile == "front-capsule" and self.size_m[0] > self.size_m[1]:
            raise ValueError("A front-capsule profile requires X width no greater than Y height.")
        if self.profile != "box" and self.cutouts:
            raise ValueError(f"Cutouts on a {self.profile} profile are not supported.")
        for cutout in self.cutouts:
            x, _, z = map(abs, cutout.offset_m)
            intersects = all(abs(offset) < (body + cut) / 2
                             for offset, body, cut in zip(cutout.offset_m, self.size_m, cutout.size_m))
            if cutout.shape == "cylinder":
                nearest_x = max(0, x - self.size_m[0] / 2)
                nearest_z = max(0, z - self.size_m[2] / 2)
                intersects = intersects and nearest_x**2 + nearest_z**2 < (cutout.size_m[0] / 2)**2
            if not intersects:
                raise ValueError(f"Cutout for {self.id} must remove volume from its host part.")
        return self

    def cad_id(self):
        return f"cabinet-exterior-{self.kind}-{self.id}"


class CabinetExterior(Model):
    reference_id: Identifier
    parts: list[ExteriorPart] = Field(min_length=6, max_length=48)

    @model_validator(mode="after")
    def validate_assembly(self):
        parents: dict[str, ExteriorPart] = {}
        count = 0
        cuts = 0
        for part in self.parts:
            if part.id in parents:
                raise ValueError(f"Duplicate exterior part ID {part.id}.")
            if part.parent_id and (part.parent_id not in parents or parents[part.parent_id].repeat):
                raise ValueError(f"Exterior parent for {part.id} must be a unique part listed earlier.")
            parents[part.id] = part
            quantity = part.repeat.count if part.repeat else 1
            count += quantity
            cuts += quantity * len(part.cutouts)
        if count > 100:
            raise ValueError("The exterior plan expands to more than 100 CAD parts.")
        if cuts > 120:
            raise ValueError("The exterior plan expands to more than 120 CAD cutouts.")
        ids = [identifier for _, identifier, _, _ in self.solids()]
        if len(ids) != len(set(ids)):
            raise ValueError("Repeated exterior details must have unique expanded IDs.")
        return self

    def solids(self):
        ids = {part.id: part.cad_id() for part in self.parts}
        for part in self.parts:
            parent = ids[part.parent_id] if part.parent_id else "concept-site"
            repeat = part.repeat
            if repeat is None:
                yield part, part.cad_id(), part.position_m, parent
                continue
            axis = "xyz".index(repeat.axis)
            for index in range(repeat.count):
                position = part.position_m.copy()
                position[axis] += index * repeat.pitch_m
                yield part, f"{part.cad_id()}-{index + 1:03d}", position, parent


def check_exterior_envelope(exterior: CabinetExterior, size_m: list[float]):
    from .concept_design import TOLERANCE, _edges

    w, h, d = size_m
    parts = exterior.parts
    panels = [part for part in parts if part.kind == "panel"]
    if (not any(part.kind == "door" and part.position_m[2] > 0 for part in parts)
            or not any(part.kind == "roof" and part.position_m[1] > h / 2 for part in parts)
            or not any(part.kind == "plinth" and part.position_m[1] < h / 2 for part in parts)
            or not any(part.position_m[0] < 0 and part.size_m[0] == min(part.size_m) for part in panels)
            or not any(part.position_m[0] > 0 and part.size_m[0] == min(part.size_m) for part in panels)
            or not any(part.position_m[2] < 0 and part.size_m[2] == min(part.size_m) for part in panels)):
        raise DesignError("cabinet_exterior_incomplete", "Vỏ tủ cần đủ cửa trước, mái, chân đế và các vách trái, phải, sau.")
    boxes = [_edges(position, part.size_m) for part, _, position, _ in exterior.solids()]
    actual_min = [min(box[0][axis] for box in boxes) for axis in range(3)]
    actual_max = [max(box[1][axis] for box in boxes) for axis in range(3)]
    expected_min, expected_max = [-w / 2, 0, -d / 2], [w / 2, h, d / 2]
    if any(abs(actual - expected) > TOLERANCE
           for actual, expected in zip(actual_min + actual_max, expected_min + expected_max)):
        raise DesignError("cabinet_exterior_dimensions", "Bao ngoài sau lắp ghép phải giữ nguyên chiều rộng, cao và sâu đã đối chiếu.",
                          minimumM=actual_min, maximumM=actual_max)
