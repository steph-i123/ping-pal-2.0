#!/usr/bin/env python3
from __future__ import annotations

import platform
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.app_resolver import (
    discover_installed_applications,
    resolve_application,
    sample_unseen_installed_apps,
)
from modules.fix_loop import FixLoop
from modules.light_fixes import launch_user_application, parse_user_action


DEVELOPMENT_EXAMPLES = [
    "spotify",
    "discord",
    "safari",
    "google chrome",
    "chrome",
    "microsoft word",
    "figma beta",
    "notion calendar",
    "vs code",
    "visual studio code",
    "slack",
    "terminal",
    "system settings",
    "notes",
]


@unittest.skipUnless(platform.system().lower() == "darwin", "dynamic app resolver test is macOS-specific")
class TestAppResolverGeneralization(unittest.TestCase):
    def test_dynamic_unseen_installed_apps_route_through_same_open_handler(self):
        sampled = sample_unseen_installed_apps(count=10, exclude_names=DEVELOPMENT_EXAMPLES)
        self.assertGreaterEqual(
            len(sampled),
            10,
            "Need at least 10 dynamically discovered non-example apps on this machine.",
        )
        phrase_templates = [
            "open {name}",
            "launch {name}",
            "can u bring up {name}",
            "start {name}",
            "fire up {name}",
        ]
        for idx, app in enumerate(sampled):
            phrase = phrase_templates[idx % len(phrase_templates)].format(name=app["display_name"])
            action = parse_user_action(phrase)
            self.assertEqual(action["kind"], "launch", phrase)
            self.assertTrue(action["app_name"], phrase)
            recs = FixLoop.recommend_tools(phrase, max_tools=1)
            self.assertTrue(recs, phrase)
            self.assertEqual(recs[0]["name"], "open_application", phrase)
            self.assertEqual(recs[0]["arguments"].get("app_name"), app["display_name"], phrase)
            resolved = resolve_application(app["display_name"])
            self.assertTrue(resolved["success"], phrase)
            self.assertEqual(resolved.get("resolved_name"), app["display_name"], phrase)
            with patch(
                "modules.light_fixes.bring_app_forward",
                return_value={
                    "success": True,
                    "app_name": app["display_name"],
                    "verified": True,
                    "message": f"{app['display_name']} is open and in front.",
                },
            ):
                launch = launch_user_application(app["display_name"])
            self.assertTrue(launch["success"], phrase)
            self.assertEqual(launch.get("requested_name"), app["display_name"], phrase)
            self.assertEqual(launch.get("resolved_name"), app["display_name"], phrase)

    def test_fake_app_reports_not_found(self):
        fake = "SuperFakeApplicationXYZ"
        action = parse_user_action(f"open {fake}")
        self.assertEqual(action["kind"], "launch")
        result = launch_user_application(fake)
        self.assertFalse(result["success"])
        self.assertEqual(result.get("reason"), "application_not_found")
        self.assertIn("couldn't find", (result.get("error") or "").lower())

    def test_aliases_do_not_define_openability(self):
        installed = discover_installed_applications(refresh=True)
        installed_names = {app["display_name"].lower() for app in installed}
        self.assertGreater(len(installed_names), 10)
        for unexpected in ("spotify", "discord", "slack", "notion calendar", "figma beta"):
            if unexpected in installed_names:
                resolved = resolve_application(unexpected)
                self.assertTrue(resolved["success"])
                self.assertEqual(resolved.get("reason"), "exact_match")


if __name__ == "__main__":
    unittest.main()
