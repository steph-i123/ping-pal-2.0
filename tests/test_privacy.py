import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from flask import Flask

from modules import image_upload, local_store, pp_api, privacy
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse
from modules.ai.failover import FailoverProvider
from modules.chat_database import ChatDatabase
from modules.local_guard import install_security
from modules.local_store import LocalStore

H = {"Host": "127.0.0.1:5000"}
LUHN_CARD = "4111 1111 1111 1111"


class Rec(AIProvider):
    def __init__(self, source="cloud", vision=True):
        self.name, self.model, self.source, self.is_paid = "claude", "m", source, source == "cloud"
        self.supports_vision, self.got, self.calls = vision, None, 0

    def chat(self, messages, tools=None, system_prompt=None):
        self.calls += 1
        self.got = (messages, system_prompt)
        return ProviderResponse(provider=self.name, model=self.model, source=self.source, text="ok")

    def health_check(self):
        return HealthStatus()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.pp = self.t / "privacy.json"
        self._old = (privacy.PRIVACY_PATH, pp_api.PROFILE_PATH, image_upload.UPLOAD_DIR, local_store.DEFAULT_PATH)
        privacy.PRIVACY_PATH = self.pp
        pp_api.PROFILE_PATH = self.t / "profile.json"
        image_upload.UPLOAD_DIR = self.t / "up"
        image_upload.UPLOAD_DIR.mkdir()
        local_store.DEFAULT_PATH = self.t / "d.db"

    def tearDown(self):
        privacy.PRIVACY_PATH, pp_api.PROFILE_PATH, image_upload.UPLOAD_DIR, local_store.DEFAULT_PATH = self._old
        local_store.set_store(None)
        self.tmp.cleanup()


class RedactTests(unittest.TestCase):
    def test_masks_keys_passwords_cards_ids(self):
        for raw in ["key sk-ant-api03-abcdefghij123456", "my password: hunter2xyz", "password is Tr0ub4dor!", "card " + LUHN_CARD,
                    "SIN 123-456-789", "Authorization: Bearer abcdefghijklmnop12345", "AKIAABCDEFGHIJKLMNOP",
                    "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----"]:
            out, n = privacy.redact(raw)
            self.assertGreaterEqual(n, 1, raw)
        self.assertNotIn("hunter2xyz", privacy.redact("password: hunter2xyz")[0])
        self.assertNotIn("4111", privacy.redact(LUHN_CARD)[0])

    def test_leaves_normal_text_alone(self):
        for ok in ["my wifi password isn't working", "error code 0x80070005", "ticket 1234 5678 9012 3456", "call 780-555-0123",
                   "the password is wrong"]:
            self.assertEqual(privacy.redact(ok), (ok, 0), ok)


class GateTests(Base):
    def test_blocked_until_consent_then_allowed_and_withdrawable(self):
        inner = Rec(); gate = privacy.ConsentGate(inner)
        r = gate.chat([{"role": "user", "content": "hi"}])
        self.assertEqual((r.error_code, inner.calls), ("consent_required", 0))
        privacy.record_consent()
        self.assertEqual(gate.chat([{"role": "user", "content": "hi"}]).text, "ok")
        privacy.withdraw_consent()
        self.assertEqual(gate.chat([{"role": "user", "content": "hi"}]).error_code, "consent_required")

    def test_secrets_masked_before_sending_and_history_not_mutated(self):
        inner = Rec(); gate = privacy.ConsentGate(inner); privacy.record_consent()
        msgs = [{"role": "user", "content": "password: hunter2xyz"}]
        gate.chat(msgs, system_prompt="key sk-ant-api03-abcdefghij123456")
        self.assertNotIn("hunter2xyz", json.dumps(inner.got[0]))
        self.assertNotIn("sk-ant", inner.got[1])
        self.assertIn("hunter2xyz", msgs[0]["content"])

    def test_pictures_need_their_own_yes(self):
        inner = Rec(); gate = privacy.ConsentGate(inner); privacy.record_consent(send_images=False)
        img = {"type": "image", "source": {"type": "base64", "data": "AAAA"}}
        self.assertFalse(gate.supports_vision)
        gate.chat([{"role": "user", "content": [img, {"type": "text", "text": "x"}]}])
        self.assertNotIn("AAAA", json.dumps(inner.got[0]))
        privacy.update_settings(send_images=True)
        self.assertTrue(gate.supports_vision)
        gate.chat([{"role": "user", "content": [img, {"type": "text", "text": "x"}]}])
        self.assertIn("AAAA", json.dumps(inner.got[0]))

    def test_local_brain_is_never_gated(self):
        inner = Rec(source="local"); gate = privacy.ConsentGate(inner)
        self.assertEqual(gate.chat([{"role": "user", "content": "hi"}]).text, "ok")
        self.assertFalse(privacy.consent_required(inner))

    def test_no_consent_falls_to_local_without_claiming_offline(self):
        cloud, local = Rec(), Rec(source="local"); local.name = "ollama"
        fo = FailoverProvider(privacy.ConsentGate(cloud), lambda: local)
        r = fo.chat([{"role": "user", "content": "hi"}])
        self.assertEqual((r.provider, cloud.calls, fo.offline_mode), ("ollama", 0, False))

    def test_settings_validation(self):
        with self.assertRaises(ValueError): privacy.update_settings(retention_days=5)
        with self.assertRaises(ValueError): privacy.update_settings(send_images="yes")
        privacy.update_settings(send_images=True)
        self.assertFalse(privacy.load()["send_images"])  # no images without consent


class DataTests(Base):
    def make(self):
        db = ChatDatabase(str(self.t / "c.db"))
        db.create_session("s1"); db.store_message("s1", "hello", "hi there")
        db.log_activity("s1", "flush_dns", False, True, "Flushed DNS", True, "n/a", approved=True)
        store = LocalStore(self.t / "d.db"); store.add_contact("Ann Lee", "ann@example.com"); store.add_doc("VPN help", "To connect to the company VPN, open the VPN app and sign in with your work email address.")
        return db, store

    def test_retention_removes_old_chats_only(self):
        db, _ = self.make()
        with sqlite3.connect(db.db_path) as c:
            c.execute("UPDATE conversation_history SET timestamp=datetime('now','-40 days')"); c.commit()
        db.store_message("s1", "new", "new reply")
        db.purge_older_than(30)
        self.assertEqual(db.data_counts()["messages"], 1)
        self.assertEqual(db.data_counts()["actions"], 1)

    def test_export_has_data_but_no_key(self):
        db, store = self.make()
        out = json.dumps(privacy.export_all(db, store, {"display_name": "A"}))
        self.assertIn("hello", out); self.assertIn("ann@example.com", out); self.assertNotIn("sk-ant", out)

    def test_delete_history_vs_everything(self):
        db, store = self.make()
        (image_upload.UPLOAD_DIR / "x.png").write_bytes(b"x"); pp_api.PROFILE_PATH.write_text("{}"); privacy.record_consent()
        privacy.delete_data("history", db, store, image_upload.UPLOAD_DIR, pp_api.PROFILE_PATH)
        self.assertEqual((db.data_counts()["messages"], db.data_counts()["actions"], len(store.list_contacts())), (0, 1, 1))
        self.assertFalse(list(image_upload.UPLOAD_DIR.iterdir()))
        privacy.delete_data("everything", db, store, image_upload.UPLOAD_DIR, pp_api.PROFILE_PATH)
        self.assertEqual((db.data_counts()["actions"], len(store.list_contacts()), len(store.list_docs())), (0, 0, 0))
        self.assertFalse(pp_api.PROFILE_PATH.exists()); self.assertFalse(privacy.consent_given())
        with self.assertRaises(ValueError): privacy.delete_data("rm -rf", db, store, image_upload.UPLOAD_DIR, pp_api.PROFILE_PATH)


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.db = ChatDatabase(str(self.t / "c.db")); self.db.create_session("s1")
        self.db.store_message("s1", "hello", "hi")
        self.db.log_activity("s1", "flush_dns", False, True, "Flushed", True, "undo", approved=True)
        self.db.log_activity("s1", "get_system_info", True, True, "Looked", True, None, approved=False)
        local_store.set_store(LocalStore(self.t / "d.db"))
        self.provider = privacy.ConsentGate(Rec())
        handler = SimpleNamespace(provider=self.provider, chat_database=self.db)
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parent.parent / "templates"))
        install_security(app, 5000); app.register_blueprint(pp_api.create_blueprint(handler)); self.c = app.test_client()

    def test_state_flags_consent_required_then_clears(self):
        self.assertTrue(self.c.get("/pp/api/state", headers=H).get_json()["privacy"]["consent_required"])
        self.c.post("/pp/api/privacy/consent", json={"allow": True}, headers=H)
        self.assertFalse(self.c.get("/pp/api/state", headers=H).get_json()["privacy"]["consent_required"])

    def test_settings_and_validation(self):
        self.c.post("/pp/api/privacy/consent", json={"allow": True}, headers=H)
        d = self.c.post("/pp/api/privacy/settings", json={"retention_days": 7, "send_images": True}, headers=H).get_json()
        self.assertEqual((d["retention_days"], d["send_images"]), (7, True))
        self.assertEqual(self.c.post("/pp/api/privacy/settings", json={"retention_days": 3}, headers=H).status_code, 400)

    def test_delete_needs_typed_confirmation(self):
        self.assertEqual(self.c.post("/pp/api/privacy/delete", json={"scope": "everything"}, headers=H).status_code, 400)
        self.assertEqual(self.db.data_counts()["messages"], 1)
        r = self.c.post("/pp/api/privacy/delete", json={"scope": "history", "confirm": "DELETE"}, headers=H)
        self.assertTrue(r.get_json()["success"]); self.assertEqual(self.db.data_counts()["messages"], 0)

    def test_export_downloads_json(self):
        r = self.c.get("/pp/api/privacy/export", headers=H)
        self.assertIn("attachment", r.headers["Content-Disposition"]); self.assertIn("hello", r.get_data(as_text=True))

    def test_audit_log_says_how_each_action_happened(self):
        rows = self.c.get("/pp/api/audit", headers=H).get_json()["entries"]
        how = {r["label"]: r["how"] for r in rows}
        self.assertEqual(sorted(how.values()), ["Automatic check (read-only)", "You approved this"])


if __name__ == "__main__":
    unittest.main()
