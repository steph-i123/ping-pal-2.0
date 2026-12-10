"""Workplace actions (email/Teams drafts, printer test page) and catalog-wide invariants."""
import subprocess
import unittest
from unittest import mock
from urllib.parse import unquote

from modules import work_actions
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse, ToolCallRequest
from modules.pingpal_tools import PingpalToolRegistry, TOOL_CATALOG


class DraftEmailTests(unittest.TestCase):
    def test_builds_a_draft_and_never_claims_it_was_sent(self):
        with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)) as launch:
            r = work_actions.draft_email("sam@example.com", "Friday meeting", "Can we move it to 3pm?")
        self.assertTrue(r["success"])
        uri = launch.call_args[0][0]
        self.assertTrue(uri.startswith("mailto:sam@example.com?"))
        self.assertIn("Friday%20meeting", uri)
        self.assertEqual(r["verification"], "requested_not_confirmed")
        self.assertIn("Nothing has been sent", r["message"])

    def test_rejects_invalid_and_injected_addresses(self):
        for addr in ["not-an-email", "a@b.com?bcc=evil@x.com", "a@b.com&cc=x@y.com", "a b@c.com", "a@b"]:
            with mock.patch.object(work_actions, "_launch_uri") as launch:
                r = work_actions.draft_email(addr, "s", "b")
            self.assertFalse(r["success"], addr)
            launch.assert_not_called()

    def test_newlines_in_subject_cannot_inject_headers(self):
        with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)) as launch:
            work_actions.draft_email("a@b.com", "Hi\r\nBcc: evil@x.com", "body")
        uri = launch.call_args[0][0]
        self.assertNotIn("%0D", uri)
        self.assertNotIn("%0A", uri.split("body=")[0])

    def test_recipient_is_optional(self):
        with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)):
            self.assertTrue(work_actions.draft_email(None, "Hello", "Hi there")["success"])

    def test_too_long_is_refused_not_silently_truncated(self):
        with mock.patch.object(work_actions, "_launch_uri") as launch:
            r = work_actions.draft_email("a@b.com", "s", "x" * 5000)
        self.assertFalse(r["success"])
        self.assertIn("too long", r["error"])
        launch.assert_not_called()

    def test_launch_failure_is_reported_honestly(self):
        with mock.patch.object(work_actions, "_launch_uri", return_value=(False, "No app")):
            self.assertFalse(work_actions.draft_email("a@b.com", "s", "b")["success"])


class TeamsTests(unittest.TestCase):
    def test_requires_an_email_not_a_name(self):
        with mock.patch.object(work_actions, "_launch_uri") as launch:
            r = work_actions.draft_teams_message("John Doe", "hi")
        self.assertFalse(r["success"])
        launch.assert_not_called()

    def test_builds_documented_deep_link(self):
        with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)) as launch:
            r = work_actions.draft_teams_message("john.doe@corp.com", "Running 5 min late")
        self.assertTrue(r["success"])
        uri = launch.call_args[0][0]
        self.assertTrue(uri.startswith("https://teams.microsoft.com/l/chat/0/0?users=john.doe@corp.com"))
        self.assertEqual(unquote(uri.split("message=")[1]), "Running 5 min late")
        self.assertIn("not been sent", r["message"])


class PrintTestPageTests(unittest.TestCase):
    def _ok(self, out="request id is Office_Printer-12 (1 file(s))\n"):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=out, stderr="")

    def test_unix_uses_lp_without_a_shell_and_reports_job(self):
        with mock.patch.object(work_actions, "_os_key", return_value="linux"), \
             mock.patch.object(work_actions.subprocess, "run", return_value=self._ok()) as run:
            r = work_actions.print_test_page("Office_Printer")
        cmd = run.call_args[0][0]
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[:3], ["lp", "-d", "Office_Printer"])
        self.assertTrue(r["success"])
        self.assertEqual(r["job_id"], "Office_Printer-12")
        self.assertFalse(r["verified"])
        self.assertIn("check whether a page actually came out", r["message"])

    def test_rejects_unsafe_printer_names(self):
        for name in ["x; rm -rf ~", "$(whoami)", "a|b", "`id`"]:
            self.assertFalse(work_actions.print_test_page(name)["success"], name)

    def test_missing_print_system_is_reported(self):
        with mock.patch.object(work_actions, "_os_key", return_value="linux"), \
             mock.patch.object(work_actions.subprocess, "run", side_effect=FileNotFoundError):
            self.assertFalse(work_actions.print_test_page()["success"])

    def test_rejected_job_is_failure(self):
        bad = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="lp: Destination not found")
        with mock.patch.object(work_actions, "_os_key", return_value="linux"), \
             mock.patch.object(work_actions.subprocess, "run", return_value=bad):
            r = work_actions.print_test_page("Nope")
        self.assertFalse(r["success"])
        self.assertIn("rejected", r["error"])


class CatalogInvariantTests(unittest.TestCase):
    def test_every_tool_uses_valid_os_names(self):
        valid = {"darwin", "windows", "linux"}
        for tool in TOOL_CATALOG:
            self.assertTrue(set(tool["_meta"]["supported_os"]) <= valid,
                            f"{tool['name']}: use 'darwin' for macOS, got {tool['_meta']['supported_os']}")

    def test_new_tools_require_approval_and_are_mutating(self):
        reg = PingpalToolRegistry()
        for name in ("draft_email", "draft_teams_message", "print_test_page"):
            self.assertTrue(reg.is_allowed(name))
            self.assertEqual(reg.requires_approval(name), name == "print_test_page", name)
            self.assertFalse(reg.is_read_only(name), name)
            self.assertTrue(reg.undo_hint(name), name)

    def test_read_only_tools_never_require_approval(self):
        for tool in TOOL_CATALOG:
            if tool["_meta"]["read_only"]:
                self.assertFalse(tool["_meta"]["approval_required"], tool["name"])

    def test_every_catalog_tool_has_an_executor(self):
        reg = PingpalToolRegistry()
        for tool in TOOL_CATALOG:
            self.assertIn(tool["name"], reg._executors, tool["name"])


class _Scripted(AIProvider):
    name, is_paid, source = "scripted", False, "local"

    def __init__(self, script):
        self._s = list(script)

    def health_check(self):
        return HealthStatus(provider="s", model="s", reachable=True, ready=True, status="ok", message="ok")

    def chat(self, messages, tools=None, system_prompt=None):
        return self._s.pop(0) if self._s else ProviderResponse(text="(done)", tool_calls=[])


class ChatFlowTests(unittest.TestCase):
    def test_email_draft_opens_right_away_without_sending(self):
        from modules.chat_handler import ChatHandler
        from modules.system_commands import SystemCommands
        h = ChatHandler()
        h.set_system_commands(SystemCommands())
        call = ToolCallRequest(call_id="1", name="draft_email",
                               arguments={"to": "sam@example.com", "subject": "Hi", "body": "Quick question"})
        h.provider = h.openai = _Scripted([ProviderResponse(text=None, tool_calls=[call])])
        h.provider = h.openai = _Scripted([ProviderResponse(text=None, tool_calls=[call]),
                                           ProviderResponse(text="Done.", tool_calls=[])])
        with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)) as launch:
            r2 = h.process_message(user_message="draft an email to sam@example.com asking a quick question",
                                   session_id="wa-1", os_type="linux")
        self.assertFalse(r2.get("approval_required"), r2)
        launch.assert_called_once()
        text = r2.get("response") or r2.get("message") or ""
        self.assertIn("Nothing has been sent", text)
        self.assertNotIn("sent your email", text.lower())


if __name__ == "__main__":
    unittest.main()
