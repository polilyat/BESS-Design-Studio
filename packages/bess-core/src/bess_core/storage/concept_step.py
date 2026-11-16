"""Keep binary evidence private and pin every STEP hash to its CAD workflow."""

from hashlib import sha256

from ..cad import Asset
from ..models import DesignError


def save(conn, workflow_id, assets):
    for asset in assets.values():
        conn.execute("""INSERT INTO concept_step_assets(workflow_id,part_id,sha256,content)
                        VALUES (%s,%s,%s,%s)""", (workflow_id, asset.part_id, asset.sha256, asset.step))


def clone(conn, old_workflow, new_workflow):
    conn.execute("""INSERT INTO concept_step_assets(workflow_id,part_id,sha256,content)
                    SELECT %s,part_id,sha256,content FROM concept_step_assets WHERE workflow_id=%s""",
                 (new_workflow, old_workflow))


def assets_for(conn, row):
    evidence = {record["partId"]: record for record in row["manifest"].get("review", {}).get("oemStepAssets", [])}
    if not evidence:
        return {}
    stored = conn.execute("SELECT part_id,sha256,content FROM concept_step_assets WHERE workflow_id=%s",
                          (row["id"],)).fetchall()
    if {item["part_id"] for item in stored} != evidence.keys():
        raise DesignError("invalid_cad_asset", "Thiếu tệp STEP gốc của bản nháp.")
    assets = {}
    for item in stored:
        part_id = item["part_id"]
        record = evidence[part_id]
        content = item["content"]
        if item["sha256"] != record["sha256"] or sha256(content).hexdigest() != record["sha256"]:
            raise DesignError("invalid_cad_asset", "Dấu vân tay STEP gốc không khớp bản nháp.")
        assets[part_id] = Asset(part_id, record["fileName"], record["sha256"], record["rotationDeg"], False, content)
    return assets
