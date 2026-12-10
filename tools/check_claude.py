#!/usr/bin/env python3
"""Checks, in plain words, why Pingpal is or isn't using Claude. Never prints your key.

Run from the Pingpal folder:  python tools/check_claude.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    from config import Config
    from modules import privacy

    key = (Config.ANTHROPIC_API_KEY or "").strip()
    print("1. Key found in .env:      ", "yes (%d characters, starts with %s)" % (len(key), key[:7]) if key else "NO - add ANTHROPIC_API_KEY=... to .env")
    if key and not key.startswith("sk-ant-"):
        print("   ! That doesn't start with sk-ant-. Check for a stray space, quote or # in .env.")
    if key and len(key) < 40:
        print("   ! That looks too short. Paste the whole key.")
    print("2. Main brain chosen:      ", Config.AI_PROVIDER, "(should be anthropic when a key is present)")
    print("3. Paid brain allowed:     ", "yes" if Config.ALLOW_PAID_PROVIDER else "NO - remove any ALLOW_PAID_PROVIDER=false line from .env")
    print("4. Backup when offline:    ", Config.AI_FALLBACK_PROVIDER)
    agreed = privacy.consent_given()
    print("5. You clicked Allow:      ", "yes" if agreed else "NO - open Pingpal and click Allow on the privacy dialog (or Privacy page)")
    if not key:
        return 1
    print("6. Live test with Claude... ", end="", flush=True)
    try:
        from modules.ai.anthropic_provider import AnthropicProvider
        r = AnthropicProvider().chat([{"role": "user", "content": "Reply with the single word: ok"}])
    except Exception as exc:  # noqa: BLE001
        print("failed to start:", type(exc).__name__)
        return 1
    if r.error_code:
        why = {
            "auth_error": "Claude rejected the key. Make a new key in the Console and paste the whole thing.",
            "unreachable": "Couldn't reach Claude. Check your internet connection.",
            "timeout": "Claude took too long. Try again.",
            "rate_limited": "Too many requests, or your credit is used up. Check billing in the Console.",
            "paid_blocked": "Paid brain is switched off (see line 3).",
        }.get(r.error_code, "Claude returned an error: " + str(r.error_message)[:200])
        print("NOT OK (%s)\n   %s" % (r.error_code, why))
        return 1
    print("OK - Claude answered. If Pingpal still can't use it, the missing step is line 5.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
