"""
Command Explanation Module
Provides user-friendly and technical summaries for command results.
"""
import logging
import os
import re

logger = logging.getLogger(__name__)


class CommandExplainer:
    """Explains what commands do in plain language for non-technical users."""

    EXPLANATIONS = {
        r'ping.*google\.com|ping.*-c\s+\d+|ping.*-n\s+\d+': {
            'title': 'Ping Test',
            'what_checked': 'Internet connectivity and reply speed to a known public host.',
            'what_it_means': 'This tells us whether your computer can reach the internet and how stable the connection looks.',
            'what_next_ok': 'No action is needed unless websites still fail to load.',
            'what_next_fail': 'Check Wi-Fi or Ethernet, then try again.',
        },
        r'scutil.*--dns': {
            'title': 'Network Config',
            'what_checked': 'Your DNS resolver configuration, which your Mac uses to find websites.',
            'what_it_means': 'Healthy DNS settings usually mean your computer should be able to translate website names into network addresses.',
            'what_next_ok': 'If websites still fail, run DNS Lookup or Flush DNS next.',
            'what_next_fail': 'Try renewing the network connection or restarting your router.',
        },
        r'nslookup': {
            'title': 'DNS Lookup',
            'what_checked': 'Whether a website name can be translated into an IP address.',
            'what_it_means': 'If DNS resolution works, name lookup is probably not the cause of browsing problems.',
            'what_next_ok': 'If you still cannot browse, run Ping Test or Network Config.',
            'what_next_fail': 'Try Flush DNS or check your router/DNS provider.',
        },
        r'ps\s+aux|tasklist|launchctl': {
            'title': 'Running Processes',
            'what_checked': 'Currently running apps, background services, or fallback service listings.',
            'what_it_means': 'Too many active processes or stuck services can slow the computer down.',
            'what_next_ok': 'Close apps you do not need if the machine still feels slow.',
            'what_next_fail': 'Restart the app or computer if one process appears stuck.',
        },
        r'df\s+-h|wmic.*logicaldisk': {
            'title': 'Disk Space',
            'what_checked': 'Main storage volume capacity, usage, and free space.',
            'what_it_means': 'Low free space can cause slowdowns, failed updates, and app instability.',
            'what_next_ok': 'If free space is low, use Clear Temp Files or remove large downloads.',
            'what_next_fail': 'Try again or describe the storage problem in chat.',
        },
        r'pingpal_clear_temp_files': {
            'title': 'Clear Temp Files',
            'what_checked': 'Safe per-user temporary and cache locations only.',
            'what_it_means': 'Temporary files can be removed to free space without touching your personal documents or login data.',
            'what_next_ok': 'Run Disk Space next if you want to confirm how much room was freed.',
            'what_next_fail': 'Close active apps and try again if many files were skipped.',
        },
    }

    @staticmethod
    def get_explanation(command: str, output: str = None, success: bool = True, cleanup_summary: dict = None) -> dict:
        command_lower = (command or '').lower().strip()
        output = output or ''

        matched = None
        for pattern, explanation in CommandExplainer.EXPLANATIONS.items():
            if re.search(pattern, command_lower, re.IGNORECASE):
                matched = explanation.copy()
                break

        if not matched:
            matched = {
                'title': 'Command Result',
                'what_checked': 'A system check or fix related to your request.',
                'what_it_means': 'See the technical details for more information.',
                'what_next_ok': 'No further action is needed unless you still see a problem.',
                'what_next_fail': 'Try again or ask PingPal for the next troubleshooting step.',
            }

        result = matched.copy()
        result['command'] = command
        result['success'] = success
        result['output_analysis'] = CommandExplainer._analyze_output(command, output, success) if output else None

        result.update(CommandExplainer.build_summaries(command, output, success, result, cleanup_summary))
        return result

    SKIP_REASON_LABELS = {
        'permission denied': 'Permission denied',
        'in use': 'File currently in use',
        'folder not empty': 'Folder not empty (protected contents remain)',
        'protected': 'Protected by macOS',
        'recreated by app': 'Automatically regenerated cache',
    }

    @staticmethod
    def build_summaries(command: str, output: str, success: bool, explanation: dict, cleanup_summary: dict = None) -> dict:
        user_summary = CommandExplainer._build_user_summary(command, output, success, cleanup_summary)
        technical_summary = CommandExplainer._build_technical_summary(command, output, success, cleanup_summary)
        technical_details = CommandExplainer._build_technical_details(command, output, success, cleanup_summary)
        status_text = CommandExplainer._build_status_text(command, output, success, cleanup_summary)
        what_next = CommandExplainer._build_recommendation(command, output, success, cleanup_summary, explanation)
        return {
            'status_text': status_text,
            'user_summary': user_summary,
            'technical_summary': technical_summary,
            'technical_details': technical_details,
            'what_checked': explanation.get('what_checked', ''),
            'what_found': CommandExplainer._build_what_found(command, output, success, cleanup_summary),
            'what_means': explanation.get('what_it_means', ''),
            'what_next': what_next,
        }

    @staticmethod
    def _build_status_text(command: str, output: str, success: bool, cleanup_summary: dict = None) -> str:
        lower = (command or '').lower()
        if 'pingpal_clear_temp_files' in lower:
            status_match = re.search(r'Status:\s*(.+)', output or '')
            if status_match:
                return status_match.group(1).strip()
            if cleanup_summary and cleanup_summary.get('status'):
                return cleanup_summary['status']
            return 'Nothing removed' if not success else 'Partially cleared'
        return 'Completed successfully' if success else 'Needs attention'

    @staticmethod
    def _build_user_summary(command: str, output: str, success: bool, cleanup_summary: dict = None) -> str:
        lower = (command or '').lower()
        if 'pingpal_clear_temp_files' in lower:
            cleanup = cleanup_summary or CommandExplainer._parse_cleanup_summary(output)
            if not cleanup:
                return 'Pingpal checked safe temporary folders and removed only file contents that could be deleted safely.'

            files_deleted = cleanup.get('files_deleted', cleanup.get('deleted_files', 0))
            folders_deleted = cleanup.get('folders_deleted', cleanup.get('deleted_folders', 0))
            skipped = cleanup.get('skipped', cleanup.get('items_skipped', 0))
            freed = cleanup.get('freed', '0B')
            status = cleanup.get('status', '')
            recreated = cleanup.get('files_recreated', 0) + cleanup.get('folders_recreated', 0)

            if files_deleted == 0:
                return (
                    'Pingpal scanned your safe temporary and cache folders but could not remove any files.\n'
                    'They may be protected by macOS, currently in use, or recreated by running applications.'
                )

            lines = []
            if status == 'Cleared successfully':
                lines.append('I successfully cleaned your temporary files.')
            elif status == 'Partially cleared':
                lines.append('I was able to clear some temporary files, though not everything could be removed.')
            else:
                lines.append('I finished the temporary file cleanup.')

            file_word = 'file' if files_deleted == 1 else 'files'
            verb = 'was' if files_deleted == 1 else 'were'
            lines.append(f'• {files_deleted} temporary {file_word} {verb} removed.')
            if folders_deleted:
                lines.append(
                    f'• {folders_deleted} empty folder{"s" if folders_deleted != 1 else ""} '
                    f'{"was" if folders_deleted == 1 else "were"} deleted.'
                )
            lines.append(f'• About {freed} of storage was recovered.')
            if skipped:
                lines.append(
                    f'• {skipped} items were skipped because they were in use, protected by macOS, '
                    'or required by installed applications.'
                )
            if recreated:
                lines.append(
                    f'• {recreated} cache item{"s" if recreated != 1 else ""} '
                    f'{"was" if recreated == 1 else "were"} recreated automatically during cleanup.'
                )
            if skipped or cleanup.get('remaining_folders') or cleanup.get('files_after', 0) > 0:
                lines.append(
                    'That is normal. Many cache folders come back when apps run again, '
                    'so seeing those folders in Finder does not mean the cleanup failed.'
                )
            return '\n'.join(lines)
        if 'df -h' in lower or 'logicaldisk' in lower:
            disk = CommandExplainer._parse_disk_usage(output)
            if disk:
                healthy = CommandExplainer._disk_usage_healthy(disk['percent'])
                if healthy:
                    return (
                        f"Your main drive looks healthy: {disk['free']} free out of {disk['total']} "
                        f"({disk['percent']} used). Storage does not appear to be the main problem right now."
                    )
                return (
                    f"Your main drive is getting full: {disk['free']} free out of {disk['total']} "
                    f"({disk['percent']} used). Low free space can slow installs, updates, and everyday use."
                )
        if 'scutil' in lower and 'dns' in lower:
            dns = CommandExplainer._extract_dns_servers(output)
            if dns:
                friendly = CommandExplainer._describe_dns_servers(dns)
                return (
                    f"I checked how your computer looks up websites. {friendly} "
                    "That setup looks usable and does not, by itself, explain a total outage."
                )
            return (
                "I checked your DNS settings. Name servers were returned, which usually means "
                "website name lookup is configured."
            )
        if 'nslookup' in lower:
            if success and output and ('Address' in output or 'Name:' in output):
                return (
                    "DNS lookup worked. Your computer successfully translated a website name into a network address, "
                    "so basic name resolution appears healthy."
                )
            return (
                "I tested whether a website name could be translated into an address. "
                "That helps confirm whether DNS is part of the problem."
            )
        if 'ping' in lower:
            analysis = CommandExplainer._analyze_output(command, output, success) or ''
            if 'successfully' in analysis.lower() or (success and ('bytes from' in (output or '').lower() or 'reply from' in (output or '').lower())):
                return (
                    "Your computer can reach the internet right now. Ping replies came back successfully, "
                    "so the connection path looks healthy."
                )
            if success:
                return (
                    "I checked whether your computer can reach the internet. "
                    "The result was mixed, so the connection may be intermittent."
                )
            return (
                "I checked whether your computer can reach the internet. "
                "The connection test did not succeed, so the path online looks blocked or unstable."
            )
        if 'ps aux' in lower or 'tasklist' in lower or 'launchctl' in lower:
            return (
                "I reviewed what is running on your computer. This helps spot apps or background services "
                "that may be using more resources than expected."
            )
        return 'I finished that check and reviewed the result in plain English.'

    @staticmethod
    def _build_technical_summary(command: str, output: str, success: bool, cleanup_summary: dict = None) -> str:
        lower = (command or '').lower()
        if 'pingpal_clear_temp_files' in lower:
            cleanup = cleanup_summary or CommandExplainer._parse_cleanup_summary(output)
            if cleanup:
                return (
                    "PingPal ran the built-in safe cleanup function (not a shell rm command). "
                    f"It scanned {cleanup.get('folders_scanned', 0)} folders, deleted "
                    f"{cleanup.get('files_deleted', cleanup.get('deleted_files', 0))} files, removed "
                    f"{cleanup.get('folders_deleted', cleanup.get('deleted_folders', 0))} empty subfolders, "
                    f"and skipped {cleanup.get('skipped', cleanup.get('items_skipped', 0))} items."
                )
        if 'df -h' in lower or 'logicaldisk' in lower:
            disk = CommandExplainer._parse_disk_usage(output)
            if disk:
                return (
                    f"PingPal ran `{command}` and parsed the root filesystem mounted at `{disk['mount']}`. "
                    f"The primary volume reports {disk['total']} total, {disk['used']} used, "
                    f"{disk['free']} available, {disk['percent']} utilization."
                )
        if 'scutil' in lower and 'dns' in lower:
            return (
                f"PingPal ran `{command}` and parsed the resolver list returned by `scutil --dns`. "
                f"The output includes configured nameservers and reachability metadata."
            )
        if 'nslookup' in lower:
            return f"PingPal ran `{command}` to query DNS directly and verify name resolution from this host."
        if 'ping' in lower:
            return f"PingPal ran `{command}` and reviewed reachability, latency, and packet-loss information."
        if 'ps aux' in lower or 'tasklist' in lower or 'launchctl' in lower:
            return f"PingPal ran `{command}` and summarized the returned process or fallback service listing."
        return f"PingPal ran `{command}` and analyzed the returned output."

    @staticmethod
    def _build_technical_details(command: str, output: str, success: bool, cleanup_summary: dict = None) -> str:
        lower = (command or '').lower()

        if 'pingpal_clear_temp_files' in lower:
            cleanup = cleanup_summary or CommandExplainer._parse_cleanup_summary(output)
            if not cleanup:
                return 'Operation:\nClear Temporary Files\n\nNo structured cleanup data was returned.'

            lines = [
                'Operation:',
                'Clear Temporary Files',
                'Directories scanned:',
            ]
            for path in cleanup.get('scanned_folders', []):
                lines.append(CommandExplainer._display_path(path))
            lines.extend([
                f"Files removed:\n{cleanup.get('files_deleted', 0)}",
                f"Folders removed:\n{cleanup.get('folders_deleted', 0)}",
                f"Items skipped:\n{cleanup.get('skipped', cleanup.get('items_skipped', 0))}",
            ])

            if cleanup.get('skip_reasons'):
                lines.append('Reasons skipped:')
                for reason, count in sorted(cleanup['skip_reasons'].items()):
                    label = CommandExplainer.SKIP_REASON_LABELS.get(reason, reason.title())
                    lines.append(f'• {label} ({count})')

            if cleanup.get('folders_recreated'):
                lines.append(f"Folders recreated:\n{cleanup['folders_recreated']}")
            if cleanup.get('files_recreated'):
                lines.append(f"Files recreated:\n{cleanup['files_recreated']}")

            lines.extend([
                f"Estimated storage recovered:\n{cleanup.get('freed', '0B')}",
                f"Execution time:\n{cleanup.get('execution_time_seconds', cleanup.get('execution_time', 'n/a'))} seconds",
                f"Status:\n{cleanup.get('status', 'Unknown')}",
            ])

            if cleanup.get('protected_folders'):
                lines.append('Protected folders (contents not fully removed):')
                for path in cleanup['protected_folders'][:6]:
                    lines.append(f'• {CommandExplainer._display_path(path)}')

            return '\n'.join(lines)

        lines = [f'Command:\n{command}']
        if output:
            lines.append('Output:')
            lines.append(output.strip()[:2000])
        return '\n'.join(lines)

    @staticmethod
    def _build_recommendation(command: str, output: str, success: bool, cleanup_summary: dict = None, explanation: dict = None) -> str:
        lower = (command or '').lower()
        explanation = explanation or {}

        if 'pingpal_clear_temp_files' in lower:
            cleanup = cleanup_summary or CommandExplainer._parse_cleanup_summary(output)
            if not cleanup:
                return explanation.get('what_next_ok' if success else 'what_next_fail', '')

            files_deleted = cleanup.get('files_deleted', 0)
            skipped = cleanup.get('skipped', cleanup.get('items_skipped', 0))
            disk_used = cleanup.get('disk_used_percent')

            if disk_used is not None and disk_used >= 85:
                return (
                    "Your Mac is running low on storage. Consider deleting large downloads, "
                    "emptying the Trash, or uninstalling unused applications.\n\n"
                    "If you'd like, I can also help check startup applications, memory usage, or large files next."
                )
            if files_deleted == 0:
                return (
                    "Your Mac is already fairly clean. No further cleanup is recommended.\n\n"
                    "If the computer still feels slow, I can check startup applications, memory usage, "
                    "CPU usage, or large files taking up space."
                )
            if skipped > max(20, files_deleted):
                return (
                    "Some temporary files were still in use and could not be removed. "
                    "Restart your Mac and run the cleanup again to free additional space.\n\n"
                    "After that, I can also check startup apps or memory usage if things still feel slow."
                )
            if files_deleted < 5 and cleanup.get('bytes_freed', 0) < 100 * 1024:
                return (
                    "Your Mac already has plenty of free storage for this kind of cleanup, "
                    "so I would not expect a big speed change from temp files alone.\n\n"
                    "If you'd like, I can also check:\n"
                    "• Startup applications\n"
                    "• Memory usage\n"
                    "• CPU usage\n"
                    "• Large files taking up space"
                )
            return (
                "Temp cleanup is done. If you'd like, I can also check startup applications, "
                "memory usage, CPU usage, or large files next."
            )

        if 'df -h' in lower or 'logicaldisk' in lower:
            disk = CommandExplainer._parse_disk_usage(output)
            if disk and not CommandExplainer._disk_usage_healthy(disk['percent']):
                return (
                    "Your Mac is running low on storage. Consider deleting large downloads, "
                    "emptying the Trash, or uninstalling unused applications."
                )
            return (
                "Storage looks fine for now. If something still feels off, tell me what is slow "
                "or failing and we can check that next."
            )

        if 'ping' in lower or 'nslookup' in lower or ('scutil' in lower and 'dns' in lower):
            if success:
                return (
                    "If websites still fail, tell me whether other devices are online and whether you are on Wi‑Fi "
                    "or Ethernet — then we can narrow this down further."
                )
            return (
                "Next, confirm whether other devices can get online. That tells us if the problem is this computer "
                "or the whole network."
            )

        return explanation.get('what_next_ok' if success else 'what_next_fail', '')

    @staticmethod
    def _extract_dns_servers(output: str):
        if not output:
            return []
        servers = []
        for match in re.finditer(r'nameserver\[\d+\]\s*:\s*([0-9a-fA-F\.:]+)', output):
            value = match.group(1).strip()
            if value not in servers:
                servers.append(value)
        if not servers:
            for match in re.finditer(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', output):
                value = match.group(0)
                if value not in servers and not value.endswith('.0') and value != '127.0.0.1':
                    servers.append(value)
        return servers[:4]

    @staticmethod
    def _describe_dns_servers(servers):
        if not servers:
            return "I could not clearly identify the DNS servers."
        # Collapse well-known providers into one friendly phrase when possible
        providers = []
        extras = []
        for server in servers:
            if server in ('8.8.8.8', '8.8.4.4'):
                if "Google's public DNS" not in providers:
                    providers.append("Google's public DNS")
                extras.append(server)
            elif server in ('1.1.1.1', '1.0.0.1'):
                if 'Cloudflare DNS' not in providers:
                    providers.append('Cloudflare DNS')
                extras.append(server)
            elif server in ('9.9.9.9', '149.112.112.112'):
                if 'Quad9 DNS' not in providers:
                    providers.append('Quad9 DNS')
                extras.append(server)
            else:
                extras.append(server)
                providers.append(server)
        # Prefer provider phrasing with example IPs
        if len(providers) == 1 and providers[0].endswith('DNS'):
            sample = ', '.join(extras[:2])
            return f"Your computer is using {providers[0]} ({sample})."
        if len(providers) == 1:
            return f"Your computer is using {providers[0]}."
        return f"Your computer is using {', '.join(providers[:-1])} and {providers[-1]}."

    @staticmethod
    def _display_path(path: str) -> str:
        home = os.path.expanduser('~')
        if path.startswith(home):
            return '~' + path[len(home):]
        return path

    @staticmethod
    def _build_what_found(command: str, output: str, success: bool, cleanup_summary: dict = None) -> str:
        lower = (command or '').lower()
        if not success:
            return 'The command did not finish cleanly, so the result may be incomplete.'
        if 'pingpal_clear_temp_files' in lower:
            cleanup = cleanup_summary or CommandExplainer._parse_cleanup_summary(output)
            if cleanup:
                return (
                    f"Deleted {cleanup.get('files_deleted', cleanup.get('deleted_files', 0))} files and "
                    f"{cleanup.get('folders_deleted', cleanup.get('deleted_folders', 0))} empty subfolders; "
                    f"freed {cleanup.get('freed', '0B')}; "
                    f"{cleanup.get('skipped', cleanup.get('items_skipped', 0))} items skipped."
                )
        if 'df -h' in lower or 'logicaldisk' in lower:
            disk = CommandExplainer._parse_disk_usage(output)
            if disk:
                return f"The main drive `{disk['mount']}` reports {disk['free']} free out of {disk['total']} ({disk['percent']} used)."
        if 'scutil' in lower and 'dns' in lower:
            return 'DNS resolvers and nameservers were returned in the configuration output.'
        if 'nslookup' in lower:
            return 'The DNS query returned a result, which means name resolution is responding.'
        if 'ping' in lower:
            analysis = CommandExplainer._analyze_output(command, output, success)
            return analysis.replace('✅ ', '').replace('⚠️ ', '') if analysis else 'Ping returned connectivity details.'
        if 'ps aux' in lower or 'tasklist' in lower or 'launchctl' in lower:
            return 'A process or service listing was collected successfully.'
        return 'The command returned usable output.'

    @staticmethod
    def _analyze_output(command: str, output: str, success: bool) -> str:
        output_lower = (output or '').lower()
        lower = (command or '').lower()

        if 'pingpal_clear_temp_files' in lower:
            cleanup = CommandExplainer._parse_cleanup_summary(output)
            if cleanup and cleanup['skipped']:
                return 'ℹ️ Some files were skipped because they were in use or protected.'

        if 'ping' in lower:
            if 'timeout' in output_lower or 'request timed out' in output_lower or '100.0% packet loss' in output_lower:
                return '⚠️ The connection test failed, so internet access may be down or blocked.'
            if 'packet loss' in output_lower and '0.0% packet loss' not in output_lower:
                return '⚠️ Some ping attempts failed, which suggests instability.'
            if success and ('bytes from' in output_lower or 'reply from' in output_lower):
                return '✅ Ping replies were received successfully.'

        if 'df -h' in lower or 'logicaldisk' in lower:
            disk = CommandExplainer._parse_disk_usage(output)
            if disk and not CommandExplainer._disk_usage_healthy(disk['percent']):
                return '⚠️ Disk usage is getting high, so cleanup may help.'

        if 'scutil' in lower and 'reachable' in output_lower:
            return '✅ DNS resolver reachability information was present.'

        return None

    @staticmethod
    def _parse_disk_usage(output: str):
        if not output:
            return None
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        candidates = []
        for line in lines:
            parts = line.split()
            if len(parts) >= 6 and any('%' in part for part in parts):
                if parts[1].lower() in ('size', '1k-blocks'):
                    continue
                percent_index = next((i for i, part in enumerate(parts) if part.endswith('%')), None)
                if percent_index is None or percent_index < 4:
                    continue
                candidates.append({
                    'filesystem': parts[0],
                    'total': parts[1],
                    'used': parts[2],
                    'free': parts[3],
                    'percent': parts[percent_index],
                    'mount': parts[-1],
                })
        for preferred in ('/', '/System/Volumes/Data'):
            for item in candidates:
                if item['mount'] == preferred:
                    return item
        return candidates[0] if candidates else None

    @staticmethod
    def _disk_usage_healthy(percent_text: str) -> bool:
        try:
            return int(str(percent_text).replace('%', '').strip()) < 80
        except Exception:
            return True

    @staticmethod
    def _parse_cleanup_summary(output: str):
        if not output:
            return None
        def read_int(label):
            match = re.search(rf'{re.escape(label)}:\s*(\d+)', output)
            return int(match.group(1)) if match else 0
        freed_match = re.search(r'Space freed:\s*([^\n]+)', output)
        files_deleted = read_int('Files deleted')
        if not files_deleted:
            files_deleted = read_int('Deleted files')
        folders_deleted = read_int('Folders deleted')
        if not folders_deleted:
            folders_deleted = read_int('Deleted folders')
        skipped = read_int('Skipped items')
        if not skipped:
            skipped = read_int('Items skipped')
        scanned = []
        in_scanned = False
        for line in output.splitlines():
            if line.startswith('Scanned folders:'):
                in_scanned = True
                continue
            if in_scanned:
                if line.startswith('- '):
                    scanned.append(line[2:].strip())
                elif line and not line.startswith(' '):
                    in_scanned = False
        skip_reasons = {}
        in_reasons = False
        for line in output.splitlines():
            if line.startswith('Skip reasons:'):
                in_reasons = True
                continue
            if in_reasons:
                reason_match = re.match(r'- (.+): (\d+)', line)
                if reason_match:
                    skip_reasons[reason_match.group(1)] = int(reason_match.group(2))
                elif line and not line.startswith('- '):
                    in_reasons = False
        status_match = re.search(r'Status:\s*(.+)', output)
        exec_match = re.search(r'Execution time:\s*([\d.]+)', output)
        return {
            'status': status_match.group(1).strip() if status_match else None,
            'folders_scanned': read_int('Folders scanned'),
            'files_before': read_int('Files before'),
            'files_after': read_int('Files after'),
            'deleted_files': files_deleted,
            'files_deleted': files_deleted,
            'deleted_folders': folders_deleted,
            'folders_deleted': folders_deleted,
            'folders_recreated': read_int('Folders recreated'),
            'files_recreated': read_int('Files recreated'),
            'deleted_items': files_deleted + folders_deleted,
            'skipped': skipped,
            'items_skipped': skipped,
            'freed': freed_match.group(1).strip() if freed_match else '0B',
            'scanned_folders': scanned,
            'skip_reasons': skip_reasons,
            'execution_time_seconds': float(exec_match.group(1)) if exec_match else None,
        }
