import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Pingpal keeps its local files in these folders; make sure they exist on a fresh install.
for _d in ('data', 'uploads'):
    try:
        os.makedirs(_d, exist_ok=True)
    except OSError:
        pass

class Config:
    """Configuration settings for the IT Help Bot"""
    
    # Flask settings
    SECRET_KEY = os.environ.get('SECRET_KEY', 'your-secret-key-change-this-in-production')
    DEBUG = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    # Where email drafts open: default | gmail | yahoo | outlook_web | outlook_live
    EMAIL_PROVIDER = os.environ.get('EMAIL_PROVIDER', 'default').strip().lower()
    # Set at runtime from the person's profile (Account page), not from .env
    USER_CITY = ''
    USER_UNITS = 'metric'
    # Local-only by default. Never set HOST to 0.0.0.0 unless you understand the risk.
    HOST = os.environ.get('PINGPAL_HOST', '127.0.0.1')
    PORT = int(os.environ.get('PINGPAL_PORT', '5000'))
    
    # AI provider settings (Ollama-first; paid providers opt-in only)
    # 'auto' (default): Claude when an Anthropic key is present, otherwise local Ollama.
    _KEY_PRESENT = bool((os.environ.get('ANTHROPIC_API_KEY') or '').strip())
    AI_PROVIDER = os.environ.get('AI_PROVIDER', 'auto').strip().lower()
    if AI_PROVIDER == 'auto':
        AI_PROVIDER = 'anthropic' if _KEY_PRESENT else 'ollama'
    AI_MODEL = os.environ.get('AI_MODEL', 'llama3.2:1b')
    AI_FALLBACK_PROVIDER = os.environ.get('AI_FALLBACK_PROVIDER', 'ollama' if AI_PROVIDER == 'anthropic' else 'none').strip().lower()
    OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')
    AI_REQUEST_TIMEOUT = float(os.environ.get('AI_REQUEST_TIMEOUT', '90'))
    AI_TEMPERATURE = float(os.environ.get('AI_TEMPERATURE', '0.4'))
    AI_DEV_LOGGING = os.environ.get('AI_DEV_LOGGING', os.environ.get('OPENAI_DEV_LOGGING', 'True')).lower() == 'true'
    # Ollama runtime (low-memory defaults)
    OLLAMA_NUM_CTX = int(os.environ.get('OLLAMA_NUM_CTX', '2048'))
    OLLAMA_NUM_PREDICT = int(os.environ.get('OLLAMA_NUM_PREDICT', '400'))
    OLLAMA_KEEP_ALIVE = os.environ.get('OLLAMA_KEEP_ALIVE', '30m')
    MAX_OUTPUT_TOKENS = int(os.environ.get('MAX_OUTPUT_TOKENS', str(OLLAMA_NUM_PREDICT)))
    MAX_CONVERSATION_MESSAGES = int(os.environ.get('MAX_CONVERSATION_MESSAGES', '10'))
    MAX_INPUT_CHARACTERS = int(os.environ.get('MAX_INPUT_CHARACTERS', '7000'))
    FREE_DAILY_AI_MESSAGES = int(os.environ.get('FREE_DAILY_AI_MESSAGES', '50'))
    MONTHLY_CLOUD_BUDGET_CAD = float(os.environ.get('MONTHLY_CLOUD_BUDGET_CAD', '0'))
    ALLOW_PAID_PROVIDER = os.environ.get('ALLOW_PAID_PROVIDER', 'true' if _KEY_PRESENT else 'false').lower() == 'true'
    # Cloud judgment only when stuck — still requires ALLOW_PAID_PROVIDER=true
    CLOUD_ESCALATION_ENABLED = os.environ.get('CLOUD_ESCALATION_ENABLED', 'false').lower() == 'true'
    CLOUD_ESCALATION_PROVIDER = os.environ.get('CLOUD_ESCALATION_PROVIDER', 'openai').strip().lower()

    # Legacy OpenAI settings (optional cloud only — never required for local launch)
    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY')
    OPENAI_MODEL = os.environ.get('OPENAI_MODEL', AI_MODEL)
    OPENAI_MAX_TOKENS = MAX_OUTPUT_TOKENS
    OPENAI_TEMPERATURE = AI_TEMPERATURE
    OPENAI_TIMEOUT_SECONDS = AI_REQUEST_TIMEOUT

    ANTHROPIC_API_KEY = os.environ.get('ANTHROPIC_API_KEY')
    # claude-haiku-4-5: picked for reliable structured tool-calling at low cost.
    ANTHROPIC_MODEL = os.environ.get('ANTHROPIC_MODEL', 'claude-haiku-4-5-20251001')
    OPENAI_MAX_RETRIES = int(os.environ.get('OPENAI_MAX_RETRIES', '0'))
    OPENAI_HISTORY_LIMIT = MAX_CONVERSATION_MESSAGES
    OPENAI_DEV_LOGGING = AI_DEV_LOGGING
    
    # Database settings
    DATABASE_PATH = 'chat.db'
    
    # Security settings
    COMMAND_TIMEOUT = 30  # seconds
    MAX_COMMAND_OUTPUT = 10000  # characters
    
    # Quick tool optimizations
    QUICK_COMMAND_TIMEOUT = 10  # seconds for fast commands
    MEDIUM_COMMAND_TIMEOUT = 15  # seconds for medium commands
    SLOW_COMMAND_TIMEOUT = 30  # seconds for slow commands
    CACHE_TIMEOUT = 30  # seconds for command caching
    
    # WebSocket settings
    SOCKETIO_ASYNC_MODE = 'threading'
    
    # Logging settings
    LOG_LEVEL = 'INFO'
    LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    
    # Network test settings
    PING_TIMEOUT = 5  # seconds
    DNS_TIMEOUT = 3  # seconds
    
    # Chat settings
    MAX_MESSAGE_LENGTH = 1000
    SESSION_TIMEOUT = 3600  # 1 hour
    
    # Approved commands by OS
    # SAFETY NOTE (Stage 1 review): these whitelists used to rely on a
    # matching function that approved ANY command sharing a first word or
    # substring with an approved entry (e.g. "del ..." was approved because
    # a scoped "del /q /f /s %temp%\*" entry existed elsewhere). That match
    # logic has been fixed to exact/prefix-of-a-fully-specific-string only.
    # As a result, several entries that were only "safe" because arguments
    # never actually mattered have been removed outright: bare del/copy/move,
    # bare kill/killall/pkill (+ sudo variants), bare chmod/chown (+ sudo
    # variants), bare reg add/delete, net user/localgroup, generic sc/net/
    # systemctl start-stop-restart, sudo apt upgrade, sudo diskutil/launchctl/
    # networksetup catch-alls, softwareupdate install/download variants, and
    # bare find/cp/mv/rm. What remains is read-only inspection commands and
    # fully-specific, already-scoped fix commands (e.g. restarting the print
    # spooler by name, flushing DNS, clearing a named safe cache path).
    # Do not add a bare/generic root command back to any of these lists —
    # every entry must be a complete, non-extendable command string.
    WINDOWS_COMMANDS = [
        # Network commands (read-only)
        'ipconfig', 'ping', 'nslookup', 'netstat', 'tracert', 'arp -a',
        'getmac', 'netstat -an', 'ipconfig /flushdns',

        # System commands (read-only)
        'systeminfo', 'tasklist', 'dir', 'type', 'echo',
        'ver', 'hostname', 'whoami', 'whoami /all', 'pwd',

        # Hardware commands (read-only)
        'wmic printer list brief', 'wmic logicaldisk get size,freespace,caption',
        'wmic cpu get name', 'wmic memorychip get capacity', 'wmic bios get version',
        'wmic path win32_pnpentity get name,status',
        'wmic sounddev get name', 'wmic diskdrive get size',

        # Performance commands (read-only)
        'tasklist /v', 'wmic process get name,processid,workingsetsize',
        'wmic cpu get loadpercentage',

        # Security/status commands (read-only)
        'wmic qfe get hotfixid', 'gpresult /r',

        # File system commands (read-only)
        'dir C:\\ /s', 'tree', 'attrib',

        # Fix commands - Disk cleanup (safe, scoped to user temp only)
        'del /q /f /s %temp%\\*', 'rd /s /q %temp%', 'pingpal_clear_temp_files',
        'del /q /f /s %TMP%\\*', 'rd /s /q %TMP%',

        # Service status (read-only)
        'sc query', 'services.msc',

        # Fix commands - Service management (scoped to the print spooler only)
        'sc stop spooler', 'sc start spooler', 'sc restart spooler',
        'net stop spooler', 'net start spooler',

        # Registry (read-only)
        'reg query',

        # Event logs (read-only)
        'wevtutil qe system', 'wevtutil qe application',

        # Power management (read-only)
        'powercfg /list', 'powercfg /query',

        # Network diagnostics (read-only)
        'netsh wlan show profiles', 'netsh interface show interface',
        'netsh advfirewall show allprofiles'
    ]

    MACOS_COMMANDS = [
        # Network commands (read-only)
        'ifconfig', 'ping', 'nslookup', 'netstat', 'traceroute',
        'networksetup -listallnetworkservices', 'networksetup -getinfo',
        'scutil --dns', 'airport -I', 'netstat -an',

        # System commands (read-only)
        'system_profiler', 'ps', 'df', 'free', 'ls', 'cat', 'echo',
        'uname', 'hostname', 'whoami', 'pwd', 'sw_vers',

        # Software update commands (read-only listing only; installing is
        # a Tier-3 action and is never automated in Stage 1)
        'softwareupdate -l', 'softwareupdate --list',

        # Fix commands - Memory and cache clearing (specific, safe daemons only)
        'sudo dscacheutil -flushcache', 'dscacheutil -flushcache',
        'sudo killall -HUP mDNSResponder', 'killall -HUP mDNSResponder',

        # Fix commands - Cache clearing (safe user cache only)
        'rm -rf ~/Library/Caches/com.apple.Safari',
        'rm -rf ~/Library/Caches/com.apple.Safari/WebKit',
        'rm -rf ~/Library/Caches/Google',
        'rm -rf ~/Library/Caches/com.apple.Safari/WebKit 2>/dev/null; rm -rf ~/Library/Caches/com.apple.Safari 2>/dev/null; rm -rf ~/Library/Caches/Google 2>/dev/null; echo',
        'pingpal_clear_temp_files',

        # Fix commands - Network reset (specific interface toggle, safe/reversible)
        'sudo ifconfig en0 down', 'sudo ifconfig en0 up',
        'sudo networksetup -setairportpower en0 off',
        'sudo networksetup -setairportpower en0 on',

        # Hardware commands (read-only)
        'system_profiler SPHardwareDataType', 'system_profiler SPUSBDataType',
        'system_profiler SPAudioDataType', 'system_profiler SPDisplaysDataType',
        'ioreg', 'diskutil list', 'diskutil info',

        # Performance commands (read-only)
        'ps aux --sort=-%cpu | head -20', 'top -l 1', 'vm_stat',
        'iostat', 'netstat -i', 'lsof -i',

        # Security/status commands (read-only)
        'system_profiler SPSoftwareDataType',
        'sudo /usr/libexec/repair_packages --verify',
        'sudo /usr/libexec/repair_packages --verify --standard-pkgs',

        # File system commands (read-only)
        'ls -la', 'du -sh',

        # Service status (read-only)
        'launchctl list',

        # User management (read-only)
        'dscl . list /Users', 'id', 'groups',

        # System logs (read-only)
        'log show',

        # Power management (read-only)
        'pmset -g', 'pmset -g therm', 'pmset -g batt',

        # Printer commands (read-only)
        'lpstat -p', 'lpstat -a', 'lpstat -d',
        'system_profiler SPPrintersDataType',

        # Audio commands (read-only)
        'system_profiler SPAudioDevicesDataType',

        # Bluetooth commands (read-only)
        'system_profiler SPBluetoothDataType',

        # System integrity protection status (read-only)
        'csrutil status',

        # Gatekeeper status (read-only)
        'spctl --status',

        # Install history (read-only)
        'system_profiler SPInstallHistoryDataType'
    ]

    LINUX_COMMANDS = [
        # Network commands (read-only)
        'ifconfig', 'ping', 'nslookup', 'ps', 'df', 'free',
        'netstat', 'traceroute', 'ip addr',

        # System commands (read-only)
        'uname', 'uptime', 'who', 'w', 'top', 'ls', 'cat',
        'echo', 'ps aux', 'df -h', 'free -h',

        # Hardware commands (read-only)
        'lscpu', 'lsmem', 'lspci', 'lsusb', 'lshw',
        'cat /proc/cpuinfo', 'cat /proc/meminfo',

        # Performance commands (read-only)
        'ps aux --sort=-%cpu | head -20', 'top -n 1',
        'vmstat', 'iostat', 'netstat -i',

        # Security scans (read-only; these do not modify anything)
        'sudo clamscan --recursive', 'sudo chkrootkit', 'sudo rkhunter --check',

        # File system commands (read-only)
        'ls -la', 'du -sh',

        # Fix commands - Cache clearing (safe user cache only)
        'rm -rf ~/.cache/*', 'rm -rf ~/.cache/thumbnails', 'rm -rf ~/.cache/mozilla',
        'pingpal_clear_temp_files',

        # Service status (read-only)
        'systemctl status', 'systemctl list-units', 'service --status-all',

        # Fix commands - Network service restart (specific, safe/reversible)
        'sudo systemctl restart systemd-resolved', 'systemctl restart systemd-resolved',

        # User management (read-only)
        'id', 'groups', 'who',

        # System logs (read-only)
        'journalctl', 'dmesg',

        # Power management (read-only)
        'upower -i /org/freedesktop/UPower/devices/battery_BAT0',

        # Network diagnostics (read-only)
        'nmcli device status', 'nmcli connection show'
    ]

    # Command patterns that are always blocked (defense-in-depth; the
    # whitelist above is now the primary control since matching was tightened
    # to exact/specific-prefix only)
    BLOCKED_PATTERNS = [
        'rm -rf /', 'rm -rf /usr', 'rm -rf /etc', 'rm -rf /var', 'rm -rf ~',  # Destructive deletes
        'format', 'fdisk', 'dd if=', 'diskutil erasedisk', 'diskutil partitiondisk',
        'chmod 777', 'chown root',  # Dangerous permission changes
        'wget', 'curl http', 'nc -l', 'telnet', 'ssh',  # Network operations that could be exploited
        '> /dev/sd', '>> /dev/sd', '| bash', '| sh', ';', '&&', '||', '`', '$(',  # Chaining/injection
        'sudo rm -rf', 'shutdown', 'reboot', 'halt'
    ]
    # Note: Safe user-space operations like 'rm -rf ~/Library/Caches/*' are allowed 