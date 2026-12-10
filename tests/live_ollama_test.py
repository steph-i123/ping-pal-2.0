#!/usr/bin/env python3
"""
Live Ollama verification for Pingpal.

Only reports PASS when Ollama is actually running and the configured model responds.
Usage:
  python3 tests/live_ollama_test.py
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.ai.factory import get_startup_provider_report
from modules.chat_handler import ChatHandler
from modules.system_commands import SystemCommands


def main():
    # Local models are slower than cloud APIs — give them room.
    os.environ.setdefault("AI_REQUEST_TIMEOUT", "180")
    os.environ.setdefault("OLLAMA_PREFER_JSON_TOOLS", "true")

    # Reload config timeout if already imported
    import importlib
    import config as config_mod
    importlib.reload(config_mod)

    report = get_startup_provider_report()
    health = report["health"]
    print("Startup diagnostic:")
    print(json.dumps(report, indent=2, default=str))

    if not health.get("ready"):
        print("\nLIVE TESTS SKIPPED: Ollama/model not ready.")
        print("Manual steps:")
        print("  1. Install Ollama from https://ollama.com")
        print("  2. Start the Ollama app/service")
        print(f"  3. Pull the model: ollama pull {report.get('configured_model')}")
        print("  4. Re-run: python3 tests/live_ollama_test.py")
        out = {
            "live_ran": False,
            "reason": health.get("status"),
            "message": health.get("message"),
            "results": [],
        }
        Path("test_results_ollama_live.json").write_text(json.dumps(out, indent=2))
        return 2

    handler = ChatHandler()
    handler.set_system_commands(SystemCommands())
    results = []

    def ask(message, session_id=None):
        sid = session_id or str(uuid.uuid4())
        r = handler.process_message(message, "auto", sid)
        row = {
            "question": message,
            "session_id": sid,
            "response_path": r.get("response_path"),
            "provider": r.get("provider"),
            "provider_source": r.get("provider_source"),
            "tool_requested": r.get("tool_requested"),
            "approval_required": r.get("approval_required"),
            "pending_tools": r.get("pending_tools"),
            "hardcoded_answer_used": r.get("hardcoded_answer_used"),
            "answer": (r.get("response") or "")[:1000],
            "pass": (
                r.get("provider_source") == "local"
                and not str(r.get("response_path", "")).startswith("fallback")
                and len(r.get("response") or "") > 20
            ),
        }
        results.append(row)
        status = "PASS" if row["pass"] else "FAIL"
        print(f"\n[{status}] {message}")
        print(f"  path={row['response_path']} tools={row['tool_requested']} approval={row['approval_required']}")
        print(f"  {(row['answer'] or '')[:240].replace(chr(10), ' ')}")
        return r, sid

    ask("What does DNS do on my computer?")
    ask("How do I set up dual monitors on a laptop?")
    ask("wifi cooked fr, can u help")

    r1, sid = ask("my laptop gets hot and fans are loud when chrome is open")
    ask("mostly when I have lots of tabs", sid)

    r2, sid2 = ask("Can you check whether my disk is almost full?")
    if r2.get("approval_required") and r2.get("pending_tools"):
        ask("yeah do it", sid2)

    r3, sid3 = ask("My DNS feels stuck — can you flush the DNS cache?")
    if r3.get("approval_required") and r3.get("pending_tools"):
        ask("yeah do it", sid3)

    summary = {
        "live_ran": True,
        "provider": report.get("active_provider"),
        "model": report.get("configured_model"),
        "passed": sum(1 for r in results if r["pass"]),
        "total": len(results),
        "results": results,
    }
    Path("test_results_ollama_live.json").write_text(json.dumps(summary, indent=2))
    print("\nSummary:", json.dumps({k: summary[k] for k in ("live_ran", "passed", "total", "model")}, indent=2))
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
