import hashlib
import re
import shutil
import subprocess
from pathlib import Path

from .accounts import command
from .config import Problem


def tool():
    for name in ("tmux", "screen"):
        if shutil.which(name):
            return name
    raise Problem("no_screen")


def session(project, account):
    name = re.sub(r"[^a-zA-Z0-9]+", "-", Path(project).name).strip("-") or "project"
    return f"cag-{name}-{hashlib.sha256(project.encode()).hexdigest()[:6]}-{account}"


def running(name):
    if tool() == "tmux":
        return subprocess.run(["tmux", "has-session", "-t", f"={name}"], capture_output=True).returncode == 0
    out = subprocess.run(["screen", "-ls"], capture_output=True, text=True).stdout
    return bool(re.search(rf"^\s*\d+\.{re.escape(name)}\s", out, re.M))


def start(project, account):
    name = session(project, account)
    args = command("run", account, project)
    if tool() == "tmux":
        subprocess.run(["tmux", "new-session", "-d", "-s", name, "-c", project, *args], check=True)
    else:
        subprocess.run(["screen", "-dmS", name, *args], check=True, cwd=project)


def stop(name):
    if tool() == "tmux":
        subprocess.run(["tmux", "kill-session", "-t", f"={name}"], check=True)
    else:
        subprocess.run(["screen", "-S", name, "-X", "quit"], check=True)


def attach_command(name):
    return ["tmux", "attach", "-t", f"={name}"] if tool() == "tmux" else ["screen", "-r", name]
