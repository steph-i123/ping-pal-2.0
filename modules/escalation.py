"""
Stuck detection and judgment escalation for Pingpal.

Product end-state:
  - Local for common fixes (default)
  - Escalate judgment only when stuck
  - Cloud judgment is opt-in (off by default) and never runs shell itself
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from config import Config
from modules.fix_loop import FixLoop, ISSUE_TOOL_MAP, TOOL_REASONS
from modules.light_fixes import LIGHT_MUTATING_TOOLS, extract_app_name
from modules.stage1_capabilities import filter_auto_tools, is_diy_only_tool

logger = logging.getLogger(__name__)

_STILL_BROKEN = re.compile(
    r"\b("
    r"still\s+(broken|slow|not\s+working|happening|fails?|the\s+same)|"
    r"didn'?t\s+work|doesn'?t\s+work|did\s+not\s+work|does\s+not\s+work|"
    r"not\s+fixed|didn'?t\s+help|doesn'?t\s+help|that\s+didn'?t|"
    r"same\s+(problem|issue|thing)|no\s+luck|still\s+stuck|nothing\s+changed|"
    r"tried\s+that|already\s+tried"
    r")\b",
    re.I,
)

_CLOUD_APPROVE = re.compile(
    r"\b("
    r"use\s+cloud|cloud\s+judgment|escalate|use\s+(the\s+)?better\s+(ai|model)|"
    r"yeah\s+escalate|yes\s+escalate|ok\s+escalate|okay\s+escalate|"
    r"use\s+openai|try\s+cloud"
    r")\b",
    re.I,
)

_CLOUD_DENY = re.compile(
    r"\b("
    r"no\s+cloud|don'?t\s+escalate|dont\s+escalate|stay\s+local|"
    r"no\s+openai|skip\s+cloud"
    r")\b",
    re.I,
)


class Escalation:
    """Local ladder first; optional cloud judgment only when stuck + enabled."""

    @staticmethod
    def is_still_broken(message: str) -> bool:
        return bool(_STILL_BROKEN.search(message or ""))

    @staticmethod
    def is_cloud_escalation_approval(message: str) -> bool:
        return bool(_CLOUD_APPROVE.search(message or ""))

    @staticmethod
    def is_cloud_escalation_denial(message: str) -> bool:
        return bool(_CLOUD_DENY.search(message or ""))

    @staticmethod
    def cloud_available() -> bool:
        """True only when both master paid gate and escalation flag are on."""
        return bool(
            getattr(Config, "ALLOW_PAID_PROVIDER", False)
            and getattr(Config, "CLOUD_ESCALATION_ENABLED", False)
        )

    @staticmethod
    def detect_stuck(
        memory: Dict[str, Any],
        *,
        verification: Optional[Dict[str, Any]] = None,
        just_finished_tools: bool = False,
        user_says_still_broken: bool = False,
    ) -> Dict[str, Any]:
        """
        Decide if the local Fix Loop is stuck.

        Returns:
          stuck, reason, remaining_tools, level hint
        """
        completed = list(memory.get("completed_diagnostics") or [])
        active = memory.get("active_issue") or ""
        category = FixLoop.classify_issue(active or "", active)
        catalog = filter_auto_tools(
            ISSUE_TOOL_MAP.get(category, ISSUE_TOOL_MAP["generic"])
        )
        remaining = [t for t in catalog if t not in completed]

        verification = verification or {}
        next_from_verify = list(verification.get("next_tools") or [])
        unresolved = not verification.get("issue_resolved_hint", False)
        stuck_count = int(memory.get("stuck_count") or 0)

        if user_says_still_broken:
            return {
                "stuck": True,
                "reason": "user_still_broken",
                "remaining_tools": remaining,
                "category": category,
                "stuck_count": stuck_count + 1,
            }

        # After tools: no verify follow-ups, nothing left in category catalog, still unresolved
        if just_finished_tools and unresolved and not next_from_verify:
            if not remaining or len(completed) >= 3:
                return {
                    "stuck": True,
                    "reason": "tools_exhausted_or_no_next",
                    "remaining_tools": remaining,
                    "category": category,
                    "stuck_count": stuck_count + 1,
                }

        if stuck_count >= 2 and unresolved:
            return {
                "stuck": True,
                "reason": "repeated_stuck",
                "remaining_tools": remaining,
                "category": category,
                "stuck_count": stuck_count,
            }

        return {
            "stuck": False,
            "reason": "ok",
            "remaining_tools": remaining,
            "category": category,
            "stuck_count": stuck_count,
        }

    @staticmethod
    def remaining_recommendations(
        message: str,
        memory: Dict[str, Any],
        *,
        max_tools: int = 2,
        prefer: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        completed = list(memory.get("completed_diagnostics") or [])
        if prefer:
            out = []
            app_name = extract_app_name(message or memory.get("active_issue") or "")
            for name in prefer:
                if name in completed or is_diy_only_tool(name):
                    continue
                arguments: Dict[str, Any] = {}
                reason = TOOL_REASONS.get(
                    name, f"Run {name.replace('_', ' ')} as a follow-up."
                )
                if name == "restart_application":
                    if not app_name:
                        continue
                    arguments = {"app_name": app_name}
                    reason = (
                        f"Restarting {app_name} is a light, reversible Stage-1 fix "
                        "when that app is frozen."
                    )
                out.append(
                    {
                        "name": name,
                        "reason": reason,
                        "read_only": name not in LIGHT_MUTATING_TOOLS,
                        "category": FixLoop.classify_issue(message, memory.get("active_issue")),
                        "arguments": arguments,
                    }
                )
                if len(out) >= max_tools:
                    break
            if out:
                return out
        return FixLoop.recommend_tools(
            message or memory.get("active_issue") or "",
            active_issue=memory.get("active_issue"),
            completed=completed,
            max_tools=max_tools,
        )

    @staticmethod
    def format_local_stuck(
        message: str,
        os_type: str,
        memory: Dict[str, Any],
        stuck: Dict[str, Any],
        *,
        recommendations: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Build the next local escalation step.

        Returns:
          kind: tool_offer | diy | cloud_offer
          text, recommendations, offer_cloud
        """
        completed = list(memory.get("completed_diagnostics") or [])
        tried = ", ".join(t.replace("_", " ") for t in completed[-6:]) if completed else "none yet"
        recs = recommendations or Escalation.remaining_recommendations(
            message, memory, prefer=stuck.get("remaining_tools")
        )

        if recs:
            offer = FixLoop.build_tool_offer(recs)
            text = (
                f"We've already checked: {tried}.\n\n"
                f"Next safe step:\n{offer}"
            )
            return {
                "kind": "tool_offer",
                "text": text,
                "recommendations": recs,
                "offer_cloud": False,
            }

        diy = FixLoop.format_diy(
            message or memory.get("active_issue") or "",
            os_type,
            reason="unavailable",
            active_issue=memory.get("active_issue"),
            pending_tools=None,
        )
        text = (
            f"Local automatic checks for this issue are exhausted "
            f"(tried: {tried}).\n\n{diy}"
        )

        if Escalation.cloud_available():
            text += (
                "\n\n---\n"
                "Local judgment is stuck. I can optionally use **cloud judgment** "
                "for a better plan (text only — I still will not run anything "
                "without your approval). Say **escalate** to use it, or keep going locally."
            )
            return {
                "kind": "cloud_offer",
                "text": text,
                "recommendations": [],
                "offer_cloud": True,
            }

        text += (
            "\n\nPingpal stays local-first: common fixes use safe on-device checks. "
            "Cloud judgment is available later only if you enable it — for now, "
            "use the DIY steps or Quick Tools."
        )
        return {
            "kind": "diy",
            "text": text,
            "recommendations": [],
            "offer_cloud": False,
        }

    @staticmethod
    def run_cloud_judgment(
        *,
        user_message: str,
        os_type: str,
        memory: Dict[str, Any],
        allowed_tool_names: List[str],
    ) -> Dict[str, Any]:
        """
        Call an optional paid provider for a judgment/plan only.
        Never executes tools. Returns {ok, text, error, provider}.
        """
        if not Escalation.cloud_available():
            return {
                "ok": False,
                "text": "",
                "error": "cloud_escalation_disabled",
                "provider": None,
            }

        from modules.ai.factory import create_provider, PAID_PROVIDERS

        provider_name = (
            getattr(Config, "CLOUD_ESCALATION_PROVIDER", None) or "openai"
        ).strip().lower()
        if provider_name not in PAID_PROVIDERS:
            provider_name = "openai"

        provider = create_provider(
            provider_name=provider_name,
            allowed_tool_names=allowed_tool_names,
        )
        health = provider.health_check()
        if not health.ready:
            return {
                "ok": False,
                "text": "",
                "error": health.message or "cloud_unavailable",
                "provider": provider.name,
            }

        completed = memory.get("completed_diagnostics") or []
        active = memory.get("active_issue") or user_message
        tool_notes = memory.get("tool_results") or []
        recent = tool_notes[-4:] if tool_notes else []

        system = (
            "You are a senior IT support advisor helping Pingpal. "
            "Pingpal runs only allowlisted tools on the user's machine. "
            "Give a short plain-language plan: most likely cause, best next "
            "safe diagnostic or DIY steps, and what to avoid. "
            "Do not invent command output. Do not request arbitrary shell. "
            f"Allowlisted tools: {', '.join(allowed_tool_names[:40])}."
        )
        prompt = (
            f"Host OS: {os_type}\n"
            f"Active issue: {active}\n"
            f"User message: {user_message}\n"
            f"Completed diagnostics: {', '.join(completed) or 'none'}\n"
            f"Recent tool result summaries: {recent!r}\n\n"
            "Local automated checks are stuck. Provide the best next judgment."
        )
        response = provider.chat(
            messages=[{"role": "user", "content": prompt}],
            tools=None,
            system_prompt=system,
        )
        if response.error_code:
            return {
                "ok": False,
                "text": "",
                "error": response.error_message or response.error_code,
                "provider": provider.name,
            }

        text = (response.text or "").strip()
        if not text:
            return {
                "ok": False,
                "text": "",
                "error": "empty_cloud_response",
                "provider": provider.name,
            }

        header = (
            "Cloud judgment (optional escalation — no commands were run):\n\n"
        )
        footer = (
            "\n\nI can still run an allowlisted Pingpal tool if you want — "
            "say what to check, or approve a suggested tool."
        )
        return {
            "ok": True,
            "text": header + text + footer,
            "error": None,
            "provider": provider.name,
        }
