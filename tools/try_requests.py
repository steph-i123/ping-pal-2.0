#!/usr/bin/env python3
"""Dry run: shows what Pingpal (Claude) would DO for different requests, without doing it.

Run from the Pingpal folder:   python tools/try_requests.py
Or your own request:           python tools/try_requests.py "my wifi keeps dropping"

Read-only checks run for real. Anything that opens, prints, closes, drafts or changes something is
replaced by a pretend "done", so nothing happens on your computer. Uses a little of your Claude credit.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
os.environ.setdefault("PINGPAL_TEST_MODE", "true")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SAMPLES = [
    "open Safari and look up the best ramen in Edmonton",
    "my wifi keeps dropping, what's wrong?",
    "print my latest screenshot",
    "my computer feels really slow",
    "draft an email to sam@example.com saying I'll be 10 minutes late",
    "remind me in 2 minutes to stretch",
    "what's the weather like today?",
    "I can't print anything, help",
    "free up some space on my computer",
    "write me a short thank-you note for my interviewer",
    "what does DNS mean?",
    "close Spotify and then open Notes",
    "add Jen's birthday to my calendar tomorrow",
    "what's on my calendar today?",
    "turn on dark mode",
    "make a folder called Taxes in my Documents",
]


def main() -> int:
    from modules.chat_handler import ChatHandler
    from modules.system_commands import SystemCommands
    from modules import pp_api  # noqa: F401  (registers tools' stores)

    handler = ChatHandler()
    handler.set_system_commands(SystemCommands())
    if not handler._cloud_brain_active():
        print("Claude isn't the active brain. Run: python tools/check_claude.py")
        return 1
    real_execute = handler.tools.execute
    log = []

    def dry(name, args):
        if handler.tools.is_read_only(name):
            res = real_execute(name, args)
            log.append(f"    ran (read-only) {name}")
            return res
        shown = {k: v for k, v in args.items() if k != "session_id"}
        log.append(f"    WOULD DO {name} {shown}")
        return {"success": True, "operation": name, "read_only": False, "warnings": [],
                "message": f"(dry run) {name} pretended to run.", "verified": False}
    handler.tools.execute = dry

    requests = sys.argv[1:] or SAMPLES
    for i, text in enumerate(requests, 1):
        log.clear()
        print(f"\n[{i}] You: {text}")
        try:
            r = handler.process_message(user_message=text, session_id=f"dry-{i}", os_type=sys.platform)
        except Exception as exc:  # noqa: BLE001
            print("    error:", type(exc).__name__, exc)
            continue
        for line in log:
            print(line)
        if r.get("approval_required"):
            print("    (it would ask you first, because this changes something)")
        print("    Pingpal says:", " ".join((r.get("response") or "").split())[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
