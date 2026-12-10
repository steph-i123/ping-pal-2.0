#!/usr/bin/env python3
"""
Pingpal desktop launcher.

Pingpal has three shapes:
  * bubble - a small tab docked at the side of your screen (always on top)
  * panel  - click the bubble and a small chat opens next to it
  * app    - the full window: home, chat, past fixes, reminders, account, brain

    python desktop.py            # start as the full app
    python desktop.py --widget   # start minimised as the side bubble

Needs:  pip install pywebview   (without it, Pingpal opens in your browser instead)
"""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

HOST = "127.0.0.1"
PORT = int(os.environ.get("PINGPAL_PORT", "5000"))
BASE_URL = f"http://{HOST}:{PORT}"


def log(msg):
    print(f"[pingpal] {msg}", flush=True)


def port_is_free(port, host=HOST):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) != 0


def pick_port(preferred):
    """Use the preferred port if free; otherwise the next free one (an older Pingpal may still be running)."""
    for port in range(preferred, preferred + 20):
        if port_is_free(port):
            return port
    return preferred

BUBBLE_SIZE = (64, 64)
HOVER_SIZE = (300, 64)   # the bubble grows leftwards into a small bar of options while the mouse is over it
PANEL_SIZE = (400, 620)
APP_SIZE = (1180, 800)
DOCK_MARGIN = 16
TASKBAR_ALLOWANCE = 70  # keeps the panel clear of the Dock / taskbar


def dock_geometry(mode, screen_size=None):
    """(x, y, width, height) for the side widget. Pure function so it can be tested."""
    sw, sh = screen_size or (1440, 900)
    if mode in ("bubble", "hover"):
        w, h = BUBBLE_SIZE if mode == "bubble" else HOVER_SIZE
        return sw - w, max(0, sh // 2 - BUBBLE_SIZE[1] // 2), w, h
    w, h = PANEL_SIZE
    h = min(h, max(300, sh - 2 * DOCK_MARGIN - TASKBAR_ALLOWANCE))
    return max(0, sw - w - DOCK_MARGIN), max(0, sh - h - DOCK_MARGIN - TASKBAR_ALLOWANCE), w, h


# Default button layout inside the hover bar (x, width) in window points, used if the page can't report it.
HOVER_BUTTONS_FALLBACK = [("chat", 12, 100), ("max", 118, 40), ("min", 164, 40), ("exit", 210, 40)]


def widget_rect(mode, screen_size=None):
    x, y, w, h = dock_geometry(mode, screen_size)
    return x, y, w, h


def point_in(rect, px, py, pad=0):
    x, y, w, h = rect
    return x - pad <= px <= x + w + pad and y - pad <= py <= y + h + pad


def hover_button_at(px, py, screen_size=None, rects=None):
    """Which hover-bar button is under the cursor (screen coordinates, y from the top)? 'chat'|'max'|'min'|'exit'|None."""
    bx, by, bw, bh = dock_geometry("hover", screen_size)
    if not point_in((bx, by, bw, bh), px, py):
        return None
    lx, ly = px - bx, py - by
    for name, x, y, w, h in (rects or [(n, bx0, 12, w0, 40) for n, bx0, w0 in HOVER_BUTTONS_FALLBACK]):
        if x <= lx <= x + w and y <= ly <= y + h:
            return name
    return None


class Shell:
    """Switches between the full-app window and the small side-widget window.
    Windows are kept here (not on the object handed to JavaScript) so the web page
    can only call set_mode / quit."""

    def __init__(self, app_window=None, widget_window=None, screen_size=None):
        self._app = app_window
        self._widget = widget_window
        self._screen = screen_size
        self._mode = "app"
        self._keepalive = []
        self._return_to = "app"

    def _js(self, win, code):
        """Call into a page without ever letting a failure break the window switch."""
        try:
            win.evaluate_js(code)
        except Exception as exc:
            log(f"page update skipped: {exc}")

    def _activate(self):
        """On a Mac, make Pingpal the active app so the first click on a button counts."""
        if sys.platform != "darwin":
            return
        try:
            from AppKit import NSApplication
            from PyObjCTools import AppHelper
            # Cocoa must only be touched from the main thread; touching it elsewhere crashes Python.
            AppHelper.callAfter(lambda: NSApplication.sharedApplication().activateIgnoringOtherApps_(True))
        except Exception:
            pass

    def _place(self, mode):
        """Size and position the side window. Done twice because some systems ignore the first resize."""
        x, y, w, h = dock_geometry(mode, self._screen)
        for _ in range(2):
            try:
                self._widget.resize(w, h)
                self._widget.move(x, y)
            except Exception as exc:
                log(f"could not move the side window: {exc}")
            time.sleep(0.05)

    def set_mode(self, mode):
        if mode not in ("bubble", "hover", "panel", "app"):
            return False
        try:
            if mode == "hover":
                # Only grow/shrink the visible widget; never show, hide or focus anything (that would steal focus).
                if self._mode not in ("bubble", "hover"):
                    return False
                self._mode = "hover"
                self._place("hover")
                self._js(self._widget, "window.ppSetMode && window.ppSetMode('hover', true)")
                return True
            self._mode = mode
            if mode == "app":
                try:
                    self._widget.hide()
                except Exception:
                    pass
                try:
                    self._app.restore()   # bring it back if it was minimised to the Dock
                except Exception:
                    pass
                self._app.show()
                self._js(self._app, "window.ppOnShow && window.ppOnShow()")
            else:
                try:
                    self._app.hide()
                except Exception:
                    pass
                self._place(mode)
                self._widget.show()
                self._activate()
                self._js(self._widget, f"window.ppSetMode && window.ppSetMode('{mode}', true); window.ppOnShow && window.ppOnShow()")
            return True
        except Exception as exc:
            log(f"switching to {mode} failed: {exc}")
            self._recover()
            return False

    def _recover(self):
        """Something went wrong mid-switch: put Pingpal back into a state with a usable window."""
        try:
            self._mode = "app"
            self._widget.hide()
            self._app.show()
        except Exception as exc:
            log(f"recovery failed: {exc}")

    def minimize(self):
        """Hide the side icon/panel and keep Pingpal running in the Dock / taskbar."""
        if self._mode == "minimized":
            return True
        self._return_to = "panel" if self._mode in ("panel", "hover") else "app" if self._mode == "app" else "bubble"
        self._mode = "minimized"
        try:
            self._widget.hide()
            self._app.show()
            self._app.minimize()
        except Exception as exc:
            log(f"minimise failed: {exc}")
            self._recover()
            return False
        return True

    def app_restored(self):
        """The person brought the minimised window back from the Dock / taskbar."""
        if self._mode == "minimized":
            back = getattr(self, "_return_to", "app")
            self.set_mode("panel" if back == "panel" else "app")

    def reminder_alert(self, due):
        """A reminder just came due: make sure the person can't miss it, even with the window tucked away."""
        log(f"showing reminder ({len(due)})")
        try:
            if self._mode in ("bubble", "hover"):
                self.set_mode("panel")
            target = self._app if self._mode in ("app", "minimized") else self._widget
            self._js(target, "window.ppPollDue && window.ppPollDue()")
        except Exception as exc:
            log(f"reminder window update failed: {exc}")

    def quit(self):
        for win in (self._widget, self._app):
            try:
                win.destroy()
            except Exception:
                pass

    @property
    def mode(self):
        return self._mode


class HoverWatcher:
    """Watches the mouse from Python so the side icon reacts to hover and clicks even when its window
    isn't the active one (macOS web views get no mouse events then).
    `get_mouse()` returns (x, y_from_top, left_button_down) or None."""

    HOVER_IN = 0.15     # seconds the cursor must rest on the icon
    HOVER_OUT = 0.45    # seconds outside before the bar folds back up

    def __init__(self, shell, get_mouse, screen_size=None, clock=time.monotonic):
        self.shell, self.get_mouse, self.screen, self.clock = shell, get_mouse, screen_size, clock
        self._enter = None
        self._leave = None
        self._was_down = False
        self._armed = True
        self._rects = None

    def _refresh_rects(self):
        self._rects = None
        try:
            raw = self.shell._widget.evaluate_js("window.ppHoverRects ? JSON.stringify(window.ppHoverRects()) : ''")
            if raw:
                self._rects = [(r["name"], r["x"], r["y"], r["w"], r["h"]) for r in json.loads(raw)]
        except Exception:
            self._rects = None

    def tick(self):
        mode = self.shell.mode
        if mode not in ("bubble", "hover"):
            self._enter = self._leave = None
            self._was_down = False
            return
        m = self.get_mouse()
        if not m:
            return
        px, py, down = m
        now = self.clock()
        clicked = down and not self._was_down
        self._was_down = down

        if mode == "bubble":
            on_icon = point_in(dock_geometry("bubble", self.screen), px, py)
            if not on_icon:
                self._armed = True
                self._enter = None
                return
            if clicked:
                log("side icon clicked -> chat")
                self._enter = None
                self.shell.set_mode("panel")
                return
            if not self._armed:
                return
            if self._enter is None:
                self._enter = now
            elif now - self._enter >= self.HOVER_IN:
                self._enter = None
                self._armed = False
                self._leave = None
                if self.shell.set_mode("hover"):
                    threading.Thread(target=self._refresh_rects, daemon=True).start()
            return

        # hover bar is open
        over_bar = point_in(dock_geometry("hover", self.screen), px, py, pad=6)
        if clicked:
            name = hover_button_at(px, py, self.screen, self._rects)
            if name:
                log(f"hover bar button: {name}")
                self._leave = None
                if name == "chat":
                    self.shell.set_mode("panel")
                elif name == "max":
                    self.shell.set_mode("app")
                elif name == "min":
                    self.shell.minimize()
                elif name == "exit":
                    self.shell.quit()
                return
        if over_bar:
            self._leave = None
        else:
            if self._leave is None:
                self._leave = now
            elif now - self._leave >= self.HOVER_OUT:
                self._leave = None
                self._armed = False   # re-arm once the cursor has actually left the icon area
                self.shell.set_mode("bubble")


def mac_mouse():
    """(x, y_from_top, left_down) from AppKit, or None when unavailable."""
    try:
        from AppKit import NSEvent, NSScreen
        loc = NSEvent.mouseLocation()
        height = NSScreen.screens()[0].frame().size.height
        return float(loc.x), float(height - loc.y), bool(NSEvent.pressedMouseButtons() & 1)
    except Exception:
        return None


def windows_mouse():
    try:
        import ctypes
        from ctypes import wintypes
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        down = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        return float(pt.x), float(pt.y), down
    except Exception:
        return None


def start_hover_watcher(shell, screen):
    getter = mac_mouse if sys.platform == "darwin" else windows_mouse if sys.platform.startswith("win") else None
    if getter is None or getter() is None:
        log("cursor tracking unavailable here; the side icon uses page hover events only")
        return None
    watcher = HoverWatcher(shell, getter, screen)

    def loop():
        while True:
            try:
                watcher.tick()
            except Exception as exc:
                log(f"widget watcher: {exc}")
            time.sleep(0.05)
    threading.Thread(target=loop, daemon=True).start()
    log("side icon: cursor tracking on")
    return watcher


def hook_mac_minimize(app_win, shell):
    """Make the yellow minimise button tuck Pingpal to the side icon instead of the Dock."""
    try:
        import objc  # noqa: F401
        from AppKit import NSWindowMiniaturizeButton
        from Foundation import NSObject
        from PyObjCTools import AppHelper

        class _MinHandler(NSObject):
            def pingpalMinimize_(self, sender):
                threading.Thread(target=shell.set_mode, args=("bubble",), daemon=True).start()

        def attach():
            native = getattr(app_win, "native", None)
            nswin = getattr(native, "window", native)
            if callable(nswin) and not hasattr(nswin, "standardWindowButton_"):
                nswin = nswin()
            button = nswin.standardWindowButton_(NSWindowMiniaturizeButton)
            handler = _MinHandler.alloc().init()
            shell._keepalive.append(handler)
            button.setTarget_(handler)
            button.setAction_("pingpalMinimize:")
            log("yellow minimise button now tucks Pingpal to the side")
        AppHelper.callAfter(attach)
    except Exception as exc:
        log(f"could not re-wire the minimise button ({exc}); using the window event instead")


class JsApi:
    """The only functions the web page may call."""

    def __init__(self, shell):
        self.__dict__["_shell"] = shell

    def set_mode(self, mode):
        return self._shell.set_mode(str(mode))

    def minimize(self):
        return self._shell.minimize()

    def quit(self):
        self._shell.quit()


def _screen_size():
    try:
        import webview
        screen = webview.screens[0]
        return screen.width, screen.height
    except Exception:
        return None


def start_flask_server():
    from app import app, socketio
    socketio.run(app, debug=False, host=HOST, port=int(os.environ.get('PINGPAL_PORT', PORT)), allow_unsafe_werkzeug=True)


def _enable_crash_log():
    """If Python ever crashes hard, leave a readable trace in ~/Library/Logs/Pingpal-crash.log."""
    try:
        import faulthandler
        logdir = Path.home() / "Library" / "Logs" if sys.platform == "darwin" else Path.home()
        logdir.mkdir(parents=True, exist_ok=True)
        fh = open(logdir / "Pingpal-crash.log", "a")
        faulthandler.enable(file=fh, all_threads=True)
    except Exception:
        pass


def main():
    _enable_crash_log()
    start_as_widget = "--widget" in sys.argv or os.environ.get("PINGPAL_WIDGET") == "1"
    print("🚀 Starting Pingpal Desktop...")
    os.chdir(Path(__file__).parent.resolve())

    if not Path(".env").exists() and Path("env.example").exists():
        import shutil
        shutil.copy("env.example", ".env")
        print("⚠️  Created .env from the template. See env.example to choose the AI brain.")

    global PORT, BASE_URL
    chosen = pick_port(PORT)
    if chosen != PORT:
        log(f"port {PORT} is busy (an older Pingpal may still be running). Using {chosen} instead. "
            "Close old Pingpal windows or Terminal tabs to avoid seeing an old version.")
        PORT = chosen
        BASE_URL = f"http://{HOST}:{PORT}"
    os.environ["PINGPAL_PORT"] = str(PORT)
    os.environ["PINGPAL_DESKTOP"] = "1"   # lets the desktop window run its native-to-page calls

    server = threading.Thread(target=start_flask_server, daemon=True)
    server.start()

    import urllib.request
    for _ in range(40):
        try:
            urllib.request.urlopen(BASE_URL + "/", timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        print("❌ The server did not start. Check the messages above.")
        sys.exit(1)
    print(f"✅ Pingpal is running at {BASE_URL}")

    try:
        import webview
    except ImportError:
        if os.environ.get("PINGPAL_REQUIRE_NATIVE") == "1":
            print("pywebview is not installed, so Pingpal will not open at login. Run: pip install pywebview")
            return
        print("📦 pywebview is not installed, so opening Pingpal in your browser instead.")
        print("   For the desktop widget: pip install pywebview")
        import webbrowser
        webbrowser.open(BASE_URL)
        try:
            server.join()
        except KeyboardInterrupt:
            print("\n👋 Pingpal stopped")
        return

    screen = _screen_size()
    shell = Shell(screen_size=screen)
    api = JsApi(shell)
    x, y, w, h = dock_geometry("bubble", screen)

    app_win = webview.create_window(
        "Pingpal", f"{BASE_URL}/?window=app&native=1", js_api=api,
        width=APP_SIZE[0], height=APP_SIZE[1], min_size=(900, 600), text_select=True,
        hidden=start_as_widget,
    )
    widget_win = webview.create_window(
        "Pingpal widget", f"{BASE_URL}/?window=widget&native=1&mode=bubble", js_api=api,
        width=w, height=h, x=x, y=y, frameless=True, on_top=True, easy_drag=False,
        resizable=False, text_select=True, hidden=not start_as_widget,
    )
    shell._app, shell._widget = app_win, widget_win

    def _tuck_away():
        time.sleep(0.15)   # let the close/minimise finish first, otherwise the window stays on screen
        shell.set_mode("bubble")
        time.sleep(0.2)
        try:
            app_win.hide()
        except Exception:
            pass

    def _closing():
        # Closing the big window tucks Pingpal away as the side icon instead of quitting.
        if shell.mode == "app":
            threading.Thread(target=_tuck_away, daemon=True).start()
            return False
        return True
    app_win.events.closing += _closing
    try:
        app_win.events.restored += lambda: threading.Thread(target=shell.app_restored, daemon=True).start()
    except Exception:
        pass
    try:
        def _minimized():
            if shell.mode == "app":
                threading.Thread(target=_tuck_away, daemon=True).start()
        app_win.events.minimized += _minimized
    except Exception:
        pass
    try:
        app_win.events.shown += lambda: hook_mac_minimize(app_win, shell) if sys.platform == "darwin" else None
    except Exception:
        pass

    shell._mode = "bubble" if start_as_widget else "app"
    try:
        from modules import pp_api
        pp_api.ON_DUE = lambda due: threading.Thread(target=shell.reminder_alert, args=(due,), daemon=True).start()
    except Exception as exc:
        log(f"reminder pop-up hook unavailable: {exc}")

    def _after_start():
        if sys.platform == "darwin":
            time.sleep(1.0)
            hook_mac_minimize(app_win, shell)
        start_hover_watcher(shell, screen)

    webview.start(_after_start)


if __name__ == "__main__":
    main()
