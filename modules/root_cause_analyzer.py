"""
Root Cause Analyzer - Advanced troubleshooting intelligence
Analyzes user issues to identify root causes and generate targeted fixes
"""
import logging
import re
from typing import Dict, List, Optional
from modules.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)

class RootCauseAnalyzer:
    """
    Advanced root cause analysis for IT issues.
    Uses pattern matching, knowledge base, and intelligent reasoning.
    """
    
    # Common root cause patterns mapped to issue types
    ROOT_CAUSE_PATTERNS = {
        'network': {
            'patterns': [
                r'\b(internet|wifi|network|connection|dns|router|modem|ethernet|wireless)\b',
                r'\b(can\'t connect|cannot connect|no internet|internet not working|wifi not working)\b',
                r'\b(slow internet|slow connection|connection slow|lag|latency)\b',
                r'\b(timeout|connection timeout|network error|connection error)\b'
            ],
            'common_causes': [
                'DNS cache corruption',
                'Network interface issues',
                'Router/modem problems',
                'ISP connectivity issues',
                'Firewall blocking connections',
                'Network adapter driver issues'
            ],
            'fix_priority': ['dns_flush', 'interface_reset', 'router_restart', 'driver_update']
        },
        'performance': {
            'patterns': [
                r'\b(slow|lag|freeze|freezing|crash|crashing|hanging|unresponsive|stuck)\b',
                r'\b(computer slow|pc slow|mac slow|system slow|performance|speed)\b',
                r'\b(high cpu|high memory|memory leak|cpu usage|ram usage)\b',
                r'\b(startup slow|boot slow|takes forever|taking too long)\b'
            ],
            'common_causes': [
                'Too many startup applications',
                'Insufficient RAM',
                'High CPU usage from background processes',
                'Disk fragmentation',
                'Malware or unwanted software',
                'Outdated drivers',
                'Too many browser tabs/extensions'
            ],
            'fix_priority': ['kill_processes', 'clear_cache', 'free_memory', 'optimize_startup']
        },
        'storage': {
            'patterns': [
                r'\b(disk full|storage full|out of space|no space|low disk|disk space)\b',
                r'\b(can\'t save|cannot save|save failed|insufficient storage)\b',
                r'\b(download failed|install failed|update failed)\b',
                r'\b(disk almost full|running out of space)\b'
            ],
            'common_causes': [
                'Temporary files accumulation',
                'Large cache files',
                'Unused applications',
                'Duplicate files',
                'Large downloads folder',
                'System logs taking space'
            ],
            'fix_priority': ['clear_temp', 'clear_cache', 'remove_duplicates', 'clean_logs']
        },
        'audio': {
            'patterns': [
                r'\b(no sound|audio not working|sound not working|speakers|headphones|microphone|mic)\b',
                r'\b(can\'t hear|cannot hear|muted|volume|audio driver)\b',
                r'\b(audio error|sound error|audio issue|sound issue)\b'
            ],
            'common_causes': [
                'Audio service not running',
                'Audio driver issues',
                'Volume muted or too low',
                'Wrong audio output selected',
                'Hardware connection issues'
            ],
            'fix_priority': ['restart_audio_service', 'check_volume', 'update_driver', 'check_connections']
        },
        'display': {
            'patterns': [
                r'\b(screen|display|monitor|resolution|brightness|black screen|blank screen)\b',
                r'\b(can\'t see|cannot see|display not working|screen not working)\b',
                r'\b(wrong resolution|blurry|fuzzy|display error)\b'
            ],
            'common_causes': [
                'Display driver issues',
                'Wrong resolution settings',
                'Display cable issues',
                'Graphics card problems',
                'Power saving mode'
            ],
            'fix_priority': ['update_driver', 'reset_resolution', 'check_cable', 'disable_power_save']
        },
        'software': {
            'patterns': [
                r'\b(app not working|application not working|program not working|software not working)\b',
                r'\b(can\'t open|cannot open|won\'t start|won\'t launch|crash|error)\b',
                r'\b(update failed|install failed|installation error)\b'
            ],
            'common_causes': [
                'Corrupted application files',
                'Missing dependencies',
                'Outdated software',
                'Permission issues',
                'Conflicting software'
            ],
            'fix_priority': ['reinstall_app', 'update_app', 'check_permissions', 'clear_app_data']
        },
        'printer': {
            'patterns': [
                r'\b(print|printer|printing|spooler|cups|print queue)\b',
                r'\b(won\'t print|not printing|can\'t print|cannot print|printer offline)\b',
                r'\b(paper jam|toner|ink cartridge|hp printer|canon|epson|brother)\b',
                r'\b(printer not found|printer not working|stuck printing)\b'
            ],
            'common_causes': [
                'Print spooler service stopped',
                'Printer set to offline',
                'Stuck print jobs in queue',
                'Wrong default printer selected',
                'Printer driver or connection issue'
            ],
            'fix_priority': ['check_spooler', 'clear_queue', 'restart_print_service', 'verify_connection']
        }
    }
    
    @staticmethod
    def analyze_root_cause(user_message: str, os_type: str, conversation_history: List[Dict] = None) -> Dict:
        """
        Analyze user message to identify root cause and generate fix strategy.
        
        Returns:
            {
                'issue_category': str,
                'root_causes': List[str],
                'confidence': str,
                'fix_strategy': Dict,
                'recommended_commands': List[Dict]
            }
        """
        message_lower = user_message.lower()
        
        # Find matching issue category
        best_match = None
        best_score = 0
        matched_category = None
        
        for category, patterns_data in RootCauseAnalyzer.ROOT_CAUSE_PATTERNS.items():
            score = 0
            matched_patterns = []
            
            for pattern in patterns_data['patterns']:
                if re.search(pattern, message_lower, re.IGNORECASE):
                    score += 1
                    matched_patterns.append(pattern)
            
            if score > best_score:
                best_score = score
                best_match = patterns_data
                matched_category = category
        
        # If no clear match, try knowledge base
        if not matched_category or best_score == 0:
            similar_issues = KnowledgeBase.find_similar_issues(user_message)
            if similar_issues and len(similar_issues) > 0:
                top_match = similar_issues[0]
                matched_category = top_match.get('category', 'general').lower().replace(' ', '_')
                best_match = RootCauseAnalyzer.ROOT_CAUSE_PATTERNS.get(matched_category, {})
        
        # Default to general if still no match
        if not matched_category:
            matched_category = 'general'
            best_match = {
                'common_causes': ['Unknown issue - requires investigation'],
                'fix_priority': ['diagnostic_scan']
            }
        
        # Get root causes
        root_causes = best_match.get('common_causes', ['Issue requires investigation'])
        
        # Generate fix strategy
        fix_strategy = RootCauseAnalyzer._generate_fix_strategy(
            matched_category, 
            root_causes, 
            os_type,
            best_match.get('fix_priority', [])
        )
        
        # Get recommended commands
        recommended_commands = RootCauseAnalyzer._get_recommended_commands(
            matched_category,
            os_type,
            fix_strategy
        )
        
        # Determine confidence
        confidence = 'high' if best_score >= 2 else 'medium' if best_score >= 1 else 'low'
        
        return {
            'issue_category': matched_category,
            'root_causes': root_causes[:3],  # Top 3 most likely causes
            'confidence': confidence,
            'fix_strategy': fix_strategy,
            'recommended_commands': recommended_commands,
            'matched_patterns': best_score
        }
    
    @staticmethod
    def _generate_fix_strategy(category: str, root_causes: List[str], os_type: str, fix_priority: List[str]) -> Dict:
        """Generate a fix strategy based on category and root causes"""
        
        strategy = {
            'approach': 'sequential',  # sequential, parallel, or diagnostic_first
            'steps': [],
            'verification_commands': []
        }
        
        if category == 'network':
            strategy['approach'] = 'sequential'
            strategy['steps'] = [
                'Clear DNS cache',
                'Reset network interface',
                'Flush network stack',
                'Verify connectivity'
            ]
            strategy['verification_commands'] = [
                {'command': 'ping -c 4 google.com' if os_type != 'windows' else 'ping google.com -n 4', 
                 'description': 'Test internet connectivity'},
                {'command': 'ifconfig' if os_type != 'windows' else 'ipconfig', 
                 'description': 'Check network interface status'}
            ]
        
        elif category == 'performance':
            strategy['approach'] = 'parallel'
            strategy['steps'] = [
                'Identify high-resource processes',
                'Free up memory',
                'Clear system cache',
                'Optimize startup programs'
            ]
            strategy['verification_commands'] = [
                {'command': 'ps aux --sort=-%cpu | head -10' if os_type != 'windows' else 'tasklist /FO CSV | sort /R /+5',
                 'description': 'Check CPU usage'},
                {'command': 'free -h' if os_type != 'windows' else 'systeminfo | findstr /C:"Total Physical Memory"',
                 'description': 'Check memory usage'}
            ]
        
        elif category == 'storage':
            strategy['approach'] = 'sequential'
            strategy['steps'] = [
                'Identify large files and caches',
                'Clear temporary files',
                'Clear application caches',
                'Verify available space'
            ]
            strategy['verification_commands'] = [
                {'command': 'df -h' if os_type != 'windows' else 'wmic logicaldisk get size,freespace,caption',
                 'description': 'Check disk space'}
            ]

        elif category == 'printer':
            strategy['approach'] = 'sequential'
            strategy['steps'] = [
                'Check printer and spooler status',
                'Clear stuck print jobs',
                'Restart print service',
                'Verify printer responds'
            ]
            if os_type.lower() in ('macos', 'darwin', 'mac'):
                strategy['verification_commands'] = [
                    {'command': 'lpstat -p', 'description': 'Verify printer status'},
                    {'command': 'lpstat -d', 'description': 'Check default printer'},
                ]
            elif os_type.lower() == 'windows':
                strategy['verification_commands'] = [
                    {'command': 'wmic printer list status', 'description': 'Verify printer status'},
                ]
            else:
                strategy['verification_commands'] = [
                    {'command': 'lpstat -p', 'description': 'Verify printer status'},
                ]
        
        else:
            strategy['approach'] = 'diagnostic_first'
            strategy['steps'] = [
                'Run diagnostic scan',
                'Identify specific issue',
                'Apply targeted fix',
                'Verify resolution'
            ]
        
        return strategy
    
    @staticmethod
    def _get_recommended_commands(category: str, os_type: str, fix_strategy: Dict) -> List[Dict]:
        """Get recommended commands based on category and OS"""
        
        commands = []
        
        # Get from knowledge base first
        similar_issues = KnowledgeBase.find_similar_issues(f"{category} issue")
        if similar_issues and len(similar_issues) > 0:
            kb_commands = KnowledgeBase.get_commands_for_issue(
                similar_issues[0]['issue'], 
                os_type, 
                'fix'
            )
            if kb_commands:
                commands.extend(kb_commands[:5])  # Top 5 commands
        
        # Add OS-specific commands based on category
        if category == 'network':
            if os_type == 'darwin':
                commands.extend([
                    {'command': 'sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder', 
                     'description': 'Clear DNS cache and restart network resolver'},
                    {'command': 'sudo ifconfig en0 down && sudo ifconfig en0 up', 
                     'description': 'Reset network interface'},
                    {'command': 'networksetup -setairportpower en0 off && networksetup -setairportpower en0 on',
                     'description': 'Restart Wi-Fi adapter'}
                ])
            elif os_type == 'windows':
                commands.extend([
                    {'command': 'ipconfig /flushdns', 'description': 'Clear DNS cache'},
                    {'command': 'netsh winsock reset', 'description': 'Reset network stack'},
                    {'command': 'netsh int ip reset', 'description': 'Reset IP configuration'}
                ])
            elif os_type == 'linux':
                commands.extend([
                    {'command': 'sudo systemctl restart systemd-resolved', 'description': 'Restart DNS resolver'},
                    {'command': 'sudo systemctl restart NetworkManager', 'description': 'Restart network manager'},
                    {'command': 'sudo ip link set eth0 down && sudo ip link set eth0 up', 
                     'description': 'Reset network interface'}
                ])
        
        elif category == 'performance':
            if os_type == 'darwin':
                commands.extend([
                    {'command': 'sudo purge', 'description': 'Free inactive memory'},
                    {'command': 'killall -9 [high-cpu-process]', 'description': 'Kill high CPU processes'},
                    {'command': 'rm -rf ~/Library/Caches/*', 'description': 'Clear user caches'}
                ])
            elif os_type == 'windows':
                commands.extend([
                    {'command': 'taskkill /f /im [high-cpu-process].exe', 'description': 'Kill high CPU processes'},
                    {'command': 'cleanmgr /d C:', 'description': 'Clean temporary files'},
                    {'command': 'defrag C: /O', 'description': 'Optimize disk'}
                ])
            elif os_type == 'linux':
                commands.extend([
                    {'command': 'sudo sync && sudo sysctl vm.drop_caches=3', 'description': 'Clear memory caches'},
                    {'command': 'killall [high-cpu-process]', 'description': 'Kill high CPU processes'},
                    {'command': 'sudo apt clean && sudo apt autoclean', 'description': 'Clean package cache'}
                ])
        
        elif category == 'storage':
            if os_type == 'darwin':
                commands.extend([
                    {'command': 'rm -rf ~/Library/Caches/*', 'description': 'Clear application caches'},
                    {'command': 'sudo /usr/libexec/periodic/daily', 'description': 'Run system cleanup'},
                    {'command': 'rm -rf ~/.Trash/*', 'description': 'Empty trash'}
                ])
            elif os_type == 'windows':
                commands.extend([
                    {'command': 'cleanmgr /d C:', 'description': 'Clean temporary files'},
                    {'command': 'del /q /f /s %TEMP%\\*', 'description': 'Clear temp folder'},
                    {'command': 'del /q /f /s %TMP%\\*', 'description': 'Clear tmp folder'}
                ])
            elif os_type == 'linux':
                commands.extend([
                    {'command': 'sudo apt clean && sudo apt autoclean', 'description': 'Clean package cache'},
                    {'command': 'sudo journalctl --vacuum-time=7d', 'description': 'Clean old logs'},
                    {'command': 'rm -rf ~/.cache/*', 'description': 'Clear user cache'}
                ])

        elif category == 'printer':
            from modules.printer_diagnostics import PrinterDiagnostics
            printer_cmds = PrinterDiagnostics.get_fix_commands('printer not printing', os_type)
            if printer_cmds:
                commands.extend(printer_cmds)
            elif os_type.lower() in ('macos', 'darwin', 'mac'):
                commands.extend([
                    {'command': 'sudo killall -HUP cupsd', 'description': 'Restart print service'},
                    {'command': 'cancel -a', 'description': 'Clear all print jobs'},
                ])
            elif os_type.lower() == 'windows':
                commands.extend([
                    {'command': 'net stop spooler && net start spooler', 'description': 'Restart print spooler'},
                ])
            else:
                commands.extend([
                    {'command': 'sudo systemctl restart cups', 'description': 'Restart CUPS print service'},
                ])
        
        return commands[:5]  # Return top 5 commands
    
    @staticmethod
    def refine_with_context(analysis: Dict, conversation_history: List[Dict]) -> Dict:
        """Refine root cause analysis using conversation history"""
        
        if not conversation_history or len(conversation_history) == 0:
            return analysis
        
        # Look for previous mentions of similar issues
        recent_issues = []
        for msg in conversation_history[-5:]:  # Last 5 messages
            if msg.get('role') == 'user':
                similar = KnowledgeBase.find_similar_issues(msg.get('content', ''))
                if similar:
                    recent_issues.extend(similar[:2])
        
        # If we found recent similar issues, increase confidence
        if recent_issues:
            if analysis['confidence'] == 'low':
                analysis['confidence'] = 'medium'
            elif analysis['confidence'] == 'medium':
                analysis['confidence'] = 'high'
            
            # Add context note
            analysis['context_note'] = f"Similar issues mentioned in conversation history"
        
        return analysis





