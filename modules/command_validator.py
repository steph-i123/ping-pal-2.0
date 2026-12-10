"""
Command validation and error pattern recognition
Pre-validates commands and recognizes common error patterns
"""
import logging
import re
import platform

logger = logging.getLogger(__name__)

class CommandValidator:
    """
    Validates commands before execution and recognizes common error patterns.
    Provides safer alternatives for problematic commands.
    """
    
    # Common error patterns and their meanings
    ERROR_PATTERNS = {
        'operation_not_permitted': {
            'patterns': [r'Operation not permitted', r'Permission denied', r'cannot remove'],
            'meaning': 'macOS System Integrity Protection (SIP) or file permissions preventing access',
            'solutions': [
                'Use safer user-space commands instead',
                'Clear only user-accessible caches',
                'Use built-in macOS maintenance tools'
            ]
        },
        'command_not_found': {
            'patterns': [r'command not found', r'No such file or directory'],
            'meaning': 'Command or tool is not available on this system',
            'solutions': [
                'Use alternative commands available on this OS',
                'Check if the tool needs to be installed',
                'Use built-in system commands instead'
            ]
        },
        'sudo_required': {
            'patterns': [r'sudo:.*password', r'authentication.*required'],
            'meaning': 'Command requires administrator privileges',
            'solutions': [
                'User needs to provide sudo password',
                'Use non-privileged alternatives when possible'
            ]
        }
    }
    
    # Commands that commonly fail on macOS and their safer alternatives
    PROBLEMATIC_COMMANDS = {
        'rm -rf ~/Library/Caches/*': {
            'reason': 'Many system caches are protected by SIP',
            'safer_alternatives': [
                'rm -rf ~/Library/Caches/com.apple.Safari',
                'rm -rf ~/Library/Caches/Google',
                'rm -rf ~/Library/Caches/*.cache',
                'sudo purge  # Free memory instead'
            ],
            'os_specific': 'darwin'
        },
        'sudo periodic daily': {
            'reason': 'periodic command may not be in PATH on all macOS versions',
            'safer_alternatives': [
                'sudo /usr/libexec/periodic/daily',
                'sudo /usr/libexec/periodic/weekly',
                'sudo /usr/libexec/periodic/monthly',
                'sudo purge  # Alternative memory management'
            ],
            'os_specific': 'darwin'
        },
        'sudo periodic weekly': {
            'reason': 'periodic command may not be in PATH',
            'safer_alternatives': [
                'sudo /usr/libexec/periodic/weekly',
                'sudo purge'
            ],
            'os_specific': 'darwin'
        },
        'sudo periodic monthly': {
            'reason': 'periodic command may not be in PATH',
            'safer_alternatives': [
                'sudo /usr/libexec/periodic/monthly',
                'sudo purge'
            ],
            'os_specific': 'darwin'
        }
    }
    
    # Windows problematic commands
    WINDOWS_PROBLEMATIC_COMMANDS = {
        'del /s /q C:\\Windows': {
            'reason': 'Destructive system command',
            'safer_alternatives': [
                'cleanmgr /d C:',
                'del /q /f /s %temp%\\*',
                'rd /s /q %temp%'
            ],
            'os_specific': 'windows'
        }
    }
    
    # Linux problematic commands
    LINUX_PROBLEMATIC_COMMANDS = {
        'rm -rf /': {
            'reason': 'Destructive system command',
            'safer_alternatives': [
                'sudo apt clean',
                'sudo apt autoclean',
                'sudo rm -rf /tmp/*'
            ],
            'os_specific': 'linux'
        }
    }
    
    @staticmethod
    def recognize_error_type(error_message: str) -> dict:
        """
        Recognize the type of error from error message.
        Returns dict with error_type, meaning, and solutions.
        """
        if not error_message:
            return {'error_type': 'unknown', 'meaning': 'Unknown error', 'solutions': []}
        
        error_lower = error_message.lower()
        
        for error_type, error_info in CommandValidator.ERROR_PATTERNS.items():
            for pattern in error_info['patterns']:
                if re.search(pattern, error_lower, re.IGNORECASE):
                    return {
                        'error_type': error_type,
                        'meaning': error_info['meaning'],
                        'solutions': error_info['solutions']
                    }
        
        return {'error_type': 'unknown', 'meaning': 'Unknown error', 'solutions': []}
    
    @staticmethod
    def is_problematic_command(command: str, os_type: str = None) -> dict:
        """
        Check if a command is known to be problematic.
        Returns dict with is_problematic, reason, and alternatives.
        Works for ALL issue types, not just slow computer.
        """
        if not os_type:
            os_type = platform.system().lower()
        os_type = os_type.lower()
        if 'mac' in os_type:
            os_type = 'darwin'
        
        # Combine all problematic commands based on OS
        all_problematic = {}
        all_problematic.update(CommandValidator.PROBLEMATIC_COMMANDS)
        
        if os_type == 'windows':
            all_problematic.update(CommandValidator.WINDOWS_PROBLEMATIC_COMMANDS)
        elif os_type == 'linux':
            all_problematic.update(CommandValidator.LINUX_PROBLEMATIC_COMMANDS)
        
        # Check exact match
        if command in all_problematic:
            cmd_info = all_problematic[command]
            if cmd_info.get('os_specific') == os_type or not cmd_info.get('os_specific'):
                return {
                    'is_problematic': True,
                    'reason': cmd_info['reason'],
                    'alternatives': cmd_info.get('safer_alternatives', [])
                }
        
        # Check partial matches (for commands with variations)
        for problematic_cmd, cmd_info in all_problematic.items():
            if problematic_cmd in command or command in problematic_cmd:
                if cmd_info.get('os_specific') == os_type or not cmd_info.get('os_specific'):
                    return {
                        'is_problematic': True,
                        'reason': cmd_info['reason'],
                        'alternatives': cmd_info.get('safer_alternatives', [])
                    }
        
        return {'is_problematic': False, 'reason': '', 'alternatives': []}
    
    @staticmethod
    def suggest_safer_alternatives(command: str, error_message: str, os_type: str = None) -> list:
        """
        Suggest safer alternatives based on command and error.
        Returns list of alternative commands.
        """
        if not os_type:
            os_type = platform.system().lower()
        os_type = os_type.lower()
        if 'mac' in os_type:
            os_type = 'darwin'
        
        alternatives = []
        
        # Check if command is problematic
        problematic_check = CommandValidator.is_problematic_command(command, os_type)
        if problematic_check['is_problematic']:
            alternatives.extend(problematic_check['alternatives'])
        
        # Check error type and suggest based on error
        error_info = CommandValidator.recognize_error_type(error_message)
        
        if error_info['error_type'] == 'operation_not_permitted':
            # For macOS permission errors, suggest user-space alternatives
            if 'rm -rf' in command and 'Library/Caches' in command:
                alternatives.extend([
                    'rm -rf ~/Library/Caches/com.apple.Safari',
                    'rm -rf ~/Library/Caches/Google',
                    'sudo purge  # Free memory instead'
                ])
        
        elif error_info['error_type'] == 'command_not_found':
            # For command not found, suggest alternatives
            if 'periodic' in command:
                alternatives.extend([
                    'sudo /usr/libexec/periodic/daily',
                    'sudo /usr/libexec/periodic/weekly',
                    'sudo /usr/libexec/periodic/monthly',
                    'sudo purge  # Alternative memory management'
                ])
        
        # Remove duplicates while preserving order
        seen = set()
        unique_alternatives = []
        for alt in alternatives:
            if alt not in seen:
                seen.add(alt)
                unique_alternatives.append(alt)
        
        return unique_alternatives

