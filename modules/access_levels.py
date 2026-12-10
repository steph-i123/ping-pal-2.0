"""What the person has chosen to let Pingpal do on its own. Saved on this computer only."""
from __future__ import annotations

import json
import os
from pathlib import Path

PATH = Path(os.environ.get("PINGPAL_ACCESS_FILE", "data/access_levels.json"))
FIX_MODES = ("ask", "auto_safe")
DEFAULTS = {"fix_mode": "ask", "email_mode": "draft_only"}


def get() -> dict:
    try:
        data = json.loads(PATH.read_text())
    except Exception:
        data = {}
    out = dict(DEFAULTS)
    if data.get("fix_mode") in FIX_MODES:
        out["fix_mode"] = data["fix_mode"]
    return out   # email stays draft-only: Pingpal has no way to send email


def set_fix_mode(mode: str) -> dict:
    if mode not in FIX_MODES:
        raise ValueError("fix_mode must be 'ask' or 'auto_safe'")
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps({"fix_mode": mode}))
    return get()
