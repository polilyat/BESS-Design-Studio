"""Turn a chat brief into a verified-input design draft or a registered solver job."""

import json
import re
from typing import Annotated, Literal

from psycopg.types.json import Jsonb
from pydantic import Field, FiniteFloat, ValidationError

from ..agent_prompts import PLANNER_PROMPT, PLANNER_VERSION
from ..chat_links import links_in, strip_links
from ..models import DesignError, Model
from ..pack_design import DEFAULT_GAP_MM, MAX_CELLS, PackRequirements, pack_label
from .chat import close
from .database import enqueue, event


class PlanStep(Model):
    discipline: Literal["requirements", "sources", "electrical", "thermal", "controls", "layout", "review"]
    task: str = Field(min_length=1, max_length=220)


class Brief(Model):
    title: str = Field(min_length=1, max_length=100)
    goal: str = Field(min_length=1, max_length=600)
    case: Literal["reference_2s1p", "other", "unknown"]
    action: Literal["plan", "simulate", "inspect"] = "plan"
    questions: list[Annotated[str, Field(min_length=1, max_length=240)]] = Field(default_factory=list, max_length=4)
    steps: list[PlanStep] = Field(default_factory=list, max_length=8)
    initial_soc: FiniteFloat | None = None
    discharge_current_a: FiniteFloat | None = None
    ambient_temperature_c: FiniteFloat | None = None
    duration_s: int | None = None
    administrative_area: str | None = Field(default=None, max_length=160)
    facility_type: str | None = Field(default=None, max_length=160)
    country: str | None = Field(default=None, max_length=100)
    series_cells: int | None = None
    parallel_cells: int | None = None
    cell_label: str | None = Field(default=None, max_length=80)
    cell_size_mm: list[FiniteFloat] | None = Field(default=None, min_length=3, max_length=3)
    cell_shape: Literal["box", "cylinder"] | None = None
    dimension_source: str | None = Field(default=None, max_length=500)
    assembly: Literal["topwell-ifr21700-4s2p"] | None = None
    gap_mm: FiniteFloat | None = None


REQUIRED = {
    "initialSoc": "SOC ban đầu (%)", "dischargeCurrentA": "dòng xả (A)",
    "ambientTemperatureC": "nhiệt độ môi trường (°C)", "durationS": "thời gian xả (s)",
}
PACK_REQUIRED = {
    "seriesCells": "số nhóm nối tiếp (S)",
    "parallelCells": "số cell song song mỗi nhóm (P)",
    "cellLabel": "tên hoặc loại cell",
    "cellSizeMm": "kích thước cell rộng × cao × sâu (mm)",
}
PACK_FIELDS = (*PACK_REQUIRED, "gapMm", "cellShape", "dimensionSource", "assembly")
NUMBER = r"(-?\d{1,8}(?:[.,]\d{1,8})?)"
TOPOLOGY = re.compile(r"\b(\d{1,4})\s*s\s*(\d{1,4})\s*p\b")
SERIES = re.compile(r"\b(\d{1,4})\s*(?:nhom(?: cell)? noi tiep|(?:cells?|groups?) in series)\b")
PARALLEL = re.compile(r"\b(\d{1,4})\s*(?:cell song song|cells? in parallel)\b")
DIMENSIONS = re.compile(
    rf"(?<![\d.,]){NUMBER}\s*[x×]\s*{NUMBER}\s*[x×]\s*{NUMBER}\s*(mm|cm|m)\b",
)
CYLINDER_DIMENSIONS = re.compile(
    rf"(?:[ø⌀]\s*|duong kinh\s+){NUMBER}\s*[x×]\s*(?:(?:cao|height)\s+)?{NUMBER}\s*(mm|cm|m)\b",
)
CYLINDER = re.compile(r"\b(?:hinh tru|dang tru|cylindrical|21700|18650|4680)\b")
PRISM = re.compile(r"\b(?:hinh hop|dang hop|lang tru|prismatic|pouch|tui)\b")
DIMENSION_SOURCE = re.compile(r"(?:nguồn kích thước|dimension source)\s*[:=]\s*(https://[^\s;]{1,492})", re.IGNORECASE)
GAP = re.compile(rf"\b(?:khe(?: ho)?|gap|khoang cach)(?: giua (?:cac )?cell)?(?: thanh| len| xuong| to)?\s*[:=]?\s*{NUMBER}\s*(mm|cm|m)\b")
CELL_LABEL = re.compile(r"\b(?:cell|pin)\s*[:=]\s*([^,;\r\n]+)", re.IGNORECASE)
DESIGN_REQUEST = re.compile(r"\b(?:thiet ke|tao|dung|doi sang|chuyen sang|design|build|switch|cap nhat)\b")
DESIGN_QUESTION = re.compile(r"^(?:tai sao|ket qua|xem|phan tich|kiem tra|so sanh|what|which|show|compare)\b")
CHEMISTRY = {
    "lfp": "LFP", "lifepo4": "LiFePO4", "nmc": "NMC", "nca": "NCA", "lto": "LTO", "lg m50": "LG M50",
}
TO_MM = {"mm": 1, "cm": 10, "m": 1000}
SIMSCAPE_PACK = re.compile(r"\b(?:chay|mo phong|run|simulate)\s+simscape\b")


def infer_assembly(plain, topology, prior, supplied):
    if topology is None:
        topology = (prior.get("seriesCells"), prior.get("parallelCells"))
    if topology != (4, 2) or not re.search(r"\b(?:lap rap|khay|busbar|cach dien|assembly|tray|insulation)\b", plain):
        return supplied
    from ..pack_design import TOPWELL_ASSEMBLY, TOPWELL_CELL_LABEL, TOPWELL_GAP_MM, TOPWELL_SIZE_MM, TOPWELL_SOURCE

    label_matches = supplied.get("cellLabel") in (None, TOPWELL_CELL_LABEL)
    if re.search(r"\b(?:topwell|twe0501)\b", plain) or (label_matches and prior.get("cellLabel") == TOPWELL_CELL_LABEL):
        return {"assembly": TOPWELL_ASSEMBLY, "seriesCells": 4, "parallelCells": 2, "cellLabel": TOPWELL_CELL_LABEL,
                "cellShape": "cylinder", "cellSizeMm": list(TOPWELL_SIZE_MM), "gapMm": TOPWELL_GAP_MM, **supplied,
                "dimensionSource": supplied.get("dimensionSource") or TOPWELL_SOURCE}
    return supplied


def extract_pack_fields(text: str, plain: str, topology: tuple[int, int] | None) -> dict:
    fields = {}
    dimensions = next((match for match in DIMENSIONS.finditer(plain)
                       if re.search(r"\bcell\b[^,;\n]{0,40}$", plain[:match.start()])
                       or not (plain[:match.start()] + plain[match.end():]).strip(" .")), None)
    gap = GAP.search(plain)
    labeled = CELL_LABEL.search(text)
    chemistry = next((label for key, label in CHEMISTRY.items()
                      if re.search(rf"\b{key}\b", plain)), None)
    if candidate := (" ".join(labeled[1].split())[:80] if labeled else chemistry):
        fields["cellLabel"] = candidate
    if topology:
        fields.update(seriesCells=topology[0], parallelCells=topology[1])
    else:
        if series := SERIES.search(plain):
            fields["seriesCells"] = int(series[1])
        if parallel := PARALLEL.search(plain):
            fields["parallelCells"] = int(parallel[1])
    if dimensions:
        scale = TO_MM[dimensions[4]]
        fields["cellSizeMm"] = [float(value.replace(",", ".")) * scale for value in dimensions.groups()[:3]]
        fields["dimensionSource"] = None
    elif cylinder := CYLINDER_DIMENSIONS.search(plain):
        diameter, height = (float(value.replace(",", ".")) * TO_MM[cylinder[3]] for value in cylinder.groups()[:2])
        fields.update(cellSizeMm=[diameter, height, diameter], cellShape="cylinder", dimensionSource=None)
    if source := DIMENSION_SOURCE.search(text):
        fields["dimensionSource"] = source[1]
    cylindrical, prismatic = CYLINDER.search(plain), PRISM.search(plain)
    if bool(cylindrical) != bool(prismatic) and not (prismatic and fields.get("cellShape") == "cylinder"):
        fields["cellShape"] = "cylinder" if cylindrical else "box"
    if gap:
        fields["gapMm"] = float(gap[1].replace(",", ".")) * TO_MM[gap[2]]
    return fields


def extract_reference(text, previous):
    """Read engineering inputs from explicit user text, including follow-ups."""
    from .graph import folded

    plain = folded(strip_links(text))
    topologies = {(int(series), int(parallel)) for series, parallel in TOPOLOGY.findall(plain)}
    if len(topologies) > 1:
        return Brief.model_validate({
            "title": previous.get("title", "Thiết kế BESS"), "goal": text[:600], "case": "unknown",
            "action": "inspect", "questions": ["Hãy xác nhận một cấu hình S/P để dựng bản nháp."],
        })
    topology = next(iter(topologies), None)
    old_case = previous.get("case", "unknown")
    if DESIGN_QUESTION.search(plain):
        return Brief.model_validate({"title": "Thiết kế BESS", "goal": text[:600], **previous, "case": old_case,
                                     "action": "inspect"})
    supplied = infer_assembly(plain, topology, previous, extract_pack_fields(text, plain, topology))
    if PRISM.search(plain) and (supplied.get("cellShape") == "cylinder" or CYLINDER.search(plain)):
        return Brief.model_validate({**previous, "title": previous.get("title", "Thiết kế BESS"),
                                     "goal": text[:600], "case": "unknown", "action": "inspect",
                                     "questions": ["Hãy xác nhận cell hình trụ hay dạng hộp."]})
    selecting_reference = bool(topology == (2, 1) and (
        (supplied.get("cellLabel") or "").casefold() == "lg m50" or (
            re.search(r"\b(?:tham chieu|mau)\b", plain)
            and "cellLabel" not in supplied and "cellSizeMm" not in supplied
        )
    ) and "cellSizeMm" not in supplied)
    explicit_pack = ("seriesCells" in supplied or "parallelCells" in supplied
                     or bool(DESIGN_REQUEST.search(plain) and re.search(r"\b(?:module|pack)\b", plain)))
    pack_inputs = old_case == "unknown" and bool(supplied)
    if selecting_reference:
        case = "reference_2s1p"
    elif explicit_pack or pack_inputs:
        case = "other"
    else:
        case = old_case
    prior = previous if case == old_case else {}
    fields = {**prior, "case": case, "action": "inspect"}
    if case == "other":
        confirmed = {key: prior.get(key) for key in PACK_FIELDS}
        new_label = supplied.get("cellLabel")
        if new_label and new_label.casefold() != (confirmed["cellLabel"] or "").casefold():
            confirmed["cellSizeMm"] = None
            confirmed["cellShape"] = None
            confirmed["dimensionSource"] = None
            confirmed["assembly"] = None
        if "assembly" not in supplied and ((topology is not None and topology != (4, 2))
                                           or any(key in supplied for key in ("cellSizeMm", "cellShape", "gapMm"))):
            confirmed["assembly"] = None
        confirmed.update(supplied)
        if explicit_pack or any(value != prior.get(key) for key, value in confirmed.items()):
            fields.update(confirmed, goal=text[:600], action="plan")
            if confirmed["seriesCells"] and confirmed["parallelCells"]:
                fields["title"] = f"Module {confirmed['seriesCells']}S{confirmed['parallelCells']}P"
        if confirmed["assembly"] and "assembly" not in supplied and SIMSCAPE_PACK.match(plain.removeprefix("hay ")):
            fields["action"] = "simulate"
    if selecting_reference:
        fields.update(title="Module 2S1P LG M50", goal=text[:600], action="simulate")
    patterns = {"initialSoc": rf"\bsoc(?: ban dau)?\s*[:=]?\s*{NUMBER}\s*%",
                "dischargeCurrentA": NUMBER + r"\s*a\b",
                "ambientTemperatureC": NUMBER + r"\s*(?:°\s*)?c\b",
                "durationS": NUMBER + r"\s*(s|giay|min|phut)\b"}
    for key, pattern in patterns.items():
        if found := re.search(pattern, plain):
            value = float(found[1].replace(",", "."))
            if key == "initialSoc":
                value /= 100
            if key == "durationS":
                value *= 60 if found[2] in ("min", "phut") else 1
                if value.is_integer():
                    value = int(value)
                else:
                    continue
            fields[key] = value
            if case == "reference_2s1p":
                fields["action"] = "simulate"
    if case == "reference_2s1p" and re.search(r"\b(?:chay|run)\s+(?:simscape|matlab|lai)\b", plain):
        fields["action"] = "simulate"
    return Brief.model_validate({"title": "Thiết kế BESS", "goal": text[:600], **fields})


def start(conn, run):
    row = conn.execute("SELECT brief FROM design_briefs WHERE project_id=%s", (run["project_id"],)).fetchone()
    previous = row["brief"] if row else {}
    conn.execute("UPDATE runs SET prompt_version=%s WHERE id=%s", (PLANNER_VERSION + ".pack-cad", run["id"]))
    if run["model"]:
        messages = [
            {"role": "developer", "content": PLANNER_PROMPT + "\n"
             "For custom packs use case other and action plan. Identify topology in S/P, cell name or chemistry, "
             "cell form factor, width × height × depth and gap in millimeters. Keep unstated facts null. "
             "A form-factor name gives no verified OEM measurements or simulation parameters. "
             "For quantities supported only by attachments, ask the user to confirm the quantity and name the reference.\n"
             + json.dumps(Brief.model_json_schema(by_alias=True))},
            {"role": "user", "content": json.dumps({"previousBrief": previous, "request": run["text"]}, ensure_ascii=False)},
        ]
        conn.execute("UPDATE runs SET status='awaiting_model' WHERE id=%s", (run["id"],))
        event(conn, run, "stage", {"stage": "awaiting_model", "label": "Đang phân tích yêu cầu thiết kế"})
        enqueue(conn, run, "model", {"messages": messages, "purpose": "design_brief"})
        return
    accept(conn, run, extract_reference(run["text"], previous))


def accept_output(conn, run, output):
    from .graph import explicitly_mentions

    try:
        brief = Brief.model_validate_json(output)
    except (ValidationError, TypeError):
        close(conn, run, "failed", error="Kết quả phân tích chưa đúng schema. Hãy thử lại lượt này.")
        return
    previous = conn.execute("SELECT brief FROM design_briefs WHERE project_id=%s", (run["project_id"],)).fetchone()
    before = previous["brief"] if previous else {}
    for field, alias in (("country", "country"), ("administrative_area", "administrativeArea"), ("facility_type", "facilityType")):
        if not explicitly_mentions(run["text"], getattr(brief, field)):
            brief = brief.model_copy(update={field: before.get(alias)})
    checked = extract_reference(run["text"], before)
    if checked.case == "unknown" and checked.questions:
        attached = conn.execute("SELECT 1 FROM chat_attachments WHERE run_id=%s LIMIT 1", (run["id"],)).fetchone()
        if (attached or links_in(run["text"])) and brief.questions:
            checked = checked.model_copy(update={"questions": [*brief.questions[:3], checked.questions[0]]})
        accept(conn, run, checked)
        return
    if brief.case == "reference_2s1p":
        if checked.case != "reference_2s1p":
            brief = brief.model_copy(update={"case": "unknown", "action": "plan"})
        elif brief.action == "simulate":
            if checked.action != "simulate":
                brief = brief.model_copy(update={"action": "inspect"})
            else:
                confirmed = checked.model_dump(by_alias=True)
                brief = Brief.model_validate({**brief.model_dump(by_alias=True),
                                              **{key: confirmed[key] for key in REQUIRED}})
    if checked.case == "other" or brief.case == "other":
        confirmed = checked.model_dump(by_alias=True)
        checked_parameters = {key: confirmed[key] for key in REQUIRED} if checked.assembly else {}
        brief = Brief.model_validate({**brief.model_dump(by_alias=True), "case": "other",
                                      "action": checked.action,
                                      **{key: confirmed[key] for key in PACK_FIELDS}, **checked_parameters})
    accept(conn, run, brief)


def accept(conn, run, brief, *, researched=False):
    from . import module_workflow

    project_id = run["project_id"]
    if brief.case == "unknown" and brief.action == "inspect" and brief.questions:
        close(conn, run, "completed", text="\n".join(brief.questions))
        return
    data = brief.model_dump(by_alias=True)
    conn.execute("INSERT INTO design_briefs VALUES (%s,%s) ON CONFLICT(project_id) DO UPDATE SET brief=EXCLUDED.brief",
                 (project_id, Jsonb(data)))
    if brief.case != "unknown" or run["model"]:
        title = " ".join(brief.title.split())
        if title:
            conn.execute("UPDATE projects SET title=%s,title_pending=false WHERE id=%s AND title_pending", (title, project_id))
    if brief.action != "inspect" and brief.country and brief.administrative_area and brief.facility_type and not researched:
        base = module_workflow.project(project_id).repository.get_study().revision_id
        enqueue(conn, run, "graph", {"step": "research", "brief": data, "design": True, "revision": base,
                                     "tool": {"country": brief.country, "administrative_area": brief.administrative_area,
                                              "facility_type": brief.facility_type}})
        conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
        event(conn, run, "stage", {"stage": "research", "label": "Đang đối chiếu nguồn áp dụng theo địa điểm"})
        return
    if brief.case == "reference_2s1p" and brief.action == "inspect":
        current = module_workflow.read(conn, project_id)["workflow"]
        if current:
            content = "Bản nháp 2S1P đã có trong dự án."
            if current["status"] == "completed":
                content = "Simscape đã hoàn thành bản chạy này. Mở kết quả để xem bằng chứng và các phép kiểm."
            event(conn, run, "artifact", {"type": "module", "id": str(current["id"]), "label": "Mở hồ sơ 2S1P"})
            close(conn, run, "completed", text=content)
            return
    if brief.case == "other":
        if brief.action == "simulate" and data["assembly"]:
            start_pack_simulation(conn, run, data)
            return
        if brief.action == "inspect" and (current := module_workflow.read(conn, project_id)["workflow"]):
            event(conn, run, "artifact", {"type": "module", "id": str(current["id"]), "label": "Mở thiết kế hiện hành"})
            message = "Mở thiết kế hiện hành để xem hình học, sơ đồ và thông tin kiểm tra."
            if review := current.get("review"):
                labels = {"pass": "Đạt", "fail": "Chưa đạt", "insufficient": "Chưa đủ cơ sở"}
                message += "\n\n" + "\n".join(f"{labels[item['status']]} · {item['label']}. {item['detail']}"
                                               for item in review["checks"])
            close(conn, run, "completed", text=message)
            return
        missing = [label for key, label in PACK_REQUIRED.items() if data[key] is None]
        if brief.action == "plan" and not missing:
            draft_pack(conn, run, data, module_workflow.queue_pack_draft)
            return
        if missing:
            brief = brief.model_copy(update={"questions": [
                *brief.questions[:3], "Để dựng bản nháp, hãy bổ sung " + ", ".join(missing) + ".",
            ]})
    if brief.case != "reference_2s1p" or brief.action != "simulate":
        message = ["Yêu cầu đã lưu."]
        if brief.steps:
            message.append("Kế hoạch đề xuất\n" + "\n".join(f"{i}. {step.task}" for i, step in enumerate(brief.steps, 1)))
        if brief.questions:
            message.append("\n".join(brief.questions))
        elif brief.case != "reference_2s1p":
            message.append("Bạn có thể cung cấp cấu hình S/P, tên và kích thước cell để dựng bản nháp.")
        if brief.case != "reference_2s1p":
            message.append("Ca Simscape đã đăng ký dùng module tham chiếu 2S1P LG M50.")
        close(conn, run, "completed", text="\n\n".join(message))
        return
    if missing := [label for key, label in REQUIRED.items() if data[key] is None]:
        close(conn, run, "completed", text="Tôi đã ghi yêu cầu cho module tham chiếu 2S1P LG M50. "
              "Để chạy Simscape, hãy bổ sung " + ", ".join(missing) + ".")
        return
    if not run["device"]:
        close(conn, run, "failed", error="Mở dự án bằng Studio trên máy Windows có MATLAB để chạy Simscape.")
        return
    try:
        parameters = module_workflow.Requirements.model_validate({key: data[key] for key in REQUIRED})
        workflow = module_workflow.queue_draft(conn, run, parameters.model_dump(by_alias=True))
    except (DesignError, ValidationError) as error:
        detail = str(error) if isinstance(error, DesignError) else "SOC phải trên 20% đến 90%, dòng xả trên 0 đến 5 A, nhiệt độ 15–35 °C và thời lượng 10–1800 s."
        close(conn, run, "completed", text="Điều chỉnh đầu vào để chạy ca tham chiếu. " + detail)
        return
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
    event(conn, run, "stage", {"stage": "solver", "label": "Đang chờ Simscape chạy bản nháp 2S1P"})
    event(conn, run, "artifact", {"type": "module", "id": str(workflow), "label": "Mở bản nháp và nguồn tham chiếu"})


def draft_pack(conn, run, data, queue_pack_draft):
    confirmed = {key: data[key] for key in PACK_FIELDS if data[key] is not None}
    try:
        requirements = PackRequirements.model_validate(confirmed)
        workflow, review = queue_pack_draft(conn, run, requirements.model_dump(by_alias=True))
    except (DesignError, ValidationError) as error:
        if isinstance(error, DesignError):
            detail = str(error)
        elif confirmed.get("assembly"):
            detail = "Bản lắp Topwell đã đăng ký dùng TWE0501, 4S2P, Ø21,7 × 70,8 mm và khe 3 mm."
        else:
            detail = (
                f"Cần 1–24 nhóm nối tiếp, 1–8 cell song song, tối đa {MAX_CELLS} cell, "
                "kích thước mỗi chiều 5–500 mm và khe 1–50 mm. Cell hình trụ cần chiều rộng và sâu cùng bằng đường kính."
            )
        close(conn, run, "completed", text="Điều chỉnh yêu cầu để dựng bản nháp. " + detail)
        return
    event(conn, run, "artifact", {"type": "module", "id": str(workflow), "label": "Mở bản nháp " + pack_label(requirements)})
    from .cooling_intent import cooling_command
    from .graph import folded

    if data["assembly"] and SIMSCAPE_PACK.search(folded(run["text"])):
        start_pack_simulation(conn, run, data, expected_workflow=workflow)
        return
    followups = re.split(r"\b(?:roi|sau do|then)\s+", folded(run["text"]))
    cooling = cooling_command(followups[-1]) if len(followups) > 1 else None
    if cooling:
        from . import cooling_jobs, module_workflow

        repo = module_workflow.project(run["project_id"]).repository
        revision = repo.get_study().revision_id
        cooling_jobs.queue(conn, run, cooling, repo=repo, revision=revision, expected_workflow=workflow)
        return
    spacing = f" Khe {DEFAULT_GAP_MM:g} mm là giả định bố trí." if data["gapMm"] is None else ""
    shape = "dạng trụ" if requirements.cell_shape == "cylinder" else "dạng hộp"
    if data["cellShape"] is None:
        shape += " giả định"
    checks = review["checks"] if review else []
    if any(check["status"] == "fail" for check in checks):
        evidence = " Bản nháp còn lỗi CAD hoặc kết nối. Mở Vấn đề để xem chi tiết."
    elif len(review["attempts"] if review else []) > 1:
        evidence = " Đã tách các tuyến chạm thân cell và kiểm lại CAD, đầu cực và netlist."
    else:
        evidence = " Mở bản nháp để xem kích thước, đầu cực và kết nối."
    close(conn, run, "completed", text=f"Đã dựng bản nháp {pack_label(requirements)} gồm "
          f"{requirements.series_cells * requirements.parallel_cells} cell {requirements.cell_label} {shape}."
          + (" Bản lắp có khay, busbar và chi tiết cách điện thiết kế tham chiếu." if data["assembly"] else "")
          + spacing + evidence + " Kiểm chứng điện–nhiệt cần dữ liệu đo.")


def start_pack_simulation(conn, run, data, *, expected_workflow=None):
    from .cooling_intent import cooling_command
    from .graph import folded
    from .module_workflow import queue_pack_simulation

    missing = [label for key, label in REQUIRED.items() if data[key] is None]
    if missing:
        close(conn, run, "completed", text="Để chạy Simscape 4S2P, hãy bổ sung " + ", ".join(missing) + ".")
        return
    segments = re.split(r"\b(?:roi|sau do|then)\s+", folded(run["text"]))
    cooling = cooling_command(segments[-1]) if len(segments) > 1 else None
    if cooling and (len(cooling.split()) != 4 or cooling.split()[1] not in {"gio", "air"}):
        close(conn, run, "completed", text="Ca ghép 4S2P dùng làm mát bằng gió. Cần vận tốc cửa vào (m/s) và nhiệt độ (°C). "
              "Nguồn nhiệt lấy từ Simscape của cùng bản nháp.")
        return
    try:
        workflow = queue_pack_simulation(conn, run, data, expected_workflow=expected_workflow, cooling=cooling)
    except (DesignError, ValueError) as error:
        close(conn, run, "completed", text=str(error))
        return
    if not expected_workflow:
        event(conn, run, "artifact", {"type": "module", "id": str(workflow), "label": "Mở bản lắp 4S2P"})
