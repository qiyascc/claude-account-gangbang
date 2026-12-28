import os
import re
import tempfile
from pathlib import Path

import yaml
from goodconf import Field, GoodConf
from pydantic import BaseModel

MESSAGES = yaml.safe_load(Path(__file__).with_name("messages.yaml").read_text(encoding="utf-8"))


class Problem(Exception):
    def __init__(self, key, **values):
        super().__init__(MESSAGES["errors"][key].format(**values))


class Project(BaseModel):
    accounts: list[str]
    remote_control: bool = True


class Config(GoodConf):
    model_config = {"env_prefix": "CAG_"}

    claude_bin: str = Field("claude", description="Claude Code command")
    state_dir: str = Field("~/.local/state/claude-account-gangbang", description="Read positions and handovers")
    accounts_root: str = Field("~", description="Where folders of new accounts are created")
    shared: list[str] = Field(
        ["CLAUDE.md", "skills", "plugins", "commands", "agents"],
        description="Files linked from the first account of a project",
    )
    inline_chars: int = Field(7000, description="Longer handovers go to a file")
    excerpt_chars: int = Field(3000, description="How much of a long handover is shown directly")
    max_chars: int = Field(150000, description="Largest handover")
    tail_mb: int = Field(80, description="How much of a transcript is read the first time")
    keep_before_summary: int = Field(8, description="Messages kept from before a compact summary")
    screen_chars: int = Field(6000, description="How much of a handover is shown on screen, 0 turns it off")
    history: bool = Field(True, description="Keep the word for word history of all accounts in one file")
    history_seconds: int = Field(8, description="Longest time one message may spend on the history file")
    accounts: dict[str, str] = Field({}, description="Account name and its Claude config folder")
    projects: dict[str, Project] = Field({}, description="Project folder and its accounts")


def config_path():
    return Path(os.environ.get("CAG_CONFIG") or "~/.config/claude-account-gangbang/config.yaml").expanduser()


def load():
    path = config_path()
    config = Config()
    config.load(str(path) if path.exists() else None)
    return config


def write(path, text, mode=0o600):
    path = Path(os.path.realpath(path))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def save(config):
    path = config_path()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    data = data or {}
    data["accounts"] = dict(config.accounts)
    data["projects"] = {name: project.model_dump() for name, project in config.projects.items()}
    write(path, yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def slug(project):
    return re.sub(r"[^a-zA-Z0-9]", "-", str(project))


def find_project(config, folder):
    folder = Path(os.path.realpath(folder))
    for candidate in (folder, *folder.parents):
        if str(candidate) in config.projects:
            return str(candidate)
    return None


def transcripts(config, account, project):
    return Path(config.accounts[account], "projects", slug(project))
