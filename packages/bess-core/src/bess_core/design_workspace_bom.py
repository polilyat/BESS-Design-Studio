"""Revision-bound bill of installed CAD parts and assemblies, in project-local units."""
import csv
import json
from io import StringIO


def spreadsheet_text(value):
    # Spreadsheet applications can execute formula-like text even when CSV-quoted.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value


def export_cad_bom(snapshot):
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["projectId", "revision", "designRevision", "cadRevision", "definitionId", "label", "kind",
                     "quantity", "widthMm", "depthMm", "heightMm", "source", "instanceIdsJson"])
    geometry = snapshot.get("cadGeometry") or {}
    definitions = {d["id"]: d for d in (snapshot["design"].get("cadModel") or {}).get("definitions", [])}
    installed = {}
    for instance in geometry.get("instances", []):
        installed.setdefault(instance["definitionId"], []).append(instance["id"])
    for item in geometry.get("bom", []):
        definition = definitions[item["definitionId"]]
        size = definition.get("sizeMm") or [None, None, None]
        writer.writerow([spreadsheet_text(snapshot["projectId"]), snapshot["revision"], snapshot["designRevision"],
                         snapshot["cadRevision"], spreadsheet_text(definition["id"]), spreadsheet_text(definition["label"]),
                         definition["kind"], item["quantity"], *size, spreadsheet_text(definition.get("source") or ""),
                         json.dumps(sorted(installed[definition["id"]]), ensure_ascii=False)])
    return stream.getvalue()
