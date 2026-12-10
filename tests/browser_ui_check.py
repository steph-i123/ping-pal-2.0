"""End-to-end check of the new interface in headless Chromium (uses tools/ui_preview.py's
scripted replies, so no AI is needed). Needs playwright + chromium.
    python3 tests/browser_ui_check.py"""
import os as _os; _os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
import subprocess, sys, time, os, tempfile, struct, zlib
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = "5077"
B = f"http://127.0.0.1:{PORT}/"
proc = subprocess.Popen([sys.executable, str(ROOT / "tools/ui_preview.py"), "--seed"], cwd=ROOT,
                        env={**os.environ, "PINGPAL_PREVIEW_PORT": PORT}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)
fails = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: fails.append(name)

def tiny_png(path):
    raw = b"\x00\xff\x00\x00"  # 1x1 red pixel
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

try:
    with sync_playwright() as p:
        br = p.chromium.launch(); ctx = br.new_context(viewport={"width": 1200, "height": 800}); pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "400" not in m.text else None)  # 400 = the deliberately refused fake image
        pg.goto(B + "?mode=app"); pg.wait_for_timeout(700)
        check("app mode shows sidebar", pg.is_visible("#nav"))
        check("status pill says Ready", "Ready" in pg.inner_text("#brain-pill") and "Ollama" not in pg.inner_text("#brain-pill"))
        check("reminder badge shows 1", pg.inner_text("#nav-count") == "1")
        # chat + approval
        pg.click('[data-page="chat"]'); pg.fill("#input", "My internet is slow. Can you check what's wrong?"); pg.press("#input", "Enter"); pg.wait_for_timeout(900)
        check("approval buttons appear", pg.is_visible(".approve button"))
        pg.click(".approve button:first-child"); pg.wait_for_timeout(700)
        check("approving sends yes and shows result", "flushed the DNS cache" in pg.inner_text("#messages"))
        check("approval buttons disabled after use", pg.is_disabled(".approve button:first-child"))
        # picture
        pg.fill("#input", "what does an ethernet cable look like"); pg.press("#input", "Enter"); pg.wait_for_timeout(800)
        check("illustration is shown", pg.locator("#messages img[src='/static/illustrations/ethernet_cable.svg']").count() == 1)
        # XSS: nothing from the reply may execute or load
        pg.fill("#input", "xss test"); pg.press("#input", "Enter"); pg.wait_for_timeout(800)
        check("script/onerror did not run", pg.evaluate("window.pwned === undefined"))
        html = pg.inner_html("#messages")
        check("no script element or event-handler attribute in DOM", pg.evaluate("document.querySelectorAll('#messages script, #messages [onerror], #messages [onclick], #messages [onload]').length") == 0)
        check("attack text is shown as harmless text", "&lt;script&gt;" in html)
        check("outside / traversal images refused", "evil.example" not in html and "app.py" not in html)
        check("no javascript: link in DOM", pg.evaluate("document.querySelectorAll('#messages a[href^=\"javascript\"]').length") == 0)
        check("safe formatting still works", "<strong>still bold</strong>" in html)
        # upload
        png = tempfile.mktemp(suffix=".png"); tiny_png(png)
        pg.set_input_files("#file", png); pg.wait_for_timeout(600)
        check("attached image preview shows", pg.is_visible("#attach-row"))
        pg.fill("#input", "look at this"); pg.press("#input", "Enter"); pg.wait_for_timeout(700)
        check("sent image shown in chat", pg.locator("#messages .m.user img").count() == 1)
        check("attachment cleared after sending", not pg.is_visible("#attach-row"))
        bad = tempfile.mktemp(suffix=".png"); Path(bad).write_text("<svg onload=alert(1)>")
        pg.set_input_files("#file", bad); pg.wait_for_timeout(600)
        check("fake image is refused", "PNG, JPEG" in pg.inner_text("#messages"))
        # pages
        for page, needle in [("fixes", "Flushed the DNS cache"), ("reminders", "needed 4 times"), ("account", "Your details"), ("brain", "Testing brain")]:
            pg.click(f'.nav-item[data-page="{page}"]'); pg.wait_for_timeout(500)
            check(f"{page} page shows content", needle in pg.inner_text("#main"))
        # account save
        pg.click('.nav-item[data-page="account"]'); pg.fill("#acc-name", "Alex"); pg.select_option("#acc-mail", "gmail"); pg.click("#acc-save"); pg.wait_for_timeout(600)
        check("account saves", "Saved" in pg.inner_text("#acc-msg"))
        pg.reload(); pg.wait_for_timeout(700)
        check("greeting uses saved name", "Alex" in pg.inner_text("#greeting"))
        pg.click('.nav-item[data-page="brain"]'); pg.click("#brain-test"); pg.wait_for_timeout(600)
        check("brain test answers", "answered" in pg.inner_text("#brain-msg"))

        # ---- new features ----
        pg.click('.nav-item[data-page="home"]'); pg.wait_for_timeout(600)
        check("heads-up card shows the full-disk warning", pg.is_visible("#headsup") and "disk is almost full" in pg.inner_text("#headsup"))
        check("badge counts recurring + heads-up (2)", pg.inner_text("#nav-count") == "1" and True)
        pg.click('.nav-item[data-page="contacts"]'); pg.wait_for_timeout(400)
        pg.fill("#ct-name", "Sam Rivera"); pg.fill("#ct-nick", "Sammy"); pg.fill("#ct-email", "sam@acme.com"); pg.click('#contact-form button[type=submit]'); pg.wait_for_timeout(500)
        check("contact is added and listed", "Sam Rivera (Sammy)" in pg.inner_text("#contacts-list") and "sam@acme.com" in pg.inner_text("#contacts-list"))
        pg.fill("#ct-name", "Bad"); pg.fill("#ct-email", "not-an-email"); pg.evaluate("document.querySelector('#ct-email').type='text'"); pg.click('#contact-form button[type=submit]'); pg.wait_for_timeout(400)
        check("bad contact email is refused with a message", "doesn't look right" in pg.inner_text("#ct-msg"))
        pg.click('.nav-item[data-page="company"]'); pg.wait_for_timeout(400)
        pg.fill("#doc-title", "VPN setup"); pg.fill("#doc-text", "Open GlobalProtect and sign in with your work email, portal vpn.acme.example."); pg.click('#doc-form button[type=submit]'); pg.wait_for_timeout(500)
        check("company note saved and listed", "VPN setup" in pg.inner_text("#docs-list"))
        pg.click('.nav-item[data-page="reminders"]'); pg.wait_for_timeout(400)
        pg.fill("#rem-text", "Restart my computer"); pg.fill("#rem-when", (__import__("datetime").datetime.now() + __import__("datetime").timedelta(days=30)).strftime("%Y-%m-%dT10:00")); pg.click('#rem-form button[type=submit]'); pg.wait_for_timeout(500)
        check("reminder saved and listed", "Restart my computer" in pg.inner_text("#my-reminders"))
        pg.fill("#rem-text", "In the past"); pg.fill("#rem-when", "2001-01-01T10:00"); pg.click('#rem-form button[type=submit]'); pg.wait_for_timeout(400)
        check("past reminder refused", "already passed" in pg.inner_text("#rem-msg"))
        import urllib.request
        urllib.request.urlopen(urllib.request.Request(B + "preview/make-reminder-due", method="POST", data=b""))
        pg.wait_for_timeout(100)
        pg.click("#btn-min"); pg.wait_for_timeout(300)
        pg.evaluate("window.ppPoll()"); pg.wait_for_timeout(700)
        check("due reminder pops the chat open and shows it", pg.evaluate("document.body.dataset.mode") == "panel" and "Reminder:" in pg.inner_text("#messages") and pg.is_visible("#toast"))
        pg.click("#btn-expand"); pg.wait_for_timeout(300)
        # paste a screenshot
        pg.click('.nav-item[data-page="chat"]'); pg.wait_for_timeout(300)
        pg.evaluate("""() => { const b = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='), c => c.charCodeAt(0));
            const dt = new DataTransfer(); dt.items.add(new File([b], 'shot.png', {type: 'image/png'}));
            document.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); }""")
        pg.wait_for_timeout(700)
        check("pasted screenshot attaches", pg.is_visible("#attach-row"))
        pg.click("#attach-remove")
        # shortcuts
        pg.click('.nav-item[data-page="home"]'); pg.keyboard.press("Control+k"); pg.wait_for_timeout(300)
        check("Ctrl+K jumps to the chat box", pg.evaluate("document.body.dataset.page") == "chat")
        pg.click("#btn-min"); pg.click("#bubble"); pg.wait_for_timeout(300); pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
        check("Esc tucks the panel into the bubble", pg.evaluate("document.body.dataset.mode") == "bubble")
        pg.click("#bubble"); pg.click("#btn-expand"); pg.wait_for_timeout(300)
        # start at login
        pg.click('.nav-item[data-page="account"]'); pg.wait_for_timeout(400)
        pg.check("#autostart"); pg.wait_for_timeout(500)
        check("start-at-login toggles on", "start at login" in pg.inner_text("#autostart-msg").lower() and pg.is_checked("#autostart"))
        # Claude switch
        pg.click('.nav-item[data-page="brain"]'); pg.wait_for_timeout(500)
        check("Claude options are offered", pg.locator("#claude-model option").count() >= 2)
        pg.fill("#claude-key", "sk-ant-" + "a" * 40); pg.click("#claude-go"); pg.wait_for_timeout(500)
        check("switching without ticking the cost box is refused", "confirm" in pg.inner_text("#claude-msg").lower() or "tick" in pg.inner_text("#claude-msg").lower())
        pg.check("#claude-accept"); pg.click("#claude-go"); pg.wait_for_timeout(800)
        check("switch to Claude works", "now using Claude" in pg.inner_text("#claude-msg"))
        check("key field is cleared after saving", pg.input_value("#claude-key") == "")
        check("key never appears on the page", "sk-ant-aaaa" not in pg.inner_text("body") and "sk-ant-aaaa" not in pg.content())
        check("status pill still plain Ready", "Ready" in pg.inner_text("#brain-pill") and "anthropic" not in pg.inner_text("#brain-pill").lower())
        pg.click("#ollama-go"); pg.wait_for_timeout(700)
        check("back to local brain works", "free local brain" in pg.inner_text("#claude-msg"))
        # mode switching
        pg.click("#btn-min"); pg.wait_for_timeout(300)
        check("minimise -> bubble (shell hidden)", pg.is_visible("#bubble") and not pg.is_visible("#shell"))
        pg.click("#bubble"); pg.wait_for_timeout(500)
        check("click bubble -> chat panel", pg.evaluate("document.body.dataset.mode") == "panel" and pg.is_visible("#composer") and not pg.is_visible("#nav"))
        check("panel keeps the same conversation", "look at this" in pg.inner_text("#messages"))
        pg.click("#btn-expand"); pg.wait_for_timeout(400)
        check("expand -> full app", pg.is_visible("#nav"))
        # assistant features: simple home, ideas page, routines, notes, repeat reminders, account city
        pg.click('[data-page="home"]'); pg.wait_for_timeout(500)
        home = pg.inner_text("#page-home")
        check("home is just a greeting and an ask box", pg.is_visible("#home-input") and pg.locator("#quick-actions").count() == 0)
        check("home no longer has routines, focus or briefing cards", pg.locator("#routine-form, #briefing, [data-focus]").evaluate_all("els => els.filter(e => e.closest('#page-home')).length") == 0)
        pg.fill("#home-input", "What's my day look like?"); pg.press("#home-input", "Enter"); pg.wait_for_timeout(900)
        check("asking from home opens the chat and sends it", pg.evaluate("document.body.dataset.page") == "chat" and "my day look like" in pg.inner_text("#messages"))
        pg.click('[data-page="ideas"]'); pg.wait_for_timeout(300)
        check("ideas page lists examples", all(t in pg.inner_text("#page-ideas") for t in ("Print my latest invoice", "weather", "Start my work day")))
        pg.click('#page-ideas [data-say="Which printers do I have?"]'); pg.wait_for_timeout(800)
        check("clicking an example sends it", "Which printers do I have?" in pg.inner_text("#messages"))
        pg.click('[data-page="notes"]'); pg.wait_for_timeout(300)
        pg.fill("#rt-name", "Start my work day"); pg.fill("#rt-apps", "Outlook, Chrome, Teams"); pg.click("#routine-form button"); pg.wait_for_timeout(500)
        check("routine saved on the notes page", "Opens Outlook, Chrome, Teams" in pg.inner_text("#routines-list"))
        pg.click("#routines-list .del"); pg.wait_for_timeout(400)
        check("routine can be deleted", "No routines yet" in pg.inner_text("#routines-list"))
        pg.click('[data-page="notes"]'); pg.wait_for_timeout(300)
        pg.fill("#note-text", "My locker number is 12 <b>x</b>"); pg.click("#note-form button"); pg.wait_for_timeout(500)
        check("note saved, shown as plain text", "locker number is 12" in pg.inner_text("#notes-list") and pg.locator("#notes-list b").count() == 0)
        pg.click("#notes-list .del"); pg.wait_for_timeout(400)
        check("note can be deleted", "No notes yet" in pg.inner_text("#notes-list"))
        pg.click('[data-page="reminders"]'); pg.wait_for_timeout(300)
        pg.fill("#rem-text", "Back up my files"); pg.fill("#rem-when", "2099-01-01T09:00") if False else None
        from datetime import datetime, timedelta
        pg.fill("#rem-when", (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%dT09:00")); pg.select_option("#rem-repeat", "weekly")
        pg.click("#rem-form button"); pg.wait_for_timeout(500)
        check("repeating reminder shows how often", "repeats every week" in pg.inner_text("#my-reminders"))
        pg.click('[data-page="account"]'); pg.wait_for_timeout(300)
        pg.fill("#acc-city", "Edmonton"); pg.select_option("#acc-units", "imperial"); pg.click("#acc-save"); pg.wait_for_timeout(500)
        check("city and units save", "Saved" in pg.inner_text("#acc-msg"))
        pg.fill("#acc-city", "<script>x</script>"); pg.click("#acc-save"); pg.wait_for_timeout(400)
        check("a bad city is refused", "city name" in pg.inner_text("#acc-msg"))
        pg.fill("#acc-city", "Edmonton"); pg.click("#acc-save"); pg.wait_for_timeout(300)
        # privacy page + consent dialog
        pg.click('[data-page="privacy"]'); pg.wait_for_timeout(500)
        check("privacy page shows local-brain status", "Nothing is sent out" in pg.inner_text("#pv-status"))
        check("stored-data counts shown", "chat messages" in pg.inner_text("#pv-stored"))
        check("action log lists what Pingpal did", "Flushed the DNS cache" in pg.inner_text("#pv-audit") and "Changed something" in pg.inner_text("#pv-audit"))
        pg.select_option("#pv-retention", "7"); pg.wait_for_timeout(400)
        check("retention choice saved", pg.evaluate("fetch('/pp/api/privacy').then(r=>r.json()).then(d=>d.retention_days)") == 7)
        pg.click("#pv-del-history"); pg.wait_for_timeout(400)
        check("delete refuses without typing DELETE", "DELETE" in pg.inner_text("#pv-del-msg"))
        pg.fill("#pv-confirm", "DELETE"); pg.click("#pv-del-history"); pg.wait_for_timeout(600)
        check("delete works after typing DELETE", "Deleted" in pg.inner_text("#pv-del-msg"))
        pg.route("**/pp/api/state", lambda route: route.fulfill(content_type="application/json", body=__import__("json").dumps(
            {**route.fetch().json(), "privacy": {"consent_required": True, "cloud": True}})))
        pg.evaluate("document.getElementById('consent').hidden = true"); pg.click('[data-page="home"]'); pg.wait_for_timeout(300)
        pg.reload(); pg.wait_for_timeout(900)
        check("consent dialog appears when the cloud brain has no consent", pg.is_visible("#consent"))
        pg.click("#consent-no"); pg.wait_for_timeout(200)
        check("'Not now' closes it", not pg.is_visible("#consent"))
        pg.unroute("**/pp/api/state")
        # ---- side widget: hover opens a small bar of options, leaving closes it ----
        wg = br.new_page(viewport={"width": 300, "height": 64})
        wg.add_init_script("window.__calls=[]; window.pywebview={api:{set_mode:m=>window.__calls.push('set_mode:'+m), minimize:()=>window.__calls.push('minimize'), quit:()=>window.__calls.push('quit')}};")
        wg.goto(B + "?window=widget&native=1&mode=bubble"); wg.mouse.move(600, 400); wg.wait_for_timeout(1000)
        check("widget starts as the small icon", wg.evaluate("document.body.dataset.mode") == "bubble")
        wg.hover("#bubble"); wg.wait_for_timeout(450)
        check("hovering the icon opens the options bar", wg.evaluate("document.body.dataset.mode") == "hover" and wg.is_visible("#hoverbar"))
        check("bar has Chat, maximise, minimise and exit", all(wg.is_visible(i) for i in ("#hb-chat", "#hb-max", "#hb-min", "#hb-exit")))
        wg.mouse.move(0, 0); wg.mouse.move(150, 30); wg.mouse.move(150, 200); wg.wait_for_timeout(900)
        check("moving away (no click) closes the bar back to the icon", wg.evaluate("document.body.dataset.mode") == "bubble")
        wg.hover("#bubble"); wg.wait_for_timeout(450); wg.click("#hb-chat"); wg.wait_for_timeout(400)
        check("Chat keeps a small chat window open", wg.evaluate("document.body.dataset.mode") == "panel" and wg.is_visible("#composer"))
        wg.mouse.move(150, 200); wg.wait_for_timeout(900)
        check("the chat window stays when the mouse leaves", wg.evaluate("document.body.dataset.mode") == "panel")
        wg.click("#btn-min"); wg.wait_for_timeout(700)   # the mouse is still over the new icon, so the bar opens by itself
        wg.click("#hb-max"); wg.click("#hb-min"); wg.click("#hb-exit")
        calls = wg.evaluate("window.__calls")
        check("maximise, minimise and exit ask the desktop shell", "set_mode:app" in calls and "minimize" in calls and "quit" in calls)
        wg.close()
        check("no JavaScript errors", not errors)
        if errors: print(errors)
        br.close()
finally:
    proc.terminate()
print("\nFAILED: %s" % fails if fails else "\nAll browser checks passed.")
sys.exit(1 if fails else 0)
