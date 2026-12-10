"""
Per-session conversation memory for Pingpal (active issue + pending tool approvals).
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, List, Optional


_APPROVE_EXACT = re.compile(
    r"^\s*("
    r"y|ya|yah|yea|yeah|yep|yup|yes|sure|ok|okay|alright|please|"
    r"go\s*ahead|go\s*for\s*it|sounds\s*good|affirmative|"
    r"do\s*it|do\s*that|please\s*do|yea\s*do\s*it|yeah\s*do\s*it|yup\s*do\s*it|"
    r"run\s*it|run\s*them|run\s*the\s*checks?|run\s*the\s*check|"
    r"yes\s*please|ok\s*do\s*it|okay\s*do\s*it"
    r")\s*[.!]?\s*$",
    re.IGNORECASE,
)
_DENY_EXACT = re.compile(
    r"^\s*("
    r"n|no|nah|nope|not\s*yet|cancel|stop|skip|never\s*mind|nevermind|no\s*thanks|"
    r"don'?t|dont|don'?t\s*do\s*that|dont\s*do\s*that|"
    r"leave\s*it|nah\s*leave\s*it|no\s*leave\s*it|do\s*not"
    r")\s*[.!]?\s*$",
    re.IGNORECASE,
)


_NEGATIVE_WORDS = {"no", "not", "dont", "don't", "never", "cancel", "stop", "nope", "nah", "wait", "instead"}
_YES_STARTERS = {"y", "ya", "yah", "yea", "yeah", "yep", "yup", "yes", "yess", "sure", "ok", "okay", "alright",
                 "proceed", "confirm", "absolutely", "definitely", "affirmative"}
_YES_PHRASES = ("go ahead", "do it", "do that", "please do", "please go", "run it", "go for it", "sounds good")
_NO_PHRASES = ("do not", "don't do", "dont do", "leave it", "not now")
_NO_STARTERS = {"n", "no", "nope", "nah", "cancel", "stop", "skip", "never", "nevermind", "don't", "dont", "not", "leave"}


class SessionMemoryStore:
    """Thread-safe in-memory session state."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sessions: Dict[str, Dict[str, Any]] = {}

    def _blank(self, session_id: str, os_type: Optional[str] = None) -> Dict[str, Any]:
        return {
            'session_id': session_id,
            'os_type': os_type,
            'active_issue': None,
            'device_type': None,
            'symptoms': [],
            'connection_type': None,
            'errors_reported': [],
            'troubleshooting_attempted': [],
            'completed_diagnostics': [],
            'tool_results': [],
            'changes_performed': [],
            'pending_approval': None,
            'issue_resolved': False,
            'stuck_count': 0,
            'cloud_escalation_pending': False,
            'updated_at': time.time(),
        }

    def get(self, session_id: str, os_type: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = self._blank(session_id, os_type)
            state = self._sessions[session_id]
            if os_type:
                state['os_type'] = os_type
            state['updated_at'] = time.time()
            return dict(state)

    def update(self, session_id: str, **fields: Any) -> Dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = self._blank(session_id)
            state = self._sessions[session_id]
            for key, value in fields.items():
                if key in state or key in (
                    'active_issue', 'device_type', 'symptoms', 'connection_type',
                    'errors_reported', 'troubleshooting_attempted', 'completed_diagnostics',
                    'tool_results', 'changes_performed', 'pending_approval',
                    'issue_resolved', 'os_type', 'last_model_response_id',
                    'stuck_count', 'cloud_escalation_pending',
                ):
                    state[key] = value
            state['updated_at'] = time.time()
            return dict(state)

    def set_pending_approval(self, session_id: str, pending: Dict[str, Any]) -> None:
        self.update(session_id, pending_approval=pending)

    def clear_pending_approval(self, session_id: str) -> None:
        self.update(session_id, pending_approval=None)

    def get_pending_approval(self, session_id: str) -> Optional[Dict[str, Any]]:
        return self.get(session_id).get('pending_approval')

    def append_tool_result(self, session_id: str, result: Dict[str, Any]) -> None:
        with self._lock:
            state = self._sessions.setdefault(session_id, self._blank(session_id))
            results = list(state.get('tool_results') or [])
            results.append(result)
            state['tool_results'] = results[-20:]
            completed = list(state.get('completed_diagnostics') or [])
            op = result.get('operation')
            if op and op not in completed:
                completed.append(op)
            state['completed_diagnostics'] = completed[-30:]
            if not result.get('read_only', True):
                changes = list(state.get('changes_performed') or [])
                changes.append(op)
                state['changes_performed'] = changes[-20:]
            state['updated_at'] = time.time()

    def start_new_issue(self, session_id: str, issue: str) -> None:
        self.update(
            session_id,
            active_issue=issue,
            symptoms=[],
            connection_type=None,
            errors_reported=[],
            troubleshooting_attempted=[],
            issue_resolved=False,
        )

    @staticmethod
    def _words(message: str):
        return re.findall(r"[a-z']+", (message or "").lower().replace("\u2019", "'"))

    @staticmethod
    def is_approval(message: str) -> bool:
        """A short reply that says yes. Covers the 'Yes, do it' button ('Yes, go ahead.') and natural variants."""
        if not message:
            return False
        if _APPROVE_EXACT.match(message.strip()):
            return True
        if "?" in message:
            return False
        words = SessionMemoryStore._words(message)
        if not words or len(words) > 6:
            return False
        if any(w in _NEGATIVE_WORDS for w in words):
            return False
        return words[0] in _YES_STARTERS or " ".join(words).startswith(_YES_PHRASES)

    @staticmethod
    def is_denial(message: str) -> bool:
        """A short reply that says no. Covers the 'No thanks' button ("No thanks, don't do that.")."""
        if not message:
            return False
        if _DENY_EXACT.match(message.strip()):
            return True
        words = SessionMemoryStore._words(message)
        if not words or len(words) > 8:
            return False
        return words[0] in _NO_STARTERS or " ".join(words).startswith(_NO_PHRASES)

    def memory_context_for_model(self, session_id: str) -> str:
        state = self.get(session_id)
        lines = [
            f"Active issue: {state.get('active_issue') or 'none'}",
            f"Device type: {state.get('device_type') or 'unknown'}",
            f"OS: {state.get('os_type') or 'unknown'}",
            f"Connection type: {state.get('connection_type') or 'unknown'}",
            f"Issue resolved: {state.get('issue_resolved')}",
        ]
        if state.get('symptoms'):
            lines.append(f"Symptoms: {', '.join(state['symptoms'][-8:])}")
        if state.get('completed_diagnostics'):
            lines.append(f"Completed diagnostics: {', '.join(state['completed_diagnostics'][-8:])}")
        if state.get('changes_performed'):
            lines.append(f"Changes performed: {', '.join(state['changes_performed'][-8:])}")
        pending = state.get('pending_approval')
        if pending:
            names = [t.get('name') for t in pending.get('tools', [])]
            lines.append(f"Pending tool approval: {', '.join(names)}")
        return '\n'.join(lines)


    def clear_all(self) -> None:
        with self._lock:
            self._sessions.clear()


# Process-wide store used by ChatHandler
session_memory = SessionMemoryStore()
