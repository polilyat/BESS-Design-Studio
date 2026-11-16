"""Registered MuJoCo concept articulation using CAD collision proxies."""

from math import degrees, dist, isclose, radians
from typing import Annotated, Literal
from xml.etree.ElementTree import Element, SubElement, tostring

from pydantic import Field

from ..models import DesignError, Identifier, Model, Point, PositiveNumber


LABELS = {"hinge": "Mở bản lề", "slide": "Rút cụm trên ray", "spin": "Quay cánh quạt", "screw": "Xoay vít"}
SUBSTEPS = 10
FRAMES = 121
DT = 0.002


class Joint(Model):
    part_id: Identifier
    kind: Literal["hinge", "slide", "spin", "screw"]
    pivot_m: Point
    axis: Point
    travel: PositiveNumber = Field(le=360)
    exclude_part_ids: list[Identifier] = Field(default_factory=list, max_length=40)


class Collider(Model):
    part_id: Identifier
    shape: Literal["box", "cylinder"]
    center_m: Point
    size_m: Annotated[list[PositiveNumber], Field(min_length=3, max_length=3)]
    moving: bool


class Case(Model):
    revision_id: Identifier
    draft_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    joint: Joint
    colliders: list[Collider] = Field(min_length=2, max_length=2500)


class Trace(Model):
    solver_version: str = Field(min_length=1, max_length=40)
    positions: list[Annotated[float, Field(allow_inf_nan=False)]] = Field(min_length=FRAMES, max_length=FRAMES)
    contacts: list[Identifier] = Field(max_length=20)


def build_cases(design, motions, revision_id, draft_hash):
    parts = {part.id: part for part in design.parts}

    def moves(part, root):
        while part:
            if part.id == root:
                return True
            part = parts.get(part.parent_id)
        return False

    for raw in motions[:8]:
        joint = Joint.model_validate(raw)
        if joint.part_id not in parts or not isclose(sum(x * x for x in joint.axis), 1.0):
            raise ValueError("Invalid articulation anchor.")
        if joint.kind == "slide" and joint.travel > 2.0:
            raise ValueError("Maintenance extraction exceeds the registered study range.")
        colliders = []
        for part in design.parts:
            if not part.cad or part.id in joint.exclude_part_ids:
                continue
            moving = moves(part, joint.part_id)
            if (joint.kind == "spin" and part.id == parts[joint.part_id].parent_id
                    and _clears_cylindrical_bore(part, parts[joint.part_id], joint)):
                continue
            # shortcut: positive CAD primitives bound cutouts, use split hulls for precision fitting.
            for primitive in (part.cad.base, *part.cad.additions):
                colliders.append({"partId": part.id, "moving": moving, "shape": primitive.shape,
                                  "centerM": [a + b for a, b in zip(part.position, primitive.offset)],
                                  "sizeM": primitive.size})
        moving = [item for item in colliders if item["moving"]]
        if moving:
            radius = max(dist(joint.pivot_m, item["centerM"]) + dist([0, 0, 0], item["sizeM"]) / 2
                         for item in moving)
            radius += joint.travel if joint.kind == "slide" else 0
            colliders = [item for item in colliders if item["moving"]
                         or dist(joint.pivot_m, item["centerM"]) <= radius + dist([0, 0, 0], item["sizeM"]) / 2]
        if moving and len(colliders) != len(moving):
            case = Case.model_validate({"revisionId": revision_id, "draftHash": draft_hash,
                                        "joint": raw, "colliders": colliders})
            yield joint.part_id, case.model_dump(by_alias=True)


def _clears_cylindrical_bore(frame, rotor, joint):
    if joint.axis not in ([0, 1, 0], [0, -1, 0]) or rotor.position != joint.pivot_m or frame.position != rotor.position:
        return False
    # The circumscribed rotor radius bounds every blade at every angle.
    primitives = (rotor.cad.base, *rotor.cad.additions)
    radii = [dist([0, 0], [item.offset[i] for i in (0, 2)])
             + (item.size[0] / 2 if item.shape == "cylinder" else dist([0, 0], [item.size[i] / 2 for i in (0, 2)]))
             for item in primitives]
    return any(cut.shape == "cylinder" and cut.offset == [0, 0, 0] and cut.size[1] >= frame.size[1]
               and max(radii) + 0.00025 < cut.size[0] / 2 for cut in frame.cad.cutouts)


def _vector(values):
    return " ".join(format(x, ".10g") for x in values)


def _target(joint):
    return joint.travel if joint.kind == "slide" else radians(joint.travel)


def _model(case):
    joint = case.joint
    root = Element("mujoco", model="bess-concept")
    SubElement(root, "compiler", angle="radian")
    SubElement(root, "option", timestep=str(DT), gravity="0 -9.81 0", integrator="implicitfast")
    world = SubElement(root, "worldbody")
    body = SubElement(world, "body", name="moving", pos=_vector(joint.pivot_m))
    SubElement(body, "joint", name="action", type="slide" if joint.kind == "slide" else "hinge",
               axis=_vector(joint.axis), damping="3", armature="0.05")
    for idx, solid in enumerate(case.colliders):
        pos = [a - b for a, b in zip(solid.center_m, joint.pivot_m)] if solid.moving else solid.center_m
        size = [x / 2 for x in solid.size_m]
        dimensions = size if solid.shape == "box" else size[:2]
        geom = SubElement(body if solid.moving else world, "geom", name=f"g{idx}", type=solid.shape,
                          pos=_vector(pos), size=_vector(dimensions), density="650",
                          contype="1" if solid.moving else "2", conaffinity="2" if solid.moving else "1")
        if solid.shape == "cylinder":
            geom.set("quat", "0.7071067812 0.7071067812 0 0")
    actuator = SubElement(root, "actuator")
    SubElement(actuator, "position", joint="action", kp="500", kv="45")
    return tostring(root, encoding="unicode")


def execute(fixtures, raw, output, *, cancelled=None):
    try:
        import mujoco
    except (ImportError, OSError) as error:
        raise DesignError("solver_unavailable", "Studio chưa tải được MuJoCo.") from error

    case = Case.model_validate(raw)
    xml = _model(case)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    geom_parts = {mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, f"g{i}"): shape
                  for i, shape in enumerate(case.colliders)}

    def contacts():
        found = {}
        for contact in data.contact:
            if contact.dist >= -0.00025:
                continue
            a, b = (geom_parts[int(idx)] for idx in contact.geom)
            pair = (a.part_id, b.part_id) if a.moving else (b.part_id, a.part_id)
            found[pair] = min(found.get(pair, 0), float(contact.dist))
        return found

    present = contacts()
    encountered = set()
    target = _target(case.joint)
    positions = [float(data.qpos[0])]
    for index in range(1, FRAMES):
        if cancelled and cancelled():
            raise DesignError("cancelled", "Lượt chạy động học đã dừng.")
        if not encountered:
            data.ctrl[0] = target * min(index / (FRAMES - 26), 1.0)
            mujoco.mj_step(model, data, nstep=SUBSTEPS)
            encountered.update(pair[1] for pair, depth in contacts().items()
                               if depth < present.get(pair, 0) - 0.00025)
        positions.append(float(data.qpos[0]))
    output.mkdir(parents=True, exist_ok=True)
    (output / "motion.mjcf").write_text(xml, encoding="utf-8")
    runtime = {"solverVersion": mujoco.__version__, "positions": positions, "contacts": sorted(encountered)[:20]}
    verify(raw, runtime)
    return {"runtime": runtime}


def verify(raw, runtime):
    case = Case.model_validate(raw)
    trace = Trace.model_validate(runtime)
    known = {item.part_id for item in case.colliders if not item.moving}
    target = _target(case.joint)
    if (abs(trace.positions[0]) > 1e-8 or any(not (-0.1 * target - 0.01 <= p <= 1.2 * target + 0.01)
                                            for p in trace.positions) or not set(trace.contacts) <= known):
        raise ValueError("Invalid MuJoCo articulation trace.")
    reached = trace.positions[-1] >= 0.92 * target
    kind = case.joint.kind
    final = trace.positions[-1] if kind == "slide" else degrees(trace.positions[-1])
    state = ("fail" if trace.contacts else "pass" if reached else "insufficient")
    detail = ("Tiếp xúc với " + ", ".join(trace.contacts[:4]) if trace.contacts
              else "Đã tới hành trình yêu cầu." if reached else "Chưa tới hành trình yêu cầu.")
    return {"metrics": {"Hành trình cuối (m)" if kind == "slide" else "Góc cuối (°)": final,
                        "Đối tượng chạm": len(trace.contacts)},
            "checks": [{"id": "motion.travel", "label": LABELS[kind], "status": state,
                        "detail": detail + " MuJoCo " + trace.solver_version + " dùng proxy từ CAD; kiểm riêng khe và ren."}],
            "motion": {**case.joint.model_dump(by_alias=True, exclude={"exclude_part_ids"}),
                       "positions": trace.positions, "stepSeconds": DT * SUBSTEPS,
                       "movingPartIds": list(dict.fromkeys(item.part_id for item in case.colliders if item.moving))}}
