"""Measure extraction accuracy on hand-labelled training bills.

Put one gold file per bill in data/gold/<bill_id>.json, holding the correct
Level 1 JSON (you write these by reading the training bills yourself). Then:

    python eval_extraction.py --bills ../data/train/bills --gold ../data/gold

Gold files are only used here, to score the solution. They are never copied
into the output CSVs.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from billdecoder.errors import BillDecoderError
from billdecoder.extract import extract_bill
from billdecoder.preprocess import find_bill_image, load_image
from billdecoder.schema import LEVEL1_KEYS


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 0.005
    if isinstance(a, list) and isinstance(b, list):
        key = lambda i: (i.get("type"), round(float(i.get("amount", 0)), 2))  # noqa: E731
        return sorted(map(key, a)) == sorted(map(key, b))
    return a == b


def main() -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bills", type=Path, default=here.parent / "data" / "train" / "bills")
    parser.add_argument("--gold", type=Path, default=here.parent / "data" / "gold")
    args = parser.parse_args()

    gold_files = sorted(args.gold.glob("*.json"))
    if not gold_files:
        print(f"No gold files in {args.gold}. Add <bill_id>.json files first.")
        return 2
    right, total = Counter(), Counter()
    for gold_path in gold_files:
        bill_id = gold_path.stem
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        image_path = find_bill_image(args.bills, bill_id)
        if not image_path:
            print(f"{bill_id}: image not found, skipped")
            continue
        try:
            got = extract_bill(load_image(image_path), bill_id).level1
        except BillDecoderError as exc:
            print(f"{bill_id}: failed: {exc}")
            continue
        wrong = []
        for key in LEVEL1_KEYS:
            if key not in gold:
                continue
            total[key] += 1
            if _same(got.get(key), gold[key]):
                right[key] += 1
            else:
                wrong.append(f"{key}: got {got.get(key)!r}, expected {gold[key]!r}")
        print(f"{bill_id}: {len(wrong)} wrong field(s)")
        for w in wrong:
            print("   ", w)

    print("\nPer-field accuracy:")
    for key in LEVEL1_KEYS:
        if total[key]:
            print(f"  {key:26s} {right[key]}/{total[key]}")
    overall = sum(right.values()) / max(1, sum(total.values()))
    print(f"\nOverall: {overall:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
