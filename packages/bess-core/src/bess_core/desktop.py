from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import ssl
from threading import Event, Thread
from time import sleep
from urllib.parse import urlencode, urlsplit
from uuid import UUID, uuid4
from webbrowser import open_new_tab

import httpx

from .cad import read_asset
from .chatgpt import ChatGPT, ChatGPTError
from .chatgpt_storage import CredentialError, CredentialStore
from .models import DesignError
from .storage.c1_review import PARAMS as C1_METHODS
from .storage.design_workspace import PARAMS as WORKSPACE_METHODS
from .storage.solver_jobs import PARAMS as SOLVER_JOB_METHODS

ACCOUNT = {"get_chatgpt", "start_chatgpt", "sign_out_chatgpt", "select_chatgpt_account", "list_chatgpt_models"}


def server_url(value):
    try:
        parts = urlsplit(value.strip())
        if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
                or parts.path not in ("", "/") or parts.query or parts.fragment):
            raise ValueError
        _ = parts.port
        return parts._replace(netloc=parts.netloc.lower(), path="").geturl()
    except (AttributeError, ValueError):
        raise DesignError("invalid_server", "Nhập địa chỉ HTTPS của Studio nội bộ.") from None


def identifier(value):
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise DesignError("invalid_params", "Mã dự án hoặc lượt không hợp lệ.") from None


def api(client, url, path, data=None, token=None, *, timeout=18, method=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    try:
        with client.stream(method or ("GET" if data is None else "POST"), url + path,
                           content=data, headers=headers, timeout=timeout) as response:
            limit = 108 * 1024 * 1024 if response.is_success else 65536
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > limit:
                    break
                body.extend(chunk)
            else:
                if response.is_success:
                    return json.loads(body)
            try:
                error = json.loads(body) if not response.is_success else {}
            except ValueError:
                error = {}
            error = error if isinstance(error, dict) else {}
            raise DesignError(error.pop("code", "server_error"),
                              error.pop("message", "Máy chủ từ chối yêu cầu."), **error)
    except (httpx.RequestError, OSError, ValueError):
        raise DesignError("server_unavailable", "Không kết nối được máy chủ Studio. Kiểm tra địa chỉ, mạng và chứng chỉ.") from None


class Desktop:
    def __init__(self, directory, fixtures=None):
        self.directory = directory
        self.fixtures = fixtures
        from .integrations.powerstack_visual import linux_visual_available
        self.simscape_supported = fixtures is not None and os.name == "nt"
        self.linux_visual = linux_visual_available(fixtures)
        context = ssl.create_default_context()
        ca_file = directory / "studio-ca.pem"
        try:
            if ca_file.is_file():
                context.load_verify_locations(cafile=str(ca_file))
        except OSError:
            # An invalid Studio CA must not prevent access to the local workspace.
            self.http = None
        else:
            self.http = httpx.Client(verify=context, trust_env=False, follow_redirects=False,
                                     limits=httpx.Limits(keepalive_expiry=30))
        self.store = CredentialStore(directory / "studio")
        self.binding = self.store.load() if self.store.available() else {}
        self.user = self.binding.get("user")
        self.device = self.binding.get("device") or str(uuid4())
        self.chats = {}
        self.powerstack_renders = {}
        self.running = False
        if self.binding.get("token"):
            self.start_worker()

    def save(self, binding):
        binding = {**binding, "host": "bess-studio", "device": self.device}
        with self.store.lock():
            self.store.save(binding)
        self.binding = binding
        self.user = binding.get("user")

    def start_worker(self):
        if not self.running:
            self.running = True
            Thread(target=self.worker, daemon=True).start()
            if self.simscape_supported or self.linux_visual:
                Thread(target=self.module_worker, daemon=True).start()

    def info(self, *, check=False):
        projects = None
        if check and self.binding.get("token"):
            try:
                self.user = self.call("/v1/auth/session")
                projects = self.projects()
            except DesignError as exc:
                if exc.code == "unauthorized":
                    self.save({"serverUrl": self.binding["serverUrl"]})
                elif exc.code != "server_unavailable":
                    raise
        info = {"serverUrl": self.binding.get("serverUrl"), "user": self.user,
                "projectId": self.binding.get("projectId") if self.user else None}
        return info if projects is None else {**info, "projects": projects}

    def projects(self):
        projects = self.call("/v1/projects")
        current = self.binding.get("projectId")
        if current and not any(row["id"] == current for row in projects):
            self.save({**self.binding, "projectId": None})
        return projects

    def chat(self, binding=None):
        binding = self.binding if binding is None else binding
        if not binding.get("user"):
            if binding.get("serverUrl"):
                raise DesignError("unauthorized", "Hãy đăng nhập Studio để sử dụng tài khoản liên kết.")
            return None
        key = sha256(json.dumps([binding["serverUrl"], binding["user"]["id"]]).encode()).hexdigest()
        if key not in self.chats:
            self.chats[key] = ChatGPT(self.directory / "profiles" / key)
        return self.chats[key]

    def call(self, path, data=None, *, binding=None, timeout=18, method=None):
        binding = self.binding if binding is None else binding
        if not binding.get("token"):
            raise DesignError("unauthorized", "Hãy đăng nhập Studio.")
        return self.api(binding["serverUrl"], path, data, binding["token"], timeout=timeout, method=method)

    def api(self, url, path, data=None, token=None, *, timeout=18, method=None):
        if self.http is None:
            raise DesignError("server_unavailable", "Chứng chỉ Studio không hợp lệ. Kiểm tra tệp studio-ca.pem.")
        return api(self.http, url, path, data, token, timeout=timeout, method=method)

    def selection(self, params):
        model, effort = params.get("model"), params.get("effort")
        if params.get("useHostWorker") is True:
            return {"useHostWorker": True, "model": model, "effort": effort, "device": self.device}
        if not model:
            return {"device": self.device}
        chat = self.chat()
        profile = chat.active_profile() if chat else None
        if not profile:
            raise DesignError("unauthorized", "Hãy kết nối lại tài khoản ChatGPT.")
        if model == "gpt-6.1-sol" and not effort:
            effort = "xhigh"
        return {"model": model, "effort": effort, "profile": profile, "device": self.device}

    def host_runtime(self):
        if not self.binding.get("token"):
            return None
        return self.call("/v1/host-runtime?" + urlencode({"device": self.device}), timeout=8)

    def dispatch(self, method, params):
        if method in {"studio_local_workspaces", "studio_local_create_workspace", "studio_local_notes",
                      "studio_local_workspace_rpc"}:
            from .storage.local_projects import InputError, LocalProjects, text_field

            if self.binding.get("serverUrl"):
                raise DesignError("forbidden", "Hãy chuyển sang workspace cục bộ trước.")
            catalog = LocalProjects(self.directory / "local-workspaces", self.fixtures)
            try:
                if method == "studio_local_workspaces":
                    return catalog.list_projects()
                if method == "studio_local_create_workspace":
                    return catalog.create_project(text_field(params, "title", 200))
                project = catalog.require_project(text_field(params, "projectId", 36))
                if method == "studio_local_notes":
                    return catalog.notes(project["id"], text_field(params, "text", 4000) if "text" in params else None)
                command, body = params.get("method"), params.get("params", {})
                if not isinstance(command, str) or not isinstance(body, dict):
                    raise DesignError("invalid_params", "Thiếu lệnh hoặc tham số workspace.")
                return catalog.dispatch(project, command, body)
            except InputError as error:
                raise DesignError("invalid_workspace_request", str(error)) from error
        if method == "studio_connection":
            return self.info(check=True)
        if method == "studio_host_runtime":
            return self.host_runtime()
        if method in {"studio_connect", "studio_activate", "studio_reset_password"}:
            url = server_url(params.get("serverUrl"))
            path, key = {"studio_connect": ("login", "username"), "studio_activate": ("activate", "code"),
                         "studio_reset_password": ("reset", "code")}[method]
            result = self.api(url, "/v1/auth/" + path, {key: params.get(key), "password": params.get("password")})
            projects = self.api(url, "/v1/projects", token=result["token"])
            previous = self.binding
            project_id = previous.get("projectId") if url == previous.get("serverUrl") else None
            if project_id not in {p["id"] for p in projects}:
                project_id = projects[0]["id"] if projects else None
            self.save({**result, "serverUrl": url, "projectId": project_id})
            self.start_worker()
            return {**self.info(), "projects": projects}
        if method == "studio_sign_out":
            try:
                if self.binding.get("token"):
                    self.call("/v1/auth/logout", {})
            except DesignError as exc:
                if exc.code not in ("unauthorized", "server_unavailable"):
                    raise
            self.save({} if params.get("forgetServer") else {"serverUrl": self.binding.get("serverUrl")})
            return self.info()
        if method == "studio_change_password":
            self.call("/v1/auth/password", params)
            return self.info()
        if method == "studio_projects":
            return self.projects()
        if method == "studio_create_project":
            project = self.call("/v1/projects", params)
            self.save({**self.binding, "projectId": project["id"]})
            return {**self.info(), "project": project}
        if method in {"studio_admin_project_members", "studio_admin_remove_project_member"}:
            project = identifier(params.get("projectId"))
            if project != self.binding.get("projectId"):
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            path = f"/v1/projects/{project}/members"
            if method == "studio_admin_project_members":
                return self.call(path)
            return self.call(path + "/" + identifier(params.get("userId")), method="DELETE")
        if method == "studio_admin_users":
            return self.call("/v1/admin/users")
        if method == "studio_admin_invite":
            return self.call("/v1/admin/users", params)
        if method == "studio_admin_reset":
            return self.call("/v1/admin/users/" + identifier(params.get("userId")) + "/reset", {})
        if method == "studio_select_project":
            project_id = identifier(params.get("projectId"))
            projects = self.projects()
            if not any(row["id"] == project_id for row in projects):
                raise DesignError("forbidden", "Bạn không có quyền vào dự án.")
            self.save({**self.binding, "projectId": project_id})
            return {**self.info(), "projects": projects}

        if not self.binding.get("token"):
            raise DesignError("unauthorized", "Hãy đăng nhập Studio.")
        project = self.binding.get("projectId")
        if not project:
            raise DesignError("project_required", "Chọn một dự án Studio.")
        path = f"/v1/projects/{project}"
        if method in {"studio_create_electrical_sample", "studio_preview_sample_endpoint", "studio_apply_sample_endpoint"}:
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            endpoint = {"studio_create_electrical_sample": "", "studio_preview_sample_endpoint": "/preview",
                        "studio_apply_sample_endpoint": "/apply"}[method]
            return self.call(path + "/electrical-sample" + endpoint,
                             {key: value for key, value in params.items() if key != "projectId"})
        if method in {"studio_rename_project", "studio_chat", "studio_events", "studio_send", "studio_stop", "studio_retry"}:
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            params = {key: value for key, value in params.items() if key != "projectId"}
        if method == "studio_rename_project":
            return self.call(path + "/title", {"title": params.get("title")})
        if method == "studio_get_cooling":
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            return self.call(path + "/cooling/" + identifier(params.get("runId")))
        if method == "studio_export_module_step":
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            body = {"workflowId": identifier(params.get("workflowId")),
                    "expectedRevisionId": params.get("expectedRevisionId"), "packId": params.get("packId")}
            return self.call(path + "/engineering/export_module_step", body, timeout=120)
        if method in {"studio_render_powerstack", "studio_render_status"}:
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            workflow = identifier(params.get("workflowId"))
            pack = params.get("packId")
            revision = params.get("expectedRevisionId")
            if pack not in {"pack-1", "pack-2", "pack-3", "pack-4"} or not isinstance(revision, str) or len(revision) > 120:
                raise DesignError("invalid_params", "Chọn một pack trước khi chạy Blender hoặc FreeCAD.")
            key = (project, workflow, revision, pack)
            if method == "studio_render_status" or self.powerstack_renders.get(key, {}).get("status") == "running":
                return self.powerstack_renders.get(key, {"status": "idle"})
            if any(record["status"] == "running" for record in self.powerstack_renders.values()):
                raise DesignError("run_active", "Đang dựng một bản render khác trên máy này.")
            self.powerstack_renders[key] = {"status": "running"}
            Thread(target=self.render_powerstack, args=(key, dict(self.binding)), daemon=True).start()
            return self.powerstack_renders[key]
        if method in {"studio_get_module", "studio_change_module", "studio_get_module_controls", "studio_get_module_heat"}:
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            if method == "studio_get_module":
                workflow = params.get("workflowId")
                suffix = f"/{identifier(workflow)}" if workflow is not None else ""
                return self.call(path + "/module" + suffix)
            if method in {"studio_get_module_controls", "studio_get_module_heat"}:
                artifact = method.removeprefix("studio_get_module_")
                return self.call(path + "/module/" + identifier(params.get("workflowId")) + "/" + artifact)
            change = {key: params[key] for key in ("action", "expectedRevisionId", "workflowId", "requirements", "draftHash") if key in params}
            if change.get("action") == "run":
                if not self.simscape_supported and not (self.host_runtime() or {}).get("nativeSolvers"):
                    raise DesignError("runtime_missing", "Hãy mở Studio trên máy Windows có MATLAB để chạy ca module.")
                change["device"] = self.device
            return self.call(path + "/module", change)
        if method == "studio_chat":
            return self.call(path + "/chat" + ("?" + urlencode(params) if params else ""))
        if method == "studio_project_version":
            return self.call(path + "/version")
        if method == "studio_events":
            return self.call(path + "/events?" + urlencode(params))
        if method in {"studio_answer_clarification", "studio_export_concept", "studio_concept_catalog",
                      "studio_publish_component", "studio_concept_knowledge", "studio_component_geometry"}:
            if identifier(params.get("projectId")) != project:
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            if method == "studio_answer_clarification":
                run = identifier(params.get("runId"))
                return self.call(f"{path}/runs/{run}/clarification",
                                 {k: params[k] for k in ("questionId", "optionId", "value") if k in params})
            if method == "studio_export_concept":
                return self.call(path + "/concept-export", {k: v for k, v in params.items() if k != "projectId"}, timeout=120)
            if method == "studio_concept_knowledge":
                return self.call(path + "/concept-knowledge", {k: v for k, v in params.items() if k != "projectId"})
            if method in {"studio_publish_component", "studio_component_geometry"}:
                version = params.get("version")
                if not isinstance(version, str) or len(version) != 64 or any(c not in "0123456789abcdef" for c in version):
                    raise DesignError("invalid_params", "Phiên bản linh kiện không hợp lệ.")
                if method == "studio_component_geometry":
                    return self.call(f"{path}/catalog/{version}/geometry")
                return self.call(f"{path}/catalog/{version}/publish", {})
            return self.call(path + "/catalog?" + urlencode({"query": params.get("query", "")}))
        if method == "studio_send":
            return self.call(path + "/runs",
                             {key: params[key] for key in ("clientMessageId", "text", "attachments") if key in params}
                             | self.selection(params), timeout=60 if params.get("attachments") else 18)
        if method in {"studio_stop", "studio_retry"}:
            run = identifier(params.get("runId"))
            return self.call(f"{path}/runs/{run}/{method.removeprefix('studio_')}",
                             self.selection(params) if method == "studio_retry" else {})
        if method.startswith("studio_"):
            raise DesignError("unknown_method", "Lệnh Studio không được hỗ trợ.")
        return self.engineering(path, method, params)

    def engineering(self, path, method, params):
        if "projectId" in params and (method in {"get_revision", "get_cad"} or method in C1_METHODS or method in WORKSPACE_METHODS or method in SOLVER_JOB_METHODS):
            if identifier(params["projectId"]) != self.binding.get("projectId"):
                raise DesignError("project_changed", "Dự án đang mở đã thay đổi.")
            params = {key: value for key, value in params.items() if key != "projectId"}
        if method == "start_simulation" and params.get("solver") == "simscape":
            params = {**params, "device": self.device}
        if method == "import_step":
            asset = read_asset(Path(params["path"]), params["partId"])
            params = {k: v for k, v in params.items() if k != "path"} | {
                "name": asset.file_name, "bytes": b64encode(asset.step).decode("ascii")}
        target = params.get("path") if method == "export_cad_report" else None
        if target:
            params = {k: v for k, v in params.items() if k != "path"}
        result = self.call(f"{path}/engineering/{method}", params, timeout=120)
        if method in ("open_research_source", "open_knowledge_source"):
            if not open_new_tab(result["url"]):
                raise DesignError("browser_unavailable", "Không mở được trình duyệt mặc định.")
            return None
        if target:
            try:
                Path(target).write_bytes(b64decode(result["bytes"], validate=True))
            except (OSError, ValueError, KeyError):
                raise DesignError("report_write_failed", "Không ghi được hồ sơ vào đường dẫn đã chọn.") from None
            return target
        return result

    def worker(self):
        while True:
            binding = self.binding
            try:
                if binding.get("token"):
                    chat = self.chat(binding)
                    profile = chat.active_profile() if chat else None
                    claims = [{"device": self.device, "profile": None}]
                    if profile:
                        claims.insert(0, {"device": self.device, "profile": profile})
                    if profile and (job := self.call("/v1/model/claim", claims[0], binding=binding, timeout=8)):
                        self.complete_model(job, binding, chat)
                        continue
                    if self.simscape_supported:
                        job = next((job for claim in claims if
                                    (job := self.call("/v1/simscape/claim", claim, binding=binding, timeout=8))), None)
                        if job:
                            self.complete_simscape(job, binding)
                            continue
            except (ChatGPTError, DesignError, CredentialError):
                pass
            sleep(1)

    def complete_simscape(self, job, binding):
        from .integrations.simscape import execute

        path = f"/v1/simscape/{job['run_id']}/{job['id']}"
        invalid, done = Event(), Event()

        def send(action, **data):
            if self.binding.get("token") != binding["token"]:
                raise DesignError("unauthorized", "Phiên Studio đã đổi.")
            self.call(path, {"lease": job["lease"], "action": action, **data}, binding=binding, timeout=8)

        def heartbeat():
            while not done.wait(5):
                try:
                    send("heartbeat")
                except DesignError:
                    invalid.set()
                    return

        Thread(target=heartbeat, daemon=True).start()
        try:
            send("heartbeat")
            output = execute(self.fixtures, self.directory / "simscape-artifacts" / identifier(job["run_id"]),
                             cancelled=invalid.is_set)
            if not invalid.is_set():
                send("completed", **output)
        except (DesignError, OSError, ValueError, KeyError) as error:
            if not invalid.is_set():
                try:
                    message = str(error) if isinstance(error, DesignError) and error.code == "runtime_missing" else (
                        "MATLAB không hoàn tất ca Simscape. Kiểm tra bản cài và giấy phép.")
                    send("failed", error=message)
                except DesignError:
                    pass
        finally:
            done.set()

    def module_worker(self):
        while True:
            binding = self.binding
            if binding.get("token"):
                if self.simscape_supported:
                    try:
                        job = self.call("/v1/module/claim", {"device": self.device}, binding=binding, timeout=8)
                        if job:
                            self.complete_module(job, binding)
                            continue
                    except DesignError:
                        pass
                    try:
                        job = self.call("/v1/pack-runs/claim", {"device": self.device}, binding=binding, timeout=8)
                        if job:
                            from .integrations.powerstack_simscape import execute

                            self.complete_module(job, binding, endpoints="pack-runs", solver=execute)
                            continue
                    except DesignError:
                        pass
                try:
                    claim = {"device": self.device}
                    if not self.simscape_supported:
                        claim["visualOnly"] = True
                    job = self.call("/v1/concept-analysis/claim", claim, binding=binding, timeout=8)
                    if job:
                        self.complete_concept_analysis(job, binding)
                        continue
                except DesignError:
                    pass
            sleep(1)

    def complete_concept_analysis(self, job, binding):
        from .evidence_digest import canonical_digest

        path = f"/v1/concept-analysis/{identifier(job['runId'])}/{int(job['jobId'])}/update"
        invalid, done = Event(), Event()

        def send(status, **data):
            if invalid.is_set() or self.binding.get("token") != binding["token"]:
                raise DesignError("unauthorized", "Phiên Studio đã đổi.")
            self.call(path, {"lease": job["lease"], "status": status, **data}, binding=binding, timeout=18)

        def heartbeat():
            while not done.wait(5):
                try:
                    send("heartbeat")
                except DesignError:
                    invalid.set()
                    return

        Thread(target=heartbeat, daemon=True).start()
        try:
            send("heartbeat")
            manifest = job["manifest"]
            if (canonical_digest({k: v for k, v in manifest.items() if k != "inputSha256"}) != job["caseHash"]
                    or manifest["inputSha256"] != job["caseHash"]):
                raise DesignError("invalid_case", "Mã băm ca kiểm định không khớp.")
            if manifest["type"] == "visual":
                from .integrations.concept_visual import execute
            elif manifest["type"] == "simscape":
                from .integrations.concept_system import execute_simscape as execute
            elif manifest["type"] == "mujoco":
                from .integrations.concept_motion import execute
            elif manifest["type"] == "matlabControls":
                from .integrations.concept_controls import execute
            elif manifest["type"] == "matlabThermal":
                from .integrations.concept_thermal_reference import execute
            else:
                from .integrations.concept_pde import execute
            directory = self.directory / "concept-analysis" / identifier(job["id"]) / identifier(job["lease"])
            output = execute(self.fixtures, manifest["case"], directory, cancelled=invalid.is_set)
            result = ({key: output[key] for key in ("metrics", "checks", "preview", "artifactSha256") if key in output}
                       if manifest["type"] == "visual" else {"runtime": output["runtime"]})
            send("completed", result={**result, "inputSha256": job["caseHash"]})
        except (DesignError, OSError, ValueError, KeyError) as exc:
            if not invalid.is_set():
                try:
                    detail = str(exc)[:1000] if isinstance(exc, DesignError) else "Worker chưa hoàn tất công cụ đã đăng ký."
                    send("failed", error=detail)
                except DesignError:
                    pass
        finally:
            done.set()

    def complete_module(self, job, binding, *, endpoints="module", solver=None):
        from .integrations.simscape_module import execute

        job_id = identifier(job["id"])
        path = f"/v1/{endpoints}/{job_id}/update"
        invalid, done = Event(), Event()

        def send(status, **data):
            if self.binding.get("token") != binding["token"] or invalid.is_set():
                raise DesignError("unauthorized", "Phiên Studio đã đổi.")
            return self.call(path, {"lease": job["lease"], "status": status, **data}, binding=binding, timeout=8)

        def heartbeat():
            while not done.wait(5):
                try:
                    send("heartbeat")
                except DesignError:
                    invalid.set()
                    return

        Thread(target=heartbeat, daemon=True).start()
        try:
            send("heartbeat")
            manifest = job["manifest"]
            if manifest.get("inputSha256") != job["caseHash"]:
                raise DesignError("invalid_case", "Mã băm ca module không khớp.")
            artifact_dir = self.directory / "simscape-module" / job_id / identifier(job["lease"])
            output = (solver or execute)(self.fixtures, manifest, artifact_dir, cancelled=invalid.is_set)
            output.pop("artifactPath", None)
            send("completed", result=output)
        except (DesignError, OSError, ValueError, KeyError) as error:
            if not invalid.is_set():
                try:
                    message = str(error)[:1000] if isinstance(error, DesignError) else (
                        "Worker không hoàn tất ca module. Kiểm tra MATLAB và log chạy trên máy này.")
                    send("failed", error=message)
                except DesignError:
                    pass
        finally:
            done.set()

    def render_powerstack(self, key, binding):
        project, workflow, revision, pack = key
        base = f"/v1/projects/{project}"
        body = {"workflowId": workflow, "expectedRevisionId": revision, "packId": pack}
        try:
            from .integrations.powerstack_visual import execute

            design = self.call(base + f"/module/{workflow}", binding=binding, timeout=45)["workflow"]
            cad = self.call(base + "/engineering/get_cad", body, binding=binding, timeout=60)
            step = self.call(base + "/engineering/export_module_step", body, binding=binding, timeout=120)
            if self.binding.get("token") != binding.get("token") or cad["revisionId"] != revision or not design["draftHash"]:
                raise DesignError("workflow_conflict", "Bản nháp hoặc phiên Studio đã đổi.")
            parts = [{"id": part["id"], "label": part["label"], "kind": part["kind"], "parentId": part.get("parentId"),
                      "material": (part.get("cad") or {}).get("material")} for part in design["snapshot"]["parts"]
                     if part["id"] == pack or part["id"].startswith(pack + "-")]
            ids = {part["id"] for part in parts}
            manifest = {"schemaVersion": 1, "projectId": project, "workflowId": workflow, "revisionId": revision,
                        "draftHash": design["draftHash"], "packId": pack, "parts": parts,
                        "meshes": [mesh for mesh in cad["meshes"] if mesh["partId"] in ids]}
            location = self.directory / "powerstack-renders" / project / workflow / pack / str(uuid4())
            result = execute(self.fixtures, manifest, b64decode(step["content"], validate=True), location,
                             pack_id=pack, step_sha256=step["sha256"],
                             cancelled=lambda: self.binding.get("token") != binding.get("token"))
            preview = Path(result["previewPath"])
            image = b64encode(preview.read_bytes()).decode("ascii") if preview.stat().st_size <= 3_000_000 else None
            self.powerstack_renders[key] = {"status": "completed", "folder": str(preview.parent), "image": image,
                                            "sha256": result["sha256"]}
        except (DesignError, ImportError, OSError, ValueError, KeyError, TypeError) as failure:
            self.powerstack_renders[key] = {"status": "failed", "error": str(failure)[:600]}

    def complete_model(self, job, binding, chat):
        from time import monotonic

        from .agent_prompts import CAD_LAYOUT_OUTPUT_LIMIT, MODEL_OUTPUT_LIMIT
        from .integrations.chat_media import prepare_messages

        path = f"/v1/model/{job['run_id']}/{job['id']}"
        finished, invalid = Event(), Event()
        chunks = []
        last = monotonic()

        def send(action, text=None):
            if self.binding.get("token") != binding["token"] or invalid.is_set():
                raise ChatGPTError("session_changing", "Phiên Studio đã thay đổi.")
            self.call(path, {"lease": job["lease"], "action": action, "text": text}, binding=binding, timeout=8)

        def heartbeat():
            while not finished.wait(5):
                try:
                    send("heartbeat")
                except (DesignError, ChatGPTError):
                    invalid.set()
                    return

        def delta(value):
            nonlocal last
            if invalid.is_set():
                raise ChatGPTError("interrupted_response", "Luồng ChatGPT đã bị gián đoạn.")
            chunks.append(value)
            if monotonic() - last > 0.18 or len(chunks) > 64:
                send("delta", "".join(chunks))
                chunks.clear()
                last = monotonic()

        Thread(target=heartbeat, daemon=True).start()
        try:
            send("heartbeat")
            messages = prepare_messages(job["payload"], lambda label: send("media", label))
            if invalid.is_set():
                raise ChatGPTError("interrupted_response", "Lượt xử lý đã dừng.")
            limit = CAD_LAYOUT_OUTPUT_LIMIT if job["payload"].get("purpose") == "concept_layout" else MODEL_OUTPUT_LIMIT
            output = chat.respond_to_studio(messages, model=job["model"], effort=job["effort"],
                                            profile=job["profile"], on_delta=delta, output_limit=limit)
            if chunks:
                send("delta", "".join(chunks))
            send("completed", output)
        except (ChatGPTError, CredentialError, KeyError, TypeError, ValueError, OSError) as exc:
            try:
                message = (str(exc)[:1000] if isinstance(exc, (ChatGPTError, CredentialError)) else
                           "Không xử lý được dữ liệu gửi cho mô hình. Hãy kiểm tra tệp và thử lại.")
                send("failed", message)
            except (DesignError, ChatGPTError):
                pass
        except DesignError as exc:
            if exc.code == "invalid_attachment":
                try:
                    send("failed", str(exc)[:1000])
                except (DesignError, ChatGPTError):
                    pass
        finally:
            finished.set()
