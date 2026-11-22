import json
import re
from typing import Literal, TypedDict
from unicodedata import normalize

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from .cooling_intent import cooling_command
from .database import dsn


class Tool(BaseModel):
    name: Literal["revision", "research", "pybamm", "openfoam", "knowledge", "simscape", "module", "module_heat", "module_cooling"]
    administrative_area: str | None = None
    facility_type: str | None = None
    country: str | None = None
    command: str | None = None


class ResearchScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    country: str | None = Field(max_length=160)
    administrative_area: str | None = Field(max_length=160)
    facility_type: str | None = Field(max_length=160)


RESEARCH_TOPICS = re.compile(r"\b(?:quy chuan|tieu chuan|pccc|phong chay|regulations?|standards?|fire codes?|jurisdiction)\b")
RESEARCH_INTENT = re.compile(r"\b(?:tra cuu|tim|doi chieu|ap dung|can tuan thu|look up|research|find|apply|applicable)\b")
RESEARCH_CLARIFICATION = (
    "Hãy cho biết quốc gia áp dụng, tỉnh hoặc thành phố và loại công trình để tra nguồn. "
    "Bạn có thể dùng /research tỉnh hoặc thành phố | loại công trình | quốc gia."
)


def explicitly_mentions(text, value):
    return bool(value and re.search(r"(?<!\w)" + re.escape(folded(value)) + r"(?!\w)", folded(text)))


def research_scope(question, answer):
    values = ResearchScope.model_validate_json(answer).model_dump()
    if not all(explicitly_mentions(question, value) for value in values.values()):
        return None
    if folded(values["country"]) == folded(values["administrative_area"]):
        return None
    return Tool(name="research", **values).model_dump(exclude_none=True)


class State(TypedDict, total=False):
    project_kind: str
    design_request: bool
    harness_request: bool
    rack_request: bool
    powerstack_request: bool
    powerstack_pending: bool
    powerstack_draft: bool
    concept_request: bool
    research_request: bool
    has_design_brief: bool
    has_concept: bool
    powerstack_context: dict
    harness_context: dict
    has_reference: bool
    phase: str
    question: str
    model: str | None
    history: list[dict]
    tool: dict | None
    clarification: str | None
    context: dict
    model_text: str | None
    output: str | None
    prompt: list[dict]


def folded(text):
    return "".join(c for c in normalize("NFD", text.casefold().replace("đ", "d"))
                   if not 0x300 <= ord(c) <= 0x36f)


READ_ONLY_REVIEW = re.compile(
    r"^\s*(?:(?:hay|vui long|please)\s+)?"
    r"(?:(?:giai doan|buoc|stage|step)\s+\d+\s*[,.:–-]?\s*)?"
    r"(?:chi\s+(?:doc|phan tich|kiem[\w ]{0,10}|doi chieu|review|read|analy[sz]e|compare)\b"
    r"|(?:only|just)\s+(?:read|review|analy[sz]e|compare)\b)"
)


def route(state: State):
    question = state["question"]
    from ..chat_links import strip_links

    text = folded(strip_links(question))
    command = text.lstrip().partition(" ")[0]
    from .rack_harness import matches as rack_matches, matches_powerstack
    from .harness import matches
    from .design_agent import DESIGN_REQUEST, SIMSCAPE_PACK, TOPOLOGY

    if READ_ONLY_REVIEW.search(text):
        return {}

    if command == "/research":
        fields = [item.strip() for item in question.lstrip().split(maxsplit=1)[-1].split("|")]
        if len(fields) == 3 and all(0 < len(value) <= 160 for value in fields):
            area, facility, country = fields
            return {"tool": Tool(name="research", administrative_area=area, facility_type=facility, country=country).model_dump(exclude_none=True)}
        return {"clarification": RESEARCH_CLARIFICATION}
    if state.get("project_kind") == "design":
        from .concept_workflow import exact_system_model

        if exact_system_model(text):
            return {"concept_request": True}
    asks_for_site_sources = RESEARCH_TOPICS.search(text) and (RESEARCH_INTENT.search(text) or not DESIGN_REQUEST.search(text))
    if asks_for_site_sources:
        return {"research_request": True} if state.get("model") else {"clarification": RESEARCH_CLARIFICATION}

    if state.get("project_kind") == "design":
        if matches_powerstack(folded(question)) or (
            state.get("powerstack_pending") and re.match(r"^(?:dung|chon|xac nhan|dong y|chay|chi|nghien cuu|oem)\b", text.strip())
        ) or (
            state.get("powerstack_draft") and re.match(r"^(?:hay\s+)?(?:chay|mo phong|run)\b", text.strip())
            and re.search(r"\b(?:64s1p|bath|tung pack|cold plate)\b", text)
        ):
            return {"powerstack_request": True}
        from .concept_workflow import matches as concept_matches

        if concept_matches(text, state.get("has_concept", False)):
            return {"concept_request": True}
        if rack_matches(text):
            return {"rack_request": True}
    if matches(text, model_design=state.get("project_kind") == "design" and bool(state.get("model"))):
        return {"harness_request": True}
    if state.get("has_reference") and not command.startswith("/") and not re.search(
        r"\b(?:thiet ke|dung|tao|design|build|doi sang|cap nhat)\s+(?:module|pack|rack|bess|cell|he thong|lai)\b",
        text,
    ):
        return {}
    if state.get("project_kind") == "design":
        first_step = re.split(r"\b(?:roi|sau do|then)\s+", text, maxsplit=1)[0]
        if SIMSCAPE_PACK.search(first_step):
            return {"design_request": True}
    if state.get("project_kind") in {"design", "module"} and (cooling := cooling_command(text)):
        return {"tool": Tool(name="module_cooling", command=cooling).model_dump(exclude_none=True)}
    if state.get("project_kind") == "design" and command == "/kiem-nhiet":
        return {"tool": Tool(name="module_heat").model_dump()}
    if (command in {"/knowledge", "/graph"}
            or any(phrase in text for phrase in ("do thi tri thuc", "knowledge graph", "trong thu vien",
                                                 "thuoc tinh linh kien", "vat lieu cua", "tai lieu da luu"))):
        return {"tool": Tool(name="knowledge").model_dump()}
    if command == "/module":
        return {"tool": Tool(name="module").model_dump()}
    if command in {"/pybamm", "/openfoam", "/simscape"}:
        return {"tool": Tool(name=command[1:]).model_dump()}
    if state.get("project_kind") == "design" and (
        (DESIGN_REQUEST.search(text) and (TOPOLOGY.search(text) or re.search(r"\b(?:module|pack|cells?|pin)\b", text)))
        or (state.get("has_design_brief") and (TOPOLOGY.search(text) or re.search(
            r"\b(?:soc|cell|dung luong|thoi luong|dong xa|\d+(?:[.,]\d+)?\s*(?:mm|cm|amp|amperes?|seconds?|°c))\b", text)))
        or (not state.get("model") and re.search(r"\b(?:opencascade|kiem cad)\b", text))
    ):
        return {"design_request": True}
    if any(x in text for x in ("revision", "/study", "tuyen cap", "ban thiet ke", "ban ve", "va cham", "bom")):
        return {"tool": Tool(name="revision").model_dump()}
    return {}


def reply(state: State):
    if state.get("design_request"):
        return {}
    if state.get("model_text"):
        return {"output": state["model_text"]}
    if state.get("clarification"):
        return {"output": state["clarification"]}
    if state.get("tool") and not state.get("context"):
        return {}
    context = state.get("context", {})
    if not state.get("model"):
        if state.get("has_reference"):
            return {"output": "Kết nối ChatGPT và chọn mô hình để đọc ảnh, tệp hoặc liên kết đã gửi. "
                              "Bạn có thể thử lại bằng cách gửi một yêu cầu mới."}
        return {"output": context.get("description") or
                "Kết nối ChatGPT và chọn mô hình để tiếp tục cuộc hội thoại. Studio vẫn có thể tra nguồn, đọc revision và chạy ca mô phỏng mẫu."}
    messages = [{"role": item["role"], "content": item["text"]} for item in state.get("history", [])]
    if context:
        messages.append({"role": "user", "content": "Studio reference data for the next question:\n"
                         + json.dumps(context, ensure_ascii=False)[:18_000]})
    messages.append({"role": "user", "content": state["question"]})
    return {"prompt": messages}


def execute(run, phase, fields):
    from langgraph.checkpoint.postgres import PostgresSaver
    from .harness import planner, reviewer
    from .powerstack_workflow import research_prompt

    with PostgresSaver.from_conn_string(dsn()) as saver:
        workflow = StateGraph(State)
        workflow.add_node("route", route)
        workflow.add_node("reply", reply)
        workflow.add_node("planner", planner)
        workflow.add_node("reviewer", reviewer)
        workflow.add_node("powerstack_research", research_prompt)
        workflow.add_conditional_edges(START, lambda state: {
            "start": "route", "harness_plan": "planner", "harness_review": "reviewer",
            "powerstack_research": "powerstack_research",
        }.get(state["phase"], "reply"))
        workflow.add_conditional_edges("route", lambda state: END if any(state.get(key) for key in
            ("harness_request", "rack_request", "powerstack_request", "concept_request", "research_request")) else "reply")
        workflow.add_edge("reply", END)
        workflow.add_edge("planner", END)
        workflow.add_edge("reviewer", END)
        workflow.add_edge("powerstack_research", END)
        app = workflow.compile(checkpointer=saver)
        config = {"configurable": {"thread_id": f'{run["project_id"]}:{run["id"]}'}}
        current = app.get_state(config)
        if current.values.get("phase") == phase and not current.next:
            return current.values
        return app.invoke({"phase": phase, **fields}, config)
