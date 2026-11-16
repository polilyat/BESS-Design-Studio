"""Compile a parameterized battery pack into a Studio design snapshot."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, HttpUrl, TypeAdapter, field_validator, model_validator

from .models import Connection, Fixture, Model, Part, Port, Route
from .module_design import blank_module
from .pack_assembly import (
    BUSBAR_THICKNESS_M, TOPWELL_ASSEMBLY, TOPWELL_CELL_LABEL, TOPWELL_GAP_MM, TOPWELL_SIZE_MM, TOPWELL_SOURCE,
    module_takeoff_x, topwell_cell_cad, topwell_hardware,
)


MAX_CELLS = 96
DEFAULT_GAP_MM = 3.0


class PackRequirements(Model):
    series_cells: int = Field(ge=1, le=24)
    parallel_cells: int = Field(ge=1, le=8)
    cell_label: str = Field(min_length=1, max_length=80)
    cell_size_mm: list[Annotated[FiniteFloat, Field(ge=5, le=500)]] = Field(min_length=3, max_length=3)
    gap_mm: FiniteFloat = Field(default=DEFAULT_GAP_MM, ge=1, le=50)
    cell_shape: Literal["box", "cylinder"] = "box"
    dimension_source: str | None = Field(default=None, max_length=500, exclude_if=lambda value: value is None)
    assembly: Literal["topwell-ifr21700-4s2p"] | None = Field(default=None, exclude_if=lambda value: value is None)

    @field_validator("cell_label")
    @classmethod
    def normalize_label(cls, label: str) -> str:
        normalized = " ".join(label.split())
        if not normalized:
            raise ValueError("Cần tên hoặc loại cell.")
        return normalized

    @field_validator("dimension_source")
    @classmethod
    def validate_source(cls, source: str | None) -> str | None:
        if source is not None:
            url = TypeAdapter(HttpUrl).validate_python(source)
            if url.scheme != "https" or url.username or url.password:
                raise ValueError("Nguồn kích thước cần là liên kết HTTPS công khai.")
        return source

    @model_validator(mode="after")
    def validate_layout(self):
        if self.series_cells * self.parallel_cells > MAX_CELLS:
            raise ValueError(f"Số cell tối đa là {MAX_CELLS}.")
        if self.cell_shape == "cylinder" and self.cell_size_mm[0] != self.cell_size_mm[2]:
            raise ValueError("Cell hình trụ cần chiều rộng và chiều sâu cùng bằng đường kính.")
        if self.assembly and (
            (self.series_cells, self.parallel_cells) != (4, 2) or self.cell_shape != "cylinder"
            or tuple(self.cell_size_mm) != TOPWELL_SIZE_MM or self.cell_label != TOPWELL_CELL_LABEL
            or self.dimension_source != TOPWELL_SOURCE or self.gap_mm != TOPWELL_GAP_MM
        ):
            raise ValueError("Cụm Topwell đã đăng ký dùng Topwell IFR21700 TWE0501 4S2P, Ø21,7 × 70,8 mm và khe 3 mm.")
        return self


def pack_label(requirements: PackRequirements) -> str:
    return f"Module {requirements.series_cells}S{requirements.parallel_cells}P"


def compile_pack(study_id: str, title: str, requirements: PackRequirements, *, lift_routes=False) -> Fixture:
    fixture = blank_module(study_id, title)
    series, parallel = requirements.series_cells, requirements.parallel_cells
    width, height, depth = [value / 1000 for value in requirements.cell_size_mm]
    gap = requirements.gap_mm / 1000
    pitch_x, pitch_z = width + gap, depth + gap
    span_x, span_z = series * pitch_x + gap, parallel * pitch_z + gap
    assembly = requirements.assembly == TOPWELL_ASSEMBLY
    lower, upper = (-0.005, height + BUSBAR_THICKNESS_M) if assembly else (-gap, height + gap)
    module = Part(id="module-pack", label=pack_label(requirements), kind="module",
                  position=[0, (lower + upper) / 2, 0],
                  size=[span_x + (0.004 if assembly else 0.0), upper - lower, span_z + (0.004 if assembly else 0.0)])
    fixture.parts.append(module)
    ports: dict[str, Port] = {}

    def terminal(part: Part, polarity: str, position: list[float], *, required: bool = True) -> str:
        port = Port(id=f"{part.id}-{polarity}", partId=part.id, label="+" if polarity == "positive" else "−",
                    domain="battery-series", polarity=polarity, position=position, required=required)
        ports[port.id] = port
        return port.id

    negative_at = [module_takeoff_x(-1.5 * pitch_x), -BUSBAR_THICKNESS_M, 0] if assembly else [-span_x / 2, 0, 0]
    positive_at = [module_takeoff_x(1.5 * pitch_x), -BUSBAR_THICKNESS_M, 0] if assembly else [span_x / 2, height, 0]
    pack_negative = terminal(module, "negative", negative_at, required=False)
    pack_positive = terminal(module, "positive", positive_at, required=False)
    for group in range(1, series + 1):
        x = (group - (series + 1) / 2) * pitch_x
        for branch in range(1, parallel + 1):
            z = (branch - (parallel + 1) / 2) * pitch_z
            positive_up = not assembly or group % 2 == 1
            size = [width, height, depth]
            cell = Part(id=f"cell-{group}-{branch}", label=requirements.cell_label, kind="cell",
                        position=[x, height / 2, z], size=size, parentId=module.id, cellShape=requirements.cell_shape,
                        cad=topwell_cell_cad(size, positive_up=positive_up) if assembly else None)
            fixture.parts.append(cell)
            terminal(cell, "negative", [x, 0.0 if positive_up else height, z])
            terminal(cell, "positive", [x, height if positive_up else 0.0, z])

    if assembly:
        fixture.parts.extend(topwell_hardware(module.id, fixture.parts[1:], height, pitch_x, pitch_z, span_x, span_z))

    def connect(identifier: str, label: str, start: str, end: str) -> None:
        fixture.connections.append(Connection(id=identifier, label=label, fromPortId=start,
                                              toPortId=end, domain="battery-series"))
        if assembly:
            return
        origin, destination = ports[start].position, ports[end].position

        def lift(point):
            x, y, z = point
            return [x, y + (gap / 2 if y else -gap / 2), z] if lift_routes else point

        departure, arrival = lift(origin), lift(destination)
        points = [departure, arrival]
        if departure[1] != arrival[1]:
            edge = span_z / 2
            points = [departure, [departure[0], departure[1], edge]]
            if lift_routes:
                mid = (departure[0] + arrival[0]) / 2
                points.extend([[mid, departure[1], edge], [mid, arrival[1], edge]])
            points.extend([[arrival[0], arrival[1], edge], arrival])
        if lift_routes:
            points = [origin, *points, destination]
        fixture.routes.append(Route(id=f"route-{identifier}", connectionId=identifier, label=label, points=points))

    for branch in range(1, parallel + 1):
        connect(f"pack-negative-{branch}", "Cực âm module", pack_negative, f"cell-1-{branch}-negative")
        connect(f"pack-positive-{branch}", "Cực dương module", f"cell-{series}-{branch}-positive", pack_positive)
    for group in range(1, series):
        label = f"Nối tiếp nhóm {group}–{group + 1}"
        junction = f"cell-{group}-1-positive"
        for branch in range(1, parallel + 1):
            if branch > 1:
                connect(f"series-{group}-from-{branch}", label, f"cell-{group}-{branch}-positive", junction)
            connect(f"series-{group}-to-{branch}", label, junction, f"cell-{group + 1}-{branch}-negative")

    fixture.ports = list(ports.values())
    return fixture
