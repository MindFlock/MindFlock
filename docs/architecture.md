# Architecture

MindFlock is three cooperating layers over one core idea: **a session = a git
worktree + a tmux session running a coding agent**, all observable and steerable
from a browser. In the UI's words (docs/vocabulary.md): each session is one agent
working on its own branch, its **route** is the stops the work goes through until
it is merged, and the **Overview** shows every route at once and what needs you.

```
┌─────────────────────────────────────────────────────────────────────────┐
│ Clients                                                                 │
│   browser SPA (static/app.js) · mobile UI (/m) · Electron desktop app   │
│   mindflock CLI (serve/doctor + new/ls/attach/rm/open/events/msg/inbox) │
│   MindFlock MCP (backend/mcp, stdio) — started by each session's agent  │
│     CLI, so agents list/message/spawn/steer each other over the API     │
└──────────────┬────────────────────────────────────────┬─────────────────┘
               │ REST (poll /api/instances every 4s)    │ WebSockets (PTY bytes,
               │ + token/tailnet auth (core/auth.py)    │  /api/events bus)
┌──────────────▼────────────────────────────────────────▼─────────────────┐
│ Web server (backend.web.server — FastAPI)                             │
│   routes · stage detection (git_ops) · terminal bridge (pump_pty)       │
│   event bus (core/events.py) · prompt queue · PR auto-review            │
│   lineage + mailbox delivery lane (core/lineage.py, core/mailbox.py)    │
│   remote-device proxy (core/remote.py, tailnet) · settings sync         │
│   peer links (backend/peer: invites, pinned-key TLS, sandboxed share)  │
│   addons: mindflock (pipeline) · assistant · settings · doctor ·        │
│           connections · templates · notify · fleet · onboarding ·       │
│           dbclient · traffic                                            │
└──────────────┬───────────────────────────────────────────────────────────┘
               │ in-process (core/engine.py singleton)
┌──────────────▼───────────────────────────────────────────────────────────┐
│ Session engine (backend.session / config / cmd / log / providers)      │
│   Instance lifecycle · git worktrees · tmux+PTY · workspace provisioning │
│   provider resolution (claude · codex · antigravity · aider · opencode · │
│   cline · goose · user TOMLs)                                            │
└──────────────┬───────────────────────────────────────────────────────────┘
               │ shells out to
        git · tmux · uv · agent CLIs · IDEs (cursor/code/…) · gh (optional)
```

The **ingestion pipeline** (`backend.ticket_ingestion`) is a separate process that
feeds the same engine state: it polls the configured ticketing provider
(Jira, Linear, GitHub Issues, Shortcut, or Asana) and GitHub PRs and creates
sessions, which the web server's 4-second reload loop then adopts into the Terminals view (formerly the Grid).

## Components

### Session engine (`backend/session`, `config`, `cmd`, `log`)

Responsibilities:

- **`Instance`** (`session/instance.py`) — one session's full lifecycle:
  `Start` → running; `Pause` (remove worktree, keep branch); `Resume`
  (recreate worktree, re-provision); `Kill` (tear down tmux + worktree).
- **Git worktrees** (`session/git/`) — worktree creation under
  `~/.mindflock/worktrees/`, branch naming, diff-vs-base computation, commit/push.
- **tmux** (`session/tmux/`) — every session is a tmux session named
  `mindflock_<sanitized-title>`, attached through a PTY (`ptyprocess`).
- **Provisioned mode** (`session/provisioned.py`) — opt-in heavyweight provisioning
  for the configured repo **or any local repo**: canonical per-repo base clone
  (`_base_<slug>`), `uv sync`, pre-commit install,
  warm testmon seed, launcher script with crash-resume. See
  [session-engine.md](session-engine.md).
- **Config/state** (`config/`) — `~/.mindflock/config.json` + `state.json`
  (instances are embedded in `state.json`).
- **`cmd`** — a Go-style command executor (`run()` returns an error or `None`),
  mockable in tests. **`log`** — Go-style logger writing `{tempdir}/mindflock.log`.

### Providers (`backend/providers`)

Everything CLI-specific — launch command, resume flags, trust-prompt detection,
idle/waiting classification, token telemetry — lives behind a provider
interface so the engine and web server can't drift. `claude` is the default;
`codex`, `antigravity`, `aider`, `opencode`, `cline`, and `goose` are bundled
(codex/antigravity with dedicated subclasses for live usage telemetry, the rest
as data-only configs); new CLIs can be added with a TOML file, zero Python.
Also home to `pricing.py` (model $ rates, cached daily), `usage_history.py`
(rolling day/week/month/year token+cost totals scanned from agent transcripts;
its per-transcript parse memo — mtime, size, inode, offset — is saved to
`usage-parse-cache.json`, so a restart and a grown transcript re-read only new
bytes, see [providers.md](providers.md)),
`usage_limits.py`, and the per-provider live usage-window clients
(`claude_usage_api.py`, `codex_usage_api.py`, `antigravity_usage_api.py`).
`claude_background.py` is a `/proc` sub-probe of Claude's activity: when the
live `claude agents --json` signal says busy but the Stop hook says the turn
ended, it classifies the background jobs the agent left running, caches the
result per tmux session, and the server surfaces it as each row's `background`
field (via `BaseProvider.background_jobs`, which never scans by itself).
See [providers.md](providers.md).

### Web server (`backend/web`)

FastAPI app `backend.web.server:app`. Key pieces:

- **`core/engine.py`** — process-wide `Engine` singleton wrapping config + state +
  the in-memory instance map. `save()` merges with on-disk state so it never
  clobbers sessions created by another process (the pipeline). A 4s reload loop
  adopts externally-created sessions with `attach=False` (no server-side PTY until
  a browser connects); the loop re-reads/parses `state.json` only when its
  `fsutil.stat_sig` changes (mtime, size, inode, and while the file is too
  new to tell a same-tick rewrite apart, a hash of its bytes), while deletion
  tombstones are still applied to in-memory instances every tick.
- **`core/terminal.py`** — the one PTY↔WebSocket bridge (`pump_pty`), tmux attach
  spawning, exit-marker bookkeeping (distinguishes clean quit from crash so a
  restart can `--continue`), and the tmux scroll-speed binding.
  `core/guest_terminal.py` is the other half for terminals someone else types
  into (guest links, peers): a read-only attach plus `send-keys -l` into the
  pane — see [session-engine.md](session-engine.md#other-peoples-keystrokes).
- **`core/git_ops.py`** — pure git queries (dirty? commits beyond base? upstream?
  origin SHA?) used to compute each session's **workflow stage**:
  `provisioning → agent → pre-commit → committed → pushed → PR open → merged`
  (+ `pre-commit ✗` on hook failure). The `pushed` transition is also the
  fallback trigger for a Verify checklist (`_ensure_test_plan`), idempotent per
  (session, branch) and per (repo, branch) across sessions — see
  [web-api.md](web-api.md#verify--checklists-for-what-shipped).
- **`core/events.py`** — the server-side session event bus: `session.*` events
  broadcast over `WS /api/events`, delivered to in-process addons via
  `AppContext.subscribe`, and to user shell hooks under `~/.mindflock/hooks/`.
  Note the asymmetry: websocket clients and shell hooks are decoupled from the
  emitter, but `subscribe` callbacks run **synchronously on the emitting thread**,
  so every subscriber is on `emit()`'s critical path and must neither block nor
  raise. Anything slow gets offloaded — `ntfy.publish_soon` is the reference
  pattern, handing its HTTP call to the server loop via the same trampoline
  `EventBus._dispatch_hooks` uses for shell hooks.
- **`core/ntfy.py`** — the optional [ntfy](https://ntfy.sh) push channel: the
  transport (JSON publish, rate cap, last-result reporting) behind the notify
  addon's server-side bus subscriber, so a "Needs you" reaches a phone
  with no browser tab open. Off until configured; see
  [web-ui.md](web-ui.md#notifications-).
- **Voice** — talking to a session from the phone page
  ([web-ui.md](web-ui.md#voice-talking-to-a-session)). The session writes
  its own spoken line: every prompt sent with `say: true` (a dictated one
  whose reply will be spoken) carries one instruction asking for a final
  `Say:` line, and the CLI's `Stop` hook files the reply beside the activity
  marker. `core/state_events.ReplyWatch` notices the file landing (one
  directory `stat` per poll, debounced per session, a 1 s rescan fallback for
  coarse-mtime mounts, a first-scan baseline so replies already on disk are
  never announced) and `server._reply_watch_loop` republishes just that
  session's turn-end fields through `_emit_state_changes` — the reply is
  spoken ~0.1 s after the turn ends, not on the next 4 s tick.
  Its sibling `core/state_events.DialogWatch` does the same for a dialog
  appearing or leaving: `server._dialog_watch_loop` (0.1 s) stats the hook
  marker of each session published `working` and captures the screens of
  those whose CLI has a dialog parser (0.3 s; `clarify` rows 1 s; all of a
  poll's captures in one tmux client, at most 8, re-parsed only when the
  text's hash moves, backed off under load or memory pressure), and
  `_republish_dialog` patches `activity` / `asking` into the row — a
  dialog reaches the row in ~0.05–0.3 s instead of up to 4 s, and a
  confirmed second sighting (`screen-stable`, an authoritative source)
  sends its `activity_changed` past the settle. Idle rows are never
  captured.
  **`core/spoken.py`** is the pure text
  side — the instruction, `extract_say`, the markdown stripper, the digest
  fallback, `has_question`, and one mtime-cached reader of the reply file —
  serving the `spoken` record (`{say, source, has_question, ts}`) that the
  `last_say` row field, the `say` keys on `session.activity_changed` (idle)
  and `session.turn_ended` (deduped per channel in `core/state_events.py`),
  the `say` output view and the voice routes all share. **`core/voice.py`**
  is the per-session voice files: the conversation marker `.on` and the
  one-shot `.next` a `say: true` prompt arms — **files** under
  `~/.mindflock-assistant/.voice/<tmux session>` because the CLI's own
  `UserPromptSubmit` hook must see the request at fire time with no server
  round trip (it deletes `.next` once read). **`core/asking.py`** is the
  first-class "it is asking you something" signal: the instance rows'
  `asking` (`{kind: "dialog"|"question", text, ts, dialog_id, parsed,
  source}`) — a dialog off the screen the activity probe already captured
  (`agent_state.last_screen`), or a question the newest reply ENDS with
  (`question_in`: the reply file, else the provider's `last_assistant_text`,
  else the paragraph above the input prompt), cleared by any input and by
  `POST /asking/dismiss`. `state_events` emits `session.question` once per
  such reply (seeded on first sighting, so a restart stays quiet) and adds
  `question` to the idle / turn-end data; `GET /dialog` serves it as
  `kind: "question"`, the outbox lists it, the voice router reads it, and the
  notify addon's `needs_input` rule pushes it. **`routes/voice.py`** turns
  them into `GET/POST /api/instances/{title}/voice`, `…/voice/condense`
  (the one headless model call, only when a listener asks) and the view;
  `server._voice_suffix` types the instruction after a prompt for CLIs whose
  hooks can't inject it. **`core/voice_actions.py`** mints the single-use,
  ten-minute capability tokens behind a dialog push's Yes button
  (`POST /api/notify/act/<token>`, the notify addon's one public route) so
  no standing credential ever reaches the ntfy server or a lock screen,
  and keeps each session's last answer (`answered_at`), stamped by
  `/answer` and by a settling key typed straight into a dialog's pane — the
  terminal socket or a `/send` (`agent_io.settling_input`,
  `server._note_pane_input`) — so a voice phrase begun before it never
  answers the next dialog. The desktop mic's dictation never goes down the
  terminal socket: every batch of keys is a gated
  `/send {"voice": true, "submit": false, "erase", "text"}`
  (`server._dictate_on_agent` → `agent_io.send_dictation`, one tmux call),
  refused with 409 `in_dialog` when the screen read at send time shows a
  dialog.
  **`core/speech.py`** + **`routes/speech.py`** are the optional server
  speech (`GET /api/voice`, `POST /api/voice/transcribe`, `…/speak`,
  `…/clear-key`): an `openai`-compatible host or lazily imported local
  models (faster-whisper, piper; `uv sync --group voice`) behind the memory
  guard — local recognition's two whisper models (one-shot `small`, a faster
  streaming `base.en`) loaded only while a listening mode is on (the
  standby's lease, `POST /api/voice/listen`, or a phrase's stream) and
  resident while a lease lasts, a piper voice unloaded after 30 idle
  minutes — the voice at boot only with "Read everything" on and on
  fetches without `?warm=0` (every client sends `warm=0` unless something
  will be said soon — Voice Lab starts on first use and stops after 10 idle
  minutes; dictation never wakes it) (`speech.warm_in_background`; a local OpenAI-compatible voice
  host gets one throwaway synthesis). A line the
  voice host cannot say in its queue-aware budget falls back to piper, one
  voice per reply (`speech.TtsChain`); only a DEAD host (refused, reset,
  5xx, no audio, hung) is marked down and re-checked by a background probe,
  a merely slow one stays healthy, and a serial host (Voice Lab's F5) gets
  our requests one at a time through a lane per host; session names and
  fixed confirmations are pre-synthesised into a pinned cache while the
  voice is idle (`routes/speech.Prewarm`), as low-priority lines every real
  line overtakes. The two whisper tiers
  are scheduled one job per model with the accurate pass first and every
  wait bounded (`speech_stream.Lane`), split the cores between them
  (`speech.whisper_threads`), and the fast tier pads its encoder input to
  10 s instead of 30 s. The
  streaming recogniser's accurate pass is biased towards the voice words,
  the open sessions' titles and a MindFlock vocabulary
  (`speech.recognition_hints`); for the titles `speech.session_titles`
  reads `backend.web.server.ENGINE` through a guarded lazy import — the one
  place `core/` reaches back into `server.py` (`[]` without a server, so
  tests and the bench import it bare). See
  [web-api.md](web-api.md#voice-talking-to-a-session-from-the-phone) and
  [providers.md](providers.md#activity-signal-activity_markerspy).
- **`core/auth.py`** — shared bearer-token ASGI middleware gating HTTP + websockets
  whenever the server is exposed beyond localhost (cookie / header / `?token=`,
  QR deep-link for the mobile page). Untagged devices owned by a trusted
  Tailscale login skip the token (opt-in, `general.tailnet_trusted_logins`).
- **`core/tailnet_trust.py`** — that Tailscale-login trust: `tailscale whois`
  per peer IP (cached 60 s), the Linux `/proc/net/tcp` loopback-owner check
  for `tailscale serve` traffic, and `PeerCaptureMiddleware`. Middleware order,
  outermost first: `PeerCaptureMiddleware` → `AuthMiddleware` →
  `RemoteProxyMiddleware` → GZip → routes. `PeerCaptureMiddleware` saves the
  raw transport peer in `scope["mf_peer"]`, then applies uvicorn's
  `ProxyHeadersMiddleware` itself (`FORWARDED_ALLOW_IPS`, default
  `127.0.0.1`), which is why `run.py` starts uvicorn with
  `proxy_headers=False`. A launch path that keeps uvicorn's default (bare
  `uvicorn backend.web.server:app`) rewrites the peer first, so tailnet trust
  fails closed there: every request falls back to the token.
- **`core/remote.py`** — tailnet multi-device control: discovers other MindFlock
  servers via `tailscale status`, namespaces their sessions `<device>::<title>`,
  and proxies every per-session route to the owning device (gated by the
  `general.remote_control` setting, tokens in `~/.mindflock/remote_devices.json`).
- **`core/tailnet_mtu.py`** — the tailnet MSS clamp. Tailscale adds up to 80
  bytes (WireGuard + UDP + an outer IPv6 header) to every tunnel packet, so a
  `tailscale0` at its default MTU 1280 doesn't fit on an adapter whose own MTU
  is 1280 (WSL2's NAT'd `eth0` is a measured case). With no path-MTU feedback
  through the NAT the oversized packets just vanish: other devices see this
  one (`/api/remote/hello` is small) but time out loading its sessions
  (`/api/instances` isn't). On Linux, when the tunnel MTU + 80 exceeds the
  MTU of the default-route interface, `run.py` sets `TCP_MAXSEG` (underlay −
  120, floor 536; 20 less on IPv6) on the tailnet listening sockets before
  uvicorn listens, which the kernel copies to every accepted connection, and
  `core/remote.py`'s shared aiohttp session clamps its own tailnet
  connections the same way (a `TCPConnector` `socket_factory`). Loopback is
  never clamped; a single `0.0.0.0` bind (the fallbacks) isn't either.
  `MINDFLOCK_TAILNET_MSS` turns it off or forces a value, and `mindflock
  doctor` (`tailnet-mtu`) names the machine-wide fix — lowering the tunnel
  MTU to underlay − 80 (below 1280 the kernel drops IPv6 on `tailscale0`;
  the IPv4 tailnet address keeps working).
- **`core/shared_link.py`** — the shared phone link: advertises this device
  as a host of one Tailscale Service (`general.shared_link`) so the phone's
  `/m` URL names no machine and opens on whichever device is up; withdrawn on
  clean shutdown. Sign-in carries across devices through `core/auth.py`'s
  cookie-per-token scheme.
- **`core/flights.py` + `core/flight_driver.py`** — Flights
  ([flights.md](flights.md)): plans (rows of steps) and flights (one run of a
  plan bound to one session), driven by a 5 s loop in the lifespan beside the
  autopilot's plus bus taps. Every Incoming work (formerly Intake) start path (the three force-start
  routes, the pipeline's auto-start in its own process) arms a flight on the
  deterministic title before the session exists; scheduled plans fire from
  `core/template_schedule.py`'s loop (the templates' loop, its own run record).
- **`core/prompt_queue.py`** — per-session FIFO of prompts drained into idle
  agents by a background loop (self-driving runs; state in
  `~/.mindflock/prompt_queues.json`).
- **`core/mailbox.py`** — the inter-agent mailbox (`~/.mindflock/mailbox.json`,
  keyed by recipient title). A message reaches its recipient **exactly once**:
  either the delivery lane types it into the agent pane, or the recipient
  fetches it from its inbox, whichever comes first, decided under one lock.
  Several processes write the file (co-running servers, and every MCP process
  through the API), so it carries a sidecar `fcntl.flock`, atomic writes and
  mtime-cached reads. The lane, `server._drain_mailboxes`, is a pass in the
  prompt-queue drain loop, **not** the queue itself. It types at most one
  message per recipient per pass, only into a stably idle agent that still
  holds its pane (an agent CLI in the pane's process tree, not a shell it quit
  to). It never boots one, never types into a dialog or limit screen, lets the
  user's queued prompts go first, holds while a long-poll is open on that
  inbox, and waits while a person has typed in that session in the last 45 s.
  Every typer into a pane shares one lock per tmux session
  (`agent_sessions._typing_lock`), so a message can't merge into a queued
  prompt. Hop and
  rate limits hold a runaway ping-pong in the inbox. The delivery text (one
  sanitized line plus a provider-aware reply hint) is rendered here too, so
  the exact bytes an agent sees are unit-testable. See
  [mcp.md](mcp.md#messages).
- **`core/lineage.py`** — `parent`/`spawned` session lineage: parent-chain
  walks, the spawn limits (`MINDFLOCK_MAX_CHILDREN` / `_SPAWN_DEPTH` /
  `_SPAWNED`, read per request, checked at create and, for children and depth,
  on adoption), `base_ref` validation, and the create-time "branch already
  exists" probe that turns a doomed background start into a 409.
  All of it is pure functions over the instances map. Every exit from
  `ENGINE.instances` funnels through `server._on_session_removed`, which
  orphans the session's children and runs `_SESSION_REMOVED_HOOKS` (the
  mailbox drop and the MCP run-file delete). That includes the engine's own
  tombstone convergence, via `Engine.add_removal_listener`. A per-tick sweep
  backstops dangling parents. **`core/agent_io.py`** holds the
  `/output` views and `/answer` key handling.
- **`core/session_plan.py`** — one headless model turn behind
  `POST /api/session-plan`, turning a sentence into the New Session form's own
  fields. **Creates nothing.** The folder menu is walked *server-side* (the
  shared `server._recent_repo_paths` ladder plus a few name lookups) and
  rendered home-relative, and the model answers with the **number** of a row —
  so no model text ever becomes a filesystem path, and an out-of-range number is
  an error rather than a clamp. See
  [web-api.md](web-api.md#post-apisession-plan--200).
- **`core/ticket_draft.py`** — the ticket twin of `session_plan`: one headless
  model turn behind `POST /api/tickets/compose` that turns a sentence into a
  title, a description and acceptance criteria (`TIMEOUT_DRAFT` 75 s). **Files
  nothing, anywhere** — that is `ticket_compose`'s job, and the split is what
  lets a failed file still hand the drafted text back. Runs with cwd `$HOME`
  rather than the server's, so no repo's `AGENTS.md` reaches a prompt whose
  answer is parsed. The description it emits is *rendered*, not forwarded: a
  deliberately narrow grammar (paragraphs, one `## Acceptance Criteria`
  heading, `-` bullets) that two non-defensive readers downstream depend on —
  the pipeline's criteria miner and Jira's ADF translator.
- **`core/ticket_compose.py`** — the source listing (`GET /api/tickets/sources`)
  and the feature's single operation: draft → file → return the link. Refuses
  to report success without an `app_url`, and carries the draft back on
  failure. See
  [web-api.md](web-api.md#post-apiticketscompose).
- **`core/self_update.py`** — the server replacing itself: `uv tool install
  --force` over the tool venv this process is running out of, spawned
  **detached** so it outlives the restart, with progress in a **file**
  (`<config dir>/update.json`) rather than this process's memory so a client
  polling across the restart still learns the outcome. A development
  checkout never gets the installer: **`core/dev_update.py`** fast-forwards
  its own default branch instead (clean tree, not diverged), refreshes the
  editable install without removing packages, and moves the branch back with
  `git reset --keep` when the new code doesn't come up. Behind
  `/api/update/*` and Settings → Updates. `updates.mode` (auto · ask · off)
  says how a machine takes new versions; **`core/update_watch.py`** is the
  loop that detects them, installs by itself in `auto` (restarting when
  nobody is typing), announces in `ask`, and reports `update.installing` /
  `update.done` / `update.failed` once each.
- **`core/pr_review.py`** — the forced-PR-review path behind Incoming work → Pull
  requests: lists open PRs into **every** base branch (with why auto-review
  did/didn't take them — a base the repo's card doesn't watch is one of those
  reasons, not a filter, so the row stays force-reviewable) and can start a
  review session in-process, on the CLI that repo's card asks for
  (`review_agent` → `PipelineConfig.pr_agent`).
- **`_cached_fanout` (in `server.py`)** — the one place stale-while-revalidate
  caching lives, shared by the three Intake-panel routes (`/api/tickets`,
  `/api/github/prs`, `/api/github/issues`). Each is an upstream fan-out the
  panels poll while open, so a payload is fresh for `_FANOUT_TTL` (20 s), then
  served *stale* for up to `_FANOUT_MAX_STALE` (5 min) with `stale: true` while
  `_schedule_fanout_refresh` sweeps in a single-flight background task — the
  request never waits on GitHub/the ticket sources, and a failed sweep leaves
  the last known list in place instead of emptying the panel. Two guards keep a
  sick upstream from being hit hardest: a failure starts a
  `_FANOUT_ERROR_BACKOFF` (30 s) during which reads still report `stale` but arm
  no sweep — otherwise the client's re-poll would re-arm one every couple of
  seconds for the whole stale window — and each sweep is bounded by
  `_FANOUT_SWEEP_TIMEOUT` (60 s), so a hung `git ls-remote` can't hold the
  single-flight slot and freeze that panel's list. Remaining sharp edge: the
  tasks are untracked at lifespan shutdown (fire-and-forget). See
  [web-api.md](web-api.md#assigned-tickets-pr-auto-review--issue-handling).
- **Per-tick housekeeping** — `_instances_tick` runs two bounded sweeps against
  the live title list, each swallowing its own exceptions so housekeeping can
  never fail a tick: `_stage_reset.prune` (the ↺ display pins) and
  `_prune_session_state` (the per-title probe/rolling state). The second is the
  backstop for removals that never reach a route — a workspace deleted from
  Settings, a tombstone converged from another MindFlock — now that dropping a
  record is no longer a side effect of an offline poll or of `_forget_probes`,
  both of which destroyed live sessions' work evidence.
- **The rest of `core/`** — `server.py` keeps only the app assembly, the
  routes, and the always-on background loops (among them `_reply_watch_loop`,
  50 ms, and its `_republish_reply` — the cheap counterpart of
  `_republish_session`: it drops the activity/asking/last_turn/last_say probe
  memos and patches the published row, never recomputing git state; the
  watcher itself, `ReplyWatch`, lives in `state_events` — and
  `_dialog_watch_loop`, 100 ms, whose `_republish_dialog` shares that body,
  `_republish_fast`, over `state_events.DialogWatch`); every other helper cluster is a
  focused module: `agent_sessions` (tmux ensure/send/kill for the agent+shell
  panes), `agent_state` (working/clarify/idle/offline detection — and the
  *provenance* behind it: every classification layer stamps a per-title rolling
  record keyed to the tmux incarnation, exposing `state_since` (what
  `/api/instances`' `activity_since` publishes), `worked_at` ("we watched this
  agent work in the session running now") and `claim_work()`, the atomic
  read-and-clear `server._note_turn_boundary` spends to emit
  `session.turn_ended` exactly once per observed work cycle), `snapshot`
  (per-session JSON descriptors + diff stat), `session_stats` (token/cost
  telemetry + transcript history), `budget` (cost guardrail + input lock),
  `usage_api` (/api/usage provider descriptors), `mobile_access` (tailnet
  URLs/QR/banner), `plain_repo` (base-folder selection), `workspaces` (roots,
  the disk scan itself — `scan_workspaces`, lifted out of the route, so
  `server.list_workspaces` is now a thin wrapper and the scanning logic has one
  home — classification, guarded deletion, the merged Recently-closed row list
  (`recent_rows`, `last_used`; its old unused-worktree sweep went: one age
  rule, Settings › Disk cleanup's), `recently_closed` (reopen/Ctrl+Z store),
  `uploads` (paste retention — pruned **per directory** to the newest
  `_PASTE_KEEP` files, so a session's `.mindflock_pastes/` and the global
  `~/.mindflock/pastes` age out independently; the global bucket is fed by the
  phone UI *and* the Assistant window, whose drops can therefore evict older
  workspace-less pastes), `system_logs` (log tails), `cursor_windows`,
  `ide_launch`, `ports`, `window_refresh`, `worktree_setup`, `stage_reset` (the
  guided ladder's ↺ display pin — in-memory, pruned against the live titles) and
  `reopen` (does an intake item still have a workspace on this machine). Both
  obey convention (1) below: their routes (`/reset-stage`, `/api/intake/reopen`)
  live in `server.py`. Two load-bearing conventions keep this decomposition
  black-box-equivalent — hold them when extracting more: **(1) no routes in
  `core/`** — every handler is an `@app` route in `server.py` or lives in a
  route-group module `backend/web/routes/<name>.py` (a module-level `router`
  that `server.py` `include_router`s at the position the routes used to hold,
  since route order decides path matching); the core modules are pure helpers.
  **(2) re-import for the monkeypatch seam** — a core module
  calls back through the server namespace (`_server()._foo(...)`) for anything
  tests monkeypatch, and `server.py` re-imports the module's names, so
  `monkeypatch.setattr(server, "_foo", …)` works no matter where `_foo` lives.
- **Startup `PATH` enrichment** (`backend.pathenv`) — the server `lifespan`
  runs `pathenv.ensure_enriched()` (on a worker thread) **once before serving
  any request**. A GUI-launched backend (Electron, a `.desktop` file,
  `launchd`/systemd) inherits a minimal `PATH` — it never sources the user's
  shell profile — so install detection (Settings → Agents) and every CLI the
  server later spawns would miss tools that work fine in the terminal. The fix
  probes the user's login+interactive shell (`$SHELL -ilc env`, 4 s timeout,
  delimiter-framed parse) and unions its `PATH` plus well-known per-user bin dirs
  (`~/.local/bin`, `~/.cargo/bin`, Homebrew, nvm/asdf shims, …) into
  `os.environ['PATH']`. It is idempotent, `lru_cache`d, never raises, and only
  *adds* directories (existing entries keep priority), guarded by
  `MINDFLOCK_NO_PATH_ENRICH` (disable) and the internal `MINDFLOCK_PATH_PROBE`
  reentrancy sentinel. Because it mutates the process environment, the enriched
  `PATH` is inherited by **every** downstream subprocess — tmux, provider CLIs,
  git, `gh`, node. It generalises the same "works in the terminal, not in the
  GUI app" workaround `core/ide_launch` already applies to editor CLI shims.
- **Memory guard** (`backend/memory_pressure.py`) — stdlib only, imported by
  both the server and the ticket-pipeline process: reads `/proc/meminfo` and
  `/proc/pressure/memory` and returns `ok` / `low` / `critical` / `unknown`.
  Agent spawns, team-run starts, pipeline launches and the revive sweep hold
  while it reads low; the lifespan's `_memory_watch_loop` emits
  `system.memory_changed` on each level change and, while low, unloads the
  idle speech models; background ticks shed on `server._memory_low()`. See
  [session-engine.md](session-engine.md#memory-guard).
- **Windows host memory** (`backend/host_memory.py`, WSL only) — stdlib only:
  a daemon thread reads ONE long-lived `powershell.exe` that prints Windows'
  available/total physical memory every 10 s. Only the web server's lifespan
  starts it (never the ticket pipeline or pytest); `memory_pressure.snapshot()`
  folds the reading in, so the guard's level is the worse of the WSL VM's and
  Windows'. `MINDFLOCK_HOST_MEMORY=0` turns it off.
- **Tick pool + loop watchdog** — the always-on ticks run on
  `server._BG_POOL` (`_in_bg_pool`, 6 threads), never on the default executor
  the request handlers' `asyncio.to_thread` uses; `web/core/loop_watchdog.py`
  appends every thread's stack to `logs/stacks.log` when the event loop's
  heartbeat is 10 s old. Read it before guessing what slows the server under
  memory pressure: the frame on the main thread is what every keystroke and
  pane frame waited on. Work that log caught on the loop has since moved off
  it or been cut: the reply watch's marker-directory scan (its own one-thread
  pool, `server._WATCH_POOL`), the per-keystroke `asking.json` rewrite (now
  one write per question), `GET /api/peer`'s status (a worker thread, with the
  bwrap self-test remembered for 10 minutes) and the epic loop's config parse.
  Background work that only refreshes what a row shows backs off while memory
  reads low: the per-session diff stat is re-checked every 60 s instead of
  10 s (`core/snapshot.py` `_diff_stat_ttl`); the instances tick's stage
  probe (~10 git children per session) is reused for up to 20 s for a session
  with no terminal open and no input for a minute
  (`server._session_stage_for_tick`; the watched session and every session at
  normal memory are recomputed each tick); Claude's `claude agents --json`
  map (a 167 MB node process per call) is served 6 s instead of 2 s
  (`providers/claude.py` `_agents_json_ttl`, so every other 4 s tick: a
  prompt can read up to ~4 s later). The tick itself and the tmux activity
  probe keep their pace. As before, the probe pool narrows and the dialog
  watch and Ctrl+F indexing slow down.
- **Activity-marker sweep** (`web/core/marker_sweep.py`) — the activity
  hooks write `<session>.json` and the Stop hook `<session>.reply.json` into
  `~/.mindflock-assistant/.activity-markers` from any hooked tmux session
  (this server's, a second server's, the ticket pipeline's), and nothing
  removed them. On the ticks' pool, two minutes after boot and then every
  6 hours, at most 500 files a pass, it removes the files whose session is
  neither in `ENGINE` (the shared `state.json`) nor a live tmux session AND
  that are older than 7 days; with tmux unreachable it removes nothing.
  `.json` markers are ignored by every reader after 6 hours anyway, but a
  reply is read with no age limit, which is why a session in the state keeps
  its files however old. `MINDFLOCK_MARKER_SWEEP=0` turns it off.
- **Shared-history retry** (`web/core/history_sweep.py`) — an account's
  history that waits to join (or leave) its pool's shared folder because a
  session, the Assistant or a sign-in window holds the account (an entry
  reading `busy`) is tried again on the ticks' pool every 60 seconds,
  through `profile_home.ensure`, which moves nothing while a holder is
  live. With nothing waiting a pass reads the account list and one small
  state file per account, and asks tmux nothing. `MINDFLOCK_HISTORY_SWEEP=0`
  turns it off. See accounts.md "Accounts in a pool share conversation
  history".
- **Heavy-job slots** (`backend/slot.py`, `mindflock slot -- CMD`) — the
  other half: a server-less, flock-based semaphore that repos put in front of
  heavy commands (test suites in commit hooks), so jobs from many sessions
  take turns; held slots also wait out a low memory reading.
  `GET /api/system/slots` reads its lock dir. See
  [cli.md](cli.md#mindflock-slot---pool-name---max-n---timeout-secs---no-wait-memory----cmd-args).
- **Malloc arena cap** (`web/core/malloc_arenas.py`) — `run.py`'s `main()` first
  calls `mallopt(M_ARENA_MAX, 2)` (glibc only; an explicit `MALLOC_ARENA_MAX` /
  `GLIBC_TUNABLES` wins). The server's blocking work runs on worker threads, and
  glibc otherwise gives each its own arena whose freed memory stays mapped: a
  busy server sat at ~1 GB RSS, ~700-900 MB of it in ~30 thread arenas, with a
  Python heap under ~120 MB. Keep big transient buffers out of per-poll paths
  too — the transcript tail readers (`providers/claude.py` `_tail_lines`) read
  backward in 64 KB blocks and stop at the first match.
- **Sleeping agents** (`web/core/sleep.py`) — the lifespan's sleep sweep stops
  the CLI (and MCP servers) of an agent idle, unwatched and with nothing
  waiting for it for `general.sleep_idle_minutes` (`general.memory_sleep_minutes`,
  5, while memory is low — one `system.sessions_slept` notice per pass),
  keeping the session; `ensure_awake` relaunches it, resuming, from every path
  that types into a session. See
  [session-engine.md](session-engine.md#sleeping-agents).
- **Auto-close** (`web/core/auto_close.py`) — the lifespan's auto-close sweep
  CLOSES (worktree kept) an agent-spawned worker that reported done/failed,
  sits idle and unwatched, and whose work is merged into its parent or its
  repository's main checkout (or has none, or its PR merged/closed, or it is
  handed off — pushed per its local remote-tracking ref, or its PR open at
  its HEAD — and its parent carries the PR; an unreported worker closes only
  on merged commits), `general.auto_close_grace_minutes` after it
  finished — one `system.subsessions_closed` event per parent per pass (the
  app's toast with Undo). Its parent leaving records the worker as an orphan
  (`note_parent_gone`, from both removal paths). Like the sleep sweep it runs
  in one server per config dir (a lease in `sweep.leases`) and judges "gone"
  by `engine.disk_view()`. See
  [mcp.md](mcp.md#finished-workers-close-themselves).
- **Addons** (`web/addons/`) — self-registering feature modules with their own
  `APIRouter` and optional managed subprocess. Among them: **mindflock**
  (start/stop/tail the ingestion pipeline), **assistant** (a long-lived
  repo-independent Claude chat that also edits the to-do list), **todo** (the
  To-do extension: one list of what a person must do by hand, its history,
  and the auto items Verify, routes and team runs add and resolve —
  `web/addons/todo/`, see [web-api.md](web-api.md#to-do)), **settings**,
  **doctor**, **connections**, **templates**, and **notify** (the reference
  addon for the extension path — see [extensions.md](extensions.md)).

### Frontend (`backend/web/static`)

A React + TypeScript SPA (source in `frontend/`, built with Vite into
`static/app.js` with stable names). It renders a draggable terminal grid
(1/2/4/9/auto view modes), a sidebar with per-session actions and stage chips,
Agent/Terminal/Diff tabs per pane, guided next-step buttons, token/cost popups,
voice input, a settings dialog, and a **Incoming work** dialog (top bar / Alt+I,
`components/intake/`) whose Tickets / Pull requests / Issues tabs are where
sessions come from — Settings is set-and-forget, Incoming work is the surface you visit
to see what came in and start something by hand. The React app's own
xterm↔WebSocket wiring is `lib/wsTerm` (`useWsTerm`); `core/ws-xterm.js` is
the older helper kept for **addon panes** only, fed the bundled xterm through
the globals `main.tsx` exposes (`window.Terminal`, `window.FitAddon`);
`mobile.*` is a single-terminal phone UI at `/m` (vanilla JS, no build), which
also holds the voice mode — dictation into a session and its own `Say:` line
read back, on the phone's Web Speech engines. See [web-ui.md](web-ui.md).

`lib/clipboard.attachFileDrop(host, term, session?)` is the single owner of the
drop/paste-to-path gesture, with exactly two callers: `lib/terminals`'
`attachCopyOnSelect` (session panes) and `lib/wsTerm`'s `useWsTerm` (the
Assistant and other interactive WebSocket windows) — it lived inline in the
first for a while, which is how the Assistant ended up without it. It returns a
**disposer** rather than attaching for good, because `useWsTerm`'s host element
is React's and outlives the effect: the cleanup must remove the listeners or a
reconnect-triggered re-run stacks a second set and uploads each dropped file
twice. `session` decides only which directory the upload lands in.

`frontend/src/state/queries.ts` is the shared server-state layer (TanStack
Query): every hook that reads the HTTP API lives there, including the
Intake-panel fan-outs (`usePanelQuery`, the `PANELS` map, and
`prefetchIntakePanels`, called when the Incoming work dialog opens — warming all three tabs
is also what fills the tab strip's counts). Those live in the query client
*precisely because* the Incoming work dialog and each tab unmount on close/switch —
component state meant every visit paid the full upstream sweep again. Those
queries raise `gcTime` to an hour (`PANEL_GC_MS`): on TanStack's 5-minute
default, "cached across dialog opens" would quietly become a cold load again
after a short break, which is when the wait feels worst.

### Ingestion pipeline (`backend/ticket_ingestion`)

`python -m backend.ticket_ingestion`, configured by `./config.toml`, one per
MindFlock home via `~/.mindflock/pipeline.lock` (plus the old per-directory
`.mindflock-pipeline.lock`). Despite the historical package
name it is multi-provider: tickets can come from **Jira, Linear, Shortcut,
GitHub Issues, or Asana** (`ticket_ingestion/providers/`). Two loops:

- **Tickets** — poll the configured provider(s) for tickets assigned to you
  (updated since the last run), validate them, and launch an agent session
  seeded with the ticket (branch `feature/<slug>/<name>`, slug prefixes
  `sc-`/`jira-`/`lin-`/`gh-`/`asana-` per source).
- **PRs** — poll GitHub for your open PRs with unresolved review comments and
  launch one consolidated session per PR that addresses all comments (changes left
  unstaged for human review).

Traffic now runs **both ways**: the web server not only reads tickets, it
**writes** them — New → Ticket drafts a ticket and files it on a configured
source (`core/ticket_compose.py` → `TicketProvider.create_ticket`). Because a
filed ticket lands in the state that source already ingests from and is assigned
to its configured member, the Tickets loop above can pick it up on its next poll
and start a session for it — so one button in a dialog can, eventually, become a
running agent. The dialog warns when that is live: `ingest_on` in the sources
payload is the pipeline's own `tickets_enabled`.

`ticket_ingestion/start_state.py` is the single place a ticket is moved into its
source's `start_state` once its session is live — shared by both launch paths
(the pipeline process and the in-server force-start), reading config from disk at
launch time, and never raising: the session is the work, the board is bookkeeping
about it. It also posts the optional `start_comment` ("MindFlock (Ethan) is
taking this on.") after a move that changed the ticket's state.

Plus a **testmon refresher** that keeps a warm `.testmondata` seed so provisioned
workspaces only run diff-impacted tests, and a startup **workspace cleanup** that
prunes workspaces untouched for 3 days. See
[ingestion-pipeline.md](ingestion-pipeline.md).

### MindFlock MCP (`backend/mcp`, `providers/mcp_attach.py`)

A stdlib-only Model Context Protocol server, `python -P -m backend.mcp` or
`mindflock mcp`, that gives an agent 54 tools over the rest of the flock:
list and inspect sessions, read their output and diffs, message them, spawn
workers (or start tickets as workers), wait for them, answer their dialogs,
ship their work (commit, push, PR, merge, or arm Fast-track), close
or delete them, start and steer server-driven team runs, and send a
session to another of the user's devices. It runs as a **child of the agent CLI**, not of the web
server, and is a thin client of the HTTP API (`backend/client.py`, bearer
token included), so it holds no engine state and everything it does shows in
the UI.

- **Wiring.** `protocol.py` handles JSON-RPC over stdio: tool calls run on
  worker threads, with cancellation and progress. `tools.py` holds the
  schemas and handlers; `ship.py` the ship and ticket tools, which drive the
  same commit / push / PR / merge / fast-track / ticket-start routes the UI
  uses; `runs.py` the team-run tools over `/api/runs*` (see
  [team-runs.md](team-runs.md)); `devices.py` `list_devices`,
  `send_session` and `send_files` over `/api/devices`, `/send-to-device`
  and `/send-files`.
- **Identity.** `identity.py` works out which session the server runs in:
  `MINDFLOCK_SESSION_TITLE`, else the tmux pane. An auto-attached server that
  can't confirm its session fails closed to `readonly`.
- **Policy.** `policy.py` applies the scopes (`readonly` < `children` <
  `all`) and decides which sessions a server *manages*. This is a guard-rail,
  not a security boundary: every agent is the same OS user as the server.

`providers/mcp_attach.py` attaches it per launch. Claude gets
`--mcp-config=<run file>` and `--allowedTools`; Codex gets one
`-c mcp_servers.mindflock={…}`. The flags go in front of the effective launch
args at every launch site and are never persisted into `LaunchArgs`. The
attach is on by default and toggled by `general.agent_mcp`, with
`MINDFLOCK_AGENT_MCP=0` as a kill switch. See [mcp.md](mcp.md).

### Peer links (`backend/peer`)

Pair-coding with another MindFlock user, on another machine and possibly
another network, without either repo leaving its owner. `invite.py` makes the
`mfp1:`/`mfp2:` codes, `transport.py` / `wire.py` run the pinned-key TLS 1.3
handshake (inside a WebSocket when a relay carries it), `relay.py` /
`tunnel.py` the carriers (`peer.relay = auto` picks a Cloudflare quick tunnel
when `cloudflared` is installed, else direct), `share.py` + `sandbox*.py` the
shared folder — a shallow clone under `~/.mindflock/peer/shares/<id>/` run
under bubblewrap with only its CLI's API hosts reachable (`egress.py`) — and
`agent_api.py` + `bridge.py` the peer-only MCP toolset the shared session's
agent gets (`backend/mcp/peer_tools.py`). `service.py` ties it to the server
(`/api/peer*`, Settings → People, `mindflock peer …`). Linux +
bubblewrap only. See [peer-link.md](peer-link.md).

### CLI (`backend/cli.py`)

The `mindflock` console entry point: host commands (`serve [--setup]`,
`init` — the guided first run, `backend/init_wizard.py` —, `doctor [--fix]`,
`update`, `restart`, `uninstall`, `token`, `accounts`, `devices`, `peer`,
`join`, and `mcp`, the MCP stdio server above) plus session commands
(`new`, `ls`, `attach`, `rm`, `open`, `events`, `msg`, `inbox`). The session
commands are thin clients over a running server's HTTP API that send the
bearer token when one resolves, so the terminal and the browser drive the same
server. `doctor` (`backend/doctor.py`, also surfaced as a
web addon) preflights git/tmux/agent-CLI and can install missing deps. `gh` is
preflighted too but reported as *optional* (`info`, never `fail`): it is not on
any required path — pushing is plain `git push`.
See [cli.md](cli.md).

### Desktop app (`electron/`)

An Electron shell that auto-starts the server (through WSL on Windows) and
loads the web UI in a native window, with an offline/diagnostics page while the
server boots. Window chrome is platform-conditional — frameless with injected
– □ ✕ on Windows/Linux, `titleBarStyle: 'hidden'` with the OS traffic lights on
macOS — and the UI adapts to it through **capability flags on the preload
bridge** (`mfshell.nativeTitleBar`, read via `frontend/src/lib/shell.ts`) rather
than platform sniffing: the shell and the engine that serves the UI ship on
independent cadences, so each side has to tolerate the other being older. See
`electron/README.md`.

## Data flow: one story, end to end

1. Pipeline poll finds ticket 19815 (a Shortcut story here; Jira/Linear/GitHub
   Issues/Asana work the same) assigned to you; no `feature/sc-19815/*` branch
   exists on the remote; not in `state.json`.
2. Validation passes (description length, acceptance criteria present) — otherwise
   a *clarification session* is launched instead.
3. A workspace is provisioned (worktree off `workspaces/_base_<repo-slug>`, or a
   standalone clone) with deps synced, pre-commit installed, testmon seeded.
4. A tmux session `mindflock_sc-19815` starts Claude seeded with the full ticket
   (description, acceptance criteria, comments, downloaded attachments).
5. The web server's reload loop adopts the session; it appears in the Terminals view within
   ~4 seconds with a stage badge. You watch/steer it from the browser or phone.
6. The guided flow walks it forward: **Commit…** (runs pre-commit in the visible
   Terminal tab) → **Push** (plain `git push` over the repo's own remote, SSH or
   HTTPS — with the connected GitHub sign-in as git's per-process credential
   helper for github.com) → **Open PR** → **Merge** (`gh` when available, else
   the GitHub REST API with a token, else a prefilled browser URL). Stage
   detection is inferred from git plus whichever GitHub credential exists, so
   commits made in Cursor also move the badge.

## On-disk state map

| Path | Owner | Contents |
|---|---|---|
| `~/.mindflock/config.json` | engine | `default_program`, `branch_prefix`, profiles |
| `~/.mindflock/state.json` | engine | serialized instances + help-screen bitmask |
| `~/.mindflock/backups/` | web (`core/state_backup.py`) | rolling copies of `state.json` (hourly, five kept); a corrupt `state.json` is restored from the newest at boot |
| `~/.mindflock/scrollback/` | web (`core/scrollback_store.py`) | each agent pane's saved text (`<tmux name>.txt`, 0600) and a one-shot `.replay` printed into the pane the session next starts in |
| `~/.config/systemd/user/mindflock.service` / `~/Library/LaunchAgents/ai.mindflock.server.plist` | CLI (`backend/service.py`) | the login service `mindflock serve service install` writes |
| `~/.mindflock/worktrees/` | engine | worktree-mode session directories |
| `~/.mindflock/recently_closed.json` | web | reopenable closed sessions (cap 50) |
| `~/.mindflock/prompt_queues.json` | web | per-session prompt queues (items + loop/enabled flags) |
| `~/.mindflock/mailbox.json` (+ `.lock`) | web (`core/mailbox.py`) | inter-agent messages per recipient, with exactly-once states; dropped per session on removal |
| `~/.mindflock/run/` | engine/providers | per-launch files: `<tmux name>.env` (an auth profile's credentials) and `mcp-<tmux name>.json` (Claude's `--mcp-config` for the MindFlock MCP). Mode 0600, directory 0700; removed with the session |
| `~/.mindflock/session_templates.json` | web (templates addon) | saved new-session templates |
| `~/.mindflock/flights/` | web (`core/flights.py`) + pipeline | `plans.json` (flight plans, synced as `store:flight_plans`), `flights.json` (flights, local; the pipeline arms intake flights here too), `schedule_runs.json` (scheduled plans' run record, local) |
| `~/.mindflock/remote_devices.json` | web (remote) | paired tailnet devices + tokens |
| `~/.mindflock/ssh_devices.json` | web (ssh_device) | devices added over SSH: target, ports, step results, the forward's pid/argv — no token, no key (`MINDFLOCK_SSH_DEVICES_FILE` overrides); the forward's ssh stderr in `logs/ssh-forward-<id>.log` |
| `~/.mindflock/settings.json` | web (settings addon) | the web settings store |
| `~/.mindflock/settings_sync.json` | web (`core/settings_sync.py`) | settings-sync stamps: which device last changed each synced field, pins kept separate |
| `~/.mindflock/red_zones.json` | config (`backend/config/red_zones.py`) + web | keep-out (red) and only-here (green) zones per repo ([web-ui.md → Zones](web-ui.md#zones-keep-out-red-and-only-here-green)); read by the agent tool hook too |
| `~/.mindflock/peer/` | peer (`backend/peer/paths.py`) | `identity/` (this install's peer key), `links.json`, `shares/<id>/` (one shared folder each), `relay/` (the relay ingress) |
| `~/.mindflock/hooks/` | user | shell hooks run on session events ([extensions.md](extensions.md)) |
| `~/.mindflock-assistant/` | providers/web | assistant instructions, the to-do list (`todos.json`, shared by the Assistant and the To-do extension) and its history (`todos-history.json`), `providers/*.toml`, `pricing.json`, `usage-history.json`, `usage-parse-cache.json`, `scroll-speed`, `.exit-markers/`, `prompts/`, `.activity-markers/` (the hooks' `{state, ts}` markers and, per session, the `Stop` hook's `<session>.reply.json` the spoken line is read from), `.voice/<session>.on` (a phone is in a voice conversation with the session) and the one-shot `.voice/<session>.next` (a `/send {say: true}` prompt's request for a `Say:` line, consumed by the `UserPromptSubmit` hook) |
| `~/.mindflock/voice/` | web (`core/speech.py`) | the local speech backend's downloaded models (`whisper/`, `piper/`), only when a server backend is `local` |
| `./config.toml` | pipeline + provisioning | all configuration (gitignored — holds tokens) |
| `./state.json` | pipeline | `last_run_timestamp`, `processed_stories`, `processed_prs` |
| `~/.mindflock/pipeline.lock` | pipeline | singleton flock (one pipeline per MindFlock home), holds winner PID + build/server meta |
| `./.mindflock-pipeline.lock` | pipeline | legacy per-directory flock, still taken beside the home one |
| `./workspaces/` | pipeline/engine | story/PR workspaces, `_base_*`, `_testmon_refresher` |
| `./logs/` | pipeline/web | `pipeline.log` (pipeline logger), `ticket-ingestion.log` (subprocess stdout) |
| `{tempdir}/mindflock.log` | engine `log` | low-level engine log |
| per-workspace `.mindflock_*` files | engine/web | launcher, prompt, commit msg/status, pre-commit lock (git-excluded) |

> **Two `state.json` files.** The repo-root `state.json` is pipeline dedup state.
> The engine's session state is `~/.mindflock/state.json`. Same filename, unrelated
> schemas.

## Process model

- **Web server** — one uvicorn process; terminals are `tmux attach` PTYs bridged
  over WebSockets, so sessions survive server restarts (tmux is the source of
  truth). Started by a terminal, the desktop app's launcher, or the login
  service (`mindflock serve service install`, `KillMode=process` so a service
  restart leaves tmux alone); `mindflock serve service status` says which one
  owns the running server. With `general.keep_awake` it holds a sleep lock
  while agents work (`core/keep_awake.py`), tied to its own lifetime.
- **Pipeline** — one process per directory (flock-enforced); can run standalone or
  as a child of the web server (Ticket Ingestion addon), in its own process
  group so stop kills the whole tree.
- **Agents** — tmux sessions, independent of both. Launchers write an exit-code
  marker on exit; an unnatural exit (not 0/130) makes the next start resume the
  conversation with `--continue`.
- **MCP servers** — one `python -P -m backend.mcp` per attached agent, started
  and owned by that agent's CLI over stdio. Each exits when its stdin closes,
  and talks to the web server only over HTTP. If the server restarts, the next
  call reconnects, and waits retry for up to 120 s.
