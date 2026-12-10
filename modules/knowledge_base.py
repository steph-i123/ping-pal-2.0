"""
Knowledge Base for Common IT Issues
Contains 24 common issues with diagnostic and fix commands for each
"""
import logging
import re

logger = logging.getLogger(__name__)

class KnowledgeBase:
    """
    Knowledge base containing common IT issues, their causes, explanations,
    and appropriate diagnostic/fix commands for Windows, macOS, and Linux.
    """
    
    ISSUES = {
        # Performance & Startup Issues
        "computer is slow": {
            "category": "Performance & Startup",
            "causes": ["Too many startup apps", "Low RAM", "Old hardware", "Malware"],
            "simple_explanation": "Your computer is trying to do too many things at once.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "tasklist", "description": "Check running processes"},
                    {"command": "wmic startup get caption,command", "description": "List startup programs"},
                    {"command": "systeminfo | findstr /C:\"Total Physical Memory\"", "description": "Check RAM usage"}
                ],
                "darwin": [
                    {"command": "ps aux | head -20", "description": "Check running processes"},
                    {"command": "launchctl list | grep -v com.apple", "description": "List startup programs"},
                    {"command": "vm_stat", "description": "Check memory usage"}
                ],
                "linux": [
                    {"command": "ps aux --sort=-%mem | head -20", "description": "Check running processes"},
                    {"command": "systemctl list-unit-files --type=service --state=enabled", "description": "List startup services"},
                    {"command": "free -h", "description": "Check memory usage"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "taskkill /f /im [high-cpu-process].exe", "description": "Kill problematic process"},
                    {"command": "cleanmgr /d C:", "description": "Clean temporary files"},
                    {"command": "defrag C: /O", "description": "Optimize disk"}
                ],
                "darwin": [
                    {"command": "sudo purge", "description": "Free inactive memory"},
                    {"command": "killall [high-cpu-process]", "description": "Kill problematic process"},
                    {"command": "rm -rf ~/Library/Caches/com.apple.Safari", "description": "Clear Safari cache"}
                ],
                "linux": [
                    {"command": "sudo sync && sudo sysctl vm.drop_caches=3", "description": "Clear memory caches"},
                    {"command": "killall [high-cpu-process]", "description": "Kill problematic process"},
                    {"command": "sudo apt clean && sudo apt autoclean", "description": "Clean package cache"}
                ]
            }
        },
        
        "computer won't turn on": {
            "category": "Performance & Startup",
            "causes": ["Power cable issue", "Dead battery", "Faulty power supply"],
            "simple_explanation": "It's not getting power, like a phone with no battery.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "powercfg /batteryreport", "description": "Check battery status"},
                    {"command": "wmic path win32_battery get status", "description": "Get battery information"}
                ],
                "darwin": [
                    {"command": "pmset -g batt", "description": "Check battery status"},
                    {"command": "ioreg -rn AppleSmartBattery", "description": "Get battery information"}
                ],
                "linux": [
                    {"command": "upower -i /org/freedesktop/UPower/devices/battery_BAT0", "description": "Check battery status"},
                    {"command": "acpi -b", "description": "Get battery information"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "powercfg /hibernate off", "description": "Disable hibernation"},
                    {"command": "powercfg /devicequery wake_armed", "description": "Check wake settings"}
                ],
                "darwin": [
                    {"command": "sudo pmset -a hibernatemode 0", "description": "Disable hibernation"},
                    {"command": "sudo pmset -a sleep 0", "description": "Adjust sleep settings"}
                ],
                "linux": [
                    {"command": "sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target", "description": "Disable sleep modes"},
                    {"command": "sudo pm-powersave false", "description": "Disable power saving"}
                ]
            }
        },
        
        "freezing or crashing": {
            "category": "Performance & Startup",
            "causes": ["Software bugs", "Overheating", "Driver issues"],
            "simple_explanation": "The computer got overwhelmed and stopped responding.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic cpu get temperature", "description": "Check CPU temperature"},
                    {"command": "eventvwr", "description": "View system logs"},
                    {"command": "driverquery", "description": "List installed drivers"}
                ],
                "darwin": [
                    {"command": "sudo powermetrics --samplers smc -i 1000 -n 1", "description": "Check system temperature"},
                    {"command": "log show --predicate 'eventType == logEvent' --last 1h", "description": "View recent system logs"},
                    {"command": "system_profiler SPSoftwareDataType", "description": "Check system information"}
                ],
                "linux": [
                    {"command": "sensors", "description": "Check system temperature"},
                    {"command": "journalctl -p err -b", "description": "View error logs"},
                    {"command": "dmesg | tail -50", "description": "View kernel messages"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "sfc /scannow", "description": "Scan and fix system files"},
                    {"command": "DISM /Online /Cleanup-Image /RestoreHealth", "description": "Repair Windows image"},
                    {"command": "chkdsk C: /f", "description": "Check and fix disk errors"}
                ],
                "darwin": [
                    {"command": "sudo fsck -fy", "description": "Check and repair filesystem"},
                    {"command": "sudo update_dyld_shared_cache", "description": "Rebuild shared library cache"},
                    {"command": "sudo killall -HUP WindowServer", "description": "Restart window server"}
                ],
                "linux": [
                    {"command": "sudo fsck -y /dev/sda1", "description": "Check and repair filesystem"},
                    {"command": "sudo apt update && sudo apt upgrade", "description": "Update system packages"},
                    {"command": "sudo systemctl restart systemd-logind", "description": "Restart login service"}
                ]
            }
        },
        
        # Internet & Network Problems
        "no internet connection": {
            "category": "Internet & Network",
            "causes": ["Router issues", "Wi-Fi disabled", "ISP outage"],
            "simple_explanation": "Your computer can't reach the internet, like a phone with no signal.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ipconfig", "description": "Check network configuration"},
                    {"command": "ping google.com -n 4", "description": "Test internet connectivity"},
                    {"command": "netsh wlan show profiles", "description": "List Wi-Fi profiles"}
                ],
                "darwin": [
                    {"command": "ifconfig", "description": "Check network configuration"},
                    {"command": "ping -c 4 google.com", "description": "Test internet connectivity"},
                    {"command": "networksetup -listallnetworkservices", "description": "List network services"}
                ],
                "linux": [
                    {"command": "ip addr show", "description": "Check network configuration"},
                    {"command": "ping -c 4 google.com", "description": "Test internet connectivity"},
                    {"command": "nmcli device status", "description": "List network devices"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "netsh winsock reset", "description": "Reset network stack"},
                    {"command": "ipconfig /release && ipconfig /renew", "description": "Renew IP address"}
                ],
                "darwin": [
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"},
                    {"command": "sudo ifconfig en0 down && sudo ifconfig en0 up", "description": "Reset network interface"},
                    {"command": "sudo networksetup -setairportpower en0 off && sudo networksetup -setairportpower en0 on", "description": "Reset Wi-Fi"}
                ],
                "linux": [
                    {"command": "sudo systemctl restart NetworkManager", "description": "Restart network manager"},
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "sudo ifdown [interface] && sudo ifup [interface]", "description": "Reset network interface"}
                ]
            }
        },
        
        "wifi connected but no internet": {
            "category": "Internet & Network",
            "causes": ["Router or modem problem"],
            "simple_explanation": "You're connected to the Wi-Fi box, but the box itself isn't online.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ipconfig /all", "description": "Check full network configuration"},
                    {"command": "ping 8.8.8.8 -n 4", "description": "Test connectivity to Google DNS"},
                    {"command": "nslookup google.com", "description": "Test DNS resolution"}
                ],
                "darwin": [
                    {"command": "ifconfig en0", "description": "Check Wi-Fi interface"},
                    {"command": "ping -c 4 8.8.8.8", "description": "Test connectivity to Google DNS"},
                    {"command": "nslookup google.com", "description": "Test DNS resolution"}
                ],
                "linux": [
                    {"command": "ip addr show wlan0", "description": "Check Wi-Fi interface"},
                    {"command": "ping -c 4 8.8.8.8", "description": "Test connectivity to Google DNS"},
                    {"command": "nslookup google.com", "description": "Test DNS resolution"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "netsh interface ip set dns \"Wi-Fi\" static 8.8.8.8", "description": "Set Google DNS"},
                    {"command": "netsh wlan disconnect && netsh wlan connect name=\"[SSID]\"", "description": "Reconnect to Wi-Fi"}
                ],
                "darwin": [
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"},
                    {"command": "sudo networksetup -setdnsservers Wi-Fi 8.8.8.8 8.8.4.4", "description": "Set Google DNS"},
                    {"command": "sudo networksetup -setairportpower en0 off && sudo networksetup -setairportpower en0 on", "description": "Reset Wi-Fi"}
                ],
                "linux": [
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "sudo nmcli connection modify [connection-name] ipv4.dns \"8.8.8.8 8.8.4.4\"", "description": "Set Google DNS"},
                    {"command": "sudo nmcli radio wifi off && sudo nmcli radio wifi on", "description": "Reset Wi-Fi"}
                ]
            }
        },
        
        "vpn not connecting": {
            "category": "Internet & Network",
            "causes": ["Wrong credentials", "Expired password", "Network conflict"],
            "simple_explanation": "Your secure work connection can't be established.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ipconfig", "description": "Check current network configuration"},
                    {"command": "route print", "description": "View routing table"},
                    {"command": "netsh interface show interface", "description": "List network interfaces"}
                ],
                "darwin": [
                    {"command": "ifconfig", "description": "Check current network configuration"},
                    {"command": "netstat -rn", "description": "View routing table"},
                    {"command": "scutil --nc list", "description": "List VPN connections"}
                ],
                "linux": [
                    {"command": "ip addr show", "description": "Check current network configuration"},
                    {"command": "ip route show", "description": "View routing table"},
                    {"command": "nmcli connection show", "description": "List network connections"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "netsh winsock reset", "description": "Reset network stack"},
                    {"command": "netsh interface ip reset", "description": "Reset IP configuration"}
                ],
                "darwin": [
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"},
                    {"command": "sudo killall -HUP configd", "description": "Restart network configuration daemon"},
                    {"command": "scutil --nc stop \"[VPN-Name]\" && scutil --nc start \"[VPN-Name]\"", "description": "Restart VPN connection"}
                ],
                "linux": [
                    {"command": "sudo systemctl restart NetworkManager", "description": "Restart network manager"},
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "sudo nmcli connection down [VPN-Name] && sudo nmcli connection up [VPN-Name]", "description": "Restart VPN connection"}
                ]
            }
        },
        
        # Login & Account Issues
        "forgot password": {
            "category": "Login & Account",
            "causes": ["Too many wrong attempts"],
            "simple_explanation": "The system locked the account for security.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "net user", "description": "List user accounts"},
                    {"command": "net accounts", "description": "Check account policies"}
                ],
                "darwin": [
                    {"command": "dscl . -list /Users", "description": "List user accounts"},
                    {"command": "pwpolicy -u [username] -getaccountpolicies", "description": "Check password policies"}
                ],
                "linux": [
                    {"command": "cat /etc/passwd | cut -d: -f1", "description": "List user accounts"},
                    {"command": "chage -l [username]", "description": "Check password expiration"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "net user [username] *", "description": "Reset password (requires admin)"},
                    {"command": "net user [username] /active:yes", "description": "Activate account"}
                ],
                "darwin": [
                    {"command": "sudo passwd [username]", "description": "Reset password (requires admin)"},
                    {"command": "sudo pwpolicy -u [username] -setpolicy \"isDisabled=0\"", "description": "Enable account"}
                ],
                "linux": [
                    {"command": "sudo passwd [username]", "description": "Reset password (requires admin)"},
                    {"command": "sudo usermod -U [username]", "description": "Unlock account"}
                ]
            }
        },
        
        "can't log into email": {
            "category": "Login & Account",
            "causes": ["Password changes", "MFA issues"],
            "simple_explanation": "Your email security needs to be re-verified.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ping outlook.office.com -n 2", "description": "Test Outlook connectivity"},
                    {"command": "ping imap.gmail.com -n 2", "description": "Test Gmail connectivity"}
                ],
                "darwin": [
                    {"command": "ping -c 2 outlook.office.com", "description": "Test Outlook connectivity"},
                    {"command": "ping -c 2 imap.gmail.com", "description": "Test Gmail connectivity"}
                ],
                "linux": [
                    {"command": "ping -c 2 outlook.office.com", "description": "Test Outlook connectivity"},
                    {"command": "ping -c 2 imap.gmail.com", "description": "Test Gmail connectivity"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "netsh winsock reset", "description": "Reset network stack"}
                ],
                "darwin": [
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"},
                    {"command": "killall Mail", "description": "Restart Mail app"}
                ],
                "linux": [
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "killall thunderbird", "description": "Restart Thunderbird"}
                ]
            }
        },
        
        # Email Problems
        "not receiving emails": {
            "category": "Email",
            "causes": ["Full mailbox", "Spam filtering", "Sync issues"],
            "simple_explanation": "Your mailbox is full or filtering messages.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ping imap.gmail.com -n 2", "description": "Test email server connectivity"},
                    {"command": "ping pop.gmail.com -n 2", "description": "Test POP server connectivity"}
                ],
                "darwin": [
                    {"command": "ping -c 2 imap.gmail.com", "description": "Test email server connectivity"},
                    {"command": "defaults read com.apple.mail", "description": "Check Mail app settings"}
                ],
                "linux": [
                    {"command": "ping -c 2 imap.gmail.com", "description": "Test email server connectivity"},
                    {"command": "thunderbird --version", "description": "Check Thunderbird version"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "taskkill /f /im Outlook.exe && start Outlook", "description": "Restart Outlook"}
                ],
                "darwin": [
                    {"command": "killall Mail", "description": "Restart Mail app"},
                    {"command": "rm -rf ~/Library/Mail/V*/MailData/Envelope\\ Index", "description": "Rebuild Mail index"}
                ],
                "linux": [
                    {"command": "killall thunderbird", "description": "Restart Thunderbird"},
                    {"command": "rm -rf ~/.thunderbird/*/Mail/pop.gmail.com/msgFilterRules.dat", "description": "Reset email filters"}
                ]
            }
        },
        
        "emails stuck in outbox": {
            "category": "Email",
            "causes": ["No internet", "Corrupted email profile"],
            "simple_explanation": "The email is waiting for a connection to send.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ping smtp.gmail.com -n 2", "description": "Test SMTP server connectivity"},
                    {"command": "netstat -an | findstr :587", "description": "Check SMTP port"}
                ],
                "darwin": [
                    {"command": "ping -c 2 smtp.gmail.com", "description": "Test SMTP server connectivity"},
                    {"command": "netstat -an | grep :587", "description": "Check SMTP port"}
                ],
                "linux": [
                    {"command": "ping -c 2 smtp.gmail.com", "description": "Test SMTP server connectivity"},
                    {"command": "netstat -an | grep :587", "description": "Check SMTP port"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "taskkill /f /im Outlook.exe && start Outlook", "description": "Restart Outlook"},
                    {"command": "netsh winsock reset", "description": "Reset network stack"}
                ],
                "darwin": [
                    {"command": "killall Mail", "description": "Restart Mail app"},
                    {"command": "rm -rf ~/Library/Mail/V*/MailData/Envelope\\ Index", "description": "Rebuild Mail index"},
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"}
                ],
                "linux": [
                    {"command": "killall thunderbird", "description": "Restart Thunderbird"},
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "rm -rf ~/.thunderbird/*/Mail/pop.gmail.com/msgFilterRules.dat", "description": "Reset email filters"}
                ]
            }
        },
        
        # Printer Issues
        "printer not printing": {
            "category": "Printer",
            "causes": ["Offline printer", "Wrong default printer"],
            "simple_explanation": "The computer and printer aren't talking.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic printer list status", "description": "List printer status"},
                    {"command": "wmic printer get name,default", "description": "Check default printer"},
                    {"command": "sc query spooler", "description": "Check print spooler service"}
                ],
                "darwin": [
                    {"command": "lpstat -p", "description": "List printer status"},
                    {"command": "lpstat -d", "description": "Check default printer"},
                    {"command": "lpstat -t", "description": "Check print system status"}
                ],
                "linux": [
                    {"command": "lpstat -p", "description": "List printer status"},
                    {"command": "lpstat -d", "description": "Check default printer"},
                    {"command": "systemctl status cups", "description": "Check CUPS service"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "sc stop spooler", "description": "Stop print spooler"},
                    {"command": "sc start spooler", "description": "Start print spooler"},
                    {"command": "net stop spooler && net start spooler", "description": "Restart print spooler"}
                ],
                "darwin": [
                    {"command": "sudo killall -HUP cupsd", "description": "Restart print service"},
                    {"command": "cupsenable [printer-name]", "description": "Enable printer"},
                    {"command": "lpadmin -p [printer-name] -o printer-is-shared=false", "description": "Configure printer"}
                ],
                "linux": [
                    {"command": "sudo systemctl restart cups", "description": "Restart CUPS service"},
                    {"command": "cupsenable [printer-name]", "description": "Enable printer"},
                    {"command": "lpadmin -p [printer-name] -o printer-is-shared=false", "description": "Configure printer"}
                ]
            }
        },
        
        "paper jams": {
            "category": "Printer",
            "causes": ["Physical issue"],
            "simple_explanation": "The printer is physically stuck or out of ink.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic printer get name,status", "description": "Check printer status"},
                    {"command": "wmic printer get name,printerstatus", "description": "Get detailed printer status"}
                ],
                "darwin": [
                    {"command": "lpstat -p -l", "description": "Check printer status and location"},
                    {"command": "lpstat -o", "description": "Check print queue"}
                ],
                "linux": [
                    {"command": "lpstat -p -l", "description": "Check printer status and location"},
                    {"command": "lpstat -o", "description": "Check print queue"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "sc stop spooler", "description": "Stop print spooler to clear queue"},
                    {"command": "sc start spooler", "description": "Restart print spooler"},
                    {"command": "net stop spooler && del /q /f /s %systemroot%\\System32\\spool\\PRINTERS\\* && net start spooler", "description": "Clear print queue"}
                ],
                "darwin": [
                    {"command": "cancel -a", "description": "Cancel all print jobs"},
                    {"command": "sudo killall -HUP cupsd", "description": "Restart print service"},
                    {"command": "lpstat -o | awk '{print $1}' | xargs cancel", "description": "Cancel all queued jobs"}
                ],
                "linux": [
                    {"command": "cancel -a", "description": "Cancel all print jobs"},
                    {"command": "sudo systemctl restart cups", "description": "Restart CUPS service"},
                    {"command": "lpstat -o | awk '{print $1}' | xargs cancel", "description": "Cancel all queued jobs"}
                ]
            }
        },
        
        # Software & Application Problems
        "application won't open": {
            "category": "Software & Application",
            "causes": ["Corrupt install", "Missing updates"],
            "simple_explanation": "The program is broken and needs repair.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "tasklist | findstr [app-name]", "description": "Check if app is running"},
                    {"command": "wmic product get name,version", "description": "List installed programs"},
                    {"command": "sfc /scannow", "description": "Check system files"}
                ],
                "darwin": [
                    {"command": "ps aux | grep [app-name]", "description": "Check if app is running"},
                    {"command": "mdfind \"kMDItemKind == 'Application'\" | grep [app-name]", "description": "Find application"},
                    {"command": "system_profiler SPApplicationsDataType", "description": "List installed applications"}
                ],
                "linux": [
                    {"command": "ps aux | grep [app-name]", "description": "Check if app is running"},
                    {"command": "dpkg -l | grep [app-name]", "description": "Check if app is installed"},
                    {"command": "which [app-name]", "description": "Find application location"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "taskkill /f /im [app-name].exe", "description": "Force quit application"},
                    {"command": "sfc /scannow", "description": "Repair system files"},
                    {"command": "DISM /Online /Cleanup-Image /RestoreHealth", "description": "Repair Windows image"}
                ],
                "darwin": [
                    {"command": "killall [app-name]", "description": "Force quit application"},
                    {"command": "rm -rf ~/Library/Preferences/[app-bundle-id]", "description": "Reset app preferences"},
                    {"command": "rm -rf ~/Library/Caches/[app-bundle-id]", "description": "Clear app cache"}
                ],
                "linux": [
                    {"command": "killall [app-name]", "description": "Force quit application"},
                    {"command": "sudo apt update && sudo apt install --reinstall [app-name]", "description": "Reinstall application"},
                    {"command": "rm -rf ~/.config/[app-name]", "description": "Reset app configuration"}
                ]
            }
        },
        
        "software crashing": {
            "category": "Software & Application",
            "causes": ["Compatibility issues", "Outdated version"],
            "simple_explanation": "The program isn't working well with your system.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "eventvwr", "description": "View application error logs"},
                    {"command": "wmic product get name,version", "description": "Check software versions"},
                    {"command": "dxdiag", "description": "Check DirectX and drivers"}
                ],
                "darwin": [
                    {"command": "log show --predicate 'process == \"[app-name]\"' --last 1h", "description": "View app crash logs"},
                    {"command": "system_profiler SPApplicationsDataType | grep -A 5 [app-name]", "description": "Check app version"},
                    {"command": "system_profiler SPSoftwareDataType", "description": "Check system version"}
                ],
                "linux": [
                    {"command": "journalctl -u [app-name] -n 50", "description": "View app logs"},
                    {"command": "dpkg -l | grep [app-name]", "description": "Check app version"},
                    {"command": "uname -a", "description": "Check system version"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "taskkill /f /im [app-name].exe", "description": "Force quit crashing app"},
                    {"command": "sfc /scannow", "description": "Repair system files"},
                    {"command": "chkdsk C: /f", "description": "Check disk for errors"}
                ],
                "darwin": [
                    {"command": "killall [app-name]", "description": "Force quit crashing app"},
                    {"command": "rm -rf ~/Library/Preferences/[app-bundle-id]", "description": "Reset app preferences"},
                    {"command": "rm -rf ~/Library/Saved\\ Application\\ State/[app-bundle-id]", "description": "Clear saved state"}
                ],
                "linux": [
                    {"command": "killall [app-name]", "description": "Force quit crashing app"},
                    {"command": "sudo apt update && sudo apt upgrade [app-name]", "description": "Update application"},
                    {"command": "rm -rf ~/.config/[app-name]", "description": "Reset app configuration"}
                ]
            }
        },
        
        "can't install software": {
            "category": "Software & Application",
            "causes": ["No admin rights"],
            "simple_explanation": "You need permission to install this.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "net user", "description": "Check current user"},
                    {"command": "net localgroup administrators", "description": "List administrators"},
                    {"command": "whoami /priv", "description": "Check user privileges"}
                ],
                "darwin": [
                    {"command": "whoami", "description": "Check current user"},
                    {"command": "dscl . -read /Groups/admin GroupMembership", "description": "Check admin group"},
                    {"command": "sudo -v", "description": "Test sudo access"}
                ],
                "linux": [
                    {"command": "whoami", "description": "Check current user"},
                    {"command": "groups", "description": "Check user groups"},
                    {"command": "sudo -v", "description": "Test sudo access"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "runas /user:Administrator [installer.exe]", "description": "Run installer as admin"},
                    {"command": "powershell -Command \"Start-Process [installer.exe] -Verb RunAs\"", "description": "Run installer with elevated privileges"}
                ],
                "darwin": [
                    {"command": "sudo installer -pkg [package.pkg] -target /", "description": "Install package with sudo"},
                    {"command": "sudo [installer-command]", "description": "Run installer with sudo"}
                ],
                "linux": [
                    {"command": "sudo apt install [package-name]", "description": "Install package with sudo"},
                    {"command": "sudo dpkg -i [package.deb]", "description": "Install .deb package with sudo"}
                ]
            }
        },
        
        # Hardware Issues
        "keyboard or mouse not working": {
            "category": "Hardware",
            "causes": ["Dead batteries", "Driver issues"],
            "simple_explanation": "The computer isn't detecting the device.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic path win32_usbcontrollerdevice get dependent", "description": "List USB devices"},
                    {"command": "devmgmt.msc", "description": "Open device manager"},
                    {"command": "driverquery", "description": "List installed drivers"}
                ],
                "darwin": [
                    {"command": "system_profiler SPUSBDataType", "description": "List USB devices"},
                    {"command": "ioreg -p IOUSB", "description": "Check USB devices"},
                    {"command": "system_profiler SPUSBDataType | grep -A 10 Keyboard", "description": "Check keyboard"}
                ],
                "linux": [
                    {"command": "lsusb", "description": "List USB devices"},
                    {"command": "xinput list", "description": "List input devices"},
                    {"command": "dmesg | grep -i usb", "description": "Check USB messages"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "pnputil /scan-devices", "description": "Scan for new devices"},
                    {"command": "devcon rescan", "description": "Rescan devices"},
                    {"command": "pnputil /add-driver [driver.inf] /install", "description": "Reinstall driver"}
                ],
                "darwin": [
                    {"command": "sudo killall -HUP coreaudiod", "description": "Restart audio/hid daemon"},
                    {"command": "sudo kextunload /System/Library/Extensions/AppleUSBTopCase.kext && sudo kextload /System/Library/Extensions/AppleUSBTopCase.kext", "description": "Reload USB kext"}
                ],
                "linux": [
                    {"command": "sudo modprobe -r usbhid && sudo modprobe usbhid", "description": "Reload USB HID driver"},
                    {"command": "sudo udevadm trigger", "description": "Trigger device events"},
                    {"command": "xinput --enable [device-id]", "description": "Enable input device"}
                ]
            }
        },
        
        "monitor says no signal": {
            "category": "Hardware",
            "causes": ["Loose cable", "Wrong input"],
            "simple_explanation": "The screen isn't getting a picture from the computer.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic path win32_videocontroller get name", "description": "Check graphics card"},
                    {"command": "dxdiag", "description": "Check display information"},
                    {"command": "wmic desktopmonitor get status", "description": "Check monitor status"}
                ],
                "darwin": [
                    {"command": "system_profiler SPDisplaysDataType", "description": "Check display information"},
                    {"command": "ioreg -lw0 | grep -i display", "description": "Check display devices"},
                    {"command": "displayplacer list", "description": "List displays"}
                ],
                "linux": [
                    {"command": "xrandr", "description": "List displays"},
                    {"command": "lspci | grep -i vga", "description": "Check graphics card"},
                    {"command": "xrandr --listmonitors", "description": "List monitors"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "devcon rescan", "description": "Rescan display devices"},
                    {"command": "pnputil /scan-devices", "description": "Scan for new devices"},
                    {"command": "display", "description": "Open display settings"}
                ],
                "darwin": [
                    {"command": "sudo killall -HUP WindowServer", "description": "Restart window server"},
                    {"command": "sudo pmset displaysleep 0", "description": "Disable display sleep"},
                    {"command": "defaults write com.apple.windowserver DisplayResolutionEnabled -bool true", "description": "Enable display resolution"}
                ],
                "linux": [
                    {"command": "xrandr --output [display] --auto", "description": "Enable display"},
                    {"command": "xrandr --output [display] --mode [resolution]", "description": "Set display resolution"},
                    {"command": "sudo systemctl restart display-manager", "description": "Restart display manager"}
                ]
            }
        },
        
        "overheating": {
            "category": "Hardware",
            "causes": ["Dust buildup", "Heavy workload"],
            "simple_explanation": "The computer is too hot and trying to cool itself.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic cpu get temperature", "description": "Check CPU temperature"},
                    {"command": "wmic /namespace:\\\\root\\wmi PATH MSAcpi_ThermalZoneTemperature get CurrentTemperature", "description": "Get thermal zone temperature"},
                    {"command": "tasklist /fi \"memusage gt 500000\"", "description": "Check high memory processes"}
                ],
                "darwin": [
                    {"command": "sudo powermetrics --samplers smc -i 1000 -n 1", "description": "Check system temperature"},
                    {"command": "sysctl -n machdep.xcpm.cpu_thermal_level", "description": "Check CPU thermal level"},
                    {"command": "top -l 1 -n 10", "description": "Check top processes"}
                ],
                "linux": [
                    {"command": "sensors", "description": "Check system temperature"},
                    {"command": "cat /sys/class/thermal/thermal_zone*/temp", "description": "Check thermal zones"},
                    {"command": "top -b -n 1 | head -20", "description": "Check top processes"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "taskkill /f /im [high-cpu-process].exe", "description": "Kill high CPU process"},
                    {"command": "powercfg /hibernate off", "description": "Disable hibernation"},
                    {"command": "powercfg /setactive SCHEME_MIN", "description": "Set power saver mode"}
                ],
                "darwin": [
                    {"command": "sudo purge", "description": "Free memory"},
                    {"command": "killall [high-cpu-process]", "description": "Kill high CPU process"},
                    {"command": "sudo pmset -a lowpowermode 1", "description": "Enable low power mode"}
                ],
                "linux": [
                    {"command": "sudo sync && sudo sysctl vm.drop_caches=3", "description": "Clear memory caches"},
                    {"command": "killall [high-cpu-process]", "description": "Kill high CPU process"},
                    {"command": "sudo cpupower frequency-set -g powersave", "description": "Set CPU to power save mode"}
                ]
            }
        },
        
        # Security Issues
        "virus or pop-ups": {
            "category": "Security",
            "causes": ["Malicious websites", "Downloads"],
            "simple_explanation": "Something harmful got into the computer.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "tasklist", "description": "Check running processes"},
                    {"command": "wmic startup get caption,command", "description": "Check startup programs"},
                    {"command": "msconfig", "description": "Open system configuration"}
                ],
                "darwin": [
                    {"command": "ps aux | grep -i [suspicious]", "description": "Check for suspicious processes"},
                    {"command": "launchctl list | grep -v com.apple", "description": "Check non-Apple startup items"},
                    {"command": "mdfind \"kMDItemKind == 'Application'\" | grep -i [suspicious]", "description": "Find suspicious apps"}
                ],
                "linux": [
                    {"command": "ps aux | grep -i [suspicious]", "description": "Check for suspicious processes"},
                    {"command": "systemctl list-unit-files --type=service --state=enabled | grep -v systemd", "description": "Check enabled services"},
                    {"command": "dpkg -l | grep -i [suspicious]", "description": "Check installed packages"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "taskkill /f /im [malware-process].exe", "description": "Kill malware process"},
                    {"command": "msconfig", "description": "Disable suspicious startup items"},
                    {"command": "sfc /scannow", "description": "Scan system files"},
                    {"command": "DISM /Online /Cleanup-Image /RestoreHealth", "description": "Repair Windows image"}
                ],
                "darwin": [
                    {"command": "killall [malware-process]", "description": "Kill malware process"},
                    {"command": "launchctl unload ~/Library/LaunchAgents/[malware].plist", "description": "Remove malware from startup"},
                    {"command": "rm -rf ~/Library/LaunchAgents/[malware].plist", "description": "Delete malware plist"},
                    {"command": "sudo /usr/libexec/periodic/daily", "description": "Run system maintenance"}
                ],
                "linux": [
                    {"command": "killall [malware-process]", "description": "Kill malware process"},
                    {"command": "sudo systemctl disable [malware-service]", "description": "Disable malware service"},
                    {"command": "sudo apt remove [malware-package]", "description": "Remove malware package"},
                    {"command": "sudo apt update && sudo apt upgrade", "description": "Update system"}
                ]
            }
        },
        
        "phishing emails": {
            "category": "Security",
            "causes": ["Fake emails"],
            "simple_explanation": "Fake emails pretending to be real to steal information.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "nslookup [suspicious-domain]", "description": "Check suspicious domain"}
                ],
                "darwin": [
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"},
                    {"command": "nslookup [suspicious-domain]", "description": "Check suspicious domain"}
                ],
                "linux": [
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "nslookup [suspicious-domain]", "description": "Check suspicious domain"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "netsh winsock reset", "description": "Reset network stack"},
                    {"command": "taskkill /f /im Outlook.exe && start Outlook", "description": "Restart Outlook"}
                ],
                "darwin": [
                    {"command": "killall Mail", "description": "Restart Mail app"},
                    {"command": "rm -rf ~/Library/Mail/V*/MailData/Envelope\\ Index", "description": "Rebuild Mail index"},
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"}
                ],
                "linux": [
                    {"command": "killall thunderbird", "description": "Restart Thunderbird"},
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"},
                    {"command": "rm -rf ~/.thunderbird/*/Mail/pop.gmail.com/msgFilterRules.dat", "description": "Reset email filters"}
                ]
            }
        },
        
        # File & Storage Problems
        "files missing": {
            "category": "File & Storage",
            "causes": ["Deleted", "Moved", "Sync issues"],
            "simple_explanation": "The file may have been moved or removed.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "dir /s /b C:\\Users\\[username]\\[filename]", "description": "Search for file"},
                    {"command": "dir /s /b C:\\[filename]", "description": "Search entire drive"},
                    {"command": "wmic logicaldisk get size,freespace,caption", "description": "Check disk space"}
                ],
                "darwin": [
                    {"command": "find ~ -name [filename] -type f 2>/dev/null", "description": "Search for file"},
                    {"command": "mdfind [filename]", "description": "Search using Spotlight"},
                    {"command": "df -h", "description": "Check disk space"}
                ],
                "linux": [
                    {"command": "find ~ -name [filename] -type f 2>/dev/null", "description": "Search for file"},
                    {"command": "locate [filename]", "description": "Search using locate database"},
                    {"command": "df -h", "description": "Check disk space"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "dir /s /b C:\\$Recycle.Bin\\[filename]", "description": "Check recycle bin"},
                    {"command": "chkdsk C: /f", "description": "Check disk for errors"},
                    {"command": "sfc /scannow", "description": "Scan system files"}
                ],
                "darwin": [
                    {"command": "ls -la ~/.Trash/", "description": "Check trash"},
                    {"command": "sudo fsck -fy", "description": "Check filesystem"},
                    {"command": "mdfind [filename]", "description": "Search for file"}
                ],
                "linux": [
                    {"command": "ls -la ~/.local/share/Trash/files/", "description": "Check trash"},
                    {"command": "sudo fsck -y /dev/sda1", "description": "Check filesystem"},
                    {"command": "locate [filename]", "description": "Search for file"}
                ]
            }
        },
        
        "disk full": {
            "category": "File & Storage",
            "causes": ["Too many files", "No cleanup"],
            "simple_explanation": "There's no more space left, like a full closet.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic logicaldisk get size,freespace,caption", "description": "Check disk space"},
                    {"command": "dir C:\\ /s /-c | find \"bytes\"", "description": "Check directory sizes"},
                    {"command": "forfiles /p C:\\Windows\\Temp /s /m *.* /d -7 /c \"cmd /c del @path\"", "description": "List old temp files"}
                ],
                "darwin": [
                    {"command": "df -h", "description": "Check disk space"},
                    {"command": "du -sh ~/* | sort -hr | head -10", "description": "Find largest directories"},
                    {"command": "find ~/Library/Caches -type f -mtime +30", "description": "Find old cache files"}
                ],
                "linux": [
                    {"command": "df -h", "description": "Check disk space"},
                    {"command": "du -sh /* 2>/dev/null | sort -hr | head -10", "description": "Find largest directories"},
                    {"command": "find /tmp -type f -mtime +7", "description": "Find old temp files"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "cleanmgr /d C:", "description": "Run disk cleanup"},
                    {"command": "forfiles /p C:\\Windows\\Temp /s /m *.* /d -7 /c \"cmd /c del @path\"", "description": "Delete old temp files"},
                    {"command": "del /q /f /s %temp%\\*", "description": "Clear temp folder"}
                ],
                "darwin": [
                    {"command": "rm -rf ~/Library/Caches/com.apple.Safari", "description": "Clear Safari cache"},
                    {"command": "rm -rf ~/Library/Caches/Google", "description": "Clear Google cache"},
                    {"command": "sudo purge", "description": "Free memory"},
                    {"command": "sudo /usr/libexec/periodic/daily", "description": "Run system maintenance"}
                ],
                "linux": [
                    {"command": "sudo apt clean && sudo apt autoclean", "description": "Clean package cache"},
                    {"command": "sudo rm -rf /tmp/*", "description": "Clear temp files"},
                    {"command": "sudo sync && sudo sysctl vm.drop_caches=3", "description": "Clear memory caches"},
                    {"command": "journalctl --vacuum-time=7d", "description": "Clean old logs"}
                ]
            }
        },
        
        # Work-From-Home Issues
        "webcam or microphone not working": {
            "category": "Work-From-Home",
            "causes": ["Permissions disabled", "Wrong device selected"],
            "simple_explanation": "The app doesn't have permission to use it.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "wmic path win32_pnpentity where \"name like '%camera%' or name like '%webcam%'\" get name,status", "description": "Check camera devices"},
                    {"command": "wmic path win32_sounddevice get name,status", "description": "Check audio devices"},
                    {"command": "devmgmt.msc", "description": "Open device manager"}
                ],
                "darwin": [
                    {"command": "system_profiler SPCameraDataType", "description": "Check camera devices"},
                    {"command": "system_profiler SPAudioDataType", "description": "Check audio devices"},
                    {"command": "ioreg -p IOUSB | grep -i camera", "description": "Check USB cameras"}
                ],
                "linux": [
                    {"command": "lsusb | grep -i camera", "description": "Check camera devices"},
                    {"command": "arecord -l", "description": "List audio devices"},
                    {"command": "v4l2-ctl --list-devices", "description": "List video devices"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "pnputil /scan-devices", "description": "Rescan devices"},
                    {"command": "devcon rescan", "description": "Rescan all devices"},
                    {"command": "settings", "description": "Open Windows settings for privacy"}
                ],
                "darwin": [
                    {"command": "sudo killall VDCAssistant", "description": "Restart camera daemon"},
                    {"command": "sudo killall coreaudiod", "description": "Restart audio daemon"},
                    {"command": "tccutil reset Camera", "description": "Reset camera permissions"},
                    {"command": "tccutil reset Microphone", "description": "Reset microphone permissions"}
                ],
                "linux": [
                    {"command": "sudo modprobe -r uvcvideo && sudo modprobe uvcvideo", "description": "Reload camera driver"},
                    {"command": "pulseaudio -k && pulseaudio --start", "description": "Restart audio service"},
                    {"command": "v4l2-ctl --list-devices", "description": "Verify camera detection"}
                ]
            }
        },
        
        "can't join meetings": {
            "category": "Work-From-Home",
            "causes": ["App not updated", "Audio settings"],
            "simple_explanation": "The meeting app isn't set up correctly.",
            "diagnostic_commands": {
                "windows": [
                    {"command": "tasklist | findstr Teams", "description": "Check if Teams is running"},
                    {"command": "tasklist | findstr Zoom", "description": "Check if Zoom is running"},
                    {"command": "wmic path win32_sounddevice get name,status", "description": "Check audio devices"}
                ],
                "darwin": [
                    {"command": "ps aux | grep -i teams", "description": "Check if Teams is running"},
                    {"command": "ps aux | grep -i zoom", "description": "Check if Zoom is running"},
                    {"command": "system_profiler SPAudioDataType", "description": "Check audio devices"}
                ],
                "linux": [
                    {"command": "ps aux | grep -i teams", "description": "Check if Teams is running"},
                    {"command": "ps aux | grep -i zoom", "description": "Check if Zoom is running"},
                    {"command": "arecord -l", "description": "List audio devices"}
                ]
            },
            "fix_commands": {
                "windows": [
                    {"command": "taskkill /f /im Teams.exe && start Teams", "description": "Restart Teams"},
                    {"command": "taskkill /f /im Zoom.exe && start Zoom", "description": "Restart Zoom"},
                    {"command": "ipconfig /flushdns", "description": "Clear DNS cache"},
                    {"command": "netsh winsock reset", "description": "Reset network stack"}
                ],
                "darwin": [
                    {"command": "killall Microsoft\\ Teams && open -a \"Microsoft Teams\"", "description": "Restart Teams"},
                    {"command": "killall zoom.us && open -a Zoom", "description": "Restart Zoom"},
                    {"command": "sudo killall coreaudiod", "description": "Restart audio daemon"},
                    {"command": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "description": "Clear DNS cache"}
                ],
                "linux": [
                    {"command": "killall teams && teams", "description": "Restart Teams"},
                    {"command": "killall zoom && zoom", "description": "Restart Zoom"},
                    {"command": "pulseaudio -k && pulseaudio --start", "description": "Restart audio service"},
                    {"command": "sudo systemctl restart systemd-resolved", "description": "Restart DNS resolver"}
                ]
            }
        }
    }
    
    @staticmethod
    def get_issue_info(issue_key: str) -> dict:
        """Get information about a specific issue"""
        issue_key_lower = issue_key.lower().strip()
        return KnowledgeBase.ISSUES.get(issue_key_lower, {})
    
    @staticmethod
    def find_similar_issues(user_message: str) -> list:
        """Find issues similar to the user's message (token overlap + synonyms)."""
        user_lower = (user_message or "").lower()
        if not user_lower.strip():
            return []

        # Expand casual phrasing so matching is not limited to exact demo titles
        synonyms = {
            "slow": ["slow", "sluggish", "lag", "laggy", "freeze", "freezing", "hang"],
            "internet": ["internet", "online", "offline", "wifi", "wi-fi", "network", "connection"],
            "disk": ["disk", "storage", "space", "full", "drive"],
            "print": ["print", "printer", "spooler", "toner"],
            "sound": ["sound", "audio", "speaker", "headphone", "mute", "volume", "microphone"],
            "battery": ["battery", "charge", "charging", "power"],
            "screen": ["screen", "display", "monitor", "resolution", "flicker", "blank"],
            "bluetooth": ["bluetooth", "airpods"],
            "camera": ["camera", "webcam"],
            "crash": ["crash", "crashed", "bsod", "panic"],
            "password": ["password", "login", "signin", "sign-in", "locked"],
            "update": ["update", "upgrade", "patch"],
            "browser": ["browser", "chrome", "safari", "firefox", "edge"],
        }
        user_tokens = set(re.findall(r"[a-z0-9']+", user_lower))
        for group in synonyms.values():
            if user_tokens & set(group):
                user_tokens |= set(group)

        matches = []
        for issue_key, issue_info in KnowledgeBase.ISSUES.items():
            issue_words = [w for w in re.findall(r"[a-z0-9']+", issue_key.lower()) if len(w) > 2]
            if not issue_words:
                continue
            overlap = sum(1 for w in issue_words if w in user_tokens or w in user_lower)
            # Also score category words lightly
            category = (issue_info.get("category") or "").lower()
            cat_bonus = 0.15 if any(w in user_lower for w in category.split() if len(w) > 3) else 0
            if overlap <= 0 and cat_bonus <= 0:
                continue
            confidence = (overlap / max(len(issue_words), 1)) + cat_bonus
            # Prefer denser matches
            if any(w in user_lower for w in issue_words if len(w) > 4):
                confidence += 0.1
            matches.append({
                'issue': issue_key,
                'category': issue_info.get('category', ''),
                'simple_explanation': issue_info.get('simple_explanation', ''),
                'confidence': min(confidence, 1.0),
            })

        matches.sort(key=lambda x: x['confidence'], reverse=True)
        return matches[:5]
    
    @staticmethod
    def get_commands_for_issue(issue_key: str, os_type: str, intent_type: str = 'fix') -> list:
        """Get appropriate commands for an issue based on OS and intent"""
        issue_info = KnowledgeBase.get_issue_info(issue_key)
        if not issue_info:
            return []
        
        # Normalize OS type
        os_normalized = os_type.lower()
        if 'darwin' in os_normalized or 'mac' in os_normalized:
            os_key = 'darwin'
        elif 'linux' in os_normalized:
            os_key = 'linux'
        else:
            os_key = 'windows'
        
        # Get commands based on intent
        if intent_type == 'diagnostic':
            commands = issue_info.get('diagnostic_commands', {}).get(os_key, [])
        else:
            commands = issue_info.get('fix_commands', {}).get(os_key, [])
        
        return commands






