import argparse
import os
import shutil
import sys

from . import __version__, accounts, background, history
from .config import MESSAGES, Problem, config_path, load

HELP = MESSAGES["cli"]


def say(key, **values):
    print(MESSAGES["out"][key].format(**values))


def claude(config):
    path = shutil.which(os.path.expanduser(config.claude_bin))
    if not path:
        raise Problem("no_claude", config=config_path())
    return path


def parser():
    root = argparse.ArgumentParser(prog="cag", description=HELP["description"])
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    def make(name, account=False, project=True):
        sub = commands.add_parser(name, help=HELP[name])
        if account:
            sub.add_argument("account")
        if project:
            sub.add_argument("project", nargs="?", default=".", help=HELP["project"])
        return sub

    sub = make("init")
    sub.add_argument("--account", default="main")
    sub.add_argument("--config-dir", help=HELP["config_dir"])
    sub.add_argument("--no-remote-control", action="store_true", help=HELP["no_remote"])
    sub = make("add", account=True)
    sub.add_argument("--config-dir", help=HELP["config_dir"])
    sub.add_argument("--no-login", action="store_true", help=HELP["no_login"])
    make("remove", account=True)
    make("run", account=True)
    make("start").add_argument("--all", action="store_true", help=HELP["all"])
    make("stop").add_argument("--all", action="store_true", help=HELP["all"])
    make("attach", account=True)
    make("history")
    make("status", project=False)
    return root


def targets(config, args):
    projects = list(config.projects) if args.all else [accounts.registered(config, args.project)]
    return [(project, name) for project in projects for name in config.projects[project].accounts]


def status(config):
    if not config.projects:
        say("empty")
    for project, entry in config.projects.items():
        print(project)
        for name in entry.accounts:
            up = background.running(background.session(project, name))
            print(f"  {name:<16} {MESSAGES['out']['up' if up else 'down']:<8} {config.accounts[name]}")


def execute(args):
    config = load()
    if args.command == "status":
        return status(config)
    if args.command == "init":
        project, path = accounts.init(
            config, args.project, args.account, args.config_dir, not args.no_remote_control)
        say("registered", project=project, account=args.account, path=path)
        if config.history:
            say("history", path=history.update(config, project))
        return say("restart")
    if args.command == "start":
        claude(config)
        for project, name in targets(config, args):
            session = background.session(project, name)
            if background.running(session):
                say("running", session=session)
            else:
                background.start(project, name)
                say("started", session=session)
        return None
    if args.command == "stop":
        for project, name in targets(config, args):
            session = background.session(project, name)
            if background.running(session):
                background.stop(session)
                say("stopped", session=session)
        return None
    project = accounts.registered(config, args.project)
    if args.command == "history":
        return say("history", path=history.update(config, project))
    name = args.account
    if args.command == "add":
        binary = None if args.no_login else claude(config)
        if name in config.projects[project].accounts and binary:
            path, kept = config.accounts[name], None
        else:
            path, kept = accounts.add(config, project, name, args.config_dir)
            say("added", account=name, project=project, path=path)
        if kept:
            say("memory_kept", path=kept)
        if binary:
            say("login", account=name)
            if not accounts.login(config, binary, name):
                raise Problem("login", account=name)
        return say("first_run", account=name)
    accounts.member(config, project, name)
    if args.command == "remove":
        path = accounts.remove(config, project, name)
        return say("removed", account=name, project=project, path=path)
    if args.command == "attach":
        line = background.attach_command(background.session(project, name))
        os.execvp(line[0], line)
    binary = claude(config)
    os.chdir(project)
    os.execve(binary, accounts.chat(config, binary, project, name), accounts.environment(config, name))


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        execute(args)
    except Problem as problem:
        print(problem, file=sys.stderr)
        return 1
    return 0
