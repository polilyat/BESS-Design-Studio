"""Compile registered cooling jobs against the selected project design."""

from ..models import DesignError
from .chat import close
from .database import enqueue, event


def queue(conn, run, no_accents, *, repo, revision, expected_workflow=None):
    from ..integrations.openfoam_cooling import compile_case
    from .module_workflow import latest, workflow_design

    fields = no_accents.split()
    fluids = {"gio": "air", "air": "air", "nuoc": "water", "water": "water"}
    usage = ("Nhập /lam-mat gio hoặc /lam-mat nuoc, tiếp theo là vận tốc cửa vào (m/s), "
             "nhiệt độ cửa vào (°C) và nhiệt giả định mỗi cell (W). Ví dụ /lam-mat gio 0.25 25 1. "
             "Có thể bỏ giá trị nhiệt nếu bản thiết kế đã có nguồn nhiệt Simscape.")
    if len(fields) not in (4, 5) or fields[1] not in fluids:
        close(conn, run, "completed", text=usage)
        return
    try:
        speed, inlet, *power = [float(value.replace(",", ".")) for value in fields[2:]]
    except ValueError:
        close(conn, run, "completed", text=usage)
        return

    workflow = latest(conn, run["project_id"], lock=True)
    if (not workflow or not workflow["manifest"] or workflow["revision_id"] != revision
            or (expected_workflow is not None and workflow["id"] != expected_workflow)):
        close(conn, run, "completed", text="Tạo bản nháp module hiện hành trước khi chạy làm mát.")
        return
    if workflow["requirements"].get("layout") in {"rack-pack-photo", "st255cs-2h"}:
        close(conn, run, "completed", text="Cần nguồn nhiệt đã kiểm chứng và hình học miền dòng chảy trước khi chạy CFD cho bản này.")
        return
    review = workflow["manifest"].get("review")
    if review and any(check["status"] == "fail" for check in review["checks"]):
        close(conn, run, "completed", text="Cần xử lý lỗi hình học hoặc kết nối trong Vấn đề trước khi chạy làm mát.")
        return
    is_draft = bool(workflow["origin_run_id"] and not workflow["approved_by"])
    if not is_draft and not workflow["approved_by"]:
        close(conn, run, "completed", text="Duyệt thiết kế mẫu hoặc mở bản nháp tạo từ Chat trước khi chạy làm mát.")
        return
    design = workflow_design(repo, workflow, "") if is_draft else repo.get_revision(revision)
    cells = [part.model_dump(by_alias=True) for part in design.parts if part.kind == "cell"]
    cad_case = workflow["requirements"].get("assembly") == "topwell-ifr21700-4s2p"
    if cad_case and fluids[fields[1]] != "air":
        close(conn, run, "completed", text="Ca nước cần CAD cold plate và miền chất lỏng có cổng vào/ra. Bản lắp hiện hỗ trợ ca gió.")
        return
    exchange = workflow["heat_exchange"]
    if power:
        heat = {cell["id"]: power[0] for cell in cells}
        source = "Kỹ sư nhập tải nhiệt đều trên mỗi cell cho ca ổn định"
    elif exchange:
        if cad_case and (exchange.get("draftHash") != workflow["draft_hash"]
                         or exchange.get("baseRevisionId") != workflow["manifest"]["revisionId"]
                         or any(check["status"] == "fail" for check in (workflow["result"] or {}).get("checks", []))):
            close(conn, run, "completed", text="Cần nguồn nhiệt Simscape đã qua kiểm tra từ đúng bản CAD và revision này.")
            return
        elapsed = exchange["timeS"][-1] - exchange["timeS"][0]
        heat = {part["partId"]: part["energyJ"] / elapsed for part in exchange["parts"]}
        source = "Công suất trung bình theo thời gian từ Simscape, SHA-256 " + exchange["sha256"]
    else:
        close(conn, run, "completed", text="Cần công suất nhiệt trên mỗi cell (W) hoặc kết quả nguồn nhiệt Simscape. " + usage)
        return
    try:
        options = {}
        if cad_case:
            from ..cad_geometry import mesh, part_shape

            options["cad_surfaces"] = [{"partId": part.id, **mesh(part_shape(part))}
                                       for part in design.parts if part.kind in {"cell", "tray", "busbar", "insulator"}]
        case = compile_case(revision, cells, fluid=fluids[fields[1]], inlet_velocity_m_s=speed,
                            inlet_temperature_c=inlet, heat_w_by_part=heat, heat_source=source, **options)
    except (DesignError, ValueError) as error:
        close(conn, run, "completed", text=str(error))
        return
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
    event(conn, run, "stage", {"stage": "solver", "label": "Đã xếp hàng OpenFOAM · " + ("gió" if case["fluid"] == "air" else "nước")})
    enqueue(conn, run, "openfoam", {"revision": revision, "coolingWorkflow": str(workflow["id"]),
                                     "draftHash": workflow["draft_hash"], "case": case})


def execute(payload):
    from ..integrations.openfoam_cooling import execute as solve

    case = payload["case"]
    result = solve(case)
    if any(result.get(key) != case[key] for key in ("inputSha256", "revisionId", "fluid")):
        raise DesignError("invalid_result", "Kết quả OpenFOAM không khớp bản thiết kế và đầu vào đã khóa.")
    if "cadSha256" in case["geometry"] and any(
        result["geometry"].get(key) != case["geometry"][key] for key in ("cadSha256", "cadParts")
    ):
        raise DesignError("invalid_result", "Bề mặt CAD của kết quả OpenFOAM không khớp bản nháp.")
    return {**result, "draftHash": payload["draftHash"]}


def complete(conn, run, payload, report):
    import json

    saved = conn.execute("""INSERT INTO module_cooling_results(run_id, workflow_id, result)
        SELECT %s, id, %s::jsonb FROM module_workflows
        WHERE id=%s AND project_id=%s AND draft_hash IS NOT DISTINCT FROM %s
        RETURNING run_id""", (run["id"], json.dumps(report, allow_nan=False), payload["coolingWorkflow"],
                               run["project_id"], payload["draftHash"])).fetchone()
    if not saved:
        raise DesignError("invalid_result", "Không tìm thấy bản thiết kế đã chốt cho ca làm mát.")
    failed = any(check["status"] == "fail" for check in report["checks"])
    chained = conn.execute("SELECT 1 FROM module_workflows WHERE id=%s AND solver_run_id=%s",
                           (payload["coolingWorkflow"], run["id"])).fetchone()
    approximation = {"cad-air-convection": "Lưới CFD được tạo từ bề mặt CAD của bản lắp. ",
                     "cell-box-convection": "Ca gió dùng bao hộp của cell. ",
                     "ideal-heated-wall": "Ca nước dùng mặt gia nhiệt lý tưởng. "}.get(report["thermalModel"], "")
    prefix = "Simscape 4S2P và OpenFOAM đã hoàn tất trên cùng bản nháp. " if chained else "OpenFOAM đã chạy ca làm mát cho bản thiết kế. "
    close(conn, run, "completed", text=prefix + approximation
          + ("Có phép kiểm số chưa đạt. Mở kết quả để xem chi tiết." if failed else "Mở kết quả để xem nhiệt độ, chênh áp và cân bằng."))
