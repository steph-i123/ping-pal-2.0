"""
Start Pingpal at login as the side bubble. Turned on and off only by the person, from the
Account page (never by the AI). Writes one small file in the user's own login-items location.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from xml.sax.saxutils import escape

LABEL = "com.pingpal.app"


def _os_key(platform: Optional[str] = None) -> str:
    p = platform or sys.platform
    if p == "darwin":
        return "darwin"
    if p.startswith("win"):
        return "windows"
    return "linux"


def _safe_path(value: str) -> str:
    if any(ch in value for ch in ('"', "\n", "\r", "%", "$", "`")):
        raise ValueError("This folder's name has characters I can't safely use for start-at-login. Move Pingpal to a simpler folder.")
    return value


def _target(os_key: str, home: Path, appdata: Optional[str]) -> Path:
    if os_key == "darwin":
        return home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    if os_key == "windows":
        base = Path(appdata) if appdata else home / "AppData" / "Roaming"
        return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Pingpal.cmd"
    return home / ".config" / "autostart" / "pingpal.desktop"


def _content(os_key: str, python: str, desktop_py: str, workdir: str) -> str:
    python, desktop_py, workdir = _safe_path(python), _safe_path(desktop_py), _safe_path(workdir)
    if os_key == "darwin":
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            f"<key>Label</key><string>{LABEL}</string>\n"
            f"<key>ProgramArguments</key><array><string>{escape(python)}</string><string>{escape(desktop_py)}</string><string>--widget</string></array>\n"
            f"<key>WorkingDirectory</key><string>{escape(workdir)}</string>\n"
            "<key>EnvironmentVariables</key><dict><key>PINGPAL_REQUIRE_NATIVE</key><string>1</string></dict>\n"
            "<key>RunAtLoad</key><true/>\n</dict></plist>\n"
        )
    if os_key == "windows":
        pyw = python[:-10] + "pythonw.exe" if python.lower().endswith("python.exe") and os.path.exists(python[:-10] + "pythonw.exe") else python
        return f'@echo off\r\ncd /d "{workdir}"\r\nset PINGPAL_REQUIRE_NATIVE=1\r\nstart "" "{pyw}" "{desktop_py}" --widget\r\n'
    return ("[Desktop Entry]\nType=Application\nName=Pingpal\nComment=Your IT helper\n"
            f'Exec=env PINGPAL_REQUIRE_NATIVE=1 "{python}" "{desktop_py}" --widget\n'
            f'Path={workdir}\nX-GNOME-Autostart-enabled=true\n')


def status(home: Optional[Path] = None, platform: Optional[str] = None, appdata: Optional[str] = None) -> Dict[str, Any]:
    key = _os_key(platform)
    path = _target(key, Path(home or Path.home()), appdata or os.environ.get("APPDATA"))
    return {"enabled": path.exists(), "os": key, "path": str(path)}


def enable(project_dir: Optional[Path] = None, home: Optional[Path] = None, platform: Optional[str] = None,
           python: Optional[str] = None, appdata: Optional[str] = None) -> Dict[str, Any]:
    key = _os_key(platform)
    project = Path(project_dir or Path(__file__).resolve().parent.parent).resolve()
    desktop_py = project / "desktop.py"
    if not desktop_py.exists():
        return {"success": False, "error": "I couldn't find desktop.py to start at login."}
    try:
        text = _content(key, python or sys.executable, str(desktop_py), str(project))
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    path = _target(key, Path(home or Path.home()), appdata or os.environ.get("APPDATA"))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
    except OSError:
        return {"success": False, "error": "I couldn't save the start-at-login file."}
    note = "Pingpal will start as the side bubble the next time you log in."
    if key == "darwin":
        note += " (macOS may ask you to allow it under System Settings > General > Login Items.)"
    return {"success": True, "enabled": True, "path": str(path), "message": note}


def disable(home: Optional[Path] = None, platform: Optional[str] = None, appdata: Optional[str] = None) -> Dict[str, Any]:
    key = _os_key(platform)
    path = _target(key, Path(home or Path.home()), appdata or os.environ.get("APPDATA"))
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return {"success": False, "error": "I couldn't remove the start-at-login file."}
    return {"success": True, "enabled": False, "message": "Pingpal will no longer start at login."}
