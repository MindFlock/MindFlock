# Sessions in herdr

On Linux and macOS MindFlock can run its sessions in
[herdr](https://herdr.dev) instead of tmux. tmux stays the default, and
nothing changes for people who use it. Native Windows has its own session host
([windows.md](windows.md)) and no such choice.

## Choosing it

Settings → Health → This computer → **Run sessions in** (`general.multiplexer`),
or the `MINDFLOCK_MULTIPLEXER` environment variable, which wins (the row then
says "Set by environment"):

| Value | Sessions run in |
|---|---|
| `auto` (default) | tmux if it is installed, otherwise herdr |
| `tmux` | tmux |
| `herdr` | herdr, 0.9.5 or newer |

Someone updating with tmux installed keeps tmux, also with herdr installed.

The choice is read once when MindFlock starts. **It does not move running
sessions**: after a switch, a session still running in the other program shows
as stopped in MindFlock and keeps running there. Pause or close sessions
first, then restart MindFlock.

`mindflock doctor` and the setup page check for the program that was chosen:
herdr's row replaces tmux's, with the version and an install command (`brew
install herdr`, or `curl -fsSL https://herdr.dev/install.sh | sh` on Linux).
The row warns while herdr's own `[session] resume_agents_on_restore` is on
(herdr's default; see below) and names the line to add to
`~/.config/herdr/config.toml`:

```toml
[session]
resume_agents_on_restore = false
```

## What you see in herdr

- Each session is a **space** in its worktree, named after the session. The
  agent is its first tab and the shell tab is the second.
- **Show in herdr** in a session's ⋯ menu and in the command palette brings
  its pane to the front. The browser cannot raise the herdr window itself.
- MindFlock uses your own herdr server: the default one, or the one
  `HERDR_SESSION` / `HERDR_SOCKET_PATH` name. It starts `herdr server` if none
  is running and never stops it.

## What differs from tmux

- **A pane closes when its program exits.** There is no "pane is dead" screen,
  and herdr does not tell the exit code.
- **One window at a time sets the size.** Several browsers on one session all
  see it, at the size of the one that typed last. If another program takes
  control of the pane (`herdr agent attach --takeover`), MindFlock's browsers
  only watch until somebody types in one of them. Typing MindFlock does by
  itself (a queued prompt, a message, an answer) never takes control back.
- **Find (Ctrl+F) in a full-screen agent** makes the pane very tall for a
  moment to read it, as it does under tmux; in herdr your herdr window sees
  that too.
- **The pane herdr has focused counts as watched.** herdr does not say who
  looks at what, so while a herdr window is open (a `herdr` process that is
  not its server) the pane focused in herdr is taken as someone looking and
  typing now: MindFlock does not put it to sleep, close it as finished
  or move it to another computer by itself until you look elsewhere, just as
  it waits for an outside tmux client.
- **Scrolling is herdr's.** The history is as long as herdr keeps it, and
  scrolling in MindFlock also scrolls the pane in the herdr window. A
  full-screen program gets the wheel itself.
- **Restarting herdr ends the programs.** herdr restores its spaces with plain
  shells in them. MindFlock shows those sessions as stopped, and starting one
  again reuses its place if nothing is running in it.
- **MindFlock alone resumes its agents.** An agent MindFlock starts does not
  get herdr's per-pane variables (`HERDR_PANE_*`, `HERDR_TAB_*`,
  `HERDR_WORKSPACE_*`, `HERDR_ENV`), so herdr's agent integrations cannot
  register its conversation, and herdr's sidebar shows no agent status for
  it. The shell tab keeps them. If herdr still brings a program back in an
  agent's place after it restarts, starting that session again is refused
  with what to do, so one conversation never runs twice; close that pane in
  herdr, or turn `resume_agents_on_restore` off.
- **A close herdr did not confirm fails, and is finished later.** When herdr
  is busy or away (it re-executes itself to update), stopping an agent
  (sleep, close, a move to another computer) fails and the session stays
  known as running, instead of being forgotten while its program may still
  run. The session host remembers the close (in its state file too) and
  tries it every second until herdr confirms it, so the agent of a session
  that moved to another computer stops here as soon as herdr answers again.
  Until then that agent is idle: a move happens only between turns, with
  its input held.
- An agent cannot set the browser's clipboard (OSC 52), and `tmux
  clear-history` is refused: herdr's socket has neither.

## MindFlock's features in herdr

Everything below goes through `backend/session/mux.py`, as under tmux; no
feature has a second code path.

| Feature | In herdr |
|---|---|
| Launch gate, held and waiting starts | The same: a held start has no pane yet; warming agents are read from `list-sessions` (`session_created`) |
| Sleep and wake | Sleep closes the agent's pane (its shell tab stays); waking starts the agent in a new first tab of the same space. A focused pane is not put to sleep by itself |
| Moves between computers, hold and park | The same protocol; "gone" is read from `has-session`, which keeps a session herdr did not close. A focused pane counts as typed in now, so an automatic move waits |
| Input hold during a move | The same for everything MindFlock types. Typing in your herdr window is yours, as with `tmux attach` |
| Guests and peers typing | Output through a read-only client, keys by `send-keys`, as under tmux; herdr has no prefix key to escape to |
| Voice scroll and dictation | Copy mode is herdr's scroll; the typing guard leaves it before dictated text lands |
| Phone, MCP server, hooks, `mindflock` in a session | The same tmux commands, through the `tmux` shim on each session's `PATH` to the session host |
| Secrets | As under tmux: credentials go to a 0600 file the launch sources, never on a command line; the host's state file holds no environment |
| Preview sandboxes (`scripts/preview.py`) | Always tmux |

## How it works

`backend/session/mux.py` stays the one door, and its callers still speak tmux.
With herdr, a tmux command goes to the session host that native Windows uses
(`backend/session/winmux/`: targets, formats, options, hooks, buffers, the
`tmux` shim on each session's `PATH`). `backend/session/herdr/host.py`
subclasses that host and replaces only the pane:

| tmux command | herdr |
|---|---|
| `new-session` | `workspace.create` (or the space of the session's other tab), then `layout.apply` with the command |
| `capture-pane` | `pane.read` |
| `send-keys`, `paste-buffer` | the control stream while somebody watches, else `pane.send_text` |
| copy mode | `pane.scroll` |
| attached clients | one `herdr terminal session control` (or `observe`) stream per pane, shared by every browser; plus the pane herdr has focused (`pane.list`), as an outside client |
| `select-window` | `pane.focus` |
| `rename-session` | `workspace.rename` |
| `kill-session` | `pane.close`, confirmed before the session is forgotten; an unconfirmed one is retried until it is |

- **Which pane is ours**: herdr's `terminal_id`. It follows a pane you move to
  another space, and it changes when herdr restarts.
- **State**: `~/.mindflock/run/herdr.json` (readable only by you) lists the
  sessions, their options and their place in herdr. It never holds their
  environment. herdr owns the processes, so sessions outlive the session host
  and MindFlock; the next command starts a host that finds them again. After
  an update, the server replaces a host that runs older code the same way.
- **The choice** (`backend/muxchoice.py`) is settled on the first tmux command
  and kept as one value: no environment, file or `PATH` lookup per command.
  With tmux nothing of the session host or of herdr is imported.
- **Uninstall** ends the host and leaves the sessions in herdr.

## Tests

`tests/unit/test_herdr_host.py` runs against a stand-in
(`tests/unit/fake_herdr.py`), so it needs no herdr. To run it on a real one:

```bash
MINDFLOCK_TEST_HERDR=$(command -v herdr) uv run pytest tests/unit/test_herdr_host.py
```

The tests that need the stand-in's own switches (a refused close, a herdr
restart) are skipped then. `tests/unit/test_mux_tmux_unchanged.py` proves tmux
gets the same commands and loads nothing new.
