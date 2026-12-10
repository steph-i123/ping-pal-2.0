# Pingpal

A desktop personal assistant for everyday computer tasks. It lives as a small always-on-top tab at the side of the screen, and expands into a full app. You ask in plain language; it opens apps, drafts emails, finds and prints files, checks the weather, keeps notes and reminders, and troubleshoots computer problems.

Built with Python (Flask, Flask-SocketIO, SQLite) and pywebview for the native windows. Cross-platform design (macOS, Windows, Linux); developed and tested mainly on macOS.

## Design principles

- **The AI understands; Python executes and verifies.** The model decides what the person means and which tool to use. It never runs anything directly. Every action goes through a registry of fixed, named tools implemented in Python.
- **Three tiers of risk.** Read-only checks run automatically. Reversible changes need the person's approval. High-risk actions are never automated; the assistant gives step-by-step instructions instead.
- **No claiming success without evidence.** After an action, Pingpal checks the result (for example the print queue, or whether a window is actually in front) and says plainly when it could not confirm.
- **No unrestricted shell.** Tools take structured arguments and run as argument lists, never shell strings. Printer names, file paths and app names are validated against what the OS reports.
- **Provider-independent AI.** A small provider interface sits between the app and the model. Claude is the primary brain; a local model (Ollama) takes over automatically only when the internet or the cloud service is unreachable, and the app switches back when it returns.

## Features

- Open or find apps; draft emails in Gmail, Outlook or Yahoo for the person to review and send (Pingpal never sends)
- Find files by name, open them, print files or text (with the print queue checked afterwards)
- Weather (Open-Meteo; only a city name leaves the computer), notes, repeating reminders, routines, focus mode, "what's my day look like"
- Troubleshooting with read-only diagnostics (disk, memory, network, processes) and approval-gated fixes
- Quiet "heads-up" checks that measure the real machine (low disk, long uptime, high memory)

## Security and privacy

- Local server bound to 127.0.0.1 with Host/Origin checks, CSRF protection, rate limiting and security headers
- Consent before any message is sent to a cloud AI; obvious secrets (API keys, passwords, card numbers, SIN-shaped numbers, private keys) are masked first (best effort, documented as such); pictures need separate consent
- Automatic chat expiry, one-click export, delete-everything, and an action log of what Pingpal did and what was approved
- Data files created owner-only
- Designed with Alberta PIPA and federal PIPEDA in mind. This is not legal advice, and a real release needs a lawyer-reviewed privacy policy and terms.


## Application screenshots

<img width="2560" height="1600" alt="03-print-job-confirmed" src="https://github.com/user-attachments/assets/8da4dcb3-8dd2-4240-a63f-0efa56b66688" />  <img width="2560" height="1600" alt="06-reminders" src="https://github.com/user-attachments/assets/fbbee9d4-b630-4db2-83d5-905d7b5706db" />. <img width="2560" height="1600" alt="01-opens-apps-and-drafts-email" src="https://github.com/user-attachments/assets/2ff4cb74-a2d8-4e5d-9aa6-64b59e22a1e3" />  <img width="2560" height="1600" alt="07-activity-log" src="https://github.com/user-attachments/assets/9a1086f8-afe9-4d64-bc5e-5597018ee7eb" />





## Download installation 

Click code on then select download zip
Requires Python 3.9+.

```bash
python setup_pingpal.py      # installs, asks for your Claude API key (hidden), starts Pingpal
```

or manually:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp env.example .env           # then add ANTHROPIC_API_KEY=...
python desktop.py
```

With no key, Pingpal uses a local Ollama model if one is installed. `python tools/check_claude.py` explains in plain words whether Claude is being used and why not.

## Tests

```bash
python -m unittest discover -s tests -p "test_*.py"
python tests/browser_ui_check.py        # Playwright UI checks
```

356 unit tests plus browser checks. Some older tests currently fail; see [KNOWN_ISSUES.md](KNOWN_ISSUES.md) for the honest list, and what has not been verified on real hardware.

## Project layout

- `modules/ai/` provider interface, Anthropic and Ollama providers, failover, system prompt
- `modules/pingpal_tools.py` tool registry; `modules/assistant_actions.py` printing, files, weather, notes
- `modules/privacy.py` consent gate, redaction, retention, export and delete
- `modules/pp_api.py`, `templates/pingpal/`, `static/pingpal/` the app UI and its API
- `desktop.py` native windows (side tab and full app)

## Status

Working prototype under active development. Not yet a released product: it currently needs the user's own AI key, there are no signed installers, and the privacy policy and terms still need legal review.
