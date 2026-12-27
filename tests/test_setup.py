"""Finding the key, however .env was made. These cover the ways a first run went wrong on a real laptop."""
import pytest

from app import envfile
from app.agent.llm import providers_from_env

EXAMPLE = (envfile.ROOT / ".env.example").read_bytes()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ENV"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TWIGGY_ENV_FILE", "on")
    monkeypatch.setattr(envfile, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_bytes(EXAMPLE)
    return tmp_path


@pytest.mark.parametrize("name,data", [
    (".env", b"LLM_API_KEY=abc123"), (".env.txt", b"LLM_API_KEY=abc123"), (".env", b'\xef\xbb\xbfLLM_API_KEY = "abc123" '),
    (".env", "LLM_API_KEY=abc123\r\n".encode("utf-16")), (".env", b"GEMINI_API_KEY=abc123"),
    (".env", EXAMPLE.replace(b"\nLLM_API_KEY=", b"\nLLM_API_KEY=abc123")),
])
def test_key_is_found(folder, name, data):
    (folder / name).write_bytes(data)
    p = providers_from_env()[0]
    assert (p.api_key, p.base_url, p.model) == ("abc123", envfile.GEMINI, "gemini-3.5-flash-lite")


def test_backup_model_reuses_the_key(folder):
    (folder / ".env").write_bytes(EXAMPLE.replace(b"\nLLM_API_KEY=", b"\nLLM_API_KEY=abc123"))
    assert [(p.model, p.api_key) for p in providers_from_env()] == [("gemini-3.5-flash-lite", "abc123"), ("gemini-3.8-flash", "abc123")]


@pytest.mark.parametrize("env,want", [(None, "no .env file in"), (b"LLM_API_KEY=", "is empty in"), (b"LLM_API_KEY=your-gemini-key", "example text")])
def test_missing_key_is_explained(folder, env, want):
    if env is not None:
        (folder / ".env").write_bytes(env)
    assert providers_from_env() == [] and want in envfile.why_no_key() and "start.py" in envfile.why_no_key()


def test_key_in_the_example_file_is_not_used_and_is_flagged(folder):
    (folder / ".env.example").write_bytes(b"LLM_API_KEY=secret999")
    assert providers_from_env() == []
    msg = envfile.why_no_key()
    assert "goes to GitHub" in msg and "secret999" not in msg


def test_saving_a_key_keeps_other_settings_and_works_without_a_restart(folder):
    (folder / ".env").write_text("STAGE_SECONDS=1,2,3,4\nLLM_API_KEY=old\n# note\n")
    assert providers_from_env()[0].api_key == "old"
    envfile.save({"LLM_API_KEY": "new", "JWT_SECRET": "s"})
    assert (folder / ".env").read_text() == "STAGE_SECONDS=1,2,3,4\nLLM_API_KEY=new\n# note\nJWT_SECRET=s\n"
    assert providers_from_env()[0].api_key == "new"
