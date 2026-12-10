"""
Pingpal's small local database: contacts, company help notes, and reminders.

Everything stays on this computer (data/pingpal_data.db). Nothing here talks to the
network. The AI never reads this database directly: it can only call the narrow
tools (lookup_contact, search_company_help, set_reminder) that go through here.
"""
from __future__ import annotations

import calendar
import json
import math
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_PATH = Path(os.environ.get("PINGPAL_DATA_DB", "data/pingpal_data.db"))

MAX_CONTACTS = 500
MAX_DOCS = 50
MAX_DOC_CHARS = 100_000
MAX_PENDING_REMINDERS = 100
MAX_REMINDER_TEXT = 200
MAX_REMINDER_DAYS = 366
CHUNK_CHARS = 700
MAX_NOTES = 500
MAX_NOTE_CHARS = 600
MAX_ROUTINES = 12
MAX_ROUTINE_APPS = 10
REPEATS = ("none", "daily", "weekdays", "weekly", "monthly")

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_STOP = frozenset(
    "the and for how can what with this that you your are from have not but our does did need want "
    "please help when where who why which would could should into about just like get set use any "
    "all out has had was were will they them their then than too very".split()
)


class StoreError(ValueError):
    """A problem the person can fix; the message is safe to show."""


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _words(text: str) -> List[str]:
    out = []
    for w in re.findall(r"[a-z0-9]{3,}", str(text).lower()):
        if w in _STOP:
            continue
        out.append(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return out


def next_occurrence(due_utc: str, repeat: Any) -> Optional[str]:
    """When a repeating reminder should fire next, as UTC text. Works on local wall-clock time, so 9:00 stays 9:00 across DST."""
    repeat = str(repeat or "none")
    if repeat not in REPEATS or repeat == "none":
        return None
    first = datetime.strptime(due_utc, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    now = datetime.now()
    nxt = first
    for _ in range(800):  # catch up if the computer was off for a while, never loop forever
        if repeat == "daily":
            nxt = nxt + timedelta(days=1)
        elif repeat == "weekly":
            nxt = nxt + timedelta(weeks=1)
        elif repeat == "weekdays":
            nxt = nxt + timedelta(days=1)
            while nxt.weekday() >= 5:
                nxt = nxt + timedelta(days=1)
        else:  # monthly: same day number, clipped to the month's length
            y, m = nxt.year + (nxt.month // 12), nxt.month % 12 + 1
            nxt = nxt.replace(year=y, month=m, day=min(first.day, calendar.monthrange(y, m)[1]))
        if nxt > now:
            break
    return _iso(nxt.astimezone())  # a naive time is read as this computer's local time


class LocalStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or DEFAULT_PATH)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, nickname TEXT DEFAULT '',
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE, created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS docs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, chars INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER NOT NULL, idx INTEGER, text TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due_utc TEXT NOT NULL,
                    delivered INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS routines (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, apps TEXT NOT NULL);
                """
            )
            try:
                conn.execute("ALTER TABLE reminders ADD COLUMN repeat TEXT DEFAULT 'none'")
            except sqlite3.OperationalError:
                pass  # already migrated
            conn.commit()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def wipe(self) -> Dict[str, int]:
        """Delete all contacts, company notes and reminders, then compact the file."""
        counts: Dict[str, int] = {}
        with self._lock, closing(self._conn()) as conn:
            conn.execute("PRAGMA secure_delete=ON")
            for table, label in (("contacts", "contacts"), ("docs", "company_notes"), ("reminders", "reminders"),
                                 ("notes", "notes"), ("routines", "routines")):
                counts[label] = conn.execute(f"DELETE FROM {table}").rowcount
            conn.execute("DELETE FROM chunks")
            conn.commit()
            conn.execute("VACUUM")
        return counts

    # ---------------- contacts ----------------
    def add_contact(self, name: Any, email: Any, nickname: Any = "") -> Dict[str, Any]:
        name, nickname, email = _clean(name, 60), _clean(nickname, 40), _clean(email, 120)
        if not name:
            raise StoreError("Please give the contact a name.")
        if not _EMAIL_RE.match(email):
            raise StoreError("That email address doesn't look right.")
        with self._lock, closing(self._conn()) as conn:
            if conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0] >= MAX_CONTACTS:
                raise StoreError(f"That's the limit of {MAX_CONTACTS} contacts.")
            try:
                cur = conn.execute("INSERT INTO contacts(name, nickname, email) VALUES (?,?,?)", (name, nickname, email))
            except sqlite3.IntegrityError:
                raise StoreError("That email address is already in your contacts.")
            conn.commit()
            return {"id": cur.lastrowid, "name": name, "nickname": nickname, "email": email}

    def list_contacts(self) -> List[Dict[str, Any]]:
        with closing(self._conn()) as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id, name, nickname, email FROM contacts ORDER BY name COLLATE NOCASE")]

    def delete_contact(self, contact_id: int) -> bool:
        with self._lock, closing(self._conn()) as conn:
            n = conn.execute("DELETE FROM contacts WHERE id=?", (int(contact_id),)).rowcount
            conn.commit()
            return n > 0

    def find_contacts(self, query: Any, limit: int = 5) -> List[Dict[str, Any]]:
        q = _clean(query, 80).lower()
        if not q:
            return []
        q_tokens = re.findall(r"[a-z0-9]+", q)
        scored = []
        for c in self.list_contacts():
            names = [c["name"].lower()] + ([c["nickname"].lower()] if c["nickname"] else [])
            tokens = set(re.findall(r"[a-z0-9]+", " ".join(names) + " " + c["email"].split("@")[0].lower()))
            if q in names or q == c["email"].lower():
                score = 100
            elif q_tokens and all(any(t.startswith(qt) for t in tokens) for qt in q_tokens):
                score = 60
            elif any(any(t.startswith(qt) for t in tokens) for qt in q_tokens):
                score = 30
            else:
                continue
            scored.append((score, c))
        scored.sort(key=lambda s: (-s[0], s[1]["name"].lower()))
        return [c for _, c in scored[:limit]]

    # ---------------- company help ----------------
    @staticmethod
    def _chunk(text: str) -> List[str]:
        chunks, cur = [], ""
        for para in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
            para = para.strip()
            while len(para) > CHUNK_CHARS:
                cut = para.rfind(" ", 0, CHUNK_CHARS)
                cut = cut if cut > 200 else CHUNK_CHARS
                if cur:
                    chunks.append(cur); cur = ""
                chunks.append(para[:cut].strip()); para = para[cut:].strip()
            if cur and len(cur) + len(para) + 2 > CHUNK_CHARS:
                chunks.append(cur); cur = ""
            cur = (cur + "\n\n" + para).strip() if cur else para
        if cur:
            chunks.append(cur)
        return [c for c in chunks if c]

    def add_doc(self, title: Any, text: Any) -> Dict[str, Any]:
        title = _clean(title, 100)
        text = str(text or "").replace("\x00", "").strip()
        if not title:
            raise StoreError("Please give these notes a title.")
        if len(text) < 20:
            raise StoreError("That's too short to be useful. Paste the instructions you want Pingpal to know.")
        if len(text) > MAX_DOC_CHARS:
            raise StoreError(f"That's too long (limit {MAX_DOC_CHARS:,} characters). Split it into smaller notes.")
        with self._lock, closing(self._conn()) as conn:
            if conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0] >= MAX_DOCS:
                raise StoreError(f"That's the limit of {MAX_DOCS} notes. Delete an old one first.")
            doc_id = conn.execute("INSERT INTO docs(title, chars) VALUES (?,?)", (title, len(text))).lastrowid
            chunks = self._chunk(text)
            conn.executemany("INSERT INTO chunks(doc_id, idx, text) VALUES (?,?,?)",
                             [(doc_id, i, c) for i, c in enumerate(chunks)])
            conn.commit()
            return {"id": doc_id, "title": title, "chars": len(text), "chunks": len(chunks)}

    def list_docs(self) -> List[Dict[str, Any]]:
        with closing(self._conn()) as conn:
            return [dict(r) for r in conn.execute("SELECT id, title, chars, created FROM docs ORDER BY id DESC")]

    def delete_doc(self, doc_id: int) -> bool:
        with self._lock, closing(self._conn()) as conn:
            conn.execute("DELETE FROM chunks WHERE doc_id=?", (int(doc_id),))
            n = conn.execute("DELETE FROM docs WHERE id=?", (int(doc_id),)).rowcount
            conn.commit()
            return n > 0

    def search_docs(self, query: Any, limit: int = 4) -> List[Dict[str, Any]]:
        tokens = list(dict.fromkeys(_words(_clean(query, 300))))
        if not tokens:
            return []
        with closing(self._conn()) as conn:
            rows = conn.execute("SELECT c.id, c.doc_id, c.text, d.title FROM chunks c JOIN docs d ON d.id=c.doc_id").fetchall()
        if not rows:
            return []
        n = len(rows)
        lowered = [r["text"].lower() for r in rows]
        df = {t: sum(1 for txt in lowered if t in txt) for t in tokens}
        results = []
        for r, txt in zip(rows, lowered):
            title = r["title"].lower()
            score = 0.0
            for t in tokens:
                if df[t]:
                    idf = math.log(1 + n / (1 + df[t]))
                    score += min(txt.count(t), 3) * idf
                    if t in title:
                        score += 2 * idf
            if score > 0:
                results.append((score, {"doc_id": r["doc_id"], "title": r["title"], "snippet": r["text"][:CHUNK_CHARS]}))
        results.sort(key=lambda s: -s[0])
        return [r for _, r in results[:limit]]

    # ---------------- reminders ----------------
    def add_reminder(self, text: Any, due: datetime, repeat: Any = "none") -> Dict[str, Any]:
        repeat = str(repeat or "none").strip().lower()
        if repeat not in REPEATS:
            raise StoreError("Reminders can repeat daily, on weekdays, weekly or monthly.")
        text = _clean(text, MAX_REMINDER_TEXT)
        if not text:
            raise StoreError("What should I remind you about?")
        if due.tzinfo is None:
            due = due.astimezone()  # treat naive times as this computer's local time
        now = _utcnow()
        if due.astimezone(timezone.utc) < now - timedelta(seconds=30):
            raise StoreError("That time has already passed.")
        if due.astimezone(timezone.utc) > now + timedelta(days=MAX_REMINDER_DAYS):
            raise StoreError("I can only set reminders up to a year ahead.")
        with self._lock, closing(self._conn()) as conn:
            if conn.execute("SELECT COUNT(*) FROM reminders WHERE delivered=0").fetchone()[0] >= MAX_PENDING_REMINDERS:
                raise StoreError("You have a lot of waiting reminders. Delete a few first.")
            rid = conn.execute("INSERT INTO reminders(text, due_utc, repeat) VALUES (?,?,?)", (text, _iso(due), repeat)).lastrowid
            conn.commit()
        return {"id": rid, "text": text, "due_utc": _iso(due), "repeat": repeat}

    def get_reminder(self, reminder_id: int) -> Optional[Dict[str, Any]]:
        with closing(self._conn()) as conn:
            row = conn.execute("SELECT id, text, due_utc, delivered, repeat FROM reminders WHERE id=?", (int(reminder_id),)).fetchone()
        return dict(row) if row else None

    def list_reminders(self) -> List[Dict[str, Any]]:
        cutoff = _iso(_utcnow() - timedelta(days=7))
        with closing(self._conn()) as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id, text, due_utc, delivered, repeat FROM reminders WHERE delivered=0 OR due_utc>=? "
                "ORDER BY delivered, due_utc", (cutoff,))]

    def due_reminders(self, mark_delivered: bool = True) -> List[Dict[str, Any]]:
        now = _iso(_utcnow())
        with self._lock, closing(self._conn()) as conn:
            rows = [dict(r) for r in conn.execute(
                "SELECT id, text, due_utc, repeat FROM reminders WHERE delivered=0 AND due_utc<=? ORDER BY due_utc", (now,))]
            if mark_delivered and rows:
                conn.executemany("UPDATE reminders SET delivered=1 WHERE id=?", [(r["id"],) for r in rows])
                for r in rows:  # a repeating reminder queues its next time once this one has been shown
                    nxt = next_occurrence(r["due_utc"], r.get("repeat"))
                    if nxt:
                        conn.execute("INSERT INTO reminders(text, due_utc, repeat) VALUES (?,?,?)", (r["text"], nxt, r["repeat"]))
                conn.commit()
        return rows

    # ---------------- personal notes ("remember that...") ----------------
    def add_note(self, text: Any) -> Dict[str, Any]:
        text = _clean(text, MAX_NOTE_CHARS)
        if not text:
            raise StoreError("What should I remember?")
        with self._lock, closing(self._conn()) as conn:
            if conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] >= MAX_NOTES:
                raise StoreError("You have a lot of notes saved. Delete a few first.")
            nid = conn.execute("INSERT INTO notes(text) VALUES (?)", (text,)).lastrowid
            conn.commit()
        return {"id": nid, "text": text}

    def get_note(self, note_id: int) -> Optional[Dict[str, Any]]:
        with closing(self._conn()) as conn:
            row = conn.execute("SELECT id, text, created FROM notes WHERE id=?", (int(note_id),)).fetchone()
        return dict(row) if row else None

    def list_notes(self, limit: int = 200) -> List[Dict[str, Any]]:
        with closing(self._conn()) as conn:
            return [dict(r) for r in conn.execute("SELECT id, text, created FROM notes ORDER BY id DESC LIMIT ?", (int(limit),))]

    def find_notes(self, query: Any, limit: int = 8) -> List[Dict[str, Any]]:
        """Notes sharing the most words with the query; newest first when scores tie. Empty query = latest notes."""
        q = set(_words(_clean(query, 200)))
        notes = self.list_notes(MAX_NOTES)
        if not q:
            return notes[:limit]
        scored = []
        for n in notes:
            hit = len(q & set(_words(n["text"])))
            if hit:
                scored.append((hit, n))
        scored.sort(key=lambda t: (-t[0], -t[1]["id"]))
        return [n for _, n in scored[:limit]]

    def delete_note(self, note_id: int) -> bool:
        with self._lock, closing(self._conn()) as conn:
            n = conn.execute("DELETE FROM notes WHERE id=?", (int(note_id),)).rowcount
            conn.commit()
            return n > 0

    # ---------------- routines (a named list of apps to open) ----------------
    def add_routine(self, name: Any, apps: Any) -> Dict[str, Any]:
        name = _clean(name, 40)
        if isinstance(apps, str):
            apps = apps.split(",")
        cleaned = []
        for a in apps or []:
            a = _clean(a, 40)
            if a and a.lower() not in [c.lower() for c in cleaned]:
                cleaned.append(a)
        if not name:
            raise StoreError("Please name the routine.")
        if not cleaned:
            raise StoreError("Add at least one app to open.")
        if len(cleaned) > MAX_ROUTINE_APPS:
            raise StoreError(f"A routine can open up to {MAX_ROUTINE_APPS} apps.")
        with self._lock, closing(self._conn()) as conn:
            if conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0] >= MAX_ROUTINES:
                raise StoreError("You have the maximum number of routines. Delete one first.")
            try:
                rid = conn.execute("INSERT INTO routines(name, apps) VALUES (?,?)", (name, json.dumps(cleaned))).lastrowid
            except sqlite3.IntegrityError:
                raise StoreError("You already have a routine with that name.")
            conn.commit()
        return {"id": rid, "name": name, "apps": cleaned}

    def list_routines(self) -> List[Dict[str, Any]]:
        with closing(self._conn()) as conn:
            return [{"id": r["id"], "name": r["name"], "apps": json.loads(r["apps"])}
                    for r in conn.execute("SELECT id, name, apps FROM routines ORDER BY id")]

    def delete_routine(self, routine_id: int) -> bool:
        with self._lock, closing(self._conn()) as conn:
            n = conn.execute("DELETE FROM routines WHERE id=?", (int(routine_id),)).rowcount
            conn.commit()
            return n > 0

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._lock, closing(self._conn()) as conn:
            n = conn.execute("DELETE FROM reminders WHERE id=?", (int(reminder_id),)).rowcount
            conn.commit()
            return n > 0


_store: Optional[LocalStore] = None
_store_lock = threading.Lock()


def get_store() -> LocalStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = LocalStore(DEFAULT_PATH)
        return _store


def set_store(store: Optional[LocalStore]) -> None:
    """Swap the shared store (used by tests)."""
    global _store
    with _store_lock:
        _store = store
