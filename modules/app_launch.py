"""
Launch a discovered application on Windows or Linux and verify with evidence.

macOS has its own AppleScript-based launcher in light_fixes.py. Here we launch
via the OS's own mechanism (Start Menu shortcut, Store app id, .desktop file)
using argument lists only, then look for real evidence: a process that did not
exist before the launch, or a running process whose name matches the app.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Any, Callable, Dict, List, Optional, Set

import psutil

from modules.app_resolver import discover_installed_applications, normalize_app_name

_APP_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]+![A-Za-z0-9_.\-]+$")
_DESKTOP_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _pids() -> Set[int]:
    return {p.pid for p in psutil.process_iter()}


def _new_process_names(before: Set[int], started_at: float) -> List[str]:
    names = []
    for proc in psutil.process_iter(["pid", "name", "create_time"]):
        info = proc.info
        if info["pid"] in before:
            continue
        if (info.get("create_time") or 0) >= started_at - 1.0:
            names.append(str(info.get("name") or ""))
    return [n for n in names if n]


def _running_name_match(display_name: str) -> Optional[str]:
    tokens = [t for t in normalize_app_name(display_name).split() if len(t) >= 4]
    if not tokens:
        return None
    for proc in psutil.process_iter(["name"]):
        pname = str(proc.info.get("name") or "").lower()
        if pname and any(tok in pname for tok in tokens):
            return pname
    return None


def _find_record(resolved_path: Optional[str], resolved_name: str) -> Optional[Dict[str, str]]:
    for app in discover_installed_applications():
        if resolved_path and app.get("path") == resolved_path:
            return app
    norm = normalize_app_name(resolved_name)
    for app in discover_installed_applications():
        if app.get("normalized_name") == norm:
            return app
    return None


def _start(record: Dict[str, str], os_key: str) -> Optional[str]:
    """Ask the OS to start the app. Returns an error string, or None if the request was made."""
    kind = record.get("launch_kind")
    try:
        if os_key == "windows":
            if kind == "packaged":
                app_id = record.get("app_id") or ""
                if not _APP_ID_RE.match(app_id):
                    return "That app has an unexpected identifier, so I won't launch it."
                subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id])
                return None
            path = record.get("path") or ""
            if kind == "shortcut" and path.lower().endswith(".lnk") and os.path.exists(path):
                os.startfile(path)  # type: ignore[attr-defined]
                return None
            return "I couldn't find that app's shortcut."
        if kind == "desktop":
            desktop_id = record.get("desktop_id") or ""
            if _DESKTOP_ID_RE.match(desktop_id):
                for cmd in (["gtk-launch", desktop_id], ["gio", "launch", record.get("path") or ""]):
                    try:
                        proc = subprocess.run(cmd, capture_output=True, timeout=10)
                        if proc.returncode == 0:
                            return None
                    except FileNotFoundError:
                        continue
            return "I couldn't start that app from its launcher."
    except Exception as exc:  # pragma: no cover
        return f"The system could not start it ({type(exc).__name__})."
    return "I don't know how to launch that kind of app here."


def launch_discovered_app(
    resolved_name: str,
    resolved_path: Optional[str],
    *,
    os_key: str,
    wait_seconds: float = 8.0,
    poll_seconds: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    record = _find_record(resolved_path, resolved_name)
    if not record:
        return {"success": False, "app_name": resolved_name, "verification": "not_verified",
                "error": f"I couldn't find how to launch {resolved_name}.", "warnings": []}

    before = _pids()
    started = time.time()
    err = _start(record, os_key)
    if err:
        return {"success": False, "app_name": resolved_name, "verification": "not_verified",
                "error": err, "warnings": []}

    deadline = started + wait_seconds
    while True:
        fresh = _new_process_names(before, started)
        if fresh:
            return {"success": True, "app_name": resolved_name, "verification": "new_process_detected",
                    "evidence": fresh[:3],
                    "message": f"Opened {resolved_name} (a new process started: {fresh[0]}).", "warnings": []}
        if time.time() >= deadline:
            break
        sleep(poll_seconds)

    already = _running_name_match(resolved_name)
    if already:
        return {"success": True, "app_name": resolved_name, "verification": "already_running",
                "evidence": [already],
                "message": (f"{resolved_name} is running ({already}). I asked the system to bring it "
                            "forward — if you don't see it, check your taskbar."),
                "warnings": []}
    return {"success": False, "app_name": resolved_name, "verification": "not_verified",
            "error": f"I asked the system to open {resolved_name}, but I couldn't confirm it started.",
            "warnings": ["Check your taskbar or Start menu, and tell me if it didn't open."]}
