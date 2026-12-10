"""
Per-turn retrieval context for Pingpal chat.

Pulls knowledge-base matches and learned fixes into a short block the local
model can use — so replies are not limited to a handful of demo scripts.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from modules.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)

# Lazy singleton — DB file may not exist yet on first boot
_learned_store = None


def _get_learned_store():
    global _learned_store
    if _learned_store is None:
        try:
            from modules.learned_fixes import LearnedFixesStore
            _learned_store = LearnedFixesStore()
        except Exception as exc:
            logger.warning("Learned fixes unavailable: %s", exc)
            _learned_store = False
    return _learned_store if _learned_store is not False else None


def build_turn_context(
    user_message: str,
    os_type: str,
    *,
    category: Optional[str] = None,
    max_chars: int = 900,
) -> str:
    """
    Compact context for the system prompt.

    Designed for tiny local models: short bullets, no long playbooks.
    """
    text = (user_message or "").strip()
    if not text or len(text) < 3:
        return ""

    parts: List[str] = [
        "Relevant Pingpal knowledge (use as hints, adapt to THIS user's words — "
        "do not pretend every issue is 'slow computer'):"
    ]

    matches = KnowledgeBase.find_similar_issues(text) or []
    if category and category != "generic":
        parts.append(f"- Issue bucket: {category.replace('_', ' ')}")

    for match in matches[:2]:
        issue = match.get("issue") or "related issue"
        expl = match.get("simple_explanation") or ""
        causes = []
        info = KnowledgeBase.get_issue_info(issue)
        if info:
            causes = (info.get("causes") or [])[:3]
        line = f"- Similar known issue “{issue}”"
        if expl:
            line += f": {expl}"
        if causes:
            line += f" Common causes: {', '.join(causes)}."
        parts.append(line)

    store = _get_learned_store()
    if store:
        try:
            learned = store.find_similar_fixes(text, _normalize_os(os_type), limit=2)
        except Exception as exc:
            logger.debug("learned fix lookup failed: %s", exc)
            learned = []
        for fix in learned:
            desc = (fix.get("issue_description") or fix.get("issue_category") or "past fix")[:120]
            conf = fix.get("confidence") or 0
            cmds = fix.get("commands") or []
            cmd_bits = []
            for c in cmds[:2]:
                if isinstance(c, dict):
                    cmd_bits.append(c.get("command") or c.get("name") or "")
                else:
                    cmd_bits.append(str(c))
            cmd_bits = [b for b in cmd_bits if b]
            line = f"- Past successful fix ({conf:.0%} confidence): {desc}"
            if cmd_bits:
                line += f" → {', '.join(cmd_bits)}"
            parts.append(line)

    if len(parts) <= 2 and category == "generic":
        parts.append(
            "- No strong match yet — ask one focused symptom question OR offer a safe "
            "read-only check (system info / disk / memory) if that would help."
        )

    block = "\n".join(parts)
    if len(block) > max_chars:
        block = block[: max_chars - 3].rstrip() + "..."
    return block


def record_tool_outcome(
    *,
    user_message: str,
    os_type: str,
    category: str,
    tool_names: List[str],
    success: bool,
) -> None:
    """Remember tool outcomes so future similar issues get better suggestions."""
    store = _get_learned_store()
    if not store or not tool_names:
        return
    try:
        commands = [{"name": n, "command": n} for n in tool_names]
        store.record_outcome(
            issue_category=category or "generic",
            issue_description=user_message or "",
            os_type=_normalize_os(os_type),
            commands=commands,
            success=success,
        )
    except Exception as exc:
        logger.debug("record_tool_outcome failed: %s", exc)


def _normalize_os(os_type: str) -> str:
    os_l = (os_type or "").lower()
    if "mac" in os_l or "darwin" in os_l:
        return "darwin"
    if "win" in os_l:
        return "windows"
    if "linux" in os_l:
        return "linux"
    return os_l or "unknown"
