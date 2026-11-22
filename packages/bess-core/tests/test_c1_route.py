import math

import pytest

from bess_core.c1_route import evaluate_c1, export_c1_dxf, export_c1_report
from bess_core.models import DesignError


def test_registered_route_has_fixed_frame_and_actual_concept_clashes():
    analysis = evaluate_c1({})
    registration = analysis["registration"]
    assert registration["verified"]
    assert not registration["physicalVerified"]
    assert registration["sha256"] == "d5a07cc921397bf1ad291bcc6d72b14263ef42c0b93d8b47908daa79c1bfa152"
    assert 0 < registration["maxResidualMm"] < 0.001
    assert analysis["frameId"] == "c1-local-mm-v1"
    assert analysis["route"]["vertices"] == [
        [5269, 1356, 1200], [5269, 1800, 1200], [6500, 1750, 1200], [6550, 3415, 1200],
    ]
    assert analysis["lengthMm"] == pytest.approx(3341.7655977120166)
    assert [clash["objectId"] for clash in analysis["conflicts"]] == ["c1-passage-door", "c1-rear-wall"]
    assert analysis["conflicts"][0]["point"] == pytest.approx([6125, 1765.2315190901707, 1200])
    assert not analysis["geometryPass"]


def test_aperture_pass_remains_concept_and_inputs_recompute_from_same_route():
    cad = {"wallOpening": True, "rackOffset": 100}
    strict = evaluate_c1(cad, 27, "strict")
    wide = evaluate_c1(cad, 27, "wide")
    route = wide["route"]
    assert route["vertices"][0] == route["sourcePort"]["point"] == [5269, 1456, 1200]
    assert route["vertices"][3:5] == [[5800, 2358, 1200], [5800, 2438, 1200]]
    assert route["vertices"][-1] == route["targetPort"]["point"] == [6550, 3415, 1200]
    assert route["lengthMm"] == pytest.approx(2797.026165577286)
    assert not wide["conflicts"] and wide["geometryPass"]
    assert wide["aisleMm"] == 902
    assert wide["electrical"]["resistanceMilliOhm"] == pytest.approx(1.724 * route["lengthMm"] / 1000 + 0.2)
    assert wide["electrical"]["dropV"] == pytest.approx(27 * wide["electrical"]["resistanceMilliOhm"] / 1000)
    assert wide["electrical"]["lossW"] == pytest.approx(27 ** 2 * wide["electrical"]["resistanceMilliOhm"] / 1000)
    assert wide["thermal"]["tMaxC"] == 34.4 and wide["thermal"]["maxCell"] == "pouch-1"
    assert wide["thermal"]["deltaTK"] == 9.19 and wide["thermal"]["minCell"] == "pouch-3"
    assert strict["thermal"]["maxLimitC"] == 33 and strict["thermal"]["deltaLimitK"] == 8
    assert wide["thermal"]["maxLimitC"] == 36 and wide["thermal"]["deltaLimitK"] == 10
    assert not strict["conceptEligible"] and wide["conceptEligible"]
    assert not wide["technicalReady"] and not strict["technicalReady"]
    assert evaluate_c1({**cad, "rackOffset": 102})["geometryPass"]
    assert not evaluate_c1({**cad, "rackOffset": 103})["geometryPass"]


def test_wrong_polarity_and_open_route_fail_closed():
    wrong = evaluate_c1({"wallOpening": True, "targetPort": "pcs-01-dc-minus"}, thermal_profile="wide")
    assert wrong["geometryPass"]
    assert wrong["route"]["targetPort"]["point"] == [6850, 3415, 1200]
    assert wrong["electrical"]["status"] == "wrong-polarity"
    assert not wrong["route"]["polarityPass"]
    assert not wrong["conceptEligible"]
    opened = evaluate_c1({"targetPort": ""})
    assert not opened["route"]["connected"]
    assert opened["route"]["targetPort"] is None
    assert opened["lengthMm"] is None
    assert opened["electrical"]["lossW"] is None
    assert not opened["geometryPass"]
    for analysis in (wrong, opened):
        with pytest.raises(DesignError) as error:
            export_c1_dxf(analysis, 3, "40HC-C1")
        assert error.value.code == "c1_route_unexportable"


@pytest.mark.parametrize("cad, current, profile, field", [
    ({"rackOffset": True}, 20, "strict", "rackOffset"),
    ({"rackOffset": math.nan}, 20, "strict", "rackOffset"),
    ({"p1Y": 1800.5}, 20, "strict", "p1Y"),
    ({"wallOpening": True, "p2Y": 2358}, 20, "strict", "p2Y"),
    ({"moduleOffset": 251}, 20, "strict", "moduleOffset"),
    ({"wallOpening": "false"}, 20, "strict", "wallOpening"),
    ({"targetPort": None}, 20, "strict", "targetPort"),
    ({"targetPort": "rack-05-dc-plus"}, 20, "strict", "targetPort"),
    ({"routeFrame": "review05-demo-mm"}, 20, "strict", "routeFrame"),
    ({"unknown": True}, 20, "strict", "unknown"),
    ({}, math.inf, "strict", "currentA"),
    ({}, True, "strict", "currentA"),
    ({}, 0, "strict", "currentA"),
    ({}, 20, "other", "thermalProfile"),
])
def test_invalid_inputs_identify_the_field(cad, current, profile, field):
    with pytest.raises(DesignError) as error:
        evaluate_c1(cad, current, profile)
    assert error.value.code == "invalid_c1_input"
    assert error.value.details["field"] == field


@pytest.mark.parametrize("opening", [False, True])
def test_dxf_vertices_exactly_match_the_evaluated_route_and_scope(opening):
    result = evaluate_c1({"wallOpening": opening})
    dxf = export_c1_dxf(result, 2, "40HC-C1")
    lines = dxf.splitlines()
    groups = list(zip(lines[::2], lines[1::2], strict=True))
    vertices = []
    for index, group in enumerate(groups):
        if group != ("0", "VERTEX"):
            continue
        next_entity = next(i for i in range(index + 1, len(groups)) if groups[i][0] == "0")
        props = dict(groups[index + 1:next_entity])
        assert props["70"] == "32"
        vertices.append([float(props[axis]) for axis in ("10", "20", "30")])
    assert vertices == result["route"]["vertices"]
    assert ("9", "$INSUNITS") in groups and ("70", "4") in groups
    assert "ROUTE_DC_R2" in dxf
    assert f"LENGTH {result['lengthMm']:.3f} mm" in dxf
    assert "FIELD RELEASE ON HOLD" in dxf
    assert "PROPOSED WALL OPENING" in dxf if opening else "c1-passage-door" in dxf
    assert dxf == export_c1_dxf(result, 2, "40HC-C1")


def test_report_uses_review_snapshot_and_escapes_user_text():
    analysis = evaluate_c1({"wallOpening": True}, thermal_profile="wide")
    report = export_c1_report(analysis, 4, "<Study>", review={
        "survey": {"demand": "MOCK-LOAD-01", "site": "<Site>"},
        "checked": True, "conceptReady": True,
        "check": {"revision": 4, "at": "2026-11-22T07:00:00+00:00", "reviewerId": "Engineer"},
        "decision": {"decision": "approve", "revision": 4, "reviewerId": "Reviewer",
                     "at": "2026-11-22T07:01:00+00:00", "checkAt": "2026-11-22T07:00:00+00:00",
                     "note": "<script>alert(1)</script>"},
    })
    for snippet in (
        "&lt;Study&gt;", "&lt;Site&gt;", "MOCK-LOAD-01", "Giả lập", "Đã kiểm", "Duyệt concept", "Reviewer",
        "2026-11-22T07:00:00+00:00", "&lt;script&gt;alert(1)&lt;/script&gt;", "Tạm giữ phát hành kỹ thuật",
        "2897.026", "c1-wall-entry", "120 × 120 mm", "pouch-1", "9.19 K", "SHA-256",
    ):
        assert snippet in report
    assert "<script>" not in report
