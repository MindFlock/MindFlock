# How MindFlock compares with other tools

> Moved here from the top-level README (2026-12-09) when the README became a
> short feature wall. The text is the README's own; only links were adjusted.
> Start at the [README](../../README.md) or [docs/reference/](index.md).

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

<sub>Both comparisons are as of July 2026; these tools move fast. If a cell is out of date, please [open an issue or PR](../../CONTRIBUTING.md) and we'll correct it.</sub>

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

<sub>From each project's own README and docs, read 2026-11-09. If a cell is out of date, please [open an issue or PR](../../CONTRIBUTING.md) and we'll correct it.</sub>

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
