<div align="center">

# 🐦‍⬛ MindFlock

**A private flock of AI coding agents — started by your ticket queue, merged by you.**

[![CI](https://github.com/MindFlock/MindFlock/actions/workflows/ci.yml/badge.svg)](https://github.com/MindFlock/MindFlock/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/MindFlock/MindFlock?include_prereleases)](https://github.com/MindFlock/MindFlock/releases)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey)](docs/reference/install.md#requirements)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)

[![Download for Windows](https://img.shields.io/badge/Download-Windows-0078D6?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock-Setup.exe)
[![Download for macOS](https://img.shields.io/badge/Download-macOS-000000?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.dmg)
[![Download for Linux](https://img.shields.io/badge/Download-Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.AppImage)

<sub>Each button downloads the newest release · [all versions, checksums, and the Python wheel](https://github.com/MindFlock/MindFlock/releases)</sub>

[First session](docs/first-session.md) •
[Install](docs/reference/install.md) •
[Where your code goes](docs/reference/privacy.md) •
[Does it work?](#does-it-work) •
[Coming from another tool](docs/coming-from.md) •
[All docs](docs/reference/index.md)

</div>

## Get started (≈5 min)

1. **Download the app** for your OS: [Windows](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock-Setup.exe) · [macOS](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.dmg) · [Linux](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.AppImage) ([what each needs](docs/reference/install.md#download)).
2. Open it and click **Set up MindFlock** — it installs MindFlock and the tools your agent needs.
3. **Sign in to your agent**, pick a project folder, and click **+ New session**.

<details>
<summary>No desktop? <code>curl … | sh</code> (Windows: <code>irm … | iex</code>), then <code>mindflock init</code>, then open http://127.0.0.1:8765</summary>

```bash
curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.sh | sh
mindflock init     # the same three steps: tools, sign in to your agent, project folder
mindflock serve    # then open http://127.0.0.1:8765 in your browser
```

On Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.ps1 | iex
```

</details>

New here? [Your first session](docs/first-session.md) takes ten minutes, with
the exact commands and what you should see at each step.

> **Status.** The newest release is 0.24. MindFlock 1.0, which this page and
> the docs describe, is not released yet. Updating from 0.24? Read
> [Moving to 1.0](docs/moving-to-1.0.md): what moved, what never turns on by
> itself, and how to go back.

<div align="center">

![MindFlock demo — the Overview: tickets from Jira, Linear and Shortcut in the Incoming work lane, then a newly assigned Jira issue starting its own session and route with nothing typed, beside five other ticket-born routes in different states](docs/demo.gif)

<sub>A Jira issue assigned to you becomes its own session — git worktree, seeded
agent and a route to merge — with nothing typed, next to five others that arrived
the same way. Recorded on 0.24, where the Canvas was called the Overview; a 1.0
recording comes later. The tickets, repo, diffs and terminal output are sample
data.</sub>

</div>

## What it does

**MindFlock runs AI agents for you, several at once, side by side.** Each
**session** is one agent on one task, on its own branch (its own copy of the
code). Its **route** is the steps the work goes through until it is merged.
You come in where a person is needed: everything that waits on you is in one
list, **Needs you**, one card at a time, and every button says what it will
do.

### 🎫 Your ticket queue becomes a PR queue

Work assigned to you in **Jira, Linear, GitHub Issues, Shortcut or Asana**, and
your own pull requests that come back with review comments, each become a
session — its own git worktree and branch, and an agent already given the
ticket — with nothing typed, and by default nothing is committed, pushed or
merged until you click it.
→ [How intake works](docs/ingestion-pipeline.md) · [first tracker in two minutes](docs/reference/usage.md#next-let-your-tracker-start-sessions)

### 🖥️ A fleet you steer from the desktop, a browser, your phone or your voice

The same sessions show up as live terminals in **Terminals**, as routes on
**Routes › Canvas**, as cards in **Needs you**, on the phone page at `/m` over
your own tailnet, and answer when you talk to them. One box at the top,
**Dispatch**, takes a task or several, or a message for a running session.
An **iPhone app** shows the same phone page. It is not on the App Store yet,
and its notifications (which you could answer from the Lock Screen) need a
push relay that is not running yet.
→ [Web UI](docs/web-ui.md) · [phone](docs/web-ui.md#mobile-ui-m) · [iPhone app](docs/iphone.md) · [voice](docs/voice-assistant.md)

### 🛤️ Routes: every piece of work has a way to merge

A route is the row of stops work goes through — the agent, checks, **Verify**,
a **Wait for me** stop, the PR. Pick one when you start a session, or put a
running session on one. The short ones go from *Just the agent* to *Merge when
green*; **Routes › Running by itself** lists everything that runs without you,
with a Stop on each.
→ [Routes](docs/flights.md) · [the words](docs/vocabulary.md)

### 🤝 Agents that work together

The MindFlock MCP gives agents 54 tools to read each other's output and diffs,
message each other, and split a task across worker sessions; it is attached by
itself to Claude Code, Codex, Goose and GitHub Copilot sessions, and any other
agent can call the same tools from its shell with `mindflock agent <tool>`.
→ [The MindFlock MCP](docs/mcp.md) · [team runs](docs/team-runs.md)

### 🔌 Any agent CLI, as data

44 agent CLIs come bundled, and any other is one TOML file. Claude Code,
Codex, Antigravity, aider, OpenCode, Cline, Goose and GitHub Copilot have their
screens read for activity and questions. Gemini CLI and Qwen Code have theirs
read for working and needs you (from the strings in their published packages;
their prompts show no answer buttons yet). The other 34 (Cursor, Kiro,
Grok, Devin, Amp, Crush, Kilo Code and more) launch with flags taken from
their `--help` or their vendors' docs, but none of them has been run in a live
session yet, and their screens are not read (activity comes from pane movement,
dialogs show no answer buttons).
→ [Providers](docs/providers.md#more-agent-clis-bundled-as-data) · [adding a CLI](docs/providers.md#adding-a-cli-with-a-toml-file--no-python) · [JSON Schema](docs/schemas/provider.schema.json)

### 🔒 No telemetry, no company cloud

There is no MindFlock service, account or sandbox, no analytics or telemetry,
and the server listens on `127.0.0.1` until you turn on tailnet mode; your
agent CLI still talks to its own vendor, unless you point it at a local model.
→ [Where your code goes](docs/reference/privacy.md) · [local models](docs/reference/privacy.md#where-your-code-goes)

### Also in the box

- **Verify** — the session's own agent checks its work with evidence, on
  demand or as a stop on its route, and hands you the steps only a person
  can do. [→](docs/web-ui.md#verify)
- **CI inside the app** — a session with an open PR shows its checks and the
  end of a failed GitHub Actions job's log; **Fix checks** and **Resolve comments** hand
  them to the agent, and **Watch** (off by default) tells it when CI
  finishes or a review lands. [→](docs/web-ui.md#the-checks-row)
- **Repository commands wait for you** — a repo's own setup and check
  commands run only once you approved their exact text, and again after it
  changes. [→](docs/configuration.md#mindflocktoml--per-repo-workspace-config)
- **Session search and hand-off** (off by default) — find a past Claude Code
  or Codex session by what was said in it, and start a new session from a
  summary of it. [→](docs/web-ui.md#searching-past-sessions-and-handing-off)
- **Runs as a service, keeps its scrollback** — `mindflock serve service
  install` keeps the server up as a login service (Linux, macOS), and each
  agent's earlier output comes back after a restart. [→](docs/cli.md#mindflock-serve-service-install--status--uninstall)
- **Code Map with zones** — mark a folder *Keep out* or *Only here*; Claude
  Code is stopped before it edits outside. [→](docs/web-ui.md#code-map-map-tab-the-code-tree-zones-and-the-plan-loop)
- **Usage limits ride themselves out** — a session that hit its limit picks
  the work back up when usage returns, and Claude Code reports its own limit
  or sign-in failure the moment a turn ends on one. [→](docs/providers.md#claudes-own-reports-stopfailure-and-the-statusline-feed)
- **Notifications and phone push** — desktop popups and optional
  [ntfy](https://ntfy.sh) pushes deep-linked to the session. [→](docs/reference/usage.md#notifications--phone-push-ntfy)
- **Your computers** — join your own computers with a code; settings follow
  you, New picks which computer runs a session, and **Move to ›** moves one.
  When this computer runs short of memory or CPU, MindFlock eases it by
  itself, gentlest first: new starts wait, idle sessions sleep, and only if
  you allow it, sessions move to another computer. [→](docs/devices.md) ·
  [placement](docs/placement.md)
- **Reports** — how the work and each project are doing: merges, work sent
  back, usage, and what agents couldn't do. [→](docs/web-ui.md#reports)
- **Peer links** — pair with another MindFlock user through a sandboxed
  shared folder. [→](docs/peer-link.md)
- **Team runs** — several tickets or task lines at once, each carried as far
  as you choose. [→](docs/team-runs.md)
- **New → Ticket** — describe work in a sentence and file it as a real ticket
  on any of your trackers. [→](docs/web-ui.md#new--ticket-file-a-ticket-by-describing-it)
- **Shared files** — one place per computer for files and text every session
  can use. [→](docs/web-ui.md#shared-files)
- **Follow-ups** — a change plus the question to check about it later. [→](docs/followups.md)
- **Several logins per CLI** — pick which account a session runs under; a
  second account shares your own skills, settings and MCP servers, never
  your login. When one account hits its limit, its sessions wait for the
  reset, or carry on under another of your accounts if you choose that.
  [→](docs/accounts.md#a-second-account-feels-like-the-first)
- **The `mindflock` CLI** — `new`, `ls`, `attach`, `msg`, `close`, … drive
  the same sessions as the app. [→](docs/cli.md)
- **Extensions** — shell hooks, an event WebSocket, Python addons, and
  extensions with their own UI, like the bundled Database Client. [→](docs/extensions.md)

The whole list, with every caveat, is in [overview.md](docs/reference/overview.md#features).

## Does it work?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/fig1-what-changed-dark.png">
  <img alt="Three stacked trends, Aug 2024 to Oct 2026, in four eras: before agents, one at a time, the flock, and auto-start. Tickets closed per month wanders between 21 and 76. Median source lines in a pull request sits under 120 until 2026, then climbs, peaking at 1,111 in August 2026. The share of pull requests that touch tests sits near zero until January 2026, then climbs to 96%." src="docs/img/fig1-what-changed.png">
</picture>

**5.9× more reviewed source code per half-hour at the keyboard**, with tests on 96%
of changes instead of 4%. One developer's own repository, 2,570 merged pull requests
from August 2024 through October 2026, recomputed from git and the Shortcut API
rather than estimated. What moved it was letting assigned tickets start their
own sessions:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/fig3-tracker-started-dark.png">
  <img alt="Paired columns per month, June to October 2026: tickets MindFlock started as sessions with nothing typed, and how many reached a merged pull request. June (from the 22nd) 12 and 11; July 26 and 21; August 41 and 34; September 70 and 66; October 96 and 58, with some October tickets still open at month end." src="docs/img/fig3-tracker-started.png">
</picture>

The full table, a correction to an earlier figure, the cost in tokens, and the
method: [results.md](docs/reference/results.md).

## What MindFlock is not

- **Not a service.** Nothing runs in a MindFlock cloud; there is no account.
  The agents are the CLIs you already use, on your subscription.
- **Not an editor.** Keep yours — `mindflock open <title>` opens a session's
  folder in it. MindFlock is where you start, watch, review and ship the work.
- **Not hands-off by default.** It never commits, pushes, opens or merges a PR
  by itself unless you put the session on a route that does, or click a
  button that says so.

How it compares with cloud ticket-to-PR tools and other local orchestrators:
[comparison.md](docs/reference/comparison.md). Moving over from another
tool: [coming-from.md](docs/coming-from.md).

## Install, requirements, docs

- **Install:** the buttons above, or `curl … | sh` / `irm … | iex` as in
  *Get started*. Every other route (uv, pipx, from source, a second computer),
  first-launch notes per OS, updating and uninstalling:
  [install.md](docs/reference/install.md).
- **Requirements:** Linux, macOS, or Windows 10 1809+ / 11 (natively or in
  WSL2); `tmux` (not on native Windows), `git`, and an agent CLI;
  `mindflock doctor --fix` installs what is missing.
  [The full table](docs/reference/install.md#requirements).
- **Using it:** the server, the terminal commands, intake, notifications and
  the files MindFlock keeps: [usage.md](docs/reference/usage.md). Something
  not working? `mindflock doctor` and [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
- **All docs:** [docs/reference/index.md](docs/reference/index.md) (it also
  says where each section of the old long README went), or
  [docs/llms.txt](docs/llms.txt) for agents. `uv run python
  scripts/build_docs_site.py` builds them as a local static site.
- **Developing:** `uv sync --group web --group dev`, `uv run pytest`; see
  [development.md](docs/development.md).

## Contributing

Contributions are welcome — bug reports, docs fixes, and code alike. Please
read [CONTRIBUTING.md](CONTRIBUTING.md) first. There's no CLA to sign: just
add a `Signed-off-by` line to your commits with `git commit -s`, certifying
you wrote the patch under the
[Developer Certificate of Origin](https://developercertificate.org/).

> **Project status — solo maintainer.** MindFlock is built and maintained by one
> person in evenings and weekends. It is offered as-is under Apache-2.0; issues
> and pull requests are read and reviewed on a best-effort basis, and there is no
> support SLA. Bug reports (with `mindflock doctor` output) and PRs are very
> welcome — just expect a hobby-project response time.

- 🐛 [Report a bug](https://github.com/MindFlock/MindFlock/issues)
- 💡 [Request a feature](https://github.com/MindFlock/MindFlock/issues)
- 🔒 [Report a security issue](SECURITY.md)

If MindFlock is useful to you, a ⭐ helps other people find it.

## License

Licensed under the [Apache License 2.0](LICENSE) — free and open source.

The **MindFlock** name and logo are trademarks; a license to the code is not a
license to the marks. See [TRADEMARKS.md](TRADEMARKS.md) for the trademark
policy.
