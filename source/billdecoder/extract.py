"""Level 1: read a bill image into structured data."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from . import cache, llm, prompts
from .config import settings
from .errors import ModelError
from .normalize import normalize_extraction, repair, to_level1
from .preprocess import PreparedImage
from .schema import EXTRACTION_SCHEMA
from .validate import Issue, check_bill

log = logging.getLogger(__name__)

_USER_TEXT = (
    "Extract this electricity bill. The image file is named '{name}'. "
    "Follow the rules in your instructions and return the JSON object."
)


@dataclass
class Extraction:
    bill_id: str
    data: dict[str, Any]  # full normalized record (Level 1 fields + extras)
    issues: list[Issue] = field(default_factory=list)
    verified: bool = False  # True if a second, checking pass ran
    from_cache: bool = False

    @property
    def level1(self) -> dict[str, Any]:
        return to_level1(self.data)


def _first_pass(image: PreparedImage, bill_id: str) -> dict[str, Any]:
    message = llm.call(
        system=prompts.load("extraction_system"),
        messages=[
            {
                "role": "user",
                "content": [image.content_block(), {"type": "text", "text": _USER_TEXT.format(name=bill_id)}],
            }
        ],
        effort=settings.extraction_effort,
        output_schema=EXTRACTION_SCHEMA,
    )
    return llm.json_of(message)


def _verify_pass(image: PreparedImage, bill_id: str, raw: dict[str, Any], issues: list[Issue]) -> dict[str, Any]:
    text = prompts.load("verify_user").format(
        extraction=json.dumps(raw, ensure_ascii=False, indent=1),
        issues="\n".join(f"- {i}" for i in issues),
    )
    message = llm.call(
        system=prompts.load("extraction_system"),
        messages=[
            {
                "role": "user",
                "content": [
                    image.content_block(),
                    {"type": "text", "text": _USER_TEXT.format(name=bill_id) + "\n\n" + text},
                ],
            }
        ],
        effort=settings.extraction_effort,
        output_schema=EXTRACTION_SCHEMA,
    )
    return llm.json_of(message)


def _null_count(data: dict[str, Any]) -> int:
    level1 = to_level1(data)
    return sum(1 for value in level1.values() if value is None)


def extract_bill(image: PreparedImage, bill_id: str) -> Extraction:
    """Extract one bill. Results are cached by image hash, model and prompt version."""
    key = cache.cache_key(
        image.sha256,
        bill_id,
        settings.model_name,
        settings.extraction_effort,
        str(settings.verify_pass),
        prompts.version("extraction_system", "verify_user"),
    )
    cached = cache.get("extraction", key)
    if cached is not None:
        data = repair(cached["data"])  # newer repair rules also apply to cached reads
        return Extraction(bill_id, data, check_bill(data), cached.get("verified", False), from_cache=True)

    raw = _first_pass(image, bill_id)
    data = normalize_extraction(raw, bill_id)
    issues = check_bill(data)
    verified = False
    if issues and settings.verify_pass:
        log.info("%s: %d check(s) failed, re-reading: %s", bill_id, len(issues), "; ".join(map(str, issues)))
        try:
            second_data = normalize_extraction(_verify_pass(image, bill_id, raw, issues), bill_id)
        except ModelError as exc:
            # The first read is still usable; keep it (with its warnings) rather than losing the bill.
            log.warning("%s: re-read failed, keeping the first read: %s", bill_id, exc)
        else:
            second_issues = check_bill(second_data)
            verified = True
            # Keep the re-read only if it lines up at least as well AND doesn't "fix" the checks by
            # blanking values the first read found (a null is always scored wrong when a value is printed).
            if len(second_issues) <= len(issues) and _null_count(second_data) <= _null_count(data):
                data, issues = second_data, second_issues
            else:
                log.info("%s: re-read was not better (more failures or more blanks); keeping the first read", bill_id)

    cache.put("extraction", key, {"data": data, "verified": verified})
    return Extraction(bill_id, data, issues, verified)
