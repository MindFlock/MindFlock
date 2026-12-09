<div align="center">

# 🐦‍⬛ MindFlock

**A private flock of AI coding agents — started by your ticket queue, merged by you.**

<a href="#what-it-looks-like-in-use"><img src="https://mindflock.ai/poster.png" width="840" alt="The MindFlock Grid: five sessions side by side, each its own worktree and agent with a live terminal — one working a ticket, one asking a question, one on Verify, one halted at CI checks, one waiting for you to approve the merge. Sample data."></a>

[![Download for Windows](https://img.shields.io/badge/Download-Windows-2563eb?style=for-the-badge)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock-Setup.exe)
[![Download for macOS](https://img.shields.io/badge/Download-macOS-2563eb?style=for-the-badge)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.dmg)
[![Download for Linux](https://img.shields.io/badge/Download-Linux-2563eb?style=for-the-badge)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.AppImage)

<sub>No desktop? <code>curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.sh | sh</code>, then <code>mindflock init</code> — Windows and the rest under <a href="#get-started-5-min">Get started</a>.</sub>

Star the repo to follow along: we ship most days.

[![CI](https://github.com/MindFlock/MindFlock/actions/workflows/ci.yml/badge.svg)](https://github.com/MindFlock/MindFlock/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/MindFlock/MindFlock?include_prereleases)](https://github.com/MindFlock/MindFlock/releases)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey)](#requirements)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)

<table>
<tr>
<td width="50%" valign="top" align="left">

**Agents side by side, one worktree each**<br>
Each session is one agent on its own branch in its own git worktree; the Grid puts them next to each other, a live terminal each.

</td>
<td width="50%" valign="top" align="left">

**Started by your ticket queue**<br>
Work assigned to you in GitHub Issues, Jira, Linear, Shortcut or Asana becomes a session with the agent already seeded with the ticket. Nothing typed.

</td>
</tr>
<tr>
<td valign="top" align="left">

**Merged by you**<br>
Finished work gets a check card — branch, diff, PR, and the proof behind each of the agent's claims — then commit → push → PR → merge is one click each.

</td>
<td valign="top" align="left">

**Any agent CLI**<br>
Every coding-agent CLI is a TOML file: Claude Code, Codex, aider and others are bundled, and you can add your own.

</td>
</tr>
<tr>
<td valign="top" align="left">

**No cloud in the middle**<br>
No MindFlock service, no account, no telemetry. The one code egress is your agent CLI's own call to its vendor, which a local model closes.

</td>
<td valign="top" align="left">

**To-do, and your phone**<br>
To-do lists the agents blocked on you and the work ready to check; the phone page at `/m` has the Ready to check group too, with a Diff tab and the git action bar.

</td>
</tr>
</table>

[What is it?](#what-is-mindflock) •
[Where your code goes](#where-your-code-goes) •
[Does it actually work?](#what-it-looks-like-in-use) •
[How is this different?](#how-is-this-different) •
[Get started](#get-started-5-min) •
[Download](#download) •
[Docs](#documentation)

</div>

## Get started (≈5 min)

1. **Download the app** for your OS: [Windows](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock-Setup.exe) · [macOS](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.dmg) · [Linux](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.AppImage) ([what each needs](#download)).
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

<div align="center">

![MindFlock demo — the Sky: tickets from Jira, Linear and Shortcut in the intake lane, then a newly assigned Jira issue starting its own session and route with nothing typed, beside five other ticket-born routes in different states](docs/demo.gif)

<sub>A Jira issue assigned to you becomes its own session — git worktree, seeded
agent and a route to merge — with nothing typed, next to five others that arrived
the same way. A recording of the shipped app; the tickets, repo, diffs and terminal
output are sample data.</sub>

</div>

## What is MindFlock?

**MindFlock runs your coding agents side by side.** Each **session** is one
agent working on its own branch. Its **route** is the stops the work goes
through until it is merged — the agent, its checks, your OK, the PR. The
**Sky** shows every route at once, and what **needs you**; the **Grid** is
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
it's what moved the numbers [further down](#what-it-looks-like-in-use) — but MindFlock is also, plainly, a parallel-agent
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
[team run](docs/team-runs.md), and the agents' own `ship_session` /
`set_autopilot` tools reach the same depths — never by default. It doesn't
write to your tracker unless you opt in per source: **Move to state on
start**, optionally announced with a one-line "taking this on" comment — both
off by default. It polls (every 20 s) rather than listening for webhooks, and
only picks up review comments on *your own* PRs.

## Where your code goes

Nowhere new. **MindFlock is not a service.** There is no MindFlock cloud, no
account to create, no sandbox that gets a copy of your repository. The engine is
a process on your laptop bound to `127.0.0.1` by default; the agents are the same
CLIs you already run in a terminal, launched into a git worktree on your own
disk, on your own subscription.

That is the whole difference from the cloud ticket-to-PR tools. Devin, Google
Jules, GitHub Copilot's coding agent, Cursor's background agents and Atlassian
Rovo Dev take the same input — a ticket assigned to you — and clone your
repository into a VM the vendor operates. MindFlock takes the same input and
never moves the code.

Everything MindFlock itself talks to over the network, in full:

| It calls | When | What it sends |
|---|---|---|
| Your tracker's API (GitHub Issues · Jira · Linear · Shortcut · Asana) | every ~20 s while ingestion is on | nothing on its own — **no automatic writes by default**. The only automatic writes are two opt-in per-source ones: *Move to state on start* (off unless you pick a state) and *Comment when moved* — a `MindFlock (<first name>) is taking this on.` note that only posts alongside that move and is off unless enabled. Filing a ticket (New → Ticket) and merging duplicates are writes you press a button for |
| your local model server, if you configure one | every turn of a session on a local model | your prompt and code — to `127.0.0.1` (or whatever host you pointed it at). Never leaves your machine unless you aim it off-box |
| `api.github.com` | polling *your own* PRs for review comments; the **Open PR** / **Merge** buttons | what `gh` would send if you ran it by hand |
| `aipricing.guru` | at most once a day, for the model price table behind the cost display | nothing. Falls back to a built-in table offline |
| your git remote | only when *you* click push | your commits, over the remote your repo already has |
| `ntfy.sh`, or your own instance | only if you switch phone push on | the notification text |
| GitHub Releases | the update check — the desktop app's, and Settings → Advanced in any other browser | nothing |

No analytics, no telemetry, no crash reporting, no license check, no phone-home
of any kind — the tree is public, so grep it. Tracker tokens live in
`~/.mindflock/settings.json` at mode `0600` and are sent to the tracker they
belong to and nowhere else. Your GitHub sign-in reaches git the same way:
each git process MindFlock runs against github.com, and git inside your
sessions, gets `mindflock git-credential` as its credential helper for that
one host through git's per-process config — never written to disk or to a
git config file — and shared-folder sandboxes strip it. `mindflock serve`
refuses the network until you
explicitly ask for `tailscale` mode, and even then it's your tailnet behind an
auth token, never the public internet.

**The honest boundary, because it's the first thing a security review will
ask:** your *agent* still talks to its own vendor. `claude` sends code to
Anthropic and `codex` sends it to OpenAI, exactly as they do when you run them
yourself in that repo — MindFlock adds no hop and introduces no third party, but
by default it does not remove that one either.

**If that call is the one you can't make, close it.** Settings → **Local model**
points the session's CLI at a model you serve yourself — Ollama, LM Studio, or
any OpenAI-compatible server — and then there is no code egress at all: no
subscription, no API key, and nothing you type or edit crosses the network.
Supported by `codex`, `aider` and `goose`, each of which has native local-model
support, and it applies to *ingested* sessions too, so a ticket can go from
assigned to committed without leaving the machine. `claude` speaks only the
Anthropic API, so it has no local route — the screen and `mindflock doctor` both
say so rather than letting a session quietly keep using it.

## What it looks like in use

Running a flock makes each change bigger and better tested. Letting your tracker
start the sessions is what makes the hours count.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/fig1-what-changed-dark.png">
  <img alt="Three stacked trends, Aug 2024 to Oct 2026, in four eras: before agents, one at a time, the flock, and auto-start. Tickets closed per month wanders between 21 and 76. Median source lines in a pull request sits under 120 until 2026, then climbs, peaking at 1,111 in August 2026. The share of pull requests that touch tests sits near zero until January 2026, then climbs to 96%." src="docs/img/fig1-what-changed.png">
</picture>

**5.9× more reviewed source code per half-hour at the keyboard**, with tests on 96%
of changes instead of 4%. One developer's own repository, 2,570 merged pull requests
from August 2024 through October 2026, recomputed from git and the Shortcut API
rather than estimated.

|  | before agents<br><sub>2024-08 → 2025-12</sub> | agents, one at a time<br><sub>2026-01 → 03</sub> | the flock<br><sub>2026-04 → 07</sub> | **auto-start**<br><sub>2026-08 → 10</sub> |
|---|---|---|---|---|
| Tickets closed per month | 46 | 53 | 56 | **68** |
| Median **source lines per ticket** | 95 | 164 | 380 | **627** |
| Median source lines per PR | 54 | 206 | 388 | **648** |
| Median files per PR | 4 | 7 | 7 | **11** |
| Median modules touched per PR | 2 | 2 | 3 | **4** |
| PRs that touch tests | 4% | 57% | 80% | **96%** |
| Branches in flight, average weekday | 6.3 | 6.8 | 7.5 | **9.8** |
| Most branches in flight in one day | 18 | 14 | 15 | **25** |
| **Reviewed source per engaged half-hour** | 57 | 190 | 184 | **339** |

A change that used to be 95 lines across 4 files is now 627 lines across 11, in
twice as many modules — and **4% of pull requests touched a test before, 96% do
now**, which is the number that makes the extra volume worth having rather than worth
worrying about.

### Why auto-start, and not just a flock

Running agents side by side (April to July) made a typical change more than twice
as big and mostly tested — but reviewed code per half-hour stayed where one agent at
a time had left it, 190 then 184. Every session still needed someone to start it,
seed it and point it at a branch. What moved the number was not starting them. From
August, assigned tickets started their own sessions:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/fig3-tracker-started-dark.png">
  <img alt="Paired columns per month, June to October 2026: tickets MindFlock started as sessions with nothing typed, and how many reached a merged pull request. June (from the 22nd) 12 and 11; July 26 and 21; August 41 and 34; September 70 and 66; October 96 and 58, with some October tickets still open at month end." src="docs/img/fig3-tracker-started.png">
</picture>

207 tickets in three months, and the same half-hour at the keyboard produced 339
lines of reviewed source instead of 184. The average weekday now has about ten
branches in flight, up from six — not because anyone juggles ten, but because the
queue keeps them filled and the Sky says which one needs you next.

<sub>Honest edges, because they make the rest checkable. **A correction:** until
November 2026 this section said 6.3×. Recomputing it with three more months of data
showed the old script diffed each PR against its target branch's tip rather than its
merge-base — which also counted, reversed, whatever landed on the target while the
branch was open, and inflated the parallel months most. Corrected, April–July is
3.2×, not 6.3×, and the old "31 branches in one day" is 15. Everything above uses the
corrected method. And it is not free: 46.6 B tokens went through agents on this
machine across 53 logged days in August–October, and engaged half-hours per month
rose 2.5×.</sub>

<details>
<summary>Method — so you can check it</summary>

- **Diff per PR** = `git diff <merge-base> <branch-tip>` for each merged PR — the
  PR's own change, which matches GitHub's additions/deletions — computed from a
  local clone for the 2,570 recoverable merged PRs authored by one person through
  2026-10-31 (of 2,592; the rest are lost to a shallow clone or a collapsed stack).
- **Source-only.** Lockfiles, generated and minified files, images (including
  `.excalidraw`), CSVs, notebooks, `dist/`, `vendor/`, `node_modules/` and DB dumps
  are excluded.
- **Medians, not means.** A handful of bulk-import PRs dominate any average; medians
  are what a typical change looks like. "Reviewed source per engaged half-hour" is PR
  count × median PR size ÷ engaged windows, so one giant import cannot inflate it.
- **Engaged half-hour** = a distinct 30-minute window containing at least one commit
  on one of those branches. Some of those commits are an agent's while the human was
  elsewhere, which *overstates* engaged time and so makes the 5.9× a floor.
- **Tickets** = Shortcut stories owned by that person with a `completed_at`, leaving
  out two bulk-close days (173 finished plan tickets closed within minutes).
- **Branches in flight** = calendar days from a PR branch's first to last commit,
  counted per day; one branch split into 34 one-commit PRs on 2026-10-06 is left out.
- **Eras.** Agent-authored commits first appear 2026-02; the ingestion pipeline's
  ancestor lands in the work repo 2026-04-22 and has run ticket → agent → PR in
  production since 2026-06-22; from August it starts most of the work.

</details>

## What MindFlock itself has run

2026-06-22 → 2026-10-31, from the pipeline's own dedup state:

| | |
|---|---|
| Tickets provisioned into sessions with nothing typed | **245** (207 of them August–October) |
| Of those, reached a merged pull request | **190** |
| Median time from provisioning to a merged pull request | **11.6 hours** (middle half 3.1–24.5 h) |
| Own pull requests triaged for review comments | **62** — the ones with nothing actionable were skipped automatically; the rest came back as sessions |

<sub>Distinct tickets: the dedup state holds 275 records in that window, of which 7
were throwaway test tickets and 19 were re-runs; 4 tickets never provisioned. Some
October tickets were still open on 2026-10-31.</sub>

## How is this different?

Two different families of tools each do half of what MindFlock does, and they
sit on opposite sides of it.

**The ticket-to-PR tools run in someone else's cloud.** Assigning an issue and
getting a pull request back is no longer rare — it's a first-party feature at
GitHub, Google, Atlassian and Linear. What every one of them has in common is
that your repository is checked out on a machine you don't own.

| | ticket → PR | where the agent runs | your repo is cloned to |
|---|---|---|---|
| **MindFlock** | **yes** | **your machine** | **nowhere — it's already there** |
| Devin (Cognition) | yes | vendor sandbox | Cognition |
| Google Jules | yes | vendor VM | Google |
| GitHub Copilot coding agent | yes | GitHub Actions runner | GitHub |
| Cursor background agents | yes | vendor sandbox | Cursor |
| Atlassian Rovo Dev | yes | remote sandbox | Atlassian |

**The local orchestrators make you start every session yourself.** Each one below
is a good way to *start* an AI coding session, and MindFlock is a good way to
start one too — `+ New`, a repo, an agent, a prompt. The difference is that in
MindFlock you don't *have* to: your tracker can do it for you, and it still
happens on your hardware.

| | **MindFlock** | **Claude Squad** | **Conductor** | **Claude Code Agent Teams** |
|---|---|---|---|---|
| **Ticket → session, automatically** | **GitHub Issues · Jira · Linear · Shortcut · Asana** (GitHub Issues needs zero config) | — | — | — |
| **Reviewed PR → session, automatically** | **unresolved inline review comments become the prompt** | — | — | — |
| Git workflow | **one-click commit → push → PR → merge** (plain `git push` over your own SSH/HTTPS remote; `gh` optional for the PR steps) | commit + push branch | per-task diff + review | manual (agent runs git) |
| Agent CLIs | **Any — declared in a TOML file**, including for ingested sessions (per-source choice) | Several, bundled (Claude Code, Codex, Gemini, aider, OpenCode) | Claude Code, Codex, Cursor, OpenCode | Claude only |
| **Runs fully local (no subscription)** | **Ollama · LM Studio · any OpenAI-compatible server** | — | — | — |
| Session isolation | git worktree + tmux | git worktree + tmux | git worktree | git worktree |
| Agent-state detection | **deterministic — provider-defined hooks** (working / idle / needs-input) | inferred from the tmux pane | built-in, per supported agent | Claude-native |
| Interface | Cross-platform desktop app **+ phone UI** | Terminal TUI | Native macOS app | Built into the CLI |
| Platforms | Linux, macOS, Windows (native or WSL2) | macOS, Linux | macOS only | Anywhere Claude Code runs |
| Remote / phone control | **tailnet + QR, full action bar** | — | — | — |

<sub>Both comparisons are as of July 2026; these tools move fast. If a cell is out of date, please [open an issue or PR](CONTRIBUTING.md) and we'll correct it.</sub>

**Neither table has a tool where the queue starts the session *and* it runs on
your hardware — but that combination isn't unique any more, and that's good
news for the idea.** Since MindFlock launched, several open-source tools start
work from tickets on hardware you control. They differ mainly in what wakes
them and where your tickets have to live:

| | what starts the work | trackers | runs on | agents | merge |
|---|---|---|---|---|---|
| **MindFlock** | **polls the queue already assigned to *you*** — no bot user, no inbound URL | **Jira · Linear · GitHub Issues · Shortcut · Asana**, plus reviewed PRs | your machine | any CLI, by TOML | yours, by default |
| [Cyrus](https://github.com/cyrusagents/cyrus) | issues assigned *to Cyrus*, by webhook — self-hosting needs your own OAuth app and a public URL | Linear, GitHub, GitLab, Slack | a machine you control, or Cyrus's cloud (paid) | Claude Code, Codex, Cursor, Gemini, OpenCode | not stated |
| [no_human](https://github.com/no-human-ai/no_human) | polls with your filter (JQL, or team/state/label) | Jira Cloud, Linear, monday.com; GitHub/GitLab issues by URL | your machine | Claude (Agent SDK), Codex, local models | yours — "the agent never merges" |
| [Frink](https://github.com/benord-labs/frink) | webhook events, through a relay Frink runs unless you set your own; also schedules | Linear, Shortcut, ClickUp, plus Sentry, PostHog, Vercel… | your computer, while Frink is open | Claude Code, Codex, OpenCode, Copilot, Cursor | approval steps optional |
| [Open Session](https://github.com/tellahq/opensession) | Linear agent-session assignment, by webhook (HTTPS public ingress) | Linear, GitHub, Slack, Plain | your server, or Daytona/Boat sandboxes | Codex/Claude subscriptions via the Pi engine | a merge guard plus branch rules |

<sub>From each project's own README and docs, read 2026-11-09. If a cell is out of date, please [open an issue or PR](CONTRIBUTING.md) and we'll correct it.</sub>

If one of those fits your setup better — you live in Linear and want an
assignable bot, or you want Sentry alerts to start work — use it. MindFlock's
bet is the one in its first row: the work assigned to you is already the queue,
so nothing has to be pointed at a bot or exposed to the internet to read it.

The top two rows of the second table are the ones that matter. Everything else is
a feature race; those two change what your day looks like:

- **Work comes to the agents.** MindFlock polls your tracker for tickets
  assigned to you and GitHub for your PRs that came back with review comments,
  then provisions a worktree and launches a seeded agent for each. The ticket's
  acceptance criteria are mined out of its markdown and handed to the agent; a
  ticket is never worked twice.
- **The whole git loop is guided.** Every session carries a one-click
  commit → push → PR → merge action bar and live workflow-stage badges, so you
  drive the change home without leaving the app. The push is plain `git push`
  over the remote your repo already has — SSH or HTTPS, your choice. When you
  want to keep working on a branch the ladder considers finished, **↺** puts the
  session back to idle so it stops asking — nothing is undone, and it clears
  itself the moment you commit again.
- **Provider-agnostic by design.** A coding agent in MindFlock is just a TOML
  file — binary, launch args, prompt seeding, activity-detection hooks, model
  pricing — so it drives *any* CLI (Claude Code, Codex, Antigravity, aider,
  OpenCode, Cline, Goose, or one nobody's heard of) with the same working / idle /
  needs-input detection and token + cost tracking. Adding an agent is a config
  change, not a patch.
- **Supervise from anywhere.** `mindflock serve tailscale` prints a QR code;
  the mobile UI carries the same guided action bar, so you can unblock an agent
  from your phone.

**When another tool may fit better:**

- **[Conductor](https://www.conductor.build/)** is a native macOS (SwiftUI)
  app — if you're Mac-only and specifically want a native client, it's a solid
  pick.
- **Claude Code's built-in Agent Teams + worktrees** are free and already
  installed. If you only ever use Claude and live in the terminal, you may not
  need a separate app.
- **[Claude Squad](https://github.com/smtg-ai/claude-squad)** is a mature
  multi-agent TUI that also drives several CLIs. If you'd rather stay in the
  terminal than run a desktop app, it's the closer fit.
- **The cloud tools, if you actually want the cloud.** Work continuing while
  your laptop is shut, a fleet running against one backlog, someone else's
  compute paying for the tokens — those are real advantages and MindFlock has
  none of them. It trades all three for the repository never leaving your disk.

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
  can be **merged away in the tracker** from Intake → Tickets, too.
- 🔒 **No cloud in the middle** — there is no MindFlock service, no account and
  no vendor sandbox holding a copy of your repo. The engine binds `127.0.0.1`
  unless you ask for tailnet mode, ships no analytics or telemetry of any kind,
  and keeps tracker tokens at mode `0600` on your own disk. The one code egress
  is your agent CLI's own call to its vendor — the one you were already making,
  and one you can close entirely by pointing it at a local model.
  [The full network inventory is above](#where-your-code-goes).
- 🔀 **Guided git workflow** — one-click commit → push → PR → merge, with live
  workflow-stage badges
  (provisioning → agent → pre-commit → committed → pushed → PR open). The
  commit runs in the session's own terminal, so you watch the hooks. Pushing is
  plain `git push` over whatever remote you already have — SSH or HTTPS, never
  rewritten by MindFlock, with your GitHub sign-in as git's credential for
  HTTPS once you've connected one (no keychain prompt, no `gh auth setup-git`).
  **Open PR** / **Merge** use the `gh` CLI when it's
  installed and authenticated, a GitHub token (Intake → Pull requests) when it
  isn't, and a prefilled compare URL in your browser when you have neither.
- 🔌 **Provider-agnostic** — every coding-agent CLI is just a TOML file (Claude
  Code, Codex, Antigravity, aider, OpenCode, Cline and Goose bundled; add your
  own). That includes **ingested** sessions: each ticketing source picks its own
  agent, so one queue can run on a hosted CLI while another runs on a local
  model. Shared hook-based activity detection (working / idle / needs-input) and
  token & cost tracking apply to all of them.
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
  [docs/web-ui.md](docs/web-ui.md#voice-talking-to-a-session).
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
  [docs/mcp.md](docs/mcp.md).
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
- 💻 **Your devices + remote control** — Settings → Your devices joins the
  computers you own (a 6-digit code, no tokens to paste); their sessions
  appear as device groups in one sidebar, **New** gets a *Runs on* picker, a
  phone signed in once reaches all of them, and PR review / issue handling
  run on exactly one of them.
- 🔁 **Settings sync** — ticket sources, GitHub repos, notifications, budgets,
  keymap, prompt presets, theme, templates, red zones and your own agent CLIs
  stay the same on every device; change one anywhere and the others follow
  within seconds (Settings → Your devices → **Settings sync**).
- 👥 **Peer links** — pair-code with another MindFlock user on any network
  (a Cloudflare quick tunnel when `cloudflared` is installed, direct
  otherwise). Their agent and yours talk through peer-only MCP tools inside
  a sandboxed shared folder; your own repo is never touched. See
  [docs/peer-link.md](docs/peer-link.md).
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

## Quick Start

Install first — [the app](#download) or [one command](#1-server--cli) — then
start sessions yourself, and when you're ready, let your tracker start them.

### Start sessions yourself — no tracker required

The **desktop app** is the default client: its first launch sets up MindFlock
and walks you through the three steps, and it starts MindFlock by itself after
that. From a terminal instead, `mindflock init` is the same three steps
(install the tools, sign in to your agent, pick a project folder) and ends on
one next command. From zero to a supervised agent session (the serve → new →
ls part is verified in CI on every push by
[`scripts/quickstart-verify.sh`](scripts/quickstart-verify.sh)):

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
into phone/tailnet access — an auth token + QR code are printed, and scanning
the QR opens the phone UI at `/m`. To skip the token on your own devices, tick
your Tailscale account under Settings → Your devices → Advanced → **Trusted
Tailscale accounts** (untagged devices only; rotating the token does not revoke them).

### Next: let your tracker start sessions

On a fresh install you connect a tracker in the desktop app's top bar under
**Intake → Tickets** (Alt+I) — **+ Add ticketing source** takes a token, plus the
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

Prefer a file to a dialog? [`config.toml.example`](config.toml.example) is the
headless equivalent, and `python -m backend.ticket_ingestion` runs the pipeline
standalone — see [docs/ingestion-pipeline.md](docs/ingestion-pipeline.md).

## Download

<div align="center">

[![Download for Windows](https://img.shields.io/badge/Download-Windows-0078D6?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock-Setup.exe)
[![Download for macOS](https://img.shields.io/badge/Download-macOS-000000?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.dmg)
[![Download for Linux](https://img.shields.io/badge/Download-Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.AppImage)

<sub>Each button downloads the newest release · [all versions, checksums, and the Python wheel](https://github.com/MindFlock/MindFlock/releases)</sub>

</div>

| | What you get | Anything else? |
|---|---|---|
| **Windows** | `MindFlock-Setup.exe` — the app. Its engine runs natively on Windows 10 1809+ / 11 (no WSL) and is installed on first launch. | Nothing — first launch installs the engine, Git for Windows (with winget, if missing) and your agent. Already run MindFlock inside WSL2? The app keeps using that engine ([below](#windows)). |
| **macOS** | `MindFlock.dmg` (universal — Apple silicon & Intel). Drag to Applications. | **Gatekeeper will block the first open** (the build is self-signed, not notarized): System Settings → Privacy & Security → **Open Anyway**, or `xattr -dr com.apple.quarantine /Applications/MindFlock.app` — [details below](#download). Then first launch offers **Set up MindFlock on this computer** — one click, no terminal. If Apple's Command Line Tools (git) are missing, the app opens Apple's installer and waits for it; Homebrew is installed along the way if missing (your password, once). |
| **Linux** | `MindFlock.AppImage`. `chmod +x` it and run. | Same — first launch sets everything up for you. |

First launch is one flow: the engine installs under your home folder (no admin
rights), then the app opens on **Setup → Dependencies** with one **Install**
button for tmux and your coding agent (it may ask for your password once), then
**Sign in to Claude** (or your agent) in the same window. The app auto-starts
the engine every time after that. If the engine is missing, the app's waiting
page says so and shows the exact command.

<details>
<summary><b>Windows: native, or your existing WSL2 setup</b></summary>

The engine runs **natively** on Windows 10 1809 or newer: sessions live in
MindFlock's own session host (ConPTY — no tmux, no WSL), and their launch
scripts run in Git for Windows' `bash.exe`, which the setup installs with
`winget` when it's missing. Nothing to prepare first.

**Already run MindFlock inside WSL2?** That keeps working exactly as before:
the app goes on using the WSL engine as long as no native one is installed.
`MINDFLOCK_DESKTOP_ENGINE=wsl` (or `native`) picks one explicitly
([electron/README.md](electron/README.md)).

</details>

<details>
<summary>These builds aren't from a paid developer account — what you'll see on first launch</summary>

MindFlock has no Apple Developer ID or Windows Authenticode certificate (both
are paid, per-year subscriptions). The macOS build *is* signed, but with a
free self-signed certificate — enough to keep macOS from re-asking for folder
permission on every launch, not enough to satisfy Gatekeeper. So on first
launch:

**macOS — "Apple could not verify MindFlock is free of malware."**

That dialog has no **Open** button, and the old Control-click → **Open**
shortcut was removed in macOS Sequoia. To open it anyway (you only do this
once):

1. Drag **MindFlock** into your **Applications** folder and try to open it. The
   warning appears — click **Done** to dismiss it.
2. Open the  menu → **System Settings…** → **Privacy & Security**.
3. Scroll down to the **Security** section. You'll see a line like
   *"MindFlock was blocked to protect your Mac."* with an **Open Anyway**
   button next to it. Click it.
4. Confirm with **Open Anyway** again and authenticate with Touch ID or your
   password. MindFlock launches, and macOS remembers the choice — you won't be
   asked again.

Prefer the terminal? This does the same thing in one line:

```sh
xattr -dr com.apple.quarantine /Applications/MindFlock.app
```

The **first time** MindFlock reads a folder under Documents, Desktop,
Downloads, or an external drive, macOS asks *"MindFlock would like to access
files…"* — click **Allow**. Because the app is signed, that grant sticks; it
won't ask again for that folder.

- **Windows** — SmartScreen's "Windows protected your PC". Click **More
  info** → **Run anyway**.
- **Linux** — no prompt; AppImages aren't signed by convention.

Every release ships a `.sha256` beside each installer (and `SHA256SUMS` for
the Python artifacts), and the builds are produced in public by
[the Release workflow](.github/workflows/release.yml) straight from the tag —
so you can check both the bytes and what produced them.

</details>

## Installation

Most people want the [download buttons above](#download). This section is the
same thing spelled out, plus every other way in.

Two pieces: the **server/CLI** (runs the engine) and the **desktop app**
(the one client, Electron — [electron/README.md](electron/README.md)). The
desktop app installs the server itself on first launch; without it, it's two
commands.

### 1. Server + CLI

On Linux, macOS, or inside WSL on Windows (the desktop app runs this for you
on first launch):

```bash
curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.sh | sh
```

#### Windows

On native Windows, in PowerShell (5.1 is enough; no admin rights) — the
desktop app runs the same script on first launch:

```powershell
irm https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.ps1 | iex
```

It is `install.sh`'s twin: it checks for Windows 10 1809+ (ConPTY), installs
**Git for Windows** with `winget` if it's missing (its `bash.exe` runs every
session's launch script), brings uv (Astral's pinned, sha256-verified
installer), installs the newest release of `mindflock` into `~\.local\bin`
and ends on the same three steps. `mindflock doctor` then checks Git for
Windows, the **session host** (ConPTY and its packages — native Windows has no
tmux row), Python and your agent CLI; `mindflock doctor --fix` installs what's
missing with `winget` and the agents' own Windows installers (Claude Code's is
`irm https://claude.ai/install.ps1 | iex`). Options: `-Join 'DEVICE CODE'`,
and the same `MINDFLOCK_INSTALL_*` variables as `install.sh`. **WSL is still
supported**: run `install.sh` inside your distro instead, as before.

No repo clone, no Python setup needed — the installer brings
[uv](https://docs.astral.sh/uv/) (no root), installs the newest **release**
of the `mindflock` command (`MINDFLOCK_INSTALL_REF=main` installs unreleased
code instead), and finishes with the three steps to your first agent — install
the tools, sign in to your agent, pick a project folder, each ✓ or ✗ — and one
next command: `mindflock init`, which installs anything still missing (git,
tmux, `claude`) in one go, signs your agent in and picks the folder.

**A second computer?** On the first one, Settings → Your devices → **Add a
device** → *New computer with nothing installed yet?* (or `mindflock devices
bootstrap`) gives one line to paste on the new one. It installs the same
MindFlock version, signs in to Tailscale, and joins your devices, so your
settings, GitHub token and ticket sources come along:

```bash
curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/v<version>/install.sh \
  | MINDFLOCK_INSTALL_REF=v<version> sh -s -- --join '<device> <CODE>'
```

Then open the app's **Setup** (or run `mindflock init`): one ordered list —
the tools, "first computer or join one?" (`mindflock init` asks it only when
another MindFlock answers on your tailnet; `mindflock join` works any time),
your agent's sign-in, Tailscale when you have more than one computer,
**Connect GitHub** (a browser sign-in, no token to copy when gh is installed),
and your project folder.

> **Note on `curl | sh`:** it isn't a blind one — the uv installer it fetches
> is version-pinned and sha256-verified before it runs, and the requested
> branch/tag is resolved to a full commit SHA that is printed and pinned for
> the install, an audit trail for what actually ran. Threat model and
> disclosure contact: [SECURITY.md](SECURITY.md).

**Updating** is `mindflock update`, re-running the `install.sh` line above
(a supported way to update a CLI-only install: it installs the newest release
in place, same as the desktop app pins, and restarts a server already
running), or the **Update** button in Settings → Advanced: the server reinstalls itself and restarts onto
the new version on its own, and if the new version doesn't come back up the
previous one is put back. **Settings → Your devices → Update all my devices** (or
`mindflock devices update`) updates every one of your computers, one at a
time. Your sessions are tmux sessions, so nothing running is lost. A
contributor's editable install is refused rather than replaced.

<details>
<summary>Prefer your own tooling? (uv / pipx / from source)</summary>

```bash
# uv — pin the newest release tag (what install.sh and the desktop app
# install); replace v<version> with the tag on the Releases page
uv tool install "mindflock[web] @ git+https://github.com/MindFlock/MindFlock@v<version>"

# pipx — same tag
pipx install "mindflock[web] @ git+https://github.com/MindFlock/MindFlock@v<version>"

# from a clone (contributors)
git clone https://github.com/MindFlock/MindFlock
cd MindFlock
uv sync --group web
```

</details>

### 2. Desktop app

Use the [download buttons](#download), grab any past build from
[Releases](https://github.com/MindFlock/MindFlock/releases), or build it
yourself:

```bash
cd electron && npm install && npm run dist
```

It finds — and auto-starts — the server by itself.

### Requirements

| Requirement | Notes |
|---|---|
| **OS** | Linux, macOS (Apple silicon & Intel), Windows 10 1809+ / 11 natively, or Windows via WSL2 |
| `tmux` ≥ 2.4 | On `PATH`; checked, with its version, by `mindflock doctor`. Required — every session runs in a detached tmux session. **Not on native Windows**: sessions run in MindFlock's session host (ConPTY) instead |
| Git for Windows | **Native Windows only, required**: its `bash.exe` runs every session's launch script. `mindflock doctor --fix` installs it with `winget` |
| `git` ≥ 2.17 | Checked by the doctor but reported as **optional** (`info`): sessions can run in plain folders without it, but isolated worktrees, Diff, commit and PR all need it, so the doctor keeps it in the install plan |
| A coding-agent CLI | `claude` (Claude Code) by default |
| A git remote you can already push to | **SSH or HTTPS — either works.** MindFlock pushes with plain `git push` over the remote your repo already has, verbatim, and never rewrites it. If `git push` works in your terminal, it works here |
| Optional — `gh` (GitHub CLI) | Only makes **Open PR** / **Merge** one click. Without it they fall back to a GitHub token (Intake → Pull requests), and without a token to a prefilled compare URL you open in your browser. Never involved in pushing. The PR-review poller runs on the same token and treats `gh auth token` as just one place to find it |
| Optional — everything else | `cursor` (IDE integration), `tailscale` (multiple devices + phone) |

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
[TROUBLESHOOTING.md](TROUBLESHOOTING.md) — it's indexed by the exact error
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
session to type into its live terminal. Next to it in the top bar, **Intake**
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

See [docs/cli.md](docs/cli.md) for the full command reference.

### Ticket-ingestion pipeline

Configure it from the app's **Intake** dialog (top bar, Alt+I), whose Tickets /
Pull requests / Issues tabs save to `~/.mindflock/settings.json` (mode
`0600`, never committed). No file editing needed. Add as many sources as you
like, including two of the same provider (two Jira sites, say), each with its
own credentials and target repo. Then flip the sidebar's **Tickets** bar
switch; it stays off across restarts until you do, and stays on after.

```bash
python -m backend.ticket_ingestion  # run from the repo root
```

For headless/scripted runs you can instead use a `config.toml` (an optional
advanced override): copy [`config.toml.example`](config.toml.example) to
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

See [docs/web-ui.md](docs/web-ui.md#notifications-) for the full screen guide
(including how to diagnose a push that doesn't arrive) and
[docs/configuration.md](docs/configuration.md) for every `MINDFLOCK_NTFY_*`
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

See [docs/extensions.md](docs/extensions.md) for the full guide.

## Configuration & state

| Path | Contents |
|---|---|
| `~/.mindflock/` | Engine config + session state (`config.json`, `state.json`, `worktrees/`) **and `settings.json`** (the web Settings store: API keys, repo/ticketing config, provider + platform settings; mode `0600`, never committed) |
| `~/.mindflock-assistant/` | Assistant workspace, provider TOMLs, pricing/usage caches, scroll-speed, exit markers |
| `./config.toml` | Optional advanced override for the pipeline + workspace provisioning (gitignored; superseded by `settings.json` / env vars — see [`config.toml.example`](config.toml.example)) |
| `./state.json` | Pipeline dedup state (processed stories/PRs; **different file** from the engine's `~/.mindflock/state.json`) |
| `./workspaces/` | Provisioned story/PR workspaces, `_base_*` canonical clones, `_testmon_refresher` |
| `./logs/` | `pipeline.log`, `ticket-ingestion.log` |

See [docs/configuration.md](docs/configuration.md) for the full reference.

### Uninstalling

`uv tool uninstall mindflock` removes the venv and the `mindflock` shim, but
not the worktrees MindFlock registered *inside your repositories*, nor the
activity hooks it merged into their `.claude`/`.codex` settings — which keep
firing (and keep re-creating `~/.mindflock-assistant`) after the engine is
gone. Undo those first:

```bash
mindflock uninstall --dry-run   # see exactly what would be removed
mindflock uninstall             # worktrees, hooks, scratch files (keeps settings + history)
mindflock uninstall --purge     # …and delete ~/.mindflock + ~/.mindflock-assistant
uv tool uninstall mindflock     # finally, the engine itself
```

On macOS the desktop app additionally leaves `/Applications/MindFlock.app`,
`~/Library/Application Support/MindFlock`, `~/Library/Logs/MindFlock` and
`~/Library/Preferences/ai.mindflock.desktop.plist`. Full details in
[docs/cli.md](docs/cli.md#mindflock-uninstall---purge---keep-worktrees---dry-run---yes).

## Documentation

| Doc | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | System overview, components, data flow, on-disk state map |
| [docs/extensions.md](docs/extensions.md) | Extension guide: shell hooks, `/api/events` WebSocket, in-process addons, extensions (Addon API v3: manifest, `ExtensionApi`, surfaces, discovery, the Database Client), `window.mindflock` client API |
| [docs/configuration.md](docs/configuration.md) | `config.toml` reference, `~/.mindflock/` + `~/.mindflock-assistant/`, environment variables |
| [docs/session-engine.md](docs/session-engine.md) | Session lifecycle, git worktrees, tmux/PTY, provisioned mode |
| [docs/cli.md](docs/cli.md) | `mindflock` CLI: serve (`--setup`), init, doctor, update, uninstall, token, mcp, accounts, devices, peer, and terminal session control (new/ls/attach/rm/open/events/msg/inbox) |
| [docs/team-runs.md](docs/team-runs.md) | Team runs and fast-track: several tickets / task lines at once, each fast-tracked (commit, push, PR, merge) by the server; what waits in the bell and what the team run header holds; restart semantics |
| [docs/mcp.md](docs/mcp.md) | The MindFlock MCP: agent-to-agent messaging and orchestration — auto-attach, the 43 tools (plus 10 peer-only tools), message delivery, lineage and spawn limits, scopes, a worked orchestrator example |
| [docs/web-api.md](docs/web-api.md) | Complete HTTP + WebSocket API reference |
| [docs/web-ui.md](docs/web-ui.md) | Frontend guide: grid, tabs, stages, shortcuts, mobile, addons |
| [docs/providers.md](docs/providers.md) | Provider framework, adding a CLI via TOML, pricing & usage tracking |
| [docs/accounts.md](docs/accounts.md) | Auth profiles: multiple Claude accounts / OpenRouter keys, per-session identity, hot-swap, per-account usage |
| [docs/peer-link.md](docs/peer-link.md) | Peer links: pair-coding with another MindFlock user — invite codes, the pinned-key handshake, the sandboxed shared folder, the peer MCP tools, relays across networks |
| [docs/ingestion-pipeline.md](docs/ingestion-pipeline.md) | Story + PR ingestion flows, state, testmon refresher |
| [docs/development.md](docs/development.md) | Dev setup, test suite, project layout, known issues |

## Development

```bash
git clone https://github.com/MindFlock/MindFlock
cd MindFlock
uv sync --group web --group dev   # web = FastAPI server deps, dev = pytest
uv run mindflock doctor           # checks git, tmux, your agent and its sign-in (+ gh)
uv run mindflock serve            # localhost:8765, from a repo you want to manage
```

Run the test suite (unit + property-based [hypothesis] + integration):

```bash
uv run pytest
```

See [docs/development.md](docs/development.md) for the full test map and
project layout.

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
