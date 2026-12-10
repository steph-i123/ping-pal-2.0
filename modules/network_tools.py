import subprocess
import platform
import logging
import socket
import requests
from config import Config

logger = logging.getLogger(__name__)

class NetworkTools:
    """Network diagnostic and testing tools"""
    
    def __init__(self):
        """Initialize network tools"""
        self.os_type = platform.system().lower()
    
    def run_connectivity_check(self):
        """Run real connectivity checks: ping, DNS, and optional HTTP."""
        ping_result = self._ping_host('8.8.8.8')
        dns_result = self._dns_lookup('google.com')
        http_result = self._http_check('https://www.google.com')

        checks = {
            'ping_8_8_8_8': ping_result,
            'dns_google_com': dns_result,
            'http_google_com': http_result,
        }
        checks_passed = sum(1 for result in checks.values() if result.get('success'))
        internet_available = any(result.get('success') for result in checks.values())

        return {
            'internet_available': internet_available,
            'checks_passed': checks_passed,
            'checks_total': len(checks),
            'checks': checks,
            'summary': self._build_connectivity_summary(checks, internet_available),
        }

    def check_internet_connectivity(self):
        """Check if internet is available using ping, DNS, and HTTP fallbacks."""
        try:
            return self.run_connectivity_check()['internet_available']
        except Exception as exc:
            logger.error(f"Connectivity check failed: {exc}")
            return False

    def check_dns_resolution(self):
        """Check if DNS resolution is working."""
        return self._dns_lookup('google.com').get('success', False)

    def check_ai_service_status(self):
        """Check whether the OpenAI API appears reachable (not the same as internet)."""
        api_key = (Config.OPENAI_API_KEY or '').strip()
        if not api_key or api_key == 'your-openai-api-key-here':
            return {
                'success': False,
                'configured': False,
                'reachable': False,
                'detail': 'OpenAI API key is not configured',
            }

        try:
            response = requests.get(
                'https://api.openai.com/v1/models',
                headers={'Authorization': f'Bearer {api_key}'},
                timeout=5,
            )
            reachable = response.status_code < 500
            success = response.status_code in (200, 401)
            detail = f'HTTP {response.status_code}'
            return {
                'success': success,
                'configured': True,
                'reachable': reachable,
                'status_code': response.status_code,
                'detail': detail,
            }
        except requests.RequestException as exc:
            return {
                'success': False,
                'configured': True,
                'reachable': False,
                'detail': str(exc),
            }

    def resolve_user_connectivity_message(self, connectivity=None, ai_status=None):
        """Return the message reason shown to the user."""
        connectivity = connectivity or self.run_connectivity_check()
        ai_status = ai_status or self.check_ai_service_status()
        internet_available = connectivity.get('internet_available', False)
        ai_available = ai_status.get('success', False)

        if not internet_available:
            return {
                'reason': 'no_internet',
                'message': 'No Internet Connection Detected',
                'internet_available': False,
                'ai_service_available': ai_available,
            }

        if not ai_available:
            return {
                'reason': 'ai_unavailable',
                'message': (
                    'Your internet connection is working correctly, but the AI service is temporarily unavailable. '
                    "You can still use Pingpal's built-in diagnostic tools."
                ),
                'internet_available': True,
                'ai_service_available': False,
            }

        return {
            'reason': 'connected',
            'message': 'Internet and AI service are available.',
            'internet_available': True,
            'ai_service_available': True,
        }

    def _ping_host(self, host):
        try:
            if self.os_type == 'windows':
                command = ['ping', '-n', '1', '-w', '3000', host]
            elif self.os_type == 'darwin':
                command = ['ping', '-c', '1', '-t', '3', host]
            else:
                command = ['ping', '-c', '1', '-W', '3', host]

            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=6,
            )
            success = result.returncode == 0
            return {
                'success': success,
                'method': 'ping',
                'target': host,
                'detail': 'reply received' if success else (result.stderr or result.stdout or 'no reply').strip()[:200],
            }
        except Exception as exc:
            return {
                'success': False,
                'method': 'ping',
                'target': host,
                'detail': str(exc),
            }

    def _dns_lookup(self, host):
        try:
            ip_address = socket.gethostbyname(host)
            return {
                'success': True,
                'method': 'dns',
                'target': host,
                'detail': f'resolved to {ip_address}',
            }
        except socket.gaierror as exc:
            return {
                'success': False,
                'method': 'dns',
                'target': host,
                'detail': str(exc),
            }

    def _http_check(self, url):
        try:
            response = requests.get(url, timeout=5)
            success = response.status_code < 500
            return {
                'success': success,
                'method': 'http',
                'target': url,
                'detail': f'HTTP {response.status_code}',
            }
        except requests.RequestException as exc:
            return {
                'success': False,
                'method': 'http',
                'target': url,
                'detail': str(exc),
            }

    @staticmethod
    def _build_connectivity_summary(checks, internet_available):
        passed = [name for name, result in checks.items() if result.get('success')]
        failed = [name for name, result in checks.items() if not result.get('success')]
        if internet_available:
            return f"Internet looks available ({len(passed)}/{len(checks)} checks passed: {', '.join(passed)})"
        return f"No internet detected (failed checks: {', '.join(failed) if failed else 'all'})"
    
    def get_network_fallback_commands(self, os_type):
        """Get fallback commands for network issues based on OS"""
        if os_type.lower() in ['windows', 'win']:
            return {
                'diagnostic_commands': [
                    {
                        'command': 'ipconfig /all',
                        'description': 'View detailed network configuration',
                        'category': 'network_config'
                    },
                    {
                        'command': 'ping google.com -n 4',
                        'description': 'Test internet connectivity',
                        'category': 'connectivity'
                    },
                    {
                        'command': 'nslookup google.com',
                        'description': 'Test DNS resolution',
                        'category': 'dns'
                    },
                    {
                        'command': 'netstat -an',
                        'description': 'Check active network connections',
                        'category': 'connections'
                    },
                    {
                        'command': 'route print',
                        'description': 'View routing table',
                        'category': 'routing'
                    },
                    {
                        'command': 'netsh wlan show profiles',
                        'description': 'Show WiFi profiles',
                        'category': 'wifi'
                    },
                    {
                        'command': 'netsh interface show interface',
                        'description': 'Show network interfaces',
                        'category': 'interfaces'
                    }
                ],
                'troubleshooting_steps': [
                    '1. Check if your network cable is properly connected',
                    '2. Try restarting your router/modem',
                    '3. Check if other devices can connect to the internet',
                    '4. Try connecting to a different network',
                    '5. Contact your ISP if the issue persists'
                ]
            }
        elif os_type.lower() in ['darwin', 'macos', 'mac']:
            return {
                'diagnostic_commands': [
                    {
                        'command': 'ifconfig',
                        'description': 'View network configuration',
                        'category': 'network_config'
                    },
                    {
                        'command': 'ping -c 4 google.com',
                        'description': 'Test internet connectivity',
                        'category': 'connectivity'
                    },
                    {
                        'command': 'nslookup google.com',
                        'description': 'Test DNS resolution',
                        'category': 'dns'
                    },
                    {
                        'command': 'netstat -an',
                        'description': 'Check active network connections',
                        'category': 'connections'
                    },
                    {
                        'command': 'networksetup -listallnetworkservices',
                        'description': 'List all network services',
                        'category': 'services'
                    },
                    {
                        'command': 'networksetup -getinfo Wi-Fi',
                        'description': 'Get WiFi information',
                        'category': 'wifi'
                    },
                    {
                        'command': 'sudo dscacheutil -flushcache',
                        'description': 'Flush DNS cache (requires password)',
                        'category': 'dns_cache'
                    },
                    {
                        'command': 'sudo killall -HUP mDNSResponder',
                        'description': 'Restart mDNS responder (requires password)',
                        'category': 'dns_service'
                    },
                    {
                        'command': 'sudo networksetup -setdnsservers Wi-Fi 8.8.8.8 8.8.4.4',
                        'description': 'Set DNS servers to Google (requires password)',
                        'category': 'dns_config'
                    },
                    {
                        'command': 'sudo ifconfig en0 down && sudo ifconfig en0 up',
                        'description': 'Restart WiFi interface (requires password)',
                        'category': 'interface_reset'
                    },
                    {
                        'command': 'sudo system_profiler SPNetworkDataType',
                        'description': 'Get detailed network information (requires password)',
                        'category': 'network_info'
                    },
                    {
                        'command': 'sudo launchctl unload /System/Library/LaunchDaemons/com.apple.mDNSResponder.plist',
                        'description': 'Unload mDNS responder service (requires password)',
                        'category': 'service_management'
                    },
                    {
                        'command': 'sudo launchctl load /System/Library/LaunchDaemons/com.apple.mDNSResponder.plist',
                        'description': 'Load mDNS responder service (requires password)',
                        'category': 'service_management'
                    }
                ],
                'troubleshooting_steps': [
                    '1. Check if your network cable is properly connected',
                    '2. Try restarting your router/modem',
                    '3. Check if other devices can connect to the internet',
                    '4. Try connecting to a different network',
                    '5. Reset network settings if needed',
                    '6. Contact your ISP if the issue persists'
                ]
            }
        else:  # Linux
            return {
                'diagnostic_commands': [
                    {
                        'command': 'ifconfig',
                        'description': 'View network configuration',
                        'category': 'network_config'
                    },
                    {
                        'command': 'ping -c 4 google.com',
                        'description': 'Test internet connectivity',
                        'category': 'connectivity'
                    },
                    {
                        'command': 'nslookup google.com',
                        'description': 'Test DNS resolution',
                        'category': 'dns'
                    },
                    {
                        'command': 'netstat -an',
                        'description': 'Check active network connections',
                        'category': 'connections'
                    },
                    {
                        'command': 'ip addr',
                        'description': 'View IP addresses',
                        'category': 'ip_config'
                    },
                    {
                        'command': 'ip route',
                        'description': 'View routing table',
                        'category': 'routing'
                    },
                    {
                        'command': 'systemctl status NetworkManager',
                        'description': 'Check NetworkManager status',
                        'category': 'network_manager'
                    }
                ],
                'troubleshooting_steps': [
                    '1. Check if your network cable is properly connected',
                    '2. Try restarting your router/modem',
                    '3. Check if other devices can connect to the internet',
                    '4. Try connecting to a different network',
                    '5. Restart network services if needed',
                    '6. Contact your ISP if the issue persists'
                ]
            }
    
    def run_basic_diagnostics(self):
        """Run basic network diagnostics"""
        try:
            results = {
                'connectivity': {},
                'dns': {},
                'interfaces': {}
            }
            
            # Test connectivity to common hosts
            hosts = ['google.com', 'cloudflare.com', '1.1.1.1']
            for host in hosts:
                try:
                    if self.os_type == 'windows':
                        result = subprocess.run(f'ping {host} -n 1', shell=True, capture_output=True, text=True, timeout=5)
                    else:
                        result = subprocess.run(f'ping -c 1 {host}', shell=True, capture_output=True, text=True, timeout=5)
                    
                    results['connectivity'][host] = {
                        'success': result.returncode == 0,
                        'output': result.stdout
                    }
                except Exception as e:
                    results['connectivity'][host] = {
                        'success': False,
                        'error': str(e)
                    }
            
            # Test DNS resolution
            domains = ['google.com', 'cloudflare.com']
            for domain in domains:
                try:
                    result = subprocess.run(f'nslookup {domain}', shell=True, capture_output=True, text=True, timeout=5)
                    results['dns'][domain] = {
                        'success': result.returncode == 0,
                        'output': result.stdout
                    }
                except Exception as e:
                    results['dns'][domain] = {
                        'success': False,
                        'error': str(e)
                    }
            
            # Get network interfaces
            try:
                if self.os_type == 'windows':
                    result = subprocess.run('ipconfig', shell=True, capture_output=True, text=True, timeout=10)
                else:
                    result = subprocess.run('ifconfig', shell=True, capture_output=True, text=True, timeout=10)
                
                results['interfaces'] = {
                    'success': result.returncode == 0,
                    'output': result.stdout
                }
            except Exception as e:
                results['interfaces'] = {
                    'success': False,
                    'error': str(e)
                }
            
            return results
        except Exception as e:
            logger.error(f"Error running network diagnostics: {str(e)}")
            return {'error': str(e)}
    
    def get_macos_network_info(self):
        """Get macOS-specific network information"""
        try:
            results = {}
            
            # Get WiFi information
            try:
                result = subprocess.run('networksetup -getinfo Wi-Fi', shell=True, capture_output=True, text=True, timeout=10)
                results['wifi_info'] = result.stdout if result.returncode == 0 else "Unable to get WiFi information"
            except Exception as e:
                results['wifi_info'] = f"Error getting WiFi info: {str(e)}"
            
            # Get network services
            try:
                result = subprocess.run('networksetup -listallnetworkservices', shell=True, capture_output=True, text=True, timeout=10)
                results['network_services'] = result.stdout if result.returncode == 0 else "Unable to get network services"
            except Exception as e:
                results['network_services'] = f"Error getting network services: {str(e)}"
            
            return results
        except Exception as e:
            logger.error(f"Error getting macOS network info: {str(e)}")
            return {'error': str(e)} 