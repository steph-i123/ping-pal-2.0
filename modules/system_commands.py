import subprocess
import platform
import logging
import psutil
import time
import getpass
import os
import re
import shlex
import shutil
import tempfile
import errno
from config import Config
from modules.password_manager import PasswordManager

logger = logging.getLogger(__name__)

class SystemCommands:
    """Handles safe execution of system commands"""
    SAFE_PIPE_TOOLS = {'head', 'tail', 'sort', 'grep', 'awk', 'sed', 'cut', 'uniq'}
    
    def __init__(self):
        """Initialize system commands handler"""
        self.os_type = platform.system().lower()
        self.command_cache = {}  # Simple cache for quick commands
        self.cache_timeout = 30  # Cache for 30 seconds
        self.password_manager = PasswordManager()  # Use password manager instead
    
    def set_sudo_password(self, password, session_id=None):
        """Set sudo password for macOS commands (deprecated - use password_manager)"""
        if session_id:
            self.password_manager.set_password(session_id, password)
        logger.info("Sudo password set for macOS commands")
    
    def get_sudo_password(self, session_id):
        """Get sudo password for session"""
        return self.password_manager.get_password(session_id) if session_id else None
    
    def execute_command(self, command, require_sudo=False, session_id=None):
        """Execute a system command safely with OS normalization and clear results."""
        try:
            command = self._normalize_command_for_os(command)
            if not command:
                return {
                    'success': False,
                    'output': '',
                    'error': 'No runnable command after OS normalization'
                }

            if command == 'pingpal_clear_temp_files':
                return self._clear_temp_files_safe()

            # Check cache first for quick commands
            cache_key = f"{command}_{self.os_type}_{require_sudo}"
            if cache_key in self.command_cache:
                cache_entry = self.command_cache[cache_key]
                if time.time() - cache_entry['timestamp'] < self.cache_timeout:
                    logger.info(f"Using cached result for command: {command}")
                    return cache_entry['result']
            
            # Validate command before execution
            validation_result = self._is_command_safe(command)
            if not validation_result['safe']:
                return {
                    'success': False,
                    'output': '',
                    'error': validation_result.get('reason', 'Command not allowed for security reasons'),
                    'security_blocked': True
                }
            
            command_requires_sudo = require_sudo or self._requires_sudo(command)
            command_to_run = command

            # Handle sudo commands. Strip an explicit sudo prefix and add it back
            # only after we know the user supplied a session password.
            if command_to_run.strip().lower().startswith('sudo '):
                command_to_run = command_to_run.strip()[5:].strip()
                command_requires_sudo = True

            if self.os_type == 'darwin' and command_requires_sudo:
                password = self.get_sudo_password(session_id) if session_id else None
                if not password:
                    return {
                        'success': False,
                        'output': '',
                        'error': 'Sudo password required for this command. Please provide your password.',
                        'requires_password': True
                    }
                escaped_password = shlex.quote(password)
                command_to_run = f"printf '%s\\n' {escaped_password} | sudo -S {command_to_run}"
            
            # Determine timeout based on command type
            timeout = self._get_command_timeout(command)
            
            # Execute command with optimized timeout
            run_kwargs = {
                'shell': True,
                'capture_output': True,
                'text': True,
                'timeout': timeout
            }
            if self.os_type != 'windows' and os.path.exists('/bin/bash'):
                run_kwargs['executable'] = '/bin/bash'
                if '|' in command_to_run:
                    command_to_run = f"set -o pipefail; {command_to_run}"

            result = subprocess.run(
                command_to_run,
                **run_kwargs
            )
            
            # Truncate output if too long
            output = result.stdout
            if len(output) > Config.MAX_COMMAND_OUTPUT:
                output = output[:Config.MAX_COMMAND_OUTPUT] + "\n... (output truncated)"
            
            stderr = result.stderr if result.stderr else None
            critical_stderr = self._is_critical_stderr(
                ((stderr or '') + '\n' + (output or '')).strip()
            )

            result_data = {
                'success': result.returncode == 0 and not critical_stderr,
                'output': output,
                'error': stderr,
                'return_code': result.returncode,
                'execution_time': time.time(),
                'command': command,
                'normalized_command': command,
                'requires_sudo': command_requires_sudo
            }

            if not result_data['success']:
                fallback = self._execute_python_fallback(command)
                if fallback:
                    fallback.update({
                        'command': command,
                        'normalized_command': command,
                        'requires_sudo': command_requires_sudo,
                        'shell_error': stderr,
                        'python_fallback': True
                    })
                    result_data = fallback
            
            # Cache quick commands
            if self._is_quick_command(command):
                self.command_cache[cache_key] = {
                    'result': result_data,
                    'timestamp': time.time()
                }
            
            return result_data
            
        except subprocess.TimeoutExpired:
            return {
                'success': False,
                'output': '',
                'error': f'Command timed out after {timeout} seconds'
            }
        except Exception as e:
            logger.error(f"Error executing command '{command}': {str(e)}")
            return {
                'success': False,
                'output': '',
                'error': f'Command execution failed: {str(e)}'
            }

    def _clear_temp_files_safe(self):
        """Clear only safe file contents inside per-user temp/cache folders without sudo."""
        started_at = time.time()
        directories = [d for d in self._get_safe_temp_directories() if d]
        stats = {
            'folders_scanned': 0,
            'files_before': 0,
            'files_after': 0,
            'bytes_before': 0,
            'bytes_after': 0,
            'files_deleted': 0,
            'folders_deleted': 0,
            'folders_recreated': 0,
            'files_recreated': 0,
            'bytes_freed': 0,
            'items_skipped': 0,
            'skip_reasons': {},
            'scanned_folders': [],
            'remaining_folders': [],
            'protected_folders': [],
            'deleted_examples': [],
            'skipped_examples': [],
            'verified_file_paths': [],
            'verified_folder_paths': [],
            'per_folder_results': [],
        }

        try:
            usage = shutil.disk_usage(os.path.expanduser('~'))
            stats['disk_used_percent'] = round((usage.used / usage.total) * 100, 1) if usage.total else None
        except OSError:
            stats['disk_used_percent'] = None

        for directory in directories:
            expanded = os.path.expanduser(directory)
            if not os.path.isdir(expanded):
                continue

            stats['folders_scanned'] += 1
            stats['scanned_folders'].append(expanded)
            before_files, before_bytes = self._count_files_in_tree(expanded)
            stats['files_before'] += before_files
            stats['bytes_before'] += before_bytes

            folder_result = {
                'path': expanded,
                'files_before': before_files,
                'files_deleted': 0,
                'folders_deleted': 0,
            }
            self._clear_contents_in_folder(expanded, expanded, stats, folder_result)

            after_files, after_bytes = self._count_files_in_tree(expanded)
            stats['files_after'] += after_files
            stats['bytes_after'] += after_bytes
            folder_result['files_after'] = after_files
            recreated_files = max(
                0,
                after_files - max(0, before_files - folder_result['files_deleted']),
            )
            if recreated_files:
                stats['files_recreated'] += recreated_files
                stats['skip_reasons']['recreated by app'] = (
                    stats['skip_reasons'].get('recreated by app', 0) + recreated_files
                )
            stats['per_folder_results'].append(folder_result)

            if after_files > 0:
                stats['remaining_folders'].append(expanded)

        for folder_path in list(stats.get('verified_folder_paths', [])):
            if os.path.exists(folder_path):
                stats['folders_recreated'] += 1

        elapsed = max(0.0, time.time() - started_at)
        stats['execution_time_seconds'] = round(elapsed, 2)
        actually_reduced = (
            stats['files_deleted'] > 0
            and stats['files_after'] < stats['files_before']
        )

        if stats['files_deleted'] == 0 or not actually_reduced:
            status = 'Nothing removed'
            success = False
        elif stats['items_skipped'] > 0 or stats['files_after'] > 0 or stats['remaining_folders']:
            status = 'Partially cleared'
            success = True
        else:
            status = 'Cleared successfully'
            success = True

        stats['freed'] = self._format_bytes(stats['bytes_freed'])
        stats['bytes_before_label'] = self._format_bytes(stats['bytes_before'])
        stats['bytes_after_label'] = self._format_bytes(stats['bytes_after'])
        stats['status'] = status
        stats['actually_reduced'] = actually_reduced
        stats['partial_success'] = status == 'Partially cleared'

        output_lines = [
            f'Status: {status}',
            f'Function: pingpal_clear_temp_files (Python safe cleanup)',
            f'Execution time: {stats["execution_time_seconds"]} seconds',
            f'Folders scanned: {stats["folders_scanned"]}',
            f'Files before: {stats["files_before"]}',
            f'Files after: {stats["files_after"]}',
            f'Files deleted: {stats["files_deleted"]}',
            f'Folders deleted: {stats["folders_deleted"]}',
            f'Folders recreated: {stats["folders_recreated"]}',
            f'Files recreated: {stats["files_recreated"]}',
            f'Space freed: {stats["freed"]}',
            f'Skipped items: {stats["items_skipped"]}',
        ]

        if stats['skip_reasons']:
            output_lines.append('Skip reasons:')
            for reason, count in sorted(stats['skip_reasons'].items()):
                output_lines.append(f'- {reason}: {count}')

        output_lines.append('Scanned folders:')
        output_lines.extend(f'- {path}' for path in stats['scanned_folders'])

        if stats['deleted_examples']:
            output_lines.append('Verified deletions:')
            output_lines.extend(f'- {item}' for item in stats['deleted_examples'][:8])

        if stats['remaining_folders']:
            output_lines.append('Note: Parent cache folders may still appear in Finder.')
            output_lines.append(
                'PingPal removes safe file contents inside them. macOS and apps often recreate '
                'cache data immediately.'
            )

        return {
            'success': success,
            'output': '\n'.join(output_lines),
            'error': None if success else 'No safe temporary files were removed.',
            'return_code': 0 if success else 1,
            'execution_time': stats['execution_time_seconds'],
            'command': 'pingpal_clear_temp_files',
            'normalized_command': 'pingpal_clear_temp_files',
            'requires_sudo': False,
            'cleanup_summary': stats,
            'partial_success': stats['partial_success'],
        }

    def _clear_contents_in_folder(self, root_dir, current_dir, stats, folder_result=None):
        """Delete files and empty subfolders inside a cache/temp folder, never the root folder itself."""
        try:
            entries = list(os.listdir(current_dir))
        except (PermissionError, OSError) as exc:
            self._record_skip(stats, current_dir, exc, is_folder=True)
            return

        for name in entries:
            path = os.path.join(current_dir, name)
            if os.path.islink(path):
                self._record_skip(stats, path, PermissionError('protected symlink'))
                continue

            if os.path.isfile(path):
                try:
                    size = os.path.getsize(path)
                except OSError:
                    size = 0
                try:
                    os.unlink(path)
                    if os.path.exists(path):
                        self._record_skip(stats, path, OSError(errno.ENOENT, 'deletion not verified'))
                        continue
                    stats['files_deleted'] += 1
                    stats['bytes_freed'] += size
                    stats['verified_file_paths'].append(path)
                    if folder_result is not None:
                        folder_result['files_deleted'] += 1
                    if len(stats['deleted_examples']) < 8:
                        stats['deleted_examples'].append(path)
                except (PermissionError, OSError) as exc:
                    self._record_skip(stats, path, exc)
                continue

            if os.path.isdir(path):
                self._clear_contents_in_folder(root_dir, path, stats, folder_result)
                if path == root_dir:
                    continue
                try:
                    remaining = os.listdir(path)
                except (PermissionError, OSError) as exc:
                    self._record_skip(stats, path, exc, is_folder=True)
                    continue
                if remaining:
                    self._record_skip(stats, path, OSError(errno.ENOTEMPTY, 'folder not empty'), is_folder=True)
                    continue
                try:
                    os.rmdir(path)
                    if os.path.exists(path):
                        self._record_skip(stats, path, OSError(errno.ENOTEMPTY, 'folder removal not verified'), is_folder=True)
                        continue
                    stats['folders_deleted'] += 1
                    stats['verified_folder_paths'].append(path)
                    if folder_result is not None:
                        folder_result['folders_deleted'] += 1
                except (PermissionError, OSError) as exc:
                    self._record_skip(stats, path, exc, is_folder=True)

    def _record_skip(self, stats, path, exc, is_folder=False):
        stats['items_skipped'] += 1
        reason = self._classify_skip_reason(exc)
        stats['skip_reasons'][reason] = stats['skip_reasons'].get(reason, 0) + 1
        if is_folder and reason in ('permission denied', 'protected', 'folder not empty'):
            if path not in stats['protected_folders'] and len(stats['protected_folders']) < 12:
                stats['protected_folders'].append(path)
        if len(stats['skipped_examples']) < 8:
            stats['skipped_examples'].append(f'{path} ({reason})')

    def _classify_skip_reason(self, exc):
        if isinstance(exc, PermissionError):
            return 'permission denied'
        if isinstance(exc, OSError):
            if exc.errno in (errno.EACCES, errno.EPERM):
                return 'permission denied'
            if exc.errno in (errno.EBUSY, errno.ETXTBSY):
                return 'in use'
            if exc.errno == errno.ENOTEMPTY:
                return 'folder not empty'
        message = str(exc).lower()
        if 'permission denied' in message or 'operation not permitted' in message:
            return 'permission denied'
        if 'in use' in message or 'busy' in message:
            return 'in use'
        if 'not empty' in message:
            return 'folder not empty'
        if 'protected' in message:
            return 'protected'
        return 'protected'

    def _count_files_in_tree(self, path):
        file_count = 0
        total_bytes = 0
        for root, _, files in os.walk(path, onerror=lambda e: None):
            for file_name in files:
                file_path = os.path.join(root, file_name)
                if os.path.islink(file_path):
                    continue
                file_count += 1
                try:
                    total_bytes += os.path.getsize(file_path)
                except OSError:
                    continue
        return file_count, total_bytes

    def _get_safe_temp_directories(self):
        """Return safe per-user temp/cache directories only."""
        home = os.path.expanduser('~')
        if self.os_type == 'darwin':
            return [
                tempfile.gettempdir(),
                os.path.join(home, 'Library', 'Caches'),
            ]
        if self.os_type == 'windows':
            return [
                os.environ.get('TEMP', ''),
                os.environ.get('TMP', ''),
            ]
        return [
            os.path.join(home, '.cache', 'thumbnails'),
            os.path.join(home, '.cache', 'mozilla'),
            os.path.join(home, '.cache', 'pip'),
            tempfile.gettempdir(),
        ]

    def _get_dir_size(self, path):
        total = 0
        for root, _, files in os.walk(path, onerror=lambda e: None):
            for file_name in files:
                file_path = os.path.join(root, file_name)
                try:
                    total += os.path.getsize(file_path)
                except OSError:
                    continue
        return total

    def _execute_python_fallback(self, command):
        """Use Python/psutil for diagnostics that shells may block in app sandboxes."""
        command_lower = command.lower().strip()
        try:
            if command_lower.startswith(('ifconfig', 'ip addr', 'ipconfig')):
                return {
                    'success': True,
                    'output': self._format_network_interfaces(),
                    'error': None,
                    'return_code': 0,
                    'execution_time': time.time()
                }

            if command_lower.startswith(('ps ', 'tasklist', 'top')):
                return {
                    'success': True,
                    'output': self._format_processes(),
                    'error': None,
                    'return_code': 0,
                    'execution_time': time.time()
                }

            if command_lower.startswith(('df', 'wmic logicaldisk')):
                return {
                    'success': True,
                    'output': self._format_disk_usage(),
                    'error': None,
                    'return_code': 0,
                    'execution_time': time.time()
                }
        except Exception as e:
            logger.error(f"Python fallback failed for '{command}': {e}")

        return None

    def _format_network_interfaces(self):
        if self.os_type == 'darwin':
            result = subprocess.run(
                'scutil --dns',
                shell=True,
                capture_output=True,
                text=True,
                timeout=10,
                executable='/bin/bash' if os.path.exists('/bin/bash') else None
            )
            output = result.stdout.strip() or 'No DNS configuration returned.'
            return (
                'Network details (safe macOS fallback):\n'
                'The low-level interface command was blocked by macOS app permissions, '
                'so PingPal used DNS/network configuration instead.\n\n'
                f'{output}'
            )

        return 'Network interface details are unavailable in this app permission context.'

    def _format_processes(self):
        if self.os_type == 'darwin':
            result = subprocess.run(
                'launchctl list | head -25',
                shell=True,
                capture_output=True,
                text=True,
                timeout=10,
                executable='/bin/bash' if os.path.exists('/bin/bash') else None
            )
            output = result.stdout.strip() or 'No services returned.'
            return (
                'Running services (safe macOS fallback):\n'
                'The process list command was blocked by macOS app permissions, '
                'so PingPal listed user services instead.\n\n'
                f'{output}'
            )

        return 'Process details are unavailable in this app permission context.'

    def _format_disk_usage(self):
        lines = ['Filesystem                 Size       Used       Avail      Capacity  Mount']
        for partition in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(partition.mountpoint)
            except (PermissionError, FileNotFoundError):
                continue
            lines.append(
                f'{partition.device[:25]:<25} '
                f'{self._format_bytes(usage.total):<10} '
                f'{self._format_bytes(usage.used):<10} '
                f'{self._format_bytes(usage.free):<10} '
                f'{usage.percent:>6.1f}%   '
                f'{partition.mountpoint}'
            )
        return '\n'.join(lines)

    def _format_bytes(self, value):
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if value < 1024:
                return f'{value:.1f}{unit}'
            value /= 1024
        return f'{value:.1f}PB'

    def _is_critical_stderr(self, stderr):
        """Treat shell-masked permission/command errors as failures."""
        if not stderr:
            return False
        lower = stderr.lower()
        critical_patterns = [
            'operation not permitted',
            'permission denied',
            'command not found',
            'no such file or directory',
            'not recognized as',
            'invalid option',
            'illegal option',
        ]
        return any(pattern in lower for pattern in critical_patterns)

    def _normalize_command_for_os(self, command):
        """Translate common cross-platform/GPT commands into commands for this host OS."""
        if not command or not isinstance(command, str):
            return ''

        normalized = command.strip()
        # Drop markdown/code formatting and inline explanatory comments.
        normalized = normalized.strip('`').strip()
        normalized = re.sub(r'\s+#.*$', '', normalized).strip()
        normalized = re.sub(r'\s+', ' ', normalized)

        lower = normalized.lower()

        if self.os_type == 'darwin':
            mac_replacements = {
                'systeminfo': 'system_profiler SPSoftwareDataType',
                'ipconfig': 'ifconfig',
                'ipconfig /all': 'ifconfig',
                'tasklist': 'ps aux -r | head -20',
                'tasklist /v': 'ps aux -r | head -20',
                'dir': 'ls -la',
                'ps aux --sort=-%cpu | head -20': 'ps aux -r | head -20',
                'ps aux --sort=-%cpu | head -10': 'ps aux -r | head -10',
                'ps aux --sort=-%mem | head -20': 'ps aux -m | head -20',
                'free -h': 'vm_stat',
                'ipconfig /flushdns': 'dscacheutil -flushcache',
                'netsh winsock reset': 'dscacheutil -flushcache',
                'netsh int ip reset': 'dscacheutil -flushcache',
                'sc stop spooler && sc start spooler': 'sudo killall -HUP cupsd',
                'net stop spooler && net start spooler': 'sudo killall -HUP cupsd',
            }
            return mac_replacements.get(lower, normalized)

        if self.os_type == 'linux':
            linux_replacements = {
                'systeminfo': 'uname -a',
                'ipconfig': 'ip addr',
                'ipconfig /all': 'ip addr',
                'ipconfig /flushdns': 'sudo systemctl restart systemd-resolved',
                'tasklist': 'ps aux',
                'tasklist /v': 'ps aux',
                'dir': 'ls -la',
                'wmic logicaldisk get size,freespace,caption': 'df -h',
                'system_profiler sphardwaredatatype': 'uname -a',
                'vm_stat': 'free -h',
            }
            return linux_replacements.get(lower, normalized)

        if self.os_type == 'windows':
            windows_replacements = {
                'ifconfig': 'ipconfig',
                'ls -la': 'dir',
                'df -h': 'wmic logicaldisk get size,freespace,caption',
                'ps aux': 'tasklist',
                'ps aux -r | head -20': 'tasklist',
                'ps aux --sort=-%cpu | head -20': 'tasklist',
                'vm_stat': 'wmic OS get FreePhysicalMemory,TotalVisibleMemorySize /Value',
                'dscacheutil -flushcache': 'ipconfig /flushdns',
                'sudo dscacheutil -flushcache && sudo killall -HUP mdnsresponder': 'ipconfig /flushdns',
            }
            return windows_replacements.get(lower, normalized)

        return normalized
    
    def _get_command_timeout(self, command):
        """Get appropriate timeout for command type"""
        command_lower = command.lower()
        
        # Quick commands - fast timeout
        if any(cmd in command_lower for cmd in ['ping', 'nslookup', 'ipconfig', 'ifconfig', 'echo']):
            return Config.QUICK_COMMAND_TIMEOUT
        
        # Medium commands - moderate timeout
        if any(cmd in command_lower for cmd in ['tasklist', 'ps', 'df', 'free', 'uname']):
            return Config.MEDIUM_COMMAND_TIMEOUT
        
        # Slow commands - longer timeout
        if any(cmd in command_lower for cmd in ['systeminfo', 'system_profiler', 'sfc', 'chkdsk']):
            return Config.SLOW_COMMAND_TIMEOUT
        
        # macOS-specific slow commands
        if self.os_type == 'darwin' and any(cmd in command_lower for cmd in ['system_profiler', 'diskutil', 'ioreg']):
            return Config.SLOW_COMMAND_TIMEOUT
        
        # Default timeout
        return Config.COMMAND_TIMEOUT
    
    def clear_cache(self):
        """Clear the command cache"""
        self.command_cache.clear()
        logger.info("Command cache cleared")
    
    def get_cache_stats(self):
        """Get cache statistics"""
        current_time = time.time()
        valid_entries = 0
        expired_entries = 0
        
        for cache_entry in self.command_cache.values():
            if current_time - cache_entry['timestamp'] < self.cache_timeout:
                valid_entries += 1
            else:
                expired_entries += 1
        
        return {
            'total_entries': len(self.command_cache),
            'valid_entries': valid_entries,
            'expired_entries': expired_entries,
            'cache_timeout': self.cache_timeout
        }
    
    def _is_quick_command(self, command):
        """Check if command is suitable for caching"""
        command_lower = command.lower()
        quick_commands = ['ping', 'nslookup', 'ipconfig', 'ifconfig', 'echo', 'uname', 'df']
        
        # Add macOS-specific quick commands
        if self.os_type == 'darwin':
            quick_commands.extend(['hostname', 'whoami', 'pwd', 'sw_vers'])
        
        return any(cmd in command_lower for cmd in quick_commands)
    
    def get_system_info(self):
        """Get basic system information"""
        try:
            info = {
                'os': platform.system(),
                'os_version': platform.version(),
                'architecture': platform.machine(),
                'processor': platform.processor(),
                'hostname': platform.node(),
                'cpu_count': psutil.cpu_count(),
                'memory_total': psutil.virtual_memory().total,
                'memory_available': psutil.virtual_memory().available,
                'disk_usage': self._get_disk_usage()
            }
            return info
        except Exception as e:
            logger.error(f"Error getting system info: {str(e)}")
            return {'error': str(e)}
    
    def _get_disk_usage(self):
        """Get disk usage information"""
        try:
            disk_usage = {}
            for partition in psutil.disk_partitions():
                try:
                    usage = psutil.disk_usage(partition.mountpoint)
                    disk_usage[partition.device] = {
                        'total': usage.total,
                        'used': usage.used,
                        'free': usage.free,
                        'percent': usage.percent
                    }
                except PermissionError:
                    continue
            return disk_usage
        except Exception as e:
            logger.error(f"Error getting disk usage: {str(e)}")
            return {}
    
    def _is_command_safe(self, command):
        """Validate if command is safe to execute."""
        if not command or not isinstance(command, str):
            return {'safe': False, 'reason': 'Invalid command format'}
        
        command = self._normalize_command_for_os(command)
        command_lower = command.lower().strip()
        
        # Check for blocked patterns (more precise matching - allow safe user-space operations)
        for pattern in Config.BLOCKED_PATTERNS:
            # Allow safe user cache clearing (rm -rf ~/Library/Caches/* is safe)
            if 'rm -rf' in command_lower and ('~/Library/Caches' in command or '~/.cache' in command or '%temp%' in command or '%TMP%' in command):
                # This is safe user cache clearing, skip blocking
                continue
            
            # Check if pattern appears as a standalone word or command
            pattern_words = pattern.split()
            if len(pattern_words) == 1:
                # Single word pattern - check if it's the command itself or in dangerous context
                if command_lower == pattern or command_lower.startswith(pattern + ' '):
                    logger.warning(f"Blocked command pattern detected: {pattern}")
                    return {'safe': False, 'reason': f'Command contains blocked pattern: {pattern}'}
            else:
                # Multi-word pattern - check if it's in dangerous context
                if pattern in command_lower:
                    # Allow safe operations even if pattern matches
                    if 'rm -rf' in pattern and ('~/Library/Caches' in command or '~/.cache' in command):
                        continue
                    logger.warning(f"Blocked command pattern detected: {pattern}")
                    return {'safe': False, 'reason': f'Command contains blocked pattern: {pattern}'}
        
        # Check for dangerous shell operators. Allow && and simple pipes after
        # validating each command segment below.
        dangerous_operators = ['||', ';', '`', '$(', '>', '<']
        for operator in dangerous_operators:
            if operator in command:
                logger.warning(f"Dangerous shell operator detected: {operator}")
                return {'safe': False, 'reason': f'Command contains dangerous operator: {operator}'}

        # Check OS-specific allowed commands (improved matching)
        if self.os_type == 'windows':
            allowed_commands = Config.WINDOWS_COMMANDS
        elif self.os_type == 'darwin':
            allowed_commands = Config.MACOS_COMMANDS
        else:
            allowed_commands = Config.LINUX_COMMANDS

        for chain_part in [p.strip() for p in command_lower.split('&&') if p.strip()]:
            for pipe_index, pipe_part in enumerate([p.strip() for p in chain_part.split('|') if p.strip()]):
                if not self._is_segment_allowed(pipe_part, allowed_commands, allow_pipe_tool=pipe_index > 0):
                    base = self._base_command(pipe_part)
                    logger.warning(f"Command segment not in allowed list: {pipe_part}")
                    return {
                        'safe': False,
                        'reason': f'Command "{base}" is not in the allowed list for {self.os_type}'
                    }

        return {'safe': True}

    def _is_segment_allowed(self, segment, allowed_commands, allow_pipe_tool=False):
        """Validate one command segment without shell chain operators."""
        segment = segment.strip()
        base_command = self._base_command(segment)

        if allow_pipe_tool and base_command in self.SAFE_PIPE_TOOLS:
            return True

        normalized_allowed = []
        for allowed_cmd in allowed_commands:
            allowed = allowed_cmd.lower().strip()
            if allowed.startswith('sudo '):
                allowed = allowed[5:].strip()
            normalized_allowed.append(allowed)

        comparable_segment = segment
        if comparable_segment.startswith('sudo '):
            comparable_segment = comparable_segment[5:].strip()

        for allowed in normalized_allowed:
            if comparable_segment == allowed or comparable_segment.startswith(allowed + ' '):
                return True

            allowed_base = allowed.split()[0] if allowed else ''
            if allowed_base and base_command == allowed_base:
                return True

        return False

    def _base_command(self, segment):
        parts = segment.strip().split()
        if not parts:
            return ''
        if parts[0] == 'sudo' and len(parts) > 1:
            return parts[1]
        return parts[0]
    
    def _requires_sudo(self, command):
        """Check if command requires sudo on macOS"""
        if self.os_type != 'darwin':
            return False
        
        command_lower = command.lower().strip()
        if command_lower.startswith('sudo '):
            return True

        sudo_patterns = [
            'killall -hup mdnsresponder',
            'killall -hup cupsd',
            'ifconfig en0 down',
            'ifconfig en0 up',
            'networksetup -setairportpower',
            'launchctl load',
            'launchctl unload',
            'softwareupdate -i',
            'softwareupdate --install',
            '/usr/libexec/periodic',
            'purge'
        ]

        return any(pattern in command_lower for pattern in sudo_patterns)
    
    def get_network_info(self):
        """Get network information"""
        try:
            network_info = {}
            
            # Get network interfaces
            if self.os_type == 'windows':
                result = subprocess.run('ipconfig', shell=True, capture_output=True, text=True, timeout=10)
                network_info['interfaces'] = result.stdout
            else:
                result = subprocess.run('ifconfig', shell=True, capture_output=True, text=True, timeout=10)
                network_info['interfaces'] = result.stdout
            
            # Get routing table
            try:
                if self.os_type == 'windows':
                    route_result = subprocess.run('route print', shell=True, capture_output=True, text=True, timeout=10)
                else:
                    route_result = subprocess.run('netstat -rn', shell=True, capture_output=True, text=True, timeout=10)
                network_info['routing'] = route_result.stdout
            except:
                network_info['routing'] = "Unable to get routing information"
            
            return network_info
        except Exception as e:
            logger.error(f"Error getting network info: {str(e)}")
            return {'error': str(e)}
    
    def get_process_list(self):
        """Get list of running processes"""
        try:
            if self.os_type == 'windows':
                result = subprocess.run('tasklist /v', shell=True, capture_output=True, text=True, timeout=15)
            else:
                result = subprocess.run('ps aux -r | head -20', shell=True, capture_output=True, text=True, timeout=15)
            
            return {
                'success': result.returncode == 0,
                'output': result.stdout,
                'error': result.stderr if result.stderr else None
            }
        except Exception as e:
            logger.error(f"Error getting process list: {str(e)}")
            return {'error': str(e)}
    
    def format_command_output(self, output, command_type):
        """Format command output for better display"""
        if not output:
            return "No output available"
        
        # Truncate very long outputs
        if len(output) > 2000:
            output = output[:2000] + "\n... (output truncated for display)"
        
        return output 