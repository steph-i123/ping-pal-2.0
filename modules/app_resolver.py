from __future__ import annotations

import json
import logging
import os
import platform
import plistlib
import random
import re
import subprocess
import time
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 60
_APP_CACHE: Dict[str, Any] = {
    "expires_at": 0.0,
    "apps": [],
    "counts": {},
}

# Legitimate compatibility aliases only. These improve matching but do not
# determine whether app opening works; installed-app discovery does that.
_APP_ALIASES = {
    "settings": "System Settings",
    "system settings": "System Settings",
    "system preferences": "System Settings",
    "preferences": "System Settings",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "vscode": "Visual Studio Code",
    "vs code": "Visual Studio Code",
    "visual studio code": "Visual Studio Code",
    "code": "Visual Studio Code",
}


def normalize_app_name(name: str) -> str:
    lowered = (name or "").strip().lower()
    lowered = re.sub(r"\.app$", "", lowered)
    lowered = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _os_key() -> str:
    system = platform.system().lower()
    if system == "darwin":
        return "darwin"
    if system == "windows":
        return "windows"
    return "linux"


def _mac_application_dirs() -> List[str]:
    return [
        "/Applications",
        "/System/Applications",
        "/System/Applications/Utilities",
        os.path.expanduser("~/Applications"),
    ]


def _mac_bundle_metadata(app_path: str) -> Dict[str, str]:
    info_path = os.path.join(app_path, "Contents", "Info.plist")
    try:
        with open(info_path, "rb") as handle:
            info = plistlib.load(handle)
    except Exception:
        return {}
    executable = str(info.get("CFBundleExecutable") or "").strip()
    bundle_id = str(info.get("CFBundleIdentifier") or "").strip()
    bundle_name = str(
        info.get("CFBundleDisplayName")
        or info.get("CFBundleName")
        or ""
    ).strip()
    metadata: Dict[str, str] = {}
    if executable:
        metadata["executable_name"] = executable
    if bundle_id:
        metadata["bundle_id"] = bundle_id
    if bundle_name:
        metadata["bundle_name"] = bundle_name
    return metadata


def _discover_macos_apps() -> tuple[List[Dict[str, str]], Dict[str, int]]:
    apps: List[Dict[str, str]] = []
    seen_paths = set()
    counts: Dict[str, int] = {}
    for folder in _mac_application_dirs():
        counts[folder] = 0
        if not os.path.isdir(folder):
            continue
        for root, dirnames, _filenames in os.walk(folder):
            app_dirs = [name for name in list(dirnames) if name.endswith(".app")]
            for entry in sorted(app_dirs):
                full_path = os.path.join(root, entry)
                if full_path in seen_paths:
                    continue
                seen_paths.add(full_path)
                display = entry[:-4]
                apps.append(
                    {
                        "display_name": display,
                        "normalized_name": normalize_app_name(display),
                        "path": full_path,
                        "source_dir": folder,
                        **_mac_bundle_metadata(full_path),
                    }
                )
                counts[folder] += 1
            # Do not walk inside app bundles once found.
            dirnames[:] = [name for name in dirnames if not name.endswith(".app")]
    return apps, counts



# ---------------------------------------------------------------------------
# Windows and Linux discovery. Same idea as macOS: ask the OS what is installed
# instead of hardcoding app names.
# ---------------------------------------------------------------------------
_SKIP_SHORTCUT_WORDS = ("uninstall", "readme", "read me", "release notes", "license",
                        "documentation", "user guide", "help")


def _windows_start_menu_dirs() -> List[str]:
    dirs = []
    for env in ("ProgramData", "APPDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs"))
    return dirs


def _windows_packaged_apps() -> List[Dict[str, str]]:
    """Store/MSIX apps (new Outlook, new Teams, ...) have no .lnk file.
    Get-StartApps lists them with an AppID we can launch through explorer."""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=20,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        data = json.loads(proc.stdout)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    apps: List[Dict[str, str]] = []
    for item in data or []:
        name = str((item or {}).get("Name") or "").strip()
        app_id = str((item or {}).get("AppID") or "").strip()
        if not name or "!" not in app_id:
            continue  # classic apps are already covered by their shortcuts
        apps.append({
            "display_name": name,
            "normalized_name": normalize_app_name(name),
            "path": app_id,
            "source_dir": "StartApps",
            "launch_kind": "packaged",
            "app_id": app_id,
        })
    return apps


def _discover_windows_apps() -> tuple[List[Dict[str, str]], Dict[str, int]]:
    apps: List[Dict[str, str]] = []
    counts: Dict[str, int] = {}
    seen_names = set()
    for folder in _windows_start_menu_dirs():
        counts[folder] = 0
        if not os.path.isdir(folder):
            continue
        for root, _dirs, files in os.walk(folder):
            for fname in sorted(files):
                if not fname.lower().endswith(".lnk"):
                    continue
                display = fname[:-4]
                lowered = display.lower()
                if any(word in lowered for word in _SKIP_SHORTCUT_WORDS):
                    continue
                norm = normalize_app_name(display)
                if not norm or norm in seen_names:
                    continue
                seen_names.add(norm)
                apps.append({
                    "display_name": display,
                    "normalized_name": norm,
                    "path": os.path.join(root, fname),
                    "source_dir": folder,
                    "launch_kind": "shortcut",
                })
                counts[folder] += 1
    counts["StartApps"] = 0
    for app in _windows_packaged_apps():
        if app["normalized_name"] in seen_names:
            continue
        seen_names.add(app["normalized_name"])
        apps.append(app)
        counts["StartApps"] += 1
    return apps, counts


def _linux_desktop_dirs() -> List[str]:
    home = os.path.expanduser("~")
    return [
        "/usr/share/applications",
        "/usr/local/share/applications",
        os.path.join(home, ".local", "share", "applications"),
        "/var/lib/flatpak/exports/share/applications",
        os.path.join(home, ".local", "share", "flatpak", "exports", "share", "applications"),
        "/var/lib/snapd/desktop/applications",
    ]


def _parse_desktop_entry(path: str) -> Optional[Dict[str, str]]:
    name = ""
    in_entry = False
    entry_type = "Application"
    hidden = False
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for raw in handle:
                line = raw.strip()
                if line.startswith("["):
                    in_entry = line == "[Desktop Entry]"
                    continue
                if not in_entry or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                if key == "Name" and not name:
                    name = value.strip()
                elif key == "Type":
                    entry_type = value.strip()
                elif key in ("NoDisplay", "Hidden") and value.strip().lower() == "true":
                    hidden = True
    except OSError:
        return None
    if not name or hidden or entry_type != "Application":
        return None
    return {"name": name}


def _discover_linux_apps() -> tuple[List[Dict[str, str]], Dict[str, int]]:
    apps: List[Dict[str, str]] = []
    counts: Dict[str, int] = {}
    seen_names = set()
    for folder in _linux_desktop_dirs():
        counts[folder] = 0
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            if not fname.endswith(".desktop"):
                continue
            full = os.path.join(folder, fname)
            entry = _parse_desktop_entry(full)
            if not entry:
                continue
            norm = normalize_app_name(entry["name"])
            if not norm or norm in seen_names:
                continue
            seen_names.add(norm)
            apps.append({
                "display_name": entry["name"],
                "normalized_name": norm,
                "path": full,
                "source_dir": folder,
                "launch_kind": "desktop",
                "desktop_id": fname[: -len(".desktop")],
            })
            counts[folder] += 1
    return apps, counts


def discover_installed_applications(*, refresh: bool = False) -> List[Dict[str, str]]:
    now = time.time()
    if (
        not refresh
        and _APP_CACHE["apps"]
        and float(_APP_CACHE["expires_at"] or 0) > now
    ):
        return list(_APP_CACHE["apps"])

    os_key = _os_key()
    if os_key == "darwin":
        apps, counts = _discover_macos_apps()
    elif os_key == "windows":
        apps, counts = _discover_windows_apps()
    else:
        apps, counts = _discover_linux_apps()

    _APP_CACHE["apps"] = apps
    _APP_CACHE["counts"] = counts
    _APP_CACHE["expires_at"] = now + _CACHE_TTL_SECONDS
    logger.debug("Discovered %s installed applications on %s", len(apps), os_key)
    return list(apps)


def application_discovery_counts(*, refresh: bool = False) -> Dict[str, int]:
    discover_installed_applications(refresh=refresh)
    return dict(_APP_CACHE.get("counts") or {})


def _alias_target(requested_name: str) -> Optional[str]:
    return _APP_ALIASES.get(normalize_app_name(requested_name))


def _reasonable_fuzzy_candidates(
    requested_normalized: str,
    apps: List[Dict[str, str]],
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    requested_tokens = set(requested_normalized.split())
    for app in apps:
        app_norm = app["normalized_name"]
        if not app_norm:
            continue
        score = SequenceMatcher(None, requested_normalized, app_norm).ratio()
        token_overlap = len(requested_tokens & set(app_norm.split()))
        if requested_normalized in app_norm:
            score = max(score, 0.93)
        elif app_norm.startswith(requested_normalized):
            score = max(score, 0.95)
        elif requested_tokens and requested_tokens.issubset(set(app_norm.split())):
            score = max(score, 0.90)
        if token_overlap:
            score = max(score, min(0.89, 0.72 + token_overlap * 0.06))
        if score >= 0.88:
            candidates.append(
                {
                    "display_name": app["display_name"],
                    "normalized_name": app_norm,
                    "path": app["path"],
                    "score": round(score, 4),
                }
            )
    candidates.sort(key=lambda item: (-item["score"], item["display_name"]))
    return candidates


def resolve_application(
    requested_name: str,
    *,
    refresh: bool = False,
) -> Dict[str, Any]:
    requested = (requested_name or "").strip()
    normalized = normalize_app_name(requested)
    apps = discover_installed_applications(refresh=refresh)

    if not requested or not normalized:
        logger.debug("App resolve requested=%r result=missing_target", requested)
        return {
            "success": False,
            "reason": "missing_target",
            "requested_name": requested,
            "candidates": [],
        }

    exact = [app for app in apps if app["normalized_name"] == normalized]
    if exact:
        app = exact[0]
        logger.debug(
            "App resolve requested=%r normalized=%r result=exact resolved=%r",
            requested,
            normalized,
            app["display_name"],
        )
        return {
            "success": True,
            "reason": "exact_match",
            "requested_name": requested,
            "resolved_name": app["display_name"],
            "resolved_path": app["path"],
            "bundle_id": app.get("bundle_id"),
            "bundle_name": app.get("bundle_name"),
            "executable_name": app.get("executable_name"),
            "candidates": [app],
        }

    aliased = _alias_target(requested)
    if aliased:
        alias_norm = normalize_app_name(aliased)
        alias_hits = [app for app in apps if app["normalized_name"] == alias_norm]
        if alias_hits:
            app = alias_hits[0]
            logger.debug(
                "App resolve requested=%r normalized=%r alias=%r resolved=%r",
                requested,
                normalized,
                aliased,
                app["display_name"],
            )
            return {
                "success": True,
                "reason": "alias_match",
                "requested_name": requested,
                "resolved_name": app["display_name"],
                "resolved_path": app["path"],
                "bundle_id": app.get("bundle_id"),
                "bundle_name": app.get("bundle_name"),
                "executable_name": app.get("executable_name"),
                "alias_used": aliased,
                "candidates": [app],
            }

    case_exact = [app for app in apps if app["display_name"].lower() == requested.lower()]
    if case_exact:
        app = case_exact[0]
        logger.debug(
            "App resolve requested=%r normalized=%r result=case_exact resolved=%r",
            requested,
            normalized,
            app["display_name"],
        )
        return {
            "success": True,
            "reason": "case_exact_match",
            "requested_name": requested,
            "resolved_name": app["display_name"],
            "resolved_path": app["path"],
            "bundle_id": app.get("bundle_id"),
            "bundle_name": app.get("bundle_name"),
            "executable_name": app.get("executable_name"),
            "candidates": [app],
        }

    fuzzy = _reasonable_fuzzy_candidates(normalized, apps)
    if fuzzy:
        if len(fuzzy) == 1 or fuzzy[0]["score"] >= fuzzy[1]["score"] + 0.05:
            app = fuzzy[0]
            logger.debug(
                "App resolve requested=%r normalized=%r result=fuzzy resolved=%r candidates=%r",
                requested,
                normalized,
                app["display_name"],
                [c["display_name"] for c in fuzzy[:5]],
            )
            return {
                "success": True,
                "reason": "fuzzy_match",
                "requested_name": requested,
                "resolved_name": app["display_name"],
                "resolved_path": app["path"],
                "bundle_id": app.get("bundle_id"),
                "bundle_name": app.get("bundle_name"),
                "executable_name": app.get("executable_name"),
                "candidates": fuzzy[:5],
            }
        logger.debug(
            "App resolve requested=%r normalized=%r result=ambiguous candidates=%r",
            requested,
            normalized,
            [c["display_name"] for c in fuzzy[:5]],
        )
        return {
            "success": False,
            "reason": "ambiguous_match",
            "requested_name": requested,
            "candidates": fuzzy[:5],
        }

    logger.debug(
        "App resolve requested=%r normalized=%r result=not_found",
        requested,
        normalized,
    )
    return {
        "success": False,
        "reason": "application_not_found",
        "requested_name": requested,
        "candidates": [],
    }


def find_app_mention_in_text(text: str) -> Optional[str]:
    content = (text or "").strip()
    if not content:
        return None
    lowered = content.lower()
    apps = discover_installed_applications()
    matches = []
    for app in apps:
        if re.search(rf"\b{re.escape(app['display_name'])}\b", content, re.I):
            matches.append(app["display_name"])
        elif re.search(rf"\b{re.escape(app['normalized_name'])}\b", lowered):
            matches.append(app["display_name"])
    if len(matches) == 1:
        return matches[0]
    for alias, resolved in _APP_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lowered):
            return resolved
    return None


def sample_unseen_installed_apps(
    *,
    count: int = 10,
    exclude_names: Optional[List[str]] = None,
) -> List[Dict[str, str]]:
    apps = discover_installed_applications(refresh=True)
    excluded = {normalize_app_name(name) for name in (exclude_names or [])}
    pool = [app for app in apps if app["normalized_name"] not in excluded]
    if len(pool) <= count:
        return pool
    rng = random.Random(0)
    return rng.sample(pool, count)
