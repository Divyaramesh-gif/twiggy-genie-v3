"""Set up and run Twiggy Genie with one command:

    python start.py            # first run installs what's needed and asks for your Gemini key
    python start.py --key      # enter a different key
    python start.py --port 8001
    python start.py --test     # 5 sample questions with the real AI model
    python start.py --test-all # all 40, plus 8 injection cases; writes the results into README.md
    python start.py --live https://your-app.onrender.com   # check the deployed copy

Needs Python 3.12 or newer. The key is typed here and saved only in .env, which git ignores.
"""
import argparse
import getpass
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def stop(msg: str):
    print("\n" + msg)
    sys.exit(1)


def install() -> None:
    req = ROOT / "requirements.txt"
    mark, want = VENV / ".installed", hashlib.sha256(req.read_bytes()).hexdigest()
    if PY.exists() and mark.exists() and mark.read_text() == want:
        return
    print("Installing Python packages. The first time takes a few minutes...")
    if not PY.exists():
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    if subprocess.run([str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(req)]).returncode:
        stop("Installing failed. Check your internet connection, then run this again.")
    mark.write_text(want)


def build_web() -> None:
    if (ROOT / "web/dist/index.html").exists():
        return
    npm = shutil.which("npm")
    if not npm:
        stop("The web app isn't built and Node.js isn't installed. Get it from https://nodejs.org, then run this again.")
    print("Building the web app...")
    for cmd in (["ci"], ["run", "build"]):
        if subprocess.run([npm, *cmd], cwd=ROOT / "web").returncode:
            stop("Building the web app failed. Send the lines above for help.")


def main() -> None:
    if sys.version_info < (3, 12):
        stop(f"Python 3.12 or newer is needed. You have {sys.version.split()[0]}.")
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--key", action="store_true", help="enter a new key")
    ap.add_argument("--test", action="store_true", help="ask 5 sample questions and judge the answers")
    ap.add_argument("--test-all", action="store_true", help="run every sample question; run it again to continue after a stop")
    ap.add_argument("--live", metavar="URL", help="check a deployed copy; needs no key")
    a = ap.parse_args()
    if a.live:
        install()
        sys.exit(subprocess.run([str(PY), "-m", "evals.live", a.live], cwd=ROOT).returncode)
    testing = a.test or a.test_all
    if testing and a.port == 8000:
        a.port = 8123  # its own port, so an older copy that is still open can't answer instead
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", a.port)) == 0:
            stop(f"Something is already running on port {a.port}, probably an older copy of this app. Go to its terminal, press "
                 f"Ctrl + C, and run this again. Or use: python start.py --port {a.port + 1}")
    install()
    build_web()

    ask = a.key
    while True:
        if not ask and subprocess.run([str(PY), "-m", "app.check", "--has-key"], cwd=ROOT).returncode:
            ask = True
        if ask:
            print("\nPaste your Gemini API key and press Enter. It stays hidden while you paste, which is normal.")
            print("No key yet? Create one free at https://aistudio.google.com/apikey")
            key = getpass.getpass("Key: ").strip()
            if not key:
                stop("No key entered. Run this again when you have it.")
            subprocess.run([str(PY), "-m", "app.check", "--save-key"], cwd=ROOT, input=key, text=True, check=True)
        print("\nChecking the setup...")
        code = subprocess.run([str(PY), "-m", "app.check"], cwd=ROOT).returncode
        if code == 0:
            break
        if testing and code != 2:
            stop("Fix the line marked FAIL first, then run this again.")
        if code != 2:  # 2 means the key itself was refused
            if input("\nStart the app anyway? Browsing and checkout work without the chat. (y/n) ").strip().lower() != "y":
                sys.exit(1)
            break
        ask = True

    if testing:
        print("\nAsking Genie the sample questions. Keep the laptop awake and this window open.\n")
        cmd = [str(PY), "-m", "evals.run", "--url", f"http://127.0.0.1:{a.port}", "--delay", "5"]
        cmd += ["--resume", "--update-readme"] if a.test_all else ["--only", "1,2,5,6,15"]
        try:
            sys.exit(subprocess.run(cmd, cwd=ROOT).returncode)
        except KeyboardInterrupt:
            stop("Stopped.")

    url = f"http://localhost:{a.port}"

    def open_when_up() -> None:
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/healthz", timeout=1)
                webbrowser.open(url)
                return
            except OSError:
                time.sleep(0.5)

    threading.Thread(target=open_when_up, daemon=True).start()
    print(f"\nStarting {url}  (press Ctrl + C here to stop)\n")
    try:
        subprocess.run([str(PY), "-m", "uvicorn", "app.main:app", "--port", str(a.port)], cwd=ROOT)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
