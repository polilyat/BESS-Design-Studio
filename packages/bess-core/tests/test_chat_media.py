from base64 import b64encode
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4
from zipfile import ZipFile

import pytest

from bess_core.chat_links import links_in, read_link
from bess_core.chat_media import Attachment, AttachmentInput, decode_attachments
from bess_core.integrations.chat_media import _video, prepare_messages
from bess_core.models import DesignError


def item(name, data, mime=""):
    return {"name": name, "mime": mime, "dataBase64": b64encode(data).decode()}


def test_classifies_bytes_and_prepares_reference_context(monkeypatch):
    docx = BytesIO()
    with ZipFile(docx, "w") as archive:
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                         'wordprocessingml/2006/main"><w:p><w:t>Cỡ cell 21700</w:t></w:p></w:document>')
    monkeypatch.setattr("bess_core.integrations.chat_media.read_link", lambda _: ("Public excerpt", "Đã đọc"))
    png = b"\x89PNG\r\n\x1a\n"
    messages = [{"role": "user", "content": "So sánh các nguồn."}]
    statuses = []
    result = prepare_messages({"messages": messages, "attachments": [
        item("clipboard.png", png, "application/octet-stream"), item("cell.docx", docx.getvalue()),
        item("spec.pdf", b"%PDF-1.4"), item("points.csv", b"test,current\n1,0.5"),
    ], "links": ["https://example.com"]}, statuses.append)
    assert result[-2]["role"] == "developer"
    content = result[-1]["content"]
    assert content[0]["text"] == messages[0]["content"]
    assert any(part.get("image_url", "").startswith("data:image/png;base64,") for part in content)
    assert any(part.get("filename") == "spec.pdf" and part["type"] == "input_file" for part in content)
    assert any("Cỡ cell 21700" in part.get("text", "") for part in content)
    assert any("Public excerpt" in part.get("text", "") for part in content)
    assert len(statuses) == 6


def test_visual_review_sends_render_and_reference_to_model():
    png = b"\x89PNG\r\n\x1a\n"
    reference = item("reference.png", png + b"reference")
    cad_render = item("render.png", png + b"render")["dataBase64"]
    result = prepare_messages({"messages": [{"role": "user", "content": "Đối chiếu"}],
                               "attachments": [reference], "renderPreview": cad_render}, lambda _: None)
    images = [part["image_url"] for part in result[-1]["content"] if part["type"] == "input_image"]
    assert images == [f"data:image/png;base64,{data}" for data in (cad_render, reference["dataBase64"])]


@pytest.mark.parametrize("entry", [item("../private.pdf", b"%PDF-"), item("test.jpg", b"<html>"),
                                     item("unsafe.html", b"<html>"), item("test.txt", b"\x00")])
def test_rejects_unsafe_or_unsupported_files(entry):
    with pytest.raises(DesignError, match="hợp lệ|chưa hỗ trợ|không khớp"):
        decode_attachments([AttachmentInput(**entry)])


def test_links_block_private_dns_and_keep_user_text(monkeypatch):
    text = "Đọc https://example.com/spec?key=x. (https://docs.example.org/guide)"
    assert links_in(text) == ["https://example.com/spec?key=x", "https://docs.example.org/guide"]
    monkeypatch.setattr("bess_core.chat_links.socket.getaddrinfo",
                        lambda *_, **__: [(None, None, None, "", ("127.0.0.1", 443))])
    assert read_link("https://public.example/")[0] == ""
    assert read_link("https://public.example/")[1].startswith("Tên miền")
    assert read_link("https://user:password@public.example/")[0] == ""
    assert read_link("https://public.example:8443/")[0] == ""


def test_unavailable_video_decoder_reports_reference_without_claiming_frames(monkeypatch):
    monkeypatch.setattr("bess_core.integrations.chat_media.shutil.which", lambda _: None)
    statuses = []
    messages = prepare_messages({"messages": [{"role": "user", "content": "Xem video"}],
                                 "attachments": [item("source.mp4", b"\x00\x00\x00\x0cftypmp42")]},
                                statuses.append)
    assert "FFmpeg" in statuses[-1]
    assert all(part["type"] == "input_text" for part in messages[-1]["content"])


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg is optional on desktop")
def test_extracts_sampled_video_frames(tmp_path):
    video = Path(tmp_path) / "clip.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x90:r=8:d=2",
                    "-c:v", "mpeg4", str(video)], check=True, timeout=20)
    parts, status = _video(Attachment("clip.mp4", "video/mp4", video.read_bytes()))
    assert "4 khung hình" in status
    assert "âm thanh" in status
    assert sum(part["type"] == "input_image" for part in parts) == 4


@pytest.mark.skipif(not os.getenv("BESS_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL QA DSN required")
def test_private_attachment_persistence_and_claim(monkeypatch):
    from fastapi.testclient import TestClient
    from bess_core.server.api import app
    from bess_core.server.auth import bootstrap, start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.jobs import claim, process

    monkeypatch.setenv("BESS_POSTGRES_DSN", os.environ["BESS_TEST_POSTGRES_DSN"])
    monkeypatch.setenv("BESS_BOOTSTRAP", "chat-media-qa-only-bootstrap-secret")
    migrate()
    bootstrap()
    with connect() as conn:
        admin = conn.execute("SELECT * FROM users WHERE username='admin'").fetchone()
        token = start_session(conn, admin)["token"]
    headers = {"Authorization": "Bearer " + token}
    client = TestClient(app, headers=headers)
    project = client.post("/v1/projects", json={"title": "Chat media QA " + uuid4().hex[:8], "kind": "design"})
    assert project.status_code == 200, project.text
    prefix = f"/v1/projects/{project.json()['id']}"
    affinity = {"profile": str(uuid4()), "device": str(uuid4())}
    attachment = item("spec.txt", b"cell notes")
    draft = {"clientMessageId": str(uuid4()), "model": "gpt-6.1-sol", "attachments": [attachment], **affinity}
    response = client.post(prefix + "/runs", json=draft)
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["text"] == ""
    assert client.post(prefix + "/runs", json=draft).json()["id"] == run["id"]
    assert client.post(prefix + "/runs", json={**draft, "attachments": [item("spec.txt", b"changed")]}).status_code == 409
    history = client.get(prefix + "/chat").json()
    assert history["messages"][0]["attachments"] == run["attachments"]
    assert "dataBase64" not in str(history)
    new_account = client.post("/v1/admin/users", json={"username": "qa-media-" + uuid4().hex}).json()
    password = "qa-password-" + uuid4().hex
    activated = client.post("/v1/auth/activate", json={"code": new_account["code"], "password": password})
    assert activated.status_code == 200, activated.text
    outsider = TestClient(app, headers={"Authorization": "Bearer " + activated.json()["token"]})
    assert outsider.get(prefix + "/chat").status_code == 403
    process(claim("graph"))
    assert outsider.post("/v1/model/claim", json=affinity).json() is None
    assert client.post("/v1/model/claim", json={**affinity, "device": str(uuid4())}).json() is None
    job = client.post("/v1/model/claim", json=affinity).json()
    assert job["run_id"] == run["id"]
    assert job["payload"]["attachments"] == [{**attachment, "mime": "text/plain"}]
    path = f"/v1/model/{run['id']}/{job['id']}"
    assert client.post(path, json={"lease": job["lease"], "action": "media", "text": "Đã đọc tệp"}).status_code == 200
    assert any(event["data"].get("stage") == "media" for event in client.get(prefix + "/events").json())
    assert client.post(path, json={"lease": job["lease"], "action": "completed", "text": "Chat media QA."}).status_code == 200
    process(claim("graph"))
    assert client.get(prefix + "/chat").json()["messages"][-1]["text"] == "Chat media QA."
    without_model = client.post(prefix + "/runs", json={"clientMessageId": str(uuid4()), "attachments": [attachment]})
    assert without_model.status_code == 200, without_model.text
    process(claim("graph"))
    assert "Kết nối ChatGPT" in client.get(prefix + "/chat").json()["messages"][-1]["text"]
