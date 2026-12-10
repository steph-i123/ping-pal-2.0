import os as _os; _os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from modules import local_store, work_actions
from modules.ai.base import HealthStatus, ProviderResponse, ToolCallRequest
from modules.local_store import LocalStore, StoreError
from modules.pingpal_tools import PingpalToolRegistry, TOOL_CATALOG


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "d.db")
        local_store.set_store(self.store)

    def tearDown(self):
        local_store.set_store(None)
        self.tmp.cleanup()


class ContactTests(Base):
    def setUp(self):
        super().setUp()
        self.store.add_contact("Sam Rivera", "sam@acme.com", "Sammy")
        self.store.add_contact("Priya Patel", "priya.patel@acme.com")
        self.store.add_contact("Sam Okafor", "sokafor@acme.com")

    def test_exact_and_nickname_and_partial(self):
        self.assertEqual(self.store.find_contacts("priya")[0]["email"], "priya.patel@acme.com")
        self.assertEqual(self.store.find_contacts("sammy")[0]["email"], "sam@acme.com")
        self.assertEqual(self.store.find_contacts("Sam Rivera")[0]["email"], "sam@acme.com")

    def test_ambiguous_name_returns_all_candidates(self):
        self.assertEqual({c["email"] for c in self.store.find_contacts("sam")}, {"sam@acme.com", "sokafor@acme.com"})

    def test_unknown_name_returns_nothing_never_a_guess(self):
        self.assertEqual(self.store.find_contacts("zebediah"), [])
        r = work_actions.lookup_contact("zebediah")
        self.assertEqual(r["matches"], [])
        self.assertIn("do not guess", r["message"])

    def test_validation(self):
        for bad in ("nope", "a@b", "x@y.com?bcc=z@q.com"):
            with self.assertRaises(StoreError):
                self.store.add_contact("X", bad)
        with self.assertRaises(StoreError):
            self.store.add_contact("", "ok@acme.com")
        with self.assertRaises(StoreError):
            self.store.add_contact("Dup", "SAM@acme.com")  # email is unique, case-insensitive

    def test_delete(self):
        cid = self.store.find_contacts("priya")[0]["id"]
        self.assertTrue(self.store.delete_contact(cid))
        self.assertEqual(self.store.find_contacts("priya"), [])


class CompanyHelpTests(Base):
    def setUp(self):
        super().setUp()
        self.store.add_doc("VPN setup", "To connect to the VPN, open the GlobalProtect app and sign in with your work email.\n\n"
                                        "If it asks for a portal, enter vpn.acme.example. Call the IT desk on ext 4444 if it fails twice.")
        self.store.add_doc("Password reset", "Passwords expire every 90 days. Reset yours at the self-service portal; never email a password to anyone.")
        self.store.add_doc("Parking", "Visitor parking is behind building B. Ask reception for a pass.")

    def test_finds_the_right_note_in_unseen_wording(self):
        top = self.store.search_docs("how do I connect to the vpn")
        self.assertEqual(top[0]["title"], "VPN setup")
        top = self.store.search_docs("my password expired")
        self.assertEqual(top[0]["title"], "Password reset")

    def test_unrelated_question_returns_nothing(self):
        self.assertEqual(self.store.search_docs("quantum entanglement of sandwiches"), [])
        r = work_actions.search_company_help("quantum entanglement")
        self.assertIn("no company-specific guidance", r["message"])

    def test_result_is_labelled_reference_only(self):
        r = work_actions.search_company_help("vpn")
        self.assertIn("reference text only", r["message"])
        self.assertTrue(r["read_only"])

    def test_limits_and_validation(self):
        with self.assertRaises(StoreError):
            self.store.add_doc("", "x" * 100)
        with self.assertRaises(StoreError):
            self.store.add_doc("T", "short")
        with self.assertRaises(StoreError):
            self.store.add_doc("Big", "x " * (local_store.MAX_DOC_CHARS))

    def test_long_documents_are_chunked_and_deleted_cleanly(self):
        doc = self.store.add_doc("Long", "\n\n".join(f"Section {i}: printer queue steps number {i} " + "word " * 60 for i in range(30)))
        self.assertGreater(doc["chunks"], 5)
        self.assertTrue(self.store.delete_doc(doc["id"]))
        self.assertEqual([d["title"] for d in self.store.list_docs()].count("Long"), 0)
        self.assertEqual(self.store.search_docs("printer queue steps"), [])


class ReminderTests(Base):
    def test_in_minutes_saves_and_reads_back(self):
        r = work_actions.set_reminder("Restart my computer", in_minutes=30)
        self.assertTrue(r["success"] and r["verified"])
        self.assertEqual(r["verification"], "stored_and_read_back")
        self.assertEqual(len(self.store.list_reminders()), 1)

    def test_local_datetime_works(self):
        when = (datetime.now() + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")
        self.assertTrue(work_actions.set_reminder("Call IT", at=when)["success"])

    def test_rejects_past_far_future_and_ambiguous(self):
        past = (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
        self.assertFalse(work_actions.set_reminder("x", at=past)["success"])
        self.assertFalse(work_actions.set_reminder("x", in_minutes=10**7)["success"])
        self.assertFalse(work_actions.set_reminder("x", in_minutes=5, at="2099-01-01 10:00")["success"])
        self.assertFalse(work_actions.set_reminder("x")["success"])
        self.assertFalse(work_actions.set_reminder("x", at="tomorrow-ish")["success"])
        self.assertFalse(work_actions.set_reminder("", in_minutes=5)["success"])

    def test_due_reminders_are_delivered_once(self):
        self.store.add_reminder("Soon", datetime.now().astimezone() + timedelta(seconds=1))
        self.assertEqual(self.store.due_reminders(), [])
        import sqlite3
        with sqlite3.connect(str(self.store.path)) as c:
            c.execute("UPDATE reminders SET due_utc='2000-01-01T00:00:00'")
        first = self.store.due_reminders()
        self.assertEqual([r["text"] for r in first], ["Soon"])
        self.assertEqual(self.store.due_reminders(), [])

    def test_delete(self):
        rid = work_actions.set_reminder("x", in_minutes=5)["reminder_id"]
        self.assertTrue(self.store.delete_reminder(rid))
        self.assertEqual(self.store.list_reminders(), [])


class ToolRegistryTests(Base):
    def test_tiers_are_right(self):
        meta = {t["name"]: t["_meta"] for t in TOOL_CATALOG}
        for name in ("lookup_contact", "search_company_help"):
            self.assertTrue(meta[name]["read_only"] and not meta[name]["approval_required"], name)
        # a reminder the person just asked for is saved at once; it is undoable and only ever notifies them
        self.assertTrue(not meta["set_reminder"]["approval_required"] and not meta["set_reminder"]["read_only"])
        self.assertTrue(meta["set_reminder"]["undo_hint"])

    def test_registry_executes_them(self):
        reg = PingpalToolRegistry()
        self.store.add_contact("Sam", "sam@acme.com")
        self.assertEqual(reg.execute("lookup_contact", {"name": "sam"})["matches"][0]["email"], "sam@acme.com")
        self.assertTrue(reg.execute("set_reminder", {"text": "hi", "in_minutes": 5})["success"])
        self.assertTrue(reg.execute("search_company_help", {"question": "vpn"})["success"])


class _Scripted:
    name, model, source, is_paid, supports_vision = "scripted", "s", "local", False, False

    def __init__(self, scripted):
        self._s = list(scripted)
        self.seen = []

    def health_check(self):
        return HealthStatus(provider="s", model="s", reachable=True, ready=True, status="ok", message="ok")

    def chat(self, messages, tools=None, system_prompt=None):
        self.seen.append((messages, system_prompt))
        return self._s.pop(0) if self._s else ProviderResponse(text="(done)", tool_calls=[])


class ChatFlowTests(Base):
    def _handler(self):
        from modules.chat_handler import ChatHandler
        from modules.system_commands import SystemCommands
        h = ChatHandler()
        h.set_system_commands(SystemCommands())
        return h

    def test_reminder_is_saved_at_once_and_verified(self):
        h = self._handler()
        call = ToolCallRequest(call_id="1", name="set_reminder", arguments={"text": "Restart my computer", "in_minutes": 45})
        h.provider = h.openai = _Scripted([ProviderResponse(text=None, tool_calls=[call])])
        r1 = h.process_message(user_message="remind me in 45 minutes to restart my computer", session_id="lf-1", os_type="linux")
        self.assertFalse(r1.get("approval_required"), r1)
        self.assertEqual(len(self.store.list_reminders()), 1)
        self.assertIn("Reminder saved", r1.get("response", ""))

    def test_contact_lookup_runs_without_approval(self):
        self.store.add_contact("Sam Rivera", "sam@acme.com")
        h = self._handler()
        call = ToolCallRequest(call_id="1", name="lookup_contact", arguments={"name": "Sam"})
        h.provider = h.openai = _Scripted([ProviderResponse(text=None, tool_calls=[call]),
                                           ProviderResponse(text="Sam's address is sam@acme.com. Want me to draft it?", tool_calls=[])])
        r = h.process_message(user_message="email sam about friday", session_id="lf-2", os_type="linux")
        self.assertFalse(r.get("approval_required"), r)
        self.assertIn("sam@acme.com", r.get("response", ""))

    def test_the_model_is_told_the_current_time(self):
        h = self._handler()
        sp = _Scripted([ProviderResponse(text="hi", tool_calls=[])])
        h.provider = h.openai = sp
        h.process_message(user_message="remind me tonight to restart", session_id="lf-3", os_type="linux")
        self.assertIn("Current local time:", sp.seen[0][1])


if __name__ == "__main__":
    unittest.main()
