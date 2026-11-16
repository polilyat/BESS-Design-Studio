import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from bess_core import checks
from bess_core.electrical_sample import bess_sample
from bess_core.models import Connection, Fixture, Part, Port, SetEndpoint
from bess_core.repository import apply_operation, validate_fixture
from bess_core.rpc import Rpc


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"
FROM = [4.5, 1.25, 1.2]
TO = [6.5, 1.25, 1.2]
DETOUR = [FROM, [4.5, 1.75, 1.2], [6.5, 1.75, 1.2], TO]
ROUTE = "dc-route-01"
CONNECTION = "dc-link-01"


@pytest.fixture
def rpc(tmp_path):
    return Rpc(tmp_path / "study.sqlite", FIXTURES)


def request(rpc, method, params=None):
    response = rpc.respond(json.dumps({"id": 7, "method": method, "params": params or {}}))
    assert response["id"] == 7
    return response


def reroute(study, waypoints, request_id="route-change"):
    return {
        "requestId": request_id,
        "expectedRevisionId": study["revisionId"],
        "operation": {"kind": "reroute", "routeId": ROUTE, "waypoints": waypoints},
    }


def assert_cable(study, expected):
    route = next(route for route in study["routes"] if route["id"] == ROUTE)
    columns = ("lengthM", "resistanceOhm", "voltageDropV", "lossW")
    assert tuple(route[column] for column in columns) == pytest.approx(expected, rel=1e-12)
    assert not route["needsReroute"]


def test_cable_reference_preview_apply_and_reopen(rpc):
    baseline = request(rpc, "get_study")["result"]
    assert baseline["revisionNumber"] == 0
    assert_cable(baseline, (2.0, 0.003648, 0.07296, 1.4592))
    preview = request(rpc, "preview_route", {"expectedRevisionId": baseline["revisionId"],
                      "routeId": ROUTE, "waypoints": DETOUR})["result"]
    assert preview["revisionId"] == baseline["revisionId"]
    assert_cable(preview, (3.0, 0.005372, 0.10744, 2.1488))
    assert request(rpc, "get_study")["result"] == baseline

    result = request(rpc, "apply_design_change", reroute(baseline, DETOUR))["result"]
    assert result["study"]["revisionNumber"] == 1
    assert result["appliedRevisionId"] == result["study"]["revisionId"] != baseline["revisionId"]
    assert_cable(result["study"], (3.0, 0.005372, 0.10744, 2.1488))
    reopened = Rpc(rpc.repository.path, FIXTURES)
    assert request(reopened, "get_study")["result"] == result["study"]
    with sqlite3.connect(rpc.repository.path) as conn:
        rows = conn.execute("SELECT id, parent_id, input_sha256, evidence_json FROM revision ORDER BY number").fetchall()
        assert rows[1][1] == rows[0][0] == baseline["revisionId"]
        assert rows[1][2] != rows[0][2]
        assert {**json.loads(rows[0][3]), "siteRuleContext": baseline["siteRuleContext"]} == baseline


def test_injected_stale_evidence_is_withheld(rpc, monkeypatch):
    baseline = request(rpc, "get_study")["result"]
    monkeypatch.setattr(checks, "calculate_cable", lambda _route, _cable: (3.0, 0.003648, 0.07296, 1.4592))
    updated = request(rpc, "apply_design_change", reroute(baseline, DETOUR))["result"]["study"]
    issue = next(issue for issue in updated["issues"] if issue["ruleId"] == "route.cable-evidence")
    assert issue["verdict"] == "insufficient"
    assert issue["revisionId"] == updated["revisionId"]
    assert updated["routes"][0]["resistanceOhm"] is None
    assert all(issue["verdict"] != "fail" for issue in updated["issues"])


def test_get_study_withholds_stale_persisted_evidence(rpc):
    baseline = request(rpc, "get_study")["result"]
    update = request(rpc, "apply_design_change", reroute(baseline, DETOUR))["result"]
    stored = update["study"]
    stored["routes"][0]["resistanceOhm"] = baseline["routes"][0]["resistanceOhm"]
    with sqlite3.connect(rpc.repository.path) as conn:
        conn.execute("UPDATE revision SET evidence_json = ? WHERE id = ?",
                     (json.dumps(stored), update["appliedRevisionId"]))

    current = request(rpc, "get_study")["result"]
    assert current["routes"][0]["points"] == DETOUR
    assert current["routes"][0]["resistanceOhm"] is None
    assert current["routes"][0]["lossW"] is None
    assert any(issue["ruleId"] == "route.cable-evidence" and issue["verdict"] == "insufficient"
               for issue in current["issues"])


def test_preview_endpoint_is_transient(rpc):
    baseline = request(rpc, "get_study")["result"]
    params = {"expectedRevisionId": baseline["revisionId"], "operation": {
        "kind": "set_endpoint", "connectionId": CONNECTION, "end": "to", "portId": "pcs-01-dc-minus",
    }}
    preview = request(rpc, "preview_route", params)["result"]
    assert preview["revisionId"] == baseline["revisionId"]
    assert preview["routes"][0]["needsReroute"]
    assert any(issue["ruleId"] == "erc.polarity" for issue in preview["issues"])
    assert next(rule for rule in baseline["electricalRules"] if rule["id"] == "erc.polarity")["status"] == "pass"
    assert next(rule for rule in preview["electricalRules"] if rule["id"] == "erc.polarity")["status"] == "fail"
    assert request(rpc, "get_study")["result"] == baseline
    with sqlite3.connect(rpc.repository.path) as conn:
        assert conn.execute("SELECT count(*) FROM audit").fetchone()[0] == 0


def test_electrical_rules_distinguish_series_short_and_protective_earth(rpc):
    snapshot = request(rpc, "get_study")["result"]
    design = Fixture.model_validate({
        **{field: snapshot[field] for field in ("studyId", "title")},
        "parts": [], "ports": [], "connections": [], "routes": [],
        "cable": {"resistivityOhmM": 1.0, "areaM2": 1.0, "contactResistanceOhm": 0.0, "currentA": 0.0},
    })

    def port(name, part, domain, polarity, required=True):
        return Port(id=name, partId=part, label=name, domain=domain, polarity=polarity,
                    position=[0, 0, 0], required=required)

    def wire(name, left, right, domain="battery-series"):
        return Connection(id=name, label=name, fromPortId=left, toPortId=right, domain=domain)

    def results():
        return {row.id: row.status for row in checks.evaluate(design, "draft", 0).electrical_rules}

    design.ports += [port("a+", "a", "battery-series", "positive"),
                     port("a-", "a", "battery-series", "negative", False),
                     port("b-", "b", "battery-series", "negative"),
                     port("tie", "junction", "battery-series", "none", False)]
    design.connections += [wire("series", "a+", "b-")]
    assert results()["erc.short-circuit"] == "pass"
    assert results()["erc.protective-earth"] == "insufficient"
    design.connections += [wire("branch", "b-", "tie"), wire("return", "tie", "a-")]
    assert results()["erc.short-circuit"] == "fail"
    design.parts += [Part(id="earth", label="Điểm PE", kind="protective-earth-reference",
                          position=[0, 0, 0], size=[1, 1, 1])]
    design.ports += [port("case-pe", "a", "pe", "none"), port("earth-pe", "earth", "pe", "none", False)]
    design.connections += [wire("bond", "case-pe", None, "pe")]
    assert results()["erc.protective-earth"] == "fail"
    assert results()["erc.open-connection"] == "fail"
    assert results()["erc.unconnected-terminal"] == "fail"
    design.connections[-1] = wire("bond", "case-pe", "earth-pe", "pe")
    assert results()["erc.protective-earth"] == results()["erc.open-connection"] == "pass"


@pytest.mark.parametrize(("wire", "end", "target", "rule", "object_id"), [
    ("dc-positive", "to", "probe-minus", "erc.polarity", "dc-positive"),
    ("dc-test-branch", "to", None, "erc.open-connection", "dc-test-branch"),
    ("dc-test-branch", "to", "pcs-minus", "erc.short-circuit", "pcs-minus"),
    ("pe-bond", "to", None, "erc.protective-earth", "pcs-pe"),
])
def test_bess_sample_fault_and_repair(wire, end, target, rule, object_id):
    design = bess_sample("qa")
    validate_fixture(design)
    assert all(row.status == "pass" for row in checks.evaluate(design, "test", 0).electrical_rules)
    original = next(connection.to_port_id for connection in design.connections if connection.id == wire)
    apply_operation(design, SetEndpoint(kind="set_endpoint", connectionId=wire, end=end, portId=target))
    issues = checks.evaluate(design, "test", 0).issues
    assert any(issue.rule_id == rule and object_id in (issue.entity_id, issue.port_id) for issue in issues)
    apply_operation(design, SetEndpoint(kind="set_endpoint", connectionId=wire, end=end, portId=original))
    assert not checks.evaluate(design, "test", 0).issues

@pytest.mark.parametrize(("port_id", "rule"), [
    (None, "erc.open-connection"),
    ("pcs-01-dc-minus", "erc.polarity"),
    ("pcs-01-signal", "erc.incompatible-domain"),
])
def test_erc_semantic_drafts_preserve_edit_and_report(rpc, port_id, rule):
    baseline = request(rpc, "get_study")["result"]
    response = request(rpc, "apply_design_change", {
        "requestId": "disconnect", "expectedRevisionId": baseline["revisionId"],
        "operation": {"kind": "set_endpoint", "connectionId": CONNECTION, "end": "to", "portId": port_id},
    })["result"]["study"]
    assert response["connections"][0]["toPortId"] == port_id
    assert response["routes"][0]["needsReroute"]
    assert response["routes"][0]["lossW"] is None
    assert (rule, "fail") in {(issue["ruleId"], issue["verdict"]) for issue in response["issues"]}
    assert ("erc.unconnected-terminal", "fail") in {(issue["ruleId"], issue["verdict"]) for issue in response["issues"]}


def test_revision_conflicts_and_receipts_are_atomic(rpc):
    baseline = request(rpc, "get_study")["result"]
    command = reroute(baseline, DETOUR)
    first = request(rpc, "apply_design_change", command)["result"]
    second = request(rpc, "apply_design_change", reroute(first["study"], [FROM, TO], "return"))["result"]
    replay = request(rpc, "apply_design_change", command)["result"]
    assert replay == {"appliedRevisionId": first["appliedRevisionId"], "study": second["study"]}
    assert request(rpc, "apply_design_change", reroute(baseline, [FROM, TO]))["error"]["code"] == "request_conflict"
    stale = request(rpc, "apply_design_change", reroute(baseline, DETOUR, "old-request"))["error"]
    assert stale["code"] == "revision_conflict"
    assert stale["currentRevisionId"] == second["appliedRevisionId"]
    with sqlite3.connect(rpc.repository.path) as conn:
        assert conn.execute("SELECT count(*) FROM revision").fetchone()[0] == 3
        assert [row[0] for row in conn.execute("SELECT outcome FROM audit ORDER BY sequence")] == [
            "applied", "applied", "request_conflict", "revision_conflict",
        ]


def test_invalid_commands_do_not_change_head(rpc):
    initial = request(rpc, "get_study")["result"]
    malformed = reroute(initial, [FROM, [6.5, 1.25]])
    wrong_anchor = reroute(initial, [TO, FROM])
    wrong_port = {"requestId": "wrong-port", "expectedRevisionId": initial["revisionId"],
                  "operation": {"kind": "set_endpoint", "connectionId": CONNECTION, "end": "to", "portId": "missing"}}
    errors = [request(rpc, "apply_design_change", command)["error"]["code"]
              for command in (malformed, wrong_anchor, wrong_port)]
    assert errors == ["invalid_params", "route_anchor_mismatch", "unknown_port"]
    preview = request(rpc, "preview_route", {"expectedRevisionId": initial["revisionId"],
                      "routeId": ROUTE, "waypoints": [FROM, FROM, TO]})["result"]
    assert any(issue["ruleId"] == "route.coincident-points" for issue in preview["issues"])
    assert request(rpc, "get_study")["result"] == initial


def test_engineering_binds_results_to_requested_revision(rpc):
    initial = request(rpc, "get_study")["result"]
    args = {"expectedRevisionId": initial["revisionId"], "expectedCadVersion": 0, "scenarioId": "pcs-first"}
    result = request(rpc, "get_engineering", args)["result"]
    assert result["revisionId"] == initial["revisionId"]
    assert any(issue["ruleId"] == "mechanical.installation-collision" for issue in result["issues"])
    assert request(rpc, "get_engineering", {"scenarioId": "pcs-first"})["error"]["code"] == "invalid_params"
    request(rpc, "apply_design_change", reroute(initial, DETOUR))
    assert request(rpc, "get_engineering", args)["error"]["code"] == "revision_conflict"


def test_stdio_emits_utf8_and_recovers_from_invalid_request(tmp_path):
    requests = '{bad json\n{"id":2,"method":"get_standards","params":{}}\n'
    process = subprocess.run([sys.executable, "-m", "bess_core", "--db", str(tmp_path / "stdio.sqlite"),
                              "--fixtures", str(FIXTURES)], input=requests, capture_output=True,
                             encoding="utf-8", check=True, timeout=15)
    first, second = map(json.loads, process.stdout.splitlines())
    assert first["id"] is None
    assert first["error"]["code"] == "invalid_json"
    assert "Yêu cầu" in first["error"]["message"]
    assert second["id"] == 2
    assert second["result"]
    assert all(row["url"].startswith("https://") for row in second["result"])
