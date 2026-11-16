import json

import pytest

from bess_core.server.oem_visual import visual_records


TITLE = """DRAWING TYPE: {discipline}
MODEL: SAMPLE-A
HARDWARE REVISION: HW-01
DRAWING NO: {drawing}
"""


def test_visual_assembly_records_keep_labels_coordinates_and_drawing_identity():
    page = TITLE.format(discipline="Assembly Drawing", drawing="ASSEMBLY-01") + """
    PART COUNT: 2
    PORT COUNT: 1
    PART PACK1 TYPE=battery-bank LABEL=Pack One CENTER MM=1500, 200, -50 SIZE M=0.4,0.2,0.4 SHAPE=BOX MATERIAL=Steel A36 PARENT=FRAME
    PART FRAME TYPE=shell CENTER M=0,0,0 SIZE M=3,2,2 SHAPE=NONE
    PORT PACKPOS PART=PACK1 DOMAIN=DC ROLE=POSITIVE POSITION MM=1700,200,-50 REQUIRED=YES LABEL=B+
    """
    title, part, frame, port = visual_records({4: page.replace("DRAWING NO:", "DRAWING NO.:")})
    assert title == (4, "OEM", ["assembly", "SAMPLE-A", "HW-01", "ASSEMBLY-01"])
    assert part[:2] == (4, "PART")
    assert part[2][:7] == ["PACK1", "Pack One", "battery-bank", "1.500,0.200,-0.050", "0.4,0.2,0.4", "FRAME", "-"]
    assert json.loads(part[2][7]) == {"material": "Steel A36", "source": "ASSEMBLY-01",
                                    "base": {"shape": "box", "offset": [0, 0, 0], "size": [0.4, 0.2, 0.4]}}
    assert frame[2][-1] == "-"
    assert port == (4, "PORT", ["PACKPOS", "PACK1", "B+", "dc", "positive", "1.700,0.200,-0.050", "true"])


def test_visual_electrical_and_cooling_use_explicit_endpoints_and_units():
    electrical = TITLE.format(discipline="Wiring Diagram", drawing="ELECTRICAL-01") + """
    WIRE COUNT: 1
    PE COUNT: 1
    CABLE COUNT: 1
    ROUTE COUNT: 1
    WIRE BOND FROM=CASEPE TO=REFPE DOMAIN=PE
    PE CASEPE
    CABLE RESISTIVITY=1.68e-8 AREA=0.00001 CONTACT=0.0002 CURRENT=10
    ROUTE ROUTEBOND WIRE=BOND POINTS MM=0,0,0;520,0,0
    """
    cooling = TITLE.format(discipline="Cooling Diagram", drawing="COOLING-01") + """
    COOLANT COUNT: 1
    COOLANT SUPPLY FROM=PUMPOUT TO=PACKIN
    """
    assert visual_records({1: electrical})[1:] == [
        (1, "WIRE", ["BOND", "BOND", "CASEPE", "REFPE", "pe"]), (1, "PE", ["CASEPE"]),
        (1, "CABLE", ["1.68e-8", "0.00001", "0.0002", "10"]),
        (1, "ROUTE", ["ROUTEBOND", "BOND", "ROUTEBOND", "0.000,0.000,0.000;0.520,0.000,0.000"]),
    ]
    assert visual_records({2: cooling})[-1] == (2, "COOLANT", ["SUPPLY", "SUPPLY", "PUMPOUT", "PACKIN", "coolant"])


def test_visual_rejects_missing_hardware_revision_even_if_drawing_revision_exists():
    title = TITLE.format(discipline="Cooling", drawing="COOLING-01")
    with pytest.raises(ValueError, match=r"trang 2.*chưa xác minh.*HARDWARE REVISION"):
        visual_records({2: title.replace("HARDWARE REVISION", "DRAWING REVISION")})


def test_visual_accepts_explicit_spanish_title_block():
    page = """TIPO DE PLANO: Diagrama de refrigeración
    MODELO DEL EQUIPO: SAMPLE-A
    REVISIÓN DE HARDWARE: HW-01
    NÚMERO DE PLANO: COOLING-01
    COOLANT COUNT: 1
    COOLANT FLOW FROM=PUMPOUT TO=PACKIN
    """
    assert visual_records({1: page})[0] == (1, "OEM", ["cooling", "SAMPLE-A", "HW-01", "COOLING-01"])
    with pytest.raises(ValueError, match="HARDWARE REVISION"):
        visual_records({1: page.replace("REVISIÓN DE HARDWARE", "REVISIÓN DE PLANO")})


def test_visual_rejects_lost_callout_ambiguous_connection_and_unbound_page():
    title = TITLE.format(discipline="Cooling", drawing="COOLING-01")
    line = "COOLANT SUPPLY FROM=PUMPOUT TO=PACKIN"
    with pytest.raises(ValueError, match=r"chưa xác minh đủ chú dẫn COOLANT.*1 đọc được.*2"):
        visual_records({2: title + f"COOLANT COUNT: 2\n{line}"})
    with pytest.raises(ValueError, match=r"chú dẫn COOLANT.*thiếu trường.*TO"):
        visual_records({2: title + "COOLANT COUNT: 1\nCOOLANT SUPPLY FROM=PUMPOUT"})
    with pytest.raises(ValueError, match=r"trang 3.*chưa xác minh.*HARDWARE REVISION"):
        visual_records({2: title + f"COOLANT COUNT: 1\n{line}", 3: "COOLANT RETURN FROM=PACKOUT TO=PUMPIN"})
