"""
Stage-1 light fixes: reversible, user-owned, approval-required.

Pingpal will not touch protected system processes, disks, firmware,
or anything that needs a deep OS repair. That's stage two.
"""
from __future__ import annotations

import getpass
import os
import platform
import re
import shlex
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import psutil

from modules.app_resolver import (
    application_discovery_counts,
    discover_installed_applications,
    find_app_mention_in_text,
    normalize_app_name,
    resolve_application,
)

import logging

logger = logging.getLogger(__name__)


def _os_key() -> str:
    system = platform.system().lower()
    if system == "darwin":
        return "darwin"
    if system == "windows":
        return "windows"
    return "linux"


# Tools that change the machine — still require approval in the chat loop.
LIGHT_MUTATING_TOOLS = frozenset(
    {
        "clear_user_temp_files",
        "flush_dns_cache",
        "renew_network_lease",
        "restart_print_service",
        "clear_print_queue",
        "restart_application",
        "open_application",
        "open_browser_tab",
        "close_application",
        "run_user_command",
        "set_reminder",
        "draft_email",
        "draft_teams_message",
        "print_test_page",
        "print_file",
        "print_text",
        "open_file",
        "save_note",
        "save_routine",
        "set_focus",
    }
)

_PROTECTED = {
    # macOS
    "kernel",
    "kernel_task",
    "launchd",
    "windowserver",
    "loginwindow",
    "cfprefsd",
    "syspolicyd",
    "securityd",
    "opendirectoryd",
    # Windows
    "csrss",
    "csrss.exe",
    "smss",
    "smss.exe",
    "wininit",
    "wininit.exe",
    "winlogon",
    "winlogon.exe",
    "lsass",
    "lsass.exe",
    "services",
    "services.exe",
    "svchost",
    "svchost.exe",
    "system",
    "registry",
    # Linux
    "systemd",
    "init",
    "kthreadd",
}

# Aliases / OS-specific special handling only. Generic app recognition comes
# from verb extraction + installed-app discovery, not this dictionary.
_KNOWN_APPS: Dict[str, Dict[str, str]] = {
    "chrome": {"match": "chrome", "darwin": "Google Chrome", "windows": "chrome.exe", "linux": "google-chrome"},
    "google chrome": {"match": "chrome", "darwin": "Google Chrome", "windows": "chrome.exe", "linux": "google-chrome"},
    "vscode": {"match": "code", "darwin": "Visual Studio Code", "windows": "Code.exe", "linux": "code"},
    "vs code": {"match": "code", "darwin": "Visual Studio Code", "windows": "Code.exe", "linux": "code"},
    "visual studio code": {"match": "code", "darwin": "Visual Studio Code", "windows": "Code.exe", "linux": "code"},
    "code": {"match": "code", "darwin": "Visual Studio Code", "windows": "Code.exe", "linux": "code"},
    "settings": {
        "match": "system settings",
        "darwin": "System Settings",
        "windows": "ms-settings:",
        "linux": "gnome-control-center",
        "url": "x-apple.systempreferences:",
        "bundle": "com.apple.systempreferences",
    },
    "system settings": {
        "match": "system settings",
        "darwin": "System Settings",
        "windows": "ms-settings:",
        "linux": "gnome-control-center",
        "url": "x-apple.systempreferences:",
        "bundle": "com.apple.systempreferences",
    },
    "preferences": {
        "match": "system settings",
        "darwin": "System Settings",
        "windows": "ms-settings:",
        "linux": "gnome-control-center",
        "url": "x-apple.systempreferences:",
        "bundle": "com.apple.systempreferences",
    },
    "system preferences": {
        "match": "system preferences",
        "darwin": "System Settings",
        "windows": "ms-settings:",
        "linux": "gnome-control-center",
        "url": "x-apple.systempreferences:",
        "bundle": "com.apple.systempreferences",
    },
}

_VERB_TARGET = re.compile(
    r"\b(?:open|launch|start(?:\s+up)?|bring\s+up|fire\s+up|restart|force[\s-]?quit|close|quit|exit)\s+"
    r"(?:the\s+)?(?:whatever\s+)?(?:app(?:lication)?\s+)?(?:(?:is\s+)?called\s+)?"
    r"(?:['\"]([^'\"]{1,80})['\"]|"
    r"([A-Za-z0-9][A-Za-z0-9+._&'()-]*(?:\s+[A-Za-z0-9][A-Za-z0-9+._&'()-]*){0,7}))",
    re.I,
)
_TRAILING_FLUFF = re.compile(
    r"[\s,]+(please|for me|now|again|real quick|thanks|on my (?:mac|pc|computer|laptop)"
    r"|and (?:then|go|open).*)\s*$",
    re.I,
)
_LEADING_APP_FLUFF = re.compile(r"^(?:the\s+|a\s+|an\s+|my\s+|new\s+)+", re.I)
_TRAILING_APP_FLUFF = re.compile(
    r"\s+(?:app|application|window|windows|tab|tabs|please|for me)$",
    re.I,
)
_NOT_AN_APP = re.compile(
    r"^(a\s+|the\s+|this\s+|that\s+)?(new\s+)?(tab|window|windows)$|"
    r"^(the\s+)?(browser|internet|website|link|url|command|it|this|that)$",
    re.I,
)
_NEW_TAB = re.compile(r"\b((a\s+)?new\s+tab|another\s+tab|open\s+(a\s+)?tab)\b", re.I)
_NEW_WINDOW = re.compile(
    r"\b((a\s+)?new\s+window|another\s+window|extra\s+window|new\s+\w+\s+window)\b",
    re.I,
)
_CLOSE_WINDOW = re.compile(
    r"\b(close|shut)\s+(this\s+|the\s+|a\s+|front\s+)?window\b",
    re.I,
)
_CLOSE_APP = re.compile(r"\b(close|quit|exit)\b", re.I)
_CHAT_HOST_APPS = frozenset({"cursor", "code", "visual studio code", "terminal", "iterm"})
_URL = re.compile(r"https?://[^\s]+|(?:www\.)[a-z0-9.-]+\.[a-z]{2,}", re.I)
_BACKTICK_CMD = re.compile(r"`([^`]+)`")
_RUN_COMMAND = re.compile(
    r"\b(?:run|execute)\s+(?:this\s+|the\s+)?(?:command\s+)?[:\-]?\s*(.+)$",
    re.I,
)
_ALLOWED_COMMAND_BINS = frozenset(
    {
        "ping",
        "traceroute",
        "tracert",
        "nslookup",
        "ifconfig",
        "ipconfig",
        "ip",
        "netstat",
        "scutil",
        "networksetup",
        "ps",
        "df",
        "ls",
        "cat",
        "echo",
        "uname",
        "hostname",
        "whoami",
        "pwd",
        "sw_vers",
        "system_profiler",
        "systeminfo",
        "vm_stat",
        "pmset",
        "lpstat",
        "open",
        "uptime",
        "top",
        "ioreg",
        "dscacheutil",
        "tasklist",
        "dir",
        "ver",
        "free",
        "ss",
        "nmcli",
    }
)
_BLOCKED_COMMAND_BINS = frozenset(
    {
        "rm",
        "dd",
        "mkfs",
        "fdisk",
        "diskpart",
        "format",
        "chmod",
        "chown",
        "sudo",
        "su",
        "kill",
        "killall",
        "pkill",
        "wget",
        "curl",
        "nc",
        "netcat",
        "ssh",
        "scp",
        "bash",
        "sh",
        "zsh",
        "python",
        "python3",
        "perl",
        "ruby",
        "osascript",
        "launchctl",
        "reg",
        "powershell",
        "pwsh",
        "cmd",
        "eval",
        "chmod",
    }
)
_UNSAFE_COMMAND_CHARS = re.compile(r"[;|`$<>]|&&|\|\||\n")


def _clean_app_target(raw: str) -> str:
    key = re.sub(r"\s+", " ", (raw or "").strip())
    key = _TRAILING_FLUFF.sub("", key).strip(" .\"'")
    key = re.sub(
        r"^(?:(?:a|the|an|my|new)\s+)*(?:tab|window)s?\s+(?:on|in|for|with)\s+",
        "",
        key,
        flags=re.I,
    )
    for _ in range(3):
        nxt = _LEADING_APP_FLUFF.sub("", key).strip()
        nxt = _TRAILING_APP_FLUFF.sub("", nxt).strip()
        if nxt == key:
            break
        key = nxt
    return key


def _installed_app_names() -> List[str]:
    return [app["display_name"] for app in discover_installed_applications()]


def _match_installed_app(raw: str) -> Optional[str]:
    resolved = resolve_application(raw)
    if resolved.get("success"):
        return resolved.get("resolved_name")
    return None


def _app_info(app_name: str) -> Optional[Dict[str, str]]:
    lower = (app_name or "").strip().lower()
    if not lower:
        return None
    if lower in _KNOWN_APPS:
        return _KNOWN_APPS[lower]
    for info in _KNOWN_APPS.values():
        if (info.get("darwin") or "").lower() == lower:
            return info
        if (info.get("match") or "").lower() == lower:
            return info
    return None


def _canonical_app_name(raw: str) -> Optional[str]:
    key = _clean_app_target(raw)
    if not key or _NOT_AN_APP.match(key):
        return None
    if is_protected_process(key):
        return None
    info = _app_info(key)
    if info:
        os_key = _os_key()
        return info.get(os_key) or info.get("darwin") or key
    installed = _match_installed_app(key)
    return installed or key


def extract_requested_app(message: str) -> Optional[str]:
    """Pull the app target from the user's action phrase, not a preset list."""
    text = (message or "").strip()
    if not text:
        return None
    verb = _VERB_TARGET.search(text)
    if not verb:
        return None
    return _canonical_app_name(verb.group(1) or verb.group(2) or "")


def extract_app_name(message: str) -> Optional[str]:
    text = (message or "").strip()
    if not text:
        return None
    named = extract_requested_app(text)
    if named:
        return named
    mentioned = find_app_mention_in_text(text)
    if mentioned:
        return _canonical_app_name(mentioned)
    lower = text.lower()
    for key in sorted(_KNOWN_APPS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", lower):
            return _canonical_app_name(key)
    return None


def extract_url(message: str) -> Optional[str]:
    text = message or ""
    match = _URL.search(text)
    if match:
        raw = match.group(0).rstrip(".,)")
        if not raw.lower().startswith("http"):
            raw = "https://" + raw
        parsed = urlparse(raw)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return raw
    return None


def extract_user_command(message: str) -> Optional[str]:
    text = (message or "").strip()
    if not text:
        return None
    ticks = _BACKTICK_CMD.findall(text)
    if ticks:
        return ticks[0].strip()
    match = _RUN_COMMAND.search(text)
    if not match:
        return None
    rest = match.group(1).strip().strip("\"'")
    rest = re.split(r"\s+please\s*$", rest, flags=re.I)[0].strip()
    if not rest:
        return None
    first = rest.split()[0].lower().rsplit("/", 1)[-1]
    if first in _ALLOWED_COMMAND_BINS:
        return rest
    return None


def parse_user_action(message: str) -> Dict[str, Optional[str]]:
    """Read the user's words: open / new window / new tab / close / restart / run command."""
    text = (message or "").strip()
    empty = {"kind": None, "app_name": None, "url": None, "command": None}
    if not text:
        return empty

    if re.match(
        r"^\s*(what\s+is|what'?s|how\s+do\s+i|how\s+to|explain|why\s+does|should\s+i)\b",
        text,
        re.I,
    ):
        return empty

    command = extract_user_command(text)
    if command:
        return {"kind": "run_command", "app_name": None, "url": None, "command": command}

    if re.search(
        r"\b(can'?t|cannot|won'?t|doesn'?t|failed\s+to|unable\s+to)\s+(open|launch|start|close|quit)\b",
        text,
        re.I,
    ):
        return empty

    app_name = extract_requested_app(text) or extract_app_name(text)
    url = extract_url(text)
    wants_tab = bool(_NEW_TAB.search(text) or url)
    wants_new_window = bool(_NEW_WINDOW.search(text))
    wants_close_window = bool(_CLOSE_WINDOW.search(text))
    wants_close = bool(_CLOSE_APP.search(text))
    wants_launch = bool(re.search(r"\b(open|launch|bring\s+up|fire\s+up)\b", text, re.I))
    if re.search(r"\bstart(?:\s+up)?\s+(the\s+)?(app\s+)?[A-Za-z0-9]", text, re.I) and not re.search(
        r"\b(won'?t|doesn'?t|cannot|can'?t|failed\s+to)\s+start\b", text, re.I
    ):
        wants_launch = True
    if re.search(r"\brun\s+", text, re.I) and app_name and not extract_user_command(text):
        wants_launch = True
    wants_restart = bool(re.search(r"\b(restart|force[\s-]?quit)\b", text, re.I))

    if wants_new_window and not wants_restart:
        return {"kind": "new_window", "app_name": app_name, "url": url, "command": None}

    if wants_tab and not wants_restart and not wants_close:
        if app_name or url or _NEW_TAB.search(text):
            return {"kind": "open_tab", "app_name": app_name, "url": url, "command": None}

    if wants_close_window and not wants_restart:
        return {"kind": "close_window", "app_name": app_name, "url": None, "command": None}

    if wants_close and app_name and not wants_launch and not wants_restart:
        return {"kind": "close", "app_name": app_name, "url": None, "command": None}

    if wants_restart and app_name:
        return {"kind": "restart", "app_name": app_name, "url": None, "command": None}

    if wants_launch and app_name:
        return {"kind": "launch", "app_name": app_name, "url": None, "command": None}

    if wants_launch and url:
        return {"kind": "open_tab", "app_name": app_name, "url": url, "command": None}

    return empty


def align_tool_arguments(name: str, arguments: Optional[Dict[str, Any]], user_message: str) -> Optional[Dict[str, Any]]:
    """Keep model tool args honest: never run a command the user did not type."""
    args = dict(arguments or {})
    action = parse_user_action(user_message)
    if name == "run_user_command":
        user_cmd = action.get("command") or extract_user_command(user_message)
        if not user_cmd:
            return None
        args["command"] = user_cmd
        check = validate_user_command(user_cmd)
        if not check.get("ok"):
            return None
        return args
    if name == "open_application":
        app = args.get("app_name") or action.get("app_name") or extract_requested_app(user_message) or extract_app_name(user_message)
        if not app or is_protected_process(str(app)):
            return None
        args["app_name"] = app
        args["new_window"] = bool(action.get("kind") == "new_window" or args.get("new_window"))
        return args
    if name == "close_application":
        app = args.get("app_name") or action.get("app_name") or extract_requested_app(user_message) or extract_app_name(user_message)
        scope = args.get("scope") or (
            "window" if action.get("kind") == "close_window" else "app"
        )
        if scope != "window" and (not app or is_protected_process(str(app))):
            return None
        if app:
            args["app_name"] = app
        args["scope"] = "window" if scope == "window" else "app"
        return args
    if name == "open_browser_tab":
        if action.get("url") and not args.get("url") and not args.get("search"):
            args["url"] = action["url"]
        if action.get("app_name") and not args.get("browser"):
            args["browser"] = action["app_name"]
        return args
    if name == "restart_application":
        app = args.get("app_name") or action.get("app_name") or extract_requested_app(user_message) or extract_app_name(user_message)
        if not app or is_protected_process(str(app)):
            return None
        args["app_name"] = app
        return args
    return args


def is_protected_process(name: str) -> bool:
    raw = (name or "").strip().lower()
    if not raw:
        return True
    base = raw.rsplit(".", 1)[0]
    return raw in _PROTECTED or base in _PROTECTED


def _current_user() -> str:
    return (getpass.getuser() or os.environ.get("USER") or os.environ.get("USERNAME") or "").lower()


def _owned_by_current_user(proc: psutil.Process) -> bool:
    try:
        username = (proc.username() or "").lower()
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        return False
    me = _current_user()
    if not me:
        return False
    return username == me or username.endswith("\\" + me) or username.endswith("/" + me)


def _verification_names(app_name: str, extra_names: Optional[List[str]] = None) -> List[str]:
    names = []
    for raw in [app_name, *((extra_names or []))]:
        value = (raw or "").strip().lower()
        if value and value not in names:
            names.append(value)
    known = _app_info(app_name)
    match_token = ((known or {}).get("match") or "").strip().lower()
    if match_token and match_token not in names:
        names.append(match_token)
    return names


def find_matching_processes(
    app_name: str,
    extra_names: Optional[List[str]] = None,
) -> Tuple[List[psutil.Process], Optional[str]]:
    needle = (app_name or "").strip().lower()
    if not needle:
        return [], None
    names = _verification_names(app_name, extra_names)
    found: List[psutil.Process] = []
    exe_path = None
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if not any(token in name or name in token for token in names):
                continue
            if is_protected_process(name):
                continue
            if not _owned_by_current_user(proc):
                continue
            found.append(proc)
            exe_path = exe_path or proc.info.get("exe")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found, exe_path


def restart_user_application(app_name: str) -> Dict[str, Any]:
    """Quit a user-owned app and try to open it again. Never touches OS-critical processes."""
    requested_name = (app_name or "").strip()
    if not requested_name:
        return {
            "success": False,
            "requested_name": requested_name,
            "error": "Name the app to restart.",
            "warnings": [],
        }
    if is_protected_process(requested_name):
        return {
            "success": False,
            "requested_name": requested_name,
            "error": f"{requested_name} is a system process — Pingpal will not restart it.",
            "warnings": ["Stage 1 only restarts everyday apps you own."],
        }
    resolved = resolve_application(requested_name)
    logger.debug(
        "App action message=%r action=open_application target=%r resolved=%r reason=%r",
        requested_name,
        requested_name,
        resolved.get("resolved_name"),
        resolved.get("reason"),
    )
    if not resolved.get("success"):
        return {
            "success": False,
            "requested_name": requested_name,
            "reason": resolved.get("reason") or "application_not_found",
            "error": f"I couldn't find an installed app matching “{requested_name}”.",
            "warnings": [],
        }
    app_name = resolved.get("resolved_name") or requested_name

    processes, exe_path = find_matching_processes(app_name)
    if not processes:
        return {
            "success": False,
            "requested_name": requested_name,
            "resolved_name": app_name,
            "resolved_path": resolved.get("resolved_path"),
            "app_name": app_name,
            "error": f"Could not find a running app matching “{app_name}” owned by you.",
            "warnings": ["Tell me the exact app name if it is still frozen."],
        }

    pids = [p.pid for p in processes]
    killed = []
    for proc in processes:
        try:
            proc.terminate()
            killed.append(proc.pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
            return {
                "success": False,
                "app_name": app_name,
                "error": str(exc),
                "pids": pids,
                "warnings": ["Permission was denied quitting that app."],
            }

    _, alive = psutil.wait_procs(processes, timeout=4)
    for proc in alive:
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    if _os_key() == "darwin":
        brought = bring_app_forward(app_name)
        relaunched = bool(brought.get("success"))
        if relaunched:
            return {
                "success": True,
                "requested_name": requested_name,
                "resolved_name": app_name,
                "resolved_path": resolved.get("resolved_path"),
                "app_name": app_name,
                "pids_stopped": killed,
                "relaunched": True,
                "verified": True,
                "verification": "running",
                "message": f"Quit {app_name} and it is open in front again.",
                "warnings": [],
            }
        return {
            "success": False,
            "requested_name": requested_name,
            "resolved_name": app_name,
            "resolved_path": resolved.get("resolved_path"),
            "app_name": app_name,
            "pids_stopped": killed,
            "relaunched": False,
            "verified": False,
            "error": brought.get("error")
            or f"Quit {app_name}, but it did not come back to the front.",
            "message": f"Quit {app_name}, but no window appeared.",
            "warnings": [
                "Open it yourself: click the Dock icon, or Command-Space, type the name, press Return."
            ],
        }

    relaunched = _relaunch(app_name, exe_path)
    return {
        "success": bool(relaunched),
        "requested_name": requested_name,
        "resolved_name": app_name,
        "resolved_path": resolved.get("resolved_path"),
        "app_name": app_name,
        "pids_stopped": killed,
        "relaunched": relaunched,
        "verification": "running" if relaunched else "not_verified",
        "message": (
            f"Quit {app_name} and launched it again."
            if relaunched
            else f"Quit {app_name}, but it did not come back. Open it from the Start menu or app launcher."
        ),
        "error": None if relaunched else f"Quit {app_name}, but relaunch could not be verified.",
        "warnings": [] if relaunched else ["Relaunch may need a click if the app does not auto-open."],
    }


def _relaunch(app_name: str, exe_path: Optional[str]) -> bool:
    os_key = _os_key()
    known = None
    lower = app_name.lower()
    for key, info in _KNOWN_APPS.items():
        if key in lower or info.get(os_key, "").lower() == lower:
            known = info
            break
    try:
        if os_key == "darwin":
            target = (known or {}).get("darwin") or app_name
            return bool(bring_app_forward(target).get("success"))
        if os_key == "windows":
            if exe_path and os.path.exists(exe_path):
                os.startfile(exe_path)  # type: ignore[attr-defined]
                return True
            target = (known or {}).get("windows") or app_name
            result = subprocess.run(
                ["cmd", "/c", "start", "", target],
                capture_output=True,
                text=True,
                timeout=8,
            )
            return result.returncode == 0
        target = (known or {}).get("linux") or app_name.lower()
        subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def _run_cmd(cmd: List[str], timeout: int = 12) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            cmd,
            124,
            stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
            stderr=(exc.stderr or f"Timed out after {timeout}s") if isinstance(exc.stderr, str) else f"Timed out after {timeout}s",
        )


def _cmd_error(result: subprocess.CompletedProcess) -> str:
    return ((result.stderr or result.stdout or "") + "").strip()


def _applescript_string(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace('"', '\\"')


def _darwin_open(*args: str) -> subprocess.CompletedProcess:
    return _run_cmd(["/usr/bin/open", *args])


def _launch_name(app_name: str) -> str:
    resolved = resolve_application(app_name)
    if resolved.get("success"):
        return resolved.get("resolved_name") or (app_name or "").strip()
    return _canonical_app_name(app_name) or (app_name or "").strip()


def _app_url_scheme(app_name: str) -> Optional[str]:
    info = _app_info(app_name) or _app_info(_launch_name(app_name))
    return (info or {}).get("url") or None


def _darwin_activate(app_name: str) -> Tuple[bool, str]:
    name = _launch_name(app_name)
    script = f'tell application "{_applescript_string(name)}" to activate'
    result = _run_cmd(["/usr/bin/osascript", "-e", script], timeout=10)
    if result.returncode != 0:
        return False, _cmd_error(result) or "macOS would not activate that app."
    time.sleep(0.4)
    return True, ""


def _se_process_names() -> List[str]:
    result = _run_cmd(
        [
            "/usr/bin/osascript",
            "-e",
            'tell application "System Events" to get name of every application process',
        ],
        timeout=8,
    )
    if result.returncode != 0:
        return []
    raw = (result.stdout or "").strip()
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _se_process_name(app_name: str, extra_names: Optional[List[str]] = None) -> Optional[str]:
    target = _launch_name(app_name).lower()
    tokens = _verification_names(app_name, [target, *(extra_names or [])])
    names = _se_process_names()
    for name in names:
        lower = name.lower()
        if any(token == lower or token in lower or lower in token for token in tokens):
            return name
    return None


def _darwin_frontmost_name() -> Optional[str]:
    result = _run_cmd(
        [
            "/usr/bin/osascript",
            "-e",
            'tell application "System Events" to get name of first application process whose frontmost is true',
        ],
        timeout=8,
    )
    if result.returncode != 0:
        return None
    name = (result.stdout or "").strip()
    return name or None


def _se_set_frontmost(app_name: str, extra_names: Optional[List[str]] = None) -> bool:
    proc = _se_process_name(app_name, extra_names=extra_names)
    if not proc:
        return False
    result = _run_cmd(
        [
            "/usr/bin/osascript",
            "-e",
            f'tell application "System Events" to set frontmost of process "{_applescript_string(proc)}" to true',
        ],
        timeout=8,
    )
    time.sleep(0.4)
    return result.returncode == 0


def _se_window_count(app_name: str, extra_names: Optional[List[str]] = None) -> Optional[int]:
    proc = _se_process_name(app_name, extra_names=extra_names)
    if not proc:
        return None
    result = _run_cmd(
        [
            "/usr/bin/osascript",
            "-e",
            f'tell application "System Events" to tell process "{_applescript_string(proc)}" to count windows',
        ],
        timeout=8,
    )
    if result.returncode != 0:
        return None
    try:
        return int((result.stdout or "0").strip().split()[0])
    except (TypeError, ValueError):
        return None


def _darwin_window_count(app_name: str, extra_names: Optional[List[str]] = None) -> Optional[int]:
    se_count = _se_window_count(app_name, extra_names=extra_names)
    if se_count is not None:
        return se_count
    name = _launch_name(app_name)
    result = _run_cmd(
        ["/usr/bin/osascript", "-e", f'tell application "{_applescript_string(name)}" to count windows'],
        timeout=8,
    )
    if result.returncode != 0:
        return None
    try:
        return int((result.stdout or "0").strip().split()[0])
    except (TypeError, ValueError):
        return None


def _frontmost_matches(
    app_name: str,
    frontmost: Optional[str],
    extra_names: Optional[List[str]] = None,
) -> bool:
    if not frontmost:
        return False
    targets = _verification_names(app_name, [_launch_name(app_name), *(extra_names or [])])
    front = frontmost.lower()
    return any(target in front or front in target for target in targets)


def _verify_app_visible(app_name: str, extra_names: Optional[List[str]] = None) -> Dict[str, Any]:
    name = _launch_name(app_name)
    running = bool(
        find_matching_processes(name, extra_names=extra_names)[0]
        or _se_process_name(name, extra_names=extra_names)
    )
    front = _darwin_frontmost_name()
    windows = _darwin_window_count(name, extra_names=extra_names)
    visible = _frontmost_matches(name, front, extra_names=extra_names) or (windows is not None and windows > 0)
    payload = {
        "app_name": name,
        "verified": bool(running and visible),
        "frontmost": front,
        "windows": windows,
        "running": running,
    }
    if running and visible:
        payload["success"] = True
        payload["message"] = f"{name} is open and in front."
        return payload
    payload["success"] = False
    payload["error"] = (
        f"macOS accepted the request, but {name} did not come to the front "
        "(no visible window)."
    )
    payload["message"] = f"Could not show a {name} window."
    return payload


def _make_new_window(app_name: str, url: Optional[str] = None) -> bool:
    name = _launch_name(app_name)
    quoted = _applescript_string(name)
    before = _darwin_window_count(name)
    if url:
        safe_url = _applescript_string(url)
        body = f'make new document with properties {{URL:"{safe_url}"}}'
    else:
        body = "make new document"
    script = (
        f'tell application "{quoted}"\n'
        "activate\n"
        "try\n"
        f"{body}\n"
        "on error\n"
        "try\n"
        "make new window\n"
        "end try\n"
        "end try\n"
        "end tell"
    )
    _run_cmd(["/usr/bin/osascript", "-e", script], timeout=10)
    time.sleep(0.5)
    after = _darwin_window_count(name)
    if before is not None and after is not None and after > before:
        return True
    _darwin_open("-na", name, *([url] if url else []))
    time.sleep(0.5)
    after = _darwin_window_count(name)
    if before is None:
        return after is None or after > 0
    return after is not None and after > before


def bring_app_forward(
    app_name: str,
    *,
    url: Optional[str] = None,
    new_window: bool = False,
    resolved_path: Optional[str] = None,
    match_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Launch or focus any user app. Success only if it is actually in front
    or has a window. `open` exit code 0 is not enough.
    """
    name = _launch_name(app_name)
    scheme = _app_url_scheme(name)
    launch_target = resolved_path or name
    if url:
        open_result = _darwin_open("-a", launch_target, url)
    elif scheme:
        open_result = _darwin_open(scheme)
    else:
        open_result = _darwin_open(launch_target)
    frontmost_set = _se_set_frontmost(name, extra_names=match_names)
    activate_ok, activate_err = _darwin_activate(name)
    launch_result = {
        "open_returncode": open_result.returncode,
        "open_error": _cmd_error(open_result),
        "frontmost_set": frontmost_set,
        "activate_ok": activate_ok,
        "activate_error": activate_err,
    }

    visible = _verify_app_visible(name, extra_names=match_names)
    if not visible.get("success"):
        info = _app_info(name) or {}
        if info.get("bundle"):
            _darwin_open("-b", info["bundle"])
            _se_set_frontmost(name, extra_names=match_names)
        elif not scheme:
            _darwin_open("-a", name)

    if new_window:
        made = _make_new_window(name, url=url)
        _se_set_frontmost(name, extra_names=match_names)
        visible = _verify_app_visible(name, extra_names=match_names)
        if visible.get("success") and made:
            visible["message"] = f"Opened a new {name} window."
            visible["new_window"] = True
            visible["launch_result"] = launch_result
            visible["verified_running"] = True
            return visible
        if visible.get("success") and not made:
            return {
                "success": False,
                "app_name": name,
                "verified": False,
                "new_window": False,
                "launch_result": launch_result,
                "verified_running": True,
                "error": f"{name} is open, but I could not create a new window.",
                "message": f"Could not open a new {name} window.",
            }
        visible["new_window"] = False
        visible["launch_result"] = launch_result
        visible["verified_running"] = bool(visible.get("running"))
        return visible

    if url:
        quoted = _applescript_string(url)
        _run_cmd(
            [
                "/usr/bin/osascript",
                "-e",
                (
                    f'tell application "{_applescript_string(name)}"\n'
                    "activate\n"
                    "try\n"
                    f'make new document with properties {{URL:"{quoted}"}}\n'
                    "end try\n"
                    "end tell"
                ),
            ],
            timeout=10,
        )
        _se_set_frontmost(name, extra_names=match_names)

    final = _verify_app_visible(name, extra_names=match_names)
    final["launch_result"] = launch_result
    final["verified_running"] = bool(final.get("running"))
    if not final.get("success"):
        if open_result.returncode != 0:
            final["failure_stage"] = "os_launch"
            final["error"] = (
                f"macOS could not launch {name}: "
                f"{launch_result['open_error'] or 'open returned a non-zero status.'}"
            )
            final["message"] = f"Could not launch {name}."
        else:
            final["failure_stage"] = "verification"
    return final


_BROWSER_FRONT_TOKENS = (
    "safari",
    "chrome",
    "firefox",
    "edge",
    "brave",
    "arc",
    "opera",
    "chromium",
)


def _is_browser_front(frontmost: Optional[str]) -> bool:
    if not frontmost:
        return False
    front = frontmost.lower()
    return any(token in front for token in _BROWSER_FRONT_TOKENS)


def _open_url_in_front_browser(url: str) -> Dict[str, Any]:
    """Open a URL with the default handler. Success only if a browser is in front."""
    _darwin_open(url)
    time.sleep(0.8)
    front = _darwin_frontmost_name()
    if _is_browser_front(front):
        return {
            "success": True,
            "app_name": front,
            "browser": front,
            "verified": True,
            "frontmost": front,
            "message": f"{front} is open and in front.",
        }
    return {
        "success": False,
        "app_name": front,
        "browser": front,
        "verified": False,
        "frontmost": front,
        "error": (
            "macOS accepted the URL, but no browser window came to the front."
        ),
        "message": "Could not show a browser window.",
    }


def launch_user_application(app_name: str, *, new_window: bool = False) -> Dict[str, Any]:
    """Open a user app. Success only if a window actually comes forward."""
    requested_name = (app_name or "").strip()
    if not requested_name:
        return {
            "success": False,
            "requested_name": requested_name,
            "error": "Name the app to open.",
            "warnings": [],
        }
    if is_protected_process(requested_name):
        return {
            "success": False,
            "requested_name": requested_name,
            "error": f"{requested_name} is a system process — Pingpal will not launch it that way.",
            "warnings": ["Stage 1 only opens everyday apps."],
        }
    resolved = resolve_application(requested_name)
    if not resolved.get("success"):
        if resolved.get("reason") == "ambiguous_match":
            options = [c.get("display_name") for c in (resolved.get("candidates") or []) if c.get("display_name")]
            return {
                "success": False,
                "requested_name": requested_name,
                "reason": "ambiguous_match",
                "candidates": options,
                "error": (
                    "I found more than one possible match: " + ", ".join(options[:5]) + "."
                ),
                "warnings": ["Tell me which one you want me to open."],
            }
        return {
            "success": False,
            "requested_name": requested_name,
            "reason": resolved.get("reason") or "application_not_found",
            "error": (
                f"I couldn't find an installed app matching “{requested_name}”."
            ),
            "warnings": [
                "If you installed it recently, I can refresh the app list and check again."
            ],
        }
    resolved_name = resolved.get("resolved_name") or requested_name
    resolved_path = resolved.get("resolved_path")
    match_names = [
        resolved.get("executable_name") or "",
        resolved.get("bundle_name") or "",
    ]
    if _os_key() == "darwin":
        result = bring_app_forward(
            resolved_name,
            new_window=new_window,
            resolved_path=resolved_path,
            match_names=match_names,
        )
        result.setdefault("requested_name", requested_name)
        result.setdefault("resolved_name", resolved_name)
        result.setdefault("resolved_path", resolved_path)
        result.setdefault("verification", "running" if result.get("success") else "not_verified")
        if not result.get("success"):
            result["warnings"] = [
                "Do it yourself: Command-Space, type the app name, press Return."
                + (" Then Command-N for a new window." if new_window else "")
            ]
        return result
    from modules.app_launch import launch_discovered_app

    result = launch_discovered_app(resolved_name, resolved_path, os_key=_os_key())
    result.setdefault("requested_name", requested_name)
    result.setdefault("resolved_name", resolved_name)
    result.setdefault("resolved_path", resolved_path)
    return result


def close_user_application(app_name: Optional[str] = None, *, scope: str = "app") -> Dict[str, Any]:
    """Close a named app, or just its front window. Everyday apps only."""
    scope = "window" if scope == "window" else "app"
    requested_name = (app_name or "").strip()
    resolved = resolve_application(requested_name) if requested_name else {}
    name = (
        resolved.get("resolved_name")
        if resolved.get("success")
        else _launch_name(app_name or "") if app_name else ""
    )
    if scope == "app" and not name:
        return {
            "success": False,
            "app_name": name,
            "error": "Name the app to close.",
            "warnings": [],
        }
    if name and is_protected_process(name):
        return {
            "success": False,
            "app_name": name,
            "error": f"{name} is a system process — Pingpal will not close it.",
            "warnings": [],
        }

    if _os_key() != "darwin":
        if scope == "window":
            return {
                "success": False,
                "app_name": name,
                "error": "Closing a single window is a Mac Stage-1 action right now.",
                "warnings": ["Close the window with the window close button, or Command/Ctrl-W."],
            }
        processes, _ = find_matching_processes(name)
        if not processes:
            return {
                "success": False,
                "app_name": name,
                "error": f"Could not find a running app matching “{name}”.",
                "warnings": [],
            }
        for proc in processes:
            try:
                proc.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
                return {"success": False, "app_name": name, "error": str(exc), "warnings": []}
        return {"success": True, "app_name": name, "message": f"Closed {name}.", "warnings": []}

    target = name or _darwin_frontmost_name() or ""
    if not target:
        return {
            "success": False,
            "error": "I could not tell which window is in front.",
            "warnings": ["Name the app, for example: close Notes."],
        }
    if any(token in target.lower() for token in _CHAT_HOST_APPS) and (not name or scope == "window"):
        return {
            "success": False,
            "app_name": target,
            "error": "I will not close this chat window. Name another app to close.",
            "warnings": [],
        }
    if is_protected_process(target):
        return {
            "success": False,
            "app_name": target,
            "error": f"{target} is a system process — Pingpal will not close it.",
            "warnings": [],
        }

    quoted = _applescript_string(_launch_name(target))
    before = _darwin_window_count(target)
    if scope == "window":
        script = (
            f'tell application "{quoted}"\n'
            "activate\n"
            "try\n"
            "close front window\n"
            "end try\n"
            "end tell"
        )
        result = _run_cmd(["/usr/bin/osascript", "-e", script], timeout=10)
        if result.returncode != 0:
            proc = _se_process_name(target)
            if proc:
                _run_cmd(
                    [
                        "/usr/bin/osascript",
                        "-e",
                        (
                            'tell application "System Events"\n'
                            f'tell process "{_applescript_string(proc)}"\n'
                            "set frontmost to true\n"
                            "keystroke \"w\" using command down\n"
                            "end tell\n"
                            "end tell"
                        ),
                    ],
                    timeout=8,
                )
        time.sleep(0.4)
        after = _darwin_window_count(target)
        closed = after is not None and before is not None and after < before
        gone = not bool(find_matching_processes(target)[0] or _se_process_name(target))
        ok = closed or gone
        return {
            "success": ok,
            "app_name": _launch_name(target),
            "verified": ok,
            "windows": after,
            "message": f"Closed a {_launch_name(target)} window." if ok else f"Could not close a {_launch_name(target)} window.",
            "error": None if ok else "The window is still open.",
            "warnings": [] if ok else ["Close it yourself with Command-W, or click the red button."],
        }

    result = _run_cmd(
        ["/usr/bin/osascript", "-e", f'tell application "{quoted}" to quit'],
        timeout=10,
    )
    time.sleep(0.5)
    still = bool(find_matching_processes(target)[0] or _se_process_name(target))
    if still:
        processes, _ = find_matching_processes(target)
        for proc in processes:
            try:
                proc.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        time.sleep(0.4)
        still = bool(find_matching_processes(target)[0] or _se_process_name(target))
    ok = not still
    return {
        "success": ok,
        "requested_name": requested_name,
        "resolved_name": _launch_name(target),
        "resolved_path": resolved.get("resolved_path"),
        "app_name": _launch_name(target),
        "verified": ok,
        "message": f"Closed {_launch_name(target)}." if ok else f"Could not close {_launch_name(target)}.",
        "error": None if ok else "The app is still running.",
        "warnings": [] if ok else ["Quit it yourself from the app menu, or Command-Q."],
    }


def _browser_is_running(app_name: str) -> bool:
    try:
        return bool(find_matching_processes(app_name)[0])
    except Exception:
        return False


def _open_url_in_new_window(app_name: str, url: str, resolved_path: Optional[str] = None) -> Dict[str, Any]:
    """Open `url` in ONE new window of the named browser (no extra tab, no second window).
    Proof: read the address of the front page back from the browser when it can be asked."""
    low = (app_name or "").lower()
    target = resolved_path or app_name
    quoted_url = _applescript_string(url)
    quoted_app = _applescript_string(app_name)
    was_running = _browser_is_running(app_name)
    readback = None
    if not was_running:
        # A cold start already opens exactly one window for this address.
        _darwin_open("-a", target, url)
    elif "safari" in low:
        _run_cmd(["/usr/bin/osascript", "-e",
                  f'tell application "{quoted_app}"\nactivate\nmake new document with properties {{URL:"{quoted_url}"}}\nend tell'],
                 timeout=15)
        readback = ("safari", f'tell application "{quoted_app}" to return URL of front document')
    elif any(t in low for t in ("chrome", "brave", "edge", "chromium", "vivaldi", "opera", "arc")):
        _run_cmd(["/usr/bin/osascript", "-e",
                  f'tell application "{quoted_app}"\nactivate\nmake new window\nset URL of active tab of front window to "{quoted_url}"\nend tell'],
                 timeout=15)
        readback = ("chromium", f'tell application "{quoted_app}" to return URL of active tab of front window')
    else:
        _darwin_open("-a", target, "--args", "--new-window", url)
    time.sleep(0.8)
    _se_set_frontmost(app_name)
    shown = _verify_app_visible(app_name)
    shown["new_window"] = True
    if readback and shown.get("success"):
        got = _run_cmd(["/usr/bin/osascript", "-e", readback[1]], timeout=10)
        front_url = (got.stdout or "").strip() if got.returncode == 0 else ""
        shown["front_url"] = front_url
        host = urlparse(url).netloc.lower().replace("www.", "")
        if front_url and host and host not in front_url.lower():
            shown["success"] = False
            shown["verified"] = False
            shown["error"] = f"{app_name} is open, but the new window is showing {front_url} instead of the page I asked for."
    return shown


def open_browser_tab(url: Optional[str] = None, browser: Optional[str] = None, search: Optional[str] = None) -> Dict[str, Any]:
    """Open a URL, web search results or a new tab. Success only if the browser is actually in front."""
    target_url = (url or "").strip()
    if not target_url and (search or "").strip():
        from urllib.parse import quote_plus
        target_url = "https://www.google.com/search?q=" + quote_plus(search.strip()[:200])
    if target_url:
        if not target_url.lower().startswith("http"):
            target_url = "https://" + target_url
        parsed = urlparse(target_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {
                "success": False,
                "url": url,
                "error": "That does not look like a safe web address.",
                "warnings": [],
            }
    else:
        target_url = "about:blank"

    os_key = _os_key()
    browser_name = (browser or "").strip()
    try:
        if os_key == "darwin":
            if browser_name:
                resolved = resolve_application(browser_name)
                if not resolved.get("success"):
                    return {
                        "success": False,
                        "requested_name": browser_name,
                        "reason": resolved.get("reason") or "application_not_found",
                        "error": f"I couldn't find an installed browser matching “{browser_name}”.",
                        "warnings": [],
                    }
                if target_url == "about:blank":
                    result = bring_app_forward(
                        resolved.get("resolved_name") or browser_name,
                        new_window=True,
                        resolved_path=resolved.get("resolved_path"),
                    )
                else:
                    result = _open_url_in_new_window(
                        resolved.get("resolved_name") or browser_name,
                        target_url,
                        resolved_path=resolved.get("resolved_path"),
                    )
                result["requested_name"] = browser_name
                result["resolved_name"] = resolved.get("resolved_name")
                result["resolved_path"] = resolved.get("resolved_path")
            else:
                result = _open_url_in_front_browser(target_url)
            result["url"] = target_url
            result["browser"] = result.get("app_name") or result.get("browser") or browser_name or "browser"
            if result.get("success"):
                result["message"] = f"Opened {target_url} in a new {result['browser']} window."
            else:
                result["warnings"] = [
                    "Do it yourself: open the browser from the Dock, then Command-T for a new tab."
                ]
            return result
        if os_key == "windows":
            if "chrome" in browser_name.lower():
                result = _run_cmd(["cmd", "/c", "start", "", "chrome", target_url])
                ok = result.returncode == 0
            else:
                os.startfile(target_url)  # type: ignore[attr-defined]
                ok = True
            return {
                "success": ok,
                "url": target_url,
                "browser": browser_name,
                "message": f"Opened {target_url}." if ok else "Could not open that tab.",
                "warnings": [],
            }
        result = _run_cmd(["xdg-open", target_url])
        ok = result.returncode == 0
        return {
            "success": ok,
            "url": target_url,
            "browser": browser_name,
            "message": f"Opened {target_url}." if ok else "Could not open that tab.",
            "stderr": _cmd_error(result),
            "warnings": [],
        }
    except Exception as exc:
        return {
            "success": False,
            "url": target_url,
            "error": str(exc),
            "warnings": ["Could not open a browser tab from Pingpal."],
        }


def validate_user_command(command: str) -> Dict[str, Any]:
    raw = (command or "").strip()
    if not raw:
        return {"ok": False, "reason": "No command was given."}
    if _UNSAFE_COMMAND_CHARS.search(raw):
        return {"ok": False, "reason": "That command uses shell operators Pingpal will not run."}
    try:
        parts = shlex.split(raw, posix=_os_key() != "windows")
    except ValueError:
        return {"ok": False, "reason": "That command could not be parsed safely."}
    if not parts:
        return {"ok": False, "reason": "No command was given."}
    binary = os.path.basename(parts[0]).lower()
    if binary in _BLOCKED_COMMAND_BINS or binary not in _ALLOWED_COMMAND_BINS:
        return {
            "ok": False,
            "reason": (
                f"Stage 1 will not run `{binary}`. "
                "I can open/restart apps, or run a short list of diagnostic commands you type."
            ),
        }
    if any(token.startswith("-") and token.lower() in ("-rf", "--force") for token in parts):
        return {"ok": False, "reason": "That flag is not allowed in Stage 1."}
    return {"ok": True, "parts": parts, "binary": binary}


def run_user_command(command: str) -> Dict[str, Any]:
    """Run a user-typed diagnostic command after a tight allowlist check. Never invented by the model."""
    check = validate_user_command(command)
    if not check.get("ok"):
        return {
            "success": False,
            "command": command,
            "error": check.get("reason") or "Command was blocked.",
            "warnings": ["Pingpal does not run arbitrary shell. Ask me to open an app, or type a diagnostic command."],
        }
    parts = check["parts"]
    os_key = _os_key()
    if check["binary"] == "ping":
        flags = {p.lower() for p in parts}
        if os_key == "windows" and "-n" not in flags:
            parts = [parts[0], "-n", "4", *parts[1:]]
        elif os_key != "windows" and "-c" not in flags:
            parts = [parts[0], "-c", "4", *parts[1:]]
    try:
        result = subprocess.run(
            parts,
            capture_output=True,
            text=True,
            timeout=12,
        )
        output = ((result.stdout or "") + ("\n" + result.stderr if result.stderr else "")).strip()
        return {
            "success": result.returncode == 0,
            "command": " ".join(parts),
            "exit_code": result.returncode,
            "output": output[:2500],
            "message": output[:400] or (
                "Command finished." if result.returncode == 0 else "Command exited with an error."
            ),
            "warnings": [] if result.returncode == 0 else [f"Exit code {result.returncode}"],
        }
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "command": " ".join(parts),
            "error": "The command timed out.",
            "warnings": ["Try a shorter diagnostic, like ping with a count."],
        }
    except Exception as exc:
        return {
            "success": False,
            "command": " ".join(parts),
            "error": str(exc),
            "warnings": [],
        }


def clear_user_print_queue() -> Dict[str, Any]:
    """Cancel queued print jobs. Does not uninstall printers or change drivers."""
    os_key = _os_key()
    try:
        if os_key == "windows":
            result = subprocess.run(
                ["wmic", "printjob", "delete"],
                capture_output=True,
                text=True,
                timeout=15,
            )
        else:
            result = subprocess.run(
                ["cancel", "-a"],
                capture_output=True,
                text=True,
                timeout=15,
            )
        ok = result.returncode == 0
        output = (result.stdout or result.stderr or "").strip()
        return {
            "success": ok,
            "message": output[:400] or (
                "Cleared waiting print jobs." if ok else "Could not clear the print queue."
            ),
            "warnings": [] if ok else [output[:200] or "Print queue clear may need extra permission."],
        }
    except Exception as exc:
        return {
            "success": False,
            "message": "",
            "error": str(exc),
            "warnings": ["Could not clear the print queue from Pingpal."],
        }
