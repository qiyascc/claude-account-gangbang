import io
import json
import os
import shutil
import subprocess
import sys

import pytest

from claude_account_gangbang import accounts, background, config, history, hook
from claude_account_gangbang.cli import main


@pytest.fixture
def home(tmp_path, monkeypatch):
    for key in ("CLAUDE_CONFIG_DIR", "CAG_CONFIG", *accounts.KEYS):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "shop").mkdir()
    main_dir = tmp_path / ".claude"
    (main_dir / "skills").mkdir(parents=True)
    (main_dir / "CLAUDE.md").write_text("rules")
    other = {"hooks": [{"type": "command", "command": "echo mine"}]}
    (main_dir / "settings.json").write_text(json.dumps({
        "apiKeyHelper": "x", "env": {"ANTHROPIC_API_KEY": "k", "A": "1"},
        "hooks": {"UserPromptSubmit": [other]}}))
    return tmp_path


@pytest.fixture
def project(home):
    path = str(home / "shop")
    assert main(["init", path]) == 0
    for name in ("two", "three"):
        assert main(["add", name, path, "--no-login"]) == 0
    return path


def say(home, project, account, session, text, at, kind="user", **extra):
    base = home / (".claude" if account == "main" else f".claude-{account}")
    path = base / "projects" / config.slug(project) / f"{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"type": kind, "timestamp": f"2026-01-01T00:00:{at:02d}Z", "message": {"content": text}, **extra}
    with open(path, "a") as f:
        f.write(json.dumps(line) + "\n")
    return path


def ask(home, project, account, session="s1", cwd=None):
    path = say(home, project, account, session, "", 0)
    return hook.handover({"cwd": cwd or project, "session_id": session, "transcript_path": str(path)})[0]


def test_setup_shares_files_and_drops_keys(home, project):
    two = home / ".claude-two"
    assert (two / "CLAUDE.md").read_text() == "rules"
    assert (two / "skills").is_symlink()
    settings = json.loads((two / "settings.json").read_text())
    assert "apiKeyHelper" not in settings
    assert settings["env"] == {"A": "1"}
    commands = [e["command"] for g in settings["hooks"]["UserPromptSubmit"] for e in g["hooks"]]
    assert commands[0] == "echo mine" and len(commands) == 2
    memory = home / ".claude" / "projects" / config.slug(project) / "memory"
    assert os.path.realpath(two / "projects" / config.slug(project) / "memory") == str(memory)


def test_three_accounts_exchange_only_new_messages(home, project):
    say(home, project, "main", "a", "first", 1)
    say(home, project, "main", "a", [{"type": "text", "text": "answer"}, {"type": "tool_use"}], 2, "assistant")
    say(home, project, "two", "b", "second", 3)
    out = ask(home, project, "three")
    assert out.index("first") < out.index("answer") < out.index("second")
    assert "[USER @ main]" in out and "[USER @ two]" in out
    assert ask(home, project, "three") == ""
    say(home, project, "three", "s1", "third", 4)
    back = ask(home, project, "main", "a")
    assert "second" in back and "third" in back and "first" not in back
    say(home, project, "two", "new", "later", 5)
    out = ask(home, project, "three")
    assert "later" in out and "second" not in out


def test_noise_is_left_out(home, project):
    say(home, project, "main", "a", "agent talk", 1, isSidechain=True)
    say(home, project, "main", "a", "meta", 2, isMeta=True)
    say(home, project, "main", "a", "<command-name>/x</command-name>", 3)
    say(home, project, "main", "a", "script", 4, entrypoint="sdk-cli")
    assert ask(home, project, "two") == ""


def test_summary_replaces_older_history(home, project):
    for n in range(1, 21):
        say(home, project, "main", "a", f"message-{n}.", n)
    say(home, project, "main", "a", "the summary", 21, isCompactSummary=True)
    say(home, project, "main", "a", "after", 22)
    out = ask(home, project, "two")
    assert "message-12." not in out
    assert out.index("the summary") < out.index("message-13.") < out.index("after")


def test_copied_session_is_not_repeated(home, project):
    say(home, project, "main", "a", "seen before", 1)
    ask(home, project, "two")
    say(home, project, "main", "fork", "seen before", 1)
    say(home, project, "main", "fork", "fresh", 2)
    out = ask(home, project, "two")
    assert "fresh" in out and "seen before" not in out


def test_half_written_line_waits(home, project):
    path = say(home, project, "main", "a", "one", 1)
    ask(home, project, "two")
    line = json.dumps({"type": "user", "timestamp": "2026-01-01T00:00:09Z", "message": {"content": "slow"}})
    with open(path, "a") as f:
        f.write(line[:20])
    assert ask(home, project, "two") == ""
    with open(path, "a") as f:
        f.write(line[20:] + "\n")
    assert "slow" in ask(home, project, "two")


def test_long_handover_goes_to_private_file(home, project):
    for n in range(1, 41):
        say(home, project, "main", "a", f"{n:03d}" + "x" * 5000, n)
    out = ask(home, project, "two")
    assert len(out) < 5000
    note = home / ".local/state/claude-account-gangbang/two-s1.md"
    assert note.stat().st_mode & 0o777 == 0o600
    body = note.read_text()
    assert len(body) <= 151000 and "older messages were left out" in body and "040x" in body


def test_other_folders_are_ignored(home, project):
    say(home, project, "main", "a", "hello", 1)
    (home / "shop-old").mkdir()
    assert ask(home, project, "two", cwd=str(home / "shop-old")) == ""
    (home / "shop/src").mkdir()
    assert "hello" in ask(home, project, "two", cwd=str(home / "shop/src"))


def test_hook_never_fails(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("broken"))
    hook.main()
    assert capsys.readouterr().out == ""
    assert (home / ".local/state/claude-account-gangbang/errors.log").exists()


def test_installed_hook_command_runs(home, project):
    say(home, project, "main", "a", "hello there", 1)
    path = say(home, project, "two", "s", "", 0)
    settings = json.loads((home / ".claude-two/settings.json").read_text())
    line = settings["hooks"]["UserPromptSubmit"][-1]["hooks"][0]["command"]
    event = {"cwd": project, "session_id": "s", "transcript_path": str(path)}
    done = subprocess.run(line, shell=True, input=json.dumps(event), capture_output=True, text=True)
    answer = json.loads(done.stdout)
    assert done.returncode == 0 and "hello there" in answer["hookSpecificOutput"]["additionalContext"]
    assert answer["systemMessage"].endswith("You (main): hello there")


def test_history_holds_everything_once(home, project):
    say(home, project, "main", "a", "very old", 1)
    say(home, project, "main", "a", "the summary", 2, isCompactSummary=True)
    say(home, project, "two", "b", "from two", 3)
    say(home, project, "main", "fork", "very old", 1)
    say(home, project, "main", "a", "newest", 4)
    assert main(["history", project]) == 0
    book = history.book_path(config.load(), project)
    text = book.read_text()
    assert text.index("very old") < text.index("from two") < text.index("newest")
    assert text.count("very old") == 1 and "the summary" not in text
    assert book.stat().st_mode & 0o777 == 0o600
    say(home, project, "two", "b", "one more", 5)
    say(home, project, "two", "copy", "from two", 3)
    assert str(book) in ask(home, project, "main", "a")
    text = book.read_text()
    assert text.count("one more") == 1 and text.count("from two") == 1 and text.count("newest") == 1


def test_history_stops_in_time_and_goes_on(home, project, monkeypatch):
    for n in range(1, 6):
        say(home, project, "main", "a", f"line-{n}", n)
    loaded = config.load()
    clock = iter(range(1000))
    monkeypatch.setattr(history.time, "monotonic", lambda: next(clock))
    book = history.update(loaded, project, 3)
    assert "line-1" in book.read_text() and "line-5" not in book.read_text()
    history.update(loaded, project)
    text = book.read_text()
    assert [text.count(f"line-{n}") for n in range(1, 6)] == [1] * 5


def test_history_and_screen_can_be_off(home, project, monkeypatch):
    monkeypatch.setenv("CAG_HISTORY", "false")
    monkeypatch.setenv("CAG_SCREEN_CHARS", "0")
    path = say(home, project, "two", "s", "", 0)
    say(home, project, "main", "a", "hello", 1)
    out, shown = hook.handover({"cwd": project, "session_id": "s", "transcript_path": str(path)})
    assert "hello" in out and "word for word" not in out and shown == ""


def test_environment_per_account(home, project, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/elsewhere")
    loaded = config.load()
    first, second = (accounts.environment(loaded, n) for n in ("main", "two"))
    assert "CLAUDE_CONFIG_DIR" not in first and first["ANTHROPIC_API_KEY"] == "k"
    assert second["CLAUDE_CONFIG_DIR"] == str(home / ".claude-two") and "ANTHROPIC_API_KEY" not in second


def test_continue_only_with_history(home, project):
    loaded = config.load()
    assert "--continue" not in accounts.chat(loaded, "claude", project, "two")
    say(home, project, "two", "b", "hi", 1)
    assert "--continue" in accounts.chat(loaded, "claude", project, "two")


def test_remove_keeps_files(home, project):
    assert main(["remove", "main", project]) == 1
    assert main(["remove", "two", project]) == 0
    settings = json.loads((home / ".claude-two/settings.json").read_text())
    assert settings["hooks"]["UserPromptSubmit"] == [{"hooks": [{"type": "command", "command": "echo mine"}]}]
    assert "two" not in config.load().accounts
    assert main(["add", "two", project, "--no-login"]) == 0


def test_wrong_input(home, project):
    assert main(["add", "Bad Name", project, "--no-login"]) == 1
    assert main(["add", "two", project, "--no-login"]) == 1
    assert main(["add", "four", project, "--no-login", "--config-dir", str(home / ".claude-two")]) == 1
    assert main(["init", str(home)]) == 1
    assert main(["start", str(home)]) == 1


@pytest.mark.parametrize("tool", ["tmux", "screen"])
def test_background_session(home, project, monkeypatch, tool):
    if not shutil.which(tool):
        pytest.skip(f"{tool} is missing")
    monkeypatch.setattr(background, "tool", lambda: tool)
    fake = home / "claude"
    fake.write_text('#!/bin/sh\necho "$CLAUDE_CONFIG_DIR $PWD $*" >> "$HOME/calls"\nsleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setenv("CAG_CLAUDE_BIN", str(fake))
    monkeypatch.setenv("TMUX_TMPDIR", str(home))
    try:
        assert main(["start", project]) == 0
        names = [background.session(project, n) for n in ("main", "two", "three")]
        for _ in range(50):
            calls = (home / "calls").read_text().splitlines() if (home / "calls").exists() else []
            if len(calls) == 3:
                break
            subprocess.run(["sleep", "0.2"])
        assert len(calls) == 3
        assert any(c.startswith(f"{home}/.claude-two {project}") for c in calls)
        assert all(background.running(n) for n in names)
    finally:
        main(["stop", project])
    assert not any(background.running(n) for n in names)
