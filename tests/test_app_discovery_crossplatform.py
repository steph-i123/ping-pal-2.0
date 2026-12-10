"""Windows/Linux application discovery and evidence-based launching. Runs on any OS."""
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from modules import app_resolver, app_launch, light_fixes


def _touch(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class WindowsDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = self.tmp.name
        sm = os.path.join("Microsoft", "Windows", "Start Menu", "Programs")
        self.programdata = os.path.join(base, "ProgramData")
        self.appdata = os.path.join(base, "AppData")
        _touch(os.path.join(self.programdata, sm, "Microsoft Outlook.lnk"))
        _touch(os.path.join(self.programdata, sm, "Zoom", "Zoom Workplace.lnk"))
        _touch(os.path.join(self.programdata, sm, "Zoom", "Uninstall Zoom.lnk"))
        _touch(os.path.join(self.programdata, sm, "Acme", "Acme Help.lnk"))
        _touch(os.path.join(self.appdata, sm, "Slack.lnk"))
        startapps = json.dumps([
            {"Name": "Microsoft Teams", "AppID": "MSTeams_8wekyb3d8bbwe!MSTeams"},
            {"Name": "Notepad", "AppID": "C:\\Windows\\notepad.exe"},
            {"Name": "Microsoft Outlook", "AppID": "Microsoft.Outlook_8x!App"},
        ])
        self.proc = subprocess.CompletedProcess([], 0, stdout=startapps, stderr="")
        env = {"ProgramData": self.programdata, "APPDATA": self.appdata}
        self.patches = [
            mock.patch.dict(os.environ, env),
            mock.patch.object(app_resolver, "_os_key", return_value="windows"),
            mock.patch.object(app_resolver.subprocess, "run", return_value=self.proc),
        ]
        for p in self.patches:
            p.start()
        app_resolver._APP_CACHE.update({"expires_at": 0.0, "apps": [], "counts": {}})

    def tearDown(self):
        for p in self.patches:
            p.stop()
        app_resolver._APP_CACHE.update({"expires_at": 0.0, "apps": [], "counts": {}})
        self.tmp.cleanup()

    def test_finds_shortcuts_and_store_apps_without_junk(self):
        names = {a["display_name"] for a in app_resolver.discover_installed_applications(refresh=True)}
        for wanted in ("Microsoft Outlook", "Zoom Workplace", "Slack", "Microsoft Teams"):
            self.assertIn(wanted, names)
        for unwanted in ("Uninstall Zoom", "Acme Help", "Notepad"):
            self.assertNotIn(unwanted, names)

    def test_duplicates_are_collapsed(self):
        apps = app_resolver.discover_installed_applications(refresh=True)
        self.assertEqual(sum(1 for a in apps if a["normalized_name"] == "microsoft outlook"), 1)

    def test_resolver_finds_apps_by_everyday_name(self):
        app_resolver.discover_installed_applications(refresh=True)
        for said in ("Outlook", "microsoft outlook", "teams", "slack"):
            r = app_resolver.resolve_application(said)
            self.assertTrue(r["success"], f"{said!r} -> {r}")


class LinuxDiscoveryTests(unittest.TestCase):
    def test_reads_desktop_entries_and_skips_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            _touch(os.path.join(d, "firefox.desktop"), "[Desktop Entry]\nType=Application\nName=Firefox\nName[fr]=Navigateur\nExec=firefox %u\n")
            _touch(os.path.join(d, "secret.desktop"), "[Desktop Entry]\nType=Application\nName=Hidden Thing\nNoDisplay=true\n")
            _touch(os.path.join(d, "link.desktop"), "[Desktop Entry]\nType=Link\nName=A Link\n")
            with mock.patch.object(app_resolver, "_linux_desktop_dirs", return_value=[d]):
                apps, _ = app_resolver._discover_linux_apps()
        self.assertEqual([a["display_name"] for a in apps], ["Firefox"])
        self.assertEqual(apps[0]["desktop_id"], "firefox")


class LaunchEvidenceTests(unittest.TestCase):
    REC = {"display_name": "Microsoft Outlook", "normalized_name": "microsoft outlook",
           "path": "C:\\x\\Outlook.lnk", "launch_kind": "shortcut"}

    def _launch(self, **kw):
        with mock.patch.object(app_launch, "_find_record", return_value=self.REC), \
             mock.patch.object(app_launch, "_pids", return_value=set()), \
             mock.patch.object(app_launch, "_start", return_value=kw.get("start")), \
             mock.patch.object(app_launch, "_new_process_names", return_value=kw.get("new", [])), \
             mock.patch.object(app_launch, "_running_name_match", return_value=kw.get("running")):
            return app_launch.launch_discovered_app("Microsoft Outlook", self.REC["path"], os_key="windows",
                                                    wait_seconds=0, sleep=lambda _s: None)

    def test_success_requires_a_new_process(self):
        r = self._launch(new=["OUTLOOK.EXE"])
        self.assertTrue(r["success"])
        self.assertEqual(r["verification"], "new_process_detected")

    def test_already_running_is_reported_as_such(self):
        r = self._launch(running="outlook.exe")
        self.assertTrue(r["success"])
        self.assertEqual(r["verification"], "already_running")

    def test_exit_code_alone_is_not_success(self):
        r = self._launch()
        self.assertFalse(r["success"])
        self.assertEqual(r["verification"], "not_verified")

    def test_launch_error_is_failure(self):
        self.assertFalse(self._launch(start="boom")["success"])

    def test_rejects_suspicious_store_app_ids(self):
        rec = {"launch_kind": "packaged", "app_id": "x!y & calc.exe"}
        with mock.patch.object(app_launch.subprocess, "Popen") as popen:
            err = app_launch._start(rec, "windows")
        self.assertTrue(err)
        popen.assert_not_called()

    def test_end_to_end_open_outlook_on_windows(self):
        resolved = {"success": True, "resolved_name": "Microsoft Outlook",
                    "resolved_path": self.REC["path"], "executable_name": None, "bundle_name": None}
        with mock.patch.object(light_fixes, "_os_key", return_value="windows"), \
             mock.patch.object(light_fixes, "resolve_application", return_value=resolved), \
             mock.patch.object(app_launch, "_find_record", return_value=self.REC), \
             mock.patch.object(app_launch, "_pids", return_value=set()), \
             mock.patch.object(app_launch, "_start", return_value=None), \
             mock.patch.object(app_launch, "_new_process_names", return_value=["OUTLOOK.EXE"]):
            r = light_fixes.launch_user_application("outlook")
        self.assertTrue(r["success"], r)
        self.assertEqual(r["requested_name"], "outlook")


if __name__ == "__main__":
    unittest.main()
