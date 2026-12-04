"""Settings loaded from environment variables (and a .env file, if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

SOURCE_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = SOURCE_DIR.parent

load_dotenv(SOURCE_DIR / ".env")
load_dotenv()  # also honour a .env in the current directory


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


_EFFORTS = {"low", "medium", "high", "xhigh", "max"}


def _effort(name: str, default: str) -> str:
    value = os.getenv(name, default).strip().lower()
    return value if value in _EFFORTS else default


@dataclass(frozen=True)
class Settings:
    model_provider: str
    model_name: str
    api_key: str | None
    extraction_effort: str
    answer_effort: str
    verify_pass: bool
    answer_with_image: bool
    enable_refusal_fallback: bool
    use_cache: bool
    cache_dir: Path
    batch_workers: int
    request_timeout: int


def load_settings() -> Settings:
    api_key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("API_KEY") or None
    if api_key and api_key.strip() in {"", "your-api-key-here"}:
        api_key = None
    cache_dir = Path(os.getenv("CACHE_DIR", ".cache"))
    if not cache_dir.is_absolute():
        cache_dir = SOURCE_DIR / cache_dir
    return Settings(
        model_provider=os.getenv("MODEL_PROVIDER", "anthropic").strip().lower(),
        model_name=os.getenv("MODEL_NAME", "claude-opus-5-5").strip(),
        api_key=api_key,
        extraction_effort=_effort("EXTRACTION_EFFORT", "high"),
        answer_effort=_effort("ANSWER_EFFORT", "medium"),
        verify_pass=_bool("VERIFY_PASS", True),
        answer_with_image=_bool("ANSWER_WITH_IMAGE", True),
        enable_refusal_fallback=_bool("ENABLE_REFUSAL_FALLBACK", True),
        use_cache=_bool("USE_CACHE", True),
        cache_dir=cache_dir,
        batch_workers=max(1, _int("BATCH_WORKERS", 3)),
        request_timeout=max(30, _int("REQUEST_TIMEOUT", 300)),
    )


settings = load_settings()
