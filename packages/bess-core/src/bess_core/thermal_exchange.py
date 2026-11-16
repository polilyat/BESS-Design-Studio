"""Solver-neutral heat history fixed to the input and the physical cells."""

from hashlib import sha256
import json
import math

from .models import DesignError


def heat_exchange(manifest, traces):
    """Export the full verified time grid for conservative volume mapping."""
    cells = []
    for index, cell in enumerate(manifest["cells"]):
        volume = math.pi * (cell["size"][0] / 2) ** 2 * cell["size"][1]
        watt = [row[9 + index] for row in traces]
        if volume <= 0 or any(value < 0 or not math.isfinite(value) for value in watt):
            raise DesignError("invalid_result", "Nguồn nhiệt theo cell không hợp lệ.")
        energy = math.fsum((a + b) / 2 * (right[0] - left[0])
                           for left, right, a, b in zip(traces[:-1], traces[1:], watt[:-1], watt[1:], strict=True))
        cells.append({"partId": cell["id"], "geometry": {"shape": "cylinder", "axis": "y", **cell},
                      "volumeM3": volume, "powerW": watt, "powerDensityWM3": [value / volume for value in watt],
                      "energyJ": energy, "effectiveMaterial": {"volumetricHeatCapacityJKM3": manifest["volumetricHeatCapacityJKM3"],
                                                               "source": manifest["thermalSource"]}})
    payload = {"schemaVersion": 1, "inputSha256": manifest["inputSha256"], "baseRevisionId": manifest["revisionId"],
               "timeS": [row[0] for row in traces], "parts": cells, "ambientK": manifest["ambientK"],
               "totalEnergyJ": math.fsum(cell["energyJ"] for cell in cells)}
    payload["sha256"] = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return payload
