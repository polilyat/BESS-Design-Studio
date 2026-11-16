from bess_core.powerstack import assemble, library, verify
from bess_core.repository import validate_fixture
from bess_core.server.graph import route


def test_powerstack_reference_topology_and_geometry():
    entries = library()
    design = assemble("st255-test", "PowerStack", entries)
    validate_fixture(design)
    checks = {row["id"]: row["status"] for row in verify(design, entries)}
    assert checks["powerstack.topology"] == checks["cad.fit"] == checks["cad.clash"] == "pass"
    assert checks["safety.fire"] == "insufficient"
    assert sum(part.kind == "battery-bank" for part in design.parts) == 4
    design.connections.pop(0)
    assert next(row for row in verify(design, entries) if row["id"] == "powerstack.topology")["status"] == "fail"


def test_powerstack_routes_from_viewer_link_and_name():
    assert route({"project_kind": "design", "question":
                  "Dựng hệ BESS theo https://baermedia-digital-events.com/sungrow/3d-energy-solutions/#/powerstack-st255"
                  }) == {"powerstack_request": True}
    assert not route({"project_kind": "design", "question": "Đọc thông số ST255CS-2H"}).get("powerstack_request")
    assert not route({"project_kind": "design", "question": "Đối chiếu tài liệu ST255CS-2H tại nơi lắp đặt",
                      "has_reference": True}).get("powerstack_request")
