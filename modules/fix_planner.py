"""
Rank and plan OS-aware fix commands from learned fixes, KB, and catalog.
"""
import logging

from modules.knowledge_base import KnowledgeBase
from modules.learned_fixes import LearnedFixesStore
from modules.os_command_catalog import get_fixes_for_category, normalize_os_key
from modules.root_cause_analyzer import RootCauseAnalyzer
from modules.command_translator import CommandTranslator

logger = logging.getLogger(__name__)


class FixPlanner:
    """Combine multiple knowledge sources into ranked OS-specific commands."""

    def __init__(self, learned_fixes=None, system_commands=None):
        self.learned_fixes = learned_fixes or LearnedFixesStore()
        self.translator = CommandTranslator(system_commands=system_commands)

    def plan_fix(self, user_message, os_type, intent_type="fix", max_commands=5):
        catalog_key = normalize_os_key(os_type)
        self.translator = CommandTranslator(
            system_commands=self.translator.system_commands,
            os_key=catalog_key,
        )

        candidates = []
        sources = []

        learned = self.learned_fixes.find_similar_fixes(user_message, os_type, limit=2)
        for lf in learned:
            for cmd in lf.get("commands", [])[:3]:
                candidates.append({
                    "command": cmd.get("command", ""),
                    "description": cmd.get("description", lf.get("issue_category", "Learned fix")),
                    "score": 100 + int(lf.get("success_count", 0) * 10),
                    "source": "learned_fixes",
                })
            sources.append("learned_fixes")

        similar = KnowledgeBase.find_similar_issues(user_message)
        if similar:
            top = similar[0]
            kb_cmds = KnowledgeBase.get_commands_for_issue(
                top["issue"], os_type, intent_type
            )
            for cmd in kb_cmds[:3]:
                candidates.append({
                    "command": cmd.get("command", ""),
                    "description": cmd.get("description", top["issue"]),
                    "score": 80 + int(top.get("confidence", 0) * 20),
                    "source": "knowledge_base",
                })
            sources.append("knowledge_base")

        root_cause = RootCauseAnalyzer.analyze_root_cause(user_message, os_type)
        category = root_cause.get("issue_category", "general")
        for cmd in root_cause.get("recommended_commands", [])[:4]:
            candidates.append({
                "command": cmd.get("command", ""),
                "description": cmd.get("description", category),
                "score": 70,
                "source": "root_cause",
            })
        sources.append("root_cause")

        if intent_type == "fix":
            for cmd in get_fixes_for_category(category, catalog_key, intent="fix")[:3]:
                candidates.append({
                    "command": cmd["command"],
                    "description": cmd["description"],
                    "score": 60,
                    "source": "catalog",
                    "fix_id": cmd.get("fix_id"),
                })
            sources.append("catalog")

        seen = set()
        ranked = []
        for item in sorted(candidates, key=lambda x: x["score"], reverse=True):
            key = item["command"].strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            ranked.append(item)
            if len(ranked) >= max_commands:
                break

        translated = self.translator.translate_commands(ranked)
        for i, cmd in enumerate(translated):
            if i < len(ranked):
                cmd["source"] = ranked[i].get("source")
                cmd["fix_id"] = ranked[i].get("fix_id")

        return {
            "commands": translated,
            "issue_category": category,
            "root_cause": root_cause,
            "sources": list(dict.fromkeys(sources)),
            "os_type": os_type,
        }
