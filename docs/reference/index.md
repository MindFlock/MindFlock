# MindFlock documentation index

Every doc page, and where each part of the old long README went. For a quick
start, read [first-session.md](../first-session.md); coming from another tool,
[coming-from.md](../coming-from.md). Agents and other tools that read
Markdown can start from [llms.txt](../llms.txt).

## Where the README's sections went

On 2026-12-09 the README became a short feature wall. Nothing was deleted:
each section moved, word for word, to one of these pages (only links were
adjusted, and two dated "Update" notes were added where the text had fallen
behind the code).

| README section | Now in |
|---|---|
| Get started (≈5 min), the demo GIF | still in the [README](../../README.md) |
| What is MindFlock? | [overview.md](overview.md#what-is-mindflock) |
| Where your code goes | [privacy.md](privacy.md#where-your-code-goes) |
| What it looks like in use, Why auto-start, Method | [results.md](results.md#what-it-looks-like-in-use) (the two figures and the headline number also stay in the README) |
| What MindFlock itself has run | [results.md](results.md#what-mindflock-itself-has-run) |
| How is this different? | [comparison.md](comparison.md#how-is-this-different) |
| Features (the full list) | [overview.md](overview.md#features) |
| Quick Start | [usage.md](usage.md#quick-start) |
| Download (buttons, first launch, Windows, unsigned builds) | [install.md](install.md#download) (the buttons also stay in the README) |
| Installation, Requirements | [install.md](install.md#installation) |
| How It Works | [usage.md](usage.md#how-it-works) |
| Usage (server, terminal control, intake, notifications, extensions) | [usage.md](usage.md#usage) |
| Configuration & state | [usage.md](usage.md#configuration--state) |
| Uninstalling | [install.md](install.md#uninstalling) |
| Documentation (this table's old version) | below |
| Development | [install.md](install.md#development) |
| Contributing, License | still in the [README](../../README.md#contributing) |

## Start here

| Doc | Contents |
|---|---|
| [first-session.md](../first-session.md) | A ten-minute first session: exact commands and what you should see |
| [coming-from.md](../coming-from.md) | Coming from Conductor, Claude Squad or Orca: how the concepts map, opening the worktrees you already have |
| [overview.md](overview.md) | What MindFlock is, and the full feature list |
| [install.md](install.md) | Every way to install, requirements, updating, uninstalling |
| [usage.md](usage.md) | Running the server, the terminal commands, intake, notifications, extensions, files on disk |
| [privacy.md](privacy.md) | Everything MindFlock sends over the network, and the local-model route |
| [results.md](results.md) | The measured results and the method |
| [comparison.md](comparison.md) | How MindFlock compares with other tools |

## Reference

The table the README used to carry, plus the pages it did not list.

| Doc | Contents |
|---|---|
| [architecture.md](../architecture.md) | System overview, components, data flow, on-disk state map |
| [extensions.md](../extensions.md) | Extension guide: shell hooks, `/api/events` WebSocket, in-process addons, extensions (Addon API v3: manifest, `ExtensionApi`, surfaces, discovery, the Database Client), `window.mindflock` client API |
| [configuration.md](../configuration.md) | `config.toml` reference, `~/.mindflock/` + `~/.mindflock-assistant/`, environment variables |
| [session-engine.md](../session-engine.md) | Session lifecycle, git worktrees, tmux/PTY, provisioned mode |
| [cli.md](../cli.md) | `mindflock` CLI: serve (`--setup`), init, doctor, update, uninstall, token, mcp, accounts, devices, peer, and terminal session control (new/ls/attach/rm/open/events/msg/inbox) |
| [team-runs.md](../team-runs.md) | Team runs and fast-track: several tickets / task lines at once, each fast-tracked (commit, push, PR, merge) by the server; what waits in the bell and what the team run header holds; restart semantics |
| [mcp.md](../mcp.md) | The MindFlock MCP: agent-to-agent messaging and orchestration — auto-attach, the 52 tools (plus 10 peer-only tools), message delivery, lineage and spawn limits, scopes, a worked orchestrator example |
| [web-api.md](../web-api.md) | Complete HTTP + WebSocket API reference |
| [web-ui.md](../web-ui.md) | Frontend guide: grid, tabs, stages, shortcuts, mobile, addons |
| [providers.md](../providers.md) | Provider framework, adding a CLI via TOML, pricing & usage tracking |
| [accounts.md](../accounts.md) | Auth profiles: multiple Claude accounts / OpenRouter keys, per-session identity, hot-swap, per-account usage |
| [peer-link.md](../peer-link.md) | Peer links: pair-coding with another MindFlock user — invite codes, the pinned-key handshake, the sandboxed shared folder, the peer MCP tools, relays across networks |
| [ingestion-pipeline.md](../ingestion-pipeline.md) | Story + PR ingestion flows, state, testmon refresher |
| [development.md](../development.md) | Dev setup, test suite, project layout, known issues |
| [flights.md](../flights.md) | Routes: the stops work goes through until it is merged, saved routes, and the contract the code is built on |
| [vocabulary.md](../vocabulary.md) | The words the UI and docs use (session, route, stop, Needs you, Goes as far as) |
| [ui-rules.md](../ui-rules.md) | Short rules for changing the UI: feedback by duration, honest copy, quiet Cancel, a review rubric |
| [devices.md](../devices.md) · [devices-anywhere.md](../devices-anywhere.md) | Your devices, your phone and other people; reaching your devices without Tailscale |
| [people.md](../people.md) | Who is behind a server's credentials, and what each person may do |
| [followups.md](../followups.md) | Follow-ups: a change plus the question to check about it later |
| [epics.md](../epics.md) | A Shortcut epic with one lead agent |
| [voice-assistant.md](../voice-assistant.md) · [voice-wake.md](../voice-wake.md) | Talking to MindFlock itself; the wake word |
| [windows.md](../windows.md) | Native Windows: ConPTY sessions and Git for Windows, no WSL |
| [desktop-updates.md](../desktop-updates.md) · [desktop-update-test.md](../desktop-update-test.md) | How the desktop app updates itself; the manual check |
| [schemas/](../schemas/) | JSON Schemas for a provider TOML and an extension manifest, generated from the code by `scripts/gen_schemas.py` |

Design notes kept for the record: [behaviors.md](../behaviors.md),
[flights-loop-agent.md](../flights-loop-agent.md),
[flights-loop-agent-sky.md](../flights-loop-agent-sky.md),
[flights-reopen.md](../flights-reopen.md),
[pr-review-rounds.md](../pr-review-rounds.md),
[queue-waits-on-workers.md](../queue-waits-on-workers.md).

## Reading the docs as a site

`uv run python scripts/build_docs_site.py` turns these pages into plain HTML
under `build/docs-site/` (not committed; light and dark follow your system),
with each page's raw Markdown beside it and an `llms.txt` at the root. It
uses only Python's standard library, and the result has no scripts and no
trackers. Open `build/docs-site/index.html` in a browser.
