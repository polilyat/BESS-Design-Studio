"""Register a fictional A/B study and its matching cable and measurement assets."""
from datetime import datetime, timedelta
from hashlib import sha256
from importlib.resources import files
import json

from .design_workspace import WorkspaceDesign


LABEL = "Dữ liệu minh họa · chưa chạy solver"
STUDIES = {"results-ab", "results-ab-incomplete"}


def demonstration(fixture):
    raw = files("bess_core").joinpath("study_demo.json").read_bytes()
    data = json.loads(raw)
    if fixture == "results-ab-incomplete":
        data["thermalC"]["B"][1][-1] = None
    electrical = data["electrical"]
    origin = datetime.fromisoformat(data["timeOrigin"])
    frames = [{"time": (origin + timedelta(seconds=s)).strftime("%H:%M"),
               "temperatures": dict(zip(data["cellIds"], values, strict=True))}
              for s, values in zip(data["frameSeconds"], data["thermalC"]["A"], strict=True)]
    endpoints = [(electrical["from"], 0), (electrical["to"], 1000)]
    points = [{"xMm": x, "yMm": 0} for x in (0, 500, 1000)]
    limit = data["limits"]
    design = WorkspaceDesign.model_validate({
        "name": "So sánh phương án làm mát A/B", "caseId": "AB-R1", "timeZone": "UTC+07:00",
        "equipment": [{"id": terminal.split(".")[0], "ports": [{"id": terminal,"xMm": x,"yMm": 0}]}
                      for terminal, x in endpoints],
        "routes": [{"id": electrical["routeId"], "expectedFromPortId": electrical["from"], "fromPortId": electrical["from"],
                    "expectedToPortId": electrical["to"], "toPortId": electrical["to"], "points": points,
                    "baseLengthM": 1, "referenceGeometryMm": 1000, "returnLengthM": 1, "currentA": electrical["currentA"][-1],
                    "temperatureC": 20, "conductorMilliohmPerM": 0,"fixedMilliohm": electrical["loopResistanceOhm"] * 1000,
                    "source": LABEL, "boundary": "Từ BAT1 đến PCS1 và trở về · điện trở toàn vòng"}],
        "cells": [{"id": cell,"groupId": data["rackId"]} for cell in data["cellIds"]],
        "thermalDataKind": "synthetic", "frames": frames,"thermalSource": LABEL,
        "thermalBoundary": "Tâm cell trên mặt cắt Z = 100 mm · ca A",
        "profileId": "M1","profiles": [{"id":"M1","version":"1","maxC":limit["maxC"],"maxDeltaK":limit["deltaK"],"source":LABEL}],
        "evidence": [{"id":"OEM","label":"Biên bản đối chiếu độc lập","available":False,"source":""}]
    })
    artifact = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return design, {"data":data, "fixtureId":fixture, "sourceLabel":LABEL,
                    "sourceSha256":sha256(raw).hexdigest(), "artifactSha256":sha256(artifact).hexdigest()}
