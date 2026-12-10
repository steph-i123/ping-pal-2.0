#!/usr/bin/env python3
"""Tests for stuck detection and local-first escalation."""
from __future__ import annotations

import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.ai.base import HealthStatus, ProviderResponse
from modules.chat_handler import ChatHandler
from modules.escalation import Escalation
from modules.fix_loop import FixLoop
from modules.pingpal_tools import PingpalToolRegistry
from modules.session_memory import session_memory
import config


class FakeProvider:
    name = "ollama"
    is_paid = False
    source = "local"
    model = "fake"

    def health_check(self):
        return HealthStatus(
            provider=self.name,
            model=self.model,
            reachable=True,
            ready=True,
            status="ready",
            message="ready",
            source="local",
        )

    def chat(self, messages, tools=None, system_prompt=None):
        return ProviderResponse(
            text="Local explanation of the check.",
            provider=self.name,
            model=self.model,
            source="local",
        )


class TestEscalationHelpers(unittest.TestCase):
    def test_still_broken_phrases(self):
        self.assertTrue(Escalation.is_still_broken("that didn't work"))
        self.assertTrue(Escalation.is_still_broken("still slow"))
        self.assertTrue(Escalation.is_still_broken("same problem"))
        self.assertFalse(Escalation.is_still_broken("check my disk please"))

    def test_cloud_off_by_default(self):
        self.assertFalse(config.Config.CLOUD_ESCALATION_ENABLED)
        self.assertFalse(Escalation.cloud_available())

    def test_detect_stuck_user_still_broken(self):
        memory = {
            "active_issue": "computer is slow",
            "completed_diagnostics": ["check_memory_usage"],
            "stuck_count": 0,
        }
        stuck = Escalation.detect_stuck(memory, user_says_still_broken=True)
        self.assertTrue(stuck["stuck"])
        self.assertEqual(stuck["reason"], "user_still_broken")
        self.assertTrue(stuck["remaining_tools"])

    def test_detect_stuck_tools_exhausted(self):
        memory = {
            "active_issue": "disk is full",
            "completed_diagnostics": [
                "check_disk_space",
                "clear_user_temp_files",
                "get_system_info",
            ],
            "stuck_count": 0,
        }
        stuck = Escalation.detect_stuck(
            memory,
            verification={"notes": [], "next_tools": [], "issue_resolved_hint": False},
            just_finished_tools=True,
        )
        self.assertTrue(stuck["stuck"])

    def test_format_local_stuck_offers_next_tool(self):
        memory = {
            "active_issue": "computer is slow",
            "completed_diagnostics": ["check_memory_usage"],
            "stuck_count": 1,
        }
        stuck = Escalation.detect_stuck(memory, user_says_still_broken=True)
        step = Escalation.format_local_stuck(
            "still slow", "darwin", memory, stuck
        )
        self.assertEqual(step["kind"], "tool_offer")
        self.assertTrue(step["recommendations"])
        self.assertIn("Would you like me to run it?", step["text"])

    def test_format_local_stuck_diy_when_exhausted_no_cloud(self):
        memory = {
            "active_issue": "computer is slow",
            "completed_diagnostics": list(
                {
                    "check_memory_usage",
                    "check_cpu_usage",
                    "list_high_resource_processes",
                    "check_disk_space",
                    "clear_user_temp_files",
                }
            ),
            "stuck_count": 2,
        }
        stuck = {
            "stuck": True,
            "reason": "tools_exhausted_or_no_next",
            "remaining_tools": [],
            "category": "slow",
            "stuck_count": 2,
        }
        with patch(
            "modules.howto_search.search_howto",
            return_value={
                "query": "how to fix",
                "videos": [],
                "youtube_search": "https://www.youtube.com/results?search_query=how+to+fix",
                "web_search": "https://duckduckgo.com/?q=how+to+fix",
            },
        ):
            step = Escalation.format_local_stuck("still broken", "darwin", memory, stuck)
        self.assertEqual(step["kind"], "diy")
        self.assertFalse(step["offer_cloud"])
        self.assertIn("local-first", step["text"].lower())

    def test_sanitize_strips_tool_json(self):
        raw = (
            '{"response_type":"tool_request","tool_name":"check_disk_space"}\n\n'
            "I can help with disk space."
        )
        cleaned = FixLoop.sanitize_model_text(raw)
        self.assertNotIn("response_type", cleaned)
        self.assertIn("disk space", cleaned.lower())


class TestEscalationChatIntegration(unittest.TestCase):
    def setUp(self):
        self.handler = ChatHandler()
        self.handler.tools = PingpalToolRegistry()
        self.fake = FakeProvider()
        self.handler.provider = self.fake
        self.handler.openai = self.fake

    def test_still_broken_offers_next_local_tool(self):
        sid = str(uuid.uuid4())
        session_memory.update(
            sid,
            active_issue="My computer is really slow",
            completed_diagnostics=["check_memory_usage"],
            stuck_count=0,
        )
        result = self.handler.process_message("that didn't work", "darwin", sid)
        self.assertTrue(result["escalation"])
        self.assertEqual(result["response_path"], "local_escalation_tool_offer")
        self.assertTrue(result["approval_required"])
        self.assertTrue(result["pending_tools"])
        self.assertNotIn("openai", (result.get("response") or "").lower())

    def test_cloud_stays_blocked_when_flags_off(self):
        sid = str(uuid.uuid4())
        session_memory.update(
            sid,
            active_issue="slow pc",
            completed_diagnostics=[
                "check_memory_usage",
                "check_cpu_usage",
                "list_high_resource_processes",
                "check_disk_space",
                "clear_user_temp_files",
            ],
            cloud_escalation_pending=True,
        )
        result = self.handler.process_message("escalate", "darwin", sid)
        self.assertEqual(result["response_path"], "cloud_escalation_blocked")
        self.assertIn("CLOUD_ESCALATION", result["response"])
        self.assertIn("local-first", result["response"].lower())


if __name__ == "__main__":
    unittest.main()
