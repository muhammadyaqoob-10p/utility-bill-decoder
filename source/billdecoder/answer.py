"""Level 2: answer customer questions about one bill.

The model sees the extracted bill, figures computed in code, optionally the
image, and can call a calculator tool. Numbers in the final answers are then
checked against the numbers it was given or computed.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from . import cache, llm, prompts
from .calculator import TOOL_DEFINITION, CalcError, calculate
from .config import settings
from .errors import ConfigError, ModelError
from .preprocess import PreparedImage

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 12

_ANSWERS_SCHEMA = {
    "type": "object",
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"question_id": {"type": "string"}, "answer": {"type": "string"}},
                "required": ["question_id", "answer"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["answers"],
    "additionalProperties": False,
}

# Long digit runs look like account/reference/CNIC numbers; never show them.
_PII = re.compile(r"\b\d{5}-\d{7}-\d\b|\b\d{10,}\b")


@dataclass
class Answer:
    question_id: str
    question: str
    answer: str
    unverified_numbers: list[str] = field(default_factory=list)


def _context_text(data: dict[str, Any], facts: dict[str, Any]) -> str:
    return (
        "Extracted bill data (null = not printed or unreadable):\n```json\n"
        + json.dumps(data, ensure_ascii=False, indent=1)
        + "\n```\n\nFigures already calculated from this data:\n```json\n"
        + json.dumps(facts, ensure_ascii=False, indent=1)
        + "\n```"
    )


def _numbers(text: str) -> set[float]:
    out = set()
    for m in re.findall(r"-?\d[\d,]*\.?\d*", text):
        try:
            out.add(round(float(m.replace(",", "").rstrip(".")), 2))
        except ValueError:
            pass
    return out


def _known_numbers(obj: Any, acc: set[float]) -> set[float]:
    if isinstance(obj, bool):
        return acc
    if isinstance(obj, (int, float)):
        acc.add(round(float(obj), 2))
        acc.add(round(abs(float(obj)), 2))
    elif isinstance(obj, str):
        acc |= _numbers(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _known_numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _known_numbers(v, acc)
    return acc


def _unverified(answer: str, known: set[float], question: str) -> list[str]:
    allowed = known | _numbers(question)
    bad = []
    for n in _numbers(answer):
        if abs(n) < 32 and float(n).is_integer():
            continue  # small counts, days, years parts, list ordinals
        if 1990 <= n <= 2100:
            continue  # years
        if any(
            abs(n - k) <= max(0.01, abs(k) * 0.001) or abs(n - round(k, 1)) < 0.051 or abs(n - round(k)) < 0.51
            for k in allowed
        ):
            continue
        bad.append(f"{n:g}")
    return bad


def answer_questions(
    data: dict[str, Any],
    facts: dict[str, Any],
    questions: list[tuple[str, str]],
    image: PreparedImage | None = None,
    _splits_left: int = 2,
) -> list[Answer]:
    """Answer [(question_id, question), ...] for one bill, all in one model conversation.

    If that fails (for example a reasoning model runs out of output tokens on twelve
    questions at once), the questions are split in half and answered in smaller groups.
    """
    if not questions:
        return []
    try:
        return _answer_group(data, facts, questions, image)
    except ConfigError:
        raise
    except ModelError as exc:
        if _splits_left <= 0 or len(questions) < 2:
            raise
        log.warning("Answering %d questions together failed (%s); splitting them", len(questions), exc)
        half = len(questions) // 2
        return [
            *answer_questions(data, facts, questions[:half], image, _splits_left - 1),
            *answer_questions(data, facts, questions[half:], image, _splits_left - 1),
        ]


def _answer_group(
    data: dict[str, Any],
    facts: dict[str, Any],
    questions: list[tuple[str, str]],
    image: PreparedImage | None,
) -> list[Answer]:
    use_image = image is not None and settings.answer_with_image
    key = cache.cache_key(
        json.dumps(data, sort_keys=True),
        json.dumps(questions),
        settings.model_name,
        settings.answer_effort,
        str(use_image),
        image.sha256 if use_image else "",
        prompts.version("answer_system"),
    )
    cached = cache.get("answers", key)
    if cached is not None:
        return [Answer(**a) for a in cached]

    context: list[dict[str, Any]] = []
    if use_image:
        context.append(image.content_block())
    context.append({"type": "text", "text": _context_text(data, facts), "cache_control": {"type": "ephemeral"}})
    q_text = "Answer each of these customer questions about this bill:\n" + "\n".join(
        f"- [{qid}] {q}" for qid, q in questions
    )
    q_text += "\n\nReturn one answer per question_id, in the same order."
    messages: list[dict[str, Any]] = [{"role": "user", "content": context + [{"type": "text", "text": q_text}]}]

    known = _known_numbers(data, set()) | _known_numbers(facts, set())
    for _ in range(MAX_TOOL_ROUNDS):
        message = llm.call(
            system=prompts.load("answer_system"),
            messages=messages,
            effort=settings.answer_effort,
            # Small local models rarely use tools well; they get the pre-computed facts only.
            tools=[TOOL_DEFINITION] if settings.model_provider == "anthropic" else None,
            output_schema=_ANSWERS_SCHEMA,
        )
        if message.stop_reason != "tool_use":
            break
        messages.append({"role": "assistant", "content": message.content})
        results = []
        for block in message.content:
            if getattr(block, "type", None) != "tool_use":
                continue
            expression = str((block.input or {}).get("expression", ""))
            try:
                value = calculate(expression)
                known.add(round(float(value), 2))
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(value)})
            except CalcError as exc:
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {exc}", "is_error": True}
                )
        messages.append({"role": "user", "content": results})
    else:
        raise ModelError("The model kept calling the calculator without finishing its answer.")

    try:
        parsed = llm.json_of(message)
    except ModelError:
        # Some models (notably local ones) answer in prose after using tools. Ask once for the JSON.
        messages.append({"role": "assistant", "content": message.content})
        messages.append({"role": "user", "content": "Now return only the JSON object with your answers."})
        message = llm.call(
            system=prompts.load("answer_system"),
            messages=messages,
            effort=settings.answer_effort,
            output_schema=_ANSWERS_SCHEMA,
        )
        parsed = llm.json_of(message)
    by_id = {a["question_id"].strip("[] "): a["answer"].strip() for a in parsed.get("answers", [])}
    answers: list[Answer] = []
    for qid, question in questions:
        text = _PII.sub("[hidden]", by_id.get(qid, "")).strip()
        if not text:
            text = "Sorry, I couldn't produce an answer to this question from the bill."
        unverified = _unverified(text, known, question)
        if unverified:
            log.warning("%s: numbers not traceable to the bill or calculator: %s", qid, unverified)
        answers.append(Answer(qid, question, text, unverified))

    cache.put("answers", key, [a.__dict__ for a in answers])
    return answers
