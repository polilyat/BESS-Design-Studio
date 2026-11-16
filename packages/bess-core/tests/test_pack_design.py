from collections import defaultdict
import os
from uuid import uuid4

import pytest
from pydantic import ValidationError

from bess_core.checks import evaluate
from bess_core.pack_design import PackRequirements, compile_pack


def test_4s2p_layout_models_each_parallel_group_and_series_junction():
    requirements = PackRequirements(seriesCells=4, parallelCells=2, cellLabel="Cell LFP 21700",
                                    cellSizeMm=[21, 70, 21], gapMm=3)
    pack = compile_pack("design", "Cabinet pack", requirements)
    assert len(pack.parts) == 9
    assert pack.parts[0].size == pytest.approx([0.099, 0.076, 0.051])
    assert all(cell.parent_id == "module-pack" for cell in pack.parts[1:])
    net_by_terminal = defaultdict(set)
    for connection in pack.connections:
        net_by_terminal[connection.from_port_id].add(connection.to_port_id)
        net_by_terminal[connection.to_port_id].add(connection.from_port_id)

    def electrical_net(port):
        reached, pending = set(), [port]
        while pending:
            current = pending.pop()
            if current not in reached:
                reached.add(current)
                pending.extend(net_by_terminal[current] - reached)
        return reached

    assert electrical_net("module-pack-negative") == {
        "module-pack-negative", "cell-1-1-negative", "cell-1-2-negative",
    }
    assert electrical_net("cell-3-2-positive") == {
        "cell-3-1-positive", "cell-3-2-positive", "cell-4-1-negative", "cell-4-2-negative",
    }
    assert "module-pack-positive" not in electrical_net("module-pack-negative")
    snapshot = evaluate(pack, "r0", 0)
    assert not snapshot.issues
    assert len(snapshot.routes) == len(snapshot.connections)
    assert all(route.length_m > 0 for route in snapshot.routes)
    with pytest.raises(ValidationError, match="96"):
        PackRequirements(seriesCells=24, parallelCells=5, cellLabel="LFP", cellSizeMm=[21, 70, 21])


def test_chat_enforces_units_requirements_and_case_change():
    pytest.importorskip("psycopg")
    from bess_core.server.design_agent import extract_reference

    def followup(turn, text):
        return extract_reference(text, turn.model_dump(by_alias=True))

    first = extract_reference("Thiết kế module LFP 4S2P, khay 100 × 150 × 90 mm", {})
    assert (first.series_cells, first.parallel_cells, first.cell_label) == (4, 2, "LFP")
    assert first.cell_size_mm is None
    confirmed = followup(first, "Kích thước cell 2,1 × 7 × 2,1 cm, khe 4 mm")
    assert confirmed.action == "plan"
    assert confirmed.cell_size_mm == [21, 70, 21] and confirmed.gap_mm == 4
    assert followup(confirmed, "Đổi sang cell hình trụ 21700").cell_shape == "cylinder"
    round_cell = followup(confirmed, "Cell Ø21,7 × 70,8 mm")
    assert round_cell.cell_shape == "cylinder" and round_cell.cell_size_mm == [21.7, 70.8, 21.7]
    assert followup(confirmed, "Dùng hình trụ hay hình hộp?").questions
    source = "https://example.com/cell"
    sourced = followup(confirmed, f"Kích thước cell 21,7 × 70,8 × 21,7 mm; nguồn kích thước: {source}")
    assert sourced.dimension_source == source
    assert followup(sourced, "Kích thước cell 21 × 70 × 21 mm").dimension_source is None
    assert followup(confirmed, "Xem sơ đồ LFP 4S2P").action == "inspect"
    assert "một cấu hình" in followup(confirmed, "Thiết kế 4S2P hay 5S2P").questions[0]
    replaced = followup(confirmed, "Chuyển sang module NMC 5S2P")
    assert replaced.cell_label == "NMC" and replaced.cell_size_mm is None
    reference = followup(replaced, "Đổi sang mẫu 2S1P LG M50")
    assert reference.case == "reference_2s1p" and reference.series_cells is None
    assert followup(reference, "Tạo mẫu 2S1P, cell: A123; kích thước cell 32×70×32 mm").case == "other"
    assert followup(first, "Kích thước hộp 2 × 3 × 4 m, cell 21 × 70 × 21 mm").cell_size_mm == [21, 70, 21]
    grouped = extract_reference("Thiết kế 4 nhóm nối tiếp, mỗi nhóm 2 cell song song, cell LFP", {})
    assert (grouped.series_cells, grouped.parallel_cells) == (4, 2)
    assert extract_reference("Thời gian xả 120 s", {}).series_cells is None


def test_pack_cad_review_finds_routes_and_rechecks_actual_cylinder():
    from bess_core.cad_geometry import mesh, part_shape
    from bess_core.pack_review import verify_pack

    parameters = PackRequirements(seriesCells=4, parallelCells=2, cellLabel="LFP",
                                  cellSizeMm=[21, 70, 21], cellShape="cylinder")
    first = compile_pack("design", "module", parameters)
    initial = verify_pack(first, parameters, "r0")
    assert [check["id"] for check in initial if check["status"] == "fail"] == ["cad.routes"]
    fixed = compile_pack("design", "module", parameters, lift_routes=True)
    checks = {check["id"]: check for check in verify_pack(fixed, parameters, "r0")}
    assert all(check["status"] != "fail" for check in checks.values())
    assert checks["simscape.inputs"]["status"] == checks["standards.inputs"]["status"] == "insufficient"
    assert len(mesh(part_shape(fixed.parts[1]))["positions"]) > 24 * 3
    fixed.connections[0].from_port_id = "module-pack-positive"
    checks = {check["id"]: check for check in verify_pack(fixed, parameters, "r0")}
    assert checks["electrical.netlist"]["status"] == "fail"


def test_cooling_chat_requires_a_single_medium_and_unambiguous_units():
    pytest.importorskip("psycopg")
    from bess_core.server.graph import route

    def route_text(text):
        return route({"question": text, "project_kind": "design"})

    air = route_text("Hãy chạy làm mát bằng gió ở 0,25 m/s, 25 °C, 1 W mỗi cell")["tool"]
    assert air["name"] == "module_cooling" and air["command"] == "/lam-mat gio 0.25 25 1"
    water = route_text("Simulate cooling with water at 0.2 m/s and 25 °C")["tool"]
    assert water["command"] == "/lam-mat nuoc 0.2 25"
    assert route_text("/lam-mat gio 0.25 25 1")["tool"]["command"] == air["command"]
    assert route_text("Mô phỏng làm mát bằng nước 0.2 m/s, 25 °C, tổng 8 W")["tool"]["command"] == "/lam-mat"
    assert route_text("Chạy làm mát bằng gió hoặc nước")["tool"]["command"] == "/lam-mat"
    assert route_text("Thiết kế module LFP 4S2P làm mát bằng gió") == {"design_request": True}
    combined = route_text("Chạy Simscape 4S2P, rồi chạy làm mát bằng gió ở 0,2 m/s, 25 °C.")
    assert combined == {"design_request": True}


def test_chat_resolves_registered_assembly_and_simulation_follow_up():
    pytest.importorskip("psycopg")
    from bess_core.server.design_agent import extract_reference
    from bess_core.pack_design import TOPWELL_ASSEMBLY, TOPWELL_SOURCE

    first = extract_reference("Dựng module Topwell 4S2P có khay, busbar và cách điện.", {})
    assert first.assembly == TOPWELL_ASSEMBLY and first.dimension_source == TOPWELL_SOURCE
    saved = first.model_dump(by_alias=True)
    second = extract_reference("Chạy Simscape 4S2P ở SOC 70%, xả 4 A trong 120 s ở 25 °C.", saved)
    assert second.action == "simulate" and second.assembly == TOPWELL_ASSEMBLY and second.discharge_current_a == 4
    assert extract_reference("Chuyển sang module NMC 3S2P.", saved).assembly is None


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_new_chat_pack_remains_a_proposal_until_review(monkeypatch):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    migrate()
    client = TestClient(app)
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *",
                            (uuid4(), str(uuid4()))).fetchone()
        client.headers["Authorization"] = "Bearer " + start_session(conn, user)["token"]

    def post(path, payload):
        response = client.post(path, json=payload)
        assert response.status_code == 200, response.text
        return response.json()

    project = post("/v1/projects", {})
    prefix = f"/v1/projects/{project['id']}"
    device = str(uuid4())

    def turn(text):
        run = post(prefix + "/runs", {"text": text, "clientMessageId": str(uuid4()), "device": device})
        task = claim("graph")
        assert str(task["run_id"]) == run["id"]
        process(task)
        return client.get(prefix + "/chat").json()["messages"][-1]["text"]

    assert "kích thước" in turn("Thiết kế module LFP 4S2P")
    assert client.get(prefix + "/module").json()["workflow"] is None
    assert "Đã dựng bản nháp Module 4S2P" in turn("Kích thước cell hình trụ 21 × 70 × 21 mm")
    status = client.get(prefix + "/module").json()
    draft = status["workflow"]
    assert draft["status"] == "proposed" and draft["isDraft"] and draft["result"] is None
    cells = [part for part in draft["snapshot"]["parts"] if part["kind"] == "cell"]
    assert len(cells) == 8 and cells[0]["id"] == "cell-1-1" and cells[0]["cellShape"] == "cylinder"
    assert draft["review"]["attempts"] == [{"raisedRoutes": False, "failed": ["cad.routes"]},
                                          {"raisedRoutes": True, "failed": []}]
    cad = post(prefix + "/engineering/get_cad", {"workflowId": draft["id"], "expectedRevisionId": status["revisionId"]})
    assert len(cad["meshes"]) == 8 and cad["projections"]["top"]["cell-1-1"]
    assert post("/v1/module/claim", {"device": device}) is None
    assert not post(prefix + "/engineering/get_study", {})["parts"]
    assert "Mở thiết kế hiện hành" in turn("Xem sơ đồ của module 4S2P")
    assert client.get(prefix + "/module").json()["workflow"]["id"] == draft["id"]
    approved = post(prefix + "/module", {"action": "approve", "workflowId": draft["id"],
                                          "expectedRevisionId": status["revisionId"], "draftHash": draft["draftHash"]})
    assert approved["revisionId"] != status["revisionId"]
    assert len(post(prefix + "/engineering/get_study", {})["parts"]) == 9
    assert "kích thước" in turn("Chuyển sang NMC 3S3P")
    assert client.get(prefix + "/module").json()["workflow"]["id"] == draft["id"]
    assert "Đã dựng bản nháp Module 3S3P" in turn("Cell 22 × 70 × 20 mm, khe 2 mm")
    revised = client.get(prefix + "/module").json()
    assert revised["revisionId"] == approved["revisionId"]
    assert sum(part["kind"] == "cell" for part in revised["workflow"]["snapshot"]["parts"]) == 9
    queued = post(prefix + "/runs", {"clientMessageId": str(uuid4()), "device": device, "text":
                 "Dựng lại module NMC 3S3P, kích thước cell 22 × 70 × 20 mm, khe 2 mm. "
                 "Sau đó chạy làm mát bằng gió ở 0,2 m/s, 25 °C, 0,32 W mỗi cell."})
    task = claim("graph")
    assert str(task["run_id"]) == queued["id"]
    process(task)
    with connect() as conn:
        job = conn.execute("SELECT payload FROM jobs WHERE run_id=%s AND kind='openfoam'", (queued["id"],)).fetchone()
        assert job and job["payload"]["draftHash"] == client.get(prefix + "/module").json()["workflow"]["draftHash"]
    post(prefix + f"/runs/{queued['id']}/stop", {})
