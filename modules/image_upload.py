"""
Validated image uploads (screenshots / photos of error messages, cables, lights...).

Security rules:
  * Type is decided by the file's magic bytes, never by name or client MIME type.
  * Only PNG, JPEG, GIF and WebP. SVG is refused (it can carry script).
  * Hard size cap; stored under a random id in a private folder (not /static).
  * Ids are fixed-format hex and are never joined to a path from user input.
  * Old files are deleted automatically.
"""
from __future__ import annotations

import base64
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

MAX_BYTES = 4 * 1024 * 1024
MAX_AGE_SECONDS = 24 * 3600
UPLOAD_DIR = Path(os.environ.get("PINGPAL_UPLOAD_DIR", "uploads"))
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_MEDIA = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def sniff_type(data: bytes) -> Optional[str]:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _purge_old(directory: Path) -> None:
    cutoff = time.time() - MAX_AGE_SECONDS
    try:
        for p in directory.iterdir():
            if p.is_file() and p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
    except OSError:
        pass


def save_image(data: bytes, directory: Optional[Path] = None) -> Dict[str, Any]:
    directory = Path(directory or UPLOAD_DIR)
    if not data:
        return {"success": False, "error": "That file is empty."}
    if len(data) > MAX_BYTES:
        return {"success": False, "error": f"That image is too large (limit {MAX_BYTES // (1024 * 1024)} MB)."}
    kind = sniff_type(data)
    if kind is None:
        return {"success": False, "error": "I can only accept PNG, JPEG, GIF or WebP images."}
    directory.mkdir(parents=True, exist_ok=True)
    _purge_old(directory)
    image_id = secrets.token_hex(16)
    (directory / f"{image_id}.{kind}").write_bytes(data)
    return {"success": True, "image_id": image_id, "type": kind, "bytes": len(data),
            "url": f"/api/uploads/{image_id}"}


def find_image(image_id: Any, directory: Optional[Path] = None) -> Optional[Tuple[Path, str]]:
    """Return (path, media_type) for a valid id, else None. The id is matched against
    a strict pattern and looked up by exact filename; no user text reaches the path."""
    if not isinstance(image_id, str) or not _ID_RE.match(image_id):
        return None
    directory = Path(directory or UPLOAD_DIR)
    for ext, media in _MEDIA.items():
        candidate = directory / f"{image_id}.{ext}"
        if candidate.is_file():
            return candidate, media
    return None


def load_for_model(image_id: Any, directory: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Anthropic-style image content block, or None."""
    found = find_image(image_id, directory)
    if not found:
        return None
    path, media = found
    data = path.read_bytes()
    if sniff_type(data) is None:  # re-check at read time
        return None
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.b64encode(data).decode("ascii")}}
