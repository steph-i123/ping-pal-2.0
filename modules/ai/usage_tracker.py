"""
Per-session / per-user AI usage tracking for cost protection.

SQLite-backed so it can later move to a production database.
Never stores API keys.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Optional

from config import Config

logger = logging.getLogger(__name__)


class AIUsageTracker:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(Path(Config.DATABASE_PATH).with_name("ai_usage.db"))
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS daily_usage (
                        usage_key TEXT NOT NULL,
                        usage_date TEXT NOT NULL,
                        message_count INTEGER NOT NULL DEFAULT 0,
                        PRIMARY KEY (usage_key, usage_date)
                    )
                    """
                )
                conn.commit()

    @staticmethod
    def _key(user_id: Optional[str], session_id: Optional[str]) -> str:
        if user_id:
            return f"user:{user_id}"
        if session_id:
            return f"session:{session_id}"
        return "session:anonymous"

    def get_daily_count(self, *, user_id: Optional[str] = None, session_id: Optional[str] = None) -> int:
        key = self._key(user_id, session_id)
        today = date.today().isoformat()
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT message_count FROM daily_usage WHERE usage_key=? AND usage_date=?",
                    (key, today),
                ).fetchone()
                return int(row[0]) if row else 0

    def can_send(
        self,
        *,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> dict:
        limit = Config.FREE_DAILY_AI_MESSAGES if limit is None else limit
        count = self.get_daily_count(user_id=user_id, session_id=session_id)
        allowed = count < limit
        return {
            "allowed": allowed,
            "count": count,
            "limit": limit,
            "remaining": max(0, limit - count),
            "message": (
                None
                if allowed
                else (
                    f"You’ve reached today’s free conversational AI limit ({limit} messages). "
                    "Quick Tools still work. Try again tomorrow, or raise FREE_DAILY_AI_MESSAGES in configuration."
                )
            ),
        }

    def record_message(
        self,
        *,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> int:
        key = self._key(user_id, session_id)
        today = date.today().isoformat()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO daily_usage (usage_key, usage_date, message_count)
                    VALUES (?, ?, 1)
                    ON CONFLICT(usage_key, usage_date)
                    DO UPDATE SET message_count = message_count + 1
                    """,
                    (key, today),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT message_count FROM daily_usage WHERE usage_key=? AND usage_date=?",
                    (key, today),
                ).fetchone()
                return int(row[0]) if row else 1


usage_tracker = AIUsageTracker()
