"""
Self-learning fix store — remembers successful fixes and ranks them by outcome.
"""
import sqlite3
import json
import logging
from datetime import datetime
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)


class LearnedFixesStore:
    """Persists and retrieves learned fixes from past successful resolutions."""

    def __init__(self, db_path: str = 'data/learned_fixes.db'):
        self.db_path = db_path
        self._init_database()

    def _init_database(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS learned_fixes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_category TEXT NOT NULL,
                issue_keywords TEXT,
                issue_description TEXT,
                os_type TEXT NOT NULL,
                commands TEXT NOT NULL,
                success_count INTEGER DEFAULT 0,
                failure_count INTEGER DEFAULT 0,
                times_used INTEGER DEFAULT 0,
                confidence REAL DEFAULT 0.5,
                last_used TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_learned_category_os
            ON learned_fixes(issue_category, os_type)
        ''')
        conn.commit()
        conn.close()

    def record_outcome(
        self,
        issue_category: str,
        issue_description: str,
        os_type: str,
        commands: List[Dict],
        success: bool,
    ) -> bool:
        """Record a fix attempt outcome and update or create a learned fix entry."""
        try:
            commands_json = json.dumps(commands)
            keywords = self._extract_keywords(issue_description)
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id, success_count, failure_count, times_used
                FROM learned_fixes
                WHERE issue_category = ? AND os_type = ? AND commands = ?
            ''', (issue_category, os_type, commands_json))
            row = cursor.fetchone()

            if row:
                fix_id, succ, fail, used = row
                if success:
                    succ += 1
                else:
                    fail += 1
                used += 1
                total = succ + fail
                confidence = succ / total if total else 0.5
                cursor.execute('''
                    UPDATE learned_fixes
                    SET success_count = ?, failure_count = ?, times_used = ?,
                        confidence = ?, last_used = ?, issue_keywords = ?
                    WHERE id = ?
                ''', (succ, fail, used, confidence, datetime.now().isoformat(), keywords, fix_id))
            else:
                succ = 1 if success else 0
                fail = 0 if success else 1
                confidence = 1.0 if success else 0.0
                cursor.execute('''
                    INSERT INTO learned_fixes
                    (issue_category, issue_keywords, issue_description, os_type,
                     commands, success_count, failure_count, times_used, confidence, last_used)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                ''', (
                    issue_category, keywords, issue_description[:500], os_type,
                    commands_json, succ, fail, confidence, datetime.now().isoformat()
                ))

            conn.commit()
            conn.close()
            logger.info(f"Recorded fix outcome: category={issue_category}, success={success}")
            return True
        except Exception as e:
            logger.error(f"Error recording fix outcome: {e}")
            return False

    def find_similar_fixes(
        self,
        user_message: str,
        os_type: str,
        limit: int = 3,
    ) -> List[Dict]:
        """Find previously successful fixes matching the user's issue."""
        try:
            keywords = self._extract_keywords(user_message)
            if not keywords:
                return []

            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT issue_category, issue_description, commands, confidence,
                       success_count, times_used, issue_keywords
                FROM learned_fixes
                WHERE os_type = ? AND success_count > 0
                ORDER BY confidence DESC, success_count DESC
                LIMIT 50
            ''', (os_type,))
            rows = cursor.fetchall()
            conn.close()

            scored = []
            keyword_set = set(keywords.lower().split())
            for row in rows:
                category, desc, commands_json, confidence, succ, used, stored_kw = row
                stored_set = set((stored_kw or '').lower().split())
                overlap = len(keyword_set & stored_set)
                category_overlap = any(
                    w in category.lower() for w in keyword_set
                )
                score = overlap * 2 + (3 if category_overlap else 0) + confidence * 5
                if score > 0:
                    scored.append({
                        'issue_category': category,
                        'issue_description': desc,
                        'commands': json.loads(commands_json),
                        'confidence': confidence,
                        'success_count': succ,
                        'times_used': used,
                        'match_score': score,
                    })

            scored.sort(key=lambda x: x['match_score'], reverse=True)
            return scored[:limit]
        except Exception as e:
            logger.error(f"Error finding similar fixes: {e}")
            return []

    def get_stats(self) -> Dict:
        """Aggregate stats for dashboard."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM learned_fixes')
            total = cursor.fetchone()[0]
            cursor.execute(
                'SELECT COUNT(*) FROM learned_fixes WHERE success_count > failure_count'
            )
            reliable = cursor.fetchone()[0]
            cursor.execute('SELECT SUM(times_used) FROM learned_fixes')
            total_uses = cursor.fetchone()[0] or 0
            cursor.execute('''
                SELECT issue_category, confidence, success_count
                FROM learned_fixes
                WHERE success_count > 0
                ORDER BY confidence DESC LIMIT 5
            ''')
            top_fixes = [
                {'category': r[0], 'confidence': r[1], 'success_count': r[2]}
                for r in cursor.fetchall()
            ]
            conn.close()
            return {
                'total_learned_fixes': total,
                'reliable_fixes': reliable,
                'total_uses': total_uses,
                'top_fixes': top_fixes,
            }
        except Exception as e:
            logger.error(f"Error getting learned fix stats: {e}")
            return {
                'total_learned_fixes': 0,
                'reliable_fixes': 0,
                'total_uses': 0,
                'top_fixes': [],
            }

    def _extract_keywords(self, text: str) -> str:
        stop_words = {
            'the', 'a', 'an', 'is', 'are', 'was', 'were', 'my', 'i', 'it',
            'not', 'working', 'work', 'can', 'cant', "can't", 'please', 'help',
            'fix', 'issue', 'problem', 'have', 'has', 'get', 'me', 'to', 'and',
        }
        words = [
            w.lower().strip('.,!?')
            for w in text.split()
            if len(w) > 2 and w.lower() not in stop_words
        ]
        return ' '.join(words[:20])
