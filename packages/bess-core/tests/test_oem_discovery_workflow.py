import json
from os import getenv
from uuid import UUID, uuid4

import pytest

from test_oem_pdf import _drawings


pytestmark = pytest.mark.skipif(not getenv("BESS_TEST_POSTGRES_DSN"), reason="External PostgreSQL QA DSN required")


@pytest.mark.parametrize("scenario", ["complete", "missing", "mixed_revision", "changed_project"])
def test_studio_discovers_oem_drawings_and_only_builds_from_current_verified_sources(monkeypatch, scenario):
    from fastapi.testclient import TestClient

    from bess_core.module_design import blank_module
    from bess_core.server import oem_discovery
    from bess_core.server.api import app
    from bess_core.server.auth import start_session
    from bess_core.server.database import connect, migrate
    from bess_core.server.engineering import project
    from bess_core.server.jobs import claim, process

    monkeypatch.delenv("BESS_POSTGRES_DSN_FILE", raising=False)
    monkeypatch.delenv("BESS_REDIS_URL_FILE", raising=False)
    monkeypatch.setenv("BESS_POSTGRES_DSN", getenv("BESS_TEST_POSTGRES_DSN"))
    migrate()
    with connect() as conn:
        user = conn.execute("INSERT INTO users(id,username) VALUES (%s,%s) RETURNING *",
                            (uuid4(), "oem-discovery-qa-" + uuid4().hex)).fetchone()
        session = start_session(conn, user)
    client = TestClient(app, headers={"Authorization": "Bearer " + session["token"]})

    def checked(response):
        assert response.status_code == 200, response.text
        return response.json()

    project_id = checked(client.post("/v1/projects", json={"title": "OEM Discovery QA"}))["id"]
    base = f"/v1/projects/{project_id}"
    revision = checked(client.get(base + "/module"))["revisionId"]
    drawings = list(_drawings())
    if scenario == "missing":
        drawings.clear()
    if scenario == "mixed_revision":
        cooling = drawings[-1]
        drawings[-1] = cooling._replace(data=cooling.data.replace(b"SAMPLE-A | R1", b"SAMPLE-A | R2"))
    sources = [{"url": f"https://oem.example/manuals/{pdf.name}", "sha256": pdf.metadata()["sha256"],
                "status": "downloaded", "kind": pdf.name.removesuffix(".pdf")} for pdf in drawings]
    if scenario == "missing":
        sources.append({"url": "https://oem.example/datasheet.pdf", "status": "reference",
                        "detail": "Chưa xác minh được bản vẽ OEM."})
    searches = []

    def discover(model, requested_revision, *, domains, source_urls, cancelled=None):
        searches.append((model, requested_revision))
        return oem_discovery.Discovery(drawings=drawings, sources=sources, warnings=[])

    monkeypatch.setattr(oem_discovery, "discover", discover)
    affinity = {key: str(uuid4()) for key in ("profile", "device")}
    submission = {
        "clientMessageId": str(uuid4()), "model": "gpt-6.1-sol", **affinity,
        "text": "Hãy tự tìm bản vẽ lắp, sơ đồ điện có PE và sơ đồ làm mát đúng mã OEM SAMPLE-A "
                "từ trang OEM https://oem.example/, rồi tự nhập và dựng BESS.",
    }
    run = checked(client.post(base + "/runs", json=submission))
    process(claim("graph"))
    process(claim("graph"))
    assert searches == [("SAMPLE-A", None)]
    assert checked(client.get(base + "/module"))["workflow"] is None
    repeated = checked(client.post(base + "/runs", json=submission))
    assert repeated["id"] == run["id"] and not repeated.get("attachments")
    history = checked(client.get(base + "/chat"))
    assert [(message["role"], message["attachments"]) for message in history["messages"]] == [("user", [])]
    assert checked(client.post("/v1/model/claim", json={**affinity, "device": str(uuid4())})) is None
    job = checked(client.post("/v1/model/claim", json=affinity))
    assert job["run_id"] == run["id"]
    payload = job["payload"]
    assert payload["purpose"] == "oem_mapping"
    assert payload["request"]["scope"]["revisionId"] == revision
    assert payload["request"]["discovery"]["sources"] == sources
    assert [(item["name"], item["sha256"]) for item in payload["request"]["files"]] == [
        (pdf.name, pdf.metadata()["sha256"]) for pdf in drawings
    ]
    assert payload["attachments"] == [pdf.wire() for pdf in drawings]

    if scenario == "changed_project":
        repository = project(UUID(project_id)).repository
        with connect() as conn, repository.path.in_transaction(conn, write=True) as technical:
            revision = repository.revise(technical, blank_module(project_id, "Edited while searching"),
                                         expected=revision, request_id=str(uuid4()), request_json="{}")

    found = [{"name": pdf.name, "kind": pdf.name.removesuffix(".pdf"), "model": "SAMPLE-A", "revision": "R1",
              "drawing": f"DWG-{index}"} for index, pdf in enumerate(drawings, 1)]
    checked(client.post(f"/v1/model/{run['id']}/{job['id']}", json={"lease": job["lease"], "action": "completed",
                        "text": json.dumps({"files": found})}))
    process(claim("graph"))
    result = checked(client.get(base + "/module"))
    assert result["revisionId"] == revision
    assert claim("graph") is None
    events = checked(client.get(base + "/events"))
    assert any(event["data"].get("codexReviewed") for event in events)
    if scenario != "complete":
        assert result["workflow"] is None
        assert not any(event["kind"] == "artifact" for event in events)
        assert events[-1]["kind"] == "failed"
        message = events[-1]["data"]["message"]
        assert {"missing": "thiếu bản vẽ lắp, sơ đồ điện và PE, sơ đồ làm mát",
                "mixed_revision": "revision phần cứng không đồng nhất",
                "changed_project": "Dự án hoặc bản nháp đã thay đổi"}[scenario] in message
        if scenario == "mixed_revision":
            drawings[-1] = _drawings()[-1]
            sources[-1]["sha256"] = drawings[-1].metadata()["sha256"]
            retried = checked(client.post(base + f"/runs/{run['id']}/retry", json={"model": "gpt-6.1-sol", **affinity}))
            assert retried["id"] != run["id"] and not retried.get("attachments")
            process(claim("graph"))
            process(claim("graph"))
            assert searches == [("SAMPLE-A", None), ("SAMPLE-A", None)]
            current = checked(client.post("/v1/model/claim", json=affinity))
            assert current["run_id"] == retried["id"]
            assert current["payload"]["attachments"] == [pdf.wire() for pdf in drawings]
            checked(client.post(base + f"/runs/{retried['id']}/stop"))
        return

    draft = result["workflow"]
    assert draft["isDraft"] and draft["status"] == "proposed"
    assert len(draft["snapshot"]["connections"]) == 6
    provenance = draft["review"]["oemBundle"]
    assert provenance["hardwareRevision"] == "R1"
    assert {doc["sha256"]: doc["url"] for doc in provenance["documents"].values()} == {
        entry["sha256"]: entry["url"] for entry in sources
    }
    assert not draft["conceptAnalysis"]
