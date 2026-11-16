from hashlib import sha256

import pytest

from bess_core.chat_media import Attachment
from bess_core.models import DesignError
from bess_core.oem_bundle import OemBundle, map_oem_bundle


def _inputs():
    attachments = [Attachment(f"{kind}.pdf", "application/pdf", f"source {kind}".encode())
                   for kind in ("assembly", "electrical", "cooling")]
    model, revision = "BESS-TEST", "HW-03"

    def document(index):
        source = attachments[index]
        return {"name": source.name, "sha256": sha256(source.data).hexdigest(), "model": model,
                "hardwareRevision": revision, "drawingNumber": f"DWG-{index}",
                "locator": {"page": 1, "locator": "Title block"}}

    def row(item, label=None):
        return {"item": item, "evidence": {"page": 2, "locator": label or item["id"]}}

    def part(part_id, location, kind):
        return row({"id": part_id, "label": part_id, "kind": kind, "position": [location, 0, 0], "size": [.4, .4, .4],
                    "cad": None if kind == "protective-earth-reference" else
                    {"base": {"shape": "box", "offset": [0, 0, 0], "size": [.4, .4, .4]},
                     "material": "steel", "source": "DWG-0"}})

    def port(part_id, suffix, domain, polarity, location):
        return row({"id": f"{part_id}-{suffix}", "partId": part_id, "label": suffix, "domain": domain,
                    "polarity": polarity, "position": [location, 0, 0], "required": True})

    def connection(link_id, domain, a, b):
        return row({"id": link_id, "label": link_id, "fromPortId": a, "toPortId": b, "domain": domain})

    bundle = {"model": model, "hardwareRevision": revision,
              "assembly": {"document": document(0), "parts": [part("battery", 0, "battery-bank"), part("pcs", 1, "pcs"),
                                                                part("pump", 2, "cooling"), part("earth", 3, "protective-earth-reference")],
                           "ports": [port("battery", "+", "dc", "positive", .2), port("battery", "-", "dc", "negative", 0),
                                     port("pcs", "+", "dc", "positive", .8), port("pcs", "-", "dc", "negative", 1),
                                     port("earth", "pe", "pe", "earth", 3), port("battery", "pe", "pe", "earth", 0),
                                     port("pcs", "pe", "pe", "earth", 1),
                                     port("battery", "in", "coolant", "inlet", 0), port("battery", "out", "coolant", "outlet", .2),
                                     port("pump", "in", "coolant", "inlet", 2), port("pump", "out", "coolant", "outlet", 2.2)]},
              "electrical": {"document": document(1),
                             "wires": [connection("dc-positive", "dc", "battery-+", "pcs-+"),
                                       connection("dc-negative", "dc", "battery--", "pcs--"),
                                       connection("pe-battery", "pe", "battery-pe", "earth-pe"),
                                       connection("pe-pcs", "pe", "pcs-pe", "earth-pe")],
                             "routes": [row({"id": "route-dc-positive", "connectionId": "dc-positive", "label": "Positive cable route",
                                             "points": [[.2, 0, 0], [.8, 0, 0]]})],
                             "cable": row({"resistivityOhmM": 1.72e-8, "areaM2": 0.00005,
                                            "contactResistanceOhm": 0., "currentA": 12.}, "Cable Schedule"),
                             "protectiveEarthPorts": [row("battery-pe", "Battery bond"), row("pcs-pe", "PCS bond")]},
              "cooling": {"document": document(2),
                          "links": [connection("supply", "coolant", "pump-out", "battery-in"),
                                    connection("return", "coolant", "battery-out", "pump-in")]}}
    args = {"model": model, "hardware_revision": revision, "title": "Test project", "study_id": "test-project"}
    return bundle, attachments, args


def test_maps_parts_ports_wires_pe_coolant_and_route_from_pinned_sources():
    body, attachments, args = _inputs()
    fixture, evidence = map_oem_bundle(OemBundle.model_validate(body), attachments, **args)

    assert fixture.study_id == "test-project"
    assert [p.id for p in fixture.parts] == ["battery", "pcs", "pump", "earth"]
    assert {c.id: (c.from_port_id, c.to_port_id) for c in fixture.connections} == {
        "dc-positive": ("battery-+", "pcs-+"), "dc-negative": ("battery--", "pcs--"),
        "pe-battery": ("battery-pe", "earth-pe"), "pe-pcs": ("pcs-pe", "earth-pe"),
        "supply": ("pump-out", "battery-in"), "return": ("battery-out", "pump-in"),
    }
    assert fixture.routes[0].connection_id == "dc-positive"
    assert evidence["hardwareRevision"] == "HW-03"
    assert evidence["documents"]["cooling"]["sha256"] == sha256(attachments[2].data).hexdigest()
    assert evidence["rowEvidence"]["protectiveEarthPorts"][0] == {"page": 2, "locator": "Battery bond", "id": "battery-pe"}
    assert evidence["topology"]["unroutedElectricalWires"] == ["dc-negative", "pe-battery", "pe-pcs"]
    assert evidence["geometry"]["solidCount"] == 3


def test_rejects_stale_revision_and_wrong_original_bytes():
    body, attachments, args = _inputs()
    body["cooling"]["document"]["hardwareRevision"] = "HW-02"
    with pytest.raises(DesignError, match=r"cooling .* HW-03") as stale:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert stale.value.code == "oem_revision_mismatch"

    body["cooling"]["document"]["hardwareRevision"] = "HW-03"
    with pytest.raises(DesignError, match="cooling.pdf") as missing:
        map_oem_bundle(OemBundle.model_validate(body), attachments[:2], **args)
    assert missing.value.code == "oem_source_missing"

    attachments[2] = attachments[2]._replace(data=b"different OEM document with same file name")
    with pytest.raises(DesignError, match="SHA-256") as tampering:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert tampering.value.code == "oem_source_digest_mismatch"


def test_rejects_unbonded_pe_network_even_when_every_port_has_a_wire():
    body, attachments, args = _inputs()
    body["electrical"]["wires"][2]["item"]["toPortId"] = "pcs-pe"
    body["electrical"]["wires"].pop(3)
    next(row for row in body["assembly"]["ports"] if row["item"]["id"] == "earth-pe")["item"]["required"] = False

    with pytest.raises(DesignError, match=r"erc.protective-earth · battery/battery-pe") as exc:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert exc.value.code == "oem_electrical_check"


def test_rejects_wrong_polarity_and_reversed_coolant_flow():
    body, attachments, args = _inputs()
    body["electrical"]["wires"][0]["item"]["toPortId"] = "pcs--"
    body["electrical"]["wires"][1]["item"]["toPortId"] = "pcs-+"
    with pytest.raises(DesignError, match=r"erc.polarity.*dc-positive"):
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)

    body, attachments, args = _inputs()
    body["cooling"]["links"][0]["item"].update(fromPortId="battery-in", toPortId="pump-out")
    with pytest.raises(DesignError, match="supply") as exc:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert exc.value.code == "oem_cooling_direction"


def test_series_requires_opposite_polarity_on_distinct_devices():
    body, attachments, args = _inputs()
    ports = {row["item"]["id"]: row["item"] for row in body["assembly"]["ports"]}
    jumper = body["electrical"]["wires"][0]["item"]
    jumper["domain"] = ports["battery-+"]["domain"] = ports["pcs-+"]["domain"] = "battery-series"
    with pytest.raises(DesignError, match="Dây nối tiếp dc-positive"):
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)

    # Follow an explicitly documented series jumper between two different devices.
    ports["pcs-+"]["polarity"] = "negative"
    fixture, _ = map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert fixture.connections[0].domain == "battery-series"

    jumper["toPortId"] = "battery--"
    ports["battery--"]["domain"] = "battery-series"
    with pytest.raises(DesignError, match="Dây nối tiếp dc-positive"):
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)


def test_rejects_material_overlap_and_allows_assembly_contact():
    body, attachments, args = _inputs()

    def move_pump(x):
        shift = x - body["assembly"]["parts"][2]["item"]["position"][0]
        body["assembly"]["parts"][2]["item"]["position"][0] = x
        for row in body["assembly"]["ports"]:
            if row["item"]["partId"] == "pump":
                row["item"]["position"][0] += shift

    move_pump(1.25)
    with pytest.raises(DesignError, match="pcs và pump") as exc:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert exc.value.code == "oem_cad_clash"

    move_pump(1.4)
    assert map_oem_bundle(OemBundle.model_validate(body), attachments, **args)[1]["geometry"]["solidCount"] == 3


def test_rejects_empty_cad_solid_after_cutout():
    body, attachments, args = _inputs()
    cad = body["assembly"]["parts"][0]["item"]["cad"]
    cad["cutouts"] = [cad["base"]]
    with pytest.raises(DesignError, match="khối CAD hợp lệ.*battery") as exc:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert exc.value.code == "oem_cad_invalid"


def test_rejects_port_outside_its_cad_part_and_unanchored_wire_path():
    body, attachments, args = _inputs()
    body["electrical"]["routes"][0]["item"]["points"][0][0] = .1
    with pytest.raises(DesignError, match="route.anchor"):
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)

    body, attachments, args = _inputs()
    port = next(row for row in body["assembly"]["ports"] if row["item"]["id"] == "battery-out")
    port["item"]["position"][0] = 1
    with pytest.raises(DesignError, match="battery-out.*battery") as position:
        map_oem_bundle(OemBundle.model_validate(body), attachments, **args)
    assert position.value.code == "oem_port_position"
