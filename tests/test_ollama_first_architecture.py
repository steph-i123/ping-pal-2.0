#!/usr/bin/env python3
"""Mocked tests for Ollama-first AI architecture."""
from __future__ import annotations

import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.ai.base import HealthStatus, ProviderResponse, ToolCallRequest
from modules.ai.factory import create_provider
from modules.ai.tool_adapter import ToolSchemaAdapter
from modules.chat_handler import ChatHandler
from modules.pingpal_tools import PingpalToolRegistry
from modules.session_memory import session_memory
from modules.system_commands import SystemCommands
import config


class FakeProvider:
    name = "ollama"
    is_paid = False
    source = "local"
    model = "fake-model"

    def __init__(self):
        self.ready = True
        self.status = "ready"
        self.message = "ready"
        self.chat_impl = None
        self.calls = []

    def health_check(self):
        return HealthStatus(
            provider=self.name,
            model=self.model,
            reachable=self.ready,
            ready=self.ready,
            status=self.status,
            message=self.message,
            source="local",
        )

    def chat(self, messages, tools=None, system_prompt=None):
        self.calls.append({"messages": messages, "tools": tools, "system_prompt": system_prompt})
        if self.chat_impl:
            return self.chat_impl(messages, tools, system_prompt)
        return ProviderResponse(
            text="Local model reply about your computer.",
            provider=self.name,
            model=self.model,
            source="local",
        )


class TestOllamaFirstArchitecture(unittest.TestCase):
    def setUp(self):
        self.handler = ChatHandler()
        self.handler.tools = PingpalToolRegistry()
        self.fake = FakeProvider()
        self.handler.provider = self.fake
        self.handler.openai = self.fake

    def test_01_normal_local_model_response(self):
        result = self.handler.process_message("What is RAM?", "darwin", str(uuid.uuid4()))
        self.assertEqual(result["response_path"], "model_text")
        self.assertTrue(result["model_request_attempted"])
        self.assertEqual(result["provider_source"], "local")
        self.assertFalse(result["hardcoded_answer_used"])
        self.assertIn("computer", result["response"].lower())

    def test_02_multi_turn_context(self):
        sid = str(uuid.uuid4())
        self.handler.chat_database.create_session(sid, "darwin")
        self.handler.chat_database.store_message(
            sid, "My printer won’t print.", "Is it USB or Wi-Fi?", "darwin", "troubleshooting"
        )

        def chat_impl(messages, tools, system_prompt):
            joined = " ".join(m["content"] for m in messages)
            self.assertIn("printer", joined.lower())
            self.assertIn("Wi-Fi", joined)
            return ProviderResponse(
                text="Got it — Wi-Fi printers often go offline; I can check printer status.",
                provider="ollama",
                model="fake",
                source="local",
            )

        self.fake.chat_impl = chat_impl
        result = self.handler.process_message("Wi-Fi", "darwin", sid)
        self.assertEqual(result["response_path"], "model_text")
        self.assertIn("Wi-Fi", result["response"])

    def test_03_valid_readonly_tool_request(self):
        self.fake.chat_impl = lambda m, t, s: ProviderResponse(
            text="I can check disk space without changing anything. Want me to run it?",
            tool_calls=[ToolCallRequest(name="check_disk_space", arguments={})],
            provider="ollama",
            source="local",
        )
        sid = str(uuid.uuid4())
        result = self.handler.process_message("Is my disk full?", "darwin", sid)
        self.assertTrue(result["tool_requested"])
        self.assertTrue(result["approval_required"])
        self.assertIn("check_disk_space", result["pending_tools"])

    def test_04_system_changing_tool_requires_approval(self):
        self.fake.chat_impl = lambda m, t, s: ProviderResponse(
            text="Flushing DNS can help. It resets cached lookups. Should I run it?",
            tool_calls=[ToolCallRequest(name="flush_dns_cache", arguments={})],
            provider="ollama",
            source="local",
        )
        sid = str(uuid.uuid4())
        result = self.handler.process_message("dns acting weird", "darwin", sid)
        self.assertTrue(result["approval_required"])
        self.assertTrue(self.handler.tools.requires_approval("flush_dns_cache"))
        self.assertFalse(self.handler.tools.is_read_only("flush_dns_cache"))

    def test_05_user_approves_yeah_do_it(self):
        sid = str(uuid.uuid4())
        session_memory.set_pending_approval(
            sid,
            {
                "tools": [
                    {
                        "call_id": "c1",
                        "name": "check_memory_usage",
                        "arguments": {},
                        "read_only": True,
                        "approval_required": True,
                    }
                ]
            },
        )
        self.fake.chat_impl = lambda m, t, s: ProviderResponse(
            text="Memory looks fine at a healthy level.",
            provider="ollama",
            source="local",
        )
        with patch.object(
            self.handler.tools,
            "execute",
            return_value={
                "success": True,
                "operation": "check_memory_usage",
                "percent_used": 40,
                "warnings": [],
                "read_only": True,
            },
        ) as exe:
            result = self.handler.process_message("yeah do it", "darwin", sid)
            exe.assert_called()
        self.assertIn(
            result["response_path"],
            ("tool_executed_explained", "tool_executed_next_offer"),
        )
        self.assertTrue(result["approval_granted"])

    def test_06_user_cancels_nah_leave_it(self):
        sid = str(uuid.uuid4())
        session_memory.set_pending_approval(
            sid,
            {
                "tools": [
                    {
                        "name": "clear_user_temp_files",
                        "arguments": {},
                        "read_only": False,
                        "approval_required": True,
                    }
                ]
            },
        )
        result = self.handler.process_message("nah leave it", "darwin", sid)
        self.assertEqual(result["response_path"], "approval_denied")
        self.assertIsNone(session_memory.get_pending_approval(sid))

    def test_07_unknown_tool_rejected(self):
        registry = PingpalToolRegistry()
        bad = registry.execute("not_a_real_tool", {})
        self.assertFalse(bad["success"])
        adapter = ToolSchemaAdapter({"check_disk_space"})
        _, calls, err = adapter.parse(
            '{"response_type":"tool_request","tool_name":"rm_everything","arguments":{}}'
        )
        self.assertEqual(calls, [])
        self.assertIn("unknown tool", err.lower())

    def test_08_arbitrary_shell_rejected(self):
        registry = PingpalToolRegistry()
        self.assertNotIn(
            "execute_shell_command",
            {t["name"] for t in registry.openai_tools()},
        )
        adapter = ToolSchemaAdapter({"check_disk_space"})
        _, calls, err = adapter.parse(
            '{"response_type":"tool_request","tool_name":"check_disk_space",'
            '"arguments":{},"command":"rm -rf /"}'
        )
        self.assertEqual(calls, [])
        self.assertIsNotNone(err)

    def test_09_ollama_not_running(self):
        self.fake.ready = False
        self.fake.status = "not_running"
        self.fake.message = (
            "Pingpal’s local AI service is not running. Start Ollama and try again. "
            "The built-in Quick Tools are still available."
        )
        result = self.handler.process_message("hello", "darwin", str(uuid.uuid4()))
        self.assertIn("not running", result["response"].lower())
        self.assertNotIn("no internet connection", result["response"].lower())

    def test_10_configured_model_missing(self):
        self.fake.ready = False
        self.fake.status = "model_missing"
        self.fake.message = (
            "The selected local AI model has not been installed yet. Install the "
            "configured model before using conversational support."
        )
        result = self.handler.process_message("hi", "darwin", str(uuid.uuid4()))
        self.assertIn("has not been installed", result["response"].lower())

    def test_11_invalid_model_json(self):
        adapter = ToolSchemaAdapter({"check_disk_space"})
        _, calls, err = adapter.parse('{"response_type":"tool_request"}')
        self.assertEqual(calls, [])
        self.assertIsNotNone(err)

    def test_12_provider_timeout(self):
        self.fake.chat_impl = lambda m, t, s: ProviderResponse(
            provider="ollama",
            source="local",
            error_code="timeout",
            error_message=(
                "The local AI model took too long to respond. Try again, or use a smaller model."
            ),
        )
        # Force health ready so chat path is used
        result = self.handler.process_message("why is my pc slow", "darwin", str(uuid.uuid4()))
        self.assertIn("took too long", result["response"].lower())

    def test_13_cloud_provider_disabled(self):
        with patch.object(config.Config, "ALLOW_PAID_PROVIDER", False):
            with patch.object(config.Config, "AI_PROVIDER", "openai"):
                provider = create_provider()
                health = provider.health_check()
                self.assertFalse(health.ready)
                self.assertEqual(health.status, "paid_blocked")
                response = provider.chat([{"role": "user", "content": "hi"}])
                self.assertEqual(response.error_code, "paid_blocked")

    def test_14_paid_fallback_blocked(self):
        with patch.object(config.Config, "ALLOW_PAID_PROVIDER", False):
            with patch.object(config.Config, "AI_PROVIDER", "openai"):
                with patch.object(config.Config, "AI_FALLBACK_PROVIDER", "none"):
                    provider = create_provider()
                    response = provider.chat([{"role": "user", "content": "hi"}])
                    self.assertEqual(response.error_code, "paid_blocked")
                    self.assertIn("will not call", response.error_message.lower())

    def test_15_quick_tool_works_without_ai(self):
        self.fake.ready = False
        self.fake.status = "not_running"
        self.fake.message = "not running"
        # Direct local execution path
        sc = SystemCommands()
        result = sc.execute_command("hostname")
        self.assertTrue(result.get("success") or result.get("output") is not None)
        explain = self.handler.explain_quick_tool_result(
            command="hostname",
            result=result,
            session_id=str(uuid.uuid4()),
        )
        self.assertEqual(explain["explanation_source"], "local_parser")
        self.assertFalse(explain["ai_available"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
