"""Serve the built desktop workspace and its project-scoped local engineering store."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from pydantic import ValidationError

from ..models import DesignError
from ..storage.local_projects import InputError, LocalProjects, text_field


class WorkspaceServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, assets: Path, projects: LocalProjects):
        self.assets = assets.resolve()
        if not (self.assets / "index.html").is_file():
            raise ValueError(f"Hãy build ứng dụng desktop trước khi mở {self.assets}")
        self.projects = projects
        super().__init__(("127.0.0.1", port), WorkspaceHandler)


class WorkspaceHandler(BaseHTTPRequestHandler):
    server: WorkspaceServer

    def reply(self, status, data):
        payload = json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def check_origin(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host", "").lower() not in hosts:
            raise InputError(403, "Workspace cục bộ chỉ nhận địa chỉ loopback.")
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{host}" for host in hosts}:
            raise InputError(403, "Nguồn yêu cầu khác với workspace cục bộ.")

    def json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise InputError(415, "Yêu cầu cần nội dung JSON.")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise InputError(411, "Thiếu độ dài nội dung.") from None
        if not 0 < length <= 8 * 1024 * 1024:
            raise InputError(413, "Nội dung ngoài kích thước cho phép.")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, ValueError):
            raise InputError(400, "Nội dung JSON chưa hợp lệ.") from None
        if not isinstance(body, dict):
            raise InputError(422, "Nội dung phải là đối tượng JSON.")
        return body

    def api(self, path):
        store = self.server.projects
        post = self.command == "POST"
        if path == "/api/workspaces":
            if post:
                return self.reply(201, store.create_project(text_field(self.json_body(), "title", 200)))
            return self.reply(200, store.list_projects())
        match = re.fullmatch(r"/api/workspaces/([^/]+)/(notes|rpc)", path)
        if not match:
            raise InputError(404, "Không tìm thấy đường dẫn.")
        project = store.require_project(match[1])
        if match[2] == "notes":
            text = text_field(self.json_body(), "text", 4000) if post else None
            return self.reply(201 if post else 200, store.notes(project["id"], text))
        if not post:
            raise InputError(405, "RPC cần dùng POST.")
        body = self.json_body()
        method, params = body.get("method"), body.get("params", {})
        if not isinstance(method, str) or not isinstance(params, dict):
            raise InputError(422, "Thiếu tên lệnh hoặc tham số workspace.")
        return self.reply(200, store.dispatch(project, method, params))

    def static_file(self, path):
        rel = unquote(path).lstrip("/") or "index.html"
        folder = self.server.assets
        file = (folder / rel).resolve()
        if not file.is_relative_to(folder) or not file.is_file():
            raise InputError(404, "Không tìm thấy tài nguyên.")
        data = file.read_bytes()
        if file == folder / "index.html":
            data = data.replace(b"</head>", b'<meta name="bess-workspace" content="local"></head>', 1)
        self.send_response(200)
        mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-cache" if file.name == "index.html" else "private, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        try:
            self.check_origin()
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                self.api(path)
            elif self.command == "GET":
                self.static_file(path)
            else:
                raise InputError(404, "Không tìm thấy đường dẫn.")
        except InputError as error:
            self.reply(error.status, {"detail": str(error)})
        except ValidationError as error:
            issue = error.errors(include_input=False, include_url=False)[0]
            self.reply(422, {"detail": f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}"})
        except DesignError as error:
            status = 409 if "conflict" in error.code else 403 if error.code in {"permission_denied","forbidden"} else 422
            self.reply(status, {"detail": str(error), "code": error.code, **error.details})
        except (ConnectionResetError, BrokenPipeError):
            return
        except Exception:
            logging.exception("Workspace request failed")
            self.reply(500, {"detail": "Không thể xử lý yêu cầu workspace."})

    do_GET = handle_request
    do_POST = handle_request


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path, required=True, help="Built apps/desktop/dist folder")
    cli.add_argument("--data", type=Path, required=True, help="Private directory for local project history")
    cli.add_argument("--port", type=int, default=43183)
    cli.add_argument("--fixtures", type=Path, help="Registered fixtures distributed with this build")
    args = cli.parse_args(argv)
    with WorkspaceServer(args.port, args.assets, LocalProjects(args.data, args.fixtures)) as server:
        print(f"BESS Design Studio http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
