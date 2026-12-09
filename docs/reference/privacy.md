# Where your code goes

> Moved here from the top-level README (2026-12-09) when the README became a
> short feature wall. The text is the README's own; only links were adjusted.
> Start at the [README](../../README.md) or [docs/reference/](index.md).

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
