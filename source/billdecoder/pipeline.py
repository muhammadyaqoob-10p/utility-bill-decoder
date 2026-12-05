"""End-to-end processing shared by the batch command and the app."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .answer import Answer, answer_questions
from .config import settings
from .csv_io import json_cell, read_rows, write_rows
from .errors import BillDecoderError, ConfigError
from .extract import Extraction, extract_bill
from .facts import compute_facts
from .normalize import provider_from_bill_id
from .preprocess import PreparedImage, find_bill_image, load_image
from .schema import empty_level1

log = logging.getLogger(__name__)


@dataclass
class BillResult:
    bill_id: str
    extraction: Extraction | None = None
    facts: dict[str, Any] = field(default_factory=dict)
    answers: dict[str, Answer] = field(default_factory=dict)
    error: str | None = None
    image: PreparedImage | None = None

    @property
    def level1(self) -> dict[str, Any]:
        if self.extraction is None:
            out = empty_level1()
            # Provider is known from the file name even when the bill can't be read.
            out["provider"] = provider_from_bill_id(self.bill_id)
            return out
        return self.extraction.level1


def process_bill(bills_dir: str | Path, bill_id: str, questions: list[tuple[str, str]] | None = None) -> BillResult:
    result = BillResult(bill_id)
    path = find_bill_image(bills_dir, bill_id)
    if path is None:
        result.error = f"No image found for {bill_id} in {bills_dir}"
        return result
    try:
        result.image = load_image(path)
        result.extraction = extract_bill(result.image, bill_id)
        result.facts = compute_facts(result.extraction.data)
        if questions:
            for a in answer_questions(result.extraction.data, result.facts, questions, result.image):
                result.answers[a.question_id] = a
    except ConfigError:
        raise  # a bad key fails every bill; stop the whole run
    except BillDecoderError as exc:
        result.error = str(exc)
    return result


def generate_outputs(
    bills_dir: str | Path,
    level1_template: str | Path,
    level2_template: str | Path | None,
    out_dir: str | Path,
    workers: int | None = None,
    progress: Callable[[int, int, BillResult], None] | None = None,
) -> list[BillResult]:
    """Fill level1.csv (and level2.csv) from the templates. Never leaves a cell empty."""
    out_dir = Path(out_dir)
    l1_fields, l1_rows = read_rows(level1_template)
    l2_fields, l2_rows = read_rows(level2_template) if level2_template else ([], [])

    bill_ids: list[str] = []
    for row in l1_rows + l2_rows:
        if row["bill_id"] not in bill_ids:
            bill_ids.append(row["bill_id"])
    questions: dict[str, list[tuple[str, str]]] = {}
    for row in l2_rows:
        questions.setdefault(row["bill_id"], []).append((row["question_id"], row["question"]))

    results: dict[str, BillResult] = {}
    with ThreadPoolExecutor(max_workers=workers or settings.batch_workers) as pool:
        futures = {pool.submit(process_bill, bills_dir, b, questions.get(b)): b for b in bill_ids}
        for done, future in enumerate(as_completed(futures), start=1):
            res = future.result()  # ConfigError propagates and aborts the run
            results[res.bill_id] = res
            if res.error:
                log.error("%s: %s", res.bill_id, res.error)
            if progress:
                progress(done, len(bill_ids), res)

    for row in l1_rows:
        row["json"] = json_cell(results[row["bill_id"]].level1)
    write_rows(out_dir / "level1.csv", l1_fields, l1_rows)

    if level2_template:
        for row in l2_rows:
            res = results[row["bill_id"]]
            ans = res.answers.get(row["question_id"])
            if ans is not None:
                row["answer"] = ans.answer
            elif res.error:
                row["answer"] = f"I couldn't read this bill, so I can't answer this question. ({res.error})"
            else:
                row["answer"] = "I couldn't produce an answer to this question from the bill."
        write_rows(out_dir / "level2.csv", l2_fields, l2_rows)

    return [results[b] for b in bill_ids]
