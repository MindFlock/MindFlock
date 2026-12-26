# Sessions in herdr

On Linux and macOS MindFlock can run its sessions in
[herdr](https://herdr.dev) instead of tmux. tmux stays the default, and
nothing changes for people who use it. Native Windows has its own session host
([windows.md](windows.md)) and no such choice.

## Choosing it

Settings → General → Cost, restarts, memory and sleep → This computer → **Run
sessions in** (`general.multiplexer`), or the `MINDFLOCK_MULTIPLEXER`
environment variable, which wins:

| Value | Sessions run in |
|---|---|
| `auto` (default) | tmux if it is installed, otherwise herdr |
| `tmux` | tmux |
| `herdr` | herdr, 0.9.5 or newer |

The choice is read when MindFlock starts. **It does not move running
sessions**: after a switch, a session still running in the other program shows
as stopped in MindFlock and keeps running there. Pause or close sessions
first, then restart MindFlock.

`mindflock doctor` and the setup page check for the program that was chosen:
herdr's row replaces tmux's, with the version and an install command (`brew
install herdr`, or `curl -fsSL https://herdr.dev/install.sh | sh` on Linux).

## What you see in herdr

- Each session is a **space** in its worktree, named after the session. The
  agent is its first tab and the shell tab is the second.
- **Show in herdr** in a session's menu (under More) and in the command
  palette focuses its pane. The browser cannot raise the herdr window itself.
- MindFlock uses your own herdr server: the default one, or the one
  `HERDR_SESSION` / `HERDR_SOCKET_PATH` name. It starts `herdr server` if none
  is running and never stops it.

## What differs from tmux

- **A pane closes when its program exits.** There is no "pane is dead" screen,
  and herdr does not tell the exit code.
- **One window at a time sets the size.** Several browsers on one session all
  see it, at the size of the one that typed last. If another program takes
  control of the pane (`herdr agent attach --takeover`), MindFlock's browsers
  only watch until somebody types in one of them.
- **Scrolling is herdr's.** The history is as long as herdr keeps it, and
  scrolling in MindFlock also scrolls the pane in the herdr window. A
  full-screen program gets the wheel itself.
- **Restarting herdr ends the programs.** herdr restores its spaces with plain
  shells in them. MindFlock shows those sessions as stopped, and starting one
  again reuses its place if nothing is running in it. If herdr's own setting to
  resume agents is on, turn it off, or an agent may run twice.
- An agent cannot set the browser's clipboard (OSC 52), and `tmux
  clear-history` is refused: herdr's socket has neither.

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
| attached clients | one `herdr terminal session control` (or `observe`) stream per pane, shared by every browser |
| `select-window` | `pane.focus` |
| `rename-session` | `workspace.rename` |
| `kill-session` | `pane.close` |

- **Which pane is ours**: herdr's `terminal_id`. It follows a pane you move to
  another space, and it changes when herdr restarts.
- **State**: `~/.mindflock/run/herdr.json` (readable only by you) lists the
  sessions, their options and their place in herdr. It never holds their
  environment. herdr owns the processes, so sessions outlive the session host
  and MindFlock; the next command starts a host that finds them again. After
  an update, the server replaces a host that runs older code the same way.
- **Uninstall** ends the host and leaves the sessions in herdr.

## Tests

`tests/unit/test_herdr_host.py` runs against a stand-in
(`tests/unit/fake_herdr.py`), so it needs no herdr. To run it on a real one:

```bash
MINDFLOCK_TEST_HERDR=$(command -v herdr) uv run pytest tests/unit/test_herdr_host.py
```
