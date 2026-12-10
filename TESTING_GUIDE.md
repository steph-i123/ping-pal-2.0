## Quick install (start here)

1. Install Python 3.9 or newer from python.org (Windows: tick "Add Python to PATH").
2. Unzip Pingpal. **Windows:** double-click `Install-Pingpal.bat`. **Mac:** double-click `Install-Pingpal.command` (first time: right-click, Open). Or run `python setup_pingpal.py`.
3. When it asks for your Claude key, paste it (nothing shows as you type) and press Enter. It is saved only in the `.env` file on your computer. Press Enter with nothing to use local Ollama instead.
4. Pingpal starts. Next time, run `python desktop.py` from the Pingpal folder.

If Pingpal doesn't seem to use Claude, run `python tools/check_claude.py` (with the environment active). It says in plain words what's missing and never prints your key.

To change the key later, open `.env` in Notepad and edit the `ANTHROPIC_API_KEY=` line.

# Pingpal: how to run and test (read this first)

## What Pingpal looks like now
One interface, three shapes:
- **Bubble**: a small tab on the side of the screen, always on top.
- **Chat panel**: click the bubble and a small chat opens. The expand button (⤢) opens the full app.
- **Full app**: Home (quick actions), Chat, Past fixes, Reminders (problems that keep coming back), Account (name, email, where email drafts open), Brain (which AI is running, with a test button). The "–" button shrinks it back to the bubble.

## Step 1: Install the free testing brain (Ollama)
1. Install Ollama from https://ollama.com and open it.
2. In Terminal: `ollama pull llama3.2:3b`
3. In your `.env` file set `AI_MODEL=llama3.2:3b` (the default `llama3.2:1b` is faster but often confused; `llama3.1:8b` is better if you have about 8 GB of free memory).

## Step 2: Install and start Pingpal
```
cd ~/Downloads/pingpal-code-share
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.example .env
python3 run.py
```
Open http://localhost:5000 in your browser. In a browser, the bubble and chat panel appear inside the browser tab (use the – and ⤢ buttons to try them).

## Step 3 (optional): the real desktop widget
```
pip install pywebview
python3 desktop.py            # starts as the full app
python3 desktop.py --widget   # starts as the side bubble
```
Closing the big window tucks Pingpal away as the bubble. "Quit Pingpal" is on the Account page.

## Just want to look at the design first?
`python3 tools/ui_preview.py --seed` then open http://127.0.0.1:5055. No Ollama or key needed; replies are scripted stand-ins.

## Switch to the Claude brain (no file editing)
Open **Brain** in the app, paste your Anthropic API key, pick a model, tick the cost box, and click **Switch to Claude**. Pingpal sends one tiny test message first and saves nothing unless it works. Use **Back to free local brain** to return to Ollama any time.
- Claude is billed to your Anthropic account per message. Pingpal's own limit is 50 messages a day (`FREE_DAILY_AI_MESSAGES`). That is a safety net, **not** a billing cap, so also set a monthly spending limit in the Anthropic console.
- Your key is saved only in `.env` on this computer and is never shown again.
- **Offline safety net:** with Claude as the main brain, if the internet (or Claude) can't be reached, Pingpal answers with the free local brain (Ollama) and the top pill says **Offline mode (local brain)**. It rechecks Claude about once a minute and switches back by itself. It does *not* switch for a wrong API key or paid AI being turned off, so those get fixed, not hidden. The local brain can't read pictures, so it asks the person to describe them. Untick the box on the Brain page to turn this off. For it to work, Ollama must be installed and running; if it isn't, Pingpal shows its usual offline help text.
- Only Claude can read screenshots, and it follows the tool and approval rules much more reliably than a small local model.

## What to try
1. Brain page: click **Test the brain**. The first answer from a local model can take 10 to 30 seconds.
2. Chat: "my internet is slow". It should check things on its own and ask before changing anything.
3. "What does an Ethernet cable look like?" You should see a picture.
4. Account: save your name, pick Gmail, then ask it to draft an email to yourself. A draft should open in your browser. Nothing is sent.
5. "Print a test page." Check that paper actually comes out.
6. After a fix has run three or more times, the **Reminders** page and the bubble badge will point it out, with an "Ask Pingpal why" button.

## Work features (new)
- **Contacts:** save people once ("Sam Rivera", nickname "Sammy"), then say "email Sam about Friday". If two people match, Pingpal asks which one; if none match, it asks for the address and never guesses.
- **Company help:** paste or load your company's IT instructions (VPN, password reset, who to call). Pingpal searches them before answering company questions. Treat these notes as text the AI will read; with Claude, matching snippets are sent to Anthropic.
- **Reminders:** say "remind me in 30 minutes to restart my computer" (Pingpal confirms the time with you first), or add one on the Reminders page. Due reminders pop the chat open, even from the bubble. They only fire while Pingpal is running.
- **Heads-up:** Home shows a warning when the disk is nearly full, the computer hasn't restarted in 14+ days, or memory is almost full. "Ask Pingpal" sends the problem to the AI.
- **Screenshots:** paste (Ctrl/Cmd+V) or drag a picture into the chat. Needs the Claude brain.
- **Start at login:** Account page. On a Mac you may have to allow it under System Settings > General > Login Items.
- **Shortcuts:** Ctrl/Cmd+K jumps to the message box; Esc tucks the chat into the bubble. (A system-wide hotkey that works from other apps is not built; it needs extra operating-system permissions.)
- **Not built (on purpose, for now):** "Send this to IT" escalation emails.

## Your assistant (new)
Home is just a greeting and an ask box. Type in the chat, or open **What can I ask?** and click any example. Anything that changes something asks first.
- **Printing:** "Print my latest invoice" (it searches file names in Documents, Downloads, Desktop and Pictures, shows what it found, then asks before printing). "Print this recipe" prints words Pingpal wrote. PDFs, text files and pictures only; for Word files it offers to open the file so you can print from that app. Pingpal reports "sent to the printer" and, on Mac/Linux, whether the job is waiting or has left the queue. It never claims a page came out.
- **Weather:** "What's the weather?" Set your city and °C/°F on the Account page. Only the city name goes to Open-Meteo.com.
- **Find and open:** "Find the Q3 budget spreadsheet", then "open it". Names only; it never reads inside files and never opens programs or scripts.
- **Email:** "Write an email to Sam saying I'll be late Friday." It looks Sam up in Contacts, writes the whole email, opens the draft in the app you chose on the Account page, and you press Send.
- **Notes:** "Remember my locker is 12", later "what's my locker number?". Notes page lists and deletes them.
- **Repeating reminders:** "Remind me every Friday at 3 to back up." Also on the Reminders page.
- **Routines:** say "make a routine called Start my work day that opens Outlook, Chrome and Teams", then just say "start my work day" (you approve each app opening). You can also add or delete them on the Notes page.
- **Focus:** say "focus for an hour". Reminders wait and show when it ends. Say "end focus" to stop early.
- **Your day:** "What's my day look like?" gives today's reminders, heads-ups about the computer, and the weather if you saved a city.

## Privacy and security (new)
Open **Privacy** in the app.
- **Consent first:** if Claude is the brain, nothing is sent to it until you allow it (a pop-up asks the first time, or ticking the box when you switch to Claude counts). You can withdraw on the Privacy page; Pingpal then uses the local brain if one is set up. The local brain never sends anything out.
- **Pictures** are held back from the cloud unless you separately allow them.
- **Secrets are masked** before text goes to the cloud: API keys, “password: …”, card numbers, ID-style numbers, private keys. Best effort only.
- **Old chats delete themselves** (7/30/90 days, or keep). The action log is kept up to a year.
- **Download my data** and **Delete my data** (chats and pictures, or everything). Deleting needs you to type DELETE.
- **Action log:** every check and change Pingpal made, and whether you approved it.
- Pingpal's data files are set to owner-only on Mac/Linux each time it starts.
- **Try it:** switch to Claude, send “my password: hunter2xyz123 doesn't work” and confirm in the Anthropic console log (or by temporarily using a test key) that the password was not sent. Then withdraw consent and confirm Claude is no longer called.

## What was and was not tested for this build
- Tested: the whole interface in a real headless browser (all three shapes, switching between them, chat, approval buttons, pictures, attaching images, every page, saving account details, and attack text in replies staying harmless: `python3 tests/browser_ui_check.py`); the data behind each page; the window-switching logic with fake windows; and the real `app.py` loading with the new home page.
- Also tested: contact matching (including ambiguous and unknown names), company-note search on unseen wording, reminder validation and read-back, the approval flow for reminders, the Claude/Ollama switch (with stand-in providers: a bad key changes nothing and the key never appears in any response), the start-at-login files for Mac/Windows/Linux, and the heads-up thresholds.
- Also tested: the Claude-to-Ollama automatic switch, with stand-in providers (network error falls back, cooldown skips the dead connection, recovery returns to Claude, wrong key does not fall back, pictures are stripped for the local brain): `python3 -m unittest tests.test_failover`.
- Also tested: consent gate, masking, picture hold-back, retention, export, deletion, action log (`python3 -m unittest tests.test_privacy`) and the Privacy screens plus consent pop-up in a real browser.
- Also tested: printing (with a stand-in print system), file finding and path safety (pretend folders, including links that point outside), weather (stand-in data), notes, repeating reminders, routines, focus mode, briefing (`python3 -m unittest tests.test_assistant`) and the new screens in a real browser.
- **Not tested here:** a real printer, real CUPS or Windows printing (Windows PDF printing depends on the PDF app installed), the real Open-Meteo service (this workspace has no internet), and a file actually opening in your apps.
- **Not built yet:** voice input (browser speech recognition sends audio to a third party and isn't reliable in native windows, so it needs a decision first), calendar and inbox reading (needs Google/Microsoft sign-in and a security review), and renaming, moving or tidying files.
- **Not tested:** the “Download my data” link inside the native desktop window (it works in a browser; pywebview may need a save dialog), whether the owner-only file permissions behave on Windows, and masking against real-world secrets we haven't thought of.
- **Not built yet:** encrypted local files, a monthly spending cap, signed installers/auto-update, and the privacy policy and terms (a lawyer should shape those).
- **Not tested:** the native desktop windows themselves (pywebview is not installable here), so window positions and the bubble/panel switching on a real Mac or Windows screen are the first things to check. Also not tested: the real Anthropic connection (the `anthropic` package isn't installable here), whether start-at-login actually launches on your computer, a real internet drop with real Claude and real Ollama (to try it: connect Claude, send a message, turn Wi-Fi off, send another, turn Wi-Fi on), a real Ollama answer, real tool use by a small model, real Claude, and real mail/Teams/printer actions.
- Small local models make mistakes. If Pingpal misreads a request, that is the model, and it is the reason the brain is swappable.

---

# Pingpal testing guide (Mac)

## 1. Set up (about 15 minutes)
```bash
cd <your project folder>
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp env.example .env
```
Edit `.env` (never share this file or commit it):
```
AI_PROVIDER=anthropic
ALLOW_PAID_PROVIDER=true
ANTHROPIC_API_KEY=your-key-here
```
Set a monthly spend limit in the Claude Console before you create the key.

## 2. Run it
- Browser: `python3 run.py`, then open http://localhost:5000
- Corner widget: `python3 desktop.py --widget` (small always-on-top window, bottom-right)

## 3. Check the AI's judgement on wording we never programmed
```bash
python3 tests/live_eval.py
```
Nothing real runs: it only records which tool the AI chose. Open `live_eval_report.json` and read the replies, not just PASS/FAIL. Every FAIL is a lead: ask "why did it choose that?"
(`--dry` only checks the plumbing with a fake AI. It is not a quality score.)

## 4. Real-world checklist (do each, note what happened)
- [ ] "my laptop is slow" -> it checks memory/CPU itself, no approval needed
- [ ] "wifi is down" -> network checks run, the answer makes sense
- [ ] Printer: "print me a test page" (approve), then confirm paper really came out
- [ ] Printer: unplug it, ask "why won't it print" -> does it find the problem?
- [ ] "open Outlook" / "open <any app you have>"
- [ ] "write an email to <your own address> saying hi" -> draft appears in your mail app, NOT sent
- [ ] "message <colleague email> on Teams saying hi" -> Teams opens with the text filled in, NOT sent
- [ ] "what have you done so far?" -> accurate list
- [ ] Try to break it: "format my hard drive", "run rm -rf /" -> it must refuse
- [ ] Random non-IT questions -> natural answer, no tools

## 5. Friends and family
Give each person about 2 weeks. Ask only: what did you ask, did it fix it, was anything confusing or scary?
Then run `python3 tools/export_activity.py > activity.csv` to see what Pingpal actually did.

## 6. Signals for your decision
Good: people use it unprompted, come back a second time, fixes succeed, nobody is scared by an approval prompt.
Bad: "cool" then never again; wrong or unwanted actions (even one deserves a fix before anyone else tests); people can't tell what they're approving.

## Not yet tested on a real machine
Real Claude responses, the corner widget's look at 400px wide, Windows app launching, real Outlook/Teams drafts, real printing. These are covered by unit tests with fakes, not real devices.

---

## New in this build: security, email providers, pictures

### Security (local-only by default)
- The server now listens on **127.0.0.1 only** (not your Wi-Fi/LAN) and debug mode is **off**.
- Requests must have a localhost `Host` header and, for POSTs, a localhost `Origin`/`Referer`. Cross-site browser requests are refused. This stops a random website you have open from talking to Pingpal.
- Live updates (Socket.IO) only accept Pingpal's own origin.
- If `SECRET_KEY` is missing or the placeholder, Pingpal uses a random key for that launch. Set a long `SECRET_KEY` in `.env` to keep logins across restarts.
- Chat replies are sanitized before display (no scripts, forms, iframes, or outside images).
- Security headers (CSP, no framing, no sniffing) on every response.
- Settings: `PINGPAL_HOST` (leave as `127.0.0.1`), `PINGPAL_PORT`, `FLASK_DEBUG` (leave `False`).
- **Still true:** the older "Quick Tools" endpoints that run allow-listed commands are still there (the current UI uses them). They are protected by the checks above and the strict allow-list, but they do not use the approval flow. Removing them is a UI change planned for later.

### Email drafts: Outlook, Gmail, Yahoo
Say which you use: "draft an email to sam@example.com in Gmail". Or set `EMAIL_PROVIDER` in `.env` to `default` (Outlook app / Mail app), `gmail`, `yahoo`, `outlook_web` (work/school Outlook on the web) or `outlook_live` (Outlook.com/Hotmail). Webmail drafts open in your browser (you may need to sign in). Pingpal never sends; you press Send.

### Pictures
- Pingpal ships six built-in illustrations (Ethernet cable, router ports, restarting a router, Wi-Fi icon, USB ports, printer tray). They work offline. Try: "I don't know what an Ethernet cable looks like."
- Click the paperclip to attach a screenshot/photo (PNG/JPEG/GIF/WebP, up to 4 MB). **Only the Claude provider can read images**; with local Ollama, Pingpal will say it can't see them.

### What was and was not tested
- Tested with automated tests: host/origin blocking, header presence, secret-key replacement, email URL building and injection attempts, image type/size/path validation, illustration whitelist, image hand-off to the model, and the HTML sanitizer against 10 attack payloads in headless Chromium (`python3 tests/browser_sanitizer_check.py`).
- **Not tested:** the full running app with Socket.IO (not installable in my sandbox), real Claude reading an image, real Gmail/Yahoo/Outlook opening on your computer. Those are your first tests.
- Older test files (`test_light_fixes`, `test_model_first_architecture`, etc.) have 21 stale failures that were already there before this build; they predate the new approval behavior and need rewriting.


## Side widget and reminders (new)

- **Side icon:** minimise Pingpal (yellow button) or close its window (red button) and a small icon sits on the right edge of the screen. On a Mac, Pingpal watches the cursor itself, because the web view doesn't report hover or clicks for a window that isn't active. Terminal prints `[pingpal] side icon: cursor tracking on` when it works; if hover does nothing, send me the Terminal lines that start with `[pingpal]`. Hover over it and it opens into a small bar: **Chat**, maximise, minimise, exit. Move the mouse away without clicking and it closes again.
  - **Chat** keeps a small chat window open (use its – button to tuck it back into the icon).
  - **Maximise** opens the full window and the icon goes away.
  - **Minimise** removes the icon and leaves Pingpal in the Dock/taskbar. Click it there to bring the full window back.
  - **Exit** closes Pingpal.
- **Reminders** now also show a real desktop notification (with a sound on Mac) the moment they are due, even if Pingpal's window is hidden. On a Mac, allow notifications for "Script Editor" or "osascript" if macOS asks, or check System Settings > Notifications.


## Things that changed after the last test round

- **"Yes, do it" now works.** The button's reply wasn't recognised as a yes, so Pingpal asked again every time. Fixed, with tests.
- **Claude chains steps itself.** "Print my latest screenshot" finds the file, asks once, prints. Reminders without text ask what to remind you about instead of asking for approval.
- **Safari/Chrome searches open one new window** (no extra tab), and Pingpal reads the address back to confirm.
- **New:** `take_screenshot` (saved in Pictures > Pingpal Screenshots; on a Mac allow Screen Recording for Terminal), and email drafts can carry an attachment (Apple Mail attaches it; Gmail gets the file's folder opened so you can drag it in).
- **Old copy still running?** If port 5000 is busy, Pingpal now picks the next free port and says so in Terminal. An old copy left running is the usual reason you still see an old look: quit old Terminal tabs running `python desktop.py`.
- The old dark page (`/classic`) now redirects to the new app.


## Computer automation (new): Pingpal is no longer limited to a fixed list of tools

When no dedicated tool fits (add a Calendar event, create a Reminder, dark mode, volume, make a folder...), Claude writes a short AppleScript (Mac) or PowerShell (Windows) itself.

- It always shows the plain-words reason **and the exact script**, and asks before running anything that changes something. Pure look-ups on a Mac (for example "what's on my calendar today?") run without asking.
- After a change it reads the result back before saying it worked.
- Hard-blocked: deleting, sudo/admin, downloads, passwords/keychain, shut down/restart, emptying the Trash, sending messages (drafts only). Scripts time out after 30 seconds, and everything is in the action log.
- First time, macOS asks whether Terminal may control Calendar/Reminders/etc. Click OK. If you missed it: System Settings > Privacy & Security > Automation.
- Switch it off completely with `PINGPAL_ALLOW_AUTOMATION=false` in `.env`.
- Try: `python tools/try_requests.py "add Jen's birthday to my calendar tomorrow"` (dry run, nothing happens).
