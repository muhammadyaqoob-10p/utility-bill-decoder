"""Generate level1.csv and level2.csv for a folder of bills.

Example (from the source/ folder):
    python run_batch.py --bills ../data/test/bills --templates ../data/test/csv --out ../output
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from billdecoder.config import settings
from billdecoder.errors import ConfigError
from billdecoder.pipeline import BillResult, generate_outputs
from validate_outputs import validate


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--bills", type=Path, default=here.parent / "data" / "test" / "bills", help="folder of bill images"
    )
    parser.add_argument(
        "--templates",
        type=Path,
        default=here.parent / "data" / "test" / "csv",
        help="folder with level1.csv and level2.csv templates",
    )
    parser.add_argument("--out", type=Path, default=here.parent / "output", help="where to write the filled CSVs")
    parser.add_argument("--workers", type=int, default=settings.batch_workers, help="bills processed in parallel")
    parser.add_argument("--level1-only", action="store_true", help="skip the Level 2 questions")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    for noisy in ("httpx", "httpx2", "anthropic", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    l1 = args.templates / "level1.csv"
    l2 = None if args.level1_only else args.templates / "level2.csv"
    for path in [args.bills, l1] + ([l2] if l2 else []):
        if not path.exists():
            print(f"error: {path} not found", file=sys.stderr)
            return 2

    def progress(done: int, total: int, res: BillResult) -> None:
        status = "FAILED: " + res.error if res.error else "ok"
        notes = ""
        if res.extraction and res.extraction.issues:
            notes = (
                f" ({len(res.extraction.issues)} check warning(s): " + "; ".join(map(str, res.extraction.issues)) + ")"
            )
        cached = " [cached]" if res.extraction and res.extraction.from_cache else ""
        print(f"[{done}/{total}] {res.bill_id}: {status}{cached}{notes}", flush=True)

    print(f"Model: {settings.model_name} | bills: {args.bills} | output: {args.out}")
    started = time.time()
    try:
        results = generate_outputs(args.bills, l1, l2, args.out, workers=args.workers, progress=progress)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    failed = [r.bill_id for r in results if r.error]
    print(f"\nWrote {args.out / 'level1.csv'}" + ("" if args.level1_only else f" and {args.out / 'level2.csv'}"))
    print(f"Done in {time.time() - started:.0f}s. {len(results) - len(failed)}/{len(results)} bills read.")

    problems = validate(args.templates, args.out, check_level2=not args.level1_only)
    if problems:
        print("\nOutput validation problems:")
        for p in problems:
            print(" -", p)
    else:
        print("Output validation passed.")
    return 1 if failed or problems else 0


if __name__ == "__main__":
    sys.exit(main())
