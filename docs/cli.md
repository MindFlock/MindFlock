# The `mindflock` CLI

The console entry point (`backend/cli.py`) has two kinds of commands. **Host
commands** run things locally: `serve`, `doctor`, `uninstall`, and `mcp`, the
MindFlock MCP stdio server. **Session commands** (`new`, `ls`, `status`, `logs`,
`diff`, `wait`, `answer`, `attach`, `close`,
`delete`, `pause`, `resume`, `sleep`, `wake`, `rename`, `open`, `events`, `msg`, `inbox`; `rm` is an alias) are thin clients over a *running* server's
HTTP API (`backend/client.py`). Session commands never spawn an engine of
their own: the terminal and the web UI drive the same server, so a session
created from either shows up in both.

`mindflock --help` lists the commands in four groups — **Get started** (`init`,
`serve`, `doctor`), **Sessions**, **This computer** (`update`, `restart`,
`settings`, `devices`, `join`, `token`, `uninstall`) and **Advanced** — and ends with
"New here? Run mindflock init" (which its first lines say too; `init`'s own row
says it is all a new person needs). Each command's usage line starts with its
own name (`usage: mindflock new [options] [REPO_PATH]`). `allow-pr` (0.24.1's)
still runs but is not listed. `git-credential` (git's credential helper, not
a human command) works but is never listed: while a GitHub sign-in is
connected, every git call MindFlock makes against GitHub, and git inside its
sessions, run it per process as `<the server's python> -I -m backend.cli
git-credential` through git's per-process config, so it needs no `PATH` entry
and writes no git config file. Setup → Connect GitHub can also register it in
the global git config, for git run outside MindFlock (see *GitHub credential*
in [configuration.md](configuration.md)).

## Host commands

```bash
mindflock serve             # start MindFlock (localhost only, port 8765); prints the three steps + the address to open
mindflock serve tailscale   # also bind this node's Tailscale IPs for phone/tailnet access (URL + QR + token)
mindflock serve --port 9000 # custom port
mindflock serve --setup     # run the guided first-run setup (= `mindflock init`) before binding the port
mindflock doctor            # grouped checks + ONE next step; exit 1 if a check fails
mindflock doctor --all      # …listing the optional checks too (Tailscale, peer links, caches…)
mindflock wsl-drive install # WSL: let MindFlock remount a Windows drive that stopped answering
mindflock doctor --fix      # install everything missing in one go (asks once), then offer the sign-ins
mindflock init              # the app's first run: agent, how much it asks, project, first task — then it starts
mindflock uninstall         # undo MindFlock's writes to your repos (see below)
mindflock mcp               # the MindFlock MCP server on stdio (for an agent CLI to start)
mindflock mcp --print-config  # how to register it with your own Claude Code / Codex
mindflock token             # print this computer's access token (for sign-in / pairing)
mindflock update            # install the newest version (a release, or a checkout's own branch) and restart this install's server onto it
mindflock update --check    # …only say what would happen and why (exit 1 when an update would run)
mindflock update --auto on  # …install new versions by themselves (ask: say once per version; off: no checks)
mindflock restart           # restart this install's server (onto whatever is installed)
mindflock settings list     # every setting by its id, with its value, grouped like the Settings nav
mindflock settings set ID VALUE  # …change one (get ID reads it, reset ID puts the default back)
mindflock clean             # list leftover worktrees: size, which can go to Left over, why the rest stays (a dry run)
mindflock leftovers         # the folders put away in Left over: size, age; put-back ID, trash ID, forget ID
mindflock clean --collect   # …remove the provably safe ones now
mindflock slot -- CMD ...   # run a heavy command (tests, builds) once a machine-wide slot is free
mindflock --version         # print the installed version
```

`serve tailscale` binds 127.0.0.1 plus this node's Tailscale addresses — the
port is on your tailnet but not your LAN. When Tailscale isn't running at boot
it binds every interface (0.0.0.0) with a warning and restarts itself onto the
narrow bind once Tailscale is up; it also binds 0.0.0.0 when the Tailscale
addresses can't be bound on this machine (userspace networking, or WSL with
Tailscale on the Windows side). `MINDFLOCK_BIND_ALL=1` asks for every interface
on purpose (a phone on your LAN without Tailscale). It auto-enables the
access-token gate:
unauthenticated clients get 401, and the token + QR code are printed in the
startup banner when it is a terminal. Anywhere else (a service's journal, the
desktop app's server log, a pipe or a file) the banner says where to get them
instead: `mindflock token` prints the token (it reads the settings store
directly, so it works with no server running), and Settings → Your phone shows
the QR. The default `serve` (local) binds 127.0.0.1 only.

### The three steps (every terminal door)

`install.sh`, `mindflock init` and the top of `mindflock serve` print the same
block, rendered by one function (`backend/init_wizard.py` `steps_block`), and
every door — `mindflock doctor` included — ends on exactly ONE next-action line:

```
MindFlock is installed. Three steps to your first agent:
  ✓ 1. Install the tools      git, tmux, Claude Code
  ✗ 2. Sign in to your agent  run claude, sign in, then type /exit   ← you are here
  ✓ 3. Pick a project folder  /home/me/code/webapp
  Optional, later: GitHub, ticket sources, phone. Already use MindFlock elsewhere? mindflock join

Next: sign in to Claude Code — run claude, sign in, then type /exit. Then run mindflock init again.
```

The first line becomes **You're set.** only when all three are ✓ — the agent's
sign-in counts as required, the same reading as the web checklist's
"Needs attention" (`setup_steps.doctor_progress`), so a signed-out agent never
reads as ready. Steps 1 and 2 come from a doctor run; step 3 is the folder
`mindflock init` picked (`general.last_repo_path`). A folder with no git gets
"has no git yet — run git init there, or pick a repo".

- **install.sh** runs `mindflock init --steps` (read-only, hidden from
  `--help`) and ends on `Next: run mindflock init`. It no longer runs the
  doctor itself (init owns the tools, the sign-in and the folder); the desktop
  app's run (`MINDFLOCK_NONINTERACTIVE=1`) ends on one line instead — tmux and
  the agent come next, in the app.
- **`mindflock serve`** prints the steps with step 3 boxed — *Open
  http://127.0.0.1:PORT in your browser — it walks you through the rest* — or,
  once all three are done, just the boxed address. In local mode one line,
  `Phone: mindflock serve tailscale`, says how to reach it from a phone. The
  text is also kept for `GET /api/setup` (`report`) on a first run.

### `mindflock init [--yes]`

The app's first run, in a terminal: the same four questions in the same
order, with the same defaults, and it ends on a started session.

```
Welcome to your flock
  MindFlock runs coding agents for you, several at once, each on its own branch.

Who does the work?
  1  Claude Code  Signed in  (picked)
  2  Codex        Installed · sign in
  3  Gemini CLI   Not installed — we'll install it
  Enter = 1, or type a number or a name:

How much should it ask you?
  1  asks before it acts  It asks before running commands or editing outside its task.
  2  doesn't ask          Faster, but it can change anything in the project. Only for code you trust.

Which project?
  1  /home/me/code/webapp  git repo
     Or type a path, a git URL to clone, or e to start an empty project

What should it do first?
  1  Explain how this project fits together
  2  Find and fix a failing test
  3  Improve the README
  Type the task, or a number: add a /health endpoint

Claude Code · in webapp · new branch add-health-endpoint · asks before it acts

Your first bird is flying
  Claude Code is working on add-health-endpoint. Keep working: Needs you tells you when it wants you.
  Watch it: mindflock attach add-health-endpoint · or open http://127.0.0.1:8765
```

1. **Who does the work?** The first signed-in agent is picked, else the first
   installed one, else Claude Code. A number or any agent's name picks
   another (`?` lists them all); it becomes the default agent.
2. **How much should it ask you?** "asks before it acts" is picked; "doesn't
   ask" starts the agent with its skip-the-questions flag. Not asked for an
   agent that has no such flag.
3. Then the agent's install and sign-in: the same loop as `mindflock doctor
   --fix`, limited to what a first agent needs (nothing optional — Tailscale,
   GitHub, the MTU — is offered here, and only those rows answer Enter = yes).
   An agent closed before you signed in gets "Claude Code closed before you
   signed in. [R]etry / [s]kip".
4. **Which project?** The git repos most recently changed are listed first
   (the app's list); Enter takes the top one. Type a path, a git URL to clone
   it beside your latest repo, or `e` to start an empty project (Enter =
   `my-project`, made at the start, with git). With no projects found, Enter
   starts an empty one. The folder is remembered as `general.last_repo_path`.
5. **What should it do first?** Type the task, or a number for one of the
   three safe first tasks. An empty new project offers its own three, since
   there is no code to explain or test yet: *Set up a starter app*, *Add a
   README that says what this is for*, *Ask me what to build, then plan it*.
   Start needs a task.

It then starts the session through the server, the same request the app's
Start sends (no route: just the agent; a folder without git runs in place),
starting the server in the background when none is running, and closes the
app's first-run card. When the tools are missing or the agent is not signed
in yet it starts nothing ("Not started yet: signing in to Claude Code comes
first.") and ends on the three-steps block above and its one next action.

Setup's "first computer, or join one you already have?" question (joining
brings the default agent, the GitHub token and ticket sources along) is asked
before the sign-in — but only when another MindFlock answers on this tailnet;
otherwise the block's last line points at `mindflock join`.

Nothing in the wizard ticks a web checklist step by hand: the doctor run it
performs marks *Install the tools* and *Sign in to your agent* when they pass,
and the first session that actually works marks *Start your first agent*.

`--yes` takes every default without asking, never runs an installer
unwatched (the block says what's missing) and starts nothing: there is no
default task. A piped stdin says so FIRST — "No
terminal attached, so this is a read-only summary" — then prints the block and
its next action. Exit code 1 when a required check still fails, like
`mindflock doctor`. `mindflock serve --setup` runs the same wizard before
binding the port, starts the session once the server answers, and leaves the
block to the serve banner.

### `mindflock doctor [--all] [--fix]`

The checks under three headings, with a legend (✓ good · ! needs attention ·
✗ missing · - not set up): **Needed to run an agent** (git, tmux, your agent,
its sign-in), **Needed to ship** (git identity, GitHub) and **Optional**,
folded into one line — "N optional checks — mindflock doctor --all" — unless
`--all` (a failing optional row, such as an opted-in local model that is down,
is still shown). It ends on one next step: `mindflock doctor --fix installs the
N missing tools`, the agent's sign-in, `mindflock init` for the folder, or
`mindflock serve`. Exit 1 when a check fails (a sign-in that is still to do is a
warning, not a failure). `GET /api/doctor` carries each check's heading as
`group` (`run` | `ship` | `optional`).

Once the Database explorer has installed a driver, an informational
**Database drivers** row under Optional lists them — `psycopg (postgres),
pymysql (mysql)` — the ones updates carry along.

`--fix` installs every missing `run` tool in one go (one confirmation, one sudo
prompt), then offers each remaining fix one at a time: a `run` row with
Enter = yes, a `ship` row (`gh auth login`) with Enter = no. A missing git
identity has no command to run, so `--fix` asks for your name and email
(Enter skips) and writes them to the global git config — the same thing the
browser checklist's row does. Optional fixes are offered only with
`--fix --all`, and always with Enter = no.

### `mindflock update [--check] [--ref REF] [--yes] [--all-devices] [--auto on|ask|off]`

One update path for every way MindFlock gets installed. The command reads
`$MINDFLOCK_HOME/install.json` (default `~/.mindflock/install.json`, written by
install.sh: `{"method": "uv-tool"|"pipx"|"editable", "ref", "sha", "python",
"at"}`) to learn how this engine was installed — with no file it detects the
method from where the running package lives (a `…/uv/tools/…` venv, a
`…/pipx/venvs/…` venv, or a checkout) — prints the installed version (and
commit), the method and the newest release, asks once (`--yes` skips the
question), then:

- **uv-tool** — runs the same pinned `uv tool install --force --python 3.12
  "mindflock[web] @ git+<repo>@<commit>"` the server's own updater runs (the
  tag is resolved to its commit first, so what gets installed can't move under
  it);
- **pipx** — runs `pipx install --force "mindflock[web] @ git+<repo>@<tag>"`;
- **editable** (a development checkout) — the same update the server runs for
  it (`backend/web/core/dev_update.py`), in the foreground: when the checkout
  is on its default branch (`origin/HEAD`, else main/master) with nothing
  uncommitted in tracked files and its upstream has new commits, `git fetch`,
  `git merge --ff-only <the fetched tip>`, then a refresh of the editable
  install that adds new dependencies and removes nothing (`uv pip install
  --python <this interpreter> --reinstall-package mindflock -e
  "<checkout>[web]"`, pip without uv — never `uv sync`, which would remove the
  voice models, database drivers and anything else not in the lock). On
  another branch, with uncommitted changes or diverged it prints why in one
  line and changes nothing (exit 1). When the server doesn't come back, the
  branch is moved back with `git reset --keep <old commit>` while the tree is
  still clean. No release lookup, and `--ref` is ignored: a checkout follows
  its own branch. A checkout is recognised from the running package even when
  a stale install.json says otherwise, so a release install is never written
  over your working tree.

Database explorer drivers installed from the app (recorded in
`~/.mindflock/dbclient/drivers.json`) and the local speech models' packages
Settings → Voice installed (`~/.mindflock/voice/packages.json`) ride along:
one `--with <package>` each on the uv line (`--with 'psycopg[binary]' --with
pymysql --with faster-whisper --with piper-tts`), and `pipx inject
mindflock <packages…>` after a pipx install (a failed inject only warns — the
server reinstalls a missing recorded driver, and the speech packages, when it
starts). The rollback
carries them the same way. See
[extensions.md](extensions.md#worked-example-the-database-client).

The install runs in the foreground with its output on your terminal. After a
good install the command refreshes install.json (`ref`, `sha`, `at`) and, if
the server that runs **from this install** is up, restarts it onto the new
engine (`POST /api/server/restart` with `{"keep_mode": true}` — a server
started in tailscale mode stays in it; sessions are tmux sessions and keep
running), waits until the server's own hello answers with the new build, and
prints the version it now reports. "From this install" is the hello's
`install_id` (a fingerprint of where the engine is installed), looked for on
every port a MindFlock server process on this machine listens on — not just
whatever answers on 8765, so a developer's checkout server on another port is
the one restarted, and a different install's server is left alone (and named).
A server too old to report `install_id` counts when it runs this very
interpreter. `--host`/`--port` (or `MINDFLOCK_HOST`/`MINDFLOCK_PORT`) name the
server instead. With no such server running it just installs and says `start
it with: mindflock serve`.
It exits 1 when the install fails (the installer's output is already on the
terminal), when the ref resolves to nothing, or when the server doesn't come
back on the new build in time (run `mindflock restart`).

`--ref` takes a release tag or a commit (a commit `git ls-remote` can't name is
installed as itself). `--check` changes nothing: it prints the versions, how
updates are set (`Updates: ask`, …) and what `mindflock update` would do and
why, and exits **0 when current (or when nothing can happen here, such as a
checkout on another branch), 1 when an update would run** (2 when GitHub
couldn't be reached — "couldn't tell" is not "current"). `--auto on|ask|off`
sets how this computer takes new versions (`updates.mode`, see
[configuration.md](configuration.md)): `on` installs them by itself and
restarts when nobody is typing, `ask` says once per version, `off` doesn't
check. It goes through the server of this install when one runs (`POST
/api/update/mode`, so it takes effect at once), else straight into
settings.json. `--all-devices` is `mindflock devices update`. Settings →
Updates in a browser does the same install through the server
(`/api/update/*`), and the desktop app's **Update** does it for the engine and
the app together — see [electron/README.md](../electron/README.md#updating).

### `mindflock restart`

Restarts the server that runs from this install — found by the hello's
`install_id` on any port, like `mindflock update` does, else whatever answers
where discovery looks (`--host`/`--port` name one) — (`POST
/api/server/restart` with `{"keep_mode": true}`, so a server started in
tailscale mode stays in it) and
waits until it answers again — use it after installing a new engine underneath a running
server (install.sh does this for you). `mindflock serve` on a port where an
older build is still running says so and points here.

### `mindflock serve service install | status | uninstall`

Runs the server as a login service (`backend/service.py`), so it comes back
after a reboot or a crash without the desktop app or a terminal.

- **Linux:** a systemd user unit, `~/.config/systemd/user/mindflock.service`
  (`$XDG_CONFIG_HOME` honoured) — the name the desktop app's launcher already
  steps aside for. `KillMode=process`, so a `systemctl --user restart
  mindflock` restarts the server only; the agents' tmux sessions keep
  running. A crash-loop brake: `Restart=on-failure`, `RestartSec=10`, at most
  `StartLimitBurst=5` starts in `StartLimitIntervalSec=900`; after that systemd
  gives up and `status` says so (`systemctl --user reset-failed mindflock`
  clears it). `MINDFLOCK_SERVICE=1` in the unit makes the server print the
  redacted phone banner to stdout, so no access token or QR lands in the
  journal; the unit itself holds no token or pairing link.
- **macOS:** a launchd agent, `~/Library/LaunchAgents/ai.mindflock.server.plist`
  (`RunAtLoad`, `KeepAlive` on a non-zero exit, `ThrottleInterval` 10 s,
  `AbandonProcessGroup` — launchd's `KillMode=process`; output to
  `~/.mindflock/logs/service.log`). launchd has no give-up brake.
- **Windows:** not built. The desktop app starts the server when it opens;
  the right mechanism for a login service would be a Task Scheduler task at
  logon, not a Windows (SCM) service, which runs outside your session.

`install [local|tailscale] [--port N] [--here] [--force]` writes the unit,
prints it, runs `systemctl --user daemon-reload` and `enable`, and starts it
only when nothing answers on the port. While another server holds the port it
says who that is and leaves it running: the service takes over at the next
login (or boot, with lingering) — `install` never starts a second server.
Running it again with the same options changes nothing ("already up to
date"); a unit MindFlock didn't write is left alone without `--force`. No
mode = the saved Settings → Your phone mode; `--here` runs this checkout
(`python -m backend.cli serve` with the checkout as working directory)
instead of the installed `mindflock`. It ends with the lingering report: on
or off, and the exact `sudo loginctl enable-linger <you>` to run yourself (it
never runs it). On WSL the systemd user manager exists only with
`systemd=true` under `[boot]` in `/etc/wsl.conf`; `install` says so.

`status [--port N]` says whether the unit is installed, enabled and active,
and who really owns the server on the port, read from `/proc` (the listening
socket's process, its cgroup, its stdout and terminal): **the service**,
**another systemd unit** (e.g. a hand-made `mindflock-dev.service`), **the
desktop app's launcher** (its stdout is `~/.mindflock/desktop-server.log`),
**a terminal**, or something it can't read — never a guess. When the service
is installed but someone else holds the port, it says that `systemctl --user
restart mindflock` would not restart that server (the unit's start exits: the
port is taken) and names `mindflock restart --port N`, which re-execs the
running one in place. Exit 0 when the service owns the server, 3 otherwise.

`uninstall [--stop]` disables and removes the unit (or plist). The server it
started keeps running unless `--stop`; sessions survive either way.

### `mindflock clean [--collect | --put-away ITEM [--yes] [--even-unchecked] | --inspect ITEM] [--mode auto|ask|off] [--after-days N] [--all] [--json] [--no-fetch] [--no-size] [--local]`

Leftover worktrees (docs/web-api.md, *Disk cleanup*). With no option it only
**lists** — a dry run: every worktree and session clone MindFlock made, plus
other worktrees of the same repositories (an agent's own
`.claude/worktrees/…`, one made by hand: listed, never touched), each with
its state, size, the space only it takes (OWN: what the Trash gives back
once it is emptied; shared hard links not counted), last use and the reason
it can go or stays. MindFlock deletes nothing: what it puts away moves whole
to Left over (`mindflock leftovers`), where Put back returns it and Move to
Trash sends it to your Trash; the space comes back when you empty the Trash.

A folder a session in Recently closed names is judged the way Left over
judges it (one function answers for both, `finished_tidy.may_put_away`): it
can go once its wait is over (a day after the close; an agent's, 10
minutes) and nothing in it would be lost; until then its row says so
("closed 3 hours ago: a closed session's folder waits a day before it can be
put away"). Putting it away keeps its Recently closed row, so `mindflock
reopen` brings it back. The background pass leaves these to the tidy.

```
STATE     SIZE    OWN     USED     ITEM                                  WHY
can go    1.2G    1.2G    41d ago  emandel2630/old-fix_18e9c7ee85c92524  its changes are already in main (squash-merged)
has work  830.0M  830.0M  20d ago  emandel2630/spike_18ea01f2c4d1a9b0     2 commits in no base branch and on no remote
recent    2.1G    1.9G    today    emandel2630/new_18eb3a6f71e0c2d4      used 3 hours ago

MindFlock made 8 of these: 4.1G on disk.
82 other worktrees of the same repositories (61.0G) are listed, never touched.
87 in use or not MindFlock's are hidden; --all shows them.
1 can go to Left over (1.2G): mindflock clean --collect
Background: ask, after 14 days unused.
```

A worktree whose branch was squash- or rebase-merged counts as merged even
after the base moved on and rewrote the same lines: it is compared with the
commit of the base the work landed in, byte for byte, without writing to the
repository (docs/web-api.md, *Disk cleanup*).

Before it classifies, it brings each involved repository's base branches up to
date: one `git fetch` per repository of just the `origin/<base>` refs it
compares against (no tags, no prune, no other branch; never a local branch, an
index or a working tree), at most every 15 minutes per repository, with a 20 s
timeout and no credential prompt. A fetch that fails (offline, no access, no
remote) changes nothing: the listing goes on with the refs it has and says how
old they are — on the reason of an item it keeps ("… (origin/staging was last
fetched 25 hours ago and couldn't be refreshed: …, so it may be merged
since)") and under the list. `--no-fetch` skips the fetch (and says so the
same way).

The list comes first: as soon as the items are classified (seconds) the table
prints, with the sizes already known from the size cache (`?` for the rest);
while the rest is measured a progress line runs on stderr (only when stderr is
a terminal), then the sizes measured since and the totals follow. Piped
output, and `--json`, get the finished report once and nothing on stdout but
it. Sizes are kept in `~/.mindflock/worktree_gc_sizes.json` until a folder
shows a change (its HEAD reflog, its own or a top-level folder's mtime, or 12
hours), so a repeat listing measures only what changed: ~5 s instead of ~40
s on ~210 worktrees / 250 GB with a warm disk cache. Without `--all` (or
`--json`), worktrees that aren't MindFlock's — hidden from the list — aren't
measured. `--no-size` lists at once with only the sizes already known.

- `--collect` puts exactly the items marked `can go` away in Left over (`POST
  /api/cleanup/collect`) and prints each ("put away <path> (X)"), the merged
  branches it deleted and anything it skipped at the last re-check, then "N
  put away in Left over (X). Nothing is deleted: `mindflock leftovers` lists them,
  …" — never "freed": the folders are still on the disk, in Left over, until
  `mindflock leftovers trash` (or the app's Move to Trash) and an emptied
  Trash.
- `--put-away ITEM` (a path, the name in the list, or an id; `--remove`, its
  old name, still works) puts one item away in Left over. One that holds
  work, or isn't MindFlock's, moves only after you
  answer `y` (or with `--yes`; with no terminal it refuses), its work with it,
  whole; an unmerged branch is kept. Something in use never moves.
- **Can't be checked** (`can't check` in the list): a folder under the
  worktrees root whose repository, or git's record of it, is gone — "git no
  longer lists it as a worktree of <repo>", "not a working git checkout (its
  repository … is gone)", "not a git checkout any more (no .git; files left
  behind)", a repository of its own, what a failed clone left. Its files
  can't be checked the way a worktree's are, so it is never collected (not by
  `--collect`, not in the background) and the summary counts these apart
  ("2 can't be checked (1.4G): … look inside with mindflock clean --inspect
  ITEM, put one away with --put-away ITEM --even-unchecked").
- `--inspect ITEM` looks inside one (on request; the listing never walks a
  folder's files): how many files and folders, their size, the newest change,
  the top-level entries (dependency, cache and build folders such as
  `node_modules`, `.venv`, `__pycache__`, `dist` marked as such), up to 15
  files that look like work, newest first, and what git can still tell —
  where its `.git` points and that it no longer exists, whether its
  repository is gone too, and, when the repository still has the branch it
  was on (its creation record, else its folder name), how its files compare
  with that branch: "Its files match branch X exactly" or "N files differ
  from branch X: a changed, b only here, c missing here", with the paths.
  The comparison reads the repository through a throwaway index and writes
  nothing to it.
- `--put-away ITEM` on one prints the same facts first. When the look finds
  nothing that could be lost — its files match the branch (or it only lacks
  some of the branch's files), or it holds nothing but dependencies, caches
  and build output — it moves like a safe item. Otherwise it moves only
  with `--even-unchecked`, after a `y` (or `--yes`; no terminal refuses):
  "Move <name> to Left over (N files, X, M that look like work)?". It moves
  whole into Left over, nothing taken out of it, and the CLI says so ("put
  away <path> in Left over (N files, X); Put back there returns it,
  Move to Trash sends it to your Trash").
  It moves only a folder strictly inside
  MindFlock's own worktree (or session-clone) folders, symlinks resolved; never
  a symlink, a mount point, a folder on another filesystem than the one it
  sits in, one git still knows as a worktree, or one with other worktree
  folders or another checkout inside it; it never follows a symlink inside it (a link is removed as a
  link) and never crosses into another filesystem (`-xdev`).
- `--mode` / `--after-days` set `cleanup.mode` / `cleanup.after_days`
  (docs/configuration.md, *Disk cleanup*).

It talks to the running server when there is one (`--host`/`--port`), which
knows its live sessions and serializes removals; with none, or with
`--local`, it does the same work in-process from the files a stopped server
would use (`state.json`, the recently-closed store, routes, runs, queues).

### `mindflock leftovers [list [--json] | put-back ID... | trash ID... [--yes] [--anyway] | forget ID... [--yes]]`

Left over's **Put away** from a terminal: the folders MindFlock moved whole
into its holding folder — a deleted session's, one `mindflock clean` took,
one Left over put away. MindFlock deletes nothing: `put-back` moves a folder
back to where it was, `trash` sends it to your Trash, where you can still get
it back; it leaves the disk only when you empty the Trash. Through the running
server only (`GET /api/leftovers`, `POST /api/leftovers/put-back`, `POST
/api/leftovers/empty`, `POST /api/leftovers/forget`: the same checks as the
app's buttons); with none it says so. Every line fits 80 columns.

```
Put away: 2 folders, 2.0 GB.

  3f9a1c  release-notes                                    300.0 KB  2 hours ago
          Its session was deleted. Its commits stay in the acme-api repository;
          Put back puts it on its branch fix/release-notes again.
          Was at ~/.mindflock/worktrees/acme/release-notes_18f5d6ae8bf5
  94cc1d  search-index                                        2.0 GB  3 days ago
          You pressed Remove. Its commits stay in the acme-api repository; Put
          back puts it on its branch search-index again.
          Was at ~/.mindflock/worktrees/acme/search-index_18f5d6ae8bf7

MindFlock deleted none of them. The space comes back only when a folder is moved
to the Trash and you empty the Trash.

Put back:      mindflock leftovers put-back ID
Move to Trash: mindflock leftovers trash ID
```

- `list` (the default): each folder's ID, name, size and age, then the
  app's words for it (why it is here, where its commits are; where there is
  no Trash on its disk, that and where the folder is) and where it was (the
  home folder as `~`, a long path cut in the middle). `--json` prints the
  route's `held` object.
- ID: the six characters the list shows, the folder's name when no other has
  it, or the full id. One that matches nothing (or a name two folders share)
  moves nothing and says why.
- `put-back ID...`: "release-notes is back in ~/…", with git's note when HEAD
  stays detached; one whose path is taken "stays put away: …" (exit 1). The
  next step follows: while a Recently closed row names the folder (a deleted
  session's stays there), "To carry on with its agent: mindflock reopen
  release-notes"; a deleted session whose row is gone too gets "Its session
  is no longer in Recently closed. To carry on there: mindflock new
  --in-place -t release-notes ~/…".
- `trash ID...`: names each folder with its size and what the Trash means for
  it (a whole clone: commits never pushed leave with it when you empty the
  Trash), then asks "Move release-notes to the Trash? [y/N]". `--yes` skips
  the question (for scripts); with no terminal and no `--yes` it moves
  nothing. While a program works inside it: "Nothing moved: vim is working in
  it. Close it, or add --anyway" (exit 1); `--anyway` is the app's Move
  anyway. A folder with no Trash on its disk is never sent: the line says why
  and where it is.
- A folder MindFlock sent to the Trash is never listed once the Trash is
  emptied: the next look forgets it by itself (its commits kept, git's note
  for it removed, one line in `removals.log`). One MindFlock can't tell is
  gone (a Trash it can't read, Windows' Recycle Bin) isn't listed either; git
  keeps its note locked.
- `forget ID...`: Forget such a folder by its id. It says what it costs (if
  the folder still exists it stops being a git checkout; its files stay as
  they are; its commits and what was staged stay in the repository, the app
  listing them under Commits kept), asks "Forget
  csv-export? [y/N]" (`--yes` skips it; no terminal and no `--yes`: nothing is
  forgotten, exit 1), and then says "Forgot csv-export. Its commits stay in
  the acme-api repository."

### `mindflock wsl-drive [status | install | repair | remove]`

WSL only; on any other machine every action says so and does nothing. Under
WSL a Windows drive (`/mnt/c`) can stop answering after the distro has been
up a long time: every path returns an I/O error, and Claude Code refuses to
start ("Unable to read managed policy settings … EIO"). Remounting the drive
fixes it without touching running sessions.

* `status` (the default): whether the repair is installed and current, and
  whether each mounted Windows drive answers. An installed script older than
  the one this MindFlock comes with is said as "NOT READY", with both version
  numbers and the command to run.
* `install`: installs a root-owned script,
  `/usr/local/sbin/mindflock-drvfs-remount`, and one sudoers rule,
  `/etc/sudoers.d/mindflock-drvfs-remount`, that lets your user run that
  script without a password. It asks for your password once, so run it in
  a real terminal on that computer: with no terminal to type the password in
  (and no passwordless sudo) it changes nothing, prints where to run it and
  exits 1. From then on
  MindFlock remounts a broken drive by itself: before each agent launch and
  once a minute while the server runs. `mindflock doctor --fix` offers the
  same install (the **Windows drive repair** row). Run it again when an
  update brings a newer script: the install and `mindflock update` say so on
  a WSL machine, and so does a To-do in the app until it is done.
* `repair`: check now, and remount a drive that answers with an I/O error.
* `remove`: deletes both files (asks for your password).

The script takes one drive letter, does nothing when that drive answers,
and otherwise remounts that drive with the options it had. See
[session-engine.md](session-engine.md#an-agent-that-could-not-start).

### `mindflock uninstall [--purge] [--keep-worktrees] [--dry-run] [--yes]`

Reverses what MindFlock wrote **outside its own venv**. `uv tool uninstall
mindflock` removes the venv and the `~/.local/bin/mindflock` shim, but two
things survive it and cause real problems:

* **Session worktrees.** `~/.mindflock/worktrees/…` are live git worktrees
  *registered inside your repositories*. Deleting them with `rm -rf` leaves
  every affected repo with `git worktree list` entries pointing at paths that
  no longer exist. This command removes them through git (`worktree remove` →
  `branch -D` → `worktree prune`) so the repos stay consistent.
* **Activity hooks.** In-place sessions merge hook entries into your repo's
  `.claude/settings.local.json` / `.codex/hooks.json`. The hook body is
  self-contained inline `python3` with no dependency on the `mindflock`
  binary, so it keeps firing after the engine is gone — and re-creates
  `~/.mindflock-assistant/.activity-markers`, silently regrowing a directory
  you just deleted.

It also removes the `.mindflock_*` scratch files and the `.git/info/exclude`
lines that named them, and the per-session MindFlock-MCP run files
(`~/.mindflock/run/mcp-*.json`, reported as `MCP run files: N`). Those go even
without `--purge`, since they only describe sessions.

```bash
mindflock uninstall --dry-run   # print everything that would be removed, change nothing
mindflock uninstall             # worktrees, hooks, scratch files (keeps settings + history)
mindflock uninstall --purge     # …and delete ~/.mindflock and ~/.mindflock-assistant
```

What it deliberately will **not** do:

* delete any directory of yours — only MindFlock's own files inside one;
* touch a worktree outside `~/.mindflock/worktrees` (MindFlock didn't create
  it, so it's reported and left alone);
* remove hook entries you wrote — only ones carrying MindFlock's tag, even
  when they share a file;
* delete a branch that already existed before its session;
* run while a server is up (that would tear down worktrees under live
  sessions). `--dry-run` is still allowed then.

It also **leaves "Your computers"** first (best-effort, the way Settings →
Your computers → Leave does): the other computers get this computer's tombstone, so
they don't keep an offline row for it forever, and PR review and issue
handling move off it when it ran them. Members that are offline (or a
Tailscale that is down) miss it: the command names them and the fix —
`mindflock devices remove <this computer>` on one of them. With `--purge`
that is a `warning:` on stderr, since the group's key is deleted with
`~/.mindflock` and only another computer can take this one off its list
afterwards. `--dry-run` only says it would leave.

`--purge` is opt-in because `~/.mindflock` and `~/.mindflock-assistant` hold
your settings, session state and usage history — without it, a reinstall picks
up where you left off. The final step is *printed rather than run*, since this
process is executing out of the venv it deletes:

```bash
uv tool uninstall mindflock
```

### `mindflock accounts [ls|add|login|use|rm]`

Manage **auth profiles** — multiple Claude accounts, OpenRouter keys and other
identities sessions can run under, swappable without logging any CLI out (see
[docs/accounts.md](accounts.md)). Prefers a running server (so the app sees
changes immediately) and falls back to `~/.mindflock/settings.json` offline,
which is why it lives here rather than with the session commands.

```bash
mindflock accounts                     # list; '*' marks the default
mindflock accounts add work --label 'Work'          # a second Claude login
mindflock accounts login work          # runs the CLI's own OAuth flow, isolated
mindflock accounts add or --kind openrouter --key sk-or-… --model MODEL
mindflock accounts use work            # default for new sessions ('default' = none)
mindflock accounts rm or
```

`add` flags: `--kind account|api_key|openrouter` (default `account`),
`--agent CLI` (which CLI it authenticates; default claude), `--label`,
`--key`, `--model`, `--base-url`, `--config-dir`. Per-session selection is
`mindflock new --account ID`, the New dialog's Account select, or the pane
header's `@account` chip (which hot-swaps a live session).

### `mindflock settings get|set|list|reset`

Every setting, from a terminal. The id is the setting's key in
`settings.json` (`group.field`), the same thing a row's ⋯ › **Copy key** copies
in Settings; notification rules are `notifications.rule.<id>`. The CLI keeps no
list of its own: it reads the settings registry
(`backend/config/settings_schema.py`) through `GET /api/settings/schema`, the
same list that drives Settings search and **Changed from default**. Settings
that have no control in the app yet are reachable here too.

```bash
mindflock settings list                       # every setting, grouped by section (bare `settings` does the same)
mindflock settings list --changed             # only what differs from its default, like Changed from default
mindflock settings list --section appearance  # one section, by its id or its name ("New work")
mindflock settings get ui.accent              # the value MindFlock uses: the saved one, else the default
mindflock settings get ui.accent --json       # the whole entry: label, help, default, value, scope…
mindflock settings set ui.accent cardinal
mindflock settings set cleanup.after_days 30
mindflock settings set notifications.rule.pr_closed off
mindflock settings set github.token -         # asks for it without showing it (or reads a pipe)
mindflock settings reset cleanup.after_days   # back to the default
```

`list` prints each setting's id, value and label. A row also notes when it is
**changed** (with its default), when its scope differs from its section's (the
same words as the Settings chips: *This computer*, *All computers*, *This
browser*), when an environment variable overrides it, and when it has no
control in the app (*file only*). `--changed` starts with the count ("7
settings changed from default") and puts a scope on every row. `--json` prints
the entries as the API serves them.

How `set` reads a value: a switch takes `on`/`off` (also `true`/`false`,
`yes`/`no`, `1`/`0`); a number is checked against its limits; a choice must be
one of its options; a list takes a JSON array or comma-separated items; a table
takes JSON; `-` reads the value from the terminal without echoing it, or from a
pipe. After saving, the CLI reads the setting back and prints what MindFlock
now holds. If MindFlock keeps a value out (a setting with its own editor, such
as the accounts list), it says where to change it and exits 1.

Changes go through the running server when there is one, so the open app sees
them and the server's own checks apply (for example, the default agent must be
installed). With no server they are saved to `~/.mindflock/settings.json` by
the same code the server uses, and are used from the next start. An address
named with `--host`/`--port` that answers nothing is an error: it never falls
back to the files.

What it does not do:

- **Settings kept in a browser** (`browser.*`, such as the card button words)
  are listed, but each browser holds its own value; change them in Settings in
  that browser. For the same reason `list --changed` does not count them.
- **Secrets** (`github.token`, `general.auth_token`, the ntfy token, voice API
  keys) are never printed: they read `•••set` or nothing. `reset` refuses them,
  because the server keeps a saved secret when it is cleared; `set ID -` saves
  a new one.

### `mindflock mcp [--scope readonly|children|all] [--host H] [--port P] [--print-config]`

Runs the **MindFlock MCP server** in the foreground, speaking the Model
Context Protocol on stdin/stdout. That lets an agent CLI list, read, message,
spawn and steer MindFlock sessions (see [mcp.md](mcp.md)). It is meant to be
started *by* an MCP client, not typed at a prompt. It writes nothing but
protocol to stdout (logs go to stderr; `MINDFLOCK_MCP_LOG=DEBUG` for more),
and exits when stdin closes. MindFlock already attaches it to the Claude Code
and Codex sessions it launches, so you need this only for your own clients.

- `--scope` is how far the server may steer other sessions: `readonly`,
  `children` (the default: only sessions it, or its session, spawned and their
  descendants) or `all`. The default is `$MINDFLOCK_MCP_SCOPE`, else
  `children`.
- `--host` / `--port` pick the server, found as for the session commands
  below.
- `--print-config` prints the registration snippets for this install and
  exits:
  - a `claude mcp add mindflock --scope user -- <python> -P -m backend.mcp`
    line;
  - the same entry as `.mcp.json` / `--mcp-config` JSON;
  - a Codex `[mcp_servers.mindflock]` table with `tool_timeout_sec = 1620` and
    `startup_timeout_sec = 30`, sized for the tools' 1500 s waits.

  `--scope`, `--host` and `--port` given alongside are baked into the
  snippets' `env`.

```bash
mindflock mcp --print-config                 # paste the line for your client
mindflock mcp --print-config --scope all     # an external client allowed to manage every session
```

### `mindflock agent [--list | TOOL [--help] [--json JSON] [--ARG VALUE ...]]`

Runs **one MindFlock MCP tool** from a shell: the same 54 tools the MCP
server serves (`spawn_session`, `send_message`, `wait_for_session`,
`report_result`, `add_todo`, …), as the session the shell runs in. It is how
an agent on a CLI without MCP (aider, opencode, cline, …) coordinates, and it
works for scripts and people too. The tool list, argument schemas, identity
and scope rules are the MCP server's own; see
[mcp.md → From a shell](mcp.md#from-a-shell-mindflock-agent).

- `mindflock agent --list` lists the tools, one line each plus their
  arguments (`*` = required); `--list --format json` prints the MCP tool
  definitions.
- `mindflock agent TOOL --help` prints the tool's description and flags.
- Flags are generated from the tool's input schema: `timeout_s` is
  `--timeout-s`; a list repeats its flag or takes one JSON list; a boolean is
  `--x` / `--no-x`; `--json '{…}'` (or `--json -` for stdin) gives every
  argument at once and flags override its keys.
- stdout is the tool's JSON result, exit 0. A failure is JSON on stderr
  (`{error, kind, …}`), exit 2 for bad arguments or an unknown tool, 1 for a
  refusal or tool error, 130 when interrupted.
- Before the tool name: `--host` / `--port` (default: `$MINDFLOCK_HOST` /
  `$MINDFLOCK_PORT`; inside a session, the server that launched it
  (`$MINDFLOCK_AGENT_SERVER_PORT`, else the tmux server's environment); else
  `127.0.0.1:8765`) and `--scope readonly|children|all` (default:
  `$MINDFLOCK_MCP_SCOPE`, else the agent MCP scope in Settings, else
  `children`).

```bash
mindflock agent whoami
mindflock agent send_message --to parent --text "API half done"
mindflock agent wait_for_session --titles orch-w1 --titles orch-w2 --timeout-s 600
mindflock agent report_result --status done --summary "…" --claims '[{"text": "…", "evidence": "…"}]'
```

### `mindflock guide [worker|orchestrator|all] [--list]`

Prints the agent playbook: the MCP server's own instructions with each tool
spelled as `mindflock agent <tool>`, plus a short header on the flags.
`worker` is how to be a worker (report back, fences, messages) and ends with
a `report_result` example; `orchestrator` is spawning, waiting, merging,
routes and team runs; `all` (the default) is everything. Needs no server.

### `mindflock slot [--pool NAME] [--max N] [--timeout SECS] [--no-wait-memory] -- CMD [ARGS...]`

A machine-wide gate for heavy commands (`backend/slot.py`; also
`--on-timeout run|skip|fail` and `--dedupe-key KEY`, below). The OOM that takes
a flock down is rarely agents *starting* — the [memory guard](session-engine.md#memory-guard)
holds those — but work inside running sessions: a repo whose pre-commit hook
runs two `pytest -n auto` suites, a documentarian that starts two more agent
CLIs and a code-graph index costs ~8 GB per commit, and four agents committing
at once is 32 GB. `mindflock slot -- CMD` runs CMD once it holds one of N
slots for the pool, so those jobs take turns.

- **N**: `--max`, else `$MINDFLOCK_HEAVY_SLOTS`, else `general.heavy_slots` in
  settings.json, else **1 below ~32 GB of RAM, 2 above** (one such commit plus
  a dozen resident agent CLIs fits a 24 GB box; two do not).
- **Pools**: `--pool` (default `heavy`) names an independent semaphore — e.g.
  `--pool gpu --max 1` for jobs that contend for something else.
- **Memory**: after taking the slot it also holds while memory reads `low` or
  `critical` (`backend.memory_pressure`), at most `--memory-timeout` seconds
  (default 600); then `--on-timeout` decides. CMD never starts while memory
  reads `critical`, whatever the policy. `--no-wait-memory` skips this.
- **`--timeout SECS`**: stop waiting for a slot after SECS (default 0: wait
  for one); then `--on-timeout` decides.
- **It fails closed — `--on-timeout`** says what a run-out slot wait or
  memory hold does. `skip`: CMD does not run, one line on stderr, exit 0 (the
  default for the `gitnexus` pool, so a skipped re-index never fails the
  commit it hangs off). `fail`: CMD does not run, one line, exit **75**
  (`EX_TEMPFAIL`; the default for every other pool). `run`: the old
  run-anyway, still never into `critical` memory (it keeps holding until
  that clears). Until 0.23 every timeout ran CMD anyway; on 2026-12-21 four
  post-commit re-indexes that had queued together each gave up at the same
  30-minute mark and all four started at once into a machine already deep in
  reclaim.
- **Duplicates coalesce — `--dedupe-key KEY`**: when a job with the same key
  is running or queued ahead in the pool, this one prints `already
  running`/`already queued` (naming it) and exits 0 at once instead of
  queueing a second copy. Default: for the `gitnexus` pool, the index the
  analyze writes — its `--name`, else the folder it analyzes — so three
  worktrees re-indexing the same `--name` queue one job; no key (no
  coalescing) elsewhere. `--dedupe-key ''` turns it off. The key shows in
  `--status` and `GET /api/system/slots`.
- **While waiting** it prints ONE line to stderr, naming the holder: `mindflock
  slot: waiting for a heavy-job slot (held by session "fix-auth", pid 4242: env
  TESTMON_DATAFILE=… uv run … since 14:02:11) — it runs when one frees;
  MINDFLOCK_SLOT=0 skips the gate`. pre-commit captures hook output, so there
  the line shows when the hook finishes; `GET /api/system/slots` and
  `mindflock slot --status` show the queue live.
- **Passthrough**: stdin/stdout/stderr are CMD's own; its exit code comes back
  exactly (a signal death is re-raised as the same signal; 127 when CMD isn't
  found). SIGTERM and SIGHUP are forwarded to CMD, and SIGINT too unless the
  terminal already delivered it (Ctrl-C reaches the whole foreground group —
  forwarding it again would interrupt CMD twice). A CMD still alive 30 s after
  a forwarded SIGTERM/SIGHUP gets SIGKILL (`timeout -k`, built in: a process
  stalled in memory reclaim ignores SIGTERM; `MINDFLOCK_SLOT_KILL_GRACE`
  changes the 30). It then exits 137. A signal is forwarded within 50 ms however it
  lands: the wrapper never sits in a blocking wait, where a signal arriving just
  before it would wait for CMD to end on its own, with the slot held.
- **No server needed**, and cheap when nobody else holds the slot (~50 ms,
  Python startup included). It is a counting semaphore over flock'd files in
  `~/.mindflock/run/slots/<pool>/` (`$MINDFLOCK_RUN_DIR` overrides the run
  dir): the kernel drops a flock when its holder dies, however it dies, so a
  crashed or SIGKILLed holder never leaks a slot. Waiters queue first come,
  first served. The wrapper process holds the slot while CMD runs as its
  child, so a daemon CMD leaves behind does not keep it.
- **Nesting**: CMD runs with `MINDFLOCK_SLOT_HELD=<pool>`; a `mindflock slot`
  inside it for the same pool runs straight through instead of waiting on its
  own parent.
- **`MINDFLOCK_SLOT=0`** bypasses the gate (CMD is exec'd directly).
- **`--status`** prints the holders and waiters and exits.

**Opting a repo in.** MindFlock never edits a repo's hooks; prefix the heavy
ones yourself. pre-commit shlex-splits `entry` and appends filenames, and a
bare `mindflock` entry fails the hook on a machine without it (or with a
MindFlock older than `slot`), so go through a probe that falls back to the
plain command:

```yaml
-   id: run_tests
    name: Run Tests
    entry: >-
        bash -c 'if mindflock slot --status >/dev/null 2>&1; then exec mindflock slot -- "$@"; else exec "$@"; fi' mindflock-slot
        env TESTMON_DATAFILE=.testmondata uv run --group test pytest tests --testmon -n auto -q
    language: system
    pass_filenames: false
```

`mindflock-slot` is the script's `$0`; everything after it — the command and
any filenames pre-commit appends — is `"$@"`, passed through verbatim (checked
against pre-commit 4.7 with spaces in arguments and filenames). The same
prefix works in a Makefile or a script. MindFlock does not set
`PYTEST_XDIST_AUTO_NUM_WORKERS` (or any other per-tool knob) in sessions: an
agent pane's shell sources your own rc files after the session env. What an
agent TYPES is gated instead, where the CLI allows it: the
[heavy-job gate](session-engine.md#heavy-job-gate) runs a Claude Code
agent's `pytest` / `tsc` / `vitest` / `npm ci` / `npm run build` through
`mindflock slot --pool heavy` and caps its `pytest -n`, in a mode that asks
nobody (`bypassPermissions`): heavy commands take turns only in sessions
that don't ask for permission. In a session that asks they run as written,
and `mindflock slot --status` says per day and mode how many did, and how
many of those ran while another heavy job held a slot.

## Session commands

All of them find the server the same way:

1. explicit `--host` / `--port` flags,
2. `MINDFLOCK_HOST` / `MINDFLOCK_PORT` environment variables,
3. probe the default `127.0.0.1:8765`,
4. nothing named and nothing on 8765: every port a MindFlock server process on
   this machine listens on (found by command line — `python -m
   backend.web.run`, `mindflock serve` — the server of this install first), so
   the only server running with `--port 9000` is found without `--port`.
   `MINDFLOCK_DISCOVER_SCAN=0` turns this step off. A named address
   (steps 1-2) is never second-guessed: dead there means not found.

The candidate must answer `GET /api/config` within ~1s with the MindFlock
config shape, so another service on the port isn't mistaken for a server. When
nothing is found the command prints
`no MindFlock server found — start one with `mindflock serve`` and exits 1.

**Auth.** Every HTTP request carries `Authorization: Bearer <token>` when a
token resolves: `MINDFLOCK_AUTH_TOKEN`, else `general.auth_token` from the
settings file (`MINDFLOCK_SETTINGS_FILE` honored). The token is read-only;
the CLI never mints or writes one. A 401 makes it re-read the token once (it
may have been rotated) and retry. That is what lets the session commands work
against a server with the access-token gate on. `mindflock events` (a
websocket) does not send it yet. The settings-file token goes only to a
loopback address: with `--host`/`MINDFLOCK_HOST` naming another machine, set
`MINDFLOCK_AUTH_TOKEN` to that server's token. Discovery probes without a
token and sends it only once MindFlock's own gate has answered, so another
program on the port never receives it.

A server that is up but refuses the token is reported as exactly that, not as
"no server found": the command prints `error: MindFlock server at http://…
rejected the auth token — set MINDFLOCK_AUTH_TOKEN …` and exits 1.
`mindflock accounts` stops there too rather than editing the settings file
behind the server's back (and when `settings.json` exists but won't parse it
prints `error: settings.json couldn't be read — fix or delete it` and exits 1
instead of saving defaults over it), and `mindflock uninstall` counts such a server as
running.

### `mindflock new [REPO_PATH]`

Create a session (`POST /api/instances`). `REPO_PATH` defaults to the current
directory; the title defaults to the repo basename with a `-2`/`-3`… suffix on
collision.

```bash
mindflock new                          # session on the CWD repo
mindflock new ~/code/webapp -p "fix the failing tests"
mindflock new -t hotfix --program codex
mindflock new --provision --strategy clone   # run repo setup / warm caches
mindflock new --in-place -t fix ~/code/fix   # work in that folder itself
mindflock new --init ~/code/notes            # not a git project yet: make it one first
```

**A folder that is not a git project asks first**, like the app's New: the
agent would change its files directly, so `new` stops with the two answers,
`--init` (make it a project: `git init` and a first commit of its files, then
the agent works on its own branch) or `--in-place` (work in it directly). The
home folder, or one above it, is never made a project: `new` there says to
`cd` into the project's own folder (`--in-place` still starts it there, said
out loud). A `REPO_PATH` that doesn't exist and reads like a task ("fix the
typo") says to put the task after `-p`. These checks run only against a server
on this computer; a remote server judges its own folders. `--from` asks the
same, and passes `--in-place` / `--init` on to every line.

| Flag | Meaning |
|---|---|
| `-p / --prompt` | seed prompt typed into the agent on start |
| `-t / --title` | session name (default: repo basename + suffix) |
| `--provision` | provisioned mode (repo setup commands, warm test caches) |
| `--strategy worktree\|clone` | workspace strategy for `--provision` |
| `--in-place` | work directly in `REPO_PATH`, on the branch it has out: no new worktree or branch (the app's *This folder directly*). A later Delete keeps that folder |
| `--init` | `REPO_PATH` is not a git project yet: make it one first (`git init` and a first commit of its files), so the agent works on its own branch. Never the home folder or one above it |
| `--program` | agent program (default: the server's default provider) |
| `--account` | auth profile the session runs under (`mindflock accounts`; `default` = the CLI's own login) |
| `--start-anyway` | start it even while memory is low (see below) |
| `--from FILE` | one session per line of `FILE` (`-` = stdin), see below |

The server creates the workspace in the background; `new` polls for up to ~15s,
past the moment its agent is still starting, and reports a start failure,
"still provisioning", or what `mindflock ls` says of it: `started — working`
(or `idle`), or, when it needs you, its `STATE` and `NEEDS` words and the one
thing to do next. A session whose agent isn't signed in is never "ready":

```
stopped — Waits for sign-in
  next:    sign in: mindflock attach my-app
```

(a question: `answer it: mindflock answer NAME`; a closed agent: `see why:
mindflock logs NAME`).

**`--from FILE`** starts one session per line: each line is that session's
prompt (blank lines and lines starting with `#` are skipped), all in
`REPO_PATH`. A session's name is the line's first four words
(`add-a-csv-export`), or `-t NAME`, with `-2`, `-3`… when it is taken. It
prints `started <name>` per session, then `3 of 3 sessions started`, and
exits 1 when any was refused (a memory confirm stops the rest). `-p` does not
go with `--from`.

```bash
mindflock new ~/code/webapp --from tonight.txt
```

**Memory confirm.** While the machine's memory reads low or critical, the
server asks before a person's start, exactly as the app's *Start anyway*
dialog does ([launch gate](session-engine.md#launch-gate)). `new`, `resume`,
`wake` and `attach` (when it has to wake a sleeper) then print the server's
sentence and the flag, and exit 1 without starting anything:

```
error: Memory is low: 3.0 GB free. Starting another agent may freeze the machine. Run it again with --start-anyway to start it regardless.
```

Pass `--start-anyway` to any of the four to start it regardless (it sends
`start_anyway: true`).

### `mindflock ls`

List sessions as a fixed-width table — `NAME  STATE  SINCE  NEEDS` — in the
sidebar's order (the server's order: a drag order kept in one browser is not
seen here), then the one count of what needs you and its groups, as the
sidebar and Needs you say it:

```
NAME        STATE    SINCE   NEEDS
csv-export  review   12 min  Ready to review
add-redis   asks     3 min   Allow uv add redis?
api-auth    working  40 s
old-server  closed

3 need you: 1 waiting · 1 stopped · 1 to check
```

`mindflock status` prints that last line alone, for a shell prompt
(`--json`: `{count, counts, groups}`). The number is the server's
(`GET /api/decisions` `count`), the same one every badge, the bell, the list
and the phone show.

`STATE` is the session's state in the one table of words
(`frontend/src/words/words.json`, [vocabulary.md](vocabulary.md#states-what-a-session-is-doing)):
`working`, `asks`, `paused`, `review`, `failed`, `closed`, `waits`, `idle`,
`asleep`, `landed` or `moving` — the same state the sidebar's status icon
shows for that session (`backend/words.py` reads the row as the sidebar does),
and never `running`. `waits` covers a start in the launch gate's queue, a
usage limit and a start under way. One word differs from the icon: a session
whose agent isn't signed in here shows the Waits icon, but `ls` says
`stopped` — it can't go on until you sign in, and its card is counted as
stopped on the count line under the table, so the column and that line say
one word. And a session whose work is merged but not done yet (waiting for
its deploy or its live check) shows the Waits icon with that line, while `ls`
says `merged`. `SINCE` is how long it has been in that
state; `NEEDS` is the card's short line while it waits on you. The count line
comes from `GET /api/decisions` (an older server without it: from the rows).
`--json` prints the `/api/instances` rows, each with its `state` (the CLI
word). Under the table, one line per session another of your computers started
here says where it came from —
`  tw-install: from tripwire-send on EthanLaptop2026 · closes in 9 min`
(see [devices.md](devices.md#sessions-another-computer-started-here)).

### The plain verbs: `logs`, `diff`, `wait`, `answer`

Read a session, wait for it and answer it from a terminal (SPEC §17.3,
`backend/cli_plain.py`). Each takes one or several names (an unambiguous
prefix is fine, except for `answer`) or `--state STATE` — a state of the one
table of words (`asks`, `working`, `idle`, `asleep`, `review`, …): every
session in it. Names and `--state` don't mix. `--json` prints the table's
words: `state` is the CLI word, `state_id` its id.

**Exit codes**, the same for all four (and for `msg --`/`new --from` where
they apply), so a script can tell what happened:

| Code | Means |
|---|---|
| 0 | done |
| 1 | the server refused or failed (its reason is printed on stderr), or no server was found |
| 2 | usage: a bad flag, an unknown or ambiguous name |
| 3 | nothing to answer: no card waits on that session, or the card has no such answer (no Yes, no choice N, `--far` on a card whose chip can't change) |
| 4 | the question changed since it was shown: nothing was answered |
| 5 | not confirmed: you said no, or the Yes sends work off this computer and there was no terminal to ask in and no `--yes` |
| 124 | `wait --timeout` ran out |
| 130 | stopped with Ctrl+C |

#### `mindflock logs NAME... [-n LINES] [--follow] [--since 10m]`

Prints the session's terminal as text — the reader view, the same text as
the pane's history overlay and *Copy all* (`GET
/api/instances/{title}/history?pane=agent`: the agent's own transcript when it
keeps one, else the terminal's scrollback), with every escape sequence and
control code taken out. The last 100 lines by default; `-n 0` prints all.
Several names print one after another under `==> name <==`.

- `--follow` (`-f`) keeps printing new lines until Ctrl+C; with several names
  each line starts with `name | `.
- `--since 10m` prints only what was said in the last ten minutes (`30s`,
  `2h`, `1d`), from the transcript's timed entries (`GET
  /api/instances/{title}/conversation`): your messages as `> …`, its replies,
  and its commands as `[Bash] uv run pytest`. An agent whose transcript
  MindFlock cannot read has no times: `logs` says so on stderr and prints the
  last lines instead.

#### `mindflock diff NAME... [--stat] [FILE...]`

The session's changes against its base branch (`GET
/api/instances/{title}/diff?base=fork`: committed and not, new files
included — the same diff as the pane's Diff tab), as a unified diff. After
the first name, a word that is exactly another session's name is one more
session; every other word is a file to keep: a path, a folder (`docs/`) or a
pattern (`'*.py'`). With `--state`, every word is a file.

`--stat` prints the file list with the two facts (`GET
/api/instances/{title}/diff/facts`):

```
src/export.py  +40 -2    also changed by billing-export · 3 files import it
docs/csv.md    +9 -0
2 files changed, +49 -2
```

#### `mindflock wait NAME... [--for asks|review|idle|landed|any] [--timeout 30m]`

Waits until each named session needs you (the default: it shows a card in
Needs you, or its row waits on you) or reaches the state `--for` names, and
prints one line per session as it does:

```
csv-export  review   "You can now download invoices as a CSV file"
```

The quoted words are the card's headline (else the row's short line). A
session already there is printed at once; `wait` returns when every named
session has been printed. It reads the server once a second, so it returns
within about a second of the change. `--for any` is wherever it next stops:
it needs you, it is idle, or it landed. A session closed while you wait is
reported on stderr and makes the exit 1. `--timeout` gives up with exit 124
and names the ones still pending. `--json` prints one object per line with
`session`, `state`, `state_id`, `needs_you`, `headline`, `kind` and `card`
(the card's id, for `answer --card`).

```bash
mindflock wait csv-export --for review && mindflock diff csv-export --stat
```

#### `mindflock answer NAME... yes|no [--note TEXT] [--pick N] [--far HOW_FAR] [--card ID] [--yes]` · `mindflock answer [NAME] --undo`

Answers the card the session shows in Needs you, exactly as its button does:
it reads the card (`GET /api/decisions?session=NAME`), prints the question,
and sends the card's op to `POST /api/decisions/{id}/{op}` — the same route,
with the same rules, as the app and the phone. Then it prints the button's
words with the card's effect line, and what really came of it when the
server says (`On its way: commit, push, open PR`).

```
$ mindflock answer csv-export yes
csv-export: You can now download invoices as a CSV file
This pushes feat/csv-export and opens a PR into main. Go on? [y/N] y
  Looks great: commit, push, open PR — Commits, pushes and opens a PR into main
  On its way: commit, push, open PR
```

- **The question you saw is the question answered.** A card's id names what it
  asks; if it changed (or was answered elsewhere) before the answer got
  there, the server refuses it and nothing is answered (exit 4).
  `--card ID` pins the answer to a card read earlier (`wait --json` prints
  its id): another card on that session is refused the same way.
- **Only the questions you name.** `answer` takes whole names — a prefix is
  refused with the name it matches — and never `--state`.
- **A No that sends work back needs `--note`.** Without one the server
  refuses it with its reason (`Say why: csv-export reads your note and fixes
  it`), printed on stderr, exit 1. With `--note` the agent gets your words.
- **A Yes that sends work off this computer asks first** — a push, a PR, a
  merge, or a Yes after its own check failed: "This pushes feat/csv-export
  and opens a PR into main. Go on? [y/N]". `--yes` (`-y`) skips the
  question; without a terminal to ask in, it is not sent unless `--yes`
  (exit 5).
- `--pick N` answers a card that asks you to choose (its rows are listed
  when you answer it yes or no), or starts a plan another way, by the
  agent's own number for that choice.
- **`answer NAME` with no answer shows the card** and sends nothing: its
  headline, the plan of a plan card (or the line saying MindFlock could not
  read it), and each answer it takes as the command that sends it, with
  what that sends:

```
$ mindflock answer rate-limit-plan
rate-limit-plan: Wants to start on this plan: Per-key rate limiter

  | # Per-key rate limiter
  | 1. Add a token bucket
  | 2. Test it

Answers:
  yes             Start, and ask before each edit — It starts on this plan and asks you before it changes each file. Answers “3. Yes, manually approve edits”
  no --note TEXT  Keep planning… — It keeps planning and reads your note. Answers “4. No, keep planning”, then your note
  --pick 1        Start fresh, and edit without asking — … Answers “1. Yes, clear context and auto-accept edits”
  --pick 2        Start, and edit without asking — … Answers “2. Yes, auto-accept edits”
```
- `--far review|commit|push|pr|merge` says yes and carries the review's work
  that far (`review`: mark it reviewed, nothing ships). It is the card's
  "After Yes" chip (was "Yes also does", before that "Yes goes as far as"): it changes how far for this card only
  (`POST /api/carry/cards/{id}`), prints the card's new line, asks as above
  when the work would leave this computer, then presses the one button. The
  project's rule and other cards stay as they were. A card whose chip can't
  change (its session is closed, or it is the rest of a run that stopped
  half way) is refused (exit 3).
- A review's Yes is sent with the `far` and the words `answer` printed. If
  how far it goes changed in between (someone changed the project's rule or
  the card's chip), the server does nothing and says what it would do now
  (exit 4); answer again if that is right.
- `--undo` takes back your last answer (to `NAME`, when named), while that is
  still possible: as in the app, only a review's Yes that shipped nothing
  can be (`POST /api/todo/review/{id}/verdict` `reopen`, then the answer is
  marked undone in Your answers). Anything else was sent already and is
  refused with what it was (exit 1).

### `mindflock attach TITLE [--start-anyway]`

Replace the current process with `tmux attach-session -t <session>` for the
session's tmux (the `tmux_name` field of `/api/instances`, i.e.
`mindflock_<title>`), landing you in the agent's live terminal. `TITLE` may be
any unambiguous prefix; ambiguous prefixes list the candidates. Detach with the
normal tmux `Ctrl-b d`.

A sleeping session is woken first (`POST /api/instances/{title}/wake`), so
there is an agent to land in, back in its conversation. While memory is low
that wake asks first (the memory confirm under `new`); `--start-anyway` wakes
it regardless.

`attach` requires a real terminal: when stdout isn't a TTY (a pipe, a script,
CI) it exits 1 with ``attach needs a real terminal (running in a script? use
`mindflock ls --json`)`` instead of letting tmux fail cryptically.

### `mindflock close TITLE... [--yes]` / `mindflock delete TITLE... [--yes] [--delete-branch]`

**Close** keeps your work: `close` calls `POST /api/instances/{title}/close`,
which stops the agent and moves the session to **Recently closed** (under the
session list in the web UI). The worktree and its branch stay on disk, so the
session can be reopened later as a fresh agent on the same files. It asks
`Close session '<title>'? The agent stops; the worktree and branch are kept
(Recently closed). [y/N]` once for all the titles unless `--yes`/`-y` is passed
(for scripts), and prints `closed session <title> (worktree and branch kept;
see Recently closed)`.

**Delete** ends the session and puts its folder in Left over: `delete` calls
`POST /api/instances/{title}/cleanup`, which moves the worktree whole to Left
over, uncommitted work and all. Its row stays in Recently closed, and Reopen
(`mindflock reopen TITLE`) brings it all back, agent included; Put back in
Left over (`mindflock leftovers put-back`) returns only the folder; Move to
Trash there (`mindflock leftovers trash`) sends it to your Trash, the only
step that leaves MindFlock. The branch goes too, unless it has commits that are not
merged or pushed: such a branch stays (the server keeps it whoever asks),
unless `--delete-branch` is passed (`{"delete_branch": true}`). On a terminal
it asks the app's Delete question: `Delete session '<title>'? This stops the
agent and ends the session; its folder moves to Left over,
uncommitted work and all (Reopen brings it all back). Its branch “<branch>”
goes too; its commits stay in the repository, and Put back brings the branch
back. [y/N]`. What it says of the branch comes from `GET /api/delete-check`,
as in the app: a branch with commits that are not merged or pushed *has N
commits that are not merged or pushed, so it stays unless you pass
--delete-branch*; a server that can't say gives *goes too, unless it has
commits that are not merged or pushed*. A session working in place is asked
*its folder and branch stay as they are*. `--yes` skips the question, and it
prints `deleted session <title>: its folder is in Left over (`mindflock
leftovers`)` once Left over lists the folder (it moves a moment after the
session ends; after 10 seconds without it the line says *is moving to Left
over*). An in-place session keeps its folder, and the line says only
`deleted session <title>`. When stdin is **not** a
terminal (a pipe, a script, CI) and `--yes` is absent it refuses with exit 1
and says so, instead of guessing. If the server answers 409 because another
session still uses the same folder (a copy session, say), the refusal names
those sessions on stderr and the command exits 1; other titles on the same
command line are still deleted.

`mindflock rm TITLE...` is an alias of `close`, and `mindflock rm --wipe
TITLE...` an alias of `delete`; both keep working for existing scripts.

Each `TITLE` may be any unambiguous prefix, exactly like `attach`; every title
is resolved before anything is closed, so a typo closes nothing. An unknown title
prints ``no session named '<title>' (run `mindflock ls`)`` and exits 1;
an ambiguous prefix lists the candidates.

### `mindflock pause TITLE...` / `mindflock resume TITLE...`

**Pause** is not Close: `pause` calls `POST /api/instances/{title}/pause`,
which stops the agent and leaves the worktree and branch exactly as they are,
and the session **stays in the sidebar** (it does not move to Recently
closed). `resume` gets a session's agent going again, whatever stopped it. It
reads the session's row and posts the route for its state:

| The session is | `resume` posts | and prints |
|---|---|---|
| paused | `POST /api/instances/{title}/resume` (restarts the agent in place in the same worktree) | `resumed session <title>` |
| held offline | `POST /api/instances/{title}/revive` (the Start button: releases the hold, then launches the agent, resuming its conversation) | `started session <title> (it was held offline)` |
| offline (its agent crashed, quit or could not start) | `POST /api/instances/{title}/revive` | `started session <title>` |
| asleep | `POST /api/instances/{title}/wake` | `woke <title>` |
| running | nothing | `<title> is already running` |

It uses the same server discovery and access token as every other command.
`pause` prints `paused session <title>`; a title the server refuses (a peer
shared session can't be paused, a workspace that is gone can't be started) is
reported on stderr, the rest still run, and the command exits 1. Titles resolve like `close` (unambiguous prefixes, all before
anything runs). While memory is low `resume` is refused with the memory
confirm (under `new`); `resume --start-anyway` starts them regardless.

### `mindflock sleep TITLE...` / `mindflock wake TITLE...`

**Sleep** frees an idle agent's memory now: `sleep` calls `POST
/api/instances/{title}/sleep`, which stops the agent CLI and its MCP servers
and keeps the session, worktree and conversation — the row reads
**Asleep** ([session-engine.md](session-engine.md#sleeping-agents)). It is
refused (stderr, exit 1, the other titles still run) while the agent is
mid-turn or on a dialog, runs a background job, has something queued or a
message waiting, belongs to a busy team run or family, can't resume, or has a
terminal attached. It prints `<title> is asleep (freed ~780 MB)`. Idle agents
also fall asleep on their own after `general.sleep_idle_minutes`. `wake` calls
`POST /api/instances/{title}/wake`, relaunching the agent into the same
conversation, and prints `woke <title>` (or `<title> was not asleep`; for a
session whose agent closed or is held closed it adds that `mindflock resume
<title>` starts it).
Sending it anything wakes it too (opening it in the web or on the phone to
read does not) — and `attach` wakes a sleeper before landing in its tmux. `ls` shows a sleeper's
STATE as `asleep`. Titles resolve like `close`. While memory is low `wake`
is refused with the memory confirm (under `new`); `wake --start-anyway` wakes
them regardless.

### `mindflock rename OLD NEW`

Renames a session (`POST /api/instances/{title}/rename`). The new name is the
session's title from then on — in the sidebar, tmux, its MCP identity,
messages and every command — and a running agent keeps working. The worktree
folder and branch keep their names. Prints `renamed OLD -> NEW`; a name
another session has, or one a title cannot be, is an error (exit 1). `OLD`
resolves like `close`.

### `mindflock send TITLE COMPUTER [--note TEXT] [--via auto|git|bundle] [--path PATH]…`

Sends a session to another of your computers
(`POST /api/instances/{title}/send-to-device`, the MCP's `send_session`):
pushes its branch (never a force), starts a session on `COMPUTER` on that same
branch in its checkout of the repository, and gives it a brief as its first
prompt — what the session was for, its commits and changed files, its last
reply, and `--note`. When `COMPUTER` has no checkout of the repository (or
cannot reach its remote, or there is none) the branch goes instead as a
standalone git bundle unpacked into a new repository in that computer's inbox,
and the session starts there; `--via git` refuses instead, `--via bundle`
always bundles, and `--path tripwire` (repeatable) sends only that folder as
a bundle. Only git and the brief travel: no logins, no chat history, no
secrets. Prints `sent TITLE -> COMPUTER::TITLE (branch B, via git|bundle)`,
then the one-line `how`, and any caveat on stderr. Uncommitted changes, a
computer that is asleep or not one of yours, or a refused push is an error
with the next step (exit 1); nothing is pushed for a refusal found before
the push. `COMPUTER` is a name `mindflock devices` lists — its host name
(`ML-Rig-2023`) or its key (`ml-rig-2023-1`), case, punctuation and
spaces-vs-hyphens ignored; `TITLE` resolves like `close`. See
[devices.md](devices.md#send-a-session-to-another-computer).

### `mindflock hub ls|add|get|cp|rm|pin`

Shared files from a terminal (`/api/hub`; [web-ui.md](web-ui.md#shared-files)):
files, pictures and snippets every session on this computer can use. The
command keeps its first name, `hub` (scripts call it). `REF` is an item's code, `file:k7m2` (the first `hub:k7m2`, or just
`k7m2`).

* `mindflock hub ls [--json]` — the items, newest first: reference, kind,
  size, name, who added it, when, pinned; then how full Shared files is.
* `mindflock hub add FILE… [--note N] [--name NAME] [--pin] [--secret-ok]` —
  add files; `--text "…"` adds a snippet and `-` reads one from stdin. Prints
  each reference. A file that looks like a secret (`.env`, a key) is refused
  unless `--secret-ok` — every session can read Shared files.
* `mindflock hub get REF [--text]` — the item's path (or its text).
* `mindflock hub cp REF [DEST] [--to TITLE] [--replace]` — copy it here
  (default `./<name>`), or with `--to` save a copy in that session's folder
  (`POST /api/hub/items/{id}/copy-to`; DEST relative to it, default
  `hub/<name>`; never a file agents follow or that runs by itself). Never
  over an existing file without `--replace`.
* `mindflock hub rm REF…` — remove (Undo in the app for 10 minutes).
* `mindflock hub pin REF [--off]` — keep it past the expiry (or stop).

### `mindflock allow-pr [OWNER/REPO#NUMBER] [--author]`

0.24.1's command, kept so typing it does no harm; `mindflock --help` no longer
lists it. It allows and saves nothing:
MindFlock opens someone else's pull request by itself and holds its code until
you say yes on its card in Needs you. It says so and exits 0.

### `mindflock send-files COMPUTER PATH… [--from TITLE] [--note TEXT] [--to-session NAME] [--include-secrets] [--include-ignored]`

Sends files or folders from a session's worktree to another of your computers
(`POST /api/instances/{title}/send-files`, the MCP's `send_files`). The
session is `--from TITLE`, else the one whose folder holds the current
directory. Absolute `PATH`s are used as they are. Without `--from`, a
relative `PATH` is read from the current directory; with `--from`, from the
current directory when that is inside the session's folder, else from the
session's folder (the command says which) — every path must be inside that
worktree. They land in a new folder in `COMPUTER`'s inbox,
`<mindflock home>/inbox/<this computer>/<id>/`, SHA-256 checked, never run,
executable bits removed. Git-ignored files (in a folder, a folder git
ignores as a whole, and a named ignored file alike), symlinks, `.git`,
agent config/logins and secrets (`.env`, keys, credentials) are left out
and listed; `--include-secrets` sends secrets only when
`transfers.allow_secrets` is on. `--include-ignored` sends ONE named file
that git ignores — a built installer in a build-output folder — still only
from inside the worktree, still never a secret, within the same size
limits. It asks you to confirm at a terminal ("send … although git ignores
it? [y/N]") and refuses without one, so a shell an agent runs can't use it;
the MCP has no such argument.
`--to-session NAME` tells that session on `COMPUTER` what arrived; `--note`
without it starts a session there in that folder with the note as its task.
Prints `sent N files from TITLE -> COMPUTER:<folder>`, each file's SHA-256
(first 16 hex), the whole transfer's SHA-256, then what was left out, sent
although ignored, uncommitted or stripped (stderr). A refusal is an error
with the next step (exit 1); a `--from` session that was just closed says
"TITLE was closed 3 min ago — reopen it: mindflock reopen TITLE" (`send`
does the same). See [devices.md](devices.md#send-files-to-another-computer).

### `mindflock reopen [TITLE]`

Reopens the most recently closed session called `TITLE` from Recently
closed (`POST /api/recently-closed/{id}/reopen`): its folder and branch,
back from Left over when it was put away or the session deleted, its agent
resumed. Exact title only. Prints `reopened TITLE`; a
title that is not in Recently closed is an error (exit 1). With no `TITLE`
it lists what can be reopened (the rows of `mindflock recent` whose folder
Reopen can bring back), with when each closed and where its folder is, and
ends `Reopen one: mindflock reopen TITLE`.

### `mindflock recent [--json]`

Recently closed, as the app's dialog and the phone's sheet list it (`GET
/api/recent`, its closed rows; `GET /api/leftovers` for the folders in Left
over): each closed session, newest first, with when it closed and where its
folder is now:

```
Recently closed: 3 sessions.

  docs-refresh    closed 2 min ago   in Left over
  release-notes   closed 1 hour ago  ~/.mindflock/worktrees/u/release-notes_1a2b
  theme-toggle    closed 3 days ago  in the Trash

Reopen one:          mindflock reopen TITLE
Put its folder away: mindflock put-away TITLE
```

Where a folder can be: where it was (an in-place session's says `(in
place)`), `in Left over` (put away, or its session deleted: Reopen brings it
back from there), `in the Trash` (moved there from Left over: a deleted
session's Reopen needs it put back from the Trash first), `put away; Reopen
makes it again from git` (put away, and no longer in Left over), or `gone`
(`in the Trash or gone` from a server that doesn't say which).
`--json` prints `[{id, title, closed_at, folder, where, reopenable}]`.

### `mindflock put-away TITLE [--yes]`

Puts away the folder of the most recently closed session called `TITLE`:
it moves whole to Left over, as it is, uncommitted changes and all (`POST
/api/kept-work/{id}/put-away`, the app's Put away in Recently closed). The
session stays in Recently closed and `mindflock reopen TITLE` brings it all
back; `mindflock leftovers` lists the folder, and Move to Trash there sends
it to your Trash. On a terminal it asks first (`[y/N]`); without one it
needs `--yes` and otherwise moves nothing (exit 1). A folder already in Left
over, in the Trash or gone moves nothing (`Nothing moved: the folder of
TITLE is in Left over.`); an in-place session's folder is your own and is
never put away (exit 1), nor is a title not in Recently closed (exit 1).
Straight after `mindflock close TITLE` it waits (up to a minute) for the
close to finish stopping the agent, then decides; a program you left running
in the folder still keeps it there. When the server keeps the folder it says
why (exit 1). Prints `put away
TITLE: its folder is in Left over (`mindflock leftovers`); `mindflock reopen
TITLE` brings it all back`.

### `mindflock search QUERY… [--limit N] [--newest] [--json]` · `mindflock search --handoff KEY [--full]`

Searches the conversations of this computer's sessions, live and closed
(`GET /api/session-search`; Claude Code and Codex, user and assistant turns).
The query takes words (prefix-matched), a `"quoted phrase"` and the filters
`repo:`, `title:`, `branch:` and `agent:claude|codex`. Each result prints

```
[KEY] TITLE  repo · branch · agent · YYYY-MM-DD · live|closed|gone
    …the matching words in context…
    open: mindflock reopen TITLE        (or attach, or "resume: cd FOLDER && codex resume ID")
```

best match first (`--newest`: most recent first; `--limit` 1–100, default
20). `--handoff KEY` prints a prompt that lets a new session continue result
`KEY`'s work (`GET /api/session-handoff`; `--full` for the long form) — pipe
it into `mindflock new … --prompt` or paste it into any agent. `--json` prints
the server's reply as is.

Search is **off by default**, because it keeps a copy of the conversations'
text in `~/.mindflock/session-search/index.sqlite3`. Turn it on in the app
(Settings → General → Search past sessions); the CLI can't. While it is off,
`search` says so and exits 1. No
query: exit 2. `--handoff` works only with search on (it names a search
result); a live or closed session's hand-off is in the app.

### `mindflock open TITLE`

Open (or focus) the session's workspace in the configured IDE
(`POST /api/instances/{title}/ide` — Settings → Projects & git → Editor picks the IDE).
Prefix matching works like `attach`.

### `mindflock msg TITLE TEXT`

Leave a message for a session's agent
(`POST /api/instances/{title}/messages`) from **outside the flock**
(`from: ""`). The agent sees it typed in as `[MindFlock message <id> from
outside the flock (CLI or external client) — …] <text>`, with no reply hint.
`TITLE` may be any unambiguous prefix. Several `TEXT` words are joined with
spaces, and a lone `-` reads the text from stdin.

**Several sessions:** put the names before `--` and the text after it. Every
name is checked before anything is sent (a typo sends nothing, exit 2), each
session gets the text, and the receipt counts: `2 of 2 sessions got it:
api-auth, flaky-ci` (exit 1 when any was refused). Text after `--` is always
text, even when it starts with a session's name. `--state STATE` sends to
every session in that state instead of names. The older form without `--`
(`msg a b "text"`: leading words that are exactly a session's name) still
works.

```bash
mindflock msg orch "the staging DB is back, carry on"
mindflock msg orch-w1 --delivery now "stop: you are on the wrong branch"
git log -1 --format=%B | mindflock msg orch -
mindflock msg api-auth flaky-ci -- use the new error format
mindflock msg --state asks -- I am away until 3 pm, carry on with what you can
```

`--delivery` picks how it is delivered:

- `auto` (the default) types it in once the agent is stably idle;
- `inbox` only stores it, for the agent's `check_inbox`;
- `now` types it immediately, even mid-turn, but never into an open dialog,
  a usage-limit screen or a stopped agent, and not while someone is typing in
  that window.

It prints `sent <id> to <title> (<delivered|pending|held>)`, plus a `note:`
on stderr explaining a held or not-yet-typed message. Delivery rules are in
[mcp.md](mcp.md#messages).

### `mindflock inbox TITLE [--all] [--json]`

List a session's messages (`GET /api/instances/{title}/messages`)
**without marking anything read**, so a peek from the terminal never steals a
message from the agent. One line per message:

```
14:03:07  m1759600000123_42  [pending] from orch: Please also cover the empty-list case.
14:05:12  m1759600031877_43  [held] result from orch-w1: Added the endpoint; 14 tests pass
```

By default it lists unread messages (`pending` and `held`). `--all` also
lists messages already typed in or read. `--json` prints the raw response.
Prefix matching works like `attach`.

### `mindflock run TEMPLATE`

Run now from a shell: `POST /api/templates/{name}/run` starts a fresh session
from the template (any case), its prompt already sent and its autopilot depth
armed, and prints the new session's title. Handy from the system's own cron,
a CI job or a chat bot when a template's built-in schedule isn't the trigger
you want. A template with no folder, or no such template, is a one-line error
and exit 1.

### `mindflock templates [--json]`

The templates with their schedule in words (*Every day at 21:00*, *Once on
Wed 28 Oct at 21:00* — *Ran once on …* once that one run is behind it), the
next run (*paused* for a paused schedule, *(skipping …)* when Skip next is
set, *done* for a spent one-off), the autopilot depth
and the last run (or why it failed / was skipped), plus which computer fires
schedules when it isn't this one. The same list, with Run now, Pause and Skip
next, is the web UI's **Schedule** (top bar, `Alt+S`). `--json` prints `GET /api/templates` as is.

### `mindflock flights [--all] [--json]`

The routes running ([flights.md](flights.md)) — one row each: `ID`,
`SAVED ROUTE` (the saved route it follows), `SUBJECT` (*ticket 42 Fix it*,
*pr #7 …*, a scheduled saved route's name), `SESSION`, `STATE`
(`halted: <reason>` / `cancelled: <reason>` say why) and `STOP` (*2/3 Approve
the merge (needs you)* — the stop it is at, and whether it needs you).
Unfinished routes plus the last 20 that finished; `--all` lists every stored
one. Under the table, every route that waits on you, is halted or is paused
gets two more lines: the stop's own reason (else the route's), and the
commands that work from there, ready to paste — e.g. *mindflock flight retry
f_1a2b3c*, *mindflock flight skip f_1a2b3c*, *mindflock flight resume
f_1a2b3c* for a halted route; *resume* and *cancel* for a paused one; *done
(Confirm verified)* on a Verify stop waiting for your confirm. `--json`
prints `GET /api/flights` as is.

### `mindflock flight [plans|start|done|skip|retry|resume|pause|jump|cancel]`

A **route** is the row of stops one session's work goes through, a **saved
route** is one kept on the shelf to reuse, a **stop** is one box on a route
and a **Wait for me** stop waits on you. (The command names keep the
feature's internal word, *flight*.)

* `flight plans [--json]` (the default; `flight flyways` is the same command
  under an older name) — the saved routes: id, name (`*` = built-in), trigger,
  number of stops, and for a scheduled saved route its schedule in words and
  next run (or *paused*).
* `flight export [ROUTE…] [-o FILE]` — write saved routes (ids or names;
  none = every route of your own) into a route file somebody else can import.
  Default file: `<route name>.mindflock-route.json` in the current folder;
  `-o -` prints it. The file leaves out what belongs to this machine (see
  [flights.md](flights.md#sharing-a-route)).
* `flight import FILE|URL` — add the routes of a route file (`-` reads stdin;
  an `https` link is fetched by the command). Each becomes a new saved route;
  it prints what was added, what changed on the way in (a schedule arrives
  paused) and anything skipped.
* `flight start ROUTE [--repo PATH] [--title SESSION]` — run a saved route.
  `ROUTE` is a saved route's id or name (any case; a unique prefix of either is
  enough, an ambiguous one lists the matches). `--title` runs it on an open
  session (an unambiguous title prefix is fine; the route passes its leading
  Agent stops that have no prompt — the session's work so far is them — and
  sends any that have one), otherwise a new session is created from the saved route in
  `--repo`, else the saved route's own folder, else the current directory.
  Prints the route id, its session and the stop it starts at. `POST
  /api/flights/start`.
  `--at STOP` starts at that stop (its id, number or title); `--at resume`
  starts where an earlier, unfinished run of the route on that session or
  branch stopped.
* `flight again ROUTE [--at STOP] [--title SESSION]` — **Run it again**: an
  ended route (stopped, failed or finished) from the stop it had reached, on its
  own session, the session that holds its branch, or its closed session
  reopened. `ROUTE` may be the session's title: its newest route.
* `flight done ROUTE [--note TEXT]` / `flight skip ROUTE` — tick off (or
  skip) the stop the route is at, the stop card's **Done** / **Skip**: a Wait for me
  stop; on a Verify stop waiting for your confirm, Done is **Confirm
  verified**, and on one parked because its check couldn't finish or start it
  checks again. Done never passes a Verify stop's open steps (the server's
  sentence says to Retry or Skip). `flight cancel ROUTE` stops the route
  (**Stop**); its session stays open.
* `flight retry ROUTE` — run the failed stop again, the stop card's
  **Run it again**; it also re-runs a Verify stop parked because its check couldn't
  finish.
* `flight resume ROUTE` — **Carry on**: a paused route goes on where it was
  (past its halt point), a halted one runs its stop again. `flight pause
  ROUTE` — **Pause** it where it is. Both print the route's state and the
  stop it is at.
* `flight jump ROUTE STOP` — **Jump here**: move the route to one of its
  stops; `STOP` is the stop's id (`s3`), its number (`3`) or its title (a
  unique prefix is enough).

Here `ROUTE` is a route id (a unique prefix is enough) or its session's
title.

A refusal prints the server's sentence (`error: sc-42 is already on a route
(Ticket to merge)`) and exits 1.

### `mindflock peer [status|invite|join|links|unlink|share|unshare|export|address]`

[Peer links](peer-link.md) over `/api/peer` (needs a running server; `invite`
and `join` turn peer links on):

| Command | Does |
|---|---|
| `peer status` | sandbox availability, identity fingerprint, listener, invites, links |
| `peer invite [--ttl S] [--advertise HOST] [--reach auto\|tunnel\|direct]` | prints the invite link to send (`<base>/join#<code>` — this computer's public tunnel address while guest links have one up, else its tailnet/LAN address), then the one-time `mfp1:…` code (≤ 10 min, single use); with a relay on, an `mfp2:…` code that goes through it. `--reach direct` names this machine (same network or tailnet only) whatever the relay; `tunnel` refuses without one. In `auto`, a tunnel that won't start gives a direct code and says so on stderr |
| `peer revoke INVITE` | cancels an unused invite (its id is in `peer status`) |
| `peer join CODE` | `CODE` is the code, the whole invite message, the invite link (`https://…/join#mfp…`) or `mindflock://join?code=…` — quote a link in the shell (zsh globs the `?`). Pairs, prints the safety number to compare with your peer. A fresh invite from someone you're already linked to reconnects that link (prints `reconnected to …`; the shared folder is kept) |
| `peer links` | links with their SAS, state and what the peer may do |
| `peer unlink LINK [--delete-files]` | stops the shared session, forgets the peer |
| `peer share LINK REPO [--branch B] [--program CLI]` | clones REPO into the link's shared folder and starts its sandboxed session |
| `peer unshare LINK [--delete-files]` | stops the shared session (keeps the folder unless told) |
| `peer export LINK TARGET_REPO peer/BRANCH` | checkpoints the shared folder and fetches it into your repo |
| `peer address LINK ADDRESS` | points a link you joined at the inviter's new address (`host:port`, or `wss://host/path` after their quick tunnel restarted — they see it in `peer status`). Simpler: have them send a fresh invite and `peer join` it |

`LINK` is a link id or a unique prefix of one.

### `mindflock join CODE`

Paste any code MindFlock hands out; it is routed by its format. One of your
computers' codes (`XXXX-XXXX`, `COMPUTER CODE`, or the whole `mindflock devices
join COMPUTER CODE` line) runs `devices join` — a bare code goes to the one
computer on your tailnet that can be joined, and with several it asks which
(`--yes` skips the settings question as there). Joined with a code, it ends
with what came along and the one thing left — `You're in. 3 projects, 4
routes and your settings came along. Sign in to Claude Code on this computer
to start.` — counts sent by the computer that made the code (never a login:
each computer signs in to its agent itself); when settings sync didn't start,
it says nothing has come along yet instead. Someone's peer invite
(`mfp1:`/`mfp2:`, also inside a pasted message) runs `peer join`. A long
`mfd1:` code (Settings → Your computers → Add a computer → *It isn't on my
network* on the other computer) joins your computers through that computer's
private tunnel — no Tailscale on either side
([devices-anywhere.md §7](devices-anywhere.md#7-adding-a-new-computer-without-tailscale)):
first it prints what the code's maker will be able to do here, the safety
number to compare with the one next to the code on your other computer, and
(when this computer is in another group) that it leaves it, and asks — `--yes`
skips that, only for a code you made yourself. It turns on Reach my computers
from anywhere here unless `--no-anywhere`, waits for the join to finish (up
to 4 minutes), prints `joined <host>'s computers` and any line about what is
left (a missing GitHub sign-in here), and exits 1 with the reason when it
fails. With no `CODE`, `mindflock join` asks for it without echoing it (or
reads it from stdin): a code typed as an argument stays in your shell history
and shows in `ps` while it runs. Anything else exits 1 saying what the formats
look like.

### `mindflock devices [list|add|join|cancel|approve|deny|remove|leave|update|bootstrap]`

"Your computers" (Settings → Your computers in the app) over `/api/fleet`: group the
computers **you** own, found over Tailscale, so settings follow you between
them. The CLI only talks to its own server; that server does the
computer-to-computer part. Run these on the computer itself. A request sent from
another computer with the access token is fine, but one relayed by another
MindFlock is refused.

| Command | Does |
|---|---|
| `devices` / `devices list [--json]` | your computers (`✓` this computer / reachable, `-` offline, `!` reachable but in another group; `runs PR review & issues` marks the one that does — a `!` line warns when none or several do), computers asking to join and their codes, live invite codes, an outgoing request still waiting, and the other computers on your tailnet with the command that adds each. A `!` line also says when this computer's key is out of date (re-join), when the access-token gate is off while serving beyond localhost (anyone who can reach this computer could then control your other computers through it), when your other computers can't reach this one (it only listens on 127.0.0.1), and when a computer you just let in can't be reached from here. An offline member says why (what discovery found: connection refused, timed out, asleep with when Tailscale last saw it), and every other tailnet device that isn't a MindFlock you can join gets its own line with the reason — after a time-out, the tailnet policy lines that open the port are printed too |
| `devices add` | prints a one-time code (`XXXX-XXXX`, 10 min, single use) on stdout, and on stderr the command to run on the new computer: `mindflock devices join <this computer> <code>`. On a local-only computer a `!` line on stderr says the new one can't reach it to use the code — make it reachable first |
| `devices add COMPUTER [--yes]` | adds a computer this one already holds an access token for (pasted under Remote control). No code needed. It first asks you to confirm, because it's the other way round from joining: COMPUTER takes **this** computer's shared settings where this one has them (its own stay where this one has none); `--yes` skips the question, and answering no prints `not added` and exits 1. Refused for a computer that is already one of yours. A `! settings sync:` line on stderr means the computer was added but settings sync didn't start here |
| `devices bootstrap` | makes a fresh code and prints, on stdout, one line for a brand-new computer that has nothing installed: `curl -LsSf …/<ref>/install.sh \| MINDFLOCK_INSTALL_REF=<ref> sh -s -- --join '<this computer> <code>'`, where `<ref>` is `v<this computer's version>` (`main` from a source checkout) — so the new computer runs the same version and settings sync works at once. On stderr: the desktop-app twin (download the app, paste `<computer> <code>` into Settings → Your computers → Paste a code) and how long the code lives |
| `devices bootstrap --join 'COMPUTER CODE'` | the new computer's half (`install.sh --join` runs it): starts the server in the background when none is running (on `--port` / `MINDFLOCK_PORT` when given; its errors in `~/.mindflock/logs/serve.log` — never the startup banner, which carries the access token), signs this computer in to Tailscale when it isn't (prints the sign-in link and waits up to 10 min), makes it reachable when it only listens on 127.0.0.1 (what Settings → Your computers → Make reachable saves: Tailscale mode and the access gate on together, then the server's own restart; `mindflock token` shows the access token), sweeps the tailnet, and joins COMPUTER with CODE. When the code expired while the computer was being set up, it asks COMPUTER instead and waits for the approval there (compare the 6-digit code) |
| `devices join COMPUTER CODE [--yes]` | joins COMPUTER's group with a code made there. It first asks you to confirm, because this computer takes COMPUTER's shared settings wherever COMPUTER has them (your own stay where it has none); `--yes` skips the question |
| `devices join COMPUTER [--yes]` | asks COMPUTER (after the same confirmation), prints `Approve on <host>; check it shows code 123 456`, then waits up to 10 min for an answer (it polls every 2 s). Ctrl-C withdraws the request, on COMPUTER too. Run it again while the request is still out and it picks the wait back up |
| `devices cancel` | stops asking to join, and withdraws the request on the other computer. Once that computer has approved and the join is under way it's too late; the command says so and exits 1 |
| `devices approve COMPUTER\|ID [--yes]` | lets a computer that asked join — one that asked this computer, or another of your computers (the list says which it asked; the answer goes there, with the code). First it shows the 6-digit code and asks you to confirm that the other screen shows the same one. A `! settings sync:` line on stderr means it joined but settings sync didn't start here |
| `devices deny COMPUTER\|ID` | refuses it |
| `devices remove COMPUTER [--yes] [--keep-tokens]` | takes a computer out. The rest get a new key; any that were offline get it automatically when they're back (they are listed). By default every computer's own access token is replaced too, so tokens the removed computer collected stop working: phones signed in before scan the QR again, and other places that hold a token need the new one. A computer whose token couldn't be replaced (an offline one included) is listed on stderr — replace it there in Settings → Access & security. `--keep-tokens` only re-keys the group. If COMPUTER ran PR review and issue handling, they move to this computer. The question and the output also say: if the computer was lost or stolen, remove it from your tailnet in the Tailscale admin console too — that cuts it off everywhere at once, even from computers that are offline now. Naming **this** computer is `devices leave` |
| `devices update [--tag vX.Y.Z] [--yes]` | updates MindFlock on every one of your computers to the newest release (or `--tag`, a published release), **one at a time, this computer last** (`POST /api/fleet/update`). It prints each computer's progress as it goes and moves to the next computer only once that one's own server answers on the new version; it stops at the first computer that fails, rolls back or doesn't come back (exit 1, with why). Computers that are offline, already current, a development checkout, not installed by install.sh, or too old to be updated remotely are skipped with the reason. A desktop app on a computer updates itself on its next launch |
| `devices add-ssh USER@HOST [--dry-run] [--ssh-port N] [--remote-port N] [--yes]` (also `device add-ssh`) | adds a computer you can `ssh` into (Settings → Your computers → Add over SSH; [devices.md](devices.md#add-a-computer-over-ssh)). It checks it over ssh (read-only), then for each step that changes that computer — install MindFlock with the documented `install.sh`, start it bound to 127.0.0.1 there — prints the exact command and script and asks first (`--yes` skips the question); then it opens a supervised `ssh -N -L` forward and pairs through it with that computer's own access token, read over ssh (never in argv, never printed). `--dry-run` prints every step's command and runs nothing. Exit 1 with the reason and the command to run by hand (an unaccepted host key, a login that needs a prompt, unreachable, unsupported, install/start failed with the remote output, remote control off there); run it again to resume |
| `devices leave [--yes]` | takes **this** computer out. If it ran PR review and issue handling for your computers, they move first to the remaining computer with the lowest key. Settings sync stops here, and on its own this computer runs PR review and issue handling itself again. Leaving changes neither your computers' shared key nor any access token — remove this computer from another of your computers for that. A computer that left can join again through any of your computers |

`COMPUTER` is the computer's name (its MagicDNS label) or the host name shown in the
list (case-insensitive). For `approve`/`deny`, a request id or a unique prefix
of one also works. Joining turns on remote control and settings sync on the
new computer. The computer you joined leads the first sync: this computer takes
its shared settings wherever it has them, and keeps its own where it has none.
PR review and issue handling run on one of your computers (`runs PR review &
issues` in the list; the choice is the synced `github.automation_device`).
Joining keeps an existing choice; when there is none, they run on the joining
computer if it already runs them, else on the computer it joined. To move them,
choose **Run here** in Settings → Your computers on the computer that should run
them.

### `mindflock events [--follow]`

Print the server's session-event stream (`WS /api/events`), one line per
envelope:

```
14:03:07  session.status_changed  fix-auth  loading -> running
14:05:12  session.activity_changed  fix-auth  working -> clarify
```

Without `--follow` it prints the backlog (the last ~100 events) and exits;
with `--follow` it keeps streaming until Ctrl-C. A stream that ends because the
peer/server closed the connection (e.g. the server restarts) is a **clean exit
0**, just like Ctrl-C — not a traceback. Handy for debugging shell hooks (see
[extensions.md](extensions.md)) — the same envelopes hooks receive on stdin.
Requires the `web` dependency group for the websocket client; everything else
in the CLI is stdlik-only. If it's missing, the command tells you to reinstall
with the web extra:

```bash
uv tool install --force "mindflock[web] @ git+https://github.com/MindFlock/MindFlock"
# (or, in a source checkout:  uv sync --group web)
```
