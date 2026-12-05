"""Load a bill image and prepare it for the model."""

from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings
from .errors import ImageError

SUPPORTED_SUFFIXES = (".png", ".jpg", ".jpeg")
MIN_LONG_EDGE = 1000  # upscale tiny screenshots so digits stay readable
MAX_BYTES = 4_500_000  # stay under the API's 5 MB per-image limit


@dataclass(frozen=True)
class PreparedImage:
    media_type: str
    data_b64: str
    sha256: str  # hash of the original bytes, used as the cache key
    width: int
    height: int

    def content_block(self) -> dict:
        return {
            "type": "image",
            "source": {"type": "base64", "media_type": self.media_type, "data": self.data_b64},
        }


def prepare_image(raw: bytes) -> PreparedImage:
    if not raw:
        raise ImageError("The image file is empty.")
    digest = hashlib.sha256(raw).hexdigest()
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageError("This file isn't a readable PNG or JPG image.") from exc

    img = ImageOps.exif_transpose(img)  # phone photos: apply the stored rotation
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    w, h = img.size
    if min(w, h) < 200:
        raise ImageError(f"The image is too small to read ({w}x{h} pixels).")
    long_edge = max(w, h)
    max_edge = settings.image_max_edge  # keeps small print legible without oversized requests
    if long_edge > max_edge:
        scale = max_edge / long_edge
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    elif long_edge < MIN_LONG_EDGE:
        scale = MIN_LONG_EDGE / long_edge
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    media_type = "image/png"
    if buf.tell() > MAX_BYTES:
        quality = 92
        while True:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=quality)
            if buf.tell() <= MAX_BYTES or quality <= 60:
                break
            quality -= 8
        media_type = "image/jpeg"
    return PreparedImage(
        media_type=media_type,
        data_b64=base64.standard_b64encode(buf.getvalue()).decode("ascii"),
        sha256=digest,
        width=img.size[0],
        height=img.size[1],
    )


def load_image(path: str | Path) -> PreparedImage:
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ImageError(f"Unsupported file type '{path.suffix}'. Use PNG or JPG.")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ImageError(f"Can't read {path.name}: {exc.strerror}") from exc
    return prepare_image(raw)


def find_bill_image(folder: str | Path, bill_id: str) -> Path | None:
    """bill_id KESC_0002 -> folder/KESC_0002.png (or .jpg/.jpeg)."""
    folder = Path(folder)
    for suffix in SUPPORTED_SUFFIXES:
        for candidate in (folder / f"{bill_id}{suffix}", folder / f"{bill_id}{suffix.upper()}"):
            if candidate.exists():
                return candidate
    return None
