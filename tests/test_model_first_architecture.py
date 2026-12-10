#!/usr/bin/env python3
"""
Structural tests for model-first chat (mocked OpenAI).

These verify routing, approval, and tool loops without requiring API quota.
Live API results are recorded separately when the key has billing access.
"""
from __future__ import annotations

import json
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.chat_handler import ChatHandler
from modules.pingpal_tools import PingpalToolRegistry
from modules.session_memory import session_memory


def _text_response(text: str, response_id: str = "resp_text"):
    return SimpleNamespace(
        id=response_id,
        status="completed",
        output_text=text,
        output=[
            SimpleNamespace(
                type="message",
                content=[SimpleNamespace(type="output_text", text=text)],
            )
        ],
    )


def _tool_response(name: str, text: str = "", call_id: str = "call_1", args: str = "{}"):
    items = []
    if text:
        items.append(
            SimpleNamespace(
                type="message",
                content=[SimpleNamespace(type="output_text", text=text)],
            )
        )
    items.append(
        SimpleNamespace(
            type="function_call",
            call_id=call_id,
            name=name,
            arguments=args,
        )
    )
    return SimpleNamespace(
        id="resp_tool",
        status="completed",
        output_text=text,
        output=items,
    )


class TestModelFirstArchitecture(unittest.TestCase):
    def setUp(self):
        self.handler = ChatHandler()
        self.handler.tools = PingpalToolRegistry()
        # Force "configured" path
        self.handler.openai = MagicMock()
        self.handler.openai.is_configured = True
        self.handler.client = object()

    def test_informational_goes_to_model_not_hardcoded_setup(self):
        self.handler.openai.create_response.return_value = _text_response(
            "To set up a new desktop, connect power and display, then install updates and your accounts."
        )
        sid = str(uuid.uuid4())
        result = self.handler.process_message(
            "How do I set up a new desktop?", "darwin", sid
        )
        self.assertTrue(result["model_request_attempted"])
        self.assertEqual(result["response_path"], "model_text")
        self.assertFalse(result["hardcoded_answer_used"])
        self.assertNotIn("What would you like me to fix", result["response"])
        self.assertIn("desktop", result["response"].lower())
        self.handler.openai.create_response.assert_called()

    def test_short_follow_up_uses_history(self):
        sid = str(uuid.uuid4())
        # Seed history via database
        self.handler.chat_database.create_session(sid, "darwin")
        self.handler.chat_database.store_message(
            sid,
            "My printer won’t print.",
            "Is it connected by USB or Wi-Fi?",
            "darwin",
            "troubleshooting",
        )
        self.handler.openai.create_response.return_value = _text_response(
            "Thanks — since it’s on Wi-Fi, let’s check whether the printer is reachable on the network."
        )
        result = self.handler.process_message("Wi-Fi.", "darwin", sid)
        self.assertEqual(result["response_path"], "model_text")
        self.assertNotIn("What can I help you with", result["response"])
        # Ensure history was sent (more than just current message)
        kwargs = self.handler.openai.create_response.call_args.kwargs
        items = kwargs["input_items"]
        user_texts = []
        for item in items:
            if item.get("role") == "user":
                for block in item.get("content") or []:
                    user_texts.append(block.get("text", ""))
        self.assertTrue(any("printer" in t.lower() for t in user_texts))
        self.assertTrue(any(t.strip().lower().startswith("wi-fi") for t in user_texts))

    def test_unclear_slang_still_calls_model(self):
        self.handler.openai.create_response.return_value = _text_response(
            "Sure — tell me what’s broken: Wi-Fi, printer, speed, or something else?"
        )
        result = self.handler.process_message("can u fix this", "darwin", str(uuid.uuid4()))
        self.assertEqual(result["response_path"], "model_text")
        self.assertTrue(result["model_request_attempted"])
        # Must not be the old coach dead-end as the sole response path
        self.assertNotEqual(result.get("conversation_mode"), "ask")

    def test_tool_request_requires_approval(self):
        sid = str(uuid.uuid4())
        self.handler.openai.create_response.return_value = _tool_response(
            "run_full_network_diagnostic",
            text="I can run a full network diagnostic. It only reads settings. Want me to run it?",
        )
        result = self.handler.process_message(
            "Internet works on my phone but not my laptop.", "darwin", sid
        )
        self.assertTrue(result["tool_requested"])
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["response_path"], "awaiting_tool_approval")
        self.assertIn("run_full_network_diagnostic", result["pending_tools"])
        pending = session_memory.get_pending_approval(sid)
        self.assertIsNotNone(pending)

    def test_approval_executes_tool_and_explains(self):
        sid = str(uuid.uuid4())
        session_memory.set_pending_approval(
            sid,
            {
                "tools": [
                    {
                        "call_id": "call_1",
                        "name": "test_internet_connectivity",
                        "arguments": {},
                        "read_only": True,
                        "approval_required": True,
                    }
                ],
                "response_id": "resp_prior",
            },
        )
        self.handler.openai.create_response.return_value = _text_response(
            "Your laptop can reach the internet over HTTP, and DNS is working. "
            "Next we could flush DNS if pages still fail to load. Want me to?"
        )
        with patch.object(
            self.handler.tools,
            "execute",
            return_value={
                "success": True,
                "operation": "test_internet_connectivity",
                "local_network": True,
                "gateway_reachable": True,
                "dns_working": True,
                "internet_http_reachable": True,
                "packet_loss_percent": 0,
                "latency_ms": 20,
                "warnings": [],
                "read_only": True,
            },
        ) as exec_mock:
            result = self.handler.process_message("yea do it", "darwin", sid)
            exec_mock.assert_called()
        self.assertEqual(result["response_path"], "tool_executed_explained")
        self.assertTrue(result.get("approval_granted"))
        self.assertFalse(result["hardcoded_answer_used"])
        self.assertIn("DNS", result["response"])

    def test_denial_cancels_pending(self):
        sid = str(uuid.uuid4())
        session_memory.set_pending_approval(
            sid,
            {
                "tools": [
                    {
                        "call_id": "c1",
                        "name": "flush_dns_cache",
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

    def test_tools_are_allowlisted_only(self):
        registry = PingpalToolRegistry()
        names = {t["name"] for t in registry.openai_tools()}
        self.assertIn("get_system_info", names)
        self.assertIn("flush_dns_cache", names)
        self.assertNotIn("execute_shell_command", names)
        bad = registry.execute("execute_shell_command", {"command": "rm -rf /"})
        self.assertFalse(bad["success"])

    def test_no_ask_local_path_for_troubleshooting(self):
        self.handler.openai.create_response.return_value = _text_response(
            "Loud fans usually mean heat or high CPU. Is the laptop hot, and does it happen at idle or only under load?"
        )
        result = self.handler.process_message(
            "Why does my laptop fan get loud?", "darwin", str(uuid.uuid4())
        )
        self.assertNotEqual(result["response_path"], "ask_local")
        self.assertEqual(result["response_path"], "model_text")


class TestLiveApiStatus(unittest.TestCase):
    """Record whether the live API is usable; do not fake success."""

    def test_live_quota_or_success(self):
        import os
        if os.environ.get("PINGPAL_SKIP_LIVE_AI", "1") == "1":
            self.skipTest("Set PINGPAL_SKIP_LIVE_AI=0 to probe live OpenAI quota")

        from modules.openai_service import OpenAIService

        svc = OpenAIService()
        svc.max_retries = 0
        if not svc.is_configured:
            self.skipTest("API key not configured")
        try:
            response = svc.create_response(
                input_items=[
                    {
                        "role": "user",
                        "content": [{"type": "input_text", "text": "Reply with exactly: pong"}],
                    }
                ],
                instructions="Be terse.",
            )
            text = OpenAIService.extract_text(response)
            print("LIVE_API_OK:", text[:80])
            self.assertTrue(bool(text))
        except Exception as exc:
            print("LIVE_API_UNAVAILABLE:", type(exc).__name__, str(exc)[:180])
            self.assertIn(
                type(exc).__name__,
                {"RateLimitError", "AuthenticationError", "APIError", "APIConnectionError", "APIStatusError"},
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
