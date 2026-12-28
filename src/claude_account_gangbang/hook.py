import json
import os
import sys
import time
from pathlib import Path

NOISE = ("<command-", "<local-command", "<system-reminder", "<task-notification", "<bash-")


def message(line):
    if b'"user"' not in line and b'"assistant"' not in line:
        return None
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("type") not in ("user", "assistant"):
        return None
    if data.get("isSidechain") or str(data.get("entrypoint") or "").startswith("sdk"):
        return None
    content = (data.get("message") or {}).get("content")
    if isinstance(content, str):
        parts = [content]
    else:
        parts = [b.get("text") or "" for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
    text = "\n".join(p for p in parts if p.strip()).strip()
    if not text:
        return None
    role = "CLAUDE"
    if data.get("isCompactSummary"):
        role = "SUMMARY"
    elif data["type"] == "user":
        origin = data.get("origin")
        kind = origin.get("kind", "human") if isinstance(origin, dict) else "human"
        if data.get("isMeta") or kind != "human" or text.startswith(NOISE):
            return None
        role = "USER"
    return {"role": role, "text": text, "at": data.get("timestamp") or ""}


def read(path, start, tail, keep):
    size = os.path.getsize(path)
    fresh = start is None or start > size
    if fresh:
        start = max(0, size - tail)
    found = []
    with open(path, "rb") as f:
        f.seek(start)
        if fresh and start:
            f.readline()
        position = f.tell()
        for line in f:
            if not line.endswith(b"\n"):
                break
            position += len(line)
            item = message(line)
            if not item:
                continue
            if item["role"] != "SUMMARY":
                found.append(item)
            elif fresh:
                recent = found[-keep:] if keep else []
                if recent:
                    item["at"] = recent[0]["at"]
                found = [item, *recent]
    return found, position


def collect(config, account, folder, seen):
    files = sorted(folder.glob("*.jsonl"), key=os.path.getmtime)
    first = seen is None
    seen = seen or {"files": {}, "last": ""}
    known = seen["files"]
    items = []
    for path in files:
        key = path.name
        if first and path != files[-1]:
            known[key] = os.path.getsize(path)
            continue
        new = key not in known
        found, known[key] = read(path, known.get(key), config.tail_mb * 1024 * 1024, config.keep_before_summary)
        if new and not first:
            found = [i for i in found if i["at"] > seen["last"]]
        items += found
    seen["last"] = max([seen["last"], *(i["at"] for i in items)])
    for item in items:
        item["account"] = account
    return items, seen


def render(items, limit, dropped_text):
    blocks = [(i["role"], f"[{i['role']} @ {i['account']}]\n{i['text']}") for i in items]
    total = sum(len(text) + 2 for _, text in blocks)
    kept, dropped = [], 0
    for role, text in blocks:
        if total > limit and role != "SUMMARY":
            total -= len(text) + 2
            dropped += 1
        else:
            kept.append(text)
    if dropped:
        kept.insert(0, dropped_text.format(count=dropped))
    return "\n\n".join(kept)


def on_screen(items, limit, title):
    if not limit:
        return ""
    names = {"USER": "You", "CLAUDE": "Claude"}
    text = "\n\n".join(f"{names[i['role']]} ({i['account']}): {i['text']}" for i in items if i["role"] in names)
    if len(text) > limit:
        text = "...\n" + text[-limit:]
    return f"{title}\n\n{text}" if text else ""


def handover(event):
    from .config import MESSAGES, find_project, load, transcripts, write
    from .history import update

    config = load()
    project = find_project(config, event["cwd"])
    if not project:
        return "", ""
    transcript = Path(os.path.realpath(event["transcript_path"]))
    members = config.projects[project].accounts
    me = next((a for a in members if transcript.is_relative_to(os.path.realpath(config.accounts[a]))), None)
    session = "".join(c for c in event["session_id"] if c.isalnum() or c == "-")
    if not me or not session:
        return "", ""
    state_dir = Path(config.state_dir).expanduser()
    state_path = state_dir / f"{me}-{session}.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    items = []
    for account in members:
        folder = transcripts(config, account, project)
        if account == me:
            continue
        found, state[account] = collect(config, account, folder, state.get(account))
        items += found
    items.sort(key=lambda i: i["at"])
    out = shown = ""
    if items:
        words = MESSAGES["handover"]
        body = render(items, config.max_chars, words["dropped"])
        head = words["head"]
        if config.history:
            head += " " + words["history"].format(path=update(config, project, config.history_seconds))
        out = f"{head}\n\n{body}"
        if len(body) > config.inline_chars:
            note = state_dir / f"{me}-{session}.md"
            write(note, body)
            out = f"{head}\n{words['long'].format(path=note)}\n\n{body[-config.excerpt_chars:]}"
        shown = on_screen(items, config.screen_chars, words["screen"])
    write(state_path, json.dumps(state))
    return out, shown


def main():
    try:
        out, shown = handover(json.load(sys.stdin))
        if out:
            answer = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": out}}
            if shown:
                answer["systemMessage"] = shown
            print(json.dumps(answer))
    except Exception as error:
        try:
            log = Path("~/.local/state/claude-account-gangbang/errors.log").expanduser()
            log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {error!r}\n")
        except OSError:
            pass
