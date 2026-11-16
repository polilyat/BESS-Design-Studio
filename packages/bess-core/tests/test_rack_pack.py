from copy import deepcopy

from bess_core.rack_pack import assemble, library, verify
from bess_core.repository import validate_fixture


def test_rack_pack_uses_versioned_components_and_checks_interference():
    entries = library({"name": "pack-photo.png", "sha256": "a" * 64}, {"bank": "visible"})
    versions = {item["version"] for item in entries}
    assert len(versions) == len(entries)
    design = assemble("test-rack", "Rack", entries)
    validate_fixture(design)
    assert all(part.component_version in versions for part in design.parts[1:])
    assert sum(part.kind == "battery-bank" for part in design.parts) == 2
    assert not design.connections
    checks = {item["id"]: item for item in verify(design, entries)}
    assert checks["cad.dimensions"]["status"] == checks["cad.clash"]["status"] == "pass"
    assert checks["electrical.unconfirmed"]["status"] == "insufficient"
    altered = deepcopy(entries)
    altered[0]["sizeM"][0] *= 2
    right_bank = next(part for part in design.parts if part.id == "bank-right")
    right_bank.position[0] = -.1
    updated = {item["id"]: item for item in verify(design, altered)}
    assert updated["cad.dimensions"]["status"] == "fail"
    assert "bank-right" in updated["cad.clash"]["partIds"]
