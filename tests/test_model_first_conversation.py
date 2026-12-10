#!/usr/bin/env python3
"""
Model-first conversation tests for Pingpal.
Records path, tools, approval, relevance — not just “got a response.”
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.chat_handler import ChatHandler
from modules.system_commands import SystemCommands


import time

REQUIRED = [
    "How do I set up a new desktop?",
    "Why does my laptop fan get loud?",
    "My Bluetooth headphones keep disconnecting.",
    "Can u check why my pc mad slow?",
    "What does an IP address do?",
    "My printer says offline but it is turned on.",
    "Screen black but computer still running.",
    "Internet works on my phone but not my laptop.",
    "How do I move my pictures to a new computer?",
    "Clear the junk files.",
]

# 20 additional questions NOT copied from the prompt
GENERATED = [
    "my trackpad suddenly stopped clicking",
    "how do i turn on night light on windows?",
    "webcam works in zoom but not in chrome — why",
    "ssd almost full, what should i delete first",
    "keyboard typing random letters",
    "can i safely uninstall microsoft edge",
    "external hard drive not showing up",
    "how do i share wifi password from my phone to laptop",
    "excel keeps freezing when i open big files",
    "whats a VPN and do i need one at home",
    "mic muted somehow and i cant find the setting",
    "steam games stutter but youtube is fine",
    "how to dual boot ubuntu without wiping windows",
    "touchscreen stopped responding after update",
    "email app keeps asking for password every hour",
    "is it bad if my laptop is always at 95F",
    "cant connect to office VPN from cafe wifi",
    "how do i recover a deleted document on mac",
    "speakers crackle only when battery is low",
    "yr app keep crashing after i updated ios wait this is android",
]


def relevance_heuristic(question: str, answer: str) -> bool:
    """Lightweight check that the answer isn't a generic dead-end."""
    if not answer or len(answer.strip()) < 40:
        return False
    lower = answer.lower()
    bad = [
        "what can i help you with",
        "what would you like me to fix",
        "tell me what the computer is doing",
    ]
    if any(b in lower for b in bad):
        return False
    # Must not be only an error card with no substance for normal questions
    return True


def run_one(handler: ChatHandler, message: str, session_id: str) -> dict:
    result = handler.process_message(message, os_type="auto", session_id=session_id)
    answer = result.get("response") or ""
    # Pace live calls to reduce 429 bursts when quota is thin
    time.sleep(1.5)
    return {
        "question": message,
        "model_request_attempted": result.get("model_request_attempted"),
        "response_path": result.get("response_path"),
        "tool_requested": result.get("tool_requested"),
        "approval_required": result.get("approval_required"),
        "pending_tools": result.get("pending_tools"),
        "hardcoded_answer_used": result.get("hardcoded_answer_used"),
        "final_answer": answer,
        "relevant": relevance_heuristic(message, answer),
        "session_id": result.get("session_id") or session_id,
    }


def main():
    handler = ChatHandler()
    handler.set_system_commands(SystemCommands())

    if not handler._api_key_configured():
        print("FAIL: OPENAI_API_KEY not configured; cannot run model-first tests.")
        sys.exit(2)

    report = {"required": [], "generated": [], "multi_turn": []}

    print("=== REQUIRED (10) ===")
    for q in REQUIRED:
        sid = str(uuid.uuid4())
        row = run_one(handler, q, sid)
        report["required"].append(row)
        status = "PASS" if row["relevant"] and row["model_request_attempted"] else "FAIL"
        print(f"[{status}] {q}")
        print(f"  path={row['response_path']} tools={row['tool_requested']} "
              f"approval={row['approval_required']} hardcoded={row['hardcoded_answer_used']}")
        print(f"  answer: {row['final_answer'][:220].replace(chr(10), ' ')}...")
        print()

    print("=== GENERATED (20) ===")
    for q in GENERATED:
        sid = str(uuid.uuid4())
        row = run_one(handler, q, sid)
        report["generated"].append(row)
        status = "PASS" if row["relevant"] and row["model_request_attempted"] else "FAIL"
        print(f"[{status}] {q}")
        print(f"  path={row['response_path']} tools={row['tool_requested']} "
              f"approval={row['approval_required']} hardcoded={row['hardcoded_answer_used']}")
        print(f"  answer: {row['final_answer'][:180].replace(chr(10), ' ')}...")
        print()

    print("=== MULTI-TURN TOOL FLOW ===")
    sid = str(uuid.uuid4())
    t1 = run_one(handler, "internet works on my phone but not my laptop", sid)
    report["multi_turn"].append({"step": 1, **t1})
    print(f"[1] path={t1['response_path']} approval={t1['approval_required']} "
          f"pending={t1['pending_tools']}")
    print(f"    {t1['final_answer'][:300].replace(chr(10), ' ')}")

    # If no pending yet, ask to run checks so the model requests tools
    follow = "run the checks"
    if t1.get("approval_required") and t1.get("pending_tools"):
        follow = "yea do it"
    t2 = run_one(handler, follow, sid)
    report["multi_turn"].append({"step": 2, "user": follow, **t2})
    print(f"[2 user={follow!r}] path={t2['response_path']} tools={t2['tool_requested']} "
          f"approval={t2['approval_required']} granted={t2.get('approval_granted')}")
    print(f"    {t2['final_answer'][:300].replace(chr(10), ' ')}")

    # If step 2 only requested approval, approve now
    if t2.get("approval_required") and t2.get("pending_tools"):
        t3 = run_one(handler, "yea do it", sid)
        report["multi_turn"].append({"step": 3, "user": "yea do it", **t3})
        print(f"[3] path={t3['response_path']} granted={t3.get('approval_granted')} "
              f"results={len(t3.get('tool_results') or [])}")
        print(f"    {t3['final_answer'][:300].replace(chr(10), ' ')}")
        # Optional fourth: if model asks for a mutating fix
        if t3.get("approval_required") and t3.get("pending_tools"):
            t4 = run_one(handler, "yea do it", sid)
            report["multi_turn"].append({"step": 4, "user": "yea do it", **t4})
            print(f"[4] path={t4['response_path']} granted={t4.get('approval_granted')}")
            print(f"    {t4['final_answer'][:300].replace(chr(10), ' ')}")

    out = ROOT / "test_results_model_first.json"
    # Truncate answers in saved file for size but keep enough for review
    def trim(rows):
        cleaned = []
        for r in rows:
            c = dict(r)
            ans = c.get("final_answer") or ""
            c["final_answer"] = ans if len(ans) < 2000 else ans[:2000] + "…"
            cleaned.append(c)
        return cleaned

    save = {
        "required": trim(report["required"]),
        "generated": trim(report["generated"]),
        "multi_turn": trim(report["multi_turn"]),
        "summary": {
            "required_pass": sum(1 for r in report["required"] if r["relevant"] and r["model_request_attempted"]),
            "required_total": len(report["required"]),
            "generated_pass": sum(1 for r in report["generated"] if r["relevant"] and r["model_request_attempted"]),
            "generated_total": len(report["generated"]),
            "hardcoded_in_required": sum(1 for r in report["required"] if r.get("hardcoded_answer_used")),
            "hardcoded_in_generated": sum(1 for r in report["generated"] if r.get("hardcoded_answer_used")),
        },
    }
    out.write_text(json.dumps(save, indent=2))
    print("\nSummary:", json.dumps(save["summary"], indent=2))
    print("Wrote", out)


if __name__ == "__main__":
    main()
