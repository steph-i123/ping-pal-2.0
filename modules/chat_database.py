import sqlite3
import logging
import json
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from config import Config

logger = logging.getLogger(__name__)

class ChatDatabase:
    """Handles conversation history storage and retrieval"""
    
    def __init__(self, db_path: str = None):
        """Initialize the chat database"""
        self.db_path = db_path or Config.DATABASE_PATH
        self._init_database()
    
    def _init_database(self):
        """Initialize the database with required tables"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Create conversation history table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS conversation_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL,
                        user_message TEXT NOT NULL,
                        bot_response TEXT NOT NULL,
                        os_type TEXT,
                        intent_category TEXT,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                        message_type TEXT DEFAULT 'chat'
                    )
                ''')
                
                # Create sessions table for tracking conversation sessions
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS chat_sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT UNIQUE NOT NULL,
                        os_type TEXT,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        last_activity DATETIME DEFAULT CURRENT_TIMESTAMP,
                        message_count INTEGER DEFAULT 0
                    )
                ''')
                
                # Create command_executions table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS command_executions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT,
                        command TEXT,
                        description TEXT,
                        output TEXT,
                        error TEXT,
                        success BOOLEAN,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (session_id) REFERENCES sessions (session_id)
                    )
                ''')
                
                # Create indexes for better performance
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_session_id 
                    ON conversation_history(session_id)
                ''')
                
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_timestamp 
                    ON conversation_history(timestamp)
                ''')
                
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_session_activity 
                    ON chat_sessions(last_activity)
                ''')
                
                # Create activity_log table: plain-English record of every
                # tool the new PingpalToolRegistry has run, for the "what
                # has Pingpal done to my computer" view and for measuring
                # diagnostic/fix success over time.
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS activity_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT,
                        tool_name TEXT NOT NULL,
                        read_only BOOLEAN,
                        success BOOLEAN,
                        summary TEXT,
                        reversible BOOLEAN,
                        undo_hint TEXT,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                ''')

                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_activity_session
                    ON activity_log(session_id, timestamp)
                ''')

                try:
                    cursor.execute("ALTER TABLE activity_log ADD COLUMN approved BOOLEAN")
                except sqlite3.OperationalError:
                    pass  # column already there
                conn.commit()
                logger.info("Database initialized successfully")
                
        except Exception as e:
            logger.error(f"Error initializing database: {str(e)}")

    def log_activity(self, session_id: str, tool_name: str, read_only: bool,
                      success: bool, summary: str, reversible: Optional[bool] = None,
                      undo_hint: Optional[str] = None, approved: Optional[bool] = None):
        """Record one tool execution in plain-English, queryable form."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute('''
                    INSERT INTO activity_log
                    (session_id, tool_name, read_only, success, summary, reversible, undo_hint, approved)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (session_id, tool_name, read_only, success, summary, reversible, undo_hint, approved))
                conn.commit()
        except Exception as e:
            logger.error(f"Error logging activity: {str(e)}")

    def get_activity_counts(self, days: int = 14, mutating_only: bool = True) -> List[Dict]:
        """How often each tool ran in the last N days (across all sessions).
        Used to spot problems that keep coming back."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                query = ("SELECT tool_name, COUNT(*) AS runs, "
                         "SUM(CASE WHEN success THEN 1 ELSE 0 END) AS successes, "
                         "MIN(timestamp) AS first_seen, MAX(timestamp) AS last_seen, "
                         "COUNT(DISTINCT date(timestamp)) AS days_seen "
                         "FROM activity_log WHERE timestamp >= datetime('now', ?)")
                params: list = [f"-{int(days)} days"]
                if mutating_only:
                    query += " AND read_only = 0"
                query += " GROUP BY tool_name ORDER BY runs DESC"
                return [dict(r) for r in conn.execute(query, params).fetchall()]
        except Exception as e:
            logger.error(f"Error counting activity: {str(e)}")
            return []

    def get_recent_activity(self, session_id: Optional[str] = None, limit: int = 20,
                             mutating_only: bool = False) -> List[Dict]:
        """Fetch recent tool activity, optionally scoped to one session and/or
        only actions that actually changed something (not read-only checks)."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                query = "SELECT * FROM activity_log WHERE 1=1"
                params: list = []
                if session_id:
                    query += " AND session_id = ?"
                    params.append(session_id)
                if mutating_only:
                    query += " AND read_only = 0"
                query += " ORDER BY timestamp DESC LIMIT ?"
                params.append(limit)
                rows = conn.execute(query, params).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error fetching activity log: {str(e)}")
            return []
    
    def store_message(self, session_id: str, user_message: str, bot_response: str, 
                     os_type: str = None, intent_category: str = None, message_type: str = 'chat'):
        """Store a message exchange in the database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Insert the message exchange
                cursor.execute('''
                    INSERT INTO conversation_history 
                    (session_id, user_message, bot_response, os_type, intent_category, message_type)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (session_id, user_message, bot_response, os_type, intent_category, message_type))
                
                # Update session activity
                cursor.execute('''
                    INSERT OR REPLACE INTO chat_sessions 
                    (session_id, os_type, last_activity, message_count)
                    VALUES (?, ?, CURRENT_TIMESTAMP, 
                        COALESCE((SELECT message_count FROM chat_sessions WHERE session_id = ?), 0) + 1)
                ''', (session_id, os_type, session_id))
                
                conn.commit()
                logger.debug(f"Stored message for session {session_id}")
                
        except Exception as e:
            logger.error(f"Error storing message: {str(e)}")
    
    def get_recent_requests(self, exclude_session: str = "", limit: int = 14, days: int = 30) -> List[Dict]:
        """The person's latest requests from OTHER chats, so Pingpal remembers across chats and restarts."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    """SELECT user_message, timestamp FROM conversation_history
                       WHERE session_id != ? AND timestamp >= datetime('now', ?)
                       ORDER BY timestamp DESC LIMIT ?""",
                    (exclude_session or "", f"-{int(days)} days", int(limit))).fetchall()
        except Exception:
            return []
        out = []
        for text, ts in rows:
            text = " ".join((text or "").split())
            if len(text) < 4 or text.lower() in ("yes, go ahead.", "no thanks, don't do that."):
                continue
            out.append({"when": str(ts)[:10], "text": text[:140]})
        return out

    def get_conversation_history(self, session_id: str, limit: int = 15) -> List[Dict]:
        """Get recent conversation history for context"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT user_message, bot_response, timestamp, intent_category
                    FROM conversation_history 
                    WHERE session_id = ? 
                    ORDER BY timestamp DESC 
                    LIMIT ?
                ''', (session_id, limit))
                
                rows = cursor.fetchall()
                
                # Convert to list of dictionaries and reverse to get chronological order
                history = []
                for row in reversed(rows):
                    history.append({
                        'user_message': row[0],
                        'bot_response': row[1],
                        'timestamp': row[2],
                        'intent_category': row[3]
                    })
                
                logger.debug(f"Retrieved {len(history)} messages for session {session_id}")
                return history
                
        except Exception as e:
            logger.error(f"Error retrieving conversation history: {str(e)}")
            return []
    
    def get_session_info(self, session_id: str) -> Optional[Dict]:
        """Get information about a specific session"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT session_id, os_type, created_at, last_activity, message_count
                    FROM chat_sessions 
                    WHERE session_id = ?
                ''', (session_id,))
                
                row = cursor.fetchone()
                if row:
                    return {
                        'session_id': row[0],
                        'os_type': row[1],
                        'created_at': row[2],
                        'last_activity': row[3],
                        'message_count': row[4]
                    }
                return None
                
        except Exception as e:
            logger.error(f"Error retrieving session info: {str(e)}")
            return None
    
    def create_session(self, session_id: str, os_type: str = None) -> bool:
        """Create a new chat session"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT OR REPLACE INTO chat_sessions 
                    (session_id, os_type, created_at, last_activity, message_count)
                    VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0)
                ''', (session_id, os_type))
                
                conn.commit()
                logger.info(f"Created new session: {session_id}")
                return True
                
        except Exception as e:
            logger.error(f"Error creating session: {str(e)}")
            return False
    
    def cleanup_old_sessions(self, days: int = 30):
        """Clean up old sessions and messages"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cutoff_date = datetime.now() - timedelta(days=days)
                
                # Delete old conversation history
                cursor.execute('''
                    DELETE FROM conversation_history 
                    WHERE timestamp < ?
                ''', (cutoff_date,))
                
                # Delete old sessions
                cursor.execute('''
                    DELETE FROM chat_sessions 
                    WHERE last_activity < ?
                ''', (cutoff_date,))
                
                conn.commit()
                logger.info(f"Cleaned up sessions older than {days} days")
                
        except Exception as e:
            logger.error(f"Error cleaning up old sessions: {str(e)}")
    
    # ---- privacy helpers -------------------------------------------------
    def get_audit_log(self, limit: int = 100) -> List[Dict]:
        """What Pingpal did on this computer, newest first (the action log shown to the person)."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT timestamp, tool_name, read_only, success, approved, summary, reversible, undo_hint "
                    "FROM activity_log ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error reading action log: {str(e)}")
            return []

    def export_conversations(self) -> List[Dict]:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                return [dict(r) for r in conn.execute(
                    "SELECT session_id, timestamp, user_message, bot_response FROM conversation_history ORDER BY id")]
        except Exception as e:
            logger.error(f"Error exporting conversations: {str(e)}")
            return []

    def data_counts(self) -> Dict[str, int]:
        out = {"messages": 0, "actions": 0}
        try:
            with sqlite3.connect(self.db_path) as conn:
                out["messages"] = conn.execute("SELECT COUNT(*) FROM conversation_history").fetchone()[0]
                out["actions"] = conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0]
        except Exception:
            pass
        return out

    def purge_older_than(self, days: int, audit_days: int = 365) -> int:
        """Retention: drop chats older than `days` (0 = keep). The action log is kept up to `audit_days`."""
        removed = 0
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("PRAGMA secure_delete=ON")
                if days and days > 0:
                    mod = f"-{int(days)} days"
                    for table, col in (("conversation_history", "timestamp"), ("command_executions", "timestamp"),
                                       ("chat_sessions", "last_activity")):
                        removed += conn.execute(f"DELETE FROM {table} WHERE {col} < datetime('now', ?)", (mod,)).rowcount
                removed += conn.execute("DELETE FROM activity_log WHERE timestamp < datetime('now', ?)",
                                        (f"-{int(audit_days)} days",)).rowcount
                conn.commit()
        except Exception as e:
            logger.error(f"Error applying retention: {str(e)}")
        return removed

    def wipe(self, include_activity: bool = False) -> int:
        """Delete every stored conversation (and optionally the action log), then compact the file."""
        removed = 0
        tables = ["conversation_history", "command_executions", "chat_sessions"] + (["activity_log"] if include_activity else [])
        try:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("PRAGMA secure_delete=ON")
                for t in tables:
                    n = conn.execute(f"DELETE FROM {t}").rowcount
                    removed += n if t == "conversation_history" else 0
                conn.commit()
                conn.execute("VACUUM")
            finally:
                conn.close()
        except Exception as e:
            logger.error(f"Error wiping data: {str(e)}")
        return removed

    def get_session_stats(self) -> Dict:
        """Get database statistics"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Get total messages
                cursor.execute('SELECT COUNT(*) FROM conversation_history')
                total_messages = cursor.fetchone()[0]
                
                # Get total sessions
                cursor.execute('SELECT COUNT(*) FROM chat_sessions')
                total_sessions = cursor.fetchone()[0]
                
                # Get active sessions (last 24 hours)
                cursor.execute('''
                    SELECT COUNT(*) FROM chat_sessions 
                    WHERE last_activity > datetime('now', '-1 day')
                ''')
                active_sessions = cursor.fetchone()[0]
                
                return {
                    'total_messages': total_messages,
                    'total_sessions': total_sessions,
                    'active_sessions': active_sessions
                }
                
        except Exception as e:
            logger.error(f"Error getting session stats: {str(e)}")
            return {} 

    def store_command_execution(self, session_id, command, description, output, error, success):
        """Store command execution results in database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO command_executions 
                    (session_id, command, description, output, error, success, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (session_id, command, description, output, error, success, datetime.now()))
                conn.commit()
        except Exception as e:
            logger.error(f"Error storing command execution: {str(e)}")
    
    def get_command_executions(self, session_id, limit=10):
        """Get command executions for a session"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT command, description, output, error, success, timestamp
                    FROM command_executions 
                    WHERE session_id = ?
                    ORDER BY timestamp DESC
                    LIMIT ?
                ''', (session_id, limit))
                return cursor.fetchall()
        except Exception as e:
            logger.error(f"Error getting command executions: {str(e)}")
            return [] 