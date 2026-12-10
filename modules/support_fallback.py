"""
Local IT support fallback answers used when the AI service cannot respond.
"""
import re
import logging

logger = logging.getLogger(__name__)


class SupportFallback:
    """Provides built-in step-by-step guidance for common IT questions."""

    TOPICS = [
        {
            'id': 'setup_peripherals',
            'title': 'Set Up Your New Computer',
            'keywords': [
                'keyboard', 'mouse', 'monitor', 'new computer', 'set up', 'setup',
                'connect the keyboard', 'connect a keyboard', 'hdmi', 'displayport',
                'teach me how to connect', 'put it together', 'put together', 'assemble',
                'show me how to put',
            ],
            'answer': """Absolutely — I’ll walk you through it.

First, place the computer and monitor where you want to use them, but leave everything powered off.

**Connect the monitor**
1. Plug the monitor’s power cable into an outlet.
2. Connect an HDMI or DisplayPort cable from the monitor to the computer.
3. On a desktop with a separate graphics card, connect the cable to the graphics card ports rather than the ports near the USB connections.

**Connect the keyboard and mouse**
- For wired devices, plug them into available USB ports.
- For wireless devices with a USB receiver, plug in the receiver and turn the devices on.
- For Bluetooth devices, pair them after the computer starts.

**Power on**
Finally, connect the computer’s power cable, turn on the monitor, and then turn on the computer.

Is it a desktop computer or a laptop with a separate monitor?""",
        },
        {
            'id': 'display_black',
            'title': 'Black Screen While the Computer Is On',
            'keywords': [
                'screen black', 'black screen', 'blank screen', 'no signal',
                'screen black but', 'monitor blank',
            ],
            'answer': """That usually means the computer is running, but the display path isn’t showing an image.

Let’s narrow it down:
1. Is this a laptop screen or an external monitor?
2. Does the monitor/laptop have a power light on?
3. If you use an external monitor, is it connected with HDMI or DisplayPort, and is the cable fully seated?

Quick checks while you answer:
- Try a different cable or port if you have one.
- On a desktop with a graphics card, make sure the cable is plugged into the graphics card — not the motherboard ports.
- If it is a laptop, try closing and opening the lid, or connect an external display temporarily.""",
        },
        {
            'id': 'wired_keyboard',
            'title': 'Connect a Wired Keyboard',
            'keywords': ['wired keyboard', 'usb keyboard', 'connect keyboard'],
            'answer': """1. Find a free USB port on your computer.
2. Plug the keyboard cable firmly into the USB port.
3. Turn the computer on if it is off.
4. Wait a few seconds for the operating system to recognize the keyboard.
5. If the keyboard does not respond, try a different USB port or another keyboard to rule out a hardware issue.""",
        },
        {
            'id': 'wired_mouse',
            'title': 'Connect a Wired Mouse',
            'keywords': ['wired mouse', 'usb mouse', 'connect mouse'],
            'answer': """1. Locate a free USB port on your computer.
2. Connect the mouse USB cable.
3. Move the mouse after a few seconds to confirm the pointer moves.
4. If it does not work, try another USB port or test the mouse on another computer.""",
        },
        {
            'id': 'bluetooth_devices',
            'title': 'Connect a Bluetooth Keyboard or Mouse',
            'keywords': ['bluetooth', 'wireless keyboard', 'wireless mouse', 'pairing'],
            'answer': """1. Turn on Bluetooth on your computer.
2. Put the keyboard or mouse into pairing mode (usually by holding a button until an LED flashes).
3. Open Bluetooth settings and choose Add / Connect / Pair.
4. Select the device from the list and complete pairing.
5. Keep the device close to the computer and make sure it has charged batteries.""",
        },
        {
            'id': 'monitor',
            'title': 'Connect a Monitor',
            'keywords': ['connect monitor', 'hdmi', 'displayport', 'no signal', 'blank screen'],
            'answer': """1. Plug in the monitor’s power cable and turn the monitor on.
2. Connect an HDMI or DisplayPort cable from the monitor to the computer.
3. On the monitor, press Input or Source and select the matching port.
4. Turn on the computer.
5. If you still see no signal, reseat the cable, try another port, and on desktops with a graphics card connect to the graphics card ports—not the motherboard ports.""",
        },
        {
            'id': 'wifi',
            'title': 'Connect to Wi‑Fi',
            'keywords': ['wifi', 'wi-fi', 'wireless network', 'connect to wifi', 'join network'],
            'answer': """1. Open your computer’s network or Wi‑Fi settings.
2. Turn Wi‑Fi on if it is off.
3. Select your network from the available list.
4. Enter the Wi‑Fi password if prompted.
5. Confirm you have an internet connection by opening a website.
6. If you cannot connect, restart the router, move closer, and double-check the password.""",
        },
        {
            'id': 'printer',
            'title': 'Install a Printer',
            'keywords': ['install printer', 'connect printer', 'add printer', 'printer setup'],
            'answer': """1. Connect the printer to power and turn it on.
2. Connect it with USB, or join the same Wi‑Fi network as your computer for a network printer.
3. On your computer, open Settings → Printers / Printers & scanners.
4. Choose Add printer and follow the prompts.
5. Print a test page after installation.
6. If it does not appear, install the manufacturer’s driver from their support site.""",
        },
        {
            'id': 'restart',
            'title': 'Restart Your Computer Safely',
            'keywords': ['restart computer', 'reboot', 'how to restart'],
            'answer': """1. Save any open work.
2. Close applications if possible.
3. Use the Start / Apple menu and choose Restart (do not just force power-off unless the computer is frozen).
4. Wait for the restart to finish, then sign back in.
5. If the computer is frozen, hold the power button until it shuts down, wait 10 seconds, then turn it on again.""",
        },
        {
            'id': 'cables_power',
            'title': 'Check Cables and Power',
            'keywords': ['cable', 'power', 'won\'t turn on', 'not turning on', 'plug'],
            'answer': """1. Confirm the power cable is firmly seated in the computer and wall outlet.
2. Try a different outlet if possible.
3. Check monitor and peripheral power cables separately.
4. Look for damaged or loose HDMI/DisplayPort/USB cables and reseat them.
5. After checking cables, turn the computer and monitor on again.""",
        },
        {
            'id': 'slow_computer',
            'title': 'Basic Slow Computer Troubleshooting',
            'keywords': ['slow computer', 'computer is slow', 'running slow', 'laggy'],
            'answer': """1. Restart the computer.
2. Close apps you are not using.
3. Check available disk space and free space if the drive is nearly full.
4. Check for pending system updates.
5. Scan for malware if performance stays poor.
6. If needed, use Pingpal’s disk and process tools for a deeper check.""",
        },
        {
            'id': 'no_internet',
            'title': 'Basic No-Internet Troubleshooting',
            'keywords': [
                'no internet', 'internet not working', 'internet is not working',
                'can\'t connect', 'cannot connect', 'offline', 'why is my internet',
                'check why my internet', 'network not working',
            ],
            'answer': """1. Confirm Wi‑Fi or Ethernet is connected.
2. Restart your router/modem and wait two minutes.
3. Try another website or device to see if the outage is local.
4. Forget and rejoin the Wi‑Fi network if wireless.
5. Use Pingpal’s network tools to ping 8.8.8.8 and check DNS if the problem continues.""",
        },
        {
            'id': 'clear_temp',
            'title': 'Clear Temporary Files',
            'keywords': [
                'clear my temporary files', 'clear temporary files', 'clear temp',
                'temp files', 'temporary files', 'clear cache', 'cleanup',
            ],
            'answer': """Pingpal can safely clear temporary files using the built-in **Clear Temp Files** quick tool.

**What it does**
- Scans safe temp and cache folders on this computer
- Deletes only removable file contents
- Skips protected or in-use items
- Reports what was actually removed

**How to run it**
1. Open the quick tools panel on the right side of chat.
2. Click **Clear Temp Files**.
3. Confirm when prompted.
4. Review the Summary and Technical details for verified results.

Do not manually delete whole app cache folders unless you know they are safe.""",
        },
        {
            'id': 'dns',
            'title': 'What Is DNS?',
            'keywords': ['what is dns', 'dns meaning', 'define dns', 'dns?'],
            'answer': """DNS is like the phone book of the internet.

Instead of remembering long IP addresses such as `142.250.xxx.xxx`, your computer asks a DNS server, “Where is google.com?” The DNS server replies with the matching number so your browser can connect.

Without DNS, you’d have to type numbers instead of website names.

If DNS is having trouble, websites may fail to load even when your Wi‑Fi appears connected. In that case, checking DNS settings or flushing the DNS cache often helps.""",
        },
        {
            'id': 'ip_address',
            'title': 'What Is an IP Address?',
            'keywords': ['what is an ip', 'what is ip address', 'ip address'],
            'answer': """An IP address is a numeric label that identifies a device on a network, similar to a mailing address for data.

- A local IP address identifies your computer on your home or office network.
- A public IP address is how the internet sees your network.
- IPv4 looks like `192.168.1.10`. IPv6 is a longer address format.

You usually do not need to memorize your IP address for everyday use, but it matters when troubleshooting network issues.""",
        },
        {
            'id': 'windows_user',
            'title': 'Create a Windows User Account',
            'keywords': ['windows user', 'create a user', 'new user account', 'add user'],
            'answer': """1. Open Settings → Accounts → Family & other users (wording can vary by Windows version).
2. Choose Add account / Add someone else to this PC.
3. Follow the prompts to create a Microsoft account or a local account.
4. Choose whether the account should be a standard user or an administrator.
5. Sign out and sign in with the new account to confirm it works.""",
        },
    ]

    @classmethod
    def find_answer(cls, user_message: str):
        """Return the best local support answer for a message, or None."""
        if not user_message:
            return None

        message_lower = user_message.lower()
        best = None
        best_score = 0

        for topic in cls.TOPICS:
            score = 0
            for keyword in topic['keywords']:
                if keyword in message_lower:
                    score += 2 if len(keyword) > 8 else 1
            # Boost multi-device setup questions.
            if topic['id'] == 'setup_peripherals':
                device_hits = sum(
                    1 for word in ('keyboard', 'mouse', 'monitor') if word in message_lower
                )
                if device_hits >= 2:
                    score += 5
                if 'new computer' in message_lower or 'set up' in message_lower or 'setup' in message_lower:
                    score += 2
                if 'put it together' in message_lower or 'put together' in message_lower or 'assemble' in message_lower:
                    score += 5
            if score > best_score:
                best_score = score
                best = topic

        if not best or best_score < 2:
            return None

        logger.info("Support fallback matched topic=%s score=%s", best['id'], best_score)
        response = f"## {best['title']}\n\n{best['answer']}"
        return {
            'topic_id': best['id'],
            'title': best['title'],
            'response': response,
            'score': best_score,
        }

    @classmethod
    def format_generic_help(cls, user_message: str, os_type: str) -> str:
        """Generic local guidance when no specific topic matches."""
        return f"""## Pingpal Local Support Guide

I can still help with common IT setup questions even when the AI service is unavailable.

Try asking about:
- Setting up a keyboard, mouse, or monitor
- Connecting to Wi‑Fi
- Installing a printer
- Basic slow-computer or no-internet troubleshooting

**Your question:** {user_message}
**Detected system:** {os_type}

You can also use the quick tools on the right for local diagnostics and fixes."""
