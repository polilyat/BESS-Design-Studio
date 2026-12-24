"""Run from any directory with Python 3.11+; read-only fixture and inventory check."""
import csv
import json
import math
from pathlib import Path

root = Path(__file__).resolve().parent
data = json.loads((root / "contracts/demo-result.json").read_text(encoding="utf-8-sig"))
assert data["source"] == "synthetic" and data["solverRun"] is False
assert data["frameSeconds"] == [0, 60, 120]
assert len(set(data["cellIds"])) == len(data["cellCentersMm"]) == 4
expected = {"A": [(33, 2), (44, 9), (43, 5)], "B": [(33, 2), (40, 4), (41, 4)]}
for case, frames in data["thermalC"].items():
    for row, target in zip(frames, expected[case], strict=True):
        assert len(row) == len(data["cellIds"])
        assert (max(row), max(row) - min(row)) == target
        assert data["cellIds"][row.index(max(row))] == "C04"
        assert data["cellIds"][row.index(min(row))] == "C01"
e = data["electrical"]
for amps, drop, loss in zip(e["currentA"], e["dropV"], e["lossW"], strict=True):
    assert math.isclose(amps * e["loopResistanceOhm"], drop)
    assert math.isclose(amps * drop, loss)
with (root / "screen-inventory.csv").open(encoding="utf-8-sig", newline="") as stream:
    rows = list(csv.DictReader(stream))
assert len(rows) == len({r["Mã"] for r in rows}) == 224
assert all(r["Màn hình"] and r["Thao tác trên mẫu"] for r in rows)
print("OK: 224 screen IDs, six thermal frames and three electrical samples")
