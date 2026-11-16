"""Maintenance and fixed-orientation installation checks on the study geometry."""

from collections import defaultdict
from hashlib import sha256
from math import isclose
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, NamedTuple

from pydantic import Field, StringConstraints

from .models import DesignError, Identifier, Model, Part, Point, PositiveNumber, Snapshot, Waypoints

if TYPE_CHECKING:
    from OCP.TopoDS import TopoDS_Shape


EPSILON_M = 1e-8
Label = Annotated[str, StringConstraints(min_length=1, max_length=400)]
Size = Annotated[list[PositiveNumber], Field(min_length=3, max_length=3)]
Ids = Annotated[list[Identifier], Field(max_length=100)]


class MaterialGroup(Model):
    kind: Identifier
    code: Identifier
    label: Label
    material: Label
    unit: Identifier


class Maintenance(Model):
    id: Identifier
    label: Label
    part_id: Identifier
    offset: Point
    size: Size
    obstacle_kinds: Ids
    ignore_part_ids: Ids = Field(default_factory=list)


class InstallStep(Model):
    id: Identifier
    label: Label
    part_id: Identifier
    waypoints: Waypoints
    requires: Ids = Field(default_factory=list)
    ignore_part_ids: Ids = Field(default_factory=list)
    obstacle_kinds: Ids | None = None


class Scenario(Model):
    id: Identifier
    label: Label
    description: Label
    initial_part_ids: Ids
    steps: Annotated[list[InstallStep], Field(min_length=1, max_length=100)]
    maintenance_ids: Ids | None = None


class MechanicalFixture(Model):
    fixture_id: Identifier
    source: Label
    bom: Annotated[list[MaterialGroup], Field(max_length=100)]
    maintenance: Annotated[list[Maintenance], Field(max_length=100)]
    scenarios: Annotated[list[Scenario], Field(max_length=20)]


class MechanicalParams(Model):
    scenario_id: Identifier | None = None
    installation_order: Ids | None = None


class Box(NamedTuple):
    low: list[float]
    high: list[float]

    def shifted(self, shift: list[float]) -> "Box":
        return Box([bound + delta for bound, delta in zip(self.low, shift)],
                   [bound + delta for bound, delta in zip(self.high, shift)])

    def wire(self) -> dict:
        return {"min": self.low, "max": self.high}


def _box(position: list[float], size: list[float]) -> Box:
    return Box([center - edge / 2 for center, edge in zip(position, size)],
               [center + edge / 2 for center, edge in zip(position, size)])


def _union(boxes: list[Box]) -> Box:
    return Box([min(bounds) for bounds in zip(*(box.low for box in boxes))],
               [max(bounds) for bounds in zip(*(box.high for box in boxes))])


def _overlap(left: Box, right: Box, axis: int) -> bool:
    return min(left.high[axis], right.high[axis]) - max(left.low[axis], right.low[axis]) > EPSILON_M


def _moving_axis(start: list[float], end: list[float]) -> int:
    moving = [axis for axis in range(3) if abs(start[axis] - end[axis]) > EPSILON_M]
    if len(moving) != 1:
        raise ValueError("Installation waypoints must define nonzero single-axis translations")
    return moving[0]


def _contact(start: Box, obstacle: Box, axis: int, displacement: float) -> float | None:
    if not all(_overlap(start, obstacle, fixed) for fixed in range(3) if fixed != axis):
        return None
    # Vary the moving face linearly on this segment. A tangency without penetration is allowed.
    t1 = (obstacle.low[axis] - start.high[axis]) / displacement
    t2 = (obstacle.high[axis] - start.low[axis]) / displacement
    first, last = sorted((t1, t2))
    if (min(last, 1.0) - max(first, 0.0)) * abs(displacement) <= EPSILON_M:
        return None
    return max(first, 0.0)


def _unique(ids: list[str], label: str) -> set[str]:
    ids_set = set(ids)
    if len(ids) != len(ids_set):
        raise ValueError(f"Duplicate {label} in mechanical fixture")
    return ids_set


def _validate_fixture(fixture: MechanicalFixture) -> None:
    _unique([group.kind for group in fixture.bom], "BOM kind")
    _unique([group.code for group in fixture.bom], "BOM code")
    zones = _unique([zone.id for zone in fixture.maintenance], "maintenance ID")
    _unique([scenario.id for scenario in fixture.scenarios], "scenario ID")
    for scenario in fixture.scenarios:
        steps = _unique([step.id for step in scenario.steps], "installation step ID")
        _unique([step.part_id for step in scenario.steps], "installed part ID")
        _unique(scenario.initial_part_ids, "initial part ID")
        if not set(scenario.maintenance_ids or ()).issubset(zones):
            raise ValueError(f"Scenario {scenario.id} references an unknown maintenance zone")
        pending = {step.id: set(step.requires) for step in scenario.steps}
        if any(not requires.issubset(steps) for requires in pending.values()):
            raise ValueError(f"Scenario {scenario.id} references an unknown prerequisite")
        while pending:
            ready = {step for step, requires in pending.items() if not requires}
            if not ready:
                raise ValueError(f"Scenario {scenario.id} contains a prerequisite cycle")
            pending = {step: requires - ready for step, requires in pending.items() if step not in ready}
        for step in scenario.steps:
            for start, end in zip(step.waypoints, step.waypoints[1:]):
                _moving_axis(start, end)


class Mechanical:
    def __init__(self, fixture_path: Path) -> None:
        self.fixture = MechanicalFixture.model_validate_json(fixture_path.read_bytes())
        _validate_fixture(self.fixture)

    def evaluate(self, snapshot: Snapshot, params: dict | None = None, *, cad_version: int = 0,
                 step_shapes: dict[str, "TopoDS_Shape"] | None = None, assets: list[dict] | None = None) -> dict:
        inputs = MechanicalParams.model_validate(params or {})
        if not self.fixture.scenarios and inputs.scenario_id is None and inputs.installation_order is None:
            return {"fixtureId": self.fixture.fixture_id, "revisionId": snapshot.revision_id, "cadVersion": cad_version,
                    "geometryMode": "step" if step_shapes else "envelope", "scenarioId": "", "source": self.fixture.source,
                    "initialPartIds": [], "scenarios": [], "maintenance": [], "installation": [],
                    "bom": self._bom(snapshot.parts), "drawing": self._drawing(snapshot.parts,
                        {part.id: _box(part.position, part.size) for part in snapshot.parts}), "issues": []}
        scenario = next((choice for choice in self.fixture.scenarios if choice.id == inputs.scenario_id), None)
        if inputs.scenario_id is None and self.fixture.scenarios:
            scenario = self.fixture.scenarios[0]
        if scenario is None:
            raise DesignError("unknown_mechanical_scenario", "Không tìm thấy kịch bản cơ khí.")
        steps = {step.id: step for step in scenario.steps}
        order = inputs.installation_order if inputs.installation_order is not None else list(steps)
        if len(order) != len(steps) or set(order) != steps.keys():
            raise DesignError("invalid_installation_order", "Thứ tự cần chứa mỗi bước lắp đúng một lần.")

        parts = {part.id: part for part in snapshot.parts}
        children = defaultdict(list)
        for part in parts.values():
            if part.parent_id is not None:
                children[part.parent_id].append(part.id)

        def subtree(part_id: str) -> set[str]:
            # The 40HC envelope is a display shell. Its contents are separate installed assemblies.
            mounted = {part_id}
            if parts[part_id].kind != "container":
                for child_id in children[part_id]:
                    mounted.update(subtree(child_id))
            return mounted

        def ancestors(part_id: str) -> set[str]:
            result = set()
            while (part_id := parts[part_id].parent_id) is not None:
                result.add(part_id)
            return result

        zones = [zone for zone in self.fixture.maintenance
                 if scenario.maintenance_ids is None or zone.id in scenario.maintenance_ids]
        referenced = set(scenario.initial_part_ids)
        for feature in (*steps.values(), *zones):
            referenced.update([feature.part_id, *feature.ignore_part_ids])
        if unknown := referenced - parts.keys():
            raise DesignError("missing_mechanical_part", f"Thiếu linh kiện trong phương án: {', '.join(sorted(unknown))}.")

        shapes = step_shapes or {}
        provenance = {item["partId"]: item for item in assets or []}
        shell_ids = {part_id for part_id in shapes if parts[part_id].kind == "container"}
        boxes = {part.id: _box(part.position, part.size) for part in parts.values()}
        cad_boxes = boxes.copy()
        solid_cache = shapes.copy()
        if shapes:
            from .cad_geometry import bounds, box_shape
            from .cad_maintenance import maintenance_intersection
            from .cad_motion import CONTACT_RESOLUTION_M, first_contact

            for part_id, shape in shapes.items():
                low, high = bounds(shape)
                cad_boxes[part_id] = Box(list(low), list(high))

            def solid(part_id: str):
                if part_id not in solid_cache:
                    part = parts[part_id]
                    solid_cache[part_id] = box_shape(part.position, part.size)
                return solid_cache[part_id]

        present = set().union(*(subtree(part_id) for part_id in scenario.initial_part_ids))
        planned = set(present)
        for step in steps.values():
            mounted = subtree(step.part_id)
            if mounted & planned:
                raise DesignError("mechanical_duplicate_assembly", f"Linh kiện của bước {step.label} đã được tính vào một cụm lắp.")
            planned.update(mounted)
        initial = sorted(present)
        issues = []

        def add_issue(rule: str, kind: str, feature_id: str, part_id: str, obstacles: list[str], message: str,
                      *, geometry: str = "envelope", cad_ids=(), verdict: str = "fail", **details) -> None:
            issue_id = sha256(f"{rule}\0{feature_id}".encode()).hexdigest()[:24]
            source = [self.fixture.source]
            if geometry == "step":
                source.append(f"OCCT · CAD v{cad_version}")
                for item in sorted(set(cad_ids) & provenance.keys()):
                    asset = provenance[item]
                    source.append(f'{item}: {asset["fileName"]} (SHA-256 {asset["sha256"]})')
            severity = "error" if geometry == "step" and verdict == "fail" else "warning"
            issues.append({"id": issue_id, "ruleId": rule, "severity": severity, "entityId": part_id,
                           "message": message, "source": " · ".join(source), "revisionId": snapshot.revision_id,
                           "verdict": verdict, "mechanical": {"kind": kind, "featureId": feature_id,
                                                            "obstacleIds": obstacles, "geometry": geometry, **details}})

        def eligible(excluded: set[str], candidates, kinds: list[str] | None) -> list[str]:
            return sorted(part_id for part_id in candidates - excluded
                          if part_id in shell_ids or (parts[part_id].kind != "container" and
                                                      (kinds is None or parts[part_id].kind in kinds)))

        maintenance = []
        for zone in zones:
            center = [value + offset for value, offset in zip(parts[zone.part_id].position, zone.offset)]
            region = _box(center, zone.size)
            excluded = (ancestors(zone.part_id) - shell_ids) | subtree(zone.part_id) | set(zone.ignore_part_ids)
            obstacle_ids = eligible(excluded, parts.keys(), zone.obstacle_kinds)
            obstacles = []
            volume = 0.0
            failed = []
            cad_hits = []
            for obstacle in obstacle_ids:
                if obstacle in shapes:
                    other = cad_boxes[obstacle]
                    if any(min(a, b) <= max(c, d) for a, b, c, d in zip(region.high, other.high, region.low, other.low)):
                        continue
                    try:
                        state, overlap = maintenance_intersection(center, zone.size, solid(obstacle))
                    except (ValueError, RuntimeError):
                        failed.append(obstacle)
                        continue
                    if state != "clash":
                        continue
                    cad_hits.append(obstacle)
                    volume += overlap
                elif not all(_overlap(region, boxes[obstacle], axis) for axis in range(3)):
                    continue
                obstacles.append(obstacle)
            geometry = "step" if shapes.keys() & set(obstacle_ids) else "envelope"
            error = None
            if failed:
                names = ", ".join(parts[item].label for item in failed)
                error = f"Không xác minh được vùng thao tác {zone.label} với {names} bằng OCCT."
                add_issue("mechanical.maintenance-unverified", "maintenance", zone.id, zone.part_id, failed,
                          error, geometry="step", cad_ids=failed, verdict="insufficient")
            if obstacles:
                names = ", ".join(parts[part_id].label for part_id in obstacles)
                measured = {"overlapM3": volume} if cad_hits else {}
                add_issue("mechanical.maintenance-overlap", "maintenance", zone.id, zone.part_id, obstacles,
                          f"Vùng thao tác {zone.label} chồng lên {names}."
                          + (f" Tổng giao với STEP: {volume * 1000:.6g} L." if cad_hits else ""),
                          geometry="step" if cad_hits else "envelope", cad_ids=cad_hits, **measured)
            maintenance.append({"id": zone.id, "label": zone.label, "partId": zone.part_id, **region.wire(),
                                "obstacleIds": sorted(set(obstacles + failed)), "geometry": geometry,
                                "verdict": "fail" if obstacles else "insufficient" if failed else "pass"})
            if cad_hits:
                maintenance[-1]["overlapM3"] = volume
            if error:
                maintenance[-1]["analysisError"] = error

        installation = []
        completed: set[str] = set()
        stopped = False
        for step_id in order:
            step = steps[step_id]
            part = parts[step.part_id]
            if any(not isclose(value, target, abs_tol=EPSILON_M, rel_tol=0)
                   for value, target in zip(step.waypoints[-1], part.position)):
                raise DesignError("mechanical_path_target", f"Điểm cuối tuyến lắp {step.label} lệch vị trí linh kiện.")
            mounted = subtree(part.id)
            envelope = _union([cad_boxes[part_id] for part_id in mounted])
            points = step.waypoints
            translated = [envelope.shifted([value - home for value, home in zip(point, part.position)]) for point in points]
            swept = [_union([start, end]).wire() for start, end in zip(translated, translated[1:])]
            missing = sorted(set(step.requires) - completed)
            result = {"id": step.id, "label": step.label, "partId": part.id, "presentPartIds": sorted(present),
                      "waypoints": points, "swept": swept, "missingStepIds": missing,
                      "obstacleIds": [], "state": "waiting"}
            if stopped or missing:
                if missing and not stopped:
                    add_issue("mechanical.installation-prerequisite", "installation", step.id, part.id, [],
                              f"Bước {step.label} cần hoàn tất: {', '.join(steps[item].label for item in missing)}.")
                stopped = True
            else:
                excluded = (ancestors(part.id) - shell_ids) | mounted | set(step.ignore_part_ids)
                obstacles = eligible(excluded, present, step.obstacle_kinds)
                use_cad = bool(shapes.keys() & (mounted | set(obstacles)))
                result["geometry"] = "step" if use_cad else "envelope"
                for index, (start, end) in enumerate(zip(points, points[1:])):
                    axis = _moving_axis(start, end)
                    displacement = end[axis] - start[axis]
                    start_shift = [value - home for value, home in zip(start, part.position)]
                    end_shift = [value - home for value, home in zip(end, part.position)]
                    contacts = []
                    failures = []
                    for obstacle in obstacles:
                        if obstacle not in shapes and not (shapes.keys() & mounted):
                            fraction = _contact(translated[index], boxes[obstacle], axis, displacement)
                            if fraction is not None:
                                contacts.append((fraction, obstacle, part.id, None))
                            continue
                        for member in sorted(mounted):
                            if member not in shapes and obstacle not in shapes:
                                fraction = _contact(cad_boxes[member].shifted(start_shift), boxes[obstacle], axis, displacement)
                                if fraction is not None:
                                    contacts.append((fraction, obstacle, member, None))
                                continue
                            try:
                                contact = first_contact(solid(member), solid(obstacle), start_shift, end_shift)
                            except (ValueError, RuntimeError):
                                failures.append((obstacle, member))
                                continue
                            if contact is not None:
                                contacts.append((contact.fraction, obstacle, member, contact.point))
                    if failures:
                        affected = sorted({obstacle for obstacle, _ in failures})
                        names = ", ".join(parts[item].label for item in affected)
                        error = f"Không xác minh được điểm chạm của {step.label} với {names} bằng OCCT."
                        result.update(state="unverified", obstacleIds=affected, analysisError=error)
                        add_issue("mechanical.installation-unverified", "installation", step.id, part.id, affected,
                                  error, geometry="step", cad_ids=[item for pair in failures for item in pair],
                                  verdict="insufficient")
                        stopped = True
                        break
                    if not contacts:
                        continue
                    first = min(contacts, key=lambda candidate: (candidate[0], candidate[3] is None))[0]
                    coincident = [item for item in contacts if abs(item[0] - first) * abs(displacement) <= EPSILON_M]
                    first_obstacles = sorted({obstacle for _, obstacle, _, _ in coincident})
                    witness = next((item for item in coincident if item[0] == first and item[3] is not None), None)
                    names = ", ".join(parts[obstacle].label for obstacle in first_obstacles)
                    result.update(state="blocked", obstacleIds=first_obstacles, stopSegmentIndex=index, stopFraction=first,
                                  stopAt=[a + first * (b - a) for a, b in zip(start, end)])
                    details = {}
                    if witness is not None:
                        details["contact"] = {"segmentIndex": index, "fraction": first, "point": list(witness[3]),
                                              "resolutionM": CONTACT_RESOLUTION_M}
                        result.update(details)
                    add_issue("mechanical.installation-collision", "installation", step.id, part.id, first_obstacles,
                              f"Tuyến lắp {step.label} chạm {names}. Kiểm tra thứ tự hoặc tuyến di chuyển.",
                              geometry="step" if witness else "envelope",
                              cad_ids=[item for _, obstacle, member, _ in coincident for item in (obstacle, member)],
                              **details)
                    stopped = True
                    break
                if not stopped:
                    result["state"] = "ready"
                    present.update(mounted)
                    completed.add(step.id)
            installation.append(result)

        return {"fixtureId": self.fixture.fixture_id, "revisionId": snapshot.revision_id, "cadVersion": cad_version,
                "geometryMode": "step" if shapes else "envelope",
                "scenarioId": scenario.id, "source": self.fixture.source, "initialPartIds": initial,
                "scenarios": [{"id": item.id, "label": item.label, "description": item.description}
                              for item in self.fixture.scenarios],
                "maintenance": maintenance, "installation": installation, "bom": self._bom(snapshot.parts),
                "drawing": self._drawing(snapshot.parts, boxes), "issues": issues}

    def _bom(self, parts: list[Part]) -> list[dict]:
        by_kind = defaultdict(list)
        for part in parts:
            by_kind[part.kind].append(part.id)
        return [{"code": group.code, "label": group.label, "material": group.material,
                 "quantity": len(by_kind[group.kind]), "partIds": sorted(by_kind[group.kind]), "unit": group.unit}
                for group in self.fixture.bom if group.kind in by_kind]

    @staticmethod
    def _drawing(parts: list[Part], boxes: dict[str, Box]) -> dict:
        if not boxes:
            return {"views": []}
        bounds = _union(list(boxes.values()))
        views = []
        for view_id, label, horizontal, vertical in (("top", "Mặt bằng", 0, 2),
                                                      ("front", "Mặt đứng", 0, 1),
                                                      ("right", "Mặt bên", 2, 1)):
            views.append({"id": view_id, "label": label, "horizontalAxis": "xyz"[horizontal],
                          "verticalAxis": "xyz"[vertical], "bounds": {
                              "min": [bounds.low[horizontal], bounds.low[vertical]],
                              "max": [bounds.high[horizontal], bounds.high[vertical]],
                          }, "parts": [{"partId": part.id, "label": part.label, "kind": part.kind,
                                        "x": boxes[part.id].low[horizontal], "y": boxes[part.id].low[vertical],
                                        "width": part.size[horizontal], "height": part.size[vertical]}
                                       for part in parts]})
        return {"views": views}
