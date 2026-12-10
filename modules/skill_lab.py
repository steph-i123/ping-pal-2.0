"""Pingpal's "things I couldn't do yet" notebook.

When a computer task fails, Pingpal writes it down. Later, while you're idle, it asks Claude for a different
approach (a few tries only). When a script is verified to work in a real chat, it is kept as a recipe and Pingpal
tells you it can do that now. Tasks that never work are quietly forgotten. Everything stays on this computer.
Nothing here ever runs a script by itself: recipes are only offered to Claude, and the normal approval rules apply.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DB_PATH = Path(os.environ.get("PINGPAL_LAB_DB", "data/skill_lab.db"))
MAX_TRIES = 3                 # research attempts per task before giving up
GIVE_UP_DAYS = 14             # forget a task that never got solved
MAX_RESEARCH_PER_DAY = 6      # keeps API cost small
MAX_RECIPES = 60
PERMISSION_HINTS = ("-1743", "not allowed", "not authorized", "not authorised", "permission", "privacy")


def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB_PATH))
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS unfinished (
        label TEXT PRIMARY KEY, request TEXT, reason TEXT, status TEXT, tries INTEGER DEFAULT 0,
        candidate_language TEXT, candidate_script TEXT, created REAL, last_try REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS recipes (
        label TEXT PRIMARY KEY, language TEXT, script TEXT, explanation TEXT, worked_count INTEGER DEFAULT 1,
        updated REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS research_log (day TEXT, n INTEGER)")
    return c


def normalize(label: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", (label or "").lower()).strip()[:80]


def is_permission_problem(reason: str) -> bool:
    r = (reason or "").lower()
    return any(h in r for h in PERMISSION_HINTS)


def record_failure(label: str, request: str, reason: str) -> None:
    label = normalize(label)
    if not label:
        return
    status = "needs_permission" if is_permission_problem(reason) else "open"
    now = time.time()
    with closing(_conn()) as c:
        row = c.execute("SELECT label FROM unfinished WHERE label=?", (label,)).fetchone()
        if row:
            c.execute("UPDATE unfinished SET reason=?, status=? WHERE label=?", ((reason or "")[:300], status, label))
        else:
            c.execute("INSERT INTO unfinished(label, request, reason, status, created) VALUES(?,?,?,?,?)",
                      (label, (request or "")[:300], (reason or "")[:300], status, now))
        c.commit()


def record_success(label: str, language: str, script: str, explanation: str = "") -> bool:
    """Keep a script that really worked. Returns True when this task had failed before (so Pingpal can say so)."""
    label = normalize(label)
    if not label or not script:
        return False
    with closing(_conn()) as c:
        was_open = c.execute("SELECT 1 FROM unfinished WHERE label=?", (label,)).fetchone() is not None
        c.execute("DELETE FROM unfinished WHERE label=?", (label,))
        row = c.execute("SELECT worked_count FROM recipes WHERE label=?", (label,)).fetchone()
        if row:
            c.execute("UPDATE recipes SET language=?, script=?, explanation=?, worked_count=?, updated=? WHERE label=?",
                      (language, script[:3500], explanation[:300], row["worked_count"] + 1, time.time(), label))
        else:
            c.execute("INSERT INTO recipes(label, language, script, explanation, updated) VALUES(?,?,?,?,?)",
                      (label, language, script[:3500], explanation[:300], time.time()))
            c.execute("DELETE FROM recipes WHERE label IN (SELECT label FROM recipes ORDER BY updated ASC LIMIT -1 OFFSET ?)",
                      (MAX_RECIPES,))
        c.commit()
    return was_open


def forget_stale() -> int:
    cutoff = time.time() - GIVE_UP_DAYS * 86400
    with closing(_conn()) as c:
        n = c.execute("DELETE FROM unfinished WHERE created < ? OR tries >= ? AND candidate_script IS NULL",
                      (cutoff, MAX_TRIES)).rowcount
        c.commit()
    return n


def prompt_context() -> str:
    """Short text for Claude: what has worked before, and ideas for what failed."""
    try:
        with closing(_conn()) as c:
            rec = c.execute("SELECT label, language, script FROM recipes ORDER BY updated DESC LIMIT 8").fetchall()
            idea = c.execute("SELECT label, candidate_language, candidate_script FROM unfinished "
                             "WHERE candidate_script IS NOT NULL AND status='open' LIMIT 4").fetchall()
            perm = c.execute("SELECT label FROM unfinished WHERE status='needs_permission' LIMIT 4").fetchall()
    except Exception:
        return ""
    out: List[str] = []
    for r in rec:
        out.append(f"Worked before ({r['label']}, {r['language']}), reuse and adapt:\n{r['script'][:700]}")
    for r in idea:
        out.append(f"Untested idea for '{r['label']}' (failed before; try this next time they ask):\n{r['candidate_script'][:700]}")
    for r in perm:
        out.append(f"'{r['label']}' failed because macOS blocked it: tell them to allow it in System Settings > Privacy & Security > Automation.")
    return "\n".join(out)[:3500]


def _research_budget_left() -> bool:
    day = time.strftime("%Y-%m-%d")
    with closing(_conn()) as c:
        row = c.execute("SELECT n FROM research_log WHERE day=?", (day,)).fetchone()
        return (row["n"] if row else 0) < MAX_RESEARCH_PER_DAY


def _bump_budget() -> None:
    day = time.strftime("%Y-%m-%d")
    with closing(_conn()) as c:
        row = c.execute("SELECT n FROM research_log WHERE day=?", (day,)).fetchone()
        if row:
            c.execute("UPDATE research_log SET n=n+1 WHERE day=?", (day,))
        else:
            c.execute("INSERT INTO research_log(day, n) VALUES(?,1)", (day,))
        c.commit()


def research_pass(provider: Any, os_name: str = "macOS", notify=None) -> int:
    """Ask Claude for a different way to do each open task. Never runs anything. Returns how many ideas were found."""
    forget_stale()
    found = 0
    with closing(_conn()) as c:
        items = c.execute("SELECT * FROM unfinished WHERE status='open' AND candidate_script IS NULL "
                          "AND tries < ? ORDER BY created LIMIT 2", (MAX_TRIES,)).fetchall()
    for it in items:
        if not _research_budget_left():
            break
        _bump_budget()
        prompt = (
            f"The person's computer is a {os_name}. Earlier Pingpal could not do this: \"{it['request']}\" "
            f"(task: {it['label']}). It failed with: \"{it['reason']}\". Write a DIFFERENT, short, safe script that "
            "would do it (AppleScript on a Mac, PowerShell on Windows). Never download, delete, send anything or touch "
            "passwords. Reply with ONLY JSON: {\"language\": \"applescript\", \"script\": \"...\"}")
        script, lang = None, None
        try:
            resp = provider.chat([{"role": "user", "content": prompt}], tools=None,
                                 system_prompt="You write careful, minimal automation scripts. Reply with JSON only.")
            m = re.search(r"\{.*\}", getattr(resp, "text", "") or "", re.S)
            data = json.loads(m.group(0)) if m else {}
            lang, script = str(data.get("language") or ""), str(data.get("script") or "")
        except Exception as exc:
            logger.info("skill lab research failed: %s", exc)
        with closing(_conn()) as c:
            if script and lang:
                c.execute("UPDATE unfinished SET tries=tries+1, last_try=?, candidate_language=?, candidate_script=? WHERE label=?",
                          (time.time(), lang, script[:3500], it["label"]))
                found += 1
            else:
                c.execute("UPDATE unfinished SET tries=tries+1, last_try=? WHERE label=?", (time.time(), it["label"]))
            c.commit()
        if script and notify:
            try:
                notify("Pingpal", f"I have a new idea for “{it['label']}”. Ask me again and I'll try it.")
            except Exception:
                pass
    forget_stale()
    return found


def summary() -> Dict[str, Any]:
    with closing(_conn()) as c:
        return {"unfinished": [dict(r) for r in c.execute("SELECT label, status, tries FROM unfinished")],
                "recipes": [dict(r) for r in c.execute("SELECT label, worked_count FROM recipes")]}
