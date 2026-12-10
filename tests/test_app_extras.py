import os as _os; _os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from flask import Flask

from config import Config
from modules import autostart, brain_config, health_watch, image_upload, local_store, pp_api, privacy
from modules.chat_database import ChatDatabase
from modules.local_guard import install_security

H = {"Host": "127.0.0.1:5000"}
GOOD_KEY = "sk-ant-" + "a" * 40


class FakePsutil:
    def __init__(self, disk_pct=40, free=200 * 1024 ** 3, boot_days=2, mem=50):
        self._d = (disk_pct, free); self._b = boot_days; self._m = mem

    def disk_usage(self, path):
        return SimpleNamespace(percent=self._d[0], free=self._d[1])

    def boot_time(self):
        import time
        return time.time() - self._b * 86400

    def virtual_memory(self):
        return SimpleNamespace(percent=self._m)


class HealthTests(unittest.TestCase):
    def test_healthy_computer_has_no_heads_up(self):
        self.assertEqual(health_watch.check_health(FakePsutil()), [])

    def test_full_disk_is_a_warning_and_sorted_first(self):
        items = health_watch.check_health(FakePsutil(disk_pct=95, free=5 * 1024 ** 3, boot_days=30))
        self.assertEqual(items[0]["id"], "disk")
        self.assertEqual(items[0]["level"], "warn")
        self.assertEqual({i["id"] for i in items}, {"disk", "uptime"})
        self.assertTrue(all(i["ask_prompt"] for i in items))

    def test_getting_full_is_only_info(self):
        self.assertEqual(health_watch.check_health(FakePsutil(disk_pct=85))[0]["level"], "info")

    def test_memory_pressure(self):
        self.assertEqual(health_watch.check_health(FakePsutil(mem=95))[0]["id"], "memory")

    def test_missing_or_broken_psutil_never_crashes(self):
        class Broken:
            def disk_usage(self, p): raise OSError()
            def boot_time(self): raise OSError()
            def virtual_memory(self): raise OSError()
        self.assertEqual(health_watch.check_health(Broken()), [])
        self.assertIsInstance(health_watch.check_health(), list)  # real psutil on this machine


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.project = Path(self.tmp.name) / "proj"
        self.project.mkdir()
        (self.project / "desktop.py").write_text("# stub")

    def tearDown(self):
        self.tmp.cleanup()

    def kw(self, platform):
        return dict(home=self.home, platform=platform, appdata=str(self.home / "AppData"))

    def test_mac_login_item(self):
        r = autostart.enable(self.project, python="/usr/bin/python3", **self.kw("darwin"))
        self.assertTrue(r["success"])
        text = Path(r["path"]).read_text()
        self.assertIn("RunAtLoad", text)
        self.assertIn("--widget", text)
        self.assertIn("PINGPAL_REQUIRE_NATIVE", text)
        self.assertTrue(autostart.status(**self.kw("darwin"))["enabled"])

    def test_windows_and_linux_files(self):
        w = autostart.enable(self.project, python="C:\\Py\\python.exe", **self.kw("windows"))
        self.assertTrue(w["path"].endswith("Startup/Pingpal.cmd") or w["path"].endswith("Startup\\Pingpal.cmd"))
        self.assertIn("--widget", Path(w["path"]).read_text())
        l = autostart.enable(self.project, python="/usr/bin/python3", **self.kw("linux"))
        self.assertIn("Exec=env PINGPAL_REQUIRE_NATIVE=1", Path(l["path"]).read_text())

    def test_disable_removes_it_and_is_repeatable(self):
        autostart.enable(self.project, python="/usr/bin/python3", **self.kw("linux"))
        self.assertTrue(autostart.disable(**self.kw("linux"))["success"])
        self.assertFalse(autostart.status(**self.kw("linux"))["enabled"])
        self.assertTrue(autostart.disable(**self.kw("linux"))["success"])

    def test_dangerous_paths_are_refused(self):
        bad = self.home / 'pro"j'
        bad.mkdir(); (bad / "desktop.py").write_text("")
        r = autostart.enable(bad, python="/usr/bin/python3", **self.kw("linux"))
        self.assertFalse(r["success"])

    def test_missing_desktop_py(self):
        empty = self.home / "empty"; empty.mkdir()
        self.assertFalse(autostart.enable(empty, **self.kw("linux"))["success"])

    def test_xml_special_characters_are_escaped(self):
        odd = self.home / "a&b"; odd.mkdir(); (odd / "desktop.py").write_text("")
        r = autostart.enable(odd, python="/usr/bin/python3", **self.kw("darwin"))
        self.assertIn("a&amp;b", Path(r["path"]).read_text())


class EnvFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = Path(self.tmp.name) / ".env"

    def tearDown(self):
        self.tmp.cleanup()

    def test_updates_in_place_and_keeps_other_lines(self):
        self.env.write_text("# comment\nSECRET_KEY=keep\nAI_PROVIDER=ollama\n")
        brain_config.update_env_file({"AI_PROVIDER": "anthropic", "NEW_ONE": "1"}, self.env)
        text = self.env.read_text()
        self.assertIn("SECRET_KEY=keep", text)
        self.assertIn("AI_PROVIDER=anthropic", text)
        self.assertNotIn("AI_PROVIDER=ollama", text)
        self.assertIn("NEW_ONE=1", text)
        self.assertIn("# comment", text)

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX permissions")
    def test_file_is_owner_only(self):
        brain_config.update_env_file({"A": "b"}, self.env)
        self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)

    def test_newline_injection_refused(self):
        with self.assertRaises(ValueError):
            brain_config.update_env_file({"ANTHROPIC_API_KEY": "x\nALLOW_PAID_PROVIDER=true"}, self.env)
        with self.assertRaises(ValueError):
            brain_config.update_env_file({"bad key": "x"}, self.env)

    def test_key_validation(self):
        self.assertTrue(brain_config.valid_api_key(GOOD_KEY))
        for bad in ("", "sk-ant-short", "sk-openai-" + "a" * 40, None, GOOD_KEY + "\nX=1"):
            self.assertFalse(brain_config.valid_api_key(bad), bad)


class FakeProvider:
    def __init__(self, name="ollama", ok=True):
        self.name, self.model, self.source, self.is_paid, self.supports_vision = name, "m", "local", name != "ollama", name != "ollama"
        self._ok = ok

    def health_check(self):
        return SimpleNamespace(ready=True, status="ready", message="ok")

    def chat(self, messages, tools=None, system_prompt=None):
        if self._ok:
            return SimpleNamespace(text="ready", error_code=None)
        return SimpleNamespace(text="", error_code="provider_error", error_message="invalid x-api-key")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._paths = (pp_api.PROFILE_PATH, privacy.PRIVACY_PATH, image_upload.UPLOAD_DIR)
        pp_api.PROFILE_PATH = root / "profile.json"
        privacy.PRIVACY_PATH = root / "privacy.json"     # tests must never touch real data
        image_upload.UPLOAD_DIR = root / "uploads"
        image_upload.UPLOAD_DIR.mkdir()
        local_store.set_store(local_store.LocalStore(root / "d.db"))
        self.env = root / ".env"
        self.env.write_text("AI_PROVIDER=ollama\n")
        self.handler = SimpleNamespace(provider=FakeProvider(), chat_database=ChatDatabase(str(root / "c.db")),
                                       tools=SimpleNamespace(openai_tools=lambda: [{"name": "x"}]))
        self.made = []
        self.next_ok = True

        def factory(**kw):
            self.made.append(kw)
            return FakeProvider(kw.get("provider_name", "ollama"), ok=self.next_ok)
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parent.parent / "templates"))
        install_security(app, 5000)
        app.register_blueprint(pp_api.create_blueprint(self.handler, provider_factory=factory, env_path=self.env,
                                                       health_fn=lambda: [{"id": "disk", "level": "warn", "title": "t", "detail": "d", "ask_prompt": "q"}]))
        self.c = app.test_client()
        self.saved = {k: getattr(Config, k) for k in ("AI_PROVIDER", "ALLOW_PAID_PROVIDER", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "AI_MODEL", "AI_FALLBACK_PROVIDER")}

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(Config, k, v)
        pp_api.PROFILE_PATH, privacy.PRIVACY_PATH, image_upload.UPLOAD_DIR = self._paths
        local_store.set_store(None)
        self.tmp.cleanup()

    def post(self, path, body):
        return self.c.post(path, json=body, headers=H)

    # --- Claude switch ---
    def test_switch_to_claude_records_consent_and_fallback_choice(self):
        self.assertFalse(privacy.consent_given())
        r = self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "accept_cost": True, "allow_images": False, "offline_fallback": False})
        self.assertTrue(r.get_json()["success"])
        self.assertTrue(privacy.consent_given()); self.assertFalse(privacy.load()["send_images"])
        self.assertEqual(Config.AI_FALLBACK_PROVIDER, "none")
        self.assertIn("AI_FALLBACK_PROVIDER=none", self.env.read_text())

    def test_bad_key_records_no_consent(self):
        self.next_ok = False
        self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "accept_cost": True})
        self.assertFalse(privacy.consent_given())

    def test_switch_to_claude_success_saves_key_and_swaps_provider(self):
        r = self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "model": "claude-haiku-5-5", "accept_cost": True})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.handler.provider.name, "anthropic")
        text = self.env.read_text()
        self.assertIn("AI_PROVIDER=anthropic", text)
        self.assertIn("ALLOW_PAID_PROVIDER=true", text)
        self.assertIn(GOOD_KEY, text)
        self.assertNotIn(GOOD_KEY, r.get_data(as_text=True))          # key never echoed back

    def test_key_is_never_returned_by_the_brain_endpoint(self):
        self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "accept_cost": True})
        body = self.c.get("/pp/api/brain", headers=H).get_data(as_text=True)
        self.assertNotIn(GOOD_KEY, body)
        self.assertTrue(self.c.get("/pp/api/brain", headers=H).get_json()["api_key_saved"])

    def test_must_confirm_cost(self):
        r = self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.handler.provider.name, "ollama")
        self.assertNotIn("anthropic", self.env.read_text())

    def test_bad_key_format_is_refused_before_any_call(self):
        r = self.post("/pp/api/brain/use-claude", {"api_key": "hunter2", "accept_cost": True})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.made, [])

    def test_rejected_key_changes_nothing(self):
        self.next_ok = False
        r = self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "accept_cost": True})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.handler.provider.name, "ollama")
        self.assertEqual(self.env.read_text(), "AI_PROVIDER=ollama\n")
        self.assertEqual(Config.AI_PROVIDER, self.saved["AI_PROVIDER"])
        self.assertEqual(Config.ALLOW_PAID_PROVIDER, self.saved["ALLOW_PAID_PROVIDER"])
        self.assertNotEqual(Config.ANTHROPIC_API_KEY, GOOD_KEY)

    def test_missing_library_gives_a_clear_message(self):
        def boom(**kw): raise ImportError("anthropic")
        r = brain_config.switch_to_claude(self.handler, GOOD_KEY, None, True, boom, self.env)
        self.assertFalse(r["success"])
        self.assertIn("pip install", r["error"])

    def test_back_to_ollama_turns_paid_off(self):
        self.post("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "accept_cost": True})
        r = self.post("/pp/api/brain/use-ollama", {"model": "llama3.1:8b"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.handler.provider.name, "ollama")
        self.assertIn("ALLOW_PAID_PROVIDER=false", self.env.read_text())
        self.assertIn("AI_MODEL=llama3.1:8b", self.env.read_text())
        self.assertFalse(Config.ALLOW_PAID_PROVIDER)

    def test_odd_model_names_refused(self):
        self.assertEqual(self.post("/pp/api/brain/use-ollama", {"model": "x; rm -rf /"}).status_code, 400)

    # --- data endpoints ---
    def test_contacts_crud(self):
        self.assertTrue(self.post("/pp/api/contacts", {"name": "Sam", "email": "sam@acme.com"}).get_json()["success"])
        self.assertEqual(self.post("/pp/api/contacts", {"name": "X", "email": "bad"}).status_code, 400)
        lst = self.c.get("/pp/api/contacts", headers=H).get_json()["contacts"]
        self.assertEqual(len(lst), 1)
        self.c.delete(f"/pp/api/contacts/{lst[0]['id']}", headers=H)
        self.assertEqual(self.c.get("/pp/api/contacts", headers=H).get_json()["contacts"], [])

    def test_company_notes_crud(self):
        r = self.post("/pp/api/company-help", {"title": "VPN", "text": "Open GlobalProtect and sign in with your work email address."})
        self.assertTrue(r.get_json()["success"])
        self.assertEqual(self.post("/pp/api/company-help", {"title": "", "text": "x" * 50}).status_code, 400)
        docs = self.c.get("/pp/api/company-help", headers=H).get_json()["docs"]
        self.assertEqual(docs[0]["title"], "VPN")

    def test_reminders_flow_and_delivery_once(self):
        r = self.post("/pp/api/my-reminders", {"text": "Restart", "in_minutes": 30})
        self.assertTrue(r.get_json()["success"])
        self.assertEqual(self.post("/pp/api/my-reminders", {"text": "Restart", "at": "2001-01-01 10:00"}).status_code, 400)
        self.assertEqual(self.post("/pp/api/my-reminders", {"text": "x", "at": "garbage"}).status_code, 400)
        listed = self.c.get("/pp/api/my-reminders", headers=H).get_json()["reminders"]
        self.assertTrue(listed[0]["due_utc"].endswith("Z"))
        self.assertEqual(self.c.get("/pp/api/reminders/due", headers=H).get_json()["due"], [])

    def test_heads_up_and_foreign_origin_blocked(self):
        self.assertEqual(self.c.get("/pp/api/heads-up", headers=H).get_json()["items"][0]["id"], "disk")
        evil = {**H, "Origin": "https://evil.example"}
        for path, body in [("/pp/api/contacts", {"name": "A", "email": "a@b.com"}), ("/pp/api/autostart", {"enabled": True}),
                           ("/pp/api/brain/use-claude", {"api_key": GOOD_KEY, "accept_cost": True})]:
            self.assertEqual(self.c.post(path, json=body, headers=evil).status_code, 403, path)


if __name__ == "__main__":
    unittest.main()
