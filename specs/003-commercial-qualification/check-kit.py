"""Validate the proposed Q01 matrix against the inventory and optional QA export."""
import argparse
import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
INVENTORY = HERE.parent / "002-bess-commercial" / "screen-inventory.csv"
BASELINE = "5f777e131ae6ef82e40d4e32671dd66ffcd5335a"
SCOPES = {"v1", "conditional", "reference", "deferred"}
MAIN_EVIDENCE = {"verified-windows", "observed-linux", "route-direct", "route-related",
                 "code-only", "unverified", "gap"}
INVENTORY_COLUMNS = {"group": "Nhóm", "feature": "Chức năng", "action": "Thao tác trên mẫu",
                     "expected_in_inventory": "Phản hồi mẫu"}
QA_COLUMNS = {"action": "action", "baseline_status": "status", "baseline_entry": "entry",
              "baseline_evidence_reference": "evidence", "baseline_commit": "commit"}


def read_rows(path, key, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = {key, *fields} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
        rows = {}
        for row in reader:
            identity = row[key]
            if not identity or identity in rows or None in row or None in row.values():
                raise ValueError(f"{path.name}:{reader.line_num}: invalid or repeated row {identity!r}")
            rows[identity] = row
    return rows


def compare(rows, source, fields):
    if rows.keys() != source.keys():
        raise ValueError(f"IDs differ: {sorted(rows.keys() ^ source.keys())}")
    for identity, row in rows.items():
        for field, source_field in fields.items():
            if row[field] != source[identity][source_field]:
                raise ValueError(f"{identity}: {field} differs from source")


def validate(matrix, coverage):
    case_fields = ("qualification_case", "proposed_entry", "test_input", "negative_control",
                   "acceptance", "evidence_locator", "scope_decision", "action_status")
    fields = {*INVENTORY_COLUMNS, *QA_COLUMNS, *case_fields, "proposed_scope", "owner_role", "deferral_or_limit",
              "scope_reason", "main_evidence"}
    rows = read_rows(matrix, "id", fields)
    compare(rows, read_rows(INVENTORY, "Mã", INVENTORY_COLUMNS.values()), INVENTORY_COLUMNS)
    if len(rows) != 224:
        raise ValueError("Q01 inventory must include 224 IDs")
    if coverage:
        compare(rows, read_rows(coverage, "screen", QA_COLUMNS.values()), QA_COLUMNS)
    for identity, row in rows.items():
        scope = row["proposed_scope"]
        status = row["baseline_status"]
        if scope not in SCOPES or status not in {"implemented", "partial", "blocked"} or row["baseline_commit"] != BASELINE:
            raise ValueError(f"{identity}: invalid scope or baseline")
        if row["main_evidence"] not in MAIN_EVIDENCE:
            raise ValueError(f"{identity}: invalid main_evidence")
        required = ["owner_role", "scope_reason"]
        if scope != "deferred":
            required.extend(case_fields)
        if scope != "v1":
            required.append("deferral_or_limit")
        if status != "blocked":
            required.extend(("baseline_entry", "baseline_evidence_reference"))
        for field in required:
            if not row[field].strip():
                raise ValueError(f"{identity}: missing {field}")
    return Counter(row["proposed_scope"] for row in rows.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=HERE / "q01-screen-matrix.csv")
    parser.add_argument("--coverage", type=Path, default=HERE / "baseline-coverage-5f777e1.csv",
                        help="Frozen coverage-224.csv for the 5f777e1 baseline")
    args = parser.parse_args()
    try:
        counts = validate(args.matrix, args.coverage)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{counts.total()} IDs | " + ", ".join(f"{k}={counts[k]}" for k in sorted(SCOPES)))
    print("QA coverage compared" if args.coverage else "Inventory compared; supply --coverage to verify QA evidence")
