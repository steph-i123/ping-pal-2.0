"""
Privacy controls: consent, masking of secrets, retention, export and deletion.

What this protects, in plain terms:
* Nothing is sent to a cloud AI (Claude) until the person has said yes, and a yes can be withdrawn.
* Pictures are only sent to the cloud if the person separately allows it.
* Obvious secrets (API keys, passwords typed as "password: ...", card numbers, SIN-shaped numbers,
  private keys) are masked before text leaves the computer. This is best effort, not a guarantee.
* Chat history can expire automatically, be exported, or be deleted completely.
The local brain (Ollama) is never gated: nothing leaves the computer.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from modules.ai.base import AIProvider, HealthStatus, ProviderResponse

logger = logging.getLogger(__name__)

CONSENT_VERSION = 1
PRIVACY_PATH = Path(os.environ.get("PINGPAL_PRIVACY_PATH", "data/privacy.json"))
RETENTION_CHOICES = (0, 7, 30, 90)        # 0 = keep until I delete it
DEFAULT_RETENTION_DAYS = 30
AUDIT_KEEP_DAYS = 365
_lock = threading.Lock()


# ---------------------------------------------------------------- settings
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load(path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path or PRIVACY_PATH)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
    except (OSError, ValueError):
        raw = {}
    retention = raw.get("retention_days", DEFAULT_RETENTION_DAYS)
    return {
        "consent_version": raw.get("consent_version") if isinstance(raw.get("consent_version"), int) else 0,
        "consent_at": str(raw.get("consent_at") or ""),
        "send_images": raw.get("send_images") is True,
        "retention_days": retention if retention in RETENTION_CHOICES else DEFAULT_RETENTION_DAYS,
    }


def _write(settings: Dict[str, Any], path: Optional[Path] = None) -> None:
    path = Path(path or PRIVACY_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def test_mode() -> bool:
    """TESTING ONLY: PINGPAL_TEST_MODE=true skips the agreement so testers aren't interrupted.
    Must be off (the default) for any real release: real users must agree before cloud AI is used."""
    return os.environ.get("PINGPAL_TEST_MODE", "").strip().lower() in {"1", "true", "yes"}


def consent_given(path: Optional[Path] = None) -> bool:
    if test_mode():
        return True
    s = load(path)
    return s["consent_version"] >= CONSENT_VERSION


def record_consent(send_images: bool = False, path: Optional[Path] = None) -> Dict[str, Any]:
    with _lock:
        s = load(path)
        s.update(consent_version=CONSENT_VERSION, consent_at=_now(), send_images=bool(send_images))
        _write(s, path)
        return s


def withdraw_consent(path: Optional[Path] = None) -> Dict[str, Any]:
    with _lock:
        s = load(path)
        s.update(consent_version=0, consent_at="", send_images=False)
        _write(s, path)
        return s


def update_settings(send_images: Any = None, retention_days: Any = None, path: Optional[Path] = None) -> Dict[str, Any]:
    with _lock:
        s = load(path)
        if send_images is not None:
            if not isinstance(send_images, bool):
                raise ValueError("send_images must be true or false")
            s["send_images"] = send_images and s["consent_version"] >= CONSENT_VERSION
        if retention_days is not None:
            if retention_days not in RETENTION_CHOICES or isinstance(retention_days, bool):
                raise ValueError("retention_days must be one of %s" % (RETENTION_CHOICES,))
            s["retention_days"] = retention_days
        _write(s, path)
        return s


# ---------------------------------------------------------------- masking
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
_TOKENS = [
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{16,}"),
]
_LABELLED = re.compile(
    r"(?i)\b(password|passwd|pwd|passcode|pin|secret|api[ _-]?key|token)\b(\s*[:=]\s*|\s+is\s+(?=\S*[\d\W_]))(\S{3,})")
_CARD = re.compile(r"(?<![\d\-])(?:\d[ -]?){13,19}(?![\d\-])")
_SIN = re.compile(r"(?<![\d\-])\d{3}[ -]\d{3}[ -]\d{3}(?![\d\-])")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def redact(text: str) -> Tuple[str, int]:
    """Mask likely secrets. Returns (clean_text, how_many_masked). Best effort."""
    if not text:
        return text, 0
    count = 0

    def sub(pattern, repl, s):
        nonlocal count
        s, n = pattern.subn(repl, s)
        count += n
        return s

    text = sub(_PRIVATE_KEY, "[hidden: private key]", text)
    for pat in _TOKENS:
        text = sub(pat, "[hidden: key]", text)
    text = sub(_LABELLED, lambda m: f"{m.group(1)}{m.group(2)}[hidden]", text)

    def card(m):
        nonlocal count
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            count += 1
            return "[hidden: card number]"
        return m.group(0)

    text = _CARD.sub(card, text)
    text = sub(_SIN, "[hidden: ID number]", text)
    return text, count


_SKIP_KEYS = {"type", "id", "name", "tool_use_id", "media_type"}


def _scrub(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)[0]
    if isinstance(obj, list):
        return [_scrub(x) for x in obj]
    if isinstance(obj, dict):
        if obj.get("type") == "image":
            return obj
        return {k: (v if k in _SKIP_KEYS else _scrub(v)) for k, v in obj.items()}
    return obj


def _strip_images(obj: Any) -> Any:
    note = "[A picture was attached, but the person has not allowed pictures to be sent to the cloud AI. Ask them to describe it or type any error text.]"
    if isinstance(obj, list):
        return [{"type": "text", "text": note} if isinstance(x, dict) and x.get("type") == "image" else _strip_images(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _strip_images(v) for k, v in obj.items()}
    return obj


# ---------------------------------------------------------------- the gate
class ConsentGate(AIProvider):
    """Sits in front of a cloud AI. Refuses until consent, masks secrets, and holds back pictures."""

    def __init__(self, inner: AIProvider, settings_path: Optional[Path] = None):
        self.inner = inner
        self._path = settings_path

    name = property(lambda self: self.inner.name)
    model = property(lambda self: self.inner.model)
    source = property(lambda self: self.inner.source)
    is_paid = property(lambda self: self.inner.is_paid)

    @property
    def supports_vision(self) -> bool:
        return bool(getattr(self.inner, "supports_vision", False)) and load(self._path)["send_images"] and consent_given(self._path)

    def health_check(self) -> HealthStatus:
        return self.inner.health_check()

    def chat(self, messages, tools=None, system_prompt=None) -> ProviderResponse:
        if getattr(self.inner, "source", "cloud") != "cloud":
            return self.inner.chat(messages, tools=tools, system_prompt=system_prompt)
        if not consent_given(self._path):
            return ProviderResponse(provider=self.name, model=self.model, source=self.source, error_code="consent_required",
                                    error_message="Please review and accept how Pingpal uses the cloud AI first (Account > Privacy).")
        safe = _scrub(copy.deepcopy(messages))
        if not load(self._path)["send_images"]:
            safe = _strip_images(safe)
        prompt = redact(system_prompt)[0] if system_prompt else system_prompt
        return self.inner.chat(safe, tools=tools, system_prompt=prompt)


def is_cloud(provider: Any) -> bool:
    return getattr(provider, "source", "local") == "cloud"


def consent_required(provider: Any, path: Optional[Path] = None) -> bool:
    return is_cloud(provider) and not consent_given(path)


# ---------------------------------------------------------------- files
def tighten_permissions(paths: List[Path]) -> int:
    """Make Pingpal's data readable by this user only (no-op where the OS doesn't support it)."""
    done = 0
    for p in paths:
        try:
            p = Path(p)
            if p.is_dir():
                os.chmod(p, 0o700)
                done += 1
            elif p.is_file():
                os.chmod(p, stat.S_IRUSR | stat.S_IWUSR)
                done += 1
        except OSError:
            pass
    return done


# ---------------------------------------------------------------- export / delete
def export_all(chat_db: Any, store: Any, profile: Dict[str, Any], path: Optional[Path] = None) -> Dict[str, Any]:
    """Everything Pingpal keeps about the person. Never includes the API key."""
    return {
        "exported_at": _now(),
        "profile": profile,
        "privacy": load(path),
        "conversations": chat_db.export_conversations(),
        "action_log": chat_db.get_audit_log(limit=5000),
        "contacts": store.list_contacts(),
        "company_notes": [{"title": d.get("title"), "created": d.get("created")} for d in store.list_docs()],
        "notes": store.list_notes(),
        "routines": store.list_routines(),
        "reminders": store.list_reminders(),
    }


def delete_data(scope: str, chat_db: Any, store: Any, upload_dir: Path, profile_path: Path,
                privacy_path: Optional[Path] = None, on_clear_memory: Optional[Callable[[], None]] = None) -> Dict[str, Any]:
    """scope 'history' = chats and pictures. scope 'everything' = also actions log, contacts, notes, reminders, profile, consent."""
    if scope not in ("history", "everything"):
        raise ValueError("scope must be history or everything")
    removed = chat_db.wipe(include_activity=(scope == "everything"))
    pictures = 0
    try:
        for p in Path(upload_dir).iterdir():
            if p.is_file():
                p.unlink(missing_ok=True)
                pictures += 1
    except OSError:
        pass
    if on_clear_memory:
        on_clear_memory()
    result = {"scope": scope, "messages": removed, "pictures": pictures}
    if scope == "everything":
        result.update(store.wipe())
        for p in (Path(profile_path), Path(privacy_path or PRIVACY_PATH)):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
    return result
