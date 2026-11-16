from base64 import b64decode, b64encode
from hashlib import sha256
from struct import pack

import pytest

from bess_core.integrations import concept_visual
from bess_core.models import DesignError


def test_concept_visual_collects_pinned_preview(tmp_path, monkeypatch):
    manifest = {"partId": "cabinet-panel"}
    step = b"ISO-10303-21;"
    raw = (concept_visual.PNG + b"\0\0\0\rIHDR" + pack(">II", 720, 540)
           + b"\0" * 13 + b"\0\0\0\0IEND\0\0\0\0")
    image = tmp_path / "concept.png"
    image.write_bytes(raw)
    digest = sha256(raw).hexdigest()

    def execute(fixtures, visual, data, output, *, step_sha256, cancelled):
        assert fixtures == output == tmp_path and visual == {**manifest, "concept": True} and data == step
        assert step_sha256 == sha256(step).hexdigest()
        return {"previewPath": str(image), "files": [{"name": image.name, "sha256": digest, "sizeBytes": len(raw)}],
                "freeCad": {"solids": 12}, "sha256": digest}

    monkeypatch.setattr(concept_visual.powerstack_visual, "execute", execute)
    request = {"visual": manifest, "step": b64encode(step).decode(), "stepSha256": sha256(step).hexdigest()}
    result = concept_visual.execute(tmp_path, request, tmp_path)
    assert b64decode(result["preview"]) == raw
    assert result["metrics"]["hasFreeCad"] == 1
    assert result["artifactSha256"] == digest
    assert [check["status"] for check in result["checks"]] == ["pass", "insufficient"]
    image.write_bytes(raw[:-1] + b"1")
    with pytest.raises(DesignError, match="biên nhận"):
        concept_visual.execute(tmp_path, request, tmp_path)
