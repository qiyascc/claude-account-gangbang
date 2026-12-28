# claude-account-gangbang

One project, several Claude Code accounts, one shared conversation.

Each account keeps its own open Claude Code chat in the same project folder. When you write in one of them, it first receives what was said in the others since it last looked. You switch account and keep writing, without a recap.

## How it works

- Every account has its own Claude config folder (`CLAUDE_CONFIG_DIR`) and its own sign in.
- A `UserPromptSubmit` hook runs on each message you send. It reads the transcripts of the project's other accounts and passes the new messages to Claude.
- Only your messages and Claude's replies are passed on. Tool output, subagents and scripted `claude -p` runs are left out.
- The new messages also show on your screen, under "Said in the other accounts".
- The word for word history of all accounts, from the first message on, is kept in one file. Claude searches it when an older detail matters.
- If a chat was compacted, its summary is passed on with the messages around it, and the rest is in the history file.
- Long handovers are saved to a private file and Claude is told to read it.
- Project memory, `CLAUDE.md`, skills, plugins, commands and agents are links to the first account, so they stay the same everywhere. `settings.json` is copied once, without API keys.

## Install

Needs Linux, Python 3.10+, Claude Code, and `tmux` or `screen` for background chats. macOS is not tested. Windows is not supported.

```bash
pipx install git+https://github.com/qiyascc/claude-account-gangbang
```

## Set up a project

```bash
cd ~/my-project
cag init
cag add second
cag run second
cag start
```

1. `cag init` registers the folder with the account you already use, named `main`.
2. `cag add second` creates `~/.claude-second` and opens the sign in. Use a private browser window, otherwise the browser may pick the account that is already open.
3. `cag run second` opens Claude once so you can accept the first questions. Then exit.
4. `cag start` opens one background chat per account.

Repeat steps 2 and 3 for a third account, a fourth, and so on. Each project has its own list of accounts, and an account can be in many projects.

Close chats that were already open before `cag init` and open them again, so they load the hook.

Remote Control is on by default, so each account sees its chat in the Claude app. Use `cag init --no-remote-control` to keep it off.

## Commands

| Command | What it does |
|---|---|
| `cag init [project]` | Register a project. `--account` names the first account, `--config-dir` sets its folder |
| `cag add <account> [project]` | Add an account and sign in. `--config-dir` uses an existing folder |
| `cag remove <account> [project]` | Take an account out. Its folder and sign in stay |
| `cag run <account> [project]` | Open the chat in this terminal |
| `cag start [project]` | Open all chats in the background. `--all` for every project |
| `cag stop [project]` | Close the background chats |
| `cag attach <account> [project]` | Show a background chat |
| `cag history [project]` | Bring the full history file up to date and show its path |
| `cag status` | List projects, accounts and open chats |

To open the chats after a reboot, add this to `crontab -e` with the `PATH` that has `cag` and `claude`:

```
@reboot PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin cag start --all
```

## Good to know

- Give work to one chat at a time. All of them edit the same files.
- An unfinished task does not move by itself. Write "continue" in the other chat.
- The other account's screen does not show old messages as chat bubbles. Claude Code does not send a conversation's history to a different account, and this tool leaves that as it is. Claude there still knows them, and you can read them all in the history file.
- Chats do not update live. New messages arrive when you write.
- Connectors from claude.ai belong to an account. Connect them once in each.
- Start Claude in the project folder itself, not in a subfolder.
- The hook depends on Claude Code's transcript files, which are not a stable format. An update can break it. Errors never block your message, they go to `~/.local/state/claude-account-gangbang/errors.log`.

## Privacy

Everything stays on your machine, except that the text passed on becomes part of the other account's conversation. **Anything written in one chat, passwords included, reaches every account of that project.** Only add accounts that may see it.

The history file holds everything ever written in those chats, so treat it like a password. Set `history: false` to turn it off. Never commit it.

History and handover files are kept in `~/.local/state/claude-account-gangbang` and only your user can read them. Sign ins are never copied between accounts.

## Fair use

Use accounts that are yours, or whose owners work on the project with you. The tool never switches accounts by itself and does not watch usage limits. Check that your use fits [Anthropic's terms](https://code.claude.com/docs/en/legal-and-compliance). This project is not affiliated with Anthropic.

## Settings

`~/.config/claude-account-gangbang/config.yaml`, or the file in `CAG_CONFIG`. Every value can also be set as an environment variable with the `CAG_` prefix.

| Key | Default | Meaning |
|---|---|---|
| `claude_bin` | `claude` | Claude Code command |
| `accounts_root` | `~` | Where folders of new accounts are created |
| `state_dir` | `~/.local/state/claude-account-gangbang` | Read positions and handover files |
| `shared` | `CLAUDE.md, skills, plugins, commands, agents` | Files linked from the first account |
| `inline_chars` | `7000` | Longer handovers go to a file |
| `excerpt_chars` | `3000` | How much of a long handover is shown directly |
| `max_chars` | `150000` | Largest handover |
| `screen_chars` | `6000` | How much of a handover shows on screen, `0` turns it off |
| `history` | `true` | Keep the full history file |
| `history_seconds` | `8` | Longest time one message may spend on it, the rest follows next time |
| `tail_mb` | `80` | How much of a transcript is read the first time |
| `keep_before_summary` | `8` | Messages kept from before a summary |

## Development

```bash
pip install -e '.[dev]'
pytest
```

## License

MIT
