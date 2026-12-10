"""
Personal-assistant actions: printing, weather, notes, finding and opening files.

Every function returns a plain dict (success, message, warnings...) and never raises.
Rules these follow, same as the rest of Pingpal:
* The AI picks the tool; this code validates, runs and checks. No shell strings: commands are argument lists.
* Files must sit inside the person's own Documents, Downloads, Desktop or Pictures folders (or Pingpal's own print folder).
* Anything that changes something is approval-gated by the tool registry; here we only say what really happened.
* We report what we can prove: "the print system accepted job 12" is not "it printed".
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from config import Config
from modules import local_store

RUN: Callable[..., Any] = subprocess.run       # swapped in tests
SAFE_FOLDER_NAMES = ("Documents", "Downloads", "Desktop", "Pictures")
PRINT_DIR = Path(tempfile.gettempdir()) / "pingpal_print"
MAX_FILE_BYTES = 50 * 1024 * 1024
PRINTABLE = {".pdf", ".txt", ".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp"}
NEVER_OPEN = {
    ".exe", ".app", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".jar", ".sh", ".command",
    ".scr", ".lnk", ".dmg", ".pkg", ".reg", ".dll", ".apk", ".appimage", ".desktop", ".py", ".pl", ".rb", ".wsf", ".hta",
}


def _os_key() -> str:
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _result(op: str, read_only: bool, **kw) -> Dict[str, Any]:
    return {"operation": op, "read_only": read_only, "warnings": [], **kw}


def _fail(op: str, read_only: bool, error: str, **kw) -> Dict[str, Any]:
    return _result(op, read_only, success=False, error=error, **kw)


# ---------------------------------------------------------------- safe paths
def safe_roots() -> List[Path]:
    home = Path.home()
    roots = [home / n for n in SAFE_FOLDER_NAMES]
    return [r.resolve() for r in roots if r.is_dir()]


def resolve_user_file(path: Any, extra_roots: Optional[List[Path]] = None) -> Tuple[Optional[Path], Optional[str]]:
    """Turn what the AI gave us into a real file inside a folder we allow, or say why not."""
    raw = str(path or "").strip().strip('"')
    if not raw or "\x00" in raw:
        return None, "I need the full path of the file."
    try:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            return None, "I need the full path of the file. I can search for it by name first."
        p = p.resolve(strict=True)
    except (OSError, RuntimeError):
        return None, "I couldn't find that file."
    roots = safe_roots() + [r.resolve() for r in (extra_roots or [])]
    root = next((r for r in roots if p == r or r in p.parents), None)
    if root is None:
        return None, "I only work with files in your Documents, Downloads, Desktop and Pictures folders."
    if any(part.startswith(".") for part in p.relative_to(root).parts):
        return None, "I don't open hidden files."
    if not p.is_file():
        return None, "That is a folder, not a file."
    try:
        if p.stat().st_size > MAX_FILE_BYTES:
            return None, "That file is too big (over 50 MB)."
    except OSError:
        return None, "I couldn't read that file's details."
    return p, None


# ---------------------------------------------------------------- printers
def _run(cmd: List[str], timeout: int = 20, env: Optional[Dict[str, str]] = None):
    return RUN(cmd, capture_output=True, text=True, timeout=timeout, env={**os.environ, **(env or {})})


def list_printers(_args: Any = None) -> Dict[str, Any]:
    """Printers this computer knows about, parsed. Read-only."""
    op = "list_printers"
    printers: List[Dict[str, Any]] = []
    try:
        if _os_key() == "windows":
            proc = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                         "Get-CimInstance Win32_Printer | Select-Object Name,Default,WorkOffline | ConvertTo-Json -Compress"])
            data = json.loads(proc.stdout or "[]") if proc.returncode == 0 and (proc.stdout or "").strip() else []
            for d in data if isinstance(data, list) else [data]:
                if isinstance(d, dict) and d.get("Name"):
                    printers.append({"name": str(d["Name"]), "default": bool(d.get("Default")), "ready": not d.get("WorkOffline")})
        else:
            proc = _run(["lpstat", "-p", "-d"])
            default = None
            for line in (proc.stdout or "").splitlines():
                m = re.match(r"^printer (\S+) (.*)$", line.strip())
                if m:
                    printers.append({"name": m.group(1), "default": False,
                                     "ready": "disabled" not in m.group(2) and "unplugged" not in m.group(2)})
                m = re.match(r"^system default destination: (\S+)", line.strip())
                if m:
                    default = m.group(1)
            for p in printers:
                p["default"] = p["name"] == default
    except FileNotFoundError:
        return _fail(op, True, "I couldn't find a printing system on this computer.", printers=[])
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return _fail(op, True, "I couldn't get the printer list from this computer.", printers=[])
    if not printers:
        return _result(op, True, success=True, printers=[], message="This computer has no printers set up yet.")
    names = ", ".join(p["name"] + (" (default)" if p["default"] else "") + ("" if p["ready"] else " (offline)") for p in printers)
    return _result(op, True, success=True, printers=printers, message=f"Printers: {names}.")


def _pick_printer(requested: Any) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """-> (printer name or None for default, error, listing). Names must come from the OS list."""
    listing = list_printers()
    if not listing.get("success"):
        return None, listing.get("error"), listing
    printers = listing["printers"]
    if not printers:
        return None, "This computer has no printers set up yet.", listing
    want = str(requested or "").strip().lower()
    if not want:
        default = next((p for p in printers if p["default"]), None) or (printers[0] if len(printers) == 1 else None)
        if default is None:
            return None, "Which printer? " + listing["message"], listing
        return default["name"], None, listing
    exact = [p for p in printers if p["name"].lower() == want]
    close = exact or [p for p in printers if want in p["name"].lower()]
    if len(close) != 1:
        return None, ("I couldn't tell which printer you meant. " if close else "I don't see a printer by that name. ") + listing["message"], listing
    return close[0]["name"], None, listing


def _submit_print(path: Path, printer: str, copies: int, title: str) -> Dict[str, Any]:
    op = "print_file"
    key = _os_key()
    ext = path.suffix.lower()
    try:
        if key == "windows":
            for _ in range(copies):
                if ext == ".txt":
                    proc = _run(["notepad.exe", "/pt", str(path), printer])
                elif ext in (".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp"):
                    proc = _run(["mspaint.exe", "/pt", str(path), printer])
                else:  # pdf: needs a PDF app that supports printing; paths go in the environment, never in the command text
                    proc = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                 "Start-Process -FilePath $env:PP_FILE -Verb PrintTo -ArgumentList ('\"' + $env:PP_PRINTER + '\"')"],
                                env={"PP_FILE": str(path), "PP_PRINTER": printer})
                if proc.returncode != 0:
                    return _fail(op, False, "The print request was rejected: " + ((proc.stderr or proc.stdout or "").strip()[:160] or "no reason given."))
            return _result(op, False, success=True, verified=False, verification="submitted_only", printer=printer, copies=copies,
                           message=f"I sent “{title}” to {printer}. Windows doesn't tell me whether it reached the paper, so please check the printer.")
        proc = _run(["lp", "-d", printer, "-n", str(copies), "-t", title[:80], str(path)])
        if proc.returncode != 0:
            return _fail(op, False, "The print request was rejected: " + ((proc.stderr or proc.stdout or "").strip()[:160] or "no reason given."))
    except FileNotFoundError:
        return _fail(op, False, "I couldn't find a printing system on this computer.")
    except subprocess.TimeoutExpired:
        return _fail(op, False, "The print request timed out.")
    except OSError:
        return _fail(op, False, "I couldn't start the print request.")

    job = re.search(r"request id is (\S+)", proc.stdout or "")
    job_id = job.group(1) if job else None
    state, detail = "submitted_only", "The print system accepted it."
    if job_id:
        try:
            time.sleep(0.8)
            waiting = _run(["lpstat", "-o", printer]).stdout or ""
            if job_id in waiting:
                state, detail = "in_queue", f"It's waiting in the queue as job {job_id}."
            else:
                done = _run(["lpstat", "-W", "completed", "-o", printer]).stdout or ""
                state, detail = (("left_queue", f"Job {job_id} has left the queue, so it was handed to the printer.")
                                 if job_id in done else ("submitted_only", f"The print system accepted it as job {job_id}."))
        except (OSError, subprocess.SubprocessError):
            pass
    return _result(op, False, success=True, verified=False, verification=state, job_id=job_id, printer=printer, copies=copies,
                   message=f"I sent “{title}” to {printer}. {detail} I can't see the paper, so tell me if nothing comes out and I'll check the queue.")


def print_file(path: Any = None, printer: Any = None, copies: Any = 1) -> Dict[str, Any]:
    op = "print_file"
    p, err = resolve_user_file(path, [PRINT_DIR])
    if err:
        return _fail(op, False, err)
    if p.suffix.lower() not in PRINTABLE:
        return _fail(op, False, "I can print PDFs, text files and pictures. For other kinds of file I can open it for you and you can print from that app.",
                     can_open=True, path=str(p))
    try:
        n = int(copies or 1)
    except (TypeError, ValueError):
        return _fail(op, False, "I couldn't understand how many copies.")
    if not 1 <= n <= 20:
        return _fail(op, False, "I can print between 1 and 20 copies at a time.")
    name, perr, _ = _pick_printer(printer)
    if perr:
        return _fail(op, False, perr)
    return _submit_print(p, name, n, p.name)


def print_text(text: Any = None, title: Any = None, printer: Any = None, copies: Any = 1) -> Dict[str, Any]:
    """Print words Pingpal or the person wrote (a recipe, an email, a list) by saving them to a private temp file first."""
    op = "print_text"
    body = str(text or "").strip()
    if not body:
        return _fail(op, False, "There is nothing to print.")
    if len(body) > 20000:
        return _fail(op, False, "That's too long to print in one go (over 20,000 characters).")
    label = " ".join(str(title or "Pingpal").split())[:60] or "Pingpal"
    try:
        n = int(copies or 1)
    except (TypeError, ValueError):
        return _fail(op, False, "I couldn't understand how many copies.")
    if not 1 <= n <= 20:
        return _fail(op, False, "I can print between 1 and 20 copies at a time.")
    name, perr, _ = _pick_printer(printer)
    if perr:
        return _fail(op, False, perr)
    try:
        PRINT_DIR.mkdir(mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="print_", suffix=".txt", dir=str(PRINT_DIR))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(body + "\n")
    except OSError:
        return _fail(op, False, "I couldn't prepare the page to print.")
    try:
        from modules.work_actions import _remove_later
        _remove_later(tmp, 600)
    except Exception:
        pass
    out = _submit_print(Path(tmp), name, n, label)
    out["operation"] = op
    return out


# ---------------------------------------------------------------- finding and opening files
def find_files(query: Any = None, folder: Any = None) -> Dict[str, Any]:
    """Find files by name in the person's own folders. Never reads file contents. Read-only."""
    op = "find_files"
    terms = [t for t in re.findall(r"[a-z0-9]+", str(query or "").lower()) if len(t) >= 2]
    if not terms:
        return _fail(op, True, "What is the file called, or what does its name include?", matches=[])
    roots = safe_roots()
    which = str(folder or "").strip().lower()
    if which and which != "any":
        roots = [r for r in roots if r.name.lower() == which]
        if not roots:
            return _fail(op, True, "I can look in Documents, Downloads, Desktop or Pictures.", matches=[])
    home = Path.home().resolve()
    found: List[Tuple[float, Path, int]] = []
    scanned, deadline, truncated = 0, time.monotonic() + 4.0, False
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in ("node_modules", "__pycache__")]
            depth = len(Path(dirpath).relative_to(root).parts)
            if depth >= 4:
                dirnames[:] = []
            for fn in filenames:
                scanned += 1
                if scanned > 30000 or time.monotonic() > deadline:
                    truncated = True
                    break
                if fn.startswith("."):
                    continue
                low = fn.lower()
                if all(t in low for t in terms):
                    fp = Path(dirpath) / fn
                    try:
                        st = fp.stat()
                        found.append((st.st_mtime, fp, st.st_size))
                    except OSError:
                        pass
            if truncated:
                break
        if truncated:
            break
    found.sort(key=lambda t: t[0], reverse=True)
    matches = [{"name": fp.name, "path": str(fp), "folder": str(fp.parent.relative_to(home)) if home in fp.parents else str(fp.parent),
                "size_kb": max(1, round(size / 1024)), "modified": datetime.fromtimestamp(mt).strftime("%b %d %Y, %I:%M %p").replace(" 0", " ")}
               for mt, fp, size in found[:15]]
    warn = ["The search stopped early because there are a lot of files, so the list may be incomplete."] if truncated else []
    if not matches:
        return _result(op, True, success=True, matches=[], warnings=warn,
                       message="I didn't find a file with that in its name in your Documents, Downloads, Desktop or Pictures.")
    return _result(op, True, success=True, matches=matches, warnings=warn, total_found=len(found),
                   message=f"Found {len(found)} file(s); the newest {len(matches)} are listed.")


def open_file(path: Any = None) -> Dict[str, Any]:
    """Open a file in the app the system normally uses for it. Documents and pictures only, never programs."""
    op = "open_file"
    p, err = resolve_user_file(path)
    if err:
        return _fail(op, False, err)
    ext = p.suffix.lower()
    if not ext or ext in NEVER_OPEN:
        return _fail(op, False, "For safety I only open documents, pictures and similar files, not programs or scripts.")
    try:
        key = _os_key()
        if key == "windows":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif key == "darwin":
            proc = _run(["open", str(p)])
            if proc.returncode != 0:
                return _fail(op, False, "The system couldn't open that file.")
        else:
            proc = _run(["xdg-open", str(p)])
            if proc.returncode != 0:
                return _fail(op, False, "The system couldn't open that file.")
    except (OSError, subprocess.SubprocessError, AttributeError):
        return _fail(op, False, "The system couldn't open that file.")
    return _result(op, False, success=True, verified=False, verification="asked_system_to_open", path=str(p),
                   message=f"I asked your computer to open {p.name}. I can't see your screen, so tell me if it didn't appear.")


# ---------------------------------------------------------------- notes
def save_note(text: Any = None) -> Dict[str, Any]:
    op = "save_note"
    try:
        saved = local_store.get_store().add_note(text)
    except local_store.StoreError as exc:
        return _fail(op, False, str(exc))
    back = local_store.get_store().get_note(saved["id"])
    ok = bool(back and back["text"] == saved["text"])
    return _result(op, False, success=ok, verified=ok, verification="stored_and_read_back" if ok else "not_confirmed",
                   note_id=saved["id"], text=saved["text"],
                   message=f"Saved: “{saved['text']}”." if ok else "I tried to save that note but couldn't confirm it was stored.")


def find_notes(query: Any = None) -> Dict[str, Any]:
    op = "find_notes"
    matches = local_store.get_store().find_notes(query)
    if not matches:
        return _result(op, True, success=True, matches=[], message="I don't have a saved note about that.")
    return _result(op, True, success=True, matches=[{"id": n["id"], "text": n["text"], "saved": n["created"]} for n in matches],
                   message=f"Found {len(matches)} saved note(s).")


# ---------------------------------------------------------------- weather (Open-Meteo: free, no key)
WEATHER_HOSTS = {"geocoding-api.open-meteo.com", "api.open-meteo.com"}
_WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy", 51: "light drizzle", 53: "drizzle",
        55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
        66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
        80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers", 86: "heavy snow showers",
        95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}
_PLACE_RE = re.compile(r"^[^\W\d_][\w .,'\-]{0,78}$", re.UNICODE)


def _http_json(url: str) -> Dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in WEATHER_HOSTS:
        raise ValueError("blocked host")
    req = urllib.request.Request(url, headers={"User-Agent": "Pingpal/1.0"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read(300_000).decode("utf-8"))


FETCH_JSON: Callable[[str], Dict[str, Any]] = _http_json   # swapped in tests


def get_weather(location: Any = None, days: Any = 3) -> Dict[str, Any]:
    """Current weather and a short forecast. Sends only the place name to open-meteo.com. Read-only."""
    op = "get_weather"
    place = " ".join(str(location or getattr(Config, "USER_CITY", "") or "").split())
    if not place:
        return _fail(op, True, "I don't know where you are. Tell me a city, or save yours on the Account page.", needs_location=True)
    if not _PLACE_RE.match(place):
        return _fail(op, True, "I couldn't understand that place name.")
    imperial = str(getattr(Config, "USER_UNITS", "metric")) == "imperial"
    try:
        n_days = max(1, min(int(days or 3), 7))
    except (TypeError, ValueError):
        n_days = 3
    parts = [x.strip() for x in place.split(",") if x.strip()]
    try:
        geo = FETCH_JSON("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
            {"name": parts[0], "count": 10, "language": "en", "format": "json"}))
        results = geo.get("results") or []
        if not results:
            return _fail(op, True, f"I couldn't find a place called “{place}”. Try the city and country.")
        hint = " ".join(parts[1:]).lower()
        pick = next((r for r in results if hint and hint in " ".join(str(r.get(k, "")) for k in ("admin1", "country", "country_code")).lower()), results[0])
        q = {"latitude": pick["latitude"], "longitude": pick["longitude"], "timezone": "auto", "forecast_days": n_days,
             "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
             "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}
        if imperial:
            q.update(temperature_unit="fahrenheit", wind_speed_unit="mph", precipitation_unit="inch")
        data = FETCH_JSON("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q))
        cur, daily = data["current"], data["daily"]
    except (OSError, ValueError, KeyError, TypeError):
        return _fail(op, True, "I couldn't reach the weather service. Check the internet connection and try again.", offline=True)

    deg = "°F" if imperial else "°C"
    wind = "mph" if imperial else "km/h"
    where = ", ".join(x for x in (pick.get("name"), pick.get("admin1"), pick.get("country")) if x)
    now_txt = _WMO.get(cur.get("weather_code"), "unsettled")
    forecast = []
    for i, day in enumerate(daily.get("time", [])[:n_days]):
        label = "Today" if i == 0 else "Tomorrow" if i == 1 else datetime.strptime(day, "%Y-%m-%d").strftime("%A")
        forecast.append({"label": label, "date": day, "high": round(daily["temperature_2m_max"][i]), "low": round(daily["temperature_2m_min"][i]),
                         "condition": _WMO.get(daily["weather_code"][i], "unsettled"),
                         "rain_chance_percent": (daily.get("precipitation_probability_max") or [None] * (i + 1))[i]})
    lines = [f"{where}: {round(cur['temperature_2m'])}{deg}, {now_txt} (feels like {round(cur['apparent_temperature'])}{deg}), wind {round(cur['wind_speed_10m'])} {wind}."]
    for f in forecast:
        rain = f" · {f['rain_chance_percent']}% chance of precipitation" if f["rain_chance_percent"] is not None else ""
        lines.append(f"{f['label']}: {f['low']} to {f['high']}{deg}, {f['condition']}{rain}")
    return _result(op, True, success=True, location=where, units="imperial" if imperial else "metric",
                   current={"temperature": round(cur["temperature_2m"]), "feels_like": round(cur["apparent_temperature"]),
                            "condition": now_txt, "wind": round(cur["wind_speed_10m"])},
                   forecast=forecast, source="Open-Meteo.com", message="\n".join(lines) + "\n(Weather data by Open-Meteo.com)")


# ---------------------------------------------------------------- focus, routines, "my day"
FOCUS = {"until": 0.0}      # seconds since epoch; reminders wait while this is in the future


def focus_left() -> float:
    return max(0.0, FOCUS["until"] - time.time())


def set_focus(minutes: Any = None) -> Dict[str, Any]:
    """Hold reminders back for a while so the person isn't interrupted. 0 turns it off."""
    op = "set_focus"
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return _fail(op, False, "For how many minutes?")
    if not 0 <= m <= 240:
        return _fail(op, False, "Focus time can be from 1 minute up to 4 hours. Use 0 to turn it off.")
    FOCUS["until"] = time.time() + m * 60 if m else 0.0
    if not m:
        return _result(op, False, success=True, verified=focus_left() == 0, active=False, message="Focus is off. Your reminders will show again.")
    until = datetime.fromtimestamp(FOCUS["until"]).strftime("%I:%M %p").lstrip("0")
    return _result(op, False, success=focus_left() > 0, verified=focus_left() > 0, active=True, until_local=until,
                   message=f"Focus is on until {until}. Reminders will wait and show when it ends.")


def save_routine(name: Any = None, apps: Any = None) -> Dict[str, Any]:
    op = "save_routine"
    try:
        saved = local_store.get_store().add_routine(name, apps)
    except local_store.StoreError as exc:
        return _fail(op, False, str(exc))
    ok = any(r["id"] == saved["id"] for r in local_store.get_store().list_routines())
    return _result(op, False, success=ok, verified=ok, verification="stored_and_read_back" if ok else "not_confirmed", routine=saved,
                   message=(f"Saved the routine “{saved['name']}”: it opens {', '.join(saved['apps'])}. Say its name any time to run it."
                            if ok else "I tried to save the routine but couldn't confirm it was stored."))


def list_routines(_args: Any = None) -> Dict[str, Any]:
    routines = local_store.get_store().list_routines()
    if not routines:
        return _result("list_routines", True, success=True, routines=[], message="You don't have any routines yet.")
    return _result("list_routines", True, success=True, routines=routines,
                   message="Routines: " + "; ".join(f"{r['name']} (opens {', '.join(r['apps'])})" for r in routines) + ".")


HEALTH_FN: Optional[Callable[[], List[Dict[str, Any]]]] = None   # set by the app; swapped in tests


def my_day(_args: Any = None) -> Dict[str, Any]:
    """What is on today: reminders still waiting, heads-ups about this computer, and the weather if a city is saved."""
    op = "my_day"
    now = datetime.now().astimezone()
    waiting = []
    for r in local_store.get_store().list_reminders():
        if r.get("delivered"):
            continue
        due = datetime.strptime(r["due_utc"], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
        if due.date() <= now.date():
            waiting.append({"text": r["text"], "time": due.strftime("%I:%M %p").lstrip("0"), "repeats": (r.get("repeat") or "none") != "none"})
    heads_up: List[str] = []
    try:
        fn = HEALTH_FN
        if fn is None:
            from modules import health_watch
            fn = health_watch.check_health
        heads_up = [str(i.get("title")) for i in fn() if i.get("title")]
    except Exception:
        pass
    weather = None
    city = getattr(Config, "USER_CITY", "")
    if city:
        w = get_weather(city, 3)
        weather = w.get("message") if w.get("success") else None
    parts = []
    parts.append("Reminders today: " + "; ".join(f"{r['text']} at {r['time']}" for r in waiting) + "." if waiting else "No reminders waiting today.")
    if heads_up:
        parts.append("Heads-up about this computer: " + "; ".join(heads_up) + ".")
    if weather:
        parts.append(weather)
    elif not city:
        parts.append("(No city saved, so no weather. It can be set on the Account page.)")
    return _result(op, True, success=True, reminders_today=waiting, heads_up=heads_up, weather=weather, message="\n".join(parts))


# ---------------------------------------------------------------- screenshots
def delete_file(path: str) -> Dict[str, Any]:
    """Move ONE file from the person's own folders to the Trash / Recycle Bin (so it can be restored)."""
    op = "delete_file"
    try:
        target = Path(str(path)).expanduser().resolve()
    except Exception:
        return _fail(op, False, "That doesn't look like a file path.")
    home = Path.home().resolve()
    if not target.exists():
        return _fail(op, False, "I can't find that file, so nothing was deleted.")
    if target.is_dir():
        return _fail(op, False, "That is a folder. I only delete single files, so I left it alone.")
    inside_home = home in target.parents
    protected = any(part in ("Library", ".ssh", ".config", "Applications", ".Trash") or part.startswith(".")
                    for part in target.relative_to(home).parts[:-1]) if inside_home else True
    if not inside_home or protected:
        return _fail(op, False, "That file is outside your own folders (or is a system file), so I won't touch it.")
    key = sys.platform
    try:
        if key == "darwin":
            script = f'tell application "Finder" to delete POSIX file "{str(target)}"'
            subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=20)
        elif key.startswith("win"):
            ps = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
                  f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{str(target)}','OnlyErrorDialogs','SendToRecycleBin')")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20)
        else:
            subprocess.run(["gio", "trash", str(target)], capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        return _fail(op, False, "I couldn't find a way to move files to the Trash on this computer.")
    except subprocess.TimeoutExpired:
        return _fail(op, False, "Moving the file to the Trash timed out.")
    if target.exists():
        return _fail(op, False, "The file is still there, so it wasn't deleted. Your Mac may have blocked it.")
    return {"operation": op, "success": True, "read_only": False, "warnings": [], "path": str(target),
            "verification": "file_gone", "verified": True,
            "message": f"Moved {target.name} to the Trash. You can still restore it from there."}


def take_screenshot() -> Dict[str, Any]:
    """Save a picture of the screen under Pictures/Pingpal Screenshots. Success only if a non-empty PNG exists."""
    op = "take_screenshot"
    folder = Path.home() / "Pictures" / "Pingpal Screenshots"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return _fail(op, False, "I couldn't create the Pingpal Screenshots folder in Pictures.")
    target = folder / f"Pingpal Screenshot {time.strftime('%Y-%m-%d at %H.%M.%S')}.png"
    key = sys.platform
    try:
        if key == "darwin":
            cmd = ["/usr/sbin/screencapture", "-x", "-t", "png", str(target)]
        elif key.startswith("win"):
            ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
                  "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
                  "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
                  "$g=[System.Drawing.Graphics]::FromImage($bmp);"
                  "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
                  f"$bmp.Save('{str(target)}',[System.Drawing.Imaging.ImageFormat]::Png)")
            cmd = ["powershell", "-NoProfile", "-Command", ps]
        else:
            cmd = ["gnome-screenshot", "-f", str(target)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        return _fail(op, False, "I couldn't find a screenshot tool on this computer.")
    except subprocess.TimeoutExpired:
        return _fail(op, False, "The screenshot timed out.")
    ok = target.exists() and target.stat().st_size > 0
    if not ok:
        hint = (" On a Mac, allow Screen Recording for Terminal (or Python) in System Settings > Privacy & Security, "
                "then try again." if key == "darwin" else "")
        return _fail(op, False, "I couldn't save a screenshot." + hint)
    return {"operation": op, "success": True, "read_only": False, "warnings": [],
            "path": str(target), "verification": "file_exists_nonempty", "verified": True,
            "message": f"Saved a screenshot of your screen: {target.name} (in Pictures > Pingpal Screenshots). "
                       "I can't see the picture itself, so I can't describe it."}
