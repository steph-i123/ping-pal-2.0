"""Native desktop notifications, so a reminder shows even when Pingpal's window is hidden or minimised.

Uses each system's own notifier with argument lists (no shell strings). Best effort: it never raises,
and returns whether the system accepted the request, not whether the person saw it."""
from __future__ import annotations

import logging
import os
import platform
import subprocess
from typing import Callable, Optional

logger = logging.getLogger(__name__)

_MAC_SCRIPT = [
    "-e", "on run argv",
    "-e", 'display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"',
    "-e", "end run",
]
_WIN_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing;"
    "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information;"
    "$n.Visible = $true; $n.ShowBalloonTip(10000, $env:PP_TITLE, $env:PP_BODY, 'Info'); Start-Sleep -Seconds 11; $n.Dispose()"
)


def _clean(text: str, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def notify(title: str, message: str, run: Optional[Callable] = None) -> bool:
    if os.environ.get("PINGPAL_NO_NOTIFY"):   # tests and previews must not pop real notifications
        return False
    title, message = _clean(title, 80) or "Pingpal", _clean(message, 240)
    run = run or subprocess.run
    system = platform.system().lower()
    try:
        if system == "darwin":
            try:   # a sound that doesn't depend on notification permissions
                subprocess.Popen(["/usr/bin/afplay", "/System/Library/Sounds/Glass.aiff"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:  # noqa: BLE001
                pass
            return run(["osascript", *_MAC_SCRIPT, title, message], capture_output=True, timeout=10).returncode == 0
        if system == "windows":
            env = {**os.environ, "PP_TITLE": title, "PP_BODY": message}
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", _WIN_SCRIPT], env=env)
            return True
        return run(["notify-send", title, message], capture_output=True, timeout=10).returncode == 0
    except Exception:  # noqa: BLE001
        logger.info("Desktop notification unavailable", exc_info=True)
        return False
