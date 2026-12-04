"""Small JSON disk cache so re-runs don't pay for the same model call twice."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .config import settings


def cache_key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


def _path(kind: str, key: str) -> Path:
    return settings.cache_dir / kind / f"{key}.json"


def get(kind: str, key: str) -> Any | None:
    if not settings.use_cache:
        return None
    path = _path(kind, key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def put(kind: str, key: str, value: Any) -> None:
    if not settings.use_cache:
        return
    path = _path(kind, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
