# Claude Code hook for the session drawer

A drawer card shows a dimmed, slower spinner while its session waits on background tasks, such as shells, monitors, agents and workflows. Without help, the drawer works that out by reading Claude Code's footer and status rows, and their wording changes between Claude Code versions. Version 2.1.319, for example, moved running agents into a list under the footer, and the spinner stopped showing until the drawer learned the new layout.

This hook has Claude Code report the count itself. When a turn ends, Claude Code passes the hook its in-flight background tasks, and the hook sends the count to the terminal as an invisible escape sequence. The drawer still reads the screen as well, so it works the same as before when the hook isn't installed, or when Claude Code's screen shows work the hook hasn't reported yet.

## What you need

- A build of this fork that includes the hook support: `main` from pull request #3 on, or a release published since.
- Claude Code 2.1.319 or later. Earlier versions may not give hooks the `background_tasks` list. The hook then sends nothing, and the drawer reads the screen as before.
- Python 3: `python` on Windows, `python3` in WSL.

## Set it up

Claude Code only sends terminal sequences for hooks in your user settings, `~/.claude/settings.json`. Hooks in project settings (`.claude/settings.json`), local settings, a `--settings` file or a plugin can't, so the hook has to go in your user settings.

On Windows, from the repository root:

```powershell
python tools/claude-drawer-hook.py --install
```

In each WSL distribution where you run Claude Code, because Claude Code in WSL has its own `~/.claude`. Use your clone's path under `/mnt`; this example is for a clone in `C:\src\terminal`:

```bash
python3 /mnt/c/src/terminal/tools/claude-drawer-hook.py --install
```

Then start new Claude Code sessions. Sessions that were already running may not pick up the hook.

`--install` does the following:

- Copies the script to `~/.claude/hooks/claude-drawer-hook.py`, so the hook doesn't depend on where this repository is.
- Adds the script to the `SessionStart`, `Stop` and `SessionEnd` hooks in `~/.claude/settings.json`, and keeps the hooks you already have.
- Saves the previous settings as `settings.json.drawer-hook.bak`.
- Uses `CLAUDE_CONFIG_DIR` instead of `~/.claude` if you've set it.

Running it again replaces the old entries instead of adding more. `--uninstall` removes the entries and the copied script.

### By hand

Copy `tools/claude-drawer-hook.py` somewhere, and add it to the `hooks` object in `~/.claude/settings.json`. Merge these entries into any hooks you already have for the same events. On Windows, use `python` and the script's full path with forward slashes, such as `python 'C:/Users/you/.claude/hooks/claude-drawer-hook.py'`. The single quotes work in both Git Bash and PowerShell, which are the shells Claude Code runs hooks in on Windows.

```json
{
  "hooks": {
    "SessionStart": [{ "hooks": [{ "type": "command", "command": "python3 '/home/you/.claude/hooks/claude-drawer-hook.py'", "timeout": 10 }] }],
    "Stop": [{ "hooks": [{ "type": "command", "command": "python3 '/home/you/.claude/hooks/claude-drawer-hook.py'", "timeout": 10 }] }],
    "SessionEnd": [{ "hooks": [{ "type": "command", "command": "python3 '/home/you/.claude/hooks/claude-drawer-hook.py'", "timeout": 10 }] }]
  }
}
```

### Have Claude Code set it up

Paste this into a Claude Code session on Windows, started in your clone of this repository:

> Set up the session drawer's Claude Code hook by following "Steps for Claude Code" in `doc\claude-code-hook.md`.

#### Steps for Claude Code

1. Run `python tools/claude-drawer-hook.py --install` from the repository root on Windows. Use forward slashes, because Claude Code's Bash tool runs Git Bash. If `python` isn't found, try `py -3`. If you use a different interpreter, edit the `command` the installer wrote to match it.
2. List the WSL distributions with `wsl.exe -l -q`. For each one that has Claude Code (`wsl.exe -d <name> -e bash -lc 'command -v claude'`), run the installer there with `python3` and the repository root's path under `/mnt`. For a clone in `C:\src\terminal`, that's `wsl.exe -d <name> -e bash -lc "python3 /mnt/c/src/terminal/tools/claude-drawer-hook.py --install"`.
3. Show the user the `hooks` section of each `settings.json` you changed. Check that the hooks the user already had are still there.
4. Test the installed script without a session. This should print a `terminalSequence` with `tasks=1`:
   `echo '{"hook_event_name":"Stop","background_tasks":[{"type":"shell"}]}' | WT_SESSION=1 python3 ~/.claude/hooks/claude-drawer-hook.py`
   On Windows, run the same command in Git Bash with `python` instead of `python3`.
5. Don't put the hook in project settings, `settings.local.json` or a plugin: Claude Code drops terminal sequences from those. Don't add `matcher` fields, because the script filters the events itself.
6. Tell the user to start new Claude Code sessions to use the hook.

## Check that it works

1. In Claude Code, run `/hooks`. The script should be listed under `SessionStart`, `Stop` and `SessionEnd`.
2. Run the installed script by hand, as in step 4 of the steps above. It should print a `terminalSequence`.
3. Ask Claude Code to run `sleep 300` as a background task. When its turn ends, the session's card should show the dimmed spinner. The footer's `1 shell` would also show it, so this step checks the drawer rather than the hook alone. The marker itself is invisible.

## How it works

The hook writes one of these to the terminal, through Claude Code:

| Event | Sequence | Meaning |
| --- | --- | --- |
| `Stop` (a turn ended) | `ESC ] 777 ; claude-drawer ; tasks=N BEL` | `N` background tasks are in flight |
| `SessionStart` (start or resume) | `ESC ] 777 ; claude-drawer ; tasks=0 BEL` | A new session has no tasks yet |
| `SessionEnd` (Claude Code exits) | `ESC ] 777 ; claude-drawer ; end BEL` | Forget the count |

Some tasks aren't counted:

- Teammates, which stay listed while they wait for their next turn.
- Claude Code's own upkeep, such as dreaming, memory imports and auto-mode scans.

`/clear`, `/compact` and an in-session `/resume` send nothing, because background tasks can keep running through them.

The terminal stores the last count for each pane (`Terminal::SetClaudeBackgroundTasks`). The OSC 777 handler takes `claude-drawer` before it checks `compatibility.allowOSC777`, so the marker works whether or not OSC 777 notifications are allowed. When the drawer refreshes a card, it treats a count above zero as background work, but only while Claude Code's footer, prompt or agent list is the preview's bottom row.

The other signals still apply:

- Working signals take priority: `esc to interrupt`, taskbar progress and a spinning title.
- When there's no count, or the count is zero, the drawer still reads Claude Code's footer and status rows.

The hook only sends a sequence when `WT_SESSION` is set. Windows Terminal sets that variable and passes it into WSL, so other terminals never receive the marker. Claude Code only allows hooks to send OSC 0, 1, 2, 9, 99 and 777 sequences and BEL:

- OSC 0, 1 and 2 set the title.
- OSC 9 and 99 are desktop notifications in other terminals.
- OSC 777 with an action other than `notify` is ignored by terminals that don't know the action, including Microsoft's builds of Windows Terminal.

## Limitations

- **The count is only as recent as the last turn.** A background task that finishes usually wakes Claude Code, and that turn's end updates the count. A task you stop from the `↓ to manage` panel doesn't wake it, so the dimmed spinner stays until the next turn ends.
- **Some turns end without `Stop`.** A turn interrupted with Esc, or one that ends with an API error, leaves the previous count.
- **Start and exit markers are often lost.** Claude Code writes a hook's sequence through its screen renderer, so a sequence sent while the screen isn't up yet, or is shutting down, is dropped. In live tests with Claude Code 2.1.319, `/exit` never delivered the `end` marker, on Windows or in WSL. The start marker arrived on Windows but not in WSL.
  - When Claude Code exits or crashes, its last count stays in the pane. The drawer ignores it while a shell prompt is the bottom row.
  - If you start Claude Code again in the same pane, the old count may show until the first turn ends.
- **Scrolled panes are ignored.** While a pane is scrolled up, its footer isn't the bottom row, so the drawer ignores the count until you scroll back down. The drawer's footer reading behaves the same way.
