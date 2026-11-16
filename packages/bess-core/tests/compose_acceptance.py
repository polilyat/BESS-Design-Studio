"""Smoke test the actual HTTPS/PostgreSQL/Redis/solver Compose stack."""
import argparse
import json
import os
from pathlib import Path
import ssl
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


def main():
    from bess_core.desktop import Desktop, api as native_api

    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--bootstrap", type=Path, required=True)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--temp", type=Path, required=True)
    args = parser.parse_args()
    context = ssl.create_default_context(cafile=args.ca)

    def api(path, data=None, token=None, expected=200):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        request = Request(args.url + path, headers=headers, data=None if data is None else json.dumps(data).encode())
        try:
            with urlopen(request, context=context, timeout=30) as response:
                assert response.status == expected
                return json.load(response)
        except HTTPError as failure:
            assert failure.code == expected, failure.read().decode()
            return None

    def run(project_path, token, question, **model):
        result = api(project_path + "/runs", {"clientMessageId": str(uuid4()), "text": question, **model}, token)
        cursor = 0
        seen = []
        until = monotonic() + 240
        while monotonic() < until:
            new = api(project_path + f"/events?afterSeq={cursor}", token=token)
            for event in new:
                cursor = event["seq"]
                if result["id"] == event["runId"]:
                    seen.append(event)
                    if event["kind"] in ("completed", "cancelled", "failed"):
                        assert event["kind"] == "completed", (question, seen)
                        print(question, [(e["kind"], e["data"].get("type", "")) for e in seen], flush=True)
                        return result["id"], seen
            sleep(0.3)
        raise AssertionError((question, seen))

    admin_password = os.environ.get("BESS_QA_ADMIN_PASSWORD")
    admin = None
    if not admin_password:
        admin_password = "qa-admin-" + uuid4().hex
    try:
        admin = api("/v1/auth/login", {"username": "admin", "password": admin_password})["token"]
    except AssertionError:
        admin = api("/v1/auth/activate", {"code": args.bootstrap.read_text(encoding="utf-8").strip(),
                                          "password": admin_password})["token"]
    project = api("/v1/projects", {"title": "40HC Compose acceptance", "kind": "demo"}, admin)["id"]
    base = f"/v1/projects/{project}"
    accounts = []
    for role in ("editor", "viewer"):
        username = "qa-" + uuid4().hex
        password = "qa-" + uuid4().hex
        invite = api("/v1/admin/users", {"username": username, "projectId": project, "role": role}, admin)
        session = api("/v1/auth/activate", {"code": invite["code"], "password": password})
        accounts.append((username, password, session["token"]))
    editor, viewer = (a[2] for a in accounts)
    technical = base + "/engineering"
    study = api(technical + "/get_study", {}, editor)
    assert api(technical + "/get_study", {}, viewer)["revisionId"] == study["revisionId"]
    run(base, editor, "Đọc revision")
    _, lookup = run(base, editor, "/research Hà Nội | Hệ thống BESS container")
    research = next(e["data"]["id"] for e in lookup if e["kind"] == "artifact")
    assert any(item["id"] == research and item["sources"] for item in api(technical + "/get_research", {}, viewer))
    for solver in ("pybamm", "openfoam"):
        key, events = run(base, editor, "/" + solver)
        result = api(technical + "/get_simulation_result", {"runId": key}, viewer)
        assert result["studyRevisionId"] == study["revisionId"] and len(result["inputSha256"]) == 64
        assert any(check["status"] == "pass" for check in result["result"]["checks"])
        print(result["result"]["solverVersion"], result["result"]["fixtureId"], flush=True)
    if args.profile:
        import bess_core.desktop as desktop
        from bess_core.chatgpt import ChatGPT

        original = desktop.ssl.create_default_context
        desktop.ssl.create_default_context = lambda: original(cafile=args.ca)
        broker = Desktop(args.temp)
        broker.dispatch("studio_connect", {"serverUrl": args.url, "username": accounts[0][0], "password": accounts[0][1]})
        profile = ChatGPT(args.profile)
        key = profile.active_profile()
        assert key, "Expected a local QA OAuth profile"
        # Inject for the smoke only. Production Studio asks each user to link their own profile.
        broker.chats.clear()
        from hashlib import sha256

        scope = sha256(json.dumps([broker.binding["serverUrl"], broker.user["id"]]).encode()).hexdigest()
        broker.chats[scope] = profile
        for question in ("Lưu mã thử QA BESS 7319 và trả lời ngắn.",
                         "Mã thử QA BESS trong lượt trước là gì? Trả lời chỉ bằng mã."):
            _, streamed = run(base, editor, question, model="gpt-6.1-sol", effort="high",
                              profile=key, device=broker.device)
            assert any(e["kind"] == "delta" for e in streamed)
        assert "7319" in streamed[-1]["data"]["text"]
    assert len(api(base + "/chat", token=viewer)["messages"]) >= 8
    print("COMPOSE ACCEPTANCE PASSED", flush=True)


if __name__ == "__main__":
    main()
