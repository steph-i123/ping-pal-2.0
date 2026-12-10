"""
Backend for the new Pingpal interface (bubble / chat panel / full app).

All the *thinking* still happens in the chat engine; this module only serves the
app's own pages of data: profile, fix history, problems that keep coming back,
and the status of the "brain" (the AI model).
"""
from __future__ import annotations

import json
import re
import logging
import os
import platform
import threading
import time
import urllib.request
from datetime import timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from flask import Blueprint, jsonify, render_template, request

from config import Config
from modules import autostart as autostart_mod
from modules import assistant_actions, brain_config, health_watch, image_upload, local_store, privacy
from modules.session_memory import session_memory
from modules.work_actions import _parse_local_datetime, normalize_provider

logger = logging.getLogger(__name__)

PROFILE_PATH = Path(os.environ.get("PINGPAL_PROFILE_PATH", "data/profile.json"))
_lock = threading.Lock()
_MAX_NAME = 60
_MAX_EMAIL = 120

# A problem "keeps coming back" when the same fix ran this often.
_MAX_CITY = 80
_CITY_RE = re.compile(r"^[^\W\d_][\w .,'\-]{0,78}$", re.UNICODE)
RECURRING_MIN_RUNS = 3
RECURRING_WINDOW_DAYS = 14


def _clean_text(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def load_profile(path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path or PROFILE_PATH)
    data: Dict[str, Any] = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    return {
        "display_name": _clean_text(data.get("display_name"), _MAX_NAME),
        "email": _clean_text(data.get("email"), _MAX_EMAIL),
        "mail_provider": normalize_provider(data.get("mail_provider")) or "default",
        "city": _clean_text(data.get("city"), _MAX_CITY) if _CITY_RE.match(_clean_text(data.get("city"), _MAX_CITY)) else "",
        "units": "imperial" if data.get("units") == "imperial" else "metric",
    }


def save_profile(update: Dict[str, Any], path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path or PROFILE_PATH)
    current = load_profile(path)
    if "display_name" in update:
        current["display_name"] = _clean_text(update.get("display_name"), _MAX_NAME)
    if "email" in update:
        email = _clean_text(update.get("email"), _MAX_EMAIL)
        if email and not _looks_like_email(email):
            raise ValueError("That email address doesn't look right.")
        current["email"] = email
    if "mail_provider" in update:
        provider = normalize_provider(update.get("mail_provider"))
        if provider is None:
            raise ValueError("Pick one of: default mail app, Gmail, Yahoo, Outlook.")
        current["mail_provider"] = provider
    if "city" in update:
        city = _clean_text(update.get("city"), _MAX_CITY)
        if city and not _CITY_RE.match(city):
            raise ValueError("Use just a city name, like Edmonton or Paris, France.")
        current["city"] = city
    if "units" in update:
        if update.get("units") not in ("metric", "imperial"):
            raise ValueError("Pick °C or °F.")
        current["units"] = update["units"]
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    apply_profile(current)
    return current


def apply_profile(profile: Dict[str, Any]) -> None:
    """Profile choices that change how tools behave."""
    Config.EMAIL_PROVIDER = profile.get("mail_provider") or "default"
    Config.USER_CITY = profile.get("city") or ""
    Config.USER_UNITS = profile.get("units") or "metric"


def _looks_like_email(value: str) -> bool:
    from modules.work_actions import _EMAIL_RE
    return bool(_EMAIL_RE.match(value))


def humanize_tool(name: str) -> str:
    return str(name or "").replace("_", " ").strip().capitalize()


def _iso_utc(ts: Any) -> Optional[str]:
    if not ts:
        return None
    text = str(ts).replace(" ", "T")
    return text if text.endswith("Z") else text + "Z"


def build_recurring(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Turn per-tool run counts into reminders. No wording of the user's messages is
    inspected: this is purely 'the same fix keeps being needed'."""
    out = []
    for row in rows:
        runs = int(row.get("runs") or 0)
        if runs < RECURRING_MIN_RUNS:
            continue
        label = humanize_tool(row.get("tool_name"))
        days = int(row.get("days_seen") or 1)
        failed = runs - int(row.get("successes") or 0)
        message = (f"“{label}” has been needed {runs} times in the last {RECURRING_WINDOW_DAYS} days"
                   f" (on {days} different day{'s' if days != 1 else ''}).")
        if failed:
            message += f" {failed} of those didn't work."
        out.append({
            "tool": row.get("tool_name"), "label": label, "runs": runs, "days": days,
            "failed": failed, "first_seen": _iso_utc(row.get("first_seen")),
            "last_seen": _iso_utc(row.get("last_seen")), "message": message,
            "ask_prompt": (f"The fix “{label}” has been needed {runs} times in the last "
                           f"{RECURRING_WINDOW_DAYS} days. Why might this keep happening, and "
                           "what can I do to stop it for good?"),
        })
    return out


def brain_snapshot(provider: Any, deep: bool = False) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "provider": getattr(provider, "name", "unknown"),
        "model": getattr(provider, "model", "") or "",
        "source": getattr(provider, "source", "local"),
        "is_paid": bool(getattr(provider, "is_paid", False)),
        "vision": bool(getattr(provider, "supports_vision", False)),
        "role": "testing" if getattr(provider, "name", "") == "ollama" else "production",
        "offline_mode": bool(getattr(provider, "offline_mode", False)),
        "has_fallback": bool(getattr(provider, "has_fallback", False)),
    }
    try:
        health = provider.health_check()
        info.update({"ready": bool(health.ready), "status": health.status, "message": health.message})
    except Exception:
        info.update({"ready": False, "status": "error", "message": "Could not check the AI right now."})
    if deep and (info["provider"] == "ollama" or info["has_fallback"]):
        info["installed_models"] = _ollama_models()
    return info


def _ollama_models() -> List[str]:
    try:
        url = Config.OLLAMA_BASE_URL.rstrip("/") + "/api/tags"
        with urllib.request.urlopen(url, timeout=2) as resp:  # local-only URL from config
            data = json.loads(resp.read().decode("utf-8"))
        return sorted(str(m.get("name")) for m in data.get("models", []) if m.get("name"))[:30]
    except Exception:
        return []


# ---- reminders: a background watcher fires a desktop notification even when the window is hidden ----
_UNSEEN: List[Dict[str, Any]] = []
_UNSEEN_LOCK = threading.Lock()
NOTIFY_FN: Optional[Callable[[str, str], Any]] = None   # swapped in tests
ON_DUE: Optional[Callable[[List[Dict[str, Any]]], Any]] = None   # the desktop shell uses this to pop its window up


def fire_due_reminders() -> int:
    """Mark due reminders delivered, notify the desktop, and queue them for the chat window to show."""
    try:
        due = local_store.get_store().due_reminders(mark_delivered=True)
    except Exception:
        return 0
    if not due:
        return 0
    from modules import notifier
    send = NOTIFY_FN or notifier.notify
    for r in due:
        try:
            send("Pingpal reminder", str(r.get("text") or ""))
        except Exception:
            pass
    with _UNSEEN_LOCK:
        _UNSEEN.extend(due)
    logger.info("Reminder due: %s", [str(r.get("text")) for r in due])
    print("[pingpal] reminder due: " + "; ".join(str(r.get("text")) for r in due), flush=True)
    if ON_DUE is not None:
        try:
            ON_DUE(due)
        except Exception:
            logger.exception("reminder window hook")
    return len(due)


def take_unseen_reminders() -> List[Dict[str, Any]]:
    with _UNSEEN_LOCK:
        items = list(_UNSEEN)
        _UNSEEN.clear()
    return items


LAB_HANDLER: Any = None   # set by app.py: the chat handler whose provider can research ideas


def _lab_research() -> None:
    try:
        h = LAB_HANDLER
        if h is None or not h._cloud_brain_active():
            return
        from modules import skill_lab
        skill_lab.research_pass(h.provider, h.os_detector.detect_os(), notify=NOTIFY_FN or __import__("modules.notifier", fromlist=["x"]).notify)
    except Exception:
        logger.exception("skill lab")


def start_reminder_watcher(interval: float = 15.0) -> threading.Thread:
    """Checks for due reminders every few seconds, independent of any open window."""
    def loop():
        last_lab = time.time()
        while True:
            try:
                if assistant_actions.focus_left() <= 0:
                    fire_due_reminders()
                if LAB_HANDLER is not None and time.time() - last_lab > 1800:   # every 30 minutes, quietly
                    last_lab = time.time()
                    _lab_research()
            except Exception:
                logger.exception("reminder watcher")
            time.sleep(interval)
    t = threading.Thread(target=loop, name="pingpal-reminders", daemon=True)
    t.start()
    return t



def create_blueprint(chat_handler: Any, provider_factory: Any = None, env_path: Any = None, health_fn: Any = None) -> Blueprint:
    bp = Blueprint("pingpal_app", __name__)

    def factory(**kw):
        if provider_factory is not None:
            return provider_factory(**kw)
        from modules.ai.factory import create_provider
        return create_provider(**kw)

    def store():
        return local_store.get_store()

    def fail(message, code=400):
        return jsonify({"success": False, "error": message}), code

    last_purge = {"at": 0.0}

    def run_retention(force=False):
        """Apply the person's chat-retention choice (at most once an hour) and lock down data files."""
        if not force and time.time() - last_purge["at"] < 3600:
            return
        last_purge["at"] = time.time()
        try:
            chat_handler.chat_database.purge_older_than(privacy.load()["retention_days"], privacy.AUDIT_KEEP_DAYS)
            privacy.tighten_permissions([Path(chat_handler.chat_database.db_path), Path(chat_handler.chat_database.db_path).parent / "data",
                                         local_store.DEFAULT_PATH, local_store.DEFAULT_PATH.parent, PROFILE_PATH, privacy.PRIVACY_PATH,
                                         image_upload.UPLOAD_DIR, Path(".env")])
        except Exception:
            logger.exception("retention/permissions pass failed")

    run_retention(force=True)

    @bp.route("/")
    def home():
        # The welcome (hero) page comes first. The side widget and the chat itself skip it.
        if request.args.get("window") == "widget" or request.args.get("view") == "app":
            return render_template("pingpal/app.html")
        return render_template("pingpal/hero.html")

    @bp.route("/app")
    def chat_app():
        return render_template("pingpal/app.html")

    @bp.route("/pp/api/state")
    def state():
        profile = load_profile()
        run_retention()
        return jsonify({
            "privacy": {"consent_required": privacy.consent_required(chat_handler.provider),
                        "cloud": privacy.is_cloud(chat_handler.provider)},
            "profile": profile,
            "computer": {"system": platform.system(), "name": platform.node()[:40]},
            "brain": brain_snapshot(chat_handler.provider),
        })

    @bp.route("/pp/api/fixes")
    def fixes():
        limit = max(1, min(int(request.args.get("limit", 50) or 50), 200))
        rows = chat_handler.chat_database.get_recent_activity(limit=limit, mutating_only=True)
        return jsonify({"fixes": [{
            "id": r.get("id"), "label": humanize_tool(r.get("tool_name")),
            "summary": r.get("summary") or humanize_tool(r.get("tool_name")),
            "success": bool(r.get("success")), "undo_hint": r.get("undo_hint") if r.get("success") else None,
            "when": _iso_utc(r.get("timestamp")),
        } for r in rows]})

    @bp.route("/pp/api/recurring")
    def recurring():
        rows = chat_handler.chat_database.get_activity_counts(days=RECURRING_WINDOW_DAYS, mutating_only=True)
        return jsonify({"reminders": build_recurring(rows), "window_days": RECURRING_WINDOW_DAYS})

    @bp.route("/pp/api/profile", methods=["GET", "POST"])
    def profile():
        if request.method == "GET":
            return jsonify(load_profile())
        data = request.get_json(silent=True) or {}
        try:
            return jsonify({"success": True, "profile": save_profile(data)})
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/pp/api/brain")
    def brain():
        info = brain_snapshot(chat_handler.provider, deep=True)
        info.update({"api_key_saved": brain_config.key_saved(), "paid_enabled": bool(Config.ALLOW_PAID_PROVIDER), "offline_fallback": (Config.AI_FALLBACK_PROVIDER or "none") == "ollama",
                     "daily_limit": Config.FREE_DAILY_AI_MESSAGES,
                     "claude_models": [{"id": k, "label": v} for k, v in brain_config.CLAUDE_MODELS.items()]})
        return jsonify(info)

    @bp.route("/pp/api/brain/use-claude", methods=["POST"])
    def use_claude():
        d = request.get_json(silent=True) or {}
        res = brain_config.switch_to_claude(chat_handler, d.get("api_key"), d.get("model"), d.get("accept_cost") is True, factory, env_path,
                                         offline_fallback=d.get("offline_fallback", True) is not False,
                                         allow_images=d.get("allow_images") is True)
        return jsonify(res), (200 if res["success"] else 400)

    @bp.route("/pp/api/brain/use-ollama", methods=["POST"])
    def use_ollama():
        d = request.get_json(silent=True) or {}
        res = brain_config.switch_to_ollama(chat_handler, d.get("model"), factory, env_path)
        return jsonify(res), (200 if res["success"] else 400)

    # ---- privacy & security ----
    def privacy_view():
        st = privacy.load()
        counts = chat_handler.chat_database.data_counts()
        try:
            pictures = sum(1 for p in image_upload.UPLOAD_DIR.iterdir() if p.is_file())
        except OSError:
            pictures = 0
        return {
            "cloud_brain": privacy.is_cloud(chat_handler.provider),
            "consent_required": privacy.consent_required(chat_handler.provider),
            "consent_given": privacy.consent_given(), "test_mode": privacy.test_mode(),
            "consent_at": st["consent_at"], "send_images": st["send_images"],
            "retention_days": st["retention_days"], "retention_choices": list(privacy.RETENTION_CHOICES),
            "stored": {**counts, "contacts": len(store().list_contacts()), "company_notes": len(store().list_docs()), "notes": len(store().list_notes()), "routines": len(store().list_routines()),
                       "reminders": len(store().list_reminders()), "pictures": pictures},
        }

    @bp.route("/pp/api/privacy")
    def privacy_get():
        return jsonify(privacy_view())

    @bp.route("/pp/api/privacy/consent", methods=["POST"])
    def privacy_consent():
        d = request.get_json(silent=True) or {}
        if d.get("allow") is True:
            privacy.record_consent(send_images=d.get("send_images") is True)
        elif d.get("allow") is False:
            privacy.withdraw_consent()
        else:
            return fail("allow must be true or false")
        return jsonify({"success": True, **privacy_view()})

    @bp.route("/pp/api/privacy/settings", methods=["POST"])
    def privacy_settings():
        d = request.get_json(silent=True) or {}
        try:
            privacy.update_settings(d.get("send_images"), d.get("retention_days"))
        except ValueError as exc:
            return fail(str(exc))
        run_retention(force=True)
        return jsonify({"success": True, **privacy_view()})

    @bp.route("/pp/api/privacy/export")
    def privacy_export():
        data = privacy.export_all(chat_handler.chat_database, store(), load_profile())
        resp = jsonify(data)
        resp.headers["Content-Disposition"] = "attachment; filename=pingpal-my-data.json"
        return resp

    @bp.route("/pp/api/privacy/delete", methods=["POST"])
    def privacy_delete():
        d = request.get_json(silent=True) or {}
        if d.get("confirm") != "DELETE":
            return fail('Type DELETE to confirm.')
        try:
            result = privacy.delete_data(d.get("scope"), chat_handler.chat_database, store(), image_upload.UPLOAD_DIR, PROFILE_PATH,
                                         on_clear_memory=session_memory.clear_all)
        except ValueError as exc:
            return fail(str(exc))
        if d.get("scope") == "everything":
            apply_profile(load_profile())
        return jsonify({"success": True, "result": result, **privacy_view()})

    @bp.route("/pp/api/audit")
    def audit():
        limit = max(1, min(int(request.args.get("limit", 100) or 100), 500))
        rows = chat_handler.chat_database.get_audit_log(limit)
        return jsonify({"entries": [{
            "when": _iso_utc(r.get("timestamp")), "label": humanize_tool(r.get("tool_name")),
            "summary": r.get("summary") or "", "success": bool(r.get("success")),
            "how": "Automatic check (read-only)" if r.get("read_only") else ("You approved this" if r.get("approved") else "Changed something"),
            "undo_hint": r.get("undo_hint") if (r.get("success") and not r.get("read_only")) else None,
        } for r in rows]})

    # ---- contacts ----
    @bp.route("/pp/api/contacts", methods=["GET", "POST"])
    def contacts():
        if request.method == "GET":
            return jsonify({"contacts": store().list_contacts()})
        d = request.get_json(silent=True) or {}
        try:
            return jsonify({"success": True, "contact": store().add_contact(d.get("name"), d.get("email"), d.get("nickname"))})
        except local_store.StoreError as exc:
            return fail(str(exc))

    @bp.route("/pp/api/contacts/<int:contact_id>", methods=["DELETE"])
    def contact_delete(contact_id):
        return jsonify({"success": store().delete_contact(contact_id)})

    # ---- company help ----
    @bp.route("/pp/api/company-help", methods=["GET", "POST"])
    def company_help():
        if request.method == "GET":
            return jsonify({"docs": store().list_docs()})
        d = request.get_json(silent=True) or {}
        try:
            return jsonify({"success": True, "doc": store().add_doc(d.get("title"), d.get("text"))})
        except local_store.StoreError as exc:
            return fail(str(exc))

    @bp.route("/pp/api/company-help/<int:doc_id>", methods=["DELETE"])
    def company_help_delete(doc_id):
        return jsonify({"success": store().delete_doc(doc_id)})

    # ---- personal reminders ----
    @bp.route("/pp/api/my-reminders", methods=["GET", "POST"])
    def my_reminders():
        if request.method == "GET":
            return jsonify({"reminders": [{**r, "due_utc": _iso_utc(r["due_utc"])} for r in store().list_reminders()]})
        d = request.get_json(silent=True) or {}
        from datetime import datetime as _dt, timedelta as _td
        try:
            if d.get("in_minutes") not in (None, ""):
                due = _dt.now().astimezone() + _td(minutes=int(d["in_minutes"]))
            else:
                naive = _parse_local_datetime(d.get("at"))
                if naive is None:
                    return fail("Pick a date and time.")
                due = naive.astimezone()
            return jsonify({"success": True, "reminder": store().add_reminder(d.get("text"), due, d.get("repeat") or "none")})
        except (ValueError, TypeError) as exc:
            return fail(str(exc) if isinstance(exc, local_store.StoreError) else "I couldn't understand that time.")

    @bp.route("/pp/api/my-reminders/<int:reminder_id>", methods=["DELETE"])
    def my_reminder_delete(reminder_id):
        return jsonify({"success": store().delete_reminder(reminder_id)})

    @bp.route("/pp/api/reminders/due")
    def reminders_due():
        if focus_left() > 0:   # focus mode: reminders wait, nothing is lost
            return jsonify({"due": [], "focus_until": focus_until_iso()})
        fire_due_reminders()
        return jsonify({"due": take_unseen_reminders()})

    # ---- focus mode, notes, routines, morning briefing ----
    def focus_left() -> float:
        return assistant_actions.focus_left()

    def focus_until_iso():
        until = assistant_actions.FOCUS["until"]
        return _iso_utc(time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(until))) if focus_left() > 0 else None

    @bp.route("/pp/api/focus", methods=["GET", "POST"])
    def focus_mode():
        if request.method == "POST":
            d = request.get_json(silent=True) or {}
            try:
                minutes = int(d.get("minutes"))
            except (TypeError, ValueError):
                return fail("How many minutes?")
            if not 0 <= minutes <= 240:
                return fail("Focus time can be up to 4 hours.")
            assistant_actions.set_focus(minutes)
        return jsonify({"success": True, "active": focus_left() > 0, "until": focus_until_iso()})

    @bp.route("/pp/api/notes", methods=["GET", "POST"])
    def notes():
        if request.method == "GET":
            return jsonify({"notes": store().list_notes()})
        try:
            return jsonify({"success": True, "note": store().add_note((request.get_json(silent=True) or {}).get("text"))})
        except local_store.StoreError as exc:
            return fail(str(exc))

    @bp.route("/pp/api/notes/<int:note_id>", methods=["DELETE"])
    def note_delete(note_id):
        return jsonify({"success": store().delete_note(note_id)})

    @bp.route("/pp/api/routines", methods=["GET", "POST"])
    def routines():
        if request.method == "GET":
            return jsonify({"routines": store().list_routines()})
        d = request.get_json(silent=True) or {}
        try:
            return jsonify({"success": True, "routine": store().add_routine(d.get("name"), d.get("apps"))})
        except local_store.StoreError as exc:
            return fail(str(exc))

    @bp.route("/pp/api/routines/<int:routine_id>", methods=["DELETE"])
    def routine_delete(routine_id):
        return jsonify({"success": store().delete_routine(routine_id)})

    # ---- heads-up, start at login ----
    @bp.route("/pp/api/access", methods=["GET", "POST"])
    def access():
        from modules import access_levels
        if request.method == "POST":
            d = request.get_json(silent=True) or {}
            try:
                return jsonify({"success": True, **access_levels.set_fix_mode(str(d.get("fix_mode")))})
            except ValueError as exc:
                return jsonify({"success": False, "error": str(exc)}), 400
        return jsonify({"success": True, **access_levels.get()})

    @bp.route("/pp/api/heads-up")
    def heads_up():
        return jsonify({"items": (health_fn or health_watch.check_health)()})

    @bp.route("/pp/api/autostart", methods=["GET", "POST"])
    def autostart():
        if request.method == "GET":
            return jsonify(autostart_mod.status())
        d = request.get_json(silent=True) or {}
        res = autostart_mod.enable() if d.get("enabled") is True else autostart_mod.disable()
        return jsonify(res), (200 if res.get("success") else 400)

    @bp.route("/pp/api/brain/test", methods=["POST"])
    def brain_test():
        """One tiny real request so you can see the brain answers (costs a few tokens on paid providers)."""
        started = time.time()
        try:
            resp = chat_handler.provider.chat(
                [{"role": "user", "content": "Reply with exactly: Pingpal brain is working."}],
                tools=None, system_prompt="You are a connectivity test. Be brief.",
            )
        except Exception:
            return jsonify({"success": False, "error": "The brain did not answer."}), 200
        if getattr(resp, "error_code", None):
            return jsonify({"success": False, "error": getattr(resp, "error_message", None) or "The brain returned an error."})
        return jsonify({"success": True, "reply": (resp.text or "")[:200],
                        "seconds": round(time.time() - started, 1)})

    @bp.route("/pp/api/history")
    def history():
        sid = (request.args.get("session_id") or "")[:64]
        if not sid:
            return jsonify({"messages": []})
        rows = chat_handler.chat_database.get_conversation_history(sid, limit=30)
        msgs = []
        for r in rows:
            if r.get("user_message"):
                msgs.append({"role": "user", "text": r["user_message"]})
            if r.get("bot_response"):
                msgs.append({"role": "bot", "text": r["bot_response"]})
        return jsonify({"messages": msgs})

    return bp
