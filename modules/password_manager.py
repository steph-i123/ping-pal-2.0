import time
import hashlib
import logging
from typing import Optional, Dict
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class PasswordManager:
    """Secure password management with session-based storage and auto-expiry"""
    
    def __init__(self):
        """Initialize password manager"""
        # Store passwords in memory with session IDs
        # Format: {session_id: {'password': str, 'timestamp': float, 'last_used': float}}
        self._passwords: Dict[str, Dict] = {}
        self._password_timeout = 300  # 5 minutes of inactivity
        self._session_timeout = 1800  # 30 minutes total session time
    
    def set_password(self, session_id: str, password: str) -> bool:
        """Set password for a session"""
        try:
            if not session_id or not password:
                return False
            
            # Store password with timestamp
            self._passwords[session_id] = {
                'password': password,
                'timestamp': time.time(),
                'last_used': time.time()
            }
            
            logger.info(f"Password set for session {session_id[:8]}...")
            return True
        except Exception as e:
            logger.error(f"Error setting password: {str(e)}")
            return False
    
    def get_password(self, session_id: str) -> Optional[str]:
        """Get password for a session if still valid"""
        try:
            if not session_id or session_id not in self._passwords:
                return None
            
            password_data = self._passwords[session_id]
            current_time = time.time()
            
            # Check if password has expired due to inactivity
            if current_time - password_data['last_used'] > self._password_timeout:
                logger.info(f"Password expired due to inactivity for session {session_id[:8]}...")
                self.clear_password(session_id)
                return None
            
            # Check if session has expired
            if current_time - password_data['timestamp'] > self._session_timeout:
                logger.info(f"Session expired for {session_id[:8]}...")
                self.clear_password(session_id)
                return None
            
            # Update last used time
            password_data['last_used'] = current_time
            
            return password_data['password']
        except Exception as e:
            logger.error(f"Error getting password: {str(e)}")
            return None
    
    def clear_password(self, session_id: str) -> bool:
        """Clear password for a session"""
        try:
            if session_id in self._passwords:
                del self._passwords[session_id]
                logger.info(f"Password cleared for session {session_id[:8]}...")
            return True
        except Exception as e:
            logger.error(f"Error clearing password: {str(e)}")
            return False
    
    def has_password(self, session_id: str) -> bool:
        """Check if session has a valid password"""
        return self.get_password(session_id) is not None
    
    def cleanup_expired(self):
        """Clean up expired passwords"""
        try:
            current_time = time.time()
            expired_sessions = []
            
            for session_id, password_data in self._passwords.items():
                # Check inactivity timeout
                if current_time - password_data['last_used'] > self._password_timeout:
                    expired_sessions.append(session_id)
                # Check session timeout
                elif current_time - password_data['timestamp'] > self._session_timeout:
                    expired_sessions.append(session_id)
            
            for session_id in expired_sessions:
                self.clear_password(session_id)
            
            if expired_sessions:
                logger.info(f"Cleaned up {len(expired_sessions)} expired password sessions")
        except Exception as e:
            logger.error(f"Error cleaning up expired passwords: {str(e)}")
    
    def validate_password(self, session_id: str, password: str) -> bool:
        """Validate password by testing with a safe command"""
        # This will be called from the endpoint to test the password
        return True  # Actual validation happens in system_commands






