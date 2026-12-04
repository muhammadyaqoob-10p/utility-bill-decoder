"""Prompt templates live in this folder as Markdown so they can be read and versioned."""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=None)
def load(name: str) -> str:
    return (_DIR / f"{name}.md").read_text(encoding="utf-8")


def version(*names: str) -> str:
    """Short hash of the given prompts; part of cache keys so prompt edits invalidate old results."""
    joined = "\n".join(load(n) for n in names)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
