# What MindFlock is, and everything it does

> Moved here from the top-level README (2026-12-09) when the README became a
> short feature wall. The text is the README's own; only links were adjusted.
> Start at the [README](../../README.md) or [docs/reference/](index.md).

## What is MindFlock?

**MindFlock runs AI agents for you, several at once, side by side.** Each
**session** is one agent on one task, on its own branch (its own copy of the
code). Its **route** is the steps the work goes through until it is merged — the agent, its checks, your OK, the pull request (PR). The
**Overview** shows every route at once, and what **needs you**; the **Terminals** view is
inside the work — your sessions side by side, talk to the agents.

Work assigned to you in **GitHub Issues, Jira, Linear, Shortcut, or Asana**
becomes an isolated AI coding session **on your own machine**: its own **git
worktree** on its own `feature/<ticket>/<slug>` branch, dependencies installed,
and an agent already seeded with the ticket's title, description, acceptance
criteria and comments. Nothing typed. No vendor sandbox, no account, no copy of
your repository anywhere but your disk — and with a local model, no network
either.

<sub>One caveat worth knowing before you read further: dependency install is
auto-detected for Python/uv repos (`uv sync --all-groups`, `pre-commit install`)
and every other stack declares its own `setup_commands`. Any agent CLI can drive
any session — including the *provisioned* ones ingestion creates, which each
ticketing source picks its own agent for.</sub>

You come in at the end that needs a human: **read the diff**, then drive it home
with one click each — commit (in your terminal, so you watch the hooks), push,
open the PR, merge. Pull requests that come back with review comments become
sessions the same way, on the PR's own branch, with every unresolved inline
review comment in the prompt (outdated threads and top-level PR conversation are
skipped).

**Two ways in, and both are first-class.** The tracker path leads because
it's what moved the numbers ([results](results.md#what-it-looks-like-in-use)) — but MindFlock is also, plainly, a parallel-agent
workspace, and plenty of days that is all it is: hit **+ New**, pick a repo and
an agent, type a prompt, and you have another isolated worktree running beside
the rest. Same grid, same live terminals, same Diff tab, same guided
commit → push → PR → merge, same phone UI, same cost tracking. **A tracker is a
source of sessions, not a requirement for them** — and unlike the ingestion path,
a hand-started session runs whichever agent CLI you point it at.

**What is not automatic** — because a pipeline you can't trust is worse than
none. By default MindFlock never commits, pushes, opens or merges a PR by
itself: every one of those is your click, you write the commit message, and the
PR text is filled in from your commits. It goes further only when you say so —
**Goes as far as** sets how far (commit → push → PR → merge when green) per session or per
[team run](../team-runs.md), and the agents' own `ship_session` /
`set_autopilot` tools reach the same depths — never by default. It doesn't
write to your tracker unless you opt in per source: **Move to state on
start**, optionally announced with a one-line "taking this on" comment — both
off by default. It polls (every 20 s) rather than listening for webhooks, and
only picks up review comments on *your own* PRs.

## Features

- 🎫 **Ticket & PR-review ingestion** — polls **GitHub Issues, Jira, Linear,
  Shortcut or Asana** (several sources at once, including two of the same
  provider) for work assigned to you, and GitHub for your PRs that came back
  with review comments. Each one gets a worktree, an installed environment and
  an agent seeded with the ticket — title, description, mined acceptance
  criteria, comments. It never writes to your tracker on its own: the only
  automatic writes are opt-in per source — **Move to state on start**, which moves
  a ticket into a state you pick once its session is live, so a board stops
  showing work an agent is already doing as untouched, and **Comment when
  moved** (off by default), which announces that move with a one-line "taking
  this on" comment. Everything else it writes is a button you pressed (below).
  **GitHub Issues needs no configuration at all** — the token comes from your
  existing `gh auth login` and the repo from this checkout's `origin`.
- 📝 **File a ticket by describing it** — **New → Ticket** takes a sentence about
  what needs doing, writes a real ticket from it (title, description, acceptance
  criteria), files it on one of your configured sources and hands you the link.
  All five trackers, in the state that source already ingests from. Duplicates
  can be **merged away in the tracker** from Incoming work (formerly Intake) → Tickets, too.
- 🔒 **No cloud in the middle** — there is no MindFlock service, no account and
  no vendor sandbox holding a copy of your repo. The engine binds `127.0.0.1`
  unless you ask for tailnet mode, ships no analytics or telemetry of any kind,
  and keeps tracker tokens at mode `0600` on your own disk. The one code egress
  is your agent CLI's own call to its vendor — the one you were already making,
  and one you can close entirely by pointing it at a local model.
  [The full network inventory is in privacy.md](privacy.md#where-your-code-goes).
- 🔀 **Guided git workflow** — one-click commit → push → PR → merge, with live
  workflow-stage badges
  (provisioning → agent → pre-commit → committed → pushed → PR open). The
  commit runs in the session's own terminal, so you watch the hooks. Pushing is
  plain `git push` over whatever remote you already have — SSH or HTTPS, never
  rewritten by MindFlock, with your GitHub sign-in as git's credential for
  HTTPS once you've connected one (no keychain prompt, no `gh auth setup-git`).
  **Open PR** / **Merge** use the `gh` CLI when it's
  installed and authenticated, a GitHub token (Incoming work → Pull requests) when it
  isn't, and a prefilled compare URL in your browser when you have neither.
- 🔌 **Provider-agnostic** — every coding-agent CLI is just a TOML file (Claude
  Code, Codex, Antigravity, aider, OpenCode, Cline and Goose bundled; add your
  own). That includes **ingested** sessions: each ticketing source picks its own
  agent, so one queue can run on a hosted CLI while another runs on a local
  model. Shared hook-based activity detection (working / idle / needs-input) and
  token & cost tracking apply to all of them.
  <sub>Update 2026-12-09: 44 CLIs are bundled now: those seven, GitHub Copilot,
  Gemini CLI and Qwen Code (whose working / needs-you lines are read from the
  strings in their packages, 2026-12-30), and 34 added as data (Cursor, Kiro,
  Grok, Devin, Amp, Crush and more from a public agent catalog). The 34 have
  not been run in a live session yet and do not have their screens read, so
  their activity comes from pane movement and their dialogs show no answer
  buttons; see
  [providers.md](../providers.md#more-agent-clis-bundled-as-data).</sub>
- 🔒 **Local models — no subscription, nothing leaves the machine** — point
  sessions at a model you serve yourself (**Ollama**, **LM Studio**, or any
  OpenAI-compatible server) and the whole loop runs offline: no API key, and no
  prompt, diff or file crosses the network. Works with codex, aider and goose,
  each of which has native local-model support; Claude Code speaks only the
  Anthropic API, and `mindflock doctor` tells you so rather than letting a
  session quietly use it.
- 🖥️ **Desktop app** (Electron) — a draggable terminal grid with Agent /
  Terminal / Diff / Queue tabs per session, workflow-stage badges, and guided
  next-step buttons, in a window that follows each OS's own chrome conventions
  (native traffic lights on macOS, frameless with our own – □ ✕ elsewhere).
- 📱 **Phone UI** — `mindflock serve tailscale` prints a QR code; the mobile
  UI at `/m` carries the same guided git action bar **and a Diff tab**, so you
  can read the work before approving it and drive the full flow from a phone.
  Auth-token protected — never open to the LAN unauthenticated.
- 🎙 **Talk to a session from your phone** — tap the mic on `/m`, say what
  you want, and hear the session confirm what it is doing; when it finishes
  or has a question it says so in a sentence or two and listens for your
  answer. The words are the session's own (it ends each reply with a spoken
  line while you are listening), speech runs on the phone's built-in
  engines, and a permission dialog can be answered with a spoken yes or no
  after its command is read out — "always" only when you say the word.
  Pocket mode puts the same line in the ntfy push, so Siri's Announce
  Notifications reads it through your earbuds and a dialog push carries
  one-tap Yes / No. On iPhone, voice needs `/m` open in a Safari tab. See
  [docs/web-ui.md](../web-ui.md#voice-talking-to-a-session).
- 🔔 **Notifications where you actually are** — desktop popups while a tab is
  open, and optional **[ntfy](https://ntfy.sh) push to your phone** sent by the
  server, so "session needs you: Question" or "pre-commit blocked the commit"
  reaches you with MindFlock closed. Off by default; one rule list picks which
  events notify you, and you can point it at your own ntfy instance. Each push
  carries your tailnet phone URL, deep-linked to the session it's about.
- ⏳ **Usage limits ride themselves out** — when an agent runs out of tokens it
  parks on its CLI's limit screen and would sit there long after the window
  reopens. MindFlock notices, tells you, and picks the work back up the moment
  usage returns — queued prompt or not — then tells you that too.
- 🌳 **Isolated workspaces** — every session gets its own git worktree, so
  agents never step on each other (or on you).
- 🤝 **Agents that work together** — every Claude Code and Codex session gets
  the MindFlock MCP. An agent can read another session's reply or diff and
  message it, and an orchestrator can split a task across worker sessions
  forked from its own commit, wait for their reports, merge their branches
  and delete the workers. Messages are typed in only when the recipient is idle, never
  into a permission prompt, and always marked as coming from another agent.
  Use it from your own Claude Code too: `mindflock mcp --print-config`. See
  [docs/mcp.md](../mcp.md).
  <sub>Update 2026-12-09: Goose and GitHub Copilot sessions get it attached
  too, and an agent on any other CLI can call the same tools from its shell
  with `mindflock agent <tool>` ([mcp.md](../mcp.md#how-it-gets-attached)).</sub>
- 🗺️ **Code Map with zones** — each session's **Map** tab draws the repo as a
  tree (folders are branches, files are leaves, tests are roots) with every
  agent nesting where it works and every changed file lit in its colour.
  Mark a folder **Keep out** (red) or **Only here** (green) and Claude Code
  is stopped before it edits outside the zone; pushes, PRs and merges refuse
  a red-zone change unless you override.
- ✅ **Verify** — "it merged" is not "it works". At push time MindFlock turns
  the branch's diff into a checklist of observable checks, holds it, and hands
  it back (top-bar **Verify**, Alt+V) once the work is really live — agent
  steps run themselves, human steps wait for you.
- 💻 **Your computers + remote control** — Settings → Your computers joins the
  computers you own (a 6-digit code, no tokens to paste); their sessions
  appear as computer groups in one sidebar, **New** gets a *Runs on* picker, a
  phone signed in once reaches all of them, and PR review / issue handling
  run on exactly one of them.
- 🔁 **Settings sync** — ticket sources, GitHub repos, notifications, budgets,
  keymap, prompt presets, theme, templates, red zones and your own agent CLIs
  stay the same on every computer; change one anywhere and the others follow
  within seconds (Settings → Your computers → **Settings sync**).
- 👥 **Peer links** — pair-code with another MindFlock user on any network
  (a Cloudflare quick tunnel when `cloudflared` is installed, direct
  otherwise). Their agent and yours talk through peer-only MCP tools inside
  a sandboxed shared folder; your own repo is never touched. See
  [docs/peer-link.md](../peer-link.md).
- ⚡ **Terminal-first, too** — the `mindflock` CLI drives the same sessions as
  the app (`new`, `ls`, `attach`, `rm`, `open`, `events`, `msg`, `inbox`), so
  terminal and UI stay one system.
- 🧩 **Extensible** — shell hooks on every session event, a `WS /api/events`
  stream, in-process Python + ES-module addons, and **extensions**: an addon
  that declares a sidebar bar, palette commands and dialog/grid windows in a
  manifest and renders their bodies itself, dropped into
  `~/.mindflock/extensions/` and toggled in Settings. The bundled **Database
  Client** (SQLite / PostgreSQL / MySQL explorer, editable grid, SQL pad) is
  the first.
