"""Run an evidence-bound system concept through the Studio job queue."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from uuid import uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, ValidationError

from ..agent_prompts import BASE_VERSION, CABINET_LAYOUT_PROMPT, CONCEPT_BRIEF_PROMPT, CONCEPT_LAYOUT_PROMPT
from ..cabinet_exterior import CabinetExterior
from ..cabinet_layout import CabinetLayout, CabinetSpec, compile_cabinet
from ..chat_links import links_in, strip_links
from ..checks import evaluate
from ..concept_cabinet import is_liquid_cabinet
from ..concept_design import ARCHITECTURES, ConceptBrief, compile_concept, reference_query
from ..models import DesignError, Identifier, Model
from ..storage import component_catalog
from .cabinet_evidence import CabinetEvidenceClaim, verify_evidence
from .chat import ACTIVE, close, own_run
from .database import connect, enqueue, event
from .engineering import project
from .graph import explicitly_mentions, folded


PRISMATIC_CELL = re.compile(r"\b(?:prismatic|lang tru)\b")
LIQUID_COOLING = re.compile(
    r"\b(?:(?:lam mat|tan nhiet)(?:\s+\w+){0,2}\s+(?:nuoc|chat long)|(?:liquid|water)[- ]cool(?:ing|ed)?|cold plates?)\b"
)
AIR_COOLING = re.compile(r"\b(?:quat|gio|air[- ]cool(?:ing|ed)?|forced air|ventilat\w*)\b")
EXACT_MODEL = re.compile(
    r"\b(?:dung (?:ma|model)|chinh xac ma|exact (?:oem )?model|exact oem|same model)"
    r"\s*[:=]?\s+(?:[a-z][a-z.-]*\s+){0,2}"
    r"((?=[a-z0-9._-]*[a-z])(?=[a-z0-9._-]*\d)[a-z0-9][a-z0-9._-]{1,39})(?![\w.-])"
)
SYSTEM_SIMULATION = re.compile(
    r"\b(?:(?:mo phong|simulate|simulation) (?:toan (?:bo )?)?(?:he thong|he bess|system)|"
    r"(?:full|whole|system-level) (?:system )?simulation)\b"
)
PE_REQUEST = re.compile(r"\b(?:kiem(?: tra)? (?:ket noi |dau noi |duong )?(?:pe|tiep dia)|protective earth|"
                        r"(?:ket noi|dau noi) va (?:pe|tiep dia))\b")
MOTION_REQUEST = re.compile(r"\b(?:mujoco|chuyen dong|door swing|fan motion|motion simulation)\b")
SOLVER_REQUEST = re.compile(r"\b(?:chay|run|mo phong|simulate)\b[^.!?\n]{0,36}\b(simscape|openfoam|cfd)\b")
REFERENCE_KINDS = {
    "cells": ["rack", "module", "cell", "cell-terminal", "busbar"],
    "coolant": ["cold-plate", "cold-plate-cover", "cooling-pipe", "coolant-pump", "coolant-exchanger"],
    "enclosure": ["enclosure-frame", "enclosure-wall", "enclosure-roof", "enclosure-door", "enclosure-hardware"],
    "controls": ["controller-rack", "pcb", "pcb-component", "heatsink", "air-duct", "fan-frame", "fan-rotor",
                 "pcs", "switchgear", "device-fascia"],
}


class LayoutPlan(Model):
    relevant_sources: list[Identifier] = Field(default_factory=list, max_length=6)


class CabinetPlan(Model):
    evidence: CabinetEvidenceClaim | None = None
    layout: CabinetLayout | None = None
    exterior: CabinetExterior | None = None
    appearance_notes: list[str] = Field(default_factory=list, max_length=5)
    missing_fields: list[str] = Field(default_factory=list, max_length=12)
    missing_detail: str | None = Field(default=None, max_length=500)


def wants_cabinet_exterior(text):
    request = folded(strip_links(text))
    if re.search(r"\b(?:chi (?:dung )?bao hinh|envelope[- ]only|only (?:the )?(?:mechanical )?envelopes?)\b", request):
        return False
    return bool(re.search(r"\b(?:tham my|ngoai that|kieu dang|mau ma|van noi|gan noi|bo goc|thiet ke vo|nap tu|"
                          r"canh cua|nhan hieu|wordmark|exterior|cabinet shell|enclosure detail)\b", request))


def matches(text, has_concept=False):
    if text.lstrip().startswith("/"):
        return False
    subject = re.search(r"\b(?:bess|battery energy storage|he (?:thong )?luu tru|tu luu tru|tu pin|ess cabinet)\b", text)
    architecture = re.search(r"\b(?:nha tram|container|20dv|40hc|tu bess|tu pin|battery cabinet|station layout)\b", text)
    design = re.search(r"\b(?:thiet ke|dung|tao|lap|len phuong an|bo tri|concept|layout|build|design|create)\b", text)
    change = re.search(r"\b(?:doi|thay|sua|cap nhat|update|change|resize|trang bi them)\b", text)
    analysis = re.search(r"\b(?:matlab pde|phan tich chiu luc|kiem tra dan nhiet|phan tich phan tu huu han|step oem|doi chieu anh|mo phong|simscape|openfoam|mujoco)\b", text)
    specification = subject and architecture and re.search(r"\b(?:lfp|lifepo4|bms|ems|lam mat|tan nhiet|\d+\s*kwh)\b", text)
    specification = specification and not re.search(r"\b(?:la gi|the nao|bao nhieu|khac gi|what is|how does)\b", text)
    return bool((design and (subject or architecture)) or specification or (has_concept and (change or analysis)))


def _number(text):
    return float(text.replace(",", "."))


def extract(text):
    plain = folded(text)
    values = {}
    if format_hit := re.search(r"\b(20dv|40hc)\b", plain):
        values.update(architecture="container", containerFormat=format_hit[1].upper())
    for key, pattern in {
        "station": r"\b(?:nha tram|phong pin|battery room|station|building)\b",
        "container": r"\b(?:container|20dv|40hc|20ft|40ft)\b",
        "cabinet": r"\b(?:tu bess|dang tu|tu pin|tu luu tru|cabinet|tu$)\b",
    }.items():
        if re.search(pattern, plain):
            values["architecture"] = key
            break
    for field, unit in (("powerKw", "w"), ("capacityKwh", "wh")):
        qualifier = r"(?!\s*/\s*rack)"
        if hit := re.search(rf"\b(\d+(?:[.,]\d+)?)\s*([mk]?){unit}\b{qualifier}", plain):
            values[field] = _number(hit[1]) * {"m": 1000, "k": 1, "": .001}[hit[2]]
    if rack := re.search(r"\b(\d+(?:[.,]\d+)?)\s*kwh\s*/\s*rack\b", plain):
        values["rackEnergyKwh"] = _number(rack[1])
    count_words = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10}
    if count := re.search(r"\b(\d{1,3}|" + "|".join(count_words) +
                          r")\s+(?:(?:battery|cum)\s+)?(?:packs?|modules?|khay pin|cum pin)\b", plain):
        values["packCount"] = int(count[1]) if count[1].isdigit() else count_words[count[1]]
    axes = r"(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)"
    for key, label in (("packSizeM", r"(?:packs?|modules?|khay pin|cum pin)"),
                       ("cabinetSizeM", r"(?:tu|vo tu|cabinet|enclosure)"),
                       ("availableSizeM", r"(?:bao bo tri|khu vuc|khong gian|available (?:space|area))")):
        if dims := re.search(rf"\b(?:(?:kich thuoc|dimensions? of)\s+)?{label}\s*(?:dimensions?|size|kich thuoc)?\s*[:=]?\s*{axes}\s*(mm|m)\b", plain):
            scale = 1000 if dims[4] == "mm" else 1
            values[key] = [_number(dims[i]) / scale for i in (1, 2, 3)]
    if not any(key in values for key in ("availableSizeM", "cabinetSizeM", "packSizeM")) and (
        dims := re.search(rf"\b{axes}\s*m\b", plain)
    ):
        values["availableSizeM"] = [_number(dims[i]) for i in (1, 2, 3)]
    if cell := re.search(r"\b(lfp|lifepo4|lithium iron phosphate|nmc|lto|lfmp|sodium-ion|na-ion)\b", plain):
        values["chemistry"] = "LFP" if cell[1] in {"lifepo4", "lithium iron phosphate"} else cell[1].upper()
    if re.search(r"\b(?:cum pin oem|oem battery pack)\b", plain):
        values["batteryFormat"] = "oem-pack"
    elif re.search(r"\b(?:cylindrical|pouch|(?:hinh|dang) tru|tui mem)\b", plain):
        values["batteryFormat"] = None
    elif PRISMATIC_CELL.search(plain):
        values["batteryFormat"] = "prismatic-cells"
    if LIQUID_COOLING.search(plain) and (
        re.search(r"\b(?:rack|cells?|pin|battery|cold plate)\b", plain) or values.get("architecture") == "cabinet"
    ):
        values["batteryCooling"] = "liquid"
    if AIR_COOLING.search(plain) and re.search(r"\b(?:case|tu|ems|bms|dieu khien|controls?|pcs|bien tan|inverter)\b", plain):
        values["controlsCooling"] = "air"
    if controls := [kind for kind in ("bms", "ems") if re.search(rf"\b{kind}\b", plain)]:
        values["controls"] = controls
    if checks := [kind for kind, pattern in {
        "electrical": r"\b(?:so do mach dien|netlist|cuong do dong dien|dong dien qua|circuit diagram)\b",
        "thermal": r"\b(?:nhiet lan truyen|lan truyen nhiet|truyen nhiet|matlab|thermal propagation|heat transfer)\b",
        "fluid": r"\b(?:cfd|openfoam)\b",
        "motion": r"\b(?:mujoco|animation|chuyen dong|thao lap)\b",
        "fire": r"\b(?:pccc|phong chay|fire protection)\b",
    }.items() if re.search(pattern, plain)]:
        values["requestedChecks"] = checks
    if oem := re.search(r"\b(?:oem|model)\s*[:=]\s*([\w.-]{2,40})", text, re.I):
        values["oem"] = oem[1].rstrip(".")
    if public_model := _public_model(text):
        values["oem"] = public_model
    if model := exact_system_model(text):
        values["oem"] = model
    locations = {"ha noi": "Hà Nội", "da nang": "Đà Nẵng", "ho chi minh": "TP. Hồ Chí Minh", "hai phong": "Hải Phòng"}
    for name, label in locations.items():
        if re.search(rf"\b{name}\b", plain):
            values.update(site=label, administrativeArea=label)
            break
    return values


def _public_model(text):
    match = re.search(r"\b(?:oem cong khai|public oem|ma oem cong khai)\s*[:=]?\s+([a-z0-9][a-z0-9._-]{1,39})\b",
                      folded(text))
    return match[1].upper() if match else None


def exact_system_model(text):
    hit = EXACT_MODEL.search(folded(strip_links(text)))
    return hit[1].upper().rstrip(".") if hit else None


def requires_system_validation(text):
    request = folded(strip_links(text))
    return bool(PE_REQUEST.search(request) or SYSTEM_SIMULATION.search(request))


def _merge_brief(saved, proposed, explicit, text):
    values = {**saved, **proposed, **explicit}
    for field in ("packCount", "packSizeM", "cabinetSizeM"):
        if field not in explicit:
            if field in saved:
                values[field] = saved[field]
            else:
                values.pop(field, None)
    for field in ("country", "administrativeArea", "facilityType", "site"):
        if field in proposed and field not in explicit and not explicitly_mentions(text, proposed[field]):
            if field in saved:
                values[field] = saved[field]
            else:
                values.pop(field, None)
    if "batteryFormat" not in explicit:
        if saved.get("batteryFormat"):
            values["batteryFormat"] = saved["batteryFormat"]
        else:
            values.pop("batteryFormat", None)
    if ("batteryFormat" in explicit and explicit["batteryFormat"] != "oem-pack"
            and "oem" not in explicit and saved.get("batteryFormat") != explicit["batteryFormat"]):
        values.pop("oem", None)
        if "rackEnergyKwh" not in explicit:
            values.pop("rackEnergyKwh", None)
    if (model := values.get("oem")) and model != saved.get("oem") and model != explicit.get("oem"):
        model = folded(model)
        if not re.fullmatch(r"(?=[a-z0-9._-]*\d)[a-z0-9][a-z0-9._-]{1,39}", model) or not re.search(
            r"(?<![\w.-])" + re.escape(model) + r"(?![\w.-])", folded(text)
        ):
            if saved.get("oem"):
                values["oem"] = saved["oem"]
            else:
                del values["oem"]
    for key in ("controls", "requestedChecks"):
        if explicit.get(key) or proposed.get(key):
            values[key] = list(dict.fromkeys((*saved.get(key, ()), *proposed.get(key, ()), *explicit.get(key, ()))))
    return _brief(values)


def _previous(conn, project_id):
    row = conn.execute("SELECT brief FROM concept_briefs WHERE project_id=%s", (project_id,)).fetchone()
    return row["brief"] if row else {}


def _brief(values):
    try:
        return ConceptBrief.model_validate(values).model_dump(by_alias=True, exclude_none=True, exclude_unset=True)
    except ValidationError as exc:
        raise DesignError("invalid_concept_brief", "Kiểm tra đơn vị và giới hạn của thông số thiết kế BESS.") from exc


def _pin(conn, run):
    from .harness import pin, require_member

    conn.execute("SELECT id FROM projects WHERE id=%s FOR UPDATE", (run["project_id"],))
    require_member(conn, run)
    return pin(conn, run)


def _ensure_pin(conn, run, expected):
    if _pin(conn, run) != expected:
        raise DesignError("workflow_conflict", "Bản thiết kế đã thay đổi. Hãy gửi lại yêu cầu trên revision hiện tại.")


def _stage(conn, run, task, status, label, **data):
    event(conn, run, "stage", {"taskId": task, "stage": task, "status": status, "label": label, **data})


def start(conn, run):
    scope = _pin(conn, run)
    prior = _previous(conn, run["project_id"])
    values = _merge_brief(prior, {}, extract(run["text"]), run["text"])
    conn.execute("UPDATE runs SET prompt_version=%s WHERE id=%s", (BASE_VERSION + ".concept-6", run["id"]))
    _stage(conn, run, "concept-brief", "running", "Đang phân tích yêu cầu BESS")
    if run["model"]:
        schema = json.dumps(ConceptBrief.model_json_schema(by_alias=True))
        messages = [
            {"role": "developer", "content": CONCEPT_BRIEF_PROMPT + "\n" + schema},
            {"role": "user", "content": json.dumps({"request": run["text"], "previousBrief": prior}, ensure_ascii=False)},
        ]
        conn.execute("UPDATE runs SET status='awaiting_model' WHERE id=%s", (run["id"],))
        enqueue(conn, run, "model", {"purpose": "concept_brief", "messages": messages,
                                      "conceptBrief": values, "scope": scope})
    else:
        plan(conn, run, values, scope)


def accept(conn, run, payload):
    scope, values = payload["scope"], payload["conceptBrief"]
    _ensure_pin(conn, run, scope)
    if raw := payload.get("text"):
        try:
            proposed = ConceptBrief.model_validate_json(raw).model_dump(by_alias=True, exclude_none=True, exclude_unset=True)
        except ValidationError:
            _stage(conn, run, "concept-model", "failed", "Brief từ model sai cấu trúc. Dùng các trường đọc được trực tiếp.")
        else:
            values = _merge_brief(values, proposed, extract(run["text"]), run["text"])
    else:
        _stage(conn, run, "concept-model", "failed", "Model chưa khả dụng. Tiếp tục với dữ liệu đọc trực tiếp.")
    plan(conn, run, values, scope)


def plan(conn, run, values, scope):
    from .oem_sources import request as oem_request

    _stage(conn, run, "concept-brief", "completed", "Đã lưu đầu vào cho lượt thiết kế")
    question = None
    question_id = str(uuid4())
    exact_model = exact_system_model(run["text"])
    if not exact_model and not values.get("architecture"):
        question = {"id": question_id, "field": "architecture", "inputType": "text",
                    "question": "BESS sẽ đặt trong tủ, container hay nhà trạm?",
                    "options": [{"id": key, "label": label} for key, label in (
                        ("cabinet", "Tủ BESS"), ("container", "Container BESS"), ("station", "BESS trong nhà trạm"))]}
    elif not exact_model and not values.get("capacityKwh") and re.search(
        r"\b(?:tinh so rack|xac dinh so rack|chot dung luong|tinh so cell|size the racks)\b", folded(run["text"])
    ):
        question = {"id": question_id, "field": "capacityKwh", "inputType": "number", "unit": "kWh",
                    "question": "Cần bao nhiêu kWh để tính số rack?", "options": []}
    if question:
        conn.execute("INSERT INTO concept_questions(run_id,question,context) VALUES (%s,%s,%s)",
                     (run["id"], Jsonb(question), Jsonb({"brief": values, "scope": scope})))
        conn.execute("UPDATE runs SET status='awaiting_input' WHERE id=%s", (run["id"],))
        event(conn, run, "clarification", question)
    else:
        conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run["id"],))
    _stage(conn, run, "concept-sources", "queued", "Đã xếp hàng tra nguồn và kho linh kiện")
    request = oem_request(folded(run["text"]))
    if values.get("batteryFormat") == "prismatic-cells" and values.get("architecture") != "cabinet":
        request = None
    appearance = wants_cabinet_exterior(run["text"])
    source_urls = links_in(run["text"], limit=4) if appearance else links_in(run["text"])
    if appearance and not source_urls and scope.get("workflowId"):
        previous = conn.execute("""SELECT manifest->'review'->'cabinetEvidence'->>'url' AS url FROM module_workflows
                                  WHERE id=%s AND project_id=%s AND revision_id=%s""",
                                (scope["workflowId"], run["project_id"], scope["revisionId"])).fetchone()
        if previous and previous["url"]:
            source_urls = [previous["url"]]
    enqueue(conn, run, "graph", {"step": "concept_sources", "scope": scope, "brief": values,
                                  "publicModel": exact_model or _public_model(run["text"]), "oemRequest": request,
                                  "exactModel": exact_model, "sourceUrls": source_urls, "cabinetAppearance": appearance})


def answer(conn, project_id, user, run_id, body):
    # Jobs and answers serialize on the same run lock.
    run = own_run(conn, project_id, user, run_id)
    row = conn.execute("SELECT * FROM concept_questions WHERE run_id=%s", (run_id,)).fetchone()
    if not row or row["question"]["id"] != str(body.questionId):
        raise DesignError("unknown_question", "Không tìm thấy câu hỏi trong lượt này.")
    if row["question"]["field"] == "capacityKwh":
        if type(body.value) not in (int, float):
            raise DesignError("invalid_params", "Nhập dung lượng yêu cầu theo kWh.")
        normalized = _brief({"capacityKwh": body.value})
    else:
        option_ids = {item["id"] for item in row["question"]["options"]}
        normalized = ({"architecture": body.optionId} if body.optionId in option_ids else
                      extract(body.value) if body.optionId is None and isinstance(body.value, str) else {})
        if not normalized.get("architecture"):
            raise DesignError("invalid_params", "Mô tả khu vực bằng tủ, container hoặc nhà trạm.")
        normalized = _brief(normalized)
    if row["answer"]:
        if row["answer"] == normalized:
            return run
        raise DesignError("request_conflict", "Câu hỏi này đã được trả lời.")
    if run["status"] not in ACTIVE:
        raise DesignError("request_conflict", "Lượt này đã kết thúc.")
    _ensure_pin(conn, run, row["context"]["scope"])
    conn.execute("UPDATE concept_questions SET answer=%s WHERE run_id=%s", (Jsonb(normalized), run_id))
    conn.execute("UPDATE runs SET status='running' WHERE id=%s", (run_id,))
    run["status"] = "running"
    event(conn, run, "clarification_answered", {"id": str(body.questionId)})
    if "sources" in row["context"]:
        queue_layout(conn, run, {**row["context"], "brief": {**row["context"]["brief"], **normalized}})
    return run


def public_research(brief, public_model):
    terms = reference_query(brief)
    public_model = public_model or brief.oem
    if public_model and public_model == brief.oem:
        terms = [public_model, *terms]
    queries = {"system": terms[:4]}
    if is_liquid_cabinet(brief, brief.architecture):
        queries["cells"] = ["prismatic lithium iron phosphate cell", "manufacturer technical drawing"]
        queries["coolant"] = ["battery rack liquid cooling cold plate", "manifold CAD"]
        queries["enclosure"] = ["industrial outdoor cabinet", "hinge latch enclosure STEP"]
        queries["controls"] = ["battery energy storage", "rack BMS EMS PCS hardware"]
    return queries


def run_sources(project_id, run_id, values, public_model=None, oem_request=None, *, exact_model=None, source_urls=()):
    from .concept_sources import _record, _retrieve, search_concept_sources
    from .oem_sources import resolve

    brief = ConceptBrief.model_validate(values)
    queries = public_research(brief, public_model)
    if exact_model:
        queries = {"product": [exact_model], "assembly": [exact_model, "assembly installation drawing"],
                   "electrical": [exact_model, "electrical schematic wiring diagram"],
                   "cooling": [exact_model, "coolant circuit mechanical service manual"]}
    site = {"country": values.get("country"), "administrativeArea": values.get("administrativeArea"),
            "facilityType": values.get("facilityType") or "Hệ thống lưu trữ năng lượng BESS"}
    with ThreadPoolExecutor(max_workers=3) as pool:
        web = {topic: pool.submit(search_concept_sources, terms) for topic, terms in queries.items()}
        supplied = [pool.submit(_retrieve, entry, exact_term=exact_model) for url in source_urls[:2]
                    if (entry := _record("user_reference", f"{exact_model} · Liên kết được cung cấp", url))]
        oem = (pool.submit(resolve, oem_request["model"], oem_request["domain"], oem_request["variant"])
               if oem_request and oem_request["model"] == brief.oem else None)
        dossier = (pool.submit(project(project_id).research.run_now, site | {"useChatGPT": False},
                               request_id=str(run_id)) if site["country"] and site["administrativeArea"] else None)
        sources = {}
        results = {"sources": [], "warnings": []}
        for topic, job in web.items():
            try:
                records = job.result()
            except (OSError, ValueError, DesignError):
                results["warnings"].append("Chưa hoàn tất một nhóm tra cứu kỹ thuật.")
                continue
            results["warnings"].extend(records["warnings"])
            for item in records["sources"]:
                source = sources.setdefault(item["id"], {**item, "referenceTopics": []})
                source["referenceTopics"].append(topic)
        for job in supplied:
            item = job.result()
            sources[item["id"]] = {**item, "referenceTopics": ["supplied"]}
        results["sources"] = list(sources.values())
        results["warnings"] = list(dict.fromkeys(results["warnings"]))
        if dossier:
            try:
                result = dossier.result()
            except (OSError, ValueError, DesignError):
                results["warnings"].append("Chưa tra được hồ sơ áp dụng tại địa điểm.")
            else:
                results["dossierId"] = result["id"]
        if oem:
            try:
                resolved = oem.result()
            except (OSError, ValueError, DesignError):
                results["warnings"].append("Chưa đối chiếu được dữ liệu trực tiếp với hãng.")
            else:
                sources_by_url = {(entry["url"], entry.get("imageUrl")): entry for entry in results["sources"]}
                for item in resolved["sources"]:
                    key = item["url"], item.get("imageUrl")
                    sources_by_url[key] = {**sources_by_url.get(key, {}), **item}
                results["sources"] = list(sources_by_url.values())
                results["warnings"].extend(resolved["warnings"])
                if resolved["step"]:
                    results["oem"] = {"step": resolved["step"], "photo": resolved["photo"], **oem_request}
        return results


def download_steps(row):
    from ..integrations.concept_step import download, requested_in, requested_urls
    from .chat_attachments import files

    with connect() as conn:
        attachments = files(conn, row["run_id"])
    extra = requested_in(row["text"])
    if oem := row["payload"]["sources"].get("oem"):
        extra.append({"partId": "rack-01-pack-01" if oem["scope"] == "pack" else "concept-oem-component",
                      "url": oem["step"]["url"]})
    links = requested_urls(attachments, extra)
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip(links, pool.map(download, links)))


def accept_sources(conn, run, payload, result):
    _ensure_pin(conn, run, payload["scope"])
    context = {"brief": payload["brief"], "scope": payload["scope"], "sources": result}
    _stage(conn, run, "concept-sources", "completed", f"Đã ghi {len(result['sources'])} đầu mối tài liệu",
           error=" · ".join(result["warnings"])[:600] or None)
    if dossier := result.get("dossierId"):
        event(conn, run, "artifact", {"type": "research", "id": dossier, "revisionId": payload["scope"]["revisionId"],
                                      "label": "Mở Hồ sơ áp dụng"})
    if _hold_exact_oem(conn, run, result):
        return
    row = conn.execute("SELECT * FROM concept_questions WHERE run_id=%s", (run["id"],)).fetchone()
    if row:
        conn.execute("UPDATE concept_questions SET context=%s WHERE run_id=%s", (Jsonb(context), run["id"]))
        if not row["answer"]:
            return
        context["brief"] = {**context["brief"], **row["answer"]}
    queue_layout(conn, run, context)


def queue_layout(conn, run, context):
    cabinet = context["brief"].get("architecture") == "cabinet"
    reference_files = []
    if cabinet:
        evidence = context["sources"].get("cabinetDocuments", [])
        if not evidence or not run["model"]:
            reason = ("Thiếu tài liệu đọc được để đối chiếu mã tủ, số pack, kích thước vỏ và kích thước pack."
                      if not evidence else "Cần Codex để đọc tài liệu và đề xuất tọa độ lắp đặt.")
            _stop(conn, run, "concept-cabinet-evidence", "insufficient", reason)
            return
        visuals = cabinet_visuals(evidence)
        if wants_cabinet_exterior(run["text"]) and not visuals:
            _stop(conn, run, "concept-cabinet-appearance", "insufficient",
                  "Chưa có ảnh ngoại thất đọc được để lập các chi tiết của vỏ. Cần ảnh mặt tủ hoặc PDF có hình đúng mẫu.")
            return
        reference_files = [item["attachment"] for item in visuals.values()]
    if not run["model"]:
        enqueue(conn, run, "graph", {"step": "concept_build", **context, "preference": _layout_preference(run["text"])})
        return
    schema, instruction = (CabinetPlan, CABINET_LAYOUT_PROMPT) if cabinet else (LayoutPlan, CONCEPT_LAYOUT_PROMPT)
    prompt = instruction + "\n" + json.dumps(schema.model_json_schema(by_alias=True))
    supplied = {"documents": [{key: value for key, value in item.items() if key != "visuals"}
                              for item in evidence if item["pages"]],
                "visualReferences": [{key: value for key, value in item.items() if key != "attachment"}
                                     for item in visuals.values()]} if cabinet else {"sources": [
        {key: item[key] for key in ("id", "title", "provider", "status", "referenceTopics") if key in item}
        for item in context["sources"]["sources"]]}
    messages = [{"role": "developer", "content": prompt}, {"role": "user", "content": json.dumps(
        {"request": run["text"], "brief": context["brief"], **supplied,
         **({"repair": context["cabinetRepair"]} if context.get("cabinetRepair") else {})}, ensure_ascii=False)}]
    label = "Đang lập các chi tiết vỏ và kiểm nguồn" if reference_files else "Đang chọn bằng chứng liên quan và ưu tiên bố trí"
    _stage(conn, run, "concept-layout-plan", "running", label)
    enqueue(conn, run, "model", {"purpose": "concept_layout", "messages": messages, "context": context,
                                  **({"visualAttachments": reference_files} if reference_files else {})})


def cabinet_visuals(documents):
    return {item["id"]: {**item, "documentId": document["id"], "origin": document["origin"],
                        **({"url": document["url"]} if "url" in document else {})}
            for document in documents for item in document.get("visuals", [])}


def cabinet_visual_matches(visual, source_id, source):
    if not visual:
        return False
    if visual["documentId"] == source_id or visual["origin"] == "attachment":
        return True
    return (visual["origin"] == "specified-url" and bool(source.get("url") and visual.get("url"))
            and urlsplit(visual["url"]).hostname == urlsplit(source["url"]).hostname)


def accept_layout(conn, run, payload):
    context = payload["context"]
    _ensure_pin(conn, run, context["scope"])
    if context["brief"].get("architecture") == "cabinet":
        try:
            plan = CabinetPlan.model_validate_json(payload.get("text") or "{}")
            if plan.missing_fields or not (plan.evidence and plan.layout):
                fields = ", ".join(plan.missing_fields)[:200]
                raise DesignError("cabinet_evidence_missing", plan.missing_detail or fields or
                                  "Codex chưa trả bằng chứng và tọa độ bố trí hợp lệ cho tủ.")
            source = verify_evidence(plan.evidence, context["sources"].get("cabinetDocuments", []))
            brief = ConceptBrief.model_validate(context["brief"])
            verify_cabinet_requirements(brief, plan.evidence, run["text"])
            visual = None
            if plan.exterior:
                visual = cabinet_visuals(context["sources"].get("cabinetDocuments", [])).get(plan.exterior.reference_id)
                if not cabinet_visual_matches(visual, plan.evidence.source_id, source):
                    raise DesignError("cabinet_exterior_reference", "Ảnh dùng để dựng vỏ chưa gắn đúng nguồn hoặc ảnh đính kèm.")
            elif wants_cabinet_exterior(run["text"]):
                raise DesignError("cabinet_exterior_missing", "Codex chưa lập được danh sách chi tiết vỏ từ ảnh tham chiếu.")
        except (DesignError, ValidationError) as exc:
            if isinstance(exc, ValidationError):
                errors = exc.errors(include_input=False, include_url=False, include_context=False)[:5]
                fields = [".".join(map(str, error["loc"])) or "kế hoạch tủ" for error in errors]
                details = " | ".join(f"{field} · {error['msg']}" for field, error in zip(fields, errors))
                reason = f"Phản hồi Codex sai schema tại {details}"[:1000]
                if wants_cabinet_exterior(run["text"]) and not context.get("cabinetRepair") and payload.get("text"):
                    _stage(conn, run, "concept-cabinet-repair", "running", "Đang sửa dữ liệu chi tiết vỏ", error=reason)
                    queue_layout(conn, run, {**context, "cabinetRepair": {"error": reason,
                                                                          "previousReply": payload["text"]}})
                    return
            else:
                reason = str(exc)
            _stop(conn, run, "concept-cabinet-evidence", "insufficient", reason)
            return
        spec = CabinetSpec.model_validate(plan.evidence.model_dump(by_alias=True, include=set(CabinetSpec.model_fields)))
        exterior = ({"cabinetExterior": plan.exterior.model_dump(by_alias=True),
                     "exteriorSource": {key: value for key, value in visual.items() if key != "attachment"},
                     "exteriorPhoto": visual["attachment"], "exteriorContext": context,
                     "appearanceNotes": [note[:400] for note in plan.appearance_notes]} if visual else {})
        context = {**context, "sources": {key: value for key, value in context["sources"].items() if key != "cabinetDocuments"}}
        _stage(conn, run, "concept-layout-plan", "completed", "Đã đối chiếu kích thước và nhận phương án bố trí tủ")
        enqueue(conn, run, "graph", {"step": "concept_build", **context,
                                      "cabinetSpec": spec.model_dump(by_alias=True),
                                      "cabinetLayout": plan.layout.model_dump(by_alias=True), "cabinetSource": source, **exterior})
        return
    try:
        plan = LayoutPlan.model_validate_json(payload.get("text") or "{}")
    except ValidationError:
        plan = LayoutPlan()
    source_ids = set(plan.relevant_sources)
    context["sources"]["sources"].sort(key=lambda value: value["id"] not in source_ids)
    # Keep preferences grounded in the request even if an earlier web source suggested one.
    preference = _layout_preference(run["text"])
    _stage(conn, run, "concept-layout-plan", "completed", "Đã ưu tiên nguồn và tiêu chí bố trí cho bộ dựng CAD")
    enqueue(conn, run, "graph", {"step": "concept_build", **context, "preference": preference})


def verify_cabinet_requirements(brief, evidence, request):
    def require(condition, message):
        if not condition:
            raise DesignError("cabinet_requirements", message)

    if brief.oem:
        require(folded(brief.oem) == folded(evidence.model), "Mã sản phẩm trong nguồn khác mã đã yêu cầu.")
    if brief.pack_count is not None:
        require(brief.pack_count == evidence.pack_count, f"Yêu cầu {brief.pack_count} pack, nguồn xác nhận {evidence.pack_count} pack.")
    for requested, measured, label in ((brief.cabinet_size_m, evidence.cabinet_size_m, "vỏ tủ"),
                                       (brief.pack_size_m, evidence.pack_size_m, "pack")):
        if requested is not None:
            require(all(abs(a - b) <= 1e-6 for a, b in zip(requested, measured)),
                    f"Kích thước {label} trong tài liệu khác kích thước đã yêu cầu.")
    if brief.available_size_m:
        require(all(d <= limit + 1e-6 for d, limit in zip(evidence.cabinet_size_m, brief.available_size_m)),
                "Bao tủ theo tài liệu vượt kích thước vị trí đã khai báo.")
    if brief.power_kw is not None:
        power = evidence.rated_power_kw
        require(power is not None and abs(power - brief.power_kw) <= 1e-6,
                "Chưa có công suất AC danh định từ nguồn khớp công suất yêu cầu.")
    if brief.capacity_kwh is not None:
        capacity = evidence.system_energy_kwh
        require(capacity is not None and brief.capacity_kwh - 1e-6 <= capacity < brief.capacity_kwh + 1,
                "Chưa có dung lượng hệ thống từ nguồn khớp dung lượng yêu cầu.")
    text = folded(strip_links(request))
    required_equipment = ({"pcs"} if re.search(r"\b(?:pcs|bo bien doi|inverter)\b", text) else set())
    if "bms" in brief.controls:
        required_equipment.add("bms")
    if re.search(r"\b(?:chiller|cum lam mat|bo lam mat|he lam mat|cooling unit)\b", text):
        required_equipment.add("cooling")
    missing = required_equipment - evidence.equipment_sizes_m.keys()
    require(not missing, "Thiếu kích thước thiết bị đã yêu cầu: " + ", ".join(sorted(missing)).upper() + ".")
    needs = set(brief.requested_checks)
    if requires_system_validation(request) or SOLVER_REQUEST.search(text):
        needs.add("electrical")
    if MOTION_REQUEST.search(text):
        needs.add("motion")
    if needs or brief.service_clearance_m or brief.rack_size_m:
        require(False, "Bản thông số bao hình chưa đủ cho kiểm tra đã yêu cầu. Cần bản vẽ lắp hoặc sơ đồ đã xác minh "
                       "tương ứng với yêu cầu về điện/PE, nhiệt, mạch làm mát, phòng cháy hoặc cơ cấu và vùng bảo trì.")


def _layout_preference(text):
    request = folded(text)
    if re.search(r"\b(?:it hang|mot hang|fewer rows|single row)\b", request):
        return "fewer_rows"
    if re.search(r"\b(?:giam be rong|be rong nho|shorter width|narrow)\b", request):
        return "shorter_width"
    return "compact"


def _retained_oem(conn, prior_row, previous, brief, text):
    from .oem_sources import request as oem_request

    if (brief.battery_format == "prismatic-cells" or not brief.oem
            or not any(record.get("oem") == brief.oem.upper() for _, record in previous.values())):
        return None
    review = prior_row["manifest"]["review"]
    selection = review.get("oemSelection")
    if not selection:
        origin = conn.execute("SELECT text FROM runs WHERE id=%s", (prior_row["origin_run_id"],)).fetchone()
        selection = oem_request(folded(origin["text"])) if origin else None
    if not selection or selection["model"] != brief.oem.upper():
        return None
    if (requested := oem_request(folded(text))) and requested != selection:
        return None
    part_id = "rack-01-pack-01" if selection["scope"] == "pack" else "concept-oem-component"
    record = previous.get(part_id)
    if not record or record[1].get("oem") != selection["model"]:
        return None
    sources = [entry for entry in review.get("sources", []) if entry.get("partId") == part_id]
    step = next((entry for entry in sources if entry.get("kind") == "step" and entry["url"] == record[1]["source"]), None)
    if not step:
        return None
    receipt = conn.execute("""SELECT manifest#>'{case,oemPhoto}' AS photo FROM concept_analysis
                               WHERE workflow_id=%s AND part_id=%s AND kind='visual'""",
                           (prior_row["id"], part_id)).fetchone()
    return {**selection, "step": step, "photo": receipt["photo"] if receipt else None}, sources


def build(conn, run, payload):
    from ..integrations import concept_step
    from ..storage import concept_step as step_storage
    from . import chat_attachments, module_workflow

    _ensure_pin(conn, run, payload["scope"])
    if _hold_exact_oem(conn, run, payload["sources"]):
        return
    project_id = run["project_id"]
    revision = payload["scope"]["revisionId"]
    values = _brief(payload["brief"])
    brief = ConceptBrief.model_validate(values)
    title = ARCHITECTURES[brief.architecture][0]
    conn.execute("UPDATE projects SET title=%s,title_pending=false WHERE id=%s AND title_pending", (title, project_id))
    project_title = module_workflow.module_project(conn, project_id)["title"]
    repo = project(project_id).repository
    _stage(conn, run, "concept-cad", "running", ("Đang dựng từng chi tiết và kiểm lắp ghép vỏ tủ"
                                               if payload.get("cabinetExterior") else "Đang dựng chi tiết và kiểm bố trí"))
    if brief.architecture == "cabinet":
        try:
            if not all(key in payload for key in ("cabinetSpec", "cabinetLayout", "cabinetSource")):
                raise DesignError("cabinet_evidence_missing", "Tủ BESS cần dữ liệu và phương án lắp đặt đã đối chiếu.")
            source = payload["cabinetSource"]
            exterior = (CabinetExterior.model_validate(payload["cabinetExterior"])
                        if "cabinetExterior" in payload else None)
            if wants_cabinet_exterior(run["text"]) and exterior is None:
                raise DesignError("cabinet_exterior_missing", "Chưa có danh sách chi tiết vỏ đã gắn ảnh nguồn.")
            design, review, components, facts = compile_cabinet(
                repo.study_id, project_title, CabinetSpec.model_validate(payload["cabinetSpec"]),
                CabinetLayout.model_validate(payload["cabinetLayout"]), source=source,
                exterior=exterior, exterior_source=payload.get("exteriorSource"),
            )
        except (DesignError, ValidationError) as exc:
            reason = str(exc) if isinstance(exc, DesignError) else "Dữ liệu bố trí tủ không khớp schema CAD."
            context = payload.get("exteriorContext")
            if (context and not context.get("cabinetRepair") and isinstance(exc, DesignError)
                    and exc.code not in {"cabinet_layout_source", "cabinet_exterior_reference"}):
                _stage(conn, run, "concept-cabinet-repair", "running", "Đang sửa phương án lắp vỏ theo kết quả CAD", error=reason)
                repair = {"error": reason, "previousExterior": payload["cabinetExterior"],
                          "previousLayout": payload["cabinetLayout"]}
                queue_layout(conn, run, {**context, "cabinetRepair": repair})
                return
            _stop(conn, run, "concept-cabinet-cad", "insufficient", reason)
            return
        review.update(brief=values, cabinetEvidence=source, sources=payload["sources"]["sources"],
                      warnings=payload["sources"]["warnings"])
        if exterior:
            review["exterior"]["notes"] = payload.get("appearanceNotes", [])
        save_concept(conn, run, revision, values, design, review, components, facts, {},
                     oem_photo=payload.get("exteriorPhoto"))
        return
    # Keep the chosen preference with the geometry for audit and repeat checks.
    preference = payload.get("preference", "compact")
    evidence = payload["sources"]
    oem = evidence.get("oem")
    previous, retained_sources = {}, []
    if previous_id := payload["scope"].get("workflowId"):
        prior_row = conn.execute("SELECT * FROM module_workflows WHERE id=%s AND project_id=%s", (previous_id, project_id)).fetchone()
        if prior_row and prior_row["requirements"].get("layout") == "concept":
            prior_assets = step_storage.assets_for(conn, prior_row)
            previous = {item["partId"]: (prior_assets[item["partId"]], item)
                        for item in prior_row["manifest"]["review"].get("oemStepAssets", [])}
            retained = _retained_oem(conn, prior_row, previous, brief, run["text"])
            if retained and oem is None:
                oem, retained_sources = retained
            elif not retained:
                previous = {part_id: record for part_id, record in previous.items() if not record[1].get("oem")}
    equipment, oem_part_id, discovery, source_errors = {}, None, [], []
    if oem:
        item = oem["step"]
        part_id = "rack-01-pack-01" if oem["scope"] == "pack" else "concept-oem-component"
        size = None
        if retained_sources:
            size, error = previous[part_id][1]["measuredSizeM"], None
        else:
            raw, error = payload.get("downloads", {}).get(item["url"], (None, "Chưa tải được STEP."))
            try:
                size = concept_step.measure(raw) if raw else None
            except (OSError, ValueError) as exc:
                error = str(exc)
        if size:
            oem_part_id = part_id
            equipment["oem_pack" if oem["scope"] == "pack" else "oem_component"] = {
                "model": oem["model"], "label": oem["variant"] or oem["model"],
                "sizeM": size, "sourceUrl": item.get("productUrl") or item["url"],
                "energyKwh": values.get("rackEnergyKwh") if oem["scope"] == "pack" else None,
            }
            if not retained_sources:
                discovery.append({"partId": part_id, "url": item["url"]})
        if error:
            source_errors.append(f"{oem['model']} · {error}"[:400])
    design, review, components, facts = compile_concept(repo.study_id, project_title, brief,
                                                      catalog=component_catalog.reviewed(conn), preference=preference,
                                                      **equipment)
    attachments = chat_attachments.files(conn, run["id"])
    _stage(conn, run, "concept-step", "running", "Đang đối chiếu STEP OEM với linh kiện trong bản lắp")
    assets, sources, checks = concept_step.intake(design, attachments, extra_specs=[*concept_step.requested_in(run["text"]), *discovery],
                                                  previous=previous, downloaded=payload.get("downloads", {}))
    source_bound = bool(oem_part_id and any(record["partId"] == oem_part_id and record["source"] == oem["step"]["url"]
                                           for record in sources))
    if source_bound:
        for item in sources:
            if item["partId"] == oem_part_id and item["source"] == oem["step"]["url"]:
                item.update(basis="Trang của hãng · mã OEM đã đối chiếu", oem=oem["model"], productUrl=oem["step"]["productUrl"])
    try:
        checks.extend(concept_step.geometry_checks(design, assets, review))
    except (DesignError, RuntimeError, ValueError) as error:
        checks.append({"id": "oem.step.geometry", "label": "Đối chiếu STEP với bản lắp", "status": "insufficient",
                       "detail": str(error)[:600], "partIds": sorted(assets)})
    if sources:
        review["oemStepAssets"] = sources
        facts.extend({"name": item["fileName"], "value": item["sha256"],
                      "url": item["source"] if item["source"].startswith("https://") else None,
                      "basis": item["basis"]} for item in sources)
    if checks:
        review["checks"].extend(checks)
    _stage(conn, run, "concept-step", "completed" if assets else "insufficient",
           f"Đã gắn {len(assets)} STEP đã đối chiếu" if assets else "Chưa có STEP OEM đã đối chiếu để gắn")
    source_records = list({(item["url"], item.get("imageUrl")): item
                           for item in (*evidence["sources"], *retained_sources)}.values())
    if source_bound:
        review["oemSelection"] = {key: oem[key] for key in ("model", "domain", "variant", "scope")}
        source_records = [dict(item, partId=oem_part_id,
                               **({"status": "retrieved", "sha256": assets[oem_part_id].sha256} if item["kind"] == "step" else {}))
                          if item.get("model") == oem["model"] else item for item in source_records]
    for item in source_records:
        kinds = sorted({kind for topic in item.get("referenceTopics", []) for kind in REFERENCE_KINDS.get(topic, [])})
        if kinds and not item.get("partId"):
            item["candidateKinds"] = kinds
    review.update(brief=values, sources=source_records, warnings=[*evidence["warnings"], *source_errors], preference=preference)
    facts.extend({"name": source["title"], "value": source["id"], "url": source["url"],
                  "basis": "Tài liệu đã tải" if source["status"] == "retrieved" else "Đầu mối cần đối chiếu"}
                 for source in source_records)
    save_concept(conn, run, revision, values, design, review, components, facts, assets,
                 focus=oem_part_id if source_bound else None, oem_photo=oem.get("photo") if source_bound else None)


def save_concept(conn, run, revision, values, design, review, components, facts, assets, *, focus=None, oem_photo=None):
    from ..storage import concept_step as step_storage
    from . import module_workflow

    project_id = run["project_id"]
    component_catalog.save(conn, project_id, components)
    manifest = module_workflow.pack_manifest(revision, design, review, components, facts, canonical=True)
    workflow_id = uuid4()
    conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,
                    status,origin_run_id,draft_hash) VALUES (%s,%s,%s,%s,%s,%s,'proposed',%s,%s)""",
                 (workflow_id, project_id, revision, run["user_id"], Jsonb({"layout": "concept"}), Jsonb(manifest),
                  run["id"], manifest["inputSha256"]))
    step_storage.save(conn, workflow_id, assets)
    conn.execute("""INSERT INTO concept_briefs(project_id,brief) VALUES (%s,%s)
                    ON CONFLICT(project_id) DO UPDATE SET brief=EXCLUDED.brief""", (project_id, Jsonb(values)))
    artifact = {"type": "module", "id": str(workflow_id), "revisionId": revision, "label": "Mở bản concept BESS"}
    event(conn, run, "artifact", artifact)
    queue_checks(conn, run, workflow_id, revision, manifest["inputSha256"], design, review,
                 focus=focus, oem_photo=oem_photo, artifact=artifact)


def _simulation_blocker(design, review, revision, *, require_pe):
    for check in review["checks"]:
        if check["status"] == "fail":
            return check["status"], f"{check['label']} · {check['detail']}"
        if check["id"] == "concept.topology" and review.get("cabinetEvidence") and not require_pe:
            continue
        if (check["id"] in {"cad.solid", "cad.dimensions", "cad.fit", "cad.clash", "concept.topology",
                            "oem.step.geometry", "oem.step.cad.clash"} and check["status"] != "pass"):
            return "insufficient", f"{check['label']} · {check['detail']}"
    snapshot = evaluate(design, revision, 0)
    if issue := next((issue for issue in snapshot.issues if issue.verdict == "fail"), None):
        return "fail", f"{issue.rule_id} · {issue.message}"
    if require_pe and not any(rule.id == "erc.protective-earth" and rule.status == "pass" for rule in snapshot.electrical_rules):
        return "insufficient", "Chưa xác minh đường dây từ cổng PE bắt buộc tới điểm tiếp địa bảo vệ."
    return None


def _stop(conn, run, stage, status, reason, **data):
    _stage(conn, run, stage, "failed" if status == "fail" else status, "Dừng tự động tại bước kiểm",
           error=reason, **data)
    close(conn, run, "failed", error=reason)


def _hold_exact_oem(conn, run, result):
    from .oem_sources import _exact

    model = exact_system_model(run["text"])
    if not model:
        return False
    sources = []
    for item in result["sources"]:
        excerpt = str(item.get("excerpt", ""))
        if (item.get("status") == "retrieved" and _exact(model, excerpt)
                and not re.search(r"\b(?:confidential|no spreading)\b|商业秘密|未经允许", excerpt, re.I)):
            sources.append({key: item[key] for key in ("id", "title", "url", "referenceTopics") if key in item})
    # shortcut: exact-model sources cannot yet bind CAD, wiring and coolant ports into a verified system design.
    reason = (f"{model}: Chưa xác minh bản vẽ lắp nội bộ, sơ đồ đấu nối và PE, sơ đồ mạch làm mát "
              "trên cùng biến thể và phiên bản. Studio dừng trước khi dựng hoặc mô phỏng.")
    _stop(conn, run, "concept-oem-evidence", "insufficient", reason, model=model, sources=sources[:6])
    return True


def queue_checks(conn, run, workflow_id, revision, draft_hash, design, review, *, focus=None, oem_photo=None, artifact=None):
    from . import concept_analysis, module_workflow
    from ..integrations.concept_controls import controller_digest
    from ..integrations.concept_motion import build_cases
    from ..integrations.concept_thermal_reference import reference_case

    project_id = run["project_id"]
    request = folded(strip_links(run["text"]))
    require_pe = requires_system_validation(run["text"])
    mechanical_only = bool(review.get("cabinetEvidence"))
    if blocker := _simulation_blocker(design, review, revision, require_pe=require_pe):
        _stop(conn, run, "concept-preflight", *blocker, workflowId=str(workflow_id), artifact=artifact)
        return
    _stage(conn, run, "concept-cad", "completed", f"Đã dựng và kiểm {len(design.parts)} đối tượng CAD", artifact=artifact)
    motion = review.get("layout", {}).get("motion")
    try:
        motions = list(build_cases(design, motion, revision, draft_hash)) if motion else []
    except (DesignError, ValueError) as error:
        _stop(conn, run, "concept-motion", "insufficient", str(error)[:400], workflowId=str(workflow_id))
        return
    if (motion and len(motions) != len(motion)) or (not motions and MOTION_REQUEST.search(request)):
        _stop(conn, run, "concept-motion", "insufficient",
              "Chưa xác định được khớp chuyển động từ bản lắp.", workflowId=str(workflow_id))
        return
    solver = SOLVER_REQUEST.search(request)
    wants_system_solver = bool(SYSTEM_SIMULATION.search(request) or solver)
    system, system_gap = ([], None) if mechanical_only else system_cases(
        conn, run, workflow_id, design, revision, draft_hash, required=wants_system_solver, reference=not require_pe)
    if system_gap:
        _stop(conn, run, "concept-system-solver", "insufficient", system_gap, workflowId=str(workflow_id))
        return
    if solver and ("simscape" if solver[1] == "simscape" else "openfoam") not in {kind for _, kind, _ in system}:
        _stop(conn, run, "concept-system-solver", "insufficient",
              "Chưa có đủ đầu vào thực để biên dịch công cụ mô phỏng được yêu cầu.", workflowId=str(workflow_id))
        return
    pde, pde_gap = ([], None) if mechanical_only else pde_cases(conn, run, workflow_id, design, revision, draft_hash)
    if pde_gap:
        _stop(conn, run, "concept-pde", "insufficient", pde_gap, workflowId=str(workflow_id))
        return
    cases = [(part_id, "mujoco", case) for part_id, case in motions] + pde + system
    if not mechanical_only and not require_pe and (bms := next((part for part in design.parts if part.id == "concept-controls-bms"), None)):
        if any(part.id == "concept-controls-ems" for part in design.parts):
            controls = {"revisionId": revision, "draftHash": draft_hash, "controllerSha256": controller_digest()}
            cases.append((bms.id, "matlabControls", controls))
    if not mechanical_only and not require_pe and (thermal := reference_case(design, revision, draft_hash)):
        part_id, case = thermal
        cases.append((part_id, "matlabThermal", case))
    if any(kind != "openfoam" for _, kind, _ in cases) and not run["device"]:
        _stop(conn, run, "concept-solver-device", "insufficient",
              "Mở lượt thiết kế từ Studio Windows để chạy công cụ đã đăng ký.", workflowId=str(workflow_id))
        return
    version = module_workflow.ConceptExport.model_validate({"workflowId": str(workflow_id), "expectedRevisionId": revision,
                                                          "draftHash": draft_hash, "format": "step"})
    if not run["device"]:
        _stage(conn, run, "concept-render", "insufficient", "Mở lượt từ Studio Windows để tạo ảnh render.")
        for part_id, kind, case in cases:
            concept_analysis.add(conn, run, workflow_id, part_id, kind, case)
        if not cases:
            concept_analysis.finish_run(conn, run)
        return
    geometry = module_workflow.draft_cad(conn, project_id, workflow_id, revision, mesh_only=True)
    try:
        step = module_workflow.export_concept(conn, project_id, version)
    except (DesignError, OSError, ValueError):
        step = None
    visual = {"schemaVersion": 1, "concept": True, "projectId": str(project_id), "workflowId": str(workflow_id),
              "revisionId": revision, "draftHash": draft_hash, "meshes": geometry["meshes"],
              "parts": [{"id": part.id, "label": part.label, "kind": part.kind, "parentId": part.parent_id,
                         "material": part.cad.material if part.cad else None,
                         "oemGeometry": bool(part.cad and part.cad.source.startswith("https://"))} for part in design.parts]}
    step_data = {"step": step["content"], "stepSha256": step["sha256"]} if step else {}
    context = correction_context(conn, run, workflow_id)
    exterior_review = bool(review.get("exterior") and oem_photo)
    if exterior_review:
        context.update(candidateParts=[], measuredPositions=[])
    concept_analysis.add(conn, run, workflow_id, "concept-site", "visual", {"visual": visual, "reviewContext": context, **step_data,
        **({"oemPhoto": oem_photo, "exteriorReview": True} if exterior_review else {})})
    candidates = {part["id"] for part in context["candidateParts"]}
    focus = focus or next((item["partId"] for item in context["measuredPositions"] if item["partId"] in candidates), None)
    if focus:
        target_part = next(part for part in design.parts if part.id == focus)
        ids = {part.id for part in design.parts if part.parent_id == target_part.parent_id and part.kind == target_part.kind}
        part_visual = {**visual, "reviewFocus": target_part.id,
                       "parts": [item for item in visual["parts"] if item["id"] in ids],
                       "meshes": [item for item in visual["meshes"] if item["partId"] in ids]}
        reference = {"oemPhoto": oem_photo} if oem_photo else {}
        concept_analysis.add(conn, run, workflow_id, target_part.id, "visual",
                             {"visual": part_visual, "reviewContext": context, **reference})
    elif target := next((part.id for part in design.parts if part.kind == "tray"), None):
        part_visual = {**visual, "parts": [item for item in visual["parts"] if item["id"] == target],
                       "meshes": [item for item in visual["meshes"] if item["partId"] == target]}
        concept_analysis.add(conn, run, workflow_id, target, "visual", {"visual": part_visual})
    for part_id, kind, case in cases:
        concept_analysis.add(conn, run, workflow_id, part_id, kind, case)


def system_cases(conn, run, workflow_id, design, revision, draft_hash, *, required, reference):
    from ..integrations.concept_system import reference_cooling, select_cases
    from . import chat_attachments, module_workflow

    cases = []
    selected = set()
    parts_selected = set()
    gap = None
    imported = {row["part_id"] for row in conn.execute("SELECT part_id FROM concept_step_assets WHERE workflow_id=%s",
                                                        (workflow_id,)).fetchall()}
    for attachment in chat_attachments.files(conn, run["id"]):
        if attachment.mime != "application/json" or len(attachment.data) > 32_768:
            continue
        try:
            data = json.loads(attachment.data)
        except (ValueError, RecursionError):
            continue
        request = data.get("systemSimulation") if isinstance(data, dict) else None
        if request is None:
            continue
        if isinstance(request, dict) and isinstance(request.get("partId"), str) and request["partId"] in imported:
            gap = "Cụm pin có STEP OEM cần vị trí cell bên trong solid được xác nhận trước khi mô phỏng."
            continue
        if isinstance(request, dict) and isinstance(request.get("partId"), str) and request["partId"] in parts_selected:
            gap = "Chỉ dùng một bộ thông số mô phỏng cho mỗi cụm pin trong lượt."
            continue
        try:
            jobs, gaps = select_cases(module_workflow.fixtures(), design, revision, draft_hash, request,
                                      source_id="attachment:" + attachment.metadata()["sha256"])
        except (DesignError, ValueError) as error:
            gap = str(error)[:500]
            continue
        if gaps:
            gap = " · ".join(str(item.get("detail", item)) if isinstance(item, dict) else str(item) for item in gaps)[:500]
        for job in jobs:
            key = job["kind"], job["partId"]
            if key in selected or len(selected) >= 8:
                return [], "Vượt quá tám ca mô phỏng hoặc lặp một ca trên cùng cụm pin."
            selected.add(key)
            parts_selected.add(job["partId"])
            cases.append((job["partId"], job["kind"], job["manifest"]))
    if gap or (required and not selected):
        return [], gap or "Thiếu dữ liệu cell, tải hoặc làm mát để kiểm định hệ thống bằng Simscape/OpenFOAM."
    if required or not reference:
        return cases, None
    if not any(kind == "openfoam" for kind, _ in selected):
        try:
            baseline = reference_cooling(design, revision, draft_hash)
        except (DesignError, ValueError) as error:
            _stage(conn, run, "concept-reference-cooling", "insufficient", str(error)[:450])
        else:
            if baseline:
                cases.append((baseline["partId"], "openfoam", baseline["manifest"]))
    return cases, None


def measured_positions(conn, run):
    from ..concept_refinement import MeasuredPositions, PositionEvidence
    from .chat_attachments import files

    positions = []
    for item in files(conn, run["id"]):
        if item.mime != "application/json" or len(item.data) > 32_768:
            continue
        try:
            raw = json.loads(item.data)
            if not isinstance(raw, dict) or "cadCorrections" not in raw:
                continue
            parsed = MeasuredPositions.model_validate({"cadCorrections": raw["cadCorrections"]})
        except (ValueError, RecursionError):
            continue
        for position in parsed.cad_corrections:
            values = position.model_dump(by_alias=True)
            positions.append(PositionEvidence.model_validate({**values, "sourceName": item.name,
                                                              "sourceSha256": item.metadata()["sha256"]}))
    return positions


def correction_context(conn, run, workflow_id):
    from ..concept_refinement import Correction, eligible_parts
    from . import module_workflow

    row = conn.execute("SELECT * FROM module_workflows WHERE id=%s", (workflow_id,)).fetchone()
    design = module_workflow.workflow_design(project(run["project_id"]).repository, row, "")
    fixed = {item["partId"] for item in row["manifest"]["review"].get("oemStepAssets", [])}
    parts = [{"id": item.id, "label": item.label, "parentId": item.parent_id, "positionM": item.position}
             for item in eligible_parts(design, fixed).values()]
    can_refine = not conn.execute("SELECT 1 FROM concept_refinements WHERE run_id=%s", (run["id"],)).fetchone()
    return {"candidateParts": parts[:100] if can_refine else [], "correctionSchema": Correction.model_json_schema(by_alias=True),
            "measuredPositions": [item.model_dump(by_alias=True) for item in measured_positions(conn, run)] if can_refine else []}


def refine(conn, run, payload):
    from ..concept_refinement import Correction, apply_corrections
    from ..integrations import concept_step
    from ..storage import concept_step as step_storage
    from . import concept_analysis, module_workflow

    _ensure_pin(conn, run, payload["scope"])
    project_id = run["project_id"]
    from uuid import UUID

    row = module_workflow._cad_draft(conn, project_id, UUID(payload["fromWorkflow"]), payload["scope"]["revisionId"])
    manifest = row["manifest"]
    review = manifest["review"].copy()
    original = module_workflow.workflow_design(project(project_id).repository, row, "")
    assets = step_storage.assets_for(conn, row)
    try:
        corrections = [Correction.model_validate(item) for item in payload["corrections"]]
        design, checks, audit = apply_corrections(original, review["layout"], corrections, measured_positions(conn, run),
                                                 references=set(payload["references"]), fixed_part_ids=set(assets))
        if assets:
            step_checks = concept_step.geometry_checks(design, assets, review)
            baseline = {(item["id"], tuple(item.get("partIds", []))) for item in review["checks"] if item["status"] == "fail"}
            if any(item["status"] == "fail" and (item["id"], tuple(item.get("partIds", []))) not in baseline
                   for item in step_checks):
                raise DesignError("unsafe_cad_correction", "Bản sửa tạo giao lấn hoặc ảnh hưởng lắp đặt với STEP OEM.")
            checks.extend(step_checks)
        if not audit:
            raise DesignError("unsafe_cad_correction", "Đề xuất chưa tạo thay đổi kiểm chứng được.")
    except (DesignError, ValueError) as error:
        reason = str(error)[:400]
        concept_analysis.discard_waiting(conn, run, "Chưa xác minh bản CAD sau đối chiếu ảnh.")
        _stop(conn, run, "concept-refine", "insufficient", reason, workflowId=str(row["id"]))
        return
    review["checks"] = [item for item in review["checks"] if item["id"] not in {item["id"] for item in checks}] + checks
    review["refinement"] = {"previousWorkflowId": str(row["id"]), "previousDraftHash": row["draft_hash"], "changes": audit}
    revision, workflow_id = row["revision_id"], uuid4()
    new = module_workflow.pack_manifest(revision, design, review, manifest["components"], manifest["facts"], canonical=True)
    conn.execute("""INSERT INTO module_workflows(id,project_id,revision_id,proposed_by,requirements,manifest,
                    status,origin_run_id,draft_hash,refined_from) VALUES (%s,%s,%s,%s,%s,%s,'proposed',%s,%s,%s)""",
                 (workflow_id, project_id, revision, run["user_id"], Jsonb(row["requirements"]), Jsonb(new), run["id"],
                  new["inputSha256"], row["id"]))
    step_storage.clone(conn, row["id"], workflow_id)
    conn.execute("INSERT INTO concept_refinements VALUES (%s,%s,%s)", (run["id"], row["id"], workflow_id))
    conn.execute("UPDATE module_workflows SET status='superseded' WHERE id=%s", (row["id"],))
    concept_analysis.discard_waiting(conn, run, "Đã thay bằng bản CAD sau đối chiếu ảnh.")
    artifact = {"type": "module", "id": str(workflow_id), "revisionId": revision, "label": "Mở bản CAD sau đối chiếu ảnh"}
    _stage(conn, run, "concept-refine", "completed", "Đã sửa vị trí chi tiết theo ảnh và kiểm lại CAD", artifact=artifact)
    event(conn, run, "artifact", artifact)
    queue_checks(conn, run, workflow_id, revision, new["inputSha256"], design, review, focus=audit[0]["partId"])


def pde_cases(conn, run, workflow_id, design, revision, draft_hash):
    from . import chat_attachments

    imported = {row["part_id"] for row in conn.execute("SELECT part_id FROM concept_step_assets WHERE workflow_id=%s",
                                                        (workflow_id,)).fetchall()}
    definitions = {part.id: part for part in design.parts if part.cad and part.id not in imported}
    registered = set()
    cases = []
    for attachment in chat_attachments.files(conn, run["id"]):
        if attachment.mime != "application/json" or len(attachment.data) > 32_768:
            continue
        try:
            source = json.loads(attachment.data)
        except (ValueError, RecursionError):
            continue
        if not isinstance(source, dict) or "partAnalysis" not in source:
            continue
        entries = source["partAnalysis"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= 12:
            return [], "Yêu cầu MATLAB PDE phải có từ một đến 12 mục phân tích hợp lệ."
        from ..integrations.concept_pde import PdeRequest, compile_case

        source_id = "attachment:" + attachment.metadata()["sha256"]
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("partId"), str):
                return [], "Thiếu mã chi tiết cần phân tích bằng MATLAB PDE."
            part_id = entry["partId"]
            if part_id not in definitions or len(registered) >= 12:
                return [], f"{part_id}: Hình học chưa đủ dữ liệu hoặc ngoài phạm vi MATLAB PDE."
            request = {key: value for key, value in entry.items() if key != "partId"}
            for field in ("material", "load", "limits"):
                if isinstance(request.get(field), dict):
                    request[field] = {**request[field], "sourceId": source_id}
            try:
                validated = PdeRequest.model_validate(request)
                key = (part_id, validated.analysis)
                if key in registered:
                    return [], f"{part_id}: Có nhiều yêu cầu cho cùng phép phân tích MATLAB PDE."
                manifest = compile_case(definitions[part_id], revision, draft_hash, validated)
            except (ValueError, DesignError):
                return [], f"{part_id}: Thiếu đầu vào hoặc hình học ngoài phạm vi MATLAB PDE."
            registered.add(key)
            cases.append((part_id, validated.analysis, manifest))
    if not registered and re.search(r"\b(?:matlab pde|phan tu huu han|finite element)\b", folded(run["text"])):
        return [], "Chưa có dữ liệu vật liệu, tải hoặc điều kiện biên theo part để chạy MATLAB PDE."
    return cases, None
