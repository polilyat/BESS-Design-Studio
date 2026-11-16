"""Transient two-cell thermal benchmark for CAD-backed liquid-cooled studies."""

import json
from math import isfinite, prod
from pathlib import Path

from ..models import DesignError
from .simscape import run_matlab_batch


DURATION_S = 120
AMBIENT_C = 25
HEAT_W = 12


def reference_case(design, revision_id, draft_hash):
    for plate in (part for part in design.parts if part.kind == "cold-plate"):
        cells = sorted((part for part in design.parts if part.kind == "cell" and part.parent_id == plate.parent_id),
                       key=lambda part: sum((a - b) ** 2 for a, b in zip(part.position, plate.position)))
        if len(cells) >= 2:
            return plate.parent_id, build(cells[:2], plate, revision_id, draft_hash)
    return None


def build(cells, plate, revision_id, draft_hash):
    # shortcut: equivalent heat capacities and conductances are scenario constants until calibrated on hardware.
    x, _, z = cells[0].size
    spacing = sum((a - b) ** 2 for a, b in zip(cells[0].position, cells[1].position)) ** 0.5
    return {"revisionId": revision_id, "draftHash": draft_hash,
            "label": "MATLAB · Lan nhiệt giữa hai cell",
            "parts": [cell.id for cell in cells] + [plate.id],
            "capacities": [round(prod(cell.size) * 2.0e6, 9) for cell in cells]
            + [round(prod(plate.size) * 2.4e6, 9)],
            "conductances": [round(0.12 * x * z / max(spacing, 0.005), 9),
                             round(150 * x * z, 9), round(400 * plate.size[0] * plate.size[2], 9)]}


def execute(fixtures, case, output: Path, *, cancelled=None):
    output.mkdir(parents=True, exist_ok=True)
    (output / "thermal.json").write_text(json.dumps(case, ensure_ascii=True), encoding="ascii")
    (output / "run_thermal.m").write_text(f"""
p=jsondecode(fileread('thermal.json'));
C=p.capacities(:);
g=p.conductances;
L=[g(1)+g(2),-g(1),-g(2);-g(1),g(1)+g(2),-g(2);-g(2),-g(2),2*g(2)+g(3)];
F=[{HEAT_W};0;0];
[~,d]=ode45(@(t,x) (F-L*x)./C,0:{DURATION_S},[0;0;0],odeset('RelTol',1e-8,'AbsTol',1e-10));
fid=fopen('result.json','wt');
fprintf(fid,'%s',jsonencode(struct('solverVersion',version,'delta',d))); fclose(fid);
""", encoding="ascii")
    run_matlab_batch(output, "run_thermal", cancelled=cancelled)
    data = json.loads((output / "result.json").read_bytes())
    verify(case, data)
    return {"runtime": data}


def verify(case, data):
    if not isinstance(data, dict) or not isinstance(data.get("solverVersion"), str):
        raise DesignError("invalid_result", "Thiếu phiên bản solver lan nhiệt.")
    rows = data.get("delta")
    if (not isinstance(rows, list) or len(rows) != DURATION_S + 1
            or any(not isinstance(row, list) or len(row) != 3
                   or any(type(value) not in (float, int) or not isfinite(value) or not 0 <= value <= 30
                          for value in row) for row in rows) or any(rows[0])):
        raise DesignError("invalid_result", "Chuỗi trạng thái lan nhiệt không hợp lệ.")
    heated, neighbour, plate = rows[-1]
    stored_j = sum(a * b for a, b in zip(rows[-1], case["capacities"]))
    removed_j = case["conductances"][2] * sum((a[2] + b[2]) / 2 for a, b in zip(rows, rows[1:]))
    residual = abs(HEAT_W * DURATION_S - stored_j - removed_j)
    passed = heated > neighbour > 0 and heated > plate > 0 and residual <= 0.5
    return {"metrics": {"Cell nhận nhiệt (°C)": AMBIENT_C + heated, "Cell kề (°C)": AMBIENT_C + neighbour,
                        "Tấm lạnh (°C)": AMBIENT_C + plate, "Sai số cân bằng (J)": residual},
            "checks": [
                {"id": "thermal.reference", "label": "Lan nhiệt tham chiếu và cân bằng năng lượng",
                 "status": "pass" if passed else "fail",
                 "detail": "MATLAB giải mạng 2 cell và tấm lạnh từ kích thước CAD, nguồn 12 W trong 120 s ở 25 °C."},
                {"id": "thermal.calibration", "label": "Thông số nhiệt và hệ số tiếp xúc của bản lắp",
                 "status": "insufficient",
                 "detail": "Ca dùng tham số minh họa. Cần đặc tính vật liệu, tiếp xúc, lưu lượng và sinh nhiệt được đo."}]}
