"""
See the new Pingpal interface WITHOUT the AI engine (no Ollama, no key needed).
Replies are scripted stand-ins, so this only shows the look and the flows.

    python3 tools/ui_preview.py          # then open http://127.0.0.1:5055
    python3 tools/ui_preview.py --seed   # also fill in sample fix history
"""
import os as _os; _os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from flask import Flask, jsonify, request  # noqa: E402

from modules import image_upload, local_store, pp_api, privacy  # noqa: E402
from modules.chat_database import ChatDatabase  # noqa: E402
from modules.local_guard import install_security  # noqa: E402

PORT = int(os.environ.get("PINGPAL_PREVIEW_PORT", "5055"))


class FakeProvider:
    name, model, source, is_paid, supports_vision = "ollama", "llama3.2:1b (preview)", "local", False, False

    def health_check(self):
        return SimpleNamespace(ready=True, status="ready", message="Preview mode: scripted replies, no real AI.")

    def chat(self, messages, tools=None, system_prompt=None):
        return SimpleNamespace(text="Pingpal brain is working.", error_code=None)


class FakeAutostart:
    """Preview only: remembers the toggle in memory instead of touching your login items."""
    on = False

    def status(self):
        return {"enabled": self.on}

    def enable(self):
        FakeAutostart.on = True
        return {"success": True, "enabled": True, "message": "(preview) Pingpal would start at login."}

    def disable(self):
        FakeAutostart.on = False
        return {"success": True, "enabled": False, "message": "(preview) Start at login is off."}


def make_app(seed=False, db_dir=None):
    work = Path(db_dir or tempfile.mkdtemp())
    local_store.set_store(local_store.LocalStore(work / "preview_data.db"))   # throwaway, never your real data
    pp_api.PROFILE_PATH = work / "profile.json"
    privacy.PRIVACY_PATH = work / "privacy.json"                 # consent, retention: also throwaway
    image_upload.UPLOAD_DIR = work / "uploads"
    image_upload.UPLOAD_DIR.mkdir(exist_ok=True)
    local_store.DEFAULT_PATH = work / "preview_data.db"
    pp_api.autostart_mod = FakeAutostart()
    db = ChatDatabase(str(work / "preview.db"))
    if seed:
        for _ in range(4):
            db.log_activity("seed", "flush_dns_cache", False, True, "Flushed the DNS cache", True, "It refills by itself; nothing to undo.")
        db.log_activity("seed", "clear_user_temp_files", False, True, "Cleared temporary files (212 MB)", False, None)
        db.log_activity("seed", "restart_application", False, False, "Restarting Outlook didn't work", True, None)
    handler = SimpleNamespace(provider=FakeProvider(), chat_database=db, tools=SimpleNamespace(openai_tools=lambda: [{"name": "x"}]))
    env_file = work / ".env"
    app = Flask(__name__, static_folder=str(ROOT / "static"), template_folder=str(ROOT / "templates"))
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
    install_security(app, port=PORT)
    class ClaudeStandIn(FakeProvider):
        name, is_paid, supports_vision = "anthropic", True, True

    def factory(**kw):
        return ClaudeStandIn() if kw.get("provider_name") == "anthropic" else FakeProvider()

    heads_up = [{"id": "disk", "level": "warn", "title": "Your disk is almost full",
                 "detail": "Only 9 GB (6%) is free. Computers slow down and updates fail when the disk fills up.",
                 "ask_prompt": "My disk only has 6% free. What can I safely clear?"}] if seed else []
    app.register_blueprint(pp_api.create_blueprint(handler, provider_factory=factory, env_path=env_file, health_fn=lambda: heads_up))

    @app.route("/preview/make-reminder-due", methods=["POST"])
    def make_due():
        import sqlite3
        with sqlite3.connect(str(local_store.get_store().path)) as c:
            c.execute("UPDATE reminders SET due_utc='2000-01-01T00:00:00' WHERE delivered=0")
        return jsonify(ok=True)

    @app.route("/api/chat", methods=["POST"])
    def chat():
        data = request.get_json(silent=True) or {}
        text = (data.get("message") or "").strip()
        low = text.lower()
        if low.startswith("yes"):
            reply = {"response": "Done. I flushed the DNS cache.\n\n**Verification:** a test lookup of a website now works.", "approval_required": False}
        elif low.startswith("no"):
            reply = {"response": "No problem, I didn't change anything.", "approval_required": False}
        elif "xss" in low:
            reply = {"response": '<img src=x onerror="window.pwned=1"><script>window.pwned=1</script>**still bold** ![a](https://evil.example/a.png) ![b](/static/../app.py) [click](javascript:alert(1))', "approval_required": False}
        elif "ethernet" in low or "picture" in low:
            reply = {"response": "An Ethernet cable has a clear plastic plug (RJ45) with a small clip.\n\n![An Ethernet cable](/static/illustrations/ethernet_cable.svg)", "approval_required": False}
        elif "slow" in low:
            reply = {"response": "I checked your connection: your router answers, but websites take a long time to look up (DNS).\n\nI can clear your DNS cache. It's safe and reversible. **Want me to do that?**", "approval_required": True}
        else:
            reply = {"response": "(Preview mode) I heard: " + text[:200], "approval_required": False}
        db.store_message(data.get("session_id") or "x", text, reply["response"], "preview", "conversation")
        return jsonify(reply)

    @app.route("/api/upload-image", methods=["POST"])
    def upload():
        f = request.files.get("image")
        res = image_upload.save_image(f.read(image_upload.MAX_BYTES + 1) if f else b"")
        return jsonify(res), (200 if res.get("success") else 400)

    return app


if __name__ == "__main__":
    app = make_app(seed="--seed" in sys.argv)
    print(f"Preview running: http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    app.run(host="127.0.0.1", port=PORT, debug=False)
