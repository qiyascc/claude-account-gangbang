import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from .config import Problem, Project, find_project, save, slug, transcripts, write

MODULE = "claude_account_gangbang"
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
NESTED = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")


def default_dir():
    return os.path.realpath(Path("~/.claude").expanduser())


def command(*args):
    return [sys.executable, "-I", "-m", MODULE, *args]


def environment(config, account):
    env = {k: v for k, v in os.environ.items() if k not in NESTED}
    env.pop("CLAUDE_CONFIG_DIR", None)
    folder = config.accounts[account]
    if folder != default_dir():
        env["CLAUDE_CONFIG_DIR"] = folder
        for key in KEYS:
            env.pop(key, None)
    return env


def read_settings(folder):
    path = Path(folder, "settings.json")
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise Problem("settings", path=path) from None


def write_settings(folder, settings):
    write(Path(folder, "settings.json"), json.dumps(settings, indent=2, ensure_ascii=False) + "\n")


def is_ours(entry):
    return f"-m {MODULE} hook" in entry.get("command", "")


def without_hook(settings):
    hooks = settings.get("hooks", {})
    groups = []
    for group in hooks.get("UserPromptSubmit", []):
        entries = [e for e in group.get("hooks", []) if not is_ours(e)]
        if entries:
            groups.append({**group, "hooks": entries})
    if groups:
        hooks["UserPromptSubmit"] = groups
    else:
        hooks.pop("UserPromptSubmit", None)
    if not hooks:
        settings.pop("hooks", None)
    return settings


def install_hook(folder):
    settings = without_hook(read_settings(folder))
    entry = {"type": "command", "command": shlex.join(command("hook")), "timeout": 30}
    settings.setdefault("hooks", {}).setdefault("UserPromptSubmit", []).append({"hooks": [entry]})
    write_settings(folder, settings)


def check_name(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise Problem("name", name=name)


def bind(config, name, folder):
    folder = os.path.realpath(Path(folder).expanduser())
    current = config.accounts.get(name)
    if current and current != folder:
        raise Problem("other_dir", account=name, path=current)
    for other, path in config.accounts.items():
        if other != name and path == folder:
            raise Problem("taken", account=other, path=folder)
    config.accounts[name] = folder
    return folder


def init(config, project, name, folder, remote):
    check_name(name)
    project = os.path.realpath(project)
    if not os.path.isdir(project):
        raise Problem("no_folder", project=project)
    if len(slug(project)) > 200:
        raise Problem("long_path", project=project)
    for other in config.projects:
        if project == other or Path(project).is_relative_to(other) or Path(other).is_relative_to(project):
            raise Problem("nested", project=project, other=other)
    known = config.accounts.get(name)
    folder = bind(config, name, folder or known or os.environ.get("CLAUDE_CONFIG_DIR") or default_dir())
    install_hook(folder)
    config.projects[project] = Project(accounts=[name], remote_control=remote)
    save(config)
    return project, folder


def share(config, project, name):
    first = config.projects[project].accounts[0]
    source, target = Path(config.accounts[first]), Path(config.accounts[name])
    for item in config.shared:
        link = target / item
        if (source / item).exists() and not os.path.lexists(link):
            link.symlink_to(source / item)
    memory = transcripts(config, first, project) / "memory"
    memory.mkdir(parents=True, exist_ok=True, mode=0o700)
    link = transcripts(config, name, project) / "memory"
    link.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not os.path.lexists(link):
        link.symlink_to(memory)
    return link if os.path.realpath(link) != os.path.realpath(memory) else None


def copied_settings(source):
    settings = read_settings(source)
    settings.pop("apiKeyHelper", None)
    for key in KEYS:
        settings.get("env", {}).pop(key, None)
    return settings


def add(config, project, name, folder):
    check_name(name)
    entry = config.projects[project]
    if name in entry.accounts:
        raise Problem("exists", account=name, project=project)
    known = config.accounts.get(name)
    folder = bind(config, name, folder or known or Path(config.accounts_root, f".claude-{name}"))
    Path(folder).mkdir(parents=True, exist_ok=True, mode=0o700)
    if not Path(folder, "settings.json").exists():
        write_settings(folder, copied_settings(config.accounts[entry.accounts[0]]))
    kept = share(config, project, name)
    install_hook(folder)
    entry.accounts.append(name)
    save(config)
    return folder, kept


def remove(config, project, name):
    entry = config.projects[project]
    member(config, project, name)
    if name == entry.accounts[0]:
        raise Problem("main", account=name, project=project)
    folder = config.accounts[name]
    entry.accounts.remove(name)
    if not any(name in p.accounts for p in config.projects.values()):
        write_settings(folder, without_hook(read_settings(folder)))
        del config.accounts[name]
    save(config)
    return folder


def member(config, project, name):
    if name not in config.projects[project].accounts:
        raise Problem("no_account", account=name, project=project)


def registered(config, folder):
    project = find_project(config, folder)
    if not project:
        raise Problem("no_project", project=os.path.realpath(folder))
    return project


def login(config, claude, name):
    env = environment(config, name)
    if subprocess.run([claude, "auth", "status"], env=env, capture_output=True).returncode == 0:
        return True
    return subprocess.run([claude, "auth", "login"], env=env).returncode == 0


def chat(config, claude, project, name):
    args = [claude]
    if any(transcripts(config, name, project).glob("*.jsonl")):
        args.append("--continue")
    if config.projects[project].remote_control:
        args += ["--remote-control", Path(project).name]
    return args
