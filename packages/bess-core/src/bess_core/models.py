from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from pydantic.alias_generators import to_camel


Identifier = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Point = Annotated[list[FiniteFloat], Field(min_length=3, max_length=3)]
Waypoints = Annotated[list[Point], Field(min_length=2, max_length=512)]
PositiveNumber = Annotated[FiniteFloat, Field(gt=0)]
NonnegativeNumber = Annotated[FiniteFloat, Field(ge=0)]


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", strict=True)


class CadPrimitive(Model):
    shape: Literal["box", "cylinder", "front-cylinder", "front-capsule", "front-triangle"]
    offset: Point
    size: Annotated[list[PositiveNumber], Field(min_length=3, max_length=3)]


class PartCad(Model):
    material: str
    source: str
    net_id: Identifier | None = Field(default=None, exclude_if=lambda value: value is None)
    terminal_up: Literal["positive", "negative"] | None = Field(default=None, exclude_if=lambda value: value is None)
    base: CadPrimitive
    additions: list[CadPrimitive] = Field(default_factory=list, max_length=20)
    cutouts: list[CadPrimitive] = Field(default_factory=list, max_length=20)


class Part(Model):
    id: Identifier
    label: str
    kind: str
    position: Point
    size: Annotated[list[PositiveNumber], Field(min_length=3, max_length=3)]
    parent_id: Identifier | None = None
    cell_shape: Literal["box", "cylinder"] | None = Field(default=None, exclude_if=lambda value: value is None)
    cad: PartCad | None = Field(default=None, exclude_if=lambda value: value is None)
    component_version: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$",
                                          exclude_if=lambda value: value is None)


class Port(Model):
    id: Identifier
    part_id: Identifier
    label: str
    domain: str
    polarity: str
    position: Point
    required: bool


class Connection(Model):
    id: Identifier
    label: str
    from_port_id: Identifier | None
    to_port_id: Identifier | None
    domain: str


class Route(Model):
    id: Identifier
    connection_id: Identifier
    label: str
    points: Waypoints


class Cable(Model):
    resistivity_ohm_m: PositiveNumber
    area_m2: PositiveNumber
    contact_resistance_ohm: NonnegativeNumber
    current_a: FiniteFloat


class Fixture(Model):
    study_id: Identifier
    title: str
    parts: list[Part]
    ports: list[Port]
    connections: list[Connection]
    routes: list[Route]
    cable: Cable


class RouteResult(Route):
    length_m: float | None = None
    resistance_ohm: float | None = None
    voltage_drop_v: float | None = None
    loss_w: float | None = None
    needs_reroute: bool = False


class RegulationReference(Model):
    source_id: Identifier
    source_title: str
    source_url: str
    clause: str
    dossier_id: Identifier
    dossier_version: int
    rule_version: int | str
    authority: str | None = None
    source_page: int | None = None


class MechanicalContact(Model):
    segment_index: Annotated[int, Field(ge=0)]
    fraction: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
    point: Point
    resolution_m: PositiveNumber


class MechanicalReference(Model):
    kind: Literal["maintenance", "installation"]
    feature_id: Identifier
    obstacle_ids: list[Identifier]
    geometry: Literal["step", "envelope"] | None = None
    contact: MechanicalContact | None = None
    overlap_m3: PositiveNumber | None = None


class Issue(Model):
    id: Identifier
    rule_id: Identifier
    severity: Literal["error", "warning", "info"]
    entity_id: Identifier
    port_id: Identifier | None = None
    message: str
    source: str
    revision_id: Identifier
    verdict: Literal["fail", "insufficient", "pass"]
    regulation: RegulationReference | None = None
    mechanical: MechanicalReference | None = None


class ElectricalRuleResult(Model):
    id: Identifier
    label: str
    tags: list[str]
    status: Literal["fail", "insufficient", "pass", "not_applicable"]
    issue_count: int


class Snapshot(Model):
    study_id: Identifier
    title: str
    revision_id: Identifier
    revision_number: int
    parts: list[Part]
    ports: list[Port]
    connections: list[Connection]
    routes: list[RouteResult]
    issues: list[Issue]
    electrical_rules: list[ElectricalRuleResult] = Field(default_factory=list, exclude_if=lambda value: not value)
    site_rule_context: dict[str, object] | None = None


class Standard(Model):
    id: Identifier
    title: str
    authority: str
    edition: str
    scope: str
    url: Annotated[str, StringConstraints(pattern=r"^https://[^\s]+$")]
    evidence: str
    category: str


class Reroute(Model):
    kind: Literal["reroute"]
    route_id: Identifier
    waypoints: Waypoints


class SetEndpoint(Model):
    kind: Literal["set_endpoint"]
    connection_id: Identifier
    end: Literal["from", "to"]
    port_id: Identifier | None


class ApplyParams(Model):
    request_id: Identifier
    expected_revision_id: Identifier
    operation: Annotated[Reroute | SetEndpoint, Field(discriminator="kind")]
    expected_context_version: Identifier | None = None


class PreviewRouteParams(Model):
    expected_revision_id: Identifier
    route_id: Identifier
    waypoints: Waypoints
    expected_context_version: Identifier | None = None


class PreviewEndpointParams(Model):
    expected_revision_id: Identifier
    operation: SetEndpoint
    expected_context_version: Identifier | None = None


PreviewParams = PreviewRouteParams | PreviewEndpointParams


class Request(Model):
    id: Identifier | int
    method: Identifier
    params: dict[str, object]


class DesignError(Exception):
    def __init__(self, code: str, message: str, **details: object) -> None:
        super().__init__(message)
        self.code = code
        self.details = details
