"""Verify the registered BMS/EMS supervisory reference on the real MATLAB runner."""

import json
from hashlib import sha256
from pathlib import Path

from ..control_design import INPUTS, control_artifacts, matlab_function
from ..models import DesignError
from .simscape import run_matlab_batch


def controller_digest():
    return sha256(matlab_function().encode()).hexdigest()


def execute(fixtures, case, output: Path, *, cancelled=None):
    if case["controllerSha256"] != controller_digest():
        raise DesignError("invalid_case", "Phiên bản bộ điều khiển MATLAB đã thay đổi.")
    output.mkdir(parents=True, exist_ok=True)
    (output / "studio_reference_control.m").write_text(matlab_function(), encoding="utf-8")
    lines = ["state=0; actual=[];"]
    for row in control_artifacts()["scenarios"]:
        values = ", ".join(str(float(row["inputs"][name])) for name in INPUTS)
        lines.append(f"[state, contactor, cooling, alarm, power]=studio_reference_control(state,{values});")
        lines.append("actual(end+1,:)=[state, contactor, cooling, alarm, power];")
    lines += ["fid=fopen('control.json','wt');",
              "fprintf(fid,'%s',jsonencode(struct('version',version,'scans',actual))); fclose(fid);"]
    (output / "run_control.m").write_text("\n".join(lines), encoding="utf-8")
    run_matlab_batch(output, "run_control", cancelled=cancelled)
    data = json.loads((output / "control.json").read_bytes())
    verify(case, data)
    return {"runtime": data}


def verify(case, data):
    expected = [list(row["expected"].values()) for row in control_artifacts()["scenarios"]]
    if (case["controllerSha256"] != controller_digest() or not isinstance(data, dict)
            or not isinstance(data.get("version"), str) or not data["version"] or len(data["version"]) > 100
            or data.get("scans") != expected):
        raise DesignError("invalid_result", "Chuỗi trạng thái MATLAB khác bộ kiểm điều khiển đã đăng ký.")
    return {"metrics": {"Kịch bản đã chạy": len(expected)}, "checks": [
        {"id": "controls.scans", "label": "Trạng thái BMS và giới hạn lệnh EMS", "status": "pass",
         "detail": "MATLAB kiểm lệnh khởi động, giới hạn công suất, mất liên lạc, lỗi cảm biến và dừng."},
        {"id": "controls.parameters", "label": "Tham số bảo vệ của thiết bị", "status": "insufficient",
         "detail": "Cần ngưỡng và dữ liệu BMS/PCS thực, bảo vệ độc lập và phép thử phần cứng."}]}
