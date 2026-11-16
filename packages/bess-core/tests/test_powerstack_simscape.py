import json
from copy import deepcopy
from math import exp
from pathlib import Path

import pytest

from bess_core.integrations import powerstack_simscape as solver
from bess_core.models import DesignError
from bess_core.powerstack import detailed


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


@pytest.fixture(scope="module")
def draft():
    return detailed("reference", "PowerStack solver regression")[0]


def compile_pack(draft, identifier):
    return solver.compile_case(FIXTURES, revision_id="base", draft_hash="a" * 64,
                               design=draft, pack_id=identifier)


def test_frozen_pack_nets_cell_identifiers_and_bath_tables(draft):
    packs = [compile_pack(draft, f"pack-{index}") for index in range(1, 5)]
    assert len({item["inputSha256"] for item in packs}) == 4
    assert len({cell["id"] for item in packs for cell in item["cells"]}) == 256
    assert all(len(item["nets"]) == 66 for item in packs)
    source = packs[0]["cellData"]
    assert source["source"]["doi"] == "10.5281/zenodo.20813753"
    assert source["capacityAh"] == 280
    assert source["ocvV"][2][2] == pytest.approx(3.295547485)
    assert source["r0Ohm"][0][0] == pytest.approx(0.000585969)
    assert source["tau1S"][0][0] == pytest.approx(0.000259533 * 186632.9255)
    invalid = draft.model_copy(deep=True)
    terminal = next(port for port in invalid.ports if port.id == "pack-1-cell-03-P")
    terminal.polarity = "negative"
    with pytest.raises(DesignError, match="Sai đầu cực"):
        compile_pack(invalid, "pack-1")
    invalid = draft.model_copy(deep=True)
    invalid.connections = [link for link in invalid.connections if link.id != "pack-1-link-32"]
    with pytest.raises(DesignError, match="Netlist CAD"):
        compile_pack(invalid, "pack-1")


def test_verify_rejects_changed_inputs_and_cross_pack_evidence(draft):
    manifest = compile_pack(draft, "pack-2")
    traces, runtime = trace_fixture(manifest)
    bundle = solver.verify(FIXTURES, manifest, traces, runtime)
    assert {check["status"] for check in bundle["checks"]} == {"pass", "insufficient"}
    assert bundle["heatExchange"]["draftHash"] == manifest["draftHash"]
    assert bundle["heatExchange"]["parts"][0]["partId"] == "pack-2-cell-01"
    assert len(bundle["heatExchange"]["timeS"]) == 91
    assert len(bundle["cellElectrical"]) == 64
    assert bundle["cellElectrical"][0]["partId"] == "pack-2-cell-01"
    assert bundle["cellElectrical"][0]["finalSoc"] == pytest.approx(manifest["initialSoc"])
    altered = deepcopy(manifest)
    altered["cellData"]["capacityAh"] = 314
    with pytest.raises(DesignError, match="sau khi biên dịch"):
        solver.verify(FIXTURES, altered, traces, runtime)
    tampered = deepcopy(traces)
    tampered[25][7] += 10
    invalid = solver.verify(FIXTURES, manifest, tampered, runtime)
    checks = {item["id"]: item["status"] for item in invalid["checks"]}
    assert checks["powerstack.simscape.cell-model"] == "fail"
    assert checks["powerstack.simscape.energy"] == "fail"
    runtime["packId"] = "pack-1"
    with pytest.raises(DesignError, match="không khớp bản nháp"):
        solver.verify(FIXTURES, manifest, traces, runtime)


def test_manifest_hash_survives_jsonb_dropping_signed_zero(draft):
    with_negative_zero = draft.model_copy(deep=True)
    with_negative_zero.parts[0].position[0] = -0.0
    manifest = compile_pack(with_negative_zero, "pack-1")
    # Match postgres jsonb's normalization of -0.0 on the wire.
    persisted = json.loads(json.dumps(manifest), parse_float=lambda value: 0.0 if float(value) == 0.0 else float(value))
    traces, runtime = trace_fixture(manifest)
    assert solver.verify(FIXTURES, persisted, traces, runtime)["inputSha256"] == manifest["inputSha256"]


def test_cabinet_replays_limits_using_own_pack_controls(draft):
    results = []
    for index in range(1, 5):
        manifest = compile_pack(draft, f"pack-{index}")
        traces, runtime = trace_fixture(manifest)
        results.append(solver.verify(FIXTURES, manifest, traces, runtime))
    cabinet = solver.verify_cabinet(results)
    assert cabinet["checks"][0]["status"] == "pass"
    assert [item["currentA"] for item in cabinet["scenarios"]] == [-56, 84, 0, 0, 0, 0]
    assert [item["limitingPackId"] for item in cabinet["scenarios"][2:]] == [f"pack-{i}" for i in range(1, 5)]
    results[-1]["revisionId"] = "stale"
    with pytest.raises(DesignError, match="cùng một bản nháp"):
        solver.verify_cabinet(results)


def trace_fixture(manifest):
    traces = []
    charge = 0.0
    rc = target = 0.0
    previous_heat = 0.0
    limits = manifest["thermalConductanceWK"]
    coolant = manifest["coolantK"]
    temperature = [coolant] * 64
    data = manifest["cellData"]
    for sample in range(91):
        current = solver._sample(manifest["profile"], sample)
        if traces:
            charge += (traces[-1][2] + current) / 2
        soc = manifest["initialSoc"] - charge / (3600 * 280)
        r0, r1, tau = [solver._lookup(data[name], data["resistanceSoc"], data["temperatureK"], soc, coolant)
                       for name in ("r0Ohm", "r1Ohm", "tau1S")]
        ocv = solver._lookup(data["ocvV"], data["ocvSoc"], data["temperatureK"], soc, coolant)
        previous_target, target = target, current * r1
        if sample:
            decay = exp(-1 / tau)
            rc = rc * decay + (1 - decay) * (target + previous_target) / 2
        voltage = ocv - current * r0 - rc
        entropy = solver._sample(list(zip(data["ocvSoc"], data["entropyVK"])), soc)
        heat = current**2 * r0 + rc**2 / r1 - current * coolant * entropy
        row = [sample, 64 * voltage - manifest["fuseOhm"] * current, current]
        for index, temp in enumerate(temperature):
            if sample:
                temperature[index] = temp + ((heat + previous_heat) / 2 - limits[index] * (temp - coolant)) / 5000
            row.extend((voltage, current, soc, temperature[index], heat))
        traces.append(row)
        previous_heat = heat
    runtime = {key: manifest[key] for key in ("revisionId", "draftHash", "inputSha256", "netlistSha256", "packId")}
    runtime.update(version="Test only", model=solver.MODEL, models=64, physicalNets=66,
                   controlModel=solver.CONTROL_MODEL, controls=solver._expected_controls(traces[0][1]))
    return traces, runtime
