# Using MindFlock: quick start, how it works, server, CLI, intake, notifications, extensions, state

> Moved here from the top-level README (2026-12-09) when the README became a
> short feature wall. The text is the README's own; only links were adjusted.
> Start at the [README](../../README.md) or [docs/reference/](index.md).

## Quick Start

Install first — [the app](install.md#download) or [one command](install.md#1-server--cli) — then
start sessions yourself, and when you're ready, let your tracker start them.

### Start sessions yourself — no tracker required

The **desktop app** is the default client: its first launch sets up MindFlock
and walks you through the three steps, and it starts MindFlock by itself after
that. From a terminal instead, `mindflock init` is the same three steps
(install the tools, sign in to your agent, pick a project folder) and ends on
one next command. From zero to a supervised agent session (the serve → new →
ls part is verified in CI on every push by
[`scripts/quickstart-verify.sh`](../../scripts/quickstart-verify.sh)):

```bash
cd ~/code/your-repo                    # 1. the project folder you want the agents to work in
mindflock init                         # 2. tools, sign in to your agent, this folder (`mindflock doctor` re-checks any time)
mindflock serve                        # 3. then open http://127.0.0.1:8765 and click + New session
mindflock new . -p "fix the failing tests"   # …or start one from a second terminal
mindflock ls                           # watch it: TITLE REPO STATUS ACTIVITY STAGE DIFF COST
```

Open **http://127.0.0.1:8765** (or the MindFlock desktop app) — each session
is a live terminal in its own git worktree, with Diff view and guided
commit → push → PR → merge buttons. `mindflock attach <title>` drops your
terminal into the same tmux session.

`mindflock serve` binds localhost only; run `mindflock serve tailscale` to opt
into phone/tailnet access — an auth token + QR code are printed in the
terminal (anywhere else, `mindflock token` and Settings → Your phone give them),
and scanning the QR opens the phone UI at `/m`. To skip the token on your own computers, tick
your Tailscale account under Settings → Your computers → Advanced → **Trusted
Tailscale accounts** (untagged devices only; rotating the token does not revoke them).

### Next: let your tracker start sessions

On a fresh install you connect a tracker in the desktop app's top bar under
**Incoming work (formerly Intake) → Tickets** (Alt+I) — **+ Add ticketing source** takes a token, plus the
repo that source's tickets should land in — and flip that tab's **Automated
ingestion** switch; the sidebar's **Tickets** bar flips it too. From
then on MindFlock polls for tickets assigned to you and turns each one into a
real session: an isolated git worktree on its own `feature/…` branch with the
agent already seeded with the ticket, appearing in the session grid within
seconds, carrying its stage badge and the guided
commit → push → PR → merge bar.

There is nothing else to install or configure — no config file, no extra
service, and it behaves the same headless. The switch is the on/off control and
it remembers across restarts, so ingestion is never a surprise. It polls rather
than listening for webhooks, so expect a ticket to take up to ~20 s to show up.
Review sessions additionally leave a pull request alone until the PR itself is at
least 15 minutes old — a branch you just pushed doesn't get jumped on.

Prefer a file to a dialog? [`config.toml.example`](../../config.toml.example) is the
headless equivalent, and `python -m backend.ticket_ingestion` runs the pipeline
standalone — see [docs/ingestion-pipeline.md](../ingestion-pipeline.md).

## How It Works

```
  Jira · Linear · GitHub Issues · Shortcut · Asana ──┐
  your own PRs that came back with review comments ──┴──►  ingestion pipeline
                                                           poll · filter · dedup
                                                                    │
                                                                    ▼
                                                        ┌───────────────────────┐
                                                        │    session engine     │
                                                        │  git worktree+branch  │
                                                        │  deps · seeded agent  │
                                                        └───────────────────────┘
                                                                    │
             desktop app (Electron) · phone UI at /m  ◄──────────────┤
                          │                     FastAPI (backend.web)
                          ▼
        you read the diff ──►  commit → push → PR → merge   (one click each)
                                                    │
                                                    ▼
                                              pull request
```

| Component | Package | What it does |
|---|---|---|
| **Session engine** | `backend.session`, `backend.config`, `backend.cmd`, `backend.log` | Instance lifecycle (start/pause/resume/kill), git worktree management, tmux/PTY plumbing, persisted state in `~/.mindflock/`. |
| **Server + UI** | `backend.web` | FastAPI server + the UI the desktop app renders: draggable terminal grid, Agent/Terminal/Diff/Queue tabs per session, workflow-stage badges with guided next-step buttons, token/cost usage, IDE integration, phone UI at `/m`, addon framework. |
| **Ingestion pipeline** | `backend.ticket_ingestion` | Polls your ticketing service (GitHub Issues, Jira, Linear, Shortcut, Asana) for assigned work and GitHub for reviewed PRs; validates, provisions a workspace, and launches a seeded agent session per ticket / per PR — on whichever agent CLI that source is configured for. |
| **Provider framework** | `backend.providers` | Pluggable coding-agent CLIs (Claude built in; aider/codex and others bundled; add your own via TOML). Shared hooks-based activity detection, local-model routing, model pricing, and rolling token/cost usage history. |

Something not working? Run `mindflock doctor` and check
[TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) — it's indexed by the exact error
text the tool prints.

## Usage

### Running the server

The desktop app auto-starts the server when it isn't running; these commands
are for headless/manual use:

```bash
mindflock serve              # localhost only (127.0.0.1) — the default
mindflock serve tailscale    # bind 0.0.0.0: tailnet mobile URL + QR + auth token
mindflock serve --port 9000  # custom port (default 8765)
```

`mindflock serve` starts with the three steps to your first agent and, boxed,
the address to open in your browser (it walks you through the rest); in local
mode one line says how to reach it from your phone (`mindflock serve
tailscale`). Folder suggestions start from the directory you run it in (it
warns if that's the MindFlock checkout itself). `mindflock doctor` (also
served at `GET /api/doctor`) groups its checks — needed to run an agent,
needed to ship, optional (`--all`) — prints a platform-appropriate fix for
anything missing, and ends on one next step.

In the app, **+ New** creates a session (worktree + tmux + agent); click a
session to type into its live terminal. Next to it in the top bar, **Incoming work**
(Alt+I) is the surface you visit to see what came in — tickets, pull requests
and issues — and start any of it by hand. The 🔔 bell is the one place
for everything that needs you: an agent's question, an ask-first approval, a team run's
stuck line or budget pause. The phone UI lives at `/m` (scan the startup QR).

### Terminal session control

With a server running, the same sessions can be driven straight from any
terminal — the CLI talks to the server's API (auto-discovered on port 8765, or
`--host`/`--port` / `MINDFLOCK_HOST`/`MINDFLOCK_PORT`):

```bash
mindflock new                    # session on the current repo (title = basename)
mindflock new ~/code/webapp -p "fix the failing tests"
mindflock ls                     # TITLE REPO STATUS ACTIVITY STAGE DIFF COST (--json for scripts)
mindflock attach webapp          # tmux attach to the agent's terminal (prefix ok; needs a real TTY)
mindflock close webapp --yes     # close a session, keep its worktree (prompts without --yes; `rm` is an alias)
mindflock delete webapp          # …or delete it with its worktree and branch (asks y/N)
mindflock pause webapp           # stop the agent, keep the session in the sidebar (`resume` restarts it)
mindflock open webapp            # open the workspace in the configured IDE
mindflock events --follow        # live event stream (great for hook debugging)
mindflock msg webapp "also update the changelog"   # message the agent (typed in when idle)
mindflock inbox webapp           # its unread messages, without marking them read
```

See [docs/cli.md](../cli.md) for the full command reference.

### Ticket-ingestion pipeline

Configure it from the app's **Incoming work** dialog (top bar, Alt+I), whose Tickets /
Pull requests / Issues tabs save to `~/.mindflock/settings.json` (mode
`0600`, never committed). No file editing needed. Add as many sources as you
like, including two of the same provider (two Jira sites, say), each with its
own credentials and target repo. Then flip the sidebar's **Tickets** bar
switch; it stays off across restarts until you do, and stays on after.

```bash
python -m backend.ticket_ingestion  # run from the repo root
```

For headless/scripted runs you can instead use a `config.toml` (an optional
advanced override): copy [`config.toml.example`](../../config.toml.example) to
`config.toml` and fill in your values. Every field resolves through
`env var → ~/.mindflock/settings.json → config.toml → default`, so the
web UI, an environment variable, or the file all work.

Or toggle it from the web UI sidebar (**Tickets** bar), which runs
it as a managed subprocess and tails its log. The pipeline is a singleton per
directory (`.mindflock-pipeline.lock`); a second copy exits cleanly.

### Notifications & phone push (ntfy)

Settings → **Notifications** holds one rule list — *What triggers a
notification* (needs-input, PR approved, PR merged/closed, budget exceeded,
pre-commit failed, out of usage / usage back, plus quieter opt-ins such as
changes-requested and the verification-plan rules) — and two channels it
feeds:

- **Browser / desktop** popups, which need a tab open on a secure origin
  (HTTPS or localhost).
- **Phone push via [ntfy](https://ntfy.sh)** — off until you turn it on. The
  *server* publishes to a topic your phone subscribes to, so an alert reaches
  you with MindFlock closed and no tab anywhere.

The quietest of the opt-ins is **"a session finishes its work"**, and it means
it. It does not fire when the chip goes grey — a coding CLI reports a turn ended
at the end of *every* reply, so that would buzz once per exchange. MindFlock
sends it only once it has watched that agent actually work — corroborated by
the CLI's own hooks or its status line, not just a CPU blip — seen it stay
idle since (12–45 seconds, shorter the stronger the evidence), and confirmed
nothing is queued to wake it back up: once per stretch of real work, however
long the session then sits there.

To set it up: install the free ntfy app, then in Settings → Notifications →
**Phone push (ntfy)** hit **Generate** for a random topic, scan the QR into the
app, and **Send a test**. Point **Server** at your own ntfy instance to keep
session titles off the public one.

**Every push carries your phone URL.** When Tailscale is up, MindFlock appends
its tailnet `/m` address to each notification and makes it the tap target —
deep-linked to the session the alert is about, so "alpha needs you: Question"
opens the mobile UI already showing alpha. You also get one push with that URL
whenever it becomes newly reachable: at server start, when you switch the ntfy
channel on, and when you turn on tailscale mode. The access token is never
included (it would be stored on the ntfy server) — a device that has not
scanned the QR before lands on the sign-in page, which the message says.
*Tapping opens* stays available for pointing pushes somewhere else entirely.

> On the public `ntfy.sh` server **the topic name is the credential** — anyone
> who knows it can read your session titles or send you fakes. Keep the
> generated random name, or self-host.

Headless boxes have no Settings screen, so the same channel configures from the
environment — exporting `MINDFLOCK_NTFY_TOPIC` is an implicit opt-in:

```bash
export MINDFLOCK_NTFY_TOPIC=mindflock-xTPq…      # implicit opt-in
export MINDFLOCK_NTFY_SERVER=https://ntfy.example  # optional: your own instance
export MINDFLOCK_NTFY_TOKEN=tk_…                   # optional: protected topic
```

See [docs/web-ui.md](../web-ui.md#notifications-) for the full screen guide
(including how to diagnose a push that doesn't arrive) and
[docs/configuration.md](../configuration.md) for every `MINDFLOCK_NTFY_*`
variable and its precedence over the Settings values.

### Extensions & hooks

Every session event (created, status/activity/stage changed, paused, deleted…)
flows through a server-side event bus with four extension seams:

1. **Shell hooks** — drop an executable in `~/.mindflock/hooks/<event>/`
   (env vars + JSON envelope on stdin — e.g. a desktop notification when an
   agent needs input).
2. **WebSocket** — subscribe an external tool to the `WS /api/events` stream.
3. **In-process addons** — a Python `Addon` + an ES module the UI loads
   generically (the bundled **notify** addon is the worked example).
4. **Extensions (Addon API v3)** — an addon that also contributes UI: one
   sidebar bar with buttons, commands in the command palette, and dialog /
   grid-window surfaces it renders, all declared in a manifest the host draws
   without running extension code. Put `extension.py` (+ an optional
   `frontend/`) in `~/.mindflock/extensions/<id>/`, restart, toggle it in
   Settings → Extensions. The bundled **Database Client** is the worked
   example.

See [docs/extensions.md](../extensions.md) for the full guide.

## Configuration & state

| Path | Contents |
|---|---|
| `~/.mindflock/` | Engine config + session state (`config.json`, `state.json`, `worktrees/`) **and `settings.json`** (the web Settings store: API keys, repo/ticketing config, provider + platform settings; mode `0600`, never committed) |
| `~/.mindflock-assistant/` | Assistant workspace, provider TOMLs, pricing/usage caches, scroll-speed, exit markers |
| `./config.toml` | Optional advanced override for the pipeline + workspace provisioning (gitignored; superseded by `settings.json` / env vars — see [`config.toml.example`](../../config.toml.example)) |
| `./state.json` | Pipeline dedup state (processed stories/PRs; **different file** from the engine's `~/.mindflock/state.json`) |
| `./workspaces/` | Provisioned story/PR workspaces, `_base_*` canonical clones, `_testmon_refresher` |
| `./logs/` | `pipeline.log`, `ticket-ingestion.log` |

See [docs/configuration.md](../configuration.md) for the full reference.
