"""Finds and reads the project's .env, whichever way the server was started and however the file was saved."""
import io
import os
import re
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai"


def _on() -> bool:
    return os.getenv("TWIGGY_ENV_FILE") != "off"  # the tests must never pick up a developer's real key


def _values(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    raw = path.read_bytes()  # Notepad and PowerShell may save UTF-16 or add a byte-order mark
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
    return {k: v for k, v in dotenv_values(stream=io.StringIO(text)).items() if v}


def read() -> dict[str, str]:
    """.env, or .env.txt when Windows has added the ending."""
    return (_values(ROOT / ".env") or _values(ROOT / ".env.txt")) if _on() else {}


def load() -> None:
    """Fill in settings that are missing or empty. Real environment variables, as set on a host, win."""
    for k, v in read().items():
        if not os.environ.get(k):
            os.environ[k] = v


def clean(v: str | None) -> str:
    """Pasted keys often bring quotes, spaces or invisible characters along."""
    return re.sub(r"[\s\"'“”‘’\u200b\ufeff]", "", v or "")


def llm_setting(name: str) -> str:
    """The model settings come from the file first, so a key saved while the server runs works on the next message."""
    return clean(read().get(name) or os.getenv(name))


def is_placeholder(key: str) -> bool:
    return bool(re.search(r"your|paste|key-here|xxxx|<|>", key, re.I))


def why_no_key() -> str:
    """Exactly why there is no usable key, in words the person running the app can act on."""
    if os.getenv("ENV") == "production":
        return "Genie has no AI model. Set LLM_API_KEY in the host's environment settings"
    fix = f"Stop the server, run 'python start.py' in {ROOT}, and paste the key when it asks"
    if not (ROOT / ".env").exists() and not (ROOT / ".env.txt").exists():
        why = f"there is no .env file in {ROOT}"
    elif is_placeholder(clean(read().get("LLM_API_KEY"))):
        why = "LLM_API_KEY in .env still holds the example text"
    else:
        why = f"LLM_API_KEY is empty in {ROOT / '.env'} (is the file saved?)"
    if _on() and clean(_values(ROOT / ".env.example").get("LLM_API_KEY")):
        why += ". Your key is in .env.example, which goes to GitHub: delete it there"
    return f"Genie can't find your Gemini key: {why}. {fix}"


def save(updates: dict[str, str]) -> None:
    """Set values in .env, keeping everything else. Starts from .env.example when there is no .env yet."""
    env, txt = ROOT / ".env", ROOT / ".env.txt"
    src = env if env.exists() else txt if txt.exists() else ROOT / ".env.example"
    raw = src.read_bytes()
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
    for k, v in updates.items():
        line = f"{k}={v}"
        text, n = re.subn(rf"(?m)^[ \t]*{k}[ \t]*=.*$", lambda _, line=line: line, text)
        if not n:
            text = text.rstrip("\n") + f"\n{line}\n"
    env.write_text(text, "utf-8")
