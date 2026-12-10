#!/usr/bin/env python3
"""Stage-1 light fix safety tests."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.light_fixes import (
    extract_app_name,
    extract_requested_app,
    extract_user_command,
    is_protected_process,
    launch_user_application,
    open_browser_tab,
    parse_user_action,
    restart_user_application,
    validate_user_command,
)
from modules.app_resolver import discover_installed_applications
from modules.pingpal_tools import PingpalToolRegistry
from modules.stage1_capabilities import filter_auto_tools, is_diy_only_tool


class TestLightFixes(unittest.TestCase):
    def test_extracts_everyday_apps(self):
        installed = discover_installed_applications(refresh=True)
        self.assertTrue(installed)
        sample = installed[0]["display_name"]
        self.assertTrue(extract_app_name(f"open {sample}"))
        self.assertTrue(extract_app_name(f"{sample} is not responding"))
        self.assertIsNone(extract_app_name("my computer is frozen"))

    def test_parse_open_restart_tab_and_command(self):
        launch = parse_user_action("open safari")
        self.assertEqual(launch["kind"], "launch")
        self.assertTrue(launch["app_name"])

        restart = parse_user_action("restart Slack")
        self.assertEqual(restart["kind"], "restart")

        tab = parse_user_action("open a new tab on safari")
        self.assertEqual(tab["kind"], "open_tab")
        self.assertTrue(tab["app_name"])
        self.assertRegex(tab["app_name"], r"Safari")

        cmd = parse_user_action("run `ping google.com`")
        self.assertEqual(cmd["kind"], "run_command")
        self.assertEqual(cmd["command"], "ping google.com")

        run_app = parse_user_action("run safari")
        self.assertEqual(run_app["kind"], "launch")

        howto = parse_user_action("how do I open chrome")
        self.assertIsNone(howto["kind"])

        settings = parse_user_action("open settings")
        self.assertEqual(settings["kind"], "launch")
        self.assertEqual(settings["app_name"], "System Settings")

        new_win = parse_user_action("open a new safari window")
        self.assertEqual(new_win["kind"], "new_window")
        self.assertRegex(new_win["app_name"] or "", r"Safari")

        just_open = parse_user_action("open safari")
        self.assertEqual(just_open["kind"], "launch")

        close_notes = parse_user_action("close Notes")
        self.assertEqual(close_notes["kind"], "close")
        self.assertRegex(close_notes["app_name"] or "", r"Notes")

        close_win = parse_user_action("close this window")
        self.assertEqual(close_win["kind"], "close_window")
        self.assertEqual(
            parse_user_action("fire up terminal")["kind"],
            "launch",
        )
        self.assertEqual(
            (parse_user_action("start up notion calendar")["app_name"] or "").lower(),
            "notion calendar",
        )

    def test_extracts_unknown_app_after_open(self):
        named = extract_app_name('open "Photoshop"')
        self.assertTrue(named)
        self.assertIn("photoshop", named.lower())
        self.assertEqual(extract_requested_app("open Notion Calendar"), "Notion Calendar")
        self.assertEqual(extract_requested_app("open app called Figma Beta"), "Figma Beta")

    def test_command_allowlist(self):
        self.assertTrue(validate_user_command("ping google.com")["ok"])
        self.assertFalse(validate_user_command("rm -rf /")["ok"])
        self.assertFalse(validate_user_command("sudo purge")["ok"])
        self.assertFalse(validate_user_command("ping google.com; rm -rf /")["ok"])
        self.assertIsNone(extract_user_command("run safari"))

    def test_protected_system_processes(self):
        self.assertTrue(is_protected_process("kernel_task"))
        self.assertTrue(is_protected_process("WindowServer"))
        self.assertTrue(is_protected_process("lsass.exe"))
        self.assertTrue(is_protected_process("svchost"))
        self.assertTrue(is_protected_process("systemd"))
        self.assertFalse(is_protected_process("Google Chrome"))
        self.assertFalse(is_protected_process("Slack"))

    def test_refuses_to_restart_kernel(self):
        result = restart_user_application("kernel")
        self.assertFalse(result["success"])
        self.assertIn("system process", (result.get("error") or "").lower())

    def test_refuses_to_restart_launchd(self):
        result = restart_user_application("launchd")
        self.assertFalse(result["success"])

    def test_registry_exposes_stage1_tools(self):
        tools = PingpalToolRegistry()
        self.assertTrue(tools.is_allowed("restart_application"))
        self.assertTrue(tools.is_allowed("clear_print_queue"))
        self.assertFalse(tools.is_read_only("restart_application"))
        self.assertTrue(tools.requires_approval("restart_application"))

    def test_restart_executor_passes_app_name(self):
        tools = PingpalToolRegistry()
        with patch(
            "modules.light_fixes.restart_user_application",
            return_value={"success": True, "app_name": "Chrome", "relaunched": True},
        ) as mocked:
            result = tools.execute("restart_application", {"app_name": "Chrome"})
        mocked.assert_called_once_with("Chrome")
        self.assertTrue(result["success"])
        self.assertFalse(result["read_only"])

    def test_registry_exposes_power_user_tools(self):
        tools = PingpalToolRegistry()
        self.assertTrue(tools.is_allowed("open_application"))
        self.assertTrue(tools.is_allowed("open_browser_tab"))
        self.assertTrue(tools.is_allowed("close_application"))
        self.assertTrue(tools.is_allowed("run_user_command"))
        self.assertFalse(tools.requires_approval("open_application"))
        self.assertTrue(tools.requires_approval("close_application"))

    def test_open_safari_fails_when_open_returns_zero_but_no_window(self):
        fake_ok = subprocess.CompletedProcess(["/usr/bin/open"], 0, stdout="", stderr="")
        with patch("modules.light_fixes._os_key", return_value="darwin"):
            with patch("modules.light_fixes._darwin_open", return_value=fake_ok):
                with patch("modules.light_fixes._run_cmd", return_value=fake_ok):
                    with patch("modules.light_fixes._darwin_activate", return_value=(True, "")):
                        with patch("modules.light_fixes._darwin_frontmost_name", return_value="Cursor"):
                            with patch("modules.light_fixes._darwin_window_count", return_value=0):
                                with patch(
                                    "modules.light_fixes.find_matching_processes",
                                    return_value=([], None),
                                ):
                                    tab = open_browser_tab(url=None, browser="Safari")
                                    app = launch_user_application("Safari")
        self.assertFalse(tab["success"])
        self.assertFalse(app["success"])
        self.assertIn("did not come to the front", (tab.get("error") or "").lower())
        self.assertIn("did not come to the front", (app.get("error") or "").lower())
        self.assertNotIn("available tab", (tab.get("error") or "").lower())

    def test_open_safari_succeeds_only_when_window_is_in_front(self):
        fake_ok = subprocess.CompletedProcess(["/usr/bin/open"], 0, stdout="", stderr="")
        with patch("modules.light_fixes._os_key", return_value="darwin"):
            with patch("modules.light_fixes._darwin_open", return_value=fake_ok):
                with patch("modules.light_fixes._run_cmd", return_value=fake_ok):
                    with patch("modules.light_fixes._darwin_activate", return_value=(True, "")):
                        with patch("modules.light_fixes._darwin_frontmost_name", return_value="Safari"):
                            with patch("modules.light_fixes._darwin_window_count", return_value=1):
                                with patch(
                                    "modules.light_fixes.find_matching_processes",
                                    return_value=([object()], None),
                                ):
                                    result = launch_user_application("Safari")
        self.assertTrue(result["success"])
        self.assertTrue(result.get("verified"))

    def test_open_safari_tab_includes_real_error(self):
        fake = subprocess.CompletedProcess(
            ["/usr/bin/open"], 1, stdout="", stderr="LSOpenURLsWithRole failed"
        )
        with patch("modules.light_fixes._os_key", return_value="darwin"):
            with patch("modules.light_fixes._darwin_open", return_value=fake):
                with patch("modules.light_fixes._run_cmd", return_value=fake):
                    with patch(
                        "modules.light_fixes._darwin_activate",
                        return_value=(False, "not allowed to send Apple events"),
                    ):
                        with patch("modules.light_fixes._darwin_frontmost_name", return_value="Cursor"):
                            with patch("modules.light_fixes._darwin_window_count", return_value=0):
                                with patch(
                                    "modules.light_fixes.find_matching_processes",
                                    return_value=([], None),
                                ):
                                    result = open_browser_tab("https://www.google.com", browser="Safari")
        self.assertFalse(result["success"])
        self.assertTrue(result.get("error"))
        self.assertNotIn("available tab", (result.get("error") or "").lower())

    def test_open_settings_succeeds_when_frontmost_even_if_applescript_activate_fails(self):
        fake_ok = subprocess.CompletedProcess(["/usr/bin/open"], 0, stdout="", stderr="")
        with patch("modules.light_fixes._os_key", return_value="darwin"):
            with patch("modules.light_fixes._darwin_open", return_value=fake_ok):
                with patch("modules.light_fixes._run_cmd", return_value=fake_ok):
                    with patch(
                        "modules.light_fixes._darwin_activate",
                        return_value=(False, "System Settings does not understand activate"),
                    ):
                        with patch(
                            "modules.light_fixes._darwin_frontmost_name",
                            return_value="System Settings",
                        ):
                            with patch("modules.light_fixes._darwin_window_count", return_value=1):
                                with patch(
                                    "modules.light_fixes.find_matching_processes",
                                    return_value=([object()], None),
                                ):
                                    result = launch_user_application("settings")
        self.assertTrue(result["success"])
        self.assertEqual(result.get("app_name"), "System Settings")

    def test_new_window_fails_if_app_only_comes_forward(self):
        fake_ok = subprocess.CompletedProcess(["/usr/bin/open"], 0, stdout="", stderr="")
        with patch("modules.light_fixes._os_key", return_value="darwin"):
            with patch("modules.light_fixes._darwin_open", return_value=fake_ok):
                with patch("modules.light_fixes._run_cmd", return_value=fake_ok):
                    with patch("modules.light_fixes._darwin_activate", return_value=(True, "")):
                        with patch("modules.light_fixes._darwin_frontmost_name", return_value="Safari"):
                            with patch("modules.light_fixes._darwin_window_count", return_value=1):
                                with patch("modules.light_fixes._make_new_window", return_value=False):
                                    with patch(
                                        "modules.light_fixes.find_matching_processes",
                                        return_value=([object()], None),
                                    ):
                                        result = launch_user_application("Safari", new_window=True)
        self.assertFalse(result["success"])
        self.assertIn("new", (result.get("error") or result.get("message") or "").lower())

    def test_diy_only_tools_are_not_executed(self):
        tools = PingpalToolRegistry()
        names = {t["name"] for t in tools.openai_tools()}
        self.assertNotIn("renew_network_lease", names)
        self.assertNotIn("restart_print_service", names)
        blocked = tools.execute("renew_network_lease", {})
        self.assertFalse(blocked["success"])
        self.assertTrue(blocked.get("diy_only"))
        self.assertTrue(is_diy_only_tool("renew_network_lease"))
        self.assertEqual(
            filter_auto_tools(["flush_dns_cache", "renew_network_lease", "open_application"]),
            ["flush_dns_cache", "open_application"],
        )


if __name__ == "__main__":
    unittest.main()
