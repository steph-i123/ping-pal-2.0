#!/usr/bin/env python3
"""Pingpal one-step setup: installs what it needs, saves your Claude key, starts Pingpal.

Run:  python setup_pingpal.py        (Windows: double-click Install-Pingpal.bat)
Your key is typed into a hidden prompt and saved only in the .env file next to this script.
"""
import getpass
import os
import re
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent


def write_key(key: str, here: Path = HERE) -> Path:
    """Create .env from env.example if needed, then set ANTHROPIC_API_KEY (no other lines touched)."""
    env, example = here / ".env", here / "env.example"
    if not env.exists():
        env.write_text(example.read_text(encoding="utf-8") if example.exists() else "", encoding="utf-8")
    text = env.read_text(encoding="utf-8")
    line = f"ANTHROPIC_API_KEY={key}"
    if re.search(r"^\s*#?\s*ANTHROPIC_API_KEY=.*$", text, re.M):
        text = re.sub(r"^\s*#?\s*ANTHROPIC_API_KEY=.*$", lambda _m: line, text, count=1, flags=re.M)
    else:
        text += ("\n" if text and not text.endswith("\n") else "") + line + "\n"
    env.write_text(text, encoding="utf-8")
    try:
        os.chmod(env, 0o600)
    except OSError:
        pass
    return env


def _set_env_line(env: Path, name: str, value: str) -> None:
    if not env.exists():
        return
    text = env.read_text(encoding="utf-8")
    pat = re.compile(rf"^\s*#?\s*{name}=.*$", re.M)
    text = pat.sub(lambda _m: f"{name}={value}", text, count=1) if pat.search(text) else text + f"\n{name}={value}\n"
    env.write_text(text, encoding="utf-8")


def main() -> int:
    if sys.version_info < (3, 9):
        print("Pingpal needs Python 3.9 or newer. Get it free from python.org, then run this again.")
        return 1
    vdir = HERE / ".venv"
    py = vdir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        print("Setting up (one time)...")
        venv.create(vdir, with_pip=True)
    print("Installing Pingpal's parts. This can take a few minutes...")
    if subprocess.call([str(py), "-m", "pip", "install", "-q", "-r", str(HERE / "requirements.txt")]) != 0:
        print("The install failed. Check your internet connection and run this again.")
        return 1
    if not (HERE / ".env").exists() or "ANTHROPIC_API_KEY=sk-" not in (HERE / ".env").read_text(encoding="utf-8"):
        print("\nPaste your Claude key and press Enter. Nothing shows as you type; that's normal.")
        print("Leave it empty to use the local Ollama brain instead.")
        key = getpass.getpass("Claude key: ").strip().strip('"\'')
        if key:
            if not key.startswith("sk-ant-") or len(key) < 40:
                print("That doesn't look like a full Claude key (it should start with sk-ant- and be long).")
                print("Run this again and paste the whole key.")
                return 1
            write_key(key)
            print("Key saved on this computer only.")
            print("\nOne quick thing: to understand and answer you, Pingpal sends your chat messages")
            print("over the internet to a secure AI service run by Anthropic. Obvious secrets such as")
            print("passwords and card numbers are hidden first. You can change this later on the Privacy page.")
            if input("Allow this? (y/n): ").strip().lower().startswith("y"):
                subprocess.call([str(py), "-c", "from modules import privacy; privacy.record_consent()"], cwd=str(HERE))
                print("Saved.")
            else:
                print("OK. Pingpal will ask again when it opens.")
        elif not (HERE / ".env").exists() and (HERE / "env.example").exists():
            (HERE / ".env").write_text((HERE / "env.example").read_text(encoding="utf-8"), encoding="utf-8")
    import shutil
    if shutil.which("ollama"):
        print("\nOffline helper found. Getting it ready for when the internet is down (one time, a few minutes)...")
        subprocess.call(["ollama", "pull", "llama3.2:3b"])
        _set_env_line(HERE / ".env", "AI_MODEL", "llama3.2:3b")
    else:
        print("\nTip: install the free offline helper from ollama.com so Pingpal can still help without internet.")
    print("\nStarting Pingpal...")
    return subprocess.call([str(py), str(HERE / "desktop.py")], cwd=str(HERE))


if __name__ == "__main__":
    sys.exit(main())
