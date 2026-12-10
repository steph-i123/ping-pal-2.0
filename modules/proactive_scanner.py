"""
Proactive system scanner
Scans system for potential issues before user reports them
"""
import subprocess
import platform
import logging
import os
from datetime import datetime
from typing import Optional, Dict, List

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
    logging.warning("psutil not available, some scan features will be limited")

logger = logging.getLogger(__name__)

class ProactiveScanner:
    """
    Scans system proactively to find issues before user reports them.
    Examples: low storage, high memory usage, outdated software, etc.
    """
    
    def __init__(self):
        """Initialize scanner"""
        self.os_type = platform.system().lower()
    
    def run_full_scan(self) -> Dict:
        """
        Run a full system scan and return potential issues.
        Returns dict with issues found, severity, and recommendations.
        """
        issues = []
        
        # Check disk space
        disk_issue = self._check_disk_space()
        if disk_issue:
            issues.append(disk_issue)
        
        # Check memory usage
        memory_issue = self._check_memory_usage()
        if memory_issue:
            issues.append(memory_issue)
        
        # Check CPU usage
        cpu_issue = self._check_cpu_usage()
        if cpu_issue:
            issues.append(cpu_issue)
        
        # Check for outdated software (OS-specific)
        update_issue = self._check_system_updates()
        if update_issue:
            issues.append(update_issue)
        
        # Check network connectivity
        network_issue = self._check_network_health()
        if network_issue:
            issues.append(network_issue)
        
        # Check for large files/temp files
        temp_issue = self._check_temp_files()
        if temp_issue:
            issues.append(temp_issue)
        
        return {
            'scan_time': datetime.now().isoformat(),
            'issues_found': len(issues),
            'issues': issues,
            'summary': self._generate_summary(issues)
        }
    
    def _check_disk_space(self) -> Optional[Dict]:
        """Check if disk space is running low"""
        try:
            if self.os_type == 'windows':
                result = subprocess.run(['wmic', 'logicaldisk', 'get', 'size,freespace,caption'], 
                                      capture_output=True, text=True, timeout=5)
                # Parse Windows output
                lines = result.stdout.strip().split('\n')[1:]  # Skip header
                for line in lines:
                    if line.strip():
                        parts = line.split()
                        if len(parts) >= 3:
                            drive = parts[0]
                            try:
                                free = int(parts[1]) if parts[1].isdigit() else 0
                                total = int(parts[2]) if parts[2].isdigit() else 0
                            except (ValueError, IndexError):
                                continue
                            if total > 0:
                                percent_free = (free / total) * 100
                                if percent_free < 10:
                                    return {
                                        'type': 'disk_space',
                                        'severity': 'high',
                                        'title': 'Low Disk Space',
                                        'message': f'Drive {drive} is {percent_free:.1f}% free. You\'re running out of storage space.',
                                        'recommendation': 'Clear temporary files and unused applications to free up space.',
                                        'auto_fix_available': True
                                    }
            elif self.os_type == 'darwin':
                result = subprocess.run(['df', '-h'], capture_output=True, text=True, timeout=5)
                lines = result.stdout.strip().split('\n')[1:]  # Skip header
                for line in lines:
                    if line.strip() and '/dev/' in line:
                        parts = line.split()
                        if len(parts) >= 5:
                            try:
                                # Format: Filesystem Size Used Avail Capacity Mounted
                                # Example: /dev/disk1s1 500Gi 200Gi 300Gi 40% /
                                used_pct_str = parts[4].replace('%', '')
                                used_pct = float(used_pct_str)
                                if used_pct > 90:  # More than 90% used
                                    available = parts[3]
                                    return {
                                        'type': 'disk_space',
                                        'severity': 'high' if used_pct > 95 else 'medium',
                                        'title': 'Low Disk Space',
                                        'message': f'Your disk is {used_pct:.0f}% full. Only {available} available.',
                                        'recommendation': 'Clear temporary files and unused applications to free up space.',
                                        'auto_fix_available': True
                                    }
                            except (ValueError, IndexError):
                                continue
            elif self.os_type == 'linux':
                result = subprocess.run(['df', '-h'], capture_output=True, text=True, timeout=5)
                lines = result.stdout.strip().split('\n')[1:]  # Skip header
                for line in lines:
                    if line.strip() and '/dev/' in line:
                        parts = line.split()
                        if len(parts) >= 5:
                            try:
                                used_pct_str = parts[4].replace('%', '')
                                used_pct = float(used_pct_str)
                                if used_pct > 90:
                                    available = parts[3]
                                    return {
                                        'type': 'disk_space',
                                        'severity': 'high' if used_pct > 95 else 'medium',
                                        'title': 'Low Disk Space',
                                        'message': f'Your disk is {used_pct:.0f}% full. Only {available} available.',
                                        'recommendation': 'Clear temporary files and unused applications to free up space.',
                                        'auto_fix_available': True
                                    }
                            except (ValueError, IndexError):
                                continue
        except Exception as e:
            logger.error(f"Error checking disk space: {str(e)}")
            return None
        
        return None
    
    def _check_memory_usage(self) -> Optional[Dict]:
        """Check if memory usage is high"""
        try:
            if not PSUTIL_AVAILABLE:
                return None
            memory = psutil.virtual_memory()
            percent_used = memory.percent
            
            if percent_used > 90:
                return {
                    'type': 'memory',
                    'severity': 'high',
                    'title': 'High Memory Usage',
                    'message': f'Your system is using {percent_used:.1f}% of available memory. Performance may be affected.',
                    'recommendation': 'Close unnecessary applications or restart your computer.',
                    'auto_fix_available': True
                }
            elif percent_used > 75:
                return {
                    'type': 'memory',
                    'severity': 'medium',
                    'title': 'Memory Usage Warning',
                    'message': f'Your system is using {percent_used:.1f}% of available memory.',
                    'recommendation': 'Consider closing unused applications.',
                    'auto_fix_available': True
                }
        except Exception as e:
            logger.error(f"Error checking memory: {str(e)}")
        return None
    
    def _check_cpu_usage(self) -> Optional[Dict]:
        """Check if CPU usage is consistently high"""
        try:
            if not PSUTIL_AVAILABLE:
                return None
            # Check CPU usage over a short period
            cpu_percent = psutil.cpu_percent(interval=1)
            
            if cpu_percent > 90:
                return {
                    'type': 'cpu',
                    'severity': 'high',
                    'title': 'High CPU Usage',
                    'message': f'CPU usage is at {cpu_percent:.1f}%. Your computer may be running slowly.',
                    'recommendation': 'Check for resource-intensive applications and close unnecessary programs.',
                    'auto_fix_available': True
                }
        except Exception as e:
            logger.error(f"Error checking CPU: {str(e)}")
        return None
    
    def _check_system_updates(self) -> Optional[Dict]:
        """Check if system updates are available"""
        try:
            if self.os_type == 'darwin':
                # macOS
                result = subprocess.run(['softwareupdate', '-l'], capture_output=True, text=True, timeout=10)
                if 'No new software available' not in result.stdout:
                    return {
                        'type': 'updates',
                        'severity': 'low',
                        'title': 'System Updates Available',
                        'message': 'There are system updates available for your Mac.',
                        'recommendation': 'Install updates to improve security and performance.',
                        'auto_fix_available': True
                    }
            elif self.os_type == 'linux':
                # Linux - check for updates
                result = subprocess.run(['apt', 'list', '--upgradable'], capture_output=True, text=True, timeout=10)
                if result.returncode == 0 and len(result.stdout.strip().split('\n')) > 1:
                    return {
                        'type': 'updates',
                        'severity': 'low',
                        'title': 'Software Updates Available',
                        'message': 'There are software updates available for your system.',
                        'recommendation': 'Update your software to improve security and performance.',
                        'auto_fix_available': True
                    }
        except Exception as e:
            logger.error(f"Error checking updates: {str(e)}")
        return None
    
    def _check_network_health(self) -> Optional[Dict]:
        """Check network connectivity and health"""
        try:
            import socket
            # Try to connect to Google DNS
            socket.create_connection(("8.8.8.8", 53), timeout=3)
            # Network is working
            return None
        except OSError:
            return {
                'type': 'network',
                'severity': 'high',
                'title': 'No Internet Connection',
                'message': 'Your computer is not connected to the internet.',
                'recommendation': 'Check your network connection and router settings.',
                'auto_fix_available': True
            }
        except Exception as e:
            logger.error(f"Error checking network: {str(e)}")
        return None
    
    def _check_temp_files(self) -> Optional[Dict]:
        """Check for large temporary files"""
        try:
            if self.os_type == 'darwin':
                # Check macOS temp directories
                temp_dirs = [
                    os.path.expanduser('~/Library/Caches'),
                    '/tmp',
                    os.path.expanduser('~/Downloads')
                ]
                total_size = 0
                for temp_dir in temp_dirs:
                    if os.path.exists(temp_dir):
                        for root, dirs, files in os.walk(temp_dir):
                            for file in files:
                                try:
                                    filepath = os.path.join(root, file)
                                    total_size += os.path.getsize(filepath)
                                except:
                                    pass
                
                # If temp files > 5GB, suggest cleanup
                if total_size > 5 * 1024 * 1024 * 1024:  # 5GB
                    size_gb = total_size / (1024 * 1024 * 1024)
                    return {
                        'type': 'temp_files',
                        'severity': 'medium',
                        'title': 'Large Temporary Files',
                        'message': f'You have approximately {size_gb:.1f} GB of temporary files that can be safely removed.',
                        'recommendation': 'Clear cache and temporary files to free up disk space.',
                        'auto_fix_available': True
                    }
        except Exception as e:
            logger.error(f"Error checking temp files: {str(e)}")
        return None
    
    def _generate_summary(self, issues: List[Dict]) -> str:
        """Generate a summary of all issues found"""
        if not issues:
            return "✅ Your system looks healthy! No issues detected."
        
        high_severity = [i for i in issues if i['severity'] == 'high']
        medium_severity = [i for i in issues if i['severity'] == 'medium']
        low_severity = [i for i in issues if i['severity'] == 'low']
        
        summary = f"Found {len(issues)} potential issue(s): "
        if high_severity:
            summary += f"{len(high_severity)} critical, "
        if medium_severity:
            summary += f"{len(medium_severity)} warnings, "
        if low_severity:
            summary += f"{len(low_severity)} suggestions."
        
        return summary

