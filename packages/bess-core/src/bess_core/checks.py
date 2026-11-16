import math
from collections import Counter, defaultdict
from hashlib import sha256

from .models import Cable, ElectricalRuleResult, Fixture, Issue, Port, Route, RouteResult, Snapshot


SOURCE = "SYSTEM_DESIGN.md §7 · mô hình một dây dẫn, dữ liệu tổng hợp"
ERC_SOURCE = "ENGINEERING_WORKSPACE.md §2 · kiểm tra cấu trúc fixture"
RULE_VERSION = 1
GEOMETRY_TOLERANCE_M = 1e-8
PE_DOMAINS = {"pe", "protective-earth"}
POLARITIES = {"positive", "negative"}
ELECTRICAL_RULES = (
    ("erc.polarity", "Đấu sai cực trên dây DC", ["Cực tính", "Pin", "Nguồn", "Dây dẫn"]),
    ("erc.open-connection", "Dây hở đầu", ["Hở mạch", "Dây dẫn"]),
    ("erc.unconnected-terminal", "Cổng bắt buộc chưa nối", ["Hở mạch", "Pin", "Nguồn"]),
    ("erc.short-circuit", "Hai cực của một thiết bị chung mạng dây", ["Chập mạch", "Pin", "Nguồn", "Dây dẫn"]),
    ("erc.protective-earth", "Liên tục tới điểm tiếp địa bảo vệ (PE)", ["Tiếp địa", "Dây dẫn"]),
    ("erc.incompatible-domain", "Cổng và dây khác miền điện", ["Miền điện", "Dây dẫn"]),
    ("erc.same-terminal", "Hai đầu dây trùng cổng", ["Đấu nối", "Dây dẫn"]),
)


def anchors_match(route: Route, start: Port | None, end: Port | None) -> bool:
    return (
        start is not None
        and end is not None
        and math.dist(route.points[0], start.position) <= GEOMETRY_TOLERANCE_M
        and math.dist(route.points[-1], end.position) <= GEOMETRY_TOLERANCE_M
    )


def calculate_cable(route: Route, cable: Cable) -> tuple[float, float, float, float]:
    length_m = sum(math.dist(left, right) for left, right in zip(route.points, route.points[1:]))
    resistance = cable.resistivity_ohm_m * length_m / cable.area_m2 + cable.contact_resistance_ohm
    return length_m, resistance, cable.current_a * resistance, cable.current_a**2 * resistance


def cable_result_verified(
    route: Route,
    cable: Cable,
    result: tuple[float | None, float | None, float | None, float | None],
) -> bool:
    # Check from the canonical coordinates and unit inputs without calling the adapter.
    length = math.fsum(
        math.hypot(*(end - start for start, end in zip(left, right)))
        for left, right in zip(route.points[:-1], route.points[1:])
    )
    resistance = length * (cable.resistivity_ohm_m / cable.area_m2) + cable.contact_resistance_ohm
    expected = (length, resistance, resistance * cable.current_a, resistance * cable.current_a * cable.current_a)
    return length > 0 and all(
        actual is not None and math.isfinite(actual)
        and math.isclose(actual, target, rel_tol=1e-10, abs_tol=1e-12)
        for actual, target in zip(result, expected, strict=True)
    )


def evaluate(
    fixture: Fixture,
    revision_id: str,
    number: int,
    *,
    stored_routes: dict[str, RouteResult] | None = None,
) -> Snapshot:
    ports = {port.id: port for port in fixture.ports}
    connections = {connection.id: connection for connection in fixture.connections}
    issues: list[Issue] = []
    invalid_connections: set[str] = set()

    def add_issue(
        rule: str,
        entity: str,
        message: str,
        *,
        port: str | None = None,
        insufficient: bool = False,
        source: str = ERC_SOURCE,
    ) -> None:
        key = sha256(f"{rule}\0{entity}\0{port}".encode()).hexdigest()[:24]
        issues.append(Issue(id=key, ruleId=rule, severity="warning" if insufficient else "error",
                            entityId=entity, portId=port, message=message, source=source,
                            revisionId=revision_id, verdict="insufficient" if insufficient else "fail"))

    connected: set[str] = set()
    roots = {port_id: port_id for port_id in ports}
    dc_pairs = False

    def find(identifier: str) -> str:
        while roots[identifier] != identifier:
            roots[identifier] = roots[roots[identifier]]
            identifier = roots[identifier]
        return identifier

    for connection in fixture.connections:
        start = ports.get(connection.from_port_id)
        end = ports.get(connection.to_port_id)
        attached = [port for port in (start, end) if port is not None]
        if len(attached) != 2:
            invalid_connections.add(connection.id)
            add_issue("erc.open-connection", connection.id, "Kết nối còn đầu dây hở.")
        for port in {port.id: port for port in attached}.values():
            if port.domain != connection.domain:
                invalid_connections.add(connection.id)
                add_issue("erc.incompatible-domain", connection.id,
                          f"Cổng {port.label} thuộc miền {port.domain}, yêu cầu {connection.domain}.", port=port.id)
        if start is not None and end is not None:
            if start.id != end.id and start.domain == end.domain == connection.domain:
                connected.update((start.id, end.id))
                roots[find(start.id)] = find(end.id)
                dc_pairs |= connection.domain == "dc" and {start.polarity, end.polarity} <= POLARITIES
            if start.id == end.id:
                invalid_connections.add(connection.id)
                add_issue("erc.same-terminal", connection.id, "Hai đầu dây đang dùng cùng một cổng.", port=end.id)
            elif (connection.domain == "dc" and start.domain == end.domain == "dc"
                  and {start.polarity, end.polarity} == POLARITIES):
                invalid_connections.add(connection.id)
                add_issue("erc.polarity", connection.id, "Hai đầu của dây DC có cực tính khác nhau.", port=end.id)

    for port in fixture.ports:
        if port.required and port.id not in connected:
            add_issue("erc.unconnected-terminal", port.part_id,
                      f"Cổng bắt buộc {port.label} chưa được nối.", port=port.id)

    polarized = defaultdict(lambda: defaultdict(list))
    for port in fixture.ports:
        if port.polarity in POLARITIES and port.domain not in PE_DOMAINS:
            polarized[port.part_id, port.domain][port.polarity].append(port.id)
    short_check = False
    for (part_id, domain), terminals in polarized.items():
        if terminals.keys() != POLARITIES:
            continue
        short_check = True
        positive_nets = {find(port_id) for port_id in terminals["positive"]}
        for port_id in terminals["negative"]:
            if find(port_id) in positive_nets:
                add_issue("erc.short-circuit", part_id,
                          f"Cực dương và cực âm của thiết bị thuộc miền {domain} nối chung qua dây dẫn.",
                          port=port_id)

    pe_references = {part.id for part in fixture.parts if part.kind == "protective-earth-reference"}
    pe_ports = [port for port in fixture.ports if port.domain in PE_DOMAINS]
    pe_roots = {find(port.id) for port in pe_ports if port.part_id in pe_references}
    pe_targets = [port for port in pe_ports if port.required and port.part_id not in pe_references]
    for port in pe_targets:
        if pe_roots and find(port.id) not in pe_roots:
            add_issue("erc.protective-earth", port.part_id,
                      f"Cổng PE {port.label} chưa có đường dây tới điểm tiếp địa bảo vệ.", port=port.id)

    applicability = {
        "erc.polarity": "pass" if dc_pairs else "not_applicable",
        "erc.open-connection": "pass" if connections else "not_applicable",
        "erc.unconnected-terminal": "pass" if any(port.required for port in fixture.ports) else "not_applicable",
        "erc.short-circuit": "pass" if short_check else "insufficient" if polarized else "not_applicable",
        "erc.protective-earth": ("pass" if pe_roots and pe_targets else
                                 "insufficient" if fixture.ports else "not_applicable"),
        "erc.incompatible-domain": "pass" if connected or any(
            wire.from_port_id in ports or wire.to_port_id in ports for wire in fixture.connections
        ) else "not_applicable",
        "erc.same-terminal": "pass" if connected else "not_applicable",
    }
    counts = Counter(issue.rule_id for issue in issues)
    electrical_rules = [
        ElectricalRuleResult(id=rule_id, label=label, tags=tags, issueCount=counts[rule_id],
                             status="fail" if counts[rule_id] else applicability[rule_id])
        for rule_id, label, tags in ELECTRICAL_RULES
    ]

    routes: list[RouteResult] = []
    for route in fixture.routes:
        connection = connections[route.connection_id]
        route_result = RouteResult.model_validate(route.model_dump(by_alias=True))
        route_result.needs_reroute = not anchors_match(
            route, ports.get(connection.from_port_id), ports.get(connection.to_port_id)
        )
        if route_result.needs_reroute:
            add_issue("route.anchor", route.id, "Cần chỉnh lại tuyến để khớp với hai cổng hiện tại.",
                      insufficient=True, source=SOURCE)
        elif any(math.dist(left, right) <= GEOMETRY_TOLERANCE_M
                 for left, right in zip(route.points, route.points[1:])):
            route_result.needs_reroute = True
            add_issue("route.coincident-points", route.id, "Bỏ điểm trùng liền kề trên tuyến cáp.",
                      insufficient=True, source=SOURCE)
        elif connection.id not in invalid_connections:
            try:
                if stored_routes is None:
                    result = calculate_cable(route, fixture.cable)
                else:
                    saved = stored_routes.get(route.id)
                    result = None if saved is None else (
                        saved.length_m, saved.resistance_ohm, saved.voltage_drop_v, saved.loss_w,
                    )
                verified = result is not None and cable_result_verified(route, fixture.cable, result)
            except OverflowError:
                verified = False
            if verified and result is not None:
                (route_result.length_m, route_result.resistance_ohm,
                 route_result.voltage_drop_v, route_result.loss_w) = result
            else:
                add_issue("route.cable-evidence", route.id,
                          "Kết quả điện của cáp không khớp với phép kiểm độc lập. Cần tính lại.",
                          insufficient=True, source=SOURCE)
        routes.append(route_result)

    return Snapshot(studyId=fixture.study_id, title=fixture.title, revisionId=revision_id,
                    revisionNumber=number, parts=fixture.parts, ports=fixture.ports,
                    connections=fixture.connections, routes=routes, issues=issues,
                    electricalRules=electrical_rules)
