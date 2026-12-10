"""
Switching the AI "brain" from inside the app, safely.

* The API key is written only to the local .env file (owner-only permissions) and is never
  returned by any endpoint, logged, or shown again.
* Nothing is saved unless a tiny real test call succeeds first.
* Paid use needs an explicit "I understand this costs money" confirmation.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from config import Config

logger = logging.getLogger(__name__)

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
_KEY_RE = re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,300}$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9_.:\-/]{1,80}$")
_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

CLAUDE_MODELS = {
    "claude-haiku-5-5": "Haiku: fast and lowest cost (recommended to start)",
    "claude-sonnet-5-5": "Sonnet: smarter, costs more",
}
DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"


def valid_api_key(key: Any) -> bool:
    return isinstance(key, str) and bool(_KEY_RE.match(key.strip()))


def valid_model(model: Any) -> bool:
    return isinstance(model, str) and bool(_MODEL_RE.match(model.strip()))


def update_env_file(updates: Dict[str, str], path: Optional[Path] = None) -> None:
    """Set KEY=value lines in .env, keeping everything else. Atomic, owner-only."""
    path = Path(path or ENV_PATH)
    for k, v in updates.items():
        if not _ENV_KEY_RE.match(k) or any(c in str(v) for c in "\r\n\x00"):
            raise ValueError("Refusing to write an unsafe setting.")
    lines: List[str] = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(updates)
    out: List[str] = []
    for line in lines:
        m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=", line)
        if m and m.group(1) in remaining:
            out.append(f"{m.group(1)}={remaining.pop(m.group(1))}")
        else:
            out.append(line)
    for k, v in remaining.items():
        out.append(f"{k}={v}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def key_saved() -> bool:
    return valid_api_key(getattr(Config, "ANTHROPIC_API_KEY", None) or "")


def _snapshot() -> Dict[str, Any]:
    return {k: getattr(Config, k, None) for k in ("AI_PROVIDER", "ALLOW_PAID_PROVIDER", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "AI_MODEL", "AI_FALLBACK_PROVIDER")}


def _restore(snap: Dict[str, Any]) -> None:
    for k, v in snap.items():
        setattr(Config, k, v)


def _probe(provider: Any) -> Optional[str]:
    """One tiny real request. Returns an error message, or None if it worked."""
    try:
        resp = provider.chat([{"role": "user", "content": "Reply with the single word: ready"}],
                             tools=None, system_prompt="Connectivity test. Reply briefly.")
    except Exception:
        return "The AI did not answer."
    if getattr(resp, "error_code", None):
        return getattr(resp, "error_message", None) or "The AI returned an error."
    return None


def switch_to_claude(handler: Any, api_key: Optional[str], model: Optional[str], accept_cost: bool,
                     create_provider: Callable[..., Any], env_path: Optional[Path] = None,
                     offline_fallback: bool = True, allow_images: bool = False) -> Dict[str, Any]:
    if not accept_cost:
        return {"success": False, "error": "Please tick the box to confirm you understand Claude is a paid service and your messages are sent to Anthropic."}
    key = (api_key or "").strip() or (getattr(Config, "ANTHROPIC_API_KEY", None) or "")
    if not valid_api_key(key):
        return {"success": False, "error": "That doesn't look like an Anthropic API key (it starts with sk-ant-)."}
    model = (model or DEFAULT_CLAUDE_MODEL).strip()
    if not valid_model(model):
        return {"success": False, "error": "That model name has characters I can't use."}

    snap = _snapshot()
    try:
        Config.AI_PROVIDER, Config.ALLOW_PAID_PROVIDER = "anthropic", True
        Config.ANTHROPIC_API_KEY, Config.ANTHROPIC_MODEL = key, model
        Config.AI_FALLBACK_PROVIDER = "ollama" if offline_fallback else "none"
        names = [t["name"] for t in handler.tools.openai_tools()]
        try:
            provider = create_provider(provider_name="anthropic", allowed_tool_names=names)
        except Exception as exc:
            _restore(snap)
            msg = "The Claude connection library isn't installed. Run: pip install -r requirements.txt" if isinstance(exc, ImportError) else "I couldn't set up Claude with those details."
            return {"success": False, "error": msg}
        # Test Claude itself. If the stand-in local brain answered instead, a bad key would look fine.
        inner = getattr(provider, "primary", provider)
        inner = getattr(inner, "inner", inner)   # past the consent gate: ticking the box is the consent
        problem = _probe(inner)
        if problem:
            _restore(snap)
            return {"success": False, "error": "Claude didn't accept that: " + problem + " Check the key and try again. Nothing was changed."}
        update_env_file({"AI_PROVIDER": "anthropic", "ALLOW_PAID_PROVIDER": "true",
                         "ANTHROPIC_API_KEY": key, "ANTHROPIC_MODEL": model,
                         "AI_FALLBACK_PROVIDER": "ollama" if offline_fallback else "none"}, env_path)
    except Exception:
        _restore(snap)
        logger.exception("switch_to_claude failed")
        return {"success": False, "error": "Something went wrong and nothing was changed."}
    from modules import privacy
    privacy.record_consent(send_images=allow_images)
    handler.provider = handler.openai = provider
    extra = " If the internet drops, it will switch to the local brain automatically." if offline_fallback else ""
    return {"success": True, "message": f"Pingpal is now using Claude ({model}). Your key was saved on this computer only." + extra}


def switch_to_ollama(handler: Any, model: Optional[str], create_provider: Callable[..., Any],
                     env_path: Optional[Path] = None) -> Dict[str, Any]:
    if model and not valid_model(model):
        return {"success": False, "error": "That model name has characters I can't use."}
    snap = _snapshot()
    try:
        Config.AI_PROVIDER, Config.ALLOW_PAID_PROVIDER, Config.AI_FALLBACK_PROVIDER = "ollama", False, "none"
        if model:
            Config.AI_MODEL = model.strip()
        names = [t["name"] for t in handler.tools.openai_tools()]
        provider = create_provider(provider_name="ollama", allowed_tool_names=names)
        updates = {"AI_PROVIDER": "ollama", "ALLOW_PAID_PROVIDER": "false", "AI_FALLBACK_PROVIDER": "none"}
        if model:
            updates["AI_MODEL"] = model.strip()
        update_env_file(updates, env_path)
    except Exception:
        _restore(snap)
        return {"success": False, "error": "I couldn't switch back to the local brain."}
    handler.provider = handler.openai = provider
    return {"success": True, "message": "Pingpal is now using the free local brain (Ollama). Paid AI is off."}
