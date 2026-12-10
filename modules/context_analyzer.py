"""
Context Analyzer Module
Analyzes conversation context to understand user intent, especially after diagnostic scans
"""
import re
import logging
from typing import Optional, Dict, List

logger = logging.getLogger(__name__)

class ContextAnalyzer:
    """Analyzes conversation context to understand what user wants to fix"""
    
    # Keywords that indicate user wants to fix a recently mentioned issue
    FIX_INTENT_KEYWORDS = [
        'fix it', 'fix this', 'fix that', 'fix the', 'fix my',
        'remove it', 'remove this', 'remove that', 'remove the',
        'clear it', 'clear this', 'clear that', 'clear the',
        'solve it', 'solve this', 'solve that',
        'help me', 'do it', 'go ahead', 'yes', 'sure', 'okay', 'ok',
        'please fix', 'please remove', 'please clear',
        'can you fix', 'can you remove', 'can you clear',
        'automatically fix', 'auto fix'
    ]
    
    # Issue type to fix command mapping
    ISSUE_FIX_MAPPING = {
        'disk_space': {
            'darwin': [
                {'command': 'rm -rf ~/Library/Caches/com.apple.Safari', 'description': 'Clear Safari cache'},
                {'command': 'rm -rf ~/Library/Caches/Google', 'description': 'Clear Google cache'},
                {'command': 'sudo /usr/libexec/periodic/daily', 'description': 'Run system maintenance to clean up files'},
                {'command': 'sudo purge', 'description': 'Free up inactive memory'}
            ],
            'windows': [
                {'command': 'cleanmgr /d C:', 'description': 'Run disk cleanup utility'},
                {'command': 'del /q /f /s %temp%\\*', 'description': 'Clear temporary files'},
                {'command': 'forfiles /p C:\\Windows\\Temp /s /m *.* /d -7 /c "cmd /c del @path"', 'description': 'Delete old temp files'}
            ],
            'linux': [
                {'command': 'sudo apt clean && sudo apt autoclean', 'description': 'Clean package cache'},
                {'command': 'sudo rm -rf /tmp/*', 'description': 'Clear temporary files'},
                {'command': 'journalctl --vacuum-time=7d', 'description': 'Clean old system logs'}
            ]
        },
        'temp_files': {
            'darwin': [
                {'command': 'rm -rf ~/Library/Caches/com.apple.Safari', 'description': 'Clear Safari cache'},
                {'command': 'rm -rf ~/Library/Caches/Google', 'description': 'Clear Google cache'},
                {'command': 'sudo /usr/libexec/periodic/daily', 'description': 'Run system maintenance'},
                {'command': 'sudo purge', 'description': 'Free up memory'}
            ],
            'windows': [
                {'command': 'del /q /f /s %temp%\\*', 'description': 'Clear temporary files'},
                {'command': 'cleanmgr /d C:', 'description': 'Run disk cleanup'}
            ],
            'linux': [
                {'command': 'sudo rm -rf /tmp/*', 'description': 'Clear temporary files'},
                {'command': 'sudo apt clean && sudo apt autoclean', 'description': 'Clean package cache'}
            ]
        },
        'memory': {
            'darwin': [
                {'command': 'sudo purge', 'description': 'Free up inactive memory'},
                {'command': 'killall -9 [high-cpu-process]', 'description': 'Kill high memory processes (will be replaced with actual process)'}
            ],
            'windows': [
                {'command': 'taskkill /f /im [high-memory-process].exe', 'description': 'Kill high memory processes'},
                {'command': 'cleanmgr /d C:', 'description': 'Free up disk space'}
            ],
            'linux': [
                {'command': 'sudo sync && sudo sysctl vm.drop_caches=3', 'description': 'Clear memory caches'},
                {'command': 'killall [high-memory-process]', 'description': 'Kill high memory processes'}
            ]
        },
        'cpu': {
            'darwin': [
                {'command': 'top -l 1 -n 10', 'description': 'Check top CPU processes'},
                {'command': 'sudo purge', 'description': 'Free up memory'},
                {'command': 'killall -9 [high-cpu-process]', 'description': 'Kill high CPU processes'}
            ],
            'windows': [
                {'command': 'tasklist /fi "memusage gt 500000"', 'description': 'Find high CPU processes'},
                {'command': 'taskkill /f /im [high-cpu-process].exe', 'description': 'Kill high CPU processes'}
            ],
            'linux': [
                {'command': 'ps aux --sort=-%cpu | head -20', 'description': 'Check top CPU processes'},
                {'command': 'killall [high-cpu-process]', 'description': 'Kill high CPU processes'}
            ]
        },
        'updates': {
            'darwin': [
                {'command': 'softwareupdate -i -a', 'description': 'Install all available system updates'}
            ],
            'windows': [
                {'command': 'wuauclt /detectnow', 'description': 'Check for Windows updates'},
                {'command': 'sfc /scannow', 'description': 'Scan and repair system files'}
            ],
            'linux': [
                {'command': 'sudo apt update && sudo apt upgrade', 'description': 'Update system packages'}
            ]
        },
        'network': {
            'darwin': [
                {'command': 'sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder', 'description': 'Clear DNS cache'},
                {'command': 'sudo networksetup -setairportpower en0 off && sudo networksetup -setairportpower en0 on', 'description': 'Reset Wi-Fi'}
            ],
            'windows': [
                {'command': 'ipconfig /flushdns', 'description': 'Clear DNS cache'},
                {'command': 'netsh winsock reset', 'description': 'Reset network stack'},
                {'command': 'ipconfig /release && ipconfig /renew', 'description': 'Renew IP address'}
            ],
            'linux': [
                {'command': 'sudo systemctl restart NetworkManager', 'description': 'Restart network manager'},
                {'command': 'sudo systemctl restart systemd-resolved', 'description': 'Restart DNS resolver'}
            ]
        }
    }
    
    @staticmethod
    def has_fix_intent(user_message: str) -> bool:
        """Check if user message indicates they want to fix something"""
        message_lower = user_message.lower()
        return any(keyword in message_lower for keyword in ContextAnalyzer.FIX_INTENT_KEYWORDS)
    
    @staticmethod
    def extract_recent_issue(conversation_history: List[Dict]) -> Optional[Dict]:
        """
        Extract the most recent issue mentioned in conversation history.
        Looks for diagnostic scan results or issue mentions.
        """
        # Look through recent messages in reverse order
        for interaction in reversed(conversation_history):
            bot_response = interaction.get('bot_response', '')
            
            # Check for diagnostic scan results
            if 'diagnostic scan' in bot_response.lower() or 'issues found' in bot_response.lower():
                # Try to extract issue type from the response
                issue_type = ContextAnalyzer._extract_issue_type_from_response(bot_response)
                if issue_type:
                    return {
                        'type': issue_type,
                        'source': 'diagnostic_scan',
                        'message': bot_response
                    }
            
            # Check for specific issue mentions
            issue_keywords = {
                'disk_space': ['disk space', 'storage', 'disk full', 'temporary files', 'cache'],
                'temp_files': ['temporary files', 'temp files', 'cache'],
                'memory': ['memory', 'ram'],
                'cpu': ['cpu', 'processor'],
                'updates': ['updates', 'software update'],
                'network': ['network', 'internet', 'connection', 'wifi']
            }
            
            for issue_type, keywords in issue_keywords.items():
                if any(keyword in bot_response.lower() for keyword in keywords):
                    return {
                        'type': issue_type,
                        'source': 'conversation',
                        'message': bot_response
                    }
        
        return None
    
    @staticmethod
    def _extract_issue_type_from_response(response: str) -> Optional[str]:
        """Extract issue type from diagnostic scan response"""
        response_lower = response.lower()
        
        if 'disk space' in response_lower or 'storage' in response_lower or 'temporary files' in response_lower:
            if 'temporary files' in response_lower:
                return 'temp_files'
            return 'disk_space'
        elif 'memory' in response_lower:
            return 'memory'
        elif 'cpu' in response_lower:
            return 'cpu'
        elif 'update' in response_lower:
            return 'updates'
        elif 'network' in response_lower or 'internet' in response_lower:
            return 'network'
        
        return None
    
    @staticmethod
    def get_fix_commands_for_issue(issue_type: str, os_type: str) -> List[Dict]:
        """Get appropriate fix commands for an issue type and OS"""
        os_normalized = os_type.lower()
        if 'darwin' in os_normalized or 'mac' in os_normalized:
            os_key = 'darwin'
        elif 'linux' in os_normalized:
            os_key = 'linux'
        else:
            os_key = 'windows'
        
        return ContextAnalyzer.ISSUE_FIX_MAPPING.get(issue_type, {}).get(os_key, [])






