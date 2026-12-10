import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from flask import Flask

from config import Config
from modules import pp_api
from modules.chat_database import ChatDatabase
from modules.local_guard import install_security

H = {"Host": "127.0.0.1:5000"}


class FakeProvider:
    name, model, source, is_paid, supports_vision = "ollama", "llama3.2:1b", "local", False, False

    def __init__(self, ready=True):
        self.ready = ready

    def health_check(self):
        return SimpleNamespace(ready=self.ready, status="ready" if self.ready else "unreachable", message="msg")

    def chat(self, messages, tools=None, system_prompt=None):
        return SimpleNamespace(text="Pingpal brain is working.", error_code=None)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = ChatDatabase(str(Path(self.tmp.name) / "t.db"))
        pp_api.PROFILE_PATH = Path(self.tmp.name) / "profile.json"
        self.provider = FakeProvider()
        handler = SimpleNamespace(provider=self.provider, chat_database=self.db)
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parent.parent / "templates"))
        install_security(app, 5000)
        app.register_blueprint(pp_api.create_blueprint(handler))
        self.c = app.test_client()
        self._old_provider = Config.EMAIL_PROVIDER

    def tearDown(self):
        Config.EMAIL_PROVIDER = self._old_provider
        self.tmp.cleanup()

    def test_home_serves_the_new_interface(self):
        hero = self.c.get("/", headers=H)
        self.assertEqual(hero.status_code, 200)
        self.assertIn(b"Open chat", hero.data)          # the welcome page comes first
        for url in ("/?view=app", "/?window=widget&mode=bubble"):
            r = self.c.get(url, headers=H)
            self.assertEqual(r.status_code, 200)
            self.assertIn(b'id="bubble"', r.data)
            self.assertIn(b"pp.js", r.data)

    def test_state_reports_brain_and_profile(self):
        d = self.c.get("/pp/api/state", headers=H).get_json()
        self.assertEqual(d["brain"]["provider"], "ollama")
        self.assertEqual(d["brain"]["role"], "testing")
        self.assertTrue(d["brain"]["ready"])
        self.assertEqual(d["profile"]["mail_provider"], "default")

    def test_brain_not_ready_is_reported_honestly(self):
        self.provider.ready = False
        d = self.c.get("/pp/api/state", headers=H).get_json()
        self.assertFalse(d["brain"]["ready"])

    def test_profile_save_applies_mail_provider_to_tools(self):
        r = self.c.post("/pp/api/profile", json={"display_name": "Alex", "email": "alex@example.com", "mail_provider": "gmail"}, headers=H)
        self.assertTrue(r.get_json()["success"])
        self.assertEqual(Config.EMAIL_PROVIDER, "gmail")
        self.assertEqual(self.c.get("/pp/api/profile", headers=H).get_json()["display_name"], "Alex")

    def test_profile_rejects_bad_email_and_unknown_provider(self):
        self.assertEqual(self.c.post("/pp/api/profile", json={"email": "nope"}, headers=H).status_code, 400)
        self.assertEqual(self.c.post("/pp/api/profile", json={"mail_provider": "evil.com"}, headers=H).status_code, 400)

    def test_profile_text_is_trimmed_and_collapsed(self):
        self.c.post("/pp/api/profile", json={"display_name": "  A" + "x" * 200}, headers=H)
        self.assertLessEqual(len(self.c.get("/pp/api/profile", headers=H).get_json()["display_name"]), 60)

    def test_fixes_list_only_changes_not_checks(self):
        self.db.log_activity("s", "check_cpu_usage", True, True, "Checked CPU")
        self.db.log_activity("s", "flush_dns_cache", False, True, "Flushed DNS", True, "Nothing to undo")
        self.db.log_activity("s", "restart_application", False, False, "Restart failed", True, "x")
        fixes = self.c.get("/pp/api/fixes", headers=H).get_json()["fixes"]
        self.assertEqual({f["summary"] for f in fixes}, {"Flushed DNS", "Restart failed"})
        failed = next(f for f in fixes if f["summary"] == "Restart failed")
        self.assertFalse(failed["success"])
        self.assertIsNone(failed["undo_hint"])  # no undo advice for something that didn't happen

    def test_recurring_needs_repeated_fixes(self):
        for _ in range(3):
            self.db.log_activity("s", "flush_dns_cache", False, True, "Flushed DNS")
        self.db.log_activity("s", "clear_user_temp_files", False, True, "Cleared temp")
        for _ in range(9):
            self.db.log_activity("s", "check_cpu_usage", True, True, "Checked CPU")  # read-only: never a reminder
        rem = self.c.get("/pp/api/recurring", headers=H).get_json()["reminders"]
        self.assertEqual([r["tool"] for r in rem], ["flush_dns_cache"])
        self.assertEqual(rem[0]["runs"], 3)
        self.assertIn("3 times", rem[0]["message"])
        self.assertTrue(rem[0]["ask_prompt"])

    def test_recurring_mentions_failures(self):
        for ok in (True, False, False):
            self.db.log_activity("s", "restart_application", False, ok, "Restart Outlook")
        rem = self.c.get("/pp/api/recurring", headers=H).get_json()["reminders"]
        self.assertIn("2 of those didn't work", rem[0]["message"])

    def test_history_restores_chat_for_a_session(self):
        self.db.create_session("abc", "darwin")
        self.db.store_message("abc", "hello", "hi there", "darwin", "conversation")
        msgs = self.c.get("/pp/api/history?session_id=abc", headers=H).get_json()["messages"]
        self.assertEqual([m["role"] for m in msgs], ["user", "bot"])
        self.assertEqual(self.c.get("/pp/api/history", headers=H).get_json()["messages"], [])

    def test_brain_test_reports_success_and_failure(self):
        self.assertTrue(self.c.post("/pp/api/brain/test", json={}, headers=H).get_json()["success"])
        self.provider.chat = lambda *a, **k: SimpleNamespace(text="", error_code="provider_error", error_message="down")
        d = self.c.post("/pp/api/brain/test", json={}, headers=H).get_json()
        self.assertFalse(d["success"])

    def test_foreign_origin_cannot_change_profile(self):
        r = self.c.post("/pp/api/profile", json={"display_name": "Evil"}, headers={**H, "Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
