"""With Claude as the brain, the model chooses the tools; safe actions run without asking."""
import unittest
from unittest import mock

from modules.ai.base import AIProvider, HealthStatus, ProviderResponse, ToolCallRequest
from modules import light_fixes


class Cloud(AIProvider):
    name, is_paid, source = "anthropic", True, "cloud"
    model = "m"
    offline_mode = False

    def __init__(self, script):
        self._s = list(script)
        self.seen_tools = None

    def health_check(self):
        return HealthStatus(provider="a", model="m", reachable=True, ready=True, status="ok", message="ok")

    def chat(self, messages, tools=None, system_prompt=None):
        if self.seen_tools is None:
            self.seen_tools = [t["name"] for t in (tools or [])]
        return self._s.pop(0) if self._s else ProviderResponse(text="(done)", tool_calls=[])


def handler(provider):
    from modules.chat_handler import ChatHandler
    from modules.system_commands import SystemCommands
    h = ChatHandler()
    h.set_system_commands(SystemCommands())
    h.provider = h.openai = provider
    return h


class RoutingTests(unittest.TestCase):
    def test_compound_request_runs_without_asking_and_searches(self):
        call = ToolCallRequest(call_id="1", name="open_browser_tab", arguments={"browser": "Safari", "search": "moviboxpro"})
        p = Cloud([ProviderResponse(text="", tool_calls=[call]), ProviderResponse(text="Opened a search in Safari.")])
        ok = {"success": True, "url": "u", "browser": "Safari", "message": "Opened.", "warnings": []}
        with mock.patch.object(light_fixes, "open_browser_tab", return_value=ok) as ob:
            r = handler(p).process_message(user_message="open safari and go to moviboxpro website", session_id="rt-1", os_type="darwin")
        self.assertFalse(r.get("approval_required"), r)
        ob.assert_called_once()
        self.assertEqual(ob.call_args.kwargs.get("search"), "moviboxpro")
        self.assertEqual(ob.call_args.kwargs.get("browser"), "Safari")
        self.assertNotIn("safe automatic tool", (r.get("response") or "").lower())
        self.assertNotIn("diy", (r.get("response") or "").lower())

    def test_claude_gets_every_tool_for_any_wording(self):
        p = Cloud([ProviderResponse(text="Sure, here's a thought.")])
        handler(p).process_message(user_message="hey whats a good name for a dog", session_id="rt-2", os_type="darwin")
        for name in ("open_application", "open_browser_tab", "draft_email", "get_weather"):
            self.assertIn(name, p.seen_tools)

    def test_text_only_answer_is_shown_not_replaced_by_a_guide(self):
        p = Cloud([ProviderResponse(text="I can't pull up that site for you, but I can search for it. Want that?")])
        r = handler(p).process_message(user_message="please do the thing with the website", session_id="rt-3", os_type="darwin")
        self.assertIn("search for it", r.get("response") or "")
        self.assertNotIn("DIY", r.get("response") or "")

    def test_open_app_runs_without_asking(self):
        call = ToolCallRequest(call_id="1", name="open_application", arguments={"app_name": "Music"})
        p = Cloud([ProviderResponse(text="", tool_calls=[call]), ProviderResponse(text="Music is open.")])
        ok = {"success": True, "requested_name": "Music", "resolved_name": "Music", "message": "Music is open and in front.", "warnings": []}
        with mock.patch.object(light_fixes, "launch_user_application", return_value=ok):
            r = handler(p).process_message(user_message="open music", session_id="rt-4", os_type="darwin")
        self.assertFalse(r.get("approval_required"), r)

    def test_closing_an_app_still_asks(self):
        call = ToolCallRequest(call_id="1", name="close_application", arguments={"app_name": "Music"})
        p = Cloud([ProviderResponse(text="", tool_calls=[call])])
        r = handler(p).process_message(user_message="close music", session_id="rt-5", os_type="darwin")
        self.assertTrue(r.get("approval_required"), r)


class SearchUrlTests(unittest.TestCase):
    def test_search_becomes_an_https_search_url(self):
        seen = {}
        def fake(url):
            seen["url"] = url
            return {"success": True, "app_name": "Safari"}
        with mock.patch.object(light_fixes, "_os_key", return_value="darwin"), \
             mock.patch.object(light_fixes, "_open_url_in_front_browser", side_effect=fake):
            r = light_fixes.open_browser_tab(search="movibox pro & more")
        self.assertTrue(r["success"])
        self.assertTrue(seen["url"].startswith("https://www.google.com/search?q="))
        self.assertIn("movibox+pro", seen["url"])
        self.assertNotIn(" ", seen["url"])

    def test_unsafe_schemes_are_still_refused(self):
        r = light_fixes.open_browser_tab(url="javascript:alert(1)")
        self.assertFalse(r["success"])


class OfflineStillUsesTheSmallModelRules(unittest.TestCase):
    def test_offline_mode_is_not_treated_as_claude(self):
        p = Cloud([])
        p.offline_mode = True
        self.assertFalse(handler(p)._cloud_brain_active())
        p.offline_mode = False
        self.assertTrue(handler(p)._cloud_brain_active())


if __name__ == "__main__":
    unittest.main()
