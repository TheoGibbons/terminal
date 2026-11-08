#!/usr/bin/env python3
"""Claude Code hook that tells the session drawer about background tasks.

The drawer dims a card's spinner while its session waits on background tasks
(shells, monitors, agents, workflows). Without this hook it reads that from
Claude Code's footer, whose wording changes between versions. With it, Claude
Code reports the count when each turn ends. See doc/claude-code-hook.md.

    python3 claude-drawer-hook.py --install     add the hook to Claude Code
    python3 claude-drawer-hook.py --uninstall   remove it

On Windows, run it with `python` instead. Install it on Windows and in each
WSL distribution you run Claude Code in.

Claude Code runs the hook with a hook event as JSON on stdin, and writes the
terminalSequence the hook returns to the terminal, where it is invisible:

    Stop                         ESC ] 777 ; claude-drawer ; tasks=N BEL
    SessionStart (start/resume)  ESC ] 777 ; claude-drawer ; tasks=0 BEL
    SessionEnd (exit)            ESC ] 777 ; claude-drawer ; end BEL

Claude Code passes terminalSequence on only from hooks in your user settings
(~/.claude/settings.json), not project settings or plugins, so --install puts
the hook there.
"""

import json
import os
import shutil
import sys
from pathlib import Path

NAME = "claude-drawer-hook.py"
EVENTS = ("SessionStart", "Stop", "SessionEnd")

# Claude Code's labels for tasks that aren't the session's own background
# work: teammates stay listed between their turns, and the rest are Claude
# Code's own upkeep.
IGNORED_TASK_TYPES = {"teammate", "dream", "auto-mode scan", "memory import"}


def marker(event):
    """Returns the marker's body for a hook event, or None to send nothing."""
    name = event.get("hook_event_name")
    if name == "Stop":
        tasks = event.get("background_tasks")
        if not isinstance(tasks, list):
            # Claude Code before background_tasks: leave the count unknown.
            return None
        count = sum(1 for task in tasks if not (isinstance(task, dict) and task.get("type") in IGNORED_TASK_TYPES))
        return f"tasks={count}"
    # /clear and /resume end one session and start another in the same
    # process, and its background tasks can keep running.
    if name == "SessionStart" and event.get("source") in ("startup", "resume"):
        return "tasks=0"
    if name == "SessionEnd" and event.get("reason") not in ("clear", "resume"):
        return "end"
    return None


def run_hook():
    # Windows Terminal sets WT_SESSION, and passes it into WSL. Other
    # terminals never get the marker.
    if not os.environ.get("WT_SESSION"):
        return
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    body = marker(event) if isinstance(event, dict) else None
    if body is not None:
        json.dump({"terminalSequence": f"\x1b]777;claude-drawer;{body}\x07"}, sys.stdout)


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def is_ours(hook):
    return isinstance(hook, dict) and NAME in str(hook.get("command", ""))


def load_settings(path):
    if not path.exists():
        return {}
    settings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks", {}), dict):
        sys.exit(f"{path} doesn't have the layout Claude Code uses; edit it by hand (see doc/claude-code-hook.md).")
    return settings


def save_settings(path, settings, original):
    text = json.dumps(settings, indent=2, ensure_ascii=False) + "\n"
    if text == original:
        return
    if original is not None:
        backup = path.with_name(path.name + ".drawer-hook.bak")
        backup.write_text(original, encoding="utf-8")
        print(f"Backed up {path} to {backup}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def remove_ours(hooks):
    """Removes this hook from every event, and returns how many it removed."""
    removed = 0
    for event in list(hooks):
        groups = hooks[event]
        if not isinstance(groups, list):
            continue
        kept = []
        for group in groups:
            entries = group.get("hooks") if isinstance(group, dict) else None
            if isinstance(entries, list) and any(is_ours(hook) for hook in entries):
                removed += sum(1 for hook in entries if is_ours(hook))
                group = {**group, "hooks": [hook for hook in entries if not is_ours(hook)]}
                if not group["hooks"]:
                    continue
            kept.append(group)
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    return removed


def install():
    directory = config_dir()
    script = directory / "hooks" / NAME
    if "'" in str(script):
        sys.exit(f"{script} contains a quote; add the hook by hand (see doc/claude-code-hook.md).")
    python = "python" if os.name == "nt" else "python3"
    if shutil.which(python) is None:
        print(f"Warning: `{python}` isn't on PATH, so Claude Code won't be able to run the hook.")
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).resolve(), script)

    path = directory / "settings.json"
    original = path.read_text(encoding="utf-8") if path.exists() else None
    settings = load_settings(path)
    hooks = settings.setdefault("hooks", {})
    remove_ours(hooks)
    # Single quotes suit both shells Claude Code runs hooks in: bash, and
    # PowerShell on Windows without Git Bash.
    command = f"{python} '{script.as_posix()}'"
    for event in EVENTS:
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            sys.exit(f"hooks.{event} in {path} isn't a list; edit it by hand (see doc/claude-code-hook.md).")
        groups.append({"hooks": [{"type": "command", "command": command, "timeout": 10}]})
    save_settings(path, settings, original)
    print(f"Installed {script}")
    print(f"Added it to {', '.join(EVENTS)} in {path}")
    print("Restart Claude Code sessions to use it.")


def uninstall():
    directory = config_dir()
    path = directory / "settings.json"
    if path.exists():
        original = path.read_text(encoding="utf-8")
        settings = load_settings(path)
        removed = remove_ours(settings.get("hooks", {}))
        if settings.get("hooks") == {}:
            del settings["hooks"]
        if removed:
            save_settings(path, settings, original)
            print(f"Removed {removed} hook entries from {path}")
    script = directory / "hooks" / NAME
    if script.exists():
        script.unlink()
        print(f"Deleted {script}")


def main():
    arguments = sys.argv[1:]
    if arguments == ["--install"]:
        install()
    elif arguments == ["--uninstall"]:
        uninstall()
    elif not arguments:
        try:
            run_hook()
        except Exception:
            # A failing hook shows an error in Claude Code; the marker isn't
            # worth that.
            pass
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
