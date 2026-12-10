#!/usr/bin/env python3
"""Unit and mocked integration tests for the Fix Loop."""
from __future__ import annotations

import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.ai.base import HealthStatus, ProviderResponse, ToolCallRequest
from modules.app_resolver import discover_installed_applications
from modules.chat_handler import ChatHandler
from modules.fix_loop import FixLoop
from modules.pingpal_tools import PingpalToolRegistry
from modules.session_memory import session_memory


class FakeProvider:
    name = "ollama"
    is_paid = False
    source = "local"
    model = "fake-model"

    def __init__(self):
        self.ready = True
        self.chat_impl = None
        self.calls = []

    def health_check(self):
        return HealthStatus(
            provider=self.name,
            model=self.model,
            reachable=True,
            ready=self.ready,
            status="ready",
            message="ready",
            source="local",
        )

    def chat(self, messages, tools=None, system_prompt=None):
        self.calls.append({"messages": messages, "tools": tools})
        if self.chat_impl:
            return self.chat_impl(messages, tools, system_prompt)
        return ProviderResponse(
            text="Sounds frustrating. Let's look into it.",
            provider=self.name,
            model=self.model,
            source="local",
        )


class TestFixLoopHelpers(unittest.TestCase):
    def test_classify_slow_disk_network_printer(self):
        self.assertEqual(FixLoop.classify_issue("My laptop is mad slow today"), "slow")
        self.assertEqual(FixLoop.classify_issue("I'm out of disk space"), "disk")
        self.assertEqual(FixLoop.classify_issue("WiFi keeps dropping"), "wifi")
        self.assertEqual(FixLoop.classify_issue("No internet on my computer"), "network")
        self.assertEqual(FixLoop.classify_issue("Printer is offline again"), "printer")
        self.assertEqual(FixLoop.classify_issue("Clear the junk files please"), "junk")

    def test_classify_broader_issues(self):
        self.assertEqual(FixLoop.classify_issue("I have no sound from my headphones"), "audio")
        self.assertEqual(FixLoop.classify_issue("My Bluetooth mouse won't connect"), "bluetooth")
        self.assertEqual(FixLoop.classify_issue("External monitor is blank"), "display")
        self.assertEqual(FixLoop.classify_issue("Battery drains insanely fast"), "battery")
        self.assertEqual(FixLoop.classify_issue("Chrome keeps crashing with many tabs"), "browser")
        self.assertEqual(FixLoop.classify_issue("chrome is freezing"), "frozen_app")
        installed = discover_installed_applications(refresh=True)
        self.assertTrue(installed)
        sample = installed[0]["display_name"]
        self.assertEqual(FixLoop.classify_issue(f"{sample} is not responding"), "frozen_app")
        self.assertEqual(FixLoop.classify_issue("Webcam not working in Zoom"), "camera")

    def test_vague_ask_is_not_demo_menu(self):
        ask = FixLoop.assess_clarification("help me")
        self.assertEqual(ask["mode"], "ask")
        q = " ".join(ask.get("questions") or []).lower()
        self.assertNotIn("slow performance, no internet", q)
        self.assertIn("going wrong", q)

    def test_greeting_is_chat_not_interview(self):
        hello = FixLoop.assess_clarification("hello")
        self.assertEqual(hello["mode"], "chat")
        self.assertEqual(hello["reason"], "greeting")
        thanks = FixLoop.assess_clarification("thanks!")
        self.assertEqual(thanks["mode"], "chat")
        self.assertEqual(thanks["reason"], "casual")
        joke = FixLoop.assess_clarification("tell me a joke")
        self.assertEqual(joke["mode"], "chat")
        weather = FixLoop.assess_clarification("how's your day going")
        self.assertEqual(weather["mode"], "chat")

    def test_greeting_chat_integration(self):
        provider = FakeProvider()
        handler = ChatHandler()
        handler.provider = provider
        handler.tools = PingpalToolRegistry()
        sid = str(uuid.uuid4())
        result = handler.process_message("hello", "darwin", sid)
        self.assertEqual(result["response_path"], "model_text")
        self.assertNotIn("going wrong in one sentence", result["response"].lower())
        self.assertFalse(result.get("approval_required"))

    def test_recommend_tools_for_audio(self):
        recs = FixLoop.recommend_tools("no sound from speakers", max_tools=2)
        self.assertTrue(recs)
        self.assertEqual(recs[0]["category"], "audio")

    def test_classify_frozen_app_not_whole_computer(self):
        self.assertEqual(FixLoop.classify_issue("Chrome is frozen"), "frozen_app")
        self.assertEqual(FixLoop.classify_issue("my computer is frozen"), "slow")
        self.assertEqual(FixLoop.classify_issue("an app is not responding"), "frozen_app")
        self.assertEqual(FixLoop.classify_issue("restart slack"), "frozen_app")

    def test_classify_power_user_open_tab_command(self):
        self.assertEqual(FixLoop.classify_issue("open safari"), "launch_app")
        self.assertEqual(FixLoop.classify_issue("open a new tab"), "open_tab")
        self.assertEqual(FixLoop.classify_issue("open a new tab on safari"), "open_tab")
        self.assertEqual(FixLoop.classify_issue("open a new safari window"), "new_window")
        self.assertEqual(FixLoop.classify_issue("open settings"), "launch_app")
        self.assertEqual(FixLoop.classify_issue("fire up terminal"), "launch_app")
        self.assertEqual(FixLoop.classify_issue("close Notes"), "close_app")
        self.assertEqual(FixLoop.classify_issue("run `ping google.com`"), "run_command")
        self.assertEqual(FixLoop.assess_clarification("open chrome")["mode"], "act")
        self.assertEqual(FixLoop.assess_clarification("open settings")["mode"], "act")
        self.assertEqual(FixLoop.assess_clarification("close Notes")["mode"], "act")

    def test_recommend_open_app_and_command(self):
        recs = FixLoop.recommend_tools("open safari", max_tools=1)
        self.assertEqual(recs[0]["name"], "open_application")
        self.assertTrue(recs[0]["arguments"].get("app_name"))
        generic = FixLoop.recommend_tools("open app called Figma Beta", max_tools=1)
        self.assertEqual(generic[0]["name"], "open_application")
        self.assertEqual(generic[0]["arguments"].get("app_name"), "Figma Beta")
        cmd = FixLoop.recommend_tools("run `df -h`", max_tools=1)
        self.assertEqual(cmd[0]["name"], "run_user_command")
        self.assertEqual(cmd[0]["arguments"].get("command"), "df -h")
        tab = FixLoop.recommend_tools("open a new tab in chrome", max_tools=1)
        self.assertEqual(tab[0]["name"], "open_browser_tab")
        window = FixLoop.recommend_tools("open a new safari window", max_tools=1)
        self.assertEqual(window[0]["name"], "open_application")
        self.assertTrue(window[0]["arguments"].get("new_window"))
        settings = FixLoop.recommend_tools("open settings", max_tools=1)
        self.assertEqual(settings[0]["arguments"].get("app_name"), "System Settings")
        close = FixLoop.recommend_tools("close Notes", max_tools=1)
        self.assertEqual(close[0]["name"], "close_application")

    def test_recommend_restart_passes_app_name(self):
        recs = FixLoop.recommend_tools("Chrome is frozen", max_tools=2)
        names = [r["name"] for r in recs]
        self.assertIn("restart_application", names)
        restart = next(r for r in recs if r["name"] == "restart_application")
        self.assertFalse(restart["read_only"])
        self.assertIn("app_name", restart["arguments"])
        pending = FixLoop.recommendations_to_pending(recs)
        restart_pending = next(p for p in pending if p["name"] == "restart_application")
        self.assertTrue(restart_pending["arguments"].get("app_name"))

    def test_recommend_printer_includes_queue_clear(self):
        recs = FixLoop.recommend_tools("printer is stuck in the queue", max_tools=3)
        names = [r["name"] for r in recs]
        self.assertIn("check_printer_status", names)
        self.assertTrue(
            "clear_print_queue" in names or "check_print_queue" in names
        )
        self.assertNotIn("restart_print_service", names)

    def test_recommend_skips_diy_only_network_tools(self):
        wifi = FixLoop.recommend_tools("wifi keeps dropping", max_tools=5)
        net = FixLoop.recommend_tools("no internet", max_tools=8)
        names = [r["name"] for r in wifi] + [r["name"] for r in net]
        self.assertNotIn("renew_network_lease", names)
        self.assertTrue(any(n == "flush_dns_cache" or n.startswith("test_") or n.startswith("check_") or n.startswith("run_") for n in names))

    def test_frozen_app_without_name_asks(self):
        ask = FixLoop.assess_clarification("an app is frozen")
        self.assertEqual(ask["mode"], "ask_then_act")
        self.assertEqual(ask["category"], "frozen_app")
        self.assertIn("which app", " ".join(ask.get("questions") or []).lower())

    def test_diy_includes_howto_links_without_live_search(self):
        fake = {
            "query": "how to fix Chrome is frozen Mac",
            "videos": [{"title": "Fix frozen Chrome", "url": "https://www.youtube.com/watch?v=abcdefghijk"}],
            "youtube_search": "https://www.youtube.com/results?search_query=how+to+fix",
            "web_search": "https://duckduckgo.com/?q=how+to+fix",
        }
        with patch("modules.howto_search.search_howto", return_value=fake):
            text = FixLoop.format_diy("Chrome is frozen", "darwin", reason="unavailable")
        self.assertIn("Watch someone do it", text)
        self.assertIn("Fix frozen Chrome", text)
        self.assertIn("youtube.com", text.lower())

    def test_verify_failed_restart_does_not_claim_success(self):
        verification = FixLoop.verify_results(
            [
                {
                    "name": "restart_application",
                    "result": {
                        "success": False,
                        "app_name": "Chrome",
                        "error": "Could not find a running app matching “Chrome”.",
                    },
                }
            ]
        )
        self.assertTrue(any("could not" in n.lower() for n in verification["notes"]))
        self.assertFalse(verification.get("issue_resolved_hint"))

    def test_recommend_tools_for_slow(self):
        recs = FixLoop.recommend_tools("computer is so slow", max_tools=2)
        self.assertTrue(recs)
        self.assertEqual(recs[0]["name"], "check_memory_usage")
        self.assertIn("check_cpu_usage", [r["name"] for r in recs])

    def test_recommend_skips_completed(self):
        recs = FixLoop.recommend_tools(
            "computer is so slow",
            completed=["check_memory_usage", "check_cpu_usage"],
            max_tools=2,
        )
        names = [r["name"] for r in recs]
        self.assertNotIn("check_memory_usage", names)
        self.assertIn("list_high_resource_processes", names)

    def test_diy_rejected_has_numbered_steps(self):
        text = FixLoop.format_diy(
            "My computer is slow",
            "darwin",
            reason="rejected",
            pending_tools=["clear_user_temp_files"],
            include_howto=False,
        )
        self.assertIn("will not run", text.lower())
        self.assertIn("1.", text)
        self.assertIn("2.", text)
        self.assertIn("Disk Space", text)
        self.assertIn("clear user temp files", text.lower())

    def test_diy_unsafe_and_no_tool(self):
        unsafe = FixLoop.format_diy("wifi broken", "windows", reason="unsafe", include_howto=False)
        self.assertIn("allowlist", unsafe.lower())
        no_tool = FixLoop.format_diy("weird glitch", "linux", reason="no_tool", include_howto=False)
        self.assertIn("1.", no_tool)

    def test_verify_disk_full_suggests_temp_clear(self):
        verification = FixLoop.verify_results(
            [
                {
                    "name": "check_disk_space",
                    "result": {
                        "success": True,
                        "percent_used": 95,
                        "mount_point": "/",
                    },
                }
            ]
        )
        self.assertTrue(any("95%" in n for n in verification["notes"]))
        self.assertIn("clear_user_temp_files", verification["next_tools"])

    def test_verify_secondary_volume_full(self):
        verification = FixLoop.verify_results(
            [
                {
                    "name": "check_disk_space",
                    "result": {
                        "success": True,
                        "percent_used": 8.0,
                        "mount_point": "/",
                        "warnings": ["/Volumes/Ollama is 91.7% full"],
                        "volumes": [
                            {"mount_point": "/", "percent_used": 8.0},
                            {"mount_point": "/Volumes/Ollama", "percent_used": 91.7},
                        ],
                    },
                }
            ]
        )
        self.assertIn("clear_user_temp_files", verification["next_tools"])
        self.assertTrue(any("Ollama" in n for n in verification["notes"]))

    def test_verify_dns_fail_suggests_flush(self):
        verification = FixLoop.verify_results(
            [
                {
                    "name": "test_dns_resolution",
                    "result": {"success": True, "resolved": False},
                }
            ]
        )
        self.assertIn("flush_dns_cache", verification["next_tools"])

    def test_append_verification(self):
        text = FixLoop.append_verification(
            "Disk looks tight.",
            {"notes": ["Disk is 95% full."], "next_tools": ["clear_user_temp_files"]},
        )
        self.assertIn("Verification", text)
        self.assertIn("95%", text)
        self.assertIn("clear user temp files", text.lower())

    def test_build_tool_offer(self):
        offer = FixLoop.build_tool_offer(
            [
                {
                    "name": "check_memory_usage",
                    "reason": "Checking memory usage.",
                    "read_only": True,
                }
            ]
        )
        self.assertIn("check memory usage", offer.lower())
        self.assertIn("Would you like me to run it?", offer)

    def test_clarification_act_on_clear_slow(self):
        a = FixLoop.assess_clarification("My computer is really slow and keeps freezing")
        self.assertEqual(a["mode"], "act")
        self.assertEqual(a["max_questions"], 0)
        self.assertEqual(a["category"], "slow")

    def test_clarification_act_on_disk_and_junk(self):
        self.assertEqual(FixLoop.assess_clarification("disk is full")["mode"], "act")
        self.assertEqual(FixLoop.assess_clarification("clear the junk files")["mode"], "act")
        self.assertEqual(FixLoop.assess_clarification("flush dns please")["mode"], "act")

    def test_clarification_ask_when_vague(self):
        a = FixLoop.assess_clarification("something is wrong")
        self.assertEqual(a["mode"], "ask")
        self.assertEqual(a["max_questions"], 1)
        self.assertTrue(a["questions"])

    def test_clarification_ask_help_me(self):
        a = FixLoop.assess_clarification("help me")
        self.assertEqual(a["mode"], "ask")

    def test_clarification_ask_then_act_network_branch(self):
        a = FixLoop.assess_clarification("I can't connect")
        self.assertIn(a["mode"], ("ask_then_act", "ask", "act"))
        # "can't connect" hits network category via can't connect pattern... 
        # actually "can't connect" matches network pattern. Without wifi context → ask_then_act
        self.assertEqual(a["mode"], "ask_then_act")
        self.assertEqual(a["max_questions"], 1)

    def test_clarification_act_when_network_has_context(self):
        a = FixLoop.assess_clarification("No internet but my phone works on wifi")
        self.assertEqual(a["mode"], "act")

    def test_clarification_skips_when_diagnostics_done(self):
        a = FixLoop.assess_clarification(
            "still broken", completed=["check_memory_usage"]
        )
        self.assertEqual(a["mode"], "act")

    def test_strip_interview_fluff(self):
        fluff = (
            "I'd be happy to help you troubleshoot the issue.\n\n"
            "To start, I'll ask a few questions:\n"
            "1. Can you tell me what kind of tasks do you usually do?\n"
            "2. Have you installed new software?"
        )
        self.assertEqual(FixLoop.strip_interview_fluff(fluff), "")
        self.assertEqual(
            FixLoop.strip_interview_fluff("Your disk looks low. Want me to check?"),
            "Your disk looks low. Want me to check?",
        )


class TestFixLoopChatIntegration(unittest.TestCase):
    def setUp(self):
        self.handler = ChatHandler()
        self.handler.tools = PingpalToolRegistry()
        self.fake = FakeProvider()
        self.handler.provider = self.fake
        self.handler.openai = self.fake
        self.howto_patch = patch(
            "modules.howto_search.search_howto",
            return_value={
                "query": "how to fix",
                "videos": [],
                "youtube_search": "https://www.youtube.com/results?search_query=how+to+fix",
                "web_search": "https://duckduckgo.com/?q=how+to+fix",
            },
        )
        self.howto_patch.start()
        self.addCleanup(self.howto_patch.stop)

    def test_denial_returns_detailed_diy(self):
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
                ],
                "prior_user_message": "Clear the junk, my disk is full",
            },
        )
        result = self.handler.process_message("nah leave it", "darwin", sid)
        self.assertEqual(result["response_path"], "approval_denied")
        self.assertIsNone(session_memory.get_pending_approval(sid))
        self.assertIn("1.", result["response"])
        self.assertIn("Trash", result["response"])
        self.assertNotEqual(
            result["response"],
            "Okay — I will not run that. Tell me if you would like a different check.",
        )

    def test_diagnostic_silent_model_offers_tools(self):
        """Model chats without tools on a diagnostic issue → Fix Loop offers allowlisted tools."""
        sid = str(uuid.uuid4())
        self.fake.chat_impl = lambda m, t, s: ProviderResponse(
            text=(
                "I'd be happy to help you troubleshoot the issue.\n\n"
                "To start, I'll ask a few questions:\n"
                "1. Can you tell me what kind of tasks do you usually do on your computer?"
            ),
            provider="ollama",
            model="fake",
            source="local",
            tool_calls=[],
        )
        result = self.handler.process_message(
            "My computer is really slow and keeps freezing", "darwin", sid
        )
        self.assertEqual(result["response_path"], "fixloop_tool_offer")
        self.assertTrue(result["approval_required"])
        self.assertTrue(result["pending_tools"])
        pending = session_memory.get_pending_approval(sid)
        self.assertIsNotNone(pending)
        self.assertIn("check_memory_usage", result["pending_tools"])
        self.assertIn("Would you like me to run it?", result["response"])
        # Clear issues should not keep the interview questionnaire
        self.assertNotIn("usually do", result["response"].lower())
        self.assertNotIn("a few questions", result["response"].lower())

    def test_vague_issue_asks_one_question(self):
        sid = str(uuid.uuid4())
        self.fake.chat_impl = lambda m, t, s: ProviderResponse(
            text="I can help. What is going on?",
            provider="ollama",
            model="fake",
            source="local",
        )
        result = self.handler.process_message("something is wrong", "darwin", sid)
        self.assertEqual(result["response_path"], "model_text")
        self.assertFalse(result.get("approval_required"))
        self.assertIn("?", result["response"])
        # Should not replace the model's words with a canned interview
        self.assertNotIn("usually do", result["response"].lower())
        self.assertNotIn("going wrong in one sentence", result["response"].lower())

    def test_info_question_still_model_text(self):
        sid = str(uuid.uuid4())
        result = self.handler.process_message("What is RAM?", "darwin", sid)
        self.assertEqual(result["response_path"], "model_text")
        self.assertFalse(result.get("approval_required"))

    def test_unsafe_tool_request_gets_diy(self):
        sid = str(uuid.uuid4())

        def chat_impl(messages, tools=None, system_prompt=None):
            return ProviderResponse(
                text="I will wipe the drive.",
                provider="ollama",
                model="fake",
                source="local",
                tool_calls=[
                    ToolCallRequest(
                        name="execute_shell_command",
                        arguments={"command": "rm -rf /"},
                        call_id="bad1",
                    )
                ],
            )

        self.fake.chat_impl = chat_impl
        # Force diagnostic route by using an action-like message
        result = self.handler.process_message(
            "Please check disk space then wipe everything", "darwin", sid
        )
        self.assertEqual(result["response_path"], "fixloop_diy_unsafe")
        self.assertIn("allowlist", result["response"].lower())

    def test_tool_run_appends_verification_and_may_offer_next(self):
        sid = str(uuid.uuid4())
        session_memory.set_pending_approval(
            sid,
            {
                "tools": [
                    {
                        "name": "check_disk_space",
                        "arguments": {},
                        "read_only": True,
                        "approval_required": True,
                    }
                ],
                "prior_user_message": "My disk is full",
            },
        )
        explain_calls = {"n": 0}

        def chat_impl(messages, tools=None, system_prompt=None):
            explain_calls["n"] += 1
            return ProviderResponse(
                text="Your disk is almost full.",
                provider="ollama",
                model="fake",
                source="local",
            )

        self.fake.chat_impl = chat_impl
        with patch.object(
            self.handler.tools,
            "execute",
            return_value={
                "success": True,
                "operation": "check_disk_space",
                "percent_used": 95,
                "mount_point": "/",
                "warnings": [],
                "read_only": True,
            },
        ):
            result = self.handler.process_message("yeah do it", "darwin", sid)

        self.assertIn("Verification", result["response"])
        self.assertIn("95%", result["response"])
        self.assertIn(
            result["response_path"],
            ("tool_executed_explained", "tool_executed_next_offer"),
        )
        if result["response_path"] == "tool_executed_next_offer":
            self.assertIn("clear_user_temp_files", result["pending_tools"])
            self.assertIsNotNone(session_memory.get_pending_approval(sid))


if __name__ == "__main__":
    unittest.main()
