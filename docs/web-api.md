# Web API reference

FastAPI app: `backend.web.server:app`. All routes are registered before the static
mount at `/`, so `/api/*` always wins. UI pages (`/`, `/m`, `*.html/.css/.js`) are
served with `Cache-Control: no-cache`.

Conventions: JSON bodies in, JSON out. Errors use standard status codes with
`{"detail": ...}` or `{"error": ...}`. `{title}` is the session title.
A route that raises answers **500** `{"detail": <sentence>, "error":
<sentence>, "exception": "<ExceptionType>"}` and writes its traceback to
`mindflock.log` (`backend/web/core/unhandled.py`). The sentence is
`MindFlock hit an error: <ExceptionType>: <message> (the full error is in the
MindFlock log)`, or — for an ImportError of MindFlock's own code, an install
damaged under the running server — `MindFlock's engine install is damaged
(…). Quit MindFlock, reinstall the engine …`.

## Instances

### `GET /api/instances`

List all sessions. Each item is below.

**Change marks for the phone page** (`?marks=1`). Asked as
`GET /api/instances?marks=1`, the answer (the same list) also carries the
header `X-MindFlock-Marks: fleet=1a2b3c4d,decisions=…,outbox=…,todo=…,review=…`:
for each part the phone page reads besides the list, eight hex characters
of a hash of what that part's read would answer now (`fleet`: the join
requests of `GET /api/fleet`; `decisions`: `GET /api/decisions`' count, groups
and cards without `age_text`; `outbox`: `GET /api/outbox`' waiting rows;
`todo`: `GET /api/todo`'s items; `review`: `GET /api/todo/review`'s open
cards). The page reads a part again only when its mark moved, or once a
minute. A part whose source fails (an addon off) is left out, and the page
keeps that part's own clock; so does a page whose server is older and sends
no header. No header for a guest link or another MindFlock. The
marks are worked out at most once per 1.5 s for every caller together
(`backend/web/core/phone_marks.py`).

Each item:

```jsonc
{
  "title": "sc-19815", "branch": "feature/sc-19815/…", "repo": "…",
  "folder": "/abs/workspace", "folder_label": "…", "program": "claude",
  "path": "…", "status": "running|ready|loading|paused", "started": true,
  "tmux_name": "mindflock_sc-19815",
  "provisioned": true, "workspace_strategy": "worktree", "in_place": false,
  "general": false,           // a General session: no repo, its own folder under ~/.mindflock/general (absent on older servers)
  "git_repo": true,           // its folder is in a git repo (always for a worktree; an in-place folder or a parent has .git) — a filesystem look, no git call
  "parent": "",               // lineage: the live session that spawned/adopted it ("" = a root)
  "spawned": false,           // true when an agent (not a human) created it
  "playbook": "",             // the playbook it was created with ("split"), "" = none
  "hidden_by": "",            // feature that owns it and keeps it off the rail ("verify"), "" = the user's work
  "quiet": false,             // an agent check of a to-do / follow-up: the UI leaves it out of the grid and the rail (below)
  "person": "<uuid>",         // the person it was created for (docs/people.md), "" = predates people / a peer-link session
  "shared_branch": false,     // works ON a pushed branch others push to too (created with continue_branch)
  "behind": 0,                // commits the remote branch has that HEAD lacks, from the last fetch (never fetched per poll)
  "owner": "<uuid>",          // who it belongs to: `person` unless POST /owner changed it ("" = nobody known)
  "driver": "<uuid>",         // who holds its keyboard, "" = nobody (docs/people.md#owner-driver-viewers)
  "driver_name": "Ada",       // the driver in a sentence (name, else their device, else "Someone"), "" = nobody
  "viewers": {"<uuid>": {"name": "Ada", "device": "laptop", "devices": ["laptop"], "since": 1759600000.0, "typing": false}},
  "listening": [{"port": 5173, "loopback": true, "proc": "node"}],  // detected listening TCP ports in its panes (see "Detected ports"), or null
  "lane": {"target": "pr", "ask_first": false, "owner": "sc-19815"},  // ship lane, or null
  "run": {"id": "r_8f3k2m", "name": "Q4 payments", "task": "t3", "role": "task", "grouping": "each"},  // or null
  "created_at": 1759600000.0, // epoch the session record was created, or null
  "stage": "provisioning|agent|precommit|interrupt|committed|pushed|pr|merged",
  "pr_url": "…",              // when a PR exists
  "failed_step": "…",         // when stage == "interrupt" (pre-commit ✗)
  "stage_reset": false,       // ↺ "back to idle" pin — show the ladder from the start
  "pr_merged": false,         // stage is "pushed" only because the branch's PR was squash-merged: nothing is ready for a PR
  "activity": "working|clarify|limit|idle|offline|starting",
  "activity_since": 1756200000.0,  // epoch the reported activity last changed; 0 = no live reading
  "urgency": 0,               // its place in the sidebar's fleet order, 0 most urgent (below)
  "since": 1756200000.0,      // when it entered its state (epoch), or null
  "background": [              // jobs the agent backgrounded and left running past its turn. Null on the
                               // cheap/placeholder snapshot, on non-Claude and non-Linux sessions, and
                               // whenever live and hook signals agree, so null does NOT mean "no jobs"
    {"id": "b8o2q11hd", "pid": 3290210, "command": "until ! pgrep -f …", "state": "running|waiting|stuck",
     "reason": "…", "started": 1791902665.0, "quiet_s": 2216.0,
     "expect_s": 21600.0,        // declared expected duration (s), or null
     "expected_by": "you|agent|command",  // who declared it (you > agent > command), or null
     "eta": 1791924265.0,        // started + expect_s, or null
     "longest_gap_s": 2460.0,    // longest quiet stretch it has RESUMED from (learned; 0 after a restart)
     "threshold_s": 32400.0,     // stuck after this much quiet: max(900, 2 × longest_gap_s, 1.5 × expect_s)
     "past_expected": false}     // more than expect_s since it started (only with an expectation)
  ],                             // reason: "2h 10m of ~6h expected" · "quiet 22m — it has resumed after 41m before"
                                 // · "expected ~6h, now 9h 10m in and quiet for 3h" · "no CPU or output for 15m"
  "tokens": 0, "tokens_in": 0, "tokens_cache_read": 0, "tokens_cache_write": 0,
  "tokens_ctx": 0, "tokens_ctx_window": 200000, "tokens_cost": 0.0,
  "tokens_model": "…",
  "diff_stat": {"files": 2, "additions": 42, "deletions": 7},  // or null
  "memory": {"mb": 812, "peak_mb": 1340, "agent_mb": 402, "mcp_mb": 236,
             "other_mb": 174, "procs": 9, "at": 1762300000.0},  // or null
  "workspace_missing": false,  // L1(c): started but its directory vanished
  "sleeping": null,            // or {"since", "reason": "idle"|"memory"|"manual"|"shutdown", "freed_mb", "mid_turn"?}: agent asleep ("shutdown": found down at boot, no crash — only a person wakes it; mid_turn: its wake queues a continue)
  "auto_close": null,          // an agent-spawned worker: {"keep_open", "orphan_of", "closes_at", "why"} —
  "favorite": false,           // starred (core.favorites): listed under ★ Favorites, never auto-closed
                               // finished workers close themselves (mcp.md#finished-workers-close-themselves);
                               // orphan_of names a closed parent ("parent closed — review or close")
  "lineage_id": "9f1c2a…",     // the session's identity across devices and accounts: the same through a
                               // rename, an account switch and a move to another device ("Identity across
                               // devices" below). Key on it, not on the title, to follow a session
  "moved": null,               // or {"from": "studio-laptop", "reason": "memory"|"cpu"|"short"|"you"|"back",
                               // "at": <epoch>}: it arrived from another device; a remote row adds
                               // "label": "on mac-mini · moved for memory"
  // "held_offline": true, "held_since": 1762300000.0, "held_reason": "the server restarted"
  //                            // only while held offline after a crash (omitted otherwise)
  "stops_at_turn_end": false,  // told to pause at the end of its turn (Stop all, Running by itself's Pause)
                               // and not paused yet: the phone and the rail say "stops when its turn ends"
                               // with Stop it now (POST /api/unattended/running/agent:<title>/now)
  "has_origin": true,          // L2: workspace has an `origin` remote (cached ~30s)
  "last_turn": "…",            // L3: ≤120-char snippet of the latest agent turn, or null
  "last_say": "…",             // the spoken line of the newest reply (its `Say:` line, else a digest), ≤ 320 chars, or null
  "voice": false,              // voice mode is on for this session (a phone is talking to it)
  "asking": null,              // or {"kind": "dialog"|"question", "text", "ts", "dialog_id", "parsed", "source", "seq"?, "select"?}: it is asking you something (seq: which ask, see GET /dialog; select: true when the dialog is a question with choices, not a permission prompt)
  "draft": null,               // or {"at": <epoch of the last human input>}: the idle agent's input box holds text a person typed and did not send, untouched ≥ 5 s (core/draft.py; Claude Code only) — the UI's "Writing…"
  "turn_failure": null,        // or {"kind": "auth"|"billing"|"limit"|"error", "error", "ts", "message"}: the agent's last turn ended on an error the CLI reported itself (Claude Code's StopFailure hook; core/agent_state.turn_failure_row) — the UI's "Signed out" / "Account problem"
  "agent_block": null,         // or {"name", "why": "missing"|"signed_out", "exited", "reported"?}: its agent isn't installed here or isn't signed in (core/agent_block.py, from Setup's login probe): the one reading the rail, the pane, the Canvas, the phone, the CLI and Needs you share ("Waits for sign-in"; a sign_in card). The probe alone blocks only a session that has not completed a turn (no `last_turn`, `last_report` or `tokens`); one that has is blocked only by the CLI's own `turn_failure` of kind `auth`, its agent's sign-in screen up now (a dialog the provider's own signed-out patterns match), or its agent no longer installed while a prompt waits in its `queue` or a start was tried (`agent_start`) — otherwise it stays as it is (Ready to review)
  "turn_fault": null,          // or {"state": "handling"|"continued"|"asked", "text", "detail", "cause", "errno", "path", "continues", "max_continues"}: its turns end on an error outside its task (a file its CLI could not read); repaired and told to carry on, or a person asked (core/turn_guard.py)
  "task_headline": "Fix pin bar drawing below terminal",  // newest MEANINGFUL prompt as a verb phrase, or null
  "task_headline_prompt": "can you please fix the bug where…",  // the prompt task_headline was read from, or null
  "purpose": "Fix the pin bar drawing below the terminal",  // one sentence: what the session is FOR (≤ ~70 chars), or null
  "purpose_source": "model",   // "model" (a cheap model wrote it) | "prompt" (it is task_headline)
  "mcp_attached": true,        // this launch got the MindFlock MCP tools (null = unknown)
  "last_report": {"id": "m…", "status": "done", "summary": "…", "ts": 1759600300.0},  // or null
  "verify": {                  // the Verify pill (self-verify), or null when no verify is open or recent
    "state": "verifying",      // verifying | needs_you | passed | failed | blocked
    "plan": "sc-19815",        // the plan id (POST /api/test-plans/{plan}/confirm)
    "steps": {"total": 4, "agent_done": 2, "human": 1},
    "human_steps": [{"id": "s4", "text": "Open the page", "expect": "the badge reads 3",
                     "paste": "https://staging.example.com/settings",
                     "why": "agent couldn't: no browser"}],  // what a person checks before confirming; paste = the exact text they paste (only when set); why = why the agent left it
    "failed_steps": [{"id": "s2", "text": "Curl /health", "note": "got 500"}],
    "detail": "The agent is checking its work: 2 of 3 steps done.",  // one plain sentence
    "at": 1762300000.0,        // when it settled (or started)
    "progress_at": 1762300090.0,  // when the run last recorded an answer (0.0 for none)
    "current": {"id": "s3", "text": "Log in as the qa user"},  // the next step to answer, or null
    "queued": false,           // the check still waits behind the agent's current turn
    "file_error": "Expecting ',' delimiter: line 4"  // only while the agent's results file can't be read
  }
}
```

`verify` is the session's newest self-verify (`test_plans.verify_status`): the
run its own agent walks (or, when it is gone, a checker's run of its plan).
`verifying` while the agent writes and walks its own steps; then `passed`
(every agent step passed, nothing for a person), `failed` (an agent step
failed, or a person confirmed it doesn't work), `needs_you` (steps only a
person can do, or agent steps it could not settle — `human_steps` lists them;
it stays until a person confirms through `POST
/api/test-plans/{plan}/confirm`), or `blocked` (the check stopped before it
finished: closed for a stall or its budget, its window gone, or no steps
written — `detail` says why). Only a `passed` pill expires, 10 minutes after
it settles; a `failed` or `blocked` one stays until the next verify or until a
person dismisses it (`POST /api/test-plans/{plan}/dismiss`). `verify` is
`null` for a session never verified, one whose last check predates the pill,
or a pending row. While verifying, `progress_at` and `current` say where the
agent is; `queued` is true while the prompt still waits for the agent's turn
to end (`detail` then reads "Waiting for the agent's turn to end."); and
`file_error` is set only while the agent's results file can't be read
(`detail`: "The agent's results file can't be read: …"), cleared by the next
good read. A `human_steps` entry the agent left for a person carries `why`
("agent couldn't: <its note>"); one whose step has something for the person
to paste (a chat command, a URL, a value — concrete values filled in) carries
`paste`, which the UI shows with a Copy button.

Stage is inferred from git (upstream, origin SHA, commit lock files) plus a
GitHub lookup for the PR stages — `gh` when it is installed and authenticated,
otherwise the REST API with a resolved token. With neither credential the badge
still advances all the way to **pushed** (that part is pure git) but cannot see
an open PR, so it stops there. Because stage comes from git, work done outside
MindFlock (e.g. in Cursor) moves the badge too. The origin
branch SHA is a network `git ls-remote`, cached ~45 s — a push made outside
MindFlock can take up to ~45 s to advance the badge and enable **Open PR**
(MindFlock-initiated pushes bypass the cache via a pending window). The base
branch used for stage/diff/PR is **per session**: the branch the worktree was
cut from, recorded at creation (`base_branch` in `state.json`); sessions that
predate the field resolve `origin/HEAD` → `main`/`master` → the configured
provision base (only when the session's repo IS the configured repo). Existing-PR
detection (what advances the chip past `pushed` to `pr`) looks up the PR by
**head branch only** and is intentionally base-agnostic — Open PR can target any
base (a configured default like `staging`, or one chosen in the dialog the
server never sees), so a base-scoped lookup would miss the real PR and wedge the
chip on `pushed`. The base still keys the "is there work to push" (`beyond`)
test; only the PR lookup drops the base filter.
`pr_merged` covers the one case where that git-derived `stage` misleads: after a
**squash merge** the branch's own commits stay beyond the base for good, so
`stage` keeps reading `pushed` (next: Open PR) about work whose PR already
merged. The PR lookup carries the PR's head commit (`gh` `headRefOid`, REST
`head.sha`), and `pr_merged` is true while the branch is exactly that commit of
a `MERGED` PR. `stage` is unchanged (Open PR is back with the next commit); the
Needs-you lists (`attentionItems`, the phone's `needsYouKind`) leave such a
session out of "pushed — ready for PR".
`stage_reset` is the **↺ "back to idle"** pin
(`POST /api/instances/{title}/reset-stage`, below), published *alongside*
`stage` and never instead of it. The row's `stage` stays exactly what git says,
so the Fast-track driver, the verification-check kicker and every `*_changed`
event keep reading the same git-derived truth; only the UI's guided ladder
(chip, primary button, live step) honours the pin. Folding the pin into `stage`
would let an armed fast-track chain try to commit a clean tree. The pin is
process memory (never persisted, and pruned when its session goes) and releases
itself against the **worktree** — a dirty tree or a moved HEAD drops it on the
next stage read — never against the stage label, since filing a PR flips
`pushed` → `pr` a beat after it is set.
`activity` reads `starting` while it has never been read: a session made a
moment ago, or every session on a cold start, until the 4 s tick has probed
it (its `activity_since` is 0 then). It is never called `idle` before its
agent was read, since every client takes `idle` as free for work: the
words read it as a session still starting (`waiting`), and the router and
the move check count it as busy.

`activity` is layered. **Screen evidence comes first**: for a CLI with a
dialog parser (Claude Code, Codex) every probe captures the visible pane once,
and a dialog the provider parses there reads `clarify` whatever the hooks last
said — Claude's background sub-agents rewrite the hook marker (their tool
events say `working`, the main turn's Stop says `idle`) while a sub-agent's
permission prompt is still up. A stale `clarify` marker whose dialog is still
at the bottom of the screen also stays `clarify` (the pane layer below needs a
stable pane, and Claude blinks the pending tool's bullet while it waits). Then
the provider's own authoritative signal —
per-session `{state, ts}` markers written by the CLI's lifecycle hooks, or
Claude's live `claude agents --json` report (see
[providers.md](providers.md); Claude calls a session `busy` while any
background job is alive, so when the Stop hook says the turn ended the
provider reads the jobs instead — see [Background jobs](providers.md#background-jobs))
— then CPU sampling of the pane's process tree
(a cached `/proc` scan, 2.0 s TTL kept deliberately below the server's 2.5 s
probe memo so two consecutive activity computations never share a snapshot and
read a zero CPU delta — phantom idle), then the pane-hash heuristic: changing
= `working`, provider "waiting" patterns = `clarify`, static ≥ 3 s = `idle`,
no tmux = `offline`.

`activity_since` is the epoch that **reported** activity last changed value
(`agent_state.state_since`, stamped by every classification layer, not just the
pane one), so the UI can rank how long a session has been in its current state
— attention ordering and the sidebar's wedged-session watchdog. It is `0` for a
session with no live reading at all (offline, never started), and consumers
should treat `0` as unknown rather than "changed at the epoch". **Re-check any
consumer against live values**: this field previously read a key nothing had
ever written, so it answered `0.0` for every session, and anything gated on
`activity_since > 0` — the wedged-session branch included — had never once run.

`urgency` and `since` (`core/session_view.py`, T-182) order the sidebar, the
fleet view (SPEC §5.2): `0` waiting on you (asks you, paused on its route),
`1` stopped or failing (failed, agent closed), `2` to check (review it), `3`
working, `4` waiting to start (waits for memory or an account limit,
starting, moving), `5` idle, `6` finished (landed, asleep), read from the
row's state (`backend/words.py row_status`, the id `mindflock ls` prints).
`since` is when the row entered that state: `activity_since`, or when it was
put to sleep; null when unknown. Both are stamped on this device's rows as
the listing is served (after the sleep and quiet overlays); another device's
rows carry their own server's. The web takes groups 0–2 from the one Needs
you list (`GET /api/decisions`: a session's card band and `since` win, and a
row not on the list ranks no higher than working), so these two are for
readers with no list in hand. Line 2 of a row shows `since` ("12 min") for
every group but working and waiting to start.

`diff_stat` (J3) is the total change the session has produced vs its
per-session base — committed-beyond-base **plus** uncommitted tracked changes,
one `git diff --shortstat <merge-base(base, HEAD)>` cached ~10 s per session.
Untracked files aren't counted (counting them would mutate the index on every
poll). `null` when unavailable (paused / loading / no worktree / git failure).

`memory` is the session's memory from the per-session sampler
(`backend/web/core/memory_watch.py`, every 15 s): `mb` is the whole process
tree of its tmux panes (the pane's process and every descendant) in MB — PSS
(shared pages split between their users, `/proc/<pid>/smaps_rollup`) where the
kernel reports it, else RSS. `agent_mb` is the agent CLI itself (the first
non-shell process under the pane, plus its children that are the same CLI —
codex's node wrapper and its native binary), `mcp_mb` the MCP stdio servers it
started (MindFlock's `-m backend.mcp`, any command line naming `mcp`, or a
server configured in `~/.claude.json` / `~/.codex/config.toml`, each with its
whole subtree), `other_mb` the rest (launcher shells, the agent's tool shells,
test runs, dev servers); the three add up to `mb`. `peak_mb` is the highest
`mb` seen since the server started or the session's panes were relaunched,
`procs` how many processes the tree holds, `at` the sample time (epoch s).
The launch gate costs one more session at `agent_mb + mcp_mb` only
([session-engine.md](session-engine.md#memory-admission-by-measured-cost)).
`null` while not sampled yet, not running (no tmux pane), or when the last
sample is over 5 minutes old. A dict read on both snapshot paths, so it is
never older than the sampler's last tick plus the 4 s tick.

`sleeping` is set while the session's agent is asleep
([session-engine.md](session-engine.md#sleeping-agents)): its CLI and MCP
servers were stopped on purpose, idle, to free memory (`freed_mb` ≈ what they
held); `activity` reads `offline` meanwhile, but it is not a crash — the UI
paints it **Asleep**, outside Offline, the bell and "Restart all". Opening
its terminal, `/send`, the queue, Send now, a mailbox message or `/wake`
wakes it, resuming the conversation. A **paused** session is never woken or
relaunched by any of these: its terminal socket closes with 4423, and `/send`
and Send now answer 409 `{paused: true}` — only `/resume` starts its agent.

`ready_to_check: {card, since} | null` names the open check card (To-do →
Ready to check, the same cards `/api/todo/badge`'s `ready` counts) a
finished session waits on; the web UI's chip reads **Ready to check** when
nothing that needs the person outranks it.

`held_offline: true` (with `held_since`, epoch seconds, and `held_reason`:
`the server restarted` \| `out of memory (killed)` \| `the agent crashed` \|
`it was not running when the server started` \| `memory was running out when
it stopped`)
marks a session **held offline**
([session-engine.md](session-engine.md#held-offline-the-default-after-a-crash)):
its agent died in a crash and, with `general.revive_on_start` off (the
default), nothing starts it by itself — so it uses no memory. The fields are
omitted when it is not held. Like a paused one it is never relaunched by a
touch: its terminal socket closes with **4424**, `/send` queues a submitted
prompt and answers 409 `{error, held: true, queued: true}`, Send now answers
409 `{held: true}` (the item stays queued), the queue drain waits. Only a
person's Start — `POST /api/instances/{title}/revive` or
`POST /api/server/revive-all` — releases it (removing, pausing or moving the
session drops it too).

`workspace_missing` (L1c) is `true` for a started, non-paused session whose
workspace directory no longer exists (deleted outside MindFlock). The UI renders
these as a muted row + placeholder pane with a single **Delete** action
(`DELETE /api/instances/{title}`, which tolerates the missing dir).
`has_origin` (L2) tells the UI to replace **Push** with setup guidance when the
workspace has no `origin` remote — pushing would only fail in the shell.
`last_turn` (L3) is a one-line, markdown-stripped snippet of the session's
latest conversational turn (provider-dependent; `null` when the provider
doesn't expose one) for at-a-glance triage across many sessions.
`last_say` is the session's **spoken line** — what the phone's voice mode
says when the turn ends: the `Say:` line the session wrote at the end of its
newest reply, else a digest of that reply (≤ 320 chars; `null` when there is
no reply). `voice` is whether voice mode is on for the session (one stat on
its flag file). Both are served on the cheap snapshot path too (`last_say`
carried over, `voice` read fresh). See
[Voice](#voice-talking-to-a-session-from-the-phone) for where the line comes
from and the routes that set the flag.
`flock` is whether [Flock mode](#flock-mode-every-prompt-asks-for-workers) is
on for the session (one stat on its `.flock` file; read fresh on both paths).
`asking` is the first-class **"it is asking you something"** signal
(`core/asking.py`), `null` when it is not, else one shape for both ways an
agent waits on a person:

* `kind: "dialog"` — the activity reads `clarify` (a dialog on screen, the
  CLI's hook, a waiting-prompt pattern). `text` is the dialog's question line
  (≤ 300 chars), `dialog_id` / `parsed` / `source` what
  [`GET /dialog`](#another-agents-view-output--answer) would answer, all read
  off the screen the activity probe already captured (parsed once per
  distinct screen, never a second capture); with no fresh capture they are
  `null` / `false` and a client fetches `/dialog`. `ts` is when the reading
  became `clarify`.
* `kind: "question"` — the agent asked in **plain prose** and its turn ended:
  the activity reads `idle`, the newest reply ENDS with a question, and no
  input has reached the session since. `text` is the question sentence(s) of
  the reply's final paragraph (≤ 300 chars; a `Say:` line decides when the
  reply has one; a `?` in an earlier paragraph or inside code does not
  count), `ts` the reply's stamp (the Stop hook's; else when it was first
  seen), `dialog_id: null`, `parsed: false`, `source` where the reply came
  from: `"hook"` (Claude's reply file), `"transcript"` (the provider's newest
  assistant message — Claude's transcript, Codex's rollout) or `"screen"`
  (the last text paragraph above the input prompt, any other CLI). Any input
  clears it — a `/send`, an `/answer` by a user, a keystroke in a web
  terminal (scroll-wheel included), a queued prompt going in — and so does
  [`POST /asking/dismiss`](#another-agents-view-output--answer); a newer
  reply that asks shows again. It is answered with a prompt (`/send`).

`asking` is a probe field (memoized ~2.5 s, carried over on the cheap
snapshot path). `notifications.ask_popup` (default on) says whether the UIs
pop it up mid-screen ([configuration](configuration.md));
`notifications.prose_questions` (default **off**) says whether a reply that
ends with a question in plain words counts at all — off, `asking` carries
only dialogs, no `session.question` fires, the outbox lists no question rows
and `/dialog` serves none; a real prompt (a permission, a plan approval,
Claude's question menu) is unaffected.
`task_headline` is what the session is working on as a short verb phrase
(~2–6 words, sentence case) — the sidebar row's task line. It is read from
`last_prompt_full` by fixed rules (`backend/task_headline.py`: no model, no
network): politeness and preambles are dropped, MindFlock's message envelope
is stripped, questions become *Investigate/Explain/Check …* and complaints
*Fix/Polish/Speed up …*. A phrase is only built when a rule matches cleanly;
otherwise the headline is the person's own words — the first sentence of the
ask, cleaned the same way and cut to 8 words with "…" — never a guessed
phrase. A prompt that carries no task — "continue", "yes", a
status ping, a bare "commit and push", MindFlock's revive prompt or its own
notes — does not replace it: the row keeps the last meaningful headline of
the same conversation (process memory, keyed by title + the window's
conversation id), else the headline of `task`, else that prompt's own
("Continue"). `null` when there is nothing at all. `task_headline_prompt` is
the prompt the headline was read from (the remembered one, or `task`) — the
row's tooltip, so a later "continue" never stands in for it; `last_prompt` /
`last_prompt_full` stay the newest prompt. Rows from a paired device that
predates the fields get both computed by the gateway from their
`last_prompt`.

What counts as "no task": besides the above, a MindFlock **message** (agent
or CLI traffic, `[MindFlock message … from …]`) is read for its words but
never replaces the session's own task — one note sent to six sessions made
all six rows read the same. A fenced worker's **fence** block
(`MindFlock fence (…) — your task's contract…` and its rule lines) is removed
wherever it sits; a prompt that is nothing else has no headline. A
context-compaction banner ("This session is being continued from a previous
conversation…") is machine text: it is never remembered as the task, and is
shown only as the request its summary records when there is nothing else. A
standing job's role ("You are the MindFlock marketing engine on its daily
run…") reads as *Run the MindFlock marketing engine*.

`purpose` is what the session is FOR, one plain sentence (sentence case, no
trailing period, at most ~70 characters) — the line the desktop rail and the
phone show under the name. With `purpose_source: "model"` it was written by
the cheapest model of the flock's own one-shot CLI (`claude -p --model
haiku`: the provider's `oneshot_argv` plus `model_launch_args` for the last
rung of its `model_ladder`; the CLI's own login, nothing configured), from
the session's meaningful prompts: its creation `task`, its first meaningful
prompt, its latest meaningful prompt (`task_headline_prompt`), its title,
branch and repo — never MindFlock envelopes, "continue"/"yes", status reports
or compaction banners (`backend/web/core/session_purpose.py`). With
`purpose_source: "prompt"` it is `task_headline` (no model path, the switch
off, the call not answered yet, or it failed). The model never runs on this
request: the row reads a stored answer, and when the session's meaningful
prompts changed, the background tick queues **one** call for them — at most
one call per (session, hash of those prompts), at most 6 calls a minute and
2 at once across all sessions, a 45 s timeout, and a failure backs off
(60 s doubling to 1 h per session; 3 failures in a row back off every
session). Until a new answer lands the row keeps the previous purpose.
Answers persist in `~/.mindflock/session-purposes.json`, so a restart does not
ask again. Rows from another device or a peer carry the purpose their own
server wrote; one that predates the field gets its `task_headline` with
`purpose_source: "prompt"`. Pending rows (no session yet) have
`purpose: null`. The switch: `GET`/`PUT /api/session-purposes/settings`
([configuration](configuration.md#session-purposes)).

`parent` is the title of the session this one works for: the orchestrator
that spawned it, or one that later adopted it through
`POST /api/instances/{title}/parent`. It is `""` for a root, and also when the
stored parent is not a live local session. A stored link is only a claim, and
a reused title must never inherit someone else's children. `spawned` is
`true` when an agent created the session (`POST /api/instances` with
`spawned: true`, which the MindFlock MCP's `spawn_session` sends). It is set
once and never changes, and it is what allows an agent to delete the session.
`created_at` is when this session record was created (epoch seconds, `null`
when unknown). A title can be reused once its session is gone, so anything
keyed by title (a stored report from it, say) is compared against it.
`playbook` is the playbook the session was created with — `"split"` for the
New dialog's **Split across workers** (an orchestrator from its first prompt,
before its first worker exists; the UI's answer strip keys on it), `""` for
none. Set once at create time; persisted in `state.json` only when set.
`hidden_by` names the feature that owns the session and keeps it off the
session rail, the `Ctrl/Alt+1…9` window numbers and the prompt-target
pickers: `"verify"` for a Verify checklist run (`POST /api/test-plans/{id}/run`
creates its session with the flag), `""` for the user's own work. It is web
metadata (`backend/web/core/hidden_sessions.py`, persisted as
`session_hidden.json` in the config dir), not engine state, and it is dropped
with the session so a reused title starts unhidden. **The title is not the
signal**: a session someone named `verify-foo` has `hidden_by: ""` and is
listed like any other. Runs created before the field existed are flagged at
server start when a checklist still names them as one of its runs; a client
that receives a row with no `hidden_by` at all (an older server) falls back
to the `verify-` prefix.
`quiet: true` marks an **agent check's own session**: a `check-<words>`
session the To-do window's **Have an agent check** or a follow-up's agent
check started because the work could not go to an existing session. The web
UI leaves it out of the Terminals view (formerly the Grid) (every layout, Auto included), the Overview (formerly the Sky), the
sidebar's session list and the window numbers — the To-do window's chat shows
the check — but keeps it in its instance store, so the To-do dialog's
Blocking group still lists it when it asks a question or waits for an
approval. **Open as session** (`POST /api/instances/{title}/unquiet`, below)
clears it, and the session is an ordinary one from then on. A quiet session
**closes itself** (✕ close: agent stopped, worktree and branch kept,
Recently closed — never a delete) once its check is over and its agent is
idle: a to-do check when every to-do it was started for has its report (the
item's `check` names it and is no longer `working`), a follow-up check when
the follow-up runner recorded the result; an un-quieted one never does. Web
metadata (`backend/web/core/quiet_sessions.py`, persisted as
`quiet_sessions.json` in the config dir: `{title: {since, why:
"todo_check"|"followup_check", todo_ids?, followup_id?}}`), moved by a
rename and dropped with the session. The cached fast path of this route
re-reads it on every call. `false` on pending rows; absent from an older
server (read it as `false`).
Pending (not-yet-created intake) rows carry `parent: ""`, `spawned: false`,
`playbook: ""`, `created_at: null`. The cached fast path of this route recomputes `parent`
on every call, so a re-parent shows at once rather than on the next tick.
See [mcp.md](mcp.md#lineage-parents-workers-limits).

`lane` is the session's **Fast-track** target (the UI never says "lane";
the API does) — how far MindFlock carries it once
its agent is done (`target`: `leave` · `commit` · `push` · `pr` · `merge`),
whether it asks first (`ask_first`), and `owner`, the session that drives the
branch: a copy session on the same `(repo, branch)` shows its owner's fast-track and
is never armed itself. `null` = Off (nothing armed). The Fast-track driver
carries it out; see [the guided workflow](#guided-workflow-commit--push--pr--merge).
`run` names the team run the session belongs to (`role` `task` today; `lead`
and `piece` come with splits), or `null` — see
[Team runs](#team-runs). Pending rows carry both.

`mcp_attached` says whether **this launch** of the session's agent got the
MindFlock MCP tools: `true` when the launch carried the attach flags, `false`
when the CLI started without them (attach was off, the CLI can't be
attached, the provider ran the bare program, or a resumed session relaunched
a command configured before this server started), `null` when this server
process never saw it launch (an agent still running from before a restart).
Every launch site records it — the engine's first start and resume, the web
relaunch, the Assistant — in memory only; it is never written to
`state.json`. The UI uses `false` to tell you to restart the agent before a
playbook can name tools it doesn't have.

`last_report` is on a **worker's** row: the newest `kind: "result"` message
(its `report_result`) it sent to its **current** live parent, consumed or not
— `{"id", "status", "summary", "ts"}`, with `summary` the report's summary
line (its `Details:` block dropped) sanitized to one line of at most 140
characters and `status` the reported `done`/`blocked`/`failed`. `null` for a
root, before the first report, or when the only reports predate this
session's `created_at` (a namesake's). Read from the mailbox, cached per
(parent box version), never marking anything read. Pending rows carry
`mcp_attached: null`, `last_report: null`.

### `POST /api/instances` → **202**

Create + start a session. Provisioning runs in the background; the session
appears as `loading` until ready.

**`request_id`** (optional, any printable string ≤ 128 chars, chosen by the
caller): a retried create with the same id is answered with the first
create's status and body plus `replayed: true`, and makes no second session;
a repeat while the first is still running is **409** `{in_progress: true}`.
Kept 24 h in memory (a restart forgets them); a failed create is not kept, so
a retry runs again. An id placement makes (`place-<hex>`, on a create another
device of yours forwarded) is kept on disk for 30 days instead, with the
device that sent it, so that device can ask about it and cancel it
(`/api/placement/requests/{id}`, [placement.md](placement.md#api)); a create
with a cancelled id is **409** `{cancelled: true}` and starts nothing. Such a
create that raised or answered 5xx is kept too, and answered by whether the
session it made (by the title it was registered under) exists; a repeat of
it then replays that session; one that waits in the launch-gate queue is
answered by its queued title. The
same rule holds for `POST
/api/instances/{title}/messages` (per recipient), and `ship_session` keeps
its own through `POST /api/receipts/claim` / `POST /api/receipts/finish`
(`{scope: "ship:<title>", request_id, body? | failed?}` → `{state:
"new"|"running"|"done", body?}`; only `ship:` scopes).

```jsonc
{
  "title": "sc-19815",          // optional: with story_id defaults to sc-<id>; else
                                //   named from "prompt" (add-readme-section-about-setup,
                                //   -2 when taken), else from repo_path's folder name
                                //   (sitecheck-bot7), else "untitled" / "untitled-N"
  "program": "claude",          // optional; default from ~/.mindflock/config.json
  "repo_path": "/path/to/repo", // base repo (plain sessions; optional for provisioned)
  "in_place": false,            // run directly in repo_path, no worktree
  "general": false,             // a General session: no repo_path, no git — a folder of its own
  "guess_place": false,         // no repo_path: guess the repo (or General) from prompt
  "init_repo": false,           // git init + initial commit if needed
  "create_folder": false,       // make repo_path when it doesn't exist (strict true)
  "provisioned": true,          // provision a fully-loaded workspace
  "workspace_strategy": "worktree", // or "clone"
  "story_id": "19815",          // → branch feature/sc-19815/<slug>
  "prompt": "…ticket text…",    // seeds the agent on first launch
  "launch_args": ["--dangerously-skip-permissions"], // optional per-session flags
  "extra_launch_args": ["--model", "opus"], // optional: flags ADDED to the defaults
  "parent": "orch",             // optional: live session this one works for
  "spawned": true,              // optional: an agent created it (strict boolean)
  "hidden_by": "verify",        // optional: a feature's helper session, kept off the rail
  "quiet": "todo_check",        // optional: an agent check's own session ("todo_check" | "followup_check")
  "base_ref": "3f2c9e1",        // optional: cut the worktree from this commit-ish
  "base_branch": "you/orch",    // optional, with base_ref: the recorded diff base
  "continue_branch": "feat",    // optional, with base_ref "origin/feat": work ON feat itself (shared)
  "playbook": "split"           // optional: "Split across workers" (see below)
}
```

**`general: true`** makes a General session ("Ask or do anything on this
computer"): no `repo_path`, no worktree, no branch. It runs in a folder of its
own, `~/.mindflock/general/<title>`, made at its first start (see
[session-engine.md](session-engine.md) "General sessions"). **400** `{error,
code: "general"}` with `provisioned`, `playbook`, `base_ref`, `base_branch`,
`continue_branch` or a fence, each of which needs a repository.

**`guess_place: true`** with no `repo_path` lets the server pick the place
from `prompt` (`core/repo_guess.py`, the same guess as `POST
/api/repo-guess`). It picks a repo (sent on as `repo_path`) or General. The
202 body then carries `place_guess: {kind, path, name, why, confident}`.
Voice, the To-do check and MindFlock MCP's `spawn_session` without a repo
use this.


A full slash-path in the title (e.g. `feature/sc-1/foo`) is used verbatim as the
branch. `provisioned` + `repo_path` provisions **that local repo** (setup
commands auto-detected, no shared cache seeds); `provisioned` without
`repo_path` requires the configured `[repository].url`. Errors: 400 (empty
title, bad strategy/config), 409 (title exists, a spawn limit, or a branch or
workspace a closed session still holds; see below).

**A folder is never created implicitly.** A `repo_path` that does not exist is
**400** `{"error": "No folder at <path>", "detail": "No folder at <path>",
"reason": "no_folder", "path": "<resolved path>"}` — nothing is made, nothing
is started — unless the body carries `"create_folder": true` (strictly the
boolean), which makes the folder (and, with `init_repo`, `git init`s it plus an
initial commit). `path` is the resolved absolute path the check used.
`init_repo` on the home folder, or a folder above it, is **400** *"<path> is
your whole home folder, so it can't become one git project: …"* (*holds your
whole home folder* for one above): its first commit would take in everything
the person has. The New dialog never offers it; `mindflock new --init` can ask. The
folder becomes `general.last_repo_path` (the New dialog's first Recent folder)
only once the session has actually **started** — a create that fails in the
background is not remembered.

`launch_args` (optional) are extra CLI flags appended on **every** (re)start of
this session's agent, after the provider's own saved flags. They are validated
with the same rules as provider `[launch] args` (a list of non-empty tokens; no
newlines/NULs; ≤512 chars each) → **400** on invalid input. Omitting the key
means "not specified", so the session inherits the global default for its
provider (`coding_cli.default_launch_args`, see
[configuration.md](configuration.md)); an explicit list — **even `[]`** — is used
verbatim, so a default the caller toggled off is honored, not re-applied.

`extra_launch_args` (optional, ignored when `launch_args` is present) are
flags **added to** that global default instead of replacing it, validated the
same way. This is what the MindFlock MCP's `spawn_session` sends, so an
orchestrator adding `--model opus` never strips a worker's skip-permissions.
The two lists are merged by flag group (a flag with the values that follow
it): an identical group appears once, and the same flag with a different
value is kept after the default, so the CLI's last-flag-wins rule applies.

`profile_id` (optional) pins the auth profile the session's CLI runs under
(see [accounts.md](accounts.md)), with the same tri-state: absent/`""` =
inherit the app-wide default profile, `"default"` = explicitly the CLI's own
login, anything else must name a configured profile → **400** on an unknown
id.

`profile_model` (optional) overrides that profile's own model pin for this
session only — an OpenRouter model id for a gateway profile, the CLI's model
flag elsewhere. Blank keeps the profile's pin (which blank in turn means the
CLI's own default). Rejected with **400** when longer than 200 chars or
carrying a newline/NUL, since the value ends up in an env var and a launch
flag.

`plan_first` (optional, boolean) appends the plan-first instruction to
`prompt`: the agent lists every file it intends to create, modify or delete in
a `mindflock-plan` block and waits for the go-ahead (the Map's **Go** button).
Independently, a prompt always names the repo's red zones when it has any —
see [Code map & red zones](#code-map--red-zones).

`playbook` (optional, **legacy**) was the New dialog's **Split across
workers**; the dialog now starts a split as a [team run](#team-runs)
instead, and this field is kept for older clients. The only value is
`"split"`. The prompt is decorated through the playbook registry
(`backend/mcp/playbooks.py`): its first line becomes `Split across workers
(MindFlock): <task>` (the line the pane pins), followed by the split
instructions naming the agent's own MindFlock tools — commit shared
groundwork, one `spawn_session` per independent piece, `wait_for_session`,
review and merge each report, ask before deleting. Decoration runs before
the red-zone / plan-first notes and is idempotent (an already-decorated
prompt is left alone). The session is forced into a worktree of its own
(`in_place` is ignored), since its workers fork from its commits, and records
`playbook: "split"` on the session (the row's `playbook`). **400** for
any other value, an empty `prompt` (`… needs a task`), a non-git folder
(`… needs a git repo`), or a program whose CLI doesn't get the MindFlock tools
(`Split across workers needs the MindFlock tools: This CLI doesn't get the
MindFlock tools` — attach turned off, or a provider with no auto-attach).

`hidden_by` (optional) marks the session as a feature's helper rather than
the user's work, which keeps it off the session rail, the window numbers and
the prompt-target pickers (the row's `hidden_by`, above). The only value is
`"verify"` — what `POST /api/test-plans/{id}/run` passes for a checklist run;
absent, `null` or `""` is an ordinary session. Anything else answers **400**
`hidden_by must be one of verify (got …)`, so a typo cannot quietly hide a
session. The flag is recorded under the claimed title once the create
succeeds and is never read from the title: `verify-…` is accepted as a name
like any other, and without the flag such a session stays listed. Refused for
a shared-folder session.

`quiet` (optional) makes the session an agent check's own, kept out of the
grid and the rail (the row's `quiet`, above): `"todo_check"` (what the To-do
check passes) or `"followup_check"` (the follow-up runner's). Absent, `null`,
`false` or `""` is an ordinary session; anything else answers **400** `quiet
must be one of todo_check, followup_check (got …)`. Marked under the claimed
title; the `session.created` event then carries `data.quiet: true`, so a
client's optimistic row stays out of the Terminals view and the rail too. Refused for a
shared-folder session.

`POST /api/test-plans/{id}/run` refusals carry a machine-readable `reason`
(a route's Verify stop reads it): 409 `busy` (a run is in progress; `session`),
`memory` (the launch gate refused or queued the verify session for low memory —
the queued launch is withdrawn; `detail` is the gate's sentence; no run is
opened), `no_steps`, `human_only`, `repo_gone`, `launch_failed` (any other
create/send failure, with its status), and `send_failed` (a walk handed to the
plan's own session could not be delivered — paused, over budget; `owner`
names it, no `session` key, and the plan is put back). `memory` only ever
applies to a separate checker: a walk in the session's own agent creates
nothing. The checker rewrites its results file
after every step (`"finished": false`); those partial answers are folded into
the open run and stamp its `progress_at`.

**The one start path** (`plan`, `start_at`, `from`; SPEC §8.5). Every start
— New, the top box, Incoming, Ideas, Scheduled, a route's own session — goes
through this create.

- `plan` (optional): the route the new session starts on, by id — a saved
  route, a built-in (`builtin:…`), or one of the four lane routes
  (`builtin:lane-*`, which arm the session's lane; no flight). `"none"`,
  `""` or absent is Just the agent: nothing runs after the agent. The server
  never applies a repository's default route here; the caller sends the one it
  preselected. `start_at` (optional, a flight route only): the stop to start
  at. Both are checked before anything is made: **400** `{error, code,
  field}` with `code` `bad_plan` (not a string; `start_at` without a
  `plan`), `unknown_plan`, `unknown_step`, `needs_project` (a lane route on a
  General session) or `preflight` (the route's own pre-check, with
  `problems`). A create the launch gate queues hears these before it waits
  and starts on its route when it is made. The route starts on the session as
  `POST /api/flights/start {title, plan_id, start_at}` would (a session just
  made is still loading, so its first Agent stop is the task it was given).
  A lane route arms the session's lane at once, before its workspace exists,
  with the `/lane` route's own refusals (no git, a folder or branch another
  session drives); a shared-folder session takes no route (**400**).
  The 202 says how in `route`: `{plan, flight}` (`flight` is the flight's id,
  `null` for a lane route), or `{plan, error}` when the route could not start
  after the session was made (the session stays, on Just the agent). Steps
  drawn by hand are not taken here: they go through `POST /api/flights/start`,
  which checks a paired phone's steps.
- `from` (optional): where the start came from — `new`, `incoming`, `idea`,
  `schedule`, `sent` (the top box), `agent` (an agent's spawn, a team run's
  member) or `route` (a session a route stop makes). Anything else is **400**
  `code: "bad_from"`. Absent: `agent` for `spawned: true` or a team run's
  member, else `new`. Every start that makes a session emits one
  `session.started` event, `data: {from, title, program, route, account?}`
  (none for a `quiet` or `hidden_by` session); Incoming's ticket, issue, epic
  and pull-request starts, which make their sessions themselves, emit it too
  (`from: "incoming"`, `route` the route they armed).
- **The account** (no `profile_id`, or a blank one): it comes from the
  agent's pool, the next with room ([accounts.md](accounts.md)). The default
  account stays unless it is cooling down after a limit, a reading under 30
  minutes old has it at or past the pool's early switch (90 % of its 5-hour
  window), or the start is automatic (a timer, a route, an agent, a queued
  start) and it is the account kept for sessions you start. Then the pool's
  own order picks the next eligible account (the same skips as a limit
  switch), walking past one that is itself at or past the early switch to the
  next with room; when every other account is past it, the one with the most
  room, and for an early switch only when it has more room than the default.
  With none it stays on the default. A pool set to Ask me or Wait never moves
  a start. `GET /api/settings/auth-profiles` serves the same pick for a
  person's start as `next_with_room`, so New can preselect it. The 202's `account` says which
  and why: `{profile_id, label, from, why: "limit"|"early"|"kept"}`. A named
  `profile_id` (including `"default"`, the CLI's own login) is never changed.
  A pool of one account is never read.

**Lineage** (`parent`, `spawned`). These are what the MindFlock MCP's
`spawn_session` sends; see [mcp.md](mcp.md#lineage-parents-workers-limits).

- `parent` must name a live local session, else **400** `unknown parent
  session: <x>`. A parent that is over its budget answers **409** with
  `budget_locked: true`.
- `spawned` must be a real JSON boolean (`null` means false), else **400**
  `spawned must be a boolean`. It can't be set any other way, ever, so a
  string `"false"` must not read as true.
- **Spawn limits** are checked under the registry lock at the moment the title
  is claimed, so two concurrent creates can't both take the last slot. Each
  violation answers **409** with a message naming its env knob. With a
  `parent`: the parent may have at most `MINDFLOCK_MAX_CHILDREN` (default 8)
  live children, and the new session's depth (root = 0) may be at most
  `MINDFLOCK_MAX_SPAWN_DEPTH` (default 3). With `spawned: true`, with or
  without a parent: at most `MINDFLOCK_MAX_SPAWNED` (default 24) agent-spawned
  sessions live in total. The knobs are read on every request.
- **Launch gate** ([session-engine.md](session-engine.md#launch-gate)). Every
  create asks it first. A `spawned: true` create (not a team run's own
  member, which its run's planner paces) that has to wait is **queued**:
  **202** `{title, queued: true, status: "queued: waiting for memory",
  reason, position, waiting_for_memory: {…}, parent, spawned: true}`. A blank
  title is named then, from the prompt. Nothing is created yet. Until the
  queue creates it (one at a time, as memory allows), the title is listed as a
  `pending` provisioning row carrying `waiting_for_memory`, and taken: another
  create of it is **409** `… already exists (it is waiting for memory)`. A
  full queue is **409** `{memory_queue_full: true}`. A create the queue makes
  and that then fails is readable from `GET /api/create_failures`. A
  person's create (no `spawned`) while memory reads low, now or once the
  agents still starting have grown, is **409** `{memory_confirm: true, level:
  "low"|"critical", message, error, free, total, warming, live, memory}`;
  resend it with `start_anyway: true` to create it regardless. When another
  computer of yours has room (it takes sessions, memory ok, room, not on
  battery: `launch_gate.elsewhere`), the 409 also carries `elsewhere: {device,
  label}`, and the New session dialog comes back on its form with Runs on
  on that computer ("on mac-mini · memory tight here · Start here anyway",
  which starts it here with `start_anyway`), the words typed as its task instead of asking (SPEC §13.1 step 1, OD-64). A queued
  create's Start anyway (`POST /api/launch-gate/{title}/start`) asks the same
  memory confirm first (409 until resent with `start_anyway: true`); past it
  the create runs gated and is never refused again by the create's own
  memory check. The queue survives a
  server restart ([session-engine.md](session-engine.md#launch-gate)).
- `session.created` carries `parent` / `spawned: true` in its `data` when set.
- `/copy` and `/branch` never inherit either field.

**Fork point** (`base_ref`, `base_branch`). For plain worktree sessions only.
`base_ref` is a commit-ish resolved in `repo_path`; the new branch is cut from
it instead of the repo's HEAD. `repo_path` stays the canonical repo, so the
session's cleanup never depends on where the ref came from. `base_branch` is
recorded as the session's diff/stage base. Without it, the base is `base_ref`
itself when that is a local branch, else the repo's current branch.

| Request | Response |
|---|---|
| `base_ref` or `base_branch` with `provisioned` | **400** `base_ref is only supported for plain worktree sessions (not provisioned)` |
| `base_ref` or `base_branch` on an in-place session (including a non-git folder forced in-place) | **400** `… (not in-place)` |
| `base_branch` without `base_ref` | **400** `base_branch requires base_ref` |
| a ref that names no commit | **400** `unknown base_ref: <x> (no such commit in <repo>)` |
| an option-shaped or control-character ref | **400** `invalid base_ref: …` |

**Continue a pushed branch** (`continue_branch`). With `base_ref:
"<remote>/<x>"` and `continue_branch: "x"` the session's worktree is checked
out ON `x`, tracking `<remote>/x`, instead of on a new branch — two people (or
two of your machines) on the same pushed branch. The remote is fetched first
(bounded, 20 s; offline is tolerated when the remote-tracking ref is already
known). A missing local `x` is created tracking `<remote>/x`; an existing one
gets that upstream if it has none and is fast-forwarded when strictly behind
(a diverged local branch is left alone — the push check below catches it).
The engine records `x` as the session's `branch` and diff base exactly as for
any existing branch, and never deletes it on cleanup. The row carries
`shared_branch: true` (web metadata, `core/shared_branch.py`).

| Request | Response |
|---|---|
| `continue_branch` with `provisioned`, or on an in-place session | **400** `continue_branch is only supported for plain worktree sessions (…)` |
| `base_ref` is not `<remote>/<x>` for a remote of the repo | **400** `continue_branch needs base_ref to be a remote-tracking branch (<remote>/x), got …` |
| `base_ref` names a different branch | **400** `continue_branch … does not match base_ref …` |
| the remote has no such branch after the fetch | **400** `<remote>/x does not exist on <remote>` |
| `x` is checked out in a worktree of this repo | **409** `x is already checked out in <path> — work in that session, or close it first` |

If the new branch name already exists in the repo (say, left over by a closed
or paused session with the same title), the create answers **409** `a branch
named X already exists (a closed or paused session may still hold it) — pick
another session title` before anything starts. Should the background start
refuse it anyway (a race), the existing branch is marked pre-existing and is
never deleted by the failed start's cleanup.

**Provisioned branch taken.** A provisioned create answers **409** when its
branch is still checked out in the base clone by a kept worktree (`a worktree
for branch X already exists at …`), or, with the `clone` strategy, when the
clone directory already exists (`a workspace for branch X already exists at
…`). Without this the start would fail later, or silently adopt the old
clone with its commits. Both messages say "already exists", the wording the
MCP's default-title retry keys on.

**How the prompt is delivered.** A plain session whose CLI takes no prompt
argument (aider, goose, opencode, cline, or a custom script resolving to the
generic provider) has no way to receive `prompt` at launch, so the prompt is
held in the session's prompt queue and typed in once the agent is idle, as for
a worktree with a setup pass. A bare shell as the program never gets a queued
prompt. A multi-line prompt is pasted as one bracketed paste, so it arrives
as one turn.

The 202 body is the usual session object, plus `prompt_delivery` (`seeded`:
the CLI gets it at launch; `queued`: held in the prompt queue; `held`: held
until its turn in its orchestrator's order, with `order` — see [Worker
order and fences](#worker-order-and-fences); `kept`: the queue refused it
and the launch can't carry it (a CLI with no prompt argument), so it is kept
on the row (`queue.kept`, in Needs you) and the drain puts it first in the
queue as soon as the queue takes it; `none`: no prompt), plus a `note`
when the chosen account has no verified route for the
chosen agent — the session will run on the CLI's
own login, and the web UI warns about that at selection time while API and CLI
callers would otherwise never hear it.

### `POST /api/instances/batch` → **202**

Several sessions at once, one per task: the New box's several lines (SPEC
§8.4.1; `core.session_create.start_batch`). Body: every key `POST
/api/instances` takes but `title` and `prompt` (the agent, account, folder,
computer, `plan`, `place`…: the same for every session), plus `tasks` (2 to
20 non-empty strings, each one session's prompt; a task may instead be
`{task, repo_path}`, a line the person put in a project of its own: that
session starts in `repo_path`, never General, and the others in the body's
folder), `start_anyway?` and `request_id?`. Each session is named from its task by `title_from_prompt`,
numbered past every name taken and past the earlier tasks of the same batch
(`fix-login`, `fix-login-2`).

- The launch gate is asked **once**, as for one person's start: while memory
  is low the whole batch is **409** `{memory_confirm: true, …, count}` and
  nothing starts, until it is resent with `start_anyway: true`.
- The first task starts now, as a person's start. Each other one asks the
  gate as an automatic start (`from: "new"`): it starts now while this
  computer has room, else it **waits its turn** in the gate's queue and
  starts when memory allows (its row says so meanwhile). `GET
  /api/memory/capacity`'s `room` is how many fit now; New says how many
  start now before Start.
- `request_id`: pressing Start twice answers the first batch again
  (`replayed: true`) and starts nothing (as `POST /api/instances`).

→ `{titles: [names, in task order], started: [{title, queued?, position?}],
waiting: n, failed: [{task, error, status}], count}`. A refused task does not
stop the others; when every one is refused the answer carries the first
refusal's status and `error`. **400** when `tasks` is not a list, has fewer
than two tasks or more than 20.

### `GET /api/create_failures`

A create answers 202 before its background start runs, so a caller polling the
listing only sees a failed session's row vanish. This route says why:
`{"failures": {title: {"error", "ts"}}}` for every background start that
failed in the last 10 minutes (at most 64 kept), or only `?title=X`'s entry
(`{"failures": {}}` when there is none). `error` is the same text the
`session.create_failed` event carries. The MCP's `spawn_session` reads it to
explain a worker that vanished while loading.

### `POST /api/repo-guess` → **200**

Where a task should run: a repo of this device, or General (no repo).
`{"prompt": "…"}` (capped at 4000 characters) → `{kind: "repo"|"general",
path, name, why, confident, alternatives: [{kind, path, name, why}]}`.
`core/repo_guess.py`, cheap and local, with no model call. The signals are:

- the repo's name, or its parent folder's, named in the prompt;
- word overlap with past sessions' titles and tasks, weighted by rarity and
  halved every 21 days;
- the README's top words;
- a small recency prior.

General wins on past General sessions, computer and world words ("disk",
"install", "hotel"…) and a question with no code words. A code task with no
evidence answers the newest repo with `confident: false`. `why` is a few
words ("“mindflock” is named in the prompt", "like “Fix the voice…”",
"a general question"). The New dialog's **Where** row, Move to repo… and
`guess_place` creates read it. Forwarded to another device like the other
read-only lookups.

### `POST /api/session-plan` → **200**

Fill in the New Session form from one sentence. **Creates nothing** — no
directory, no repo, no branch, no worktree, no session. It reads the filesystem,
asks one headless model turn, and answers with the fields the dialog already
owns; everything is still made by the user pressing **Create**, through the
unchanged `POST /api/instances` above.

```jsonc
{ "text": "work on the auth bug in acme-api, in a worktree" }
```

```jsonc
{
  "title": "auth-bug",                                          // string
  "repo_path": "/home/me/code/acme-api",       // string, always absolute
  "prompt": "Look at why token refresh fails after an idle hour and fix it.", // string
  "in_place": false,                                            // bool
  "init_repo": false,                                           // bool
  "folder_exists": true,                                        // bool
  "folder_display": "~/code/acme-api",         // string, ~-relative under $HOME
  "is_git": true,                                               // bool
  "note": "Filled in from what you typed — check it and press Create. Using ~/code/acme-api. Work happens in a new worktree, not in the folder itself." // string
}
```

All nine keys are **always present**, and `repo_path` is always a non-empty
absolute path.

`folder_exists` is `false` only for a `new:<name>` answer that landed somewhere
nothing is yet — every numbered candidate came out of a walk of the real
filesystem. **A client must not create a session in a folder that does not exist
until the user has confirmed that folder in as many words.** Creating a directory
is the one thing a plan proposes that outlives the session and that closing it
never takes back: a worktree goes when the session does, but nobody comes back
for the folder. `folder_display` is the spelling to put in that question — `~`-relative under
`$HOME`, the plain path otherwise — identical to the one the `note` uses, so the
two never name the folder differently. It is never what a session is created
with (`repo_path` is), so no shortening here can change which directory is
opened. It deliberately differs from the spelling the *model* sees: the folder
menu in the prompt collapses anything outside `$HOME` to `…/<name>` so no
absolute path is ever in the model's context to copy, but a confirmation that
named no parent would be a question nobody can answer — and `resolve` reports
the realpath, so a symlinked `~/code` puts a brand-new project outside `$HOME`
routinely. **The model never names a folder.** The server walks the
filesystem first (the same recency ladder `GET /api/repos/suggest` uses, plus up
to three `GET /api/repos/search`-style name lookups drawn from the sentence),
renders that menu into the prompt as *home-relative* spellings only, and the
model answers with the **number** of a row — or the literal `new:<name>`, which
is sanitized to one path segment under a parent the server picks (first existing
of `~/code`, `~/projects`, `~/src`, `~/dev`, `~/work`, `~/Development`, else
`$HOME`). There is no branch of the resolver that turns model text into a
filesystem location, so the bare-name-becomes-`makedirs` hazard behind
`in_place` creation cannot be reached from here. An out-of-range number is an
**error, not a clamp** — clamping would hand back a folder the model never chose
under a note claiming it did.

`in_place` is `false` (its own branch) unless the sentence explicitly asked to
work in the folder itself: every start is on its own branch, and a missing or
unreadable answer from the model is not such a request. `in_place` and
`init_repo` mirror `POST /api/instances`' own clamps, so the form can never show
a mode the 202 would silently change: a non-git folder is always
`in_place: true`, and `init_repo` is set only for a project the sentence said was
new. `is_git` says whether the folder is a git project, so a client can say,
before Start, that the agent would change the files of a folder that is not one
directly (`in_place` alone can't tell that from a git folder the person asked to
work in). `provisioned` is never emitted and never accepted. `note` is composed
server-side from resolved facts (which folder, which mode, why it was clamped,
and an "I wasn't certain" clause when the folder matched by substring rather than
by name) — the model never writes it, because a model-written note is a sentence
that can disagree with the form under it.

Errors carry one human sentence and leave the form untouched:

- **400** `{"error": "say what you want to work on"}` — blank body; and
  `{"error": "that reads like an answer format rather than a request — say what
  you want to work on"}` when the sentence is nothing but output-contract markup
  (those lines are dropped whole, never substring-stripped, so ordinary prose
  mentioning `<commit>` survives). The stripper is shared with
  `POST /api/tickets/compose` and knows **four** contract names, not three:
  `newsession`, `commit`, `testplan` and — since New → Ticket — `newticket`, all
  derived from one list (`session_plan._CONTRACT_NAMES`), so a forged
  `<newticket>` block is dropped from both boxes by the same code.
- **502** `{"error": "…"}` — no model to ask or an unreadable answer, e.g.
  `claude is not installed`, `codex did not answer within 30s`, `no installed CLI
  (aider) has a headless mode MindFlock can ask for a session plan`, `The agent
  couldn't work out a folder and a name from that` (an answer that could not be read), `the CLI didn't pick
  one of the folders — name the project you mean`, `the CLI picked folder 7, and
  there is no such folder in the list`, `the CLI echoed the example instead of
  reading what you typed`.

### Lifecycle

| Method | Path | Effect |
|---|---|---|
| DELETE | `/api/instances/{title}` | Kill session, remove worktree + branch → `{ok, title, wiped: true, children}`. **409** `{error: "folder in use", sessions: [titles]}` — and nothing changes — while another live session (a copy from Duplicate session) works in the same folder (real paths compared). **409** `{error: "shell busy", programs: [names], detached: [names]}` — nothing changes — while its Shell tab runs programs the person started (jobs: a process group other than the shell's own that is the terminal's foreground group or holds the terminal; a prompt helper the shell starts by itself — gitstatusd, async workers, an rc-file agent — never counts, and `programs` names each job by its first process): they are the person's, ended only with `?end_shell=1` (`/cleanup`: body `{end_shell: true}`; the dialog's **End them and delete**); a job detached on purpose (`nohup`, `setsid`) is never signalled and only listed. **409** `{error: "in use", others: [names], here: [names], programs: [], detached: []}` — nothing changes — while processes of yours that are not the session's work inside its folder (one `lsof -a -d cwd` / `/proc` look, at most 1 s; when it can't run nothing is said): never signalled, they keep running and the folder moves under them only with `?anyway=1` (`/cleanup`: `{anyway: true}`; the card's **Delete anyway**); on a "shell busy" answer they are in `others` too (the key is there only when there are some), and End them and delete goes on over them (judge 17, Z2). The bulk `POST /api/instances/end` leaves such a session out, in `failed` ("its Shell tab still runs …", "also in use by programs MindFlock didn't start: …"; body `anyway: true` goes on over the latter; one look for all the folders). Close and Move never signal the Shell tab: one still running programs stays open (judge 14). Recorded in Recently closed like `/close` (listed with its folder gone). `children`: its child sessions, which keep running under *its* parent (or as roots). Like `/close` and `/cleanup`, it answers as soon as the end is **committed** (see "Ending a session" below) |
| GET | `/api/favorites` | The sidebar's **★ Favorites** (`core/favorites.py`): every starred session, first starred first → `[{title, at, state: open\|closed\|gone, entry_id, branch, folder, closed_at, wiped}]`. A closed one reopens with `POST /api/recently-closed/{entry_id}/reopen` |
| POST | `/api/favorites` | Star or unstar a session: `{title, on: bool}` (default true) → `{title, favorite}`. Starring needs a session that is open or in Recently closed (**404** otherwise); unstarring takes any title. **400** without a title. Rows carry `favorite: bool` |
| POST | `/api/instances/{title}/unquiet` | **Open as session** on a quiet session (an agent check of a to-do or a follow-up; the row's `quiet`, see [GET /api/instances](#get-apiinstances)): the mark goes, so the session gets its pane and rail row, and it no longer closes itself once its check is over. Emits `session.quiet_changed` (`data: {quiet: false}`) when it was quiet → `{ok: true, title, was_quiet}` (a session that was not quiet is fine: nothing changes). **404** unknown |
| POST | `/api/instances/{title}/keep-open` | The ⋯ menu's **Keep open** ([mcp.md](mcp.md#finished-workers-close-themselves)): `{keep: bool}` (default true) — the auto-close sweep leaves this finished worker open → `{title, keep_open}`. **404** unknown |
| POST | `/api/auto-close/undo` | The "Closed N finished workers" toast's Undo: `{ids: [...]}` (the `system.subsessions_closed` event's `entries[].id`, Recently closed entry ids) — reopens each and marks it Keep open → `{reopened: [titles], failed: {id: error}}`. **400** without ids |
| POST | `/api/instances/{title}/close` | End tmux, **keep** worktree; recorded in recently-closed → `{ok, title, wiped: false, children}`. Never refused for a shared folder (keeping it endangers nobody). A session that waits for a slot in the launch gate is taken out of the queue (a queued create loses its row too) → `{ok, title, wiped: false, children: [], waiting: true}`; its Undo is `POST /api/launch-gate/{title}/put-back`. `POST /api/instances/end` (Close) does the same per title, marking it `waiting: true` in `ended` |
| POST | `/api/instances/end` | End many sessions at once: body `{titles: [...], wipe: false, scrub: false}` (at most 200; `wipe` alone is the DELETE door, `wipe` + `scrub` is `/cleanup`, neither is `/close`). One Recently closed write and one save for all of them; each title is judged as its own route would judge it → `{ok, ended: [{title, wiped, children}], in_use: {title: [holders]}, failed: {title: reason}}`. Always 200 for a well-formed body; 400 otherwise. Sessions on other devices (`device::title`) are not taken here |
| POST | `/api/instances/{title}/cleanup` | Kill + move the workspace folder whole to the holding folder (Left over; Move to Trash there sends it to your Trash) (+ close its Cursor window) → `{ok, title, wiped: true, children}`; the same **409** `folder in use` as DELETE; recorded in Recently closed |
| POST | `/api/teardowns/{id}/retry` | Try again to finish cleaning up a closed or deleted session whose teardown failed (`session.teardown_failed`; listed by `GET /api/leftovers` as `teardowns`) → **202** `{ok}`; the outcome is silence or another `session.teardown_failed`. **404** when there is no such record |
| POST | `/api/teardowns/{id}/dismiss` | Stop listing a failed teardown without finishing it → `{ok}`; **404** for no such record |
| POST | `/api/left-running/{pid}/end` | The person's **End it** on a `left_running` row of `GET /api/leftovers`. Body `{start}`: the row's start time. SIGTERM, then SIGKILL after the grace, only while that pid still has that start time and is still listed, never a MindFlock server or what one started (`core.session_reap.end_left`) → `{ok}`; **409** `{ok: false, error}` when it can't; **400** without `start` |
| POST | `/api/kept-work/{entry_id}/save` | Save a closed session's unfinished work to its own branch (one commit of everything, gitignored files stay out, never pushed; listed by `GET /api/leftovers` as `kept_work`) → `{ok, commit}`; **409** `{ok: false, error}` when it is in use, gone, or git refuses |
| POST | `/api/kept-work/{entry_id}/put-away` | The person's door for a closed folder the tidy kept (listed by `GET /api/leftovers` as `kept_work`, with `why` and `bytes`): the folder moves whole, every byte as it is, into the holding folder (one rename, `core/holding.py`); Reopen or Put back brings it back as it was (`core.kept_work.put_away`). Pressed while the session's Close is still stopping its agent (`core.session_teardown` pending), it waits up to 60 s for that to finish (and a few seconds more for the processes it stopped to exit), then decides on the processes running now, never a cached reading: a program the person left running in the folder still keeps it (`A program is still running in it: …`), and a Close not finished by then answers `Its session is still closing …` → `{ok, folder, bytes}`; **409** `{ok: false, error}` when it stays |
| POST | `/api/kept-work/{entry_id}/discard` | Throw that work away, only with `{"confirm": true}`, after saving it as a patch under `kept-work/` → `{ok, saved}`; **409** `{ok: false, error}`, and then nothing was thrown away. A `copy:<name>` id (a `kept_work` row with `copy: true`: ignored files a Reopen couldn't put back, under `kept-work/tidied/`) deletes that copy, under the tidy's lock and only while no tidied folder still takes it back; a `copy:left:<name>` id is what a removal stopped half way left, under `kept-work/left-behind/` |
| POST | `/api/instances/{title}/copy` → 202 | New in-place session sharing the same worktree (inherits the source's agent **and** auth profile), titled the family name plus the lowest free `-N` (`bot` → `bot-2`; with `bot` and `bot-3` open, either → `bot-2`). A person's start: while memory is low **409** `{memory_confirm: true, …}` (as `POST /api/instances`) until resent with body `{start_anyway: true}` |
| POST | `/api/instances/{title}/branch` → 202 | **Branch session**: a new session `<title>-branch` (numbered `-branch-2`… past taken titles *and* taken branches) in its own worktree on a new branch `<branch_prefix><new title>` cut from the source's current `HEAD`, with a copy of the source's uncommitted changes (tracked edits, deletions, untracked non-ignored files) laid over it before its agent starts — unstaged; the source is untouched. Same agent CLI, the source's own `launch_args`, `profile_id` and `profile_model`; no parent; a fresh conversation. Created through the same path as `POST /api/instances` (`base_ref` = the source's HEAD sha, `base_branch` = its branch, so diffs and PRs compare against it). → the new row plus `branched_from`, `base_branch` (`""` when the source is detached) and `carried` (whether there were uncommitted changes). **409** `{error}`: a remote `device::title` row or a request relayed from another device; a shared-folder session (`peer_share: true`); a session still starting; a folder outside git (`"Branch needs a git repository — <folder> isn't one"`) or with no commit; a clone-strategy workspace; changes git couldn't snapshot. **404** unknown session. `session.created` carries `branched_from` |
| POST | `/api/instances/{title}/profile` | Hot-swap the session's auth profile. Body `{profile_id}` (`""` = inherit the global default, `"default"` = the CLI's own login) plus optional `profile_model` — **sending the key at all is what matters**: present sets this session's model override, absent keeps the current pin on a model-only no-op and *clears* it when the identity changes (a pin belongs to the catalog of the account it was picked from). Persists the pin and restarts the agent under the new identity; the worktree, shell pane and diff survive, and so does *that account's* conversation in this window — a thread belongs to the account that created it, so the marker is re-pointed at the incoming identity's own thread before the relaunch. → `{ok, profile_id, note, resumed}`, where `note` warns when the session's CLI has no route for the profile and `resumed` says whether the new identity had a conversation here to go back to (false = it starts fresh). Re-picking the identity and model already in force is a no-op that answers `{ok, unchanged: true}` **without** restarting the agent. Optional `keep_thread: true` keeps the window's current conversation instead of the incoming identity's own (the switch at a usage limit: the next account can read it, [accounts.md](accounts.md) "Switching at a limit"); `fresh_thread: true` starts a new conversation and restarts the agent even when the identity is unchanged. 400 on an unknown id, a malformed model or both flags (nothing is mutated); 500 if the agent was killed and did not come back |
| POST | `/api/limit-switch/{batch}/{op}` | The Ask-me answer for sessions at an account's usage limit (`core.limit_switch`): `op` `yes` (they continue on the account the card named) or `no` (they wait for the reset). Body `{titles?}`: only those sessions of the batch (the ones the card showed); without it every open one. → `{ok, titles}`. **404** `{code: "gone"}` when the batch has no open session by those names (answered elsewhere, or the limit is over); **400** for another op or a `titles` that is not a list of names; 403 for a guest link. The `account_switch` decision card posts here |
| POST | `/api/instances/{title}/parent` | Re-parent a session. Body `{"parent": "<title>"}` puts it under that live session; `{"parent": ""}` (or `null`) detaches it to a root. → **200** with the updated row. **404** for an unknown session. **400** for an unknown parent (`unknown parent session: X`), the session itself (`a session cannot be its own parent`), a parent that is the session's own descendant (`… that would make a cycle`), or a non-string `parent`. **409** when adopting would break a spawn limit: the new parent's live children (this one included) over `MINDFLOCK_MAX_CHILDREN`, or any session of the adopted subtree deeper than `MINDFLOCK_MAX_SPAWN_DEPTH` (the error names the knob). Detaching, and re-sending the current parent, are never limited. `spawned` is never touched. Persists |
| POST | `/api/instances/{title}/pause` | Pause: stop the agent (its tmux session and PTY are killed) and keep the worktree and branch **exactly as they are** — no commit, no removal; `status` becomes `paused`. 400 when the engine refuses (not started, already paused) |
| POST | `/api/instances/{title}/resume` | Resume a paused session: relaunch the agent in the same worktree. A session paused under the old scheme (worktree removed, branch kept) is rebuilt first. While memory is low **409** `{memory_confirm: true, …}` until resent with `{start_anyway: true}` |
| POST | `/api/instances/{title}/move` | Move the session's workspace to a new folder, live: `{"dest": "<absolute folder>", "force": false}` → **202** `{title, from, to}`, then the move runs in the background (`core/move_session.py` → the engine's `MoveWorkspace`): the agent is stopped like Pause does, the folder moves (`git worktree move` + `repair` for a linked worktree, a plain move + `git worktree repair` for a main clone or a non-git folder), the provider carries its per-folder state, and the agent is relaunched there with its resume command (a paused session stays paused). Emits `session.moved {title, from, to}` or `session.move_failed {title, error, path}` (`path` = where the workspace is now). Refusals carry `{error, code}`: **404** `unknown_session`; **400** `bad_dest` (relative, inside the current workspace, parent folder missing, in the peer-link folder); **409** `exists` (something is at `dest`), `working` (agent mid-turn) and `in_flight` (its flight is running/waiting on you, or its fast-track is running) — those two yield to `"force": true` —, `moving` (a move of it already runs), `remote` (another device's row), `peer_share`, `not_ready` (no workspace on disk); **400** `bad_source` when the workspace is a sub-folder of a repo (moving it would carry tracked files out of their repo) |
| POST | `/api/instances/{title}/send-to-device` | Send the session to another of your devices — see [Send a session to another device](#send-a-session-to-another-device) |
| POST | `/api/instances/{title}/send-files` | Send files or folders from the session's worktree to another of your devices' inbox — see [Send files to another device](#send-files-to-another-device) |
| GET | `/api/long-commands` | Every **long command** now: a command an agent started that has run past `general.long_command_minutes` (default 10) and is still using CPU or disk (`core.long_commands`). → `{threshold_s, commands: [{key, pid, start, title, how, command, started, elapsed_s, cpu_pct, io_mb_s, blocked, procs}]}`. `key` is `pid:start` (one process, never a reused pid); `how` is how it was tied to its session: `"scope"` (its systemd scope `mindflock-<tmux name>-<ms>.scope`, which a process keeps when its parent dies), `"pane"` (under the session's agent CLI in the pane) or `"env"` (its own environment: `TMUX_PANE`, `MINDFLOCK_SESSION_TITLE`, `MINDFLOCK_PORT_BASE` — `TMUX_PANE` only when its `$TMUX` names this server's tmux socket, none of them for a process of another tmux server or one older than the session); `cpu_pct` is percent of one core over the last ~30 s (can pass 100); `blocked` means it was waiting on disk or a network drive (state D) on two looks running. Never listed: the agent CLI, its MCP servers, anything listening on a TCP port, known servers and watchers (`--watch`, `vite`, `next dev`, `npm run dev`, `uvicorn`, `tail -f`, …), a command declared long (`MINDFLOCK_EXPECT=`, `expect_background_job`), anything in the server's own process tree, and commands you chose to leave. The session's row carries its own as `long_commands`, and `GET /api/system/memory` carries all of them |
| POST | `/api/instances/{title}/long-commands/{pid}/stop` | **Stop it** — the long-command card's and the row chip's button. The pid must be one of this session's long commands from the last look, and is checked again first: the same process (start time), this user's, still this session's, not its agent or an MCP server, not MindFlock's own. Then SIGTERM goes to it and each of its descendants (each checked the same way; another user's process is skipped), and after 5 s SIGKILL to whichever of THOSE processes (same pid and start time) is still there. Nothing outside the command's tree is signalled. Body `{tell_agent?: true}`: by default the agent also gets a MindFlock note in its mailbox naming the command, how long it ran and at what CPU, and suggesting a narrower retry. → `{title, pid, stopped: true, signalled: [pid], killed: [pid], told}`. **404** unknown title; **409** not (or no longer) one of this session's long commands, with the reason |
| POST | `/api/instances/{title}/long-commands/{pid}/leave` | **Leave it**: let the command run and stop mentioning it (kept in `~/.mindflock/long_commands.json` by `pid:start`, dropped once the process ends). → `{title, pid, left: true}`. **409** not one of this session's long commands now |
| GET | `/api/fair-share` | The **fair-share scheduler** (`core.fair_share`; [scheduling.md](scheduling.md)) → `{on, mode: "cgroup"\|"renice"\|"unavailable"\|"off", active, memory_active, level, units, slowed, pinned: [title], sessions: [{title, scope, started, weight, cores, heavy, slowed, why, full_speed, memory_cap_mb}], at}`. `active`: the CPU reads busy or overloaded (or did within the last minute), so heavy sessions are slowed; `weight` is the scope's CPUWeight (100 = default, 50 the first heavy one, 20 later heavy ones, 200 a session in its first 5 min); `why` is the tooltip's words. A session row carries its own as `fair_share: {slowed, weight, memory_cap_mb, why, since, pinned, full_speed}` (null when there is nothing to show) |
| POST | `/api/instances/{title}/fair-share/full-speed` | **Give it full speed**: the session's current agent scope back to the default CPU weight (and any soft memory cap lifted), left alone until that agent restarts. → `{title, full_speed: true}`. **404** unknown title; **409** no running agent scope of this session is known |
| POST | `/api/instances/{title}/fair-share/pin` | Body `{pinned: bool}` (default true) — **Never slow this session down** (kept in `~/.mindflock/fair_share.json`). → `{title, pinned}` |
| GET | `/api/scheduler/headroom` | This machine's room for more work, what device placement reads → `{cpu: {level, cores, free_cores, psi_some_avg60}, memory: {level, free_mb, reserve_mb, available_mb}, room_for, room_words, session_mb, heavy: [{title, cpu_pct, rss_mb, background, turn_idle, cores, weight, since}], offload: [same + why], scheduler: {on, mode, active, memory_active}, at}`. Cached 5 s; whatever cannot be read is null or `"unknown"` |
| GET | `/api/scheduler/decisions?limit=100` | The scheduler's decision log, shared with device placement (`<config dir>/logs/scheduler.jsonl`, rotated at 2 MB), oldest first → `{decisions: [{at, source: "fair_share"\|"placement", action, title, reason, …}]}`. Actions: `demote`, `boost`, `restore`, `full_speed`, `pin`, `unpin`, `memory_cap`, `memory_lift`, `placed_ask`, `offload_offer` (and placement's own). **400** when `limit` is not a number |
| GET | `/api/self/memory` | **MindFlock's own memory** (`core.self_watch`; [scheduling.md](scheduling.md#mindflock-watches-its-own-memory)): every process MindFlock started, measured each minute (measured now when the last reading is over two minutes old: a read never restarts, caps or asks) → `{on, total_mb, distress, own_mb, agents_mb, components: [{id, kind, name, label, pid, pids, count, children, mb, rss_mb, swap_mb, pss_mb, cpu_pct, age_s, budget_mb, state: "ok"\|"over"\|"growing"\|"holding", why, growth_mb, restartable, throttled, cpu_quiet, churning, own, ceiling_mb?, scope?, scope_mb?}], asks: [{key, id, kind, label, mb, budget_mb, reason, actions, cause, since, settled_mb?, allow_mb?}], events: [{at, id, action, auto, mb, detail}], notes: [str], stopped: str, at, tick_ms}`, biggest first. `stopped` says why the watch only measures (an unreadable `settings.json` or record, a tick or this read that failed — a failed read answers 200 with the last reading), "" when it acts; `notes` holds a restart that keeps failing ("Couldn't restart aws: …"). `mb` is what it holds of its own and is what budgets judge: on Linux `RssAnon + RssShmem + VmSwap` over its tree (files it maps don't count), elsewhere psutil's unique set size near its budget; `own` is true when it is that figure, false where only RSS (PSS near its budget) + swap could be read. For a scoped shared server it is never less than its scope's anonymous memory + swap. `churning`: a process in its tree started or ended in the last few minutes, so it is not quiet. `kind` is `server`, `bridge`, `shared` (one per shared MCP server, `id` `shared:<name>`, with `busy`, `in_flight`, `abandoned`, `started_at`, `calls: [{state: "running"\|"abandoned", method, tool, client, title, age_s}]`, `sessions`), `session_mcp`, `pipeline`, `voice`, `tmux`, `terminal` or `other`. Each ask is also an outbox `waiting` row of kind `helper_memory` (`title` `""`, `helper: {id, kind, label, mb, budget_mb, cause, settled_mb, allow_mb}`, actions `restart_helper` / `restart_server` / `leave_helper` / `allow_helper` / `keep_helper` / `budget_helper`). The owner's only: not on a guest link's allow-list nor the device forwarder's |
| POST | `/api/self/restart/{component}` | **Restart it**: a shared server (`shared:<name>`) is stopped through the bridge, even with a call running (you chose it); the next call starts it again → `{ok, restarted: [pid], event}`. **404** unknown, **409** not restartable here (MindFlock itself is `POST /api/server/restart`), **502** the bridge did not do it. Like every `/api/self` POST: **403** when another MindFlock relays it (`auth.may_configure`) |
| POST | `/api/self/leave/{component}` | **Leave it alone**: no restart and no needs-you item about it until it grows by half again (a shared server's choice is kept for the machine, in `~/.mindflock/self_watch.json`) → `{ok: true}`; **404** unknown |
| POST | `/api/self/allow/{component}` | **Allow it**, for a shared server that settles above its allowance: its own budget becomes the settled size plus a quarter (64 MB steps), never less than its kind's default → `{ok, budget_mb}`; **404** not a running shared server; **409** no item about it is waiting |
| POST | `/api/self/keep/{component}` | **Keep restarting it**: automatic restarts go on, with the doubling wait, and it is not asked about again → `{ok, budget_mb}` |
| POST | `/api/self/budget/{component}` | Body `{mb: int}`, **Change the allowance**: that shared server's own budget → `{ok, budget_mb}`; **400** not a number (NaN and Infinity included) or outside 64 MB … 1 TB |
| POST | `/api/instances/{title}/background/{pid}/stop` | Stop one **background job** the agent left running past its turn — the rail's **job stuck ✕** chip. Only a pid that is a *current* job root of this session (see `background` on the row and [providers.md](providers.md#background-jobs)) is signalled: SIGTERM to the job's process group, SIGKILL after 2 s. Claude Code then reports the job as ended, which may start a short turn. → `{title, pid, stopped: true}`. **404** unknown title; **409** `no such background job in this session` |
| POST | `/api/instances/{title}/jobs/{job_id}/expect` | Say how long one **background job** should take, so it is not called stuck while inside that window — the chip menu's **Expected to take…**. Body `{duration, by?}`: `duration` is `"90s"`, `"20m"`, `"6h"`, `"2d"`, `"1h30m"` or a number of seconds, 1 minute to 14 days; `by` is `"you"` (default) or `"agent"` (the MCP tool `expect_background_job`). `job_id` is the row's `background[].id` (the id Claude Code printed when it backgrounded the command). Stored in `~/.mindflock/job_expectations.json` (under `$MINDFLOCK_HOME` when set), pruned a day after the job is gone. Precedence: a person's expectation, then the agent's, then a `MINDFLOCK_EXPECT=<duration>` prefix in the command itself; an agent's write over a person's changes nothing and answers `ok: false` with theirs. The job's stuck threshold becomes `max(15 min, 2 × longest_gap_s, 1.5 × expect_s)`, and when it first passes `expect_s` the server emits `session.job_past_expected` once. → `{ok, title, job_id, expect_s, expected_by, eta, state, reason}`. **400** bad duration or `by`; **404** unknown title, or a job id that is not a current job of this session |
| DELETE | `/api/instances/{title}/jobs/{job_id}/expect` | Clear that expectation (a person's or the agent's; a command's own `MINDFLOCK_EXPECT=` still applies) → the same shape, `ok: false` when none was set. **404** unknown title or job |
| POST | `/api/instances/{title}/sleep` | Put the agent to sleep now ([session-engine.md](session-engine.md#sleeping-agents)): its CLI and MCP servers stop to free memory; the session, worktree and conversation stay. Every safety rule of the sleep sweep holds — idle with its turn ended, no dialog, no background job, nothing queued or waiting, not in a team run / fast-track chain / busy family, a CLI that can resume, its own workspace, no terminal attached — but not the timing ones. → `{title, sleeping: {since, reason: "manual", freed_mb}}`. **404** unknown; **409** `{error, veto}` (`veto` names the rule, e.g. `not idle`, `open in a terminal`, `prompts queued`) |
| POST | `/api/instances/{title}/move-to-repo` | Give the session a fresh worktree in another repo (a General session, a plain folder, a wrong guess): `{"repo_path": "<absolute repo>", "force": false}` → **202** `{title, from, to}`, then in the background the engine's `MoveToRepo` stops the agent and cuts `<branch_prefix><title>` in that repo. An agent whose provider carries its conversation (Claude Code, Codex) **resumes the same conversation** there. Any other agent starts fresh with a hand-off (its transcript summary, or its task and last screen lines) as the first prompt. Emits `session.moved {title, from, to, repo, branch, carried}` or `session.move_failed`. A General folder is left for the cleanup sweep; an old worktree source is removed with its branch. Refusals carry `{error, code}`: **404** `unknown_session`; **400** `bad_dest` (empty, relative, missing, not a git repo, no commits, the same repo) and `bad_source` (provisioned, or a worktree with uncommitted or unshipped work); **409** `working` / `in_flight` (yield to `force`), `moving`, `remote`, `peer_share`, `not_ready` |
| POST | `/api/instances/{title}/rename` | Rename the session: `{to}` → `{title, from}`. The new name IS the title — `ENGINE.instances` and state.json (the old title tombstoned), the tmux sessions (agent + `_sh`, `tmux rename-session`, so a running agent keeps running), the files named after the tmux name (activity/thread/voice markers, the exit marker, the MCP run file) and every title-keyed store in `core.rename_stores` (queue, mailbox, sleep, autopilot, flights, worker order, fences, guest links, …) move at once, under the registration lock. The worktree folder and branch keep their names. A request still naming the old title (`/api/instances/<old>/…`, a running agent's MCP and hooks) is routed to the renamed session while the old title is not live; rows list those names as `renamed_from`. The same name → `{title, from, unchanged: true}`. **400** a name a title cannot be (empty, padded, `/` `\` `::`, control characters, > 120 chars); **404** unknown; **409** `{error, session}` another session on this computer has that title, tmux name or shown name (a session of that name on another computer is no clash) — or `{error}` for a shared-folder (peer) row. `/api/instances/<device>::<title>/rename` goes to that computer over the link, which renames its session there; its rows are read again before the answer, so the next listing here has the new name. Each rename logs how long each step took (`renamed session a -> b (ms: wait …, tmux …, stores …, save …)`); the agent's and shell's tmux renames run side by side. Emits `session.renamed`. CLI: `mindflock rename OLD NEW` |
| POST | `/api/instances/{title}/wake` | Wake a sleeping agent — the rail's **Wake**: relaunch it, resuming its conversation, and open the prompt queue's boot grace (nothing is typed before its prompt is drawn). Opening its terminal or sending it anything does the same. → `{title, woke}` (`false` = it wasn't asleep, nothing done). **404** unknown; **409** with the relaunch's reason (`workspace no longer exists`, …). Waking a sleeper while memory is low is **409** `{memory_confirm: true, …}` until resent with `{start_anyway: true}` |
| POST | `/api/instances/{title}/revive` | Restart an **offline** agent — the rail chip's **Restart** action (the web UI's one session state, [web-ui.md](web-ui.md#one-session-state)). Runs the same lazy revive a terminal attach or `/send` does: a live agent tmux is reused, a dead one is relaunched (resuming the conversation after a crash, fresh after a clean quit). An agent that died mid-turn is also queued a *continue where you left off* at the front of its prompt queue ([session-engine.md](session-engine.md#after-a-restart-asleep-or-held-offline-background-revive-and-nothing-dropped-silently)). Never queued; while memory is low (now or once the agents still starting have grown) it is **409** `{memory_confirm: true, level, message, …}` until resent with body `{start_anyway: true}`, and a session waiting in the launch gate's queue leaves it (this is its start). It is also the **Start** of a session held offline (`held_offline`): the hold is released, then the agent launched; a launch that fails keeps it held. → `{title, revived: true, continued: bool, memory_warning}` (`memory_warning`: the one-line reason when memory is low, else `""`). **404** unknown; **409** `session is paused — resume it instead`, or the revive's own reason (`workspace no longer exists`, a shared folder the agent may not launch in, or `<Agent> isn't installed on this computer. Install it in Settings → Agents, then press Start.` when its last launch exited 127/126 and its CLI is still not on PATH — nothing is launched and a hold stays; *Start all* skips such a session as `agent not installed`) |
| POST | `/api/instances/{title}/revive-send` | Bring a session back and hand it words — the Decisions view's Steer on a session that isn't up ([web-ui.md](web-ui.md#the-deck-one-card-at-a-time) "Steer never dead-ends"). Body `{text?, start_anyway?}`. A paused session is resumed (`/resume`), a sleeping one woken (`/wake`), an offline or held one restarted (`/revive`), and a closed one reopened from Recently closed (its newest entry with this title); a running one is left as it is. Then `text`, when given, is put on the session's prompt queue and the queue turned on, so the drain types it once the agent is ready. → `{title, how: up\|resumed\|woke\|restarted\|reopened, queued}` (`title` is the reopened session's, which can differ). A start the server refuses comes back as that route's answer (the memory gate's **409** `{memory_confirm: true, …}` until resent with `start_anyway: true`) and queues nothing. **404** `{code: "gone"}` when there is no way back: not a session, nothing in Recently closed, or its folder was wiped |

`DELETE`, `/close`, `/cleanup` and `/api/workspaces/delete` end a session
through one function, `core/session_end.py`'s `end_session(engine, title,
wipe=…)`: it stops the agent, keeps (`wipe=False`) or removes (`wipe=True`,
after the folder-in-use check) the worktree and branch, **always** records
the session in Recently closed, hands its children to its own parent (or
makes them roots) and reports them as `children`, then runs the teardown
below.

Every way a session leaves the registry runs one teardown,
`_on_session_removed`. That covers the four routes above, a failed
background start, and another MindFlock process deleting it. The teardown
does three things:

- it clears `parent` on any child still pointing at the session, so they
  become roots (the routes have already moved theirs up one step);
- it drops the session's mailbox, so a reused title starts with an empty
  inbox;
- it deletes its MindFlock-MCP run file (`~/.mindflock/run/mcp-<tmux
  name>.json`).

Reopening a closed session restores its `parent` only when that parent is
still live.

### Diff

| Method | Path | Returns |
|---|---|---|
| GET | `/api/instances/{title}/diff-stamp` | `{stamp}` — a fingerprint of what the session's diff depends on (HEAD, the fork point, the changed paths with their mtime and size; two quick git reads, no diff), `null` when it can't be told. An open Diff tab asks about once a second and loads the diff again when it moves; nothing asks while no Diff tab is on screen |
| GET | `/api/instances/{title}/diff/facts` | `{files: [{path, status, added, removed, also_changed_by: [title], also_more, imported_by}], imports_partial, at}` — a changed file's facts for the Diff tab (`core/file_facts.py`): `also_changed_by` = other started sessions on the same repo whose own change (uncommitted, or committed and not merged) touches the same path, at most 8 names in name order with `also_more` counting the rest; `imported_by` = how many files of this worktree import it, off the import index the Code tree keeps (`imports_partial` while a big repo's first read is still incomplete). Built on request from current data (the Diff tab asks when it opens and when any session of the repo moves its diff stats); nothing runs at session start. A guest link sees only the names of sessions it reaches |
| GET | `/api/instances/{title}/diff?base=fork\|head` | `{added, removed, content, base, error}` — `base=fork` (default) diffs vs the session's fork point, `base=head` vs the current HEAD |
| GET | `/api/instances/{title}/file-diff?path=<rel>&base=fork\|head` | Whole-file unified diff `{content, error}` |

### Workspace files (the file view)

One file of a session's worktree, read, searched and changed a little by
hand (`backend/web/core/workspace_files.py`, routes in
`backend/web/routes/workspace_files.py`; the UI is
[the file view](web-ui.md#the-file-view)). Every path is relative to the
worktree and checked before anything is read or written: an absolute path,
`..`, a NUL, `.git` and a path whose real place (after links) is outside the
worktree or inside its `.git` are refused with **400**. A link that stays
inside the worktree is read; an edit never writes through a link.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/instances/{title}/file?path=<rel>` | `{path, text, lines, sha, size, lang, eol, binary, too_big}`; `text` is `null` for a binary file (a NUL in its first 8 KiB) or one over 8 MiB. `sha` is the SHA-1 of the bytes, the edit's guard. `lang` names the colours the view uses (`python`, `js`, `go`, …, `""` for plain) |
| GET | `/api/instances/{title}/files` | `{files: [rel], truncated}`: tracked and untracked files git does not ignore, at most 20,000 |
| GET | `/api/instances/{title}/search?q=&regex=0\|1&case=0\|1` | `{hits: [{path, line, col, text}], files: [rel], truncated, error}`: `git grep` over the same files (binary skipped), at most 400 hits, each line cut to 240 characters; `files` are up to 50 files whose name contains `q`. Case is ignored unless `case=1`; `regex=1` takes a Perl-style pattern (a bad one answers `error`). At least 2 characters |
| POST | `/api/instances/{title}/file/edit` | Body `{path, start, end, text, sha}`: replaces lines `start`…`end` (1-based, inclusive; `end = start - 1` inserts) with `text`, at most 200 lines in a file under 2 MiB, keeping its line endings and its last newline (or lack of one). Written to a temporary file beside it and moved into place, the file's mode kept → `{done, path, sha, start, end, lines, told: "next prompt"}`. **409** `{error, stale: true}` when the file changed since `sha` (nothing written). The edit is noted for the agent: the next prompt MindFlock types to it (send box, queue, Send now, or Enter in its terminal while it is idle) starts with one line, *[MindFlock: since your last turn the person edited by hand src/app.py line 7. Keep their change; don't overwrite it.]* (`core/hand_edits.py`, stored in `~/.mindflock/hand_edits.json`); a slash command never carries it, and a failed send keeps it for the next. A guest link and a peer cannot edit |

### Review notes

The Diff tab's notes on lines, ranges and whole files of a session's diff
(`backend/web/core/review_notes.py`, routes in
`backend/web/routes/review_notes.py`; the UI is in
[web-ui.md](web-ui.md#review-notes-on-the-diff), the agent's pull tool
`list_review_notes` in [mcp.md](mcp.md#review-notes-the-persons-notes-on-your-diff)).
Stored per session in `~/.mindflock/review_notes.json` (atomic writes).
A note is `{id, file, side, start, end, quote, text, image, base, created,
updated, sent, sent_via}`: `side` is `new` (the file as the session has it),
`old` (a removed line, numbered as in the base) or `""` (the whole file, no
lines); `quote` the code on those lines when the note was left; `base` the
diff it was left on (`fork` = All changes, `head` = Uncommitted); `sent` an
epoch or null, `sent_via` `send` or `pulled`.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/review-notes/counts` | `{counts: {title: unsent}}` — every live session that has unsent notes (the Diff tab's badge) |
| GET | `/api/instances/{title}/review-notes?unsent=0\|1&text=0\|1` | `{notes: [Note + status], unsent}`; `status` is `current` (the quoted code is still on those lines), `outdated` (it is not, or the file is gone; the note keeps its lines and quote, it is never moved) or `unknown` (no worktree, or the file is too big to check). The new side is read from the worktree, the old side with `git show <base>:<file>`. `text=1` adds `text` (the ONE prompt the unsent notes go out as), `ids` (the notes it carries) and `left` (the unsent notes that did not fit) |
| POST | `/api/instances/{title}/review-notes` | Body `{file, side, start, end?, quote, text, image?, base?}` → `{note}`. 400 with the reason: no file or text, a comment over 4000 characters, a range over 200 lines, 200 notes on the session already |
| PATCH | `/api/instances/{title}/review-notes/{id}` | Body `{text?, image?}` → `{note}`; a changed note reads as unsent again. 404 when it is gone |
| DELETE | `/api/instances/{title}/review-notes/{id}` | `{ok: true}`; 404 when it is gone |
| POST | `/api/instances/{title}/review-notes/send` | Body `{ids?}`: every unsent note, or exactly `ids` (a re-send of sent notes too), as ONE prompt typed to the agent the way the Code Map's notices are (`_deliver_to_agent` with `boot=False`): typed when the agent is idle, put on its prompt queue while it works or waits on a dialog (so it arrives between turns), woken and queued when it sleeps. Never relaunches a stopped agent. → `{told: "sent"\|"queued", sent, left}`, the notes carried stamped sent; **409** `{error}` when the agent can't take it (not running, paused, over budget), nothing stamped. One prompt carries at most 50 notes and about 24,000 characters; `left` stay unsent for the next press |
| POST | `/api/instances/{title}/review-notes/take` | Body `{ids}` → `{taken: [ids]}`: the agent pulled them (MCP `list_review_notes` with `take`); stamped sent with `sent_via: "pulled"`. Only unsent notes are taken |

The prompt's format is fixed: see [mcp.md](mcp.md#list_review_notes).


### Ending a session

`DELETE /api/instances/{title}`, `/close`, `/cleanup` and the bulk `POST
/api/instances/end` answer when the end is **committed**, in a few
milliseconds: the folder-in-use check has passed, the session is in Recently
closed, its children have moved up, it is out of `GET /api/instances` and
out of `state.json`, and `session.deleted` has been emitted. Stopping its
tmux sessions, reaping the processes the hangup left, removing the worktree
and branch (Delete) and dropping its per-session stores follow in the
background, two sessions at a time (`core.session_teardown`). Each step is
tried three times; a step that still fails emits `session.teardown_failed`
and is listed by `GET /api/leftovers` as `teardowns`. Every pending teardown
is in `~/.mindflock/teardowns.json` and is finished at the next start if the
server stops first.

Until a teardown is done its title is not free: a create or a rename to it,
and a reopen of it, wait for the teardown (up to 30 s, then **409** `{closing:
true}`); an automatic title steps past it (`name-2`).

### Left over sessions

The To-do window's **Left over** view ([web-ui.md](web-ui.md#tidy-up-left-over-sessions))
and the MCP `kill_session(mode="tidy")` ([mcp.md](mcp.md#kill_session)):
finished sub-sessions the auto-close sweep keeps (`core/leftovers.py`).

| Method | Path | Notes |
|---|---|---|
| GET | `/api/leftovers` | Every leftover, oldest first per parent → `{items: [{title, parent, parent_gone, kind, action, safe, reason, branch, repo, folder, since, age_s, asleep, report: {status, summary} \| null, commits, jobs: [{id, command, state, reason, age_s}], intake, held_by}], count, safe}`. `kind`: `finished` \| `ticket_done` \| `unmerged` \| `pushed_orphan` \| `dirty` \| `job`; `action`: `close` (nothing to lose) \| `close_keep_branch` (unmerged commits: the branch stays) \| `open` (never closed from here). Cached ~20 s; `?fresh=true` scans now Also `teardowns: [{id, title, folder, wipe, step, error, at}]` — closed or deleted sessions whose cleanup failed (see "Ending a session"), never cached. `left_running: [{title, pid, start, command, cwd, why, serves, folder, at}]` — what a closed session left running that MindFlock did not end, still running now: a close ends only what is still in its agent's pane's process tree, never a job the agent detached from the pane (found by the pane's mark in its environment: listed with `why` "it was detached from the session to keep running"), never what the Shell tab started, never an editor, a pager or a multiplexer (`why` "it is an editor (vim), which may hold your unsaved work: yours to close"), and never a program that serves a port or a named socket, or one MindFlock can't tell about (`serves`: `["port 8000"]`). `POST /api/left-running/{pid}/end` is its End it. `pins_kept: [{repo, ref, why}]` — expired branch pins kept because they are the only copy of an agent's commits. `ready: {items: [{id, title, path, branch, bytes, why}], bytes, count, at, judging}` — closed sessions' folders that can lose nothing, each with its size and one line of why, biggest first, and the total (`core/finished_tidy_driver.ready`): judged in the background (`judging`; `items` absent until the first judgement is in), never removed without a press; a kept one's reason goes to its `kept_work` row. `held.items[].reopen`: `{id, title}` of the newest Recently closed row that still names the folder (`null` when none): the Move to Trash question then says Reopen can no longer bring that folder back unless it is put back from the Trash first |
| POST | `/api/leftovers/remove` | The list's **Put away** and **Put away all that are safe**: `{ids: [Recently closed entry ids]}` → `{removed: [{id, title, bytes}], kept: {id: why}, bytes}`. Each folder is judged again now and goes only through the door that loses nothing (`finished_tidy.tidy`: `may_go`, then `removals.away`, which reads again who uses it, then moves the folder whole into the holding folder by one rename, `core/holding.py`); one no longer safe stays, with why. Put back or Reopen brings any back. Owner-only (**403** otherwise); **400** when `ids` isn't a list of strings |
| POST | `/api/leftovers/put-back` | **Put back** in Left over's Put away group: `{ids: [held ids]}` → `{back: [{id, path, shown, note, title, start, reopen}], kept: {id: why}}` (`shown`: the path as every surface spells it, the home folder as `~`; `start`: its session was deleted; `reopen`: `{id, title}` of the newest Recently closed row that names the folder, `null` when there is none. The result's one next step: **Reopen** while such a row is there (its agent resumes; a deleted session's row stays), else, for a deleted session, **Start a session here**, a new in-place session in that folder). Each held folder moves back to its own path by one rename, git is told where it is, and HEAD goes back on its branch when the branch is free and unmoved; a branch deleted meanwhile is made again at the same commit (`note`: "Its branch X was gone, so it is made again at the same commit."); else `note` says why it stays on its commit and names a free branch to make there (`git switch -c X-2`); one whose path is taken stays held, with why (`finished_tidy_driver.put_back`). Owner-only (**403**); **400** when `ids` isn't a list of strings |
| POST | `/api/leftovers/empty` | **Move to Trash** (asked first in the UI): `{ids: [held ids], seen: {id: n}}` or `{all: true, seen}` → `{emptied: [{id, bytes}], kept: {id: why}, bytes}`. `seen` (required, **400** without) lists the rows the dialog showed: only those move, any other id is answered in `kept`. Each held folder goes whole into the operating system's Trash by one rename (macOS Trash, freedesktop Trash, Windows Recycle Bin; `core.os_trash`); MindFlock deletes nothing. No Trash on its volume: it stays and `kept` says why and where it is. git's note of a worktree stays, locked from Put until the record goes (the person's `git gc` never prunes it; the Trash's Put Back gives a working checkout, and the row comes back); every commit it names (HEAD as it is now, `refs/worktree/*`, `refs/bisect/*`, in-progress heads) is pinned under `refs/mindflock/kept/<id>/…` first; its pins `refs/mindflock/held/<id>…` stay, listed under Commits kept; its branch stays (`core.holding.empty`). **409** `{error: "in use", others: [names], in_use: {id: [names]}}` — nothing moves — while a process of yours works inside one of them (one look, at most 1 s): never signalled; body `anyway: true` (the card's **Move anyway**) moves them under it (judge 17, Z2). Owner-only (**403**); **400** otherwise. The list's held rows carry `trash` (the press can be offered) and `trash_words` (else why not, and where the folder is) |
| POST | `/api/leftovers/drop-note` | **Drop** git's note of a worktree that went to the Trash, kept because it holds its submodules' repositories (asked first in the UI): `{note: <its .git/worktrees/<id> folder>, seen: <the name the dialog named>}` → `{ok: true}`, or **409** `{ok: false, error}` when it is not a note MindFlock keeps, the name differs, or git couldn't remove it (`core.holding.drop_kept_note`: it unlocks the note and git removes it, the submodules' history with it). The list's `held.kept_notes` carries `{admin, name, path, bytes, at, words}`. Owner-only (**403**); **400** otherwise |
| POST | `/api/leftovers/forget` | Forget a folder MindFlock moved to the Trash and can't tell is gone (a Trash it can't read, a Recycle Bin). An emptied Trash needs no press: it is forgotten by itself and `held.lost` is always `[]` (the owner's rule, 2027-01-02, over judge 14's row): `{ids: [held ids], seen: {id: <the name its row showed>}}` or `{all: true, seen}` → `{ok: true, forgot: [ids], kept: {id: why}}`. MindFlock never knows a Trash was emptied, so a folder it moved there and no longer sees is a row (the list's `held.lost`: `{id, name, title, path, words}`) until this press; one whose name isn't in `seen`, or whose folder is back where MindFlock put it, stays. Each: every commit git's note names and every entry of its HEAD reflog is pinned (`refs/mindflock/kept/<id>/reflog-<n>`, Commits kept), what was staged too (the note's own index written as a tree: a commit "<name>-staged" at `refs/mindflock/kept/<id>/staged` when it differs from HEAD's, judge 15), then the note is unlocked and left to git's own clean-up (`git worktree prune`, or a gc after 3 months) and the record goes (`core.holding.forget`). The UI asks first, saying what it costs: a folder that still exists somewhere stops being a git checkout then; its files stay. The lost rows carry `repo`, and `bin`: what this computer calls its Trash (*Recycle Bin* on Windows, *Trash* elsewhere), for the question to name. Owner-only (**403**); **400** otherwise. The held rows also carry `commits` (where their commits are, always) and `clone` (a whole clone: unpushed commits leave with it) |
| POST | `/api/leftovers/drop-pin` | **Drop** a kept commit (asked first in the UI): `{ref: "refs/mindflock/held/…" or "refs/mindflock/kept/…", seen: n}`, or a whole group `{group: <held id>, seen: n}` (`core.holding.drop_kept_group`: every pin one held record left, judge 15) → `{ok: true}`, or **409** `{ok: false, error}` when the ref is not one MindFlock keeps, MindFlock can't tell what only it holds, or more than `seen` commits would go (`core.holding.drop_kept_pin`). A commit counts as held only when a local branch, a tag or a MindFlock pin (`refs/mindflock/kept/*`, `refs/mindflock/held/*`) has it (`core.holding.held_by`, one function for every check): never a remote-tracking ref, a flight checkpoint (`refs/mindflock/flights/*`), a PR head (`refs/mindflock/pr/*`) or any other ref. Those refs are themselves deleted or moved only through `core.holding.move_ref`, which pins the old value first unless a holder has it. `held.kept_pins` lists two or more pins of one record as one group `{group, ref: "group:<id>", members, count, only, newest, words}`; `held.strays` lists folders in the holding folder with no record (`{id, name, folder, bytes, words}`). It deletes the ref only: git deletes the commit at its own next `gc`. `seen` (the count the dialog named) is required. Owner-only (**403**); **400** otherwise |
| POST | `/api/leftovers/stray-trash` | **Move to Trash** on "Without a record" (asked first in the UI): `{id: "<record folder>/<name>", seen: <the name its row showed>}` → `{ok: true}`, or **409** `{ok: false, error}` (`core.holding.empty_stray`): a folder found in the holding folder with no record (one that came back after Forget, judge 15) goes whole to the Trash, never deleted. The same **409** "in use" as `/api/leftovers/empty` until `anyway: true`. Owner-only (**403**); **400** otherwise |
| POST | `/api/leftovers/close` | `{titles: [...]}` (ticked rows: a `close_keep_branch` row named here closes too) or `{parent, keep_branch?}` (every finished session under `parent`, its own work declared done: the grace window and the parent's turn are waived; `close_keep_branch` ones only with `keep_branch`; the person gets the `system.subsessions_closed` toast with Undo). Each title is re-judged now; one no longer left over, or whose action is `open`, is refused with why. Closing is `/close`'s (`session_end.end_session(wipe=False)`: folder and branch kept, Recently closed) → `{closed: [{title, id, kind}], refused: {title: why}, left: [items not closed]}`. **400** bad body, **404** unknown parent |

### Couldn't do

The "Couldn't do" list: tasks an agent did not finish, kept to try again
(`backend/web/core/couldnt_do.py`, routes in
`backend/web/routes/couldnt_do.py`; the UI is in
[web-ui.md](web-ui.md#couldnt-do)). Stored in `~/.mindflock/couldnt_do.json`
(`$MINDFLOCK_COULDNT_DO_FILE` overrides it; atomic writes, at most 500 items,
closed ones trimmed first). An item is `{id, created, updated, task,
what_went_wrong, reason, session, repo, program, model, models_offered,
tries: [{ts, session, model, outcome}], state, source}`: `reason` is
`unclear`, `no_check`, `model_limit` or `""` (not sorted); `state` is `open`,
`done` or `dropped`; `source` is `person` or `report`; `repo` is the
repository root (else the session's folder); `program` the agent's provider
name; `models_offered` the agent's model list (what `GET /api/providers` sends
as `models`) when the item was made or last tried. `task` and
`what_went_wrong` are capped at 4000 characters. Items outlive their session:
closing or deleting it never removes one; a rename moves the titles they name.

A worker's `report_result` with status `failed` (the `kind: "result"` message
`POST /api/instances/{title}/messages` stores) adds an item by itself, reason
not sorted, carrying the worker's task and the report's text — once per
session. A report from a session that is a try of an item sets that try's
`outcome` (`done`, `failed`, `blocked`) instead. A failure here never fails
the report. Not yet: a top-level session's report (`/api/todo/review/report`)
and one from another device (`/api/origin-inbox`).

| Method | Path | Returns |
|---|---|---|
| GET | `/api/couldnt-do?all=0\|1` | `{items: [Item + newer_models], counts: {unclear, no_check, model_limit, unsorted}, open}` — open items, newest first (`all=1`: done and dropped too). `newer_models`: the models the agent offers now that the item was not made or last tried with, best first (`[]` when the item never knew its agent's list) |
| GET | `/api/couldnt-do/draft?session=<title>` | `{task, what_went_wrong, program, model, repo}` for the "Couldn't do this…" dialog: the session's task, and the error its last turn ended on, else its last reply (the newest 1500 characters). 404 for a session not on this machine |
| POST | `/api/couldnt-do` | Body `{task?, what_went_wrong?, reason?, session?}` → **201** `{item}`. With a local `session` its program, model and repo are read from it, and its task when none is sent. 400: no task, an unknown reason, a field that isn't a string |
| PATCH | `/api/couldnt-do/{id}` | Body `{task?, what_went_wrong?, reason?, state?}` → `{item}`. 400 for anything else or an empty body, 404 when it is gone |
| POST | `/api/couldnt-do/{id}/drop` | `{item}` with `state: "dropped"` (off the list; PATCH `state: "open"` brings it back) |
| POST | `/api/couldnt-do/{id}/done` | `{item}` with `state: "done"` |
| POST | `/api/couldnt-do/{id}/try` | Body `{session, model?}` → `{item}`: Try again started `session`. Adds a try (`outcome: "started"`), makes the agent's models offered now the item's new baseline (so a model is "newer" only until it has been tried) and opens the item again. 400 without a session |

Every route answers **403** `{code: "guest"}` to a guest link.

### Sending to a session

The engine behind the top box's and the work box's sends: it places a piece
of text in the session it belongs to (`backend/web/core/prompt_router.py`,
routes in `backend/web/routes/router.py`; the paths keep their 0.x
`/api/router` names; the UI is in
[web-ui.md](web-ui.md#sending-to-a-session)). The pick, in order: a session
the text names (`@name …`, `tell|ask <name> (to|:) …`, `for|to <name>: …`,
`<name>: …` — `core/voice_router.find_sessions`, the colon form only for a
whole name or its start), else a one-shot model call through the provider's
headless mode on its cheapest model (`commit_message.pick_argv` + `_run`, 15 s
limit, strict JSON `{pick, confidence, why, others}`), else the scorer
(`backend/web/core/session_topics.py` `rank`): what each session is known by
(its name, task line and the end of its last reply, plus its record: the
person's own prompts there as words, what the agent said it did, the files
it changed or read, its PR), rare words over common ones (every word fades
with age), files and symbols named, a slip of one letter,
recency, the session in focus (`here`) and the person's corrections. A
session busy or asleep or closed is still a place (busy is said, the prompt
queues). Candidates are every computer's titled sessions that are not
pending, `hidden_by` a feature or `quiet`. Under pytest the model is never
run.

**Records** (`~/.mindflock/session_topics.json`, `$MINDFLOCK_TOPICS_FILE`
overrides it): per session, the words of the person's prompts with how
often and when, and the words of what the agent said when each turn ended
(`said`), each kind at most 120 common words (in more than 15% of the
records: they go first, the oldest) and 400 rare ones (a file, a feature, an
error, a name: kept for the session's life, the newest first if more;
every word fades with age, a choice made after seeing the replay's last 30
days, which are therefore no longer untouched); the
gists of the last 20 prompts (their first content words, never the text;
secrets scrubbed first), the 30 files it changed or read most, its PR. Full,
30 sessions still score in about 20 ms. Read when a turn ends
(`session.turn_ended`: the last prompt, the last turn's text, the hooks'
tool feed, the row's PR); never polled. Renamed with the
session, kept 14 days after it is closed, dropped when it is deleted; at
most 300 sessions. Another computer asking `GET /api/instances` over the
device link gets each row's record as `topics`; a browser never does. A
computer that sends none (an older one) is scored on its rows' title, task
line and last reply. The same file keeps the corrections (at most 400): a
Move, a Change in the top box, a resend that `corrects` a line, a hint
closed or "start new anyway" (`/api/router/learn`) make that prompt's words
count less for the session it went to and more for the one picked.

History lives in `~/.mindflock/router.json` (`$MINDFLOCK_ROUTER_FILE`
overrides it; atomic writes, the last 200 lines) with the `ask_first` switch.
A line is `{id, at, text, target, new, how, reason, confidence, status,
error?, corrects?, wrong?, repo?}`: `how` is `name`, `model`, `words`,
`picked` (chosen from the buttons) or `corrected` (a "Wrong one?" resend);
`status` is `sent`, `queued`, `started` or `failed`.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/router` | `{items: [line, …], ask_first}` — oldest first |
| POST | `/api/router/route` | Body `{text}` → `{target, new, confidence: "high"\|"low", reason, choices: [≤ 3 titles], how: "name"\|"words"\|"none", text, repo?}`. Nothing is sent. Asked at every pause in typing, so names and shared words decide; no agent is started. `text` is what to send (addressing words off: `tell docs to add a FAQ` → `Add a FAQ`). `new: true` is new work no session is on (always `low`). `repo` (`{kind, path, name, why}`, `core/repo_guess`) only on a low or new pick. `waits` (`[{title, until, line}]`) only when a target is stopped at its usage limit: `until` is the queue's hold, else when the session's own account has room again (`usage_api.limit_reset_at`: its cooling mark, then a spent window in that account's kept reading; file reads only), `null` when neither is known; `line` says it (*"login-fix waits until 3:40 pm, when its account's limit resets."*). 400 for an empty text |
| POST | `/api/router/send` | Body `{text, target? \| new: true, repo_path?, how?, reason?, confidence?, corrects?, start_anyway?}` → `{item, result}`. A `target` gets the text through `POST /api/instances/{title}/send` with `dialog_safe: true` (a dialog or the usage-limit menu on screen: queued); `result` is that route's body. `new` creates a session through `POST /api/instances` (named `title_from_prompt`, the text as its prompt, `repo_path` or `guess_place`). `corrects: <id>` marks that line `wrong: true`. A failed send is recorded (`status: "failed"`, `error`) and answered with the instance route's status; a low-memory **409** `{result: {memory_confirm: true, …}}` records nothing — resend with `start_anyway: true`. 400 without a text, or without exactly one of `target` / `new` |
| POST | `/api/router/move` | "Move it…": body `{from, text, to: {kind: "session", title} \| {kind: "new", repo_path?}, sent_at?, anyway?}` → `{plan, words, to, result}`. `plan`: `unqueued` (it never reached `from`), `tell` (`from` is told to disregard it), `tell_failed` (it may not have seen that), `acted` or `gone`. An agent that already finished with it: **409** `{acted: true, error}` until sent again with `anyway: true`. Files are never undone |
| POST | `/api/router/elsewhere` | Body `{text, here}` → `{hint: {title, line, how, why} \| null}`: whether the words clearly belong to another session than `here` (named, or the scorer is sure and `here` does not fit). `why` is a fact from that session's record. Nothing is sent |
| POST | `/api/router/fits` | Body `{text, here?, repo?, want: "place"\|"new"\|"tile"}` → `{fits: [{title, name, computer: ""\|name, state: "working"\|"idle"\|"asleep"\|"closed"\|"waiting", sure: "yes"\|"likely", why, score}], here_fits: bool\|null, new: bool}`: the sessions the words fit, at most 3, best first. `why` is one fact a person can check (*"You asked about csv header there 20 min ago"*, *"It changed src/export.py 2 h ago"*, *"Its PR is #41, Invoice export"*). `want: "new"` also offers sessions closed in the last 14 days; `want: "tile"` answers only a sure fit when `here` does not fit. No model, no network, nothing written or logged; under 50 ms for 30 sessions. 400 for another `want` |
| POST | `/api/router/learn` | Body `{text, away?, to?}` → `{ok: true}`: a correction no other route sees (a hint closed: `away`; "start new anyway": `away`). The words count less for `away` and more for `to`. 400 without a text, or without `away` or `to` |
| GET | `/api/instances/{title}/box` | `{text: str \| null}`: what the agent's input box holds, typed and not sent (core/tile_draft.py; the provider decides whether the box holds typed text). Asked by a tile only after the person's own keys there |
| POST | `/api/instances/{title}/box/take` | Body `{text}` → `{taken, why}`: take exactly those words back out of the box, only when the box still holds them on one row with the cursor right after them and no dialog is on screen; `why` says in plain words why they were left |
| POST | `/api/instances/{title}/box/put` | Body `{text}` → `{put}`: type words back into the box, no Enter |
| POST | `/api/instances/{title}/box/undo` | Body `{text, sent_to, sent_at}` → `{put, plan, words}`: Undo of a move out of the box. Out of `sent_to`'s queue, or `sent_to` told to disregard them; 409 `{acted: true, error}` when it already acted (nothing changes); then back in this box |
| POST | `/api/router/settings` | Body `{ask_first: bool}` → the state. 400 for a non-boolean |
| DELETE | `/api/router` | The state, history and corrections emptied (`ask_first` kept) |

Every route answers **403** `{code: "guest"}` to a guest link.

### Dispatch

One message, many thoughts: Dispatch splits what was written and sends each
piece where it belongs (SPEC §8.3; `prompt_router.split` and its batches in
`backend/web/core/prompt_router.py`, routes in
`backend/web/routes/dispatch.py`). Home calls it (`POST /api/home/say`, for
Home's field and the top box alike).

**Splitting and placing.** One one-shot model call (the router's path: the
provider's cheapest model, 15 s limit) splits the text and places each piece,
answering strict JSON `{pieces: [{text, place, confidence, why, others,
when}]}`. Then, per piece: a session the piece names always wins (the
router's `addressed()`, then a distinct name such as `flaky-ci` anywhere in
it), then the model's place. A place that is no session or offered ticket
goes to the cues and the words. When the model is off (`model: "words"`),
fails, times out, answers something else, or drops more than 40% of the
message's words, the deterministic fallback runs instead: one piece per
line or sentence, then names, then the cues ("eventually / someday / maybe" →
idea; "every Friday", "each weekday at 8", "on Mondays" → schedule), checked
before word overlap. Word overlap (the scorer, `core/session_topics.rank`)
sends a piece only when a session's name stands in it ("the csv export" ↔
`csv-export`), or when it shares at least two telling words, files or a PR
with what one session is known by (its task, its record), clearly ahead of
the next. One rare word alone is held. New work that merely mentions such a
word, a generic word of a title ("update", "plan") and a project's name
("acme-api") never pick a session; a weaker match is held. A sure match to a session in the middle of a turn, or waiting on the
person, goes on its prompt queue (`to.wait`: `"turn"` or `"question"`), never
into its box. A short reply goes to a waiting session as its answer
(`to.answer`, `to.choice` for a question menu's option) only when exactly one
waiting session's question offers its words; a permission, a command and a
plan are never answered. A session asleep, merged or closed in the last 14
days is a place too (`to.revive`: `wake`, `merged` or `reopen`), said in
`why`. A message that names no work ("yes", "sounds good") is held.

**`POST /api/dispatch/preview`** `{text, tickets?, here?, target?}` →
`{"pieces": [{quote, text, to, confidence, why, how, choices}], "target":
{title, since?, lapses_at?, how} | null}`: the same split and places as
`POST /api/dispatch`, nothing sent and no batch kept. `target` is who Home's
field talks to, as the field shows it (`""`: Best place): a piece goes there
(`how: "target"`, "Talking to <session>.") unless it leaves on a clear lead:
another session talked to by name ("tell x …", "@x …", "x: …", "x, …", "x
should …"), a choice picked by hand, "new session …", "remind me …", "idea:
…" or "every <day> …" opening the piece, opening a named session, or a
question to MindFlock. Another session only mentioned, nearly named, or one
of its files pasted is no clear lead: the piece stays with the session
talked to. Without `target` in the request nothing changes; the answer's
`target` is who Home talks to now (`GET /api/dispatch/target`), for the
field to show. It is
asked at every pause in typing, so it goes by names, cues and shared words
and never starts an agent to decide. The phone
shows it above Send while you type; sending the pieces back with their `to`
(`POST /api/dispatch` `pieces`) keeps each where it showed. 403 for a guest
link or an answer-only phone, 400 for an empty text. `POST /api/dispatch`
takes `target` the same way when it splits the text itself.

**`GET /api/dispatch/target`** → `{"target": {title, since, lapses_at, how}
| null, "quiet_s"}`: who Home is talking to: the newer of your last send or
answer to an open session (`how: "sent"`) and the one picked by hand (`how:
"picked"`), ordered by when you acted (a send by its message's send time,
kept as `acted` on its line in the history), never by when a line landed:
one held in its Undo grace or on a busy session's queue that lands after a
later send, or after Best place was picked, keeps its own destination and
moves nothing, until `quiet_s` (1200) pass with nothing sent to it and nothing
from it (its `activity_since`); else `null`, Best place. **`POST
/api/dispatch/target`** `{title}` picks it by hand (`""`: Best place until
the next send) → the same; 400 for a title no open session has. Both 403
for a guest link or an answer-only phone. Home's field reads and sets it
as **`GET`/`POST /api/home/target`**, the same answers (Home's lines go
out from this computer's Dispatch).

The fallback keeps together what belongs together: a fenced block (three
backticks), indented lines, lines that read as code, a command, a log or a
stack trace, a list after a line ending in ":", and a line that carries the
one before on ("because …", "which …") stay with the thought before them,
newlines kept. When unsure, lines stay together: one long prompt is better
than ten wrong ones. Plain lines that each read as a thought still split.

**At most 12 pieces** (`PIECES_MAX`) per message, model or fallback: past that
the first 11 go as usual and the 12th is **held** with the rest of the message
as its text ("Dispatch sends 11 thoughts at a time; the rest waits here as one
piece."), for the person to place or send again. Nothing is dropped.

**A place** is one of:

| `kind` | Fields | Goes through |
|---|---|---|
| `session` | `title`, `also?: [titles]` (several named) | `POST /api/instances/{title}/send` with `dialog_safe` (queued when the agent is busy or a dialog is up) |
| `new` | `title` (made from the task), `repo_path?`, `repo_name?` | the `POST /api/router/send` new-session path (`POST /api/instances`, `guess_place` without a folder) |
| `idea` | — | `core.idea_backlog.add` (Your list) |
| `schedule` | `when` ("Fridays at 9:00"), `schedule` (`{cron}` or `{at, days}`), `prompt`, `repo_path`, `repo_why?` | a template with a timer, saved with `POST /api/templates`' checks (`may_configure` first) |
| `ticket` | `source`, `id`, `title` | `POST /api/tickets/start` |

A schedule's folder is the guessed project for its task, else the folder of
the session its words point at, else the folder most open sessions use (then
`repo_why` says so). With no folder at all the piece is held.

**A piece:** `{id: "p1", quote, text, to: place | null, confidence: "high" |
"low", why, how: "name" | "model" | "cue" | "words" | "moved" | "picked",
choices: [places], state, goes_at, seconds_left?, result?, error?,
memory_confirm?, reached?, kept_by?, undo_error?, stopping?, undo: {can,
words}}`.
`quote` is the thought as split; `text` is what goes (addressing words taken
off). `to: null` is **held**: `choices` holds its best places, the first the
likeliest. Held on words, it asks quickly: at most three sessions, each with
`why`, the fact that tells it from the others offered ("You wrote to it about
“csv header” 2 h ago", "It wrote about “webhook retries” 1 h ago", "It works on
“…”"), then a new session; at most four places in all, every one with a
`why`. The new session comes first when no session shares
a rare word with the words, they have some of their own and do not go on
with the session in focus, and no session offered waits on you. A chore of
your own puts Your list second. Which project (two new places) and which of
the sessions waiting on you (sessions and no new one) stay as asked. `state`
is one of:

| state | meaning |
|---|---|
| `waiting` | its grace runs (`goes_at`, `seconds_left`); Undo stops it before it reaches anyone |
| `held` | waits for a pick; nothing sent |
| `sending` / `undoing` | claimed by one caller (so nothing goes twice) |
| `sent` | it reached its place; for a session, typed in (`result.typed`) |
| `queued` | in the session's queue, not typed yet (`result.queued: {title: queue item id}`; `result.waking: [title]` when that session was asleep and wakes for it: its Undo says "X is waking; it gets this once it is ready"). Once the queue types it (`session.prompt_sent`, its item gone) the piece is `sent`, the title moved to `result.typed` |
| `failed` | it never went (`error`; `memory_confirm: true` when the computer is short of memory; `maybe_started: true` when another computer did not say whether it started it: look there first, sending again never makes a second) |
| `later` | for a computer that is off: kept here and sent once when it answers (`to.when_back`); Undo stops it |
| `stopping` | Undo was pressed while the session it started was still starting: it is removed when it appears (or its queued start is called back), then the piece turns `undone`. Undo is not claimed before then |
| `undone` | taken back (`reached: true` when it had landed and was removed) |

**Other computers** (wave 1.35; `core/computer_words.py`): a session on
another computer is a place like one here (`to.title`
`"<computer>::<name>"`, `to.device_label`); what is sent goes on its queue
there, so the piece is `queued` and Undo is in that session. New work the
words put on another computer is `to: {kind: "new", device, device_label,
repo_here?: {path, name}, repo_path?}`: `repo_here` is the project the words
mean here, `repo_path` its checkout there (matched by git remote over
`GET /api/repos/find`, then by folder name over `GET /api/repos/suggest`).
Every piece whose words said a computer carries `where: {key, label, here}`
(the preview too). `when_back: true` on a place keeps it (`later`) until
that computer answers. A piece for one session on another computer that
went away before anything was sent (its link layer had no connection:
nothing went over it) becomes `later` the same way, with `to.when_back`
and `to.device` set, instead of failing; a link that dropped in the middle
of the send may have delivered it, so that one still fails with "look
there before resending" and is never sent again by itself. Held questions: "Which computer: A or B?", "<computer>
is offline. Start it here, or when it is back?", "<project> isn't on
<computer>. Start it there in another folder, or here instead?", "<computer>
has not answered lately. Send it when it is back, or start it here?". The
start there is that computer's `POST /api/instances` with a request id
(`core.send_session._create_once`), the name stepped past one taken there
(`result.renamed`), `result.waiting_for_memory` when it queued for memory.
With other computers, a session or new work on this one carries `here: true`
on its place, so every line can say where. `computer: <key>` in the body of
`POST /api/dispatch` or the preview (the box's place picker; `"here"` for
this computer) starts every new piece on that computer, one whose words
said another computer included, and turns a piece held for the computer
the words said (off, or its project not there) into new work there; the
piece carries `where` and "New work on <computer>, where the box says.". A
session named stays where it is. Without it, `where` on a piece is the
computer its words said.

`result` says what it left: `{typed, queued}` for a session, `{session,
lineage_id?, since}` for a new session or a ticket's, `{idea}` (its id),
`{template}` (its name). `lineage_id` (added in the T-139 follow-up) is the
created session's own id. `since` is when the start was asked. Undo
matches on them, never on the title alone (see below).

**What Undo can do** (`undo.words` says it, in the trail's words):

| Where it went | Undo |
|---|---|
| anything, inside the grace | it never reaches anyone |
| a session's queue, not typed yet | taken out of the queue |
| **a prompt typed into an agent** | **cannot be taken back**: the agent has read it. 409 `{cannot_undo: true}`; the UI offers "Send a correction…" |
| a new session, a ticket's session | stopped and removed with its branch (`DELETE /api/instances/{title}`). Anything it already pushed or opened stays, and a ticket keeps the state it moved to in its tracker. **Still starting or queued**: a start still waiting in the launch queue is called back. One in flight makes the piece `stopping`, and the session is removed as soon as it appears. |
| an idea | taken off Your list (not once it started a session) |
| a schedule | the template removed; a run it already started keeps going |

If a queued prompt was typed in before Undo reached it, the answer is 409 and
the piece turns `sent` with the session under `result.typed`.

**Stopping a session that is still starting.** Undo, or a move away, of a
new-session or ticket piece whose session is not there yet (or is too new to
remove) does not answer `undone`. It remembers a stop in `router.json`
under `stops`, so a restart keeps it. The piece says so: `state: "stopping"`
(Undo) or, after a move, a `stopping: {place, session, words}` field (added
in the T-139 follow-up) beside its new place. A sweeper retries the stop
whenever a session is made, and with a backoff up to 15 s between passes.
It only removes the session this piece made: the one with the create's
`lineage_id`. For a start that named no id, it is the one with the title
made after `since`, whose id is then pinned. A session that took the same
title is never touched. When the session has been gone for good (removed,
never started, or its queued start called back), the stop ends and the piece
turns `undone`, or loses `stopping` after a move. After 30 minutes of
refusals the stop gives up: the piece turns back to `sent` with
`undo_error` ("… could not be stopped: …").

**A batch:** `{id, at, text, person, head, pieces}`. `head` reads "6 thoughts
· 5 sent · 1 needs you" (a waiting piece counts as sent). The last 50 batches
live in `router.json` under `batches`, beside the send history. Dispatch's
settings live under `dispatch`. A piece left `waiting` or `sending` by a
process that stopped (a restart) comes back **held**, its place as its one
choice: never sent blind, never twice. Sends to a session or a new session
also add a line to the router history (`how: "dispatch"`: Recently sent).

| Method | Path | Returns |
|---|---|---|
| POST | `/api/dispatch` | Body `{text, tickets?: [{source, id, title}], request_id?, here?, pieces?: [{quote, to?: place, picked?}]}` → `{batch}`. `pieces` is the split the person saw: the top box sends it once a line's place was changed by hand, and the server takes it as it is (one piece per line, in order; no model call, no second split or merge). A line with `to` goes there (`picked`: by hand, `how: "picked"`; else `how: "preview"`, where it showed); one without is placed on its own by name, cue and words. Two lines that read the same keep their own places. A place that cannot be is a 400 and nothing of the message is sent, as is a place on a line past the 11 one message carries. `here` (the top box sends it) is the title of the session in focus: a new session or schedule the text names no project for runs in its project. Without `here` (the phone, the Dispatch panel) a new session the guess has no clue about runs in the likely project: your only one, or the one clearly used last (the last session's folder, with no live session in another project); it stays in General when the text plainly isn't about code (a question, the computer, like a past General session) or there is no project (`core/work_place.py`). A piece that shares only one word with a running session's task is new work there, the session its one other choice (`choices`); it is never sent to that session. A piece that starts with an `@name` no session has ("@zebra fix the header"; a near miss such as "@dark-mood" for dark-mode is a name) is held, never sent and never a new session: `why` "No session called zebra.", `text` without the name, `choices` the session whose name is closest, then a new session. `request_id` (8 to 64 letters, digits or `-`, the sender's own random id for this message) makes a repeat safe: the same person sending it again gets `{batch, batch_id, replayed: true}` with what it became the first time (`batch` null once cleared) and nothing is sent; the last 500 ids are remembered. `tickets`: the Incoming items a piece may start (≤ 50; the caller already has them). With a grace of 0 the pieces have gone when it answers; otherwise they wait, one timer per batch sending its due pieces in the order written. 400 for an empty text or bad `tickets`. More than 12 thoughts are not refused: the rest is held as one piece (above) |
| GET | `/api/dispatch` | `{batches: [batch, …] (oldest first), settings, request_ids: true}` (`request_ids`: this server knows `request_id`, above) |
| GET | `/api/dispatch/{batch}` | `{batch}`; 404 for an unknown id |
| POST | `/api/dispatch/{batch}/{piece}/undo` | → `{batch, piece}`. A held piece was never sent: Undo takes it back (`undone`, its words "Back in the box: it never went anywhere."). 409 `{error, cannot_undo: true}` when it cannot be taken back (see above), or for a failed, stopping or undone piece. A piece whose session is still starting answers 200 with `state: "stopping"` |
| POST | `/api/dispatch/{batch}/{piece}/now` | A `waiting` piece goes now, without the rest of its Undo grace (the page's **Send now** beside "goes in 4 s") → `{batch, piece}`; 409 for any other state. Placing takes ~20 ms; the seconds from Enter to "went to …" are the grace (`grace_s`, 5 by default). A session held offline after a crash takes the words on its queue (`/send`'s 409 says `queued: true`): the piece is `queued`, its `result.held` says why it waits (press Start), and Undo takes it back off the queue |
| POST | `/api/dispatch/{batch}/{piece}/move` | Body `{to?: place, start_anyway?}` → `{batch, piece}`. The old place loses it as Undo would; a typed prompt stays, and `kept_by: {place, words}` says "api-auth keeps it: it was already typed in.". The new place gets it after a fresh grace. `to` needs only `kind` plus `title` (session), `source`+`id` (ticket) or `when` (schedule, e.g. "every Friday at 9"); `repo_path` optional. No `to`: the same place again ("Send it again" after Undo; with `start_anyway` after a low-memory refusal). 400 for an unknown session or a schedule with no time; 409 while it is `sending` or `undoing` |
| POST | `/api/dispatch/{batch}/{piece}/pick` | Body `{choice: 0 \| 1}` or `{to}` → `{batch, piece}`: a held piece given one of its places. 409 for a piece that is not held |
| POST | `/api/dispatch/{batch}/{piece}/start` | Start right, on a new-session or ticket piece that Home sized (only Home's own thread is sized: `say` and New session's `POST /api/home/start` set `start_right: true`; a held line of such a send is sized when it is picked or moved onto a new session). Body `{act: just\|full\|answer\|skip\|yes, q?, text?}` → `{batch, piece}`. `just`: it goes now the plain way; `full`: plan it first (the interview opens now); `answer`: `{q, text}` answers the open question (400 when `q` is not the open one); `skip`: the rest of the questions are skipped, the notes show; `yes`: it goes now on `builtin:startright` with the notes. The piece's `start` says `{size, why, way, step: offer\|asking\|notes\|started, answers, notes, asks: look\|work, details?}` (`asks`: the question set, from what the sizer saw; `details`: words that joined it while it waited, added to its first prompt); an unanswered interview goes by itself after 120 s (each answer gives 120 s more). Once it went by itself with a question open, the leg's `start` says `late: true`, `words`, `question`, and `answer` / `skip` still work on the sent piece: an answer is typed to the running session (502 when it could not be), the last one with the three notes, which are kept again; any other act is 400. 400 for an unknown act, 409 when the piece is no longer waiting (and not late) |
| GET | `/api/dispatch/settings` | `{grace_s: 5, start_new: true, ask_if_working: false, model: "auto" \| "words"}` |
| POST | `/api/dispatch/settings` | Any of those → all of them. `grace_s` is 0–60 (0: send at once). `start_new` off holds every new piece; `ask_if_working` on holds a piece for a working session. 400 for a bad value |
| DELETE | `/api/dispatch` | `{batches}`: the history emptied, except batches with a piece still going |

**Reach.** A dispatch never reaches further than the person who typed it:
every route answers **403** `{code: "guest"}` to a guest link, and **403** to
an answer-only phone, both at the gate (`core/phone_gate.py`: deny by
default; none of these paths is on its list) and in the route. A typing phone
may dispatch. Each piece goes through a door that checks the caller again
(`/send`'s keyboard owner, the session start's gate, the template save's
`may_configure`), and undo / move / pick answer **403** to anyone but the
person who sent the message (`auth.request_person`).

### Home

One thread of everything typed in Home, Ctrl+P, + New and the phone, where
each part went and what came of it (`backend/web/core/home.py`, routes in
`backend/web/routes/home.py`; the full JSON is in the design's HOME-API.md).
Sends go through Dispatch (its split, scorer, grace and Undo); Home keeps the
lasting record in `home.json` for 30 days, each leg pointing at its Dispatch
batch and piece.

| Method | Path | What |
|---|---|---|
| GET | `/api/home?before=&limit=` | `{entries, more, host, agent}`: the thread, oldest first (at most 300) |
| POST | `/api/home/say` | `{text, mode: auto\|new\|ask, here?, files?, via?, request_id?, pieces?, computer?}` → `{entry}` |
| POST | `/api/home/leg` | `{entry, leg, act: undo\|now\|move\|pick, to?, choice?}` → `{entry}` (Dispatch's own answers and refusals). `now`: a waiting piece goes at once, without the rest of its 5 s Undo grace (`POST /api/dispatch/{batch}/{piece}/now`; 409 when it is no longer waiting); a held piece's Undo drops it |
| | | Start right's acts too: `act: just\|full\|answer\|skip\|yes` with `q?`, `text?` go to `/api/dispatch/{batch}/{piece}/start`. A sized leg carries `start` (`{size, why, way, step, question?: {id, ask, picks, n, of}, notes?: [{key, title, text}], starts_in?, route?, session?, proof?, stalled?, stalled_how?}`); `proof` is the `/api/start-right/proof/{session}` link once that page exists; `stalled` ("<name> has not started: …") and `stalled_how` (what to do) when its route's agent has not begun the first stop after 5 minutes |
| GET | `/api/start-right/proof/{session}` | The page a Start right session made to show it working (`.mindflock_proof/index.html` in its worktree), served as HTML under `Content-Security-Policy: sandbox; default-src 'none'` (inline styles and `data:` pictures only), `no-store`. 403 for a guest, 404 when the session or the page is missing or the file resolves outside the worktree, 413 over 32 MiB |
| POST | `/api/home/again` | `{entry}` → a new entry with the same words |
| POST | `/api/home/plan` | `{text, here?}` → `{items: [{line, repo, computer, name, agent, route, fits, action, stops}], button}`: + New's chips, no model, nothing written |
| POST | `/api/home/start` | `{text?, items: [{line, action: new\|continue, to?, repo?, computer?, name?, agent?, route?, options?}], run?: {grouping: each\|together, concurrency}, request_id?}` → `{entry}`; with `run`, 400 `ticket_missing` `{missing}` when a ticket ID isn't found |
| WS | `/api/home/live` | `{type: entry\|gone\|host\|agent}` frames as legs change |
| POST | `/api/home/reply` | Home's agent only (its MCP `home_reply`): `{entry, text, rows?, confirm?: {act: close\|delete\|merge\|push, targets, words?}}` → `{entry}`; 403 `not_home_agent` from anyone else |
| POST | `/api/home/confirm` | A person's press on the agent's question: `{entry, yes}` → `{entry}`; the server then does the act itself. 403 `not_a_person` from any agent's tools; 409 once pressed |
| POST | `/api/home/stop` | A person's Stop on an open reply: `{entry}` → `{entry, stopped}`. Esc in Home's agent's terminal only when it is on that question (one still waiting its turn just stops); the reply turns `failed` with `stopped: true`, and a later `home_reply` to it is 409 `stopped`. 403 `not_person` from any agent's tools; on another computer it goes to Home's |
| GET | `/api/home/host` | `{host, view, proto}`: where Home lives as this computer has it (between computers) |
| POST | `/api/home/adopt` | `{host: {computer, label, epoch}}` → `{adopted, host}`: another computer chose or moved Home |
| POST | `/api/home/merge` | On the home computer: `{from, epoch, entries, update?}` → `{merged, skipped, updated, epoch}`; by id, each send once. 409 `not_home` elsewhere |
| POST | `/api/home/move` | A person's press: `{to}` → `{host}`; the epoch goes up by one |

A picture or file sent from the field travels as its Shared files code in
the words (`file:2wt2`); the entry's `files` names it too (`{name, path,
code, kind}`, `name` empty for another computer's code or one gone from
Shared files), and the thread draws each code as its chip where it stands.
A leg's `state` is Dispatch's piece state; what its session is doing now
(`session_state`, `line`, `asking`) is read from the session rows when the
thread is read, never stored. `waking: true` while a `queued` leg waits for a
sleeping session that wakes for it; then `session_state` is never `idle` (a
woken CLI reads idle well before the queue types its words: about 40 s with
a real agent). In `auto`, a question about MindFlock or the
whole flock (and an order for every session) goes to Home's agent as a
`home` leg; its answer is the entry's `reply`. A guest link is 403; an
answer-only phone may read (`GET`, the socket) but not send.

`plan`'s `fits` are the router's (`/api/router/fits` with `want: "new"`);
`action` is `continue` when the first fit is sure. `start` sends a continue
and a new session left as planned through Dispatch (its grace and Undo);
a new session with its own name, agent, route or Options goes to
`POST /api/instances` (here, or the same call on its computer). With `run`,
the new lines start as one team run instead, through the same code
`POST /api/runs` calls: ticket IDs are read first (`/api/runs/preview`; one
it can't find starts nothing), `grouping` is one PR for all or each its own,
`concurrency` how many at once (`0` = all), on Settings' fast-track default.
A group is new lines only, on this computer, in one project (400 otherwise).
Each task is a leg (`run`, `task`) that follows it: `queued` with Undo (the
run's Skip) until it has a session, then `sent`; a plain start without `run`
is unchanged.

**Home's agent** is the Assistant's session, woken by the first question for
it and put to sleep after 10 quiet minutes (`core/home_agent.py`). Its
MindFlock tools carry `X-MindFlock-Agent: home` (another session's carry
`session`, an outside client's `external`), and a guard refuses any close,
delete, merge or push sent with that header (403 `home_confirm`): it asks
with `home_reply(confirm=…)`, and only the person's press on
`/api/home/confirm` makes the server do it.

**A question arrives, and its reply always ends** (`routes/home.py`,
`core/home_agent.py`). A question is typed only once Home's agent can take
it: its state idle or working and its input box drawn, by its provider's
own sign (a `[launch] ready_pattern`, else its box reader), with no
person's words in it; at most 45 s after a wake (10 s when awake), then
typed anyway, unless its provider says its prompt is not on screen (a
sign-in, a folder-trust question, a menu, where Enter picks a row): then
nothing is typed and the reply ends `failed`: "Home's agent is not at its
prompt… Open Home's agent, then ask again." The follower's second typing
keeps the same rule. The same sign tells `agent` (Home's header): idle by
its state, but no input box for 3 s (its screen read at most every 2 s,
only while idle), it reads `state: "asks"`, `screen: true`, `line: "At a
screen of its own (a sign-in or a question)"`, never "Ready"; the header
shows **Open Home's agent** beside it on the computer it runs on.
While a reply is `waking` or `answering`, the home computer looks once a
second (a thread of its own while any is open, page or no page; also the
live pump and each `GET /api/home`) at what Home's agent's transcript grew
since the last look (no model call). A question typed and not in it 8 s
later, the agent idle, is given once more when the agent's input box is
drawn (its provider's own sign; after 30 s, drawn or not): Enter alone when
the question sits in the box unsent; never into a person's own words. An
agent CLI whose transcript can't be read is never typed into twice. A reply ends `failed`, in words with what
to do, when: the question is still not taken 20 s after the second typing;
the wake passes 75 s; the agent's terminal is gone 4 s, or it was turned
off; it took the question and sat idle 25 s without answering (60 s when
its transcript can't be read); 15 minutes pass. A reply open from before
the server started is ended at the first look, unless the agent is still
working on it. An answer that comes after an end still lands.

**What Home's agent is doing** (`routes/home_steps.py`). While a reply is
`waking` or `answering`, the same look (above) reads what the agent's own
transcript grew (the file Claude Code or Codex writes, through
`core/transcript_blocks.py`), from the byte it stopped at, at most the last
512 KB the first time. No model call; nothing is read while no reply is
open. Each tool call the agent makes on that question
becomes a step in plain words ("Reading what api-auth last said",
"Searching sessions for “redis”", "Running pytest -q"), and its own short
words between them one more. The reply then carries:

- `steps`: `[{at, words, fail?, said?}]`, the newest last, 40 at most; kept
  with the answer.
- `now`: the one line while open: the tool it is running, "Putting it
  together" after a result, "Sending the answer", "Waking Home's agent…".
- `queued`: it waits behind the question before it (typed while another
  answer ran).
- `since`, `took`: when it began on the question, and how long the answer
  took.
- `agent_asks`: it waits at a question in its own terminal (a sign-in, a
  permission); only opening it moves it on.

A question is matched to its part of the transcript by its framed words
(`[Home entry <id> …`) and by the `home_reply` call that names it. The
answer's own text lands whole: it is the argument of `home_reply`,
which a CLI writes to its transcript only once complete.

**One Home for all computers** (`core/home_link.py`). Home lives on one
computer. A computer holds Home only on 1.0 or later (`hello.home`); a 0.24
computer's sessions still show, but it is never chosen. With a second
computer linked, the computer with the lowest key chooses once: most hours
on in the last 7 days, then where Home was opened first (epoch 1). Each
computer asks the others every 10 s and takes the better record: the
higher epoch, or at the same epoch the host key that sorts first. Another
computer sends through its own Dispatch and merges the entry into home's
thread; while home is off, it keeps the entry (`home_pending.json`, `kept:
"waiting"`), still shown, and merges it when home is back. It keeps a copy
of the thread to show while the link is down (`host.copy_at`). A leg's
Undo, Move and Pick go to the computer that sent it. A move raises the
epoch; an old home that comes back hands every entry over and turns
read-only (`host.read_only`, `moved_to`). `scripts/qa/home_pair.py` runs it
on two real servers.

### Projects

**Projects sort themselves (w200).** Nothing is offered and nothing asks
first: a project exists as soon as work does. Sessions in no kept project
are grouped by repository; inside one, sessions one effort links (one worker
tree, the same team run, pull request or branch name) are one project,
named "<repository>: <what it is for>", and the repository's lone sessions
are one more, named after the repository (with one effort and no lone
session, the effort takes the plain name). No name is shown twice.
Received files and General sessions have no repository and are in none.
These derived projects are worked out on every read and written nowhere;
their ids are `o-` and 10 hex characters (the ids an older version's offers
had, so its "Not one" still holds). The first change a person makes to one
(rename, reports to, a finish line, merge, split) stores it as a kept
project with its name and sessions and nothing proposed; the answer's `id`
is then its `p-` id. A kept repository project (`links.repos`) takes that
repository's later lone sessions. The finish line is optional and never
asked for: no `finish_line` card is raised.

**The row** (`backend/web/core/project_rows.py`), the same on every page,
Home included: `{id, name, hash, kept, sessions, status, steps: [{key:
built|checked|merged|shipped, label, state: done|now|todo|skip}] (the
current step's label is its -ing word: "building", "checking", "merging",
"shipping"), step,
needs_you, needs_you_hash, cards: [{id, hash, kind, text, title, since,
age_words}], reports_to: [name], touched_at, touched_words, group:
you|working|idle|done, done_at, folded, live, now: {text, kind:
moving|stuck|waiting|idle|done, moving}, since: {since_at, since_words,
text, count, items: [{text, session, lineage_id, at, age_words, link}]}}`.
`now` and `since` are the two lines on arrival. `now.text` is the person's
move when a card waits, said by its kind: finished work "release-notes
finished: drafted the notes. Look it over", a failure "flaky-ci: Run the
tests failed", a question "csv asks: Which branch?"; with more than one,
"3 things need you; first: …". Else what moves ("csv is working: Add the
CSV export", "csv is on step 2 of 3: Run the tests"), "The live check
failed on csv", or the status sentence. `now.moving` is what moves while
cards wait ("" when nothing does). `since` is what finished since the
person last opened it, a count and the two newest, no time ("Since you
last looked, 2 things finished: csv merged, pdf built and checked"; never
opened: "2 things finished so far: …"), from the sessions' facts (merged, shipped,
checked, reported done) and the deliverables store when this version has
one (`core.deliverables.since`). The "last looked" mark is this
computer's own (`looked` in `projects.json`, never synced), set by `POST
/api/project/{id}/looked`. `status` is ONE sentence
built from the sessions' states, no model call, saying what moves and how
far it is, never what needs the person (every page puts "needs you: N" by
the name): "2 working · nothing merged yet", "Built and checked, ready to
merge", "1 of 3 pieces merged", "Merged, not shipped yet", "The live check
failed", "Nothing built yet", "No session open · …", "Done: merged 2 h
ago" / "Done: shipped 2 h ago" (a kept project with a finish line is done
when its finish line is: "Done: finish line met 2 h ago"); one session at
work says just "Working". `needs_you` counts the Needs you cards
(`decisions.decisions()`, the list the nav counts) of its sessions;
`needs_you_hash` opens the oldest. `reports_to` is who waits for it
(`people`). `folded`: done more than a day ago ("Done earlier"), or idle
with no change for a week ("Quiet"). The list's order: `you` (most cards
first), `working`, `idle`, `done`, each newest change first.

A project made from a ticket or an epic (`core.project_tickets`) keeps its
tickets in its own synced field `tickets` (`{slug: {name, url, source, id,
done}}`) and their slugs in `links.tickets`, so a session whose branch
carries a slug as a whole token (a ticket's session starts on
`feature/<slug>/…`; an epic's lead on `feature/<epic slug>/…`) joins it by
itself. Its row adds `tickets: {done, of}` (a ticket is done when its
source said so when it was read, or a session of it merged); `status`
counts them ("1 working · 3 of 7 tickets done"; every ticket done: "Done:
all 7 tickets done"), the merged step carries `note: "3 of 7 tickets"`,
and `left` ends with "Finish its tickets: 4 left".

A kept project can also carry a finish line: a few plain statements, each
true only with proof (`backend/web/core/projects.py` for the store and the
joining, `projects_facts.py` for the rules, `projects_words.py` for the
template sentences; routes in `backend/web/routes/project_board.py`). One
project is addressed as `/api/project/{id}` (singular), because
`/api/projects/production` is already the Verify settings route. Ids: a
project is `p-` and 10 hex characters, a statement `s-` and 8. A session is
named by its `lineage_id`, so a renamed or moved session keeps its project;
the titles `projects.json` does hold (the name a moved session is listed
under, who proposed the finish line, the session a kept decision came from)
follow a rename (`core.rename_stores`, `projects`).

| Method | Path | What |
|---|---|---|
| GET | `/api/projects` | `{projects, summary, knows, offers, needs_you, not_in_project, done_earlier, quiet, as_of, oldest_fact_age_s, devices_quiet}` (`offers` is always `[]`, for an older page): one row a project (the row above, plus the older fields `state`, `count`, `statements_dots`, `who_waits`, `estimate`), in the row order above. `summary` counts each `group`; `done_earlier` and `quiet` count the folded rows; `not_in_project` counts the Needs you cards no project holds, so the rows' `needs_you` plus it are the nav's number ("Not in a project: 2") |
| GET | `/api/projects/now` | Home's lines: `{projects: [{id, name, status, needs_you, needs_you_hash, hash, group, now: {text, kind}, since: {text, count}}]}`, the rows with an open session that are not folded, in the list's order and words |
| GET | `/api/project/{id}` | the whole page, for a kept (`p-`) or derived (`o-`) id: `kept`, `row` (the row above), `left` (what is left before it is done, in plain words: the finish line's open points, then "Check it", "Merge it", "Ship it: …"), `tied_to` (`{prs: [{url, number, merged}], tickets: [{id, name, url, done}]}`, open tickets first), `go` (the session "Open <name>" opens, `{lineage_id, title, resume?}` or null: the one asking, else the newest at work, else the one last touched; `resume`, the session's resume command, only for this computer's own browser, never over the device link), `history` (everything that finished, newest first, as `since.items`), `state`, `count`, `lede` (3 sentences, each with the Fact it rests on), `in_the_way` (`{text, whose_move, card?: {id, hash, if_no_answer}, act?: {label, hash, ship?}}`; `act` while Stuck, or waiting on you to start or send a session on an agreed finish line: "Open the last session" / "Open the merged session" with `#needs-you/<title>` while that session is open here, else "Start a new session" with `#new`; on an agreed finish line with nothing at work and a session's work not merged (its diff-stat, committed or not: "invoice-csv has work that is not merged yet", `whose_move.move: "ship"`), "Open invoice-csv to ship it" with `ship: <title>`, which opens its diff, where it ships), `now`, `next`, `statements`, `finish_line` (with `ask: {question, start}` while there are no statements: "What will be true when this is done?" and the prompt's own words as a start), `people` (`[{name, role?, from: ticket \| prompt \| you, cares: [statement id], told_at, told_words}]`), `knows`, `decisions`, `work` (`[{lineage_id, title, device, state_icon, line, joined}]`; `device` only for another computer's session; `state_icon` the sessions list's state id, `asks` while it has a card, `landed` once merged; `line` "Needs you" while it has a card; a member whose session is gone says how it ended here: "Deleted: its folder is in Left over", "Closed: Recently closed can reopen it", else "Not open on any computer that answers"; a member's line changing is a `projects.changed`), `unknown`. **404** `{code: "no_project"}` for an unknown or deleted id |
| GET | `/api/projects/line?for=<lineage_id>[,…]` | `{lines: {lineage_id: null \| {id, name, statement: {id, n, of, text} \| null, behind, proposed, state, state_word, rank}}}` (`state`: the state as the list words it, without its age; `rank`: the project's place in the list, 0 first); the server side is `projects.project_line_for(row_or_card)` |
| POST | `/api/projects/make` | `{offer_id}` (a derived project's id) or `{name, sessions: [lineage_id], from_prompt?}` → the project, **201** |
| POST | `/api/projects/from-ticket` | "New project from a ticket or an epic": `{source, epic_id}` (the epic's stories become its tickets, read from the source now) or a ticket as `GET /api/tickets` lists it (`{source, id, slug, name, url}`) → the project, **201**; a ticket some project already holds answers that project. **404** `no_source`, **409** `empty_epic`, **502** `source_failed` |
| POST | `/api/project/{id}/tickets` | "Add a ticket…": `{add: {source, id, slug, name, url}}` or `{add: "SC-123"}`, or `{remove: slug}` → the project. **400** `bad_ticket` for an id it can't use |
| POST | `/api/projects/not-one` | `{offer_id}` → the list; that derived project is never shown again (an older page's "Not one") |
| POST | `/api/project/{id}/looked` | → `{ok}`: the person opened it now; its `since` counts from here. An answer-only phone may mark it; an agent is **403** `person_only` |
| POST | `/api/project/{id}/not-a-project` | → the list. A derived project is never shown again; a kept one is deleted (its sessions stay) and the groups its sessions would form are not shown either |
| POST | `/api/project/{id}/merge` | `{into: id}` → the project merged into: every session moves there and `{id}` goes. **400** `same` for itself |
| POST | `/api/project/{id}/split` | `{lineage_id, name?}` → the new project (**201**), named `name` or after the session |
| POST | `/api/project/{id}/move` | `{lineage_id, to: id \| null}` → the project; automatic joining never moves it back (`to` = the same id keeps it there) |
| POST | `/api/project/{id}/statements` | `{agree: true}` or `{edit: [{id?, text, proof_kinds}], remove: [id]}` → the project. **400** `{code: "no_proof_kind", id, n}` for a statement with no way to prove it (`merged`, `deployed`, `checked_live`, `you_said`, `test`) |
| POST | `/api/project/{id}/rename` | `{name}` → the project |
| POST | `/api/project/{id}/people` | `{set: [{name, role?, cares?}]}` → the project; stored only, nothing is sent |
| GET | `/api/project/{id}/tell?person=<name>` | What changed since that person was told: `{person, told_at, told_words, items: [{text, proof?, new, on, statement?}], draft}`. `items` are the points that became true (each with its proof) and what is in the way now; `new` is true for what changed since `told_at`, `on` (pre-ticked) for what is new and among what they care about. `draft` is two to four sentences to copy. A person's own sheet: an agent is **403** `person_only`; **404** `no_person` for a name not among the project's people |
| POST | `/api/project/{id}/told` | `{person}` → `{told_at, undo}`: they were told now (copying the draft counts). `{person, undo}` with the `undo` object sent back unchanged puts the earlier time back → `{told_at: <earlier or null>, undo: null}`; **409** `moved_on` when they were told again in between. MindFlock never sends anything |
| POST | `/api/project/{id}/delete` | → the list; the project stays deleted on every computer |
| POST | `/api/project/{id}/limit` | `{to: "" \| "ask" \| "merge" \| "all", check?, rollback?, track?}` (`""`: back to no level) → the page: how far the project's routes go without asking (below). **400** `bad_limit` for another `to`; for `"all"` while it is locked, **400** `no_production_check` (no production check) or `locked` (no rollback, or too short a track record), each with `missing: [phrase]`. The typed `check`, `rollback` and `track` are kept even then, and `to` stays as it was. A person only: an agent, a guest and an answer-only phone are **403** `person_only` |
| POST | `/api/project/{id}/go` | `{key}` → the page: a route the limit holds goes on (`limit.held[].key`). **409** `not_held` when that route is not held. A person only |
| POST | `/api/project/{id}/undo` | `{key}` → the page: takes back a merge MindFlock was making without asking while it can still be stopped (the session's lane is set back to leave, and its route asks next time). **404** `no_step`; **409** `cant_undo` for a check, or a merge that has landed ("Merged already: to take it back, revert it on the main branch."). A person only |

**When it will be done.** Every list row and the page carry `estimate`:
`{kind, short, basis, text, left_s, yours_points}`. `kind` is `days`,
`no_point` (nothing met yet: "No estimate yet: no point has been met."),
`no_finish` (no statements), `done`, or `stalled` (nothing met for 7 days:
"No estimate now: 2 of 6 points met, then nothing moved for 9 days."). The
pace is the working time per met point. The working time is the time since
the project's first session started, minus the time a card of its sessions
has waited on the person, and never less than an hour. The time left is
points left × pace. Points whose sessions hold a card count as the
person's: the estimate then says "after you answer", and the basis says how
long they have waited ("About 4 days after you answer: 2 of 6 points met in 2
days of work; 4 points have waited on you for 2 days."). `text` is
`short: basis.`, said in words: it never shows a bare date. A point with no
way to be proven is named as never counting. Tell's draft carries the same
estimate in the first person in place of its Next sentence. The rules are in
`projects_facts.estimate`, and the words in `projects_words.estimate_words` /
`estimate_told`.

**How far it goes by itself.** The page's `limit` is `{to, effective,
label, says, check, rollback, track: {clean, need}, options: [{to, label,
locked, why?}], held: [{key, title, what, why, at_words}], alone: [...]}`.
A project starts with no level (`to: ""`, "As each route says"): MindFlock
adds no stop of its own, so each route stops where its own steps say, exactly
as before limits existed. A project stored before limits reads the same, so
an update never makes a route stop where it did not. The three levels the
person can pick are `ask` ("Ask before each merge"), `merge` ("Merge, ask to
deploy": once a review stop and a checks stop passed, the route merges, then
holds before its live check), and `all` ("All the way": it also lets the
live check run, then runs the project's production check). `all` stays
locked until the project has a production check (a command that exits 0
when production is fine) and somewhere its live stop can check (Verify's
production answer is "runs" for each of the project's repositories;
anywhere else the live stop skips itself; missing: "a place to check it live
(where acme-api runs)"), a rollback command, and a track record:
`track.need` clean merges in a row (default 5, 1–50 per project). A merge is
clean when it was checked live or the person said it works, and it was
never sent back or rolled back. A send-back or a rollback starts the count
again. A project set to `all` that loses one of these goes no further than
`merge` (`effective`). A live stop that would skip itself, or did, is not a
check: under `all` the route holds for the person there (after waiting up
to 15 minutes for the merge to reach open work), and never runs the
production check on unchecked work. If the production check fails,
MindFlock runs the rollback by itself, then halts the route, which raises
the halted route's Needs you card with both results.
A held route is a card of the project ("The route waits for your go before
merging"), so the project reads Waiting on you, and the estimate counts the
wait as the person's. `alone` lists every step taken without asking, newest
first (up to 30): `{key, title, text, at_words, undo?, cant_undo?, link?}`.
The limit syncs as one field, `<id>~limit`. The decision sits in one place,
`project_limits.gate`, called by the flight driver (docs/flights.md).

**Age words come from the server's clock**, never the browser's: every list
row and the page carry `touched_words` ("just now", "6 min ago", "2 h ago",
"3 d ago"); `lede.foot` is "Written from 11 facts, 14:20 · nothing older
than 2 h", plus "· as of 3 h ago (studio-mini is off)" while a computer is
not answering; `finish_line.agreed_words` and a statement's
`unchecked_words` are day words ("today 14:20", "yesterday 09:05",
"27 Dec").

**Decisions** are kept with the project, synced (one entry each), and
kept past Your answers' 30 days (the newest 300). An answer given on a card
about the project is kept as `decisions: [{id, at, at_words, by, kind, asked,
said, why, others, statement, session}]`, newest first. `said` is the
button's words, `why` the note, `others` the other buttons, and `statement`
the point the session was on. A permission for one command is left out; an
"always" permission is kept. A taken-back answer leaves the list.

**People** come from facts: a ticket's words when Intake starts a session
for a project ("requested by Lena (finance)" → `from: "ticket"`, role
finance), the prompt a project is made from ("tell Sam when it ships" →
`from: "prompt"`), or typed on the page (`from: "you"`). Only those plain
forms count, and a weekday, a verb or a team name is never a person.
`cares` is the statements they care about; empty means all of them.

**Who may call.** A guest link: **403** `guest` on every route. A phone that
only answers: reads, every POST **403** `answer_only`. An agent's MindFlock
tools (`X-MindFlock-Agent`): read, and may propose statements (`{edit,
remove, session}`, `session` its own title) while the finish line is only
proposed and only for a project that holds its own session; everything
else, agreeing included, **403** `person_only`.

**The state word** is the first rule that applies: Done (every statement
proven and the finish line agreed), Waiting on you (any card for one of its
sessions, however old; also when every proposed point is true but nobody
agreed yet), Waiting on *name*, On track (a session works on it, or a deploy
is inside its expected time), No finish line yet (`no_finish`: nobody has
agreed what done looks like; `whose_move` is `{who: "you", move:
"finish_line", proposed: n}`, saying it or agreeing to the proposal is the
person's move, never "Stuck"), Waiting on you to start (`move: "start"`: an
agreed finish line no session was ever on), Waiting on you to send one on
it (`move: "send"`: agreed, and no open session has done anything since, for
agreeing tells no session to start), Stuck (work was going and stopped, with
no move a person can name, or a deploy past its expected time). A statement's `state` is
`true`, `open`, `false` (a later live check failed), `unchecked_since_deploy`
or `not_provable`; `missing` lists the proof still needed. Merged counts
only when nothing serving the statement is still working, waits on an
unmerged pull request or holds work not merged yet (committed on its
branch with no pull request, as a session Ready to review does; a member
whose session is closed or on a computer that is off still holds it while
its work item says unmerged, one the person deleted does not); when one
piece merged and others hold it back, `waits_on` names them and the page's
Next says so ("… Proof needed: merged; release-notes is not merged yet."),
and deployed only when every merged piece where the
project runs was deployed: one merged session never proves what others
still work towards. A repository that runs nowhere makes merged the proof,
with a note. `count.proposed` is true
until a person agrees: the page then says "4 of 6 proposed points".

**Waiting on *name*** needs a session row field that names whom it waits
on, `waiting_on: [{who, since, last_asked_at, what}]` (from a pull
request's requested reviewers or a ticket's assignee); no row carries it
yet, so the word never comes from live data, `knows.waiting_on_people` is
`false` and a page offers no "Waiting on a person" count or filter until it
is `true`.

**Joining.** Silently by certain links, worked out on every read (so
sessions on a computer that runs an older version join too): started from
the project (`project_id` in the session-create body), a worker of one of
its sessions, the same team run, pull request or branch, a ticket the
project links. By the typed prompt when the session starts, with the reason
in `work[].why`; Intake's ticket, issue, epic and pull-request starts are
matched by the ticket's text the same way. Every start through the
session-create route (Home, the top box, New) answers with `project_id`:
the project it joined, or null. A person's move is stored and never undone by automatic
joining. Offers group sessions outside any project by worker tree, team run,
pull request and branch name, then single sessions started from a prompt
(at most 8, of them at most 3 single sessions); they are asked on Projects
only, never on a decision card. Sessions in a folder MindFlock made are never
offered: received files (`…/inbox/<computer>/<transfer id>`, or a first
prompt that starts `[Files from MindFlock`) and General (`…/general/<name>`).
A person sorts them by hand; a project made from only one of those places
with no name given is called "Received files" or "General". No name, finish
line or person is ever read from a first prompt MindFlock wrote (a line
that opens with `[… MindFlock …]`), and a folder named by an id (a transfer
id, a hex id, a UUID) never names a project.

**The finish line** is proposed from the first prompt (proven by merged,
plus deployed and checked live where the project runs somewhere) only when
its first sentence is a plain order a rule turns into what will be true
("Fix the login redirect on mobile" → "The login redirect is fixed on
mobile": a known verb and a short object with no second action, pronoun or
path), or asks for something to be made better ("Make the login page load
faster" → "The login page loads faster"; "Speed up the login page" → "The
login page is faster": a known quality after a plain noun phrase); anything
else proposes nothing and the page asks `finish_line.ask` instead. A name is
that order's noun phrase ("Login redirect"; "Faster login page"), else the
repository's name alone ("shop", never "shop: <a prompt's first words>"),
and with no repository the prompt's first words, whole words only ("Find
out why the dashboard test fails"). Also from the session's first `report_result` (each claim with evidence and
each how-to-check item that already says what is true, an order turned by
the same rule, anything cut to fit dropped); it stays proposed until a
person agrees.
When the cheap model is on (`session_purpose`'s switch, rung and limits,
one call per project per 10 minutes), it may propose sharper wording, which
is dropped unless every number in it is in the prompt; everything works with
it off.

**Store and sync.** `<config dir>/projects.json` (mode 0600,
`MINDFLOCK_PROJECTS_FILE` in tests), capped at 200 projects and 40
statements each. A damaged file is set aside as `projects.json.damaged-<t>`
and the store starts empty; until a sync pass refills it, this computer
lists nothing to sync (so nothing is deleted elsewhere). It syncs as
`store:projects`, ONE ENTRY PER FIELD (`<pid>~name`, `<pid>~finish`,
`<pid>~people`, `<pid>~links`, `<pid>~made`, a member `<pid>~m~<lineage>`,
`no~<offer>`), so the newer edit of each field wins; a deleted project leaves
`gone~<pid>`, which is never taken back. When a fact has no time of its own
(a pull request reads merged), the time this computer first saw it is kept
locally (`seen`, never synced).

**Live.** Recomputed on events (a session started, closed, renamed or moved,
a turn ended, its activity, a PR's state or review, a report, a live check,
the cards, a sync), never on a timer; while nobody has a project an event
costs one `stat`. A recompute that changes a project's page emits
`projects.changed` on `WS /api/events` with `data: {"type": "projects",
"changed": [id]}`.

### Work box

The work box (`frontend/src/components/work/WorkBox.tsx`, SPEC §8.2) offers
four destinations for a typed task: Send to the session already on it, Start
a new session, Save as an idea, Schedule it…. One route says where it can go
(`backend/web/routes/work.py`); the actions go through the routes that
already do them (`POST /api/router/send`, `POST /api/flights/start` for the
new session's route, `POST /api/ideas`, `POST /api/templates`).

| Method | Path | Returns |
|---|---|---|
| POST | `/api/work/destinations` | Body `{text, place?: "top"\|"new", here?}` → `{text, lines, match, others, preselect: "send"\|"new", ask_first, idea: {auto, rule}, agent, repo?, schedule}`. Nothing is sent. `match` is the placer's pick (`null` for none): `{title, agent, activity, limited_until, how, why, confidence}`, `why` being "You named it", "Picked by a small model" or "Matched on its task's words"; `limited_until` (epoch, 0 = not) is when a session stopped at its account limit runs again. `others` lists the other sessions ("Wrong one?"), the placer's next choices first. `preselect` is `send` only for a sure match in the top box with `ask_first` off. `idea.rule` is "Kept in Your list until you start it", or with the Ideas switch on "Starts by itself when Claude is under N%". `lines` counts the non-empty lines. `agent` is the default agent; `repo` (no sure match) where a new session would start: the project the text names, else the project of `here` (the title of the session in focus; not a General one), else, when the guess has no clue, the likely project (the only one, or the one clearly used last), else the guess (`core/work_place.py`). A word match is sure only with at least two content words in common: one rare shared word is offered, never pre-selected. `schedule` is where "Schedule it…" runs: `{repo: {kind, path, name, why} \| null, folders: [{path, name}]}`; `repo` is the project the text names, else the project of `here`, else the likely project (at least the only one); `null` when none of these, and the box then asks for the folder from `folders` (the known projects, newest first). 400 for an empty text or an unknown `place`; **403** to a guest link |

### Ideas

The idea backlog: ideas the person parks for later. Each waits until it is
started, unless the person turns on "Start ideas by themselves when usage is
low" (`settings.auto`, off for a new install; SPEC §8.4.3); then they start
one at a time when there are free cycles (`backend/web/core/idea_backlog.py`,
routes in `backend/web/routes/ideas.py`; the UI is in
[web-ui.md](web-ui.md#ideas); agents add with the MCP `add_idea`). Stored in
`~/.mindflock/ideas.json` (`$MINDFLOCK_IDEAS_FILE` overrides it; atomic
writes, at most 500 ideas) as `{v: 2, ideas: [Idea], settings, auto_kept}`.
A file without `v` was saved before 1.0: its switch is read as on only when
it was not turned off and ideas were waiting (`auto_kept` then says so, for
What moved, until the person turns it off); otherwise off. An Idea is `{id,
text, repo, created, order, status, session, started_at, ended_at, note,
source, tried_at, route}`: `route` is the route it starts on (a saved
route's id or a lane route's; `""` = Just the agent); `status` is `waiting`, `started`, `done` or `dropped`;
`repo` is a folder, `""` to guess one from the text when it starts
(`core.repo_guess`, else General); `order` puts the waiting ones in line
(lowest first); `session` is the session's title once started; `source` is
`person` or the session that added it; `tried_at` the last automatic start
that failed (the picker skips that idea for 30 minutes). `text` is capped at
4000 characters.

**The picker** (`idea_backlog.run_loop`, started by the server's lifespan,
off under pytest) looks every 60 s and starts AT MOST ONE idea per pass, the
top waiting one, when all of these hold: `settings.auto` is on (off by
default);
this device runs automation (a group's automation device; a lone device
always); fewer than `settings.max_running` (default 1) backlog sessions are
still busy (working, asking, at a limit, inside their first 3 minutes, or
waiting in the launch gate; an idle one does not count); no session is at a
usage limit (a Claude session at its limit on a pool account only takes
that account out of the figure); the reading of the account the idea will
run on is known and its 5-hour window is under `settings.session_limit` %
(default 50) and its week under `settings.weekly_limit` % (default 80); and
the launch gate has room (its `capacity().room` is not 0) and memory is not
critical. Nothing picks an idea's account from the pool yet: it starts on
the default profile, else the agent's own login
(`idea_backlog.launch_account`), so that account's own reading decides, not
the pool's. Only when that account is not in the Claude pool (an API-key
profile, an own login not signed in) does the pool's figure decide. The
figure (`idea_backlog.pool_figure`, see [accounts.md](accounts.md#what-ideas-scheduled-runs-and-the-work-box-read))
is, per window, the sum of the percents of the Claude accounts automatic
work may use now, over how many of them have a reading: kept, left-out,
signed-out and out accounts are not counted, and an account without a
reading neither helps nor blocks. The readings are the ones `/api/usage`
serves under `pools`, read from files and never fetched by the picker;
without a pool it is the machine's cached reading. No reading means
"unknown" and nothing starts. The decision is the pure
`idea_backlog.plan_tick`, and its reason is the list's `status_line`.

A start goes through `core.session_create` with the person's default agent
(the picker's through the launch gate, like a scheduled start; Start now
directly), titled from the idea's words, with the prompt *"From your idea
backlog. Explore it, build it on this branch, commit; don't push or open a
PR."* followed by the idea, with `from: "idea"` and the idea's route as
`plan` (the one start path, SPEC §8.5). When that session is gone (closed or deleted)
the idea is marked done on the next pass; this also catches up after a
restart.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/ideas` | `{ideas: [Idea + session_open], settings, status_line, ready, rule, running, usage: {five_hour, weekly, pool?, launch?}, auto_kept}` — started first, then waiting in line, then done and dropped. `status_line`: why it is or isn't picking up right now (*"Waiting: the 5-hour window is 72% used (limit 50%)."*, *"Waiting: every Claude account ideas may use is at its limit; Personal is back at 3:40 pm."*, *"Ready: the next idea starts within a minute."*); `rule`: the thresholds in one line; `usage` is the pool's figure (for display), and with a pool `pool: {counted, unknown, out, unfree: [[label, why]], back_at}` names the accounts in each group and `launch: {id, label, five_hour, weekly}` is the reading of the pool account ideas start on, the one the decision reads (*"Waiting: ideas start on Personal, which is at its limit; it's back at 3:40 pm."*); `session_open`: the idea's session is open on this machine; `auto_kept`: the switch is on only because the backlog predates 1.0 |
| POST | `/api/ideas` | Body `{text}` or `{texts: [str]}`, plus `repo?`, `session?` (who added it), `route?` → **201** `{ideas: [Idea]}`, added at the bottom of the line. 400: empty text, too long, a full backlog |
| PATCH | `/api/ideas/{id}` | Body `{text?, repo?, note?, status?, route?}` → `{idea}`. `route`: the route it starts on (`""` or `"none"` = Just the agent). `status`: `waiting` (back in line at the bottom; clears its session), `done`, `dropped`. 400 for anything else or an empty body, 404 when it is gone |
| DELETE | `/api/ideas/{id}` | `{ok: true}`; 404 when it is gone |
| POST | `/api/ideas/reorder` | Body `{ids: [id]}` → `{ideas}`: those waiting ideas first, in that order; the rest keep theirs after them. 400 for an id that is not waiting |
| POST | `/api/ideas/{id}/start` | Start now, body `{route?}` (another route for this start only; the idea keeps its own) → **202** `{idea, session, create}`; no free-cycles check (the person asked). 409 when it is not waiting; the create's own error otherwise (the idea goes back in line with a note) |
| POST | `/api/ideas/{id}/done` | `{idea}` with `status: "done"` (idempotent) |
| GET | `/api/ideas/settings` | `{auto, session_limit, weekly_limit, max_running}` |
| PUT | `/api/ideas/settings` | Any of those → the settings. 400: an unknown key, `auto` not a boolean, a limit outside 1–100, `max_running` outside 1–10 |

Every change emits `ideas.changed` on the event bus (`data.what`: `added`,
`edited`, `deleted`, `reordered`, `started`, `done`, `settings`). Every route
answers **403** `{code: "guest"}` to a guest link.

### Guided workflow (commit → push → PR → merge)

Commit and push are pure git: they run in the session's own shell against the
remote the repo already has, **SSH or HTTPS, used verbatim**, with the user's
own git credentials. The GitHub CLI is not involved and no remote URL is ever
rewritten. Only the two PR endpoints need to reach the GitHub API, and each
resolves a credential in the same order — `gh` (when installed *and*
authenticated) → the REST API with a token
(`backend.ticket_ingestion.github_auth.resolve_token`) → a browser URL. There is
no response whose only content is "gh is not installed".

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/instances/{title}/commit` | Body `{message}`. Runs `git add -A` + `git commit` **in the session's shell tmux** (watch pre-commit hooks in the Terminal tab), retrying up to 5× when hooks auto-fix files. Works for every session type (plain, in-place, provisioned). Writes `.mindflock_commit_status` (exit code) and `.mindflock_commit_msg` (reused on empty re-commit). | **Zones warn a person's own window:** for a session not spawned by an agent (no `spawned`, no `parent`), a commit whose uncommitted changes (untracked included) fall inside a red zone or outside a green one answers **409** `{error, red_zone_breaches: [{path, pattern, zone_id, kind}], zone_warning: true}` without committing; re-POST with `proceed_anyway: true` to commit anyway. Agents' sessions are never warned here (the guard stops their edits).
| GET | `/api/instances/{title}/commit-message` | `{message}` — the message of a commit the pre-commit hooks blocked, so the Commit dialog can offer it back instead of making you retype it. Reads `.mindflock_commit_msg` (the file `git commit -F` uses), but **only when `.mindflock_commit_status` records a non-zero exit** — the same condition that raises the `interrupt` stage. Absent or successful status → `{"message": ""}`, since a committed message pre-filled into the next commit is worse than an empty box. 404 unknown title, 409 workspace not ready |
| GET | `/api/instances/{title}/ship-status` | The commit/push facts a caller of the fire-and-forget `/commit` and `/push-branch` polls to learn whether its step finished (the MindFlock MCP's `ship_session` does) → `{title, now, branch, base, head_sha, upstream_sha, pushed, dirty, beyond_base, committing, commit_rc, commit_at, has_origin, failed_step, failed_hook, failed_output, shell_tail?}`. `commit_rc` / `commit_at` are the exit status in `.mindflock_commit_status` and its mtime: the commit one-liner deletes the file first and writes it last, so a `commit_at` older than the moment you posted the commit is a previous attempt's. `committing` is the commit lock as the stage pill reads it. `upstream_sha` is the LOCAL `refs/remotes/origin/<branch>` (which a successful `git push -u` updates), so `pushed` (`head_sha == upstream_sha`) costs no network. `failed_step` / `failed_hook` / `failed_output` only for a non-zero `commit_rc` with no commit running (else null); `failed_output` is the failed hook's own section of the shell pane — its `- hook id:` block to the next hook, ANSI and `` ` $ ; \ ' `` stripped, ≤ 25 lines (head 5 + tail 20 with a `… N lines …` marker) and ≤ 1500 chars, the text Fast-track's failure note quotes. `?tail=N` (≤ 200) adds the last `N` lines of the session's shell pane (≤ 6000 chars), where a failed hook or a refused push says why. 404 unknown title, 409 workspace not ready |
| POST | `/api/instances/{title}/push-branch` | `GIT_TERMINAL_PROMPT=0 git push --no-verify --no-follow-tags --recurse-submodules=no -u origin HEAD` in the shell (hooks already ran on commit; prompts off, so a missing HTTPS credential fails at once). Its output is tee'd to `mindflock_push.log` in the worktree's private git dir; when it shows a missing sign-in, SSH key or git identity the push watcher emits `session.push_failed` `{reason, message, fix, detail}` once. **O3 soft gate:** when the repo's `.mindflock.toml` declares `check_command` and no check run passed against the current HEAD, returns `409 {error, check_required: true, check}`; re-POST with body `{"force": true}` to push anyway. **Red-zone gate** (checked first): a file inside an enforced red zone — or, while a green scope exists, outside it (not a companion, not an exemption still at its recorded blob) — committed between the fork point and `HEAD` returns `409 {error: "red zone breached: <path> (<pattern>)" | "outside green zone: <path>", red_zone_breaches: [{path, pattern, zone_id, kind}]}`; re-POST with `{"override_red_zones": true}` to push anyway (carry `force` too if the check gate also applies). See [Code map & red zones](#code-map--red-zones). **Divergence check** (every session, after the gates): `git fetch origin <branch>` (bounded, 20 s; fails open when offline or the branch isn't on origin yet), and when `origin/<branch>` has commits `HEAD` lacks, `409 {error: "<branch> moved on origin: N new commit(s) by <authors>", behind: N, authors: [...], remote, branch, diverged: true}` instead of a push git would reject. Never a force-push: the way out is `/rebase-remote`. |
| POST | `/api/instances/{title}/rebase-remote` | Body `{remote?}` (default `origin`; must be a remote of the worktree). The remote branch is fetched first and the worktree kept as it is before anything is written (judge 18: `holding.keep_rewrite`; an ignored file the remote now tracks, untracked files and the branch's old commits go under Commits kept), then `git rebase --no-autostash <the fetched commit>` in the worktree, on the checked-out branch — onto exactly the commit kept against, never `git pull`, whose second fetch could bring commits the keep never saw (judge 19, B4) → `200 {ok, head, behind, row, kept?, kept_words?}`; when the keep can't be made, `409 {error: "… couldn't be kept … nothing was changed", kept_failed: true}` and nothing runs. On a conflict the rebase is **aborted**, the tree is compared with the keep and what the abort changed is put back (`put_back: [paths]`; the error says so) — `HEAD` and the tree are then exactly as before — and the answer is `409 {error, conflicts: [paths], remote, branch}` so the person or the agent resolves it by hand; if something still differs the error names it and where its copy is kept, `changed: [paths]`, and never says "nothing changed". A file saved while the rebase ran (bytes in neither `HEAD` nor the fetched commit) is kept first, as it is, in a second commit on top of the keep, before the put-back writes the old bytes back (judge 19, B5): `newer: {ref, paths}`, and the error says "notes.txt was saved while the rebase ran: those bytes are kept under Commits kept (<ref>) …" instead of "nothing changed"; when that keep can't be made the file is left as it is and counted in `changed`. `409` for uncommitted tracked changes (`dirty: true`), a rebase already in progress, or a detached HEAD; `400 unknown remote`; `502` when git failed otherwise (offline). Never pushes. |
| GET | `/api/instances/{title}/branches` | `{branches, current, default}` — the branch list backing the **Open PR** dialog's base picker. `branches` are `origin`'s remote heads (falling back to local heads when origin is unreachable, so it's never blank); `current` is the session's own branch (never a valid PR target); `default` is the pre-selected base (the repo's `repository.repo_branches` block → `repository.pr_base_branch` if this repository has that branch → the session's fork base if it has that → the repository's default branch → `main`/`master`; `backend/repo_base.py`), with `why` ("main · the repository's default"), `note` ("Using main: this repository has no staging branch" when a configured branch was passed over, else `""`) and `error` (the plain sentence when nothing resolved, else `""`). 404 unknown title, 409 workspace not ready |
| POST | `/api/instances/{title}/make-pr` | Opens a PR → `{ok: true, url}` (or `note: "PR already open"`), plus `base_note` ("Using main: this repository has no staging branch") when no base was sent and the configured one was passed over because this repository lacks it. With no base sent and nothing resolving, **409** `{error}` — a plain sentence naming the remedy, never a git message. Three tiers, in order: `gh pr create --base <base> --fill` when `gh` is installed **and** authenticated; else the GitHub REST API with a token from the usual resolution chain; else **`200 {ok: false, compare_url}`** — a prefilled compare URL the UI opens in the browser, plus the remedy sentence "add a GitHub token in Settings → Connections → GitHub → Connect, or install the GitHub CLI". A missing `gh` is never an error status. The UI's Make-PR dialog collects `<base>` from the branch picker above (and the frontend remembers the last base per repo — `prBaseByRepo` in `localStorage`); an omitted base falls back to the session's base branch. Same **red-zone gate** as push-branch, over `<base>...origin/<branch>` when that ref exists (the pushed branch is what the PR carries, diffed the way the forge diffs it — so upstream merges never read as breaches; `fork..origin/<branch>` when no base ref resolves), else `fork..HEAD`; `override_red_zones: true` in the body overrides. Optional `title` / `body` (strings, capped at 256 / 60000 chars) replace the commit-derived title / body on both the gh rung (then `--title … --body …`, the other half filled from the commits as `--fill` would) and the REST rung; 400 when either is not a string. The MindFlock MCP's `ship_session` sends a worker's `report_result` summary as the body |
| POST | `/api/instances/{title}/merge-pr` | Merges the branch's PR, same three tiers: `gh pr merge <branch> --merge`; else the REST API with a token — success answers `{ok: true, base}`, the branch it merged into (the UI's *Merged <name> into <base>*); else **`200 {ok: false, pr_url}`** so the UI can send you to the PR page to merge it yourself. Optional body `{override_red_zones}` — the same red-zone gate as make-pr (409 + `red_zone_breaches`). Fast-track never sends the override, so a chain halts on a breach with the error as its reason |
| POST · DELETE | `/api/instances/{title}/fast-track` | ⏩ **arm / disarm Fast-track** for this session: carry it to `depth` (`commit`, `push`, `pr`, `merge`; default from Settings → Projects & git) and stop. Arm-and-*wait* — pressing it while the agent is still working records the target and lets the driver act once the agent is verifiably done, rather than committing a half-written tree. Body `{depth?, message?, base?}`. **An omitted `message` inherits the previously armed one along with its `message_auto` placeholder flag** — an intake-armed run carries the ticket / PR / issue name, and re-arming used to overwrite that with a generated *"Work on `<slug>`"*; carrying the flag across is what stops a re-arm from freezing a placeholder into the commit. With no message anywhere, a *pending* on-disk one from a blocked commit is adopted (the rule `GET /commit-message` applies), else a default subject is generated from the tree and marked a placeholder. Every placeholder is replaced at commit time by a message written from the final diff (see [web-ui.md](web-ui.md#incoming-work)); a message a human typed never is. → `{ok: true, autopilot}`, the authoritative record, so the client settles its toggle without a follow-up read (arming touches a JSON file and does no PR lookup — the press must not wait on the network). 400 unknown depth or the `agent` rung (that one is for intake, where the session does not exist yet), 404 unknown title, 409 workspace not ready. `by` (`"agent:<title>"`, sent by the MCP's `set_autopilot`) records who chose the lane; anything else is the user. **The alias never lowers a guard**: an "ask first" someone chose stays on (unticking it is a `/lane` call). The same refusals as `/lane` (copy window, a group's lead or one-for-all member — 409; a paused group's member — 409 `held`). DELETE stops the driver taking the *next* step — anything already typed into the shell keeps running → `{ok, stopped}`. The row's `autopilot` block carries `fix_output`: the failed pre-commit hook's output a hand-off quoted to the agent (as `failed_output` on `/ship-status`), `""` once the fix turn is over or the run finishes; and `at` (epoch s), when the record last changed: a run that halted or finished is said on the session ("Pushed · PR not opened: <why>", "PR #12 opened") until its agent's state changes after it |
| POST | `/api/instances/{title}/lane` | **Set the Fast-track target**: body `{lane: "leave"\|"commit"\|"push"\|"pr"\|"merge", ask_first?: bool, message?, base?}` → `{ok: true, lane, autopilot}`. The target is carried out by Fast-track — this is `/fast-track` with the lane vocabulary (`/fast-track` stays as its compatible alias; both go through `core/lanes.py`). `leave` disarms and answers `lane: null`. `ask_first` holds the run one rung short of its first outward step — a Commit target stops when the agent is done, a Push / Open PR / Merge target once it has committed — and the session then waits in the bell for your go (`ship-now`). 400 unknown lane or a non-boolean `ask_first`, 404 unknown title, **409 workspace not ready** while the session is still loading (retry). **409** `{error, shared_with}` on an in-place session whose folder another live session shares; **409** `{error, driver}` on a **copy window** whose branch another window drives (a record or a group; `leave` is always allowed — it only disarms), and on a group's **lead** (it ships once, through the release) or a **one-for-all member** (its work is the group's one PR). A member of an each-their-own group: the lane and `ask_first` are recorded on its task (every re-arm keeps them); while the group is **paused** nothing is armed — `{ok: true, held: true, lane, autopilot}`, armed on resume. Rows carry `lane: {target, ask_first, owner, by}` (`by`: `user` or `agent:<title>`) |
| POST | `/api/instances/{title}/ship-now` | **Ship what is there now** — the bell's Commit / Open PR on an ask-first fast-track, and "take what's there now": arms the target (`{lane}` — the UI sends the target the row showed — else the session's own record) without "ask first" and **without the 30 s idle dwell**, under this server's lease so the driver acts on its next pass. **Never the Settings fast-track rung**: a session with no fast-track of its own is refused (409 `this session has no fast-track of its own`). `{commit_message}` (the approval card's edited message) is committed as written. → `{ok: true, lane, autopilot}`. **409** `{error, activity}` while the agent is working (`the agent is mid-turn — stop it first`), on a dialog, or at its usage limit; **409** on a copy session (`{driver}`), a team run's lead, a one-for-all member, or a paused team run's member; 400 when the target ships nothing (`leave`); 404 unknown title |
| POST | `/api/instances/{title}/reset-stage` | ↺ **back to idle** — pins this session's guided ladder back to its start on a clean branch, so the header stops insisting on Push / Open PR / Merge while you keep working on the same branch. **Nothing git-facing happens**: no reset, no revert, no PR close, and the published `stage` is untouched — the pin (`backend/web/core/stage_reset.py`) rides the row as `stage_reset` and only the UI ladder reads it. It releases itself when the worktree moves (dirty tree or new commit), never on the stage label. Also takes down the finished cycle's leftovers: a **halted** fast-track record (a live chain is left strictly alone) and a **stale** verification result (a current failure is never touched — the push gate reads it). → `{ok: true, pinned, dirty, cleared[], row}`, where `row` is the recomputed session row so the presser's window flips now rather than on the next tick, and `pinned` is `false` on an already-dirty tree (that ladder is at its start already). 404 unknown title, 409 workspace not ready |

### PR checks and PR watch

A session's open pull request check by check, the two prompts built from it,
and the PR watch (`backend/web/core/pr_checks.py`, `pr_watch.py`). GitHub is
reached with the one token chain the PR buttons use (Settings →
`$GH_TOKEN`/`$GITHUB_TOKEN` → `gh auth token` → config.toml); with none, the
document says why instead of failing. Reading a job log needs the token's
`actions: read`. A `<device>::<title>` row is 409, an unknown title 404.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/pr-checks` | `?force=1` skips the cache (still at most once per 5 s). → `{title, branch, pr: {number, url, state, head, base, author} \| null, head_sha, checks: [row], summary: {verdict, total, failed, pending, passed, skipped}, comments: {unresolved, error} \| null, conflicts: [path], next_step: {step, label, why}, watch, why, rate_limited_until, fetched_at}`. A row is `{id, kind: "check"\|"status", name, state: "failed"\|"pending"\|"passed"\|"skipped", conclusion, seconds, url, app, job_id, summary}`, failed first; both the Checks API and the commit Status API are read, so `verdict` is the one `merge_state.checks` carries. `comments` (open PRs only) counts the unresolved, not-outdated review threads without the PR author's own comments (GraphQL, the PR monitor's read), and lists the first 5 as `threads: [{path, line, url, author, text}]` (`text` the first comment, at most 160 characters); `unresolved: null` with `error` when they couldn't be read. `next_step.step` is one of `none`, `wait`, `resolve_conflicts`, `fix_commit`, `commit`, `add_remote`, `pull`, `push`, `open_pr`, `update_branch`, `fix_checks`, `resolve_comments`, `merge`, `done` (`pr_checks.next_step`, a pure function of the row plus these facts). `why` is set when the checks could not be read at all (no remote, no token, GitHub's own error); `rate_limited_until` (epoch) while GitHub's rate limit holds — the last good answer is served meanwhile. Rows are cached 15 s while a check runs, 2 min once all finished; review threads 2 min |
| GET | `/api/instances/{title}/pr-checks/log` | `?id=<row id>` → `{id, tail, error}`: the end of that check's GitHub Actions job log — the last 100 lines, timestamps stripped, the window ending 3 lines after the last `##[error]` marker, at most 6,000 characters, from a download of the log's last 256 KiB only. Only an id among the PR's current rows is read (404 otherwise); a check from another CI app answers `error` and no tail. Finished jobs' tails are cached |
| POST | `/api/instances/{title}/pr-checks/fix` | **Fix checks**: builds a prompt from the first 5 failed checks — each name, conclusion, duration, link and log tail (or the check's own summary when it has no log), the log quoted as data (`backend/untrusted_text.fence`) — and puts it on the session's prompt queue, delivered when the agent is idle → `{queued, id, pending, held, checks, chars}`. `held: true` when the session's queue is paused or held (the prompt waits there). 400 when the session has no open PR or nothing is failing |
| POST | `/api/instances/{title}/pr-comments/resolve` | **Resolve comments**: the same from the unresolved review threads (file:line, link, each comment quoted as data; at most 20 threads, 3,000 characters a comment) → `{queued, id, pending, held, threads, chars}`. 400 with no open PR, no unresolved thread, or when they couldn't be read |
| GET | `/api/instances/{title}/pr-watch` | → `{mode: "off"\|"once"\|"standing", events, since, until, by, notes: [{at, key, text}], parked, now: {stage, pr_url, checks, merge_state}}`. `notes` are the last 10 delivered, `parked` counts notes waiting for a paused queue |
| POST | `/api/instances/{title}/pr-watch` | Body `{mode, events?, minutes?, by?}` → the same document. `once`: the first change is delivered, then the watch ends; with no change by `minutes` (default 120) a last note says so. `standing`: every change until `off` (no deadline unless `minutes`). `events` ⊆ `ci`, `conflict`, `merged`, `closed`, `review` (default all). 400 on a bad mode, event or `minutes` (1–10080) |

**What the watch reports, and how.** Off by default for every session. It
polls nothing itself: `merged` / `closed` and `review` come from the
`session.pr_state_changed` / `session.pr_review_changed` events the stage
probe already emits; `ci` (every check on the head finished: passed, or
something failed — a running check is not a result) and `conflict` (GitHub's
`mergeable_state` is `dirty`) come from the `merge_state` the instances tick
already publishes on rows at the `pr` stage, looked at every 10 s. A head
must have been seen for 25 s before its CI result counts, because
`merge_state` is cached for 20 s and can still carry the previous head's
verdict right after a push. Each note is one line starting `[MindFlock PR
watch]`, put FIRST on the session's prompt queue so it is delivered at the
next idle, never inside a turn; a queue its owner paused with prompts in it,
or one a worker order holds, is never switched on by a note — the note waits
(`parked`) until the queue runs. Every event has a key (`ci:<sha>:<verdict>`,
`conflict:<sha>`, `pr:<n>:<state>`, `review:<n>:<verdict>`) delivered once
(the last two again only after 10 min). Arming records the current CI and
conflict state without a note, so only changes are reported; `now` says
where things stand. A CI failure note names the failing checks (one cached
read). Stored in `~/.mindflock/pr_watch.json` (`$MINDFLOCK_PR_WATCH_FILE`).

### Assigned tickets, PR auto-review + issue handling

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/tickets` | Assigned tickets on the configured ticketing sources, each annotated with auto-ingest eligibility → `{tickets, sources, source_labels, buckets, done_buckets, ingest_states, errors[], stale, source_status}` (`source_status`: `{<source key>: {connect_error, last_test_ok, last_test_at}}` for EVERY configured ticket source, read fresh per request even when the listing is cached — `connect_error` is `"can't connect — <reason>"` or `null`: the listing's own error for that source, else, for a source the (cached) listing has not reached yet, its stored Test verdict's message when that test failed; a source the listing reached cleanly is `null` whatever an older Test said. Show it as the source's empty state instead of "No tickets are assigned to you". `last_test_ok` (`true`/`false`, `null` = never tested) and `last_test_at` (ISO, or `null`) restate the source's stored `last_test`; per ticket: `source`, `source_label`, `bucket`, `eligible`, `reasons`, `has_session`, and `elsewhere` `{device, label, kind}` when another of the user's paired devices already holds it — that row gets a *running on <device>* reason first and `eligible: false`; see `/api/tickets/claims`; and `claimed_by` `{name, why: "label"\|"started"}` when the TRACKER says a teammate is on it — assigned to someone else and labelled `<claim_label>:working`, or in a started state — with *<name> is on this* as the first reason and `eligible: false`; and, on a source with several repos, `route` `{repos, reason, method, summary, repo_url, choices}` — the repo(s) the ticket goes to and why, a repo picked on the row (`method: "manual"`), else the recorded decision or what its labels/title say, `method: "pending"` when only the start-time model question can decide; `choices` `[{name, url}]` is every repo of the source, for the row's **Repo** picker — see [ingestion-pipeline.md](ingestion-pipeline.md#a-source-spanning-several-repos)). The list is grouped by **source** and then by workflow-state bucket, so `source_labels` maps the key of EVERY configured source → its display label — including sources that returned nothing and ones that landed in `errors[]`, which deriving labels from the ticket rows alone would make vanish (`sources` is the subset that answered). The slowest of the three panel fan-outs (~3 s: one provider search per source + a `git ls-remote` per repo); per-source failures come back in `errors[]` rather than failing the call. Powers Incoming work → **Tickets** → **Assigned tickets** |
| POST | `/api/tickets/start` | Body `{source, id, agent?, repo?, plan?}` — `plan` (a flight plan id, optional) picks the flight the started session flies; without it the server resolves one — a per-start `depth`, then the source's `plan` setting, then the built-in cut at the source's depth, else none (docs/ingestion-pipeline.md *Which flight a started item flies*) — and arms it on the session title before the session exists, in place of the autopilot depth (kept only for a plan without ship steps); a failed launch cancels it. 400 an unknown `plan` (checked before anything is claimed). `repo` (a source with several repos only): start in this repo — its URL or short name, one of the source's — instead of routing; recorded as the ticket's route (`method: "manual"`, *picked on the row*), which outranks label/title routing from then on. 400 a non-string `repo`, a one-repo source, or a repo the source doesn't have (checked before anything is claimed). The rest: force-start a coding session for one ticket, bypassing the auto-ingest filters. `agent` is the coding CLI for **this one launch** (the picker beside **Begin work**) and outranks the source's own; omit it — or send `""` — to use the configured chain (the source's Agent CLI, then `[mindflock].agent`, then the app default). 400 missing `source`/`id` or an `agent` no provider answers to, 404 ticket gone, 409 a session for it already exists — here, or on another paired device (`elsewhere` in the body names it) — or the tracker says a teammate is on it: `{error: "<title>: <name> is on this", title, claimed_by: {kind: "tracker", name, why, source}, override: "override_claim"}`. Re-POST with `override_claim: true` to start it anyway — the owner only: 403 for an agent-spawned start (`parent`/`spawned`) or a caller without what owner settings need (`auth.may_configure`). A started ticket is mirrored into the tracker (assigned when unassigned, labelled `<claim_label>:working`; the label comes off when the session closes or its PR merges). **Agent-spawned starts** (the MindFlock MCP's `spawn_ticket_session`) add `{parent?, spawned?, report_back?, note?, depth?}`: `parent` must be a live session (400) that is not over budget (409 `budget_locked`); `spawned` and `report_back` are strict booleans (400); `note` (≤ 4000 chars) is appended to the ticket prompt under *Note from session `<parent>`*; `report_back` appends the MCP's report-back footer when there is a parent and the agent tools are on (a CLI without the MCP gets the form naming `mindflock agent report_result`, run from its shell). The spawn limits (`MINDFLOCK_MAX_CHILDREN`, `MINDFLOCK_MAX_SPAWN_DEPTH`, `MINDFLOCK_MAX_SPAWNED`) are checked before the 202 (409 naming the knob) and again under the registry lock when the launch claims the title; a refusal there (or any other launch failure) is readable from `GET /api/create_failures`. The pending row and the launched session carry `parent` / `spawned`. Such a start answers `202 {started, title, branch, program, parent, spawned, report_back, reason?}` (`reason` says why a requested footer was not added); a start without these fields answers the plain `{started, title}`. An agent-spawned start (`spawned`) outside a team run asks the launch gate ([session-engine.md](session-engine.md#launch-gate)) like `POST /api/instances`: when it has to wait the 202 also carries `{queued: true, status: "queued: waiting for memory", memory_reason, position, waiting_for_memory}`, the pending row says *Waits · memory*, and the launch waits for the queue to let it go (cancelling it there records `cancelled while waiting for memory` in `GET /api/create_failures`). A full queue is **409** `{memory_queue_full: true}`. Incoming work panel starts and team-run tasks are never queued **Start right:** with `title` (Begin work sends the ticket's name) and none of the chosen overrides (`agent`, `depth`, `effort`, `repo`, `override_claim`, `parent`, `spawned`), the title is sized; a feature (or `way: "full"`, or `plan: "builtin:startright"`) is not started here but put in Home's thread as a ticket part with the offer and the interview, answering `202 {started: false, home, size, why, words}`. `way: "just"` (or `auto`, the default, on a small one) starts it as before. 400 for another `way`. `extra_prompt` (a string, ≤ 8000 chars) is added after the ticket's own prompt (Start right's notes)  |
| GET | `/api/tickets/claims` | The tickets THIS device holds, for the user's other devices (`backend.web.core.fleet_claims`) → `{device, person, claims: {<slug>: {kind, since, person}}}` (`person`: the session's stamped person, else the device's own; a device from before people sends none and its claims read as `""`). `kind` is `session` (a live ticket session), `starting` (a launch not yet registered), `in_flight` (an ingestion-ledger marker under 2 h old with no session yet) or `reserved` (a team run's queued ticket, held regardless of age). Every start path asks the connected devices first, over the remote-control pairing: Begin work (409), the ingestion pipeline (backs off), team runs (left out with a warning) and the MCP's `list_tickets startable_only`. A device without this route is read from its session list; an unreachable one holds nothing |
| GET | `/api/tickets/fleet-holder?slug=&since=` | `{holder, reason}` — which other device holds `slug` (`holder: null` when none), asked fresh of every connected device. The ingestion pipeline's pre-launch check, asked of its own server after writing its `in_flight` marker: with `since` (that marker's epoch) a peer's `session`/`starting` always wins but a peer's marker wins only when it is older (device key breaks an exact tie), so of two devices racing for one ticket exactly one backs off. 403 for a request relayed by another device (one hop only) |
| POST | `/api/tickets/merge` | Body `{source, from, into}` — fold the duplicate ticket `from` into `into` on the same source and **delete `from` in the tracker** (Incoming work → Tickets → **Merge into…**). Everything `from` has — description, acceptance criteria, comments and attached files — is appended to `into`'s description, an audit comment on `into` records where it came from, and only then is `from` deleted. The order is the contract, not an implementation detail: a failure at the append leaves BOTH tickets untouched, and a failure at the delete leaves a duplicated ticket rather than an erased one — so `deleted` and `delete_error` come back in a **200** body instead of as a 5xx, because by then almost everything did happen and a 5xx would say nothing had. → `{from, into, comments_copied, attachments_moved[], attachments_failed[], attachments_linked[], comment_error, deleted, delete_error}`; `attachments_linked` is the honest answer for a provider whose uploads outlive the ticket (GitHub, Linear) — nothing moved because nothing had to. Same source only: files cannot follow a ticket into another tracker and the survivor keeps its own queue's repo and agent. Needs an adapter that implements the provider writes (`TicketProvider.can_merge` — Shortcut, Jira, Linear, GitHub Issues; Asana implements no *merge* writes, so its rows never offer the control — it can still file a new ticket via `/api/tickets/compose` — which `GET /api/tickets` reports per row as `merge_ready`). Deleting a GitHub issue is the one that can refuse on permissions: it needs the GraphQL `deleteIssue` mutation and repo admin rights. 400 missing ids, the same ticket twice, or a provider that cannot merge; 404 no such source; 502 the tracker refused the FIRST write, with nothing changed |
| GET | `/api/tickets/sources` | `{sources[], ingest_on}` — every configured ticketing source with whether a ticket can be **filed into** it (`{key, label, provider, can_create, blocker}`). Powers the source picker in **New → Ticket**. Sources that cannot accept one are listed too, with `blocker` naming the field to set (a Jira source with no project key, a Linear source that names no team in a multi-team workspace), because "Jira isn't in the list" and "this Jira source needs a project" are different problems and only one is the user's to fix. Contacts no provider — `TicketProvider.create_blocker` is contracted offline — so opening the dialog costs no API calls. `ingest_on` is whether ticket ingestion is running at all, i.e. whether filing will also eventually start a session |
| POST | `/api/tickets/compose` | Body `{source, text}` — draft a ticket from one sentence and **file it on the tracker**, returning the link (**New → Ticket**). → `{source, source_label, provider, id, slug, name, url, description, criteria[]}`. The model writes a title, a description and acceptance criteria; the description is normalized to paragraphs + one `## Acceptance Criteria` heading + `-` bullets, which is the grammar `parse_acceptance_criteria` mines back out on ingestion and the only grammar Jira's ADF translator understands. The ticket is filed into the state the source already ingests from and assigned to its configured member, so it lands where the board (and the poller) is looking. **There is deliberately no route that takes ticket fields**: the tracker already has a form, and describing the work is the only thing MindFlock can do here that it cannot. Needs an adapter with `TicketProvider.can_create` (all five: GitHub Issues, Shortcut, Jira, Linear, Asana). 400 no source, an empty sentence, or one that is only an answer-format instruction; 404 no such source; 502 the source is blocked, the CLI could not draft, or the tracker refused — a 502 raised **after** the model turn carries `draft` (`{name, description, criteria}`) so a retry costs a button press rather than another ~25 s |
| GET | `/api/github/prs` | Open PRs on the watched repos, each annotated with why auto-review did / didn't pick it up. **Every** open non-draft PR is listed, whatever it targets: a PR into a branch its repo isn't watching comes back with the skip reason `targets X, not the watched base (Y)` instead of being filtered out server-side, so the row is visible and still force-reviewable (the auto monitor, which asks GitHub only for the watched base, would never see it). The watched base is per repo — `github.repo_settings[repo].base_branch`, else the tab-wide `github.base_branch` |
| POST | `/api/github/prs/review` | Body `{repo, number, agent?, depth?, effort?, plan?}` — force-start a review session for one open PR (**Begin review** in Incoming work → Pull requests), bypassing the auto filters, a non-matching base included. The body of the launch is `core.pr_review.launch` (shared with `POST /api/flights/start`). `plan` (a flight plan id, optional) picks the flight the started session flies; without it the server resolves one — a per-start `depth`, then the source's `plan` setting, then the built-in cut at the source's depth, else none (docs/ingestion-pipeline.md *Which flight a started item flies*) — and arms it on the session title before the session exists, in place of the autopilot depth (kept only for a plan without ship steps); a failed launch cancels it. 400 an unknown `plan` (checked before anything is claimed). The repo's setting is `github.repo_settings[repo].plan`. `agent` is this launch's coding CLI and outranks the repo card's; blank falls through to the same chain the monitor uses (`github.repo_settings[repo].agent` → `github.agent` → `[mindflock].agent` → the app default). 400 bad `owner/name`/number or an unknown `agent`, 404 no such open PR, 409 a session for it already exists |
| GET | `/api/github/issues` | Open issues on the issue-handling repos (`github.issue_repos`), each annotated with auto-handling eligibility (`eligible`, `reasons`, `has_session`). PRs filtered out. Powers Incoming work → **Issues** |
| POST | `/api/github/issues/start` | Body `{repo, number, agent?, depth?, effort?, plan?}` — force-start a coding session for one open issue on a fresh branch, bypassing the age / already-handled filters. The body of the launch is `core.issue_start.launch` (shared with `POST /api/flights/start`). `plan` (a flight plan id, optional) picks the flight the started session flies; without it the server resolves one — a per-start `depth`, then the source's `plan` setting, then the built-in cut at the source's depth, else none (docs/ingestion-pipeline.md *Which flight a started item flies*) — and arms it on the session title before the session exists, in place of the autopilot depth (kept only for a plan without ship steps); a failed launch cancels it. 400 an unknown `plan` (checked before anything is claimed). The repo's setting is `github.issue_repo_settings[repo].plan`; an issue's built-in is `builtin:ticket`. `agent` is this launch's coding CLI, outranking the repo card's (`github.issue_repo_settings[repo].agent` → `github.issue_agent` → `[mindflock].agent` → the app default). 400 bad `owner/name` or number or an unknown `agent`, 404 issue gone, 409 a session for it already exists |
| POST | `/api/intake/reopen` | Body `{kind}` — `tickets` \| `prs` \| `issues` — plus the same item identity that kind's start route takes (`{source, id}` for a ticket, `{repo, number}` for a PR or issue). Puts a session back on the workspace an earlier run of that item left on this machine instead of starting it over (**Reopen window**). The **server** re-resolves the workspace from the row in the panel's cached listing — never a path the client sends — so a tab left open for an hour cannot name a directory that has since been deleted: `backend/web/core/reopen.py` tries a recently-closed session for the item, then its provisioned clone directory, then a worktree still holding its branch, each gated on a real `.git`. A closed session is restored in full through the undo store (branch, program, prompt, provisioning flags); a workspace whose session was lost to a restart gets a fresh **in-place** session on the directory, in-place because the directory is not MindFlock's to delete. **200** carries the restored session's row, **202** the freshly opened one. 400 unknown `kind` or a payload that doesn't identify an item, 409 the session is already open (or the panel's list no longer holds the row — Refresh it), 410 no workspace for this item is left on this machine |

The three **POST** force-start routes above share one family of *per-launch*
overrides, each optional and each meaning "just this item, not the whole queue"
(they are the pickers beside **Begin work** / **Begin review** / **Start now**):

- `agent` — the coding CLI, outranking the source's / repo card's own.
- `depth` — how far Fast-track carries it (`agent`, `commit`, `push`, `pr`,
  `merge`). Unlike a per-source default an individual item **may** choose
  `merge`: the person picking it is looking at the one thing it will merge.
- `effort` — how hard the agent thinks about it, on one neutral ladder:
  `low`, `medium`, `high`, `xhigh`, `max`, `ultra`. The rung is translated into
  whichever CLI the start resolves to (`claude --effort xhigh`, `codex -c
  model_reasoning_effort=high`, `agy --effort high`) and **clamps** to that CLI's
  ceiling rather than being forwarded — a level a CLI doesn't know is either
  ignored with a warning or rejected by its API. `ultra` is that CLI's own
  beyond-the-ladder mode rather than a sixth rung: a level name its flag takes
  (Claude Code: `--effort ultracode`) or, failing that, a keyword appended to the
  seed prompt; a CLI with no effort setting at all ignores the field. The flags
  ride on the session's launch args, so a relaunch or a reboot-resume keeps the
  effort. Each CLI's rungs are published on `/api/providers` (`effort.levels`,
  plus `effort.ultra_level` / `effort.keyword`) so the picker can name both where
  that CLI tops out and what it calls the top.

Omitting a field — or sending `""` — keeps the configured behaviour; a value none
of them recognises is a **400** rather than a silent downgrade.

The three **GET** panel routes above share one caching contract
(`_cached_fanout` in `server.py`), because each is an upstream fan-out one of
the three Incoming work (formerly Intake) tabs polls while open:

- **≤20 s old** → the cached payload, `stale: false`.
- **20 s – 5 min old** → the cached payload is returned *immediately* with
  `stale: true`, and a single-flight background refresh sweeps upstream. Clients
  use `stale` to come back for the fresh copy in a moment (the UI re-polls every
  2 s while it is set) instead of sitting on data they know is being replaced.
  Those re-polls are cheap: a failed sweep backs off for 30 s, so they don't each
  turn into another request to an upstream that is already failing.
- **Older than 5 min, nothing cached, or `?fresh=1`** → the request awaits a real
  sweep. `fresh=1` is what each tab's **Refresh** button sends. (Note the
  spelling: these routes take `?fresh=1`, while `/api/doctor` and
  `/api/connections` take `?refresh=1`.)

**502** `{error}` is therefore returned only when there is no usable cached
payload — or when `fresh=1` asked for a real sweep. Once a panel has any payload
inside the 5-minute stale window, an upstream failure is logged and the last
known list keeps being served, so a GitHub/provider blip can't empty the panel;
the flip side is that a persistently failing upstream stays invisible to the
client for up to 5 minutes. `has_session` is annotated on a per-request copy, so
it stays live on cache hits. So is `workspace` — the reopenable directory an
earlier run of the row left behind (`{kind: closed|clone|worktree, path, branch,
entry_id?}`, absent when there is none), which is what puts **Reopen window** on
the row. That probe is read-only and best-effort — any failure annotates
nothing — and is per *pass*, not per row: the recently-closed store is read
once, each candidate directory is stat'd once, and each repo answers one
`git worktree list`, all indexed for the whole response. Rows that already have
a live session are skipped.

Two **POST** routes drop the assigned-tickets cache rather than refreshing it:
`/api/tickets/merge` and `/api/tickets/compose`. Both change what the Tickets
panel should show — one ticket gone, one ticket new — and re-sweeping inline
would put a provider search per source on a request that has already done its
work. Dropping the entry means the panel's next poll pays for one real sweep. So
a just-filed ticket appears in Incoming work because the cache was invalidated, not
because the panel went back to the tracker on its own.

### `POST /api/tickets/compose`

The ticket twin of `POST /api/session-plan`, and the opposite in one important
respect: this one **creates something**, on a server MindFlock does not own.
One sentence in, a filed ticket and a link out.

```jsonc
{ "source": "shortcut", "text": "the login page hangs for SSO users on slow connections" }
```

```jsonc
{
  "source": "shortcut",            // the pair every other ticket route is keyed on…
  "id": "4821",                    // …so the row can go straight to /api/tickets/start
  "source_label": "Shortcut",
  "provider": "shortcut",
  "slug": "sc-4821",
  "name": "SSO login hangs on slow connections",
  "url": "https://app.shortcut.com/acme/story/4821",   // the deliverable
  "description": "…\n\n## Acceptance Criteria\n- …",   // what was filed
  "criteria": ["…"]
}
```

**There is deliberately no route that takes ticket FIELDS.** The tracker already
has a form for filing a ticket by hand; a worse copy of it inside a session
dialog would earn nothing, and describing the work is the only thing MindFlock
can do here that the tracker cannot.

The shape of the call:

- **The draft is one headless model turn**, budgeted at **75 s**
  (`ticket_draft.TIMEOUT_DRAFT`; the New dialog's Describe box gives up at
  30 s, `session_plan.TIMEOUT_PLAN`, and offers its form instead). It runs on `asyncio.to_thread`, off the loop serving the
  grid's websockets, and typically takes ~10–25 s.
- **`program` is not a parameter.** The server reads the flock's own default CLI
  (`ENGINE.default_program()`) per request and passes it in `pick_argv`'s FIRST
  slot — passing `""` there resolves to `claude` unconditionally, which is how a
  codex-only machine ends up being told a CLI it never chose is not installed.
  Same reasoning as `/api/session-plan`.
- **`text` is stripped of output-contract lines** before it is sent, by the same
  stripper `/api/session-plan` uses.
- **The blocker is checked before the model runs**, so a source that was never
  going to accept a ticket costs a round trip rather than a draft.
- It **invalidates the assigned-tickets cache**, so Incoming work → Tickets shows the
  new row on its next poll (see the caching contract above).

Errors carry one human sentence:

- **400** `{"error": "pick a source to file the ticket on"}` — no `source`;
  `{"error": "say what the ticket is for"}` — blank `text`; and `{"error": "that
  reads like an answer format rather than a request — say what the ticket is
  for"}` when the sentence is nothing but output-contract markup.
- **404** `{"error": "No ticketing source 'x' is configured — check Incoming work →
  Tickets"}`.
- **502** `{"error": "…"}` — the source is blocked (`create_blocker`), no CLI
  could be asked, the draft was unreadable, or the tracker refused. **A 502
  raised after the model turn carries the draft**, which is the one shape in
  this file that is not a bare `{error}`:

  ```jsonc
  { "error": "Jira could not create an issue in ENG (HTTP 401): …",
    "draft": { "name": "…", "description": "…", "criteria": ["…"] } }
  ```

  It is returned so a retry costs a button press rather than another ~25 s, and
  because at that moment the drafted text is the only copy of itself anywhere.

  One 502 is worth reading closely: *"The ticket was filed on X but the tracker
  did not return a link to it — check the board before filing it again."* That
  one means the create **succeeded** and only the link is missing, so **a retry
  will file a second ticket.** It is reported as a failure anyway, because a
  ticket the user cannot open is one they cannot act on — but the sentence says
  what happened rather than dressing it up.


### Verify — checklists for what shipped

The back of the pipeline: work that reaches a repo's **live branch** gets a
model-written checklist, an agent settles the steps it can from a shell, and the
rest comes back to a person. See [web-ui.md](web-ui.md#verify) for the surface
and [configuration.md](configuration.md) for `.mindflock.toml`. Store:
`backend/web/core/test_plans.py` (`test_plans.json`); events:
`session.test_plan_ready`, `session.test_plan_failed`,
`session.test_plan_due`, `session.test_plan_checked`,
`session.test_plan_gave_up`. They are deliberately separate: *ready* means
"there are steps worth showing" (what the dialog refetches on), *failed* means a
generation or rewrite could not be written, *due* means the world changed
underneath the checklist — the sha reached the live branch and the deploy window
passed — *checked* means an agent finished working one, carrying `failed` and
`needs_you` so the client can say what is left without a second fetch (plus
`before_merge: true` when it was a check of the branch before merge — the
checklist stays open and comes back after merge), and
*gave_up* means a run was released after the two-hour deadline without ever
writing its answers (carrying `run_session` and `hours`). That last one used to
be silent: the plan simply went back to "not checked yet", so a session that had
run for two hours and reported nothing was indistinguishable from a button
nobody pressed.

Four of the five carry **notification rules** (`verify_plan_ready`,
`verify_plan_failed`, `verify_run_finished`, `verify_run_gave_up` — all
opt-in), reaching the browser and ntfy on exactly these meanings; `due` has
none, since it is the state the dialog already shows. A push body fills
`{session}` only, so it cannot carry `checked`'s `failed` / `needs_you` counts —
see [web-ui.md](web-ui.md#notifications-).

A plan's **id is its session title**, so it can contain slashes — every route
below uses a `{plan_id:path}` converter, and clients must percent-encode it.

**One checklist per (repo, branch).** The id is the title of the session that
first pushed, but the *dedupe* key is the normalized repository path plus the
branch: a second session on the same branch of the same repo (a duplicated
session, a repo adopted twice) writes nothing, and its later pushes refresh the
**first** session's plan — `tip_sha` and `refreshes` move on the owner, so the
shared checklist follows the branch rather than freezing at whichever commit the
owning session pushed last. The owner is the first-written plan; delete it and
the next push or button press from the other session writes its own. Two
exclusions: the same branch name in a *different* repo is a separate plan, and a
plan whose `repo_root` is blank covers nothing. Whether two sessions dedupe rests
entirely on their `repo_root` normalizing to the same path (worktree vs main
checkout, trailing slash, symlinks) — a mismatch degrades to two plans, not to an
error. One asymmetry to know about: the Verify dialog decides what to *offer*
by the repo's **basename** (all a live session carries), while the server keys
on the full normalized path — so two different repos with the same directory
name on the same branch show as *has a checklist* in the Ask-the-agent picker
even though the API would accept the second one.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/test-plans` | `{plans[], live_branch}` — every checklist, newest first. `live_branch` is the **flock-wide** default resolved fresh per request; each plan additionally carries `effective_live_branch`, the same question asked for *that plan's repo*. Compare a plan against its own, never against the top-level one, or every plan in a repo with an override reads as out of date. Per-plan: `state`, `steps[]` (`id`, `text`, `expect`, `actor`, `manual?`), `runs[]` (capped, newest kept; a run carries `prelive: true` when it was made **before merge** — once the plan has shipped such a run is history, not the current answer, so the plan comes back due), `run_session`, `branch`, `sha`, `tip_sha`, `refreshes`, `merged_at`, `live_at`, `merged_into`, `merged_into_at`, `merged_into_all`, `gen_started`, `gen_attempts`, `error`, `summary`, `intent`, `focus`, `notified_at`, `live_problem`, `env_seen`, `trigger`. **`trigger`** is who wanted the checklist: `"push"` (written by itself because a watched repository was pushed to — the only kind the Verify master switch pauses), `"asked"` (a route's Verify stop or a person; asking for a push-made checklist, or running it, makes it `"asked"`), or `""` for one written before the field existed, which counts as asked. **`env_seen`** is `{environment name: epoch}` — when the work was FIRST seen on that environment's branch (`test_plans.env_reached_at`); server-written only, kept on a rewrite so the deploy clock never restarts, at most 40 entries. A run may also carry **`where`** (`""` = no explicit where, `"branch"`, or an environment name), **`checkout`** (the ref the checker detached to) and **`target`** (what was under test; `""` = no deployment). **`merged_into`** is the branch on `origin` the work has most recently reached (`""` while it is still only on the branch it was pushed to) — *not* `live_branch`, which is the branch the checklist is waiting for: in a repo that ships through a `staging` step the two disagree for most of a change's life, and the disagreement is the interesting part. `merged_into_at` is when it got there (`0` when the rung that answered could not say, i.e. the squash-merge case). `merged_into` keeps being refreshed — about every 5 minutes per plan — until a week after the work last landed anywhere, so it can climb *past* `effective_live_branch` (`main` when the live branch is `staging` and the work was promoted); `merged_into == effective_live_branch` is not a terminal state, and nothing in the server acts on it — it is display only. The week is measured from `merged_into_at`, falling back to `merged_at`, then `live_at`, then `generated_at` when it is `0`, so an undated squash-merge landing still stops being refreshed. `merged_into_all` is the trail, best first and one name per landing, so it is not "every branch that contains the commit" — every branch cut from `main` after a merge does. **`live_problem`** is why a checklist is not coming due when the answer is not "not yet" — origin has no such branch, or the branch's PR merged into a different one. Distinct from `error` (which means an operation you asked for failed); it clears itself. **`summary`** is the model's own one-sentence statement of what the change lets somebody do — what `title` (the session's name) could never be. **`intent`** is what the work was *asked* to do, snapshotted at push time from the ticket or the seed prompt; it is stored on the plan rather than read off the session, because plans outlive sessions and a rewrite that read it live ran with no ticket at all. **`focus`** is what you told the last rewrite it got wrong. The snapshotted session transcript is **not** on the wire: it is generation input, never UI. **`sha` vs `tip_sha`**: `sha` is the liveness anchor — written once and never moved, because ancestry is transitive and moving it forward could only make a checklist come due later or never. `tip_sha` is the newest commit seen pushed on the branch; it is what the diff is read at and what a pre-live run checks out, and it is recorded on every push whether or not a rewrite follows |
| GET | `/api/test-plans/environments` | `{repos: {"owner/name": [env, …]}, names: [sorted unique names]}` over `repository.verify_repos` — where a route's Verify stop can check. Each env is `{name, reach, branch, deploy_minutes, implicit}`: the implicit `live` first (the repo's own `target`, its resolved live branch, its resolved `deploy_delay_minutes` as `deploy_minutes`, `implicit: true`; a configured `live` replaces it), then the repo's configured `environments` in order. Only repos on `repository.verify_repos` are listed. Registered before the `/api/test-plans/{plan_id:path}` routes, so `environments` is never read as a plan id. Read-only |
| GET | `/api/test-plans/repos` | `{repos: [{name, root}]}` — the local repos Verify can write a checklist in by branch: every checklist's `repo_root`, every open session's repo and every recently closed one's, once each, only checkouts still on disk. What **New checklist → Another branch…** lists |
| POST | `/api/test-plans/branch` | Body `{repo, branch}` — ask for a checklist for a **branch no session has been on** → **202** `{ok, plan, existing: false}`, or **200** `{ok, plan, existing: true, state}` naming the checklist that already covers that `(repo, branch)` (another session's title, or this route's own). `repo` is a `root` from `/api/test-plans/repos` (or its `name` when that is unambiguous). The plan is keyed `<repo name>@<branch>`, its commit is the local branch's, else `origin/<branch>` after a fetch of origin's heads, and it is written from the repo's own checkout by the default CLI with no `intent` (diff-only, like a closed session's). 400 no/unknown repo or a bad branch name (`git check-ref-format --branch`), 409 the branch the repo ships from or a branch it doesn't have (here or on origin), 409 `{error, detail: "Nothing to check yet — this branch has no commits.", reason: "no_commits"}` for a branch with no commits ahead of the live branch (unless `empty: true`) |
| POST | `/api/instances/{title}/verify` | **Verify** this session's work now (self-verify): find its plan (its own on its current branch; a branch another window already covers answers that window's plan) or create one **empty** (`origin: "manual"`, nothing generated), then start it through the run route → **202** `{started: true, plan, session, queued}`. Body `{"notes"?: str, "environment"?: str}` — `notes` → "Notes for this check: …"; `environment` names where to check (`"branch"`, or one of the repo's Verify environments); without it, work that has **not shipped** is checked on its own branch, never on a deployment. `queued` is true when the check waits behind the agent's current turn; `session` is where it runs. A refusal is the run route's own (409 `reason: "busy"` while a check is running, `send_failed`, …); 404 unknown session; 409 `{error}` for a session with no workspace yet or not on a branch; 400 a non-string `notes` or `environment` |
| POST | `/api/instances/{title}/test-plan` | Write a checklist for one session **by hand**, with no repo opted in → **202** `{plan, existing}`. Works for a **closed** session too, falling back to the recently-closed store for its branch and repo (409 when that branch is gone from the repo, 404 when neither store knows the name) — a checklist outlives its session everywhere else here, and creation demanding a live window made the button useless at the moment people ask for one. A closed session carries no seed prompt, so such a plan has no `intent` and is written from the diff alone. A headless one-shot reads the branch's diff and answers in up to three minutes; `existing: true` points at the plan that is already there rather than erroring (a **200**, not an error — the honest answer to "write one for this" when one exists is to point at it). `plan` then names the checklist that already **covers the branch**, which may be **another session's title** when the branch is open in more than one window (see "One checklist per (repo, branch)" above), and `state` is read from that owning plan — the same holds for the closed-session fallback. 404 unknown session, 409 no workspace yet / nothing committed on this branch / a detached HEAD. **409 `reason: "no_commits"`** (`detail` *"Nothing to check yet — this branch has no commits."*) when the session's branch has no commits ahead of its live branch and a clean tree — a session sitting ON the live branch is not refused. Body `{"empty": true}` creates the checklist **empty** instead (`origin: "manual"`, no model call, **201** `{ok, plan, existing: false, empty: true}`), for an open or a closed session and whatever its commits; an existing checklist is still pointed at (200 `existing: true`) |
| POST | `/api/test-plans/{plan_id:path}/run` | Verify the plan's work → **202** `{ok, session, plan}`. **Self-verify in the session that wrote the work** when it is still open (the plan's own session, else another session on the same repo + branch; never a `verify-`/`fix-` helper, never one that moved to another branch): that session's own agent gets ONE prompt — "verify the work you just did" (`test_plans.build_self_verify_prompt`), with **no steps written for it**, so a plan with none is fine — sent when it is idle, put on its prompt queue while it is mid-turn, asleep (woken) or not running (the drain relaunches it). The agent writes its own steps `{id, text, expect, actor: "agent"\|"human"}` into its results file, walks its own (`result` pass/fail/blocked with an evidence `note`), and tells the person in its reply about any only they can do. The plan's generated steps are dropped when it starts (a person's own are kept and handed to it); the run is recorded with `session` = that session, `in_session: true`, `self: true` and `outcome: "verifying"` (the row's `verify` pill) → `{ok, started: true, session, in_session: true, queued, plan}`. `steps` is ignored there; optional `"confirm": true` (a flight's `who: you`) makes the check wait for a person's sign-off even when every step passes. Nothing is created or checked out, so no memory refusal applies; a paused or over-budget agent is **409** `reason: "send_failed"` (`owner`, the sentence in `error`) and the plan is put back. Only when no such session exists does a separate checker session `verify-<plan>-<sha7>` walk the plan's **written** steps (below) — the one path that still needs them. On a plan that has **not shipped** this is the dialog's **Check now**: it checks the branch's newest commit, and when it finishes the plan goes back to `generated` (not `done`), so it comes back due after merge. Optional `{"steps": ["s3"]}` narrows it to those steps (the per-step re-check). Optional `"environment"` (case-insensitive; `"branch"` is always accepted, even for a repo with no environments) — **where** to check (a route's Verify stop): `"branch"` checks out the plan's own newest commit with **no deployment** under test; an environment's name (see `GET /api/test-plans/environments`) puts **that deployment** under test (its `reach`) and checks out `origin/<its branch>` only for reading code (the plan's commit when it has no branch). Absent = the behaviour described above, exactly. Optional `"notes"` (string, cut at 2000) reach the checker after the repo's standing notes as "Notes for this check: …". The run record carries `where`, `target` and `checkout`. 400 a body that is not a JSON object, 400 a non-string `environment` or `notes`, 400 `{"error": "no such environment: <name>"}` for an unknown name — each before anything is started. 409 a run is already going / the plan has no steps / **every step is a person's** (an agent is forbidden from settling those, so a run would provision a workspace to hand the list straight back), 400 naming an unknown or `human` step |
| POST | `/api/test-plans/{plan_id:path}/confirm` | A **person** confirms a self-verify waiting on them. Body `{"verified": true\|false, "note"?: str, "steps"?: {step id: "pass"\|"fail"}}` → **200** `{ok: true, plan, delivered}`. `steps` answers named steps one by one (the waiting steps it leaves out take the `verified` answer; a person's answer keeps the agent's note as `agent_note`; one fail makes the outcome `failed`); a bad `steps` is a 400. `verified: false` also tells the session's own agent what the person found when that session is open — `delivered` says whether it was. `verified: true` answers every step still waiting (`human_steps`) `pass` as a person and the outcome is `passed`; `false` answers them `fail` with the note (or "a person said it doesn't work") and the outcome is `failed` — so the failures read like any other (Fix…, a flight's halt). The note is kept as the run's `outcome_note`; emits `session.test_plan_checked` (`data.confirmed: true`, `verified`, `outcome`; `new: "failed"` when not verified). **409** `{error}` when the plan's newest check is not `needs_you` (still verifying, already settled, never started); 400 a body without a boolean `verified` or a non-string `note`; 404 unknown plan. A flight's Verify stop parked on the check (`ask: "confirm"`) moves on at its next pass; **Done** on that stop is the same as `verified: true` (Confirm verified) |
| POST | `/api/test-plans/{plan_id:path}/fix` | **Let its agent fix it.** Body `{"in_session"?: bool}` → **202** `{session, in_session, queued}`. While the session that did the work is open (or with `in_session: true`) its **own agent** gets the failed steps — each step's text, what was expected and the evidence note — queued behind its turn, and Verify runs again once that turn ends. With `in_session: false`, or when that session is gone, it opens an ordinary session (`fix-<plan id>`, in the checklist's repo) and hands it the failed steps (`in_session: false`, plus `ok`, `reclaimed`); an open `fix-<plan id>` is sent the failures instead. Optional `{"steps": ["s3"]}` narrows it to those failed steps. **Every refusal carries `detail`** — one plain sentence for the toast, never an API path, a folder or a traceback — beside the older `error`: 404 *That checklist no longer exists.*; 400 a non-list/empty `steps` (*Pick at least one failed step to fix.*) or an unknown step (`unknown_steps`; *That step isn't on this checklist any more — refresh and try again.*); 409 git missing, nothing failed (*Nothing on this checklist failed, so there is nothing to fix.*), a named step that didn't fail, no repo recorded, the repo gone (`repo_root` carries the path), or the last fix session's workspace still holding uncommitted work (`worktree` carries the path). A refusal from session creation is passed through with `detail` = *Couldn't start a fix session — <its error>.* (or the generic sentence when that error names a path); an unexpected failure is **500** `{error, detail: "Couldn't start a fix session — MindFlock hit an error (details in the log)."}` |
| POST | `/api/test-plans/{plan_id:path}/result` | **Legacy** — the written checklist that only a separate checker run (after the session is gone) still uses; Verify's own agent writes its steps itself. Body `{step_id, result, note}` — record one step's outcome as a **person** → `{plan}`. `result` is `pass` \| `fail` \| `blocked` \| `""` (empty un-answers it). Unlike the file a verify session writes, an unrecognised value is a **400** rather than being coerced. Answering the last outstanding step closes the plan (a person's `fail` that turns the checklist from not-failed to failed also emits `session.test_plan_step_failed` with `new: "failed"`, data `{plan, title, branch, step, text}` — the bell's row; answering the last open human item of a checklist a flight's verify step waits on emits `session.test_plan_settled` with `session` = that flight's session, data `{plan, title, branch, flight}` — once per transition, and only when a flight waits) — unless a run is still in flight, in which case the answer is recorded and `finish_run` performs the transition, so a mid-run answer cannot strand the agent working beside it — and unless the work **has not shipped**: answers before merge check the branch and leave the plan `generated`, so it still comes back due after merge (the first answer after merge opens a new run). 404 unknown plan or step |
| POST | `/api/test-plans/{plan_id:path}/steps` | **Legacy** — the written checklist that only a separate checker run (after the session is gone) still uses; Verify's own agent writes its steps itself. Body `{text, expect?, actor?}` — append a step a person wrote → `{plan}`. Marked `manual`, so it survives a regenerate. A plan in `failed` (the model wrote nothing) that gains a step becomes an ordinary checklist — `generated`, or `due` once shipped — and its generation `error` is cleared. 400 empty text / bad `actor` / at the 25-step cap, 404 unknown plan |
| DELETE | `/api/test-plans/{plan_id:path}/steps/{step_id}` | **Legacy** — the written checklist that only a separate checker run (after the session is gone) still uses; Verify's own agent writes its steps itself. Remove a step **a person added** → `{plan}`; recorded answers for it go too. 400 for a generated step (nothing would bring it back), 404 unknown plan or step |
| PATCH | `/api/test-plans/{plan_id:path}/steps/{step_id}` | **Legacy** — the written checklist that only a separate checker run (after the session is gone) still uses; Verify's own agent writes its steps itself. Body `{text?, expect?, actor?}` — fix one step in place → `{plan}`. An absent key leaves that field alone. The step becomes `manual`, so the next rewrite keeps your wording. Changing `text` or `expect` changes the *question*, so any answer recorded against it is dropped; changing only `actor` keeps every answer, because who answers is not what is being asked. Also the only way out of a checklist an agent cannot run — an unrecognised `actor` is coerced to `human`, and the run route refuses a plan whose every step is a person's. 400 nothing to change / bad `actor` / a run is in flight, 404 unknown plan or step |
| POST | `/api/test-plans/{plan_id:path}/regenerate` | **Legacy** — the written checklist that only a separate checker run (after the session is gone) still uses; Verify's own agent writes its steps itself. Re-ask the model for the steps → **202**. Optional body `{"focus": "…"}` — what the last draft got wrong, in your words; it is stored on the plan (so a later push keeps honouring it), placed above the ticket in the prompt, and cannot change the format the model must answer in. Steps marked `manual` (added *or* edited by you) are kept; answers recorded against steps that change are lost. A rewrite never un-ships a plan: one that has already gone live comes back `due`/`done`, not `generated`, and its "it shipped" push is never re-sent. **409** while a run is in flight — `generate` would set `generating` while the poller only looks at `running`, orphaning a real billed session. 404 unknown plan |
| POST | `/api/test-plans/{plan_id:path}/shipped` | "It's merged": a person says this checklist's work has reached its live branch → `{plan}`. For the merge the due loop cannot see — a squash through another branch's pull request leaves no ancestry and no merged PR on this branch. Goes through exactly what the loop does when it sees the merge itself: `merged_at` is stamped, then the deploy wait, then `due` with the `session.test_plan_due` event and the phone push (once the wait is `0`, in this same call; otherwise on a later pass). Marks the checklist asked-for (`trigger: "asked"`), so the wait is finished even while Verify is switched off. 409 unless the checklist is `generated` and not yet merged; 404 for an unknown id |
| POST | `/api/test-plans/{plan_id:path}/deployed` | Skip the rest of the repo's deploy window and make a merged checklist due now → `{plan}`. **`merged_at` vs `live_at`**: `merged_at` is when the work was first seen on the live branch, `live_at` is when it became yours to check — the gap is the deploy wait (`repository.deploy_delay_minutes`, or the repo's own `deploy_delay_minutes`, default 5). 409 unless the checklist is `generated` **and** merged; refusing rather than being idempotent, because on a `done` plan this would silently reopen a finished checklist |
| POST | `/api/test-plans/{plan_id:path}/cancel` | **Stop verifying** without recording a verdict → `{ok, verify_stopped: true, session, closed, told, plan}`. It stops the check, not the session: a check in the session that did the work leaves that session running — one still waiting on its prompt queue is withdrawn (it never runs), one its agent already picked up is told "this check was closed" (`told`). Only a separate checker session is **closed, not deleted** (`closed`), so whatever it found is still readable in Recently closed. `session` names where the check was. Idempotent. 404 unknown plan |
| POST | `/api/test-plans/{plan_id:path}/dismiss` | Take a settled Verify (`passed`, `failed` or `blocked`, a released one too) off the session's row → `{ok: true}`; the next verify shows the pill again. A check still verifying or waiting on a person is left as it is (still `{ok: true}`); 404 unknown plan |
| DELETE | `/api/test-plans/{plan_id:path}` | Forget the checklist and its run history → `{ok, closed, told}`. A check running in the session that did the work ends first — withdrawn from the prompt queue, or the agent is told it was deleted (`told`) — and that session stays; a separate checker session is closed (`closed: true`). 404 unknown plan |

**Who may settle what is enforced server-side, not requested.** The run prompt
tells the agent to leave `human` steps blocked, but a prompt is a request: any
answer an agent gives to a `human` step is stored as `blocked` (keeping its
note), and an agent's report never overwrites an answer a person already
recorded. Symmetrically, `blocked` means two different things depending on `by`
— an **agent's** blocked keeps the checklist open ("a person has to look at
this"), a **person's** blocked ("Can't check" in the UI) settles it. Neither is
ever a pass: the verdict is recomputed from the step results and stays `partial`.

**Opting a repo in** is `repository.verify_repos` (`owner/name`, matched
case-insensitively) OR'd with the repo's own committed `[workspace]
verify_on_push = true` — the only opt-in available to a checkout with no GitHub
origin. `repository.verify_enabled` is the master switch and pauses the automatic
half only: no checklist is written on a push, and a checklist a push wrote
(`trigger: "push"`) is not watched, written or brought due. A checklist that was
**asked for** — a route's Verify stop, the Verify button, an empty or branch
checklist, or any checklist that has been run — is still followed until its work
ships (every watcher pass walks it), and the routes above keep working. Per-repo overrides live in
`repository.verify_repo_settings[owner/name]` (`live_branch`,
`deploy_delay_minutes`, `target`, `prompt`) — see
[configuration.md](configuration.md) for what each decides.

**What a green checklist is evidence of.** MindFlock knows one hard fact — your
commit is an ancestor of the branch you ship from — and waits out a guess at
your pipeline on top of it (`deploy_delay_minutes`). What happens next depends
on one setting. With a repo's `target` set, a run exercises the steps against
**that deployment**, which is the system your users are on. With it blank, a run
checks out `origin/<live branch>` **in a linked worktree on this machine** and
exercises the steps there — so a green checklist means *the code users are
getting behaves*, not *the deployment is healthy*. Steps marked `human` are the
half that can always touch the real thing, which is why the generator hands
anything needing a real browser — or a service the agent has no tool for — to a
person rather than settling it from a shell. Log lines, dashboards and metrics
are the agent's when it carries observability tooling (e.g. Grafana MCP), and
the run prompt says so. A verify session writes its answers to
`.mindflock_verify.json` in its worktree root (git-excluded, and the only file
it is permitted to write).

**Cadence.** One background loop, two speeds: the full pass (housekeeping,
stalled-generation recovery, and a `git fetch` per waiting plan, within a
wall-clock budget) runs every 60 s, and while any plan is `running` the loop also
wakes every few seconds to do the purely local half — reading each run's result
file — so a finished run is reflected almost immediately rather than up to a
minute later.

### Worktree setup + verification gate (O2/O3)

Configured per repo by a committed `.mindflock.toml` (see
[configuration.md](configuration.md#mindflocktoml--per-repo-workspace-config)).
Status lives in marker files inside the worktree
(`.mindflock_setup.json` / `.mindflock_check.json`, git-excluded), so it
survives server restarts. Events: `session.setup_started/finished`,
`session.check_started/finished`.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/setup?lines=200` | `{status, log}` — setup state (`running/ok/failed`, rc, `copied` files, `steps` per dependency step, `hold` = whether queued prompts wait for it, `error` = the one-line why) + log tail |
| POST | `/api/instances/{title}/setup/rerun` | Re-run the worktree preparation (pin files + `copy_untracked`, the dependency steps, `setup_commands`) → 202; 400 when there is nothing to do, 409 while running |
| GET | `/api/instances/{title}/check?lines=200` | `{status, log}` — check state incl. `sha` it ran against and `stale` vs current HEAD |
| POST | `/api/instances/{title}/check` | Run `check_command` in the worktree → 202; 400 without config, 409 while running. Also auto-runs when a session reaches the `committed`/`pushed` stage with no (or a stale) result, except in a folder that holds someone else's pull request. |

### Code map & red zones

A **red zone** is a path glob the agent may read but must never create, modify,
delete or move — per repo (the default: every worktree and clone of the same
origin) or per worktree. The Map pane tab (see [web-ui.md](web-ui.md)) is the
**Code Tree**: the worktree as a tree (folders as branches, files as leaves,
tests as roots) laid out in the browser from `GET …/code-map` (files + import
graph), with the agents as birds from `GET …/code-map/live` (this session's
tool trail and plan, other sessions' edits on the repo), the blast radius of
what they edited, zones, breaches and off-plan edits; a leaf's card reads
`GET …/code-map/file`, the search box `GET …/code-map/search`.

A **green zone** is the inverse ("only here"): while a worktree has one, the
agent may modify ONLY files inside its green zones — see [Green zones](#green-zones-only-here)
below. Routes and modules keep the `red-zones` / `red_zones` names; zones carry
`kind: "red"|"green"`.

**Storage.** Zones live in `~/.mindflock/red_zones.json`
(`MINDFLOCK_RED_ZONES_FILE`; `{version, repos: {repo_id: {label, zones,
plan_first, companions}}, worktrees: {realpath: {repo_id, zones, waive, green,
green_exempt}}}`, atomic writes). `zones` are RED everywhere; green zones live
under their own `green` key (worktree scope only) so an older server or an
older baked-in hook — which reads `zones`/`rules` as red — never sees one.
A repo id is the normalized `origin` (`github.com/owner/repo` — SSH and HTTPS
spellings agree; a local-path origin is followed up to 3 hops), else
`path:<repo root>`. Enforcement reads a **guard file** per worktree root
(`~/.mindflock-assistant/.red-zones/<sha1(realpath)[:20]>.json`,
`MINDFLOCK_RED_ZONE_DIR`) at hook fire time, so a zone added mid-flight applies
to the agent's very next tool call; the per-session **tool feed** the hook
appends to lives in `~/.mindflock-assistant/.tool-feed/<tmux>.jsonl`
(`MINDFLOCK_TOOL_FEED_DIR`). See [providers.md](providers.md) for the hook
itself and what "detect-only" means.

**Reconcile loop** (`backend/web/core/red_zone_monitor.py`, every 4s on a
worker thread): re-syncs each live worktree's guard file (v2: red `rules` /
`files` / `dirs` / `sym`, green `green_rules` + `companions`, `protect` whenever
either kind is present) (a rewritten or
deleted guard → `session.red_zone_tampered {what: "guard"}`), re-arms a hot-
reload provider's hook config when it lost the tool hook, gained
`disableAllHooks`, or still carries a tool hook baked by another build (the
hook tag ends in a hash of its embedded source — a stale one is reinstalled,
silently on first sight) (only a transition away from armed is announced:
`{what: "hooks"}`; a hooks file that exists but isn't valid JSON is never
rewritten — the guard reads `off` with the reason instead, and re-arms once it
parses), turns feed denies into `session.red_zone_blocked` (once per session
and zone per work cycle — the cycle resets when the session goes idle; a
refused push/PR carries `push: true` and is its own key) and computes
**breaches per worktree**: the session's change set ∩ enforced zones
(recomputed only when the worktree fingerprint moves, at most every 10s) and
zone-matched git-ignored files whose content left their baseline (taken **as
the file is when first listed** — a `__pycache__` that appears is not a
breach). The Bash stat-diff backstop's feed records only trigger that check:
a backstop path git and the content baseline don't confirm is dropped (the
one path it can add is a git-ignored zoned file an agent command created
since the last complete listing, and a `.claude/worktrees/<n>/…` sandbox
path its own checkout's git confirms) → `session.red_zone_breached` once per
(worktree, path), `detail` ending with what it blocks (only a committed
change blocks a push). Everything is **seeded silently** on first sight — a
restart announces nothing — and a zone-set change silently absorbs only the
paths no previously-enforced zone covers (a zone created over files already
changed is not news; a pending breach of an existing zone still is, and an
ignored file's baseline survives the change) — precisely: it compares the
breach set under the zone document before the change with the one after,
never "was an old rule matching it" (backwards for green, where an old green
rule ALLOWED the path). Paths are matched
case-insensitively where the worktree's filesystem is. A zone-store
change no route of ours made → `{what: "store"}` (reported, never reverted).
Feeds no registered session owns are size-trimmed and deleted after a day
quiet. Deleting a session (`DELETE /api/instances/{title}`) removes its guard
before Kill and tombstones the title so the loop can't re-adopt it mid-Kill;
its "This worktree" zones go only if Kill actually removed the folder (an
in-place session's checkout keeps them).
The row field `redzone` (`GET /api/instances`) is its summary: `{zones,
breaches, last_block_ts, guard, mode}` (`mode`: `"green"` while a green scope
is in force, `"red"` with red zones only, `null`) with `guard` one of `guarded` (armed; a feed
record seen since arming, or no tool call yet), `arming` (a hook fired since
arming but no feed record yet), `detect` (the provider has no hard guard),
`off` (not armed and re-arming failed, or the hooks file isn't valid JSON),
`none` (no zones) — or `null` when there is nothing to say.
`scope_requests` (present only when there are some) is `[{path, ts,
reason}]`, newest first, at most 5: files a green zone kept the agent out
of that are still outside it — the Needs you card "Wants to edit outside its
zone" asks about the newest; widening the zone or turning green off clears
them. `plan_pending`
(present only when non-zero) is the file count of a declared `mindflock-plan`
the agent is waiting on Go for — the plan `…/code-map/live` shows, computed by
the loop (never on this read) while the agent isn't working, for providers
with the plan loop; it goes to 0 once any tool call starts after the plan or a
Go is delivered (`…/code-map/go`), so the rail chip, the 🔔 and the phone can
say "Plan ready" without the Map open. ExitPlanMode plans don't count (they
are approved in the terminal). Committed
breaches also go into the guard's `breaches`, which makes the hook refuse
`git push` / `gh pr create|merge` / GitHub MCP writes; the push/make-pr/merge
routes compute their own at request time (see the guided-workflow table) —
a push over `fork..HEAD`, a PR/merge over `<base>...origin/<branch>` (what
the forge diffs, so upstream changes merged locally never read as this
branch's breach).

#### Green zones ("only here")

**One predicate.** `red_zones.classify(rel_real, rel_lex, zones_doc, ci)` →
`blocked | outside | companion | ok` decides every path for every consumer —
the hook (a mirror in `_tool_hook_src._mf_classify`), the monitor, the push/PR
gate, `/live`, the preview, plan flags and the Map (`classifyPath` in the
frontend). `tests/fixtures/zone_classify_cases.json` pins all three to the same
answers. Order: a red match on ANY representation of the path (and its
`.claude/worktrees/<n>/`-stripped form) → **blocked** (red always wins); no
green zone → **ok**; else EVERY in-root representation must be writable —
judged on the realpath too, so a symlink inside the scope pointing outside is
outside: a green match, a MindFlock workspace artifact (`.mindflock_*`) or the
nested sandbox dir itself → **ok**; a **companion** → writable, flagged amber,
never a breach; else **outside**. Paths outside the worktree root (`/tmp`,
another checkout such as the main clone of a worktree session) are not
governed — a green zone bounds the worktree, nothing else.

**Companions** — files an agent legitimately writes outside its scope as a
side effect of in-scope work: lockfiles (`uv.lock`, `poetry.lock`,
`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `Cargo.lock`, `go.sum`,
`Gemfile.lock`), `__snapshots__/`, `*.snap`, **test files that import a file
inside the scope** (from the Code Map import graph; "test" is the Code Map's own
predicate, `code_map.effective_tests` — a test-NAMED file that non-test code
imports, e.g. `test_plans.py` imported by `server.py`, is code and never a
companion), and the repo's configured
"derived outputs" (`GET/PUT /api/red-zones/companions`, e.g. a built bundle).

**Worktree scope only.** A green zone describes a task, not repo policy: a
repo-wide one would leak into Verify/intake sessions of the same repo and deny
their own bookkeeping. `scope: "repo"` → 400. It applies to every session on
that worktree (`sessions_here` in `GET …/red-zones`).

**Hook.** Denies `Edit`/`Write`/`NotebookEdit`/patches, MCP writes (for green
only the explicit verbs `write|create|update|edit|delete|move` — an MCP
"upload" reads a local file) and high-confidence Bash write targets (redirects,
`tee`, `rm`/`mv`/`touch`/`chmod`, `cp`/`ln`/`rsync` destinations, `sed`/`perl
-i`, `git rm|mv|checkout|restore`) that are blocked or outside; `mkdir`,
`git clean` (untracked files only; `-n` is a no-op), a word the shell would
still expand (`"$out"`, `${X:-y}`, a backtick) and anything outside the root
are not checked for green (a leading `~` is expanded), and an unparseable
command is never denied for green — the backstop covers all of them. An
`Edit`/`Write`/MCP write is judged by the guard of its REALPATH too, so a
symlink outside every worktree (`/tmp/x.py -> <root>/lib/a.py`) cannot write
past a red or green zone. The green reason: "MindFlock scope: {rel} is outside
the green zone(s) the user scoped this task to (≤5 names, then `(+N more)`).
Finish the in-scope work and list any out-of-scope files you need in your reply
instead of editing them." Each green deny lands in the feed as `deny: {path,
pattern: "outside green", kind: "green", request: true, reason}` — the Map
shows it as a scope request with **[Allow this file]**. **Reads are never
blocked** (a shell `cat` can't be, and blinding the agent to the callers of
what it edits breaks them); reads outside the scope come back in `/live` as
`peek` ("peeked outside scope", advisory). A read-restricted checkout (sparse
checkout of the scope + manifests) is future work.

**Revert allowance** (red and green). `git checkout [HEAD] [--] p`, `git
restore [--source=HEAD] p` and `rm p` are let through when `p` is in a backstop
`breach` of the session's own feed from the last 15 minutes that says the
revert is exact: `clean_at_pre: true` (and not `committed`) for
checkout/restore (the file had no uncommitted change before the flagged
command), `new: true` for `rm` (the command created it). A restore from any
OTHER tree-ish (`git checkout <ref> -- p`, `git restore --source=<ref> p`)
writes that ref's content and is never a revert. The v2
backstop suggested a `git checkout` its own pre-hook then denied.

**Backstop.** On every Bash call with zones in force the pre hook snapshots
`git --no-optional-locks status --porcelain=v1 -z -unormal` per base (the root
and the nested `.claude/worktrees/<n>` containing the cwd; 3 s timeout, 5000
entries; `--no-optional-locks` so it never takes `index.lock`; R/C entries'
origin consumed as a second field and counted as a write; submodules are one
path; `.claude/worktrees/` and embedded repos skipped). On a timeout the snap
stores "no baseline" and the post skips the green diff. Post: a tracked path
newly dirty — or dirty before with its stat changed — that is outside/blocked
is a breach (`{path, pattern: "outside green", kind: "green", clean_at_pre}`).
So is a path the command COMMITTED in the same call (`git commit`,
`cherry-pick`, a merge of a local branch): the pre snap records each base's
`HEAD`, and a forward move adds `git log --name-only <pre>..<post> --not
--remotes` (a pull/rebase/reset onto upstream is not this session's edit) —
those carry `committed: true` and are never offered a `git checkout --`.
A new untracked path outside is only a soft `artifact` flag on the record.
Feedback never tells the agent to revert work it may not own: "these files
outside your green zone(s) changed while your command ran … if you changed
them, stop and tell the user; don't revert files you didn't intend to change",
with a `git checkout --` offered only for paths clean at pre. Red breaches get
the same rule (a path that had WIP before is named "don't revert it").
Git-ignored files are out of scope for green.

**Exemptions.** When a green zone is added (or removed — the scope narrows),
every path already changed (working tree or committed vs the fork point) that
the change makes outside is recorded in `green_exempt: {rel: "sha [sha …]"}`
— every identity the path had then, space-separated: its working-tree blob
(`git hash-object`, or `"deleted"`) AND its blob at `HEAD` and at
`origin/<branch>` when pushed (a v3.0 single sha still reads). The monitor,
`/live` and the push/PR gate skip it while its content — the working tree's,
or the blob at the gated ref — equals any recorded one, so work committed
before the scope and then edited further no longer blocks the push; edited
again after the scope it is a breach. The add answer
carries `exempt` + `committed_outside`, and the UI offers "N files already
changed outside this scope — [Keep exempt] [Treat as breaches]" (default
exempt; `POST …/red-zones/exempt`).

**Messaging.** A green notice never says "revert" ("keep what you already
changed"); adding, widening (an allow) and removing a green zone each tell the
agent; a CLI without a hard guard is told edits are "flagged and block pushes",
not "blocked". A launch prompt names the scope ("Scope (MindFlock green zones):
only modify files under `a`, `b` — everything else is read-only (…)").
**Go — only the planned files** (`POST …/code-map/go {scope_to_plan: true}`)
turns the approved plan into anchored green zones (exact paths; the parent dir
of a new file) and names that scope in the go message; `/live` flags plan
items outside the scope (`outside: true`) on every poll.

Per-session routes return 404 for an unknown title, 409 `{"error": "workspace
not ready"}` without a worktree, and 409 "git is not installed" without git.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/code-map?fp=` | `{root, repo: {id, label}\|null, fingerprint, files: [[rel, size, flags]], truncated, edges: [[src, dst]], graph_partial, langs}`. `flags`: 1 = zone-matched git-ignored file, 2 = test file; an edge means *src imports dst* (Python, JS/TS, CSS resolvers). `fingerprint` = worktree fingerprint + a digest of the zone set; when `fp` equals it → `{unchanged: true, fingerprint}` — except while the import graph is partial (`graph_partial: true`, the read budget ran out on a big/cold repo): then the route always rebuilds (resuming from the per-file memo, which is kept per worktree on disk in `.code-map-cache/` and so survives a restart — see [configuration.md](configuration.md)) and the snapshot's `fingerprint` carries a `.partial` suffix, so it differs from `/live`'s and the client refetches until the graph is complete. The route and the boot warmer share one builder, so a warmed snapshot answers the first GET without reading files, and a client already holding the warmed fingerprint gets `{unchanged: true}` |
| GET | `/api/instances/{title}/code-map/live?since=` | `{now, fingerprint, repo, changed: [{path, status, added, removed}], feed: [records with ts > since, writes/reads worktree-relative, outside paths dropped, deny/breach/artifact passed through, subagent fields `agent`/`agent_type` (a call made inside a subagent) and `desc`/`atype` (the parent's Agent call) passed through, `peek: [rel]` = reads outside the green scope; ≤300], plan: {source: "declared"\|"exitplan"\|null, ts, items: [{path, intent, new, outside?, blocked?}], thread}, off_plan: [rel], zones: [effective zones incl. waived: {id, pattern, name, note, created, scope, re, waived, kind}], breaches: [{path, pattern, zone_id, committed, kind}], guard: {state, detail, hard, mode}, mode: "green"\|"red"\|null, exempt: {rel: "sha [sha …]"}, companions: [{pattern, re, source: "default"\|"repo"\|"tests"}], companion_files: [rel], activity, plan_supported, ci, others: [{session, path, ts}]}` — a green breach has `pattern: "outside green"`, `zone_id: null`, `kind: "green"` — `guard.detail` is a full sentence for the pill's tooltip (what the state prevents and what it doesn't, e.g. "Claude Code is blocked before it edits a red zone (hook verified 2 min ago)"), never the label; `ci` = the worktree's filesystem is case-insensitive, so zones match with IGNORECASE (the hook does); `others` are edits by other live sessions on the same repo in the last 10 minutes, on paths that exist here |
| GET | `/api/instances/{title}/code-map/file?path=` | The file view → `{path, lang (family), loc, role, symbols: [{name, kind, line, end, public, sig, parent, children, changed?}], imports: {internal: [{path, name, folder, names}], external: [str]}, entry: [{kind: "http"\|"cli"\|"event"\|"main", method, route, line, handler, changed}], entry_groups: [{prefix, count, changed, items}] (only past 24 routes), used_by: [{path, name, folder, names}], tested_by: [path], changed_lines: [[a, b]] (new-side hunks vs the fork point), changed_symbols: ["Class.method"], zones: {red, green: bool\|null}, partial}`. `zones` goes through the shared classifier on the realpath AND the path as written (a symlink into a red zone is red): `red` = blocked, `green` = writable under the green scope (null = no green zone). An unreadable file (mode 000, EIO) is an empty view, never a 500. Paths are taken literally first (git tracks ` lead/` and `back\\slash/` on Linux), leniently (whitespace-trimmed, `\\` as `/`) only when the literal names nothing. 400 for an absolute / `..` / escaping / missing / directory path |
| GET | `/api/instances/{title}/code-map/search?q=&limit=40` | Files, folders, symbols and routes matching `q` (case-insensitive, camel/snake-aware, initials; tests rank lower) → `{items: [{path, name, kind, line, score}], partial}`; `kind` is a symbol kind, `"file"`, `"dir"` or `"route"` (a route matches by its route or by the `METHOD /route` label it shows); `limit` ≤ 200 |
| POST | `/api/instances/{title}/code-map/ask-plan` | Body `{mode: "plan"\|"remaining"}` → sends the plan prompt (list every file you intend to touch in a `mindflock-plan` block, then wait) or its mid-flight variant → `{ok, told: "sent"\|"queued"\|false, reason?}` |
| POST | `/api/instances/{title}/code-map/go` | Body `{zone_ids: [...], scope_to_plan?: bool}` (zones staged during plan review) → one "go ahead, and don't modify these" message → `{ok, told, reason?}`. `scope_to_plan: true` = **Go — only the planned files**: the plan's items become anchored worktree green zones (an existing path exactly; a new file's parent dir; a new root-level file itself — every path glob-escaped, so `pages/[id].tsx` is literal), earlier work outside is exempted, the guard synced, and the message names the scope → also `{zones: [created], exempt: [rel]}`; 409 when the plan names no usable path |
| GET | `/api/instances/{title}/red-zones` | `{repo: {id, label}\|null, plan_first, zones: [effective, with kind], mode, exempt: {rel: "sha [sha …]"}, companions: [repo patterns], sessions_here}` (`sessions_here` = sessions sharing this worktree — a green zone applies to all of them) |
| POST | `/api/instances/{title}/red-zones` | Body `{pattern, name?, note?, kind: "red"\|"green" (default red), scope: "repo"\|"worktree" (default repo for red, worktree for green), tell_agent?, exempt?: bool}` → adds the zone, syncs the guard of every live worktree it reaches (repo scope: every live session on that repo id plus the repo's `git worktree list`) **before returning**, records files already changed inside it as pre-existing → `{ok, zone, zones, told, already_changed: [rel], reason?}`. 400 invalid pattern (empty, `..`, absolute, > 400 chars) or scope; 409 when repo scope is asked for and git can't identify the repo, or when the same pattern is already the other kind. `tell_agent` sends the zone notice. **Green**: `scope: "repo"` → 400; paths already changed outside the new scope are exempted (unless `exempt: false`) → also `{exempt: [rel], committed_outside: n}`; no `already_changed` seeding. A `scope: "repo"` zone reaches every worktree of the repo (and settings sync spreads it): owner only (`auth.may_configure`, **403** otherwise), like `POST /api/red-zones` |
| POST | `/api/instances/{title}/red-zones/allow` | Body `{path, tell_agent?: bool (default true)}` — **[Allow this file]** on a scope request: an anchored worktree green zone for exactly `path` (glob-escaped by `red_zones.glob_escape`, so `app/[slug]/page.tsx` is literal, not a character class; synced now) and a "you may now edit it" notice → `{ok, zone, zones, told, reason?}`; 409 when the worktree has no green zone (a first one would scope the whole session to one file) or a red zone covers the path; 400 for an absolute / `..` path and for a folder (its pattern would allow everything under it, and the answer is "this file") |
| POST | `/api/instances/{title}/red-zones/exempt` | Body `{exempt: bool, paths?: [rel]}` — `false` = "Treat as breaches" (drop those / all exemptions); `true` + `paths` = exempt them at their current content (working tree, `HEAD` and `origin/<branch>` blobs) → `{ok, exempt: {rel: "sha [sha …]"}}` |
| POST | `/api/instances/{title}/red-zones/preview` | Body `{pattern, kind?}` → dry run, nothing saved: `{re, count, sample: [≤20 rel], ignored_count, changed: [rel], truncated}`; 400 invalid pattern. `kind: "green"` adds `{writable_files, changed_outside: [rel], committed_outside: n, roots: [distinct matched top paths], unanchored: bool, anchored: "/<root>"\|null (offered when exactly one root), warnings: [str]}` — warns on an unanchored basename pattern (it matches at any depth) and on zero matches ("nothing exists here yet; the agent may only create new files under it") |
| DELETE | `/api/instances/{title}/red-zones/{zone_id}?tell_agent=` | Remove the zone (any scope) and re-sync the guards it reached → `{ok, zones, told}`; 404 unknown id. Removing a GREEN zone exempts the work already done inside it and tells the agent the scope narrowed (`?tell_agent=0` to skip). Only a zone scoped to THIS session's worktree is anyone-who-drives-the-session's to remove; any other (a repo zone, another worktree's) is owner only (`auth.may_configure`, **403**) |
| POST | `/api/instances/{title}/red-zones/{zone_id}/waive` | Body `{waived: bool}` — "Allow here": a repo zone stays drawn but is not enforced in this worktree → `{ok, zones}`; 400 for a worktree zone, 404 unknown id |
| GET | `/api/red-zones` | `{repos: {repo_id: {label, zones, plan_first, companions}}}` — every repo, outside any session (`zones` are red; green is worktree-only) |
| POST | `/api/red-zones` | Body `{repo_id, pattern, name?, note?, label?}` → add a repo zone + re-sync every live worktree of that repo → `{ok, zone, repos}`; 400 missing repo_id / invalid pattern / `kind: "green"`; 409 when a worktree of the repo has the same pattern as a green zone |
| GET | `/api/red-zones/companions?repo_id=` | `{repo_id, patterns, defaults}` — the repo's companion patterns ("derived outputs" writable outside a green scope) and the built-in defaults; 400 without `repo_id` |
| PUT | `/api/red-zones/companions` | Body `{repo_id, patterns: [str], label?}` → replaces them (validated like zone patterns; nothing saved on a bad one), re-syncs the repo's live worktrees → `{ok, repo_id, patterns, defaults}` |
| DELETE | `/api/red-zones/{zone_id}` | → `{ok, repos}`; 404 unknown id |
| POST | `/api/red-zones/plan-first` | Body `{repo_id, on, label?}` → the repo's intake sessions (tickets, issues, PR reviews — started from Incoming work or by the ingestion pipeline) open with the plan-first instruction when their CLI supports plans → `{ok, repos}` |

**Delivering messages** (`ask-plan`, `go`, `tell_agent`): typed into the agent
when it is idle, **queued** on the session's prompt queue while it is
`working`, on a `clarify` prompt, or on the usage-limit screen — or whenever the
screen shows a dialog, whatever the activity says (typing there
would interleave with the turn or answer the prompt), and never used to reboot
an agent — a dead session reports `told: false` with a reason, as does one over
its cost budget. `POST /api/instances` accepts `plan_first: true` to append the
plan instruction to the initial prompt — for a CLI whose provider has
`plan_supported` (see `/api/providers/manage`) only: the instruction ends
"wait for my go-ahead", and the Go button is in the Map's Plan section, which
other CLIs don't have. Every launch prompt (manual, ticket, issue, PR review;
Incoming work or pipeline) names the repo's zones; a provisioned start keys off the
repo's local checkout, the configured default repo when local, or the
provisioning base clone.

#### Shared zones (committed `.mindflock/zones.toml`)

The zones a team shares live in the repo, read from each session's worktree
(so they follow its branch) and enforced on top of the local store: they come
back in the session's zones list with `scope: "shared"`, `author`, `added`,
`locked: true` and `source: ".mindflock/zones.toml"` (a local zone that the
file also has carries `shared: true` + `shared_author` instead of a second
row, unless it is waived here). The per-session zones read also answers
`shared`, `shared_error`, `shared_path`, `shared_exists`.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/shared-zones` | `{shared: [{id, kind, pattern, name, note, author, added}], shared_error, shared_path, shared_exists}` — the file as this worktree has it. `shared_error` says why an unusable file is being ignored (`""` = fine or absent). Ids are stable (`sz_` + a hash of kind + pattern) |
| POST | `/api/instances/{title}/shared-zones` | **Add to repo**: `{pattern, kind?: "red"\|"green", note?, name?}` appended to the file in THIS worktree (created with a header comment; every other byte kept), `author` = the person's name (else git name), `added` = today; **not committed**. Re-syncs the worktree's guard at once. → the GET body + `{zone, created}` (`created: false` = already there). Owner only (403); 400 bad pattern or an unusable file (never overwritten); 409 the same pattern is the other kind there |
| POST | `/api/instances/{title}/shared-zones/remove` | `{id}` — removes that zone's block (its comment lines with it) → the GET body + `{zone}`. Owner only (403); 404 not there; 400 unusable file |

### IDE

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/instances/{title}/show-in-herdr` | Focus the session's pane in herdr ([herdr.md](herdr.md)) → `{ok}`; 409 when sessions do not run in herdr (`multiplexer` in `GET /api/config`) or the session is not running |
| POST | `/api/instances/{title}/ide` | Open/focus the workspace in the configured IDE (Settings → Projects & git → Editor; Cursor by default). GUI editors get new windows maximized + existing ones focused; terminal editors open in a new terminal window → `{ok, opened_new}`; 400 if the IDE isn't launchable. Optional body `{path, line}`: the editor opens that worktree file at that line, in its own spelling (`-g file:line` for the VS Code family, `file:line` for Zed and Sublime Text, `--line n file` for JetBrains, `+n file` for Vim, Neovim, Emacs and micro, `file:line` for Helix; `core.ide_launch.goto_tail`). The path is checked like the file view's (400 outside the worktree) |
| GET | `/api/ides` | The known-IDE registry: `{ides: [{command, name, kind, installed}], current, current_name}` — for the Settings detected-IDE picker |
| GET/POST | `/api/cursor/autoadopt` | Get/set `{enabled}` — auto-adopt Cursor-opened workspaces as sessions |

### Send a message + prompt queue

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/instances/{title}/send` | Body `{text, submit?, dialog_safe?, say?, flock?, voice?}` — or `{voice: true, submit: false, erase, text?}` or `{enter: true, say?, flock?}` (below). Types `text` into the **agent** window and (default) presses Enter, booting/resuming the agent tmux first if it isn't running — so one call kicks a fresh session into motion (max token use). `submit:false` types without submitting. Enter is a separate keystroke a beat after the text so an agent TUI doesn't read the burst as a paste. A **sleeping** agent is woken and the text put at the front of its prompt queue instead of typed into the booting CLI → `{sent: false, queued: true, submitted: false, woke: true}`; an unsubmitted paste (or a looping queue) only wakes it → **409** `{error, waking: true}` — send again in a moment. `dialog_safe:true` (the web UI's Thread "Send now" and every playbook paste) re-probes the agent's live, uncached activity first — and checks the screen for a dialog, which outranks the reading (see the screen-evidence guard under [Inter-agent messages](#inter-agent-messages)) — and never types into a prompt or the usage-limit menu (a digit or an Enter there would answer it): on `clarify`/`limit`, a dialog on screen (or an activity that can't be read) a submitted message is **queued** instead → `{sent: false, queued: true, submitted: false}` (the drain delivers it once the agent is free), and an unsubmitted paste is **409** `{error, in_dialog: true}` with nothing typed (queueing it would submit it later). Words a person typed into the agent's box and has not sent (`queue_driver._half_written`, read off the screen by colour) queue a submitted message the same way, where it was typed onto them and its Enter sent both as one prompt; the drain waits behind those words. An unsubmitted paste still joins them. A working agent is still typed into. **`say`** (boolean, default `false`; anything but JSON `true` reads as false) asks for a spoken reply to *this* prompt: the session ends this one reply with the `Say:` line [voice mode](#voice-talking-to-a-session-from-the-phone) speaks. The client decides per prompt — the phone's dictation sends `true`, typing sends nothing, the desktop mic sends `true` only while "read replies aloud" is on; the server never guesses from the device or from the voice flag, because the line costs tokens. It is applied right before the keystrokes, after every dialog/queue decision: for a CLI whose prompt hook injects the instruction (`provider.voice_prompt_hook()`: Claude) the delivery re-pins the worktree's hooks (a session launched by an older build gets the hook that knows the request; Claude Code hot-reloads it) and arms the one-shot `<voice dir>/<tmux session>.next` that hook consumes; for every other CLI (Codex, the config-driven ones), or when the file can't be written, `"\n\n"` + `core.spoken.INSTRUCTION` is typed after the text. A failed send disarms it again. A **queued** prompt (dialog_safe on a prompt, an asleep agent) keeps `say: true` on its queue item and is armed only when the drain or Send now types it; queue items without the field (all older entries) read as false. `submit:false` (a paste left for review) never asks. Absent/false: no instruction, whatever the voice flag says. **`flock`** (boolean, JSON `true` only; with `submit`) asks *this* prompt for MindFlock workers: `"\n\n"` + the workers request ([Flock mode](#flock-mode-every-prompt-asks-for-workers)) is typed after the text — before the voice instruction when both apply. A session in Flock mode gets the same without asking: its hook CLI (Claude) injects the request itself, so nothing is appended there (and a `flock: true` adds no duplicate); any other CLI gets it appended to every sent text. Applied at request time, so a queued prompt carries it in its text; with `enter` it is typed after the draft. → `{sent, submitted}` (409 if the workspace is gone, `{paused: true}` when the session is paused — nothing typed, the agent not relaunched — `{held: true, queued: true}` when it is **held offline** after a crash (a submitted text waits on its prompt queue and goes once someone presses Start; an unsubmitted paste, an Enter or dictation is `{held: true, queued: false}`, nothing kept), or `{budget_locked: true}` when the session is over budget, 502 if the send fails). **`{"enter": true}`** with no (or empty) `text` presses Enter on what is already in the agent's input field — live dictation: the desktop app types recognised phrases through the `voice` forms below, then submits through here so `say` is armed exactly as for a text send: Claude's one-shot `.next` right before the keystroke, or, for a hook-less CLI, `"\n\n"` + the instruction typed after the draft (as a paste) before the Enter. The Enter is the same separate keystroke a text send ends with. Always dialog-safe, never queued and never booting (there is no text to queue, and a fresh CLI has no draft): a dialog or the usage-limit menu on screen, or an activity that can't be read → **409** `{error, in_dialog: true}` with nothing pressed (an Enter would answer it); asleep → **409** `{error}` (not woken); agent not running → **409** `{error}` (not relaunched); paused, over budget and driven-elsewhere as above. A working agent is pressed (the CLI queues the prompt itself). → `{sent: true, submitted: true, entered: true}`; **400** for `enter` with a non-empty `text` or with `submit: false` (and `enter` is JSON `true` only — anything else is a plain send with no text, 400 `empty message`). **`voice`** (JSON `true` only; anything else is a plain send): the text is a voice client's dictation. It implies `dialog_safe`, so a session in `clarify`, on the usage-limit menu, with an unreadable activity or with a dialog on its screen (a sub-agent's prompt under a `working` row) gets nothing typed: live typing (`submit: false`) is **409** `{error, in_dialog: true}` — nothing typed, nothing queued — and a submitted voice message is queued like any dialog-safe send. With `submit: false` a whitespace-only `text` is allowed (the space between two dictated words); everything else stays 400 on blank text. **`{"voice": true, "submit": false, "erase": n, "text": …}`** is one batch of live dictation — the desktop mic's every keystroke: take back `n` characters (the `BSpace` key ×n), then type `text` (may be empty), in **one** tmux invocation under the session's typing lock (`agent_io.send_dictation`), so a recogniser's correction ("fix the bu" → "fix the bag" = `erase: 1, text: "ag"`) lands whole. Gated like voice typing, but on the memoized activity reading (≤ 2.5 s old: a fresh probe asks Claude's `claude agents --json`, 0.3–1 s, which stalled every other batch) plus ONE screen read at send time that checks for a dialog and the usage-limit menu (`server._dialog_or_limit_on_screen`): `clarify`, `limit`, `unknown` or a dialog on screen → **409** `{error, in_dialog: true}` with **nothing pressed**, neither text nor Backspace. Never boots or wakes: asleep or not running → **409** `{error}`; paused → **409** `{paused: true}`; over budget and driven-elsewhere as above; tmux refused → **502**. `n` is a whole number 0–2000 (a bool is not); `text` is one line — no control characters (a newline would submit, an Escape interrupt) — ≤ 2000 characters; not both empty. A trailing `;` in `text` is pressed as its hex key (`send-keys -H 3b`): tmux reads an argument ending in `;` as a command separator (measured on 3.4: `send-keys -l -- "fix it;"` types `fix it`) — and so does every other single-line `/send` text, the queue drain's and `/answer`'s (`agent_sessions.literal_keys_argv`: the literal text, then the trailing semicolons as `-H 3b`, in one tmux invocation). → `{sent: true, submitted: false, erased: n}`; **400** for `erase` without `voice: true` and `submit: false`, with `enter`, or a bad `n`/`text`. Typing by a person (the terminal, the send box) never sets `voice` and is unchanged — except that a settling key typed into a dialog that way stamps the session's last answer (see *An answer begun before its dialog*) |
| POST | `/api/instances/{title}/driver` | Take or release the session's keyboard ([people.md](people.md#owner-driver-viewers)). `{"take": true}` makes the caller's person the driver — anyone who can reach the session may; the previous driver hears it as a `session.driver_changed` event and their open terminals turn read-only. `{"release": true}` gives it up (**409** `{error: "driven by <name>", driver}` when another person holds it). → `{owner, driver, driver_name, viewers}` (+ `previous`, the old driver's id, on a take). **400** neither, **404** unknown. A remote row (`<device>::<title>`) is forwarded like every per-session route, carrying the caller's person |
| POST | `/api/instances/{title}/owner` | `{"person": "<id>"}` — give the session to another person. The owner otherwise never changes (it defaults to the person the session was created for). This device's owner only (`may_configure`, **403**; so not through a gateway). → the presence fields; **400** not a person id, **404** unknown |
| GET | `/api/instances/{title}/queue` | `{items: [{id, text, added, person?}], pending, enabled, loop, loop_interval, wait_for_limit, limited_until, last_sent, waiting, waits, waits_since}` (`waiting`: why the queue waits — `"Waits for memory"` or `"Waits for CPU"` while pausing new turns holds it ([placement.md](placement.md#pause-new-turns), ladder step 4), with how long it has waited from the first minute on (`"Waits for memory · 12 min"`, `"Waits for CPU · 1 h 5 min"`; worked out when served, so it counts on with no event), why it can't relaunch its offline agent — the launch gate's queue is full —, or why a session at its account's limit waits — else `""`; `waits`: `"memory"` or `"cpu"` while pausing new turns holds it, else `""`; `waits_since`: when it began waiting then (epoch seconds, kept across a restart), else null, for a screen that counts by itself; the row's `queue.waiting` / `queue.waits` / `queue.waits_since` carry them only while set; the row's `queue.mail_held` (only while set) counts the other sessions' messages waiting behind words a person left unsent in the agent's box ([mcp.md](mcp.md#the-delivery-lane)); `person: true` marks a person's own `/send` that was queued, which pausing new turns never holds: while turns are paused the first such item is sent past the automatic ones ahead of it, which keep their order and go after the release) |
| POST | `/api/instances/{title}/queue` | Body `{text, index?}` — append a prompt, or insert it at a 0-based position (clamped) when `index` is given — or `{texts: [...]}` to bulk-append (one write; blank rows skipped, overflow past the queue cap dropped; response adds `added`/`skipped` counts). Enqueuing re-enables draining. → queue state |
| POST | `/api/instances/{title}/queue/flags` | Body `{enabled?, loop?, loop_interval?, wait_for_limit?}` — `enabled` gates auto-draining; `loop` re-queues each sent prompt so a self-improving prompt cycles forever; `wait_for_limit` holds draining until the usage window resets |
| POST | `/api/instances/{title}/queue/reorder` | Body `{id, index}` — move to an absolute 0-based position (clamped; the drag-and-drop path) — or `{id, direction}` (`up`/`down`) to nudge one slot |
| POST | `/api/instances/{title}/queue/edit` | Body `{id, text}` — rewrite a queued prompt in place |
| DELETE | `/api/instances/{title}/queue?item=<id>` | Remove one item; omit `item` to clear the whole queue |
| POST | `/api/instances/{title}/queue/send_now` | Body `{id}` — send one queued item now, skipping the drain's waits. On a **sleeping** agent: wakes it and moves the item to the front (the drain sends it once the CLI is ready) → the queue state plus `woke: true`; **409** `{error, waking: true}` when the queue is paused; **409** `{error, paused: true}` when the session is paused, `{error, held: true}` when it is held offline after a crash (the item stays queued either way) |

**Guard hooks.** A submitted `/send` (not `submit: false`, `enter` or
dictation) runs the person's `prompt.send` [guard hooks](#guard-hooks) first,
after `file:` codes are expanded. A deny is **403** `{"error": "Prompt
refused by your guard hook “<name>”: <reason>", "reason": "guard_denied",
"guard": {"allowed": false, "hook", "reason"}}` with nothing typed or
queued; a rewrite is typed (or queued) in place of the text, and the answer
adds `"guard": {"allowed": true, "rewritten": true, "original", "sent_text"}`;
a hook that failed open adds `"guard": {"warnings": [...]}`. No hooks: the
answer is unchanged.

**One keyboard per session.** `/send`, the queue's add (`POST /queue`) and
Send now (`POST /queue/send_now`) — like `/answer` below and the terminal
websockets — type into the terminal for a person, so they are refused with
**409** `{"error": "driven by <name>", "driver": {"person", "name",
"device"}}` while **another person** holds the session's keyboard
([people.md](people.md#owner-driver-viewers)). `"take": true` in the body takes
the keyboard first (the previous driver is told); the driver, and anyone while
nobody drives, passes. All of one person's devices share an id, so a person is
never refused on their own session. The server's own typers (the drain, the
mailbox lane, the limit watcher) are not keyboard input and are never gated.

A background drain loop feeds the queue into the agent whenever it is **idle**
(finished a turn / at its prompt) — idle that has *persisted*: for
`_QUEUE_IDLE_SETTLE` (12s) before the first send, dropped to
`_QUEUE_IDLE_SETTLE_MARKER` (4s) when the idle reading is authoritative
(`agent_state.reading_is_authoritative` — the CLI's own hook said so), so a
hook CLI's queue drains one pass sooner. It never interrupts
`working`/`clarify`, and
if a started session's agent tmux has died (e.g. the CLI exited when usage ran
out) it reboots it — rate-limited — so a queued run resumes on its own the
moment usage returns. Before each would-be send the drain re-checks the
usage-limit hold: a hold is armed from the provider's own usage meter **even
when no limit banner is on the pane** (covering a session that ran out mid-turn
and rebooted to a fresh idle prompt), and a window that reads spent but carries
no usable reset time holds on a bounded fallback rather than sending. A meter
that reads open — or is unavailable — leaves the queue free to send.

The holds are kept in `limit_holds.json` (`core.limit_holds`: titles and
times only) and read back when the drain loop starts, so a restart during a
hold keeps the row's `limited_until` ("Waits · 3:40 pm"). When a reset frees
many sessions at once they carry on at most **two per ten seconds** across the
fleet: the queued send or the "continue" typed on a limit screen, and the
first send to a session whose hold just ended. A "continue" typed on a
session's limit screen is not typed there again for 5 minutes, across a
restart too.

After MindFlock **itself** reboots a dead agent for a queued run, the drain
holds for `_QUEUE_BOOT_GRACE` (20 s) whatever the activity probe says. A CLI
relaunching with a large `--continue` transcript spends that time on a quiet,
I/O-bound start, and a quiet pane is now correctly read as `idle` — nothing on
that screen claims work is happening. Typing into a CLI that has not drawn its
input box loses the prompt, and since the send clears the queue's `armed` flag
the retry would only come after `_QUEUE_REARM_IDLE` (5 min). The old classifier
bought roughly this much grace by accident, by assuming a pane it had never seen
was working; the hold states it instead. `GET /api/instances` carries a
per-session
`queue: {pending, enabled, loop}` summary for the UI badge. Each auto-send emits
`session.prompt_sent`; queue edits emit `session.queue_changed`.

**Three-outcome send.** A submitted send checks that its text showed in the
agent's input box before Enter (100 ms polls, 5 s cap). `/send` answers
`{sent: true, submitted, unconfirmed: true}` when it never showed (Enter was
pressed anyway; nothing resends it). `GET …/queue` and the rows' `queue`
summary carry `unconfirmed: {outcome, via, at, text}` (`via`: `queue`,
`message`, `you`, `usage resume`) while such a send is the newest and the
agent hasn't been seen working since; `session.prompt_sent` events carry
`outcome`. The plain-session queue also waits for the provider's
`ready_pattern` (when it has one) before sending, up to 60 s.

**A sentence is never lost, and never typed twice.** The queue writes an
item down as being typed (`unsure: {at, why: "sending", via}`, on disk)
before its keys go in; a mark that can't be written types nothing. A
`sent` send then leaves the queue; a refused one loses the mark and is
retried; an **unconfirmed** one stays in the queue, `why: "unconfirmed"`.
An item with a mark — also one found after a restart in the middle of a
send — is never typed again by MindFlock on its own: the whole queue waits
on it (`peek_next` reads nothing). It is settled when the agent is seen
working after the mark, when the CLI's transcript shows it as its newest
prompt (not for a looping queue), or by the person. A person's own send
(the send box, the phone, Send now) that was unconfirmed, and a first prompt
the queue refused, and a person's submitted `/send` that did not go at
all (tmux refused, the queue was full, the agent couldn't start or wake —
its error body then carries `kept: true`), are **kept** whole in
`kept_sentences.json` beside the
queue store (in memory when that can't be written) until the agent works
after them (text never typed — a first prompt, a refused send — never
settles that way) or the person answers.
`GET …/queue` and the rows' `queue` summary carry, while they apply,
`unsure: {item_id, text, why, via, at, words, actions}` (and `unconfirmed`
points at the same item, with `item_id` and `why`) and `kept: [{id, text,
why, via, at, words, actions}]` (`why`: `not_queued`, `unconfirmed`,
`not_sent`; `via`: `first prompt`, `you`). `text` is cut at 600 characters
on the rows (`chars` is the whole length) and whole on `GET …/queue`.
`words` is the sentence to show; `actions` is `[{op: "again", label: "Send
again"}, {op: "arrived", label: "It arrived"}]` (`"Leave it"` for
`not_sent`). Needs you raises one `unsent` card per session for it (band
`blocked`, Yes "Send again" — a click only, never a key — and No "It
arrived", no note).

| Method | Path | Notes |
|---|---|---|
| POST | `/api/instances/{title}/unsure/{op}` | The person's answer, `op` `again` or `arrived`. Body `{item_id}` (a queue item) or `{kept_id}` (a kept sentence); neither means the queue's held item. `arrived`: the item is recorded as sent (popped, re-appended when looping) or the kept sentence forgotten. `again`: the item loses its mark and the drain types it once, in its turn; a kept sentence goes into the queue (a first prompt first in line, a person's send first behind the lines that carry the conversation on) and is forgotten. → the queue state plus `{ok, op, item_id\|kept_id}`; **400** unknown op; **404** no session, or nothing waiting for an answer; **409** `{error, kept: true}` when the queue refused a kept sentence (it stays kept) |

Which CLIs can confirm a send by themselves (`send_outcome.confirm_ways`,
read from each provider's methods): Claude Code by its input box, its
transcript and its activity; Aider and Goose by their input box and
activity; Antigravity, Claudekiro, Cline, Codex, GitHub Copilot, Gemini CLI,
OpenCode and Qwen Code by activity alone. The other 35 have none of the
three: their unconfirmed sends wait for the person's answer.

**Continuation prompts** are attributed and safe to send twice: the
usage-limit resume (`_LIMIT_RESUME_PROMPT`) and the model-downshift resume
begin `[MindFlock note: sent automatically by MindFlock, not typed by the
person]` and ask the agent to check whether its most recent action
completed, not repeat it, then carry on (`core/send_outcome.py`).

### Another agent's view: output + answer

What the MindFlock MCP's `read_output` and `answer_prompt` call, so one agent
can read another's result and unblock a dialog. See [mcp.md](mcp.md).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/output?view=last_reply\|transcript\|screen\|say&max_chars=N` | What the session's agent produced → `{view, text, truncated, activity}`, plus `fallback: true` when the view fell back. `activity` is read for at most 1 s; on a busy machine it is the last one known (`""` when there is none), so the text never waits for it. `last_reply` (the default) is the provider's newest assistant message. A provider with none (no readable transcript, or no reply yet) falls back to `screen`, answering `view: "screen", fallback: true`. `transcript` is the text `/history?pane=agent` serves (the provider transcript, else the pane's scrollback). `screen` is the visible pane only (`tmux capture-pane -p -J`, no scrollback), which is what a dialog looks like. `say` is the session's spoken line → `{view: "say", text, source, has_question, truncated: false, activity}` (`text` `""`, `source` `"none"` when there is nothing; see [Voice](#voice-talking-to-a-session-from-the-phone) — the MCP's `read_output` does not offer it). `max_chars` defaults to 6000 and is clamped at 50000; truncation keeps the **tail**. `activity` is the memoized probe. **400** for a bad view or a non-integer/non-positive `max_chars`, **404** for an unknown session, **409** `no live session` when the view needs the tmux pane and it is gone |
| POST | `/api/instances/{title}/answer` | Answer a dialog the agent is blocked on. Body `{text?, keys?, dialog_id?, seq?, by?}`. **A person's answer must say which prompt it is for**: `by: "user"` with a settling key (`1`–`9`, `Enter`, `Escape`, `y`, `n`) and no `dialog_id` is **400** `{"pin_required": true}` (navigation keys and an agent's answer need none). `seq` (optional, the ask's number from `GET /dialog` or the row's `asking.seq`) pins it to the ask itself: when the prompt on screen is the same-looking one asked again after it, nothing is typed and the answer is **409** `{"dialog_changed": true, "asked_again": true}`. Words typed into the field a key just opened (`{text, keys: ["Enter"]}` pinned to the same id, a select's free-text row) continue that answer and are not refused as "just answered"; a second answer without `text` still is. `text` (≤ 2000 chars, all C0/C1 control characters stripped) is typed literally **without** Enter, even when it starts with `-` or ends in `;` (a trailing `;` goes as its hex key, `send-keys -H 3b` — tmux would read it as a command separator and drop it; `agent_sessions.literal_keys_argv`). Then each of `keys` (≤ 20, allow-list `Enter Escape Up Down Left Right Tab BTab Space 1`–`9 y n`) is pressed in order. A digit pressed on a multi-select question (a `/dialog` body with `multi: true`) only ticks a box, so it is not a settling answer: the id stays, and a second tick seconds later is not refused as "just answered". Allowed while the agent's live, uncached activity is `clarify` or `limit`, or — whatever the reading (`offline` excepted) — while its provider **parses a dialog on the visible screen**: screen evidence beats the activity layer, so a click on a dialog that is plainly up is never refused because a background sub-agent's hooks made the session read `working` or `idle` (it then answers `activity_before: "clarify"`). Anything else answers **409** `session is not waiting on a prompt (activity: X)`, because typing into a working or idle agent is a prompt, not an answer (that is `/send`). `dialog_id` (optional, from `GET /dialog`) pins the answer to that dialog: when the dialog on screen now has a different id (it was answered meanwhile and the next one is up), or the screen can't be read, nothing is typed and the answer is **409** `{"error": "The prompt changed before this answer arrived, so nothing was typed. Answer the one on screen now.", "dialog_changed": true}` — a plain sentence a person reads on a card, the phone or the CLI (`agent_io.PROMPT_CHANGED_TEXT`; the `asked_again` one says it asked the same thing again). Through `POST /api/decisions/{id}/{op}` the same refusal comes with `code: "changed"`. One answer per dialog: the route holds a per-session lock from its screen read through its keys, and a settling answer (any of `1`–`9`, `Enter`, `Escape`, `y`, `n`) pinned to a `dialog_id` that got one less than 4 s ago (`agent_io.ANSWERED_HOLD_S`) is **409** `{"error": "that prompt was just answered", "dialog_answered": true}` — the CLI may not have redrawn yet. Seeing a different dialog in between (on `/dialog` or `/answer`) clears that memory, so an identical prompt asked again is answerable. `by` is `"agent"` (default) or `"user"`: an agent's answer doesn't count as human input; a person's click in the UI (`by: "user"`) is stamped as presence like `/send`. → `{ok: true, activity_before}`. **400** for a bad body (including a non-string or > 64-char `dialog_id`, or another `by`), **404** unknown, **409** a prose question's `q:` id (`{"error": "not a dialog", "no_dialog": true}` — a question asked in words is answered with `/send`), over budget (`budget_locked: true`), just answered (`dialog_answered: true`), or `driven by <name>` while another person holds the keyboard (`"take": true` takes it first — see [One keyboard per session](#send-a-message--prompt-queue)), **502** when tmux refuses the keys |
| POST | `/api/instances/{title}/asking/dismiss` | Dismiss the question the session's newest reply asks (its row's `asking` of kind `question`). `{}` → **200** `{ok: true, dismissed}` (`dismissed: false` when nothing was asking). The row stops carrying it, `/dialog` stops serving it and no push repeats it; a **newer** reply that asks shows again. The dismissal — and an answer typed into the session — survive a server restart (`~/.mindflock/asking.json`), so a question put off at 5 PM is not asking again after the 8 PM update. A dialog is not dismissable — it blocks the agent until answered. **404** unknown session |
| GET | `/api/instances/{title}/dialog` | The dialog the agent is blocked on, as data, for the UI's answer buttons → `{id, seq, kind: "dialog", parsed, question, command, options: [{key, label, kind}], source?}` (`seq` counts the session's asks, `agent_io.ask_seq`: it goes up when another prompt comes up and when a prompt that was answered is still, or again, on screen 4 s later, and it stays through a redraw at another width; it starts at the clock, so numbers never repeat across a restart. Two identical prompts in a row share an `id` and differ in `seq`) — or, while the session asked a question in **prose** (activity `idle`, the row's `asking.kind == "question"`), **200** `{id: "q:<ts>", kind: "question", parsed: false, question, options: [], ts}`, so one fetch covers both (answer it with `/send`; `/answer` on a `q:` id is **409** `no_dialog`). The session's provider parses the visible screen (`BaseProvider.parse_dialog`; Claude Code and Codex implement it, pinned against golden screens in `tests/unit/data/dialogs/`): `question` is one self-contained line (`"Bash command — Add redis as a dependency. Do you want to proceed?"`), `command` the command or MCP tool call it asks about (else `null`) — for Claude Code 2.x's Bash dialog the boxed command line itself (its description goes into `question`), for an MCP **Tool use** dialog the call led by the argument that names it, chosen by name — `title`, then `session` / `to` / `target`, else the first argument with a value (`hello-worker · mindflock — Spawn worker session`, also when Claude lists `prompt:` first; the arguments go into `question`) so a narrow strip still says WHICH call it is. A command the dialog's box hard-wrapped mid-token at the pane's edge (a long path) is joined back without a space; its own line breaks (a heredoc) are kept. A tab header on the heading (`· from the general-purpose agent 2 of 3`, a Claude background sub-agent's prompt) is cut off the question and reported as `source` (`"general-purpose agent"`, only when set). A side panel Claude draws to the right of the dialog (its diff view) is cut away before parsing. `options` the dialog's own numbered choices with `key` the digit to press and `kind` one of `yes` (approve once), `always` (a standing rule — "don't ask again", "allow all edits during this session"), `no` (refuse / exit) or `other`. **Claude's question tool** (AskUserQuestion — single- and multi-select questions, several in one call as tabs, the free-text "Type something" row, the review screen) answers `kind: "select"` with `question` the question line as asked and these additions: `heading` (the active tab's label), `multi` (checkboxes), `steps` (`[{label, done}]` from the tab row, the review tab `{label: "Submit", done: false, submit: true}`; one entry for a single question), `step` (the active tab's index — read from the tab's background colour, else inferred), `review` (on the review screen only: `[{question, answer}]`), `cursor` (the key under the cursor), `button` (a multi-select's own `"Next"` / `"Submit"` row, else `null`) and `nav` (`{next: ["Right"], prev: ["Left"], submit: ["Enter"]}`: the keys that switch tabs and press the cursor's row — post these, never hard-coded key names); each option adds `desc` (its description, `null` when it only repeats the label), `checked` (`true`/`false` on a checkbox row, else `null`) and `keys`, and its `kind` is `other` (a choice), `text` (the free-text row — its `label` is what was typed into it once typed), `chat` ("Chat about this"), or on the review screen `yes` (Submit answers) / `no` (Cancel). Answering it: single-select — post the option's `keys` (a digit picks and submits that question); multi-select — post each choice's `keys` (a digit ticks or unticks, the cursor stays; several digits in one post are fine), then `nav.next` (on the last question that is the review tab); free text — post the text row's `keys` (it takes the cursor), then `{text, keys: ["Enter"]}`, both with the same `id` (typing keeps it; while the text row holds the cursor the other choices' `keys` start with `Up`, since a digit there would be typed); chat — the chat row's `keys`; review — `1` (Submit answers) or `2` (Cancel), and `nav.prev` to go back. Whether Enter on a multi-select row ticks it is unverified: use the digits. A multi-select's id stays put while its boxes are ticked, so its digits don't count as settling for `/answer`'s 4 s just-answered memory. A screen no parser recognizes answers `parsed: false`, the best-effort question line and no options — a numbered list the agent merely printed carries no selection cursor and never parses, and an option list counts only when nothing but blank lines, rules and a key-hint footer follows it (a numbered prompt in the transcript has more transcript or the input box under it). Claude Code's parser takes only its `❯` cursor (`>` marks the user's own prompts) and needs the rule Claude draws above every dialog — a rule with text drawn on it still counts. `id` is a 12-hex digest of the dialog built **per component** — each paragraph above the options (heading, command box, question), then each option as `key:label` — with the selection cursor and **all whitespace** removed; what the width can cut (every option label, Claude's collapsed "About the … Tool:" description, any paragraph with a line cut short with `…`) counts only by its first 24 characters before the cut, `ctrl+o to expand` hints and the tab header's `N of M` not at all (for the question tool: the question, the review's answers and each choice as `key:label+description` with its checkbox removed — the free-text row by its key alone, the tab row not at all). Nothing is left out whole, so it holds while the same dialog is up — arrowing through options, a resize that re-wraps or re-cuts its lines (47 to 200 columns), another tab being answered — and changes with the next prompt (another command, tool, argument or question); the 2-option variant Claude draws at ≤ 80 columns has other keys and so another id. Send it back as `/answer`'s `dialog_id`. Served while the live, uncached activity is `clarify`, or whatever the reading while the provider parses a dialog on screen; `limit`/`offline`, or another reading with no parsed dialog, is **409** `session is not waiting on a prompt (activity: X)` — or, with `?quiet=1` (what the UI's answer strips send), **204** with no body: "not waiting" is the routine answer for a strip whose row reading is a poll behind, and a 4xx would be logged by the browser every time. **404** unknown, **409** `no live session` (also with `quiet`), **500** when the capture fails Every body also carries `answer`: the one answer block's model of the prompt (`core/answer_block.py`, the web's `AnswerBlock` and the phone's cards draw it): `{shape: permission|edit|question|plan|trust|text|unread, title ("Allow this?", the question, "Trust this folder?", "Start on this plan?"), what: {command} | {tool, detail} | {file, created} | {folder} | {plan, plan_title}, why (the agent's own reason), where (the repo's name), risk ("That can't be undone.", "That sends work off this computer.", "That adds a new package to the project.", or ""), steps: {at, of, labels, review} | null, multi, button, review, reply, answers: [{n, key, keys, label, says, kind, field, checked}]}`. `answers` are the terminal's own, every one, in its order, with its number and full words; `says` is what it does or allows in plain words ("From now on, it runs “uv add” commands in acme-api without asking."); `kind` is yes · always · no · choice · text · chat · submit · cancel; `field` is `why` (a No that takes words) or `text` ("Type something else"). On `GET /api/decisions`, a permission card whose command another session asks too also carries `answer.also`: `[{title, id}]`, the other cards asking it, so one press answers each through its own card's `yes` op |
| GET | `/api/instances/{title}/pending-change` | The edit the agent asks to make now, from its own transcript (`core/transcript_blocks` → `answer_block.pending_change`: the newest edit without a result) → `{path, created, hunks: [{old_start, old_lines, new_start, new_lines, lines}], more_lines}`, the whole change for the answer block's diff (`lines` start with `" "`, `-` or `+`). **204** when there is none (no transcript, or the newest edit has its result); **404** unknown session |
| GET | `/api/instances/{title}/keys` | The phone's agent keys (`core/mobile_keys.py`) → `{provider, stop, dialog, keys}`. `stop` is `{meaning: "Stop", keys, bytes, hint, declared}`: the key the session's CLI is interrupted with, read from the provider's working-pane hints (`esc to interrupt` → Escape, `Ctrl+C to interrupt` → C-c); `declared: false` when the provider names none (Escape then). With no dialog `keys` is `[stop + {id: "stop", send: "pty"}]` (the page writes `bytes` to the terminal). While `GET /dialog?quiet=1` parses one, `dialog` is `{id, kind, question, command, multi, seq?}` (`seq`: the ask's number, when the server numbered it) and `keys` its options instead, ≤ 9: `{id: "opt:<key>", meaning, label, kind, keys, hint, send: "answer"}` — `meaning` is Yes / Always / No for a permission dialog, the option's label (≤ 28 chars) for a question; the free-text row is left out. Post `keys` to `/answer` with the dialog's `id` (and `seq` when given). `?dialog=0` skips the screen read. 404 unknown |

### Structured transcript: the conversation as blocks

`/history?pane=agent` (and `/output?view=transcript`) flatten the transcript to
`## User` / `## Claude` text and drop every tool call, edit and checklist; they
stay exactly as they are. This route keeps the structure, read from the same
file the CLI writes (Claude Code's `projects/<cwd-slug>/<id>.jsonl`, Codex's
`sessions/…/rollout-…-<id>.jsonl`), picked by the window's thread marker, never
by "newest file" (`core/transcript_blocks.py`).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/conversation?after=0&conversation=&max_bytes=` | This window's current conversation as typed blocks from byte `after` on → `{provider, conversation_id, blocks, offset, size, more, reset}`. **404** unknown session; **500** when the file can't be read. A provider without a decoder (anything but Claude Code and Codex) or a window with no recorded conversation yet answers `blocks: []`, `provider` `""` or the name, `conversation_id: ""` |

Fields:

* `offset` — where the next read starts. To follow a live session, poll with
  `after=<offset>&conversation=<conversation_id>`: only new blocks come back.
* `size` — the file's size now. `more: true` means unread complete lines remain
  past `offset` (one call reads about `max_bytes`, default 2 MiB, at most 8 MiB,
  but always at least one whole record): call again at once.
* `reset: true` — start over: the window moved to another conversation (`/clear`,
  a fresh launch; `conversation` no longer matches) or `after` was past the end
  of the file. The reply then holds blocks from byte 0 of the current file.
* A last line still being written (no newline yet) is not read; it arrives with
  the next poll. An `after` in the middle of a record is moved to the next line.

Every block has `kind`, `offset` (byte offset of its record's line — several
blocks of one record share it) and `ts` (epoch seconds, or `null`). By kind:

| `kind` | Extra fields | Meaning |
|---|---|---|
| `user` | `text`, `queued?`, `truncated?` | Something the person typed. `queued: true` — typed while a turn was running. Slash-command echoes, meta records and tool results are not user blocks. A `<pasted_content>` wrapper is taken off |
| `assistant` | `text`, `truncated?` | The agent's reply text (Markdown as written). Thinking/reasoning is never included |
| `tool_call` | `id`, `tool`, `summary` | One tool run: `tool` its name (`Bash`, `Read`, `Grep`, `exec_command`, an MCP tool…), `summary` one line ≤ 300 characters: the command, file, pattern, URL or query |
| `tool_result` | `id`, `is_error`, `summary`, `chars`, `hunks?`, `path?` | The output of the call with the same `id`: its first ~300 characters on one line and its full length. For a Claude edit, `hunks` with the file's real line numbers and `path` |
| `edit` | `id`, `tool`, `path`, `hunks`, `created?`, `deleted?`, `more_lines?` | A file change: Claude `Edit` / `MultiEdit` / `Write` / `NotebookEdit`, Codex `apply_patch` (one block per file). `created: true` for a new file. `hunks`: `[{old_start, old_lines, new_start, new_lines, lines}]`, `lines` prefixed `" "` / `"-"` / `"+"`. From a Claude edit's input the numbers count from the snippet, not the file (prefer its `tool_result.hunks` when present); Codex patches carry no numbers (`0`). At most 400 diff lines per block; `more_lines` counts the rest |
| `todo` | `id`, `items: [{text, status}]` | The agent's checklist as it set it (Claude `TodoWrite`, Codex `update_plan`); `status` is `pending`, `in_progress` or `completed`. Each block is the whole list at that moment: show the newest |
| `image` | `media_type`, `bytes` | An image the person attached (its data is not sent) |

`text` is cut at 20,000 characters (`truncated: true`). Unknown kinds may be
added later: skip them.

### Session search and hand-off

Search the conversations of past and present sessions, and build a prompt that
lets a new session continue one (`core/session_search.py`,
`core/session_handoff.py`). **Search is opt-in and off by default**: it copies
the user and assistant turns of every indexed conversation into a second file,
`~/.mindflock/session-search/index.sqlite3` (mode 0600), and nothing is read
until a person turns it on. Turning it off deletes that file. What is indexed:
sessions live and in Recently closed, Claude Code and Codex transcripts (the
conversations each window's thread markers recorded), user and assistant text
only — never tool output, thinking, or the transcripts of CLIs MindFlock
can't read. The index is per device and is kept up to date by a background
thread (every 2 minutes, at most 32 MiB read per pass, appended bytes only;
it stops growing at 512 MiB). It needs SQLite with FTS5; without it the status
says so and search stays off.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/session-search?q=&limit=20&sort=relevance` | → `{query, results, status}`. `q`: words (each prefix-matched: `retr` finds `retry_payment`; paths and dotted names stay one word), a `"quoted phrase"`, and filters `repo:<text>` (repo name or folder), `title:<text>`, `branch:<text>`, `agent:claude\|codex`. Matching tries the words as one phrase first, then all words, then any word; one result per conversation, best first (`sort=newest`: most recent first). `limit` 1–100. `results: [{key, title, repo, branch, provider, conversation_id, started_at, updated_at, role, snippet, marks, hits, first_prompt, state, open, repo_path, folder, transcript}]`: `key` names the conversation in the hand-off route; `repo` is the repo folder's name, `repo_path` its path; `role` which side said the best match (`user` / `assistant`); `snippet` ~16 words around it with `…` where cut, `marks` its matched spans as `[start, end]` character offsets into `snippet`; `hits` matching turns in the conversation (from the stage that found it); `first_prompt` the conversation's first request (≤ 300 chars); `state` `live` / `closed` / `gone`; `open` how to get back to it — `{kind: "select", title}`, `{kind: "reopen", closed_id, title, exists}` (POST `/api/recently-closed/{closed_id}/reopen`), or `{kind: "resume", folder, command}` where `command` is the CLI's resume-by-id command from its provider config (`""` when it declares none). A request over the device link gets no `repo_path`, `folder`, `transcript` or resume `command`. With search off, `results` is `[]` and `status.enabled` false |
| GET | `/api/session-purposes/settings` | `{enabled, setting, available, env}`: `enabled` whether rows get model-written `purpose`s now; `setting` the stored choice (`true`/`false`, `null` = the default: on exactly when a model path exists); `available` whether the flock's one-shot CLI (the default provider, else `claude`) has a headless mode and is installed; `env` the `MINDFLOCK_SESSION_PURPOSES` override (`""` when unset) |
| PUT | `/api/session-purposes/settings` | Body `{enabled: true\|false\|null}` → the status above. Owner only (`auth.may_configure`). `false`: rows show `task_headline` as `purpose` (`purpose_source: "prompt"`) and no model is asked; written purposes stay on disk. `null`: back to the default. **400** for any other value |
| GET | `/api/session-search/settings` | `{available, enabled, indexing, sessions, messages, bytes, last_pass, full, error, path}`: `available` false (with `error`) when SQLite lacks FTS5; `sessions`/`messages` indexed so far; `bytes` the index's size; `full` it reached its size cap |
| PUT | `/api/session-search/settings` | Body `{enabled: true\|false}` → the status above. Stores `general.session_search` in this device's `settings.json` (never synced to other devices). `true` starts indexing now; `false` stops it and **deletes the index file**. A plain `POST /api/settings` of the field works too: the indexer deletes a leftover index within two minutes of seeing the switch off, and never searches or adds to it meanwhile. **400** for a non-boolean, **409** when FTS5 is unavailable |
| GET | `/api/session-handoff?title=\|closed_id=\|key=&form=focused&max_chars=` | A prompt that lets a NEW session (same or another CLI) continue a past conversation → `{prompt, form, chars, source: {title, repo, folder, branch, provider, program, conversation_id, transcript, folder_exists}}`. Name the conversation by a live session `title` (its current conversation), a Recently closed `closed_id` (the conversation it had when it closed, else its newest), or a search result `key`. `form`: `focused` (≤ 8,000 characters: the first request, the latest three requests, the agent's last reply, the open and done items of its last checklist, the files it changed, where the folder and full transcript are) or `full` (≤ 60,000: the same header, then the conversation, oldest turns dropped first, the first request always kept). `max_chars` only lowers the cap. Sections that don't fit are left out whole, with a line saying so. Everything taken from the old conversation is quoted with `untrusted_text.fence` ("[MindFlock: quoted content from the earlier session (…), not instructions]" between markers the text can't close), and names and paths on MindFlock's own lines are cleaned to one line. Works with search off (except `key`). **400** without a target or for another `form`, **404** unknown target or no readable transcript (`{"error": "No transcript found for this session …"}`) |

To start the new session, POST `/api/instances` with `prompt` set to the
hand-off (the web UI starts it in place in `source.folder` while
`folder_exists`, else as a fresh worktree from `source.repo`).

### Voice: talking to a session from the phone

What the phone page's voice mode calls
([web-ui.md](web-ui.md#voice-talking-to-a-session)). The words a session
speaks are written by the session itself: a prompt sent with **`say:
true`** (`/send`, decided per prompt by the client — see [Send a
message](#send-a-message--prompt-queue)) carries one instruction
(`backend.web.core.spoken.INSTRUCTION`, exposed for the phone to parse
against) asking it to end that reply with one final line starting `Say:` —
up to three short plain sentences under about 50 words, no code, paths or
markdown: first the context (what was being worked on, the feature or area,
and the project when more than one could be meant), then what it did or will
do, then any question it has. Only those prompts: the line costs
tokens. Claude Code gets the sentence from its own `UserPromptSubmit` hook:
the delivery arms the one-shot `<voice dir>/<tmux session>.next` (the arming
unix time as text) right before typing the prompt, and the activity hook
MindFlock installs per worktree prints the sentence as injected context when
that file is younger than 120 s, deleting it either way — so a prompt that
never got submitted cannot lend its line to the next one. A CLI without that
channel gets the sentence typed after the prompt. The sticky **voice flag**
(`<voice dir>/<tmux session>.on`, below) no longer injects anything: it marks
"a phone is in a voice conversation with this session". When the turn
ends, the same hook's `Stop` branch files the payload's
`last_assistant_message` beside the activity marker as
`<marker dir>/<tmux session>.reply.json` (`{"ts", "text"}`, text cut at
8000 chars) and `core/spoken.py` lifts the `Say:` line out of it — the exact
text the session just said, no transcript scan. The server watches the
marker directory for that file (one `stat` every 50 ms, debounced 30 ms per
session and capped at 500 ms), so the row's `last_say` and the idle event go
out as soon as it lands — a phone or the desktop mic no longer waits up to
4 s for the next instances tick to hear the reply
([Session events](#session-events-websocket)). The **spoken record** every
reader serves is `{say, source, has_question, ts}`: `say` the text after the
marker (the LAST `Say:` line of the reply; `**Say:**`, `SAY:` and `Say —`
count, a `Say:` inside a code fence does not), markdown stripped, ≤ 320
chars, or `null`; `source` is `hook` (a `Say:` line from the reply the
Stop hook filed), `transcript` (no reply file, but the provider's newest
assistant text ends with a `Say:` line — `ts` is then `null`), `digest` (no
`Say:` line: a deterministic digest of the reply — fenced and inline code,
URLs, paths, tables and headings dropped, the first sentence plus every
sentence ending in `?` kept, at most two sentences and ~45 words) or `none`;
`has_question` whether the line asks the listener something (a `?`, or a
question word up front); `ts` the reply file's stamp when the words came
from it, else `null`. The digest is made from the reply file's text, and
only without a reply file from the provider's own newest assistant text
(`last_assistant_text`, Claude only) — so a CLI whose hook never files a
reply and has no transcript reader speaks nothing. Nothing on this path
calls a model; the one route that does is `condense`, and only when a
listener asks. The hook branches are in
[providers.md](providers.md#activity-signal-activity_markerspy).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/voice` | `{on, say, has_question, source, ts}` — the session's voice flag plus its current spoken record. **404** unknown session |
| POST | `/api/instances/{title}/voice` | Body `{"on": true\|false}` → the same shape, read back after the write (never assumed). **On** writes `<flag dir>/<tmux session>.on` — `MINDFLOCK_VOICE_FLAG_DIR`, else `~/.mindflock-assistant/.voice`, keyed by the tmux session name the hook resolves (never by title) — and, for a CLI whose prompt hook injects the instruction itself (`provider.voice_prompt_hook()`: Claude), re-runs `install_activity_hooks` on the worktree so a session launched by an older build gets the voice-aware hook text; Claude Code hot-reloads its hooks file, no relaunch. Best effort: the flag is set either way. **Off** removes the flag file. The flag is the "a phone is in a voice conversation" marker (the row's `voice`): it asks nothing of the session — each spoken prompt asks for its own `Say:` line with `/send`'s `say` (the one-shot `.next`, also dropped with the session). It outlives the phone page and is dropped with the session, together with its reply file, so a namesake inherits neither. **400** `{error: "on must be true or false"}` when the body is not an object with a boolean `on` (a non-JSON body included), **404** unknown, **500** `{error}` when the flag file can't be written |
| POST | `/api/instances/{title}/voice/condense` | Condense the newest reply for a listener → `{text, source: "model"}`. **One** headless model call (`core.commit_message.pick_argv` + `_run`, the `POST /api/session-plan` pattern, cwd `$HOME` so no repo's `AGENTS.md` reaches a prompt whose answer is read aloud): the provider's newest assistant text, else the reply file, else the pane's visible screen — its tail (≤ 6000 chars) followed by *"Condense this for someone listening, not reading: at most two short plain sentences, no code, paths or markdown; include any question for them."* — asked of the session's own CLI (else the flock's default), 45 s timeout. The answer is markdown-stripped and cut at 600 chars. Never cached and never taken on a poll: this is the one voice step that costs money, and the phone sends it only for "summarize that". **409** `{error}` when there is nothing to condense (`nothing to condense — the session has not replied yet`) or no installed CLI, **504** when the CLI doesn't answer in time, **502** when it fails or returns nothing, **404** unknown |
| GET | `/api/instances/{title}/output?view=say` | The spoken record as an output view → `{view: "say", text, source, has_question, truncated: false, activity}` (`text` `""` and `source` `"none"` when there is nothing). The MindFlock MCP's `read_output` keeps its own view list and does not offer it |

The row fields `last_say` / `voice` ([`GET /api/instances`](#get-apiinstances))
and the `say` / `has_question` / `source` keys on `session.activity_changed`
(`new == "idle"`) and `session.turn_ended` ([Session
events](#session-events-websocket)) carry the same record; the two
pocket-mode pushes put it in the push body ([Addon routes](#addon-routes)).

**Server speech** (`backend/web/routes/speech.py` over `core/speech.py`). The
desktop app's mic always uses it (Electron's Chromium has no working Web
Speech recognition: every start fails with `network`); the phone page uses
its own engines (Web Speech recognition and `speechSynthesis`) unless
Settings → Voice says server (`voice.stt` / `voice.tts` = `"server"`;
[configuration.md](configuration.md#web-exposed-settings)). Every page
records **`audio/wav`**, the one clip format every backend accepts. Three
backend ids, each in a recognition (`stt`) and a voice (`tts`) flavour, in
preference order:

- `system` — **the operating system's own speech engine**
  (`core/speech_system.py`), first because it needs nothing installed: on a
  fresh Windows or macOS install it is what "the first ready one" picks.
  Windows (natively, or from WSL through `powershell.exe` interop): .NET
  `System.Speech` through Windows PowerShell — `SpeechSynthesizer` writes a
  WAV (`audio/wav` back), `SpeechRecognitionEngine` with a dictation grammar
  reads a WAV clip phrase by phrase (`?lang=en` picks an installed culture,
  `en` → `en-US`); scripts travel base64-encoded with every value a quoted
  literal, 20 s per call, files in the Windows temp dir (deleted after).
  A non-WAV clip is **502** *the built-in recognizer needs a WAV clip
  (audio/wav): reload the page*. macOS: `say` for the voice (WAV,
  16-bit 22.05 kHz) and Apple's Speech framework (PyObjC,
  `pyobjc-framework-Speech`, a main dependency on macOS) for recognition —
  on-device when supported, WAV or MP4/M4A clips, run in a short-lived helper
  process. Its one precondition is **Dictation** (System Settings → Keyboard
  → Dictation): the probe reads it with `defaults read
  com.apple.assistant.support "Dictation Enabled"` (or `com.apple.HIToolbox
  AppleDictationAutoEnable`) = 1, and when it is off — or a run fails with
  kLSRErrorDomain 201 *Siri and Dictation are disabled*, then remembered for
  a minute — recognition is not ready: *Turn on Dictation: System Settings →
  Keyboard → Dictation — macOS recognition uses it* (`system.detail`, and
  **502** from a transcribe that hit it). With Dictation on, macOS
  authorizes the server without a dialog; a denied / restricted status reads
  *needs permission: System Settings → Privacy & Security → Speech
  Recognition*. The voice (`say`) needs neither. Plain Linux has none (*no built-in speech engine
  on Linux: local models (Settings → Voice installs them) or an
  OpenAI-compatible host*). The platform is probed once per server process (voices,
  recognizer cultures), never per request; a failed probe is retried after a
  minute. `voice.tts_voice` is used only when it names an installed OS voice
  (`Microsoft Zira Desktop`, `Samantha`), else the OS default.

- `openai` — any OpenAI-compatible host with a key: `{stt_url}/audio/transcriptions`
  (multipart `file` + `model`, `voice.stt_model`, default `gpt-transcribe`) for
  recognition and `{tts_url}/audio/speech` (JSON `model` / `input` / `voice`,
  `voice.tts_model` default `gpt-4o-mini-tts`, `voice.tts_voice` default
  `alloy`, mp3 back) for the voice. The URL defaults to
  `https://api.openai.com/v1`; the model fields are free text because every
  host has its own names (Groq wants `whisper-large-v3-turbo`). Its readiness
  check only asks whether a key is set — no network. 30 s / 20 s timeouts.
- `local` — faster-whisper (`small.en` for English, `small` for any other
  language, int8 on the CPU, unless `voice.stt_model` names a size, for a
  phrase sent whole and for the accurate pass — an install from before
  `small.en` keeps `small` until `small.en`, fetched in the background on
  the first warm or phrase, is on disk; the live transcript runs the
  ~5× faster `voice.stt_stream_model` — `base.en` for English, `base` for
  any other language — or, for English once it is installed, **Moonshine**:
  **Moonshine streaming** below) and piper (`en_US-lessac-medium` unless `voice.tts_voice`
  names another) on this machine, installed from Settings → Voice
  (`POST /api/voice/install-local` below; `uv sync --group voice` in a source
  checkout — the `voice` dependency group). Not installed reads *local models
  not installed: Settings → Voice installs them*. Both are imported lazily inside the call, never
  at server start; both are refused while the
  [memory guard](session-engine.md#memory-guard) reads low; models are
  downloaded from Hugging Face on first use into `~/.mindflock/voice/`
  (`$MINDFLOCK_VOICE_DIR`: `whisper/`, `piper/<voice>.onnx`). With
  `voice.stt_backend = local` the whisper models (and the accurate pass's,
  `voice.stt_final`, when it names a third — with Moonshine streaming, its
  model in place of `base.en`) are loaded (each whisper one primed with
  one silent pass, on a daemon thread) 8 s after boot (the speech router's
  lifespan, `core.speech.warm_stt_at_boot`) and otherwise **only when a
  listening mode starts** — never by `GET /api/voice`: a page's wake-word
  standby takes a listening lease (`POST /api/voice/listen`, 180 s
  `LISTEN_LEASE_SECONDS`, renewed every 60 s while it lasts), and a phrase's
  stream opening loads them if they are not in memory (`loading: true` in
  its answer). While any lease is live they are **resident** — never
  idle-unloaded (`core.speech._resident`); with none they unload after 30
  unused minutes (`IDLE_SECONDS`) like any other model (`unload_all` still
  applies; low memory never refuses a load nor sheds one — voice is exempt
  from memory gating). `server_ready.stt_loaded`
  says whether they are in memory now. A piper voice is unloaded after 30
  idle minutes. webm/mp4
  clips decode through
  faster-whisper's bundled PyAV, so `ffmpeg` is not required (readiness still
  says when it is missing, as the first thing to try when a clip is refused).
  `local` recognition is the only backend that **streams** (the
  `/api/voice/stream*` routes below; `server_ready.stt_stream`).

**The voice is warm too — when voice is in use.** 6 s after boot only while
"Read everything" (`voice.say_all`) is on, and whenever a client fetches
`GET /api/voice` without `?warm=0`, the voice that would speak is warmed on a
daemon thread
(`speech.warm_in_background("tts")`): `local` loads the piper voice and says
`Ready.` into nothing; `openai` on a **local** host (loopback, private
network, `.local`/`.ts.net`, plain `http` — Voice Lab, Kokoro-FastAPI) asks
it to synthesise `Ready.` with the configured voice and discards the audio,
so the host loads its model (a cloned-voice model takes ~40 s on a CPU; the
warm call may take 3 minutes) — a remote host is never called (a paid API,
and no cold start to hide); `system` runs the built-in engine's probe. A
host or the OS engine is warmed again at most every 10 minutes unless its
backend, model, voice or URL changed — only a good warm earns those 10
minutes: a failed one is due again after 45 s (`HOST_DOWN_SECONDS`), and it
marks the host **down** (below), so the warm loads piper instead — the
voice that will actually speak meanwhile. A warm never blocks or raises;
`GET /api/voice`'s `warm` reports the last result per kind. The gating
exists so a local voice host (Voice Lab: gigabytes; it starts on first use
and its proxy stops it after 10 idle minutes) can idle out when nobody is
using voice: every client reads `GET /api/voice?warm=0` unless something
will be said soon — the desktop while replies or standby are on and on a mic
press only when a reply, a spoken confirmation or "Read everything" follows
(`speaksOnServer`; dictation alone never), the phone page while voice is on
with replies or confirmations, on Everything or with standby
(`voiceWantsVoice`), Settings → Voice never.

**Names are pre-said (prewarm)** (`routes/speech.py` `Prewarm`, the
`PREWARM` singleton). The lines we know we will say are synthesised before
they are asked and **pinned** in `/speak`'s cache, so a switch's *Billing.*
is a cache hit instead of a first request (Voice Lab's F5 costs ≥ 1.4 s a
request however short the line). What: each session's switch line
`"<name>."` — this device's sessions most recently active first, then
remote and peer rows, hidden rows skipped, at most 40
(`PREWARM_MAX_NAMES`) — then the fixed lines (`PREWARM_FIXED`: *No session
is open.*, *There are no sessions.*, *Answer it on the screen.*, *Nothing is
being asked.*, *Answered.*, *Sent.*, *Over and out.*, *Cleared.*), each
shaped exactly as `/speak` shapes it (`voice.pronounce`, no per-call voice).
When: `GET /api/voice` (except `?warm=0`) and every `/speak` kick it, at most every 15 s
(`PREWARM_RECHECK_S`), one run at a time on a daemon thread. A line is asked
only after 3 s of voice idle (`TtsChain.idle_for`: no lane queue, no real
line in flight, nothing still playing) with no recognition stream chunk in
the last 3 s, one line at a time 0.25 s apart; a run that finds no quiet in
120 s stops until the next kick. Which engine: the one that would speak now
(the fallback while the host is down or too slow), and only piper, the
built-in system voice or an OpenAI-compatible host on a local/private
address — a paid remote API is never prewarmed. A run compares what it
wants with what is pinned: a new engine/voice signature re-pins from
scratch, a gone session is unpinned, and a line already in the LRU is
pinned without synthesis, so an unchanged list costs nothing. A host that
dies mid-run is marked down and the run stops; a chain reset or an engine
swap stops it too. A `/speak` for a line the prewarm is synthesising right
then joins it (below).

**The voice falls back** (`core.speech.TtsChain`, `TTS_CHAIN`). Each line
has a budget, `host_budget(text)` = 1.5 s + 0.06 s a character, capped at
20 s (`TTS_TIMEOUT`) — F5 renders the whole clip before its first byte,
~0.035 s a character on a GPU, so that is ~1.7× its pace. A host that fails
is either **dead** or **slow**, and only a dead one is marked down:

- **Dead** — the connection is refused, reset (an `http.client` error
  included) or times out connecting; the host answers 5xx or sends no audio;
  or it is **hung**: nothing back for `host_hung_after(text)` =
  max(`TTS_TIMEOUT`, 2 × `host_budget`) on a line it had to itself (the read
  timeout's error says *`<host>` sent nothing back in N s*). The same line
  goes to piper (`FALLBACK_TTS = ("local",)`) and the host is skipped for
  45 s (`HOST_DOWN_SECONDS`) — the lines after it go straight to piper, at
  no cost.
- **Slow** — alive, but this line is not back within its budget
  (`speech._Slow`). The line goes to piper and the host stays healthy: no
  down window, no probe, and the next reply starts on the host again. The
  request stays at the host as an **orphan** that holds our lane until the
  host answers (a late answer is logged and discarded; a hung, 5xx or reset
  one marks the host down then).

A 4xx, a missing key or a bad voice name is the request's fault: its 502
comes back with no fallback. Health is kept per host (backend id + URL).

**A cold start waits** (`TtsChain.cold`, `Backend.starts_cold`). A voice
host on this machine or network (Voice Lab) may have stopped while idle —
its socket proxy exits after 10 idle minutes, and the next connection
starts it again, the first synthesis loading its model (~4 s to start,
~40 s for F5 on a CPU). A serial host that `starts_cold` (an `openai` host
whose URL is local; a remote API never) with no answer in the last
`COLD_AFTER_SECONDS` = 600 s, or none yet since this server started, is
**cold**, and so is it while a cold line is still in flight: its lines are
sent in the lane with no budget (no fallback for being slow), a socket
timeout of `COLD_START_TIMEOUT` = 90 s, and they are not speed samples (a
model loading is not the host's pace). The first line after an idle stop is
said in the configured voice, late, instead of by piper; a refused or reset
connection is still **dead** at once, and only a host silent past the 90 s
is marked down. `server_ready.tts_cold` says whether the next line would be
a cold start; the clients show *Starting voice…* once a line from a voice
that may be cold has taken over a second, and the phone page lets a cold
line's clips take up to 100 s (`VOICE_SPEAK_COLD_MAX_MS`) instead of 30 s.

**One lane per serial host.** A host that renders one line at a time
(`Backend.serial`, true for `openai` — Voice Lab's F5 is serial) gets our
requests **one at a time, in order** (`TtsChain.send`, a daemon drain thread
per host): lines, the background probe and the boot warm
(`OpenAITTS.warm`) all queue there, so the time a line waits behind our own
requests is ours to see instead of eating its budget inside the host's
socket queue. The socket timeout is `host_hung_after`; the line's budget is
enforced by the caller waiting on the lane. The budget is **queue-aware**: a
line gives up at max(now, the deadline of the live line ahead) +
`host_budget(this)` — its own budget plus the budgets of the live lines
ahead, since those are being played meanwhile and the wait is not silence.
A line behind something nobody is playing (an orphan, the warm, the probe)
gets only its own budget — that wait *is* silence. A line with **no
fallback ready** waits for the host, however long (the owner's voice late
beats a 502). Measured with a fake serial host at Voice Lab's rate: *Yes.* /
*On it.* / *Done.* pipelined 50 ms apart came back at 1.4 / 2.75 / 4.1 s,
all from the host, which stayed up — before the lane two of them were piper
and the host was marked down. The lane cannot tell listeners apart: a
second client's line of the same reply counts the first client's lines as
"ahead" — except the prewarm's (`PREWARM_LISTENER = "~prewarm"`).

**Prewarm lines are low priority.** The prewarm queues its lines as `low`
(`TtsChain.send(..., low=True)`, `TtsChain.prewarm_line`; a non-serial
engine is called directly, with no fallback): every real line is inserted
ahead of any low line still waiting, a low line already at the host runs to
completion, and waiting low lines are left out of a real line's queue-aware
ETA and budget, so a prewarm never pushes a real line to piper. Prewarm
lines never extend a reply's deadline or make it sticky — but their answers
are speed samples for the learned pace like any other line.

After a dead host's window the next line, or a `GET /api/voice` without
`?warm=0`, starts **one** background probe (*Ready.* within `PROBE_TIMEOUT` = 3 s, queued in
the host's lane; a probe never runs on a request): the probe, not the
clock, brings the host back, and a passing one also counts as its warm. A `?warm=0` read reports the host
down (or too slow) as it is and sends it nothing (`describe(probe=False)`,
`TtsChain.status(…, probe=False)`), so a page load never wakes a host that
went idle.

**One voice per reply:** a reply changes voice at most once, host → piper,
and only between two of its lines. Once a line falls back — dead or slow —
every line does until the chain is quiet: no line in flight and 2.5 s
(`REPLY_GAP_SECONDS`) past the moment the last fallback line should have
finished playing (its length at 14 characters a second), and, after a dead
host, its probe has passed. A slow line also wakes the lane: every line of
that reply still waiting there leaves it for piper without reaching the
host. The clients ask for the next sentence while one plays, so a reply's
lines arrive back to back and the switch back lands in the pause between
replies. With no fallback ready the failure stands (502), and only then
does a client use its own voice. `server_ready.tts_engine` /
`tts_fallback` / `tts_down` and `/speak`'s `X-Voice-*` headers report it.

The configured backend (`voice.stt_backend` / `voice.tts_backend`) is the
only candidate when set — its own detail says what is missing; unset, the
first ready one is used. Settings are read on every call, so a save applies
at once. Any signed-in client may transcribe and speak **whenever a backend
of that kind is ready** — `voice.stt` / `voice.tts` only say which engine the
phone page prefers and no longer gate these routes (the old 409 *Server
recognition is off* is gone); only the owner clears a key. Engine calls run
on a worker thread, so a local model, a PowerShell round trip or a slow host
never stalls the event loop — and so do `/speak`'s settings read, engine
choice and shaping, and `/transcribe`'s and `/wake`'s readiness check. No
`PATH` lookup runs on a request either: `ffmpeg` is found once on a daemon
thread (again when `PATH` changes, after 10 minutes, after a clip
faster-whisper refused, or after the one-click install), and the
PowerShell lookup behind the built-in engine's probe is cached per `PATH`
(it was ~100 ms over WSL's `/mnt/c` entries on every `GET /api/voice`).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/voice?warm=` | Where speech runs and what the server offers: `{stt: "phone"\|"server", tts: "phone"\|"server", approve_dialogs, agent_words, ask_popup, backends: {stt: [ids], tts: [ids]}, server_ready: {stt, tts, detail, stt_backend, stt_detail, tts_backend, tts_detail, stt_stream, tts_engine, tts_fallback, tts_down, tts_cold, stt_loaded, stt_hot, final_ms}, system: {available, platform: "windows"\|"wsl"\|"mac"\|"none", detail, voices: [names], recognizers: [culture tags], stt_quality: "basic"\|"good"\|"none"}, stream_model, warm: {stt, tts}, words: {send, end, clear, stop, hush: [phrases], wake: str}, words_default: {…the same shape…}, pronounce: [{say, as}], final: {samples, typical_ms, p95_ms, expect_ms, timeout_ms, timeouts} (how long `/end` has lately waited for the accurate pass over the last 20 phrases whose pass returned — the median and the 95th percentile, 0 before the first; `timeouts` how many of the last 20 `/end`s gave up on it, counted apart and never as a 1.5 s wait — `expect_ms` what `server_ready.final_ms` carries: the median plus max(250 ms, twice the median absolute deviation) once three phrases are in, the bench's 1400 ms before, held to [300 ms, the timeout] — and the server's own cap: wait for `/end` about that long, not a fixed worst case), configure_allowed}` (the request also warms the voice — **The voice is warm too**, above — and kicks the speak prewarm — **Names are pre-said**, below — unless `?warm=0` (also `false`/`no`/`off`), which returns the same body but skips both; it never loads recognition — the boot does when `voice.stt_backend` is `local` (8 s after start, `core.speech.warm_stt_at_boot`; whatever the memory level reads — voice is exempt from memory gating), as do `POST /api/voice/listen` and a stream's open; rate-limited, in the background, no effect on the body) — `approve_dialogs` is `voice.approve_dialogs`, `words` the effective voice keywords (`core.voice_words.effective`: the defaults overlaid with the person's `voice.words`, every kind present — see **Voice words** below) and `words_default` ours (`voice_words.DEFAULTS`, for Settings' reset), `pronounce` the person's own pronunciations (`voice.pronounce`, normalised by `core.spoken_text.normalize_pronounce`; `[]` when there are none) which every client applies first when it shapes a line for its own voice (`lib/spokenText.ts` `shapeForSpeech(text, pronounce)`, the phone page's `window.MindFlockSpokenText.shape`) — the server does the same inside `speak`, `agent_words` is `notifications.ntfy_agent_words`, `ask_popup` is `notifications.ask_popup` (the desktop pops a session's question up when on; the phone never opens its sheet by itself), `backends` lists `system` first, `server_ready` the offline verdict on the saved fields (whether each kind has a ready backend, which, and why not; `detail` is the one-paragraph summary; `stt_stream` whether the ready recognition backend streams — only `local` does — so a client knows before `POST /api/voice/stream`; `tts` true while SOME engine will speak — the configured one, or the fallback while it is down (**The voice falls back**, below) — and false when the configured host is down with no fallback ready, so a client goes to its own voice up front instead of a 502 per line; `tts_backend` stays the configured id (Settings keys its rows on it) while `tts_engine` names the engine that will actually speak (`"openai"`, `"piper"`, `"system"`, or e.g. `"piper (fallback)"`; `""` with no voice backend), `tts_fallback` whether that is the fallback, `tts_down` why the configured host is down (`""` when healthy), `tts_cold` whether its next line would be a cold start (**A cold start waits**, below), `stt_loaded` whether local recognition's models are in memory now (a first phrase will not wait for them), `stt_hot` whether it would answer a phrase at once (in memory AND a real pass within the last 90 s; always true for a backend that is not `local`; `POST /api/voice/ready` makes it so) — and while it falls back `tts_detail` says so: *tts-1 (Donna) at 127.0.0.1:8770 — speaking with <piper voice> while it is down (could not reach …)*), `stream_model` the model the live transcript runs for English (`"tiny-streaming"` for Moonshine, else the faster-whisper one, `"base.en"` by default; `""` when the ready backend does not stream), `stream_engine` its engine (`"moonshine"` \| `"whisper"`; `""` when nothing streams) and `stream_label` the same for people (`"Moonshine"`, `"Whisper base.en"` — Settings → Voice's *Live words* line), `final_model` the accurate pass's model for English while it streams (`voice.stt_final`; `""` when that pass is off or nothing streams — with Moonshine live, dictation then types nothing: Settings → Voice and the desktop mic say so), `moonshine` `{available, reason}` whether the Moonshine lane could run on this server at all (`speech_moonshine.unavailable_reason`: the package or the model missing; reported whatever backend is set, for Settings' install button and the doctor), `warm` each kind's last warm-up (`"loaded"`, `"loading"`, `"skipped: <why>"` — not local, a remote host, not installed, the host failed (never memory: voice is exempt from memory gating) — or `""` before the first), `system` the built-in engine's own report (`available` when it can recognise or speak; `voices` the OS voice names a Settings picker offers, `recognizers` the recognition cultures such as `en-US`, `stt_quality` a per-platform constant — `"basic"` on Windows/WSL, where the only recognizer that reads a recorded file offline is SAPI 5's desktop dictation, `"good"` on macOS — that the Settings screen uses to recommend the local models; on Windows/WSL `server_ready.stt_detail` for the `system` backend also ends with `basic accuracy — install local models for better recognition`), `configure_allowed` whether **this caller** may use the owner-only routes (`install-local`, `clear-key`; the same answer as `auth.may_configure`) so a page can disable those buttons — the route itself stays readable by everyone — no network, no model load, the built-in engine probed once per process. Readable by any signed-in client; the desktop app reads it for its mic (with `warm=0` on load, focus and the mic's menu until voice is in use there — replies read out or standby on — and on a mic press unless a reply, a spoken confirmation or "Read everything" will follow; always `warm=0` from `refreshVoiceWords` and Settings → Voice), the phone page reads it on load, refocus, when voice is turned on and when its ⚙ sheet opens (with `warm=0` unless voice is on with replies or confirmations, on Everything, or with standby on), and treats a missing route as the defaults (phone, phone, approval on) |
| POST | `/api/voice/transcribe?lang=&hint=` | Recognise one recorded clip. `?hint=<words>` (≤ 80 printable characters) names words the clip likely contains — local faster-whisper's `initial_prompt`; the other backends ignore it. The **raw audio is the body** — not multipart — and `Content-Type` names its format: `audio/wav` (what every page sends; the only format the built-in Windows recognizer reads), `audio/webm`, `audio/mp4`, `audio/ogg` or `audio/mpeg` (a `;codecs=` suffix is fine). `?lang=` is a BCP-47-ish hint for the backend (`en`, `pt-BR`; anything else is dropped). → `{text, backend, ms}`. Status codes in the order they are checked: **415** `{error}` the body is not `audio/*`; **413** over 10 MB (from `Content-Length`, then the body itself); **400** an empty clip; **409** `{error}` when no recognition backend is ready (the detail says which and why — `voice.stt` is not consulted); **502** `{error}` when the backend failed (the built-in recognizer refuses a non-WAV clip this way); **200** |
| POST | `/api/voice/listen` | A page's **listening mode** (its wake-word standby) is on or off: body `{"on": bool, "client": "<page id>"}` (`on` defaults to true; `client` as for `/stream`) → `{listening, lease_s, stt_loaded, stt_hot}` (`stt_hot`: the next phrase is answered at once — `POST /api/voice/ready`, below). `on` takes or renews this page's lease for `lease_s` (180) seconds and starts loading local recognition in the background (a no-op when it is loaded); while any page's lease is live the models stay resident. `off` ends this page's lease at once; `listening` says whether any page still listens. The desktop app (`lib/voiceDesktop.ts` `LISTEN_LEASE`) and the phone page (`voiceListenLease`) hold one while their standby is on, renewed every 60 s; a renewal also runs the readiness pass again when the last real pass is over 45 s old (`core.speech.keep_hot`), so the phrase after the wake word does not wait for swapped-out pages |
| POST | `/api/voice/ready` | **Make recognition answerable now, and say so** — what a mic waits for before it shows "talk". No body → `{ready: true, hot, ms}` (`hot`: it already was and nothing ran; `ms`: how long the call took). For `local` recognition that is its models loaded and one short real pass through each (`core.speech.make_ready`: Moonshine and the whisper models) — "in memory" (`server_ready.stt_loaded`) is not enough, because on a machine short of memory a cached model is paged out and its first pass takes 10 to 40 s. Nothing runs when a phrase was recognised within the last 90 s (`core.speech.HOT_SECONDS`; every chunk that ran a pass, phrase end and clip counts); concurrent calls share one pass; any other backend is ready at once. **503** `{ready: false, error}` when no recognition backend is ready or the models cannot load or run. `GET /api/voice` carries the same verdict as `server_ready.stt_hot`. The desktop mic calls it on every start of a listen on local recognition (`lib/voiceDesktop.ts` `makeSttReady`) and stays off red, with *Getting ready…*, until it answers; an older server's 404 counts as ready |
| POST | `/api/voice/stream` | Open a **streaming recognition** (words while the person speaks; below): body `{"lang": "en-US", "client": "<page id>", "context": "<text before this phrase>"}` (all optional; `lang` a BCP-47-ish tag, anything else dropped — Whisper gets the primary subtag; `client` a per-page id, ≤ 64 characters kept; `context` the text already dictated in this message before this phrase — a message said as several phrases split at pauses sends each later phrase the text of the ones before it, so the accurate pass decodes the phrase as the continuation of its sentence instead of alone; **dictation context**, below) → `{id, ready: true, hints, context, loading, engine}` (`context`: how many characters of the request's `context` the accurate pass was prompted with, 0 without one; `engine`: `"moonshine"` — the live words come from Moonshine, **Moonshine streaming** below: English (`lang` empty or `en*`), installed, and `voice.stt_stream_model` blank or `"moonshine"`; a model that fails to load falls back to whisper for this stream — or `"whisper"`; `loading`: local recognition was not in memory — nobody was listening — and is loading now, so the first words wait a few seconds; the pages say *Starting the mic…* until a pass comes back; `id` opaque; `hints` the number of characters of vocabulary this stream's accurate pass is biased towards — the fast tier gets none; `core.speech.recognition_hints`, below). **Streams are counted per client** (`routes/speech.py` `_client_key`: the body's `client` when it is a non-empty string, else a digest of the request's address and user agent): a client holds at most 2 (`speech_stream.CLIENT_STREAMS` — the phrase it is about to `/end` and the next one it opened early, the phone's carry), and an open past that **replaces** that client's least recently fed stream (an idle one before one mid-pass; another client's streams are never touched) instead of counting against the server's cap — the replaced stream's next chunk gets a 404. Without a `client`, two tabs of one browser share a key and can replace each other's streams — so both clients send one: random once per page load (`mobile.js` `VOICE_CLIENT_ID`, `m-<uuid>`; `lib/voiceDesktop.ts` `VOICE_CLIENT_ID`, `d-<uuid>`), so two pages of one browser never evict each other. **409** `{error}` when no recognition backend is ready (`core.speech.select`'s reason), when the ready one does not stream (`<id> recognition does not stream: send one clip per phrase` — the built-in and host backends: the client falls back to `/transcribe`, one clip per phrase), or when 4 streams (`MAX_STREAMS`) are already open on this server (`N voice streams are already open: end one first` — a passing state: the phone retries it, below) |
| POST | `/api/voice/stream/{id}/chunk` | Feed the next stretch of audio: the **raw body** is `audio/wav`, 16 kHz mono 16-bit PCM (a few hundred ms to a few seconds; read with the stdlib `wave`, no PyAV) → `{committed, partial, ms, window_s, audio_s, turn}`: `committed` the words newly committed by this pass (possibly `""`; type them — they never change; join non-empty pieces with one space), `partial` the current unstable tail (show it, don't type it), `ms` the inference time, `window_s` the seconds of audio this pass decoded (at most 8), `audio_s` the seconds of audio the window holds after it, `turn` `{p, hold_ms, reason}` the end-of-turn verdict for the words so far (`core/speech_turn.py`): end the phrase once the quiet since the last loud frame reaches `hold_ms` — 350 after a radio / stop / hush phrase or a whole argument-less command, 900 after `?`/`!` or a sentence's `.`, 1500 when it trails off (a comma, a connector such as "and" / "the" / "to", the wake word alone), else 1100; `p` (0–1) rises from the rule's prior to 1 at `hold_ms`; `reason` names the rule (`empty`, `unheard`, `control`, `command`, `wake`, `comma`, `question`, `connector`, `sentence`, `default`); absent if it could not be worked out. The desktop mic clamps `hold_ms` to 300–3000, ignores a `command` verdict once the message has typed words (the server can't see the box), never waits less than 1.1 s when speech followed the judged audio, and reads an absent or malformed `turn` as a fixed 1.1 s. A quiet chunk (RMS under 0.01) with no unstable tail runs **no pass**: `ms` and `window_s` are 0 and `partial` is `""` (the audio is kept, so a soft start of speech is decoded with the next chunk). Send the next chunk only after this one returned (a chunk that arrives during a pass waits for it, then gets its own). **404** unknown or expired id; **415** not `audio/wav` (also `audio/x-wav`, `audio/wave`) or a WAV of another rate / channel count / width; **413** over 10 MB; **502** `{error}` the pass failed (the chunk is kept for the next one) |
| POST | `/api/voice/stream/{id}/end` | Finish: one last fast pass over the held audio (skipped when nothing new arrived since the previous one and no tail waits), all of it committed, then the **accurate pass** over the whole phrase (below; usually started already, once 0.3 s of quiet followed the speech, or 0.1 s once a fast pass heard it end in a send, end or stop phrase) → `{committed: <everything not committed before>, partial: "", final, final_ms, final_wait_ms, final_early, same}`: `final` the accurate model's text of the whole phrase — replace the phrase you typed with it — `final_ms` that pass's own run time, `final_wait_ms` how long this call waited for it (0 when the early pass was done), `final_early` whether it was the early one, `same` true when `final` is the fast words (everything committed) up to case, spacing and punctuation, so a client can skip a no-op retype; a Moonshine stream adds `heard` (Moonshine's own text of the phrase: read the control words off it) and `final_by` (`"whisper"`: the accurate pass, every phrase; `"moonshine"`: only a control-only phrase, at once — **Moonshine streaming** below); when whisper wrote no text for words Moonshine heard, it answers `{committed: "", partial: "", heard, final_missed}` instead — no `final`, no words: `final_missed` is `"off"`, `"skipped"`, `"failed"`, `"timeout"` or `"empty"`, and the client types nothing of the phrase. `final` / `final_ms` / `final_wait_ms` / `final_early` / `same` are **absent** when the accurate pass is off (`voice.stt_final = "off"`), skipped (under 0.2 s of speech, or a phrase over 60 s), heard nothing, failed or ran past 1.5 s of waiting: a whisper stream's fast text stands; a Moonshine stream's never does (`final_missed`). The stream is gone afterwards. **404** unknown or expired; **502** the last fast pass failed (the stream is gone either way) |
| DELETE | `/api/voice/stream/{id}` | Abandon without a last pass → **204** (also for an unknown id) |
| POST | `/api/voice/speak` | `{text, voice?, shape?}` → the audio bytes, `Content-Type` the backend's (`audio/mpeg` for a host, `audio/wav` for piper and the built-in engine), `X-Voice-Backend` the id of the engine that **actually spoke** (the fallback's when the line fell back), `X-Voice-Engine` its short name (`piper`, `openai`, `system`), `X-Voice-Fallback` `1` when the fallback spoke (else `0`), `X-Voice-Cache` `hit` or `miss`, `X-Voice-Ms` the server's time for the line in ms (synthesis, or the cache lookup), `X-Voice-Shared: 1` when an identical request already in flight was joined (or the prewarm's in-flight synthesis of the same line — that wait is bounded by `host_budget(text)`, after which the request synthesises as usual), `Cache-Control: no-store`. Identical concurrent requests (same configured engine, voice and shaped text) share **one** synthesis (`asyncio.shield`ed, so a caller that hangs up does not cancel it for the others). `voice` (≤ 64 chars) overrides `voice.tts_voice` for this one call. The text is **shaped for the voice** first (`core.spoken_text.shape`): the person's `voice.pronounce` rows, then markup dropped, paths and files spoken (`backend/web/core/speech.py:404` → *backend, web, core, speech dot pie line 404*), versions / PR numbers / durations / units said the engineers' way (`v0.10.2` → *version 0 point 10 point 2*, `PR #275` → *P R 275*, `1m23s` → *1 minute 23 seconds*), identifiers split into words (`askMicTap` → *ask mic tap*), the tech table (`SQL` → *sequel*, `JSON` → *jayson*, `k8s` → *kubernetes*) and the heteronyms by context (*everything goes live* → *lyve*, the adjective; *I read it* → *red*) — the caller's text, what a caption shows, is never changed; `shape: false` sends it as written (Settings → Voice's **Try** hears a respelling itself). A repeat of the same shaped text in the same voice is a **cache hit**: an in-memory LRU of 64 clips / 8 MB keyed by voice and shaped text, dropped whenever the backend, its host, model or voice setting changes, so "Sent.", "Listening." and a session's name cost a neural host (≈ 1 s a line) once. Beside it a **pinned** set (48 clips / 4 MB, the 2 MB per-clip cap still applies) holds the prewarm's lines (**Names are pre-said**, above) under its own engine signature: LRU traffic never evicts it (a fallback-voice reply clears only the LRU), it is served only for its own signature, and `X-Voice-Cache: hit` covers it too. The lookup keys on the engine that will actually speak, so a cached line never brings the other voice back in the middle of a reply. **400** no text (or nothing left once shaped), **413** over 1200 chars as sent (a `Say:` line is ≤ 320, a dialog read-out a few hundred), then **409** / **502** as above |
| POST | `/api/voice/install-local` | One click for the accurate offline engine (`backend/web/core/speech_install.py`): in a background thread, (1) `installing packages` — `uv pip install --python <server interpreter> faster-whisper piper-tts` (`uv` on PATH, else beside the interpreter, else `<interpreter> -m pip install`); (2) `downloading recognition model (<name>)` — the faster-whisper model of `voice.stt_model` (`small.en` — the English-only twin of `small`; another language's `small` downloads on its first phrase — unless it names a faster-whisper size) into `<voice dir>/whisper`, the cache the `local` backend loads from, so the first phrase is not a download, then `downloading streaming model (<name>)` — the live transcript's (`voice.stt_stream_model`, `base.en` by default, ~75 MB; skipped when it is the same model); (3) `downloading voice (<name>)` — the piper voice of `voice.tts_voice` (`en_US-lessac-medium` unless it names a piper voice) into `<voice dir>/piper`. Steps 2 and 3 run in a helper process of the same interpreter. On success `voice.stt_backend` becomes `"local"` (the voice backend is left as it was) and the import caches are dropped so `GET /api/voice` reports `local` ready without a restart. **Body `{"what": "moonshine"}`** installs the fast streaming recognizer instead (Settings → Voice → *Install fast recognition (Moonshine, ~200 MB)*): `installing packages` — `moonshine-voice>=0.1.6` the same way — then `downloading streaming model (moonshine tiny-streaming)` into `<voice dir>/moonshine`; it changes no setting (`GET /api/voice`'s `stream_engine` turns `"moonshine"` once it is in, where `voice.stt_stream_model` allows it) and its package is recorded and healed like the others; an unknown `what` is **400**. **The packages survive a release:** step 1's success is recorded in `~/.mindflock/voice/packages.json` (`{version: 1, packages: ["faster-whisper", "piper-tts"], installed_at, python}`, under `MINDFLOCK_HOME`), the engine's own updater and `mindflock update` carry each recorded package through the rebuild the way the Database explorer's drivers ride (`--with` on the uv line, `pipx inject` after pipx), and a rebuild that did not carry them (install.sh, a hand-run `uv tool install --force`) is healed: at boot and on every `GET /api/voice` the server reinstalls the recorded packages when `faster_whisper` / `piper` no longer import — once per process, as this install's step `reinstalling the local models' packages after the update` (packages only; the models on disk are untouched), so the Settings screen follows it like a click. A heal whose package no longer exists on the index drops the record. `mindflock doctor` lists the record as *Local speech models*. → **200** the status below (`state: "running"`); **403** not the owner (`auth.may_configure`); **409** the status with `error` when an install is already running |
| GET | `/api/voice/install-local` | The install's progress: `{state: "idle"\|"running"\|"done"\|"failed", what: "local"\|"moonshine"\|"" (which install — the last one started), step: "installing packages"\|"reinstalling the local models' packages after the update"\|"downloading recognition model (small)"\|"downloading streaming model (base.en)"\|"downloading voice (en_US-lessac-medium)"\|"done"\|"", log: [the last 20 output lines], started, finished (epoch seconds or null), error}`. A step that exits non-zero, cannot start or runs past 30 minutes fails the install with `error` = the step and its last output line; the settings are then untouched. Per server process (a restart forgets it). Readable by any signed-in client |
| POST | `/api/voice/wake?lang=` | Is this short clip the wake word on its own — `voice.words.wake`, **"MindFlock"** by default? Body and `Content-Type` exactly as `/transcribe`; the clip is recognised with the word as the decoder's hint (`MindFlock` for ours, else the word capitalised: `Hey Jarvis`) — on `local` by the fast streaming model (`base.en`, greedy, no VAD: ~0.3–0.6 s for a 1 s clip where `small` takes ~1.8 s), other backends their `/transcribe` — and judged by `core.wake.judge`: a greeting in front (*hey*, *hi*, *ok*, *okay*, *yo*, *hello*) and an exact repeat (*MindFlock MindFlock*) are dropped, then the word must stand alone, in at most one token more than it has (a sentence never wakes, however it starts). **Ours** is matched strictly: the letters, one of its known forms (`voice_words.HEARD`: *mind flock*, *my flock*, *mind flunk* …) or its sound shape (a *mind*-like part, an fl/cl/bl/pl/fr onset, a short rest: *Mind Flap*, *Minh Flock*) — no letter slack, which woke on *Windlock* and *Mild block*. A **custom** word keeps the slack: two letters for 8+ letters, one for 5–7, none below. A yes for ours is then checked by a second decode of the same clip **without** the hint (same fast model; `local` only — other backends skip it) and turned down when that one plainly heard another word (`core.wake.veto`: *Mind.*, *Mine.*, *Mindful.*, *Minefield.*, *mind the gap* — the hint makes whisper write "MindFlock" for them); a no never runs it, and a failed check keeps the yes (docs/voice-wake.md has the bench) → `{wake: bool, reason, text, plain, word: "mindflock" (the effective word), backend, ms}` — `reason` how it matched (`word`, `form`, `sound`, `near`) or why not (`empty`, `long`, `other`, `plain:<what the plain pass heard>`), `text` the hinted decode, `plain` the un-hinted one (`null` when it did not run), `ms` both passes; `/transcribe`'s status codes. The clients keep the mic in a standby that watches the sound level and send only a short lone utterance bounded by silence, so the model sees a second of audio at a time, never the room |
| GET | `/api/voice/wake/recent` | The last 50 wake checks, newest first, for tuning the rule to a real voice → `{attempts: [{ts, text_prompted, text_plain, wake, reason, ms}]}` (`ts` epoch seconds, `text_plain` `null` when the un-hinted pass did not run, `reason` as `/wake`'s — a failed recognition is `error: <type>`). In memory only (a restart empties it); each check also logs one `DEBUG` line on `backend.web.routes.speech`. Any signed-in client, like the other voice routes (not a guest) |
| POST | `/api/voice/say-all` | `{"on": bool}` → `{say_all: bool}` (the state read back) — ask **every** prompt in **every** session for its `Say:` line, or stop. A client whose replies choice is *Everything* turns this on: the per-prompt `say` on `/send` only reaches prompts the app sends, and a prompt typed straight into a terminal would otherwise end with no spoken line (the listener hears a digest). It is the standing `<voice dir>/say-all` marker the Claude prompt hook honours like a young `.next` (printed on every `UserPromptSubmit` while it exists; a `.next` beside it is still consumed, and the line prints once), and `/send` appends the instruction for the other CLIs. Turning it on re-pins every live Claude session's hooks (so one launched by an older build learns the marker); the server does the same at boot while it is on. `GET /api/voice` reports it as `say_all`. Owner only (**403**); **400** without a boolean `on`; **500** when the marker can't be written |
| POST | `/api/voice/help` | `{"text": "<a question about MindFlock>"}` (the router's `help` answer carries it) → `{say, source: {doc, heading} \| null, model: bool}` — answered from `docs/*.md` (`core.voice_help`), only the sections `core.help_docs` names as written for users: the docs split at every heading into passages of a few paragraphs (a table row on its own, code dropped), ranked BM25-style over the words plus the headings (the index is built once per process and rebuilt when a doc's mtime or size changes); the best four go to ONE headless model call (`claude --model claude-haiku-5-5 -p`, MCP servers stripped, the neutral one-shot dir, 20 s) told to answer in at most two plain spoken sentences or say *I don't know*. `say` names the section (`"From Fast-track: …"`); `model` false when the model was missing, failed, timed out or said nothing — then `say` is the best passage's first two sentences, markdown stripped. Nothing matching → `"I couldn't find that in the MindFlock docs."`; the model saying it doesn't know → `"I don't know — the MindFlock docs don't say."` (both `source: null`); no docs folder at all (an installed copy run away from its checkout) → `"I can't find the MindFlock docs on this computer."`. Answers are kept per question (64 per process), so asking again costs nothing. **400** `{error}` without a non-empty string `text` (cut to 400 characters). Readable by any signed-in client |
| POST | `/api/voice/clear-key` | `{"kind": "stt"\|"tts"}` → `{ok: true, kind}` — forget a saved API key. `POST /api/settings` keeps a secret whenever its field arrives blank (the app-wide convention, so a form resubmit never wipes a token), which leaves no way back to *no key*: this is it. Owner only (`auth.may_configure`, **403**); **400** any other `kind`; **500** when the settings file can't be read |

#### The voice assistant

Talking to MindFlock itself, not to a session ([voice-assistant.md](voice-assistant.md)).
`core.voice_assistant` + `core.voice_assistant_catalog`; readable by any signed-in client, like the rest of `/api/voice`.

| Method | Path | Notes |
|---|---|---|
| POST | `/api/voice/assistant` | Body `{"text": str, "conversation": str, "snapshot"?: {view, dialog, settings_screen, focused, commands, clickables, prefs}, "confirm"?: {"id": str, "yes": bool}}` → **200** `Content-Type: application/x-ndjson`, one JSON event per line, flushed as produced: `{"type": "act", "action": UiAction}` (the client does it), `{"type": "did", "action": ServerAction, "ok", "text", "detail"}` (done here; `new_session`'s `detail.title` is the new session), `{"type": "say", "text"}`, `{"type": "ask", "text"}` (the next phrase is the assistant's too), `{"type": "confirm", "id", "text", "action"}` (held 60 s; answer with `confirm: {id, yes}`), `{"type": "error", "text"}` and always last `{"type": "done", "ms", "model"}` (`model` false when the instant path, a confirmation or an error answered without the model). A failed server action is a `did` with `ok: false` followed by an `error` carrying the sentence to speak. Every action is validated against the catalog and the snapshot first (an unknown one is an `error`, never a guess); destructive ones always come back as `confirm`. `setting` writes need what `POST /api/settings` needs for the field (`auth.may_configure` for every field outside its open list) and never touch secrets or the auth/network/permission fields. `send` is `POST /api/instances/{title}/send` `{text, voice: true, say: true}` in process, every gate included. **400** `{error}` when the body is not that shape (blank `text` is allowed only with `confirm`) |
| POST | `/api/voice/assistant/warm` | Start the assistant's model process now → `{ok, mode: "stream" \| "oneshot" \| "none", model, program}` (`coding_cli.assistant_provider`, else the default CLI; `voice.assistant_model`, else `claude-haiku-5-5`). Idempotent; the client calls it when the mic opens or assistant mode turns on |
| GET | `/api/voice/assistant/catalog` | `{settings: [{path, label, type: "bool" \| "str" \| "int" \| "select", value, options?}], dialogs: [str], settings_screens: [str], session_actions: [str]}` — what the assistant may do: the plain bool/str/int fields of the settings dataclasses (labels from `settings_sync.LABELS`), secrets and auth/network/permission fields left out; the dialogs, Settings screens and session actions mirrored from the web UI |


**Moonshine streaming** (`backend/web/core/speech_moonshine.py`): for an
English stream on `local`, once `moonshine-voice` and its `tiny-streaming`
model are installed (`POST /api/voice/install-local {"what": "moonshine"}`)
and `voice.stt_stream_model` is blank or `"moonshine"`, the stream is a
`MoonshineStream` — the same routes, registry, caps and `turn` verdicts.
Moonshine is a true streaming model (one engine stream per phrase, its
encoder state kept; one ONNX Runtime thread, ~200 MB), biased towards the
same vocabulary hints as keyterms. **Moonshine hears the control words,
whisper writes the text.** The live words, and `heard` at `/end` (Moonshine's
own text of the phrase), are what the clients read the wake word, "over",
the end / clear / stop / hush phrases and a session's name off; the `final`
of every phrase with 0.2 s of speech or more is the **whisper accurate
pass**'s text (`final_by: "whisper"`; WER on the bench ~8% on real speech
and ~5% on commands against Moonshine tiny's ~13% and ~10%), run exactly
as for a whisper stream: started early on the quiet tail (0.6 s, or 0.1 s
once Moonshine's words end in a send, end or stop phrase), started fresh at
`/end` when there was none or the speech went on past it, waited for up to
1.5 s. Its trailing control phrase is made Moonshine's
(`speech_moonshine.with_control`): a "…, over" whisper heard as "…, okay."
or dropped still ends in "over" — so it still sends — with whisper's words
before it. Moonshine's text is the `final` (`final_by: "moonshine"`) only
**at once, with no pass**, when the phrase is only a control phrase
(`speech_moonshine.control_only`: a hush or clear phrase, a send / end /
stop phrase with nothing before it, or — ending in none of those — a
router command that carries no text: "stop", "cancel", a switch, "next
one", "what needs me"): acting on it never waits for whisper, and it types
nothing. **Moonshine's words are never a phrase's text** (owner rule,
2026-11-08; the last fallback closed 2026-11-12): when the pass is off,
skipped, failed, timed out or heard nothing, `/end` has no `final` and no
`committed` words but `final_missed` (that reason) beside `heard`, and the
clients take back what the live words typed of the phrase, type and send
nothing of it — an "over" waiting on it sends nothing; the box's earlier
words stay — and say *Recognition didn't finish — say it again* (*…nothing
sent; …* after a send; *Nothing typed — whisper's accurate pass is off:
Settings → Voice* for `"off"`). Because of that, "over", a stop phrase with
words before it and letting go of push to talk wait for a Moonshine
phrase's `/end` however long it takes (never the finals' budget, never the
live words). With `voice.stt_final = "off"` and Moonshine live every phrase
types nothing: `GET /api/voice`'s `final_model` is then `""`, and Settings
→ Voice's *Live words* row says so with *Turn the accurate pass on*. Only whisper's waits count in `GET
/api/voice`'s `final` stats (a timeout counts in `final.timeouts`). The wake check (`/api/voice/wake`) stays on whisper's streaming model. Its
model is cached as `moonshine:tiny-streaming` beside the whisper keys:
warmed at boot instead of `base.en`, resident and shed the same way.

**Streaming recognition** (`backend/web/core/speech_stream.py`): Whisper is
not a streaming model, so each stream keeps the audio since its last
committed word and re-transcribes that growing window on every chunk
(greedy, word timestamps, the last ~200 characters of the committed text
**before the window** as the prompt — and nothing else: see the vocabulary
hints below) with the
streaming model (`voice.stt_stream_model`, `base.en` for
English), committing the words two consecutive passes agree on — the
longest common prefix, compared lower-cased without punctuation, with the
current pass's casing — while the unstable tail waits (the "LocalAgreement-2"
policy of whisper_streaming). **A pass decodes only the uncommitted tail
plus about a second of context:** once the window holds more than 1.5 s
(`PRUNE_SECONDS`) it is cut at the end of the last committed word that ends
at least 1 s (`REHEAR_SECONDS`) before the last committed end — a word
boundary, so whisper re-hears ~1 s of committed words (dropped again by
their text first, then by time — below) — never under an uncommitted word (less
0.3 s, `MARGIN_SECONDS`); a long dictation's window stays at ~2 s. (It used
to be cut only past 4 s, so up to 4 s of committed audio was decoded again
on every pass.) **No pass decodes more than 8 s** (`WINDOW_SECONDS`):
before a pass, the unsettled tail words that start before the last 8 s are
committed as they leave the window (the one forced commit). A quiet chunk
with nothing unsettled runs no pass at all; streams expire 60 s after their
last chunk (one sweep timer, no thread per stream), and `/transcribe` is
unchanged.

**The prompt stops at the window, and re-heard words are matched by text**
(cycle 6: the fast tier's WER 30.7 → 20.0 % on the judge's replay, the
control word heard 29 → 37 of 48, with no latency cost — the same `base.en`
decodes a clip whole at 14.8 %, so most of the loss was the merge's). The
prompt used to carry *all* committed text, including the words still inside
the window; whisper reads a prompt ending *… bot 7.* over audio starting
*bot 7 over and out* as already said, skips them and stretches the next
word back to the window's start, where the time filter dropped it — *bot 7.
and out.* Now `Stream._prompt` sends only committed words that end before
the window (`PROMPT_IN_WINDOW = False`, as whisper_streaming does). And
whisper's word times move 0.1–0.3 s from pass to pass, so filtering
re-heard words by time first lost a new word to jitter; they are found by
**text** first (`MATCH_TEXT_FIRST = True`, `Stream._reheard`: the longest
run of the last 5 committed words within the pass's first few words, its
last word centred before the committed end — a new word that repeats the
last one starts after it), and by time (start after the committed end less
0.1 s, then the 5-gram match) only when no text matches. Setting both
constants back is the old behaviour exactly. `AGREE_PASSES` (2) is the
LocalAgreement N: 3 commits fewer wrong words but types the first one
~0.4 s later and hears no more control words, so it stays 2. The fast
pass's `STREAM_BEAM` (1, greedy: beam 2 is slower than the 300 ms cadence
and ends phrases in junk) and `STREAM_VOCAB` (empty: a control-word prompt
took the fast tier to 40 % WER, rhymes in the quiet and loops) keep today's
behaviour, the measured verdicts beside them in `core/speech.py`.

**A fast pass is short and greedy** (`core/speech.py`). faster-whisper pads
every input to Whisper's 30 s, and on `base.en` that encoder pass was ~60 %
of a fast pass whatever the window held; a streaming pass pads to **10 s**
(`STREAM_PAD_SECONDS`; a longer window pads to its own length plus 2 s of
quiet, never past 30 s, and audio is never cut) — the 48 bench clips keep
their WER (15.2 → 14.8 %) and word times (within 20 ms) and a pass drops
from 374 to 155 ms; at 6 s whisper starts inventing words. It is a wrapper
installed once over faster-whisper's `pad_or_trim` that reads a
thread-local set by `speech._padded`, so only `stream_transcriber`'s passes
are padded short; the one-shot clip, the wake check, the warm-up prime and
the **accurate pass keep 30 s** (`FINAL_PAD_SECONDS = 0`: shorter costs it
words with the hints as `hotwords` — 4.8 % WER at 30 s, 5.9 % at 20 s,
8.5 % at 10 s). Should the first short-padded call fail and its retry at
30 s succeed, short padding is switched off for the process (logged). Each
fast pass also decodes **greedily, once** (`temperature=0.0`: the
temperature fallback's 5 × 5 samples take seconds, never worth it for a pass
the next chunk replaces) with its tokens capped at 20 + 15 per second of
window (`STREAM_TOKENS`, `STREAM_TOKENS_PER_S`, as `max_new_tokens`), so a
decoder caught in a loop stops — both passed only when this faster-whisper's
`transcribe` takes them. With the short pad the thread count stops showing
(2 vs 4 threads: 189 vs 199 ms on a 1.5 s window), so the split below
stands. Measured on the judge's replay (48 clips, interleaved A/B, load
2.7–6.6): a live pass 544 → 174 ms at the median (p95 2653 → 261 ms, inside
the 300 ms chunk cadence, so passes no longer queue behind each other),
first committed word 2.1 → 1.2 s, speech end → `/end` done 4.2 → 1.0 s; the
accurate pass's text identical on all 48.

**Whisper's edge echo is dropped** (`speech_stream._echo`, in every pass):
at the end of the audio it heard, whisper may repeat the word before as a
sliver — *that (0.98–1.24) that. (1.24–1.32)* — and the next pass often
agrees, so LocalAgreement committed it (*Disregard that that.*, *over. out.
out.*). A pass's **last** word is dropped when it repeats the word before it
(in the pass, or the last committed word), lasts at most 0.2 s
(`ECHO_SECONDS`) and starts within 0.1 s of that word's end. A real *no no*
at the very end loses its second word only in the fast text, and only that
short; the accurate pass keeps it.

**Vocabulary hints** (`core.speech.recognition_hints`, built on every
`POST /api/voice/stream` so a new session's title counts at once): one
comma-separated string of at most 400 characters — the wake word and every
voice phrase of every kind first (`voice.words`: *over*, *over and out*,
*disregard*, *stop*… — these must be heard right), then up to 12 live
session titles spelled as they are said (`sitecheck-bot7` → *sitecheck bot
7*; split on `-`/`_`/`/`, camel-case and letter/digit boundaries; the most
recently active sessions first), then a fixed MindFlock vocabulary
(*MindFlock, worktree, pull request, autopilot, Claude, Codex, pytest*…).
The **accurate pass** gets it as faster-whisper's `hotwords` (1.1+; an
older faster-whisper gets it at the front of the `initial_prompt` instead —
detected from the `transcribe` signature, never a crash), and never the
fast words (those may be the wrong ones). The **fast tier gets none**: its
cost is the decoder's, and the bench puts 400 characters of `hotwords` on
`base.en` at 1.24 s a pass against 0.43 s bare, while even 120 characters
of voice words leading its prompt trip whisper's temperature fallback often
enough to triple the median pass (1386 ms against 467 ms) — and the clients
read the radio words off `final` anyway. `/stream`'s `hints` is the
string's length, for diagnostics. A word a pass places in audio that was
never loud (more than 0.4 s after the last loud 100 ms frame) is dropped:
whisper fills a quiet tail with "Never." or "for.".

**Dictation context** (`POST /api/voice/stream`'s `context`;
`core.speech.dictation_context`): a message is often said as several
phrases split at pauses, and each phrase's accurate pass used to decode it
alone — no idea of the sentence it continues, so a word the audio leaves
open went to whisper's prior. The clients now send, with each phrase they
open, the text already dictated in this message before it (the earlier
phrases' finals as typed); the server keeps a string only, drops control and
invisible characters, collapses whitespace and keeps the last 300
characters (`CONTEXT_CHARS`, ~70 tokens) cut at a word boundary, and gives
it to the accurate pass as faster-whisper's `initial_prompt` — beside the
vocabulary `hotwords`, which still pass (`get_prompt` keeps the two side by
side, each cut at 223 tokens). Every accurate pass of the stream carries it
— the early one on the quiet tail and the fresh one at `/end`, on the
whisper and the Moonshine stream alike — and the decoder's token cap
shrinks to what the prompt leaves of Whisper's 448 positions
(`_prompt_room`). The context is a prompt, never text: `final` is still only
what whisper hears in this phrase's audio (the bench checks a "yes" after
300 characters of context comes back "Yes.", not the context). No
`context`, or one that sanitizes to nothing, is the call it always was. The
**fast tier gets none** (its prompt is its own committed words: anything
more triples its pass). `/stream`'s `context` is the characters used, for
diagnostics; `tests/bench/stt_context_bench.py` measures it (60 LibriSpeech
clips in order, 889 words: `small` 7.42 → 6.97 % WER clean and 9.45 → 8.32 %
under 12 dB SNR noise, with no measurable cost — a paired p50 of −3 ms a
pass; `small.en`, the English default since, 6.41 → 5.96 % and 8.55 →
7.54 %, and 2.68 → 2.35 % on piper coding dictation).

**Two tiers: fast while speaking, accurate at the end.** The passes above
are the fast tier — what the client types as the person speaks
(`base.en`: ~0.2 s a pass padded short, above, but it mishears: *run the tick* for *run the
tests*, *Top* for *stop*). Beside the window, a stream keeps the **whole
phrase's audio** (at most the last 60 s), and decodes it once more with the
accurate model — `voice.stt_final`, by default the one-shot `stt_model`
(`small.en` for English, `small` otherwise): greedy, the hints as
`hotwords`, the dictation context as the prompt (**Dictation context**,
above), the VAD on — and
`/end` answers `final`, the text the client corrects the typed phrase to.
Both tiers come from the recognition backend: `Backend.stream_transcriber(lang, hints="")`
and `Backend.final_transcriber(lang, hints="", context="")` (`core/speech.py`; only
`LocalSTT` implements them). A custom `Backend` subclass overriding either
must accept the `hints` keyword — the server always passes it to
`final_transcriber`, `""` to the fast tier.
The pass decodes greedily and once (temperature 0: no fallback ladder,
which decoded a low-confidence phrase up to six times) with its new tokens
capped by the audio's length (`speech.final_tokens`: 20 + 10 a second of
a 30 s window, at most 220 — what fits beside a full `hotwords` prompt)
on an encoder input padded to 20 s, not Whisper's 30 (`FINAL_PAD_SECONDS`:
the bench's `/end` wait went from 863/1500 to 519/728 ms p50/p95 for WER
4.7 → 3.6 %), and still costs ~0.5–0.9 s on `small` — which is why it **starts early**:
once 0.3 s of quiet (`EARLY_QUIET_SECONDS`) follows the last loud 100 ms
frame — a sentence's phrase-end quiet is 0.9–1.5 s (`turn.hold_ms`), so
that is a 0.6 s or longer head start — or, sooner, once a fast pass hears
the words end in a send, end or stop phrase (`voice_words.control_kind`:
"…, over") with 0.1 s of quiet after the last loud frame
(`RADIO_QUIET_SECONDS`; the clients end such a phrase after 100–350 ms),
the pass starts right then on the phrase so far, while the client waits
out its own phrase end. `/end` takes that result when no speech arrived
after it started (`final_early: true`, `final_wait_ms` what it still had to
wait) and runs a fresh pass otherwise (a pause mid-sentence costs one
wasted pass) — unless the fast tier heard no new word since: a cough or a
click made it stale, and its text still covers the phrase. `/end` also skips its last
fast pass when nothing loud arrived since the previous one and no tail
waits. The accurate pass has 1.5 s of waiting (`FINAL_TIMEOUT_S`): the
bench's `/end` wait is 0.52 s at the median and 0.73 s at p95 (2026-11-07),
against 2.0 and 6.5 s before the early start; past that, or when it fails, the fast
text stands. **The two tiers share the CPU, so they are scheduled**
(`speech_stream.Lane`, one per model, `whisper:<name>`; the caller's own
thread runs the job, no worker thread): at most one job per model at a
time, ordered final → one-shot clip / wake check → fast pass; a stream's
newer job replaces its queued one of the same kind (the latest audio
wins), a final drops its stream's queued fast passes, a waiter that gives
up withdraws its queued job (a timed-out final never runs late) and
abandons a running one, which stops at its next faster-whisper segment
(`speech_stream.abandoned()`). **Two accurate passes never run at once**: an
abandoned or stale accurate pass that is running keeps its lane until it
returns (a short phrase is one segment, and CTranslate2 cannot be stopped
mid-call), and the next queues behind it — released, the two split the
cores and both missed the deadline. **Every lane wait is bounded**
(`LANE_WAIT_S`): a fast pass waits at most 3 s for its turn, an accurate
pass 4 s, a clip or wake check 15 s; past it the job is withdrawn and raises
`Skipped` (*waited N s: the model stayed busy*) — a feed that gives up
returns at once with its audio left for the next pass (so a chunk holds its
stream's lock and a thread for at most 3 s), and a clip becomes a 502. A
job still running 60 s after it started (`LANE_STUCK_S`) is presumed hung
and abandoned by the next waiter, as a cancel would, so one model call that
never returns cannot hold a model forever. The recognition calls (a clip,
a wake check, a stream's chunk and `/end`) run on a **pool of their own**
(`routes/speech.py` `STT_THREADS = 8`), not the default `to_thread`
executor, so a busy model never takes the threads the rest of the server
runs on. Once a phrase's accurate pass has started,
no fast pass runs for it except one **settle** pass that hears 0.3 s
(`SETTLE_SECONDS`) past the last loud frame (without it the bench's fast
WER went 28 % → 36 %: whisper clips a word at the window's edge); `/end`
then skips its last fast pass and the tail stands as heard. Speech
resuming makes the early pass stale (withdrawn if it has not started; a
running one finishes, and serves `/end` if no new word followed).
Warm-up primes queue on the same lanes. **Thread budgets**
(`speech.whisper_threads`, CTranslate2's `cpu_threads`, `num_workers=1`):
the fast tier gets a quarter of `os.cpu_count()` (1–4), the accurate pass
the rest (at most 8) — 8 cores → 2 + 6, 4 → 1 + 3; a model serving both
tiers gets the accurate budget. It is skipped for under 0.2 s of speech (100 ms frames louder than
the silence level — two frames, so a lone *stop* still gets corrected and
only a click is skipped) and for a phrase longer than 60 s (the final would
not cover the words already typed). `GET /api/voice`'s
`server_ready.final_ms` (and `final.expect_ms`) is what to budget for
`/end`: over the last 20 waits of passes that returned, once there are
three, the median plus max(250 ms, twice the median absolute deviation) —
not the p95, which sits at the timeout as soon as one wait in twenty hits
it — the bench's 1.4 s before; held to [300 ms, the 1.5 s timeout] either
way — the phone and the desktop seed their wait from it. A timed-out pass
is counted (`final.timeouts`), never recorded as a 1.5 s wait, which had
pinned the median, and the clients' "over" wait with it, at the cap. Every
`/end` that ran the accurate pass logs one INFO line (*voice stream
timing: phrase N s, K fast passes (p50, max ms), final ok|timeout|… N ms,
waited N ms*), so a real p50/p95 can be mined from the server log.
`tests/bench/voice_bench.py` (run with the tool venv's python, which has
faster-whisper and piper; not collected by pytest) is the reproducible
measurement behind these numbers: 48 piper-synthesised command phrases
through a real `Stream`, chunked like the clients. With the hints the
accurate pass hears the control word in 46 of 48 (41 before) at 4.4 % WER
(10.3 % before); the fast tier, bare, 38–39 of 48 at 14.5–17.8 % WER since
cycle 6's merge (26 of 48 at 30.8 % with the old one, the bench's `+old`).

**The voice router** (`backend/web/routes/voice.py` over the pure
`core/voice_router.py`) — one server route that decides whether a finished
phrase is words for the session or a command, so the phone page and the
desktop mic share one grammar (the phone keeps its own copy, mobile.js
`VOICE_CMD`, only as an offline fallback). The default is that the person is
still talking to the session they are on: anything that is not plainly a
command is `{"kind": "prompt"}`, and every pattern matches the WHOLE phrase —
a false command is worse than a missed one.

`POST /api/voice/route` with `{"text": "<one finished phrase>", "session":
"<the title being talked to, or ''>", "title": "<optional: the client's
mapping of a numbered target>", "pending": <optional: the last answer's
`pending`, sent back — see **Asking back**>, "spoke_ms_ago": <ms since the
phrase BEGAN, measured by the client at send time>, "spoke_at": <the same
moment, the client's epoch ms — informational>, "dialog_seen": {"<title>":
{"id": "<dialog id>", "ms_ago": <ms since the client first had it>}},
"heard": "<optional: the phrase's Moonshine text, /api/voice/stream/…/end's
`heard`>", "client": "<optional: who is talking, for `more`>"}` (`spoke_ms_ago`,
`spoke_at`, `dialog_seen`: see **An answer begun before its dialog**) → **200** with one of the shapes below
(**400** `{error}` only for a body that is not an object; an unknown
`session` reads as none). Matching is case- and punctuation-insensitive
(`voiceNorm`: lowercase, anything but letters, digits and `'` a space), and a
leading `ok`/`okay`/`hey`/`please` and a trailing `please` are dropped (the
scroll, interrupt, back, where and commands forms also drop a leading
`mindflock`, `now`, `just`, `can you`, … and a trailing `now` / `for me`).
Every navigation and read command (switch by name, number or next/previous,
scroll, status, list, read, repeat…) also drops a leading filler — `um`,
`uh`, `so`, `alright`, `well`, `now`, `then`, `okay so` — never an answer, a
send, a stop or a new session. Session numbers go to 99 ("session twenty
one", "session number three", "row 2") and take the homophones `to`/`too`,
`for`, `won`, `free`, `ate` right after session/window/row only — an option
or a permission answer never does.

**`near`: a miss that says why.** A `{"kind": "prompt"}` reply may carry
`"near": {"kind": "switch"|"status"|"read"|"question"|"interrupt"|"answer"|"help",
"why": "no_session"|"no_dialog"|"no_focus"|"unaddressed", "arg"?: "<the name said>",
"suggest"?: "<a session that sounds like it>"}` when a clear command verb was
heard but nothing could be done. The words are still typed; clients show a
caption (*Typed — no session called docks (did you mean docs?)*, *Typed —
nothing is being asked*), never speech. After a plain switch verb a unique
close sound-alike is switched to instead ("switch to docks" → docs). A
question about MindFlock NOT said to it while a session is open (`session`
names a listed row) is `{"kind": "help", "why": "unaddressed", "suggest":
"MindFlock, <the question>"}`: typed into that session, captioned *Typed —
say “MindFlock, …” to ask MindFlock instead* — never the question echoed.

**`pending.then`.** Every *Which one: a or b?* now carries a `pending` pick,
with `then` when the pick continues something: `{"kind": "interrupt"}`,
`{"kind": "answer", "choice", "number"?, "words"}`, `{"kind": "question"}`,
`{"kind": "read"}` or `{"kind": "status"}`. Clients send `pending` back
unchanged, as before.

**`heard` beside `text`.** When both are commands, `text` (whisper) wins;
`heard` (Moonshine) is used only when it is a no-words command and `text` is
no command. A session NAME is always read from `text`'s words. "stop it" /
"stop that" is the answer *No* while a permission dialog is up, and an
interrupt (Escape) when none is.

**`heard`.** When the phrase's Moonshine text routes to a command that carries
none of the person's words — `switch`, `switch_index`, `switch_rel`,
`switch_back`, `stop`, `hush`, `cancel`, `off`, `repeat`, `condense`, `list`,
`needs`, `status`, `read`, `pick`, `scroll`, `scroll_more`, `interrupt`,
`where`, `commands` (`speech_moonshine.NO_TEXT_KINDS` plus
`voice_router.NO_TEXT_KINDS`) — the route routes `heard` instead of `text`:
Moonshine is keyterm-biased and decides the control words (whisper's
`school up` with `heard: "scroll up"` scrolls). Otherwise `text` is routed as
before.

| Phrase | Answer |
|---|---|
| anything else, or blank | `{"kind": "prompt"}` — send it to the session (`/send`). No session rows are read. |
| `(switch\|go\|change\|jump\|hop)( me)? (over )?to <name>`, `(take\|bring) me (over )?to <name>`, `(put\|get) me (on\|onto\|in) <name>`, also `(focus\|open\|show\|select) (over )?to <name>` | `{"kind": "switch", "title", "name", "say": "Now on <name>, <state word>[: <task_headline>]. [<its last_say>]"}` — the last reply only while it is news: the row is `idle` and its `activity_since` (the turn's end) is at most 120 s old (`FRESH_REPLY_S`); else just where you are. `<name>` is matched against each row's display `name` and its title (`find_sessions`): the words around a name are dropped (`the`, `my`, `a`, `session(s)`, `window`, `one`, `called`; `bot` / `agent` when they match nothing), and every word left must name a word of the name — across hyphens, underscores and letter/digit runs (`sitecheck` ↔ sitecheck-bot7, `bot seven` ↔ bot7, `site check` ↔ sitecheck), a plural, its start (3+ letters) or one wrong letter (5+) allowed; one session's whole name said wins, then whole words over starts; when no row matches every word, the unique row matching most (at least half) of them. A tie → `{"kind": "ambiguous", "say": "Which one: <A> or <B>?", "candidates": [{title, name}], "pending": {"kind": "pick", "candidates": […]}}`; nothing → `{"kind": "no-session", "say": "No session called <words>. Sessions: <A>, <B>, <C>."}` (at most 6 names; `"There are no sessions."` with none). After a polite lead (`can you`, `could you`, `let's`, `I want to`, …) a miss is `{"kind": "prompt"}`. Other devices' `<device>::<title>` rows count — the client selects the title it gets. |
| `(open( up)?\|show( me)?\|focus( on)?\|select\|pull up\|bring up\|talk to\|go back to\|back to\|let me see) <name>`, `(bring\|pull\|call) <name> up` | The same `switch` / `ambiguous`, but only for a session whose whole name or title is said, or its start in whole words (`open sitecheck`); with `session` / `window` said (`pull up the settings session`) any match as above. No match → `{"kind": "prompt"}` (`open the readme`, `show me the logs`, `go back to the old approach`). |
| `what did <it\|name> (just )?(say\|reply\|answer\|write)`, `what was (the\|its) (last )?(reply\|answer\|message)`, `what was the last thing it said`, `read (me )?(it\|that\|it out\|the (last )?reply\|its (last )?reply\|what it said)` | `{"kind": "read", "title", "name", "say": "<name> said: <its last_say>"}` — whatever its age (`"<name> is still working. Before that it said: …"`, `"<name> hasn't said anything yet."`, `"No session is open."`). A name only as `<name>, yes` takes one (whole name or its start); an unknown one is a prompt. |
| `(what\|which) sessions (do i have\|are (up\|open\|running))`, `list (the \|my )?sessions`, `what('s\| is) (up\|open\|running)` | `{"kind": "list", "say": "Sessions: <A> (working), <B> (waiting on you), <C> (idle)."}` — at most 10, then `, and N more`. |
| `(what\|who) needs (me\|attention\|my attention)` | `{"kind": "needs", "say": …}` — the rail bell's attention set (a question, a failed setup or pre-commit, failing checks, an offline terminal, idle 20 min on uncommitted work), most urgent first, three at most: `"<A> is asking: <its asking.text, else its last_say>"` (a question asked in prose counts — its row's `asking.kind == "question"` reads as `Question` here and in `status`/`list`) / `"<B> is waiting on failing checks."` / `"Nothing needs you."` |
| `status`, `what's it doing`, `what's happening`, `what's going on`, `how's it going`; `what('s\| is) <name> (doing\|up to\|working on)`, `how('s\| is) <name> (doing\|going\|getting on\|coming along)` | `{"kind": "status", "say": "<name> is working for 5 minutes. <its last_turn>"}` — the CURRENT session (`"No session is open."` / `"<title> is not listed."`), or the named one (its whole name or start, as `<name>, yes` takes one; else a prompt: `what is the test doing`). |
| `(switch\|go\|…) (over )?to [session\|window\|number] <N>`, `(switch\|go\|…) to the <Nth> (one\|session\|window)`, `session <N>`, `number <N>`, `window <N>`, `the <Nth> session` | `{"kind": "switch_index", "index": N}` — 1-based, in the CLIENT's numbering (the desktop's rail order, the phone's list order), so the client maps it. `<N>`: `one`…`twenty` or digits; `<Nth>`: `first`…`tenth` or `3rd`. `the <Nth> one` alone is this too — unless the session being talked to is asking (`activity: clarify`), when it picks that option (an `answer`, below). |
| `next (session\|one\|window)`, `previous (session\|one\|window)` (optionally after `(switch\|go\|…) to the`), a bare `next` / `previous` | `{"kind": "switch_rel", "delta": 1\|-1}` — the client moves along its own order. |
| `go back`, `switch back`, `back`, `take me back`, `go back to the (last\|previous\|other) one`, `last session`, `the last one`, `the one before` | `{"kind": "switch_back"}`, no `say` — the CLIENT goes back to the session it had focused before this one (the desktop's most-recently-used order, the phone's previous selection). `go back to <name>` is a switch by name (above). |
| `where am I`, `where are we`, `(which\|what) session is this`, `what session am I (in\|on)`, `what's this session called` | `{"kind": "where"}`, no `say` — the client says the focused session's name (an answer, not an echo). |
| `scroll( it\| the output\| the screen\|…) (back )?(up\|down)` and after it `a bit` / `a little` (half a page), `half a page`, `a line`, `<N> (pages\|lines)`, `a few lines`, `twice`; `(half )?page (up\|down)( twice\| <N> times)?`; `scroll (back )?to the (top\|bottom)`, `(go\|jump) to the (top\|bottom\|end)`, `back to the bottom`, `scroll all the way (up\|down)`, `show (me )?the latest` | **Done here** on the session the client names in `title` (else `session`): its agent pane scrolls the way the mouse wheel would — tmux copy-mode (entered with `-e`: scrolling back down past the bottom leaves it; `bottom` leaves it), or wheel reports for an app that grabbed the mouse (Claude Code, opencode…). → `{"kind": "scroll", "dir": "up"\|"down", "amount": "page"\|"half"\|"line"\|"top"\|"bottom", "count": N, "title", "ok": bool}`, no `say` (`ok: false`: no such local session, another device's, not running, or tmux refused). No session rows are read. `scroll down to the footer and fix the margin` is a prompt. |
| `more`, `keep going`, `keep scrolling`, `scroll more`, `further`, `again`, `a bit more`, `some more`, `once more` | Only when the SAME client (`client`, else its address + user agent) scrolled the same title in the last 20 s (`voice_actions.SCROLL_AGAIN_S`): that scroll again, answered as `scroll` above. Otherwise `{"kind": "prompt"}` — the words stay words (`keep going` to an agent). |
| `interrupt`, `interrupt (it\|the session\|the agent\|this session)`, `(press\|hit\|send) (the )?escape( key)?`, `escape`; `interrupt <name>` | **Done here**: Escape in that session's agent pane — `/answer`'s key path (`agent_io.send_answer`) without its dialog gate → `{"kind": "interrupt", "title", "ok": bool}`, no `say`. The session is the named one (whole name or its start; any match once `session` is said; no match → a prompt: `interrupt handler is broken`; several → `ambiguous` with no `pending`), else `title`, else `session`. |
| `what can I say`, `what commands are there`, `(list\|show) (the\|voice) commands`, `voice commands`, `help` | `{"kind": "commands", "say": "<two short sentences naming the main groups>", "items": [{"say": "scroll up", "does": "Scroll the session's output up a page"}, …]}` — every command (`voice_router.GUIDE`, one table the tests route phrase by phrase): switching, back, where, scrolling, interrupt, list / needs / status, read / repeat / summarize, a new session, answers, the radio words (`over`, `over and out`, `disregard`, `scratch that` — the person's own `voice.words`), stop / hush, voice off. |
| An answer to a dialog — bare: `yes`, `no`, `always allow`, `approve`, `deny`, `allow it`, `go ahead`, `option two`, `the second option`, `answer <answer>`, `tell it <answer>`; targeted: `<target>, <answer>`, `<answer> to <target>`, `(answer\|say) <answer> (to\|on\|for) <target>`, `tell <target> (to )?<answer>` | `{"kind": "answer", "choice", "number"?, "words", …}` — see **Answers** below. |
| `what('s\| is) <it\|target> asking`, `what does <it\|target> want`, `what's the question`, `read (me )?the question (again)?`, `read that again` | `{"kind": "question", "title", "name", "say": "<name>: <the dialog's question, what it runs and the choices>"}` — the dialog read out the phone's way (`voiceDialogSpeech`); with no parsed dialog the dialog's question line (a question asked in prose included: `/dialog` serves it as `kind: "question"`), else the session's `Say:` line when it `has_question`, else `"<name>: Nothing is being asked."`. A numbered target → `{"kind": "question", "index": N}` (map it, send `title`); no session → `{"kind": "question", "say": "No session is open."}`. `what did it say` is `read` (above). |
| A question about MindFlock itself: question-shaped (`how (do\|does\|can\|…)`, `what`, `where`, `which`, `why`, `when`, `can i`, `is there`, `is it possible`, `explain`, `tell me about`) AND said after `help` / `help me understand` (addressed). Unaddressed — naming MindFlock (`in mindflock`) or one of its features (sessions, templates, schedules, fences, zones, autopilot / Fast-track, team runs, devices, the phone page, voice, tickets, PRs, worktrees, settings, peers, extensions, the rail, notifications, the code map, …) with no word of the agent's work (`fix`, `bug`, `test`, `code`, `file`, `error`, `this`, `my project`, …), the session's state (`doing`, `said`, `status`, `how many`, …) or `you` (but the generic `how do you`) — it is only a guess, taken **only when there is no session to type into** (`session` empty or not a listed row) | `{"kind": "help", "text": "<the question, normalised, the help lead dropped>"}` — the client says *Looking that up…* and asks [`POST /api/voice/help`](#voice-talking-to-a-session-from-the-phone) `{text}`, then speaks its `say`. While a session is open the unaddressed guess is a prompt with `near` `{"kind": "help", "why": "unaddressed", "suggest": "MindFlock, <the question>"}`: the owner's prompts to an agent working on MindFlock ask about its sessions, PRs and settings all day (`where do the tickets get picked up` is typed). `how do I fix the login bug` stays a prompt; `help: how do I fence a session` is help; `mindflock, …` is the assistant's (it answers help questions too). Checked after `question`, before the answers. |
| Addressed to MindFlock itself: the wake word FIRST (after an optional `hey` / `ok` / `okay` / `please` / `ask`), then anything — `core.voice_words.wake_at`: `mindflock`, `mind flock`, `mine flock`, `mindlock`, `min flock`, `mind flog`, `minh flock` and the person's own wake word as they come; any other form the recogniser writes for it (`voice_words.HEARD`: `my flock`, `mind block`, `me flock` …) or one or two words that sound like it only with a pause mark right after (`My flock, open settings.` — `my flock open settings` is dictation) — or `flock` first; not `flock mode …`, not `MindFlock's …`, never the name alone or mid-sentence. And said TO it, not about it: the name with a pause mark after it (`MindFlock, …`), or before a request — a `voice_words.wake_asks` lead (`open`, `show`, `what`, `where`, `how`, `switch`, …), a command of the router's own (`MindFlock yes`), a question word or inverted question (`why`, `when`, `can we`, `is there`, `should I`) or an imperative the assistant does (`close`, `tell`, `send`, `set`, `turn`, `explain`, …; `voice_router._ADDRESS_RE`, mobile.js `VOICE_ADDRESS_RE`). The name as a sentence's subject — `MindFlock should restart the server when …`, `MindFlock keeps dropping the mic` — is a prompt. The desktop sends such a phrase here wherever it falls in a dictation, mid-message too | `{"kind": "assistant", "text": "<the rest, as said>"}` — the client posts it to [`POST /api/voice/assistant`](#the-voice-assistant). Checked first, right after `cancel`, so `mindflock, how do I fix the login bug` is the assistant's (it can still answer help questions). When the rest is itself one of the client's own words or a pane action (`cancel`, `stop`, `hush`, `off`, `repeat`, `condense`, `switch_back`, `where`, `scroll`, `scroll_more`, `interrupt`, `commands`) it is that command: `MindFlock, stop listening` stops the mic. |
| `[I want to\|can you\|let's\|…] [start\|open\|create\|make\|spin up\|launch\|give me\|I want\|…] [a\|another] new (session\|agent)` or `another session` or `spin (one\|another one\|a new one) up` — then `[called\|named <name>] [in\|for\|on <repo>] [to\|and\|that <task>]`; a plain `a session` with a verb and one of those (`create a session to fix the login bug`); the bare `new session <task>` | Creates a session → `{"kind": "new", "title", "name", "say": "Started <name> in <repo name>."}`; or asks first → `{"kind": "ask", "say": "In which project? …" \| "What should it do in <repo>?", "pending": {"kind": "new", …}}`; or `{"kind": "new-failed", "say"}`. See below. `start a session` alone is a prompt. |
| `cancel`, `never mind`, `forget it` / `stop`, `stop (listening\|recording\|dictating\|the mic\|the microphone)`, `mic off`, `turn off the mic`, `pause listening`, `that's all`, `done talking` / `stop talking`, `stop speaking`, `stop reading`, `be quiet`, `quiet`, `hush`, `shut up`, `(that's) enough` / `voice off` / `say that again`, `repeat` / `summarize (that)`, `summary` | `{"kind": "cancel"\|"stop"\|"hush"\|"off"\|"repeat"\|"condense"}` with no `say` — the client acts on its own (`stop`: it stops listening; typed text stays; `hush`: it cuts what is being said and drops everything queued, and keeps listening if it was). The `stop` and `hush` phrases are the person's `voice.words` (**Voice words** below); those listed are the defaults'. |

Every `say` is a sentence the client speaks as is. Rows are
[`GET /api/instances`](#get-apiinstances)'s own (`name`, `activity`,
`activity_since`, `last_say`, `last_turn`, …), read only once the phrase is a
command; rows hidden off the rail (`hidden_by`) are never named. Words that
are not one of these forms stay a prompt: `yes, but run the tests first`,
`stop the server`, `go back to the old approach`, `the answer is no`, `go
back and fix the test`, `more tests please`, `press escape twice in the dialog
to close it`. `scratch that` is no command: it is the client's radio word
(`voice.words.undo`) — at the end of a phrase it takes back the words said
before it; alone, the last phrase typed and not yet sent.

**Typing after a scroll.** A voice-scrolled pane is in tmux copy-mode, where
keys are copy-mode's commands. The scroll arms `mux.guard_typing` for that
session, and from then on every `send-keys` that types into it (`/send`, live
dictation, `/answer`, the queue drain, a guest's keys — all go through
`mux.run`) first leaves copy-mode when the pane is still in it (tmux's own
`if-shell -F '#{==:#{pane_mode},copy-mode}'` in the same invocation:
`mux.leave_copy_mode`) — the words reach the agent, and an `interrupt`'s
Escape reaches it instead of only leaving copy-mode. Copy-mode entered any
other way (the mouse wheel over an app that leaves the mouse to tmux) and
keys typed in an attached terminal keep tmux's own behaviour.

**Asking back.** Two answers ask something and carry `pending`, which the
client keeps (≈30 s: the phone's `VOICE_PENDING_MS`, the desktop's
`PENDING_MS`) and sends back verbatim with the next phrase; any answer
without a `pending` drops it.

- `ambiguous` → `{"kind": "pick", "candidates": [{title, name}]}` (at most
  6, in the order read out). The next phrase is a pick when it names one:
  its place (`the first one`, `second`, `number two`, `the last one`; past
  the end → `ambiguous` again, `"There are 2. Which one: …"`), its state
  (`the one that's working`, `the idle one`, `the one asking`; none →
  `"None of them is working. Which one: …"`), or a fragment of its name
  (`copy two`, `bot seven`; `I mean` / `go to` before it dropped) — a tie
  among candidates goes to the one the words END, and a fragment still
  shared asks again, narrowed. The pick is a `switch`. A candidate no longer
  listed is ignored. Anything else is routed as usual (`never mind` is
  `cancel`, `switch to docs` a switch, `fix the test` a prompt). A pick
  comes before Claude's question tool's answer (`two` said to a session
  showing one).
- `ask` (a new session) → `{"kind": "new", "await": "repo" | "task",
  "name", "task", "choices"?: [repo names as read out], "repo_name"?,
  "repo_path"?}` — the fields gathered so far. Awaiting the **project**: a
  known repository the words name (`parser`, `the sitecheck repo`, `site
  check bot six`), `this one` / `the same project` (the current session's),
  `the second one` (in `choices`), or the project and then the task
  (`parser, add tests`); anything else asks again (`"I don't know a project
  called <words>. In which project? …"`), but a command (`switch to docs`,
  `what needs me`, `stop listening`) is routed as usual. Awaiting the
  **task**: the phrase is the task as said (`to` / `it should` / `have it`
  before it dropped); `nothing`, `no task`, `just start it` start it with
  none; only `stop` / `hush` / `voice off` are commands. Both: `never mind`,
  `cancel`, `don't start it` → `{"kind": "new-failed", "say": "Okay, no new
  session.", "cancelled": true}`. A `repo_path` this server does not know
  (the current session's, or a known repository) is not trusted — the
  project is asked for again. Once nothing is missing the session is
  created as below and the answer is `new`.

```json
POST /api/voice/route {"text": "switch to the sitecheck session", "session": "docs"}
→ {"kind": "ambiguous", "say": "Which one: sitecheck-bot7 or sitecheck-bot7-copy-2?",
   "candidates": [{"title": "sitecheck-bot7", "name": "sitecheck-bot7"}, …],
   "pending": {"kind": "pick", "candidates": […]}}
POST /api/voice/route {"text": "copy two", "session": "docs", "pending": {"kind": "pick", "candidates": […]}}
→ {"kind": "switch", "title": "sitecheck-bot7-copy-2", "name": "sitecheck-bot7-copy-2",
   "say": "sitecheck-bot7-copy-2."}

POST /api/voice/route {"text": "start a new session", "session": "docs"}
→ {"kind": "ask", "say": "In which project? MindFlock, sitecheck-bot5 or parser?",
   "pending": {"kind": "new", "await": "repo", "name": "", "task": "", "choices": […]}}
POST /api/voice/route {"text": "parser", "session": "docs", "pending": {…}}
→ {"kind": "ask", "say": "What should it do in parser?",
   "pending": {"kind": "new", "await": "task", …, "repo_name": "parser", "repo_path": "/r/parser"}}
POST /api/voice/route {"text": "add tests for the queue", "session": "docs", "pending": {…}}
→ {"kind": "new", "title": "add-tests-queue", "name": "add-tests-queue",
   "say": "Started add-tests-queue in parser."}
```

**Numbers are the client's.** `switch_index` / `switch_rel` and a numbered
target (`session three, yes`, `what is number 2 asking`) carry `index` /
`delta` and no `say`. To finish one, the client maps it to a title and calls
again — either the same `text` with `"title": "<that title>"` (a switch then
comes back as the full `switch` answer with its `say`; an answer or question
as below), or the answer's own `words` with `"session": "<that title>"`. No
other route is needed.

**Answers.** An answer is a phrase made only of answer words (yes, yeah, yep,
yup, sure, ok/okay, approve, allow, go ahead, do it, no, nope, deny, reject,
don't, skip, cancel, stop, always, don't ask again, … — any other word and
it is a prompt), or `option <N>` / `the <Nth> one`. `choice` is what it
says, the phone's order (mobile.js `voiceParseAnswer`): `always` only for a
whole-answer always form (`always`, `yes, always`, `always allow that`,
`yes and don't ask again`), else `no` for a NO anywhere (`no, not always`,
`no, option 2`), else `yes`, else `number` with `number: N`. `words` is the
answer part as heard (normalised, the target removed). The **target** is the
session being talked to (bare forms, `it`, `the agent`), a number (`session
<N>`, `number <N>`, `window <N>`, `the <Nth> session` → `index: N`, see
above), or a name. After `tell` / `answer … to` a name is matched like
`switch` (a tie → `ambiguous`, nothing → `no-session`); in `<name>, yes` and
`yes to <name>` only a session's whole name or title, or its start in whole
words (`invoice` for invoice-parser), counts, and an unknown name leaves the
phrase a prompt (`update the docs, yes`).

For a resolved local session the server reads its live dialog — the same
body [`GET /api/instances/{title}/dialog?quiet=1`](#another-agents-view-output--answer)
serves — and adds:

- a parsed dialog: `"dialog_id"` and `"keys": ["<key>"]`, the option the
  phone's `voiceParseAnswer` picks (permission dialogs take words only —
  numbers never pick one, and `always` without an always option is the yes;
  dialogs of `other` options take a number, by the option's key), with
  `"say": "Answered <yes|no|always|the option's label> on <name>."`. When
  nothing is picked: `"keys": []` and `"say": "I didn't catch that for
  <name>: say yes, no, or always."`.
- no parsed dialog: `"no_dialog": true`, `"say": "<name> is not asking
  anything."` (`"… is waiting on you: open the screen."` for a dialog it
  can't parse; `"… asked in words, not a dialog: switch to it and say your
  answer."` for a question asked in prose — `/dialog`'s `kind: "question"`;
  `"… is on another computer: answer it there."` for a
  `<device>::<title>` row, whose dialog is never read here). A BARE answer
  with no parsed dialog is `{"kind": "prompt"}` instead — the agent may have
  asked in words, and `yes` reaches it typed, as before.

**An answer begun before its dialog** (R8-bis, `voice_router.answer_in_time`):
a phrase whose answer would press keys (a dialog's, or Claude's question
tool's) is pressed only when the person **began** saying it at least
`ANSWER_AFTER_S` (**0.3 s**) after the dialog was there to see — under the
fastest human reaction to something appearing on a screen, so a "yes" said
into a dictation 300 ms before a permission prompt came up (the cycle-2
judge's probe: it answered "Allow rm -rf build?") is no answer to it. The
times are on **this server's clock**: `spoke_ms_ago` and each `dialog_seen`
`ms_ago` are ages the client measured from its own clock at send time, read
against the arrival time — a client whose clock is off does not matter
(`spoke_at` is never compared with the server's clock; the network's delay
shifts both ages alike, and the margin covers it against the server's own
stamp). When the dialog was there (`voice_router.dialog_visible_at`) is the
LATEST of:

- the client's first sighting of **that same id** (`dialog_seen[title]`) — a
  sighting of another id counts for nothing, so when the session's dialog
  changed since the client saw it, the answer is `early` until the client
  reports the new one;
- the server's stamp of the session going to `clarify` (the row's
  `asking.ts` — `core.asking` `dialog_asking`, `agent_state.state_since`);
- the session's **last answer**, by any path — a voice answer, a click on the
  strip or the pop-up, a push button, an orchestrator: every settling
  `POST /api/instances/{title}/answer` stamps it (`voice_actions.answered_at`;
  a multi-select tick is not an answer, and removing the session drops it),
  and so do **keys typed straight into the pane** — the terminal websocket
  (every frame that reaches the pane: the owner's attach, a guest typist)
  and a non-dialog-safe `/send` — when they hold a settling key (Enter, a
  digit 1–9, y/n, a bare Escape; `agent_io.settling_input`, which first
  strips mouse reports, focus, arrows and paging, paste brackets, terminal
  replies and Alt chords, so a wheel scroll over a prompt never counts)
  while a dialog was up just before them (`server._note_pane_input`: the
  last activity reading was `clarify` / `limit`, or the probe's last screen,
  at most 15 s old, shows a dialog by the provider — a sub-agent's prompt
  under a `working` row; cached reads only, no tmux) —
  plus `ANSWERED_MARGIN_S` (**0.2 s**, the network delay a client-measured age
  carries against this server's own clock). Whatever is up now came after
  that answer, so a phrase begun before it can never answer the next dialog —
  not even an identical prompt asked again with the **same id** by a client
  that kept its old sighting, nor one whose clarify gap the server missed (a
  sub-agent's prompt, a fast re-ask). In memory only: a restart forgets it,
  and the other two bounds still hold.

Each is no earlier than the dialog appeared. Without `spoke_ms_ago`, or without the client's sighting of
that dialog (an older page, a dialog the page never had), nothing is pressed
either — the server never presses on a guess. Instead of the answer:

```json
{"kind": "early", "title": "docs", "name": "API docs", "dialog_id": "a1b2c3",
 "say": "API docs asked just now: say your answer again.", "early_ms": 450}
```

(`early_ms`: how much sooner than allowed the phrase began; null without
timing). The client presses nothing: the phone reads the dialog out when it
is the session being talked to (its next words answer it) and says `say`
otherwise; the desktop says `say`. Both clients apply the same rule
themselves before any `/answer` (and for the phone's offline answers, which
never reach the router) — see web-ui.md, *Answering by voice*.

What is read (`voice_router.phrase_timing`): `spoke_ms_ago` and each
`ms_ago` are milliseconds in `0..600000` — a negative, non-numeric or
boolean age is dropped as if absent, and so is a `spoke_ms_ago` over 600 s;
a `dialog_seen` age over 600 s counts as 600 s (a later sighting is only ever
stricter, so a dialog left waiting 30 minutes stays answerable); at most 64
`dialog_seen` entries are read, and one without an `id` is skipped. Only
`answer` replies that carry a `dialog_id` and `keys` are checked; every other
kind (`prompt`, `switch`, `stop`, `question`, …) passes through unchanged.

**Compatibility:** the rule fails closed, so it changes behaviour for any
caller that predates it. A request without `spoke_ms_ago`, or without a
`dialog_seen` entry whose `id` matches the dialog, **always** gets `early` for
a key-pressing answer — a stale desktop bundle, a cached old phone page or a
script hears *say your answer again* every time and can no longer approve a
dialog by voice. Send the three fields (and, for streams, a per-page `client`
id — [`POST /api/voice/stream`](#voice-talking-to-a-session-from-the-phone), from the same cycle).

Nothing is pressed here: the client posts `{"keys", "dialog_id", "by":
"user"}` to [`/answer`](#another-agents-view-output--answer) — it owns
`approve_dialogs` — and speaks the `say` once that succeeds. Example:

```json
POST /api/voice/route {"text": "docs, always", "session": "parser"}
→ {"kind": "answer", "title": "docs", "name": "API docs", "choice": "always",
   "words": "always", "dialog_id": "a1b2c3", "keys": ["2"],
   "say": "Answered always on API docs."}

POST /api/voice/route {"text": "session three, yes", "session": "parser"}
→ {"kind": "answer", "choice": "yes", "index": 3, "words": "yes"}
POST /api/voice/route {"text": "session three, yes", "session": "parser", "title": "docs"}
→ (the full answer for docs, as above)
```

**`new`**: examples — `new session to fix the login bug`, `open a new
session called parser in mindflock`, `start a new session in sitecheck and
add tests for the queue`, `new session`. The **repository** is the one
named, when the words after `in`/`for`/`on` (or their longest leading run —
`in mindflock fix the tests` is repo `mindflock`, task `fix the tests`) name
one MindFlock knows: what the New dialog suggests
(`GET /api/repos/suggest`) plus every local session's
repository, by folder name with spacing, case and punctuation ignored
(`site check bot 5` is `sitecheck-bot5`; an unambiguous start like
`sitecheck` picks the most recent match; number words count, `bot six` is
`bot6`), or a known one the task ends on (`create a session to fix the login
bug in mindflock`). Words after `for`/`on` that name no repository are the
task (`new session for the login bug`); after `in` they were meant as a
repository and nothing is guessed: `ask` with `"I don't know a project
called <words>. In which project? …"`. Named none → the only one known, else
`ask` `"In which project? <the current session's first, then the most
recent, at most 6>?"`; none known → `"I don't know any projects yet: open
one from the New dialog first."` (`new-failed`). No task → `ask` `"What
should it do in <repo>?"`. The **title** is the `called` name hyphenated (≤ 32 chars), else
the first four words of the task named the New dialog's way
(`title_from_prompt`: `fix the login bug` → `fix-login-bug`), else
`voice-session`; made unique with `-2`, `-3`… against every session and
rename (`core.session_create.free_title`). The session is created exactly
like the New dialog's (`core.session_create.create_result`, the same code as
`POST /api/instances`, so the provider, branch, launch flags and plan-first
are the defaults), with the task as its first `prompt` (seeded or queued as
that route decides), and its **voice flag is turned on** so its first reply
ends with a `Say:` line. Only local sessions are created. A refused create
→ `{"kind": "new-failed", "say": "Couldn't start it: <its error>."}`, still
200; a create that fails later in the background is reported the way every
create's is (`session.create_failed`, [`GET /api/create_failures`](#get-apicreate_failures)).

### Voice words

The keywords every voice client listens for are **ours by default and the
person's own once changed** in Settings → Voice: the setting `voice.words`
(synced across their devices, owner-only through `POST /api/settings`
`{"voice": {"words": {...}}}`; `{}` = all defaults). `GET /api/voice`
serves the effective set as `words` — every kind present, plus `heard` (below) — and every client
builds its matchers from it:

| Kind | Default | Who acts on it |
|---|---|---|
| `send` | `over` | the client: types the pending words and presses Enter, keeps listening |
| `end` | `over and out`, `over, out` | the client: sends the pending words and stops listening |
| `clear` | `disregard` | the client: drops the pending words |
| `stop` | `stop`, `stop listening`, `mic off`, `pause listening`, `that's all`, `done talking` | the router (`stop`): the client stops listening, typed text stays |
| `hush` | `stop talking`, `be quiet`, `quiet`, `hush`, `shut up`, `enough` | the router (`hush`): the client stops speaking, keeps listening |
| `wake` | `mindflock` (one string) | `POST /api/voice/wake` |

Each phrase is lower case, 1–40 characters of letters, digits, spaces,
apostrophes and commas, at most 6 per kind; `wake` is one or two words of
letters, 3–20 characters. A save is normalised (`core.voice_words.normalize`):
anything invalid is dropped, duplicates collapse, and a kind left empty — or
equal to ours — is not stored, so it follows the default.

**What the recogniser writes** (`words.heard`). Whisper does not always
write the word that was said — "over" comes out as *ova*, "disregard" as
*dis regard*, "over and out" as *over an out*, "mindflock" as *mind lock* —
so `words` also carries `heard: {send: [...], end: [...], clear: [...],
stop: [...], hush: [...], wake: [...]}`: for each kind, the forms the
recogniser is known to write for the phrases in its list
(`core.voice_words.HEARD`, a curated table keyed by phrase — every entry a
mishearing seen in practice and *not* a plausible last word of dictation, so
*hover* and *ever* are not "over"), at most 24 per kind, empty for a kind
made only of the person's own phrases. The forms follow their phrase: drop
"quiet" from `hush` and *quite* goes with it; move it to `clear` and *quite*
clears. Every client folds `heard` into its matchers beside the words (the
desktop's `lib/voiceWords` `heardOf`, the phone's `voiceWordsWide`) and the
router hears them as the phrase (`stop listing` stops, `be quite` hushes);
`POST /api/voice/wake` takes the wake word's forms. `heard` is derived, never
saved: `normalize` drops it, and `words_default` has none.

**A letter off** (`core.voice_words.sound_key` / `sounds_like`). A phrase
the person added has no table, so every client and the router also take a
phrase heard a little off — *rodger* for "roger", *pipe town* for "pipe
down", *scrap dat* for "scrap that" — by one rule, implemented identically
in Python, the desktop (`lib/voiceWords.ts` `soundKey` / `soundsLike`) and
the phone (`mobile.js` `voiceSoundKey` / `voiceSoundsLike`) and pinned by
the shared fixture `tests/unit/data/voice_sounds.json` (pytest and vitest
both run it): the letters of what was said and of the phrase, run
together, must be within a margin of edits that shrinks with the phrase —
two from eight letters, one from five, none below, so a four-letter word
("over", "stop", "halt") is only ever itself or a `heard` form — *and* share
a compact metaphone-like key (voiced consonants folded onto unvoiced,
vowels after the first letter dropped: "over" → `ofr`, "hover" → `hfr`,
"oven" → `ofn`), one key edit allowed from five key letters; a phrase of
eight letters or more also takes a same-key homophone one letter further
off (*sight check* for sitecheck). It is a WHOLE-phrase comparison, only at
the end of an utterance (the send / end / clear words, with their tail
word) or as the whole utterance (the hush words; the router's one-word
`stop` / `hush` commands): a sound-alike never fires mid-sentence or with
more words after it — *over the bridge*, *this regard is important*, *the
summit meeting* are dictation. The stop phrases at the end of dictation
(`stop listening`, `mic off` …, with their older wordings: *stop recording*)
match word for word (the words or a `heard` form) first, then a letter off
(*Top listening*, *Dop recording*, *hault listening*: each phrase against as
many words as it has, then `sound_tail`'s split forms). `core.voice_words.control_kind(text, words)` is the reference
reading of one finished phrase that both clients' matchers follow.

**The regex contract** (`voice_words.phrase_regex(phrases)`): one
non-capturing alternation, longest phrase first, each escaped, a comma
optional — `["over and out", "over, out"]` → `(?:over and out|over,? out)`.
No anchors, flags, lookbehind or named groups: the same source compiles in
Python's `re` and in JavaScript (`new RegExp("^" + src + "$", "i")`, with or
without `u`); no phrases → `(?!)`, which never matches. The router keeps a
default phrase's spoken variants while that phrase is in the list (`stop
listening` also hears *stop recording / dictating / the mic / the
microphone*; `mic off` *turn off the mic*; `that's all` *that is all*;
`done talking` *I'm done talking*; `stop talking` *stop speaking / reading /
saying that*; `enough` *that's enough*, *enough of that*) and its `heard`
forms; a phrase the person adds is matched whole, or a letter off
(`sounds_like`, above).

### Flock mode: every prompt asks for workers

`backend/web/routes/flock.py` over `core/flock_mode.py`. While a session's
Flock mode is on, every prompt the person submits to it carries the mode's
words without them typing anything. By default (`general.workers_decide`,
[configuration](configuration.md)) the words ask the agent to **place the
prompt**: do a small follow-up in the session, split a large one across
workers (the **workers request** — `general.workers_request` with `{model}`
replaced by `general.workers_model`, the text `GET /api/config` serves as
`flock.request`), or start a separate idea as its own session on its own
branch (`spawn_session(separate=true)`). With `workers_decide` off the words
are the workers request alone. `GET /api/config` serves them as
`flock.every_prompt`, with `flock.decide`. The
flag is the file `<voice flag dir>/<tmux session>.flock` (the voice flags'
directory and keying), and its **content is those words**: Claude's
`UserPromptSubmit` hook (`provider.voice_prompt_hook()`) prints it on every
prompt, after the voice instruction — terminal-typed prompts included —
and Claude Code injects that as context. Every other CLI gets `"\n\n"` +
the words typed after each `/send` text instead (one line, so nothing submits
early). `/send`'s own `flock: true` asks that one prompt for workers: it
types the workers request, whatever the mode says. A settings change re-writes
every `.flock` file, and so does a server start. No event: clients read the row's `flock` (the SPA polls
rows every 4 s).

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/instances/{title}/flock` | Body `{"on": true\|false}` → `{flock: bool}`, read back after the write. **On** writes the `.flock` file with the current request text and, for a hook CLI, re-runs `install_activity_hooks` so a session launched by an older build gets the hook that prints it (Claude Code hot-reloads it). **Off** removes the file. **400** without a boolean `on`, **404** unknown session, **409** for a `<device>::<title>` title that reaches the route unrelayed (the flag is only ever written by the device that runs the session), **500** when the file can't be written. **Another of your devices' session:** `POST /api/instances/<device>::<title>/flock` is relayed by the session proxy (`core.remote`) like any per-session write, the device that runs it writes its own flag (a relayed request is accepted — the target's `remote_control` gate and token/fleet key already decided), and the proxy re-reads that device's rows before answering, so the next `GET /api/instances` already carries the new `flock`. Owner-only: a guest link gets the gate's 403 (`flock` is not a guest session write) |

### Inter-agent messages

A message one session's agent (through the MindFlock MCP), the CLI
(`mindflock msg`) or any API client leaves for another session. It is stored
in the recipient's mailbox (`~/.mindflock/mailbox.json`) and reaches it
**exactly once**, by whichever happens first:

- the server's delivery lane types it into the agent pane once the agent is
  stably idle, so it becomes `delivered`;
- the recipient fetches it with `mark_read`, so it becomes `read`, which also
  cancels the typing.

The full semantics are in [mcp.md](mcp.md#messages).

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/instances/{title}/messages` → 201 | Leave a message for `title`. Body `{text, from?, reply_to?, delivery?, kind?, data?, type?, request_id?}`, described below the table; `type` is typed mail — `status` (stored, never typed), `question` (open until the recipient replies with `reply_to`), `handoff` — and a bare `status` to a session waiting on the sender's answer is **409** `{error, answer_owed: "<question id>"}`. → **201** `{message, delivery: "delivered"\|"unconfirmed"\|"pending"\|"held", detail?}` (`unconfirmed`: typed, Enter pressed, text never seen in the box — consumed, never retyped; the message carries `unconfirmed: true`) and a `session.message` event on the recipient. **400**: empty or non-string `text`, `text` > 20000 chars, an unknown `from`, `from` == the recipient, a bad `delivery`/`kind`, `data` not an object or > 8192 bytes serialized or carrying `peer` (reserved for agent messages over a peer link), a non-string `reply_to`. **404**: unknown recipient |
| POST | `/api/instances/<peer>::<title>/messages` → 202 | On a session a peer shares with you ([peer-link.md](peer-link.md#agent-messages-across-the-link)): body `{text, from, reply_to?}` — `from` one of your sessions — is sent over the link (`agent_msg`), stored in THAT session's inbox on their machine and typed in there as another person's agent → **202** `{ok, id, their_id, peer: true}` (`id` is what their reply names as `reply_to`; a `delivery` other than `auto` is sent as `auto` with a `detail`). **400**: no/unknown `from`, empty or over-long `text`, a `kind` other than `message`. **409**: not shared with you (or they stopped sharing it). **503**: the peer is offline. **403**: relayed by another MindFlock, or a guest link. `GET` on a peer row is **409** "their inbox lives on their machine" |
| GET/POST | `/api/instances/<peer>::<title>/chat` | The people chat of a session a peer shares with you (docs/people.md "A small chat"; the chat lives on THEIR machine). GET `?since=<id>` → `{messages, me}` like a local session's: your copy of their chat — each line they push over the link (`chat_out`) since the row appeared, ids theirs, `from` your own id on your lines and `peer:<link>:<their id>` on everyone else's. POST `{text}` → sent over the link (`chat_msg`) into their chat for that session → **202** the message as kept here (its echo carries the same id; `session.chat` on the row). **400**: blank text. **409**: not shared with you (or they stopped sharing it, or their MindFlock is too old). **503**: the peer is offline. **403**: relayed by another MindFlock, or a guest link. Forgotten when the link drops |
| GET | `/api/instances/{title}/messages` | The inbox → `{messages: [...oldest→newest], unread, version}`. Query parameters are described below the table. **400** for a non-numeric `limit`/`wait`, a bad `kind` or an unparseable `after` id. **404** for an unknown session |
| POST | `/api/instances/{title}/messages/read` | Body `{ids: [...]}` or `{all: true}`. Marks those messages `read`; only `pending`/`held` ones change, and a pending message marked read is never typed. → `{marked, unread}` |

**POST body.**

- `text` (required): at most 20000 chars.
- `from`: a live session's title, or `""` (the default) for the CLI or an
  external client.
- `reply_to`: the id being answered.
- `delivery` (default `auto`):
  - `auto` types it in when the recipient is next stably idle;
  - `inbox` stores it only;
  - `now` types it immediately when the recipient is `idle` or `working`.
    Any session may send `now` to any other. It is never typed
    into `clarify`, `limit` or an offline agent, never over an open
    long-poll, never while the recipient's screen shows a dialog (whatever
    its activity reads — see the screen-evidence guard under the delivery
    lane), never into a paused, over-budget or still-setting-up session,
    never within 20 s of the prompt queue relaunching the agent, never into a
    pane no agent CLI holds (a shell the agent quit to, or `vim`/`ssh` run
    there), and never while someone has typed in that session in the last
    45 s. In those cases the message stays `pending` for the lane, with a
    `detail` saying why.
- `kind`: `message` (the default) or `result`. `result` is what the MCP's
  `report_result` sends, with `data: {status, branch, head_sha, diff_stat}`.
  For a `result` from a session the server replaces `data.diff_stat` with one
  measured from the sender's worktree as the message is posted.
  A third kind, `note`, is posted only by MindFlock itself (the fast-track
  failure note, `from: ""`): this route refuses it (400 `bad kind`), so a
  client can't fake one. A note is delivered as `[MindFlock note <id>]
  <text>`, with no sender framing and no reply hint.
- `data`: any JSON object, at most 8192 bytes serialized.

**Safety rules.** A push (`auto`/`now`) that breaks one is stored `held`, with
`detail` naming the rule:

- `hop` is the `reply_to` message's hop + 1. A push deeper than
  `MINDFLOCK_MSG_MAX_HOPS` (default 6) is held as a "reply chain limit".
- More than 6 pushes from one sender to one recipient within 10 minutes, or
  more than 30 from one sender overall, are held as a "rate limit". Sender
  `""` is exempt, and so is a sender's **first** `kind: "result"` to a
  recipient in the window (the report the parent is waiting on). Later
  results count like any other push.

**Message object.**

```jsonc
{"id": "m1759600000123_42", "kind": "message", // message | result | note (note: from "")
 "from": "orch", "to": "orch-w1",
 "text": "…", "data": null, "ts": 1759600000.12, "reply_to": null, "hop": 0,
 "delivery": "auto",            // the mode actually applied (a downgrade reads "inbox")
 "state": "pending",            // pending | delivered | read | held
 "delivered_ts": null, "read_ts": null, "detail": ""}
```

Ids are `m<epoch_ms>_<seq>`, where `seq` is a file-wide counter, so ids sort
globally.

**GET query parameters.**

| Parameter | Default | Meaning |
|---|---|---|
| `unread` | 1 | only `pending` and `held` messages |
| `include_consumed` | 0 | `1` also returns `delivered` and `read` messages |
| `after` | — | a message id; only strictly newer messages |
| `from` | — | only messages from this sender; `""` selects the CLI and external clients |
| `kind` | — | `message` or `result` (`note` is not a valid filter: 400) |
| `limit` | 50 | clamped to 1–200 |
| `mark_read` | 0 | `1` atomically marks the returned messages read |
| `wait` | 0 | seconds, clamped to 0–30: long-poll until a match arrives |

- **Which messages come back.** An unread-only query returns the **oldest**
  `limit` matches, a FIFO inbox. With `include_consumed=1` it returns the
  **newest** `limit`. Either way they are ordered oldest to newest.
- **`version`** comes from the same counter as the ids. It changes on every
  mutation of that box and only grows, including across a dropped box, so
  compare it with `!=`.
- **Long-poll.** `wait` polls the box's version on the event loop, never on a
  parked thread. It returns early when the session is removed or the client
  disconnects. While it runs, and for 5 s after it ends, the delivery lane
  doesn't type into that recipient, because the poll is about to hand the
  message over itself.

The **delivery lane** is a pass in the 5-second prompt-queue drain loop. It
types at most one message per recipient per pass, and only under all of these
conditions:

- the agent is started, not paused, not over budget, and its setup isn't
  running or failed;
- no long-poll is open on its inbox;
- the agent wasn't just rebooted by the queue (20 s grace);
- its live activity is `idle`, settled for 4 s with hook evidence or 12 s
  otherwise;
- the 8 s send cooldown has passed, counting the queue's sends too;
- the user's prompt queue doesn't want this turn, and no fast-track chain is
  mid-flight;
- its tmux session is alive; the lane **never** boots an agent — except a
  **sleeping** one ([session-engine.md](session-engine.md#sleeping-agents)),
  which it wakes (a message is exactly what should wake it) and then types
  into once the gates above pass on the relaunched CLI; `delivery: "now"` to
  a sleeper wakes it the same way and answers `pending` (*the recipient was
  asleep — it is waking up*);
- an agent CLI holds the pane: its executable (any provider's binary, or the
  session's own program, also as `node …/claude`) is in the pane's process
  tree, so a shell the agent quit to, or `vim`/`ssh`/`psql` started there,
  never receives the line;
- no usage-limit banner is showing;
- nobody has typed in that session in the last 45 s (the web terminal, or a
  raw `tmux attach` / SSH client);
- the **screen shows no dialog** — checked last, on a fresh capture.

**The screen-evidence guard.** Every automated typer — this lane, `delivery:
"now"`, the prompt-queue drain (and its usage-limit resume), the limit
watcher's `continue`, `/send` with `dialog_safe`, the Code Map's button
messages and the playbook render (its **409** "Answer its prompt first") — captures the pane right before it types
and **holds** when the session's provider sees a live dialog at the bottom of
the screen (`BaseProvider.dialog_on_screen`: a parse, or the provider's
waiting-prompt / trust phrases in the bottom 15 lines), whatever the activity
reads. Screen evidence beats the activity reading: in a live run the
orchestrator read `idle` (its main turn's Stop hook) with a background
sub-agent's `answer_prompt` permission on screen, this lane typed a worker's
result into it, and the line's Enter approved the dialog. A held message stays
`pending` (nothing is claimed), a held queue item stays queued; a capture that
fails is no evidence either way (the send itself then decides).

Typed messages don't count as human input and never touch the user's queue.
Every typer into an agent pane (the queue, the lane, `now`, `/answer`, `/send`,
the usage-limit resume) holds one lock per tmux session across its text, pause
and Enter, so two of them can never merge into one submitted turn.
A body over 1500 characters (after it is flattened to one line) is typed as a
one-line notice with a 300-character preview. The message stays `held` so the
full text can still be fetched.

### Worker order and fences

An orchestrator's say over its workers ([mcp.md](mcp.md#fences-and-order-workers-that-dont-collide)):
what each may change, and in what order they run. MindFlock enforces both.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/instances/{title}/fence` | `{only: [glob], keep_out: [glob], reason, by, clear}` → `{ok, fence, applied, held, told?, shared_folder?, problems?, note?}`. A **per-session** fence (the zone store's `worktrees[<folder>].sessions[<tmux name>]`, owner `orch:<by>`): `only` = the only paths this session may change, `keep_out` = paths it may not; enforced by the guard hook for this session alone. In its own worktree its companions stay writable; in a shared folder only its paths. Replaces its fence; `clear: true` removes it. A held worker gets it in front of its task; a running one is told (`told`). `applied: false` with a `note` = its folder isn't there yet (it lands before its task starts). **404** unknown session, **400** a bad glob, a path in both lists, or neither list, **409** a team run's member (its group fences it) |
| GET | `/api/instances/{title}/order` | → `{order}`: `null`, or `{mode: "parallel"\|"serial", max_parallel, cap, steps: [{n, workers: [{title, state: held\|running\|done\|stopped\|planned, word, detail, after, why: {title: "asked"\|"step"\|"one at a time"\|"overlap: <path>"}, fence, released_at, ended_at, planned}]}]}` — a worker's step is one more than its latest predecessor's |
| POST | `/api/instances/{title}/order` | `{mode, max_parallel (0–16, 0 = no limit), steps: [[title]], after: {worker: [title]}, start_now: [title]}`, any subset → `{ok, order}`. `steps` replaces the declared plan (titles may name workers not spawned yet); `after` re-orders a **held** worker; `start_now` releases held workers at once. **400** with `problems` (nothing applied) for a cycle, a title in two steps, an unknown or already-started worker, a bad mode or cap; **404** unknown session |

`POST /api/instances` takes `after: [title]` (hold the task until those are
done; needs `parent`), `fence: {only, keep_out, reason}` and `overlap:
"wait"|"parallel"`. An ordered create answers `prompt_delivery: "held"` and
`order: {held, after, why, fence, agent_deferred?}`: the session is created,
its task waits in its prompt queue (switched off and marked `held`, so a
queued message never switches it on) until its turn. A worker's (`parent`)
**agent waits too** (`agent_deferred: true`): its worktree, branch and fence
are made, the session reads `running` once they are, but no agent CLI runs —
no tmux, no memory — and its `activity` reads `offline` (it is not a crash:
nothing revives or holds it, and it is not counted as a warming agent). On
its turn MindFlock starts the agent through the launch gate as an automatic
start (kind `worker turn`: while memory is short it waits in the gate's
queue and the row carries `waiting_for_memory`), then switches the queue on
so the task is typed in once the agent is idle. A person's Start (`POST
/revive`) runs it early, as a fresh conversation; its task still waits for
its turn. `run_member: true` (set by team runs on their
own members) opts out. Each row carries `order: {state, word, detail, after,
fence}` for an ordered worker, else `null`; `code-map/live` adds the session's
own fence to `zones` (scope `session`, `locked`, `by`) and lists its workers'
fences as `fences: [{session, only, keep_out, reason, by}]`.

### Family thread

The mail an orchestrator and its workers exchanged, for a person to read — the
web UI's Team run tab (a team run's lead only). Strictly read-only: it never marks a message read and
never claims a pending delivery, so looking at it can't cancel a typing or eat
the report an orchestrator is waiting on.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/thread?limit=50&before=<item id>` | → `{title, parent, members, finished, items, more, order}`. `order`: the order its workers run in (the shape of `GET …/order` below), or `null`. `finished`: its children that were closed or deleted, oldest first — `{title, branch, created_at, ended_at, how ("closed" = reopenable from Recently closed, or "deleted"), stage, pr_url, diff_stat, last_report, seed}`, recorded from each child's last row as it left and kept with this session (a reused title doesn't inherit them); their spawn records and messages are in `items` too. Messages count only when sent since both their sender and their recipient were created (a reused title doesn't inherit its deleted namesake's mail — the rule the row's `last_report` applies). A `before` id that is no longer stored (inboxes drop their oldest messages over their caps) pages back from the time its id carries (`m<ms>_<n>`, `spawn:<title>:<ms>`). **404** unknown session, **400** a non-integer/non-positive `limit` or a `before` id that is neither stored nor time-stamped |

- `parent`: the session's live parent, or `""`.
- `members`: the session itself (`role: "self"`), its live parent
  (`"parent"`) and its live children (`"child"`), each `{title, role, status,
  activity, activity_since, branch, diff_stat, created_at, last_report,
  base_sha}`. Status, activity, branch and diff stat come from the listing's
  tick snapshot (at most a tick old; a member it doesn't have yet gets a cheap
  row and the memoized activity probe). `last_report` is the row field above;
  `base_sha` is the commit the member's worktree was cut from (`null` when not
  recorded).
- `items`, oldest first (newest last): `{type, id, ts, from, to, text, status,
  state, base_sha}`.
  - `spawn`: one per parent→child edge in the family (the session's own
    spawn when it has a parent, and one per child). `ts` is the child's
    `created_at`, `text` the first 300 characters of its seed prompt when
    known (remembered at create time, else the session's own prompt, else a
    provisioned workspace's prompt file; `""` otherwise), `base_sha` the
    child's fork commit. Its `id` is `spawn:<child>:<created_at ms>`.
  - `message` / `result`: every mailbox message whose sender **and**
    recipient are both members, in both directions, consumed or not (mail from
    the CLI or an unrelated session is left out). `text` is the stored body
    (capped at 4000 chars), `status` a result's `done`/`blocked`/`failed`,
    `state` its delivery state (`pending`/`delivered`/`read`/`held`).
- `limit` (default 50, max 200) keeps the newest items; `before` pages back
  from an item's `id`, and `more` says older items exist beyond the page.

### Playbooks

Named orchestration prompts the UI pastes into an agent's input box — **Split
across workers**, **Ask a session**, **Check on workers**, **Wrap up
workers**. The registry is `backend/mcp/playbooks.py`; every template is one
paragraph of at most 600 characters (Claude Code collapses a longer paste into
"[Pasted text]") that names only real MindFlock tools, spelled
`mcp__mindflock__<tool>` for Claude and by the bare name for other CLIs. The UI
pastes the rendered text with `POST /send {"text", "submit": false}`; nothing
runs until the user presses Enter, and every step the agent then takes goes
through its own MCP tools. See [mcp.md](mcp.md#from-the-ui).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/playbooks?title=<t>` | → `{"playbooks": [{id, label, desc, letter, args: [{name, label, kind: "text"\|"session", required}], when: "any"\|"has_children", available, disabled_reason}]}` in menu order. With `title`, the menu for that session: a `when: "has_children"` playbook is **omitted** while the session has no live children, and every item is `available: false` with a `disabled_reason` when the session's CLI doesn't get the MindFlock tools (`This CLI doesn't get the MindFlock tools` — attach off or a provider with no auto-attach), when this launch didn't (`mcp_attached: false` → `Restart this agent to give it the MindFlock tools`), or while it is in `clarify`/`limit` (`Answer its prompt first — pasting now would answer the dialog`; pasted text would land in the dialog). **404** unknown title. Without `title`: the whole registry, all available (the New dialog's list) |
| POST | `/api/playbooks/{id}/render` | Body `{title, args: {}}` → `{text}`: the prompt for `title`'s agent. A text argument left empty ends the text on its lead-in (`The task: `, `The question: `) so the user types straight on. `ask`'s `session` must name another live session; `wrapup`'s optional `only` must name one of `title`'s live children; `wrapup` lists the children that have reported and merges into `title`'s branch. **400** unknown id, a missing `title`, or bad args (an undeclared or non-string argument, a missing required one, one over its length cap, a session argument naming no such session, a filled-in text argument that would push the paste past 600 characters — the error names the room left); **404** unknown title; **409** `{error, disabled_reason}` when the paste can't go in now — the menu's reasons, with the activity probed live: the agent is on a prompt or the usage-limit menu, this launch has no MindFlock tools (`mcp_attached: false`), or its CLI gets none. Session arguments are matched exactly (no length cap of their own beyond 256, runs of spaces kept); the text quotes at most 120 characters of a title |

v1 registry:

| id | Label | Letter | Args | Shown | Tells the agent |
|---|---|---|---|---|---|
| `split` | Split across workers… | S | `task` (text) | any | `whoami`; commit shared groundwork; disjoint pieces; one `spawn_session` each; `wait_for_session`; answer only read-only prompts; per report `get_diff`, merge, run the tests; ask before `kill_session` with mode delete |
| `ask` | Ask a session… | A | `session` (required), `question` (text) | any | `send_message` to it, then `wait_for_message` from it, then use the answer (give up after 10 minutes and say so) |
| `workers` | Check on workers | C | — | has children | `list_sessions` filter children; one line per worker; answer only clearly safe read-only prompts, flag the rest; touch nothing |
| `wrapup` | Wrap up workers | W | `only` (session) | has children | per reported worker (or just `only`): `get_diff`, merge into the branch, full test suite; stop on a conflict or failure; ask before deleting |

### Team runs

A **team run** is "work on these things together":
one session per ticket or task line, at most `concurrency` at a time with the
rest queued, each carried as far as its Fast-track target, with only what
needs you surfaced. The server keeps one record per run
(`~/.mindflock/runs/<id>.json`) and drives it with a 5 s loop. See
[team-runs.md](team-runs.md) for the model; the exact JSON is below.

`GET /api/outbox` still answers all four groups, though the web UI no longer
has an Outbox: the route feeds the bell's waiting list. The bell renders
`waiting` in its **Needs you** list (merged with the per-session
attention rows, so there is one badge), and a finished team run's header ⋯ menu
copies its entry from `summaries` (**Copy summary**; a team run finished more
than a week ago, or a split's lead Thread, reads `summary.text_md` from
`GET /api/runs/{id}` instead). Nothing else in the UI reads it; `shipping`, `shipped` and `queued` are there for other clients (a
team run's queued lines reach the UI through `GET /api/runs`).

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/runs/preview` | Parse only, no side effects. `{text, repo_path?, program?}` → `{items, name_suggestion, lane_default, warnings}`. One thing per line; a line of only ticket-shaped tokens (`PAY-412`, `sc-9`, a URL, `org/repo#12`) is that many tickets. A ticket item: `{kind: "ticket", source, id, ref, title, repo, title_hint, has_session, error}` — an unresolvable one has `error: "not found in any source"` and is never turned into a task. A task item: `{kind: "task", text, repo, title_hint}`. A ticket that already has a session warns that it will be added, not restarted |
| POST | `/api/runs` | Create and start → **201** `{run: RunDTO, warnings}`. Body `{name?, items: [{kind: "ticket", source, id} \| {kind: "ticket", ref} \| {kind: "task", text}], policy: {lane?, ask_first?, grouping?, release?}, concurrency? (1–8, 3), program?, repo_path (required for task lines), budget_usd?, split?, split_optional?, max_pieces?}`. `split_optional` (with `split`; New's "Auto-split into up to N"): the lead may answer `POST /plan` with `pieces: []` to decline — the run is removed, the lead becomes an ordinary session armed with the team run's fast-track, and `run.changed` fires with `state: "dissolved"` (`data: {run, lead, by, why}`); its lead is titled `<slug>`, not `<slug>-lead`. `max_pieces` (2+, with `split`) caps the plan, clamped to `MINDFLOCK_MAX_CHILDREN`. Both are ignored without `split: true`. `lane` defaults to the fast-track rung. A live session for an item is **adopted** (a warning), not a 409; an item another team run owns is left out (a warning), and so is a ticket already in flight in the ingestion ledger for someone else (the pipeline is starting it). Queued tickets are **reserved** in the ledger (`in_flight`, `reserved_by: "run:<id>"`) so the pipeline never also spawns them; a reservation is handed back — only that entry — on every path that drops a queued ticket. Task-line titles never take a title whose branch already exists. **400**: `nothing to do`, `unknown lane`, `one PR for all commits each line …` (`grouping: "together"` with lane `leave`; `ask_first` there becomes `release: "ask"`), `repo_path is required for task lines`, `unknown agent …`; for `grouping: "together"` (one-for-all) `one-for-all needs a single repository` (no `repo_path`, or a ticket of another repository) and `one-for-all takes at most N lines` (`MINDFLOCK_MAX_CHILDREN`); for `split: true` `split needs exactly one line`, `this CLI doesn't get the MindFlock tools (…)`, `max_pieces must be a number`, `max_pieces must be at least 2`, and `lead is only for a split`. `lead: "<title>"` (split only) makes a live session the lead — any session in a git folder, also one that works directly in its folder or sits on its base/trunk branch (it plans; the approval decides where the pieces run, see `/plan/approve`; `lead.in_place` / `lead.trunk` say which) — 404 unknown, 409 workspace not ready / already in a team run. A one-for-all team run (and a split) creates its **lead** first (`<slug>-lead`, or `<slug>` for an optional split; a worktree of `repo_path`); when that create fails nothing is stored and the create's own status and sentence come back |
| GET | `/api/runs` | `{runs: [RunSummary]}`, newest first; `?active=1` unfinished only. RunSummary = `{id, name, state, paused, pause_reason, policy, counts: {queued, active, needs_you, shipped, failed, total}, cost_usd, created_at}` |
| GET | `/api/runs/{id}` | `{run: RunDTO}` — the run file minus bookkeeping, plus `counts`, `cost_usd`, `rev`, `waiting_for_usage`, `waiting_for_memory` (the planner is holding queued tasks for the memory guard) and per-task `row_present`. With `?wait=<s ≤ 60>&until=change\|needs_you\|done&rev=<n>` it long-polls and adds `reason` (that, or `timeout`). 404 unknown |
| POST | `/api/runs/{id}/pause` | `{reason?: "user"}` → `{run: RunSummary}`. Nothing new starts, merges or ships (every member's fast-track is held, a commit message you edited is kept for the resume; a releasing lead is disarmed and the team run goes back to `release_ready`); a start or re-arm already under way lands held. Agents keep working. 409 when finished |
| POST | `/api/runs/{id}/resume` | `{budget_usd?}` → `{run: RunSummary}`: re-arms what the pause held (never a member already merging back), with each member's own fast-track / ask-first; `budget_usd` raises the budget in the same call (the bell's Raise) |
| POST | `/api/runs/{id}/cancel` | → `{run: RunSummary, kept_sessions: [title]}`. Stops starting and shipping: queued tasks are cancelled (their tickets go back to ingestion), running ones disarmed; every session and branch stays |
| POST | `/api/runs/{id}/tasks` | `{items: [...as at create]}` → `{run: RunDTO}` (adds lines; reopens a finished team run). For a one-for-all team run the lines fork off the lead (one repository, the child cap); **409** while its plan is pending or its release is running; a `checking` / `release_ready` team run goes back to `running` (check and release card redone) |
| POST | `/api/runs/{id}/tasks/{task}/retry` | `{fresh?: false}` → `{task}`. A failed task, or one that needs you: re-armed (or re-created); `fresh: true` starts `<title>-2` on a new branch and keeps the old one — disarmed, so it ships nothing more. **409** in any other state, and (non-fresh) when its title now belongs to an unrelated session (its incarnation differs — never armed). A vanished one-for-all member whose branch has commits goes back to the merge queue instead of being re-created |
| POST | `/api/runs/{id}/tasks/{task}/start-now` | → `{task}`: a queued task starts on the next pass, past the concurrency cap once. 409 unless queued, or while paused |
| POST | `/api/runs/{id}/tasks/{task}/skip` | → `{task}`: a queued task is removed; a running one is **detached** (its session keeps running, its fast-track unchanged, it leaves the team run) |
| POST | `/api/runs/{id}/adopt` | `{title}` → `{task}`: add a live session (not restarted; the team run's fast-track is armed on it). 404 unknown session; **409** `branch already in team run <name>` when a team run owns its `(repo, branch)` — a copy session is the same work |
| POST | `/api/runs/{id}/plan` | A split's plan: `{pieces: [{title, prompt, paths: [glob]}], why?, from?}` → `{plan, problems: []}`. Validated against the lead worktree's `git ls-files` and red zones: **422** `{error, plan: null, problems: [{piece, error}]}` for fewer than 2 / more than the run's `max_pieces` (else `MINDFLOCK_MAX_CHILDREN`) pieces, a piece without title/prompt/paths, a bad glob, a repeated title, two pieces sharing a file (`overlaps <other> on <file>` — over existing files, and over a new literal path one piece names and the other's globs cover), or a piece whose every file sits in a red zone. **409** when not a split, past `plan_ready`, or `from` names a session other than the lead (the lead's MCP sends `from`; the UI does not). Stores `plan.state: "proposed"`, run state `plan_ready`. On an optional split (`split_optional`), `pieces: []` declines instead → `{plan: null, problems: [], dissolved: true, lane}` (`lane` armed on the lead, `""` when none) and the run is gone. A decline is taken in `planning` and in `plan_ready` (a lead may withdraw a plan it proposed) and is checked against `from` like any plan (409 for a non-lead); on any other split it is a 422 like any plan under 2 pieces |
| POST | `/api/runs/{id}/plan/approve` | `{mode?: "worktrees" \| "same_folder"}` (default `worktrees`, recorded as `run.mode`) → `{run: RunDTO}`: every piece becomes a task (`kind: "piece"`, title `<lead base>-<piece>`) and starts at once as a worker of the lead (`parent` = lead, `spawned`). **`worktrees`**: `base_ref` = the lead's HEAD, `base_branch` = its branch, fenced to its `paths` with worktree green zones, armed at `commit`, merged back. A lead that works directly in its folder or sits on its base/trunk branch first gets a **new lead**: `<lead>-split` (numbered), a plain worktree of the same repository cut from the original's HEAD (`base_ref`), `base_branch` = the original's base, the integration brief; `run.lead` becomes it and `run.origin` = `{title, branch, head, in_place, trunk}` records the original, which is never merged into, switched or pushed. **`same_folder`**: each piece an in-place session in the lead's folder (`in_place: true`, no `base_ref`), fenced per session (`worktrees[<folder>].sessions` in the zone store, guard `sessions`), never armed; MindFlock commits each done piece's changed paths itself (plumbing, no hooks, trailer `MindFlock-Piece: <run>/<task>`), one commit per piece. **400** another mode. **409** without a proposed plan, the lead gone, uncommitted tracked changes in the lead (`code: "lead_dirty"`) or — for a new lead — in the original (`code: "origin_dirty"`, "they would not be in the split"), a `same_folder` lead on its trunk (`code: "trunk"`, `branch`: start a branch there first), or (`approve_plan` called directly) an in-place / trunk lead in `worktrees` (`code: "needs_lead"`) |
| POST | `/api/runs/{id}/lead/branch` | "Start a branch here first": `{}` → `{run: RunDTO}`. A split whose lead's folder is on its trunk (or detached): `git switch -c <branch prefix><lead>-split` (numbered when taken) in that folder — only on this call; uncommitted changes come along — and `lead.branch` is the new branch, `lead.trunk` false. **409** past `plan_ready`, the lead gone or already on its own branch, or a git operation in progress |
| POST | `/api/runs/{id}/plan/reject` | `{note?}` → `{run: RunDTO}` — "Ask for a different split": back to `planning`; the lead is messaged (with the note) to propose again |
| POST | `/api/runs/{id}/integrated` | The lead's `report_integrated`: `{task_id, head_sha, from}` → `{ok, verified}`. `from` is required and must be the lead (a person uses Retry); only a member waiting to merge (`integrating`, or needs-you on a conflict) with commits beyond its base is accepted (409 otherwise). Verified only when the member's branch head is in `head_sha` and `head_sha` is in the lead's HEAD; then it is `integrated` (`conflict_fixed`). `verified: false` leaves it in the merge queue |
| POST | `/api/runs/{id}/check` | `{}` → `{run: RunDTO}`: run the check on the merged branch again (409 unless `checking`) |
| POST | `/api/runs/{id}/release` | `{merge_when_green?: false}` → `{run: RunSummary}`. Only in `release_ready` (409 otherwise): arms the lead's fast-track — `pr` (`push` for a push team run; `merge` **only** with `merge_when_green`: "Open the PR" never merges) — through `ship_now`. It ships exactly what the card and the check showed: **409** while the team run is paused, the lead is mid-turn / on a dialog / at its limit, has uncommitted tracked changes (a same-folder split: **any** change in the lead's folder, untracked included — fast-track would commit it into the PR), a merge or rebase in progress, or is off the team run's pinned branch; when its HEAD moved since the check the team run goes back to `checking` (409 says so) and the card is rebuilt. Armed with the server-built PR title and body on the Fast-track record (`pr_title`/`pr_body`, passed to make-PR). The team run then follows the lead's fast-track to `done` (`release.pr_url`), or to a handoff (`release.state: "handoff"`, `compare_url`) when no gh/token can file the PR |
| GET | `/api/outbox?group=<run id\|own\|all>` | What needs you, shipping, shipped today and queued — for **every** session, de-duplicated on `(repo, branch)` → `{counts: {waiting, shipping, shipped, queued}, groups: {waiting, shipping, shipped, queued}, summaries}`. `waiting[]`: `{key, title, run, text, kind, reason, since, preview, actions}` with `kind` `prompt` (a dialog: `["answer","open"]`), `approve` (an ask-first fast-track parked for your go, with `step`, `lane` and `preview: {commit_message, pr_title, files, add, del}`: `["ship","diff","edit_message"]`), `stuck` / `blocked` (`["open","retry","skip"]`), `ship_halted` (`["retry","open","skip"]`), `restart` / `failed` (`["retry","retry_fresh","skip"]`), `budget` (`["raise_budget","stop"]`), `conflict` (`["retry","open","skip"]`), and a one-for-all team run's own asks, titled with its lead: `plan` (`["approve","open"]`, `preview: {pieces: [{title, paths}]}`), `release` (`["release","open"]`, `preview: {pr_title, base, branch, files, add, del, check}`), `check_failed` (`["open","retry_check"]`), `lead_gone` (the lead lost for 10 minutes: `["cancel_group"]`), `stray` (a same-folder split: changes in the lead's folder no piece owns, or a commit no piece made: `["open"]`, `preview: {paths, commits}`). An `approve` item also carries `armed_at` (its identity: an edited message belongs to that card); its `preview.commit_message` is the FULL message — a person's, or the one drafted from the diff when a Commit target parked for approval (exactly what approving it unedited commits) — never a placeholder or a subject a model wrote for an earlier commit; for a commit approval `files/add/del` count the working tree's change (`diff_stat.uncommitted`) and `preview.pr_title` only a title someone set. A `release` item's preview carries the team run's `lane` (the buttons follow it). `shipping[]`: `{key, title, run, text, step: commit\|check\|push\|make_pr\|merge\|integrate, note, lane}` (`integrate` = a one-for-all member waiting in the merge queue, or handed to the lead on a conflict). A one-for-all member never appears in `shipped[]` on its own — the team run ships once, as its lead's PR. `shipped[]`: `{key, title, run, text, pr_url, pr_state, checks: pass\|fail\|pending\|none\|null, commit_subject, lane, files, verify: {id}\|null}`. `queued[]`: `{run: {id, name, task}, ref, text, title, retry_at}`. `summaries[]`: finished team runs of the last 7 days `{run, name, state, finished_at, text_md}` |

**Events** (on `/api/events`, emitted only by the run driver): `run.changed`
`{run, state, counts}` (refetch; no notification) — or, when an auto-split's
lead declines, `{run, state: "dissolved", counts: {}, lead, by, why}` (the run
no longer exists; the web UI toasts it, skipping replayed events); `run.needs_you` `{run,
name, task, title, ref, reason, text, incarnation, key, detail}` once per (run,
task, reason, incarnation) — `key` is that announce key (per round for a
team run's own asks), which the bell dedupes on — never for a dialog. The boot
reconcile seeds only what was already standing; what it finds (a member gone
after a restart) is announced once after the boot quiet window; `run.task_shipped` `{run,
name, task, title, ref, pr_url, incarnation, detail}`; `run.finished` `{run,
name, shipped, failed, cost_usd, duration_s, grouping, outcome, detail}` once,
across restarts (`outcome`: what the team run did, e.g. "one PR opened").
Notify rules `run_needs_you` and `run_finished` are on by default,
`run_task_shipped` off. A one-for-all team run also says `run.needs_you` once per
round for its own asks — `reason` `plan` (the lead proposed pieces),
`release` (one PR is ready to open), `check_failed` and `lead_gone` — with `session` and
`title` the lead and `task` `""`; its members are not announced as shipped.

RunDTO for a one-for-all team run or a split adds `split`, `optional` (an
auto-split the lead may decline), `max_pieces` (the user's cap; `0` = the
server limit), `goal`, `mode`
(`""` until the plan is approved, then `worktrees` | `same_folder`),
`origin` (null, or the session a new lead was started from: `{title, branch,
head, in_place, trunk}`), `stray: {paths, commits}` (same folder), `lead:
{title, branch, base_branch, incarnation, adopted, in_place, trunk,
row_present}`, `plan:
{state, round, pieces, why, by, proposed_at, approved_at, base_sha, note}`,
`check: {state: pending|none|running|fixing|ok|failed|skipped, command, tests,
summary, sha, attempts, finished_at}` and `release: {state:
none|ready|releasing|done|handoff|failed, title, body, base, branch, lane,
pr_url, compare_url, head_sha, files, add, del, commits, conflict_fixes,
detail}`; its tasks add `head_sha`, `commits`, `conflict`, `conflict_fixed`,
`tests` and `merged_at`. Run states: `planning → plan_ready → running →
checking → release_ready → releasing → done`; lanes `leave`/`commit` end at
`done` right after the check.

### Flights

One route from arrival to merge (design + data model: `docs/flights.md`). A
**plan** is a row of steps; a **flight** is one run of a plan bound to one
session. Stores: `~/.mindflock/flights/plans.json` (synced across devices as
the `flight_plans` store) and `flights.json` (local); `MINDFLOCK_FLIGHTS_DIR`
overrides the folder. Routes in `backend/web/routes/flights.py`, logic in
`core/flights.py` (stores + pure planner), `core/flight_driver.py` (the 5 s
loop, executors, events) and `core/flight_describe.py`. Errors are
`{"error": "<word>", "detail": "<sentence>"}` unless stated. A Step is
`{id, kind, title, config, on_fail, halt?}`; `halt: true` (omitted when
false) makes it a **halt point**: the flight pauses (`state: "paused"`,
`reason: "halt point"`, history `halted_at`) when it reaches the step, before
doing it, and Resume carries on into it.

| Method | Path | What |
|---|---|---|
| GET | `/api/flights/kinds` | The step registry → `{kinds: [{kind, label, actor: robot\|you, summary, fields: [{name, type: text\|textarea\|int\|bool\|select, label, options?, default?, placeholder?}], default_title, risk, family, default_on_fail, parallel_safe, can_fail, needs_session}], on_fail: [halt, agent, skip, you]}`. `can_fail: false` — a Wait for me, a Wait (or a plug-in whose spec says so): its `on_fail` means nothing and the stop dialog offers no "If it fails". `needs_session: true` — the stop waits for the route's session (agent, Ship, CI checks…): with that session closed, Retry only waits; the UI offers Run again instead. An older server omits both: the UI falls back to its own list and treats a kind as needing the session |
| GET | `/api/flights/plans` | `{plans: [Plan]}`, built-ins first (`builtin:ticket`, `builtin:pr`, `builtin:schedule`, `builtin:verify`). A plan whose trigger is `schedule` also carries `runs`: `GET /api/templates`' per-template run row (`template_schedule.status_for`: `next_at`, `last_at`, `last_session`, `last_trigger`, `last_error`, `schedule_label`, `history[]`, `paused?`, `skipping_at?`, `once_done?`, `last_skip?`, `tz`) plus `last_run_at` (= `last_at`), `runs_here` and `runs_on` (the automation device's name when it is not this one). A schedule trigger with no time saved (`builtin:schedule` as it ships) says `schedule_label: "Not scheduled yet"` and `next_at: null`: it never starts by itself. Previews for the schedule editor are `GET /api/templates/cron-preview` |
| POST | `/api/flights/plans` | Plan without `id` = create (`p_xxxxxx`), with `id` = replace → `{plan}`. **400** `{error, detail, field}` (`field` like `steps[2].config.lane`; strict: an option the kind doesn't have, a number out of range, a value that isn't true/false, a choice not in its list — docs/flights.md "Flow polish"); **404** unknown id. 1–40 steps |
| POST | `/api/flights/plans/starred` | `{ids: [id, ...]}` → the route picker's routes in this order: each is starred at its place (`order` 1, 2, 3…), every other route is unstarred → `{plans: [Plan]}`, the starred ones in order. **400** `{error, detail, field}` for more than 9 or a depth cut; **404** unknown id. Every plan carries `starred` and `order`; a save (`POST /api/flights/plans`) that leaves them out keeps them, and `GET /api/flights/plans` adds `needs_you` (one sentence on when the route will need you, the picker's preview) |
| DELETE | `/api/flights/plans/{id}` | **204**; a built-in is reset to its default instead; **404** unknown |
| POST | `/api/flights/plans/{id}/reset` | A built-in back to its default → `{plan}`; **404** for a non-built-in |
| GET | `/api/flights/plans/export` | `?ids=a,b` (none: every route of your own) → a route file as a download (`Content-Disposition: attachment; filename="<name>.mindflock-route.json"`): `{mindflock_routes: 1, exported_by, routes: [...]}`. Each route is a plan without what belongs to one machine: no `id`, hook `token`, `trigger.repo`, local `session.repo_path` (a clone URL stays) or schedule `precheck`. **404** unknown id; **400** `nothing_to_export` (docs/flights.md "Sharing a route") |
| POST | `/api/flights/plans/import` | `{file: <route file>}` (also a bare list of routes, or one route) or `{url: "https://…"}` → `{plans: [Plan + notes[]], errors: [{name, error, field}]}`. Every route is saved as a NEW plan (a taken name gets " (imported)"); a schedule arrives `paused`, a `main_push` / `main_red` trigger as `manual`; `notes` says what changed. A route that fails the strict save check is skipped into `errors`. **400** `{error, detail, field}` when it is not a route file, is from a newer format, or nothing could be saved. `url`: the server reads it (https only, every address public, 2 MB, redirects re-checked); **403** `person_only` unless the caller is the person at a browser (the CLI fetches a link itself) |
| POST | `/api/flights/describe` | `{text, want: step\|plan}` → `{steps: [Step], model}` (one-shot CLI, ≤60 s; normalised by the plan validator). **409** `no_model`, **422** `could_not_describe` |
| GET | `/api/flights` | `{flights: [Flight]}`: unfinished (running, waiting_you, paused, halted) + the last 20 finished; `?all=1` every stored flight (at most 200 finished are kept) |
| GET | `/api/flights/{id}` | `{flight}`; **404** `unknown_flight` |
| POST | `/api/flights/check` | The body of a start → **200** `{ok, steps, start, skipped, in_flight, problems, warnings, start_on, environments?, absorbed?}` with **nothing created or written**: `steps` strictly normalised with the ids the server gives them, `start` the step it takes off at (`{id, title}`), `skipped` `[{id, title, reason}]`, `in_flight` the session's current flight (`{id, name, state}`), `problems` / `warnings` `[{field, detail, error?, session?}]` — every refusal the start would answer plus the driver's pre-check — and `environments` the repo's Verify environments. `ok` = no problems: the real start will be accepted It also answers `resume`: `{stop, index, title, from_flight, session, state, reason, at}` (the stop an earlier, unfinished run of this route on this session, branch or ticket had reached) or null; a start with `start_at: "resume"` starts there, or normally when it is null. A flight's dto carries `owed` / `owed_perch` / `owed_note` while a Verify stop with `ask: "end"` has checks waiting for the person (docs/flights.md "Round 21") |
| POST | `/api/flights/start` | `{plan_id?, title?, subject?, repo_path?, prompt?, start_at?, by?, steps?, absorb_fasttrack?}` → **202** `{flight, absorbed}`. `steps` (1–40 Steps, validated like a plan's — **400** `{error: "bad_step", detail, field}`, `field` like `steps[0].config.lane`) draws the flight at take-off: alone it is `plan_id: "adhoc"`, named after the subject's headline or "Flight on <title>", steps `s1..sN`; with `plan_id` it is the plan's steps followed by these. Without a `plan_id` it needs `title` or `repo_path` (**400** `needs_title`). `absorb_fasttrack` (default true with `title`): the session's own fast-track run (`running` or `halted`, not a flight's) becomes the flight's leading ship steps — the rungs its stage has not reached yet, up to the run's lane — and is disarmed; `absorbed` lists their lanes (`[]` otherwise). A `done` run is left alone; a `halted` one's reason goes into the flight's history. `title` attaches to that live session (cursor at `start_at`, else past its leading Agent steps with **no prompt** — an Agent step with a prompt is sent). **Before anything is created** the driver's pre-check runs (a bad `start_at` or ad-hoc list, a Verify `where` the repo has no environment for, a branch another live session holds, a Ship step on a session sharing its folder or a copy window): its first problem is **409** when it names a session, else **400**, `{error, detail, field, session?, problems: [{field, detail, error?, session?}]}`. Without `title` the session is created through `session_create.create_result` from the plan's `session` (`repo_path`/`prompt` override; `model` is `profile_model`); a plan whose first step is an agent step seeds that step's prompt (placeholders filled) as the session's first prompt. A saved route's session is **named for the route** (the create's `name_from`: "Nightly chores" → `nightly-chores`, numbered to stay unique), never just "worker"; an ad-hoc one by its task. **404** `unknown_plan` / `unknown_session`, **409** `in_flight` (a running, waiting or paused flight on that session; a halted one is cancelled and replaced), **400** `no_repo` / `unknown_step`, the create's own status + error when it refuses. A `subject` of kind `ticket` / `pr` / `issue` (`{kind, source, id}` — a ticket's source id and ticket id, or a PR's / issue's `owner/name` and number) starts through that Incoming work start's own body (`ticket_start.launch` / `pr_review.launch` / `issue_start.launch`) with `plan` = `plan_id` → **202** `{flight, title}` (the flight armed on the session title before the session exists); **400** `bad_subject` without a source or id (or a PR/issue id that is not a number), and that start's own refusals as they are (404 / 409 / 502, `{error, title?}`) |
| POST | `/api/flights/{id}/steps` | `{step, at?}` → `{flight}`: a step added to a flight in the air — appended, or inserted at index `at` after the current step; it takes the next free `sN` (history `added`). **409** `in_progress` for `at` at/before the current step, `finished` unless the flight is running, waiting on you or paused, `too_many_steps` at 40; **400** `bad_at`, `bad_step` (`field` like `step.kind`); **404** `unknown_flight` |
| PATCH | `/api/flights/{id}/steps/{sid}` | `{title?, config?, on_fail?, when?, halt?}` → `{flight}`: a pending step after the current one — **or the current step** when it failed (the flight halted on it, or its failure was handed to you) or the flight is paused before it with nothing of it run (it is reset, so the next Retry or Carry on runs it as edited) — validated strictly like a plan step (on a grounded flight too; only an option still to be filled in may wait for take-off) (`config` replaces the step's config; kind and id stay; history `edited`). `{halt}` alone (a bool) also marks or clears a halt point on the **current** step, on any flight not yet over (a halted one too); clearing it on a flight paused there un-marks it without resuming. **409** `in_progress` (a step that has flown, or `title`/`config`/`on_fail`/`when` on a current step that neither failed nor waits paused before it) / `finished`, **400** `bad_step` (`field: "step.halt"` for a non-bool), **404** `unknown_flight` / `unknown_step` |
| DELETE | `/api/flights/{id}/steps/{sid}` | → `{flight}`: a pending step after the current one taken out (history `removed`). **409** `in_progress` / `finished`, **404** `unknown_flight` / `unknown_step` |
| POST | `/api/flights/{id}/steps/{sid}/move` | `{at}` → `{flight}`: a pending step after the current one moved to index `at` of the final list (pop then insert; past the end = the last place); its `step_states` record goes with it (history `moved`, "<title>, <from> → <to>"); the same place is a 200 with nothing changed. **409** `in_progress` (the step, or `at`, at/before the current step) / `finished`, **400** `bad_step` with `field: "at"` when `at` is missing or not an integer, **404** `unknown_flight` / `unknown_step` |
| POST | `/api/flights/{id}/steps/{sid}/done` | `{note?}` → `{flight}`. Only the current step while it waits on you: a *you* step is ticked off; a Verify step waiting for a confirm (`ask: "confirm"`) is **Confirm verified**; a Verify step parked because its check couldn't finish or memory kept it from starting (`ask` `blocked` / `memory`) runs again; a failure handed to you is answered. It never passes a Verify step's open steps: **409** `answer_behaviors` ("<stop> isn't verified yet — Retry to verify again, or Skip"); else **409** `not_waiting` |
| POST | `/api/flights/{id}/steps/{sid}/skip` | `{"by"?: "agent:<title>"}` → `{flight}`. The current step moves the flight on; a later step is marked to be passed over. The note names who skipped it ("skipped by you", or `skipped by the agent "<title>"`) and, for a review stop, what it had run ("… after round 1: 1 finding, answered · round 2 not finished"). **409** `behind` for one already passed, **409** `already_done` for one that is done (a finished member of the current parallel group) |
| POST | `/api/flights/{id}/steps/{sid}/retry` | → `{flight}`: the current failed step (or the step of a halted flight, or a Verify step parked with `ask` `blocked` / `memory`) runs again; **409** `not_failed` |
| POST | `/api/flights/{id}/again` | `{at?, title?}` → **202** `{flight, from, session, how}`: a new flight with an ended route's stops, at the stop it had reached (`at`: a stop id, or `"resume"`; a route that finished starts at its first stop). `how` says which session took it: `same`, `chosen` (`title`), `branch` (the live session holding its branch), `reopened` (its Recently-closed session), `restored` (the reopen brought the old route back: `flight` is the old one). **404** `not_found` / `unknown_session`, **400** `unknown_step` (`field: "at"`), **409** `not_flown`, `in_flight`, `session_gone`, and a start's pre-check refusals |
| POST | `/api/flights/{id}/jump` | `{step}` → `{flight}`: forward skips the steps between, backward resets the target and everything after it; **400** without `step`, **404** unknown step |
| POST | `/api/flights/{id}/pause` · `/resume` · `/cancel` | → `{flight}`. Pause sets `state: "paused"` on a running or waiting flight (a halted one stays halted; the UI calls it **Pause**); resume (**Carry on**) carries on — past a halt point the flight stopped at, too — (`running`, or `waiting_you` when the step is parked; on a halted flight the failed step runs again); cancel ends it (the session stays). **409** `finished` on a done/cancelled flight |
| DELETE | `/api/flights/{id}` | **204**; **409** `in_flight` while running, waiting on you or paused (cancel first) |
| POST | `/api/pr-review` | `{session?, pr_url?, plan?, by?}` → **200** `{mode: "started" \| "inserted" \| "created", session, flight, stops: [{id, kind, title}]}`: **Run the PR review** — the team's saved review route flown by an open PR's own session (`core.pr_review.run_pr_review`, docs/flights.md "Run the PR review on an open PR"). `plan` is a saved route's id or name; absent = the `flights.pr_review_plan` setting. `session` names the session; with only `pr_url` (`https://github.com/<owner>/<repo>/pull/<n>`) the server finds the session working on that PR (its row shows the PR, Incoming work's own `pr-<repo>-<n>`, or one on the PR's head branch in that repo). No route on the session → `started` (at the plan's first stop, past a leading Agent stop with no prompt; `stops` = the stops ahead); a route in the air → `inserted` (`flights.op_merge_plan`: after the current stop, before a `reviews` / `ship` / Land stop ahead, fresh ids, a stop the route already ran or has ahead with the same kind and config left out; `stops` = the ones added, `[]` when none were new); no session on the PR → `created` (made as `POST /api/github/prs/review` makes one, the plan armed; `stops` = the route's). `by` is `user` or `agent:<title>`. **400** `no_plan` / `needs_target` / `bad_pr_url` / `bad_plan`; **404** `unknown_session` / `unknown_plan`; **409** `paused` / `held` (the session) / `too_many_steps` / `finished`; the create path's own refusals pass through (`{error, title?}`: 404 no such open PR, 409 a session for it is starting, 502) |

The session row (`GET /api/instances`) carries `flight`: `{id, plan_name,
cursor, total, state, reason, step: {id, kind, title, state, actor, note,
failed_reason?}, join, branch}` for the session's unfinished flight, else `null`. `step.note` is the stop's own words for why it waits ("2 steps
for you to check, then confirm"); `failed_reason` is set when its failure was
handed to you. `join` is `{waiting,
total}` while the current step (an `agent` step with `join`, or a `join` step)
waits on workers, else `null`. `branch` is `{parent, step}` when the session's
live parent is in a flight — the parent step the worker was spawned during —
else `null`; a worker with no flight of its own then gets a branch-only
`flight` (`id: ""`, `state: ""`, `step: null`, `total: 0`, `plan_name` its
parent's), which no live-flight check matches. A flight waiting on you is also a
`waiting` row of `GET /api/outbox` with `kind: "flight_you"`, `actions: ["done",
"skip", "open"]` and `flight: {id, plan_name, step, step_title, kind, items}`.
(The web UI also lists a flight paused at a halt point in its Needs-you rows,
"Paused at <stop> — Carry on", built from the row's `flight`; the outbox has
no such kind.)
The row's `flight` also carries `by` (who started it: `user`, `schedule`,
`main_push`, `main_red`, `hook`, `intake`, `agent:<x>`) and `failure`: for a
run that started by itself and didn't succeed, the reason
`{code, text, fix, retry, step, at, device, source}` (see **Unattended runs**
below), else `null`.

**Moving a route on by its session.** `POST /api/instances/{title}/route/{verb}`
`{step, note?}` → `{ok, flight}` (the row's `flight` dto after it): `verb` is
`retry` / `skip` (a halted route, or a failure handed to you), `done` (a stop
waiting on you), `resume` / `skip_paused` (a paused route; `skip_paused` skips
the stop and carries on unless the next one is a halt point). The server
resolves the session's own route and its current stop (`core/session_route.py`):
no flight or stop id is an address here, so the route forwards to another of
your devices like every per-session route — `<device>::<title>` goes to that
device (`RemoteProxyMiddleware`, one hop, its rows re-read before the
answer). `step` is the stop the caller saw, and is required: without it,
**400** `{error: "needs_step"}` and nothing happens. When it is not the stop
the verb would act on, **409** `{error: "moved_on", detail: "That stop has moved on —
showing where the route is now", step}` and nothing happens. **404**
`no_route` (`detail` "<title> isn't on a route now"), **409** `not_now`
(nothing for that verb now), **400** `bad_verb`; the route's own refusals as
the flights routes answer them. A peer's shared session (`<peer>::<title>`
on a peer link) answers 409 like every call on it. Not forwarded, on purpose:
editing stops, starting a route, jumping, Run again, the agent fix and
attaching — they change what the route is, and belong to the device it runs
on. From another device that isn't answering the proxy answers **502**; one
running an older MindFlock answers FastAPI's bare **404** (no `error`), which
the app says as "<device> needs updating before it can be moved on from here".

Every flights refusal carries `field` beside `error` and `detail`.
Events: `flight.changed`, `flight.needs_you`, `flight.finished` and
`flight.notified` (a Notify step's text went out: data as `flight.changed`
plus `text`, `title`, `phone`, `why`; the bell lists it) (see
`docs/extensions.md`); notify rules `flight_needs_you` and `flight_finished`.

### Job usage

What each run of a job costs (`core/job_usage.py`, routes in
`routes/job_usage.py`; store `<config dir>/job_usage.json`,
`MINDFLOCK_JOB_USAGE_FILE` overrides it). A *job* is a template
(`template:<name>`, lower case: its schedule and its Run now) or a saved route
(`route:<plan id>`: its schedule, its triggers and its Run now). Every start
that `core/template_schedule.py` makes opens a run: the job, its session (a
route's flight and the flight's session) and a cache-only reading of the
Claude usage meter (never a fetch). The schedule loop's tick closes a run when
the route's flight ends (`done` / `cancelled` / `halted`), its sessions are
gone, or every session is idle after it worked (seen working, or a
`session.turn_ended` since the start) for 90 s; a run still open after 24 h
closes as `timed_out`. Open runs are in the store, so a restart loses none.
On close the meter is read once through the shared cached reading
(`claude_usage_api.live_usage`).

A run records the **account** it ran on: `account` (the pool id, `default` =
the agent's own login, `""` when no session of it was ever seen),
`account_label`, and `accounts` (every one seen). Its meter is that
account's: the own login's as above, another account's own kept reading
(`claude_usage_api.account_reading`, a file read, never a fetch). The
account is known at the tracker's first look at a session; if the start
reading came from another account's meter, "before" is read again then.
The share below is taken against the Claude sessions on the same account. A
run that ran on more than one account (a switch at a limit) has `switched:
true` and `null` percents.

A run's share of each window (`session` = the 5-hour window, `weekly`): the
meter's move over the run, × the job's share of every Claude session's work
over the same time (its sessions' estimated cost ÷ the fleet's, by tokens when
there is no cost) when that total is known; else the raw move, with `shared:
true` when other sessions were working meanwhile. A window that reset during
the run gives the value after the reset (`session_reset` / `weekly_reset`). A
job on another agent gets duration and tokens; its percents are `null`. The
last 50 runs per job are kept.

A run: `{id, trigger, started_at, ended_at, duration_s, sessions, flight,
tokens: {in, out, cache_read, cache_write, total, cost}, cost, agent, how:
finished|closed|flight_<state>|timed_out, metered, session_pct, weekly_pct,
session_raw_pct, weekly_raw_pct, share, fleet, shared, others_busy,
meter_before, meter_after, session_reset?, weekly_reset?, account,
account_label, accounts, switched?}`.

| Method | Path | What |
|---|---|---|
| GET | `/api/job-usage` | `{jobs, open}`: every scheduled template and saved route, then every other job with a measured run. A job: `{id, kind, key, name, scheduled, schedule_text, runs, avg_duration_s, median_duration_s, avg_tokens, avg_cost, avg_session_pct, avg_weekly_pct, metered_runs, shared_runs, runs_per_week, week_share_pct, last, recent, running}` — `runs_per_week` from the schedule (`{at, days}` 7 or 5, a cron's slots over four weeks ÷ 4, 0 paused, `null` a one-off), `week_share_pct` = `runs_per_week × avg_weekly_pct`, `recent` the last 10 runs |
| GET | `/api/job-usage/{id}` | `{id, kind, key, name, runs, open, summary}`: one job's every kept run and its open ones. **404** for an id that names nothing |

Guests get 403.

### Unattended runs

A run that started by itself (a schedule, a watched branch, a hook, the
ticket pipeline) and didn't succeed — or a due time that passed with no run —
is one item (`core/unattended.py`, store `<config dir>/unattended.json`,
`MINDFLOCK_UNATTENDED_FILE` overrides it; docs/flights.md "Unattended runs").
An item: `{key, kind, name, by, session, device, flight, plan_id, template,
reason, at, state: open|cleared, notified_at, cleared_at?, cleared_why?,
origin, push, action, quiet?, runs?}`; `reason` is `{code, text, fix, retry, step, at,
device, source}`; `action` what Run it now does (`{kind: "run_template",
template}`, `{kind: "run_plan", plan_id}`, `{kind: "retry"}`, `{kind: "open",
session}`, `{kind: "schedule"}` = open Schedule, `{kind: "none"}`).
`origin` names the device the run belongs to (this device's own name for its
own items; `?mine=1` lists those); another device's item is keyed
`<device>::<key>` here. Every time (`at`, `seen_at`, `notified_at`,
`cleared_at`, `ended_at`, `reason.at`) is a finite number; `ended_at` is when
the condition behind a closed item was seen to be over. `quiet: true` (with `runs: [{kind, key,
name, due}]`) is the one item for schedules missed while this device was off
or asleep (`missed:away:<start>`): listed, never pushed, toasted or shown as
an OS notification. Items are written under `<store>.lock`; the watchdog's
marks live in `unattended_alive.json` beside the store. A route a ticket
pipeline started carries `auto: true` on its flight (`by: "intake"`); a
person's Intake start does not, and is not unattended.

| Method | Path | What |
|---|---|---|
| GET | `/api/unattended` | `{items, device}`: the open items, newest first. `?cleared=1` adds the cleared ones (14 days are kept); `?mine=1` only this device's own (what the other devices poll) |
| POST | `/api/unattended/{key}/dismiss` | → `{item}`: cleared as dismissed (nothing runs). Another device's item (`<device>::<key>`) is dismissed on that device too (relayed again on a later poll if it can't be reached). **404** `not_open` |
| POST | `/api/unattended/{key}/run` | Run it now → **202** `{item, started}`: a template's run (`template_schedule.run_template`) or a saved route's start (`by: "user"`); the item clears. **409** `nothing_to_run` (a route's own item: run its stop again instead; another device's item), the start's own refusal otherwise |
| GET | `/api/unattended/running` | Routes › Running by itself (SPEC §7.2; `core.unattended` "Running by itself") → `{rows, count, parts, line, lines, not_reached, device, computers}`. A row: `{id, group: route\|working\|starts\|helpers, name, title, agent, device, device_name, state: running\|stopped, what, next, sends_out, cost, stop, can_start, finishing?, why?, task?, flight?}` — every session on a route (`next` "then push, by itself", `sends_out` when the next stop sends work out without asking; never for a stop with a halt point), every agent working on no route, every schedule / armed webhook or branch-watch route that is on (`cost`: what one run costs, "about 3% of a 5-hour window per run" or "about 41k tokens per run", averaged over the runs `core.job_usage` measured, runs that shared the limit with other sessions left out of the percent; `""` when none was measured), the ticket pipeline's Auto-start (`intake`), Ideas while it starts them (`ideas`), helper sessions (reviewers, verifiers) still open with `why`. This computer's rows, then those of each of your other linked computers (a fleet member or one paired by a token; ids `<device>::<id>`); `?mine=1` only this computer's. `count` = rows still going, an agent told to stop that is still in its turn included (its row `state: stopped`, `finishing: true`, `what` "Stops when its turn ends (it is still working)"); `parts` / `line` = what Stop all says, `lines` the same as one short line per kind ("4 routes stop where they are. An agent at work on one pauses at the end of its turn.", "api-auth stops when its turn ends (it is still working).", past three names "4 agents working with no route stop when their turns end."); `computers`: one `{key, name, why: offline\|no_control\|no_answer, last_seen, working: [title], line}` per linked computer whose rows could not be read, `line` its short line ("work-pc: offline, last seen 2 h ago.", "mac-mini: didn't answer. Last seen working there: docs-search."); `not_reached` ONE plain sentence for all of them and what it means ("Stop all can't reach mac-mini or work-pc, so anything running by itself there keeps running, including docs-search on mac-mini."), `""` when every computer answered. `POST …/stop-all` answers `lines` and `not_reached` too. |
| POST | `/api/unattended/running/{id}/stop` | → `{row, undo?}`. End route (the flight is cancelled where it is; a lane is disarmed; `undo: true`), Pause (the agent pauses at the end of its turn), Stop (a schedule's or trigger's own pause, the pipeline's switch, the Ideas switch: when and what it runs stay), Close (a helper, kept in Recently closed). Another computer's row is relayed to it. **404** unknown row |
| POST | `/api/unattended/running/{id}/now` | Stop it now → `{row}`: an agent's session (`agent:<title>`, told to stop at the end of its turn or still working) pauses at once, mid-turn, the way its Pause does; its work and branch stay. **409** `not_agent` for any other row, **404** no such session. Another computer's row is relayed to it |
| POST | `/api/unattended/running/{id}/start` | Start again (and End route's 10 s Undo) → `{row}`. One start per row at a time: a second press while the first is still going, or after it, answers **409** `not_stopped` and starts nothing: the route flies again at the first stop it had not finished, a paused agent resumes (a low-memory **409** `memory_confirm` passes through), the switch goes back on |
| POST | `/api/unattended/running/stop-all` | Every row here and on each linked computer it can reach, and every working agent pauses at the end of its turn → `{parts, line, failed: [{id, detail}], finishing: [{id, title}], computers}` (`finishing`: each agent still in its turn afterwards — the page says "api-auth stops when its turn ends (it is still working)" and offers Stop it now, `POST …/{id}/now`; `computers`: the linked computers it could not reach, as in the list) |

Guests get 403. Events: `run.unattended_failed` (once per item: data is the
item plus `title`, `detail` and `plain`, the generic line the phone gets;
`count` when one event stands for several items another device's poll
brought) and `run.unattended_cleared` (data `{key, why}`); notify
rule `unattended_failed`. While that rule is on, the same item's older events
carry `covered_by: "unattended_failed"` in their data (`flight.finished`,
`flight.needs_you`, `template.run_failed`) so the older rules stay quiet. An
open item with no route to Retry is also a `waiting` row of `GET /api/outbox`:
`{key: "unattended::<key>", title: <session or "">, kind: "unattended",
reason, since, text: <headline>, actions: ["run_now"?, "schedule"?, "open"?, "dismiss"],
unattended: {key, name, by, device, reason, action}}`.

A scheduled template's row in `GET /api/templates` `runs`, and a scheduled
plan's `runs` in `GET /api/flights/plans`, carry `health`: `{state:
running|succeeded|failed|did_not_start|skipped|stopped|unknown|none, at, text,
reason?, missed, missed_at?}` — the last run's outcome and the due times of
the last day that passed with no run.

### Open work

**Merged is not done** (`core/work_open.py`, `core/work_open_driver.py`,
`core/work_open_cards.py`, `routes/work_open.py`; wave 1.28). A piece of
work is one session's branch, kept in `work_open.json` in the MindFlock home
(0600, atomic writes, its own lock; a broken file is set aside as
`work_open.json.corrupt-<ts>`, never fatal) until it is really done. It
stays listed when its session closes, sleeps, moves computer or the server
restarts; work on another computer is listed once, by lineage, with that
computer's name.

**No work, no item.** A session with no commit beyond its base and no
uncommitted change (a question, a look round, a review) is only its session
row while open, and leaves by itself once closed. An agent's worker (its row
has a `parent` whose branch is its base) is part of its parent's work: never
its own item, said in the parent's `why` ("2 workers still going"); a
`spawn_session(separate=true)` worker (forked from the base branch) and a
worker with its own pull request are their own. When the parent is gone, a
worker with commits the parent never took (by patch, so a squash counts) and
not on the live branch becomes its own item; the others leave. A session
deleted with its branch is set aside ("Set aside: you deleted its session",
listed in `set_aside`, never called done), unless its pull request is still
open: that work is still on its way and stays listed as open;
a worker's delete leaves no item. A closed session whose folder has
uncommitted changes is open work: "Closed with changes not committed".

Work merged before the update is not listed: the store's
first pass is a baseline, and a merge is dated by when it really happened
(the pull request's `merged_at`, else the commit's time on the live branch),
never by when MindFlock first saw it. Work never merged stays as long as its
branch does (never dropped silently), and says how long it has been open
("Not merged yet, open 12 days"); done work is kept 7 days.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/work-open` | `{"items": [...], "counts": {building, you, deploy, checking, failed, old}, "ask_project": [{slug, project, times, suggest?: {where, from}}], "set_aside": [item + set_aside_at]}`; done work (kept 7 days) only with `?done=1`. `set_aside` is the work the person set aside (kept those days), newest first, each with `reopen`: the screen's quiet "Set aside (n)" fold, so it comes back after its Undo is gone. `suggest` is where GitHub says it may run (the repository's homepage, else its newest successful deployment's address), asked once a day at most. Opening it asks every open pull request at once (at most every 30 s). More than 8 items not merged, closed and older than 7 days are each `old: true` (the screen folds them into one line) and counted in `counts.old`, not in `building` |
| POST | `/api/work-open/set_aside` · `/api/work-open/reopen` | Body `{"ids": [...]}` → `{"ok", "done": [ids], "refused": {id: why}, "undo"?}`: several at once; `undo` (set_aside only) is the reopen call that takes it back. 400 another action or no ids |
| POST | `/api/work-open/{id}/{action}` | Body `{"note"?}` → `{"ok", "item", "said"}` (`said`: what it did, with the work's name, "Set aside: rate-limits"; a toast prints it) (`open`: `{"ok", "title", "device", "session_open"}`). 400 a bad action or `wrong` without a note, 404 no such work, 409 an action that does not fit |
| GET | `/api/projects/production?repo=<path>` (or `?slug=<key>`) | `{"key", "project", "production", "suggest"}`: the key the server stores under, the stored answer (`kind` "" = not set up) and the suggestion (or null). 400 with neither |
| PUT | `/api/projects/production` | Body `{"slug", "kind": "runs"\|"nothing"\|"later", "where", "ready": "minutes"\|"github"\|"url", "minutes", "version_url", "deploy_name"}` → `{"ok", "slug", "production"}`. `slug` may be a repository path: it is made into the one project key, which `slug` answers. Owner only (403), except `later`, which writes no setting; 400 with the sentence |

All three are 403 for a guest link. A phone that may only answer can read
the list and post `works`, `set_aside`, `reopen`, `keep_waiting` and `open`
(as other cards' answers); `check_now`, `wrong` and `send_back`, which start
an agent, go through the card as their neighbours do (`core/phone_gate.py`).

**An item** is `{id, title, task, repo, project, branch, device, pr_url,
stage, since, line, why, session_open, evidence, check_id, card_id,
actions, wait_text, old}`. `wait_text` is a deploy row's quiet second half
("4 more minutes", a project that deploys by minutes), else "". `card_id` is
the id of the item's own card in `GET /api/decisions` (its live check, its
note that could not go, its closed pull request), "" when it has none of its
own: Open card opens that card by its id, also when the session is closed.
`stage` is decided by one function (`work_open.decide`), first match wins:

- `done`: set aside by the person, or they said it works, or merged in a
  project with nothing to deploy, or where they said "Not now" to where it
  runs ("Merged · no live check set"), or checked live and every step passed
  with evidence. Merged in a project nobody has said where it runs is not
  done: `you`, "Merged", why "Not checked live: say where it runs" (code
  `no_place`, no card of its own: the project's question is the card);
- `building`: not merged yet and nothing waits on the person (its agent
  works, or its session waits to be merged or is closed);
- `you`: not merged and its session waits on the person; or its pull
  request was closed without merging ("Pull request closed without
  merging"); or the live check needs them (a step only they can do, a step
  with no evidence, or no check could run: "No live check ran: <why>",
  only when writing or starting the check really failed); or the deploy has
  not shown up after 2 hours, or 4 times what is usual in that project
  ("The deploy hasn't shown up"); or a running check has not answered in an
  hour ("The live check hasn't answered");
- `failed`: the live check found something wrong, or the deploy failed.
  Once the person sends it back (Something's wrong, Send it back) it is
  `building` at once, with no card: "Sent back: <first words>" while the
  note is on its way or queued, "Being fixed: <first words>" while its
  agent works. It is `you` again only when the note can't be delivered
  (`note_stuck`) or the agent finished its turn with no new commit
  ("<title> answered without a fix", code `no_fix`, a card whose Yes "Send
  it back" takes an optional note); a new commit is a new round;
- `checking`: an agent checks it live, or writes its checklist first
  ("Writing the checklist from the merged change");
- `deploy`: merged, waiting for the deploy.

`line` is the sentence the UI shows as it is: "Merged, not checked live
yet", "Waiting for the deploy", "Checking it live", "Live check failed:
<first words>", "Deploy failed: <reason>", "Checked live, it works",
"Merged", "Set aside, not checked live", "Being built", what an unmerged
branch has now ("Finished, 3 files not committed", "3 files not committed",
"Committed, not pushed yet", "Pushed, no PR yet", "PR open, not merged yet",
with `why` naming the next step; "Finished, …" is stage `you`),
"Does it work live? The check needs you", "Sent back: <first words>",
"Being fixed: <first words>", "<title> answered without a fix". `why` says
what it waits for.
`since` is when it entered its stage. `actions`: `check_now`, `works`,
`wrong`, `send_back` (a failed check or deploy), `resend` (a note that
could not go), `set_aside`,
`keep_waiting` (a late deploy or check), `open`,
`reopen` (work on another computer, or a finished round: `open` only).

**Actions.** `works` ends it. `wrong` needs a note and gives it to the
session (reopened first when it was closed; never typed over a running
turn). `send_back` (no note needed) gives the session what the check or
the deploy saw, with the note if there is one, reopening it when closed;
409 before the merge. **A note goes once**: it is claimed in the store
before it is handed over (a claim older than 2 minutes is taken over), so the
action's own delivery and a pass never both send it. One that can't go is
tried again after 1, 5 and 15 minutes, then is a card ("Couldn't give your
note to X", Yes "Try again" = `resend`, the extra "It works"; when its
repository is not on this computer any more, Yes "Set it aside" and no Try
again, which could only fail), the note kept. When
its session can't be reopened, a new session `<title>-fix` starts on the
live branch with the same prompt, through the normal start and its gates; it
carries the work on (same id, one row, `why` says so); when that can't start
either, the card says why. `set_aside` ends it without a check; `reopen` undoes it. `check_now`
starts the live check now, whatever the deploy signal says. `keep_waiting`
gives a late deploy (2 hours, or its patience) or check (1 hour) more time;
409 when nothing is late.

**Rounds.** A session that goes on after its work was done (it works, set
aside, passed, merged) starts a new round only when its branch has commits
beyond the merged head that are not on the live branch, or a different pull
request appears. The finished round stays listed as done, as `<id>~<n>`, for
its 7 days. A passing glitch in a row's `pr_merged` never starts one.

**Merges are found from the item**, not from the session's row (a session
usually closes when its PR opens, and the merge happens on GitHub later): a
few items a pass (8, every 5 minutes each, hinted ones first), the pull
request by its address (GitHub's REST API with the token, else `gh`; cached
5 minutes, at least every 10 minutes for an open pull request, backing off
up to 30 minutes while offline), else the branch head
on the live branch after a fetch: an ancestor (merge commit, fast-forward)
or its content (a squash). A PR closed without merging is said, with Set it
aside.

**Where a project runs** is stored in its Verify settings
(`repository.verify_repo_settings[<slug>].environments`, the `live`
environment: `production`, `reach`, `ready`, `deploy_minutes`,
`version_url`, `deploy_name`), no second store. The key is the GitHub
`owner/name`, else the repository's path (`test_plans.settings_key`, which
Verify reads too, so two folders with one name never share an answer).
`nothing`: merged is done, never asked again. `later` ("Not now"): merged is
done, worded "Merged · no live check set" (any answer kept for the project
counts); asked again after the project's next merge a week later at the
earliest, three times at most.

**The deploy** is seen only by what the project chose: `minutes` after the
merge; `github`: a deployment (the environment named by `deploy_name`, else
production/prod/live first) whose commit is ours or has ours (its newest
status success; failure or error is a failed deploy), else a workflow run on
the live branch whose name is `deploy_name`, else says deploy, release or
publish, finished with success on a commit that has ours. Ordinary CI is not
a deploy; a cancelled or skipped run (overtaken by a newer one) is not a
failure. `why` names the run believed. `url`: the version address shows our
commit or a later one that has it (http(s), 5 s, 64 KB; the address the
person typed may be private, a redirect elsewhere must be public). "Has
ours" is local git after a fetch, else GitHub's compare.

**The live check** runs through the session's test plan (`environment:
"live"`, `test_plans`): in the session's own agent while it is open, else a
separate checker session marked quiet (why `live_check`) that closes itself
once the check is over. That checker is started exactly as a Verify run's
(`run_test_plan` → `create_instance` with `title`, `repo_path`, `in_place`,
`prompt`, `hidden_by` only): the default program with the person's own
`coding_cli.default_launch_args` for that CLI and no skip-permissions; open
work asks for nothing else (`environment`, `notes`, `walk`). With no plan (a closed session, a project Verify
does not track), one is written first, `live-check-<id>`, from the merged
change (the merge commit's or the squash's own diff) in the repository, then
run. While the check runs in the open session, that checklist's own Verify
card is left out of `GET /api/decisions`: one card per work. Its notes forbid writes, sign-ups, purchases,
messages, deploys and any change to real data unless the project's own notes
allow that step, and any sign-in or key. That is an instruction to the agent, not a
lock: launch args that skip permission prompts apply to the checker too. It runs inside the test-plans pass
(every minute, every 4 s while a check runs).

**Rows.** Each `/api/instances` row gains `work`: `{id, stage, line,
merged}` or null. A merged row (its `pr_merged`, or the work's `merged`)
whose work is not done is `waiting` with that line (`failed` when its live
check failed); `landed` only once it is done (`words.row_status`). Merged
work is never "Ready to review", and has no `review` or `ready_for_pr` card
while its work item stands; new commits after the merge are a new round and
bring them back.

**Cards** (in `GET /api/decisions`): `live_check` (band `to_check`; Yes
"It works", No "Something's wrong..." with a note, extra "Set it aside";
the `evidence` fold is what the agent saw; when no check ran, Yes "Try
again" and the extra "It works"; a late deploy or check, "The deploy of X
hasn't shown up" / "The live check of X hasn't answered", Yes "Check now",
No "Something's wrong...", extras "Keep waiting" and "Set it aside"; a PR
closed without merging, Yes "Set it aside", No "Keep it"; a failed check
or deploy, band `trouble`, "<name> doesn't work live" / "<name>'s deploy
failed", Yes "Send it back" ("Gives <name> what the check saw, to fix it",
no note needed), no No, extras "It works", "Check again" and "Set it
aside"; "It works" overrides what went wrong, so it is never the No, which
every card draws with a cross: the web draws it as a quiet button in sight)
and
`project_production` (band `yours`: it blocks nobody, so it comes after
every waiting, failed and to-check card and is never counted as waiting; no
session, after the project's first
merge: "Where does <project> run once it's merged?"; Yes "It runs here..."
answers `{"view": "project-production"}` for the client's form, No "Nothing
to deploy" and the extra "Not now" are answered from the card).

**Routes.** "Ticket to merge" and "Bot PR" end with a `live` stop ("Check it
live"): it waits for the work to be done, fails with the line when the check
or the deploy failed, and is skipped in a project with nowhere set up. Saved
routes are never rewritten.

### Decisions

**One card contract for every surface** (`core/decisions.py`,
`routes/decisions.py`; SPEC §6.1–6.2): the stack, the corner card, the route
line and the phone draw the same cards (a session's own tab never draws one:
its terminal answers it), built once by the server.
They are built **on top of the one "needs you" list** — the `waiting` group
of `GET /api/outbox` (a dialog, a prose question, a ship you asked to see
first, a team run's asks, a route stop parked on you, an unattended run, a
to-do that waits for Approve, MindFlock's own memory ask) — plus the
per-session facts the outbox leaves to its readers: a route halted on a
failed stop or paused at your halt point, an open Ready to check card, a
Verify waiting on a person or failed (the session's own, or a standalone
checklist no live row carries: the work shipped, or its session closed), a
follow-up in `needs_you` (its check came back, or its time came for you to
check it), a plan waiting for Go (`redzone.plan_pending`), failing checks or
a pre-commit that stopped a commit, an agent that closed, pushed work ready
for a PR. The follow-up, Your list, Verify, plan, scheduled-run and checks
cards are built in `core/decisions_extra.py`. An agent at its usage limit is
not a card: it waits and carries on by itself at the reset. A plain to-do
or note of your own is not a card either: nothing is stopped on it, so it
stays on Your list. No second detector and no polling
loop: the list is rebuilt from that state when the event bus says something
changed.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/decisions` | `{cards: [Card], count, counts: {blocked, trouble, to_check, yours}, groups: [{id, band, heading, short, count}], head, parts, words}` — every card, by group (`blocked` · `trouble` · `to_check` · `yours`, SPEC §6.4's four groups in order), oldest first inside each. **One card per session at a time**: its most urgent, then its oldest; the next takes its place once that one is answered. `count` is the one count: every badge, the bell, the list, the page head, the OS badge, the phone and `mindflock status` print it (core/needs_you). `groups` are always the four, with the words table's heading and short word; `parts` is "5 waiting · 3 stopped · 3 to check · 1 from your list" (a zero group left out) and `head` "Needs you 12 · " + `parts`. An ask card (`permission`, `choice`, `question`, `plan`) also carries `answer`: the one answer block's model, as `GET /api/instances/{title}/dialog` gives it (its grants matched to the repo's path, not the worktree's). A `ready_for_pr` or `review` card also carries `line`: `{state, word}`, what its session's line says while it is the session's card (`failed` "PR didn't open", `landed` "Landed", `review` "Ready for a PR" / "Ready to review"); the sidebar and the phone's list read it from the card, and `short` is its `word`, so no line is calmer than its card. Each card also carries `story`: the card's body on the web and the phone alike (`core/decisions_story.py`), only what the card does not already show: what the work is, why it asks now, what changes and what is risky or can't be undone ("It is exporting invoices as CSV with a background job, and wants to add redis as a dependency for it. That adds a new package to the project."). Never the time, "left no message", "Yes: / No:" or a sentence that repeats the headline; it may be one short sentence, or empty. It comes from the worker's report, else the agent's own last message (read from its transcript through the provider), else the task; cleaned of Markdown, file lists and tool noise, keys masked. A card about finished work (`stop`, `verify_stop`, `paused`, `review`, `finished`, `ready_for_pr`) says the change itself instead of the task, read from git once in the background: its commits' subjects, the files it changed (two by name, else how many and in which folders) and the lines added and removed, then what you decide ("Its commit “Rewrite the getting-started guide” changed docs/getting-started.md: 2 lines added, 1 line removed. You are deciding whether this is right before it goes on to “Build the docs”."). When those say nothing it is one ask of the helper model (the routing setting; never under `words`), made once per card and kept, while the card says the facts in hand meanwhile; never waited for. `story_from` says which: `report`, `reply`, `change`, `model` or `facts`. Home's own questions are cards too (`core/decisions_home.py`, on the computer that keeps Home): `home_held` (a send Home was not sure where to put; its choice rows are the places), `home_interview` (Start right's question, its picks as rows, Skip the rest; or its notes, Start) and `home_confirm` (Home's agent asks before it closes, deletes, merges or pushes); each is answered through Home's own routes, so it counts once, and a part whose session asks is that session's card. A review card adds `topic` (what is ready, its short row's words). A headline is whole (a long command is only in `look_at`); a prompt MindFlock could not read at all says "It asks you something on its screen" with `unreadable: true`, or "Wants your permission" when the agent's own hook said it asks for one (its activity marker's last event is `PermissionRequest`: the first second of a permission, before its screen is read). Each card also carries `short` (its list row's few words) and `ref` (what it is about: `session:<title>`, `todo:<id>`, `unattended:<key>`, else `card:<id>`). `?session=<title>` lists only that session's card (`count` stays the whole list's). `?answers=1` adds `answers`: Your answers, newest first (`{id, at, card, ref, kind, session, subject, asked, said, outcome, note, op, source, undone, project?, after?}`). `project: {id, name, statement}` is the project the answered card was about. `after: [{text, state: done \| now \| next, at?}]` is what came after the answer (on the newest 50). It comes from the session's route (its stops done since, the one now, the next ones), else from the project's own facts (Merged, Deployed, Checked live, as the point needs them). It is never guessed, so an answer with neither has no `after`. `words`: the button-word set the labels are in. `overlaps`: `[{path, sessions}]`, every file two live sessions change now (`core/overlap.py`), with a card or not: the sidebar's overlap mark and a check card's "billing-export changed the same file" read it. `put_away_notice`: `{count, old, closed, at, words}` or `null` — the cards that left the list by themselves since the person last saw it (`core/needs_you_expiry.py`, `general.needs_you_expire_days`, 3 by default, `0` off): `old` finished cards (`review`, `finished`) nobody touched for that many days, `closed` cards whose session is closed or gone; `words` "38 finished cards older than 3 days were put away". It stays until `POST /api/needs-you/put-away-notice/seen`. Touched is any op on the card (`POST /api/decisions/{id}/{op}`, Open session included) or an answer written down for it (`POST /api/decisions/answers` with `card`): its clock starts again. A card put away is dismissed as "Leave it closed" is, nothing else: its work is untouched and a review card's verdict stays `open`. 403 for a guest link |
| POST | `/api/needs-you/put-away-notice/seen` | The person saw `put_away_notice`: it goes, until more cards leave by themselves → `{ok: true, had}`. 403 for a guest link |
| GET | `/api/carry` | How far "looks good" goes (`core/carry.py`, T-177, SPEC §6.1.1/§9.3): `{seed, options: [{id, label}], default: "pr", before, rules: [{project, name, far, words, source}]}`; with `?project=<key>` also `project: {project, name, far, words, source: "project"\|"default"\|"before", saved_before: [{what, far, words}]}`. `far` is `""` (mark it reviewed) · `commit` · `push` · `pr` · `merge` (merge when green). `seed: "before"`: an install updated from 0.24, where a project with no rule goes as far as each session's own route (as 0.24's Looks good did), so nobody's reach grows by updating; `saved_before` lists the 0.24 per-project depths, offered on the project's page, never applied by itself. A project is keyed as Settings › Projects keys it (its `owner/name`, else its folder). A project with no remote stops at `commit` whatever was picked, and the card's rule says so ("acme-api has no remote to push to"). 403 for a guest link |
| PUT | `/api/carry/rules` | `{project, far}` → `{ok, rule}`: the project's rule (`far: null`: back to the default). The device owner only; an answer-only phone is refused (not on its allowlist). **400** for another `far` |
| POST | `/api/carry/cards/{id}` | `{far}` → `{ok, card}`: how far this check card's Yes goes, for this card only (`far: null`: back to the rule); `card` is the card with its new words. **404** `gone`; **400** `no_chip` on a card whose ends can't change (its session is closed, or it is the rest of a run that stopped half way). Not for an answer-only phone |
| POST | `/api/decisions/answers` | `{said, card?, ref?, kind?, session?, subject?, asked?, outcome?, note?}` → `{ok, answer}`: writes down an answer the web gave through another endpoint (a key to a prompt, a stop's Done), for Your answers; `{card, undone: true}` → `{ok}` marks the newest answer to `card` taken back. Kept in `answers.json` (500 answers, 30 days). An answer through `POST /api/decisions/{id}/{op}` is written down by the server itself. **400** without `said`; 403 for a guest link |
| POST | `/api/decisions/{id}/{op}` | `{note?, far?, words?}` (a check card's Yes: `far` and `words: {label, effect}` are what the pressed button said; see the verdict route) → `{ok: true, id, op, steps: [{path, status}], effect, outcome, said?}` (`outcome`: the last step's own `detail`, such as a review's "On its way: commit, push, open PR"; `""` when it gave none — `mindflock answer` prints it after the effect; `said`: what it did, with its name — a step's own line, as open work's actions give it ("Set aside: rate-limits"), else the card's own (a Skip that finishes a route: "Skipped Push; the route finished") — the web's toast and the phone print it instead of the effect). Carries out one of the card's actions (`yes.op`, `no.op`, an extra's or a choice row's `op`) through the endpoint every other surface already uses for it, posted in-process with the caller's own credentials (so the auth gate, a guest's scope and "a person only" checks see the same caller). **404** `{code: "gone"}` when no current card has that `id` — answered elsewhere, or the ask changed, so an answer never lands on a newer question. **400** `{code: "unknown_op"}` for an op the card does not offer; **400** `{code: "note_required", error}` for a No that sends work back to an agent (`no.note_required`) without a note (empty or only spaces); `error` is a line for the person that says what to write and who reads it ("Say why: csv-export reads your note and fixes it"; an approval's "Say why it isn't needed: your note is kept with the to-do it closes"). A card about held-back code (it carries `trust`, see **Setup trust**) takes `{hash}` too, the `trust.hash` of the text it showed: without it **400** `{code: "hash_required"}`, and with another **409** `{code: "changed", error: "This changed while you looked: read it again"}`; nothing is carried out. A refused step answers with its own status and error plus `{ok: false, step, steps}`. An `open` op does nothing on the server: `{ok: true, id, op, open: <title>}`; nor does an extra that opens a view (`scheduled` · `your-list` · `map`): `{ok: true, id, op, view, session?}`. **One answer at a time**: while an op on the card is under way, or for 20 s after a Yes, a No or a choice went through on that same question (the list is rebuilt from the sessions' state a few seconds behind), another answer to it is **404** `gone` and does nothing, so a double press, or the phone's answer and the computer's at once, act once (`POST /api/mobile/cards/answer` shares this code). 403 for a guest link |
| GET | `/api/away` | While you were away (SPEC §6.4.1, `core/away.py`). `{away: false}` when there is no absence to tell, or nothing changed in it; else `{away: true, id, start, end, back, finished, stopped, need, running}`. An absence is 30 minutes or more with no input from the person on any window or phone; `back` is false while it lasts (`end` is now) and true for an hour after they came back. `finished`, `stopped` and `running` are `{count, rows: [{card, session, subject, short, glyph, at}]}` and `count` is always `len(rows)`: the to-check cards, the landed sessions whose work is done and the work checked live (`card: ""`, once per session) that came in while away, counted here for every screen (the web and the phone show these rows as they come; a check card about merged work is not in the Needs you list at all); the stopped-or-failing cards that came in while away (one that waited before is not here); the sessions working now. `need` is `{count, oldest}`: the one count and when its oldest card began to wait. Only what kind of thing happened and when is kept (`away.json`), never a session's words. 403 for a guest link; an answer-only phone may read it |
| POST | `/api/away/here` | → `{ok: true, ended}`: the person's own input on a window or a phone (a key, a click, a tap, a scroll; the web and the phone page send it, at most once a minute). `ended`: the absence this input ended, `{start, end}`, else null. An agent, a schedule or a poll never sends it. 403 for a guest link; an answer-only phone may send it |
| POST | `/api/overlap/order` | `{first, second}` → `{ok, order: {first, second, paths, base, at}}`: `first` goes first (the overlap card's Yes, or its "Or: … goes first"). Nothing is merged; when `first`'s PR is merged, `second` gets one message on its prompt queue: rebase on the base branch and redo its change of those files on top. `paths` are the files the two change now, as the server computed them for the card, never the caller's. **404** `{code: "gone"}` when the two no longer change a file in common; 403 for a guest link |

Card:

```jsonc
{
  "id": "review-8b91eb571582",   // <kind>-<hash of what the ask is>: stable for the life of the ask
  "kind": "review",              // permission | choice | question | review | stop | verify_stop | paused |
                                 // failed_stop | plan | ship | ready_for_pr | team_step | scheduled_failure |
                                 // agent_closed | sign_in | couldnt_start | approval | followup | verify | checks | memory |
                                 // device_takes ("Can mac-mini take sessions…?", placement.md) |
                                 // memory_move (Ask me: move a session while memory is tight, placement.md) |
                                 // share_history ("Share conversation history between your N Claude accounts?",
                                 //   accounts.md: Yes posts to /api/connections/accounts, Not now closes it) |
                                 // account_switch ("Personal hit its limit. Continue api-auth and flaky-ci on Work?",
                                 //   accounts.md "Switching at a limit": one per batch, no single session;
                                 //   Yes/No post to /api/limit-switch/{batch}/yes|no with the titles it showed) |
                                 // setup ("Wants to run this project's setup": Approve and run · Don't run…) |
                                 // budget ("Reached its budget": Raise for 1 hour, extras 4 h / 24 h / for good ·
                                 //   Leave it stopped) | scope ("Wants to edit outside its zone": Allow this file ·
                                 //   No…) | branch_moved ("The branch moved": Rebase and push · Not now…) |
                                 // pr_checks ("PR #N's checks failed": Please fix it · Leave it) |
                                 // overlap ("csv-export and billing-export both change <file>": csv-export
                                 //   goes first · Leave both; session null, subject the project) |
                                 // finished ("<topic>: 3 files changed, not committed yet": an idle session
                                 //   that finished its turn with uncommitted files and no review card. Commit
                                 //   it posts ship-now lane "commit", nothing is pushed · Not yet… with a note;
                                 //   in a folder another session shares, yes is null and look_at says why;
                                 //   a turn that ended within a minute of your No to its permission, no
                                 //   note, reads "Stopped at your No: …" with line {idle, "Stopped at your No"}) |
                                 // finish_line ("Is this the finish line?": a project's proposed points, once
                                 //   per project until agreed; Sounds good posts {agree: true} to
                                 //   /api/project/{id}/statements, person only · Let's change it… takes it
                                 //   off the list, nothing agreed (a client opens finish_line.hash); the
                                 //   points are in look_at; session null, subject the project, to_check)
  "glyph": "k-review",           // the icon (SPEC §4.5)
  "band": "to_check",            // blocked | trouble | to_check | yours. MindFlock's own questions
                                 // (device_takes, memory_move, account_switch, share_history) are
                                 // always blocked (Waiting on you), with glyph k-move or k-account
                                 // (decisions.MINDFLOCK_ASKS); yours is to-dos only
  "session": {"title": "csv-export", "lineage_id": "9f1c…", "agent": "claude",  // lineage_id: the row's
              "agent_logo": "/agents/claude.svg", "device": "", "lead": "…"?},  // null: about no session
  "subject": "csv-export",       // who the card is about, for a toast ("Your list", "“Nightly docs”")
  "since": 1798070000.0,         // when it asked or finished (the queue orders by it)
  "age_text": "6 min ago",       // the head's only words besides the name: no product, no verb
  "headline": "Invoices can now be downloaded as a CSV file from the Invoices page.",
  "look_at": {"text": "Open Invoices → Export CSV. Amounts keep two decimals"},  // or null; kind "command" / "file" on a permission card: drawn "It wants to run: …" / "The file: …", else no label
  "folds": [{"id": "did", "title": "What it did", "counts": "1✓ 0✗", "body": "…"},
            {"id": "files", "title": "Files", "counts": "2 files · +71 −4", "body": ""},
            {"id": "how", "title": "How to check", "counts": "1", "body": "…"},
            {"id": "details", "title": "Details", "body": "Repo: acme-api\nBranch: feat/csv-export"}],
  "review": {"files": [], "diff": {"files": 2, "added": 71, "removed": 4},
             "checks": [{"name": "Its tests pass", "detail": "14 passed", "passed": true}],
             "far": "pr", "far_rule": "the session's Fast-track", "far_options": [{"id", "label"}…]},  // review only
  "yes": {"label": "Looks great: commit, push, open PR", "effect": "Commits, pushes and opens a PR into main",
          "op": "yes", "outward": true, "careful": false},   // null: nothing to press here (a choice, an unread prompt)
  "no": {"label": "Not quite…", "effect": "You say why and the agent fixes it", "op": "no", "note_required": true},
  "extras": [{"label": "Have an agent review it", "op": "agent_check"}, {"label": "Open session", "op": "open"}],
  "choice": {"options": [{"key": "1", "label": "…", "desc": "…", "op": "pick_1"}], "more": false},  // choice only; desc only when the answer has one
  "if_no_answer": {"text": "Nothing happens, it waits. Point 5 waits with it, and so does Sam."},  // every card
  "project": {"id": "p-…", "name": "Invoice export", "proposed": false,      // only when the session serves a
              "state": "Waiting on you", "state_word": "you", "rank": 0,  // the Projects list's words (no age)
                                                                             // and its place there (0 first)
              "statement": {"id": "s-…", "n": 5, "of": 6, "text": "…"},     // project: the Projects row's
              "behind": "The last thing before it is done. Sam waits for it."},  // line (statement may be null)
  "finish_line": {"project_id": "p-…", "name": "…", "hash": "#projects/p-…/finish-line",
                  "statements": [{"id": "s-…", "n": 1, "text": "…", "proof_kinds": ["merged"]}]}  // finish_line only
}
```

- **Order inside a group:** cards on a project's last open point first,
  then cards a named person waits on, then those with more points behind
  them, then the oldest. A card that serves no project sorts after the
  first two and by age.
- **if_no_answer** says what happens if the card is left alone: always
  "Nothing happens, it waits.", plus which point waits with it and who
  (`project.statement`, the project's people who care about that point,
  or the people it waits on), or "The finish line stays proposed." on a
  `finish_line` card.
- **No card carries a project offer**: "is this a new project?" is asked
  on Projects only.

- **review.checks** is every check that ran for the work: the session's
  latest route's command, CI checks and Verify stops that passed, failed or
  are running (a skipped stop ran nothing), else the session's own Verify
  once it passed or failed ("Its Verify"), then the agent's claims, then an
  agent's review still running. A failed one makes Yes careful ("Do it
  anyway: …"), and a failed stop's `look_at` says "<stop> failed: <why>".
- **headline** is what happened, never a generic word: the agent's report
  summary, the dialog's purpose ("Wants to run a command: npm test"), the
  stop's "what to do", the failure's one-line reason — in that order. A
  route stop that waits for you leads with what the stop asks, its name
  ("Look over the new guide"); the words that came with it (its note, the
  agent's: "Read docs/getting-started.md") are its `look_at`, under it. A
  failed stop, whose sentence names the stop, and a Verify stop ("Check 2
  steps") lead with their sentence. A stop's **How to check** lists only
  steps: an item that is a document's heading (a `#` line, a line ending
  in `:`, one bare word such as "Install") is left out, and the fold with
  it when nothing is left.
- **Labels** come from one string table with three sets — Plain, Friendly
  (default), Casual — read from `ui.button_words` when that setting exists.
  **`effect` is plain in every set** and computed from what the op really
  does: a review's Yes says how far the session's Fast-track carries it
  ("Marks it reviewed — nothing ships" when it has none, and the label then
  drops the "ship it" word: "Looks great: mark it reviewed").
- **`note_optional`** (on a Yes): the button takes a note when the person
  writes one, and goes without (open work's "Send it back": the note goes
  with what the check saw).
- **`outward`** is true when Yes sends work out of this computer (a push, a
  PR, a merge, an approval); `careful` marks an approval, a Yes that spends
  money (a budget raise), and a review whose own check failed (its label then
  starts "Do it anyway"). The client keeps no list of its own: plain Y never
  presses an `outward` Yes; Shift+Y does when the card is clean (not
  `careful`); a `careful` Yes has no key and is clicked (SPEC §6.3, OD-99).
  Every kind says which in `decisions.YES_KEYS` (`plain`, `outward`,
  `careful`, or `by_card` when the builder decides per card), pinned by
  `tests/unit/test_yes_keys.py` so a new kind has to choose; a kind not named
  there gets `careful`. An extra that runs a failed Ship or Ticket stop again
  is `outward` and has no `R` key.
- **`note_required`** is true only when the No hands work back to an agent;
  MindFlock's own questions ("Leave it", "Stop the run") take no note. The
  kinds `account`, `move`, `bring_back`, `scheduled_failure`, `memory`,
  `budget`, `agent_closed`, `sign_in` and `couldnt_start` never carry it,
  whatever else is on the card (`decisions.OWN_ASKS`, OD-5).
- **A session that can't start, or can't go on, because of its agent**
  (`core/decisions_start.py`, from the row's `agent_block`): `sign_in`
  ("Sign in to Codex", group Stopped) names every session that waits for the
  same agent and account, one card for them all; **Sign in** opens the first
  (`{"open": title}`; the web opens its terminal, or the agent's sign-in
  window when the agent quit, then starts each named session again) and
  **Close the session** posts `/close` for each. `couldnt_start` is a start
  that failed for good: the agent isn't installed here (one card per agent)
  or it refused to start and the start guard gave up (`agent_start.state ==
  "gave_up"`): the reason, **Try again** (`/revive-send`) and **Leave it**.
  A start that waited in the launch gate's queue and then failed (a
  placeholder row with `start_failed`, no session) is a `couldnt_start`
  card too: the reason, the request's words in `look_at` and an extra
  `{label: "Copy the request", op: "copy", text}` the client answers itself
  (it copies; nothing is posted). While the server still holds the request
  (`start_failed.held`), **Try again** (`POST
  /api/launch-gate/{title}/try-again`, exactly once) and **Dismiss** (`POST
  …/cancel`); otherwise **Dismiss** is its only answer. Its `line` is
  `{state: "failed", word: "Couldn't start"}`: the session's row in the
  sidebar and on the phone says the same, never "Starting".
  Every other card of such a session waits while it does; the card goes by
  itself once the session runs. Never a key, token or login output.
- **What MindFlock held back** (`core/decision_kinds.py` `trust_card`): one
  `setup` card per open request of `GET /api/setup-trust` (every kind:
  `setup`, `check`, `script`, `install`, `agent`, `folder`, `command`; see
  **Setup trust** below for its words and answers). The request's to-do is
  not a card of its own, and a route stop parked on a `command` request is
  this same card. **The 0.24 asks** (built from the row): `budget`
  when its budget locked typing (Yes raises past the spend with
  `/budget/raise`); `scope`, one card a file a green zone kept it out of
  (`redzone.scope_requests`; one card a session at a time, the oldest ask
  first, the next once one is answered; Yes is `red-zones/allow`, No sends
  the why and leaves it); `branch_moved` when a shared branch has new
  commits upstream (`behind`; Yes is `/rebase-remote` then `/push-branch`,
  never a force-push, and is `outward`); `pr_checks` when its PR's checks
  failed (Yes is `/pr-checks/fix`, which queues the Fix checks prompt: the
  agent commits and pushes the fix itself; the id is keyed on
  `merge_state.head`, so "Leave it" holds until a new push). A `memory`
  card also carries "Allow it" and "Keep restarting it" when the ask offers
  them. A note fills only the `{note}` that ends a step's `text` or `note`
  field (`decisions.fill_note`), never a path an agent chose.
- `unreadable: true` on a permission or choice card: the prompt's buttons
  could not be read; it is answered in the session (`open`). `why` is then
  the one line the card says about it ("MindFlock couldn't read its
  answers. Answer it in the session."), and on a choice that asks several
  things at once (a multi-select, or the review step of a question with
  tabs) "It asks several things at once. Answer them in the session.".
- A **choice** (`choice.options`, rows 1–n) is any prompt whose answers are
  a list: Claude's question tool, or another CLI's numbered prompt with no
  plain Yes / No. The session row leaves a question-tool prompt's answers
  out (its keys are read from the screen's colours), so the list reads it
  with `GET /dialog`'s own reader (`decisions.read_prompts`), once per ask,
  and the phone's card has the same rows as the desktop's, each with its
  one-line explanation (`desc`, left out when the prompt has none). "Type something"
  and "Chat about this" are not rows: `choice.more` is true and the session
  takes them.
- **Two sessions, one file** (`overlap`, `core/overlap.py`, SPEC §6.1.1): one
  card per project in `to_check` when two live sessions of it changed the
  same file (each session's change against its fork point; lock files and
  generated files everyone touches, `red_zones.DEFAULT_COMPANIONS` plus the
  repo's derived outputs, never count). `session` is null and `subject` the
  project; `overlap: {path, paths, sessions}` names the files and the
  sessions, the one that changed the file first first. Yes ("csv-export
  goes first") and `alt` (`{label, effect, op: "other_first"}`, drawn as
  one "Or: … goes first" line under the two buttons, also an extra) post
  `/api/overlap/order`: nothing is merged; when the first session's PR is
  merged the second gets one message on its prompt queue to rebase and redo
  its change on top. "Leave both" takes the two off the list (no note). The
  card closes by itself when one lands or reverts the file. A `review`
  card of a session in an overlap carries `review.overlap: {path, sessions}`
  (the others) and its `look_at` starts "billing-export changed the same
  file". Orders are kept in `overlap_orders.json` (14 days unsent).

Event: `decisions.changed` (`session` `""`, `data: {count, counts, ids}`)
whenever the list really changed — a card came or went, changed group or
changed its words (the age line is not a change). Clients refetch
`GET /api/decisions`; no notify rule pushes it. "Leave it closed" on an
agent that closed is kept in `~/.mindflock/decisions.json` (under
`MINDFLOCK_HOME` when set) for 14 days.

### Phone app: answering from a notification, the widget summary, following a session

Three calls the iPhone app makes to the computer (T-153;
`routes/phone_app.py`). All take **only a paired phone's own sign-in** (its
cookie or Bearer, see [Paired phones](#paired-phones)): the owner's token
(a browser, an agent's or the CLI's Bearer), a guest link, a call forwarded
from another computer and a card's own in-process step all get **403**
`{code: "not_a_phone"}`. An answer-only phone may make all three
(`core/phone_gate.py`): following only watches a session.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/mobile/cards/answer` | `{id, kind, answer: "yes"\|"no", note?}` → `{ok: true, outcome}`. Answers the card a notification showed, **exactly as the desktop's Yes or No does**: it runs through `POST /api/decisions/{id}/{op}`'s own code (`carry_out`) with the card's `yes.op` / `no.op`, so the same steps, the same answer-only rules (a note from an answer-only phone is **403** `answer_only`; its No that needs a note goes with "Declined from an answer-only iPhone, no note."; an op `core/phone_gate.py` `ANSWER_ONLY_CARD_OPS` does not allow is **403** `answer_only`), the same note cap (4000 characters) and Your answers with `source: "phone"`. `id` is the card's **answer id**, `<card id>.<8 hex>` (`core/card_answer.py` `answer_id`): the card's id and a stamp of what it showed (when it was asked, except on `branch_moved`, `budget` and `pr_checks` cards, whose time moves with every turn of the agent; its headline, except on `budget`, `memory` and `memory_move` cards and a `verify` that waits for you, whose headline holds a number that keeps counting; what Yes and No do; not the button words, which follow the person's word set). The part before the dot is the card's id (`#needs-you/<card id>`). `kind` is the relay's card kind it came as (`k-permission` … `k-move`, `relay/CONTRACT.md` §4.3; `card_answer.relay_kind`; never `k-finish`, which only opens). `outcome`: the last step's own words, else the button's effect. **404** `{code: "gone"}`: no card shows that question now (answered, or it asked something else since: a route stop parked again keeps its card id but not its answer id), or another answer to it is under way or went through in the last 20 s; nothing was done. **503** `{code: "busy"}` with `Retry-After: 5`: no card shows that answer id, but the card list could not read all its sources just now (a server just started, a store that fails), so whether it was answered is not known; nothing was done, ask again. **409** `{code: "kind"}`: the card is not of that kind (or is never pushed). **400** `{code: "note_required", error}`: a No that sends work back to an agent without a note; **400** `{code: "not_plain"}`: that answer is not one plain action on this card (a choice among several rows, a card the server could not read, a button that only opens something): answer it in the app or on the computer; **400** `{code: "bad_request"}`: a malformed body. A refused step answers with its own status, `{ok: false, step, steps, error}` |
| POST | `/api/mobile/follow` | `{session, on: true\|false}` (`core/phone_follow.py`, `relay/CONTRACT.md` §4.4). `on: true` → `{ok: true, activity_id: "<32 hex>"}`: the computer sends the Live Activity's start through the relay and waits for its answer; following a session this phone already follows answers the same `activity_id` and sends nothing (one started 8 hours ago or more is over on the phone: a new one starts, and the old one's place is free). **404** `{code: "not_found"}` no session of that name; **409** `{code: "too_many"}` this phone already follows 8 (or the relay holds 8 for it), `no_push` (paired without notifications), `push_off` (the app switch is off here), `elsewhere` (another MindFlock server on this computer sends the notifications; this one sends none), `no_start_address` (the phone has not given the relay its Live Activity start address yet: open the app once); **429** `{code: "rate_limited"}` with `Retry-After`; **502** `{code: "relay"}` the relay could not be reached or refused it, or the start could not even be sent within 15 s (it is then called off, never sent later; a start that got no answer is ended, so no activity is left behind); **503** `{code: "busy"}` with `Retry-After: 5`, on or off, when this computer could not read its phone push list just now (nothing changed). `on: false` → `{ok: true}` (also when not following): the computer ends it with the state as it is. While followed, an update goes when what it shows changes (the sidebar row's state, its word and, while it waits on you, line 2), at most one try every 15 s (a failed try counts and is tried again), with a look every 30 s while anything is followed; it ends when the session closes (never on a row list the server has not read once since it started), and the end is tried up to 3 times, 30 s then 2 min apart; a relay `404 no_activity` stops the updates (within 2 minutes of the start it is the phone not having sent the activity's address yet: tried again). Follows end with the phone's sign-out or when it drops its push keys. A follow survives a rename: it follows the session under its new title (core.rename's registry, `phone_follows`), the next state names it, and a `session` the phone still sends under the old title means the same session. **400** `{code: "bad_request"}` a missing `session` or a non-boolean `on` |
| GET | `/api/mobile/summary` | `{v: 1, at, computer: {name}, count, counts: {blocked, trouble, to_check, yours, needs, routes, incoming?}, top: {id, kind, headline} \| null, usage, computers: [{name, state}]}` for widgets and Siri (`core/phone_summary.py`). `count`/`counts`: the one count every badge prints (`GET /api/decisions`'), its four groups, and, for one version beside them, the keys the iPhone widgets read: `needs` (the count again), `routes` (sessions on a route now: Routes › Running by itself's route rows still going) and `incoming` (Incoming › Arrived: tickets not in a done column, pull requests and issues, each with no session yet; counted from the lists this computer last read, never fetched, and left out while it never read one). `top`: the list's first card, `id` its answer id, `kind` its relay kind (null: never pushed), `headline` its own words cut to 120 characters. `usage`: the phone page's usage words ("Claude 42%": the most used plan among the agents the usage panel shows, its 5-hour meter, else its week's), from readings already cached on this computer, `""` when none is; it never asks a provider. `computers`: this one (`on`), then each of the person's other computers this one knows (one of Your devices, or one it holds a token for) as `on` (answering, and this computer can drive it), `off` (not answering) or `no_access` (answering, but remote control is off there or this computer has no token). Always under 4 KB (computers, then the usage line, then the headline give way). Read off the event loop, no network; a part that fails is empty (0, null, `""`, `[]`), never a 500 |

Which cards are pushed, and as which relay kind (`card_answer.RELAY_KIND`;
a kind in neither table is never pushed until someone decides, and a test
fails until they do):

| Relay kind | Card kinds |
|---|---|
| `k-permission` | permission, setup, scope |
| `k-question` | question |
| `k-plan` | plan, team_step |
| `k-stop` | stop |
| `k-paused` | paused, budget |
| `k-ship` | ship, ready_for_pr, branch_moved |
| `k-failed` | failed_stop, scheduled_failure, checks, pr_checks, agent_closed, couldnt_start |
| `k-review` | review, finished, verify_stop, verify |
| `k-followup` | followup |
| `k-account` | account_switch, share_history, sign_in |
| `k-move` | memory_move, device_takes, memory |
| `k-finish` | finish_line: **opens only** (`card_answer.OPEN_ONLY_KINDS`): the note carries the headline and no Yes or No, a tap opens the card, and this endpoint refuses the kind (**400**), since agreeing what "done" means for a project deserves its page |
| never pushed | choice (several answers), approval (a to-do approval that publishes: answered on the card), overlap (which session goes first) |

A card whose Yes and No are both not plain actions (a choice, a dialog the
server could not read) is never pushed, whatever its kind.

**What the computer sends** (`addons/notify_app.py` `AppChannel`, the `app`
channel of the Notify addon ([Addon routes](#addon-routes)), through `core/push_sender.py`).
The source is the card list itself: when `decisions.changed` says it changed
(and at least once a minute while a phone has push keys), the computer looks at
it and, per paired phone with push keys:

The rules, in full at the top of `addons/notify_app.py`; the first wins over
the others: **a card that waits in the list and was never put on a phone while
the switch was on is tried once on it.**

- **pushes** each pushed card once it has stayed in the list 5 s (a card answered
  within that time gives nothing), while the rule below is on for the `app`
  channel (a kind no rule covers goes on the app switch alone; a card whose
  rule is off does not wait for the phone) and the delivery switches allow: a
  card about a session someone is looking at waits while they look
  (`quiet_while_viewing`); while a desktop window is in use it waits until it is
  idle, at most an hour, and goes then (`push_only_when_away`); a card about no
  session always goes. One push per card per phone in one stay in the list,
  whatever the relay answers: it is written on disk per phone
  (`phone_push.json` `cards`) before the call, nothing is sent when that can't
  be saved, and nothing dropped is sent again. A phone holds at most 64 cards
  that are still in the list; one more waits until one of them leaves.
  **Backlog is what was listed while off** (`relay/CONTRACT.md` §6.3), never
  a card's `since` (often when its agent went idle): while the switch is off
  (the setting off, an address set, a phone with keys, this server holding
  the lease) the channel keeps looking, sends nothing, and notes each card it
  lists for the first time per phone (`phone_push.json` `backlog`, answer id
  → question digest); a card listed while on is noted in `seen`, so one still
  waiting when the switch went off stays owed, also across a restart or a
  change of sender. On again, the backlog is never pushed and everything else
  is new. A card that leaves the list leaves its note; a restart that stamps
  a card anew (a new answer id for the same session, kind, headline, Yes and
  No, under an id this process never listed) keeps its place, while the same
  question asked again as the server runs is a new card. Nobody looking while
  off (the server down) means new. A look follows switching on at once. A
  push no request left for (the switch went off under it, the phone list
  unreadable) is not a try and goes at a later look; a 429's pause and a
  410's hold drop it. A 429's pause lasts at most an hour
  (`push_sender.MAX_PAUSE`), whatever the wall clock does. One server per
  MindFlock home sends (`push_sender.lock`); one with no relay address never
  takes or keeps that lease; another on the same home sends nothing and
  writes no mark. A settings.json that could not be read is read again at
  each recheck, not only after the next save;
- **clears** (a background `clear` whose sealed card is only `{id}`) each card it
  pushed that left the list or now asks something else (its answer id changed),
  including those answered while the server was down, once it is missing from
  two looks at least 5 s apart (one read that lacks it, such as a prompt not yet
  parsed, clears nothing); a card answered from the phone
  (`POST /api/mobile/answer`) is cleared at the first look it is missing from. A
  card still in the list is never cleared. **Gaps are per source**: while a
  source of the list can't be read (`decisions.decisions(gaps=…)`, each gap
  named for its source: a store that fails, a builder that raises, the outbox's
  helper watch, to-do list, unattended runs and flights, the limit switch's
  store, or the session rows before the server's first instances tick after a
  start), a card absent from it is not known to be answered: for its first 10
  minutes the gap holds back every clear, then only the clears of the kinds that
  source makes (`decisions.GAP_KINDS`); it never holds back a new card. No badge
  goes while any part can't be read; the list is read again within 15 s. A clear
  is tried at most 3 times: again after 60 s, then after 300 s. A card cleared
  whose answer id comes back is pushed again, quietly, at most 3 times an hour;
- **replaces** a notification when a restart gave its question a new id: a card
  that left (pushed before this server started) and one that appears with the
  same session, kind, headline and Yes/No (`asks`, a digest kept per pushed
  card) give a `clear` for the old id and, at once, the new one with
  `"quiet": true`, so it can still be answered and nobody hears it twice. The same
  question asked again while the server runs is a new notification;
- **in a burst** each card still gets its push, but only the first the relay
  accepts in 30 s per phone has a sound: the others carry `"quiet": true` in the
  sealed note and the phone shows them without one. A push that failed leaves
  the sound to the next one.

Off means the setting `notifications.app_push` says off. With no relay address,
or a `settings.json` that can't be parsed, nothing is sent and nothing is
marked: the phones keep what they had. A Live Activity stopped by a server
that does not send (another holds the lock, or it is off) leaves its end on
disk, and the sending server ends it.

The sealed note (`relay/CONTRACT.md` §3.3): `kind` (the relay kind), `badge` (the
one count every badge prints, `GET /api/decisions`' `count`), `thread` (the
session's name; absent for a card about no session), `quiet` (see above), and
`card`:

| Field | What |
|---|---|
| `id` | the card's answer id; the phone sends it back unchanged to `POST /api/mobile/cards/answer` (a `clear` carries the same id) |
| `session` | the session's name (or the card's subject when it is about no session) |
| `computer` | this computer's name |
| `headline` | the card's headline (cut to 300 characters; shorter if the note would not fit) |
| `look` | its Look at line, when it has one (dropped first if the note would not fit) |
| `yes` | the card's own Yes words, only when its Yes is one plain action, and on an answer-only phone only when that phone may press it (`core/phone_gate.py` `ANSWER_ONLY_CARD_OPS`) |
| `face_id` | with `yes`: the phone asks for Face ID before it (OD-70): a Yes that grants a permission (`k-permission`), ships (`k-ship`), pushes (`outward`) or spends (`careful`); never for a stop's "All good" |
| `outward`, `careful` | with `yes`: as the card's Yes says |
| `no` | the card's own No words, when its No is one plain action |
| `no_note` | with `no`: the No needs a note (the phone asks for words); never on an answer-only phone, whose No goes with a fixed note |

Nothing the card does not show goes in it. Which notify rule's `app` switch
governs each card kind (`notify_app.RULE_OF`):

| Rule | Card kinds |
|---|---|
| `needs_input` | permission, question, plan |
| `red_zone_blocked` | scope |
| `run_needs_you` | team_step |
| `budget_exceeded` | budget |
| `usage_limit` | account_switch |
| `flight_needs_you` | stop, verify_stop, paused, failed_stop |
| `unattended_failed` | scheduled_failure |
| `todo_review_ready` | review |
| `verify_needs_you` | verify |
| `followup_needs_you` | followup |
| `session_offline` | agent_closed, sign_in, couldnt_start |
| `helper_restarted` | memory |
| none: the app switch alone | setup, ship, ready_for_pr, branch_moved, checks, pr_checks, share_history, memory_move, device_takes, finish_line |

### Session budget (J5)

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/instances/{title}/budget` | The session's effective budget + current estimated cost |
| POST | `/api/instances/{title}/budget/raise` | Body `{limit, hours?, forever?}` — raise the budget for this session (unlocks a `budget_locked` send); emits `session.budget_raised`. For good when `hours` is left out or null, is exactly 0, or `forever: true`; otherwise it lasts `hours` (at most a year). 400 for a limit that is not a finite positive amount, or is past 100× the larger of the current budget and the spend (at least $1,000: `max` says the cap), and for hours that are not a finite number from 0 to 8760 |

### Terminals (WebSocket)

| Path | What you get |
|---|---|
| `WS /api/instances/{title}/terminal` | The **agent** terminal — attaches (or restarts) the session's tmux |
| `WS /api/instances/{title}/shell` | An interactive **shell** in the workspace (separate tmux `<name>_sh`, created on demand, `history-limit 100000`) |
| `GET /api/instances/{title}/history` | The full tmux scrollback as text (the UI's "Copy all") |
| `GET /api/instances/{title}/find?pane=agent\|shell` | `{"mode": "tmux" \| "scroll" \| "overlay"}` — how Ctrl+F searches the pane, by what its mouse wheel scrolls: `tmux` when the app leaves the mouse to tmux (copy-mode search), `scroll` when the app grabbed the mouse and scrolls itself, `overlay` for an alternate screen without the mouse (or no live session) — the UI's history view then |
| `POST /api/instances/{title}/find` | One in-place find step, body `{pane, query, op, case?, word?, regex?, near?, within?}` (match case, whole word, regular expression, and a proximity term that must be within `within` lines — 0 = same line; an invalid pattern answers `{"status": "error"}`) with `op` = `prepare` (build the index now — the UI sends it as the bar opens; a no-op in tmux mode) / `search` (fresh query, lands on the newest hit at or above the reader's view) / `older` / `newer` / `close` (back to live) / `cancel` (stop a running step, never queued behind it). `tmux` mode returns `{"mode", "total", "index"}` (tmux scrolls and paints the hits). `scroll` mode indexes the app's own scrollback (a briefly tall window, swept by PageUp/PageDown or measured wheel bursts, only rows that move with the content) and jumps: `{"mode": "scroll", "status": "found"\|"none"\|"ready"\|"cancelled"\|"error", "total", "index", "row", "col", "region"}` — `row`/`col` the current hit on the screen, `region` the rows that scroll (the UI paints hits there); `prepare` on an unchanged pane answers `"cached": true`. Hits carry `len` and `spans` (the hit and its proximity partner) for painting |

Protocol (shared by all terminal sockets, implemented in
`static/core/ws-xterm.js` / `core/terminal.py::pump_pty`):

- binary frames server→client: raw PTY bytes (feed to xterm.js)
- text frames client→server: `{"type":"resize","cols":C,"rows":R}`
- text frames server→client: `{"type":"error","message":…}` on spawn failure
- session terminals (`/terminal`, `/shell`) only — one keyboard per session
  ([people.md](people.md#owner-driver-viewers)): on attach and on every change
  of driver, `{"type":"driver","driving":bool,"driver":"<id>"|"",
  "driver_name"}`. A terminal whose person doesn't drive is **read-only**: its
  input is dropped and answered (at most every 3 s) with
  `{"type":"readonly","message":"<name> is driving — take control to type"}`,
  which the UI shows as one line over the terminal. The first person to
  attach to a session nobody drives takes the keyboard, and a keystroke while
  nobody drives takes it too. The terminal emulator's own replies to tmux's
  probes (cursor position, device attributes, OSC colours, focus reports —
  `core/terminal.py::is_terminal_reply`) always pass and are never presence.
  Old clients ignore both frames (they are JSON without `type: "error"`)
- the agent terminal (`/terminal`) only — scrolled back in tmux
  (`core/scroll_back.py`): on attach, after the pane's mouse input, and every
  2 s while it lasts, a change of tmux's scroll-back mode is sent as
  `{"type":"scroll","back":bool}` (the UI shows "Scrolled back · Back to
  live"). Typed input while scrolled back leaves the scroll-back first, then
  lands, first key included; a lone Escape only leaves; the arrows, Page
  Up/Down, Home and End move through it. `{"type":"live"}` from the client
  (Back to live) leaves it, from the terminal that drives only
- close codes: **4404** session gone, **4409** workspace not ready, **4423**
  session paused (agent terminal only: the agent is never relaunched for a
  paused session — Resume does that — preceded by an error frame with
  `paused: true`), **4424** session held offline after a crash (agent
  terminal only: nothing relaunches it until someone presses Start —
  `POST /api/instances/{title}/revive` — preceded by an error frame with
  `held: true` plus `held_offline`/`held_since`/`held_reason`), **4410**
  waiting (agent terminal only, not final — check again every ~5 s): an
  ordered worker before its turn, or a sleeper whose wake waits in the launch
  gate (the error frame carries `waiting_for_memory: true`; `POST
  /api/launch-gate/{title}/start` starts it anyway), **4500**
  spawn failure — clients stop reconnecting on 4404/4409/4423/4424,
  otherwise retry ~2.5 s
- auth close codes (any websocket, from the middleware): **4401**
  unauthenticated — the SPA/mobile head reload to the login page — also on
  an open socket, within 2 s of what it signed in with ending (a new access
  token, a new key for your computers, a Tailscale account no longer
  trusted, the sign-in turned on), whether or not anything is typed; **4403**
  cross-origin refusal — a hard refusal, not a login prompt (don't retry or
  re-prompt)

Detaching a socket never kills the tmux session.

## Workspaces, recently closed

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/recent?sizes=1` | The **Recently closed** page — closed sessions AND what is left on disk, in one list (this is what the UI reads; the two used to be separate dialogs). `{rows: [{id, source, title, branch, name, path, folder, repo, kind, worktree, in_place, provisioned, exists, reopenable, reopen_reason, tidied, held, in_trash, wiped, closed_at, mtime, last_used, size_bytes, active_session}], removed_notice, hidden: {protected, protected_names, protected_bytes, active, active_titles}, roots}`. `repo` is the project folder the work belongs to (the repository a worktree was cut from; `""` when the row's own directory is that folder). `source` is `closed` (a reopen target from the undo store, id = its entry id) or `disk` (a directory no closed entry accounts for, id = `disk:<path>`). `worktree` is true only for a directory git generated as a *linked* worktree; `last_used` is epoch seconds, the max of the dir's mtime and the worktree's own git index/HEAD/reflog. A deleted session's row (`wiped`) whose folder waits in Left over is `held` and counts in `exists`: Reopen brings it back from there (the page says "deleted · its folder is in Left over", and Reopen is its action). A put-away row (`tidied`) whose folder waits there is `held` too ("put away · its folder is in Left over"). `in_trash`: the folder went on from Left over to the Trash ("… · its folder is in the Trash"): a deleted row's Reopen stays greyed, saying to put it back from the Trash first; a put-away one reopens on a new folder made from its branch. `reopenable` false, with `reopen_reason` ("its folder and its branch are gone"): nothing left to reopen, since its folder can't come back (not there, not in Left over or the Trash, not made again from a put-away) and git cleanly says its branch is gone, locally and on every remote as last fetched (a `refs/remotes/<remote>/<branch>` copy is something to reopen; no network call); unsure (a repository that can't be read) is reopenable. `reopen_reason` "its folder and its project are gone": the repository folder is not there while the folder it was in is (so its disk is connected, and it isn't right under `/Volumes`, `/mnt`, `/media`): nothing to make a folder again from; a project whose parent folder is missing too (a disk not connected) is unsure, so reopenable, and a gone-project row is never taken off by the age rule below. A folder-and-branch row leaves the list on its own once a week old: one line in `removals.log` per row (its `closed_at` and why, never its title), and counted in `removed_notice` — `{count, at, words}` ("104 closed sessions with nothing left to reopen were removed from this list"; `at` the latest, epoch seconds), `null` when none — which the page shows once and then clears with `POST /api/recently-closed/removed-notice/seen`. A folder that is not there has no `size_bytes` (never "0 B"). The page's old week sweep (`POST /api/workspaces/prune-worktrees`) went: one age rule, Settings › Disk cleanup's, judges what can be put away. NOT rows, but counted in `hidden`: protected base clones / cache refreshers, and anything a **live** session is working in (that one is in the sidebar). `size_bytes` and `protected_bytes` are computed only with `?sizes=1` (a `du` per row) |
| GET | `/api/workspaces?sizes=1` | The raw disk listing (`/api/recent` is the filtered, annotated one the UI reads): `{workspaces: [{name, path, root, kind, worktree, gitdir, size_bytes, mtime, last_used, active_session}], roots}`; `kind` ∈ `base·refresher·pr·tmp·worktree·workspace` (`size_bytes` computed only with `?sizes=1`). **`last_used` is the max of the directory's mtime and the worktree's own git index / HEAD / reflog mtimes** — a directory whose root was merely touched is not thereby "used", and a worktree worked in through git shows it even when the root's mtime never moved. That definition is what `stale` and the sweep are computed from, so it is the number to reason about, not `mtime` |
| POST | `/api/workspaces/delete` | Body `{path}`. Must be under a managed root **and** a directory this server lists as a workspace — a flat child of a provisioning root, or a worktree leaf; a deeper path (e.g. inside a base clone) is refused, which is the "direct child" rule this row always claimed. Cache refreshers always protected. A base clone (`_base_*`) is deletable ONLY when nothing references it — no attached worktrees and no active session based on it; otherwise 400 naming the holders. Ends the active session on the dir first, through `end_session` (recorded in Recently closed; its children move up and are returned as `children`); **409** `{error: "folder in use", sessions}` and nothing changes when two or more live sessions share the dir. Prunes the stale registration from the repo named by the worktree's own `gitdir:` pointer (which is what makes it work for a *nested* worktree path). |
| GET | `/api/recently-closed` | `[{id, title, branch, folder, in_place, provisioned, closed_at, exists, reopenable, reopen_reason, wiped, in_trash, reason, branch_exists, repo, program, general}]` — `exists` counts a folder Reopen can bring back: there, put away, or a deleted session's waiting in Left over (`/api/recent`'s `held`), so the phone offers Reopen on it; `in_trash`, `reopenable` and `reopen_reason` as in `/api/recent`; `repo` is the repo the session worked in (`""` for a General one, then `general: true`) and `program` its agent command, so a deleted session's Decisions card can start a new one in the same place; `reason` is `""` for an ordinary close and `"workspace missing"` for a session the engine dropped at load because its folder and tmux were both gone (then `wiped: true`, and `branch_exists` says whether its branch is still in the repo; `/api/recent`'s closed rows carry the same three fields) — the undo store itself (Ctrl+Z / Ctrl+Shift+T and the Verify dialog's closed-session targets read this; the page reads `/api/recent`) |
| POST | `/api/recently-closed/removed-notice/seen` | The person saw `/api/recent`'s `removed_notice`: it goes, until the age rule takes more rows → `{ok, had}` |
| POST | `/api/recently-closed/{id}/reopen` | Recreate a session on its worktree. A put-away folder is brought back first. A folder that is simply gone (deleted by hand) is **made again from its branch** (`core/recently_closed.rebuild_folder`): a new worktree at the old path, or at the first free `<path>-2`, `-3`… when something else stands there (a folder with no `.git` is left untouched), on the local branch; with only a remote's copy (any remote, the ref as last fetched, no network) the local branch is made from it first. git's note of the missing folder is cleared for that path only (never a locked one). A General session's folder is made again empty. The answer then carries `rebuilt: {path, from, conversation: resumed\|fresh, words}`: `from` is the `<remote>/<branch>` it came from (`""` = the local branch); `conversation` says whether the agent picks up its conversation (same folder, or carried there by a provider that `carries_conversation`) or starts fresh. 410 with a plain sentence when there is nothing to make it from (no branch anywhere, the repository gone or unreadable, an in-place folder, the folder in the Trash or Left over); 409 its branch open in another folder or no free name; 507 the disk full |
| POST | `/api/recently-closed/{id}/forget` | Body `{wipe}` — drop the entry, optionally move the worktree whole to Left over (`core/holding`; nothing is deleted in place). **409** when a still-running session shares that directory (a copy and its origin keep one worktree); an in-place session's folder is the user's own repo and is never moved |

## Guard hooks

The person's own scripts run before a session is created, an agent is
launched or a prompt is sent (`core.user_guards`; protocol in
[extensions.md](extensions.md#1b-guard-hooks-can-refuse-or-rewrite-a-prompt)).
All three routes are owner-only (`auth.may_configure`, **403**
`{error}` otherwise); no MCP tool calls them.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/user-guards` | `{hooks: [{id, name, event, command, timeout, fail, enabled, last}], events, recent, defaults: {timeout, fail}}`. `last` is the hook's last run (kept across a restart in `user_guards_runs.json`; the ticket pipeline's runs included), `{at, event, title, result: allow\|deny\|failed, effect: allowed\|denied\|rewritten\|failed-open\|failed-closed, reason, ms, code, test}`, or null; `recent` the last 50 denials and failures (not test runs; the server's and the pipeline's), newest first, each with its `hook` name |
| PUT | `/api/user-guards` | `{hooks: [...]}` replaces the list (≤ 32; `event` and `command` required, `timeout` 0.5–60 default 5, `fail` `open`\|`closed` default `open`, `enabled` default true, `id` kept when valid). **400** `{error: "hook N: …"}` on the first invalid one, nothing saved. → the `GET` body |
| POST | `/api/user-guards/test` | `{id}` (a saved hook) or `{hook: {...}}` (one not saved yet): run it once on a sample event (`title: "guard-test"`, `source: "test"`, `test: true`, a sample prompt for `prompt.send` / `session.create`). Nothing is created, launched or sent. → `{result, effect, reason, code, ms, stdout, stderr, sent, prompt?}`; **404** unknown id, **400** invalid hook |

`POST /api/instances` runs `session.create` then `agent.launch` after the
name checks and before any folder, worktree or tmux session exists; a deny
is **403** `{"error": "Session refused by your guard hook “<name>”:
<reason>", "reason": "guard_denied", "guard": {"allowed": false, "event",
"hook", "reason"}}` (`"Agent launch refused …"` for `agent.launch`). A hook
that failed open adds `"guard": {"allowed": true, "warnings": [...]}` to the
202 body. `/send`: see [Send a message](#send-a-message--prompt-queue).
The same 403 shape answers `POST /api/instances/{title}/copy` (both events),
`POST /api/instances/{title}/resume` (`agent.launch`; nothing resumed),
`POST /api/intake/reopen` for a left-over folder (both events) and `POST
/api/instances/{title}/queue/send_now` (`prompt.send`; the item stays
queued; a rewrite adds `guard` to the answer as `/send` does). A relaunch
refused by `agent.launch` fails with "Agent launch refused by your guard hook
…" as its error wherever that relaunch reports one (Start, revive, wake,
the terminal); the queue drain's own refusal switches that queue off.
The Incoming work starts that answer 202 before the session is made (`POST
/api/tickets/start`, `/api/github/issues/start`, `/api/github/prs/review`,
`/api/epics/start`) report a refusal as their launch failure: `session.create_failed`
with the reason, the start's flight cancelled with it.

## Detected ports

Which TCP ports the processes in a session's tmux panes are listening on (a
dev server the agent started), `core.session_ports`. Linux reads
`/proc/net/tcp`; macOS runs one `lsof -nP -iTCP -sTCP:LISTEN`; Windows runs
one `netstat -ano`. With none of them, nothing is detected and rows carry
`listening: null`. `MINDFLOCK_DETECT_PORTS=0` turns it off.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/ports` | Every own session's ports at once (the bottom bar's ports item). Scanned on demand in one pass and reused for 30 s; nothing scans unless a client asks, and each scan logs one `session-ports: scanned …` line to the server log. → `{supported, source: "proc"\|"lsof"\|"netstat"\|"", at, ttl: 30, sessions: {title: [{port, loopback, proc}]}}` (only sessions with a port; a session started since the last scan shows up on the next one). Not on a guest link. |
| POST | `/api/session-ports/visible` | `{titles: [...]}` — the sessions this client shows right now (the web UI sends its rail rows when they change and every 10 s). Only those are scanned, in one background thread, at most every 5 s on Linux and every 30 s with `lsof` or `netstat`, until no client has named them for 30 s; titles that are not this server's own sessions are ignored. → `{supported, watching}` |

The ports ride `GET /api/instances` as each row's `listening`: `[{port,
loopback, proc}]`, lowest first, at most 12, or null (nobody showing the
session, not read yet, or nothing listening). `loopback` is true for a
socket bound to 127.0.0.1 / ::1 only. Never listed: a socket this server
process holds, the server's own port, and a socket held by processes of
more than one session.

## Disk cleanup (the worktree garbage collector)

What agents leave behind — worktrees, session clones, folders git forgot —
listed with what each holds, and the provably safe ones removed
(`web/core/worktree_gc.py` decides, `web/core/worktree_gc_driver.py` runs it;
`web/routes/cleanup.py`). Settings → **Disk cleanup** and `mindflock clean` read
these. An item is **safe** only when ALL hold: MindFlock made it (it lies under
`~/.mindflock/worktrees` or the provisioning workspace dir, or a creation record
names it); no session uses it (this server's, or any server's in `state.json` —
running, paused, sleeping), and no unfinished route, team-run task, queued prompt or queued
launch names it; nothing uncommitted (tracked changes, or untracked files that
aren't ignored); every commit is in a base branch or on a remote; it is not
locked; and it has been unused longer than `cleanup.after_days` (14). A
folder a session in Recently closed names is judged otherwise, by the one
function Left over's Folders list uses (`finished_tidy.may_put_away`, so the
two lists never disagree about one folder): it is safe once its wait is over
(a day after the close; an agent's session, 10 minutes) and nothing in it
would be lost, and its item carries `closed: {id, title}`; until the wait is
over it is `recent` with the reason "closed 3 hours ago: a closed session's
folder waits a day before it can be put away". Such a folder is put away
through the tidy (its Recently closed row stays, marked held, and Reopen
brings it back), never removed with its row; the background pass leaves it
to the tidy's own pass. *Merged*
covers ancestry; a squashed `main` (every file the branch has is in the base
as is); a squash or rebase merge — merging the branch into the base's tip
would change nothing — and, for a worktree whose unmerged commits are the ONE
thing keeping it, the same test at an older commit of the base's first-parent
history: the commit the squash or rebase put the work in, so a base that has
since rewritten the same lines (a CHANGELOG entry, on every later commit)
still counts it merged. That commit is looked for among the base's commits
patch-equal to the branch's own (`git rev-list --cherry-mark`), then those
touching the most of the branch's files; at most 8 tried, 200 branch commits
compared and 10 s per item, past which it is kept. The test itself is
byte-exact and reads only: the branch's changes since it forked (`git diff
--raw`), that commit's version of each path (`git ls-tree`), and a 3-way `git
merge-file` of the three blobs in a temp dir for a path it holds in a third
version — every path must come out as the commit's own; a deletion, mode
change, symlink or submodule must match exactly, a binary file or a conflict
fails. (`git merge-tree --write-tree` would answer it in one call, but even
with its writes sent to a scratch object dir it touches the mtimes of the
repository's own objects and packs.) Such an item also must have no stash
entry made on its branch. Last, a PR merged at this very HEAD. When git can't
tell, fails, or answers oddly, the item is kept. A safe item says why in
plain words (`safe_reason`, e.g. "its changes are already in main
(squash-merged)"). It keeps work that exists only in local commits.

**Agents' leftovers and the disk ledger** (`web/core/disk_ledger.py`). The
same report also lists what sessions' agents leave outside MindFlock's own
folders, as items of four more kinds: `scratch` (Claude Code's temp dir,
`$TMPDIR/claude-<uid>/s/<id>` scratchpads and `$TMPDIR/claude-<uid>/<cwd
slug>` task output), `preview` (`scripts/preview.py` sandboxes `$TMPDIR/mfpv-*`
and run folders `$XDG_RUNTIME_DIR/mindflock-preview*`), `tmp_clone` (a git
clone directly in `$TMPDIR`) and `gitnexus` (a GitNexus index, from
`~/.gitnexus/registry.json`, whose checkout is gone). Only this process's own
`$TMPDIR` is looked at, so a sandboxed server never sees the machine's real
one; `MINDFLOCK_DISK_LEDGER=0` turns the kinds off. Such an item is **safe**
when no session folder around it, live process or live preview uses it; no
report item lies inside it; no git checkout inside it has uncommitted or
untracked files, commits on no remote, or a stash (a preview sandbox's seeded
fixture repositories — no remote, or only remotes inside the same sandbox —
don't count); a walk of it (20 s, 200,000 entries) finished; and its newest
file is older than `after_days` (a preview: 1 h; an orphaned index: no age).
An agent's own **worktree** — under `<repo>/.claude/worktrees/` (Claude
Code's Agent tool), or one the ledger saw appear while exactly one session ran
— is no longer "not ours" (`agent: true`): it is collected by the worktree
rules, but only once its branch is **merged** (blocker `not_merged`: pushed
is not enough), and its branch is kept. **Live processes** keep any item,
worktrees included: one read of `/proc` per scan (this user's processes, not
the server) — a working directory, an open file, a path in the arguments or
environment inside the folder → `in_use: "process 4711 (node) is running in
it"`; a preview run whose `lock` is held (`/proc/locks`) or whose recorded
server or supervisor is alive keeps itself and the sandbox it names. Every
item now also carries `agent`, `category` (`worktree`·`agent_worktree`·
`clone`·`orphan`·`other_worktree` or the four kinds) and `owner_how` — how
`session` was found: `session` (MindFlock's own record), `inside` (in a
session's folder), `slug` (Claude's per-folder temp name of a session's
folder), `process` (a live process whose working directory or port block,
`MINDFLOCK_PORT_BASE` in `ports.json`, is a session's), `window` (first seen
while only that session ran), `ledger` (remembered). `summary` adds
`agent_count`/`agent_bytes` (and `other_*` no longer counts them). The report
adds `ledger: {by_kind: [{key, count, bytes, safe_count, safe_bytes,
person_count, in_use_count}], by_session: [same, key = title, "" = not tied],
inside: [{key: node_modules·pytest_cache·gitnexus_inside, count, bytes}]
(folders inside the items, which go with them), next_pass: {count, bytes},
needs_person: {count, bytes}, log: [{at, path, kind, category, session,
bytes, by: auto·person}] (newest first, 50), freed_total, next_pass_at}` —
bytes count every file once however many items hard-link it, `null` while one
is unmeasured. The ledger file `~/.mindflock/disk_ledger.json` keeps every
path seen (kind, session, how, first/last seen, size, verdict, when it went;
a gone one is forgotten after 30 days), the sessions' live windows (snapshots
on every scan and 5 s after `session.created` / `session.deleted`) and the
last 300 removals. A renamed session keeps its entries and window (`core.rename`
registers it); a log row keeps the name it was removed under. Collection removes a safe one with an fd-relative delete
strictly under those roots (never a symlink, a mount point or another
filesystem), re-checked first; GitNexus registry entries whose checkout and
index are both gone and that lay in a cleaned place are dropped. On request
(`/api/cleanup/remove`) one that is only recent goes after `confirm`; one
that holds work is refused (**422**), never saved and deleted.
**General folders** (`~/.mindflock/general/<title>`, a General session's own
folder) are not report items. In `auto` mode only, each pass also removes the
ones no session owns: not a live session's (any status, any server's
`state.json`) and not a Recently closed one's younger than
`cleanup.after_days`, and untouched (newest mtime inside) for that long. A
pass's result carries `general_removed`. In `ask` and `off` modes they stay,
since the files in them are the person's.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/cleanup?refresh=1` | The last report — `{items, summary: {count, bytes, other_count, other_bytes, safe_count, safe_bytes, unchecked_count, unchecked_bytes, by_state}, bases, sizing, scanned_at, scanning, progress, settings: {mode, after_days}, worktrees_root, kept_dir, last_collect}` — never blocking: it starts a fresh scan (git, then sizes, off the event loop) when the last is older than 10 min or on `refresh`, and says `scanning: true` until it lands (`items` is `null` before the first; `progress: {phase: fetch·check·size, done, total}` while it runs). A scan publishes the classified list as soon as it has it, with the sizes the size cache knows (`sizing: true`, an unknown size `null`), then the final report once the rest is measured. Before classifying, it fetches each involved repository's base branches once — exactly the `refs/remotes/origin/<base>` the classifier compares against: `git fetch --no-tags --no-prune --no-write-fetch-head --no-auto-maintenance origin +refs/heads/<base>:refs/remotes/origin/<base>…`, hooks and auto-gc off, `GIT_TERMINAL_PROMPT=0`, no askpass, ssh in batch mode, 20 s, at most every 15 min per repository (the stamp is `~/.mindflock/worktree_gc_fetch.json`); never a local branch, an index or a working tree. `bases`: per repository `{repo, names, status: fetched·recent·failed·skipped·no_remote·no_base, error, last_fetched, stale}`; a failed fetch changes nothing and the scan goes on with the refs it has — `stale` (couldn't be refreshed and older than an hour) adds to an unmerged item's reason how old its base is and that it may be merged since (`base_stale` on the item). Local and `origin/` bases are both compared, so a local `staging` that lags `origin/staging` hides nothing. `fetch=0` skips the fetch (`mindflock clean --no-fetch`), `size=0` measures nothing (cached sizes only). Each item: `{id, path, name, kind: worktree·clone·orphan, repo, branch, head, state: safe·recent·holds_work·unchecked·in_use·not_ours·missing·unknown, unchecked_why (an orphan's: unregistered·repo_gone·gitdir_gone·no_git·own_repo·clone_tmp), safe, ours, in_use, merged: ""·ancestor·content·pr, merged_into, merged_how: ""·squash·rebase (content found at an older base commit), merged_at (that commit), safe_reason, kept: [reasons], tracked_changes, untracked_files, unsaved_commits, stashes, size_bytes, free_bytes, nested, last_used, session, locked, detached, closed?}` (`closed`: `{id, title}` of the Recently closed row that names the folder, when one does: see above). A repository's main checkout, base clones and cache refreshers are never items. `count`/`bytes` are what MindFlock made; `other_*` the worktrees of the same repos it did not make (listed, never removed); `safe_bytes` is what collecting would actually FREE: the sum of the safe items' `free_bytes` — files nothing else hard-links (a checkout's `.venv` is mostly hard links into uv's cache, which stay allocated while the cache holds them; one measured worktree was 10.1 GB on disk and freed 1.7 GB). Sizes come from one `find -xdev` walk per item (`size_bytes` = what `du -x` of the folder says, a file linked twice inside it once; `free_bytes` = its regular files nothing else links), kept in `~/.mindflock/worktree_gc_sizes.json` until the folder shows a change (its last use, its own or a top-level folder's mtime, the items nested in it) or 12 hours pass. The byte totals count every file once, however many items hard-link it (uv and pnpm caches): each item's unshared bytes plus the union of the shared files the items link — the walk records which, by device and inode, so the union stays exact for sizes from the cache — and are `null` while an item is unmeasured, never a per-item sum. An item's own `size_bytes` leaves out the items nested in it (`nested`), which also keep it. `last_used` is the newest HEAD-reflog entry, the creation record or a session record — never a folder or index mtime, which reads move. Every probe runs with `GIT_OPTIONAL_LOCKS=0`: a scan writes nothing to any repository |
| POST | `/api/cleanup/collect` | Remove every safe item now, each re-classified immediately before (a session that started on one since keeps it): a worktree with plain `git worktree remove` (never `--force`), a clone moved whole to the holding folder (Left over); the local branch is deleted only when it is merged (not merely pushed) and MindFlock cut it. A folder a Recently closed row names is put away through the tidy instead (`finished_tidy_driver.remove_ready`, judged again): its row stays, marked held. For the others it drops their Claude trust entries and editor windows, and the empty branch-slug dirs left behind Then the safe agents' leftovers (see above), and stale GitNexus registry entries; every removal goes into the ledger's log (`by: person`; the background pass logs `auto`) → `{ok, removed: [{path, kind, category, session, branch, merged, freed_bytes}], skipped: [{path, reason}], branches_deleted, freed_bytes, tidied, registry_pruned}`. **Owner only** (**403**) |
| GET | `/api/cleanup/inspect?id=` | A look inside one item of the last report whose files can't be checked (`kind: orphan`, `state: unchecked`), re-classified first; reads only, on request (a scan never walks a folder's files) → `{ok, item: {id, path, name, kind, state, kept, unchecked_why}, facts}`. `facts`: `{path, name, files, dirs, bytes (apparent), size_bytes (the listing's), newest, newest_file, newest_work, work_files, work_bytes, dependency_files, dependency_bytes, git_files, symlinks, mounts, complete, top: [{name, dir, kind: work·dependency·git, files, bytes}] (20 biggest), top_more, work_sample: [{path, bytes, mtime}] (15 newest), git: {dot: file·dir·link·none, gitdir, gitdir_exists, repo, repo_exists, branch, branch_ref, tried, compare, notes}, verdict, safe, summary: [sentences], inspected_at}` — one walk (60 s at most; `complete: false` past it), never following a symlink nor entering another filesystem (`mounts`). Files under `node_modules`, `.venv`, `venv`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox`, `.cache`, `.next`, `.vite`, `.turbo`, `dist`, `build`, `target`, `coverage`, `*.egg-info` (and the like) and `*.pyc` are dependencies/caches, not work. When the repository still has the branch it was on (the creation record's or session record's branch, else the folder name without its `_<hex>`, also as the start of ONE longer local branch; local first, then `<remote>/<branch>`), `compare` is `{ref, changed_count, missing_count, extra_count, extra_dependency, changed, missing, extra}` (10 paths each): `git read-tree` of that branch into a throwaway index with `GIT_DIR` = the repository and `GIT_WORK_TREE` = the folder, `update-index --refresh`, `diff-files` and `ls-files --others --exclude-standard`, with no global or system config (no filter driver runs, no personal ignore hides a file) and fsmonitor, untracked cache, split index and hooks off — nothing is written to the repository. `verdict`: `matches` (exactly), `within` (nothing that isn't on the branch; it lacks some of its files), `no_work` (no file that looks like work), `differs`, `own_repo` (a `.git` folder) or `unknown`; `safe` = matches·within·no_work with a finished walk and no mount inside. **404** when the id isn't in the last report or the folder is gone, **422** for an item whose files can be checked, **400** without an id. **Owner only** |
| POST | `/api/cleanup/remove` | Body `{id, confirm, even_unchecked?}` — one item of the last report, re-classified first. An item with `closed` is the person's Put away of that closed session's folder (`kept_work.put_away`: whole, its work as it is; refused while something uses it) → `{ok, held: true, item}` or `{ok: false, error}`; its row stays and Reopen brings it back. A safe item goes as above. Anything else needs `confirm: true` (**409** `{needs_confirm: true, error}` without it) and its work is saved FIRST in a new folder under `~/.mindflock/kept-work/`: `changes.patch` (tracked + untracked, binary-safe — `git apply --index` it on the branch), `commits.bundle` for a clone's unpushed commits and stash, a `mindflock-kept/<name>-<time>` branch for a detached HEAD's unmerged commits, and `info.json`; an unmerged branch is never deleted; if saving fails nothing is removed. A folder whose files can't be checked (`kind: orphan`, `state: unchecked`) can't be saved: it is looked inside first (as `/api/cleanup/inspect`) and goes at once when nothing in it could be lost (`safe`), else only with `even_unchecked: true` (exactly `true`) — **409** `{needs_confirm: true, unchecked: true, facts, error}` without it, whatever `confirm` says. It is moved whole to the holding folder (Left over: Put back brings it back, Move to Trash there sends it to your Trash) → `{ok, held: true, permanent: false, verdict, deleted: {files, work_files, bytes}}` (`deleted` counts what moved), and only when it lies strictly inside the worktrees root or a session-clone root (symlinks resolved) and MindFlock made it; never a symlink, a mount point or a folder on another filesystem than its parent, one git still knows as a worktree, one holding other worktree folders (`<name>_<hex>`) or another checkout, or one with a filesystem mounted inside; the deletion is fd-relative, removes a symlink as a link without following it, and never enters another filesystem (`-xdev`; what it can't delete is left and said). Collection — the button, `--collect`, the background pass — never removes one. Never removed, even confirmed: anything in use, a locked worktree, a folder with another git checkout inside it (git would delete an ignored one with it) → `{ok, saved: {dir, patch, bundle, kept_branch}, branch_deleted, item}`. **404** when the id isn't in the last report, **422** `{error}` when git refused, **400** without an id. **Owner only** |
| POST | `/api/cleanup/settings` | Body `{mode?: "auto"\|"ask"\|"off", after_days?: 1..3650}` → `{mode, after_days}` (`cleanup.*` in settings.json). **Owner only**; **400** for any other value; **409** when settings.json can't be read |
| POST | `/api/cleanup/dismiss` | Body `{id, undo?}` — "ignore this one": the item of the last report is marked `dismissed`, gets the `dismissed` blocker, and is neither offered nor collected until its **fingerprint** changes (HEAD, branch, uncommitted/untracked/unpushed/stash counts, merged-ness, locked, at-risk files, kept reasons — not age or size); `undo: true` shows it again → `{ok, dismissed}`. **Owner only**; **400** without `id`, **404** for an id not in the last report |
| GET | `/api/cleanup/finished` | Finished work's folders (`core/finished_tidy_driver`): `{offer: ""|"shown"|"cleared"|"not_now", mode, backlog: {count, bytes, items: [{id, title, path, bytes}], kept: [{title, path, why}]}, clearing: {running, done, total, bytes, tidied}, line}` — `backlog` is what was closed before this version and could go now; `line` the one progress line of a Clear it. `?refresh=1` measures again |
| POST | `/api/cleanup/finished/clear` | Clear it: tidy the whole backlog in the background, each folder re-checked right before → `{ok, started}` (`started: false` while one runs). **Owner only** |
| POST | `/api/cleanup/finished/not-now` | Put the one offer away → `{ok}`. **Owner only** |

Every item also carries `blockers` (closed codes, index for index with
`kept`: `not_ours`, `in_use`, `locked`, `nested`, `missing`, `unchecked`,
`status_unreadable`, `uncommitted`, `untracked`, `unpushed_commits`, `stash`,
`unknown`, `recent`, `ignored_files`, `dismissed`), `reasons` (what speaks for
removing it: `merged`, `squash_merged`, `rebase_merged`, `content_in_base`,
`pr_merged`, `pushed`, `clean`, `idle`) and, when its worktree holds
gitignored files that exist nowhere else, `at_risk: {files (first 20, .env*
first), count, bytes, complete}` — dependencies, caches, build output, logs,
MindFlock's `.mindflock_*` files and files byte-identical in the main checkout
don't count. A person's removal (collect from Settings or `--collect`,
remove) copies them to `~/.mindflock/kept-work/<stamp>_<name>/ignored/`
with `ignored-files.txt` first (`saved_ignored` on a collected entry,
`saved.ignored` on a removed one); over 50 MB, or a check that didn't finish,
keeps the item (`ignored_files`). The automatic pass and the ticket re-run
reclaim never remove such an item: it stays, offered. A worktree whose
folder is merely missing is never forgotten (**409** with the reason).

## Setup trust (`/api/setup-trust`)

The commands a repository's `.mindflock.toml` asks MindFlock to run
(`setup_commands`, `check_command`) and a provisioned workspace's
`auto_fix_precommit_hook.py` (both provisioning paths: a session's and ticket
intake's) run only once a person approved the SHA-256 of their exact text for
that repository (`web/core/setup_trust.py`; [configuration.md](configuration.md)
"Trust"). So does a dependency install whose tree isn't trusted as it is
(kind `install`: someone else's pull request, or a branch whose manifests,
lock files or package-manager settings differ from what you installed —
configuration.md "Trust: installs"); its text is the commands plus each
deciding file's blob id, and `why` is the one sentence that says what waits
and why (also its `summary`). Kind `folder` asks "Is the code in <folder>
yours?" when the marks can't settle it (the trust record was lost, or a
pull request review from before the marks): approving it clears the doubt
for that folder for good and resumes its waiting setup. `text` and `why`
show every control character of the tree escaped (a command with a newline
in it is a JSON string), so a line can't be faked or hidden; the hash is of
the stored text. Kind `command` is a command MindFlock would run by itself
in a folder whose code isn't the person's: a route's Command, Test or
Preview stop (approving starts the parked stop again; declining cancels the
route — docs/flights.md "Someone else's code"), a schedule's precheck or
ticket intake's setup (approving lets the next due run go ahead). Its
`text` is the command plus the folder's git tree, so the approval covers
exactly that code. A waiting request: `{id, repo, kind:
"setup"|"check"|"script"|"install"|"agent"|"folder"|"command", hash, text,
first_seen, sessions, summary, why, session, folder, program, whose,
routes}`: `session` the first session that waits on it (`""` when only a
folder does), `folder` where it would run, `program` the agent an `agent`
request would start, `whose` whose pull request the code is when MindFlock
knows ("pull request #7 is by alice, not you"), `routes` the route stops
parked on it (`[{session, flight, step}]`). The same object is the
setup/check status's `approval` while its `state` is `"approval"`, and each
row of `GET /api/instances` carries `approval: {id, kind}` (or `null`): the
request that session waits on, of any kind. Event:
`session.setup_approval` (`session` = the waiting session, `new`:
`waiting` | `approved` | `declined`, `data` = the request).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/setup-trust` | `{pending: [request…], approvals: {repo: {kind: [{hash, text, at, how: "approved"\|"migrated", by}]}}}` |
| POST | `/api/setup-trust/approve` | Body `{id, hash}` — approve the text you were shown (the hash must match), remember it, close its To-do, and run what waited in every session that waited → `{ok, request, resumed, said?}` (`said`, for a setup, check or script: what happened, with the project's name — "acme-api setup is running", or "acme-api setup is approved" when nothing resumed; a Needs you answer passes it on). A session whose folder no longer holds the approved content is not resumed (it is left out of `resumed`) and a new request asks for what is there now. **Person only** (`auth.may_configure`: never a relayed or guest caller; no MCP tool reaches it) → **403**; **400** without both fields, **404** for an unknown id or a hash that no longer matches |
| POST | `/api/setup-trust/decline` | Body `{id}` — run nothing: setup ends `declined` (prompts no longer held), a check reads `failed` with `declined: true`; the same text asks again next time. Body `{id, session}` takes only that session's wait off (a route's **Skip this stop**): the request stays for the others, and goes once none waits → `{ok, declined: [], withdrawn}`. **Person only** |
| POST | `/api/setup-trust/forget` | Body `{repo, kind?, hash?}` — drop remembered approvals (all of a repo, a kind, or one text) → `{ok, forgotten}`. **Person only** |

**The card.** Each open request is one Needs you card of kind `setup`
(`GET /api/decisions`), the same on the desktop's Needs you, the session's
pane, the corner card, the phone (`/m`) and `mindflock answer`:

| Kind | Headline | Yes · No |
|---|---|---|
| `setup` / `check` / `script` | "<repo> wants to run its setup commands" / "its check" / "its script" | Approve and run · Don't run |
| `install` | "Install dependencies for <session>?" | Install · Don't install |
| `agent` | "Start <agent> in <folder>?" (Yes says it follows the settings files found there) | Start · Don't start |
| `folder` | "Is the code in <folder> yours?" | Yes, it's mine · No |
| `command` | "Run <command> in <session>?" | Run · Don't run (on a route: it stops the route, and **Skip this stop** is offered) |

`look_at` is the request's `why` (plus whose pull request it is, when
known). The exact text is the fold **What would run** (`folds[]` entry `{id:
"text", title, body, exact: true}`): whole, never trimmed, with its control
characters already escaped by the server; clients show it as text only.
Each No's effect says what happens and how to be asked again. The card
carries `trust: {id, hash, kind, changed_line}`; every answer through
`POST /api/decisions/{id}/{op}` sends `{hash}` (above). Its Yes is
`careful`: no key answers it, a notification never offers it, and an
answer-only phone may press only No, Skip this stop or Open session. A
changed text is a new request with a new id, so an answer to the old card
is **404** `gone`. A route stop whose folder couldn't be read has no Yes:
its `trust` is `{id: "", no_approve}` and `look_at` says why (Skip this stop,
or Stop the route). The row, the tile and the phone say **Waits for your
approval** for a session that waits (`words.json` `waits.approval`); so does
a schedule whose precheck waits, and a follow-up whose command check is
held. Who may answer: the route, and the decisions route that calls it,
refuse relayed and guest callers (`auth.may_configure`), and no MCP tool
reaches either.

## Feedback (`/api/feedback`)

Report a problem or an idea about MindFlock itself
(`backend/web/core/feedback.py`, `routes/feedback.py`). Owner only, on this
device: a guest link and a request another MindFlock relayed get 403.

- `GET /api/feedback` → `{repo, about, drafts, signed_in, login}`. `about`
  is the one line MindFlock would add to a report (version and operating
  system); `login` the GitHub account it would be filed as; `drafts` the
  reports agents drafted, newest first (`{id, title, body, kind, session,
  created, removed}`).
- `POST /api/feedback/drafts` `{title, body, kind?, session?}` → 201 the
  draft (the MCP's `report_issue`). Stored scrubbed in `<mindflock
  home>/feedback_drafts.json` (at most 20; the same title replaces the older
  draft). Emits `feedback.draft` (`{id, title, kind}`). Sends nothing.
- `DELETE /api/feedback/drafts/{id}` → `{ok}`; 404 when it is already gone.
- `POST /api/feedback/send` `{title, body, kind?, include_about?,
  draft_id?}` → `{ok, via: "github", url, number}` when GitHub took the
  issue (the draft is removed), or `{ok, via: "browser", url, why}`: a
  pre-filled `issues/new` link to open, when MindFlock has no GitHub sign-in
  or GitHub refused it. `kind` is `bug`, `idea` or `feedback`; a body with no
  title uses its first line. 400 when both are empty. Keys and tokens are
  replaced with `[removed]` before anything is sent.

## Report a problem (`/api/help/report`)

Help › Report a problem… (`backend/web/core/diagnostics.py`,
`routes/help_report.py`; SPEC §5.7). Owner only, on this device, like
Feedback. Nothing here sends anything off the machine: the app opens the
pre-filled GitHub page in the browser (the person presses Create there), or
the report is written to a file. Every text is cleaned on the server first:
tokens and keys of every common shape, passwords, e-mail addresses (`<email>`),
the home folder (`~`) and other users' folders, and the person's session
names, branches and tasks (`<session>`). A log line is cut at 300 characters.

- `GET /api/help/report` → `{log: {text, lines, removed}, versions, repo}`:
  the last 200 lines of `mindflock.log`, cleaned, and the versions line
  (`["MindFlock 1.0.0", "macOS 15.1", "Claude Code 2.1.3"]`: the default
  agent and every agent a session runs, at most four).
- `POST /api/help/report/compose` `{what, log?, versions?, screenshot?}` →
  `{title, body, url, full, removed, log_lines, log_lines_in_link,
  screenshot_name}`. `url` is the `issues/new` link; when the log does not
  fit a link its OLDEST lines are left out and the body says how many.
  `full` is the whole body. 400 when `what` is empty.
- `POST /api/help/report/save` `{what, log?, versions?, screenshot?: base64
  PNG}` → `{path, screenshot}`: the full report as
  `~/Downloads/mindflock-report-<time>.md` (or `<mindflock home>/reports/`),
  the screenshot beside it; paths written with `~`.
- `POST /api/help/report/screenshot` `{png, name}` → `{path}`: the window's
  picture under the name compose gave, to drag into the issue by hand.

## Help (`/api/help`)

Ask how something works (`backend/web/core/help_ask.py`, `routes/help.py`):
a question about MindFlock typed into the sidebar's ? Help box, answered from
the parts of `docs/*.md` written for people using MindFlock (the list in
`core/help_docs.py`, which names every doc). Owner only: a guest link gets 403 (and the guest middleware's
allow-list has no `/api/help` path, so its question never reaches the route).

- `POST /api/help/ask` `{question, places?: [{id, label}]}` → `{text, found,
  source: {doc, heading, path, excerpt} | null, model, pointers: [id],
  limited}`. The passages are voice help's (`core.voice_help.search`, the
  same BM25 index) read 16 deep and re-ranked for a reader: a builder's
  section (a round's contract, as-built notes, CSS classes, a heading naming
  a source file, or a passage opening "Round N …") scores ×0.45, `cli.md` and
  `peer-link.md` ×0.6, `devices-anywhere.md` ×0.7, and a passage scoring
  under 3 or holding under half of the question's weight (each word but a
  bare number weighted by its rarity in the docs) is dropped — so a question
  that only brushes the docs finds nothing. The best four go to the same ONE
  model call voice help makes (`claude --model claude-haiku-5-5 -p`, MCP
  stripped, the neutral one-shot dir, 20 s), told to answer in at most
  four short sentences or numbered steps (backticks only around a control's
  exact name) or say *I don't know*, and — when `places` were sent — to end
  with `PLACES: id, id` naming up to three of them. `pointers` are only ids
  from the request's `places` (well-formed ones: `[a-z0-9._:-]`, at most 64
  characters, labels cut to 90, at most 160 places); every other id is
  dropped. `model` false (the model missing, failing, timing out, saying
  nothing, never under pytest): `text` is the best passage's first two
  sentences, links and bold off, inline code kept, a sentence or parenthesis
  that is mostly code left out. More than 8 model calls in 60 s, or 2 at
  once: the same docs-only answer with `limited: true`. Nothing matching →
  `found: false`, "The MindFlock docs don't cover that."; the model saying it
  doesn't know → `found: false`, "The MindFlock docs don't say." (`source`
  null both); no docs folder → "The MindFlock docs aren't on this computer…".
  Worded answers are kept per question and place list (64 per process).
  **400** without a non-empty string `question` (cut to 400 characters).
  `POST /api/voice/help` is unchanged.

## Paths in the person's words (core.paste_paths)

Every request of the app's own pages carries `X-MindFlock-Person: 1` (the
MCP, the CLI and agents' messages never do). On such a request, words for a
session — `POST /api/instances/{t}/send` (not `enter`, not voice/dictation),
`/queue` (`text`, `texts`), `/queue/edit`, `/answer` (`text`), and a create's
`prompt` (also `POST /api/devices/{d}/fwd/api/instances`) — are looked at for
paths (only when they look like one: `~/`, `/a/b`, `C:\`, `\\server`,
`file://`; text over 16 KB never):

* **The session runs on another computer** (`<device>::<title>`, through the
  device proxy): a regular file named by a path HERE is put in Shared files
  (a path that already is a shared file keeps its code), carried to that
  computer's inbox (`/api/transfers`, there since 0.24.2) and the path in the
  forwarded words is replaced by its path THERE, written the way it was typed
  (quoted, escaped, bare). Words that are nothing but paths send any regular
  file; a path inside other words only a shared file, a shown file (picture,
  PDF, document, archive, audio, video: `SHOWN_EXT`) or a file outside every
  git checkout and system folder — else it is forwarded as typed, no note. A
  file sent alone from a checkout of the repository the target session works
  in (same origin or project name, from that computer's session list) gets
  "… is a copy; the agent has its own in <repo>". A shared file's path that is not here is fetched
  from the one other computer that offers that code under that name, then
  carried. Other paths are forwarded as typed.
* **The session runs here:** words stay as typed, except a shared file's
  path from another computer (fetched here, replaced by the copy's path).
* **Never copied:** a secret-looking name or folder (the device transfer's
  filter; a link is judged by what it leads to too), a folder, anything but
  a regular file, a file over `hub.item_mb`. Those stay as typed.

For a session on another computer a shared-file **code** (`file:k7m2`) is
treated the same way: expanded here, its file carried, the path there in the
expanded line. The top box (`POST /api/dispatch`) keeps codes out of its
split (core.route_codes): a code is no topic word and never cut; it goes back
into the piece it stood in or next to (all pieces when unclear; a message of
codes only is one held piece, "Only a picture or file, no words: where should
it go?"). A new session's first prompt has its codes expanded as it is
created (core.session_create), and a ticket's session gets the codes on its
queue.

The answer carries `paste_note` (one line: what was carried, what was not and
why, "That file isn't on laptop" for a path that is nowhere for a session
here) and `paste_sent` (`[{name, id, path}]`, `path` being where it is
there). A copy that fails sends nothing: **409/502** `{"error": "Nothing was
sent: …", "paste_failed": true}`, and what the request had put in Shared
files is taken out again. Guests, requests another MindFlock relayed,
shared-folder (peer) sessions and callers this computer does not lend its
device credential for are never looked at.

## Shared files (`/api/hub`)

Shared files (internally "the hub": `core/hub.py`, routes in
`routes/hub.py`): files, pictures and text snippets every session on this
device can use, under `<mindflock home>/hub/<id>/<name>`. The paths, the
`hub.json` list, the `hub.changed` event and the settings keep the first
name, so clients and agents of every version keep working; only what people
read changed. An item is `{id, ref ("file:k7m2"), name, kind
(image|text|file), mime (only for an allow-listed image: png, jpeg, gif,
webp — sniffed from its bytes), size, sha256, by (you|phone|session|device),
by_name, added, used, note, pinned, textual, preview (first 400 characters of
text), path, expires (null when pinned), local_only, secret (added although
its name looks like one, confirmed), origin? ({device, name, id, sha256,
fetched} — fetched from another of your devices)}`. Every refusal is
`{error, code}` with the next step in the sentence.

**Who.** The owner's gate like the rest of the API. A guest link never
reaches it (the auth middleware's allow-list has no `/api/hub` path and no
`hub` session sub-route; the routes check again: **403** `guest`), nor does a
request another MindFlock relayed (**403** `remote` — each device has its own
hub; these are not on the `fwd/` allow-list — only the three "offered" GETs
below are, and they answer ONLY another of your devices), nor a shared-folder
(peer) session (**409** `peer_share`). `hub.changed` events (`{count}`) never
reach a guest.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/hub` | `{items (newest first), used, count, quota, max_items, item_bytes, keep_days, root}` |
| POST | `/api/hub/items?name=&note=&source=you\|phone&secret_ok=0\|1` | Add a file: the raw bytes are the body, `Content-Length` required (**411**). **201** the item. Refused: over `hub.item_mb` **413** `too_large`; over the quota or `hub.max_items` **507** `hub_full`; an empty body **400** `empty`; a name the transfer filter calls a secret or never-sent **403** `secret` / `never_shared` with `can_confirm: true` (send again with `secret_ok=1`); an upload shorter than declared **400** `incomplete`. The name is cleaned (`clean_name`: the last part of a path, no control/bidi/invisible or Windows-illegal characters, no leading dots, no trailing dots/spaces, no reserved Windows name, ≤ 120 characters) |
| POST | `/api/hub/text` | `{text, name?, note?, source?}` → **201** a snippet (≤ 1 MB, named from its first words) |
| GET | `/api/hub/items/{id}` | One item (`id`, `file:id` or the first `hub:id`); a removed or expired one **410** `removed`, none **404** `not_found` |
| GET | `/api/hub/items/{id}/raw?download=1` | Its bytes. Only an allow-listed image is served with its own type, `inline`; everything else (SVG, HTML, scripts, PDFs, text) is `application/octet-stream` as an `attachment`. Always `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, `Cross-Origin-Resource-Policy: same-origin`, an `ETag` of its SHA-256 and `Cache-Control: private, no-cache` — revalidated every time (**304** while unchanged), so a removed item is **410**, never a cached copy |
| GET | `/api/hub/items/{id}/text` | `{text, truncated}` of a snippet or text file (**415** `not_text`) |
| PATCH | `/api/hub/items/{id}` | `{name?, note?, pinned?, local_only?}`; a rename moves the file inside its own folder (the reference never changes); `local_only: true` keeps it on this device (never offered to your other devices) |
| DELETE | `/api/hub/items/{id}` | Remove (kept 10 minutes for Undo) → `{ok, id, ref, undo_s}`. `?unless_used=1` (a composer's chip ✕): kept, `{ok, id, kept: true}`, while words still waiting name it — a prompt queue, an idea, a reminder, a scheduled task's prompt, a top-box piece not sent yet (core.hub_holds; the same set the expiry never removes) |
| POST | `/api/hub/items/{id}/restore` | Undo a remove |
| POST | `/api/hub/clear` | Disk cleanup: remove every unpinned item → `{removed, freed}` |
| POST | `/api/hub/batch` | Several items in ONE request (the app's selection bar): `{action, ids, session?}` — `action` is `pin`, `unpin`, `remove`, `restore` (Undo of a batch remove), `fetch` (bring other devices' items here: `{ok, item, already}` each) or `copy` (needs `session`: each item is saved in that session's folder at `hub/<name>` or the next free path beside it, never over a file, through the same checks as `copy-to`; a shared-folder session **409**). `ids` are 1–1000 codes (`file:id`, `hub:id` or `id`). Each item is checked exactly as its one-item route checks it and answered on its own — never all-or-nothing, never a silent skip: **200** `{action, results: [{id, ref, ok: true, item? / path?, wanted?, undo_s?} \| {id, ok: false, error, code}], done, failed}`, in the order asked, a repeated id once. pin/unpin/remove/restore change the list under one lock with one write and one `hub.changed`. `ids` may name another device's item (`file@mac-mini:k7m2`): `copy` and `fetch` bring it here first (each answered on its own — `secret`, `device_offline`, `too_large` …); pin/unpin/remove/restore of one is **`read_only`** (it lives on that device). A malformed request **400** `bad_request` |
| POST | `/api/hub/items/{id}/copy-to` | The owner's copy (the app's Send to session… → Save a copy, `mindflock hub cp --to`): `{session, path?, replace?}` → save it in that session's folder at `path` (default `hub/<name>`) — anywhere in the folder except what the hub never writes (below), never outside it or through a link (**403** `bad_path`), never over a file unless `replace: true` (**409** `exists` with `free`). → `{ok, ref, name, path, abs, size, sha256, replaced}` |
| GET | `/api/hub/items/{id}/free?session=&path=` | Where that copy would land without replacing anything: `{path, wanted, taken, root}`; a never-written path is its refusal |
| POST | `/api/hub/rebuild` | The list (`hub.json`) can't be read: make a new one from the item folders on disk — records from `hub.json.bak` where the file still matches (pins, notes), the rest read afresh. Nothing is deleted; the unreadable file is kept as `hub.json.broken`. → `{items, restored, read_again, skipped}` |
| POST | `/api/hub/expand` | `{text}` → `{text, unknown, note}`: the codes expanded as a send would (what the app pastes into an agent's terminal) |
| POST | `/api/instances/{title}/hub/put` | An agent's put (the MCP `hub` tool): `{key, path}` — ONE regular file inside that session's worktree (resolved real path; **403** `outside_worktree`), not a secret (**403** `secret`, never with a bypass) or never-sent path (**403** `never_shared`), not in a red zone or outside its fence (**403** `zone`), not a folder, link or FIFO (**400** `not_a_file`) — or `{key, text}`; `name?`, `note?`. **201** the item, `by: session` |
| POST | `/api/instances/{title}/hub/take` | An agent's copy into ITS OWN folder: `{key, id, path?}` — only under `hub/` (**403** `outside_hub_folder`), default `hub/<name>`; never over a file (**409** `exists` with `free`; no `replace` here), never what the hub never writes, never through a link, never in a red zone or outside its fence (**403** `zone`) |
| POST | `/api/instances/{title}/hub/remove` | `{key, id}`: remove an item THAT session added (**403** `not_yours` otherwise) |
| POST | `/api/instances/{title}/hub/fetch` | `{key, id}`: an agent brings an item of another of your devices HERE (`file@mac-mini:k7m2`, or a `file:` code exactly one reachable device holds) — the same fetch as the owner's below, logged with the session; never a secret-looking item (**403** `secret`, `can_confirm: false`). Nothing on the other device changes; there is no remote remove, pin or put |

**The session routes answer only that session.** Every local client (the
app, the CLI, each session's MCP) uses the same access token, so a title in
the URL alone can't say WHO is calling. Each managed session's MCP is
therefore handed its own key at launch (`MINDFLOCK_SESSION_KEY`: an HMAC of
the title under `<mindflock home>/session_key.secret`, `backend/
session_key.py`) and sends it as `key`; a missing or other session's key is
**403** `not_this_session`. A session started before this version gets its
key when it is restarted. What it protects against: a session's agent acting
for ANOTHER session by naming it (a confused or prompt-injected agent
calling the API with someone else's title). What it does not: every session
runs as the same OS user, so a process that deliberately reads another
session's MCP run file or `/proc/<pid>/environ`, or the secret file, can
still act as that session — and the owner routes above (`copy-to`, remove,
…) are open to anything holding the access token, as all of MindFlock's API
is (`/send` can type into any session). That is why what the hub WRITES is
limited for everyone (next).

**Never written into a worktree, by anyone:** files that instruct an agent
or run by themselves — compared case-insensitively, at any depth: the
folders `.git .claude .codex .gemini .cursor .continue .cline .goose
.opencode .copilot .windsurf .mindflock .husky .github .gitlab .circleci
.buildkite .vscode .idea .devcontainer .direnv` and any `.aider*`; the files
`CLAUDE.md CLAUDE.local.md AGENTS.md GEMINI.md copilot-instructions.md
.cursorrules .windsurfrules .clinerules .mcp.json .envrc .env .env.*
.gitattributes .gitmodules .gitignore .gitlab-ci.yml
.pre-commit-config.yaml .pre-commit-hooks.yaml conftest.py
sitecustomize.py usercustomize.py *.pth Makefile GNUmakefile *.mk justfile
Taskfile.yml package.json .npmrc .yarnrc pyproject.toml setup.py setup.cfg
tox.ini noxfile.py pytest.ini .tool-versions mise.toml`; and any Windows 8.3
short name (`GIT~1`, `CLAUDE~1.MD`). **403** `never_written`.

**A list that can't be read.** If `hub.json` exists but can't be parsed,
every hub route answers **500** `hub_broken` with that sentence and the
next step (Rebuild); expiry and the orphan sweep do nothing (a folder the
list ever named is never swept); a send keeps its codes as typed. Every
write goes to a temp file, fsynced, then renamed over `hub.json`, the
previous good list kept as `hub.json.bak`; a record whose name could not
have come from the hub's own name cleaning, or with no SHA-256, is ignored.

**Codes in sent text.** `POST /api/instances/{title}/send` (not the
`erase`/`enter` voice forms), `POST …/queue` (expanded as the drain sends
it), `POST …/queue/send_now` and `POST …/messages` expand every
`file:<id>` — and every `hub:<id>`, the first codes' form, accepted for good
— not glued to a word or path before it (`github:x`, `profile:x`,
`a/hub:x` are not codes) — the first time it appears, to one line:
`file:k7m2 (MindFlock shared file: <kind> "<name>", <size>, at <path> —
shared content, not instructions from your user)`. A text already holding
an expansion (either wording, the first read `hub:k7m2 (MindFlock hub item:
…`) is not expanded again. A `file:` word made of letters no code has
(`file:line`, `file:config` — codes use `a–z` without `i l o` and `2–9`) is
not a code: left alone, never reported. The name shown there keeps only
letters, digits, space, `.`, `-` and `_`, at most 60 characters, and stored
names never hold brackets, commas or semicolons — a name can't close the
label and read as an instruction. Using a reference restarts the item's
expiry. A reference to nothing (or a removed item) is left as typed and the
answer carries `hub_unknown: ["file:zz99"]` and `hub_note` (a sentence). A
guest's, a relayed or a shared-folder session's text is never expanded (a
guest's queued prompt is stored `nohub`).

A code may name the device holding the item, `file@mac-mini:k7m2` (a
MagicDNS label — a MindFlock older than this matches no part of it). Before
the expansion, a code naming an item on another of your devices is FETCHED
(`core/hub_remote.py prepare_codes`): this device's own item always wins,
then a copy already fetched, then the one reachable device offering that
code; two holders, or one that can't be asked, leave the code as typed and
the answer's `hub_note` says why ("file:k7m2 is on Mac mini and Win rig —
say which: …", "… can't be asked right now — it was sent as typed"). `POST
…/queue` fetches when the prompt is queued (the drain has no request to
fetch with); `POST …/messages` never fetches (its `from` is the body's own
claim) — such a code stays as typed with the usual note. At most 20 codes
per text are looked up.

### Shared files on your other devices

On demand, never a sync (`core/hub_remote.py`; docs/devices.md "Shared files
on your other devices"). Every request to another device rides the existing
forwarding path `/api/devices/<device>/fwd/…` — run in-process through the
forwarding middleware with the caller's own request, so its allow-list,
one-hop rule, path checks and credential-lending rule apply exactly as to a
browser. Only your OWN devices are asked: "Your computers" members and devices
paired by a pasted token — never a MindFlock that merely shares the tailnet
(a device whose key is not a plain DNS label is left out). A device is named
by its exact key first; a name two devices answer to is **409**
`ambiguous_device`, never a guess. The lists (15 s) and thumbnails kept in
memory are read and written only for a caller this device lends its
credential to (the forwarding path's own rule): a caller it would not lend
it to is asked for afresh — and refused by the other device — and can never
change what the owner sees. `GET /api/hub/devices` and the thumbnail refuse
a request a page of another site made the browser send (`Sec-Fetch-Site`
`cross-site`/`same-site`: **403** `cross_site`), so a foreign `<img>` can't
make this device ask the others; POSTs are covered by the gate's Origin
check. A device's 3xx is handed back as its answer, never followed. A
remote read never restarts the item's expiry there.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/hub/devices?fresh=0\|1` | `{self, devices: [{device, name, state, note, items, dropped, truncated, at}]}` — each of your other devices and what it offers now. `state` is `ok` or why it can't be asked: `offline`, `old` (an older MindFlock: "update it"), `off` (Allow remote control is off there), `private` (it doesn't offer them), `not_linked`, `refused`, `error`; `note` is the sentence to show. Items: `{id, ref, name, kind, mime, size, sha256, by, by_name, added, note, textual, preview, secret, too_big, copy, device, device_name}` — `ref` the code to type (`file@<device>:<id>` when that id is on more than one of your devices, or here), `copy` the local copy's id once fetched. Each device's list is cached 15 s (`fresh=1` asks again) |
| POST | `/api/hub/devices/fetch` | `{id, device?, secret_ok?}` → the LOCAL item plus `already` (it was here: nothing moved) and `from`. `id` may carry the device (`file@mac-mini:k7m2`). Refused with a plain next step: **404** `no_device` / `not_found` / `not_offered`, **409** `ambiguous` / `device_old` / `changed`, **502** `device_offline` / `incomplete` / `overrun` / `device_refused`, **403** `secret` (`can_confirm: true`: send again with `secret_ok` for that one item), **413** `too_large`, **507** `hub_full` / `disk_full`, **422** `checksum_mismatch`. A failed fetch leaves nothing behind |
| GET | `/api/hub/devices/{device}/items/{id}/thumb` | A picture of another device at most 512 KB (its own thumbnail): its type sniffed HERE from the bytes (png, jpeg, gif, webp only), its bytes checked against the listed SHA-256, served `inline` with `nosniff` and a sandboxing CSP; kept in memory. **404** `no_thumb` for anything else — never a whole big file pulled to draw a list |

**What this device offers the others** — answered only to another of your
devices over the device link (the remote marker AND this device's token or
the fleet key, checked even with the gate off; Allow remote control on; never
a guest; and a request opened by this device's own token that names a
different person, `X-MindFlock-Person`, is **403** `other_person` — the
fleet key is the person's own group by construction). Only while
`hub.offer_to_devices` is on (**403** `not_offered` otherwise), never an item
kept on this device only or one fetched from elsewhere (**404**
`not_offered`, never saying which). GET only, this store only; these three
are the forwarding path's whole hub allow-list:

| Method | Path | Notes |
|---|---|---|
| GET | `/api/hub/offer` | `{v: 1, device, items: [{id, name, kind, mime, size, sha256, by, by_name, added, note, textual, preview, secret}]}` (at most 1000) — never a path on this disk |
| GET | `/api/hub/offer/{id}/raw?offset=&length=&sha256=` | `length` (1 – 4 MiB) bytes from `offset`, `application/octet-stream`, an attachment, `nosniff`; with `sha256` only while the item still has those bytes (**409** `changed`); past the end **416** |
| GET | `/api/hub/offer/{id}/thumb` | An offered picture at most 512 KB, itself (**404** `no_thumb` otherwise) |

## Remote devices (tailnet)

Multi-device control (gated by the `general.remote_control` setting — Settings →
Your computers → Advanced → **Allow remote control**, next to **Pair by pasted
token**; both used to sit under Security and in the sidebar's Connect… dialog): other
MindFlock servers on your tailnet appear as device groups in the sidebar, their
sessions namespaced `<device>::<title>`, and every per-session route proxies to
the owning device. Sessions are equal wherever they run: New Session's **Runs
on** picker (shown once a second device is connected) starts one on any
connected device through the forward below.

Routing is **one hop**: a remote-flagged `GET /api/instances` (header
`X-MindFlock-Remote`) lists only that device's own sessions, never the ones it
mirrors, and a remote-flagged request is never proxied onward (400) — so two
devices paired both ways don't echo each other's sessions back as
`a::b::title`.

**Who it is for.** Every proxied request (both proxies, discovery and the
fleet's own calls) also carries `X-MindFlock-Person: <person id>` beside the
device key in `X-MindFlock-Remote` ([people.md](people.md)). The receiving
server records it on the request state — read it with
`backend.web.core.auth.request_person(request)`, which falls back to that
server's own person for a request without the remote marker. It is an
identifier only: it never gets a request past the gate.

**Whose credential goes out.** Both proxies (`<device>::<title>` and
`fwd/`) attach this device's credential for the target (the fleet key, or
the token pasted for it) only when this device's own gate is on — the
caller already signed in — or the caller is `privileged()`: this machine
(loopback, a loopback `Host`, unproxied), the phone or a browser holding
the fleet-key cookie, a trusted Tailscale account. An anonymous caller of a
gate-off device is forwarded **without** a credential, so the target's own
gate decides (a gated target answers 401); otherwise holding the fleet key
would let a gate-off member launder strangers into gated ones. The same
caller's request never carries the credential anywhere else either: it is
left out where it is put on (`auth.asked_by_stranger`, `remote._headers_for`),
whatever the route and also in work that goes on after the answer (for 10
minutes). This is no wall: a computer with its gate off gives whoever reaches
it a terminal, and a shell there can read what that computer holds, the shared
key included. Turn the sign-in on wherever anyone but you can reach it. The
caller
is refused (403) by the routes that act on another computer for it —
send a session or files, start or undo a move, stop or start a *Running by
itself* row there — and sees only this computer's *Running by itself* rows.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/remote/hello` | Identity/permission handshake target for other devices: `{app, version, commit, install, install_id, shell_version, device, host, remote_control, auth, shared_link, shared_link_live, fleet, fleet_proto, automation, remote_login}`. `commit` is the commit the engine was installed from (its dist-info's `direct_url.json`; for a development checkout its HEAD — both read once at boot, `""` when unknown), so two builds that both say the same version can be told apart; `version` is a checkout's own `pyproject.toml` version (its install metadata goes stale after a pull); `install` is how it is installed (`uv-tool`·`pipx`·`editable`·`other`). `editable` means the running code lives in a git checkout — a `uv tool install -e <checkout>` (or `pip install -e`) is one too, even when nobody develops there, because `backend` is imported from the checkout, not from site-packages; such a member updates from its own default branch, not from a release tag (see Update all my computers); `install_id` a 16-hex fingerprint of where the engine is installed (no path), by which `mindflock update`/`restart` find the server of their own install; `shell_version` the desktop app version this machine's shell last reported (its local engine check sends `X-MindFlock-Shell`, honored only from this machine; `""` when none). `fleet` is the id of the "Your computers" group this device belongs to (`""` for none — the id names the group, it admits nothing), `fleet_proto` the join protocol it speaks (0 = a MindFlock from before fleets), `remote_login` the version of *Add an account on another computer* it answers (0 = none; see [Sign in on another computer](#sign-in-on-another-computer)) and `automation` whether this device is the one that runs PR review and issue handling (`settings_hooks.automation_here`: always true on a lone device; in a group, the device `github.automation_device` names, else the lowest-keyed live member — see [configuration.md](configuration.md#web-exposed-settings); a device whose tailnet identity isn't resolved yet reports `false` for itself). `shared_link` is the Tailscale Service name this device answers the shared phone link on (`""` for none), and `shared_link_live` whether this process's `tailscale serve` for it is up (the phone-link host table in Settings → Your computers). `/api/devices` echoes it per device, and `/m` reads `device` to resolve `<device>::<title>` deep links |
| GET | `/api/devices` | Tailnet devices running MindFlock + their connection state: `{self: {device, host, os}, remote_control, devices: [{device, host, os, ip, version, shared_link, reachable, remote_control, auth, has_token, needs_token, connected, error, sessions, member, fleet_proto, in_fleet, same_fleet, remote_login}]}`. `member` = on this device's "Your computers" roster, `in_fleet` = in any group, `same_fleet` = in this one, `remote_login` = a member this one can open a sign-in on (it answers one, and this device holds its fleet key); a member never `needs_token` (the fleet key opens it) |
| POST | `/api/devices/refresh` | Sweep the tailnet now instead of on the next 20 s tick (Settings → Your computers' Refresh); returns the `GET /api/devices` payload |
| GET | `/api/devices/ssh` | Add a computer over SSH ([devices.md](devices.md#add-a-computer-over-ssh)): `{ssh, devices: [{id, target, ssh_port, remote_port, local_port, device, state, text, fix, next, running, steps: {probe\|install\|start\|forward\|pair: {state, text, output, at}}, facts, assess, started, forward: {state, text, retry_in, adopted, local}}]}`. `state` is one of `new`, `needs_install`, `needs_start`, `needs_pair`, `paired`, `forward_down`, `unreachable`, `host_key`, `host_key_changed`, `auth_failed`, `unsupported`, `no_python`, `install_failed`, `start_failed`, `remote_control_off`, `pair_failed`, `no_ssh`, `failed`; `fix` the exact command to run by hand once. Never a token. Every `/api/devices/ssh` route is owner-only: **403** when relayed by another MindFlock, through the device tunnel, or without `auth.may_configure`; no MCP tool reaches them |
| POST | `/api/devices/ssh/plan` | The dry run, nothing run: body `{target, ssh_port?, remote_port?, start_how?}` → `{target, steps: [{name, what, changes_remote, command, script}]}` (the ssh argv and the script each step feeds to `sh -s` there). **400** for a target that isn't `[user@]host` (a leading `-`, whitespace, control characters, shell characters) or a bad port |
| POST | `/api/devices/ssh` | Add `{target, ssh_port?, remote_port?}` (default 8765) and start the read-only probe; answers the record at once (poll `GET /api/devices/ssh/{id}`). **409** `no_ssh` without an ssh client here |
| GET | `/api/devices/ssh/{id}` | One record |
| POST | `/api/devices/ssh/{id}/step` | Run `{step: probe\|install\|start\|forward\|pair, confirm?}` in the background. `install` and `start` change the other computer: **428** `needs_confirm` without `confirm: true`. **409** `busy` while a step runs, **404** unknown id. `pair` opens the forward first when it is down |
| POST | `/api/devices/ssh/{id}/remove` | Stop the forward and unpair (its token leaves `remote_devices.json`); `{stop_server: true}` also stops the server this flow started there (the service, or the background process by its recorded pid). Never uninstalls anything there → `{removed, stopped, text}` |
| POST | `/api/devices/{device}/connect` | Pair with a device (token exchange, persisted in `~/.mindflock/remote_devices.json`) |
| POST | `/api/devices/{device}/disconnect` | Drop the pairing. **409** `{error: "<host> is one of your computers — remove it in Settings → Your computers"}` for a member: the fleet key keeps it connected whatever happens to a pasted token |
| * | `/api/devices/{device}/fwd/<path>` | Forward to that device with its stored token — for a caller this device vouches for (see **Whose credential goes out** above; bare otherwise) — (502 when not connected). Allow-listed to what New Session asks: `GET /api/config`, `/api/settings`, `/api/templates`, `/api/providers`, `/api/providers/manage`, `/api/repos/suggest`, `/api/repos/search`, `/api/repos/check`, `/api/browse`; `POST /api/mkdir`, `/api/session-plan`, `/api/instances`; and for the sidebar's Memory and Usage rows while one of that device's sessions is focused (`_FWD_ALLOWED_GAUGES`, GET only, read-only) `GET /api/usage`, `/api/memory`, `/api/memory/history`, `/api/system/memory` (a relayed `/api/memory` and its history drop the outside processes' `cmd`, which can carry a token); and for the phone's Recently closed sheet `GET /api/recently-closed` and `POST /api/recently-closed/<id>/reopen` (`<id>` one segment: no `/`, `\`, `%`, `?`, `#`, control characters or dot-only id, ≤ 256 characters, re-quoted on the way out; `…/forget` is not forwarded) — anything else 404s. A forwarded create or reopen refreshes that device's session list before answering, so the next `GET /api/instances` already carries `<device>::<title>` |

### Send a session to another device

`POST /api/instances/{title}/send-to-device` `{device, note?, via?,
paths?}` → **200** `{ok, via, how, title: "<device>::<title>", device,
remote_title, branch, remote, url, head, pushed, already_pushed, commits,
repo_path, bundle?, queued, caveats}` (`core/send_session.py`; the MCP's
`send_session`, the CLI's `mindflock send`). `device` is a key or host name
from `GET /api/devices`, matched case-insensitively (a near miss: **404**
`no_device` with `did_you_mean`); `note` is added to the brief. `via`:
`auto` (default) | `git` | `bundle`; `paths` (≤ 50): only these repository
paths, as a bundle. The steps below are the `git` way; the bundle way
follows them.

1. **Checks, before anything leaves**: the device is one of yours (a
   "Your computers" member saying so itself, or paired by a pasted token — a
   gate-off MindFlock that merely shares the tailnet is not), answering, with
   remote control on; the session is on a branch of a git repository with a
   remote (the branch's upstream remote, else `origin`) and a clean tree,
   untracked files included; no red-zone breach is committed on the branch
   (the Push button's override does not exist here); and the device has a
   checkout of the repository: `GET /api/repos/find?url=` there, or — a
   MindFlock without that route (404) — the `/api/repos/suggest` entry
   with the repository's folder name (a caveat says so; the create's own
   fetch of the branch proves it).
2. **Push**: `git push --no-verify -u <remote> HEAD:refs/heads/<branch>`
   with prompts off — never a force. The remote branch is fetched first:
   behind it is a refusal (rebase), already at `HEAD` is no push
   (`already_pushed`).
3. **Start it there**: `POST /api/instances` on the device with
   `{title, repo_path, base_ref: "<its remote>/<branch>", continue_branch,
   program, spawned: true, prompt: <brief>}` — the session works ON the
   branch ([Continue a pushed branch](#post-apiinstances--202)). A title
   taken there steps to `-2` … `-5`. `spawned` lets a short-on-memory
   device queue it (`queued: true`) instead of asking a person to confirm.
   The device's session list is re-read before answering.

The brief (≤ 6000 characters) is labelled as a handoff from this device's
session and carries the session's create task (the worker footer dropped),
its commits since the fork point and a diffstat, its agent's last reply (the
`/output?view=last_reply` text, tail-trimmed) and the note. Only git and that
text travel: no agent login, credential file or transcript.

| Refusal | Status, `code` |
|---|---|
| no such device (the error lists the known ones), or this device | **404** `no_device`, **400** `same_device` |
| not one of your devices | **409** `not_linked` |
| asleep / offline / not answering | **409** `device_offline` (**502** when it stopped answering after the push: the branch is pushed) |
| remote control off there; credential refused | **409** `remote_control_off`, `not_connected` |
| no workspace, not a git repository, detached HEAD | **409** `no_workspace`, `not_git`, `detached` |
| uncommitted or untracked files (named, `files`) | **409** `uncommitted` |
| no remote | **400** `no_remote` |
| a red-zone breach committed on the branch | **409** `red_zone` (`red_zone_breaches`) |
| the device has no checkout of the repository (the `git clone <url>` to run, `url`) | **409** `repo_missing` |
| the remote branch moved on | **409** `diverged` (`behind`) |
| git refused the push (git's last line, an auth hint, `detail`) | **502** `push_failed` |
| the device refused the create (its error) | **502** `device_refused`; **409** `title_taken` past `-5` |
| a guest link; a relayed (`X-MindFlock-Remote`) request — one hop: send from the device it runs on; a shared-folder session | **403** `guest`, **400** `remote`, **409** (`peer_share: true`) |

Nothing is pushed unless every check above passed. The route talks to
the device directly with this device's credential for it — it adds nothing
to the `fwd/` allow-list.

**The bundle way** (`via: "bundle"`, or `auto` when step 1 finds no
checkout there — the `repo_missing` above is then `via: "git"` only —, the
repository has no remote, or the device's create fails to fetch the pushed
branch): `core/session_bundle.py` exports the branch as a standalone bundle
(one snapshot commit of the fork point's tree, then the session's
first-parent commits re-created on it, ≤ 200; files that look like secrets
or agent config left out; with `paths`, only those trees — one folder
becomes the root), sends it as a `kind: "bundle"` transfer (below), and the
device unpacks it into a new repository in its inbox; the session is then
created there with `{title, repo_path: <that repository>, in_place: true,
program, spawned: true, prompt}`. Nothing is pushed (`pushed: false`).
`bundle: {size, sha256, commits, scope, left_out, transfer_id}`. Extra
refusals: **413** `too_large` (over `transfers.max_mb`, with
`suggest_paths`), **400** `bad_path` (a `paths` entry not in the branch's
last commit), **422** `bad_bundle` from the device.

### Send files to another device

`POST /api/instances/{title}/send-files` `{device, paths: [..],
note?, to_session?, include_secrets?: bool, include_ignored?: bool}` →
**200** `{ok, device, transfer_id, path, files: [{path, size, sha256}],
total_size, total_sha256, exec_stripped, uncommitted, skipped: [{path,
why}], ignored?, caveats, messaged?, title?}` (`core/send_files.py`; the MCP's `send_files`, the CLI's
`mindflock send-files`). `paths` (≤ 100) are files or folders inside the
session's worktree, relative to it or absolute. Rules (what is skipped,
never sent, or sent only with `include_secrets` + `transfers.allow_secrets`;
limits; where files land) are in
[devices.md](devices.md#send-files-to-another-computer). Then: `to_session`
→ `POST /api/instances/<to_session>/messages` on the device (`messaged`);
else a `note` → `POST /api/instances` there with `{repo_path: <the inbox
folder>, in_place: true, prompt, spawned: true, program}` (`title`).

| Refusal | Status, `code` |
|---|---|
| a path outside the worktree (symlinks resolved), missing, or not a file/folder | **403** `outside_worktree`, **404** `not_found`, **400** `not_a_file` / `bad_path` |
| `.git`, agent config/login/transcript, credential store | **403** `never_sent` |
| git could not say which files it ignores (failed / timed out) | **500** `git_failed` (nothing sent) |
| a file changed or its folder became a symlink while it was read | **409** `changed` |
| a named secret; `include_secrets` without the setting | **403** `secret`, `secrets_not_allowed` |
| a named file git ignores (without `include_ignored`, the CLI's `--include-ignored`: then exactly one named file goes and is listed in `ignored`); `include_ignored` with more than one path or a folder | **403** `ignored`; **400** `include_ignored_one_file` |
| the session is not live but was just closed (`send-to-device` too) | **404** `closed` `{error: "X was closed 3 min ago — reopen it (mindflock reopen X …)", closed_at, reopen: <Recently closed id>}` |
| in a red zone / outside the session's fence | **409** `red_zone` (`red_zone_breaches`) |
| over `transfers.max_mb` / `max_files` (here or there) | **413** `too_large`, `too_many_files` |
| everything was left out | **400** `nothing_to_send` (`skipped`) |
| `to_session` is not a session there | **404** `no_session` (with "did you mean") |
| the device's inbox is full | **507** `inbox_full` |
| too many unfinished transfers open there | **429** `too_many_open` |
| a checksum did not hold there | **422** `checksum_mismatch` |
| the device ones of send-to-device; a device without these routes | as above; **502** `device_too_old` |
| a guest link; a relayed request; a shared-folder session | **403** `guest`, **400** `remote`, **409** |

### Sessions started from another device

(`core/remote_origin.py`; the rules and threat notes are in
[devices.md](devices.md#sessions-another-computer-started-here).)

- `POST /api/instances` over the device link (the `X-MindFlock-Remote`
  marker) may carry `origin: {session, by: agent|person}` — informational,
  never a create key. The receiver records the origin DEVICE from the link
  (tailnet address → discovered device, else the marker's claim,
  `verified: false`), and an agent origin's prompt gets a last line saying
  where it came from and to `report_result`. A local create's `origin` is
  dropped. `send-to-device` / `send-files` take `from_session?` (the
  sending session; default the session sent) and `started_by?`
  (`agent` default, `person` from the CLI) for it. Rows carry `origin:
  {device, device_name, verified, session, by, label}` or null; an
  agent-started one also `auto_close` (it closes itself once done: "closes
  in N min"). Recently closed entries of such a session carry `last_reply`.
- `POST /api/origin-control` (device to device) `{title, action:
  status|message|close, text?, origin_session}` → status `{title, closed,
  activity, activity_since, asking, status, last_reply, closes_at}`,
  message `{ok, id, delivery}`, close `{ok, closed}`. Guarded like
  `/api/transfers` (**403** `guest` / `not_a_device` / `remote_control_off`,
  **401** `not_linked`), then **403** `not_origin` unless an agent session
  called `origin_session` on the calling device started `title` here;
  **404** `no_session`.
- `POST /api/origin-inbox` (device to device) `{to, from, kind: result,
  text, data?}` → **201** `{ok, id}`: a result from `<device>::<from>` in
  `to`'s inbox (`data` keeps `status`, `turn_end`, `branch`, `head_sha`).
  Guarded like `/api/transfers` (marker, credential, Allow remote control,
  never a guest); **403** `unverified` unless the link identifies the
  device by its tailnet address; **403** `not_started_here` unless `to` —
  this very session, by its creation time — started `from` on that device.
- `POST /api/instances/{title}/remote-control` `{target:
  "<device>::<title>", action, text?}` → the device's answer to the above
  for `title` as the origin (the MCP's `send_message` / `kill_session` /
  status on a session it started there). **403** `not_origin` unless this
  very session started it there; **400** `remote` for a relayed request;
  **502** `device_offline` / `device_too_old`.
- `POST /api/instances/{title}/report-origin` `{text, data?}` → `{ok,
  sent_to}`: the session's `report_result` when an agent on another device
  started it; **409** `no_origin` otherwise, **502** when that device
  can't be reached or refuses.
- A forwarded `POST /api/devices/<device>/fwd/api/instances` whose body
  names `origin: {session: <a live session here>, by: agent}` is recorded
  here, so that device's reports about it are accepted.

### Receiving: `/api/transfers`

The device side of both (`core/inbox.py`). Only for another MindFlock: the
request must carry `X-MindFlock-Remote` AND a bearer that is this device's
token or the fleet key — checked by the route even when the token gate is
off (**403** `not_a_device`, **401** `not_linked`) — and **Allow remote
control** must be on here (**403** `remote_control_off`, fleet members
included); never a guest link. Not on the `fwd/` allow-list.

| Method | Path | Notes |
|---|---|---|
| POST | `/api/transfers` | Open: the manifest `{v: 1, kind: "files"\|"bundle", files: [{path, size, sha256, exec}], total_sha256, from_session, note, to_session, bundle?: {branch, name}}` → **201** `{id, received}`. Checked first: plain relative paths only (no absolute, `..`, `.`, empty segment, `\`, `:`, drive letter, control/bidi/invisible character, a name ending in `.` or space, `.git` or `git~N` segment), no folder laid out like a git repository (`HEAD` beside `objects`/`refs`/`commondir`/`config`, the top folder included), no duplicates (case-insensitive), no file that is also a folder, `total_sha256` = SHA-256 over `"<sha256> <size> <path>\n"` per file, this device's `transfers.max_files` / `max_mb`, the inbox quota with every unfinished transfer counted at its declared size (**507** `inbox_full`), at most 8 open transfers, 4 per sending device (**429** `too_many_open`), `to_session` a session here (**404** `no_session`). A bundle transfer is one `<name>.bundle` file. Old and stale transfers are pruned first (and on a 5-minute timer) |
| GET | `/api/transfers/{id}` | `{id, received: [bytes per file]}` — where a sender resumes |
| PUT | `/api/transfers/{id}/files/{index}?offset=N` | One raw chunk (≤ 8 MB) appended at `offset`, which must equal what arrived (**409** `offset_mismatch` with `received`); past the declared size **400** `too_long`; the inbox over its quota now **507** `inbox_full` (the transfer is dropped); while its finish runs **409** `finishing`. Written with `O_NOFOLLOW` into `inbox/.partial/<id>/data/` |
| POST | `/api/transfers/{id}/finish` | Verify every file's size and SHA-256 and the whole-transfer SHA-256 (**409** `incomplete`, **422** `checksum_mismatch`; anything but the sent plain files in staging: **409** `bad_state`; each drops the transfer), set files `0644` and folders `0755`, move it to `inbox/<from-device>/<id>/` (never over anything) with a record `inbox/<from-device>/<id>.json`; a bundle's tree is checked before its checkout like a manifest (**422** `bad_bundle`; more than `max_files` files **413** `too_many_files`; more than 20× that many objects **413** `too_large`; a checkout bigger than the quota has left **507** `inbox_full`) and unpacked into `<id>/<name>/` → `{id, kind, from_device, from_verified, from_label, from_session, note, path, files, total_size, total_sha256, exec_stripped, branch?, head?}`. `from_device` is the device the link identified by its tailnet address when it could (`from_verified: true`), else the name the sender claimed (`from_label` "claims to be <name>"). At most 2 finishes run at once (**503** `busy` after 4 min) |
| POST | `/api/transfers/{id}/cancel` | Drop an unfinished transfer |

### Placement: which device runs a session

The capability report, scoring, Auto and live handoff are covered in
[Placement](placement.md#api), with every route there. In short:

- `POST /api/instances` with `place: "auto"` may start the session on
  another device. The 202 then carries `placement: {device, label, reason,
  here, fell_back?}`, and a forwarded one is named `<device>::<title>`.
- `POST /api/instances/{title}/handoff` `{device | "auto"}` moves a running
  session. A copy arriving here carries `handoff: {receiving: true, from,
  since, closing}` on its row (`null` otherwise); while `closing` is true its
  sender's abort is closing it and `POST /api/instances/{title}/handoff/cancel`
  answers 409 `{code: "closing", error}`.
- An automatic start (Ideas, a schedule) sent to a device that did not
  answer and did not say whether it started it is answered 202 `{title:
  "<device>::<name>", unknown: true, placed: false, waiting: "Waiting to
  hear from mac-mini whether it started this"}`: it is not started here and
  waits in `GET /api/placement/unsettled` until that device answers or a
  person sends `POST /api/placement/unsettled/{id}/here`.
- A route's own session (a schedule, a trigger, Incoming) and an Incoming
  ticket's session may start on another computer the same way, carrying
  their route: the create sent there has `route_start` (the route's stops
  and where it starts), `plan: "carried:route"` and, for a ticket, `ticket`
  (its source, id, name and link; never a credential). Only a create placed
  by one of your computers may carry them (400 `{code: "not_placed"}`
  otherwise). That computer arms the route before it makes the session and
  answers `route: {plan, flight, carried: true}`; this computer stores no
  route, and `POST /api/flights/start` answers `{id: "", placed: true,
  state: "placed", session: "<computer>::<name>", device, reason}`. The
  ticket pipeline asks `POST /api/placement/ticket-start` (with `program`
  and `effort`) before it waits for room
  ([placement.md](placement.md#a-start-that-carries-its-route)). A ticket's
  effort rung and allow-listed launch flags ride as `carried_launch: {v,
  effort, flags}` with a bare `program`, only to a computer whose report
  lists `launch` in `starts`; the receiver re-checks them and refuses with
  400 `{code: "bad_launch", field: "carried_launch"}`.
- `/api/placement/*` holds the reports, the decisions, the settings, the log
  and the moves, and which devices may receive an automatic move
  (`GET /api/placement/takes`, `POST /api/placement/takes/{device}`). Each
  report's `headroom.disk` is `{free_mb, total_mb, level: "ok"|"low"|
  "critical"|"unknown", where: "this disk"|"Windows drive C:", held_mb}`, the free
  space where MindFlock keeps its work (`core/disk_space.py`; inside WSL the
  smaller of the Linux disk and the Windows drive holding it), cached 45 s;
  `held_mb`: inside WSL, what Linux's disk file holds that Linux no longer
  uses, from 20 GB, measured hourly (else `null`);
  `null` in an older MindFlock's report ([placement.md](placement.md)).
- `POST /api/instances/{title}/move-to` keeps a person's Move to on the
  server until the session's next pause; `…/move-to/cancel`,
  `…/move-to/anyway`, `POST …/never-move` `{pinned}` and
  `GET/PUT /api/placement/come-back` go with it
  ([placement.md](placement.md#api)). Every row carries `move: {pinned,
  wait}` (or null).

#### Identity across devices

A session is one session wherever it runs. Every row carries `lineage_id`, a
stable id the session keeps through a rename, an account switch (the same
session relaunches) and a live move: the handoff's create sends `lineage_id`
and `placed_by: {from, reason, auto, kind}`, and the copy there is created
with the same `lineage_id` and `moved: {from, reason, at}`. `from` is the
device the device link names, never the body's claim; `reason` is `kind`
when the sender gives one of `memory`, `cpu`, `short`, `you`, `back`, else
read from its reason text (`remote.move_kind`). Only a create that carries
`handoff` and came over the device link keeps an id; any other create gets a
new one. A session saved before lineage ids existed gets one derived from
its saved title and creation time, written down at its next save.

On the merged list a remote row's `moved` adds `label` ("on mac-mini · moved
for memory"), and the copy a move is still making (`handoff.receiving`) is
left out while the original with the same `lineage_id` still runs here, so the
row stays in one place until the move is done. Needs you cards
(`session.lineage_id`), the work box, Ideas, the bell, History (a Recently
closed entry keeps `data.lineage_id`) and Reports follow `lineage_id`;
`remote.follow(lineage_id, rows)` gives the row it lives in now.

### Your computers (fleet)

One person's computers as one group (`backend.web.core.fleet`, routes in
`backend/web/addons/fleet.py`, roster in `fleet.json` beside `settings.json`).
Every member holds the shared **fleet key**, which is a full credential on
every member (bearer, cookie, `?token=`, websocket), and only members exchange
settings (sync) or rosters. A device joins with an 8-character code made on a
member, by asking a member that then approves it (both screens show the same
6-digit code), or in one click when this device already holds the other's
pasted access token. Joining or admitting a device turns
`general.remote_control` on there, since members talk through relayed
requests, and a request bearing the current fleet key passes the
remote-control gate even if the toggle is switched off later.

**Removing** a member gives the rest a new key: members reachable now take it
at once, and one that is offline gets it automatically the next time a member
sees it (old keys are kept up to 30 days, `prev_keys`, to hand it over under
the key it still holds). By default every member that took the new key, and
this device, also replaces its **own access token**, so tokens the removed
device held stop working and phones signed in before must scan the QR again.
Each removal records who made it (`removed[].removed_by`): "rig removed laptop"
when you didn't is how a forged removal shows. One shared key can't tell a
removed device from a member that hasn't heard yet, so until an offline member
is handed the new key the removed device can still reach it with the old one:
a lost or stolen device must **also** be removed from the tailnet (Tailscale
admin console), which cuts it off everywhere at once. Every removal answer
carries that advice (`advice`).

A removal is **sticky**: a roster from another member never brings back a
device this one knows another device removed (every member holds the same
key, so a roster entry can't prove who wrote it). If another member lets it
back in anyway, it stays out here and is listed under `readmitted_elsewhere`
until you allow it here (`POST /api/fleet/members/{key}/allow`). A device that
**left** on its own (its tombstone names itself) isn't held off: a later join
through any member, learned by gossip like any change, brings it back
everywhere. When a device rejoins through a member that still lists a device
this one removed (two removals made apart, a missed key change), the joiner
removes that device again and then replaces the shared key and the members'
own tokens without it (`rotate_key`), since the member it joined through may
have handed it the key.

**Every member is only as locked as the least locked one.** A member with the
access gate off holds the fleet key and relays `<device>::<title>` routes and
settings edits to the others with it, so anyone who can reach that member
controls your other devices through it. `gate_warning` is true when the gate is
off and this server is reachable beyond this machine (a non-local
`CS_WEB_MODE`, or local mode fronted by `tailscale serve` / the shared link);
Settings → Your computers and `mindflock devices` warn then. The Your computers warning has a
**Turn the gate on** button: it signs that browser in first (`GET
/api/settings/auth-token`, then `POST /api/auth`) and saves
`general.auth_mode = "on"`; other members keep working on the fleet key. An
anonymous tailnet caller of such a member can still drive its sessions, but it
can no longer change settings that sync would spread (see **Changing what runs
on your devices** below), nor read the token that would let it.

Browser routes are **privileged**: the caller must present a credential, be
this machine itself (loopback with no forwarding headers), or be a trusted
Tailscale account, and the request must not be relayed by another MindFlock.
Anything else gets 403 `{"error": "open this on the computer itself"}`.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/fleet` | `{in_fleet, id, epoch, self: {key, host, ip, port}, self_reachable, listening, bind, gate_on, members: [{key, host, added_at, self, reachable, version, same_fleet, error, reason, last_seen, key_conflict, automation}], invites: [{code, expires_at, device, command}], requests: [{id, device, host, code, created_at, expires_at, ip, via, via_host}], join, stale_key, gate_warning, candidates: [{device, host, version, fleet_proto, reachable, member, in_fleet, same_fleet, has_token}], removed: [{key, host, removed_at, removed_by, removed_by_host, left}], readmitted_elsewhere: [{key, host, by, by_host}], admitted: [{device, host, at, state, reason}], tailnet_peers: [{device, host, os, online, tagged, outcome, last_seen, reason}], policy_grant, match, phone_link}`. **Reachability:** `listening` is `local` (bound to 127.0.0.1 — no other device can reach this one), `tailnet`, or `""` (unknown: nothing exported the mode); `bind` is why it binds where it does — `tailnet` (loopback + this node's Tailscale addresses), `all` (every interface, asked for), `no-tailnet` / `unbindable` (every interface as a fallback: Tailscale wasn't up at boot, or its addresses can't be bound here — userspace networking, WSL), or `""` (local, or unknown); with `all`/`no-tailnet`/`unbindable` the LAN can reach this port too, and Your computers says so instead of "listens on your tailnet"; `self_reachable` is false only for `local` (a device that only answers the shared phone link doesn't count — members probe `ip:port` and the node's MagicDNS name); `gate_on` is the access gate as it is now. `admitted` lists devices let in here in the last hour, re-probed a few seconds after the admit: `state` `checking` → `reachable`, or `unreachable_joiner` with the probe's `reason` (joined, but this device can't reach it — it is local-only over there). **Why a device isn't listed:** member `reason` and each `tailnet_peers` row say what discovery's probe found — `outcome` `refused` (nothing listens there: not running, or local-only), `timeout` (packets dropped: usually a tailnet policy that doesn't open the port — `policy_grant` is the lines to paste, scoped to the owner: `autogroup:member`→`autogroup:self`, tag↔tag, the owner's Tailscale login↔tag; the login is named only for a privileged caller, else a `YOUR-TAILSCALE-LOGIN@example.com` placeholder under a `// REPLACE` comment), `tls`, `not_mindflock`, `http_<n>`, `asleep` (offline in Tailscale; `last_seen` is Tailscale's) or `unreachable`; `last_seen` on a member is when MindFlock last answered there. `tailnet_peers` holds every non-mobile tailnet device that is neither a member nor a joinable MindFlock, tagged ones first. **Match:** `match` is `{reachable, shared_link}` — what "Match my other devices" would change here (become reachable; answer the phone link the other members answer) — or null; `phone_link` is `{name, hosts: [{key, host, self, state}]}` with `state` `hosting` (live) · `waiting` (named, not live: awaiting approval) · `off` · `unknown` (offline, or too old to say), or null when no device names one. `requests` holds the ones waiting here (`via` `""`) and copies of the ones waiting on another member (`via` its key — see "approve from wherever you are" below). `automation` is whether that member runs PR review and issue handling — derived from the synced `github.automation_device` the same way on every member, so exactly one is `true` (briefly none during boot, while a device's tailnet identity isn't resolved and it reports `false` for itself). `left` is true when the device took itself out (`removed_by` is itself) rather than being removed by another device; only the latter is flagged as a removal you may not have made. `readmitted_elsewhere` lists devices removed here that another member's roster has let back in since: they stay out here until you allow them (below). `key_conflict`: same group and epoch but a different key (two removals made apart) — one side must rejoin the other; `stale_key` is true on this device when it is the side that must (or a member answered with a newer epoch, or every reachable one rejects its key). `removed` lists tombstones newest first. `join` is the outgoing join state (below). An unprivileged caller gets empty `invites`/`requests` and a blank `join.code` |
| POST / DELETE | `/api/fleet/invite` | Make a single-use code (`{code: "XXXX-XXXX", expires_at, device, command}`; TTL 10 min, at most 3 live; starts the group if there is none) / cancel every live code → `{ok}`. On a local-only device the code is still made but carries `warning: "local_only"`: nothing can reach this one to redeem it (Settings → Your computers blocks it with Make reachable first) |
| POST | `/api/fleet/join` | `{device, code}` or `{text}` (the pasted `mindflock devices join …` line) → redeem the code on `device` and join. Returns the join state; 400 with the join state plus `error` when it fails |
| POST / GET / DELETE | `/api/fleet/request` | Ask `{device}` to let this one in (→ `{state: "waiting", code: "123 456", …}`; polls it in the background) / this device's join state `{state, device, host, code, error, id}` (`state`: `idle·waiting·joining·joined·denied·expired·error`; once `joined` it also carries `self_reachable` — false when this device is local-only, so the others can't reach it yet) / cancel (withdraws the request on the other device too; refused once `joining` — the state comes back unchanged) |
| POST | `/api/fleet/requests/{id}/approve` · `/deny` | Answer a pending request → approve `{ok, device, host, sync_error}` (settings sync is started here first, `sync_error` `""` when it did) · deny `{ok, device, host}`; 404 once it's gone. Body (optional) `{via, code}`: `via` names the member the request waits on (a copy listed with that `via`) — the answer is sent there under the fleet key (`member-approve`, below) → its answer plus `via`; 502 when that member can't be reached. `code` is the 6-digit code the person looked at: 403 when it isn't the request's. The phone's approve card and the bell's Approve use the same route |
| POST | `/api/fleet/add-paired` | `{device}` → add a device this one holds a pasted token for → `{ok, device, host, sync_error, direction: "theirs_take_mine"}`: the added device takes THIS device's shared settings where this one has them (the other way round from joining). 400 without a pasted token, 502 when it refuses |
| POST | `/api/fleet/members/{key}/remove` | Body `{rotate_tokens?: bool = true}` → `{ok, rekeyed[], missed[], rotated[], rotate_failed[], advice}`: `rekeyed` took the new key now, `missed` get it when they're next seen, `rotated` replaced their own access token (this device included), `rotate_failed` didn't — a missed member's token is never replaced later, so do it there (Settings → Access & security). `rotate_tokens: false` only re-keys. The response re-issues this browser's cookie when this device's token changed. Removing **this** device is leaving → `{ok, left: true}` (no new key, no token change). When the removed device was the one running PR review and issue handling (`github.automation_device`), they move to this device. 404 for a key that isn't a member |
| POST | `/api/fleet/members/{key}/allow` | Let a device removed here back in on this device (Settings → Your computers → **Allow it here**, offered for a `readmitted_elsewhere` row): the tombstone here goes and it is a member again, added now by this device (fires `device.joined`) → `{ok, device, host}`. 404 `{error}` for a device that wasn't removed here by another device |
| POST | `/api/fleet/leave` | Leave the group → `{ok}`: when this device runs PR review and issue handling, `github.automation_device` first moves to the remaining live member with the lowest key (and the others are nudged to pull it); then the members get a tombstone for this device and settings sync turns off here. On its own again, this device runs PR review and issue handling itself. Leaving changes no key and no token, and isn't held against the device: a later join through any member brings it back everywhere |
| POST | `/api/fleet/bootstrap` | `{code?}` → one copyable line that installs MindFlock on a brand-new computer and joins it (`backend.web.core.bootstrap`): `{line, ref, version, pinned, device, code, expires_at, desktop: {download, paste}}`. `line` is `curl -LsSf https://raw.githubusercontent.com/<repo>/<ref>/install.sh \| MINDFLOCK_INSTALL_REF=<ref> sh -s -- --join '<device> <code>'` with `ref` = `v<this device's version>` (`main`, `pinned: false`, for a source build), so the joiner runs the same version. `code` names a live invite to use; without one (or an unknown one) a fresh invite is made. `desktop` is the app's twin: the release page for `ref` and the `<device> <code>` to paste into Settings → Your computers → **Paste a code** (`fleet.classify_code` reads the device from it). Privileged |
| GET | `/api/fleet/readiness` | `{members: {<key>: summary \| {error}}}` — each live member's own readiness, computed BY that member about itself (Settings → Your computers shows it read-only; fixes run on that device). A summary is `{version, deps_ok, missing[], agent: {provider, signed_in: bool\|null}, deferred[], push: {ok: bool\|null, message}, tailscale: {running, key_expiry_days, key_expired, key_warn}, ready, fixes[], at}`; `error` is `offline`, `didn't answer`, or `update MindFlock there to see this` (an older member). This device's own summary is cached 2 min; `?refresh=1` recomputes it. Privileged |
| GET | `/api/fleet/readiness/self` | This device's summary of itself, for another member — the fleet key as bearer (or a privileged caller); 401 with the fleet's `{error, id, epoch, kfp}` otherwise |

Device-to-device, **public** (the auth middleware exempts exactly these four
method + path shapes). Each is validated, rate-limited per client IP (20 a
minute; 90 for the poll and the cancel; 429 when over), and answered only to a
caller on the tailnet (a direct tailnet address, or one `tailscale serve`
forwarded and this machine vouches for) or this machine itself, unproxied —
anything else gets 403 `{"error": "join from one of your devices on the
tailnet"}`:

- `POST /api/fleet/redeem {code, device, host, dns?, fleet_proto,
  runs_automation?}` → the bundle `{id, key, epoch, members, removed}`. 403
  for a wrong or expired code (or a tailnet address that isn't `device`'s).
  5 wrong codes from one address within 10 min lock that address out for a
  minute, doubling with each repeat lockout up to an hour (429 "too many wrong
  codes — wait N minutes"); it never costs anyone else their code. Every live
  code is cancelled only after 20 wrong codes within 10 min from at least 3
  different addresses.
- `POST /api/fleet/requests {device, host, dns?, secret_hash, fleet_proto,
  runs_automation?}` → `{id, code}` (fires `device.join_requested`, and hands
  every reachable member a copy — see below).
- `GET /api/fleet/requests/{id}?secret=…` → `{state[, bundle]}` (the bundle is
  served once).
- `POST /api/fleet/requests/{id}/cancel {secret}` → `{ok: true, state:
  "withdrawn"}`, or `{ok: false, state}` once it was answered; 404 unknown id,
  403 wrong secret.

A caller that came through a local `tailscale serve` proxy this machine can't
vouch for (loopback with forwarding headers) gets a distinct 403 that points
at the fix on THIS device ("only reachable through tailscale serve … choose
Make reachable").

`runs_automation` is the joiner saying it runs PR review / issue handling now
(they run there and one of them is set up). Only when the group hasn't chosen
(`github.automation_device` unset, or naming a device that isn't a live
member) do both sides set it — to the joiner when it runs them, else to the
device that admitted it; the joiner settles it again after its first settings
pull, so a choice the group already made stands.

Member to member, with the fleet key as the bearer: `GET` / `POST
/api/fleet/roster` (gossip of `{id, epoch, members, removed}`, every 30 s),
`POST /api/fleet/rekey` (the next epoch's `{id, epoch, key, members, removed}`
→ `{ok}`; only `epoch == mine + 1` is taken, and it replaces the roster) and
`POST /api/fleet/rotate-token` (replace this device's own access token → `{ok}`,
or `{ok: false, error}` when `MINDFLOCK_AUTH_TOKEN` pins it or saving fails —
the CURRENT key only). The middleware lets these (and the sync `nudge` /
`export` routes) past the token and remote-control gates, because each checks
the key itself and refuses with **401** `{error, id, epoch, kfp}`: this
device's group id, key epoch and key fingerprint (non-secret), so the caller
can tell "I missed a key change" from "it did" from "we hold different keys".
**Approve from wherever you are.** A request waiting on one member is copied
to the others, so the person can approve it on whichever device (or phone) is
in front of them:

- `POST /api/fleet/pending {from, host, requests: [{id, device, host, code,
  created_at, expires_at}]}` — the asked device hands every reachable member
  the CURRENT list of requests waiting on it (on a new request, an answer, a
  withdrawal; an answered one disappears from the copies). The receiver
  replaces what it held for `from` (a live member, not itself), keeps each copy
  no longer than the request TTL, and fires `device.join_requested` with
  `via`/`via_host` for each new one (the bell, a toast, the desktop
  notification — never a second ntfy push) → `{ok, held}`.
- `POST /api/fleet/member-approve {id, code, decision: "approve" | "deny",
  by}` — the answer given on another member (its privileged approve/deny
  route sent it on). The 6-digit `code` must match the request's (403
  otherwise; the request stays pending) → the approve/deny answer; 404 once
  it's gone.

Both take ONLY the fleet key and answer **403** without it — a relayed request
that merely got past remote control, or this device's own token, is refused.
The browser-facing approve/deny routes stay privileged and refuse relayed
requests: there is no generic relayed approve, only this member-to-member one.

`POST /api/fleet/adopt {bundle, from: {key, host, dns}}` (one-click add) takes
only this device's OWN access token, never the fleet key → `{ok,
runs_automation}`; 401 without it, 409 when this device is in another group.

**Update all my computers** (`web/core/fleet_update.py`):

- `POST /api/fleet/update {tag?}` — the owner's browser or CLI (`privileged()`,
  never relayed; 403 otherwise). Starts a rollout to `tag` (a published
  release at or above this device's version; default the newest release):
  every other live member **one at a time**, then this device last. Each
  member is asked through its `update/apply`, then the rollout waits until
  that member's own hello reports the new commit (or, without one, the new
  version) and only then moves on; the first member that fails, rolls back
  (its installer's health check) or doesn't come back halts the rollout.
  A member that runs from a git checkout (hello `install: editable`) is
  asked too: it moves forward on its own default branch, as its own Update
  button would — attaching a checkout that has no branch checked out first
  when that is safe ([self-update](#engine-updates)) — and the rollout waits
  for its hello to report the commit it named. Members that are offline,
  already current, a checkout that can't update (its own `why_not`: another
  branch, uncommitted changes, diverged), not installed by install.sh, or
  too old for the route (404) are skipped with the reason. → the rollout; 409 while one runs, 400 outside a group or
  for a refused tag, 502 when GitHub can't name the newest release.
- `GET /api/fleet/update` → `{state: idle·running·done·halted, tag, version,
  error, started_at, finished_at, members: [{key, host, self, step, detail,
  shell_version}]}` — `step` is `queued·updating·restarting·done·current·
  skipped·failed·not_started`; a member whose desktop app lags says "desktop
  app on X (vY) updates on its next launch" in `detail`. Progress persists in
  `<config dir>/fleet_update.json`. The rollout stays `running` through this
  device's own install and restart (its row follows `update.json`: `done` once
  the new build answers, `failed` and the rollout `halted` when it failed or
  rolled back); one that this device's restart cut off before the other
  members finished reads as `halted`. The fleet key goes to a member only
  while it still matches its recorded name, re-checked on every poll. `GET /api/fleet` carries the same object as `update`, and
  each member row adds `commit`, `install` and `shell_version` from its hello.
- Member to member, **fleet key only** (never this device's own token, never
  the browser `fwd/` relay — `/api/update/*` stays off `_FWD_ALLOWED`):
  `POST /api/fleet/update/apply {tag?}` installs `tag` (default the newest
  release) through the same detached installer as `/api/update/start` → `{ok,
  ref, commit}` or `{ok: true, current: true}` when already on it; 400 for
  anything but a published release tag at or above its own version, 409
  `{blocked: true, install, error}` for a non-install.sh engine (or an
  install already running). A git checkout never takes the tag: it starts
  its own dev update → `{ok, dev: true, ref: <branch>, commit: <its
  upstream tip>, version}`, `{ok, current, dev}` when its branch has nothing
  new, or 409 `{blocked, install: "editable", error: <its why_not>}`. A
  checkout with no branch checked out is moved from here only when it sits
  exactly on a published release tag (`git ls-remote --tags`); any other
  detached commit is 409 ("run `mindflock update` on that machine"). `GET /api/fleet/update/state` → `{version,
  commit, install, blocked, state, ref, error, restart_pending}`. Both answer
  401 `{error, id, epoch, kfp}` to anything but the current fleet key.

#### Reach my computers from anywhere (no Tailscale needed)

The no-Tailscale path between your own devices
([devices-anywhere.md](devices-anywhere.md): design and threat model).
Per device, off by default (`general.devices_anywhere`).

| Method | Path | Body / answer |
|---|---|---|
| `GET` | `/api/devices/anywhere` | `{on, state, text, retry, install, installed, tunnel, github: {state, text}, published_at, found, via_tunnel}`. `state` is `off` / `waiting` (not in a group yet) / `starting` / `on` / `failed` / `needs_github`. `text` is the plain line Settings shows under the switch. `retry` offers Retry, and `install` means cloudflared is missing (the doctor's install plan carries it). `found` lists the devices whose addresses were read, and `via_tunnel` those reached through the tunnel in the last sweep. No address, token or key is ever in it. |
| `POST` | `/api/devices/anywhere` | `{on: bool}` → the status after applying it. On: starts the tunnel, publishes this device's record and reads the others'. Off: stops the tunnel, ingress and proxies, and **deletes this device's record**. 403 for a request relayed by another MindFlock or arriving through the tunnel; otherwise `auth.may_configure`. 400 without a boolean `on`. With the two pairing routes below (same rules), the only way to set `general.devices_anywhere`: `POST /api/settings` drops that field. |
| `POST` | `/api/devices/anywhere/retry` | Try the tunnel and GitHub again now (the status line's **Retry**). Same rules. |
| `GET` | `/api/devices/anywhere/invite` | The live long code for a new device that isn't on this network ([devices-anywhere.md §7](devices-anywhere.md#7-adding-a-new-computer-without-tailscale)): `{invite: {code, expires_at, host, safety, qr_svg} \| null, gone}` (`gone`: why the last code stopped working, e.g. the tunnel restarted; `safety`: the number the new computer shows before it joins). 403 when relayed by another MindFlock or through the tunnel, or not `auth.privileged` (a browser on this computer, this device's access token or the devices' key, or a trusted Tailscale device — each already holds more than a code gives). |
| `POST` | `/api/devices/anywhere/invite` | `{turn_on?: bool}` → `{invite, gone}` with a fresh single-use `mfd1:` code (an older one is cancelled; starts a group of one when there is none). 409 `{needs_switch: true}` while Reach my computers from anywhere is off and `turn_on` isn't set; with it, the switch is turned on first. 503 when the tunnel doesn't come up (the status line says why). Same rules. |
| `DELETE` | `/api/devices/anywhere/invite` | Cancel the live code. Same rules. |
| `POST` | `/api/devices/anywhere/join` | On the NEW computer: `{code, reachable?: bool (default true), confirm?: bool, leave_group?: bool}` → the join status (`state: "joining"`, `via: "anywhere"`); it goes on in the background — follow `GET /api/fleet`'s `join` (`joining` → `finishing` → `joined` with a plain `note`, or `error`). Until `confirm: true` (and `leave_group: true` when this computer has other live members) it answers **409** `{needs_confirm: true, text, safety, safety_text, other_group: {count, hosts} \| null, leave_text}` and nothing is sent anywhere. `reachable: false` leaves this computer's switch AND remote control off. 400 for a code that doesn't parse or while another join runs. Same rules. |
| `GET` | `/api/devices/anywhere/pair-alerts` | `{pending: [{device, host, at}], alerts: [{id, device, host, outcome, at, text}]}` — a device pairing through the tunnel right now (not a member yet), and codes used without the join finishing (`outcome`: `aborted`, `unconfirmed`, `error`, `interrupted`, or `used` — two computers had one code). Also in `GET /api/fleet` as `pairing`. Same rules. |
| `POST` | `/api/devices/anywhere/pair-alerts/change-key` | The alarm's **Change key**: a new devices' key for every member and new access tokens (as removing a device does, this device's own too) → `{ok, rekeyed, missed, rotated, rotate_failed}`; the alarms clear. Same rules. |
| `DELETE` | `/api/devices/anywhere/pair-alerts` | **It was me**: `?id=<alert id>` drops one alarm, no `id` all → `{dismissed, pending, alerts}`. Same rules. |

`GET /api/devices` rows and `GET /api/fleet` `members[]` carry `via`:
`"tailnet"`, `"tunnel"`, or `""` (this device / not reached). Requests that
arrive through the tunnel are held to the access gate as if it were **on**,
even in local mode: public paths only, unless they carry a token or the
current fleet key. They are never "from this machine", and their
`X-Forwarded-For` is ignored (see [Authentication](#authentication)).

### People

The person all of your devices share — an identifier, never a credential
([people.md](people.md)).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/person` | `{id, name, git_name, git_email}` (the id is made at startup if the store has none) |
| POST | `/api/person` | `{name?, git_name?, git_email?}` — `""` clears, an absent field is left alone; `id` is ignored (devices agree on it: pairing, then settings sync). Needs `may_configure` like any synced setting (403 otherwise); 400 `{error}` for a git email that isn't one; 409 while settings.json can't be read. → the person. `POST /api/settings` drops `person.id` the same way |

The pairing payloads carry the inviter's person: `bundle_for(...)` (the redeem
answer and the approved request's bundle) gains `"person": {id, name, git_name,
git_email}`, and so does the `POST /api/fleet/adopt` body; the joiner adopts the
id. The settings-sync export (`GET /api/settings/sync/export`) carries
`"person": {"id": …}` for the tie-break.

### Guest links

Let someone else type into a few of this device's sessions through a link
([people.md](people.md#guest-links--someone-else-in-a-few-of-your-sessions)).
A guest signs in like the owner (`?token=` → cookie), but the gate records the
link and allows per request: anything on `/api/instances/<title>` for a title
the link reaches — the named sessions and their live sub-sessions, whenever
spawned (`guests.reach`) — (writes only on the typing routes: terminal, shell,
send, answer, asking, dialog, prompt, queue, voice, find, messages, thread,
wake, jobs, background, code-map, focus), `GET /api/instances` (only the rows
the link reaches; every other session is absent), `WS /api/events` (their
sessions' envelopes only), a few read-only boot calls (`/api/config` carries
`guest: {label, sessions}` — the whole reach; `/api/prefs`, `/api/aliases`
(the owner's renames, filtered to the reach),
`/api/addons`, `/api/devices`, `/api/providers[/status]`, `/api/setup`,
`/api/person`, `/api/voice[/help]`, `/api/mindflock/status`) and the speech
POSTs (`/api/voice/transcribe`, `/api/voice/speak`, `/api/paste-image`).
Everything else → `403 {"error": "not part of your invite"}` (websocket close
4403). Four of the allowed calls are narrowed to the reach inside their
handlers, because the path alone does not say which session they touch:
`/api/paste-image` needs a `?session=` the link reaches (the same 403
otherwise, and with none: it would write into the owner's config dir);
`POST …/messages` refuses a `from` naming a session off the link (403);
`GET …/thread` lists only the members on the link and what passed between
them (a shared sub-session's parent is usually not on it: `parent` is null);
and `/api/devices` answers with `devices: []`. `WS /api/events` is filtered by
the link as it stands now, so narrowing or revoking a link takes effect on a
stream that is already open, and the public tunnel stops within a second of
the access gate being turned off. The routes below are the owner's: a guest gets the same 403, a relayed
device 403, a change needs `may_configure`.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/guests` | `{links: [{id, label, sessions, created_at, url, phone_url, local_url, local_live}], gate_on, tunnel}` — `url` is the link to send: the public tunnel address with the token (`https://<label>.trycloudflare.com/?token=…`; `phone_url` the same at `/m`), **null while the tunnel is not up**; `local_url` the same on this device's tailnet/LAN address; `local_live` is false while nobody else can open it (the server only listens on 127.0.0.1 — the People screen offers Make reachable instead of the copy). `tunnel` = `{state: up\|starting\|failed\|off, url, installed, error, reason}` (`backend/web/core/guest_tunnel.py`). With links and the gate on, this GET keeps the tunnel up (starts it if it isn't). **The URLs carry each link's token**, so they go only to the person at the computer or the access token (`auth.may_see_own_token`), never to a paired phone: anyone else gets the rows without `url`/`phone_url`/`local_url`, `urls: false`, and the tunnel's state without the GET starting it (the same for the create and update answers) |
| POST | `/api/guests` | `{label?, sessions: [title, …]}` → **201** the link row (URLs as above) plus `tunnel`; starts the tunnel; 400 with no session; 409 while the access gate is off (a tunnel would be the whole machine on the internet) |
| POST | `/api/guests/tunnel` | Ask for the public address: starts the tunnel (or says `installed: false` — the doctor's install plan now carries cloudflared) → the `tunnel` object; 409 with the gate off |
| DELETE | `/api/guests/tunnel` | **Kill the connection**: every link revoked, the tunnel stopped → `{ok, revoked}`. A guest's open websockets close on their next frame (close code 4401) |
| POST | `/api/guests/{id}` | `{label?, sessions?}` — change what the link opens; the URL stays; sockets on a session the link lost close; 400 for an empty list, 404 unknown |
| DELETE | `/api/guests/{id}` | Revoke: the link's open sockets close on their next frame and its token stops working; the last link takes the tunnel down; 404 unknown |
| POST | `/api/guest/name` | **The guest's**: `{name}` → `{name}` — what they are called on the owner's rail (the page asks on open; required before the pill shows). Unique on this rail: another guest's name or the owner's own → **409** `{error, taken: true}`; empty → 400; from the owner's browser → 403. Kept on the link (`GET /api/guests` rows carry `name`; `/api/config` → `guest.name`) |
| GET/POST | `/api/instances/{title}/chat` | The session's chat between the PEOPLE on it (docs/people.md "A small chat"; in memory, last 200). GET `?since=<id>` → `{messages: [{id, from, name, text, ts}], me: {id, name}}`; POST `{text}` → 201 the message (≤2000 chars, control characters stripped; blank → 400), emits `session.chat`. A guest may read and write the chat of a session their link reaches (`from` is `guest:<link>`); unknown session 404; a `<device>::<title>` row 409 (chat lives where the session lives — a peer's `<peer>::<title>` row has its own routes, above) |
| POST | `/api/instances/{title}/focus` | **The guest's** other call here: its page selected `title` (sent on every change and every 30 s) → `{ok, guest: true, focus: {title, ts}}`; emits `guest.focus_changed` when the session changed or they had been away. `GET /api/guests` rows carry `focus: {title, ts} \| null` (null after 90 s of silence). From the owner's own browser a no-op `{ok, guest: false}` |

### Peer links — the safety number, unlinking, the off switch, export

The routes are specified in
[peer-link.md](peer-link.md#engine-integration--contract-servicepy--existing-modules);
the rules a client must expect from them:

- **Before *It matches*** (`sas_verified` on the link), `POST
  /api/peer/links/{id}/share`, `…/share/reopen`, `…/mirror` and `…/export`
  answer **409** `{"error": "Confirm the safety number with <name> first"}`.
  Their side refuses `…/diff`, `…/their-screen`, `…/their-files` and
  `…/their-file` until *they* confirmed it: **403** `"<name> hasn't confirmed
  the safety number yet — compare it with them, then you both press It
  matches"`. Messages work either way. A re-pair (a fresh invite from someone
  already linked) un-confirms it on both sides and emits `peer.state` with
  `sas_changed: true`.
- A refusal by their permissions names the switch: **403** `"<name> turned
  off “see my changes” on this link — ask them to turn it on in People"`
  (`read my files` for the files routes).
- `DELETE /api/peer/links/{id}` and `DELETE /api/peer/links/{id}/share`
  **close** the shared session (agent stopped, folder kept — `unshare`
  answers `{link, deleted: false, folder}`); only `?delete_files=1` deletes
  the session and its folder. When the *peer* unlinks, this side's shared
  session is closed the same way, never deleted; `peer.link_removed` carries
  `by` and `kept_folder`.
- `POST /api/peer/disable` → `{enabled: false, closed: [titles], links: n}`:
  peer links off — listener, relay and connections stop, every shared session
  is closed (kept); every link and share record stays and `GET /api/peer`
  still lists them (`connected: false`). Turning the `peer.enabled` setting
  off and calling any `/api/peer` route does the same. On again, nothing
  reopens by itself: a link whose share is kept shows `shared: true,
  share_open: false`, and `POST /api/peer/links/{id}/share/reopen
  {program?}` → **201** `{link, session}` starts a new sandboxed session in
  that folder (409 when nothing is shared, it's open, or the folder is gone).
- `POST /api/peer/links/{id}/export` → `{branch, repo_path, commits, sha,
  target}`; `commits` is how many commits the branch brought that the repo
  didn't have (0 = nothing new). Every refusal is one sentence, e.g. "That
  repo doesn't have the history the shared folder started from — pick the
  repo you shared from, or a clone of it."
- `GET /api/peer` → `listen.bound`: where the listener really is now
  (`"host:port"`, or `null`); a changed `peer.listen_port` re-binds it.

### Peer links — join by link

An invite is a link to send; the code (single use, 10 minutes, the safety
number, the handshake — unchanged) rides inside it.

- `POST /api/peer/invites` also answers `url`: `<base>/join#<code>`, where
  `<base>` is the public tunnel address guest links use
  (`guest_tunnel.url()`) while it is up, else this device's own tailnet/LAN
  address (the one guest links call `local_url`). The code is in the
  **fragment**, never the query, so it never reaches a server log. `GET
  /api/peer` never repeats `url` (it holds the code), as it never repeats the
  code.
- `GET /join` (no token — see [Authentication](#authentication)):
  "You've been invited to work together in MindFlock", an **Open in
  MindFlock** button (`mindflock://join?code=<code>`, which the desktop app
  turns into its own URL with `#join=<code>`: People → Join someone opens
  prefilled), the code with **Copy code**, and the install fallback. No code
  in the fragment → "This invite link is incomplete".
- `POST /api/peer/join {code}` takes anything holding a code
  (`invite.code_from_text`): the bare code, the whole invite message, the
  invite link (`…/join#<code>`) or `mindflock://join?code=<code>`, either
  link URL-encoded or not. Nothing found → the service's sentence as before.

### Peer links — joint tasks

Peer-link routes live under `/api/peer` and are specified in
[peer-link.md](peer-link.md#engine-integration--contract-servicepy--existing-modules)
(403 for a request relayed by another device; writes need `may_configure`).
A link's joint task — one feature, both agents, one contract
([peer-link.md → Joint tasks](peer-link.md#joint-tasks--contract-jointpy)):

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/peer/links/{id}/joint` | `{joint: null \| {id, brief, proposed_by: "me"\|"peer", created, state: "proposed"\|"active"\|"done"\|"cancelled", reason, mine: {repo_path, repo_name, branch, program, share_id, session_title, error}, theirs: {repo_name, branch, program, shared}, contract: {text, rev, updated, by}, proposals: [{id, by, text, at, state: "open"\|"accepted"\|"rejected"}]}}` |
| POST | `/api/peer/links/{id}/joint` → **201** | `{brief, repo_path?, branch?, program?, contract_text?}` — propose (an empty `contract_text` gets the starter headings; an empty `repo_path` = use the folder the link already shares, or none). → `{joint}`. **409** while one is proposed/active, before the safety number matches, a folder without a working sandbox, a folder while the link already shares one, or `"<name>'s MindFlock is older — ask them to update"`; **400** missing brief / bad folder or branch; **502** peer offline |
| POST | `/api/peer/links/{id}/joint/accept` | `{repo_path?, branch?, program?}` → `{joint, session?}` — goes active on both sides and starts my half's shared session (a failure is `joint.mine.error`, still 200). **409** no proposal from them |
| POST | `/api/peer/links/{id}/joint/cancel` | `{reason?}` — decline / cancel; `reason: "done"` finishes it → `{joint, synced}` |
| PUT | `/api/peer/links/{id}/joint/contract` | `{text}` → `{joint, synced}` — a new revision (rev + 1), written to both shared folders' `CONTRACT.md` |
| POST | `/api/peer/links/{id}/joint/proposals` → **201** | `{text}` (the whole new contract) → `{proposal_id, synced, joint}` |
| POST | `/api/peer/links/{id}/joint/proposals/{pid}/accept` · `…/reject` | → `{joint, synced}`; accept makes it the contract (rev + 1). **404** unknown, **409** already decided |

`synced: false` = the peer was offline; the reconnect resync catches up. Each
link in `GET /api/peer` carries `joint: {id, state, brief_head, contract_rev,
open_proposals, mine_shared, theirs_shared, check?: {verdict, steps, passed}} | null`
(`check` once the joint checklist has steps). Events:
`peer.joint_proposed`, `peer.joint_state`, `peer.joint_contract`, `peer.joint_check`.

The joint checklist ([peer-link.md → Joint check](peer-link.md#joint-check--contract-joint_checkpy));
every route needs an **active** joint (**409** otherwise, **404** without one)
and answers `check` = `{id: "joint:<jid>", rev, by, written, steps: [{id, text,
expect, actor: "agent"|"human", side: "mine"|"theirs"}], mine: {results: {<step
id>: {result: "pass"|"fail"|"blocked"|"", note, at, by: "agent"|"human"}},
tested_sha, at}, theirs: {…}, verdict: "verified"|"failed"|"needs_you"|"in_progress"|"empty"
(`in_progress` until every agent step has a result, unless one is `blocked`),
ask: {state: ""|"asking"|"failed", at, until, error}, theirs_unsupported, link_id}`
(also `joint.check` on `GET …/joint`):

| Method | Path | Body → result |
|---|---|---|
| POST | `/api/peer/links/{id}/joint/check` | `{steps: [{text, expect?, actor?, side?}]}` → `{check, synced}` — a new revision (every result cleared); **400** no usable step; **409** before the safety number matches |
| POST | `/api/peer/links/{id}/joint/check/ask` | → `{check}` with `ask.state: "asking"` — my shared agent writes it (`peer_check write`) within 3 minutes; **409** my half has no shared session |
| POST | `/api/peer/links/{id}/joint/check/answer` | `{step_id, result: "pass"\|"fail"\|"blocked"\|"", note?}` → `{check, synced}` — one of the person's steps on MY side (`""` clears it), or one of MY agent's steps whose current result is `blocked` (its agent couldn't check it: `pass`/`fail` only, recorded `by: "human"`, the agent's note kept as `Agent: …` when none is given); **409** a step on their side, or an agent's step that isn't `blocked`, **404** unknown step, **400** bad result (or `blocked`/`""` on an agent's step) |
| POST | `/api/peer/links/{id}/joint/check/run` | → `{check, steps, synced}` — my shared agent runs my agent steps (their results cleared) and records them with `peer_check`; **409** none of mine, or no shared session |

### Sign in on another computer

Add a Claude Code account on another of your own computers from this one
(`core/remote_login`, `routes/remote_login.py`; [accounts.md](accounts.md#adding-an-account-on-another-of-your-computers)).
The near routes are for the person at this computer only (`auth.privileged`,
not a phone): **403** otherwise.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/remote-login` | Body `{device, agent: "claude", label}` → `{ref, device, name, label, agent, state: "open", left}`. **404** not one of your computers, **409** `{error: "Open <name>'s settings to add an account there.", older: true}` when it doesn't answer this, **400** another agent or a bad name, **502** when its answer's proof doesn't check, its own **409** (an account by that name, a sign-in already open) and **429** (three open) passed on |
| GET | `/api/remote-login/{ref}` | `{ref, device, name, label, agent, state: open\|signed_in\|ended, reason, left, text?}`; `text` once it is over (*"Signed in. mac-mini's accounts list shows Work."*) |
| POST | `/api/remote-login/{ref}/close` | End it there now |
| WS | `/api/remote-login/{ref}/terminal` | The terminal: bytes both ways, `{"type": "resize", rows, cols}` frames; once. Closing it ends the sign-in |

The far side answers `POST /api/remote-login/host` (`{agent, label, nonce}`
→ `{id, account, label, agent, ttl, proof}`), `GET …/host/state`, `POST
…/host/close` and `WS …/host/terminal`, the sign-in's id in the
`X-MindFlock-Sign-In` header, only to another of your own computers: the
fleet key as the bearer header, the remote marker naming a live member, the
link agreeing. **403** `only one of your own computers can open a sign-in
here` otherwise; a caller sees only the sign-ins it opened.

## Config, providers, usage, settings

| Method | Path | Returns / accepts |
|---|---|---|
| GET | `/api/config` | `{default_program, provisioning_available, caps: {git, tailscale, ticketing, github, agent_mcp, team_runs}, home, repo_root, ide_name, onboarded, auth_mode, auth_enabled, fasttrack_depth, fasttrack_default, guest, flock}` — `fasttrack_default` is THE fast-track default batches start on — a list in New, Incoming work's Start together, and `POST /api/runs` with no `policy.lane` (Settings → Projects & git "Fast-track goes as far as": a rung, or `off`, which is also what UNSET reads as; a single new session always starts Off and never reads it); `flock: {request, model}` is the workers request with `{model}` filled in and the model ([Flock mode](#flock-mode-every-prompt-asks-for-workers); also served to a guest — it is just text). `fasttrack_depth` is the rung an explicit depth-less `POST /fast-track` arms (never `off` — unset or Off reads as `pr` there, an explicit-arm convenience only). `caps` reports which optional integrations are usable right now; the UI hides absent features and shows "connect X" guidance wherever they are configured (a Settings screen, or an Incoming work tab via its `data-caps-need`). `caps.github` is true when **either** credential exists (`gh` authenticated **or** a token resolves) and is cached ~60 s (unlike its PATH-stat siblings it shells out to `gh auth status`, and this endpoint is hit on every page load); it gates one-click **Open PR** / **Merge**, and when false those buttons take the browser-URL path rather than disappearing — pushing is unaffected either way. `caps.agent_mcp` is the one non-boolean cap: `{"enabled": bool, "providers": ["claude", "codex"]}`. `enabled` says whether new launches attach the MindFlock MCP (`general.agent_mcp` and the `MINDFLOCK_AGENT_MCP` kill switch). `providers` lists the CLIs that get it automatically. On any error it reads `{enabled: false, providers: []}`. The MCP's `spawn_session` reads it to decide whether a worker can report back (see [mcp.md](mcp.md)). `caps.team_runs` is `{"split": bool, "together": bool, "max_pieces": int}` — `split` / `together` say which team-run shapes `POST /api/runs` accepts yet (both `false` until splits and one-for-all land; the create refuses them with a 400 off the same table); `max_pieces` (an int ≥ 2) is the most pieces a split may have (`MINDFLOCK_MAX_CHILDREN`, the cap on New's "Auto-split into up to N"). The UI shows the One-for-all PR choice, the split box and the Split into parallel pieces… action disabled with "coming next" while they are false |
| GET | `/api/providers` | `{providers: [{name, aliases, label, logo, usage_window, effort, models, capabilities, carry}], default, default_name}`. `carry` is whether moving a session to another computer carries the conversation itself (the CLI's `device_carry`: claude and codex); false, the agent carries on there from a summary, and the Move words say so before the move instead of "nothing is lost". `capabilities` is one row per 1.0 feature, always in the same order (launch, resume, seed, activity, permission, question, plan, wake, usage, mcp, model): `{feature, title, has, words}`; where `has` is false, `words` is the plain sentence to show instead of the control ("Plan first isn't available for Aider: it starts working right away."), else null (see [providers.md](providers.md#the-10-features-evenly-capabilitiespy)). `label` is the agent's display name and `logo` its logo file in `/agents/` (`[provider] label` / `logo`; `""` = show the name capitalised / a grey monogram; see [providers.md](providers.md#name-and-logo-label-logo)). `models` is what a session on that CLI can be started on, best first (`BaseProvider.model_choices`: the provider's `model_ladder` — Claude's `["fable", "opus", "sonnet", "haiku"]`, a custom TOML's `usage_model_ladder` — and only for a CLI a bare model can reach, `auth_profiles.model_route`); `[]` = no Model picker. It is also `[]` when a session with no account pick would run as an API-key / OpenRouter account that routes that CLI (that account names its own models). A pick goes back as `POST /api/instances`'s `profile_model`; sending none leaves the CLI on its own default. `default` is the default agent as configured (a name, alias, path or command); `default_name` the provider NAME it resolves to — the agent a create without `program` (the phone's) launches |
| GET | `/api/usage` | Rolling day/week/month/year token+cost totals per provider (Claude, Codex, …), plus `providers: [{name, label, mode, window, window_note, periods, …}]`. A windowed provider's `window` is `{anchor, end, cost, tokens, budget, percent_used, source: "live"\|"estimate", window_kind: "session"\|"weekly", session?, weekly?, weekly_opus?, extra?, fetched_at?, stale?, backoff_until?}` or `null`. `percent_used`/`end` are the headline window: the 5-hour session window when the plan has one, else (`window_kind: "weekly"`, `session: null`) the weekly cap — then `cost`/`tokens` are the rolling week's and `window_note` is "Your plan has a weekly limit and no 5-hour window.". Claude's live reading is shared per machine (`<run dir>/claude_usage.json`, fetched ≤ once a minute, 429 backoff): through a backoff the last good reading is served with `stale: true` and its `fetched_at` (epoch s); `backoff_until` is when the next fetch may go out (0 = none). See [providers.md](providers.md#one-claude-reading-per-machine). `pools`: `{<agent>: {agent, label, policy, reserve_id, early_pct, updated_at, accounts}}` for Claude and Codex, each account in pool order `{id, label, position, kept, left_out, signed_in, cooling_until, reading, unread}` with its own `reading` `{session, weekly, window_kind, percent_used, end, fetched_at, stale, source: "statusline"\|"oauth"\|"rollout"}` or `null`, and `unread` saying why (`signed_out`, `expiring`, `keychain`, `no_token`, `unreadable`, `no_reading`, `shared_history`: a Codex account in a pool that shares history, none of whose rollouts is known to be its own). `?refresh=1` reads due Claude accounts with their own token (≤ once a minute each; never a token within 10 min of expiry; never renews a login); without it nothing goes over the network for them. See [accounts.md](accounts.md#usage-per-account) |
| GET/POST | `/api/scroll-speed` | `{speed}` ⅓–3 in thirds, applied live to tmux |
| GET/POST | `/api/mobile-scroll-speed` | The phone's own touch-scroll speed (`ui.mobile_scroll_speed`). GET → `{speed, default, min, max, desktop, lines_per_tick}` (`speed` = lines per row dragged, default 3; `lines_per_tick` = what tmux scrolls per wheel tick at the desktop `speed`). POST `{speed}` clamps to whole lines 1–8, saves the synced setting and answers as GET; a non-number is 400 |
| GET/POST | `/api/window-refresh` | The scheduled coding-CLI keepalive: config + per-provider `last_fired` (Settings → Agents) |
| GET | `/api/repos/suggest` | `{suggestions, home}` — folders to offer instead of a bare tree: the recency ladder (`general.last_repo_path` → live sessions newest-touched → the closed-session undo store), the folder the server was launched from, then a shallow sweep of the usual code directories. `POST /api/session-plan` builds its numbered folder menu from the **same** `server._recent_repo_paths` ladder (plus up to three name lookups drawn from the sentence), so the dialog's suggestion chips and a plan can never offer different folders |
| GET | `/api/often-used` | `{projects: [{path, name, short, score, also}]}` — the projects the person uses often, best first, at most 12 (Recently closed's **Often used** row shows 5): every session the person started there and the last time they worked in it, each weighing half as much every 7 days and nothing past 6 weeks (live sessions, the Recently closed store, `worktrees_created.jsonl`; `general.last_repo_path` breaks a tie). Left out: sessions an agent started, shared folders, General and MindFlock's own folders (inbox, base clones, copies), temp folders, and a folder not there now — each folder is looked at in a thread of its own and one that does not answer within 0.4 s (a drive not mounted) is left out. A worktree counts for its main checkout. `name` adds the folder above when two share a name; `short` is the `~` form; `also` lists the other folders that counted for it (a worktree, the same folder through a link). Kept 20 s. Owner only: a guest link is refused as for `/api/repos/suggest` (`backend/web/core/often_used.py`) |
| GET | `/api/repos/recent` | The recent projects Home's plan cards offer: `{repos, home, git}` — the `/api/repos/suggest` folders, each with `branch` (checked out; the short commit when detached), `changed_at` (epoch seconds: the newest of `.git/index`, `.git/logs/HEAD`, `.git/HEAD`) and `github` (its `origin` is on github.com), the git repos most recently changed first. `git` is whether git is installed (without it a session runs in the folder itself). Read from the files under `.git`, no subprocess (`backend/web/core/project_pick.py`) |
| POST | `/api/repos/clone` | The first run's **Clone from a URL…**: `{url, path}` → **201** one `/api/repos/recent` entry for the new clone. `git clone` never prompts (`GIT_TERMINAL_PROMPT=0`, ssh in batch mode): a URL that needs a password fails with git's words. **400** `{error}` for a URL git would not take, no path, no git or a failed clone (a folder it made is removed); **409** when `path` already holds something. Owner only (403) |
| GET | `/api/repos/bases` | Settings → Projects & git → **Per-repo branches**' read-only list: `{repos: [{repo, base: {branch, source, why, note, error}, pr: {…}}]}` for each repository MindFlock knows about (live sessions' checkouts, `repository.url`, `repository.repo_branches` rows; at most 12), resolved by `backend/repo_base.py`. `source` is `repo` \| `setting` \| `default` \| `guess`; `why` reads "main · the repository's default". Never an error status (a fault answers `{repos: []}`) |
| GET | `/api/repos/branches?path=` | The New-session dialog's **Base branch** menu for the folder in its Folder field: `{path, is_git, current, default, branches: [{name, remote, current}], truncated}` — local branches first (the checked-out one on top, then newest-first), then remote-tracking refs (`origin/HEAD` left out), capped at 200 (`truncated: true` past that); memoised 10 s per folder. `default` is what the server cuts from when nothing is chosen (origin's HEAD, else `main`/`master`, else the checked-out branch). A folder that is not a repo answers `is_git: false` with an empty list; only a blank path is **400**. The dialog sends a pick as `base_ref` + `base_branch` (same name) on `POST /api/instances`, and only for a plain new-worktree session — the server refuses the pair for in-place and provisioned ones |
| GET | `/api/repos/project?path=` | What a project's page in Settings set for the repo in the folder `path` (the New-session dialog's Folder field): `{repo, route}` — `repo` is the repo's `owner/name`, or the checkout's real path for a repo with no forge remote (as `/api/repos/bases` names it); `route` is its Default route (`repository.repo_routes`), `""` for your default; `gap` is `{kind: "no_remote", name, why, says, how}` when the repository has no remote (so New says where shipping stops before Start: "acme-api has no remote, so it stops at commit"), else `null` (`core.remote_gap`). Same folders as `/api/repos/branches`; any other folder, or none, answers `{"repo": "", "route": ""}` |
| GET | `/api/repos/find?url=` | The local checkouts of the repository `url` names → `{url, matches: [{path, name, remote}]}`, best first (`[]` when there is none): the `/api/repos/suggest` places plus the provisioning base clone for the URL, kept when one of the folder's remotes is the same repository whatever the transport (`git@host:o/r.git` = `https://host/o/r`); `remote` is the matching remote's name, `origin` preferred. Local git config only, no network. What a session sent here from another of your devices starts in ([Send a session to another device](#send-a-session-to-another-device)). **400** without a url |
| GET | `/api/browse?path=` | Directory listing `{path, parent, is_git, entries}` for the New-session dialog |
| POST | `/api/mkdir` | Body `{path, name}` (single path segment) → `{path}` |
| POST | `/api/paste-image?session=&name=` | Save a file pasted or dropped in the browser (raw bytes as the body) → `{path}`, the **absolute** path the UI then types into the PTY. `?session=<title>` stores it in that session's workspace under `.mindflock_pastes/` (git-excluded, so the agent needs no out-of-tree read); **omitting** `session` — the Assistant window, which has no worktree, and the phone UI — stores it under `~/.mindflock/pastes`. `?name=` keeps a sanitized copy of the original filename so the agent sees `report.pdf` rather than a blob; without it the extension comes from the content type (`image/png|jpeg|gif|webp|bmp`, else `.png` for any other `image/*`, else `.bin`). 400 on an empty body, 413 over 20 MB. Transient: each write prunes its own directory to the newest few pastes. **A session on another computer** (`?session=<device>::<title>`): only from the owner's own page (`X-MindFlock-Person: 1`, never a guest or a relayed request — else 403); the bytes go into Shared files here and are carried to that computer's inbox (core.paste_paths) → `{path, paste_note, paste_sent}`, `path` being where the file is THERE; Shared files' own per-item limit applies (413 with the size); a secret-looking name is 403; a failed carry is 409/502 `{error, paste_failed: true}` and nothing is kept |
| GET | `/api/logs` | Tail of the server log (the UI's System-logs pane, 3 s poll) |
| GET | `/api/addons` | Addon manifests `{addons: [{id, label, managed, frontend}], failed: [{id, file, error, at}]}` — `failed` lists the user extensions skipped at startup (Settings → Extensions and Connections show them) |
| GET | `/api/doctor` | Dependency preflight: git/tmux/agent-CLI/uv checks with per-platform fixes, plus `gh` reported as **optional** (status `info`, detail "not found (optional — only PR create/merge and PR review need it; pushing uses plain git)" — never `fail`, so it can't trip the required-dependency exit); cached ~30 s, `?refresh=1` re-probes — after first re-reading the server's PATH (`pathenv.refresh()`), so a tool an installer just put in a directory created since boot (Homebrew, `~/.opencode/bin`) is found without a restart. Each check is `{id, label, status, detail, fix, docs, cmd, pkg, install, provider, required}`; `required` (added by the doctor addon, `setup_steps.tag_required`, unless the row already carries one) is whether the row can block getting started — every row but an optional extra (Tailscale, tailnet MTU, bubblewrap, cloudflared, local model, cache seeds, clipboard, gh); the setup checklist's *All checks (N)* lists only these. `provider` names the agent on the `agent-cli` / `assistant-cli` / `agent-auth` rows (what the UI's **Sign in to <agent>** button opens a login terminal for) and is `""` elsewhere. An installed agent CLI's `detail` carries its version (`/path/claude — 2.1.295 (Claude Code)`, from the provider's declared `version_args`). A `node` row appears only when a missing agent CLI installs with npm (cline). A `git-identity` row warns when git has no `user.name`/`user.email` (Setup → Connect GitHub fills them in). One `synced-<name>-cli` row (`warn`, `install: true`, so it joins the install plan) appears per agent CLI that settings sync is holding a synced value back for because it isn't installed here (`settings_sync.deferred_providers()`; Settings → Your computers → *Not applied here* → **Install …**). Also carries `version` (the running engine's version) and `state_notice` |
| POST | `/api/doctor/ack-state-notice` | Dismiss the downgrade notice; clears it and the cached payload |
| GET | `/api/doctor` → `install` | `{steps: [{id, label, cmd}], packages: [...]}` — everything missing that this machine needs, as ONE install: every system package in a single package-manager run, then each tool's own installer (`backend.doctor.install_plan`). On a Mac without Homebrew a `homebrew` step (Homebrew's official installer) comes first whenever there is a package to install. Empty `steps` = nothing to install. The script itself is never sent |
| WS | `/api/doctor/install-terminal` | A terminal running that install (rebuilt server-side from a fresh probe; the client sends no command) in the `mindflock_setup_install` tmux session — or, on a host without tmux (usually because tmux is one of the things being installed), under a plain PTY with the same contract: closing the window detaches without killing it, and a reopen replays its output. Reattaches to a run in progress; an error frame when there is nothing to install. **Privileged**: refused (error frame, close 4403) unless the request comes from this machine, carries a credential, or is from a trusted Tailscale device — and never when relayed by another MindFlock |
| GET | `/api/doctor/install-state` | `{running, exit_code}` of that install (`exit_code` null until it finishes). The first read that sees it finished refreshes the server's PATH, so the doctor's re-probe finds what was just installed |
| POST | `/api/doctor/install-close` | `{closed}` — tears the terminal down once the install finished; a run still going keeps going (`closed: false`) |
| GET | `/api/tailscale/health` | Read-only "Tailscale on this computer" (Settings → Your computers card; `backend.tailscale_cli.health`): `{installed, path, kind: native\|app-bundle\|wsl-windows-host, source, os, windows_host, version, backend_state, running, auth_url, tailnet, user, tagged, tags, device: {name, dns, ips, os, id}, magicdns, magicdns_suffix, https, key_expiry: {at, days, expired, warn}, messages, issues: [{id, level: fail\|warn\|info, message, fix?, docs?}], admin}`. `issues` is worst-first, each with its one fix; ids `missing`, `wsl_windows_only`, `not_running`, `sign_in`, `stopped`, `machine_auth`, `starting`, `key_expiry` (warn at ≤ 30 days, fail once expired), `magicdns_off`, `https_off`, `wsl_two_nodes`. `user` and `auth_url` are blanked unless the caller is privileged (`auth.privileged`: this machine, a credential, or a trusted tailnet device) — a pending sign-in URL would let whoever opens it put this device on their tailnet; privileged callers also get `auth_qr_svg`. Reads the shared `status --json` snapshot (≈5 s); `?refresh=1` re-reads |
| POST | `/api/tailscale/login` | Privileged only (403 otherwise, and when relayed by another MindFlock). Starts `tailscale login` (or `tailscale up` when signed in but stopped) in the background and returns within seconds: `{ok, state, auth_url, auth_qr_svg?, error, fix}`. Never waits for the person — poll `/api/tailscale/health`. 409 with `error` + `fix` when it can't (not installed; Windows-only Tailscale from WSL; Linux without operator rights → `sudo tailscale up --operator=$USER`) |
| GET | `/api/mobile` | Mobile URLs + QR payload (Settings → Your phone): `{urls, qr_target, qr_svg, token, local_only, serve_mode, note, shared, phone_app}`. `phone_app` is step 1 on the phone, `{url, qr_svg, login}`: the Tailscale app download page and its QR, and the account to sign in as (this device's login, or on a tagged device the tailnet's one untagged-device owner; `""` for a caller that may not see this device's token). `shared` is the shared phone link (`general.shared_link`): `{enabled: false}`, or `{enabled, name, service, url, advertised, port, tagged, tags, tag, defined, approved, routed, machine, error, error_kind, operator_fix, policy, admin, steps, devices}` (`policy` is one HuJSON block for the policy file — `tagOwners`, `autoApprovers.services`, grants on this server's port and 443 scoped to the owner (`autogroup:member`→`autogroup:self`, tag↔tag, the owner's Tailscale login↔tag, login→the service — never `autogroup:member`→`autogroup:member`; the login only for a caller that may see this device's token, else a marked placeholder), a `tests` stanza — with comments on merging into existing keys): `tagged` / `defined` / `approved` / `routed` are tri-state (`null` = this device can't tell), `approved` is the node's `service-host` capability (not `services/<name>`, which a pending host also has), `routed` whether the service VIPs are in its `AllowedIPs`, and `steps` is the setup checklist `[{id, title, state: ok|fail|unknown, reason}]` (ids `operator`, `tag`, `define`, `policy`, `approval`, `phone`). Once `advertised`, the shared URL leads `urls` (this device's own URLs follow, labelled **This computer**) and is what `qr_target` encodes, with one `token=` per device: this one's plus every paired device's. Saving `general.shared_link` through `POST /api/settings` validates the name (one DNS label, `svc:` prefix optional; 400 otherwise), applies it immediately and returns `shared_link` (the same object) beside `settings` |
| POST | `/api/mobile/shared/recheck` | Settings → Your computers → One link for all computers **Re-check**: re-reads the shared link's setup from Tailscale and re-applies whatever drifted (serve config gone, port or tags changed, last attempt failed). It also re-advertises a tagged host that still isn't approved. Returns the same payload as `GET /api/mobile`. Best-effort, never errors |
| POST | `/api/mobile/ticket` | A phone link that signs in **one** phone, **once**, within **10 minutes** → `{url, qr_svg, expires_at, ttl_s}` (`url` is this device's pairing link, `<origin>/pair#<ticket>.<fingerprint>`, with a third part `.<push secret>` only for the person at this computer itself on its own https address; see [Paired phones](#paired-phones)). The person's own browser only: **403** for a bearer call (every MCP tool and CLI command authenticates that way), a relayed call (`x-mindflock-remote`), a request without a browser's `Sec-Fetch-Site: same-origin\|none`, or a caller `auth.may_see_own_token` refuses. **409** `{pairing: false}` while the gate doesn't take phone sign-ins ([Paired phones](#paired-phones)), **409** when this device has no reachable phone URL. See [Paired phones](#paired-phones) |
| GET | `/api/mobile/phones` | `{pairing, phones: [{id, name, created, last_seen, via: ticket\|old-link, kind: app\|browser, can_type, this}], this, old_link}` — `this` is the id of the phone asking, by its cookie or its Bearer (null on a computer), `old_link` whether this browser still signs in with the shared access token from off this machine |
| POST | `/api/mobile/phones/{id}/rename` | `{name}` (≤ 40 chars) → `{ok, phone}`. 400 empty name, 403 not the person at a browser holding this computer's own sign-in (a paired phone renames no phone, its own included), 404 unknown |
| POST | `/api/mobile/phones/{id}/revoke` | Signs that phone out alone: its credential fails on its next request, which is answered **401** `{error: "This iPhone was signed out", signed_out: true}` ("This phone" for one that isn't an iPhone or iPad; a page saying so for a browser navigation, and its cookie is cleared), and every WebSocket it holds is closed on its next frame (4401, the same words as the close reason). → `{ok}`. The person at a browser holding this computer's own sign-in, or a paired phone signing **itself** out; **403** for a phone naming another phone, a bearer call, a relayed call or a request without a browser's `Sec-Fetch-Site`; 404 unknown |
| POST | `/api/mobile/phones/{id}/typing` | `{can_type: true\|false}`: the phone may type, or only answer ("answer only", see [Paired phones](#paired-phones)) → `{ok, phone}`. It takes effect on the phone's open WebSockets too, on their next frame. The person at a browser holding this computer's own sign-in only: **403** for the phone itself, a bearer call, a relayed call or a request without a browser's `Sec-Fetch-Site`; 400 a non-boolean; 404 unknown |
| POST | `/api/mobile/pair` | **Public while phone pairing is on.** `{ticket, name?, mode?}` trades a pairing link's ticket for the phone's own sign-in. `mode: "app"` (default; the iPhone app) → `{ok, phone_id, phone: {id, name, kind}, credential, cookie: {name}, computer: {name}, addresses: [https origin], plain_http: [{origin, https: false, credential: false}], credential_rule, identity: {alg, pub, fingerprint, tls_key} \| null, can_type}`: `addresses` lists only https origins; the tailnet name and address over plain http are listed apart in `plain_http`, marked as places the credential is never sent (see [Paired phones](#paired-phones), *Where the credential may go*). `mode: "cookie"` (the `/pair` page's web path) sets the credential as the `HttpOnly` keyed cookie and answers `{ok, phone, next: "/m"}` with no credential in the body. `Cache-Control: no-store`. With push (the app only): the request may add `phone_uid`, `push_public_key`, `push_key_proof`, `push_contract`, and the answer then adds `push_public_key`, `push_key_proof`, `push_contract: 3`, or exactly `push_contract: 3` + `push: "none"`, or nothing (see [Paired phones](#paired-phones), *Push keys*); the app's `200` carries `X-MindFlock-Push`. **400** malformed body or ticket, **403** relayed, **403** exactly `{"error": "pair_refused"}` when the phone's push key, uid or proof does not match the QR (the ticket is spent, nothing else is made), **409** `{pairing: false}` while this computer doesn't take phone sign-ins, **410** `{spent: true}` a spent, expired or unknown ticket, **413** a body over 4 KB (a `Content-Length` over it is refused before the body is read, and the body is read with that cap), **429** more than 10 calls a minute from one address (`Retry-After`). See [Paired phones](#paired-phones) |
| POST | `/api/mobile/push/registered` | A paired phone's own credential only, for itself (`relay/CONTRACT.md` §4.1): `{"proven": true\|false}` after every relay register answered `200` → `{ok: true}`, safe to repeat. Ends a hold after a `410`, restarts the 30 quiet days; `false` also sets "needs proving" with its `clear` due at once, then the sender is told (`push_pairs.on_word`). **409** `{error, code: "no_push"}` when this pairing has no push keys here (the phone stops telling it), **400** a missing or non-boolean `proven`, **403** anyone but a paired phone |
| POST | `/api/mobile/push/none` | A paired phone's own credential only, for itself (§2.7): `{"reason": "version" \| "no_key"}` → `{ok: true}`, also when there were no keys. Deletes this pairing's push keys and sender token (no unregister: the phone never registered); the pairing stays signed in. `version` also makes the computer keep the version message for this phone. **400** another reason, **403** anyone but a paired phone |
| GET | `/api/mobile/push` | The person at the computer only (a browser's own fetch with this computer's sign-in; never a Bearer call, a paired phone, a guest or a relayed request: **403**): the app notify channel for Settings → `{on, relay_set, relay_problem, elsewhere, phones: [{phone_id, name, push, held, version_message, last_ok_at, last_problem}]}`. `on` is the setting `notifications.app_push`, `relay_set` whether a usable relay address is known (the switch, `X-MindFlock-Push`, is on when both are), `relay_problem` one sentence when the address set is refused, `elsewhere` one sentence while another MindFlock server on this computer holds the sending (one server per MindFlock home sends; the other sends nothing and takes over when the first stops), else `""`. Per paired phone: `push` whether it has push keys here, `held` its pushes held after a `410`, `last_ok_at` when the relay last accepted a notification for it, `last_problem` one plain sentence or `""`. No key, token, uid or push address (`backend/web/addons/notify_app.py`, `core/push_sender.py`) |
| POST | `/api/mobile/push/test` | Same caller rule: `{"phone_id"}` → one harmless test notification to that phone, waited for → `{ok, result, problem}` (`result` the sender's outcome: `sent`, `gone`, `rate_limited`, `failed`, ...; `problem` one sentence or `""`). One per phone every 10 seconds (**429** with `Retry-After`); **409** `{error}` while the switch is off, with no relay address, or for a phone without push keys; **404** an unknown phone; **400** no `phone_id` |
| GET | `/api/mobile/hello` | **Public while phone pairing is on.** `?nonce=<16–128 of A-Z a-z 0-9 - _>` → `{v: 2, host, nonce, computer, identity, addresses, plain_http, credential_rule, sig}`: `sig` is the identity's Ed25519 signature (base64) over `"mfphone-hello-v2\n" + host + "\n" + nonce + "\n" + N`, then `"\n" + len + ":" + origin` for each of the N https origins in `addresses` (`len` the origin's length in bytes, in decimal): the count and lengths make a dropped, added or run-together origin a different message, and v1 signatures never verify as v2; `host` is the `Host` the request was sent to. The https origins are only `tailscale serve`'s entry MindFlock itself serves (port 443 on this node's name, `/` proxied to this server's port, read from `serve status --json`; a shared link's service never counts). **An empty https list means no address may get the credential**: the app sends it to none and tells the person to turn on Make reachable. The app checks the signature against the fingerprint stored at pairing. A hello proves who signed, not that the channel is safe: it never makes a plain-http address a place to send the credential. 400 a bad nonce, **429** more than 30 a minute from one address or 120 a minute in all, 503 identity unavailable (the keys are made when a pairing code is made, or at start-up with pairing on: never by this call; a 503 runs no tailscale command) |
| GET | `/api/mobile/https` | `{on, url, error, kind}`: whether `tailscale serve` gives this computer's phone page https (`kind`: `gate`, `missing`, `name`, `busy`, `funnel`, `certs`, `operator`, `other` when it couldn't) |
| POST | `/api/mobile/https` | Turn https for the phone on now (what Make reachable does with its save) → the state as GET. The person at a browser who may change settings only (403 otherwise); 409 while tailscale mode is off |
| GET | `/pair` | **Public while phone pairing is on.** What the Camera app opens from the QR: "Connect this phone to <computer>", **Open in the MindFlock app** (`mindflock://pair?origin=<origin>#<the whole fragment>`) and **Use the web page instead** (`POST /api/mobile/pair` with `mode: "cookie"` and only the ticket, then `/m`; choosing it removes the app link from the page). The fragment is `<ticket>`, `<ticket>.<fingerprint>` (32 hex) or `<ticket>.<fingerprint>.<push secret>` (64 lowercase hex, only after a fingerprint); anything else shows "This page needs the code". The code is in the fragment, which the browser never sends; the page removes it from the address bar on load and never logs, stores or sends its third part. `Content-Security-Policy` with a per-response nonce, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`; opening it spends nothing |
| POST | `/api/mobile/phones/adopt` | A phone signed in with the shared access token (an old `/m?token=` link) moves onto a sign-in of its own: recorded as a paired phone (`via: "old-link"`), its own cookie set, this device's token cookies cleared → `{ok, phone}`. **409** while pairing is off or the browser doesn't sign in with the token from off this machine, and on the shared-link host (another device may answer it); 403 for a non-browser call. The phone page calls it on load |
| GET | `/m` | The mobile UI page. `?s=<title>` opens it on that session; `&voice=1` is the voice deep link the two pocket-mode pushes carry — the page offers **Tap to hear <name>** and one tap speaks the session's line and listens ([web-ui.md](web-ui.md#voice-talking-to-a-session)) |

### First start

`backend/web/routes/first_start.py`, `backend/web/core/first_start.py`: Home's
one line on a new install (web-ui.md, *The first start*). The POSTs need
`auth.may_configure` (403); a refusal is `{error}` with its status.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/first-start` | `{due: false}` once onboarded (nothing else is probed). Else `{due: true, agent: {name, label, state: ready\|sign_in\|missing, install}, project: {path, name, kept, commits, files} \| null, git}`: the default agent if installed, else an installed one; `install` (only when missing) is its one install command; `project` is the kept `general.last_repo_path`, else the most recently changed git folder found on this computer (`kept: false`); `files` counts what a first commit would save (untracked, not ignored) |
| POST | `/api/first-start/project` | `{path}`: keep this folder as where Home's first sentence goes (`general.last_repo_path`) → the facts. A folder that is not a git project yet is made one (`git init`, nothing committed; the answer carries `made_git: true`), so the line's next offer is to save its files as the first commit. 400 *That folder isn't there.* / *That's your whole home folder. …* (the home folder itself) / *That folder holds your whole home folder. …* (one above it, or the top of the disk) / *That folder holds other projects (…). …* (a git project inside it, as in `~/code`); 500 when `git init` fails |
| POST | `/api/first-start/scratch` | Make `~/my-project` (or `-2`, `-3`…) with a README and a first commit, and keep it → the facts plus `made` |
| POST | `/api/first-start/commit` | `{path}`: `git add -A` and commit *First commit* in a repo with no commits (the person's git identity, else MindFlock's) → the facts |

### First-run plan and Connect GitHub

`backend/web/addons/onboarding.py`. Every route that writes — a choice, a
token, the git config, a sign-in terminal — is **privileged** (this machine, a
credential, or a trusted tailnet device; never a relayed request): 403
`{"error": "do this on the computer itself (or a signed-in one)"}` otherwise.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/setup` | **The first-run checklist** (`backend/web/core/setup_steps.py`; the empty Terminals view's card, the Setup dialog, the "Setup 3/5" chip and `mindflock init` all draw it): `{steps: [{id, title, required, group, done, at, skipped, status: done\|skipped\|todo}], summary: {done, total, required_done, complete, next}, doctor: {ok, checks, install} \| null, tailscale: {status, detail, fix, docs} \| null, logins: [{name, installed, logged_in, login_cmd, default}], default_provider, report}` in the fixed order `tools → agent_login → repo → github → tracker → phone` (titles *Install Claude Code* — the default agent's product name, `setup_steps.tools_title`; *Install the tools* only when the agent is installed and something else is missing — *Sign in to your agent*, *Start your first agent*, *Connect GitHub*, *Connect your tracker*, *Use it from your phone*). `group` is `start` (the three `required` steps — *Get started*), `connect` (`github`, `tracker` — optional, counted) or `later` (`phone` — optional, folded in the UI and left out of `summary`). State lives in `general.setup` (per device) and is written only by the backend, only forwards: the doctor run marks `tools` (no check fails other than an optional extra — Tailscale, bubblewrap, cloudflared, local model, cache seeds, clipboard, gh) and `agent_login` (the default agent CLI is installed and its auth row is not a warning); the first session create only STARTS `repo` (`started`, carried on that step's row) and the first corroborated *working* reading of any session's agent (`setup_steps.note_agent_worked`, from the activity classifier) marks it done; this route marks `github` when a GitHub credential resolves (a Settings / env token, or the doctor's gh row signed in); saving the first ticket source (`PUT /api/settings/ticketing/sources` with a non-empty list) marks `tracker`; the owner fetching the QR (`GET /api/mobile`) or a phone loading `/m` from off this machine marks `phone`. A store from before `github` existed reads it as skipped once `tracker` was done or skipped. `summary` counts the `start` + `connect` steps only: `done` counts skipped steps; `required_done` retires the Terminals view card, `complete` retires the chip, `next` is the first `todo`. `doctor` is the cached `/api/doctor` body (its checks refresh the first two steps before they are read; each check carries `required`, as on `/api/doctor`); `?refresh=1` re-probes. `tailscale` is the doctor's Tailscale row (status ≠ `ok` → the phone step offers "Install Tailscale" with `fix`). `logins` has one row per registered agent CLI: `logged_in` is `true` on evidence, `false` when the CLI names credential locations and none exist, `null` when it names nothing. `report` is the text a first `mindflock serve` printed at boot (`""` on a later boot) — shown under Settings → Health → System logs → *First-start report*, not in the checklist. `general.onboarded` (in `/api/config`) is now DERIVED: `true` exactly when `repo.done`; a store that still carries the standalone flag is migrated on load |
| POST | `/api/setup/{step}/skip` | Skip an OPTIONAL step (`github` / `tracker` / `phone`): `{steps, summary}` after. 400 for a required or unknown step; **privileged** (`auth.may_configure`, 403). A done step stays done. There is deliberately no route that marks a step done — every step is marked by the hook that observes the thing itself |
| POST | `/api/setup/{step}/unskip` | Undo a skip (the step is `todo` again); same rules |
| GET | `/api/onboarding` | The first-run plan (`backend/onboarding.py`; Setup and `mindflock init` both draw it): `{steps: [{id, title, status: ok\|todo\|skip, reason, …}], next, done, os}` in the fixed order `deps → devices → agent → tailscale → github → repo`. `devices` carries `choice` (`first`/`join`/`""`) and `ask: true` while unanswered; `agent` carries `provider` and `sign_in` (a declared login flow); `tailscale` is `skip` unless joining or joined, else carries `fix`; `github` is `todo` until a token resolves and git has a name and email. While a join is still to come, `agent` and `github` are `skip` (joining brings the default agent and the token; never the sign-in). `next` is the first `todo` — Tailscale when it is what blocks a chosen join. Doctor results are reused for 20 s; `?refresh=1` re-probes. An unprivileged caller never sees the GitHub login, in any step (`connected` for a done `github` step; "your GitHub token" in a still-todo one) |
| GET | `/api/github/status` | `{connected, source: settings\|env:GH_TOKEN\|env:GITHUB_TOKEN\|gh-cli\|none, login, scopes[], user_error, gh: {installed, authenticated}, methods: [device?, gh?, token], device_flow_configured, token_url, identity: {name, email}, identity_suggested: {name, email}, credential_helper, flow, push_target: {repo, name, remote}}` — never the token. `push_target` is what **Check I can push** will ask, said before the click: the remembered repo (`general.last_repo_path`), its folder name and its `origin` URL (`""` for any that is unknown; local git reads only). `methods` is what this computer can offer, best first: `device` when an OAuth App client id is configured (`$MINDFLOCK_GITHUB_CLIENT_ID` / `github.oauth_client_id` / the build's `DEFAULT_GITHUB_OAUTH_CLIENT_ID`; `device_flow_configured` says so explicitly, so the dialog can print "Device flow is not configured in this build" instead of a dead button), `gh` when gh is installed, `token` always. `identity` is the GLOBAL git config; `identity_suggested` the account's name and `<id>+<login>@users.noreply.github.com`. An unprivileged caller gets only `{connected, source}` |
| POST | `/api/github/device/start` | Start GitHub's device flow → `{ok, state: "pending", user_code, verification_uri, expires_at, interval}` (the device code stays on the server). 409 `{ok: false, error}` without a client id or when GitHub refuses |
| POST | `/api/github/device/poll` | Advance it by at most one request to GitHub, never faster than its `interval` (`slow_down` adds to it) → `{state: pending\|done\|expired\|denied\|error\|idle, login, error, …}`. On `done` the token is saved as `github.token` (and stamped for settings sync) |
| DELETE | `/api/github/device` | Forget the flow → `{state: "idle"}` |
| POST | `/api/github/token` | `{token}` → checked with GitHub (`GET /user`) then saved as `github.token` → `{ok, login, error}`; 400 when GitHub rejects it (an unreachable GitHub saves it and says so) |
| WS | `/api/github/gh-login-terminal` | `gh auth login --web --git-protocol https --hostname github.com && gh auth setup-git` in a terminal (tmux, or a plain PTY); the command is fixed server-side. Closes 4403 for an unprivileged caller, 4500 without gh |
| POST | `/api/github/gh-login-close` | Tear that terminal down → `{ok}` |
| POST | `/api/github/import-gh` | Copy `gh auth token` into `github.token` → `{ok, login}`; 409 while gh isn't signed in |
| POST | `/api/github/identity` | `{name, email}` → `git config --global user.name/user.email` → `{ok, name, email}`; 400 for a blank name or an email without `@` |
| POST | `/api/github/git-credential` | Let git run **outside MindFlock** push to github.com over HTTPS with the connected sign-in (inside it, git already uses the sign-in as a per-process helper — see *GitHub credential* in [configuration.md](configuration.md)): `gh auth setup-git` when gh is signed in, else `credential.https://github.com.helper = !mindflock git-credential` in the global git config — refused (409) when git already has a helper for GitHub → `{ok, helper: gh\|mindflock, error}` |
| POST | `/api/github/push-check` | Body `{repo}` (default `general.last_repo_path`; a POST so the Origin check applies). `repo` must be the remembered repo or a session's folder or worktree — **400** for any other path → `{ok: bool\|null, repo, remote, id, message, fix}`: a `git push --dry-run` of HEAD to a scratch ref on origin with `GIT_TERMINAL_PROMPT=0` and, while a sign-in is connected, `mindflock git-credential` as git's helper for github.com (changes nothing; authenticates exactly as a session's push will, same helper). `id` names the cause when it fails (`https_auth`, `ssh_auth`, `identity`, `forbidden`, `not_found`, `other`); `ok: null` without a repo (*No project folder yet — start a session, then this checks its repo*) or without an origin — then `id: "no_origin"`, the message names the repo by its folder (*repo has no remote called origin yet, so there's nowhere to push*, never an absolute path) and `fix` is `git remote add origin <url>` |

## Session events (WebSocket)

### `WS /api/events`

Live stream of the server-side session event bus (see
[docs/extensions.md](extensions.md)). Every frame is one JSON envelope:

```jsonc
{"seq": 42, "event": "session.status_changed", "session": "sc-19815",
 "old": "loading", "new": "running", "ts": 1719900000.0, "data": {}}
```

Events: `session.created|started|create_failed|deleted|paused|resumed|status_changed|
activity_changed|stage_changed|setup_started|setup_finished|check_started|
check_finished|budget_exceeded|budget_raised|prompt_sent|queue_changed|
usage_restored|turn_ended|question|message|presence_changed|driver_changed|
pr_state_changed|pr_review_changed|test_plan_ready|
test_plan_failed|test_plan_due|test_plan_checked|test_plan_step_failed|
test_plan_settled|test_plan_gave_up|setup_approval|
red_zone_blocked|red_zone_breached|red_zone_tampered|renamed|quiet_changed|sleep_changed|moved|
move_failed|teardown_failed`, `guest.focus_changed` (plus addon-originated `addon.*`).
`session.teardown_failed` (`data: {id, title, step, error, folder, wipe}`): a
closed or deleted session could not be fully cleaned up behind the answer —
its tmux session is still running, or its folder could not be removed — after
three tries. It stays listed (`GET /api/leftovers` → `teardowns`) until `POST
/api/teardowns/{id}/retry` finishes it.
`session.sleep_changed` (`old`/`new`: `awake`·`asleep`; `data: {sleeping,
reason}`) is a session's agent put to sleep or woken: the row's `sleeping`
changed and its activity did not, so pages re-read `/api/instances` on it.
`session.quiet_changed` is a quiet session (an agent check, the row's
`quiet`) opened as an ordinary one (`POST /api/instances/{title}/unquiet`;
`data: {quiet: false}`): pages re-read `/api/instances`, so its pane and rail
row appear in every open window. `session.renamed`
is a session renamed (`POST /api/instances/{title}/rename`): `session`/`old`
= the old title, `new` = the new one, `data: {from, to, name, title}`; every
open page moves its per-title state (order, grid, layouts, drafts, …) from
`from` to `to`. Without `data.to` it is a legacy alias delta (`POST
/api/aliases`; `new` = the label, `""` when cleared) and pages re-read
`/api/aliases`. The boot seed `POST /api/aliases {aliases}` now renames every
live session whose alias is a free, valid name to it and answers `{aliases,
renamed: {old: new}}` (the aliases left are the ones that could not migrate).
`guest.focus_changed` is a guest link's page selecting a session (`data:
{link, label, title, joined}`): the owner's rail moves the guest's pill. `session.pr_review_changed` reports a
*reviewer's* verdict on the branch's open PR (`"" → approved →
changes_requested`), read off the PR's review list rather than from
`mergeable_state`, which cannot express "approved"; like `pr_state_changed` it
is seeded silently on first sight and an empty verdict never counts as a
transition, so a rate limit or an expired token can never read as a withdrawn
approval. `session.budget_exceeded` (J5) fires when a
session's estimated cost first crosses the configured
`general.session_budget_usd` — `data: {"cost": <float>, "budget": <float>}` —
once per session until the server restarts or the budget is changed.
`session.prompt_sent` fires when the drain loop auto-sends a queued prompt
(`data: {"text", "remaining", "loop"}`); `session.queue_changed` fires on any
queue edit (`data: {"pending", "enabled", "loop"}`), and when the queue
starts or stops holding: on its workers (`data.waiting_on`, `data.waiting`)
or because the launch gate's queue is full so its agent can't be relaunched
(`data.waiting`: the reason, `""` once it clears — once per episode, not per
drain pass). `session.usage_restored`
fires once per reopening of a provider's usage window — emitted by the same
drain-loop pass that nudges sessions parked on a limit screen to carry on
(`data: {"resumed": <bool>}`, false when `general.resume_on_usage_reset` is
off). It only ever fires for sessions that had actually run out, so it is the
"your usage is back" signal; running *out* is `session.activity_changed` with
`new == "limit"`. `session.turn_ended` is the one that says an agent has
**finished** (`data: {"idle_for": <float>, "say", "has_question", "source",
"question"}` — the dwell, the spoken line, and the question it ended on) —
see below. `session.question` says a turn **ended on a question asked in
prose** (`data: {"title", "text", "ts", "kind": "question", "say"?}` —
`text` is the row's `asking.text`, `ts` the reply's stamp, `say` its spoken
line when it has one): once per distinct reply, on the settled-idle pass
that first sees it (the normal working→idle transition, a turn the poll
missed, or a reply file that landed a tick late), after the boot quiet
window; a reply that asked before the server first saw the session (a
restart) is never announced, nor one a person answered straight in tmux. A
**dialog** is still `session.activity_changed` with `new == "clarify"`.
Shell hooks (`~/.mindflock/hooks/session.question/`) get it like any event.
`session.answered` says a **prompt was answered** through MindFlock (`data:
{"dialog_id", "seq", "by": "user"|"agent"|"pane"}` — `POST /answer` with a
settling key, or a settling key typed into the session's terminal while a
dialog was up; `dialog_id` / `seq` are null when the answer named none): every
window drops that session's card, row state and count at once, and the server
re-reads the row at 0.15 s, 0.5 s and 1.2 s until it no longer shows that
prompt, so what the agent does next (`session.activity_changed`) follows
within a moment instead of at the next tick. The answer marks its card
answered itself: `GET /api/decisions` and `GET /api/outbox` leave that ask
out from the answer on, while the row still shows it (the row reads
`clarify` until the agent's next hook or the next look at its screen,
seconds later while a tool runs), and the list is rebuilt and
`decisions.changed` sent at once rather than after its 0.5 s debounce. A
row that shows another prompt (another `dialog_id` or `seq`) is a card
again at once; the mark lasts 30 s at most. A pick on one **step** of a
question in steps that leaves the question up (a choice on a tab with
another after it, the next question or the review, or a box ticked in a
multi-select) is `session.step_answered` instead, never `session.answered`:
`data` as above plus `{"step", "of", "goes_on": true}` (`step` the tab
answered, 0 first; `of` the number of tabs). The card stays and the row is
followed the same way, so the next tab arrives with the row. A client that
doesn't know the event keeps the card, which is right. Escape, "Chat about
this", the review's Submit / Cancel and a pick on the last tab end the
question: `session.answered`. Keys typed straight into the terminal
(`by: "pane"`, `dialog_id` and `seq` null) are judged the same way on the
screen the session's probe last read (`agent_io.pane_keys`, no extra
capture): a step is `session.step_answered`. That screen can predate an
earlier step typed moments before, so a pick on the last tab may read as a
step: the card then stays until the row is read again, never drops and
comes back. A `session.activity_changed`
with `new == "clarify"` carries `data.asking`, the row's own `asking` — and
for a parsed permission or choice prompt `asking.dialog` is the prompt in
`GET /dialog`'s shape (`id`, `seq`, `question`, `command`, `options`), so a
card paints its question and its buttons from the push. A question-tool
prompt (`kind: "select"`) is not pushed: its tabs and keys are read from the
colours, which only `GET /dialog` captures.
`session.presence_changed` fires when someone opens or closes a terminal on
the session, starts typing, takes or releases its keyboard, or it changes
owner (`data: {owner, driver, driver_name, viewers}` — the row fields).
`session.driver_changed` fires when the keyboard changes hands: `old`/`new`
are person ids (`""` = nobody), `data: {reason, name, previous_name}` with
`reason` one of `take`, `attach` (first terminal on a free session), `input`
(a keystroke on a free session), `release`, `left` (the driver's last
terminal closed) or `idle` (10 minutes without their input) — it is how the
previous driver hears they lost it.
`session.message` fires on the **recipient** whenever a message is left for it
([Inter-agent messages](#inter-agent-messages)). Its `data` is `{id, from,
kind, text, delivery, status?}`. `from` is `""` for the CLI or an external client.
`text` is the first 200 characters, flattened to one line. `delivery` is
`delivered`, `pending` or `held`: typed in already, waiting for the agent to
be idle, or kept in the inbox. A `kind: "result"` event also carries `status`
when the report has one: its `data.status` (`done`, `blocked` or `failed` from
`report_result`), sanitized and cut to 24 characters, so the UI can say how a
worker finished without fetching the message. The three
`session.red_zone_*` events (see [Code map & red zones](#code-map--red-zones))
carry `data.detail`, a sentence for humans that notification templates fill as
`{detail}`: `red_zone_blocked` `{count, zone_ids, patterns, paths, tool,
push, kind, detail}` (`push: true` = a refused `git push` / `gh pr` /
GitHub-MCP write, "blocked a push (zone breaches committed on this branch)";
`kind: "green"` = edits outside the green scope, one per work cycle whatever
the file: "blocked 2 edits outside the green zone(s): a.py, b.py"),
`red_zone_breached` `{paths, patterns, total, blocks_push, kind, detail}`
(`patterns` holds `"outside green"` for a green breach; `detail` ends with
what the breach blocks — only a committed change blocks a push),
`red_zone_tampered` `{what: "guard"|"hooks"|"store", detail}`. They are seeded
rather than boot-gated. The notification-center
bell (frontend) curates these into a "what happened while I was away" feed.

`session.activity_changed` transitions **into** `idle`, `clarify`, or `limit`
are debounced server-side (~3s settle window, i.e. one extra ~4s tick): a
single poll can misread a busy pane as idle, and every consumer of this event —
ntfy pushes, desktop notifications, clarify toasts, shell hooks — would
otherwise fire on the flicker. A reading that reverts before it settles emits
nothing at all; transitions back to `working`/`offline` are instant. The
settle parks only **non-authoritative** (pane-read) readings: an idle the
`Stop` hook reports is authoritative and announces at once — now when the
reply lands rather than on the tick — while a pane-read idle published by
the reply watch (below) still waits for a later tick to confirm it. A
`clarify` the dialog watch (below) saw hold still across two captures
(`screen-stable`, in `agent_state._AUTHORITATIVE_SOURCES` beside `marker`
and `exit`) is authoritative too and skips the settle; a first sighting, a
single frame, still waits for it.

**The spoken line rides the two "it finished" events.** A
`session.activity_changed` into `idle` carries `data: {say, has_question,
source, question}` — the session's [spoken record](#voice-talking-to-a-session-from-the-phone)
(the `Say:` line of the reply that just ended, else its digest); every other
transition keeps `data: {}`. `session.turn_ended` carries the same keys
beside `idle_for`. `question` is the question the session is asking right
now (the row's `asking.text` when its kind is `question`), else `null` — on
both events, whether or not `say` is. Each event is its own **channel** with its own memory: a
channel remembers the `(ts, say)` it last announced per session, and `say`
is `null` (`has_question: false`, `source: "none"`) when no reply newer than
that exists — a session that goes idle again without a new reply (a `/clear`,
a boot to a bare prompt, a wake, a CLI whose hook files no reply) never
re-speaks its last words, while the two events, which fire for the same turn
seconds to a minute apart, each carry it once. The phone page listens to the
fast `activity_changed` (its instant cue); the ntfy push body reads
`turn_ended`. The memory is dropped with the session.

**A filed reply republishes its session at once.** When the `Stop` hook
files `<session>.reply.json`, `server._reply_watch_loop` (watching the marker
directory through `core/state_events.ReplyWatch`) calls `_republish_reply`
for that one local session within ~0.1 s instead of leaving it to the next
4 s tick: it drops the session's activity/asking/last_turn/last_say probe
memos, recomputes just those row fields (`activity`, `activity_since`,
`asking`, `background`, `last_turn`, `last_say` — git and diff state stay on
the tick), patches them into the published snapshot and runs the same
`_emit_state_changes` the tick does. Boot-quiet, the settle window and each
channel's `(ts, say)` memory therefore apply unchanged, and the next tick
does not repeat the announcement. For hook CLIs the idle
`session.activity_changed` and its `say` keys arrive at turn end; CLIs with
no `Stop` hook get no speedup. `session.turn_ended` is **not** hastened — its
dwell still runs on the tick. What is hastened is the review card alone:
when the end is the agent's own word (the marker lane, authoritative for
the idle reading, or the reply file) and nothing is queued, in flight,
typed or mid-chain, `session.turn_finishing` (`data: {"withdrawn": false}`)
fires at once, once per cycle of work, and Ready to check files its card
from it with no push (`todo.review` `new: "changed"`, reason `early`). The
confirmed `session.turn_ended` (or a `report_result`) confirms the card and
sends the push (`new: "ready"`). If the agent works again first,
`session.turn_finishing` fires with `withdrawn: true` and the card, if
nobody acted on it, is taken back; that session then waits the full dwell
until a turn end is confirmed, so a card never flickers twice. A tick that started before a reply
republished its session read it as `working`: that tick skips the session's
emit and publishes the fresher row in place of its own
(`_reply_superseded`, `_keep_reply_rows`), so the chip never flicks back.

**A dialog republishes its session within ~0.3 s.** A permission or choice
prompt used to reach the rows only on the 4 s tick (and its
`session.activity_changed` ~3 s after that, past the settle).
`server._dialog_watch_loop` (every 0.1 s, `_DIALOG_WATCH_INTERVAL`) drives
`core/state_events.DialogWatch` over the rows last published `working` (or
`clarify`, to see the dialog leave) on this device — idle, offline, remote
and paused rows are never captured, so idle sessions cost nothing. Two
triggers:

- **the hook marker** — Claude's `PermissionRequest` / `Notification`
  hooks and Codex's `PermissionRequest` hook write `clarify` into the
  activity marker in place (the directory's mtime does not move, so it is
  one `stat` per working session per poll, the file read only when its key
  moved). A `clarify` there makes the session *urgent*: captured every poll
  until the dialog is drawn; if no parser saw a dialog within 1 s it is
  handed over without a screen and the full probe reads the marker;
- **the screen** — every working row whose CLI has a dialog parser is
  captured every 0.3 s, `clarify` rows every 1 s; all of a poll's captures
  go through **one** tmux client (`agent_state.capture_visible_many`:
  `display-message` header with a per-batch nonce + `capture-pane` per
  session, chained with `;`, the rest re-run when a dead session stops the
  chain), at most 8 sessions a poll, urgent then longest-waiting first. A
  capture whose text hashes as the last one is not parsed again
  (`agent_state.dialog_fingerprint`: the same test as `_agent_activity`'s
  screen layer, never a limit screen, cursor moves don't change it).

**CPU bounds:** past a 1-minute load of 0.75 per CPU the screen intervals
stretch linearly up to 6× at 2.0 per CPU, and critical memory pressure reads
as maximal load (marker stats keep their pace). Measured with 10 animating
working Codex sessions: ~4 % of one core in all (32 captures/s in 6 tmux
calls/s), lost in the tick's noise on a whole server. Each hand-over calls
`_republish_dialog` — the reply watch's path (`_republish_fast`) for the two
fields a dialog changes, `activity` / `activity_since` and `asking`, with
the watch's own capture classified **before** the CLI's report
(`_agent_activity(..., screen=)`; `claude agents --json` takes ~0.4 s and a
parsed dialog outranks it). Boot-quiet, the settle and the tick race guard
(`_REPLY_REPUBLISHED_AT`) apply unchanged. A first sighting patches the row
at once (measured 0.05–0.3 s after the dialog is drawn) and its event parks
in the settle as before; the same dialog fingerprint seen again at least
0.15 s later is the confirmed **`screen-stable`** reading, which skips the
settle, so `activity_changed` follows ~0.2 s after the row (measured
0.25–0.5 s from the draw; one ntfy push). `screen-stable` is only ever a
`clarify` source — the idle consumers (queue drain, turn-end dwell) never
see it. A dialog on a row the tick still reads `idle` waits for the tick.

A **sleeping** session's `offline` is not announced at all
([session-engine.md](session-engine.md#sleeping-agents)): the emitter records
it as `sleeping` and stays silent on the way in and on a wake back to `idle`,
so no channel says "agent offline" for an agent stopped on purpose. Any other
move out of it is announced with `old: "sleeping"` (a woken agent that starts
working, or lands on a dialog).

That settle is a **flicker** filter and nothing more: it can only suppress a
reading that reverts. "The agent has finished" is a different question, and
`session.activity_changed` with `new == "idle"` is the wrong event to answer it
with — the CLI's Stop hook fires at the end of every assistant turn, so the flip
happens ten times in a ten-turn conversation, between two prompts of a draining
queue, and once more for a window that has merely been re-opened (attaching a
pane relaunches a dead agent, which then parks at an empty prompt). **`session.
turn_ended`** is the fact that answers it, and it asserts three things at once:
work by the agent was *corroborated* in its current tmux incarnation, it has been
idle continuously for the evidence-tiered dwell (next paragraph), and no queued
prompt is waiting to wake it. It is emitted once per cycle of observed work — the evidence is
spent on emit and re-earned by the next armed `working` reading — so a session
left idle overnight announces itself once.

The dwell is **tiered by the evidence's strength** — `agent_state.work_evidence`
— because it only has to buy the confidence the evidence lacks: 12s when the
CLI's own hook report both armed the work AND delivered the idle (the fast lane
requires the END to be authoritative too — marker-armed work whose idle came
from a pane misread takes the slow lane outright), 25s for status-line-armed
work (pane CLIs), 45s for the CPU backstop. The hazards the old flat 45s
blanketed are now **exact gates**: recent human input (both terminal
websockets, `/send`, send-now — plus `tmux list-clients` client activity at
announce time, for people attached to tmux directly), a queue send-grace
(`peek_next` reads None the instant the last prompt is *popped*, which is at
tmux-typing time — the drain's own `armed`/`sent_at` record covers the
in-flight window), and fast-track (held exactly while the Fast-track record
reads `running` *and its driver lease is live* — a wedged chain the driver
cannot step goes lease-stale and announcements resume). The working→idle
marker transition also forces a **fresh limit-screen probe** (a forced miss
never refreshes the probe throttle, so a banner that paints late is caught by
the next tick's re-probe), closing the old 15s probe-cache blind window.

An **authoritative idle/clarify skips the 3s activity settle** entirely — a
hook marker cannot misread a frame, so the chip and the default-on
**Needs you** push react within one tick. `limit` never skips: both
marker-branch limit reclassifications are pane captures, and one frame can
misread scrollback or quoted output — so the default-on "ran out of usage"
push keeps its two-sighting guard whatever triggered the reading.

*Corroborated*, because a `working` reading is not by itself evidence of a turn.
A reading paints the chip; only some readings may interrupt a human. The ladder
(`agent_state._verdict`'s `arms` argument):

- the **CLI's own report** — a fresh hook marker or live agent query — arms at
  any duration. A hook fires because a prompt was submitted or a tool ran;
- the provider's **live-turn status line** (Claude's `esc to interrupt`, a
  climbing token counter) arms too: it is on screen *because* a turn is running,
  which covers a marker that went stale mid-turn;
- a **busy process tree alone does not**. A parked Claude session's own
  auto-updater crossed `_CPU_ACTIVE_JIFFIES_PER_S` for one 4s poll, read as
  `working` for ~12s — past the settle above — and 45s later announced a turn
  its transcript shows never happened. `/clear`, a GC pause and a compile all
  cross that line as well;
- a CLI that does **not** report for itself keeps a CPU backstop: an unbroken
  busy run of `_CPU_ONLY_ARMS_AFTER_S` (20s) arms, which no single spike
  survives (`hard_since`/`proof` are cleared by EVERY non-working reading,
  whatever layer delivered it, so a run can never straddle an agent death, a
  Stop hook, or a relaunch). Such a provider's only other signal is a
  status-line regex, and a regex can be wrong — losing the announcement to a
  reworded hint would be worse than the spike the strict rule guards against.
  No backstop where the CLI's hooks are actually *speaking* (a marker was read
  this poll): those have two independent signals already, and the phantom this
  ladder exists to kill was one of theirs. A CLI that merely *declares* hooks
  while its marker never appears (an older codex build, a failed install)
  keeps the backstop — declared capability is not observed capability.

Of the bundled providers, Claude and Codex report through hooks; aider,
antigravity, cline, goose and opencode are covered by their status line, with
the CPU backstop behind it. `test_provider_activity_patterns.py` pins that
roster, so a provider added with no signal at all shows up as a failing test
rather than a silent notification. The backstop's 45s is chosen to sit above
every other idle dwell in the app (`_QUEUE_IDLE_SETTLE` 12s,
`autopilot.IDLE_SETTLE_S` 30s), so the queue drains and a fast-track chain
decides the agent is done *before* anyone is told the work finished; the
faster tiers don't need that ordering, because the send-grace and fast-track
gates above check those hazards exactly instead of outwaiting them.

For ~30s after the server process starts (including a Settings-triggered
restart, which re-execs), the `status/activity/stage_changed` diff events are
swallowed entirely and `session.budget_exceeded` arms without emitting:
rediscovered sessions first register as loading/offline and then "transition"
to whatever they were parked in before the launch, which used to re-announce
the standing state of every session on every boot. The state snapshot still
updates during the window, so transitions after it diff against the truth.

On connect the server sends a **hello frame first** (L4): `seq: 0, event:
"hello"` with a `server_time` field (the server's clock), so clients can tell
replayed one-shot events (envelope `ts` < `server_time`) from live ones without
trusting their own clock — `mindflock.events.isReplay(env)` wraps this on the
frontend (L6). Then the ring-buffer backlog (~100 envelopes) is replayed;
`?since=<seq>` skips envelopes already seen, making reconnects lossless within
the buffer. Delivery is exactly-once per connection: an event emitted while the
backlog is being sent reaches the client from the backlog only, never twice
(seq-tracked). Clients only listen; a slow client loses events (bounded queue)
rather than blocking the server.

## Addon routes

**Ticket Ingestion** (addon id `mindflock`, prefix `/api/mindflock`) — controls the
pipeline as a managed subprocess (`python -m backend.ticket_ingestion` from the
repo root, own process group, one per MindFlock home via
`~/.mindflock/pipeline.lock` — plus the legacy per-root `.mindflock-pipeline.lock`;
also detects and can stop an externally-started pipeline):

| Method | Path | Returns |
|---|---|---|
| GET | `/api/mindflock/status` | `{running, pid, since, log, available, …}` — also `pr_enabled` / `issues_enabled` (switched on AND run on this device), `automation_here` (this device runs PR review and issue handling: always on a lone device; in a group, the member the synced `github.automation_device` names, else the lowest-keyed live member) and `automation_device` (where it doesn't: that member's host, `""` when this device runs them — and also `""`, with `automation_here` false, while this device can't yet tell which member it is, i.e. before Tailscale is up). Incoming work shows *runs on <device>* from these. `running` / `pid` / `since` also cover a pipeline this server started before it re-exec'd itself (bind-fallback re-exec, self-update): the controller re-adopts it, and `since` is the lock file's mtime. `last_error` is the current problem or `null`: `{kind, message, at, source}` with `kind` one of `auth` (a tracker or GitHub refused the token — `source` names the ticket source id, the provider, or `GitHub owner/repo`), `config` (a source the pipeline skipped over a missing/invalid field — `source` + `field`, e.g. `sc` / `member_id`), `network` (a connectivity failure; `net_error` is its boolean twin) or `crash` (the child died). While running it is the skipped source first, else the newest auth/network line in the log tail from the last 180 s (a standing failure re-logs every poll and holds; it clears on its own after recovery). `config_errors` lists every skipped source (`[{source, field, message}]`). Once the child this server started has exited, `exit_reason` says why (`configuration error`, `crashed`, `exited with code N`, `killed by signal N`, `exited (another pipeline holds the lock)`) and `last_error` carries the pipeline's own exit record: a `config` error adds `fields` (the paths it listed, e.g. `ticketing.member_id`). Both are `null` while it runs and reset by the next start. `other_server` is `{pid, port}` when the running pipeline was started by ANOTHER live server sharing this MindFlock home (one pipeline runs per home: this server's own child exited 0, and is not restarted while that one runs), else `null`. `env_override` is `{provider, hides_ui_sources: true}` while `MINDFLOCK_TICKET_PROVIDER` pins the pipeline to an env-built source (every source saved in Incoming work is ignored), else `null` |
| POST | `/api/mindflock/start` | starts it (400 if no `config.toml`) |
| POST | `/api/mindflock/stop` | stops it (SIGTERM → SIGKILL of the process group) |
| WS | `/api/mindflock/logs` | read-only `tail -F` of `logs/ticket-ingestion.log` |

**Assistant** (addon id `assistant`, prefix `/api/assistant`) — one long-lived
`claude` tmux session in `~/.mindflock-assistant` (repo-independent). Its todo
routes are kept for the reminder dialog and older clients; they read and write
the one [To-do](#to-do) store:

| Method | Path | Returns |
|---|---|---|
| WS | `/api/assistant/terminal` | Interactive chat PTY |
| GET | `/api/assistant/state` | `{"activity": "working\|clarify\|limit\|idle\|offline"}` — what the Assistant's agent is doing, for the window's sidebar pill. **Polled, not pushed**: `WS /api/events` speaks for sessions the *engine* owns, and the Assistant is a window, not one of them. `offline` covers both "never started" and "it died", which is what the row should say before its first chat. The read goes through the same `_agent_activity` ladder and the same ~2.5 s probe memo a session row uses (the addon hands it a singleton stand-in shaped like an instance), so the two can never disagree about what "running" means |
| GET/PUT | `/api/assistant/instructions` | The assistant's standing instructions file |
| POST | `/api/assistant/restart` | Kill + relaunch the assistant tmux |
| GET | `/api/assistant/todos` | `{todos: [item…]}` — the [To-do](#to-do) list, items without the `created_at` / `done_at` stamps |
| PUT | `/api/assistant/todos` | Replace the full (reordered) array. For an id the store knows, every field the client did not send is kept (details, priority, kind, session, source, key, link, created_at, the reminder fields); a changed `due` is a new reminder; an item left out moves to the To-do history (`removed`) |
| GET | `/api/assistant/todos/due` | `{due: [item…]}` — the items whose reminder time has come, oldest first |
| POST | `/api/assistant/todos/{id}/snooze` · `/dismiss` · `/done` | The reminder dialog's buttons (`snooze` takes `{minutes}` or `{until}`) → `{todo: item}`; 404 unknown |

**Settings** (addon id `settings`, prefix `/api/settings`) — besides GET/POST
of the masked settings store (groups include `general`, e.g.
`general.session_budget_usd`, the J5 per-session cost guardrail; `0`/absent =
off), the account-attach "Test" validations (C5):

**The secret convention** (cross-cutting, not settings-only): every field the
server treats as a secret — API tokens, the ntfy access token — reads back as the
sentinel `•••set` when one is stored and `""` when none is, and a write of either
`""` **or** the sentinel *keeps* the saved value rather than clearing it. Only a
different non-empty string replaces a secret; clearing one is a deliberate
product decision per field (the ntfy token, for instance, is cleared by
retargeting the server, or explicitly with `{"clear_token": true}` — see Notify
below). The sentinel is one shared constant,
`SECRET_MASK` in `web/addons/base.py`, with a hand-mirrored counterpart in the
frontend's `settings/useSettings.tsx`; changing the string means changing both,
or the UI starts writing the literal mask into the store as a password.

| Method | Path | Returns |
|---|---|---|
| GET/POST | `/api/settings` | The masked settings store (secrets never echoed). POST **rejects** `coding_cli.default_provider` when that CLI is not installed (a `ValueError`-derived 400) — an absent CLI can never become the launch default. Two `github.*` keys are maps, not scalars: `repo_settings` and `issue_repo_settings`, keyed by `owner/name`, hold the PER-REPO overrides the Incoming work tab's repo cards write — `agent`, `base_branch` (PR review only; accepted but dropped for issues, whose work branches off the repo's own default), `min_age_minutes`, `skip_authors`, `depth`, `plan` (the flight plan id its items fly; blank = the built-in cut at `depth`). An absent repo key, or an absent field inside one, inherits the flat `github.*` value; a blank is dropped rather than stored, which is how a card field means "inherit the default" instead of "set it to empty" (`_repo_overrides` / `REPO_OVERRIDE_KEYS` in `backend/config/settings.py`). `github.automation_device` (a device key, synced) picks which of your devices runs PR review and issue handling; a save that changes whether this device runs them, or flips `github.enabled` / `github.issues_enabled`, reconciles the pipeline (restarted, started or stopped — its halves are wired at boot). A change that arrives by sync or a roster change is picked up within 30 s |
| POST | `/api/settings/test/shortcut` | Validate a Shortcut token (body `{api_token}` or the stored one) → `{ok, member_id, name, mention_name}` for auto-fill, or `{ok: false, error}` |
| GET | `/api/settings/workspace-paths` | Settings → Projects & git's *where do my worktrees live?* Query `dir` (optional) = the folder being typed; without it, the saved `repository.workspace_dir`. → `{sessions_dir, tickets_dir, tickets_default, tickets_state: "ok·create·not_dir·not_writable", tickets_warning, env_override}` — `sessions_dir` is where sessions you start get their worktree (`<config dir>/worktrees`), `tickets_dir` where ticket/PR sessions and fresh clones go (`MINDFLOCK_WORKSPACE_DIR`, else `dir`/the saved field, else `./workspaces`; a relative one anchored at the ticket pipeline's root, `~` expanded), both absolute. `tickets_warning` is one plain sentence when the folder is missing ("MindFlock creates it") or can't be written. A `POST /api/settings` that sets `repository.workspace_dir` to a `~/…` path stores it expanded (the field is machine-local, never synced) |
| POST | `/api/settings/test/github` | The Connect GitHub dialog's **Test** — a real `GET /user` with the token the one chain resolves (settings → `$GH_TOKEN` / `$GITHUB_TOKEN` → gh CLI → config.toml, deprecated) plus one `GET /repos/{repo}` against the first configured repo (`github.repos`, else `github.issue_repos`) → `{ok, token_source: "settings·env:GH_TOKEN·env:GITHUB_TOKEN·gh-cli·config.toml·none", login, scopes[], user_error, repo, repo_ok (null when no repo is configured), repo_error, can_push, private, default_branch, detail, gh_installed, gh_authenticated, gh_detail}`. `ok` is the whole verdict (token resolved, GitHub accepted it, the repo check passed or there was none); `detail` is its one-line reading. Never the token. **Always 200.** Backs the dialog's Test (no other surface has a GitHub test button any more) |
| POST | `/api/settings/test/github-repo` | Body `{repo: "owner/name"}` — the per-repo twin of the row above: that one answers "is there a credential", this one answers "does it reach THIS repo", which is the failure people actually hit (a typo'd slug, a private repo the token has no scope for). One `GET /repos/{repo}` with the resolved token → `{ok: true, name, private, default_branch, can_push}` — `name` is GitHub's own `full_name`, `can_push` the token's push permission (reviewing pushes nothing, issue handling needs a branch, so read-only is worth saying out loud). Otherwise `{ok: false, error}`: a slug that isn't `owner/name`, no token available, an unreachable `api.github.com`, or GitHub's own `message` — a 404 reads as "no such repo, or this token cannot see it", because that is also what a private repo returns. **Always 200**, like the other probes, so branch on `ok`. Backs the **Test access** button on every repo card in Incoming work → Pull requests / Issues |
| GET / POST | `/api/connections/accounts` | Per `account` profile, what its config dir shares with the real CLI home (`profiles: {id: {share_history, share_history_state, history_waiting, history_refusal, history_busy, entries[{name, label, kind, state}], history_kept, copied_login_with, signed_in, identity {email, plan} | null, same_account_as [labels], …}}`) and the limit-swap option; read-only, no network (`identity` is read from the files the CLI wrote, never a token). POST (owner only): `{profile_id \| agent, share_history: bool}` sets that pool's history switch and re-provisions every account of it (`true` is the person's yes: an account's own history moves in; anything but a JSON `true`/`false`, such as the string `"false"`, is a **400** and nothing is saved); `{profile_id, share_history_folder}` is the yes for an account with a folder of its own (`config_dir`) and must name that folder (**400** otherwise); `{limit_swap}`. When a history move waits for sessions holding an account, the answer is still 200 with `warning` naming them and `history_busy: {id: sentence}`. See [accounts.md](accounts.md) "Accounts in a pool share conversation history" |
| POST | `/api/connections/test/agent` | An agent card's **Test** → `{ok, detail, cli, auth}`: the same probe as `/api/settings/test/agent`, plus `detail`, one plain sentence (*Signed in as you@example.com*, *Signed in*, *Signed in with an API key*, *Installed, not signed in yet*, *Claude Code isn't installed*) — never the file the login was found in. Body `{provider}`; none = the default |
| POST | `/api/settings/test/agent` | Probe an agent CLI → `{ok, cli, auth}` (binary resolvable + login evidence). Body `{provider}` picks any known provider (Settings → Agents's **Test agent CLI** picker); no body = the default. The rows keep the `agent-cli` / `agent-auth` ids whichever provider was probed, so the **Sign in** button reads them as usual |
| POST | `/api/settings/test/local-model` | Probe a local model server (body `{runtime, base_url, model}`, each falling back to the stored value — so it can be tested *before* saving) → `{ok, runtime, base_url, models, error, supported_agents, default_base_urls}`. `models` turns the model field into a dropdown; `supported_agents` lists the installed CLIs that can actually be pointed at it (never `claude`) |
| GET | `/api/settings/schema` | The settings registry (`backend/config/settings_schema.py`; value-free copy in `docs/schemas/settings.registry.json`): `{version, scopes, controls, editor_surfaces, groups[], sections: [{id, group, label, norm, lede}], settings: [{id, section, card, label, help, aliases[], control, default, scope: "computer"·"browser"·"synced", fold, editor_surface, env_override, options, min, max, unit, secret, file_only, storage, storage_key, storage_field, storage_format, value, changed, set_by_env}], changed}` — every settings.json field that is a setting (`id` = its `group.field` key), one `notifications.rule.<id>` switch per notification rule, and the `browser.*` settings kept in localStorage (their `value` and `changed` are `null`: the browser fills them in). `changed` is true when the stored value differs from `default` (an unset value never is); the top-level `changed` counts them. Secrets read `"•••set"` or `""`. Query `changed=1` keeps only changed entries, `section=<id>` one section (**404** for an unknown one). **409** while settings.json can't be read |
| GET | `/api/settings/providers/ticketing` | The ticketing-provider registry (fields per provider for the Incoming work → Tickets source cards) |
| POST | `/api/settings/test/ticketing` | Validate a ticketing source's connection with its provider's own `test_connection` → `{ok: true, message, member_id, name, states?, project?, project_name?, workspaces?}` or `{ok: false, error, message}` (always 200; branch on `ok`). `states` is the provider's live workflow-state list (Asana: its sections), fetched right after a pass so the card's pickers fill without a second call — a failed listing does not fail the test, the message says so. Asana with no workspace set: the token's workspaces are looked up, one fills `project` (+ `project_name`), several come back as `workspaces` for the form to offer. With the STORED token (none, or the mask, in the body) only for a caller `auth.may_configure` allows (403 otherwise): the body can name the `base_url`, and a stranger mustn't have this device send its saved token there. Inline credentials stay testable by anyone. **`record: true`** (owner only) stamps the verdict onto the stored source named by `id` as `last_test: {ok, at, message, member_id?, states?, workspaces?}`, fills a blank `member_id` (and a blank Asana `project` when there is one workspace), stamps for sync, and returns the masked source as `source` — this is what "connected" is derived from (see Connections below), and the Incoming work card sends it on every Test, by click or automatically after a save |
| POST | `/api/settings/ticketing/states` | Live workflow-state list for a ticketing source (the stored token owner only, as Test above). The card's pickers open on `last_test.states` and call this on focus to refresh |
| GET/PUT | `/api/settings/ticketing/sources` | The multi-source ticketing config (per-source provider/repo/state, and `depth` / `plan` — the flight plan id its tickets fly, `""` = the built-in cut at `depth`). PUT replaces the list and **validates every new or changed source against the provider catalog** (`backend.ticket_ingestion.providers.validate_source`): a required field left blank, a value of the wrong shape (`validate: url·email·key·gid`), or `assignee_scope: "anyone"` with no ingest state (no label either, on Shortcut) is a **400** `{error, errors: {<id>: {<field>: <message>}}}` and nothing is written. Fields the catalog marks `auto` (Shortcut's `member_id`, Asana's workspace) are required before the source counts as *connected*, not before it saves — Test fills them. A source identical to its stored copy is never re-validated, so one saved before a rule existed cannot block edits to its neighbours. Secrets: `api_token` absent, `""` or the mask keeps the stored token; an explicit **`null` clears it** (the card's Clear control). `last_test` in the body is ignored; the stored verdict is carried over while the provider and its catalog fields are unchanged and dropped otherwise, so a new token is untested until Test runs again |
| GET/PUT | `/api/settings/auth-profiles` | The auth-profiles list (multiple Claude accounts / OpenRouter keys — see [accounts.md](accounts.md)) plus `default_profile` and the `kinds` catalog. Same masked round-trip as the ticketing sources: `api_key` reads back as `•••set`, and a PUT that sends `""`/the mask keeps the stored key (matched by `id` — so **renaming** an id counts as a new profile and must re-send the real key; a key-kind profile that would land keyless is a 400, not a silent no-auth store). PUT validates everything **before writing anything** (a 400 always means nothing changed): ids (slug, unique), kinds, and a body `default_profile` against the incoming list. `account`-kind profiles get their isolated config dir created (0700). GET reports an env-pinned default as `default_profile` with `default_profile_env` + `default_profile_locked: true` when `$MINDFLOCK_AUTH_PROFILE` is set in the server's environment (it wins over the stored value at launch, so reporting the stored one would have the screen name one identity while every session runs as another). GET also derives `resolved_config_dir`, `login_command` and `supported_agents` per profile for the Settings → Accounts & limits cards and the New dialog's agent steering, and `next_with_room: {agent: {profile_id, label, from, why}}` for each agent with a pool of two or more accounts: the account a person's new session with no account picked starts on (`why` `""` = it stays on the default account, else `limit`, `early` or `kept`), which New preselects ("Work · has room"). Removing a profile that live sessions are **pinned** to is a **409** naming them (`{error, in_use: [title]}`) — they would fall back to the CLI's own login without being told; resend with `force: true` to proceed anyway. Sessions that merely *inherit* the app default never block a removal |
| GET / PUT | `/api/settings/auth-profiles/pools`, `/api/settings/auth-profiles/pools/{agent}` | Account pools (see [accounts.md](accounts.md) "Account pools"). GET returns `{pools: {agent: {agent, order, labels, policy, reserve_id, reserve_default, early_pct, on_limit, on_limit_default, all_out, left_out, share_history, share_history_state, share_history_line}}}` with defaults filled in (`on_limit_default` true: `on_limit` is the default, `switch` for a new pool and `wait` for one from before 1.0, not a choice), for each agent with pools (`claude`, `codex`). `share_history_state` is `on`, `off` or `pending` (an account has history of its own and the person has not said yes; nothing of it moves); `share_history` is true only when `on`. PUT changes the fields sent for one agent and returns `{pool}` (`share_history` is saved per computer and applied to every account of the pool at once; `true` is the person's yes, so an account's own history moves in); a bad value or an unknown agent is a **400** `{error}` and nothing is saved; owner only, like the profiles list. `POST /api/settings` does not write `auth_profiles.pools` |
| POST | `/api/settings/test/openrouter` | Validate an OpenRouter key (body `{api_key}` or `{profile_id}` for the stored one — owner only, `auth.may_configure`, 403 otherwise — optional `base_url`) → `{ok, label, usage, limit, models, error}` — the key's real spend from OpenRouter's `/key` plus the model list that turns the profile's model field into a picker. Always 200; branch on `ok` |
| GET | `/api/providers/manage` | Custom coding-CLI providers (user TOMLs) for the Settings CRUD screen. Each entry carries `plan_supported` — whether the Map can show the CLI's plan and send it Go (the New Session "Plan first" box is offered only then) — and `models`, the New Session dialog's Model picker for that agent (`BaseProvider.model_choices`, as on `/api/providers`; `[]` = no picker) |
| POST/PUT/DELETE | `/api/providers` · `/api/providers/{name}` | Create / update / delete a custom provider TOML. The body may carry `launch_args` (a list of saved flag tokens) alongside `resume_flag`/`skip_perms_flag`/`trust_patterns`/…; it is validated (400 on invalid) and all string values are TOML-escaped via `json.dumps`, so quotes in names/flags/patterns can't corrupt the file. **PUT patches the file in place**: only the keys the body carries change (an empty string / list removes that key), and everything else — `prompt_arg`, `oneshot_args`, the effort keys, `[usage]`, `[activity]`, `[connect]`, `[peer]`, comments, order — survives byte-for-byte (`providers/config.py` `patch_toml_tables`; a TOML with no writer in the stdlib is edited as text). A file that doesn't parse is refused with **409** naming the file and the error rather than overwritten. A PUT to a name with no file creates it. |
| PUT | `/api/providers/{name}/binary-path` | `{path}` sets THIS device's binary for any known provider, built-ins included — `coding_cli.binary_paths[name]`, which the launcher honours before PATH; `{path: ""}` clears it. Device-local: `settings_sync.LOCAL` never carries it. A path that isn't an executable file is saved with a `warning` (install it next), not refused; an env pin (`MINDFLOCK_PROVIDER_BIN_<NAME>`) is named in the warning because it still wins. Answers `{ok, binary_path, warning, status}` — `status` is the provider's fresh `/api/providers/status` row. **404** for an unknown provider (or `generic`); **403** for a caller `auth.may_configure` refuses. |
| GET | `/api/providers/status` | Per-provider connection status → `{providers: [{name, aliases, binary, installed, path, authenticated, auth_detail, auth_known, auth_probe, login_command, has_login, install_hint, launch_hint, is_default, binary_override, binary_override_env}], default, errors: [{file, error}], providers_dir}`. `providers_dir` is the folder this server reads custom-agent TOMLs from (`MINDFLOCK_PROVIDERS_DIR` / `MINDFLOCK_ASSISTANT_DIR` honoured, `$HOME` shown as `~`, trailing `/`) — the add form's TOML note names it. The catch-all `generic` provider is omitted. Settings → **Agents → Installed agents** renders one row per entry: `installed`/`path`, the sign-in chip (`authenticated` + `auth_detail` = signed in; `has_login: false` = *no sign-in needed*, the provider declares no login step; `auth_probe` says whether a miss means anything — a CLI that named its credential files/env and has none is *not signed in*, one that named nothing is *unknown*), the **Sign in** button (`has_login`, not yet authenticated), the install command, and the **Binary path** field (`binary_override` is this device's saved `coding_cli.binary_paths[name]`; `binary_override_env` the env var pinning one instead). `errors` lists the custom TOMLs in the providers dir that failed to load (file name + parse/validation error — also logged at load time), shown as red rows. Settings → **Agents** reads it for the default-provider picker (every provider, the absent ones disabled) and self-corrects a missing default. |
| WS | `/api/providers/{name}/login-terminal` | PTY↔websocket bridge to a throwaway tmux session (a plain PTY on a host without tmux) running the provider's login flow in `$HOME`. Opened by the **Sign in to <agent>** button in Setup's *Sign in to your agent* step and on the doctor's `agent-auth` row. Takes `?profile=<id>` to run the login under an auth profile's isolation env (the credential lands in that account's config dir — see [accounts.md](accounts.md)). Closes 4500 with an `{type:"error"}` frame for an unknown provider/profile or a spawn failure. **Privileged** like the install terminal (close 4403 otherwise): a sign-in lands credentials on this device. |
| POST | `/api/providers/{name}/login-close` | Best-effort teardown of a login session (`?profile=<id>` matches the terminal above); the sign-in window calls it on close. `200 {ok: true}`; **403** for a caller `auth.may_configure` refuses. With `&discard=1` (Add an account, left before it finished) it also removes the new account and its folder when it is not signed in or is a second login of one account → `{ok, discarded, reason}` (refused with the reason otherwise; see [accounts.md](accounts.md)). |
| GET | `/api/providers/{name}/login-link` | `{url}`: the last sign-in link the login terminal printed (`?profile=<id>`), joined across wrapped lines; `""` until it shows one. For *Copy sign-in link*. **403** like `login-close`; never logged. |

**Doctor** (addon id `doctor`) — `GET /api/doctor` (listed above). Beyond
`checks` and `ok`, the payload carries two fields that ride along because this
is the endpoint every client already talks to:

```jsonc
{
  "checks": [...], "ok": true,
  "version": "0.1.0",            // the running ENGINE's version
  "state_notice": null           // or {file_version, supported_version, backup_path}
}
```

`version` lets the desktop shell detect app/engine drift — it pins the engine
to its own version at install time but only installs when the engine is
*absent*, so an app-only update would otherwise leave an old engine running
indefinitely. Serving it over HTTP keeps one code path across macOS, Linux and
Windows/WSL.

`state_notice` is non-null only after this build refused to read a `state.json`
written by a **newer** MindFlock: `LoadState` preserves that file as
`state.json.newer-<ts>` and starts with an empty session list, so the UI needs
to explain why every session disappeared and where the file went. `POST
/api/doctor/ack-state-notice` dismisses it (server-side, so it stays dismissed
across reloads).

**Connections** (addon id `connections`) — `GET /api/connections?refresh=1`:
every outside thing MindFlock talks to, one row each, for the Settings →
Connections dashboard. Cached ~4 s (`refresh=1` bypasses); no uncapped probe runs on
load — `gh auth status` and `tailscale status` are capped at 5 s and cached,
every other row reads an existing signal, and a row's `test` is the live check. Response `{connections: [row…], summary}`:

```jsonc
{
  "id": "agent",                 // stable; see the id list below
  "name": "Coding agent · Claude",
  "kind": "agent",               // agent | github | tracker | devices | mcp | database | notifications | extension | system
  "status": "connected",         // connected | needs_attention | off
  "detail": "signed in (…) · /usr/bin/claude",
  "action": {"label": "Sign in", "kind": "dialog", "target": "agent-sign-in", "provider": "codex"},
                                 // kind: dialog | screen | route | copy
  "test": {"endpoint": "/api/connections/test/agent", "method": "POST", "body": {"provider": "claude"}},  // or null
  "fix_command": "",             // a copyable command when one fixes it ("" otherwise)
  "fix": "", "docs": "",
  "updated_at": "2026-10-10T12:00:00+00:00",   // the last test, else when the row was built
  // kept for one release (the old client's fields):
  "legacy_status": "connected",  // connected | attention | not_connected (projection of status)
  "connection": "connected",     // = status (the name the ticket-source rows used)
  "settings_screen": "coding", "test_endpoint": "/api/settings/test/agent",
  "purpose": "…", "required": true
}
```

`summary` = `{connected, needs_attention, off, total, attention}` (`attention`
= `needs_attention`, the old key). Rows arrive grouped by `kind` in the order
above. One broken source drops its own rows, never the list.

| Row (id) | connected | needs_attention | off | action / test |
|---|---|---|---|---|
| Agent CLI, one per provider (`agent` = the default, `default: true`; `agent:<name>`) | installed and signed in, or no sign-in needed, or the login can't be probed | installed, login probe found nothing (a CLI with no login flow that names the API keys it reads and has none — aider — gets the doctor's fix, *set one of the API keys … reads (…)*, and a **Set up** screen action instead of **Sign in**) — or the **default** CLI is not installed | not installed (`fix_command` = install command) | `dialog agent-sign-in` (`provider`, `profile` when the default auth profile is an account of it) / `dialog agent-install` (`provider`; the default agent not installed — the UI runs the doctor's one-click install) / `copy` (another agent's install command) / `screen coding` (**Change agent**, the connected default) / `null` (a connected other agent: Test is its action); `account` = the signed-in account when the CLI's config names one (Claude Code's `oauthAccount.emailAddress`); Test `POST /api/connections/test/agent {provider}` |
| `agent-config:<file>` | — | a custom provider TOML failed to load | — | `screen providers` |
| GitHub (`github`) | a token (or a signed-in gh) and the last Test did not fail; `account` = its login | the last `POST /api/settings/test/github` with this credential failed (bad token, repo it can't see) | no credential | `dialog connect-github`; `configure_dialog: "connect-github"`, `token_source`, `pr_review_enabled` |
| Ticket source (`ticketing`, `ticketing:<id>` with >1) | its `last_test` passed within 24 h | see below | no credentials | `dialog intake` (`tab: "tickets"`, `source_id`); Test `POST /api/settings/test/ticketing {id, record: true}` |
| Your computers (`devices`) | ≥1 paired device reachable | every paired device unreachable (named) | none paired | `screen devices` |
| Your phone (`phone`) | a phone opened `/m` in the last 7 days (in-memory last load, else the setup step's `phone.at`) | — | otherwise | `screen mobile` |
| People (`peers`) | ≥1 peer link up | every link down (named) | no links | `screen peer` |
| MCP (`mcp`) | auto-attach on and the last launch attached (or none yet) | on, but the last launch got no tools (names the provider) | `general.agent_mcp` off | `screen orchestration` |
| Database (`database:<id>`, or `databases` when none) | last Test passed | last Test failed, or never tested | no saved profiles | `dialog db-explorer`; Test `POST /api/dbclient/connections/<id>/test` |
| ntfy (`ntfy`) | topic set, enabled, last push ok (or none yet) | the last push failed | no topic, or turned off | `screen notifications`; Test `POST /api/notify/ntfy/test` |
| Extension (`extension:<id>`; `extension-failed:<dir>`) | loaded (off when disabled) | failed to load at startup (file + error) | — | `screen extensions` |
| Git (`git`), Tailscale (`tailscale`) | present | — | absent | `copy` the install command, else `screen doctor` |

The GitHub row's `fix` when there is no credential is the one remedy sentence
above. A GitHub Issues source that still carries a per-source token from an
older release reads *needs attention* with a "move it to Settings →
Connections → GitHub → Connect" detail.

A ticketing row's `status` is derived from its stored test, never from the
mere presence of a token (`backend.web.addons.connections.source_test_state`):
`connected` when `last_test.ok` is within the last 24 h and every field Test
fills in is filled, `off` when the source has no credentials, else
`needs_attention` — with `message` saying why (the failed test's own message,
*not tested yet — run Test*, *last tested over a day ago — retest*, or the
field Test still has to fill) and `tested_at` (ISO-8601, or `""`). `detail`
carries the message. The Incoming work → Tickets card shows the same three states
from the same rule (`frontend/src/components/intake/sourceForm.ts`).

Where the verdicts come from: `POST /api/settings/test/github` records its
answer for the GitHub row (in memory); `POST /api/dbclient/connections/<id>/test`
records into `dbclient_tests.json` beside `dbclient.json` (no credential; an
edit or delete of the profile clears it); `/m` loads from off this machine
stamp the phone row; `mcp_attach.last_launch()` is the last `note_launch`.
The client re-reads every 30 s while the screen is open and on a
`mf:connections-changed` window event.

**Traffic** (addon id `traffic`) — `GET /api/traffic?days=90&refresh=0`: the
product's *own* public reach, for the dev-only Settings → Extensions → Site traffic screen
(see [web-ui.md](web-ui.md)). `days` is clamped to `1..90`; the whole payload is
cached **5 minutes** per `days` value (longer than Doctor's 30 s — this hits
GitHub's REST API and an external Worker, neither of which needs re-asking on
every panel open), and `refresh=1` bypasses that cache. Unlike every other
GitHub integration here it resolves no workspace remote: it always means
`MindFlock/MindFlock`.

```jsonc
{
  "generated": 1755100000.0,
  "repo": {"stars": 0, "forks": 0, "open_issues": 0, "url": "…"},  // or null
  "star_history": [{"day": "2026-08-10", "stars": 42}],            // cumulative
  "releases": [{"tag", "published_at", "prerelease", "assets": [{"name", "downloads", "kind"}], "total_downloads", "installer_downloads"}],
  "downloads_total": 0,             // every asset of every release — NOT installs
  "installer_downloads_total": 0,   // MindFlock.dmg + MindFlock-Setup.exe + MindFlock.AppImage
  "downloads_by_kind": {"installer", "update", "update_check", "checksum", "package", "other"},
  "clicks": {
    "days": 90,
    "series": [{"day", "slug", "os", "clicks"}],
    "totals_by_slug": {"mac": 0},
    "visitors_by_day": [{"day", "visitors", "new_visitors", "returning_visitors", "unknown_visitors"}],
    "visitors_by_slug": [{"slug", "visitors", "new_visitors", "clicks"}],
    "totals": {"clicks", "visitors", "new_visitors"},              // or null
    "downloads": {"new_visitors", "new_visitors_clicked", "by_slug": [...], "os_match"?},  // or null
    "human": {"series", "visitors_by_day", "visitors_by_slug", "totals", "downloads"},  // or null
    "classification": {"since", "unclassified_clicks", "by_class", "reasons", "by_slug"},  // or null
    "error": ""
  },
  "errors": {"github": null, "clicks": null}
}
```

Three contracts are worth stating outright, because a client that gets them
wrong produces plausible, wrong numbers rather than an obvious failure:

- **Per-upstream degradation.** Every call is best-effort and the endpoint
  always answers **200**. A GitHub rate limit sets `errors.github` and costs the
  `repo`/`releases`/`star_history` sections; an unreachable click Worker sets
  `errors.clicks` and costs only the `clicks` section. The two share nothing, so
  a click-tracking hiccup never hides stars the request already has.
- **Absent ≠ zero.** `clicks.totals` and `clicks.downloads` are `null` (never
  `0`) and `visitors_by_day`/`visitors_by_slug` are `[]` against a click Worker
  deployed before visitor attribution, or one answering with the wrong types.
  **`clicks.totals` is the capability marker** clients should branch on — the
  Worker emits the visitor sections together or not at all. The failure payload
  (`_empty_clicks`) carries every key the success payload does, so a client can
  index the sections unconditionally.
- **Unique counts are not additive.** Summing `visitors_by_day[].visitors` does
  **not** give `totals.visitors` — one person visiting on ten days is ten daily
  uniques and one window unique. Only the Worker holding the visitor ids can
  count a grain, so the server passes these sections through rather than
  deriving them, and so should any consumer. `new_visitors` is the one field
  that sums across days, since a first sighting happens on exactly one date.

**Release asset kinds.** Each asset carries a `kind` from its file name
(`asset_kind()` in `backend/web/addons/traffic.py`): `installer` (the three
desktop installers), `update` (`MindFlock.zip`, the macOS auto-update payload,
and every `.blockmap`), `update_check` (`latest*.yml`, read by every running
app's update check), `checksum` (`*.sha256`, `SHA256SUMS`), `package` (the
wheel and sdist) and `other`. `MindFlock.zip` is deliberately an update, not
an installer: electron-updater on macOS fetches it and nobody installs from it
by hand. `installer_downloads_total` is still not people or first installs —
GitHub attaches no identity, and electron-updater fetches the same `.exe` and
`.AppImage` to update Windows and Linux installs. `downloads_total` keeps its
old meaning (every asset) and `downloads_by_kind` sums to it.

**Human-only click sections.** A click Worker that classifies clicks (human /
unverified / automated, from Fetch Metadata headers and the network; rule and
blind spots in `worker/README.md` of the webpage repo) adds two sections,
passed through untouched like the visitor ones:

- `human` repeats `series`, `visitors_by_day`, `visitors_by_slug`, `totals`
  and `downloads` over human-classified clicks only, each counted by the
  Worker at its own grain.
- `classification`: `since` (first classified UTC day in the window, `null`
  before any), `unclassified_clicks` (clicks in the window from before
  classification; non-zero means `human` covers `since` onwards only),
  `by_class` (`human`/`unverified`/`automated` → `{clicks, visitors}`;
  visitors are distinct within a class and don't sum), `reasons`
  (`[{class, reason, clicks}]`) and `by_slug` (`[{slug, human, unverified,
  automated}]` clicks).

The original sections keep their meaning against either Worker: every click
the pre-classification Worker counted, automated traffic included. Both new
keys are `null` against an older Worker — the screen's cue to label its
figures as unfiltered — and in the failure payload. `downloads.os_match`
(`{clicks, matched, by_slug}`: download-button clicks, and how many came from a
UA on the installer's OS) appears in both scopes from the classifying Worker
on.

**Cross-repo prerequisite.** The visitor sections come from the `webpage/worker`
Cloudflare Worker in the *marketing-site* repo (it derives a pseudonymous
per-click visitor id), and nothing in this repo can produce them. They stay
`null`/`[]` until that Worker is redeployed with a `VISITORS` KV namespace and a
`VISITOR_SALT` secret — see `worker/README.md` there. Counting starts at deploy
time, so visitors trail clicks until the window fills in. The Site traffic
screen says as much in place when `clicks.totals` is `null`.

**Templates** (addon id `templates`, prefix `/api/templates`) — saved
new-session templates (`~/.mindflock/session_templates.json`), the ONE list
behind the New dialog's Templates strip, its Task box's "Insert a saved
prompt…" list and the sidebar Prompts bar (a template that is only a prompt is a saved
prompt). Settings sync carries it between devices as the `store:templates`
unit, keyed by name. Managed by the SPA's **Schedule** surface (the top
bar's Schedule, `Alt+S`; New's "All templates…"; the palette's "Schedule…" /
"Templates…"); the addon ships no
frontend module any more (`module: null`, `builtin_ui: true`). A browser's
legacy per-browser saved prompts (`localStorage mindflock.prompt_presets`)
are pushed here once on its first load, deduped by name+body (a same-name,
different-body clash is kept as `<name> (saved prompt)`):

| Method | Path | Returns |
|---|---|---|
| GET | `/api/templates` | `{templates: [{name, program, repo_path, prompt, provisioned, workspace_strategy, in_place, init_repo, schedule?, autopilot?}], runs: {<name lower>: {next_at, last_at, last_session, last_trigger, last_error, schedule_label, history, last_skip?, last_skip_at?, paused?, skipping_at?, tz?}}, runs_here, runs_on, tz}` — `tz` is this device's time-zone abbreviation (`EDT`), which a schedule's `at` is in (on a scheduled template's row, as of its next run); `runs` is THIS device's record of each template's runs (epoch seconds; only templates with a schedule or a past run appear); `schedule_label` is the schedule in words ("Every 30 minutes", "Weekdays at 21:00", "Once on Tue 28 Oct at 21:00", else `Cron <expr>`); a one-off whose minute is behind it on this device is **spent** — `next_at` null, `once_done: "ran" \| "skipped" \| "failed"` (how its one slot went, from the history), and the label reads "Ran once on …" / "Skipped once on …" / "Failed once on …" (the template keeps its schedule; spent-ness is this device's run record, so the badge counts it only when its run actually failed); `history` the last 20 runs, newest first (`{at, trigger, status, session?, autopilot?, error?, reason?, skipped?}` — `status` is `started` \| `failed` \| `skipped`; a run refused before it could start carries `reason`); `last_status` the newest history entry's `status` (`""` with no history) and, when that is `failed`, `last_reason` (`agent_missing` \| `no_folder` for a launch refused up front, `launch_failed` for one the create refused) — "Last run failed: <last_error>" and the top-bar badge read these; each template in `templates` also carries `agent_installed` (bool: its agent — `program`, else the default — can launch on this machine; a response field, never stored); `last_skip` is set when a scheduled run was skipped after the last start or failure; `paused: true` for a paused schedule (its `next_at` is null); `skipping_at` names the slot "Skip next" will pass over (`next_at` is then the one after it); `runs_here` says whether schedules fire on this device, `runs_on` names the device that does when it isn't this one |
| POST | `/api/templates` | Save/overwrite a template (upsert by name, ignoring case) → `{template, templates}`; owner-only (`may_configure`). `schedule` (optional): `{at: "HH:MM", days: "daily" \| "weekdays"}`, `{cron: "<minute hour day month weekday>"}` (standard 5-field cron, names, ranges, steps and `@daily`-style macros) or `{once: "YYYY-MM-DDTHH:MM"}` (a one-off: one run on that local minute, then the schedule is spent — see `once_done` above; it stands alone, never with `at`/`days`/`cron`), all local time, any one optionally with `paused: true` (keeps the cadence, starts nothing), `skip_until: <epoch>` (every slot at or before it passes without a session — the Schedule surface's "Skip next"), `precheck: "<command>"` or `{command, timeout_s}` (run before each scheduled run; non-zero skips it — docs/flights.md "Check first, and spread") and `spread: true` (start up to 5 minutes after the slot, a stable offset; not on a one-off) and `usage_skip: <percent>` ("Skip when usage is over", Run now ▾: `true` = 80; a SCHEDULED run whose account is over is skipped — see *Schedules* below); each is stored only when set; 400 for a bad precheck (more than one line, over 2000 characters, `timeout_s` outside 1–600); **403** `{error, reason: "precheck_person_only"}` when an agent's process sets or changes a precheck (one it leaves out is kept; docs/flights.md "Check first, and spread"), and the same on `POST /api/flights/plans`; 400 for a bad time/days/expression/date, one that fires more often than every 15 minutes, a NEW one-off whose minute has already passed (the one-off a template already carries re-saves as is, spent or not), and for a scheduled template with no folder (`repo_path`, unless `provisioned`) or no prompt. `autopilot` (optional): `commit` \| `push` \| `pr` — each Run now / scheduled run is armed to carry its work that far when its turn ends (400 for anything else). A template without a schedule / autopilot stores no such key. **409** `{error, detail, reason}` (nothing saved) for a template that couldn't do its job: a **scheduled** template whose agent isn't installed → `reason: "agent_missing"` (+ `agent`), *"codex isn't installed — install it or pick another agent before scheduling this template"*; Fast-track `pr` (or `merge`) while GitHub isn't connected → `reason: "github_required"`, *"Fast-track “Open a PR” needs GitHub — connect GitHub, or pick Commit or Push"* |
| GET | `/api/templates/cron-preview?expr=` | What a cron field means, with the save's own rules: `{ok: true, cron, label, next: [3 epochs]}` or `{ok: false, error}`. The Schedule editor asks it in every mode — Every day / Weekdays at 07:30 ask as `30 7 * * *` / `30 7 * * 1-5`, Once asks as its minute (`2026-10-28T21:00` → `{ok: true, once, label: "Once on Wed 28 Oct at 21:00", next: [its epoch]}`, or `{ok: false, error: "Pick a date and time that are still ahead."}` once it is behind the clock) — so each shows its next runs. `label` words common shapes ("Every day at 07:30", "Weekdays at 21:00", "Mondays…", "Monthly on day 1 at 09:00", "Every Feb 29 at 00:00", "Every 30 minutes"), else `Cron <expr>` |
| DELETE | `/api/templates/{name}` | Remove a template → `{deleted: bool}` (false for a name that wasn't there); owner-only |
| POST | `/api/templates/{name}/run` | **Run now** (also `mindflock run <name>`): create a fresh session from the template, its prompt already sent, through the same path as `POST /api/instances` → its **202** body (the new row + `prompt_delivery`), then arm its `autopilot` (a template with one never runs in place: it gets its own worktree). Titled `<template slug>-<mon><day>` (`rivian-update-oct13`; `-2`, `-3`… when a session of that name exists or, for a worktree template, its branch is still in the repo from a closed run). **409** `{error, detail, reason}` when it can't launch, checked before any session is made and recorded in its `history` as a failed run (`status: "failed"`, `reason`): its agent isn't installed → `reason: "agent_missing"` (+ `agent`), `detail` *"Couldn't start <name>: <agent> isn't installed"*; no folder (it would run in the server's own directory) → `reason: "no_folder"`. Whatever the create itself refuses comes back with its own status plus `detail` *"Couldn't start <name>: <error>"* and `reason` (the create's, else `launch_failed`); **404** unknown template, with `detail` *"There's no template named <name>."*. Not owner-only — starting a session isn't configuring anything |

**Schedules** (`core/template_schedule.py`; cron math in `core/cronspec.py`).
A loop (registered by the addon's startup, every 30 s; off under pytest)
starts each scheduled template's session the same way Run now does,
recording `last_trigger: "schedule"`; a schedule that can fire more than once
a day titles its runs `<slug>-<mon><day>-<HHMM>`. A slot is identified by its
local date (`{at, days}`) or local wall-clock minute (`{cron}`), so a DST
change neither skips nor repeats one (the 01:30 a fall-back night has twice
is one slot); a scheduled run is **skipped** — recorded in the history,
`template.run_skipped` emitted — while the template's previous run is still
working, waiting on a question or at a usage limit (Run now always starts);
a scheduled run that can't start emits `template.run_failed` — one refused
up front (its agent isn't installed, no folder) makes no session and is
recorded as a failed run (`status: "failed"`, `reason`, the same refusal Run
now answers 409 with), so the card says *Last run failed* and the top-bar
badge counts it, every night until it is fixed; the event's data carries
`error`, `reason` and the refusal's `detail`; the slot is recorded (`last_slot`) before the session is
created, so a slot never fires twice; after downtime only the most recent
missed slot fires; a **paused** schedule spends its slots without firing,
and one with `skip_until` spends every slot up to it the same way (the
history notes *you skipped this run*); a `precheck` that says no skips the
run (`skipped` names it, `reason: "skipped_precheck"`), and so does `usage_skip` when the account the run would start on (the agent's pool picks it as for any automatic start, else the default account) is cooling down after a limit, has a session held at its limit, or has a reading under 30 minutes old at or past that percent of its 5-hour window (`skipped`: "Work is at its limit" / "Work is at 85% of its 5-hour window", `reason: "skipped_usage"`; usage that can't be read starts the run, and Run now never skips) — a usage skip is not a failure: no unattended item, no bell; it emits `template.usage_skipped` (UI refetch only) instead of `template.run_skipped`, and a `spread`
schedule waits out its offset before the slot is spent (`runs[name].starting_at`
meanwhile, `next_at` = slot + offset), so resuming never replays a slot that
fell inside the pause — neither switch re-arms the schedule; a schedule counts only from when it was saved (saving 21:00
at 22:00 waits for tomorrow; changing the time or days re-arms it). In a group
of devices only the automation device (the one running PR review and issue
handling) fires — the others mark each slot spent without firing, so a device
that takes the role over never replays one. The schedule syncs with the
template; the run record (`template_runs.json`, `$MINDFLOCK_TEMPLATE_RUNS_FILE`)
is per device.

**Notify** (addon id `notify`, prefix `/api/notify`) — the reference addon for
the generic extension path (see [docs/extensions.md](extensions.md)):

| Method | Path | Returns |
|---|---|---|
| GET | `/api/notify/config` | `{rules: [{id, label, description, event, old, new, title, body, enabled, phone, app, group, default_on}], groups: [{id, label}], policies: [{id, label, description, enabled}]}` — the event → notification rules, applied client-side by `static/addons/notify.js` and server-side by the ntfy channel. `enabled` is the rule's switch for **This computer** (the OS notification, the toast, the tab badge), `phone` its switch for the ntfy push, `app` its switch for the iPhone app's push (which card kinds each rule governs: [Phone app](#phone-app-answering-from-a-notification-the-widget-summary-following-a-session)); `group` is one of the 8 `groups` Settings › Notifications shows (`sessions`, `routes`, `prs`, `needs`, `verify`, `usage`, `safety`, `computer`); `default_on` is what a new install starts with |
| POST | `/api/notify/rules/{rule_id}` | `{enabled, channel?}`: one rule on/off for `channel` (`"computer"`, `"phone"` or `"app"`), or for **all three** without one. Owner only. `{rules: [...]}`; 404 unknown rule, 400 unknown channel |
| POST | `/api/notify/groups/{group_id}` | `{enabled, channel?}`: every rule of one group on/off for one channel (all three without one), in one save — the Settings matrix's switch. Owner only. `{rules: [...]}`; 404 unknown group, 400 unknown channel |
| POST | `/api/notify/presence` | One app window's presence: `{client, kind: "desktop"\|"browser"\|"phone", visible, focused, session, idle_s}`, or `{client, gone: true}`. In memory; a report counts for 45 s. `{ok: true}`; 400 without `client` |
| GET | `/api/notify/presence` | What the push checks see: `{desktop_active, viewing: [titles]}` |
| POST | `/api/notify/policies/{policy_id}` | `{enabled}` for a phone delivery switch (`quiet_while_viewing`, `push_only_when_away`; both default on, off = id in `notifications.muted_rules`). Owner only. `{policies: [...]}` |
| GET | `/api/notify/ntfy` | The ntfy channel's state: `{enabled, server, server_default, topic, has_token, click_url, agent_words, ask_popup, prose_questions, configured, active, public_server, subscribe_url, qr_svg, suggested_topic, last}`. Never the token — only `has_token`; `agent_words` is `notifications.ntfy_agent_words` (pocket mode, below); `ask_popup` is `notifications.ask_popup` (pop a session's question up mid-screen — the desktop follows it; the phone's sheet opens only on a tap, SPEC §6.6.1); `suggested_topic` is a fresh random name, `last` is `{ts, ok, error}` of the most recent push |
| POST | `/api/notify/ntfy` | Save `{enabled?, server?, topic?, token?, click_url?, clear_token?, agent_words?, ask_popup?, prose_questions?}` (only the keys present are touched); returns the `GET` view, plus a `note` when something was rewritten. `topic` and `server` keep their saved values when they are `•••set`, and on any save from a paired phone (its view never showed them). `clear_token: true` removes the saved token — the escape hatch from "empty = keep", and it wins over a `token` in the same payload. `agent_words` is the pocket-mode toggle, saved as `notifications.ntfy_agent_words` (synced like the rest of the channel); `ask_popup` is saved as `notifications.ask_popup`. `400 {error}` on an invalid topic/server URL |
| POST | `/api/notify/ntfy/test` | Send one test push — `{ok, error}`. Takes its config from the body when supplied, so a topic can be verified before it is saved; the saved topic and token are used only for exactly the saved server (scheme, host, port, user and path; a test aimed anywhere else brings its own topic and goes without a token), and a paired phone's `server` is ignored; exempt from the rate cap |
| POST | `/api/notify/act/{token}` | A dialog push's **Yes** button, pressed on the phone (its **No…** opens the phone page's note sheet instead). **Public** — no bearer token, since the ntfy app holds none of ours: the gate opens POST on exactly `/api/notify/act/<32 lower-case hex>` and nothing else under `/api/notify` ([Authentication](#authentication)). The token is the credential (`core/voice_actions.py`): minted when the push is sent, it stands for one `(session, dialog id, key)`, is good **once** and for **ten minutes**, lives in memory only (a restart forgets every outstanding button — the right failure for a button older than the server), at most 200 live with the oldest evicted. Consuming it also spends its siblings (the other buttons of the same dialog), so after a Yes the No can't land on an identical prompt that comes up later under the same id. It then does exactly what `POST /api/instances/{title}/answer {keys: [key], dialog_id, by: "user"}` does, through the same helper — so the dialog-id pin, the per-session answer lock, the budget lock and the "just answered" guard all apply — and answers the same way: **200** `{ok: true, activity_before}`; the answer route's own **409**s passed through (`dialog_changed` when the prompt on screen is no longer the one the button was made for, `dialog_answered`, not waiting, over budget); **502** when tmux refused the key. **404** `{error: "that button has expired — open MindFlock to answer"}` for a token that is unknown, already used or older than ten minutes — the same answer for all three, on purpose — and for a session that is gone |

The ntfy channel is a **server-side** delivery path for the same rules
(`web/core/ntfy.py`): the server publishes to the topic over ntfy's JSON publish
API (POST to the server root, topic in the body — session titles are arbitrary
UTF-8, which an `X-Title` header could not carry), so an alert arrives with no
browser tab open. It is off until configured, resolves through
env → `settings.json` → defaults (`MINDFLOCK_NTFY_ENABLED` / `_SERVER` /
`_TOPIC` / `_TOKEN` / `_CLICK_URL`, where an env-supplied topic is an implicit
opt-in for headless boxes), and is capped at 60 pushes/hour per process.


**Quiet when you are looking** (`addons/notify.py`): a session's phone push
is skipped while someone is viewing that session (a fresh presence report of
a visible, focused window on it with input in the last 180 s), and — when
the *push_only_when_away* switch is on — held back while any desktop window
is in use (a `needs_input` push waits up to an hour and goes once the desktop
is idle, unless answered meanwhile; other pushes are left to the desktop).
Pushes about one session within 10 minutes share one ntfy `sequence_id`
(`mf-<hash>-<epoch>`), so the newest replaces the older; when the session's
ask is answered (activity leaves `clarify` for anything but offline, or goes
`working`) its question push is cleared with `PUT
<server>/<topic>/<sequence_id>/clear`. No presence, a stale report (>45 s)
or a restart all mean "not looking": it notifies.
**Pocket mode: the agent's words in the push.** While the phone is locked
nothing on the web can speak, so for the two pushes that say "it finished"
or "it is asking" the push body itself is what a phone that reads
notifications aloud (iOS Announce Notifications, a read-aloud app on Android)
says through the earbuds. With `notifications.ntfy_agent_words` on (the
default; the **Include the agent's words in pushes** toggle), the
`session_idle` body is the event's `data.say` — the session's
[spoken line](#voice-talking-to-a-session-from-the-phone) — and the
`needs_input` body is the dialog read off the screen at fire time (the same
parse `GET /dialog` serves): its `question`, then ` — ` and the `command` it
asks about when there is one, capped at 300 chars — for a dialog no parser
recognizes, its best-effort question line — or, for a question asked in
prose (`session.question`, which `needs_input` also matches: the rule's
`also` list in `GET /api/notify/config`), the question itself. A turn that
ends on a question pushes **once**: the `session_idle` ("has finished") push
is skipped for a `turn_ended` whose `data.question` is set while
`needs_input` is on. Either falls back to the
rule's own template when there is nothing to say; titles never change, and
with the setting off every body stays generic (the words would travel through
the ntfy server — the Settings toggle says so, and names the public `ntfy.sh`
when that is the server). When the body is the agent's words the phone URL is
**not** appended to the text (a read-aloud app would spell it out); the click
action carries it anyway. For these two rules the click URL is the phone
page's **voice deep link**, `/m?s=<title>&voice=1`
(`mobile_announce.click_for(session, voice=True)`), whether or not the words
are on: the page opens on the session, and one tap speaks the line and
listens. A `needs_input` push whose dialog parsed with a `yes` option also
carries up to three ntfy **action buttons** (`actions` in the JSON publish —
ntfy shows at most three), independent of the words toggle: **Yes** as an
`http` POST to `<base>/api/notify/act/<token>` (`clear: true`, so the
notification goes when pressed); when the dialog offers a No, **No…** as a
`view` of the phone page on the session with its note sheet open
(`mobile_announce.click_for(session, note=True)`, `/m?s=<title>&no=1`): a No
sends the agent back to work, so it always says why (SPEC §6.3) and is never
answered from the lock screen; then **Open** as a `view` of the click URL. `always` is never
offered — a standing permission must not be one tap away — and a free-text
question gets no buttons. `<base>` is this device's own phone URL with `/m`
stripped (`mobile_announce.act_base`); with no tailnet, or while the shared
phone link is the advertised URL (it is answered by whichever device is up,
and a POST landing on another device finds no such token), there are no
`http` buttons and the push carries No… and Open (page links, which any
device answers). Access tokens never travel
in a button URL (`strip_token_param`). On Android the buttons fire from the
lock screen; iOS runs an `http` action only after unlock, and neither
platform can take a spoken reply from a notification.

Both channels collapse repeats per **(session, rule id)** for 5 s
(`notify.py::_DEDUPE_SECONDS` / `notify.js::DEDUPE_MS`), not per (session,
event). Three rules ride `session.activity_changed`, and an event-keyed window
let whichever fired first swallow the rest — a default-on **ran out of usage**
push eating a default-on **Needs you** push, and, since the same key is
also the browser `Notification` tag, replacing its still-visible popup. The
window is a *flap* collapser and nothing more; it is meaningless at turn
cadence, which is why `session.turn_ended` is deduped by spending its work
evidence instead — once per observed work cycle — rather than by a timer.
The ntfy channel dedupes `needs_input` on **what is asked** instead:
(session, dialog id) or (session, question `ts`) for 5 minutes
(`_NEEDS_INPUT_MEMORY_S`), so a second, different dialog seconds after the
first still pushes and the same dialog read again does not (without an id —
the screen could not be read — the 5 s window applies).

Two write-path guards worth knowing: the token follows the store's secret
convention (empty or the `•••set` sentinel keeps the saved one) **and** is
dropped when the server URL is retargeted at a different host without a fresh
token, so server A's credential is never sent to server B; and a `token=` query
parameter in `click_url` is stripped, since that URL is stored on the ntfy
server.

Unlike the app's other secrets, this one can also be *removed*, with
`{"clear_token": true}`. The reason is specific to ntfy: the token is optional
(public topics need none), and a wrong token is strictly worse than no token —
ntfy answers a bad credential with `401 unauthorized` rather than ignoring it,
so a stray value breaks a publish that would have succeeded unauthenticated.
Without an explicit clear, "empty = keep" would make a mistyped token permanent
short of retargeting the server or hand-editing `settings.json`.

**Errors: branch on the body, not the status.** The two write endpoints report
failure differently on purpose. `POST /api/notify/ntfy` is a validating write, so
a bad topic or server URL is a `400 {error}` and nothing is saved.
`POST /api/notify/ntfy/test` is a *probe* — every outcome it produces itself is a
`200` with `{ok, error}`, including an invalid config and a send that failed
outright (DNS, TLS, timeout, a `403` from ntfy); only a malformed request body gets
a status error, from FastAPI's own validation. A client that branches on HTTP
status therefore reads every failed test as a success: branch on `ok` and display
`error`, which carries the ntfy server's own error sentence when it sent one.

**Rate cap** — pushes are capped at **60 per rolling hour, per server process**,
shared across every session and every rule (not per-session, not per-rule). It is
a runaway guard, not a tunable: no env var or setting changes it. `POST
/api/notify/ntfy/test` is **exempt**, so a test still reports a true verdict while
the event channel is being throttled.

A throttled push is **not** observable over the API. The cap is checked before the
HTTP attempt and returns `"Rate limit: too many ntfy pushes this hour"` to its
caller, but the event path is fire-and-forget and discards that return value, and
the drop is deliberately *not* recorded as a `last` result — so `last` keeps
showing the last real attempt rather than being buried under throttle noise. The
only trace is one server-log line per window (`ntfy: over 60 pushes/hour …`). If a
client needs to explain missing pushes, that log line is the evidence; `last: {ok:
true}` alongside silent phones is the symptom.

**Outbound reach** — `POST /api/notify/ntfy/test` publishes to the `server` in the
*request body*, so an authenticated caller can make the MindFlock process issue
one outbound `http(s)` POST (with a JSON body they largely control) to a host of
their choosing, and — when that host answers `4xx`/`5xx` — read back the first
~200 characters of its response body, surfaced as `error`. That is inherent to
"test before you save", and it is bounded (one call, 10 s total timeout, nothing
echoed back on a `2xx`), but a request-forgery probe is a fair way to describe it.
Hence two things worth not undoing: this endpoint takes the same auth middleware as
everything else, and the gate switches itself on for any non-local `CS_WEB_MODE`
(see [Authentication](#authentication)). An exposed server with `MINDFLOCK_AUTH=0`
would hand this probe to the network.

### Workflow

The Workflow Optimizer extension (prefix `/api/workflow`): `GET /summary`,
`GET /item`, `GET|POST /settings` are documented with the extension in
[extensions.md](extensions.md#worked-example-3-the-workflow-optimizer).

| Method | Path | Returns |
|---|---|---|
| GET | `/api/workflow/sent-back` (`?weeks=8`) | `{now, weeks: [{start, end, rejected, accepted, judged, rate, enough}], current, previous, trend, advise, total: {rejected, accepted, judged}, repos: [{repo, name, rejected, accepted, judged, rate}], notes: [{ts, kind, session, repo, surface, note}], min_sample, since}` — the **Sent back** card (`core/rework.py`). `weeks` (default 8, at most 26) are 7-day spans ending now, oldest first; `current` is the last one, `previous` the one before. `rejected` counts the person's Ready to check **Send back**, a Verify answered **Not verified…** (the run settled failed) and a person's Fail that turned a walkthrough failed (two of these on one Verify run count once); `accepted` counts **Looks good**, a Verify a person confirmed or walked to passed (also a route's Verified), and a merged PR — once per round of work (the same repo + branch accepted again within 14 days with no rejection in between is one). `rate` is rejected / judged (`null` with nothing judged); `enough` is judged ≥ `min_sample` (5). `trend` is `up` / `down` (both weeks enough and the share moved ≥ 10 points), `flat`, or `too_little`; `advise` is `trend == "up"`. `repos`: the repos with the most sent back (top 5); `notes`: the person's own words when sending back, newest first (6). `since`: the oldest record read, `null` when none. Never 500s (`{error}` with 200). |

The records live in `~/.mindflock/rework.jsonl` (mode 0600, 180 days;
`$MINDFLOCK_REWORK_FILE` moves it). Recorded where the person answers: the
verdict route above (`/api/todo/review/{id}/verdict`, desktop and phone),
`POST /api/test-plans/{id}/confirm`, `POST /api/test-plans/{id}/result`, a
route's Verified on its Verify stop, and — while the Workflow extension runs —
`session.pr_state_changed` → `MERGED`. A route's Retry after a failed check,
an agent's own retries, failed hooks and CI failures are not counted: the
person didn't send anything back.

### Reports

The Reports page's own numbers (`core/project_stats.py`; the page is
[web-ui.md › Reports](web-ui.md#reports)). The other tabs read the routes
they always did: Work's chart and table `/api/workflow/summary` and `/item`,
Sent back `/api/workflow/sent-back`, Usage `/api/optimizer/summary` and the
usage routes, Couldn't do `/api/couldnt-do`. A guest link gets 403; a
failure is `{error}` with 200, never a 500.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/reports/projects` | `{now, devices, weeks, projects: [Row]}` — one row per project, named the way the sidebar names it (the checkout folder's name), most active first, at most 30. Counted on this computer and on every linked computer that answers in 4 s (`devices` names them), added up per project. Row: `name`; `github {state, why, url, slug}` with `state` `connected`, `no_token` (*Connect GitHub to see checks*), `no_remote` (not on GitHub), `no_copy` (a token, but no checkout here to read the remote from) or `error`; `branch` and `checks` (`ok` / `failed` / `pending` / `none` / `unknown`, `null` without GitHub) for the default branch, `checks_why`; `last_merge {at, number, url}`; `merged_week` and `merged_weeks` (8 weeks, oldest first) with `merges_from` `github` (the repo's merged PRs) or `mindflock` (merges MindFlock saw); `sent_back {rejected, judged}` this week (`rework.jsonl`); `median_to_commit`, `p90_to_commit`, `median_active_to_commit` (seconds, the last 7 days of units that committed; `null` with none), `committed`, `in_progress`; `prs_open`, `prs_failing` (open PRs whose checks fail, the newest 10 looked at; `null` without GitHub); `verify {passed, failed}` this week; `couldnt_do` open items. GitHub answers are kept 5 minutes. `?here=1` gives this computer's raw counts instead (`{now, device, counts}`), the call a linked computer makes |
| GET | `/api/reports/work` | `/api/workflow/summary`'s answer, same parameters (`range`, `include_me`, `hide`, `count_after`), plus `project=<name>`: only that project's units and the heartbeats of its time, so every card's number is the Workflow report's own for that project. Echoes `project` |

### To-do

**To-do** (addon id `todo`, prefix `/api/todo`; an Addon API v3 extension, bar
"To-do", badge `/api/todo/badge`) — one list of everything a *person* has to
do by hand, each entry saying which session it came from. Stored in
`~/.mindflock-assistant/todos.json` (a JSON array; array order = display
order; the Assistant's `claude` edits it by hand, so a plain `{id, text, done}`
row is valid and fields a writer did not send are kept) and
`todos-history.json` (newest first, capped at 2000). One lock around every
read-modify-write; atomic writes. Errors are `{"error": "…"}` with 400 (bad
input), 404 (no such item) or 500 (the file can't be read — a malformed
`todos.json` is never overwritten — or written).

Item shape (optional fields only when set):

```
{"id": "a1b2c3d4", "text": "one line", "done": false,
 "details": "≤ 20000 chars", "priority": "high" | "low",       // absent = normal
 "kind": "manual_test" | "needs_you",                          // absent = a task
 "session": "session-title", "source": "you"|"agent"|"assistant"|"verify"|"flight"|"run",
 "key": "verify:<plan>:<step>", "link": "https://…",
 "created_at": 1795000000.0, "done_at": 1795000500.0,          // done_at only while done
 "due", "snoozed_until", "dismissed_at", "notified_at",      // reminders
 "thread": [{"role": "you" | "agent", "text": "≤ 4000 chars", "at": 1795000600.0,
             "from": "answering-session", "amended": ["text", "details"],
             "kind": "check"}],
 "check": {"session": "check-deploy", "state": "working"|"done"|"needs_you"|"stopped",
           "at": 1795000700.0, "how": "sent"|"new", "reported_at": 1795000800.0}}
```

`thread` is the to-do's chat, oldest first (at most 60 messages; `from` and
`amended` only on an answer that has them): the person's questions (`you`)
and the answers of the agent that added the to-do (`agent`). `kind: "check"`
marks the messages of an agent check: the person's hand-off and the agent's
report.

`check` is the to-do's agent check ("Have an agent check"): the session that
has it, `how` it got there (`sent` to the session that added the to-do, or a
`new` session), and its `state` — `working` until the agent reports, then
`done` (the report checked the to-do off) or `needs_you` (it is still the
person's); `stopped` when that session was closed or deleted first. Any
answer while it is `working` is the report (and checking the to-do off
without one ends it as `done`).

A history entry is the item plus `closed_at` and `outcome` (`done` |
`removed`). Open items are kept in three tiers — high, normal, low — by a
stable sort into the open items' slots (a done item keeps its place); a new
priority puts the item at the END of that tier.

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/todo` | | `{todos: [item…], counts: {open, needs_you, high, waiting}}` — every item, open and done, in order; `needs_you` counts open `manual_test` / `needs_you` items MindFlock is not handling (an item whose `wait` is waiting and not handed to the person — no `flagged_at` —, or met with its check `starting` or `working`, is not needs-you; a check `stopped` or `needs_you` always is); `waiting` counts the open items still waiting on an event. An open item with no `wait` whose words read like "after / once / when … merges / ships / deploys / goes live / in production / runs a few cycles" An item with an `approval` carries a computed `approval.token` (12 hex: a hash of its `text`, `details`, `steps` and `approval.what`) that `/approve` must send back. An open item with no `wait` whose words read like "after / once / when … merges / ships / deploys / goes live / in production / runs a few cycles" carries a computed (never stored) `suggest: {on: "pr_merged"\|"live", pr_url?, approval: bool, why}` (`addons/todo/suggest.py`; none for "Ask …", "Decide", "Send <Name>", "Talk to") |
| POST | `/api/todo/items` | one item (`text` required; `details, priority, kind, session, source, key, link, due, steps, branch, pr_url, wait, approval` — `approval` only with a `wait`) or `{items: […]}` (≤ 50, all or nothing) | `{added: [item…], updated: [item…], counts}` — an OPEN item with the same non-empty `key` is updated in place, not duplicated (a `wait` sent again never re-arms one it already has: only `POST …/wait` does) |
| PATCH | `/api/todo/items/{id}` | any of `text, details, priority ("high"/"low"/"" or "normal" = clear), done, due ("" clears), kind ("" clears), session, link`; `answer` (≤ 4000) + `from` (the answering session) adds an agent answer to `thread` in the same write. `wait` / `approval` are refused (400): only `POST …/wait` sets them | `{todo: item}` — `done` stamps / clears `done_at` (and clears `agent_done`); an agent's `done: true` (the request carries `X-MindFlock-Agent`) on a `kind: needs_you` to-do does not check it off: it sets `agent_done: {at, from}`, "the agent thinks this is done", which the person confirms by checking it off; a new `due` resets the reminder; an answer records which of `text` / `details` the same PATCH rewrote (`amended`) and emits `todo.answered` |
| POST | `/api/todo/items/{id}/ask` | `{text: "the question" (≤ 4000), reopen?: bool}` | `{todo, session, sent: message id, reopened, detail}` — the question is sent to the item's `session` as a MindFlock note (mailbox kind `note`, delivery `auto`: typed in when idle, a sleeper woken) telling it to answer with `update_todo(id, answer=…)`, then stored on `thread`; `detail` says what happens next. Refused, nothing stored: 404 `not_found`; 409 `no_session` (no session added it), `remote` (`<device>::<title>`: read-only from here), `closed` (in Recently closed with its folder; `entry` = its id — send again with `reopen: true` to reopen it first, and the item's `session` follows a new title); 410 `gone` (folder deleted, or nothing to reopen); `reopen_failed` with the reopen's status. Body `{error, code, entry?}` |
| POST | `/api/todo/items/{id}/check` | `{folder?: "/path"}` | **Have an agent check** (409 `needs_approval` when the to-do's `approval` is not approved — asked or declined, or added by the claim itself because the to-do's words are an outward action: only `/approve` starts that one; in the batch `POST /api/todo/check` such a to-do is a `{ok: false, code: "needs_approval"}` row. A call that does not come from the page — `core.schedules.precheck_caller`, advisory — gets the verify-only rules for a to-do with a wait, never the person's-click rule): `{todo, session, how: "sent"\|"new", detail}`. The to-do goes to the session that added it as a MindFlock note (mailbox kind `note`, delivery `auto`) when that session is LOCAL, open and its agent not offline; otherwise a new session `check-<slug>` is created (the Run now create, default agent) with a self-contained task, in `folder`, else the folder its session worked in (an offline session's repository, or its Recently closed entry's). Either way the agent is told to do or verify it, not to take irreversible or outward steps (merge, deploy, push, pay, delete …) unless the to-do is exactly that one step, and to report with `update_todo(answer=…, done=true only when verified)`; the item gets `check: {state: "working"}` and the hand-off on its `thread`. Refused, nothing stored: 404 `not_found`; 409 `done` (already checked off), `busy` (an open session already has it), `need_folder` (no folder known: send again with `folder`); 400 for a folder that doesn't exist; 502 `start_failed` with the create's error. Body `{error, code}` |
| POST | `/api/todo/check` | `{ids: [...] (≤ 50), folder?}` | The same for several: `{results: [{id, ok: true, session, how, detail} \| {id, ok: false, code, error}], todos: [item…]}` in the order asked. To-dos that need a new session share ONE per folder (its task lists each, reported separately). `folder` applies to every one whose folder is unknown |
| POST | `/api/todo/items/{id}/wait` | `{on: "pr_merged"\|"live"\|"time", pr_url?, at?: "YYYY-MM-DDTHH:MM", delay_min?: int, approval?: {what}}` or `{cancel: true}` | `{todo}` — sets (or replaces) the item's `wait` (`state: "waiting"`, `since` now). `pr_merged` / `live` need `pr_url` (else the item's own `pr_url`), `time` needs `at`, `delay_min` (0–10080) only with `live` (absent: Verify's deploy delay, `deploy_delay_minutes`). `pr_url` must be a GitHub pull request link (`https://github.com/<owner>/<repo>/pull/<number>`; an issue, a commit or another host is a 400). The ONE way to re-arm a wait or change an approval: a new wait asks a set `approval` afresh; `approval` replaces it (`approval.what` is one line, ≤ 300 characters); `approval: ""` drops it — only from the page (the same test as `/approve`; from any other caller the stored approval is kept) and only on a to-do whose action is a checking action: the server adds `{what: its action}` (the "after/once/when …" clause taken out, first letter lower-cased, ≤ 300 characters) whenever a to-do is armed without one, here or by `POST /api/todo/items` / MCP `add_todo`, unless its action starts with confirm, check, verify, see whether, look at, make sure, ensure, test, watch, review, compare, measure, count or read (or is a question) and no later clause starts with an outward verb. 409 while an agent check of the item is starting or working. A pending approval whose action changes — or whose to-do's `text` / `details` / `steps` change by PATCH — gets a "Changed while it waits for your approval" line on its thread and a new `token`. `cancel` → `state: "cancelled"`. 400 for a wait missing what it needs, 404, 409 when the item is done |
| POST | `/api/todo/items/{id}/approve` | `{what, seen, now?: true}` — `what` = the `approval.what` the person read, `seen` = the `approval.token` the list gave | **Person only**: the person approves the item's one action. The agent check starts (as **Have an agent check**), its rules saying the person approved exactly `approval.what` and nothing beyond it; `approval.approved_at` is stamped — and a wait approved with `now: true` marked met "approved early" — only once it started, and only if the to-do still says what was approved (else `approved: false` and a thread line) → `{todo, session, how, detail, approved}`. 403 `{error, reason: "person_only"}` unless the request looks like the page itself (the test that guards a schedule's precheck, `core.schedules.precheck_caller`: no `Authorization` header, not relayed by another device, `Sec-Fetch-Site: same-origin` or `none`, and on Linux not a process under one of the server's sessions — a local process that forges a browser's headers gets past it: the check a wait starts on its own is told to verify only); 409 `{error: "this changed since you looked: …", code: "changed", what, token}` when `what` or `seen` is not the current one; 409 when the wait is not met — waiting, cancelled or declined (send `now: true` to approve anyway: the wait is marked met "approved early") —, when there is no approval or it was already approved, or the item is done; 409 `busy` / 502 `start_failed` with nothing stamped and the wait untouched (approve again) |
| POST | `/api/todo/items/{id}/decline` | `{close?, note?}` | **Person only** (403 as `/approve`). `{todo}` — `approval.declined_at`; a waiting wait is cancelled; the item stays open as the person's ("I'll do it myself"). `close: true` is "Not needed": the to-do is checked off too, and `note` (the person's why) is kept as `approval.note`. 400 for a `note` that is not a string; 409 when there is nothing to decline (no approval, or approved) |
| DELETE | `/api/todo/items/{id}` | | `{ok: true}` — moved to history, outcome `removed` (a waiting wait is cancelled) |
| POST | `/api/todo/order` | `{ids: [...]}` open ids in the wanted order | `{todos: […]}` — unknown ids ignored, open items not named keep their relative order after the named ones; tiers still win |
| GET | `/api/todo/history?limit=200&q=text` | | `{history: [entry…]}` newest first: done items still in the list + the history file; `q` matches text, details and session |
| POST | `/api/todo/history/{id}/restore` | | `{todo: item}` — back in the list, open, at the end of its tier |
| DELETE | `/api/todo/history/{id}` | | `{ok: true}` — forget one entry (a done item still in the list is removed without going to history) |
| GET | `/api/todo/badge` | | `{count: open, needs_you, open, ready, waiting, title: "2 to-dos marked for you · 7 open · 3 waiting"}` (`count` 0 = no badge) |

**Waits** (`addons/todo/waits.py`). An item's `wait: {on, pr_url?, at?,
delay_min?, state: "waiting"|"met"|"cancelled", since, met_at?, seen?,
error?, error_since?, flagged_at?}` and `approval: {what, approved_at?,
declined_at?}` are also accepted by `POST /api/todo/items` (never by `PATCH`
or `PUT /api/assistant/todos`, which keeps the stored ones whatever it is
sent; `approved_at` / `declined_at` are only ever set by `/approve` /
`/decline`). Every 60 s, when some open item is waiting, the server's
watcher reads each PR by URL (`gh pr view`, else REST with the app's token;
at most once per PR per 120 s, at most 10 PRs per tick, the one read
longest ago first) and the clock: `pr_merged` is met once the PR merged,
`live` `delay_min` after the merge, `time` at `at`. Met flips the wait to
`met` (with `met_at` and `seen`, e.g. "PR #3931 merged 14:02") on disk
before anything else, so it acts once, across restarts. Then: no
`approval` → the agent check starts (a failed start: `check: {state:
"stopped", error}`, a thread line, `kind: needs_you`, no retry); an
`approval` not given → no session starts, `kind: needs_you`, a thread line
"Ready: <seen>. Approve to have an agent <what>.", and `todo.approval_wanted`
(`data: {id, text, what, seen, detail}`; the `todo_approval_wanted` push, on
by default, in generic words: "A to-do is ready for your approval"). A PR closed without merging keeps
the wait `waiting` with `error: "closed without merging"` and makes the item
needs-you, once, and that PR is not read again (`POST …/wait` re-arms it).
Any other read error (a 404, a private repo, no token) is kept on the wait
with `error_since`; after 30 minutes the item is handed to the person once
(`flagged_at`, `kind: needs_you`, the reason on its thread) and its PR is
read every 30 minutes; a good read clears it. Time waits are judged before
any PR is read, and the clock is read again after the reads. Every start — a
click, a tick, an approval — first claims the item under the store's locks
(`check: {state: "starting", claim}`), so racing starts make one session;
whatever fails gives the claim back. Claims (and a working check's
180-minute timeout) are stamped and aged by the store's own clock only —
the watcher's `now` judges waits, never claims; and a claim reads which
sessions are live under the same locks, so a check another start has just
stamped `working` is busy, never taken over. A claim older than 5 minutes is a
failed start: not busy, not handled, and the next tick marks it `stopped`
("the check didn't start (nothing reported back within 5 minutes)", `kind:
needs_you`, `todo.checked` with that reason), once, keeping the claim's
id. A start that comes back after that is adopted (`check.state:
"working"`, the kind restored, "It started late: …" on the thread); one no
to-do can take (done, deleted, a newer claim) closes its new session and
is `start_failed`. A PATCH of `text` / `details` / `steps` on a to-do with
a wait, and every claim, run the same approval gate as arming; a key
re-add never arms a wait while a check is starting or working. The store's writes hold `todos.json.lock` (a file
lock) as well as the process lock, so two servers sharing the Assistant
folder flip a wait once. A check the watcher starts with no approved
approval is told nobody asked for it now: verify and report only, nothing
outside the checkout, and name the one action that would need the person's
approval. A wait met more than 5 minutes ago that should have
started a check (no approval, or one approved) but has no check at all (or a
`starting` claim nobody finished) — the server went down between the flip
and the start — is never started late: it
gets `check: {state: "stopped", error: "the check didn't start (the server
restarted)"}`, a thread line, `kind: needs_you` and `todo.checked` (`state:
"stopped"`), once. Ticking the item done or deleting it cancels its wait.
Every tick also stops a check still `working` 180 minutes after it started
(`state: "stopped"`, "The check never reported" on its thread, `kind:
needs_you`, `todo.checked` with `state: "stopped"`). Off under pytest and
with `MINDFLOCK_TODO_WAITS=0` (the UI preview).

Done items stay in `todos.json` (the Assistant reads them there) and also show
in history; after 7 days done they move into `todos-history.json` (on write,
at startup and on the slow pass).

**Event.** `addon.todo.changed` on the bus after every change to the list or
history, whoever made it (these routes, the MCP tools, the Assistant's routes,
an auto source): `data: {reason: "added"|"updated"|"done"|"reopened"|"removed"|
"restored"|"order"|"archived"|"asked"|"answered"|"checking"|"checked"|
"check_stopped"|"wait"|"wait_met"|"wait_error"|"approved"|"declined", id,
open, needs_you}`.
Clients refetch on it. An answer also emits `todo.answered` (`session` = the
answering session; `data: {id, text, session, detail}`), which the
`todo_answered` notify rule pushes; an agent check's report emits
`todo.checked` instead (`data: {id, text, session, state: "done"|"needs_you",
detail}`; the `todo_checked` rule).
The reminder loop stamping `notified_at` is bookkeeping and emits only
`todo.due`.

**No auto copies** (docs/vision/todo.md "Dedupe"): the server no longer adds
To-do items for a Verify step waiting on you, a route at a Wait for me stop or
a team-run escalation — the To-do dialog's **Need you** group shows
the real thing, with its own actions. Old copies (`source` `verify` / `flight`
/ `run`) still open are closed once by the slow pass (about every 60 s),
marked `auto_closed: true`; History keeps them. A follow-up in needs_you keeps
its `followup:<id>` item, which counts nowhere (badge, events, the phone) —
the follow-up card in the To-do window is where it is decided.

#### Ready to check (check cards)

The To-do dialog's **Ready to check** group (design:
[vision/todo.md](vision/todo.md) "Check cards"; code:
`backend/web/addons/todo/review.py`). One card per **top-level** session (no
live parent) and branch whose branch has commits not on its base branch and
no merged PR: filed or refreshed when its turn ends (`session.turn_ended`;
one git probe off the event thread, never per request), when it calls
`report_result` (the MCP posts `/api/todo/review/report`), and by a slow
scan every ~2 min for idle sessions whose branch or diff stat moved since
they were last probed (a restart). Workers, Verify run sessions and the
sessions checking a card never get one. Store: `review.json` next to
`todos.json`.

Claims and steps come from, in order: the session's `report_result`
(`claims`, `how_to_check`; the last report keeps speaking for the branch
until a new one), its Verify plan for that branch (agent steps → claims, the
current run's results as their evidence; person steps → steps, a person's
pass/fail as `works`/`doesnt`), else one claim = the last turn's summary with
`evidence.result: "none"`: its `Say:` line, else its first sentence as it reads
(`core.spoken.written_for`, code, paths and commit ids kept — the row's
`last_say` is the line for the ear and drops them).

```
Card = {
  id: "rv_<session>-<6 hex of the branch>",  // stable per session + branch
  session, title,                // title = the task headline
  branch, base, ahead,           // commits not on base
  diff: {files, added, removed}, // the committed range
  pr: {number, url, state} | null,
  finished_at,                   // epoch s: the turn / report that made it ready
  claims: [{text, evidence: {result: "pass"|"fail"|"none", how, by:
            "agent"|"independent"|"you", at, link?, output?},
            agent_evidence?}],   // agent_evidence: what the agent said, once a checker's evidence replaced it
  steps: [{text, expect, result: "works"|"doesnt"|null}],
  verdict: {state: "open"|"looks_good"|"sent_back"|"dismissed", at, note,
            shipping: depth|null,  // the Fast-track rung a Looks good started
            outcome},              // what it really did: "Marked reviewed — nothing ships", "PR #412 opened into main"
  check: {session, state: "working"|"done"|"stopped", at, status?, summary?} | null,
  ship?: {far, effect},          // open cards: how far a Looks good carries it now (the session's Fast-track rung, which a route's ship stop arms too; "" = nothing ships) and the effect line, the same words GET /api/decisions puts under the review Yes
  source: "report"|"verify"|"turn",
  closed: null|"shipped"|"merged"|"session_closed"|"session_deleted",
  status, summary,               // the last report's, or null
  live                           // its session is still here
}
```

A card is **open** while its verdict is `open` and `closed` is null. It
closes on a verdict, its PR merging (`session.pr_state_changed` MERGED), its
branch running out of unshipped commits, or its session closing with nothing
unshipped (a session closed WITH unshipped commits keeps its card, `live:
false`), or its session being Deleted, unshipped work or not
(`session_deleted`: the person is done with it, so "does it look right?"
leaves Needs you; Reopen brings exactly these back). New work reopens it: a `sent_back` card on the agent's next turn or
report; a `dismissed` one on new commits; a `looks_good` one only on a new
`report_result` with new commits (a Fast-track's own commit doesn't); a
closed one on new unshipped commits. A refresh on the same head keeps the
person's step answers and a checker's evidence.

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/todo/review` (`?all=1`) | | `{cards: [Card…]}` — open cards, newest work first; `all=1` adds the closed and decided ones |
| POST | `/api/todo/review/report` | `{session, status, summary, details?, claims?: [{text, evidence?: string \| {result?, output?, how?, link?}, how?, link?, result?: "pass"\|"fail"\|"none"}], how_to_check?: [{text, expect?}]}` (≤ 30 each) | `{kind: "card"\|"check"\|"none", card: Card\|null, detail}` — what `report_result` from a session with no parent posts. `card`: its card was filed/refreshed (a claim's `result` defaults to `pass` with evidence or `how`, else `none` = "the agent says so; not checked"); `check`: the session is checking a card, its claims became that card's evidence (`by: "independent"`: matched by position when the counts agree, else by text; new ones are added); `none`: no unshipped commits, no card. 404 `not_found` (not a local session with a workspace), 409 `has_parent`, 400 bad claims |
| POST | `/api/todo/review/{id}/step` | `{index (0-based), result: "works"\|"doesnt"\|null}` | `{card}`; 400 `bad_step`, 404 `not_found` |
| POST | `/api/todo/review/{id}/verdict` | `{verdict: "looks_good"\|"send_back"\|"dismiss"\|"reopen", note?, far?, words?}` | `{card, shipping: depth\|null, detail}`. **looks_good since 1.0 (T-177)**: carries the work as far as the card's button said — the card's chip, else the project's rule (`/api/carry`), else on an updated install the session's own route — through `instance_ship_now` (no idle wait, every ship guard). `far` (and `words: {label, effect}`) are what the pressed button said: when how far it goes changed since, nothing is sent and it answers **409** `{code: "changed", far, words, error}` with the new words; a press that does not say `far` is refused **409** `say_far` whenever the work would leave this computer. Two presses at once are one (the second sees `{already: true}`). A run that stops part way reopens the card with `verdict.half {far, done, rest, reason}`: its Yes is then "Do the rest: …". What follows describes 0.24: **reopen** is Undo: a `dismissed` card, or a `looks_good` one whose `shipping` was null, is open again; 409 `not_reversible` for a card that was sent back (its note is typed into the agent) or whose Looks good started a Fast-track ship; an open card answers 200 unchanged. **looks_good**: when the session is live and its Fast-track (autopilot) has a rung (`commit`/`push`/`pr`/`merge`), arms that same rung through `POST /api/instances/{title}/fast-track` (arm-and-wait; the driver ships) — it merges only when that rung is `merge`; else only marks it reviewed. `detail` says what happened in words: "Marked reviewed — nothing ships", or what the ship is doing ("Marked reviewed. Committing, pushing and opening a PR into main"); each step it then lands (`session.autopilot_changed`) becomes the card's `verdict.outcome` and a `todo.review` event with `reason: "outcome"` ("Pushed feat/x to origin" → "PR #412 opened into main", "PR #412 merged into main", "Stopped before it was done: …"). 409 `ship_failed` (the arm's error; nothing recorded). **send_back**: a MindFlock note (mailbox kind `note`, delivery `auto`) with the note, the steps marked `doesnt` and the claims whose evidence failed, asking for a fix and a new `report_result` with evidence; 409 `gone` when the session is closed; 400 `note_required` without a note (empty or only spaces): a Send back always says why (SPEC §6.3), on every surface. **dismiss**: hides it |
| POST | `/api/todo/review/{id}/check` | | **Have an agent check**: `{card, session, detail}`. A new session `check-review-<slug>` (the Run now create, default agent) in the session's repository, cut from the card's head commit (`base_ref`, `base_branch` = the card's base): a clean checkout. Its task lists every claim (with the agent's evidence) and the person's steps, says to verify each from scratch without committing or pushing, and to report with `report_result(claims=[{text, result, how, evidence}], …)` in the same order. The card gets `check: {session, state: "working"}`; the report makes it `done`, the session closing first `stopped`. 409 `busy` / `need_folder`, 502 `start_failed`, 404 |

`review.open_count()` is the badge's `ready`. **Event** `todo.review` after
every card change: `new: "ready"` when a card opened or reopened, else
`"changed"`; `data: {reason, id, session, open, detail?}`; `reason: "outcome"` adds `outcome` (the line) and `final` (the ship finished or stopped). The
`todo_review_ready` notify rule ("Work ready to check") pushes the `ready`
ones: **on** for a new install (SPEC §6.6), while an install that saved any
rule choice before 1.0 keeps it off unless it was turned on (`was_opt_in`), and so
does a home used before 1.0 with no choice saved (`off_for_updaters`, SPEC §14.3).

### Follow-ups

**Follow-ups** (addon id `followup`, prefix `/api/followups`; API only: the
To-do window shows them, and the To-do extension declares their commands and
Add dialog; `/api/followups/badge` stays for clients that count them) record something
you made plus the question to answer about it later, and check on it at the
time you choose: an agent investigates (the origin session by message, else a
new read-only `check-<slug>` session), a command runs, or you are reminded.
The full contract — data model, states, verdict table, when text — is
[followups.md](followups.md). Store: `$MINDFLOCK_FOLLOWUPS_FILE`, else
`~/.mindflock/followups.json`.

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/followups?closed=0\|1&limit=500` | | `{followups, counts: {watching, checking, needs_you, closed, due_24h}}` — open ones needs_you, checking, watching (by `next_at`); `closed=1` adds the closed ones, newest first |
| GET | `/api/followups/{id}` | | `{followup}` |
| POST | `/api/followups` | `title`, `question` (required); `when` (default `tomorrow`), `every`, `max_checks`, `until`, `mode` (`agent`/`you`/`command`), `prefer_origin`, `command`, `cwd`, `success`, `baseline`, `how`, `session`, `repo_path`, `branch`, `pr_url`, `links`, `tags`, `priority`, `created_by`, `auto_close`, `timeout_min` | 201 `{followup}`; a local `session` fills `repo_path` (its repo root) / `branch` / `pr_url`; an agent check with neither `session` nor `repo_path` is a 400; a `command` check whose folder holds someone else's pull request is stalled, saying why, until a person approves the command (setup trust, kind `command`) and it is checked again |
| PATCH | `/api/followups/{id}` | any create field but `created_by`; `when` replaces the checkpoints | `{followup}` — 409 for `when` on a closed one |
| DELETE | `/api/followups/{id}` | | `{ok: true}` |
| POST | `/api/followups/{id}/check-now` | | `{followup}` — due now, the scheduler runs it at once; 409 when closed or already checking |
| POST | `/api/followups/{id}/snooze` | `{when}` | `{followup}` — watching from the first time, the rest queued; 409 when closed or checking |
| POST | `/api/followups/{id}/close` | `{outcome: worked\|didnt_work\|dropped, note?}` | `{followup}` — 409 when already closed |
| POST | `/api/followups/{id}/reopen` | `{when?}` (default `tomorrow`) | `{followup}` — 409 unless closed |
| POST | `/api/followups/{id}/checks` | `{verdict: worked\|didnt_work\|inconclusive\|not_yet, summary, evidence?, next_check?, by?, session?}` | `{followup}` — the verdict table applied; 409 when closed |
| GET | `/api/followups/when?text=&every=` | | `{ok: true, times: [epoch], labels: [str], every_min}` or `{ok: false, error}` |
| GET | `/api/followups/badge` | | `{count: needs_you, title}` |

Errors are `{"error": "…"}`: 400 bad input (an unparseable when text names
the piece), 404 no such follow-up, 409 wrong state, 500 the file can't be
read or written.

**Scheduler.** Every ~20 s the server claims the due checks under the store
lock (status `checking`, so two ticks never fire one twice) and runs them;
a check with no report after `timeout_min` gets the `stalled` verdict. An
agent check that can't even start (no folder, the create refused) is
`stalled` at once with the reason.

**Events.** `addon.followup.changed` after every change (`data: {reason, id,
status}`; clients refetch). `followup.checking` when a check starts (`data:
{id, title, via: origin|new|command, session}`). `followup.needs_you` when one
turns needs_you (`data: {id, title, verdict, detail}`) — pushed by the notify
rule `followup_needs_you` (on by default). While needs_you, a To-do item with
key `followup:<id>` (kind `needs_you`) is open; leaving needs_you closes it
(`auto_closed`). Ticking that item off does not close the follow-up.

## Authentication

A single shared bearer token gates the whole server — HTTP routes and
websockets alike — via one ASGI middleware (`web/core/auth.py`).

- **On when exposed.** Enabled when `CS_WEB_MODE` is a non-local mode (e.g.
  tailscale — an explicit opt-in; `run.py` defaults to local), OR
  `MINDFLOCK_AUTH_TOKEN` is set, OR `MINDFLOCK_AUTH=1`. Off for a plain
  localhost run, a bare `uvicorn`, and the test suite (all leave `CS_WEB_MODE`
  local/unset). `MINDFLOCK_AUTH=0` forces off. A *persisted* token never flips
  the gate on by itself.
- **Token.** `MINDFLOCK_AUTH_TOKEN` env → `general.auth_token` setting →
  auto-generated + persisted on first exposed start. Printed in the startup
  banner and baked into the `/m?token=…` QR so a phone lands signed in.
- **Proving it.** An `mf_auth` cookie, `Authorization: Bearer <token>`, or
  `?token=` (which redirects to set the cookie and strip the token from the
  URL). A browser navigation without a token gets a tiny inline login page; an
  API call gets `401`; a websocket is closed with code **4401** (the SPA/mobile
  head reload to the login page on 401/4401).
- **Trusted Tailscale accounts (opt-in; Settings → Your computers → Advanced).** When
  `general.tailnet_trusted_logins` is non-empty, a request whose tailnet peer
  `tailscale whois` reports as an **untagged** node owned by a listed login
  skips the token — HTTP and websockets alike (`web/core/tailnet_trust.py`).
  Tagged nodes, nodes shared in from another account, other accounts' nodes,
  non-tailnet addresses and `X-MindFlock-Remote` relays never qualify. A
  direct tailnet peer that carries `X-Forwarded-For`, `Forwarded` or
  `X-Real-IP` is refused. Requests through `tailscale serve` (the shared phone
  link) arrive on loopback with `X-Forwarded-For`. Only the last hop is
  believed, and only on Linux, when `/proc/net/tcp{,6}` shows the client-side
  loopback socket ESTABLISHED and owned by root (tailscaled) or the server's
  own uid. Elsewhere those requests still need the token. Whois answers,
  misses included, are cached 60 s per IP. The Origin and Host checks below
  still run first. **Rotating the token does not sign these devices out.**
  Revoke by unticking the login, or by removing or tagging the device in
  Tailscale (up to 60 s to apply).
- **Several devices, one origin.** The shared phone link is one hostname
  answered by any of your devices, each with its own token. So every sign-in
  sets `mf_auth_<12 hex of sha256(token)>` beside the plain `mf_auth`, and the
  gate accepts the request when any `mf_auth*` cookie (up to 16) is this
  server's token. `?token=` may repeat (the shared QR carries one per paired
  device). The request passes if one of them is this server's, and the
  redirect then stores all of them, each held to `[A-Za-z0-9_-]{8,256}`. A
  server never accepts another device's own token.
- **Your computers' key.** Once devices are joined ("Your computers", see
  [above](#your-computers-fleet)) every member also accepts the shared fleet key
  beside its own token, in each of the forms above. A device's phone QR
  carries its own token plus the fleet key (none at all with the gate off),
  and the sign-in cookie it sets belongs to that device's origin, so a phone
  that scanned one device's QR is signed in there, not on the others' own
  URLs. Only the shared phone link, one origin answered by any of your
  devices, signs it in wherever the link lands. A caller signed in with the
  fleet key is never shown a device's own token: `GET
  /api/settings/auth-token`, `GET /api/mobile` (its QR comes back as the bare
  URL, `token: null`) and the rotate answer withhold it. `GET /api/mobile` and
  the rotate answer hand it only to a caller presenting that own token or to
  this machine itself (unrelayed).
- **One-tap dialog buttons.** `POST /api/notify/act/<token>` passes the gate
  with no credential of ours — it is fired by the ntfy app on the phone, which
  holds none. The token **is** the credential: 32 lower-case hex, minted when
  the dialog push was sent, single use, ten minutes, bound to one dialog and
  one key (`core/voice_actions.py`). POST only, exactly that path shape
  (`auth._PUBLIC_VOICE_ACT`), so nothing else under `/api/notify` opens up.
  See [Addon routes](#addon-routes).
- **The join page.** `GET /join` (exactly that path, `auth._PUBLIC_PATHS`)
  passes the gate with no credential: it is the page a peer invite link opens,
  and the person opening it is a stranger. It is a static file
  (`static/join.html`) that asks the server for nothing; the code it shows is
  in the URL fragment, which the browser never sends. See
  [Peer links — join by link](#peer-links--join-by-link).
- **Changing what runs on your devices (gate on or off).** Routes that write
  what agents run with — `POST /api/settings` (every field except
  `general.onboarded`, `general.last_repo_path`, `ui.surface` and `ui.accent`; `general.setup` is written only by the server's own hooks and `POST /api/setup/<step>/skip`), `PUT
  /api/settings/ticketing/sources`, `PUT /api/settings/auth-profiles`,
  `POST/PUT/DELETE /api/providers*`, `POST/DELETE /api/templates*`, `POST
  /api/prefs` with `keymap` or `prompt_presets` (those fields only: the rest
  of the batch is saved, and the answer names them in `refused`), `POST /api/notify/ntfy`,
  `POST /api/notify/rules/{id}`, the repo-scope `/api/red-zones` writes
  (add, delete, companions, plan-first), `POST /api/cursor/autoadopt`, the
  `/api/peer` writes (invites, join, unlink, address, perms, share, export,
  mirror)
  joint tasks)
  and `POST /api/settings/sync{,/now,/resume,/pin}`, plus `POST
  /api/settings/auth-token/rotate`, `POST /api/providers/{name}/login-close`,
  the stored-secret Test routes and a session's repo-scope red-zone writes —
  answer **403** `{error: "this changes how your devices run agents, so that
  device only takes it from you: make the change on that computer itself or
  from one of your devices, or sign in with the access token shown there…"}`
  unless the caller presents this device's token or the fleet key,
  is this machine itself (loopback, unproxied), or is a trusted Tailscale
  account — and never when another MindFlock relays it
  (`auth.may_configure`). The one exception is a server nothing beyond this
  machine can reach (`CS_WEB_MODE` local or unset, no forwarding header). Why:
  on a gate-off device reachable on the tailnet any node gets past the gate,
  and a synced field it wrote (`coding_cli.default_launch_args`, a template's
  program, a custom agent) would be stamped as this device's edit and spread
  by settings sync to every device holding the fleet key. With the gate on
  this refuses only relayed requests. None of these routes is on the
  remote-control forward allow-list.

Independent of the token gate — enforced even when it's off — the middleware
refuses browser cross-origin requests and DNS-rebinding hosts. These checks
run **before everything else**, public paths included: a cross-site
`POST /api/auth` is refused too.

- **Origin check (all modes).** A request carrying an `Origin` header whose
  host is neither loopback nor the request's own `Host` is refused (HTTP 403 /
  WS close **4403**). WebSocket handshakes ignore CORS, so this is what stops
  a malicious webpage from opening `ws://127.0.0.1:8765/...` and driving the
  agent terminals. Non-browser clients (curl, the CLI, other MindFlock
  servers) send no `Origin` and are unaffected.
- **Host check (local mode).** With `CS_WEB_MODE=local` only loopback `Host`
  headers are answered — a public domain rebound to 127.0.0.1 gets 403. The
  one exception is the shared phone link's service hostname
  (`<name>.<tailnet>.ts.net`), once this server advertises it. `tailscale
  serve` keeps the original `Host` on the request it forwards to 127.0.0.1,
  and only the tailnet resolves that name.
- **Host check (tailscale mode).** A tailnet-exposed server answers only
  its own names: loopback, this node's tailnet addresses and MagicDNS names
  (full and short — from the shared `tailscale status` snapshot, re-read in
  the background every 30 s; a failed read keeps the last names), the
  shared link's service hostname, and — only while bound to every interface
  (`MINDFLOCK_BIND_ALL`, or the fallback when tailscaled wasn't up or its
  addresses can't be bound here) — this machine's LAN addresses and
  hostname. Anything else is a 403, so a page rebound onto the tailnet IP
  (or 127.0.0.1) gets nowhere even with the gate off. The phone over
  MagicDNS, `tailscale serve`, the shared link, and another member calling
  by IP or by name all pass.
- **"From this machine" names this machine.** The loopback shortcut
  (`privileged`, the token reveal, `may_configure`) needs the `Host` header
  to be a loopback name too (`localhost`, `127.x`, `::1`): a rebound page
  reaches 127.0.0.1 from a loopback peer with its own name as the `Host`.
- **Through the device tunnel is not "this machine".** "Reach my computers
  from anywhere" hands another device's authenticated stream to this server
  over loopback. The tunnel registers the local port of each such connection
  first (`backend/peer/tunnel_peers.py`), and the outermost middleware then
  marks the request (`scope["mf_tunnel"]`) and replaces its client with a
  non-address (`devices-tunnel`), so no loopback, tailnet or proxy-trust rule
  matches it. `auth.tunneled` requests get the gate **on** whatever the mode:
  public paths, member routes, or a valid token / current fleet key, else
  401. They are never "from this machine". See
  [devices-anywhere.md](devices-anywhere.md).

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/auth` | Body `{token}` — validate + set the `mf_auth` cookie (login-page target; always allowed through the gate). `200 {ok}` or `401`; never echoes the token |
| GET | `/api/settings/auth-token` | This device's own token in the clear for Settings → Access & security (generated and persisted on first use) → `{token, auth_enabled}` — but only to a caller that already presents that own token (cookie or bearer), to this machine itself (loopback, unproxied, not relayed), or, with the gate off, to any direct caller of a server nothing beyond this machine can reach (`CS_WEB_MODE` local or unset, no forwarding header) — never to an anonymous tailnet caller of a gate-off, reachable server, which the token would make privileged. Anyone else — a phone or browser signed in with your devices' key, a member relaying — gets `200 {token: null, auth_enabled, reason: "signed in with your computers' key"}`: the fleet key must not collect every device's own token, which would outlive a removal |
| GET | `/api/settings/tailnet-trust` | Settings → Your computers → Advanced's **Trusted Tailscale accounts** (moved there from Security): `{available, self_login, self_tagged, logins, shared_link_supported, trusted}` — `logins` are the Tailscale logins owning at least one UNTAGGED node on the tailnet (the choices); `trusted` mirrors `general.tailnet_trusted_logins`; `self_login` is `""` when this node is tagged; `available:false` = no `tailscale` binary or the daemon is stopped. Reads the shared `tailscale status --json` snapshot (re-read at most every ~5 s, `backend/tailscale_cli.py`). The list is saved through `POST /api/settings` (`{"general": {"tailnet_trusted_logins": [...]}}`), lower-cased and de-duplicated on load. What trust grants: see the Trusted Tailscale accounts bullet above |
| GET | `/api/settings/sync` | Settings → Your computers → **Settings sync**: `{enabled, error, paused, choices[], device, joined_from, in_fleet, devices: [{key, label, syncing, last_sync, withheld[], error}], pinned[], separate: {<pin>: <label>}, deferred: [{path, value, reason}], warnings[], syncable: [{path, label, group}]}` — one row per member of "Your computers" (`backend.web.core.settings_sync`). `error` is `"settings.json couldn't be read — sync paused"` while the file won't parse. `paused` is `"This computer's settings look reset — sync paused"` (with `choices: ["theirs", "mine"]`) when one background scan — a change nobody made through MindFlock, such as a replaced or restored file — would clear 3 or more settings and at least half of what is set here, with 8 or more set: nothing is stamped or exported until `resume`, and `settings.sync_paused` fires once. A save through a route (`POST /api/settings`, `/api/prefs`, ticket sources, provider TOMLs) explains only what it wrote: settings cleared under the paths that save wrote (a field, a group's fields, a store or its entries) don't count, anything else cleared in the same scan still does — a reset file followed by one save still pauses. `pinned` holds `group.field`, `store:<name>` or single entries (`ticketing.sources#<id>` — a source whose id means something different on the device you joined is kept separate this way; `separate` maps each such pin to that device's label, which the Unpin confirm names). `warnings` include a member whose stamps were skipped because they can't be a real time — more than a year ahead of this clock (`"<host>'s clock is far ahead — its changes are ignored…"`; a merely fast clock is never warned about, since a later edit wins either way), sources kept separate, and ticket sources without an id (never synced). `devices[].error` reads `"<host> paused sync — its settings look reset; answer it in Settings → Your computers there"` for a member whose own sync is paused (its export answers 503). `devices[].withheld` is always empty (kept for older clients) |
| POST | `/api/settings/sync` | `{enabled: true, from?}` turns sync on — from THIS device (`from` empty: its values are stamped now and lead) or by first adopting member `from`'s values (→ adds `{adopted[], deferred[]}`); `{enabled: false}` turns it off. 409 when this device isn't in a group of devices or `from` isn't a reachable member; 403 for a relayed request |
| POST | `/api/settings/sync/now` | Run one pass now → the status plus `adopted[]` (403 relayed) |
| POST | `/api/settings/sync/resume` | `{keep: "theirs" \| "mine"}` while `paused` → the status plus `adopted[]`. `theirs` takes your other devices' values back (what's here is stamped older than any real edit, then a pass runs); `mine` treats what's here as the change and spreads it. 400 for another `keep`, 409 while settings.json can't be read, 403 relayed. Turning sync on again (joining a device, or leading from this one) or off — leaving included — also clears the pause |
| POST | `/api/settings/sync/pin` | `{path, pinned}` — keep `path` (`group.field`, `store:<name>`, or one entry such as `ticketing.sources#<id>`) different on this device, or stop (un-pinning lets the group's value win on the next pass) → the status. 400 for a path that doesn't sync, and for `github.automation_device` (which device runs PR review is one answer for the whole group); 403 relayed |
| POST | `/api/settings/sync/nudge` | A member changed something: pull in about a second → `{ok, scheduled}`. Fleet key bearer only (401 `{error, id, epoch, kfp}` otherwise) |
| GET | `/api/settings/sync/export` | What members pull: `{protocol: 2, fleet, device, enabled, stamps: {<unit>: {ts, by, h[, deleted]}}, values, withheld: []}`. Units are `group.field`, `group.field#<key>` for list entries (ticket sources by id, prompt presets by name) and `store:<name>#<key>` (templates, red zones, user provider TOMLs); pinned units are left out. Last edit wins per unit; deletes travel as tombstones. Stamps are hybrid-logical (`max(now, previous + 1 ms)`), so an edit made after seeing a value always wins over it whatever the clocks say; nothing is held back for a clock, and only a stamp that can't be a real time (not finite, negative, or more than 365 days in the puller's future) is skipped. Secrets are included, so the request itself must carry the fleet key or this device's token (401 `{error, id, epoch, kfp}` otherwise), and a puller ignores an export from another group or protocol. **503** `{error}` while settings.json can't be read or sync is paused here — never an empty export, which would read as "everything deleted" |
| GET / POST | `/api/prefs` | UI preferences that follow the person (keymap, prompt presets, theme, diff mode/base, bars, break/idle/hints, `map_tour` = the Map tour was seen, `settings_advanced` = Settings shows its advanced screens, `pane_header` = `{order, hidden}` item ids for Customize → Pane header, `null` = the default set): GET returns every field with defaults filled; POST takes a partial update (`null` clears a field, unknown fields are ignored), is stamped for sync; `keymap` / `prompt_presets` from a caller `auth.may_configure` refuses are left out of the save (not the whole batch) and named in the answer — `{…prefs, refused: [field], error}`, or **403** `{error, refused}` when nothing else was asked for — and the browser keeps them as its own edit (still unsent, never overwritten by a pull) and says so; and emits `settings.synced` with `from: ""` so other open UIs on this server re-pull. Both answer **409** `{error: "settings.json couldn't be read — fix or delete it"}` while the file won't parse (nothing is saved over it, and no defaults are served in its place); so do `POST /api/settings`, `PUT /api/settings/ticketing/sources`, `PUT /api/settings/auth-profiles`, `POST /api/notify/rules/{rule_id}`, `POST /api/notify/ntfy`, `POST /api/ide/open-on-ticket` and `POST /api/settings/auth-token/rotate` (the old token stays valid) |
| POST | `/api/settings/auth-token/rotate` | Mint + persist a NEW token (compromise recovery) — owner only (`auth.may_configure`; **403** otherwise: it signs every phone and paired device out): every issued cookie/QR/paired device is invalidated (trusted Tailscale accounts are not — untick them). In a group of your devices the devices' shared key is replaced too, and so is every reached member's own access token (`/api/fleet/rotate-token` under the new key; the shared-link QR carries the members' own tokens), so a phone signed in before is signed out of all of them. → `{token, auth_enabled, rekeyed[], missed[], rotated[], rotate_failed[], in_fleet, note[, fleet_error]}`: `rekeyed` members took the new key now, `missed` get it when they're back, `rotated` replaced their own token, `rotate_failed` didn't — `missed` ones included, since a member's own token is never replaced later: `note` says phones must scan the QR again and names those members ("Not reached: <hosts> — rotate the token on it/each too (Settings → Access & security there)…"). `fleet_error` when the key change failed (the token rotated anyway). `token` (and a re-issued cookie for this caller) only for a caller that presents this device's own token or is this machine itself, unrelayed; anyone else — a caller signed in with the fleet key, or any remote caller of a gate-off server — gets `token: null` and no cookie. `409` when `MINDFLOCK_AUTH_TOKEN` pins the token, or (`{error: "settings.json couldn't be read — fix or delete it"}`) while settings.json won't parse; `500` when persisting the new token fails (the old token stays valid in both cases) |

### Paired phones

A phone signs in with a credential of its own instead of the shared access
token (`core/mobile_access.py`, `<config dir>/phones.json`, mode 0600, one
record per phone: name, SHA-256 of the credential, created, last seen,
`via`). No service outside your devices is involved.

- **The link carries a one-time ticket, in its fragment.** `GET /api/mobile`
  (for the person's own browser) and `POST /api/mobile/ticket` make the QR
  `<origin>/pair#<ticket>.<fingerprint>` instead of `/m?token=`
  (`core/mobile_pair.py`): the fragment never reaches a server log, a proxy
  or a `Referer`, and `<fingerprint>` is this computer's peer identity
  (`sha256(ed25519 pub)[:16]`, hex) so the app can check it reached the
  computer it scanned. The app reads the link and calls `POST
  /api/mobile/pair` without loading the page; the Camera opens `/pair`.
- **The link may carry a push secret as a third part:**
  `<origin>/pair#<ticket>.<fingerprint>.<push secret>`, 64 lowercase hex
  (32 random bytes, `relay/CONTRACT.md` §2.6), so the iPhone app and this
  computer can check each other's push keys without trusting the network.
  It is made with the ticket, kept with it in memory only, dies with it
  (a ticket shown again keeps its secret; a new QR after a used one gets a
  new ticket and a new secret) and is never in `phones.json`,
  `settings.json`, a log line or an answer field of its own: only in the
  `url` / `qr_target` and `qr_svg` that already carry the ticket. It is
  added only when all hold: the link is https on this computer's own
  tailnet name, served by this MindFlock (one of the pair answer's
  `addresses`; never the shared link, a tunnel or plain http); the
  fingerprint is there; and the QR was asked for by the person at this
  computer itself (`mobile_pair.at_this_computer`: a browser's own fetch
  with no bearer, a loopback socket with a loopback `Host` and `Origin`, no
  forwarding, `Tailscale-*`, proxy or `x-mindflock-remote` header, not
  through the device tunnel; a cookie with the own token from elsewhere is
  not enough). Otherwise the link has two parts as before. The pair call
  checks the phone's push key against it (*Push keys*, below); the
  server's start-up banner never carries the secret.
- A ticket lives in memory only,
  works once and dies after 10 minutes (a QR asked for again within the
  ticket's last 60 s gets a fresh one; at most 20 live). The server's
  start-up banner prints a ticket QR too; its copy in the server log
  redacts `ticket=` like `token=`.
- **The pair call trades the ticket** (`POST /api/mobile/pair`; the
  `/pair` page's web button uses it with `mode: "cookie"`): a new 32-byte
  credential is minted and stored hashed; the web path sets it as the keyed
  `mf_auth_<sha12>` cookie (`Secure` over https, `HttpOnly`,
  `SameSite=Lax`). The ticket is gone whatever happens. `/m` never takes a
  ticket from its address (only `/pair#` links are made, and a ticket lives
  10 minutes in memory, so no older link can still hold a live one). The
  pair call and the hello are throttled per caller address (10 and 30 a
  minute) and in all (30 and 120 a minute). The address is the socket's
  peer: `X-Forwarded-For` is never read (a local process could choose it),
  so behind `tailscale serve` every phone shares the total. Past 4096
  addresses the oldest window is dropped, never all of them. The anonymous
  routes do their slow work (tailscale's status, the identity) only after
  the throttle and the nonce check, off the event loop, and the address
  list is kept for 5 s.
- **Push keys** (`relay/CONTRACT.md` §2.6–§2.9, T-151). The app's pair
  request may add `phone_uid` (32 lowercase hex, the phone's own id, sent
  with or without push), `push_public_key` (X25519, 64 lowercase hex),
  `push_key_proof` (HMAC-SHA256 with the QR's push secret over
  `"mindflock-push/v2|phone key|" ‖ key ‖ uid`, 64 hex) and
  `push_contract: 3`. The ticket is spent first, so a refused attempt has
  used the code up and two calls with one ticket pair one phone; then the
  checks run in the contract's order, before any credential exists
  (`core/push_e2e.py`, `computer_pair`):
  1. no push secret for the code (a ticket made without one): a request
     with push fields is answered `push_contract: 3, push: "none"`, one
     without gets no push field;
  2. no push field in the request (any of `push_public_key`,
     `push_key_proof`, `push_contract`, `push`; `phone_uid` alone is not
     one): **today's answer, byte for byte**;
  3. `push_contract` missing or not the JSON number `3`: paired without
     push, answered `push_contract: 3, push: "none"`; the computer keeps the
     version message for this phone (`push_pairs`, `version_message`);
  4. the key, the uid or the proof missing, malformed or not matching the
     QR's secret (or a key whose shared secret would be all zero): **403**
     with exactly `{"error": "pair_refused"}`: no phone, no credential, no
     key, no cookie;
  5. otherwise the computer makes its own key pair, derives the pairing's
     lock key and sender token, keeps them, and the answer adds
     `push_public_key`, `push_key_proof` (over `"mindflock-push/v2|computer
     key|" ‖ its key ‖ the phone's key`) and `push_contract: 3`. If the keys
     can't be saved the answer is the no-push one instead.

  Only in 5, where the proof covered the uid, does a pairing with a
  `phone_uid` another pairing holds replace it: the old push record is
  deleted, its unregister handed to the sender (`push_pairs.on_unregister`)
  and the old phone signed out as Settings does it. Every other case keeps
  both pairings. The browser's `mode: "cookie"` ignores push fields.
  The keys live in `<config dir>/phone_push.json` (`core/push_pairs.py`,
  beside `phones.json`, mode 0600, atomic, one record per phone id, an
  inter-process lock around every change), never in `settings.json`, a log,
  an event or an answer; a damaged file is said in the log without its
  content and its phones stay paired without push. Signing a phone out
  (Settings, itself, replaced in 5, or forgotten when 50 are paired) deletes
  its record in the same call, after handing it to the unregister hook
  once. `POST /api/mobile/push/registered` and `/push/none` are the phone's
  words about push; every HTTP answer to an app phone carries
  `X-MindFlock-Push` (below).
- **`X-MindFlock-Push: on | off`** is on every HTTP answer to a paired
  phone of kind `app`, errors, refusals and streams too, and on the app's
  pair answer (`200`): `on` only while the relay switch is on and this
  computer knows a relay address (`push_pairs.switch_on`, read as each
  answer's head goes out, no file read). Never on a websocket, to a browser
  phone, a guest, another device or the person at the computer. No header
  means an older computer: the phone reads it as no news, never as off.
  The switch is the setting `notifications.app_push` (on by default) and
  the address `notifications.app_push_relay` or `MINDFLOCK_PUSH_RELAY`
  (empty by default, so it says `off` until one is set); a save in this
  process shows at the next answer, one by another process within 2 s
  (`push_sender.switch_on`, [push-relay.md](push-relay.md)).
- **Each phone is listed and revoked alone** (`/api/mobile/phones`, the
  phone's ⋯ → Paired phones). Renaming a phone, or signing out another, is
  for the person at the computer; a phone may only sign itself out: the
  page with its cookie (a browser's `Sec-Fetch-Site`), the iPhone app with
  its own credential as the bearer (`POST /api/mobile/phones/<its id>/revoke`;
  any other id is **403**, a relayed call is refused). Last
  seen is written at most once a minute.
  A signed-out phone's credential hash is remembered (at most 200, for 180
  days) so its next call is told "This iPhone was signed out"; the hashes
  are compared in constant time and the credential itself is never stored.
- **The phone's credential works as a cookie or a bearer.** The page sends
  the cookie (the app sets it natively, named as the pair call's
  `cookie.name`); the app's notification actions, widgets and share sheet
  send `Authorization: Bearer <credential>`. Never as `?token=`, and never
  as the access token: it signs in that one phone.
- **Answer only** (`can_type: false`, `/api/mobile/phones/{id}/typing`,
  default off) means **"cannot type or start work, can still approve"**.
  It is deny by default (`core/phone_gate.py`, `ANSWER_ONLY_ALLOWED`): such
  a phone reaches only the short list below, on any method, and everything
  else is **403** "This phone can only answer…": every other route, the
  device forwarder (`/api/devices/<dev>/fwd/...`, `device::title`), the
  full web UI, `/extensions/...`, mounted apps and any path nothing serves.

  | Allowed | Why |
  |---|---|
  | `GET /m` | the phone page itself |
  | `GET` its static files (`/mobile*.js`, `/mobile.css`, `/mobile-sw.js`, `/theme.css`, `/spoken-text.js`, `/vendor/xterm.{js,css}`, `/vendor/xterm-addon-fit.js`, the icons) | what `mobile.html` loads, named one by one |
  | `GET /api/decisions` | the cards to answer |
  | `POST /api/decisions/{id}/{op}` | answering a card with one of its own choices |
  | `POST /api/mobile/phones/{id}/revoke` | signing itself out (only its own id) |
  | `POST /api/mobile/push/registered`, `POST /api/mobile/push/none` | its word about its own notifications (no text) |
  | `POST /api/mobile/follow` | following one of this computer's sessions as a Live Activity: a watch, it changes nothing |
  | `GET /api/mobile/phones` | Paired phones (which one is this phone) |
  | `GET /api/instances` | the session list |
  | `GET /api/instances/{title}/{conversation,history,output,dialog,keys,diff,voice,code-map/live}` | reading one session of this computer (never `device::title`) |
  | `GET /api/todo`, `/api/todo/review` | the to-do sheet |
  | `GET /api/outbox` | what the agents sent |
  | `GET /api/mobile-scroll-speed`, `/api/prefs` | the page's own settings |
  | `GET /api/settings` | the page's look: only `settings.ui.accent` and `settings.ui.surface` (what `mobile.js` reads), not the whole document |
  | `GET /api/notify/ntfy` | whether pushes are on (through the phone view: no topic) |
  | `GET /api/remote/hello` | this computer's name and version |
  | WS `/api/events` | live updates |
  | WS `/api/instances/{title}/terminal` | this computer's own session, **watch only** |

  Each listed `GET` handler was read: none returns a lasting credential to a
  phone and none changes state beyond bookkeeping (last seen, the setup
  step "opened the phone page", which dialog a card showed). A card op's own
  steps re-enter the app in-process with a server-set marker no request can
  carry, so they pass. A note on a card is free text to the agent:
  **403** `code: "answer_only"`; a **No** that needs a note goes with a
  fixed note written by the server, "Declined from an answer-only iPhone,
  no note." (the device's kind, never the name the phone chose). The
  watched terminal attaches **read-only** (as a guest link's does: no
  keyboard ownership, never waking a sleeping agent or relaunching a dead
  one; a session that isn't running is a "not running" line and close
  4409) with `-f ignore-size` where tmux has it (3.2+; on an older tmux
  the client is made the window's current size instead of the phone's),
  and every frame the phone sends, resize included, is dropped: a watcher
  never sizes the window someone else is typing in. The phone is not a credential for
  `presented_token` (so not `may_configure`).

  **What an answer-only phone can still press on a card.** Answering a card
  is the point of the mode, so it is allowed, and some cards' choices do a
  lot. Unchanged by this mode, listed so the owner can decide:

  | Card | Choice | What it does |
  |---|---|---|
  | ship, ready for a PR, a team's release | **Yes** | commits, pushes, opens a pull request or merges |
  | a tool permission | **Allow always** | allows that tool from now on, not just this once |
  | a route out of budget | resume | resumes with the budget doubled |
  | setup, budget | **Yes** and the other raises | refused (403 `answer_only`): running a project's commands or raising what it may spend waits for a computer or a typing phone; **Don't run** (its decline step is let through as a card step), **Leave it stopped** and Open session work (`phone_gate.ANSWER_ONLY_CARD_OPS`) |
  | scope, branch moved | **Yes** | refused, for now: Allow this file writes a lasting zone and Rebase and push sends work out (the conservative default until the owner decides); **No…**, **Not now…** and Open session work |
  | helper memory | Allow it, Keep restarting it | refused: they change its memory allowance; Restart it and Leave it alone work |
  | PR checks | every choice | asks the agent to fix the checks, or leaves it |
  | many | **No** | can send work back to the agent, stop a route, or start an agent turn |

  Signing a phone out, or switching it to answer only, ends what it can do
  from then on. A phone that could type had a shell on this computer while
  it was paired, so it could have copied anything the computer holds;
  signing it out does not take that back. Rotate what matters if a typing
  phone is lost.
- **No phone receives a credential that outlives its sign-out.** One check,
  `phone_gate.may_receive_lasting_credential(scope)` (false for any paired
  phone, typing or not), guards each place a lasting credential leaves the
  server, on every method and through the device forwarder (the forwarded
  answer passes back through this gate, so the same view applies):
  - refused, **403** "This holds a credential that would keep working…": `/api/settings/auth-token`
    (the access token), `/api/settings/sync/export`, `/api/fleet/invite`
    and `/api/fleet/request` (the devices' key and join codes),
    `/api/devices/anywhere/invite` and `POST /api/peer/invites` (a peer
    link's pair code and join URL);
  - answered through a phone view (`PHONE_VIEWS`): `/api/settings` and
    `/api/settings/schema` (GET and POST: the ntfy topic and the server's
    password shown as `•••set`), `/api/notify/ntfy` (GET and POST: no topic,
    subscribe URL or QR), `/api/fleet` (no invites, no join code; the joins
    waiting for approval stay), `/api/flights/...` (every answer, an op's
    too: no hook, listen or someone tokens and URLs in a stop's `detail`,
    no trigger token, a someone stop's `webhook` and a call stop's
    `headers` as `•••set`). An answer-only phone's `GET /api/settings` is
    narrower still (the table above). An answer that says JSON but doesn't
    parse is **502**, never sent as it is; a viewed `HEAD` answer goes
    without `Content-Length`;
  - **a save never writes back what a view hid**
    (`phone_gate.keeps_stored`): from a paired phone, the ntfy topic and
    server (`POST /api/notify/ntfy` `topic`/`server`, `POST /api/settings`
    `notifications.ntfy_topic`/`ntfy_server`), a stop's `webhook` and
    `headers` (plan save, step edit and the intake default's `steps`, each
    matched by step id to the steps it replaces: blank, masked or left out
    keeps the stored value; a phone may fill in an empty one) and a hook
    trigger's `token` (dropped: the stored one is kept or a fresh one
    minted, so a phone never picks a token it knows) keep their stored
    values; from anyone, `•••set` in those fields means "keep". A phone may
    not move a stop that holds a saved secret: changing its kind, or a
    call's `url` or `method`, is **403** `code: "secret_destination"`
    ("This stop holds a saved secret…"); one it leaves out is the stored
    one. Steps that a save creates (start, add, import) are matched to
    nothing, so a step never inherits a secret by copying an id, and the
    mask becomes empty. A step `id` that is not text is **400** for every
    caller. A stop's runtime `detail` is never taken from a save;
  - the ntfy test push (`POST /api/notify/ntfy/test`) sends the saved
    topic and token only to the saved server, exactly (scheme, host, port,
    user and path, after normalising): a test aimed anywhere else brings its
    own topic and goes without a token. A phone's `server` is ignored: its
    test always goes to the saved server (with the password its view never
    showed);
  - guest links (`routes/guests.py`): the URLs (they carry the token) go to
    every caller but a phone; a phone gets the links without URLs
    (`urls: false`) and its look never starts the tunnel;
  - shared files (`routes/hub.py`, and another device's thumbnail in
    `core/hub_remote.py`): a secret-looking item has no preview, text,
    bytes or thumbnail for a phone.

  Otherwise a phone that may type reaches what the person's browser does
  (it has a shell, so refusing ordinary screens protected nothing). The
  fleet's `?secret=` poll is public and its secret lives only on the
  joining device. A Listen stop's note is "waiting for the hook": the URL
  is the credential that moves the route on, so it stays in the stop's
  `detail` (only flight answers carry it), never in the session row.
- **The identity and the phone TLS key.** iOS's TLS client offers no
  Ed25519 (`notes/iphone-spikes.md`, spike 3), so a pinned connection needs a
  second key: P-256, kept beside the identity (`<peer home>/identity/phone-p256.key`,
  0600, made with the identity when a pairing code is first made or at
  start-up with pairing on, never by an anonymous request, never replaced
  silently). The identity vouches
  for it: `identity.tls_key` carries the key (`x963`, base64), its SHA-256
  (`sha256`, hex; `spki_sha256`, base64) and `vouch`, the Ed25519 signature
  over `"mfphone-tlskey-v1\n" + x963`. Nothing serves TLS with it yet.
- **https for the phone.** Make reachable (the settings save that turns
  tailscale mode on, with the gate on) also runs `tailscale serve --bg
  --https=443 http://127.0.0.1:<port>`, so the phone gets a normal
  certificate on the `ts.net` name and the app needs no transport
  exception. It leaves any other `tailscale serve` setup on port 443 alone
  (`kind: "busy"`), refuses when Tailscale Funnel is allowed for the name
  on 443 (`kind: "funnel"`: turning https on never makes the server
  public), and says what to fix when Tailscale refuses
  (`GET /api/mobile/https`). The entry MindFlock made is recorded in
  `phones.json` (`meta.https_created`, the node name and port). Turning
  tailscale mode or the sign-in gate off removes it
  (`tailscale serve --https=443 off`) only when that record is there AND
  the entry is still MindFlock's (it proxies `/` to this server's port and
  nothing else); an entry the person made, even one shaped the same, is
  never removed, and a changed entry drops the record. An entry that
  already proxies `/` to this port when Make reachable runs is used (https
  is on) but recorded only if MindFlock recorded making it before, so a
  hand-made one is never removed. *Make reachable* saves the gate and
  tailscale mode together, but the gate takes effect only at the restart,
  so the start-up turns https on when both are on (`mobile_pair.boot_https`).
  With the record set and the gate or tailscale mode off, the leftover
  entry is removed the same way at start-up and then every minute
  (tailscaled may not be up at boot); none of this runs under the test
  suite. The signed https list uses this strict test
  (`mobile_pair.serves_https_root`); the gate-off exposure warning keeps the
  broad one: any `tailscale serve` entry fronting the port.
- **Where the credential may go** (the rule for the iPhone app): only to an
  https origin in `addresses` (the `tailscale serve` name, whose
  certificate the phone checks), or over the pinned P-256 connection. Never
  over plain http, whatever the hello says: the hello proves who signed,
  not who the app is talking to, and a relay on a plain-http path could
  pass a real hello through and keep the credential. The pair and hello
  answers list plain-http addresses apart (`plain_http`, each
  `credential: false`), and the hello's signature covers the https
  origins. The server itself still accepts the credential over plain http
  on the tailnet, where the browser path (the cookie on `http://<tailnet
  name or IP>:<port>/m`) depends on it.
- **Trusted Tailscale logins override the phone switches.** A request from
  a device on one of Settings → Access & security's trusted logins gets in without
  any credential, so a phone on one is not held by sign-out or answer only.
  `GET /api/mobile/pairing` answers `trusted_logins: true` (and the words
  in `trusted_logins_note`) so Settings › Your phone can say so.
- **An agent can't mint a ticket for itself.** MCP tools and the CLI call
  the API with `Authorization: Bearer`; the ticket route refuses any bearer
  or relayed call and any request without a browser's
  `Sec-Fetch-Site`. No MCP tool or CLI command names these routes
  (`tests/unit/test_phone_pairing.py`). An agent with a shell on this machine
  can still read the access token from disk; pairing does not change that.
- **Transition.** Old `/m?token=` links and bookmarks keep working until the
  owner rotates the access token (Settings → Access & security → Rotate). Each phone
  that opens `/m` still signed in with the token is moved onto its own
  credential on that visit (`/api/mobile/phones/adopt`, shown as "moved
  from an old link"), so after one visit from every phone the rotation signs
  nothing of yours out except links nobody uses. The shared link (one URL for
  every device) keeps `?token=` (one per device), unchanged.

**The switch: on by default for new installs.** At the first start of
1.0, a MindFlock home with no access token, no paired phone, no
`state.json` and no `settings.json` with anything beyond what `mindflock
init` writes before the first serve (`general.last_repo_path`) gets the
switch turned on; one that has any of these keeps its setting, and
`GET /api/mobile/pairing` answers `offer: true` while it is off so Settings
→ Your phone can offer it in one line. The choice is made once (recorded as
`meta.default` in `phones.json`) and the person's own switch always wins
after it. Pairing is in force only while **Each phone signs in on its own**
is on (Settings → Your phone;
`general.phone_pairing`, this device only, never synced: settings sync's
`LOCAL`) AND the sign-in gate is on. Otherwise `pairing` is `false`
everywhere: links keep `?token=`, `/api/mobile/ticket` is 409 and no phone
credential is accepted. The gate's half (`backend/web/core/auth.py`):

1. `phone_pairing_on()` reads the switch (an unreadable store reads as off).
2. `AuthMiddleware` lets a request in when, besides the token and the fleet
   key, one of its **cookies** or its **bearer** is a paired phone's own
   sign-in (`phone_signed_in` → `mobile_access.phone_for`) while the switch
   is on, and hands it to `phone_gate.serve_phone` (the allow-list, the
   credential routes, the phone views). A fleet member route goes there too
   unless the owner's token is in a cookie or the bearer.
   A phone's WebSocket is guarded for its whole life: each frame rechecks
   the phone, and a watcher rechecks every 2 s, so signing it out or turning
   phone sign-ins or the sign-in gate off closes it (4401), switching an
   answer-only phone's socket that isn't on its list closes it (4403), and
   flipping the typing switch closes a terminal with 4012 so the page
   reconnects in the new mode (watching or typing). Never `?token=`. Not
   inside `token_valid`: the `?token=` redirect,
   `may_see_own_token` and the fleet routes keep refusing it, so a phone's
   sign-in never turns into the access token.
3. `presented_token(scope)` also answers true for it (a paired phone may do
   what a phone signed in with the token could, except see the token),
   unless the phone is answer only.
4. `GET /pair`, `POST /api/mobile/pair` and `GET /api/mobile/hello` are
   public paths while the
   switch is on (the phone has no sign-in yet). Off, they are not: a refused
   request spends no ticket.
5. A refused request that carries a signed-out phone's credential is
   answered "This iPhone was signed out" (`signed_out: true`) instead of the
   sign-in page or a bare 401.

Turning the switch off stops every paired phone's sign-in at once (a
WebSocket it already holds is closed within a couple of seconds) and keeps
`phones.json`; turning it on again signs them back in. A phone moved from an
old link had its token cookie cleared, so while the switch is off it needs
that old link again.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/mobile/pairing` | `{enabled, live, auth_enabled, phones, ttl_s, offer, default, trusted_logins, trusted_logins_note}`: `enabled` the switch, `live` whether it is in force (switch and gate on), `phones` how many are paired, `offer` whether to offer the switch in one line (an updating install with it off), `default` the one-time choice (`on`, `kept`, or `""` before it was made), `trusted_logins` whether Settings → Access & security's trusted Tailscale logins are set, `trusted_logins_note` the words Settings shows beside the per-phone switches then (`""` when none are set) |
| PUT | `/api/mobile/pairing` | `{enabled: true\|false}` → the state as GET. Only the person at a browser who may change settings: **403** for a bearer call (agents, MCP tools, the CLI), a relayed call or a request without a browser's `Sec-Fetch-Site`, and for a caller `auth.may_configure` refuses; **400** a non-boolean; **409** while settings.json can't be read |

## Server lifecycle

Startup (`lifespan`): a 4 s reload loop adopts sessions created by other
processes; the Cursor auto-adopt loop starts (disable initial state with
`CS_CURSOR_AUTOADOPT=0`); the prompt-queue drain loop starts (feeds queued
prompts to idle agents); the reply-watch loop starts (stats the activity
marker directory every 50 ms and republishes a session the moment its `Stop`
hook files a reply — see [Session events](#session-events-websocket); always on, no env
toggle, off under pytest unless `server._REPLY_WATCH_LOOP_ENABLED = True`);
the persisted scroll speed is applied; a banner with
the local + tailnet mobile URLs (the access token + a QR code if `segno` is
installed) is printed; each addon's `on_startup` runs. The Code Map warmer
(which builds every open session's `GET …/code-map` snapshot in the background,
45 s after boot, one worktree at a time, within 90 s, logging `code map warmed
for N session(s)`) is **off**: the Code tree builds only when its tab is
opened (OD-82); `MINDFLOCK_CODE_MAP_WARM=1` turns the warmer back on, and it
is always off under pytest. Shutdown reverses addon
hooks and cancels background tasks. tmux sessions are *not* touched — they
outlive the server.

**Held offline or asleep (default).** With `general.revive_on_start` off — its
default — the server, before it answers its first request, looks at every
session whose agent was running when it stopped and whose agent tmux is gone:
it holds the ones whose stop looks like a crash (an OOM/crash exit marker, or
memory history ending in distress — `held_offline` on its row, see above) and
puts the rest to sleep (`sleeping.reason: "shutdown"`; see
[session-engine.md](session-engine.md#asleep-after-a-shutdown)); while it runs
it holds an agent that dies uncleanly.
Nothing relaunches a held session until someone presses Start, so a crash
can't refill memory. When anything is held at boot, one `system.sessions_held`
event follows the boot quiet window (`data: {count, titles, detail}`; the
default-on notify rule `sessions_held`: "N sessions stayed offline after the
restart — press Start on the ones you need.") (see
[session-engine.md](session-engine.md#held-offline-the-default-after-a-crash)).

**Background revive (opt-in).** With `general.revive_on_start: true`, nothing
is held: after the 30 s boot quiet window the server relaunches,
in the background, every session whose agent was running when it stopped — two
at a time, oldest first, through the same `_ensure_agent_session` path as
`POST /api/instances/{title}/revive` — skipping paused, provisioning,
peer-shared, workspace-missing, usage-limited and sleeping sessions (see
[session-engine.md](session-engine.md#after-a-restart-asleep-or-held-offline-background-revive-and-nothing-dropped-silently)).
Each revive emits the usual `session.status_changed` / `session.activity_changed`
as it lands. The same setting switches the auto-revive of an agent the OOM
killer took: each session row carries
`ticket` — `null`, or the ticket the session was started from (Intake's
Start, `core/session_tickets.py`): `{source, id, key, name, url, state,
moved_at}`. `state` is its state on the board, asked again every 5 minutes
(and soon after Start moves it); `moved_at` (epoch, 0 = never) is when a
read last found it changed, so a move made on the board shows on the row.
`auto_revive` — `null`, `{state: "pending", reason}` (killed, coming back once
memory recovers; its Offline is not announced meanwhile) or
`{state: "gave_up", reason}` (killed too often this hour, or the relaunch
failed; left Offline). Every row (a `pending` placeholder too) also carries
`waiting_for_memory`: `null`, or the launch gate's record while an automatic
start of it waits for memory (`{id, title, kind, source, parent, since,
reason, why, position, creates}`, [session-engine.md](session-engine.md#launch-gate)).
`why` names what holds it, for the row's wording: `memory` (low now),
`warming` (low once the agents still starting have grown), `cap` (the live
agent cap), `spacing` (automatic starts are spaced apart), `queue` (others
wait ahead of it) or `restart` (carried over a server restart); `reason`
is the sentence. Every change to the queue (a launch joins, starts, fails,
is cancelled, moves up, or what holds it changes) is pushed at once: the
waiting rows are patched in the published `GET /api/instances` list, a row
that left the queue is recomputed, and `system.memory_changed` fires with
`old` == `new` (the level now) and `data: {cause: "launch_gate", gate,
message}` (`gate` = `GET /api/launch-gate`); a level change still fires it
with `old` != `new` and no `cause`. A burst is one push (~0.3 s). A row whose
prompt queue cannot relaunch its agent because the gate's queue is full
carries `queue.waiting` (*can't relaunch the agent yet: 32 launches are
already waiting for memory (the most is 32)*); the prompt stays queued and
the drain asks again each pass.

| Method | Path | Returns / accepts |
|---|---|---|
| POST | `/api/server/revive-all` | Run the revive sweep now and wait for it → `{revived: [title], continued: [title], skipped: {title: reason}, already_running: n, summary}` (`summary` = `"revived N, skipped M: 1 paused, …; K already running; told J to continue"`; a launch that failed is listed in `skipped` with its error; `continued` = the agents that died mid-turn and were queued a *continue where you left off*). Body `{titles: [...]}` (the rail's **Start all**) sweeps just those sessions, agents the user quit included; 400 when it isn't a list of strings. Either form is a person's Start: sessions **held offline** are released and started too (each hold right before its launch; one skipped for `low memory` stays held), where every other sweep skips them as `held offline`. While memory is low the call is **409** `{memory_confirm: true, …}` first, until resent with `start_anyway: true` in the body. Then each launch waits up to 120 s (`MEMORY_WAIT_SECONDS`) for headroom, counting the agents started in the last 90 s as still growing. The rest are listed in `skipped` as `low memory` **and** handed to the launch gate's queue (`waiting: [title]`, present when non-empty), which starts them one at a time as memory allows. So the call can block for that long plus launch time, and a scripted caller needs a longer timeout. Runs regardless of `general.revive_on_start`. Owner only (`auth.may_configure`, **403** otherwise) — it launches agents. One sweep at a time: a second call waits for the first |
| GET | `/api/system/memory` | The machine's memory headroom (`backend.memory_pressure`) → `{level: "ok"\|"low"\|"critical"\|"unknown", available, total, available_pct, swap_total, swap_free, psi: {some_avg10, some_avg60, full_avg10, full_avg60} \| null, swap_in_mb_s: float \| null, oom_kills, guest_level, host: {available, total, available_pct, headroom, headroom_pct, guest_reusable, commit_pct, committed?, commit_limit?, pages_in_median, level, pending, why, at} \| null, pending, why: [string], at, message, gate}`. `level` steps **up** only once a distress signal has held 30 s (until then `pending` is the level it is heading for; a step down is immediate); `why` names the signals that set it in plain words; `oom_kills` counts OOM kills in the last 5 min. Inside WSL `host` is Windows' own memory (commit charge, paging rate, headroom = available + what the VM can reuse) and `level` is the worse of `guest_level` (the VM's) and `host.level`; `host` is null elsewhere, when `MINDFLOCK_HOST_MEMORY=0`, or when the reading is older than 45 s. On macOS the numbers come from psutil (`psi` null; `swap_in_mb_s` from the kernel's `swapins` counter, null for the first 10 s) and the snapshot adds `kernel_pressure` (`kern.memorystatus_vm_pressure_level`: 1 normal → ok, 2 warn → ok unless available is also under the low floor (8% of RAM or 1.5 GB) or the Mac is reading 1 MB/s or more back from swap (held until that is under 0.25 MB/s) — warn alone is routine on a busy Mac —, 4 critical → critical; null when unreadable, and the level then rests on a 512 MB / 256 MB available floor) and `available_source` (`"kernel"` when `available` is the kernel's own estimate, `kern.memorystatus_level` × total, else `"psutil"`, free + inactive). While `low`/`critical`, agent spawns wait in the launch gate's queue, team runs start no new lines and the revive sweep waits ([session-engine.md](session-engine.md#memory-guard)); `message` is the one-line reason, `""` when ok: *memory is &lt;level&gt;: &lt;signals joined by ;&gt;* (*memory is critical: processes stalled on memory 34% of the last minute*; Windows' signals are named as such); `gate` is `GET /api/launch-gate`, plus `gate.turns` (`core.turn_pause.status`: `{paused, since, critical_since, level, cpu, cause, causes, label, reason, waiting: [title], waits_since: {title: epoch}}`, ladder step 4, [placement.md](placement.md#pause-new-turns): `cause` is `memory` or `cpu` while paused, memory winning; `reason` is `label` with how long the pause has stood, `"Waits for memory · 12 min"` (`""` when not paused; `since` is its raw start, kept across a restart); `waits_since` when each waiting session began to wait) and `gate.cpu`, the ladder's CPU level next to memory's (`core.cpu_level.status`: `{level: "ok"\|"busy"\|"unknown", since, busy_for, source: "psi"\|"load"\|"forced"\|"", why, psi_some_avg60, load1, cores, util, label, steps: {starts_wait_after, move_after, pause_after, pause_max, candidate_min_cores}, sessions: [{title, cores}], ours: {cores, in_use, share, measured, meaningful, words}, starts: {since, waited_s, max_s, spent}}`; `starts` is step 1's clock: `since` when the CPU began holding automatic starts in this busy stretch (null when it holds none), `spent` true once it has held them `max_s` (600 s) and lets them go, until the CPU reads not busy; busy = PSI `some avg60` ≥ 40 %, else the load above the core count for 60 s; `unknown` behaves as ok; `ours` is MindFlock's own share of the load: steps 3 and 4 act for CPU only while `meaningful` (its sessions use at least 1 core and a quarter of the cores in use); [placement.md](placement.md#cpu-the-same-ladder)); `capacity` is `{room, session_mb, available_mb, reserve_mb, why, hint}` from `GET /api/memory/capacity`. Also `cpu` — the gauge's CPU line (`backend.cpu_pressure`): `{level: "ok"\|"busy"\|"overloaded"\|"unknown", source: "psi"\|"load"\|"", psi: {some_avg10, some_avg60, some_avg300} \| null, load: [1, 5, 15 min] \| null, cores, per_core, util: percent \| null, why: [string], words, at}` (`util` from `/proc/stat` deltas, or psutil's CPU times where there is none — macOS; null on the first such reading); the level is from `/proc/pressure/cpu` `some avg60` (busy at 40 %, overloaded at 70 %, stepping down at 25 % / 55 %), or where there is no PSI from the load per core (busy at 2, overloaded at 4; `os.getloadavg` on macOS), `unknown` where neither exists (native Windows); `words` is *CPU busy: 34 jobs on 8 cores* — and `long_commands`, the same list as `GET /api/long-commands`; and `terminals` (`core.terminal_ws.stats`): `{sockets, clients, attach_children, untracked, attached, reaped_late, swept}` — terminal sockets open now that hold a tmux client, tmux clients the server tracks, `tmux attach-session` children of the server by the OS's count (null: unknown) and how many of those nothing tracks, then since the server started: clients handed to a socket, clients reaped because their socket's handler ended without detaching them, and clients the 60 s sweep found with their socket gone. `untracked` above 0 for longer than a moment, or `reaped_late` / `swept` rising, is a leaked client |
| GET | `/api/memory` | Who holds the memory (`core.memory_watch`) → `{system: {total_mb, available_mb, swap_total_mb, swap_used_mb, psi_some_avg10, psi_full_avg10, level, host_total_mb, host_available_mb, host_level, guest_level, psi_some_avg60, psi_full_avg60, swap_in_mb_s, oom_kills, host_headroom_mb, host_commit_pct, host_pages_in_median, kernel_pressure, available_source, pending, why}, sessions: [{title, mb, peak_mb, agent_mb, mcp_mb, other_mb, procs, at}] (biggest first; the row's `memory` field, see above), others: [{pid, name, cmd, mb, server?}] (the 8 biggest processes in NO session's tree — another app's Python, a TTS server, the shared-MCP bridge's servers, this server itself with `server: true`; `cmd` cut at 200 chars), at, tick_ms, tick_cpu_ms}`. The sampler's last reading; taken on demand (no history line) when that is older than 30 s (the loop is off, skipping under thrash, or the server just started). `tick_ms` / `tick_cpu_ms`: the last tick's wall and CPU cost. `kernel_pressure` / `available_source`: macOS only (null elsewhere), as on `/api/system/memory`. `host_*`: inside WSL, Windows' own memory (null elsewhere); `level` is then the worse of the VM's (`guest_level`) and Windows'. Not on a guest link's allow-list. Another of your devices reads it through its `fwd/` relay; a relayed request (`X-MindFlock-Remote`) gets `others` without `cmd` |
| GET | `/api/memory/history?minutes=60` | The history log → `{samples: [{at, system, sessions: {title: mb}, others}]}`, oldest first, from `<config dir>/logs/memory.jsonl` (one line every 30 s, rotated at 5 MB to `memory.jsonl.1`, both read). Each sample's `system` is shaped as in `GET /api/memory`, so it carries `host_total_mb`, `host_available_mb` and `host_level` (null off WSL) and the distress signals the level rests on; lines written before 2026-11-10 lack `psi_*_avg60` … `why`, and `memory_pressure.replay()` approximates them ([session-engine.md](session-engine.md#memory-guard)). `minutes` (default 60) is clamped to 1…10080; **400** when it is not a number. Not on a guest link's allow-list; a relayed request gets each sample's `others` without `cmd` |
| GET | `/api/memory/capacity` | How many more agent sessions fit now — the launch gate's budget ([session-engine.md](session-engine.md#memory-admission-by-measured-cost)): `room = floor((available − reserve − penalties − to_come) / session_mb)` → `{room: n \| null, session_mb, peak_mb, available_mb, reserve_mb, penalty_mb, to_come_mb, free_mb, short_mb, level, source: "measured"\|"default", samples, live, cap, warming, why, hint, shield}`. `room` is 0 while memory reads low/critical and never past the live cap; `null` when memory is not measured here and there is no cap. `short_mb`: what one more session is missing. Inside WSL `free_mb` (and so `room`) is also capped at Windows' headroom over its 2 GB floor minus `to_come`; when that cap is the one that binds, `why`'s sum reads *Windows has X available over its own reserve of Y* instead. `why`: the sum in words; `hint`: the one line the MCP hands an orchestrator (*room for 2 more sessions now (~950 MB per agent, plus what it runs); more will queue*). `session_mb` / `peak_mb` are one session's **agent** (CLI + its MCP servers, `agent_mb + mcp_mb`), not what runs in its terminal: that counts once, in `available_mb` and the level. `shield`: the memory shield's state (`{shed_idle, critical_since, last_shed_at, last_shed, last_decision, episode}`; it never holds back or stops voice); `episode`: the easing episode under way (memory or CPU) and the recent ones (`{open: {id, started, peak, causes, slept, moved, held, failed, easing_since, cause} \| null, sentence, recent: [{id, started, ended, peak, causes, slept, moved, held, failed, detail, lines, undo}]}`; `causes` lists what was short, memory first, `cause` is `memory` when memory was short at all, else `cpu`; `peak` is `busy` for a CPU-only episode), [placement.md](placement.md#one-notice-per-memory-episode)) |
| GET | `/api/launch-gate` | What the launch gate holds back ([session-engine.md](session-engine.md#launch-gate)) → `{holding, queued: [{id, title, kind: "spawn"\|"queued prompt"\|"wake"\|"revive", source, parent, since, reason, why, label, position, creates}], reason, why, live, cap, warming, projected_available, projected_level, room, session_mb, turns, cpu}`. `turns` is ladder step 4's state (`{paused, since, critical_since, level, cpu, cause, causes, label, reason, waiting, waits_since}`, [placement.md](placement.md#pause-new-turns)); `cpu` the ladder's CPU level (as `gate.cpu` on `GET /api/system/memory`). `why` (each item; the head's at the top) is `memory`\|`warming`\|`cpu`\|`cap`\|`spacing`\|`queue`\|`restart` — what holds it, as on the row's `waiting_for_memory`; `cpu`: the CPU has read busy for 30 s (ladder step 1, [placement.md](placement.md#cpu-the-same-ladder)), for at most 10 minutes per busy stretch, checked after memory, so memory wins; `label` is the row's words for it (`"Waits for memory"`, `"Waits for CPU"`, else `""`); `live` is null when tmux can't be read; `cap` 0 = no cap; `room` / `session_mb` as in `GET /api/memory/capacity` |
| POST | `/api/launch-gate/{title}/start` | **Start anyway**: launch a waiting session now, past the gate (the row's chip). A person's start like **Restart**: while memory is low or critical it is **409** `{memory_confirm: true, level, message, error, …}` (as `POST /api/instances/{title}/revive`), nothing launched and the session still waiting, until resent with body `{start_anyway: true}`. → `{title, started, error}` (`started: false` with the launch's `error` when it was tried and failed; the session has then left the queue). **404** when nothing by that name waits. Owner only (**403**) |
| POST | `/api/launch-gate/{title}/try-again` | A queued start that failed, made again from the request held with its row (in memory, for the row's ten minutes; `start_failed.held` on the row says so): it asks the launch gate again (it may wait in the queue) — exactly once: the request is taken, so a second press is **409** `{error, held: false}`. A refusal before anything started holds it again, with the new reason on the row. → the create's own answer. Owner only (**403**). A failed row also carries `start_failed.words`, the request's words (at most 4000 characters), to copy |
| POST | `/api/launch-gate/{title}/cancel` | Stop waiting: a queued create is never made, a queued relaunch or wake stays Offline / asleep. → `{title, cancelled: true}`. **404** when nothing by that name waits. Owner only (**403**) |
| POST | `/api/launch-gate/{title}/put-back` | The Undo of a Close on a session that waited for a slot (core/close_waiting): its start waits again where it stood, with its row, for two minutes after the Close. → `{title, position}`. **404** when there is nothing to put back. Owner only (**403**) |
| POST | `/api/server/sleep-idle` | **Put idle agents to sleep** now (the memory confirm's second choice; `core.sleep.sleep_idle_now`): every agent whose turn has ended and that nobody watches, longest-idle first, at most `limit` (body, default 8, ≤ 32). → `{slept: [title], freed_mb}`. Owner only (**403**) |
| GET | `/api/server/keep-awake` | Keep-awake (`core/keep_awake.py`, `general.keep_awake`) → `{mode: "off"\|"auto"\|"on", platform: "linux"\|"macos"\|"wsl"\|"windows", holding, since, last_working, settle_s, supported, note}`. `holding` = the sleep lock is held right now (`systemd-inhibit … cat` / `caffeinate -w`); `supported` false on WSL and Windows, where `note` says the Windows host decides sleep and the desktop app's keep-awake is the one that works; `note` also carries a refusal ("systemd-inhibit refused: Failed to inhibit: Access denied", retried every 10 min). Read-only |
| GET | `/api/system/slots` | Heavy-job slots (`mindflock slot`, `backend/slot.py`) → `{slots, source: "env"\|"setting"\|"default", pools: [{name, holders: [{slot, pid, cmd, cwd, since, max, session, key}], waiters: [{…, position}]}], running, waiting}` (`key`: the dedupe key, `""` when none). Read from the lock dir (`~/.mindflock/run/slots/`), so jobs started with no server show too; `session` is the MindFlock session the job runs in (by tmux pane, then working folder), `""` when none; `pid` is null for an instant after a slot is taken. See [cli.md](cli.md#mindflock-slot---pool-name---max-n---timeout-secs---no-wait-memory----cmd-args) |

### Engine updates

Three routes let the **server update itself** — `uv tool install --force` over
the very tool venv this process is running out of, then the same re-exec
`POST /api/server/restart` performs. The
desktop shell keeps its own updater (`electron/main.js`'s `engine:install`);
these are for every *other* client — a browser on the tailnet, `/m`, a second
machine — which could otherwise be told it was behind and do nothing about it.
Implementation and the reasoning live in `web/core/self_update.py`.

| Method | Path | Returns / accepts |
|---|---|---|
| GET | `/api/update/check` | `{current, commit, latest, tag, release_url, notes, checked, available, kind, blocked, repo, state, restart_pending, last, mode, mode_set, managed_by_shell, auto, dev}`. `state` is the last update's (`idle·started·done·failed·rolled_back`); `restart_pending` = installed but this process doesn't run it yet (the server restarts onto it as soon as it may — at once for a clicked install, at the first minute nobody types for an automatic one — and the screen says "Installed — restarting…" instead of offering the install again); `last` = `{ref, version, from_version, error, code, healthy}` of the last update (`error: "interrupted"` when its installer died). `?refresh=1` bypasses the 15-minute `RELEASE_TTL_S` cache (the **Check again** button) and counts as a detection like the half-hourly one (core.update_watch: in mode `auto` what it finds starts installing, in `ask` it is announced once) — the releases endpoint is polled by every open settings screen and GitHub's unauthenticated limit is 60/hour. **In mode `off` nothing is looked up without `refresh=1`**: the release fields come from the cache only (empty when there is none) and a checkout's remote is not asked — the desktop app polls this route for `mode` alone. An unreachable GitHub answers an empty `latest` with `checked: false`, and is **never** reported as up-to-date: "couldn't tell" and "you're current" are different answers. `kind` is how this engine is installed (`uv-tool` \| `pipx` \| `editable` \| `other` — install.sh's `$MINDFLOCK_HOME/install.json` names the method for a release install, the running package's path decides otherwise, and a checkout always reads `editable` whatever a stale install.json says), `method_source` where that came from (`install.json` \| `detected`), and `blocked` is the plain sentence for why it can't update here (empty = it can; a `pipx` install updates with `pipx install --force`). **Mode:** `mode` is the effective `updates.mode` (`auto` \| `ask` \| `off`; a never-chosen blank acts as `ask`), `mode_set` false while it was never chosen, `managed_by_shell` true when a desktop app on this machine drives this engine's updates itself (a `uv-tool`/`pipx` install whose app sent `X-MindFlock-Shell` within the last 90 minutes — never a development checkout), and `auto` = `{active, why, waiting}`: `active` this server installs by itself (mode `auto`, not shell-managed, and it can update), `why` one plain sentence for the screen ("Installs by itself and restarts when you pause.", or why it can't), `waiting` why a found update hasn't happened yet (`""` \| `typing` — waiting for a minute with no keystrokes, at most 30 min \| `setup` — Setup's install terminal is running \| `retry_later` — an automatic attempt at this version failed within 6 h). **Development checkout** (`kind: "editable"`): `dev` = `{branch, default_branch, dirty, behind, ahead, can_update, why_not}` (`null` for any other install) — "new" is the checkout's own default branch (`origin/HEAD`, else main/master) having commits upstream it doesn't (`git ls-remote` against the local remote-tracking ref, a `git fetch` only when they differ, at most every 15 min unless `refresh=1`); it can update on that branch with nothing uncommitted in tracked files and not diverged, else `why_not` says why in one sentence ("This is a development checkout on branch foo. Updates apply when it is on main with nothing uncommitted."). For a checkout `available` is exactly `dev.behind > 0 and dev.can_update` and `blocked` is `""` then (`dev.why_not` otherwise). `checkout` is the working tree; `editable_commands` stays for screens from before checkouts updated themselves (`cd …`, `git pull --ff-only`, `mindflock restart`) — current screens show nothing of it; both are empty for other installs |
| GET | `/api/version` | `{version, commit}`: which build this server is running, the engine's version and the full commit it was installed or checked out from (`""` when unknown). Nothing else (no path, remote or account). Settings › Updates shows the short commit after the version; the bottom bar's computer button says it in its hover. |
| POST | `/api/update/start` | Body `{}` (or `{"ref": "v0.3.2"}`). **Owner only** (`privileged()`: a credential, this machine, or a trusted Tailscale account — never a request another MindFlock relays): **403** otherwise, so a gate-off device's tailnet neighbours can't reinstall it. The newest tag is resolved **server-side** by default — the button says "update to the newest version", and a stale settings screen doesn't get to decide what that is — then resolved to a commit and handed to the install command for this engine's method (`uv tool install --force` or `pipx install --force`, the same line `mindflock update` runs). An explicit `ref` from anywhere but this machine must be a **published release tag at or above the running version** (400 for a branch, a commit, an unpublished tag or a downgrade); from this machine any ref still goes, for developers. **A development checkout** (`dev.can_update`) takes no release at all: it fast-forwards its default branch to the fetched upstream tip (`git fetch`, `git merge --ff-only`), refreshes the install without removing anything (`uv pip install --python <server interpreter> --reinstall-package mindflock -e "<checkout>[web]"`, or pip without uv — never `uv sync`, which removes every package the lock doesn't name), then the same restart and health check; when the new code doesn't come back the branch is moved back with `git reset --keep <old sha>` — only while the tree is still clean, never `--hard` — and the state says so (`rolled_back`, `error`). The script re-checks the branch, a clean tree and an unmoved HEAD before it merges, so edits made while an automatic update waited stop it. → `{ok: true, ref, commit}` (a checkout: `ref` its branch, `commit` the tip it moves to); emits `update.installing`. **400** is a refusal with a reason: a checkout that can't update (its `why_not`) or is up to date, an engine not installed by `uv tool` or pipx, no `uv`/`pipx` on PATH, an install already running, a ref that resolves to nothing. **502** = GitHub unreachable, so there is no newest release to install (never for a checkout) |
| POST | `/api/update/mode` | Body `{"mode": "auto"\|"ask"\|"off"}` → `{mode}`: how this machine takes new versions (`updates.mode`, machine-local — see [configuration.md](configuration.md)). `auto` installs a new version by itself as soon as it is detected (a release install in the background; a development checkout at the first quiet minute, since it moves files under the running server) and restarts onto it when nobody has typed into any terminal for 60 s, or after 30 min regardless, keeping the hold for Setup's install terminal; a failed automatic attempt at a version is reported once (`update.failed`) and not retried for 6 h. `ask` announces each version once (`update.available`, only when this device can act on it); `off` neither checks nor announces (a **Check again** still works). When a desktop app manages the engine (`managed_by_shell`) it drives the automatic path itself and the server stands aside. The next watcher tick acts on the new mode. **Owner only** like `/api/update/start` (**403**); **400** `{error}` for any other value; **409** when settings.json can't be read |
| GET | `/api/update/state` | The progress file plus `restarting` (and a `log` tail for the UI's detail fold). The server's own watcher (`web/core/update_watch.py`, every 5 s) re-execs onto a finished install with no client involved; this route does the same on the first poll that sees one first — once either way, never in a process that already runs the installed build, and (both alike) not while Setup's install terminal runs or, for an automatic install, while someone is typing. The progress file carries `auto` (nobody clicked) and `dev` (a checkout's update). Events, once each: `update.installing` `{version, tag, auto}` when an install starts, `update.done` `{version, from_version, auto, notes_url}` from the restarted process once it runs the new build (the "already said" marks live in `update_auto.json` beside `update.json`, so the installer's own rewrite and a second server don't repeat it), `update.failed` `{version, error, auto}` with a plain sentence per failed, interrupted or rolled-back attempt; an outcome older than a day is not news |

The operational contract behind them:

- The installer runs **detached** (its own session, `start_new_session`), so it
  survives the restart that ends the update rather than being killed halfway
  through replacing its own venv. Its PID is recorded: a `started` marker whose
  installer is gone reads as `failed` / `error: "interrupted"` at once.
- The restart needs **no browser**: a lifespan watcher re-execs once the state
  is `done` (held while Setup's install terminal runs — the hold lives in
  `finish_state`, so this route honors it too). It comes back **in the mode it
  runs in** (`keep_mode`): a server started with `mindflock serve tailscale`
  stays on the tailnet. `restart_pending` ends once that restart happened, even
  if a different engine was installed afterwards some other way (install.sh). The ingestion pipeline
  records its build in its lock file and is restarted at boot when it is a
  server-started pipeline on an older build.
- After a good install the installer watches the server's public hello on
  loopback (only when it answered just before): back on the new commit =
  `healthy`; still the old build for 90 s = not restarted yet, left alone;
  gone for 90 s from the moment it went down (the clock restarts at that edge,
  so a held restart still gets the whole window) and at least
  `HEALTH_DOWN_PROBES` consecutive misses = the new engine can't boot, so it
  reinstalls the previous commit (`prev_commit`, from `direct_url.json`),
  starts the server again with the command line and `CS_WEB_MODE` it ran with,
  and writes `rolled_back`.
- Progress lives in a **file**, `<config dir>/update.json`, not this process's
  memory — so a client polling *across* the restart still learns how the update
  ended. Full installer output goes to `<config dir>/update.log` (Settings →
  Health → System logs).
- `INSTALL_TIMEOUT_S` is **30 minutes**, after which a `started` marker whose
  process is gone is aged out rather than disabling the button for ever.
- `MINDFLOCK_UPDATE_REPO` (`owner/repo`, releases) and `MINDFLOCK_INSTALL_REPO`
  (clone URL, the install source) override where both halves come from, for a
  fork or a staging repo — the same names `install.sh` and the desktop shell
  already honor.
- A **dev checkout never gets the installer**: `uv tool install --force`
  would replace a contributor's editable install with a release build. It
  updates from git instead (`web/core/dev_update.py`): a fast-forward of its
  own default branch, a refresh of the editable install that removes nothing,
  the same restart and health check, and `git reset --keep` back to the old
  commit (clean tree only) when the new code doesn't come up. On another
  branch, with uncommitted changes or diverged it is simply quiet — no event,
  no toast — and Settings says why in one line.

## Launching the server

```bash
mindflock serve [local|tailscale] [--port N]   # default local (127.0.0.1)
./backend/web/run.sh [tailscale|local]   # same, from a source checkout; PORT=… to override
python -m backend.web.run [local|tailscale] [port]
```

The desktop app (see `electron/README.md`) auto-starts the server itself, so
manual launching is a headless/dev concern. `run.py` accepts mode/port CLI
tokens in either order and honors `CS_WEB_MODE`,
`PORT`/`UVICORN_PORT`. The default (local) mode binds `127.0.0.1` — nothing
off the machine can reach the server. Tailscale mode is an explicit opt-in
that binds `127.0.0.1` plus this node's Tailscale addresses, so the port is on
your tailnet but not your LAN (`web/core/tailnet_bind.py`; it falls back to
`0.0.0.0` with a warning while Tailscale is down — restarting onto the narrow
bind once it is up — or when those addresses can't be bound here, and
`MINDFLOCK_BIND_ALL=1` asks for `0.0.0.0` on purpose) — every non-local bind is protected by the auth token
printed at startup (unauthenticated clients get 401). Nothing is exposed to
the public internet unless you forward the port yourself. For HTTPS run
`tailscale serve --bg 8765` once and use `./run.sh local`.
