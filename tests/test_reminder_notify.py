"""A due reminder triggers a desktop notification once, even with no window open, and still shows in the chat."""
import os
os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
import tempfile
from datetime import datetime, timedelta, timezone
import unittest
from pathlib import Path
from unittest import mock

from modules import local_store, pp_api, notifier


class ReminderNotifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = local_store.LocalStore(Path(self.tmp) / "d.db") if hasattr(local_store, "LocalStore") else None
        self.patch = mock.patch.object(local_store, "get_store", return_value=self.store)
        self.patch.start()
        self.sent = []
        pp_api.NOTIFY_FN = lambda title, msg: self.sent.append((title, msg))
        pp_api.take_unseen_reminders()

    def tearDown(self):
        self.patch.stop()
        pp_api.NOTIFY_FN = None

    def test_due_reminder_notifies_once_and_queues_for_the_window(self):
        self.store.add_reminder("brush my teeth", datetime.now().astimezone() + timedelta(seconds=1))
        later = local_store._utcnow() + timedelta(minutes=5)
        with mock.patch.object(local_store, "_utcnow", return_value=later):
            self.assertEqual(pp_api.fire_due_reminders(), 1)
        self.assertEqual(self.sent, [("Pingpal reminder", "brush my teeth")])
        with mock.patch.object(local_store, "_utcnow", return_value=later):
            self.assertEqual(pp_api.fire_due_reminders(), 0)   # not again
        self.assertEqual(len(self.sent), 1)
        self.assertEqual([r["text"] for r in pp_api.take_unseen_reminders()], ["brush my teeth"])
        self.assertEqual(pp_api.take_unseen_reminders(), [])

    def test_window_hook_runs_when_a_reminder_comes_due(self):
        seen = []
        pp_api.ON_DUE = lambda due: seen.append([r["text"] for r in due])
        try:
            self.store.add_reminder("call mum", datetime.now().astimezone() + timedelta(seconds=1))
            later = local_store._utcnow() + timedelta(minutes=5)
            with mock.patch.object(local_store, "_utcnow", return_value=later):
                pp_api.fire_due_reminders()
        finally:
            pp_api.ON_DUE = None
        self.assertEqual(seen, [["call mum"]])

    def test_future_reminder_does_not_fire(self):
        self.store.add_reminder("later", datetime.now().astimezone() + timedelta(days=30))
        self.assertEqual(pp_api.fire_due_reminders(), 0)
        self.assertEqual(self.sent, [])


class NotifierTests(unittest.TestCase):
    def test_mac_uses_argument_list_not_a_shell_string(self):
        calls = []
        class R: returncode = 0
        def fake(cmd, **kw): calls.append(cmd); return R()
        env = {k: v for k, v in os.environ.items() if k != "PINGPAL_NO_NOTIFY"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("platform.system", return_value="Darwin"):
            self.assertTrue(notifier.notify('Pingpal "hi"', 'brush"; rm -rf / # my teeth', run=fake))
        cmd = calls[0]
        self.assertEqual(cmd[0], "osascript")
        self.assertIn('brush"; rm -rf / # my teeth', cmd)   # passed as plain data, never interpreted

    def test_never_raises(self):
        env = {k: v for k, v in os.environ.items() if k != "PINGPAL_NO_NOTIFY"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("platform.system", return_value="Linux"):
            self.assertFalse(notifier.notify("t", "m", run=mock.Mock(side_effect=FileNotFoundError)))


if __name__ == "__main__":
    unittest.main()
