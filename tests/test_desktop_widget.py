import importlib
import sys
import unittest
from unittest import mock


class FakeWindow:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def rec(*a, **k):
            self.calls.append((name, a))
        return rec


class DockTests(unittest.TestCase):
    def setUp(self):
        sys.modules.pop("desktop", None)
        self.d = importlib.import_module("desktop")

    def test_bubble_hugs_the_right_edge_and_is_small(self):
        x, y, w, h = self.d.dock_geometry("bubble", (1920, 1080))
        self.assertEqual(x + w, 1920)
        self.assertLessEqual(w, 80)
        self.assertTrue(300 < y < 800)

    def test_panel_is_on_screen_bottom_right(self):
        x, y, w, h = self.d.dock_geometry("panel", (1920, 1080))
        self.assertLessEqual(x + w, 1920)
        self.assertLessEqual(y + h, 1080)
        self.assertGreater(x, 1920 // 2)

    def test_panel_shrinks_on_short_screens(self):
        _, y, _, h = self.d.dock_geometry("panel", (1366, 650))
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(y + h, 650)

    def test_unknown_screen_still_gives_a_position(self):
        self.assertEqual(len(self.d.dock_geometry("panel", None)), 4)


class ShellTests(unittest.TestCase):
    def setUp(self):
        sys.modules.pop("desktop", None)
        self.d = importlib.import_module("desktop")
        self.app, self.widget = FakeWindow(), FakeWindow()
        self.shell = self.d.Shell(self.app, self.widget, (1920, 1080))

    def names(self, win):
        return [c[0] for c in win.calls]

    def test_minimise_hides_app_and_shows_widget_as_bubble(self):
        self.assertTrue(self.shell.set_mode("bubble"))
        self.assertIn("hide", self.names(self.app))
        self.assertIn("show", self.names(self.widget))
        self.assertIn("resize", self.names(self.widget))
        self.assertIn("ppSetMode('bubble', true)", self.widget.calls[-1][1][0])

    def test_maximise_hides_widget_and_refreshes_app(self):
        self.shell.set_mode("panel")
        self.assertTrue(self.shell.set_mode("app"))
        self.assertIn("hide", self.names(self.widget))
        self.assertIn("show", self.names(self.app))
        self.assertIn("ppOnShow", self.app.calls[-1][1][0])
        self.assertEqual(self.shell.mode, "app")

    def test_bad_mode_is_ignored(self):
        self.assertFalse(self.shell.set_mode("'); alert(1); ('"))
        self.assertEqual(self.app.calls + self.widget.calls, [])

    def test_js_api_only_exposes_a_few_window_actions(self):
        api = self.d.JsApi(self.shell)
        public = [n for n in dir(api) if not n.startswith("_")]
        self.assertEqual(sorted(public), ["minimize", "quit", "set_mode"])

    def test_hover_grows_the_icon_leftwards_without_stealing_focus(self):
        self.shell.set_mode("bubble"); self.widget.calls.clear(); self.app.calls.clear()
        self.assertTrue(self.shell.set_mode("hover"))
        x, y, w, h = self.d.dock_geometry("hover", (1920, 1080))
        self.assertEqual(x + w, 1920)                      # still hugs the right edge
        self.assertGreater(w, self.d.BUBBLE_SIZE[0])
        self.assertEqual(self.app.calls, [])               # app window untouched
        self.assertNotIn("show", self.names(self.widget))  # nothing re-shown, so no focus grab
        self.assertIn("ppSetMode('hover', true)", self.widget.calls[-1][1][0])

    def test_hover_only_works_while_the_widget_is_the_bubble(self):
        self.shell.set_mode("app")
        self.assertFalse(self.shell.set_mode("hover"))

    def test_leaving_hover_returns_to_the_small_icon(self):
        self.shell.set_mode("bubble"); self.shell.set_mode("hover")
        self.assertTrue(self.shell.set_mode("bubble"))
        self.assertEqual(self.widget.calls[-1][1][0].split("(")[1][:8], "'bubble'")

    def test_minimise_hides_the_icon_and_parks_the_app_in_the_dock(self):
        self.shell.set_mode("bubble")
        self.assertTrue(self.shell.minimize())
        self.assertIn("hide", self.names(self.widget))
        self.assertIn("minimize", self.names(self.app))
        self.assertEqual(self.shell.mode, "minimized")

    def test_restoring_from_the_dock_shows_the_full_app_and_no_icon(self):
        self.shell.set_mode("bubble"); self.shell.minimize(); self.widget.calls.clear()
        self.shell.app_restored()
        self.assertEqual(self.shell.mode, "app")
        self.assertIn("hide", self.names(self.widget))

    def test_restore_event_is_ignored_when_not_minimised(self):
        self.shell.set_mode("panel"); self.widget.calls.clear(); self.app.calls.clear()
        self.shell.app_restored()
        self.assertEqual(self.shell.mode, "panel")
        self.assertEqual(self.app.calls + self.widget.calls, [])

    def test_quit_closes_both_windows(self):
        self.shell.quit()
        self.assertIn("destroy", self.names(self.app))
        self.assertIn("destroy", self.names(self.widget))


if __name__ == "__main__":
    unittest.main()
