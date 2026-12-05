"""Check output CSVs against the templates and the submission rules (guide 8.2).

python validate_outputs.py --templates ../data/test/csv --out ../output
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from billdecoder.csv_io import read_rows
from billdecoder.schema import CHARGE_TYPES, LEVEL1_KEYS, NUMBER_FIELDS, TAX_TYPES


def _check_level1_json(bill_id: str, cell: str) -> list[str]:
    problems = []
    if "\n" in cell:
        problems.append(f"level1 {bill_id}: JSON spans several lines")
    try:
        obj = json.loads(cell)
    except json.JSONDecodeError as exc:
        return [f"level1 {bill_id}: JSON doesn't parse ({exc})"]
    missing = [k for k in LEVEL1_KEYS if k not in obj]
    if missing:
        problems.append(f"level1 {bill_id}: missing keys {missing}")
    for k in NUMBER_FIELDS:
        v = obj.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
            problems.append(f"level1 {bill_id}: {k} should be a number or null, got {v!r}")
    for key, allowed in (("charges", CHARGE_TYPES), ("taxes", TAX_TYPES)):
        items = obj.get(key)
        if not isinstance(items, list):
            problems.append(f"level1 {bill_id}: {key} should be a list")
            continue
        for item in items:
            if item.get("type") not in allowed or not isinstance(item.get("amount"), (int, float)):
                problems.append(f"level1 {bill_id}: bad {key} entry {item}")
    return problems


def validate(templates: Path, out: Path, check_level2: bool = True) -> list[str]:
    problems: list[str] = []
    pairs = [("level1.csv", "json")] + ([("level2.csv", "answer")] if check_level2 else [])
    for name, value_col in pairs:
        tpl_path, out_path = templates / name, out / name
        if not out_path.exists():
            problems.append(f"{name}: output file not found")
            continue
        t_fields, t_rows = read_rows(tpl_path)
        o_fields, o_rows = read_rows(out_path)
        if t_fields != o_fields:
            problems.append(f"{name}: columns {o_fields} differ from template {t_fields}")
        if len(t_rows) != len(o_rows):
            problems.append(f"{name}: {len(o_rows)} rows, template has {len(t_rows)}")
        for i, (t, o) in enumerate(zip(t_rows, o_rows, strict=False), start=1):
            for col in t_fields:
                if col != value_col and t.get(col) != o.get(col):
                    problems.append(f"{name} row {i}: column '{col}' changed from {t.get(col)!r} to {o.get(col)!r}")
            if not (o.get(value_col) or "").strip():
                problems.append(f"{name} row {i}: empty '{value_col}' cell")
            elif value_col == "json":
                problems.extend(_check_level1_json(o["bill_id"], o["json"]))
    return problems


def main() -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--templates", type=Path, default=here.parent / "data" / "test" / "csv")
    parser.add_argument("--out", type=Path, default=here.parent / "output")
    args = parser.parse_args()
    problems = validate(args.templates, args.out)
    for p in problems:
        print(p)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
