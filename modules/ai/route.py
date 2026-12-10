"""
Lightweight conversation routing for low-memory local AI.

Ordinary Q&A → text-only (no tool schemas).
Diagnostic / action → tool-enabled request.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional


# Strong signals the user wants a check/fix or is mid-troubleshooting with tools
_ACTION_OR_DIAG = re.compile(
    r"\b("
    r"check|diagnose|diagnostic|scan|run\s+(a\s+)?(test|check|scan)|"
    r"fix|repair|clear|flush|renew|restart|clean(\s+up)?|"
    r"disk\s+space|memory|cpu|processes?|temp\s+files?|junk|"
    r"dns|gateway|ip\s+config|network\s+(check|test|diagnostic)|"
    r"printer\s+(status|queue|offline)|print\s+queue|"
    r"open\s+[a-z]|launch\s+[a-z]|new\s+tab|run\s+`|run\s+[a-z]|"
    r"internet\s+(down|out|not\s+working)|wifi\s+(down|dead|cooked|broken)|"
    r"can\s+u\s+(check|fix|run)|could\s+you\s+(check|fix|run)|"
    r"yeah\s+do\s+it|yea\s+do\s+it|run\s+it|run\s+the\s+checks?|"
    r"e-?mail|draft|teams\b|print(ing)?\b|test\s+page|"
    r"send\s+(a\s+|an\s+)?(message|mail|email|note)|message\s+[a-z]+\s+(on|in)\s+teams|"
    r"remind(er|ers)?|vpn|password|company\s+(help|policy|notes)|who\s+do\s+i\s+(call|contact)"
    r")\b",
    re.IGNORECASE,
)

_PROBLEM_CONTEXT = re.compile(
    r"\b("
    r"won'?t|cant|can'?t|broken|not\s+working|acting\s+up|slow|freeze|frozen|"
    r"crash|offline|disconnect|error|stuck|black\s+screen|blue\s+screen|"
    r"overheat|loud\s+fan|no\s+internet|keeps?\s+(failing|dropping)|"
    r"works?\s+on\s+(my\s+)?phone|phone\s+but\s+not|not\s+(on\s+)?(my\s+)?(laptop|computer|pc)"
    r")\b",
    re.IGNORECASE,
)

_INFO_ONLY = re.compile(
    r"^\s*("
    r"what\s+is|what'?s|whats|how\s+do\s+i|how\s+to|explain|why\s+does|"
    r"can\s+i\s+use|should\s+i|difference\s+between|tell\s+me\s+about"
    r")\b",
    re.IGNORECASE,
)


def needs_tools(
    user_message: str,
    *,
    history: Optional[List[Dict]] = None,
    has_pending_approval: bool = False,
    active_issue: Optional[str] = None,
) -> bool:
    """
    Return True only when tool definitions should be sent to the model.
    Does not call the model — cheap keyword/context routing only.
    """
    if has_pending_approval:
        return True

    msg = (user_message or "").strip()
    if not msg:
        return False

    if _ACTION_OR_DIAG.search(msg):
        return True

    # Short follow-up during an active troubleshooting issue may need tools
    if active_issue and len(msg.split()) <= 6 and _PROBLEM_CONTEXT.search(active_issue):
        if not _INFO_ONLY.search(msg):
            return True

    # Informational how-to / what-is → never attach full tool catalog
    if _INFO_ONLY.search(msg) and not _ACTION_OR_DIAG.search(msg):
        return False

    # Ongoing problem description without explicit action still may offer tools
    if _PROBLEM_CONTEXT.search(msg) and len(msg.split()) >= 4:
        return True

    return False


def route_label(needs_tool_defs: bool) -> str:
    return "diagnostic" if needs_tool_defs else "conversation"
