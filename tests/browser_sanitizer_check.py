"""Runs the chat.html HTML sanitizer in headless Chromium against attack payloads.
Needs: playwright + chromium. Run: python3 tests/browser_sanitizer_check.py"""
import re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

src = Path(__file__).resolve().parent.parent.joinpath("templates/chat.html").read_text()
code = re.search(r"const PP_ALLOWED_TAGS[\s\S]*?\n}\n\n// ---- Image attach", src).group(0).replace("// ---- Image attach", "")

CASES = [
    ('<img src=x onerror="window.pwned=1">', ["onerror", "src=\"x\""]),
    ('<script>window.pwned=1</script>hello', ["<script"]),
    ('<a href="javascript:alert(1)">click</a>', ["javascript:"]),
    ('<iframe src="https://evil.example"></iframe>', ["<iframe"]),
    ('<svg onload="window.pwned=1"></svg>', ["<svg", "onload"]),
    ('<p style="x" onclick="window.pwned=1">hi</p>', ["onclick", "style=\"x\""]),
    ('<img src="https://evil.example/track.png">', ["evil.example"]),
    ('<img src="/static/illustrations/../../app.py">', ["app.py"]),
    ('<button onclick="window.pwned=1">go</button>', ["<button", "onclick"]),
    ('<form action="https://evil.example"><input name=p></form>', ["<form", "<input"]),
]
KEEP = [
    ('<img src="/static/illustrations/ethernet_cable.svg" alt="cable">', "/static/illustrations/ethernet_cable.svg"),
    ('<img src="/api/uploads/' + "a" * 32 + '">', "/api/uploads/"),
    ('<a href="https://example.com">x</a>', 'href="https://example.com"'),
    ('<strong>bold</strong> <code>ls</code>', "<strong>bold</strong>"),
]
bad = 0
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(); page.set_content("<html><body></body></html>")
    page.evaluate(code)
    for html, forbidden in CASES:
        out = page.evaluate("h => ppSanitizeHtml(h)", html)
        page.evaluate("h => { document.body.innerHTML = h }", out)
        pwned = page.evaluate("window.pwned === 1")
        hit = [f for f in forbidden if f in out]
        status = "FAIL" if (hit or pwned) else "ok"
        bad += status == "FAIL"
        print(f"{status:4} {html[:60]!r} -> {out[:60]!r}")
    for html, must in KEEP:
        out = page.evaluate("h => ppSanitizeHtml(h)", html)
        status = "ok" if must in out else "FAIL"
        bad += status == "FAIL"
        print(f"{status:4} keeps {html[:50]!r}")
    b.close()
sys.exit(1 if bad else 0)
