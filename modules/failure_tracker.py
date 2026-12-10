"""
Failure tracking and loop prevention system
Tracks command failures to prevent infinite retry loops
"""
import logging
from datetime import datetime, timedelta
from collections import defaultdict

logger = logging.getLogger(__name__)

class FailureTracker:
    """
    Tracks command failures per session to prevent infinite retry loops.
    Implements circuit breaker pattern for failed commands.
    """
    _instance = None
    _failure_counts = defaultdict(int)  # {session_id: count}
    _failed_commands = defaultdict(set)  # {session_id: {command1, command2}}
    _last_failure_time = {}  # {session_id: datetime}
    _max_retries = 3  # Maximum retry attempts per session
    _cooldown_period = 300  # 5 minutes cooldown after max retries
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(FailureTracker, cls).__new__(cls)
        return cls._instance
    
    def record_failure(self, session_id: str, command: str, error: str = ""):
        """Record a command failure for a session"""
        self._failure_counts[session_id] += 1
        self._failed_commands[session_id].add(command)
        self._last_failure_time[session_id] = datetime.now()
        
        logger.warning(f"Failure recorded for session {session_id}: {command[:50]}... (Total failures: {self._failure_counts[session_id]})")
    
    def record_success(self, session_id: str, command: str):
        """Record a successful command execution"""
        # Reset failure count on success
        if self._failure_counts[session_id] > 0:
            logger.info(f"Success recorded for session {session_id}, resetting failure count")
            self._failure_counts[session_id] = 0
            self._failed_commands[session_id].clear()
    
    def can_retry(self, session_id: str) -> tuple[bool, str]:
        """
        Check if we can retry commands for this session.
        Returns (can_retry, reason)
        """
        failure_count = self._failure_counts.get(session_id, 0)
        
        if failure_count == 0:
            return True, "No failures recorded"
        
        if failure_count >= self._max_retries:
            # Check if cooldown period has passed
            last_failure = self._last_failure_time.get(session_id)
            if last_failure:
                time_since_failure = datetime.now() - last_failure
                if time_since_failure.total_seconds() < self._cooldown_period:
                    remaining = int(self._cooldown_period - time_since_failure.total_seconds())
                    return False, f"Maximum retry attempts ({self._max_retries}) reached. Please wait {remaining} seconds or try a different approach."
                else:
                    # Cooldown passed, reset
                    self._failure_counts[session_id] = 0
                    self._failed_commands[session_id].clear()
                    return True, "Cooldown period passed, retries allowed"
            
            return False, f"Maximum retry attempts ({self._max_retries}) reached. Please try a different approach or describe the issue differently."
        
        return True, f"Retry allowed ({failure_count}/{self._max_retries} failures)"
    
    def has_failed_before(self, session_id: str, command: str) -> bool:
        """Check if a command has failed before in this session"""
        return command in self._failed_commands.get(session_id, set())
    
    def get_failure_summary(self, session_id: str) -> dict:
        """Get failure summary for a session"""
        return {
            'failure_count': self._failure_counts.get(session_id, 0),
            'max_retries': self._max_retries,
            'failed_commands': list(self._failed_commands.get(session_id, set())),
            'can_retry': self.can_retry(session_id)[0],
            'reason': self.can_retry(session_id)[1]
        }
    
    def reset_session(self, session_id: str):
        """Reset failure tracking for a session"""
        self._failure_counts.pop(session_id, None)
        self._failed_commands.pop(session_id, None)
        self._last_failure_time.pop(session_id, None)
        logger.info(f"Failure tracking reset for session {session_id}")






