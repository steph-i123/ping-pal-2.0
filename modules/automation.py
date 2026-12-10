"""Lets Claude control apps on this computer with a short script it writes itself (AppleScript on a Mac,
PowerShell on Windows), so Pingpal isn't limited to a fixed list of tools.

This is NOT an open shell. Every script is shown to the person in plain words and needs a yes first,
runs with a short time limit, can't contain the dangerous things in BLOCKED, and is written to the action log.
The block list is a guard rail, not a sandbox: the yes from the person is the real safety.
Turn it off completely with PINGPAL_ALLOW_AUTOMATION=false in .env."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import Any, Dict, Optional, Tuple

MAX_SCRIPT_CHARS = 4000
TIMEOUT_SECONDS = 30

# (pattern, plain-words reason). Matched case-insensitively against the whole script.
BLOCKED = [
    (r"\bsudo\b|administrator privileges|\bsu\s+-", "needs administrator rights"),
    (r"\brm\s+-|\brm\s+/|\brmdir\b|\bunlink\b|\bshred\b", "deletes files from the command line"),
    (r"\bmkfs\b|\bdiskutil\b|\bdd\s+if=|\bformat-volume\b|\bclear-disk\b|\bformat\s+[a-z]:", "erases or formats disks"),
    (r"\bempty\s+(the\s+)?trash\b|\bshut\s*down\b|\brestart\s+(computer|mac)|\blog\s*out\b|\bstop-computer\b|\brestart-computer\b",
     "shuts down, restarts, logs out or empties the Trash"),
    (r"\bkeychain\b|\bsecurity\s+(find|add|delete|dump)|password|passwd|\bcredential", "touches passwords or the keychain"),
    (r"\blaunchctl\b|\blaunchd\b|\bdefaults\s+(write|delete)|\bcsrutil\b|\bspctl\b|\btccutil\b|\bnvram\b|\bpmset\b",
     "changes system settings or security"),
    (r"\bcurl\b|\bwget\b|invoke-webrequest|invoke-restmethod|downloadstring|downloadfile|\bnc\s+-|\bssh\b|\bscp\b",
     "downloads or sends data over the network"),
    (r"\|\s*(sh|bash|zsh)\b|\beval\b|invoke-expression|\biex\b|-encodedcommand|frombase64string|base64\s+(-d|--decode)",
     "runs hidden or downloaded code"),
    (r"\bchmod\b|\bchown\b|set-executionpolicy|\breg\s+(add|delete)\b|\bnet\s+user\b|\bvssadmin\b|\bcipher\s+/w|\bset-acl\b",
     "changes permissions or accounts"),
    (r"remove-item\b[^\n]*-recurse|\bdel\s+/[sfq]|\brd\s+/s|\bremove-item\s+[a-z]:\\\\?\s*$",
     "deletes folders in bulk"),
    (r"send\s+(the\s+)?(message|email|mail)\b|\bsend\s+m\b|\.send\(\)|send-mailmessage|\bsend\s+outgoing\b",
     "sends a message for you (Pingpal only drafts)"),
]


def allowed() -> bool:
    return os.environ.get("PINGPAL_ALLOW_AUTOMATION", "true").strip().lower() not in ("0", "false", "no", "off")


def language_for_os(platform: Optional[str] = None) -> Optional[str]:
    p = (platform or sys.platform).lower()
    if p in ("darwin", "macos", "mac", "osx", "mac os x") or p.startswith("mac"):
        return "applescript"
    if p.startswith("win"):
        return "powershell"
    return None


def check_script(language: str, script: str, platform: Optional[str] = None) -> Tuple[bool, str]:
    if not allowed():
        return False, "Computer automation is switched off in this copy of Pingpal."
    expected = language_for_os(platform)
    if expected is None:
        return False, "Automation scripts aren't supported on this kind of computer yet."
    if (language or "").lower() != expected:
        return False, f"On this computer the script must be {expected}."
    script = (script or "").strip()
    if not script:
        return False, "No script was given."
    if len(script) > MAX_SCRIPT_CHARS:
        return False, "That script is too long. Break the job into smaller steps."
    for pattern, reason in BLOCKED:
        if re.search(pattern, script, re.IGNORECASE):
            return False, f"I won't run that script because it {reason}."
    return True, ""


# Words that change something. A script claiming to only read must contain none of them (Mac only).
_WRITE_WORDS = re.compile(
    r"\b(make|delete|move|duplicate|close|quit|keystroke|key\s+code|click|do\s+shell\s+script|save|export|import|launch|"
    r"activate|open|print|eject|reveal|select|set\s+(the\s+)?\w+\s+of|add|remove|create|write|append|"
    r"play|pause|mount|unmount|run\s+script|load\s+script|perform)\b", re.IGNORECASE)


def is_read_only(language: str, script: str, declared: bool, platform: Optional[str] = None) -> bool:
    """True only when the script was declared read-only AND passes the checks AND has no change-making words.
    Windows scripts always ask first (no reliable read-only test there yet)."""
    if not declared or language_for_os(platform) != "applescript" or (language or "").lower() != "applescript":
        return False
    if not check_script(language, script, platform)[0]:
        return False
    return not _WRITE_WORDS.search(script or "")


def _permission_hint(stderr: str) -> str:
    low = (stderr or "").lower()
    if "-1743" in low or "not authorized" in low or "not allowed assistive" in low or "-25211" in low:
        return (" macOS is blocking this. Open System Settings > Privacy & Security > Automation (or Accessibility), "
                "turn on Terminal (or Python) for the app involved, then ask again.")
    return ""


def run_automation(language: str, script: str, explanation: str = "", platform: Optional[str] = None,
                   run=None) -> Dict[str, Any]:
    op = "run_automation"
    ok, why = check_script(language, script, platform)
    if not ok:
        return {"success": False, "operation": op, "read_only": False, "error": why, "warnings": []}
    run = run or subprocess.run
    lang = language_for_os(platform)
    if lang == "applescript":
        cmd = ["/usr/bin/osascript", "-"]
    else:
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", "-"]
    try:
        proc = run(cmd, input=script, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return {"success": False, "operation": op, "read_only": False,
                "error": f"The script took longer than {TIMEOUT_SECONDS} seconds, so I stopped it.", "warnings": []}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "operation": op, "read_only": False,
                "error": f"I couldn't start the script ({type(exc).__name__}).", "warnings": []}
    out = (proc.stdout or "").strip()[:3000]
    err = (proc.stderr or "").strip()[:600]
    if proc.returncode != 0:
        return {"success": False, "operation": op, "read_only": False, "exit_code": proc.returncode,
                "output": out, "error": (err or "The script reported an error.") + _permission_hint(err), "warnings": []}
    return {
        "success": True, "operation": op, "read_only": False, "exit_code": 0, "output": out,
        "verified": False,   # the script finishing is not proof it did what was wanted: read the result back
        "message": (out[:300] or (explanation or "The script ran without errors.")),
        "warnings": ["The script finished without errors, but that alone doesn't prove the change happened. "
                     "Check by reading it back before saying it worked."],
    }
