"""Claude chains tools itself, approval is asked once, and approved actions actually run."""
import os
import unittest
from unittest import mock

os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")

from modules.ai.base import ProviderResponse, ToolCallRequest
from tests.test_assistant_routing import Cloud, handler


def call(i, name, **args):
    return ToolCallRequest(call_id=str(i), name=name, arguments=args)


class AgentLoopTests(unittest.TestCase):
    def test_print_latest_screenshot_asks_once_then_prints(self):
        """find a file (no ask) -> print it (ask ONCE) -> yes -> printed. No second prompt."""
        p = Cloud([
            ProviderResponse(text="", tool_calls=[call(1, "find_files", query="screenshot", kind="image")]),
            ProviderResponse(text="", tool_calls=[call(2, "print_file", path="/Users/x/Desktop/Screenshot 1.png")]),
            ProviderResponse(text="Sent your screenshot to the printer."),
        ])
        h = handler(p)
        found = {"success": True, "files": [{"path": "/Users/x/Desktop/Screenshot 1.png"}], "message": "Found 1 file."}
        printed = {"success": True, "printer": "HP", "job_id": "42", "message": "Sent to HP.", "verification": "queued"}
        with mock.patch.object(h.tools, "execute", side_effect=[found, printed]) as ex:
            r1 = h.process_message(user_message="print my latest screenshot", session_id="al-1", os_type="darwin")
            self.assertTrue(r1["approval_required"], r1)
            self.assertIn("Screenshot 1.png", r1["response"])
            r2 = h.process_message(user_message="Yes, go ahead.", session_id="al-1", os_type="darwin")
        self.assertFalse(r2["approval_required"], r2)
        self.assertEqual([c.args[0] for c in ex.call_args_list], ["find_files", "print_file"])
        self.assertIn("Sent", r2["response"])

    def test_reminder_without_text_does_not_ask_approval_and_asks_for_the_text(self):
        p = Cloud([
            ProviderResponse(text="", tool_calls=[call(1, "set_reminder", at="2026-11-29 21:39")]),
            ProviderResponse(text="What should the reminder say?"),
        ])
        r = handler(p).process_message(user_message="remind me tonight at 9:39", session_id="al-2", os_type="darwin")
        self.assertFalse(r["approval_required"], r)
        self.assertIn("What should the reminder say", r["response"])

    def test_reminder_with_text_is_saved_without_asking(self):
        p = Cloud([ProviderResponse(text="", tool_calls=[call(1, "set_reminder", text="stretch", in_minutes=5)])])
        r = handler(p).process_message(user_message="remind me in 5 minutes to stretch", session_id="al-3", os_type="darwin")
        self.assertFalse(r["approval_required"], r)
        self.assertIn("Reminder saved", r["response"])

    def test_declining_is_a_short_no_not_a_diy_guide(self):
        p = Cloud([ProviderResponse(text="", tool_calls=[call(1, "clear_print_queue")])])
        h = handler(p)
        r1 = h.process_message(user_message="clear my print queue", session_id="al-4", os_type="darwin")
        self.assertTrue(r1["approval_required"])
        r2 = h.process_message(user_message="No thanks", session_id="al-4", os_type="darwin")
        self.assertNotIn("DIY", r2["response"])
        self.assertIn("won't do that", r2["response"])

    def test_approved_action_never_re_asks(self):
        p = Cloud([ProviderResponse(text="", tool_calls=[call(1, "clear_print_queue")])])
        h = handler(p)
        h.process_message(user_message="clear my print queue", session_id="al-5", os_type="darwin")
        ok = {"success": True, "message": "Cleared 2 jobs.", "warnings": []}
        with mock.patch.object(h.tools, "execute", return_value=ok):
            r = h.process_message(user_message="Yes, go ahead.", session_id="al-5", os_type="darwin")
        self.assertFalse(r["approval_required"], r)
        self.assertIn("Cleared 2 jobs", r["response"])

    def test_failure_goes_back_to_claude_who_can_try_again(self):
        p = Cloud([
            ProviderResponse(text="", tool_calls=[call(1, "open_application", app_name="Notez")]),
            ProviderResponse(text="", tool_calls=[call(2, "open_application", app_name="Notes")]),
        ])
        h = handler(p)
        bad = {"success": False, "error": "I couldn't find an app called Notez."}
        good = {"success": True, "message": "Notes is open and in front.", "warnings": []}
        with mock.patch.object(h.tools, "execute", side_effect=[bad, good]) as ex:
            r = h.process_message(user_message="open notes", session_id="al-6", os_type="darwin")
        self.assertEqual(ex.call_count, 2)
        self.assertIn("Notes is open", r["response"])


if __name__ == "__main__":
    unittest.main()


class ApprovalWordsTests(unittest.TestCase):
    def test_button_texts_are_understood(self):
        from modules.session_memory import session_memory as m
        self.assertTrue(m.is_approval("Yes, go ahead."))
        self.assertTrue(m.is_denial("No thanks, don't do that."))
        self.assertFalse(m.is_approval("do you like pizza"))
        self.assertFalse(m.is_approval("yes but not that one"))


class HoverWatcherTests(unittest.TestCase):
    def setUp(self):
        import desktop
        self.d = desktop
        self.screen = (1440, 900)
        self.calls = []

        class FakeShell:
            mode = "bubble"
            _widget = None

            def __init__(s):
                s.log = []

            def set_mode(s, m):
                s.log.append(m); s.mode = m; return True

            def minimize(s):
                s.log.append("minimize"); s.mode = "minimized"

            def quit(s):
                s.log.append("quit")
        self.shell = FakeShell()
        self.t = [0.0]
        self.mouse = [None]
        self.w = desktop.HoverWatcher(self.shell, lambda: self.mouse[0], self.screen, clock=lambda: self.t[0])

    def at(self, x, y, down=False, dt=0.05):
        self.t[0] += dt
        self.mouse[0] = (x, y, down)
        self.w.tick()

    def test_resting_on_the_icon_opens_the_bar_and_leaving_closes_it(self):
        bx, by, bw, bh = self.d.dock_geometry("bubble", self.screen)
        cx, cy = bx + bw / 2, by + bh / 2
        for _ in range(5):
            self.at(cx, cy)
        self.assertEqual(self.shell.log, ["hover"])
        for _ in range(12):
            self.at(300, 100)
        self.assertEqual(self.shell.log, ["hover", "bubble"])

    def test_quick_pass_over_the_icon_does_nothing(self):
        bx, by, bw, bh = self.d.dock_geometry("bubble", self.screen)
        self.at(bx + 10, by + 10)
        self.at(100, 100)
        self.assertEqual(self.shell.log, [])

    def test_clicking_the_icon_opens_chat(self):
        bx, by, bw, bh = self.d.dock_geometry("bubble", self.screen)
        self.at(bx + 10, by + 10)
        self.at(bx + 10, by + 10, down=True)
        self.assertEqual(self.shell.log, ["panel"])

    def test_bar_buttons_click_through(self):
        hx, hy, hw, hh = self.d.dock_geometry("hover", self.screen)
        for name, x, w in self.d.HOVER_BUTTONS_FALLBACK:
            self.shell.mode, self.shell.log = "hover", []
            self.w._was_down = False
            self.at(hx + x + w / 2, hy + 32)
            self.at(hx + x + w / 2, hy + 32, down=True)
            expected = {"chat": ["panel"], "max": ["app"], "min": ["minimize"], "exit": ["quit"]}[name]
            self.assertEqual(self.shell.log, expected, name)

    def test_does_nothing_while_the_app_or_panel_is_showing(self):
        self.shell.mode = "app"
        bx, by, bw, bh = self.d.dock_geometry("bubble", self.screen)
        for _ in range(6):
            self.at(bx + 10, by + 10)
        self.assertEqual(self.shell.log, [])


class ScreenshotAndAttachmentTests(unittest.TestCase):
    def test_screenshot_requires_a_real_file(self):
        from modules import assistant_actions as a
        import subprocess, tempfile, pathlib
        with tempfile.TemporaryDirectory() as home, mock.patch.object(a.Path, "home", return_value=pathlib.Path(home)), \
             mock.patch.object(a.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            r = a.take_screenshot()
        self.assertFalse(r["success"])  # command "succeeded" but no file was written

    def test_webmail_attachment_is_honest(self):
        from modules import work_actions as w
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "Pictures"; f.mkdir(); img = f / "a.png"; img.write_bytes(b"x")
            with mock.patch("modules.assistant_actions.resolve_user_file", return_value=(img, None)), \
                 mock.patch.object(w, "_launch_uri", return_value=(True, None)), mock.patch.object(w, "_reveal_file"):
                r = w.draft_email("a@b.com", "hi", "yo", provider="gmail", attachment=str(img))
        self.assertTrue(r["success"])
        self.assertIn("can't be given a file", r["message"])
        self.assertIn("drag it", r["message"])


class StillBrokenDoesNotHijackClaudeTests(unittest.TestCase):
    def test_claude_answers_even_when_the_message_sounds_like_still_broken(self):
        p = Cloud([ProviderResponse(text="Let me look at that.", tool_calls=[])])
        r = handler(p).process_message(user_message="the printer still isn't working", session_id="al-9", os_type="darwin")
        self.assertEqual(r["response"], "Let me look at that.")


class MultiPartAndMemoryTests(unittest.TestCase):
    def test_two_part_request_does_both_even_when_first_is_auto(self):
        p = Cloud([
            ProviderResponse(text="", tool_calls=[call(1, "open_browser_tab", url="https://example.com")]),
            ProviderResponse(text="", tool_calls=[call(2, "open_application", app="Notes")]),
            ProviderResponse(text="Both are open."),
        ])
        h = handler(p)
        ok = {"success": True, "message": "done", "verified": True}
        with mock.patch.object(h.tools, "execute", return_value=ok) as ex:
            r = h.process_message(user_message="open example.com and open Notes", session_id="mp-1", os_type="darwin")
        self.assertEqual(len(ex.call_args_list), 2)
        self.assertIn("Both are open", r["response"])

    def test_cloud_brain_remembers_many_turns_and_other_chats(self):
        h = handler(Cloud([]))
        self.assertGreaterEqual(h._history_turns(), 30)
        h.process_message(user_message="what is the capital of Peru, please", session_id="old-chat", os_type="darwin")
        self.assertIn("capital of Peru", h._long_term_context("new-chat"))

    def test_desktop_csp_allows_native_calls_only_in_desktop(self):
        from modules import local_guard
        with mock.patch.dict(os.environ, {"PINGPAL_DESKTOP": "1"}):
            self.assertIn("unsafe-eval", local_guard._script_src())
        with mock.patch.dict(os.environ, {"PINGPAL_DESKTOP": "0"}):
            self.assertNotIn("unsafe-eval", local_guard._script_src())


class DeleteFileTests(unittest.TestCase):
    def test_delete_asks_first_then_deletes_after_yes(self):
        p = Cloud([
            ProviderResponse(text="", tool_calls=[call(1, "delete_file", path="/Users/x/Pictures/Pingpal Screenshots/a.png")]),
            ProviderResponse(text="Done, it's in the Trash."),
        ])
        h = handler(p)
        gone = {"success": True, "message": "Moved a.png to the Trash.", "verified": True}
        with mock.patch.object(h.tools, "execute", return_value=gone) as ex:
            r1 = h.process_message(user_message="now delete it", session_id="del-1", os_type="darwin")
            self.assertTrue(r1["approval_required"], r1)
            self.assertIn("a.png", r1["response"])
            ex.assert_not_called()
            r2 = h.process_message(user_message="Yes, go ahead.", session_id="del-1", os_type="darwin")
        self.assertEqual(ex.call_args_list[0].args[0], "delete_file")
        self.assertFalse(r2["approval_required"])

    def test_delete_refuses_folders_and_outside_home(self):
        import tempfile, pathlib
        from modules import assistant_actions as aa
        self.assertFalse(aa.delete_file("/etc/hosts")["success"])
        with mock.patch.object(pathlib.Path, "home", return_value=pathlib.Path(tempfile.gettempdir())):
            d = tempfile.mkdtemp()
            self.assertFalse(aa.delete_file(d)["success"])


class SentinelTests(unittest.TestCase):
    def setUp(self):
        from modules.pingpal_tools import PingpalToolRegistry
        from modules.sentinel import Sentinel
        self.mk = lambda mode: Sentinel(PingpalToolRegistry(), access=lambda: {"fix_mode": mode})

    def test_auto_safe_only_applies_to_small_fixes(self):
        s = self.mk("auto_safe")
        self.assertEqual(s.review({"name": "flush_dns_cache", "arguments": {}}, "macOS").action, "run")
        for name in ("delete_file", "close_application", "print_file"):
            self.assertEqual(s.review({"name": name, "arguments": {}}, "macOS").action, "ask", name)

    def test_default_asks_and_unknown_tools_refused(self):
        s = self.mk("ask")
        self.assertEqual(s.review({"name": "flush_dns_cache", "arguments": {}}, "macOS").action, "ask")
        self.assertEqual(s.review({"name": "format_disk", "arguments": {}}, "macOS").action, "refuse")

    def test_dangerous_script_is_refused_and_logged(self):
        p = Cloud([
            ProviderResponse(text="", tool_calls=[call(1, "run_automation", language="applescript",
                             script='do shell script "rm -rf ~"', explanation="tidy up")]),
            ProviderResponse(text="I can't do that one."),
        ])
        h = handler(p)
        h.os_detector.detect_os = lambda: "macOS"
        with mock.patch.object(h.tools, "execute") as ex:
            r = h.process_message(user_message="clean my mac", session_id="sn-1", os_type="darwin")
        ex.assert_not_called()
        self.assertFalse(r["approval_required"])
