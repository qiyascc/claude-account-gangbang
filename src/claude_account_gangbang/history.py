import fcntl
import hashlib
import json
import os
import time
from pathlib import Path

from .config import slug, transcripts, write
from .hook import message


def book_path(config, project):
    return Path(config.state_dir).expanduser() / "history" / f"{slug(project)}.md"


def follow(path, start, deadline):
    if start > os.path.getsize(path):
        start = 0
    with open(path, "rb") as f:
        f.seek(start)
        for line in f:
            if not line.endswith(b"\n") or (deadline and time.monotonic() > deadline):
                break
            start += len(line)
            yield message(line), start


def update(config, project, seconds=None):
    book = book_path(config, project)
    book.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    index_path = book.with_suffix(".json")
    deadline = time.monotonic() + seconds if seconds else None
    with open(os.open(book.with_suffix(".lock"), os.O_CREAT | os.O_RDWR, 0o600), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if seconds else 0))
        except BlockingIOError:
            return book
        try:
            index = json.loads(index_path.read_text(encoding="utf-8")) if book.exists() else {}
        except (OSError, ValueError):
            index = {}
        if not index:
            book.unlink(missing_ok=True)
        items = []
        for account in config.projects[project].accounts:
            entry = index.setdefault(account, {"files": {}, "seen": []})
            files, seen = entry["files"], set(entry["seen"])
            for path in sorted(transcripts(config, account, project).glob("*.jsonl"), key=os.path.getmtime):
                for item, files[path.name] in follow(path, files.get(path.name, 0), deadline):
                    if not item or item["role"] == "SUMMARY":
                        continue
                    key = hashlib.sha256(f"{item['at']} {item['text']}".encode("utf-8", "replace")).hexdigest()[:16]
                    if key not in seen:
                        seen.add(key)
                        entry["seen"].append(key)
                        items.append({**item, "account": account})
        items.sort(key=lambda i: i["at"])
        with open(os.open(book, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600), "a", encoding="utf-8") as f:
            for i in items:
                f.write(f"[{i['role']} @ {i['account']} {i['at'][:16].replace('T', ' ')}]\n{i['text']}\n\n")
        write(index_path, json.dumps(index))
    return book
