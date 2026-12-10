import os as _os; _os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask

from config import Config
from modules import assistant_actions as aa
from modules import local_store, pp_api
from modules.chat_database import ChatDatabase
from modules.local_guard import install_security
from modules.local_store import LocalStore, next_occurrence
from modules.pingpal_tools import PingpalToolRegistry

H = {"Host": "127.0.0.1:5000"}


def cp(out="", code=0, err=""):
    return subprocess.CompletedProcess([], code, out, err)


class FakeRun:
    """Stands in for subprocess.run so no real printer or app is ever touched."""
    def __init__(self, printers="printer HP_Laser is idle.  enabled since Mon\nprinter Old_One disabled since Mon\nsystem default destination: HP_Laser\n",
                 submit="request id is HP_Laser-12 (1 file(s))\n", waiting="", completed="", submit_code=0):
        self.calls, self.printers, self.submit, self.waiting, self.completed, self.submit_code = [], printers, submit, waiting, completed, submit_code

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[0] == "lpstat" and "-p" in cmd:
            return cp(self.printers)
        if cmd[0] == "lpstat" and "completed" in cmd:
            return cp(self.completed)
        if cmd[0] == "lpstat":
            return cp(self.waiting)
        if cmd[0] == "lp":
            return cp(self.submit, self.submit_code, "boom" if self.submit_code else "")
        return cp()


class Home:
    """A pretend home folder so tests never see the real one."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve()
        for n in ("Documents", "Downloads", "Desktop", "Pictures"):
            (self.home / n).mkdir()
        self._p = patch.object(Path, "home", return_value=self.home)
        self._p.start()
        self._os = patch.object(aa, "_os_key", return_value="linux"); self._os.start()
        self.run = FakeRun(); self._r = patch.object(aa, "RUN", self.run); self._r.start()
        self._s = patch.object(aa.time, "sleep", lambda *_: None); self._s.start()
        local_store.set_store(LocalStore(self.home / "d.db"))

    def tearDown(self):
        for p in (self._p, self._os, self._r, self._s): p.stop()
        local_store.set_store(None); self.tmp.cleanup()

    def file(self, rel, data=b"x"):
        p = self.home / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); return p


class PrintTests(Home, unittest.TestCase):
    def test_lists_printers_with_default_and_offline(self):
        r = aa.list_printers()
        self.assertEqual([(p["name"], p["default"], p["ready"]) for p in r["printers"]], [("HP_Laser", True, True), ("Old_One", False, False)])

    def test_prints_pdf_to_default_and_reports_queue_evidence_not_paper(self):
        f = self.file("Documents/invoice.pdf"); self.run.waiting = "HP_Laser-12  me  1024  Mon\n"
        r = aa.print_file(str(f))
        self.assertTrue(r["success"]); self.assertEqual((r["job_id"], r["verification"]), ("HP_Laser-12", "in_queue"))
        self.assertIn("can't see the paper", r["message"]); self.assertNotIn("printed successfully", r["message"].lower())
        lp = next(c for c in self.run.calls if c[0] == "lp")
        self.assertEqual(lp[:3], ["lp", "-d", "HP_Laser"]); self.assertEqual(lp[-1], str(f))

    def test_left_queue_means_handed_over_only(self):
        f = self.file("Documents/a.txt"); self.run.completed = "HP_Laser-12  me  1024  Mon\n"
        self.assertEqual(aa.print_file(str(f))["verification"], "left_queue")

    def test_rejected_job_is_failure(self):
        f = self.file("Documents/a.pdf"); self.run.submit_code = 1
        r = aa.print_file(str(f)); self.assertFalse(r["success"]); self.assertIn("rejected", r["error"])

    def test_path_rules(self):
        outside = Path(tempfile.gettempdir()) / "pp_outside.pdf"; outside.write_bytes(b"x")
        link = self.home / "Documents" / "sneaky.pdf"; link.symlink_to(outside)
        hidden = self.file("Documents/.secret.pdf"); folder = self.home / "Documents"
        big = self.file("Documents/big.pdf")
        for bad, why in [(outside, "only work"), (link, "only work"), (hidden, "hidden"), (folder, "folder"), ("relative.pdf", "full path"),
                         ("/etc/passwd", "only work"), (self.home / "Documents" / "nope.pdf", "couldn't find")]:
            r = aa.print_file(str(bad)); self.assertFalse(r["success"], bad); self.assertIn(why, r["error"])
        with patch.object(aa, "MAX_FILE_BYTES", 0):
            self.assertIn("too big", aa.print_file(str(big))["error"])
        outside.unlink()
        self.assertFalse([c for c in self.run.calls if c[0] == "lp"])

    def test_unprintable_type_offers_to_open(self):
        r = aa.print_file(str(self.file("Documents/report.docx")))
        self.assertFalse(r["success"]); self.assertTrue(r["can_open"])

    def test_printer_must_exist_and_copies_limited(self):
        f = str(self.file("Documents/a.txt"))
        self.assertIn("don't see a printer", aa.print_file(f, "Canon; rm -rf /")["error"])
        self.assertIn("1 and 20", aa.print_file(f, None, 99)["error"])
        self.assertTrue(aa.print_file(f, "hp_laser", 2)["success"])
        self.assertIn("2", next(c for c in self.run.calls if c[0] == "lp"))

    def test_no_printers_and_no_print_system(self):
        self.run.printers = ""
        self.assertIn("no printers", aa.print_file(str(self.file("Documents/a.txt")))["error"])
        def missing(cmd, **kw): raise FileNotFoundError()
        with patch.object(aa, "RUN", missing):
            self.assertIn("printing system", aa.list_printers()["error"])

    def test_print_text_writes_private_temp_file(self):
        r = aa.print_text("Pancakes: flour, eggs", "Recipe")
        self.assertTrue(r["success"]); self.assertEqual(r["operation"], "print_text")
        path = next(c for c in self.run.calls if c[0] == "lp")[-1]
        self.assertTrue(path.startswith(str(aa.PRINT_DIR))); self.assertIn("Pancakes", Path(path).read_text())
        self.assertIn("nothing to print", aa.print_text("  ")["error"].lower())
        self.assertIn("too long", aa.print_text("x" * 20001)["error"])

    def test_windows_command_uses_arguments_not_shell_text(self):
        calls = []
        def win(cmd, **kw):
            calls.append((cmd, kw.get("env", {})))
            if cmd[0] == "powershell" and "Get-CimInstance" in cmd[-1]:
                return cp('[{"Name":"Office Printer","Default":true,"WorkOffline":false}]')
            return cp()
        f = self.file("Documents/x.pdf")
        with patch.object(aa, "_os_key", return_value="windows"), patch.object(aa, "RUN", win):
            r = aa.print_file(str(f))
        self.assertTrue(r["success"]); self.assertEqual(r["verification"], "submitted_only")
        cmd, env = calls[-1]; self.assertNotIn(str(f), " ".join(cmd)); self.assertEqual(env["PP_FILE"], str(f))


class FindOpenTests(Home, unittest.TestCase):
    def test_finds_by_name_newest_first_skips_hidden_and_deep(self):
        a = self.file("Downloads/Invoice March.pdf"); b = self.file("Documents/work/invoice-april.pdf")
        os.utime(a, (1000, 1000)); os.utime(b, (2000, 2000))
        self.file("Documents/.hidden/invoice.pdf"); self.file("Documents/a/b/c/d/e/invoice.pdf"); self.file("Documents/notes.txt")
        r = aa.find_files("invoice pdf")
        self.assertEqual([m["name"] for m in r["matches"]], ["invoice-april.pdf", "Invoice March.pdf"])
        self.assertEqual(aa.find_files("invoice", "downloads")["matches"][0]["name"], "Invoice March.pdf")
        self.assertEqual(aa.find_files("zzz")["matches"], [])
        self.assertFalse(aa.find_files("x")["success"])

    def test_open_file_blocks_programs_and_outside(self):
        sh = self.file("Downloads/run.sh"); doc = self.file("Documents/a.pdf")
        self.assertIn("not programs", aa.open_file(str(sh))["error"])
        self.assertIn("only work", aa.open_file("/bin/ls")["error"])
        r = aa.open_file(str(doc)); self.assertTrue(r["success"]); self.assertEqual(r["verification"], "asked_system_to_open")
        self.assertEqual(self.run.calls[-1], ["xdg-open", str(doc)])


class NotesTests(Home, unittest.TestCase):
    def test_save_find_and_limits(self):
        r = aa.save_note("The printer code is 4471"); self.assertTrue(r["success"]); self.assertEqual(r["verification"], "stored_and_read_back")
        aa.save_note("Locker number is 12")
        self.assertIn("4471", aa.find_notes("what was the printer code")["matches"][0]["text"])
        self.assertEqual(aa.find_notes("zebra")["matches"], [])
        self.assertEqual(len(aa.find_notes("")["matches"]), 2)
        self.assertFalse(aa.save_note("   ")["success"])


class WeatherTests(unittest.TestCase):
    GEO = {"results": [{"name": "Paris", "admin1": "Texas", "country": "United States", "latitude": 33.6, "longitude": -95.5},
                       {"name": "Paris", "admin1": "Île-de-France", "country": "France", "latitude": 48.85, "longitude": 2.35}]}
    FC = {"current": {"temperature_2m": 3.4, "apparent_temperature": -1.2, "weather_code": 71, "wind_speed_10m": 14.0, "precipitation": 0.1},
          "daily": {"time": ["2026-11-27", "2026-11-28", "2026-11-29"], "weather_code": [71, 3, 0], "temperature_2m_max": [4, 2, 1],
                    "temperature_2m_min": [-3, -5, -8], "precipitation_probability_max": [80, 20, 0]}}

    def setUp(self):
        self.urls = []
        def fetch(url):
            self.urls.append(url)
            if "geocoding" in url: return self.GEO
            return self.FC
        self._f = patch.object(aa, "FETCH_JSON", fetch); self._f.start()
        self._c = (Config.USER_CITY, Config.USER_UNITS); Config.USER_CITY, Config.USER_UNITS = "Edmonton", "metric"

    def tearDown(self):
        self._f.stop(); Config.USER_CITY, Config.USER_UNITS = self._c

    def test_uses_saved_city_and_credits_source(self):
        r = aa.get_weather()
        self.assertTrue(r["success"]); self.assertIn("light snow", r["message"]); self.assertIn("Open-Meteo.com", r["message"])
        self.assertEqual(r["forecast"][0]["label"], "Today"); self.assertIn("Edmonton", self.urls[0])
        self.assertNotIn("fahrenheit", self.urls[1])

    def test_region_hint_picks_the_right_place_and_says_which(self):
        r = aa.get_weather("Paris, France"); self.assertIn("France", r["location"])

    def test_imperial_units(self):
        Config.USER_UNITS = "imperial"; aa.get_weather()
        self.assertIn("temperature_unit=fahrenheit", self.urls[1]); self.assertIn("°F", aa.get_weather()["message"])

    def test_needs_location_and_bad_names_and_offline(self):
        Config.USER_CITY = ""
        self.assertTrue(aa.get_weather().get("needs_location"))
        self.assertFalse(aa.get_weather("<script>alert(1)</script>")["success"])
        with patch.object(aa, "FETCH_JSON", side_effect=OSError("down")):
            r = aa.get_weather("Edmonton"); self.assertTrue(r["offline"]); self.assertIn("couldn't reach", r["error"])

    def test_only_weather_hosts_are_ever_called(self):
        with self.assertRaises(ValueError): aa._http_json("https://evil.example/x")
        with self.assertRaises(ValueError): aa._http_json("http://api.open-meteo.com/v1/forecast")


class RepeatReminderTests(Home, unittest.TestCase):
    def test_repeat_rules(self):
        self.assertEqual(next_occurrence("2026-11-20T16:00:00", "none"), None)
        with patch("modules.local_store.datetime") as dt:
            import datetime as real
            dt.now.return_value = real.datetime(2026, 11, 26, 12, 0); dt.strptime = real.datetime.strptime
            self.assertEqual(next_occurrence("2026-11-20T16:00:00", "weekly")[:10], "2026-11-27")
        self.assertIsNotNone(next_occurrence("2026-01-31T16:00:00", "monthly"))

    def test_delivering_a_repeating_reminder_queues_the_next_one(self):
        from datetime import datetime, timedelta
        st = local_store.get_store(); st.add_reminder("Back up", datetime.now().astimezone() + timedelta(seconds=1), "daily")
        with patch.object(local_store, "_utcnow", return_value=local_store._utcnow() + timedelta(minutes=5)):
            due = st.due_reminders()
        self.assertEqual(len(due), 1)
        pending = [r for r in st.list_reminders() if not r["delivered"]]
        self.assertEqual((len(pending), pending[0]["repeat"], pending[0]["text"]), (1, "daily", "Back up"))
        with self.assertRaises(local_store.StoreError): st.add_reminder("x", datetime.now().astimezone() + timedelta(hours=1), "hourly")

    def test_tool_confirms_repeat_in_its_message(self):
        res = PingpalToolRegistry().execute("set_reminder", {"text": "Backup", "in_minutes": 5, "repeat": "weekly"})
        self.assertTrue(res["success"]); self.assertIn("repeats every week", res["message"])
        bad = PingpalToolRegistry().execute("set_reminder", {"text": "Backup", "in_minutes": 5, "repeat": "hourly"})
        self.assertFalse(bad["success"])


class RegistryTests(unittest.TestCase):
    def test_approval_tiers(self):
        reg = PingpalToolRegistry()
        for read_only in ("list_printers", "find_files", "get_weather", "find_notes"):
            self.assertFalse(reg.requires_approval(read_only), read_only)
        for changes in ("print_file", "print_text", "close_application", "restart_application"):
            self.assertTrue(reg.requires_approval(changes), changes)
        # Opening things and drafting are safe: they run without asking
        for safe in ("open_application", "open_browser_tab", "open_file", "draft_email", "draft_teams_message"):
            self.assertFalse(reg.requires_approval(safe), safe)


class RegistryRunTests(Home, unittest.TestCase):
    def test_new_tools_run_through_the_registry(self):
        reg = PingpalToolRegistry(); f = self.file("Documents/menu.pdf")
        found = reg.execute("find_files", {"query": "menu"})
        self.assertEqual(found["matches"][0]["path"], str(f)); self.assertTrue(found["read_only"])
        printed = reg.execute("print_file", {"path": found["matches"][0]["path"]})
        self.assertTrue(printed["success"]); self.assertFalse(printed["read_only"])
        self.assertTrue(reg.execute("list_printers", {})["success"])
        self.assertTrue(reg.execute("save_note", {"text": "hello"})["success"])
        self.assertFalse(reg.execute("print_file", {"path": "/etc/passwd"})["success"])


class DayTests(Home, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._c = (Config.USER_CITY, aa.HEALTH_FN, dict(aa.FOCUS)); Config.USER_CITY = ""
        aa.HEALTH_FN = lambda: [{"title": "Disk is getting full"}]

    def tearDown(self):
        Config.USER_CITY, aa.HEALTH_FN = self._c[0], self._c[1]; aa.FOCUS.update(self._c[2]); super().tearDown()

    def test_my_day_lists_reminders_headsup_and_weather_only_with_a_city(self):
        from datetime import datetime, timedelta
        local_store.get_store().add_reminder("Call the dentist", datetime.now().astimezone() + timedelta(seconds=2))
        r = aa.my_day()
        self.assertIn("Call the dentist", r["message"]); self.assertIn("Disk is getting full", r["message"]); self.assertIsNone(r["weather"])
        self.assertIn("No city saved", r["message"])
        Config.USER_CITY = "Edmonton"
        with patch.object(aa, "get_weather", lambda c, d: {"success": True, "message": "Edmonton: 3°C, light snow"}):
            self.assertIn("light snow", aa.my_day()["message"])
        with patch.object(aa, "get_weather", lambda c, d: {"success": False, "error": "offline"}):
            self.assertTrue(aa.my_day()["success"])

    def test_my_day_never_breaks_if_health_check_fails(self):
        aa.HEALTH_FN = lambda: 1 / 0
        self.assertTrue(aa.my_day()["success"])

    def test_focus_tool(self):
        r = aa.set_focus(30); self.assertTrue(r["success"] and r["active"] and aa.focus_left() > 0)
        self.assertFalse(aa.set_focus(999)["success"]); self.assertFalse(aa.set_focus("abc")["success"])
        self.assertTrue(aa.set_focus(0)["success"]); self.assertEqual(aa.focus_left(), 0)

    def test_routine_tools_and_running_flow_data(self):
        r = aa.save_routine("Start my work day", ["Outlook", "Chrome"])
        self.assertTrue(r["success"]); self.assertEqual(r["verification"], "stored_and_read_back")
        self.assertEqual(aa.list_routines()["routines"][0]["apps"], ["Outlook", "Chrome"])
        self.assertFalse(aa.save_routine("start my work day", ["x"])["success"])
        self.assertFalse(aa.save_routine("", ["x"])["success"]); self.assertFalse(aa.save_routine("Empty", [])["success"])

    def test_registry_tiers_for_day_tools(self):
        reg = PingpalToolRegistry()
        for n in ("my_day", "list_routines"): self.assertFalse(reg.requires_approval(n))
        for n in ("save_routine", "set_focus"): self.assertTrue(reg.requires_approval(n))
        self.assertTrue(reg.execute("my_day", {})["success"])


class ApiTests(Home, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.old = (pp_api.PROFILE_PATH, Config.USER_CITY, Config.USER_UNITS)
        pp_api.PROFILE_PATH = self.home / "profile.json"
        db = ChatDatabase(str(self.home / "c.db"))
        h = SimpleNamespace(provider=SimpleNamespace(name="ollama", model="m", source="local", is_paid=False), chat_database=db)
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parent.parent / "templates"))
        install_security(app, 5000)
        app.register_blueprint(pp_api.create_blueprint(h, health_fn=lambda: [{"id": "d", "level": "info", "title": "t", "detail": "d", "ask_prompt": "q"}]))
        self.c = app.test_client()

    def tearDown(self):
        pp_api.PROFILE_PATH, Config.USER_CITY, Config.USER_UNITS = self.old
        super().tearDown()

    def post(self, path, body): return self.c.post(path, json=body, headers=H)

    def test_profile_city_units_and_validation(self):
        r = self.post("/pp/api/profile", {"city": "Edmonton", "units": "imperial"}).get_json()
        self.assertEqual((Config.USER_CITY, Config.USER_UNITS), ("Edmonton", "imperial"))
        self.assertEqual(self.post("/pp/api/profile", {"city": "<b>x</b>"}).status_code, 400)
        self.assertEqual(self.post("/pp/api/profile", {"units": "kelvin"}).status_code, 400)

    def test_focus_mode_holds_reminders_back_without_losing_them(self):
        from datetime import datetime, timedelta
        local_store.get_store().add_reminder("Stretch", datetime.now().astimezone() + timedelta(seconds=1))
        with patch.object(local_store, "_utcnow", return_value=local_store._utcnow() + timedelta(minutes=5)):
            self.assertEqual(self.post("/pp/api/focus", {"minutes": 60}).get_json()["active"], True)
            d = self.c.get("/pp/api/reminders/due", headers=H).get_json()
            self.assertEqual((d["due"], bool(d["focus_until"])), ([], True))
            self.post("/pp/api/focus", {"minutes": 0})
            self.assertEqual(self.c.get("/pp/api/reminders/due", headers=H).get_json()["due"][0]["text"], "Stretch")
        self.assertEqual(self.post("/pp/api/focus", {"minutes": 9999}).status_code, 400)

    def test_notes_and_routines_crud(self):
        n = self.post("/pp/api/notes", {"text": "Locker 12"}).get_json()["note"]
        self.assertEqual(len(self.c.get("/pp/api/notes", headers=H).get_json()["notes"]), 1)
        self.assertTrue(self.c.delete(f"/pp/api/notes/{n['id']}", headers=H).get_json()["success"])
        r = self.post("/pp/api/routines", {"name": "Start my work day", "apps": "Outlook, Chrome , Outlook"}).get_json()["routine"]
        self.assertEqual(r["apps"], ["Outlook", "Chrome"])
        self.assertEqual(self.post("/pp/api/routines", {"name": "start my work day", "apps": "x"}).status_code, 400)
        self.assertEqual(self.post("/pp/api/routines", {"name": "Many", "apps": ",".join(f"a{i}" for i in range(11))}).status_code, 400)
        self.assertTrue(self.c.delete(f"/pp/api/routines/{r['id']}", headers=H).get_json()["success"])

    def test_repeating_reminder_via_api(self):
        r = self.post("/pp/api/my-reminders", {"text": "Backup", "in_minutes": 5, "repeat": "weekly"}).get_json()
        self.assertEqual(r["reminder"]["repeat"], "weekly")
        self.assertEqual(self.post("/pp/api/my-reminders", {"text": "x", "in_minutes": 5, "repeat": "hourly"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
