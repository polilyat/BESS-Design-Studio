import json
import logging
from functools import cached_property
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from webbrowser import open_new_tab

from pydantic import Field, TypeAdapter, ValidationError

from .cad import Cad, EngineeringCad, ExportCad, ImportStep, LoadStepFixture, ReadCad, RemoveStep
from .chatgpt import ChatGPT, ChatGPTError
from .knowledge import KnowledgeGraph, source_url
from .mechanical import Mechanical
from .models import ApplyParams, DesignError, Fixture, Identifier, Model, PreviewParams, Request, Standard
from .research import Research
from .repository import Repository
from .simulations import Simulations, StartSimulation
from .site_rules import SiteRules
from .storage.c1_review import C1Review, PARAMS as C1_METHODS
from .storage.design_workspace import DesignWorkspace, PARAMS as WORKSPACE_METHODS
from .storage.solver_jobs import PARAMS as SOLVER_JOB_METHODS


PREVIEW_PARAMS = TypeAdapter(PreviewParams)


class OpenResearchSource(Model):
    dossier_id: Identifier
    source_id: Identifier


class ChatGPTAccount(Model):
    account_id: Identifier


class StartChatGPT(Model):
    account_id: Identifier | None = None
    new_account: bool = False


class SignOutChatGPT(Model):
    account_id: Identifier | None = None


class Revision(Model):
    revision_id: Identifier


class SimulationResult(Model):
    run_id: Identifier


class KnowledgeNode(Model):
    node_id: Annotated[str, Field(min_length=1, max_length=500)]


class Rpc:
    def __init__(self, db, fixtures: Path, *, server: bool = False, desktop=None,
                 module_seed: Fixture | None = None) -> None:
        self.server = server
        self.desktop = desktop
        self.database = db
        self.fixtures = fixtures
        self.module_seed = module_seed
        self._legacy_loaded = False
        if not server:
            db.parent.mkdir(parents=True, exist_ok=True)
        self.local_chat = None if server else ChatGPT(db.resolve().parent)
        if desktop is None:
            self._load_legacy_study()

    @cached_property
    def c1_review(self):
        return C1Review(self.database)

    @cached_property
    def design_workspace(self):
        return DesignWorkspace(self.database, project_id=getattr(self.database, "project_id", None),
                               project_name=self.module_seed.title if self.module_seed else None, fixtures=self.fixtures)

    def _load_legacy_study(self):
        if self._legacy_loaded:
            return
        db, fixtures, module_seed = self.database, self.fixtures, self.module_seed
        fixture = module_seed or Fixture.model_validate_json((fixtures / "40hc.json").read_bytes())
        standards = TypeAdapter(list[Standard]).validate_json((fixtures / "standards.json").read_bytes())
        self.standards = [standard.model_dump(by_alias=True) for standard in standards]
        self.research = Research(db, self.standards, chat=self.local_chat, recover=not self.server)
        self.site_rules = SiteRules(db)
        self.repository = Repository(db, fixture, self.site_rules)
        self.mechanical = Mechanical(fixtures / ("module-mechanical.json" if module_seed else "40hc-mechanical.json"))
        self.cad = Cad(db, fixtures, self.mechanical)
        self.simulations = Simulations(db, fixtures)
        self._legacy_loaded = True

    def knowledge(self, snapshot=None):
        snapshot = snapshot or self.repository.get_study()
        dossiers = self.research.list()
        selected = (snapshot.site_rule_context or {}).get("dossierId")
        if selected and not any(item["id"] == selected for item in dossiers):
            dossiers.append(self.research.get({"dossierId": selected}))
        return KnowledgeGraph(self.fixtures / "knowledge.json").project(
            snapshot, self.standards, dossiers, self.simulations.list_results(),
            {row.kind: row.model_dump() for row in self.mechanical.fixture.bom})

    def dispatch(self, request: Request) -> object:
        if self.desktop:
            from .desktop import ACCOUNT

            if request.method.startswith("studio_"):
                return self.desktop.dispatch(request.method, request.params)
            if request.method not in ACCOUNT and self.desktop.binding.get("serverUrl"):
                return self.desktop.dispatch(request.method, request.params)
        if request.method in C1_METHODS:
            return self.c1_review.dispatch(request.method, request.params)
        if request.method in WORKSPACE_METHODS or request.method in SOLVER_JOB_METHODS:
            return self.design_workspace.dispatch(request.method, request.params)
        if self.desktop and request.method not in ACCOUNT:
            try:
                self._load_legacy_study()
            except FileNotFoundError as exc:
                raise DesignError("missing_study_fixture", "Thiếu bộ dữ liệu cho phương thức kỹ thuật này.",
                                  filename=Path(exc.filename).name) from exc
        match request.method:
            case ("get_study" | "get_knowledge" | "get_standards" | "get_simulations" | "get_research" | "get_site_rule_context" |
                  "get_chatgpt" | "list_chatgpt_models") if request.params:
                raise DesignError("invalid_params", "Phương thức không nhận tham số.")
            case "get_study":
                return self.repository.get_study().model_dump(by_alias=True)
            case "get_knowledge":
                return self.knowledge()
            case "get_knowledge_document":
                node_id = KnowledgeNode.model_validate(request.params).node_id
                doc = next((row for row in KnowledgeGraph(self.fixtures / "knowledge.json").catalog["documents"]
                            if node_id == "document:" + row["id"] and row.get("path")), None)
                if not doc:
                    raise DesignError("unknown_document", "Không tìm thấy tài liệu cục bộ.")
                with (self.fixtures.parent / doc["path"]).open(encoding="utf-8") as file:
                    content = file.read(24001)
                return {"text": content[:24000], "truncated": len(content) > 24000}
            case "open_knowledge_source":
                params = KnowledgeNode.model_validate(request.params)
                return self.open_source(*source_url(self.knowledge(), params.node_id))
            case "get_revision":
                return self.repository.get_revision(Revision.model_validate(request.params).revision_id).model_dump(by_alias=True)
            case "get_engineering":
                return self.cad.engineering(self.repository.get_study(), EngineeringCad.model_validate(request.params))
            case "get_cad":
                return self.cad.get(self.repository.get_study(), ReadCad.model_validate(request.params))
            case "import_step":
                return self.cad.change(self.repository.get_study(), ImportStep.model_validate(request.params))
            case "load_step_fixture":
                return self.cad.change(self.repository.get_study(), LoadStepFixture.model_validate(request.params))
            case "remove_step":
                return self.cad.change(self.repository.get_study(), RemoveStep.model_validate(request.params))
            case "export_cad_report":
                return self.cad.export(self.repository.get_study(), ExportCad.model_validate(request.params))
            case "get_site_rule_context":
                return self.repository.get_study().site_rule_context
            case "set_site_rule_dossier":
                self.site_rules.set_dossier(request.params)
                return self.repository.get_study().site_rule_context
            case "set_site_rule_enabled":
                self.site_rules.set_enabled(request.params)
                return self.repository.get_study().site_rule_context
            case "record_site_rule_packet":
                self.site_rules.record_packet(request.params, self.repository.get_study())
                return self.repository.get_study().site_rule_context
            case "get_standards":
                return self.standards
            case "get_research":
                return self.research.list()
            case "start_research":
                return self.research.start(request.params)
            case "get_research_activity":
                return self.research.activity(request.params)
            case "send_research_message":
                return self.research.follow_up(request.params)
            case "review_research":
                return self.research.review(request.params)
            case "apply_research":
                return self.research.apply(request.params)
            case "open_research_source":
                params = OpenResearchSource.model_validate(request.params)
                dossier = self.research.get({"dossierId": params.dossier_id})
                source = next((item for item in dossier["sources"] if item["id"] == params.source_id), None)
                if source is None:
                    raise DesignError("unknown_source", "Không tìm thấy nguồn trong hồ sơ.")
                return self.open_source(source["url"], source.get("page"))
            case "get_chatgpt":
                return self.chat.status()
            case "start_chatgpt":
                params = StartChatGPT.model_validate(request.params)
                return self.chat.start(account_id=params.account_id, new_account=params.new_account)
            case "sign_out_chatgpt":
                return self.chat.sign_out(SignOutChatGPT.model_validate(request.params).account_id)
            case "select_chatgpt_account":
                return self.chat.select_account(ChatGPTAccount.model_validate(request.params).account_id)
            case "list_chatgpt_models":
                return self.chat.list_models()
            case "get_simulations":
                return self.simulations.status()
            case "get_simulation_result":
                return self.simulations.get_result(SimulationResult.model_validate(request.params).run_id)
            case "start_simulation":
                params = StartSimulation.model_validate(request.params)
                return self.simulations.start(params.solver, self.repository.get_study().revision_id)
            case "preview_route":
                params = PREVIEW_PARAMS.validate_python(request.params)
                return self.repository.preview(params).model_dump(by_alias=True)
            case "apply_design_change":
                params = ApplyParams.model_validate(request.params)
                revision_id, study = self.repository.apply(params)
                return {"appliedRevisionId": revision_id, "study": study.model_dump(by_alias=True)}
            case _:
                raise DesignError("unknown_method", "Phương thức không được hỗ trợ.")

    def respond(self, line: str) -> dict:
        request_id = None
        try:
            data = json.loads(line)
            if isinstance(data, dict) and type(data.get("id")) in (str, int):
                request_id = data["id"]
            request = Request.model_validate(data)
            return {"id": request.id, "result": self.dispatch(request)}
        except json.JSONDecodeError:
            error = {"code": "invalid_json", "message": "Yêu cầu phải là một dòng JSON hợp lệ."}
        except ValidationError as failure:
            error = {"code": "invalid_params", "message": "Dữ liệu yêu cầu không hợp lệ.",
                     "fields": [{"path": err["loc"], "message": err["msg"]} for err in failure.errors()]}
        except DesignError as failure:
            error = {"code": failure.code, "message": str(failure), **failure.details}
        except ChatGPTError as failure:
            error = {"code": failure.code, "message": str(failure)}
        except Exception:
            logging.exception("Sidecar request failed")
            error = {"code": "internal_error", "message": "Không thể hoàn thành yêu cầu."}
        return {"id": request_id, "error": error}

    @property
    def chat(self):
        return (self.desktop.chat() if self.desktop else None) or self.local_chat

    def open_source(self, url, page):
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise DesignError("invalid_source_url", "Nguồn cần có địa chỉ HTTPS hợp lệ.")
        if type(page) is int and page > 0 and parsed.path.lower().endswith(".pdf") and not parsed.fragment:
            url = parsed._replace(fragment=f"page={page}").geturl()
        if self.server:
            return {"url": url}
        if not open_new_tab(url):
            raise DesignError("browser_unavailable", "Không mở được trình duyệt mặc định.")
        return None
