# Extensions & hooks

MindFlock has four extension seams, from zero-code to full in-process:

1. **Shell hooks** — drop an executable in `~/.mindflock/hooks/<event>/`; it runs
   on every matching session event. Any language, no MindFlock imports.
2. **The `/api/events` WebSocket** — an external tool (script, dashboard, bot)
   subscribes to the same event stream over a socket, with replay on reconnect.
3. **In-process addons** — a Python `Addon` (routes + lifecycle + manifest) plus
   an optional ES module the frontend loads generically. The **notify** addon
   (`backend/web/addons/notify.py` + `static/addons/notify.js`) is the
   worked example for sections 1–3.
4. **Extensions (Addon API v3)** — an addon that also contributes UI the way a
   VSCode extension does: one sidebar bar, commands in the palette, and
   dialog/pane surfaces it renders into host-owned containers, all declared in
   a manifest. Discovered from `~/.mindflock/extensions/`, toggled on
   Settings → Extensions. The built-in **Database Client** is the worked
   example for section 4; the built-in **Usage Optimizer** is the second
   (a dashboard with its own background sampler).

All four are fed by the same server-side event bus
(`backend/web/core/events.py`).

## The event envelope

Every event — on the bus, over the WebSocket, and on a shell hook's stdin — is
one JSON envelope:

```jsonc
{
  "seq": 42,                          // monotonically increasing per server process
  "event": "session.status_changed",  // see vocabulary below
  "session": "sc-19815",              // session title ("" for non-session events)
  "old": "loading",                   // previous value (null when n/a)
  "new": "running",                   // new value (null when n/a)
  "ts": 1719900000.0,                 // unix seconds
  "data": {}                          // event-specific extras
}
```

Core vocabulary (emitted by the server):

| Event | When | `old` → `new` |
|---|---|---|
| `session.created` | A session is created | — → initial status |
| `session.started` | Any start made a session, whatever started it: New, the top box, Incoming, Ideas, Scheduled, an agent, a route stop (one event per start) | `data: {from: new·incoming·idea·schedule·sent·agent·route, title, program, route, account?}` |
| `session.deleted` | Killed / closed / cleaned up | `data` may carry `{"closed": true}` or `{"cleaned": true}` |
| `session.teardown_failed` | A closed or deleted session could not be fully cleaned up after its retries (tmux still running, or the folder could not be removed) | `data`: `{id, title, step, error, folder, wipe}` |
| `session.paused` / `session.resumed` | Pause / resume lifecycle | — |
| `session.status_changed` | `running·ready·loading·paused` flips | statuses |
| `session.activity_changed` | `working·clarify·idle·offline` flips | activities |
| `session.stage_changed` | `provisioning·agent·precommit·interrupt·committed·pushed·pr` flips | stages |
| `session.budget_exceeded` | Estimated cost first crosses `general.session_budget_usd` | `data: {cost, budget}` |
| `session.prompt_sent` | The queue drain loop auto-sends a prompt | `data: {text, remaining, loop}` |
| `session.model_downshifted` | The model-downshift sweep switched a session down a model because its newest notice was a limit on ONE model (`web/core/model_downshift.py`, `general.model_downshift`); the app shows a toast | `new`: the model switched to; `data: {from, to, reset_at, detail}` — `detail` "Switched “api” from Fable to Opus: Fable is used up until Nov 30 at 11pm" |
| `session.queue_changed` | Any prompt-queue edit | `data: {pending, enabled, loop}` |
| `session.account_switched` | A session at its account's usage limit was switched to the pool's next account and continues (`web/core/limit_switch.py`, the pool's `on_limit`; [accounts.md](accounts.md) "Switching at a limit"). Once per switch; a restart never repeats it. The app shows a terminal flash line and one bell entry per `batch`; no toast | `old`/`new`: the account ids (`default` = the CLI's own login); `data: {from, from_label, to, to_label, line, how, reason, batch, reset_at}` — `line` "⟳ Continued on Work (Personal hit its limit)", `how` `resume` (same conversation) or `summary` (a fresh one from a summary, `reason` says why) |
| `session.usage_restored` | A provider window reopened for a session that had run out | `data: {resumed}` |
| `session.turn_ended` | A session's work really is over — corroborated work, idle ever since, nothing queued | `data: {idle_for}` |
| `session.turn_finishing` | The turn's end is the agent's own word (its Stop hook or reply file) and nothing is pending: said at once, before `turn_ended`'s dwell, for the review card; `withdrawn: true` if the agent works again first. Once per cycle of work; not a "finished" to tell anyone | `data: {withdrawn}` |
| `session.question` | The session's reply ended with a question in plain words — once per distinct reply, after the idle settle; a drawn dialog stays `session.activity_changed` → `clarify` | `data: {title, text, ts, kind: "question", say?}` |
| `session.message` | Another session (or the CLI / an external client, `from: ""`) left a message for this one | `data: {id, from, kind, text, delivery: delivered·pending·held, status?}` (`status` only on a `kind: "result"` report: `done`·`blocked`·`failed`) |
| `session.presence_changed` | Someone opened or closed a terminal on the session, started typing, took or released its keyboard, or it changed owner ([people.md](people.md#owner-driver-viewers)) | `data: {owner, driver, driver_name, viewers}` — the `/api/instances` row fields |
| `session.quiet_changed` | A quiet session (an agent check of a to-do or a follow-up, kept out of the Terminals view and the rail) was opened as an ordinary one (`POST /api/instances/{title}/unquiet`) | `data: {quiet: false}` — re-read `/api/instances` |
| `session.sleep_changed` | The session's agent was put to sleep (idle, memory, by hand) or woke | `old`/`new`: `awake`·`asleep`; `data: {sleeping, reason}` — re-read `/api/instances` |
| `session.driver_changed` | The session's keyboard changed hands | `old`/`new`: person ids (`""` = nobody); `data: {reason: take·attach·input·release·left·idle, name, previous_name}` |
| `session.long_command` | A command an agent started has run past `general.long_command_minutes` (default 10) and still uses CPU or disk, announced only while the CPU reads busy or overloaded ([web-api.md](web-api.md) `GET /api/long-commands`). Once per process, also across restarts; never inside the post-launch quiet window. The notify rule `long_command` is on by default | `data: {title, pid, command, elapsed_s, cpu_pct, io_mb_s, blocked, how, detail}` (`detail`: "grep -rIoh … ~ has run 21 min at 98% CPU") |
| `session.job_past_expected` | A background job the agent left running first passed its expected duration (a person's, the agent's `expect_background_job`, or the command's own `MINDFLOCK_EXPECT=` prefix) — at 1×, before it can turn stuck at 1.5×. Once per job, also across restarts. "Stuck" itself is not an event: the row chip is that signal | `data: {title, job_id, command_head, expect_s, elapsed_s, state, detail}` (`detail`: "Job on <title> is past its expected ~6h — still quiet") |
| `session.push_failed` | The Push button's push failed for want of a credential or a git identity (read from the push's own output; once per push) | `data: {reason: https_auth·ssh_auth·identity·forbidden·not_found, message, fix, detail}` |
| `session.pr_state_changed` | The branch's PR genuinely moved — also for a worker the auto-close sweep closed as pushed / PR'd (its PR is watched every 5 min for up to 14 days; `data.closed: true`, `data.parent` its parent) | `"" · OPEN · MERGED · CLOSED`, `data: {url, closed?, parent?}` |
| `session.pr_review_changed` | A reviewer decided on the branch's open PR | `"" · approved · changes_requested` |
| `session.red_zone_blocked` | The red-zone guard denied the agent an edit — or a push/PR while zoned files are committed (`push: true`) — once per session and zone (or push) per work cycle | `data: {count, zone_ids, patterns, paths, tool, push, detail}` |
| `session.red_zone_breached` | A file inside a red zone actually changed (verified against git / the content baseline) — once per worktree and path, seeded silently on first sight | `data: {paths, patterns, total, blocks_push, detail}` |
| `session.red_zone_tampered` | The guard file, the hook config or the zone store was interfered with (`session` may be `""` for a store change) | `data: {what: guard·hooks·store, detail}` |
| `run.changed` | A team run changed: a task moved, paused, lines added — for refetching. `state: "dissolved"` means an auto-split's lead declined to split and the run is gone (a lookup 404s); that event also carries who and why | `data: {run, state, counts}`; dissolved: `{run, state, counts: {}, lead, by, why}` (`why` ≤ 500 chars) |
| `run.needs_you` | A team run escalation, once per (run, task, reason, incarnation): stuck after two nudges, ship halted twice, blocked, restart, budget. Never for a dialog (the `needs_input` rule covers it: `clarify` and `session.question`); `session` is the member, `""` for the budget | `new` = reason; `data: {run, task, title, reason, text, detail}` |
| `run.task_shipped` | A team run member reached its Goes as far as target | `data: {run, task, title, pr_url, detail}` |
| `run.finished` | A team run's last task finished — once, across restarts | `data: {run, name, shipped, failed, cost_usd, duration_s, detail}` |
| `projects.changed` | A project's page really changed (a recompute after an event, or an edit), never on a timer; `session` is `""` | `data: {type: "projects", changed: [project id]}` |
| `flight.changed` | A route (docs/flights.md; a *flight* on the wire) moved: its state, its cursor or its current stop's state changed — for refetching; `session` is the route's session | `data: {id, plan_name, session, state, cursor, step: {id, kind, title, state}, reason, detail}` |
| `flight.needs_you` | A route needs you: a Wait for me (`you`) stop, a Verify stop with steps open for you, or a failure handed to you — once per stop and round, across restarts. Also a bell row (outbox kind `flight_you`) | as `flight.changed` plus `text`, `items` |
| `flight.finished` | A route finished (`done`), halted or was stopped (`cancelled`) — once per finish | as `flight.changed` |
| `flight.notified` | A route's Notify stop sent its text (the bell lists it as "<title>: <text>") | as `flight.changed` plus `text`, `title`, `phone` (whether the phone got it), `why` (why not) |
| `todo.answered` | An agent answered the person's question about a to-do it added (the To-do window's chat; the `todo_answered` push). `session` is the answering session | `data: {id, text, session, detail}` |
| `todo.checked` | An agent the person handed a to-do to ("Have an agent check") reported: it checked it off (`done`) or the person still has to act (`needs_you`), or a check that never reported was stopped (`stopped`) — the `todo_checked` push. `session` is the checking session | `data: {id, text, session, state, detail}` |
| `todo.approval_wanted` | A to-do's wait happened (a merge, a deploy, a time) and its one action needs the person's approval first: it is now needs-you with "Ready: … Approve to have an agent …" — the `todo_approval_wanted` push | `data: {id, text, what, seen, detail}` |
| `followup.checking` | A follow-up's check started (docs/followups.md): the origin session was messaged, a check session started, or a command began | `data: {id, title, via, session}` |
| `followup.needs_you` | A follow-up turned needs-you: a verdict came back, a check stalled, a "remind me" check came due, or it ran out of checks (the `followup_needs_you` push) | `data: {id, title, verdict, detail}` |
| `followup.closed_worked` | A follow-up's own check said it worked and closed it (`auto_close`, the default for agent and command checks). No push: so the person still learns it closed | `data: {id, title, summary, detail}` |
| `device.join_requested` | Another computer asks to join "Your computers" and waits for approval on this one (`session` is `""`) | `data: {device, host, code, id, detail}` — the same 6-digit `code` shows on the asking computer. Every OTHER member holding a copy (so it can be approved there too) fires it with `via` (the asked device's key) and `via_host` added |
| `device.joined` | A computer became one of your devices — by code, approval or one-click add (fires on both sides: on the joiner `device` is itself and `via` the device it joined through), or a device removed here was let back in on this one (`POST /api/fleet/members/{key}/allow`) | `data: {device, host, detail[, via]}` |
| `device.removed` | A device left or was removed (`device` is this one's own key when it was this device). `by` is the device that made the removal (the leaver itself for a leave — `by == device` — which isn't a removal; `""` when unknown) — a removal by a device you didn't use is how a forged one shows. A removal's `detail` ends with the advice to also remove a lost or stolen device from the tailnet | `data: {device, host, by, detail}` |
| `settings.synced` | Shared settings changed here — adopted from another of your devices (`from` is its key), or written locally through `POST /api/prefs` (`from` is `""`). For refetching; don't treat every one as an incoming sync | `data: {paths, from}` |
| `settings.sync_paused` | Settings sync paused itself here: a background scan would have cleared most of this device's settings at once (a reset or replaced settings.json), so nothing is shared until the person chooses whose settings to keep (Settings → Your computers, `POST /api/settings/sync/resume`). Once per pause; `session` is `""` | `data: {cleared, held, detail}` — `cleared` settings out of `held` set here |
| `peer.link_added` | Someone paired with this computer (they joined your invite: `role: "listener"`; you joined theirs: `"dialer"`), or re-paired an existing link (`repaired: true` — same link id, its shared folder kept). `sas` is the safety number both people compare. `session` is `""` | `data: {link_id, peer_name, sas, role, repaired}` |
| `peer.link_removed` | A peer link is gone — the other person unlinked (`by: "peer"`) or it was unlinked here (`"you"`). This side's shared session was **closed, not deleted**: its folder stays at `kept_folder` (`null` when nothing was shared, or the person ticked *delete*) | `data: {link_id, peer_name, by, kept_folder}` |
| `peer.state` | A peer link's connection came up or dropped (UI refetch only) — or, with `sas_changed: true`, the same person paired again and the link has a **new safety number** (`sas`), no longer confirmed on either side: compare it again | `data: {link_id, peer_name, connected, sas_changed?, sas?}` |
| `peer.progress` | A slow invite or join moved on a stage (`op: "invite"` → `relay`, `fallback`, `ready`; `"join"` → `waiting_relay`, `connecting`, `verifying`, `done`); `op_id` is the id the request carried, `text` the line to show | `data: {op_id, op, stage, text}` |
| `peer.session_shared` | A session was shared over a peer link — by this side (`by: "you"`, `theirs: false`) or the peer (`by: "peer"`, `theirs: true`, seen when their list is re-read). `mode` is `gated` (the link's sandboxed shared folder) or `full` (the session as it is) | `data: {link_id, peer_name, title, mode, by, theirs}` |
| `peer.session_unshared` | A shared session was withdrawn (same fields; `mode` is `""`) | `data: {link_id, peer_name, title, mode, by, theirs}` |
| `peer.message` | A message from a peer arrived — every one, whether a shared session took it (`delivered_to`: its title) or it waits in the link's messages (`stored: true`, Settings → People) | `data: {link_id, peer_name, text_head, text, stored, delivered_to}` — `text_head` (= `text`, kept for older listeners) is the first 200 characters on one line |
| `peer.relay_changed` | This computer's relay came back with a new public address while people who joined through the old one exist: they need a fresh invite (pasting it reconnects the same link) | `data: {host, peers}` — never the ingress token |
| `peer.mirror_updated` | The standing mirror fetched the peer's newest checkpoint into your repo as a `peer/…` branch | `data: {link_id, peer_name, repo_path, branch, sha, head}` |
| `peer.mirror_failed` | A mirror update failed; once per distinct error | `data: {link_id, peer_name, repo_path, branch, error}` |
| `peer.joint_proposed` | The person on the other end of a link proposes a joint task (accept it in People) | `data: {link_id, peer_name, joint_id, brief}` (brief cut to 200 chars) |
| `peer.joint_state` | A joint task moved: accepted, done, cancelled, or a half's share started or failed | `data: {link_id, peer_name, joint_id, state, by: "you"\|"peer", reason?, mine_shared?, error?}` |
| `peer.joint_check` | The joint checklist changed: steps written, a result recorded on either side, an ask of the shared agent started or ran out | `data: {link_id, peer_name, joint_id, verdict: "verified"\|"failed"\|"needs_you"\|"in_progress"\|"empty", by: "you"\|"agent"\|"peer", kind, rev, notify, text?}` — `notify` (+ the bell's `text`) only when the verdict just became failed or verified |
| `peer.joint_contract` | The joint contract changed or an agent proposed a change | `data: {link_id, peer_name, joint_id, kind: "revision"\|"proposal", rev, by: "you"\|"peer"\|"agent", open, proposal_id?, state?}` |
| `update.available` | A newer version is out, this machine's update mode is `ask`, and someone can act on it: this device (a release install, or a development checkout on its default branch with nothing uncommitted) or another live member of "Your computers" runs an older one. Once per version and set of devices behind it (remembered in `<config dir>/update_announced.json`; a restart or a failed lookup doesn't announce it again). Never in mode `auto` or `off`; `session` is `""` | `data: {latest, tag, current, here, blocked, auto: false, behind: [{key, host, version}], count, detail}` — `here`: this device is behind |
| `update.installing` | An install of a new version started on this machine (a click, the CLI, or the automatic path) | `data: {version, tag, auto}` — `auto`: nobody clicked |
| `update.done` | The server is back up on the new version. Once per update, shortly after the restart | `data: {version, from_version, auto, notes_url}` |
| `update.failed` | An install did not land (the old version keeps running). Once per failed attempt | `data: {version, error, auto}` — `error` is a plain sentence |
| `system.memory_changed` | The machine's memory headroom changed level (`backend.memory_pressure`, read every 10s from `/proc/meminfo` + `/proc/pressure/memory`). While `low` or `critical`, agent-spawned sessions are refused (409 with `memory`), team runs start no new lines and the revive sweep waits; `session` is `""` | `old`/`new`: `ok` \| `low` \| `critical`; `data: {message, memory}` — `memory` is the `GET /api/system/memory` reading |
| `system.cpu_changed` | The ladder's CPU level (`web/core/cpu_level.py`, [placement.md](placement.md#cpu-the-same-ladder)) turned busy or stopped being busy: PSI `some avg60` at or over 40 % (clears under 25 %), else the load above the core count for 60 s (clears at 0.8 per core). While busy, automatic starts wait after 30 s ("Waits for CPU"), step 3 may propose moving the movable session using the most CPU after 3 min, and new turns pause after 5 min; idle sessions are never put to sleep for CPU. `unknown` (native Windows, nothing to read) counts as ok; `session` is `""` | `old`/`new`: `ok` \| `busy` \| `unknown`; `data: {level, why, cpu}` — `cpu` is the reading (`gate.cpu` on `GET /api/system/memory`) |
| `system.sessions_held` | Sessions stayed **held offline** after the server restarted (`web/core/held.py`): their agents died in what looks like a crash (an OOM/crash exit marker, or memory history that ends in distress) and `general.revive_on_start` is off (the default), so none comes back until a person presses Start. Sessions put to sleep after a plain shutdown are not counted. Once per boot, after the boot quiet window, only when there are any; the notify rule `sessions_held` (default on) carries it; `session` is `""` | `new`: the count; `data: {count, titles, detail}` — `detail` is "N sessions stayed offline after the restart — press Start on the ones you need." |
| `system.sessions_slept` | The sleep sweep put idle agents to sleep because memory read low (`web/core/sleep.py`, `general.memory_sleep_minutes`). ONE per pass, never per agent; the notify rule `sessions_slept` (default on) carries it; `session` is `""` | `new`: the count; `data: {count, titles, reason: "memory", memory, detail}` — `detail` is "Memory is low: … , so 2 idle agents were put to sleep: a, b. They wake when you open or message them." |
| `system.memory_eased` | An easing episode ended: this computer ran short of memory or CPU and eased again (`web/core/memory_episode.py`). ONE per episode, after the fact, in place of a notice per step: what was put to sleep, moved, kept waiting and couldn't move. For the bell: one entry, no toast; `session` is `""` | `new`: the episode id; `data: {id, started, ended, peak, cause, causes, slept, moved: [{title, device, label, id, line}], held, paused, failed: [{title, device, label, why}], detail, bell, lines, undo: [{title, id}]}` — `cause` is `memory` or `cpu` (memory when both were short; `causes` lists both), `peak` is `low` \| `critical` \| `busy`; `detail` is "Memory was tight: moved search-index to mac-mini and put 2 idle sessions to sleep", "CPU was busy: kept 1 new start waiting" or "Memory was tight and CPU was busy: …"; `bell` is false when nothing was done |
| `system.turns_paused` | Ladder step 4 (`web/core/turn_pause.py`, [placement.md](placement.md#pause-new-turns)): memory stayed critical, or the CPU stayed busy for 5 min, so a session's next automatic turn (its queue, a message, the usage-reset nudge, a route's next step, autopilot) waits. Once per session per pause; counted in the next `system.memory_eased`, no notice of its own | `session`: the session; `data: {reason: "memory"\|"cpu", titles: [title], what: "queue"\|"mail"\|"resume"\|"route"\|"autopilot"}` |
| `system.turns_resumed` | The pause ended (memory no longer reads critical and the CPU no longer busy): what waited goes on by itself, in order; `session` is `""` | `data: {reason: "memory"\|"cpu", titles: [title], since}` |
| `system.helper_restarted` | MindFlock restarted one of its own helpers — a shared MCP server holding far more memory than its kind needs with nothing running (`web/core/self_watch.py`, `general.self_watch`). Said once, after the fact; the notify rule `helper_restarted` (default on) carries it; `session` is `""` | `new`: the component id (`shared:<name>`); `data: {at, id, action: "restarted", auto: true, mb, detail}` — `detail` is "Restarted the aws shared server: it was holding 16.6 GB with nothing running." |
| `system.subsessions_closed` | The auto-close sweep closed finished workers of one parent (`web/core/auto_close.py`, `general.auto_close_children`): they reported done/failed, sat idle and their work was merged (or pushed / in an open PR their parent now carries). ONE per parent per pass; the app's toast offers Undo; `session` is the parent (`""` when it is gone) | `new`: the count; `data: {parent, count, titles, entries: [{title, id}], failed, detail}` — `id` the Recently closed entry (`POST /api/auto-close/undo {ids}` reopens them), `failed` the titles whose last report was FAILED, `detail` "Closed 2 finished workers of lead: a, b.", or with a failed one "Closed 3 workers of lead: 2 finished (a, b), 1 failed (c)." (a failed worker is never counted finished) |
| `system.cleanup_available` | The worktree garbage collector found leftover worktrees that can go to Left over without losing anything, enough of them (≥ 2 GB or ≥ 10), with `cleanup.mode` "ask" (`web/core/worktree_gc_driver.py`). ONCE; again only after a collection and a new pile; the notify rule `cleanup_available` (default on) carries it; `session` is `""` | `new`: the count; `data: {count, bytes, detail}` — `detail` is "12 leftovers (31.2 GB) can go safely to Left over: worktrees merged or pushed and agents' temp folders, nothing uncommitted, unused for a while. Nothing is deleted: the space comes back when you move them to the Trash and empty it. Settings → Disk cleanup." |
| `hub.changed` | Shared files changed (the event keeps its first name): an item was added, renamed, noted, pinned, removed, restored or expired (`web/core/hub.py`). For a UI to refetch `GET /api/hub`; no notify rule; never sent to a guest link; `session` is `""` | `data: {count}` — the items in Shared files now |
| `feedback.draft` | An agent drafted a report about MindFlock itself for the person to send (`routes/feedback.py`, the MCP's `report_issue`). The app offers the draft; no notify rule; never sent to a guest link; `session` is the drafting session or `""` | `data: {id, title, kind}` |
| `placement.decision` | Placement across your devices made one decision (`web/core/placement_log.py`, docs/placement.md): a session placed by Auto, a move proposed, made, undone or rolled back, an offload declined. For the Devices view's decision log; no notify rule; `session` is the session or `""` | `data`: the log row `{at, kind, session, device, reason, ...}` |
| `placement.moved` | A running session was handed to another of your devices (`web/core/placement_handoff.py`). The app's toast offers "Move it back"; `session` is the old title | `data: {title, device, remote_title, auto, reason}` |
| `placement.move_failed` | A move a person asked for (Move to ›, `web/core/move_wait.py`) failed; the session is still here. The app's toast says why, with Try again; `session` is the session | `data: {title, device, label, error}` |
| `placement.move_proposed` | This machine stayed overloaded and placement proposes moving a background session (`placement.auto_move` "ask"); one click confirms | `data: {id, title, device, reason}` |

Addon-originated events (see `AppContext.emit`) live under the `addon.`
namespace, e.g. `addon.notify.ping`. Notable transitions:

- **agent needs you**: `session.activity_changed` with `new == "clarify"`
- **agent has finished**: `session.turn_ended` — NOT `session.activity_changed`
  with `new == "idle"`. The activity flip is a chip colour: the CLI's Stop hook
  fires at the end of *every* assistant turn, so a ten-turn conversation flips
  it ten times, and a window that has merely been re-opened flips it once
  without having run anything at all. `session.turn_ended` is the fact worth
  acting on — it asserts that the agent's work was corroborated (its CLI's own
  hook report, or the live-turn status line on its pane — never a CPU spike on a
  parked session) in its current tmux
  incarnation, has been idle continuously for the evidence-tiered dwell
  (`server._TURN_END_DWELLS`: 12s hook-armed, 25s status-line-armed, 45s for
  the CPU backstop — see [web-api.md](web-api.md)),
  and has no queued prompt waiting to wake it. Emitted once per cycle of
  observed work, so a session that then sits idle all night says it once
- **PR merged/closed**: `session.stage_changed` with `old == "pr"` (an open PR
  is stage `pr`; merging or closing it moves the stage off `pr`)
- **out of usage**: `session.activity_changed` with `new == "limit"` — the pane
  is showing the CLI's usage-limit screen. There is no separate "ran out" event;
  the counterpart `session.usage_restored` is emitted once per reopening (not
  once per session) by the watcher that resumes such sessions, so it can only
  fire after a real outage — never on a window that merely rolled over
- **an agent messaged another session**: `session.message`, which fires on the
  **recipient** (`session` is the title the message was left for). There is
  one event per message, at the moment it is stored, not when it is typed in.
  `data.delivery` says where it stands then: `delivered` (typed already, a
  `now` delivery), `pending` (it will be typed in once the agent is stably
  idle) or `held` (kept in the inbox: `inbox` delivery, or a reply-chain or
  rate limit). `data.kind == "result"` is a worker's `report_result` to its
  parent, the useful one for "a worker finished"; its `data.status` says how
  (`done`, `blocked` or `failed`).
  `data.from == ""` means the CLI or an external client. `data.text` is only
  the first 200 characters, flattened to one line, so read the full message
  with `GET /api/instances/{title}/messages`. See [mcp.md](mcp.md#messages)

The last ~100 envelopes are kept in a ring buffer for replay; `seq` survives the
buffer rolling over (it keeps counting), but not a server restart.

## 1. Shell hooks (`~/.mindflock/hooks/`)

Layout — one directory per event name, plus `all/` which runs for every event:

```
~/.mindflock/hooks/
├── session.activity_changed/
│   └── 10-notify.sh          # executable; runs in name order
├── session.stage_changed/
│   └── 20-slack.sh
└── all/
    └── 99-log-everything.sh
```

Each executable file (`chmod +x`) runs on every matching event with:

- **env vars**: `MINDFLOCK_EVENT`, `MINDFLOCK_SESSION`, `MINDFLOCK_OLD`,
  `MINDFLOCK_NEW` (`old`/`new` of `null` become empty strings)
- **stdin**: the full JSON envelope
- a **10-second budget** — a hook still running after 10s is killed
- fire-and-forget: hook failures are logged, never surfaced, never block the server

Override the root with `MINDFLOCK_HOOKS_DIR` (used by the tests).

### Example: desktop notification when an agent needs input

`~/.mindflock/hooks/session.activity_changed/10-notify.sh`:

```sh
#!/bin/sh
# Notify when a session flips to "clarify" (the agent needs you).
[ "$MINDFLOCK_NEW" = "clarify" ] || exit 0
notify-send "MindFlock: $MINDFLOCK_SESSION" "The agent needs you"
```

### Example: Slack ping when a PR opens

`~/.mindflock/hooks/session.stage_changed/20-slack.sh`:

```sh
#!/bin/sh
# Ping Slack when a session reaches the PR stage (a PR just opened for it).
[ "$MINDFLOCK_NEW" = "pr" ] || exit 0
cat > /dev/null   # drain the JSON envelope from stdin
curl -s -X POST -H 'Content-Type: application/json' \
  -d "{\"text\": \"PR open for *$MINDFLOCK_SESSION* ($MINDFLOCK_OLD -> $MINDFLOCK_NEW)\"}" \
  "https://hooks.slack.com/services/T000/B000/XXXX" > /dev/null # pragma: allowlist secret
```

(For merged-or-closed instead, test `[ "$MINDFLOCK_OLD" = "pr" ]`.)

Remember: `chmod +x` both files.

## 1b. Guard hooks (can refuse, or rewrite a prompt)

Shell hooks above run *after* something happened and cannot change it. A
**guard hook** runs *before*: your own script, run before a session is
created, before an agent is launched and before a prompt is sent, that
answers **allow**, **deny** (with a reason the asker sees) or, for a prompt,
**the prompt to send instead**. For teams: refuse sessions on a repository
that is off limits, keep a token out of prompts, block an agent CLI that is
not approved. (`backend/web/core/user_guards.py`.)

**Where they are configured.** Only in MindFlock's own config on this
computer: Settings → Agent teams → Shared tools → More options → Checks before
a start or a prompt, stored in
`~/.mindflock/user_guards.json` (mode 0600; see
[configuration.md](configuration.md#user_guardsjson)). They are never read from
a repository (that would be repository text running code on your machine),
no MCP tool reads or writes them, and the routes that change them are
owner-only (`auth.may_configure`, as red zones and Settings are). Each hook
is `{event, command, timeout, fail, name, enabled}`.

| `event` | Runs | May rewrite |
|---|---|---|
| `session.create` | before any new session is made: `POST /api/instances` (the New dialog, the CLI, MCP `spawn_session`, flights, team runs, schedules, follow-ups, a queued create), after the name checks and before any folder, worktree or tmux session exists; Incoming work's starts: a ticket (`core/ticket_start.py`), a GitHub issue (`core/issue_start.py`), a PR review (`core/pr_review.py`) and an epic's lead (`core/epic_start.py`); the ticket pipeline's ticket and PR-review sessions (`ticket_ingestion/session_runner.py`, its own process, the same hooks file); a session's **Copy**, Incoming work's **Reopen** of a left-over folder, a route opening a left-over folder in place (`flight_driver._open_in_place`), Cursor auto-adopt | no |
| `agent.launch` | right after `session.create` at each of those, with the agent and its launch flags; and on **every relaunch** of an existing session's agent (`agent_sessions._ensure_agent_session`: revive, Start, waking a sleeper, opening a dead session's terminal, a queued prompt rebooting its agent, a profile switch, a Recently closed reopen) and **Resume** of a paused session. Attaching to an agent that is still running runs nothing | no |
| `prompt.send` | on a **submitted** prompt through `POST /api/instances/{title}/send` (the send box, every client), the queue's **Send now**, and every prompt the **queue drain** types | yes |

Every way MindFlock makes a session, launches an agent or types a prompt it
was given is covered. Not hooked: a person typing in the terminal,
unsubmitted typing and live dictation (`submit: false`), and the text
MindFlock writes itself:

- a usage-limit or restart "carry on" (`send_outcome.CONTINUATIONS`), a
  PR-watch result, a route's stop notes, agent mail: everything that opens
  with MindFlock's `[MindFlock …]` envelope;
- a team run's nudge and commit-hook fix, a Verify stop's nudge (fixed
  MindFlock texts, `user_guards.mindflock_note`);
- a dialog answer, and MindFlock's other own prompts (the code-map and
  red-zone notices, a walkthrough's prompt, a held worker's release) when
  they are typed straight in. One of those that has to WAIT in the queue (the
  agent was busy) is checked at the drain like any queued item: the queue
  keeps no record of who wrote an item, and only the texts above are known
  by their words.

Why: these are MindFlock's own instructions, not something a person or an
agent asked to send, and a deny there would switch off the queue on
MindFlock's own "carry on". A queued prompt that a person or an agent writes
to start with `[MindFlock ` is passed the same way — the queue keeps no
record of who wrote an item. A route's prompt steps (the plan's own text) and
its PR-review rounds are checked.

**The protocol.** The `command` runs through the shell (`sh -c`), in your
home folder, in its own process group, with `MINDFLOCK_GUARD_EVENT` and
`MINDFLOCK_GUARD_HOOK` set. **stdin** is one JSON document:

```json
{"event": "prompt.send", "title": "fix-login", "repo": "/home/me/app",
 "agent": "claude", "source": "send", "prompt": "deploy with key=abc123"}
```

`source` says who asked: for a create `person`, `agent` (agent-spawned),
`flight`, `spawn`, …, `copy`, `reopen`, `cursor` (auto-adopt), `ticket` (an
Incoming work (formerly Intake) start or the pipeline), `issue`, `epic`, `pr_review` (Incoming work or the
pipeline), `route_reopen` (a route's in-place open); for a launch
also `relaunch` and `resume`; for a prompt `send`, `send_now` or `queue`;
`test` for the Test button. `prompt` is present for `prompt.send`, and for
`session.create` when the create carries a first task. `agent.launch` adds
`launch_args` when the create set any.

| The script | Means |
|---|---|
| exits 0, prints nothing or `{"decision": "allow"}` | allow |
| exits 0 and prints `{"prompt": "…"}` (`prompt.send` only) | allow, send this text instead |
| exits 2, or prints `{"decision": "deny", "reason": "…"}` (any exit code) | deny; the reason is the JSON `reason`, else the last line on stderr |
| anything else: another exit code, stdout that is not a JSON object, an unknown decision, not finishing within `timeout` (default 5 s, 0.5–60), a command that cannot start | a **failure** |

Hooks for one event run in list order; the first deny wins and later hooks
do not run; each `prompt.send` hook sees the prompt as the previous one left
it.

**Failures** follow the hook's `fail` setting. `open` (the default) lets the
action through and says so: the answer carries a `guard.warnings` entry (the
web UI toasts it), the hook's row in Settings shows "failed — let through",
and the server log has a line. So a broken script cannot silently stop your
unattended ticket pipeline. `closed` refuses the action instead, with the
failure as the reason. A timed-out script's whole process group is killed.

**What the asker sees.**

- A denied create or launch: **403** `{"error": "Session refused by your
  guard hook “<name>”: <reason>", "reason": "guard_denied", "guard":
  {"allowed": false, "event", "hook", "reason"}}`. Nothing was made. The New
  dialog shows the error; `mindflock` and MCP `spawn_session` return it.
- A denied prompt: **403** with the same shape (`"Prompt refused by …"`);
  nothing is typed.
- A rewritten prompt: sent as rewritten, and the answer's `guard` says so:
  `{"rewritten": true, "original": "<what was asked>", "sent_text": "<what
  was typed>"}`. The web UI toasts both texts.

**With no hooks configured** nothing runs: each call site checks one cached
list (an `os.stat` of a file that does not exist) and goes on exactly as
before.

**Settings → Agent teams → Shared tools → More options → Checks before a start
or a prompt** lists the hooks with each
one's last run (result, reason, duration, when), a **Test** button that runs
the hook once on a sample event (nothing is created, launched or sent; the
result shows the exit code, the rewritten prompt and stderr), and the recent
denials and failures. Routes: [web-api.md](web-api.md#guard-hooks).

**Where a deny lands.**

- A queued prompt (the drain): not typed; the session's queue is switched
  **off** so the item stays at its head and is not retried in a loop, and the
  denial is in Settings → Agent teams → Checks before a start or a prompt → recent. Turn the queue back on to try
  again. A rewrite is typed; the queued item keeps its original text.
- Send now: **403** with the reason; the item stays queued.
- A relaunch: the relaunch fails with "Agent launch refused by your guard
  hook …", which Start, revive, wake and the terminal show. A denied
  relaunch is remembered for 30 s per session (same agent, same hooks), so
  an automatic retry (the queue drain rebooting a dead agent every pass)
  does not rerun your script every few seconds; saving or editing the hooks
  forgets it.
- An Incoming work start (ticket, issue, PR review, epic lead): the start fails
  like any other (the `session.create_failed` event, `GET
  /api/create_failures`, its flight cancelled with the reason, a ticket's
  ledger entry; an epic's claim is released). A PR review whose head could
  not be fetched into the base clone gets a clone of its own first; a deny
  leaves that clone (no session, no agent).
- A route opening a left-over folder in place: the route's carry-on is
  refused with the hook's reason.
- The ticket pipeline: the launch fails with the reason (its flight is
  cancelled, the pipeline log says why) and counts as a failed attempt; after
  the pipeline's attempt cap the ticket is recorded as failed. Its denials are
  in Settings → Agent teams → Checks before a start or a prompt → recent too. A pipeline PR review's clone is
  made before its session, so a denied one leaves the clone (no session, no
  agent).

The last result of each hook and the recent denials and failures are kept
beside the hooks in `user_guards_runs.json` (mode 0600): they survive a
restart, and the ticket pipeline (its own process) writes its runs there, so
Settings shows them.

### Example: keep secrets out of prompts

```sh
#!/bin/sh
# prompt.send: refuse a prompt that carries something shaped like a key.
if python3 -c 'import json,re,sys; sys.exit(0 if re.search(r"(sk|ghp)_[A-Za-z0-9]{20,}", json.load(sys.stdin).get("prompt","")) else 1)'; then
  echo "the prompt contains what looks like an API key" >&2
  exit 2
fi
exit 0
```

## 2. `/api/events` WebSocket (external tools)

`WS /api/events` streams every envelope as a JSON text frame. On connect the
ring-buffer backlog is replayed first; pass `?since=<seq>` with the last `seq`
you processed to skip what you already saw, then live events follow. Clients
only listen (frames you send are ignored); a slow client silently loses events
(bounded queue) rather than ever blocking the server.

### When `*_changed` events fire

`session.status/activity/stage_changed` events are **computed by diffing**, not
watched: whenever session state is refreshed, the server compares each
session's freshly computed state against its previous snapshot and emits one
event per changed field. Historically that refresh only happened while a
browser was polling `GET /api/instances` — a headless WS consumer with no UI
open got lifecycle events (`created` / `deleted` / `paused` / `resumed`) but no
`*_changed` transitions. The server now also ticks session state itself while
`/api/events` has connected clients, so the guarantee is simply: **keep a WS
connection open and you'll receive `*_changed` events — no browser needed.**

One seeding note: the first time a session is sighted after a server (re)start,
its state only *seeds* the diff snapshot — no `*_changed` event is emitted for
that first observation; the stream picks up from the session's next actual
transition.

```python
# pip install websockets
import asyncio, json, websockets

async def main():
    last_seq = 0
    while True:  # reconnect loop; ?since= makes reconnects lossless (within ~100 events)
        try:
            async with websockets.connect(f"ws://127.0.0.1:8765/api/events?since={last_seq}") as ws:
                async for frame in ws:
                    env = json.loads(frame)
                    last_seq = env["seq"]
                    print(env["event"], env["session"], env["old"], "->", env["new"])
        except OSError:
            await asyncio.sleep(2.5)

asyncio.run(main())
```

## 3. In-process Python addons

An addon is a self-contained feature: one backend module, an optional ES module
for its UI, and one registry line — zero edits to the core server.

### The `Addon` ABC (`backend/web/addons/base.py`)

```python
class Addon(abc.ABC):
    id: str = ""      # stable addon id (manifest key + window.mindflockAddons key)
    label: str = ""   # human label

    @property
    @abc.abstractmethod
    def router(self) -> APIRouter: ...          # routes + websockets; mounted
                                                # BEFORE the static catch-all
    def frontend(self) -> List[FrontendDescriptor]: ...  # UI contributions (0..n)
    async def on_startup(self, ctx: AppContext) -> None: ...
    async def on_shutdown(self, ctx: AppContext) -> None: ...
```

`on_startup` / `on_shutdown` are the lifecycle pair, awaited on the server loop
around the app's lifespan, and they are where an **in-process subscription**
belongs — a constructor runs too early to have a loop to hand work to.
The contract:

- `ctx.subscribe(...)` returns an **unsubscribe callable**. The addon must retain
  it and call it from `on_shutdown`; nothing reclaims it otherwise, so a
  re-subscribing addon accumulates live callbacks (the notify addon guards with
  `if self._unsubscribe is None`, making startup idempotent).
- Subscribe **unconditionally** and let the *callback* decide whether the feature
  is switched on. The alternative — subscribing only when configured — means a
  toggle in Settings does nothing until the next restart.
- `on_startup` runs on the server's event loop, so it is the place to capture that
  loop for later cross-thread work (`ntfy.set_loop(asyncio.get_running_loop())`).
- Both hooks are isolated: the server calls each in a `try/except` and logs a
  failure as `addon <id> startup failed`, so one broken addon neither takes the
  server down nor stops its siblings' hooks — but it *does* fail silently apart
  from that log line, so don't rely on a raise to surface misconfiguration.
  Shutdown hooks run in reverse registration order.

Optionally implement the structural `ManagedProcess` protocol
(`start/stop/status/is_running`) to get generic start/stop/logs treatment.

Register it with one line in `build_addons()`
(`backend/web/addons/__init__.py`). `GET /api/addons` then serves its
manifest: `{"id", "label", "managed", "frontend": [descriptor…]}`.

### `AppContext` v2 (the event-bus seam)

Every lifecycle hook (and the constructor) receives the shared `AppContext`:

| Member | What it is |
|---|---|
| `ctx.engine` | The process-wide session `Engine` singleton |
| `ctx.register_task(coro)` | Track a background asyncio task (cancelled on shutdown) |
| `ctx.log` | The `backend.log` module (`ErrorLog`/`InfoLog`), best-effort |
| `ctx.subscribe(event_name, cb) -> unsubscribe` | Register `cb(envelope)` for bus events named `event_name`; `"*"` matches everything. The callback runs synchronously on whatever thread emits — keep it tiny. |
| `ctx.emit(event, session="", old=None, new=None, data=None) -> envelope` | Publish an addon-originated event. The `session.*` namespace is **reserved** (raises `ValueError`); any other name is auto-prefixed with `addon.` — `ctx.emit("notify.ping")` publishes `addon.notify.ping`. Convention: `<addon_id>.<what>`. |
| `ctx.sessions() -> list[dict]` | Read-only snapshot of the sessions as last computed by the `/api/instances` poll (same dicts the SPA sees: `title`, `status`, `activity`, `stage`, `tokens`, …). Empty until the first poll; the dicts are copies. |

```python
class MyAddon(Addon):
    id, label = "mine", "Mine"

    async def on_startup(self, ctx):
        self._unsub = ctx.subscribe("session.stage_changed", self._on_stage)

    def _on_stage(self, env):
        if env["new"] == "pr":
            ...  # react; or ctx.emit("mine.pr_seen", session=env["session"])

    async def on_shutdown(self, ctx):
        self._unsub()
```

### `FrontendDescriptor`

Each `frontend()` entry is serialized verbatim into the manifest:

| Field | Meaning |
|---|---|
| `id`, `label` | Slot id + display label |
| `where` | `sidebar-bar` · `grid-pane` · `dialog` · `pane-tab` · `settings` |
| `module` | URL of the ES module that renders it (e.g. `"/addons/notify.js"` — static files mount at `/`, so that is `static/addons/notify.js`). `None` when there is nothing to load. |
| `ws_path` | WebSocket the slot's terminal pane attaches to (optional) |
| `api_base` | The addon's REST prefix (optional) |
| `poll_ms`, `read_only`, `order`, `available_flag` | Poll interval, read-only pane, sort order, status-flag gating |
| `builtin_ui` | `True` = hand-wired UI in `app.js`/`index.html`; the generic slot renderer skips it. New addons leave it `False`. |

### The module-loading contract (what `core/slots.js` does)

For every descriptor with a `module` URL and `builtin_ui: false`:

1. `sidebar-bar` descriptors get a sidebar bar rendered first
   (`#addon-bars .addon-bar[data-addon="<id>"]`), so your module can extend it.
2. The module is dynamically `import()`ed. A load failure is a `console.warn` +
   skip — it can never break the SPA.
3. If the module registered `window.mindflockAddons[<addon id>] = { init(ctx) }`
   (or default-exports such an object), `init` is called **once** with:

```js
{
  descriptor,   // this FrontendDescriptor, verbatim from the manifest
  addon,        // { id, label } of the owning addon
  events,       // window.mindflock.events (may be undefined — feature-detect)
  sessions,     // window.mindflock.sessions (function; may be undefined)
  toast,        // window.mindflock.toast (function; may be undefined)
}
```

Minimal module skeleton:

```js
// static/addons/mine.js
window.mindflockAddons = window.mindflockAddons || {};
window.mindflockAddons.mine = {
  init(ctx) {
    if (!ctx.events) return;                       // bus not available: degrade
    ctx.events.subscribe("session.stage_changed", (env) => {
      if (env.new === "pr" && typeof ctx.toast === "function")
        ctx.toast(`${env.session}: PR open`);
    });
  },
};
```

### The worked example: notify

- **Backend** `backend/web/addons/notify.py`: serves the event →
  notification rules at `GET /api/notify/config` and declares a `sidebar-bar`
  descriptor with `module: "/addons/notify.js"`.
- **Frontend** `backend/web/static/addons/notify.js`: registers
  `window.mindflockAddons.notify`; `init` adds an On/Off toggle to its sidebar
  bar (persisted in `localStorage`), requests `Notification` permission lazily
  on first enable, subscribes to `"*"` and applies the served rules — a desktop
  notification (with the session title; click focuses the tab) when a session
  hits `clarify` or its PR leaves the open stage.
- **Registry**: one `NotifyAddon(ctx)` line in `build_addons()`.

It also demonstrates the *server-side* half of the seam. `on_startup` takes
`ctx.subscribe("*", …)` and runs the same rules in-process, pushing matches to
the user's [ntfy](https://ntfy.sh) topic (`web/core/ntfy.py`) — which is how a
notification arrives with no browser open at all. Three things generalize to any
addon that reacts to events in-process:

- The subscription is registered unconditionally and the **callback** checks
  whether the feature is configured, so turning it on in Settings takes effect
  immediately instead of at the next restart.
- Bus callbacks run synchronously on whichever thread emitted, so the handler
  stays tiny and hands its HTTP call to the loop (`ntfy.publish_soon`, the same
  trampoline `EventBus._dispatch_hooks` uses for shell hooks). It also swallows
  its own exceptions — one subscriber must not break an `emit()` for everyone.
- There is no replay to guard against server-side (the bus replays only to
  reconnecting websockets) and no first-poll burst after a restart, because
  `server._emit_state_changes` seeds its snapshot on first sighting without
  emitting. The browser channel, which *does* see a replayed backlog, filters it
  with `ctx.events.isReplay(env)`.

**Invariant: the rule engine is implemented twice, by hand.** The rule *data*
(`NOTIFY_RULES`) is served from one place, but each channel evaluates it in its own
language, and those evaluators are hand-mirrored twins with no shared code and no
test that diffs them:

| `notify.py` (server / ntfy) | `notify.js` (browser / desktop) |
|---|---|
| `_matches(rule, envelope)` | `ruleMatches(rule, env)` |
| `_fill(template, envelope)` | `fill(template, env)` |
| `_DEDUPE_SECONDS = 5.0`, keyed `(session, rule.id)` | `DEDUPE_MS = 5000`, keyed `session + "|" + rule.id` |
| `aliases.display_name(title, branch)` | `window.mindflock.displayName(title)` |

`{session}` is the twin that bites hardest, because getting it wrong is silent:
the envelope carries the session's machine slug (`shortcut-21431`) and the user
reads the rail, which shows the rename if there is one and otherwise the
pipeline label (`(tix) social-scan-noise/shortcut-21431`). A push naming a window
nobody can find is worse than no push. The browser channel asks the SPA
(`window.mindflock.displayName`, the sidebar's own resolver); the server channel
runs a hand port of it (`core/aliases.session_label`, pinned against the
TypeScript original's examples in `tests/unit/test_aliases.py`).

The dedupe key is the **rule id**, not the event name — it was the event name,
and three rules ride `session.activity_changed`, so whichever matched first
swallowed the others for 5 s (`usage_limit` eating `needs_input`, both
default-on) and, because the same key doubles as the browser `Notification`
`tag`, the later popup also replaced a still-visible earlier one.

**The `session_idle` rule kept its id and changed its event.** It now matches
`session.turn_ended` with `old`/`new` both `null`, where it used to match
`session.activity_changed` with `new == "idle"`; its label, title and body
changed with it ("A session finishes its work and stays idle"). The id is
deliberately unchanged, so an existing `notifications.enabled_rules` opt-in
carries straight over and simply gets quieter — there is no settings migration.
An addon or filter that keyed on the *event name* rather than the rule id does
need updating.

Any change to rule *semantics* — a new constraint field, different `{…}`
placeholder handling, a different dedupe key or window — must land in **both**, or
the two channels quietly disagree and the same event notifies you on one channel
and not the other. (The `priority`/`tags` fields are the deliberate exception:
ntfy-only presentation, stripped from the client payload by
`_INTERNAL_RULE_FIELDS` along with `default_enabled`, since the browser gets the
already-resolved `enabled`.) A third channel should factor the evaluator out
rather than add a third twin.

## 4. Extensions (Addon API v3)

An **extension** is an addon that also contributes UI the way a VSCode
extension does: one left-sidebar bar with buttons, commands, and dialog/pane
surfaces whose bodies it renders — all declared in a static manifest, so the
host draws every piece of chrome without running extension code. The manifest
is a new `extension` key on the addon's `/api/addons` row; v2 addons
(`FrontendDescriptor` + `slots.js`) keep working untouched because `slots.js`
never reads that key. The host is `frontend/src/extensions/` (`host.ts` is the
React-free runtime; `types.ts` mirrors the backend dataclasses and *is* the
contract). The built-in **Database Client** (`backend/web/addons/dbclient/` +
`backend/web/static/extensions/dbclient/`) is the worked example throughout,
and the last subsection walks through a minimal third-party extension.

### Principles

1. **Declare, don't inject.** Everything an extension adds — bar, buttons,
   commands, dialog/pane surfaces — is declared in a static manifest served by
   `GET /api/addons`. The host renders all chrome without executing extension
   code, which is what lets a bar button and a palette entry exist before the
   module has ever loaded.
2. **Fixed contribution vocabulary.** Four slots only: one sidebar `bar`,
   `dialog` surfaces, `pane` surfaces, and a row on Settings → Extensions. No
   DOM outside the host-provided containers.
3. **Commands are the universal verb.** Every action is a command id
   (`<ext-id>.<verb>`). Bar buttons reference commands; the command palette
   lists every command of every enabled extension; a command either opens a
   declared surface (listable *and runnable* without loading the extension) or
   runs code the extension registers at activation.
4. **Lazy activation, uniform lifecycle.** The ES module loads on first use.
   `activate(api)` runs once; every registration returns `{dispose()}`; the
   host drains all disposables when the extension is disabled or errors.
5. **Failure containment.** Every extension callback runs in a host
   `try/catch` attributed to the extension id (`[extension <id>] …` in the
   console, one toast, and the Settings row shows the error). Frontend
   containment is complete; a *discovered* extension's backend (router, bus
   subscriptions) stays loaded until the server restarts — stated in the UI
   and here, not hidden.
6. **One small versioned API.** `activate(api)` receives one deep-frozen
   object per extension (fresh sub-objects; the manifest a frozen
   `structuredClone`). `api_version` in the manifest is the **minimum host API
   level** required; the host refuses activation when its own level is lower,
   and its level is bumped on every addition to the API.
7. **Namespaced everything.** Events `addon.<id>.*`; REST under `/api/<id>/`;
   browser storage `mfx:<id>:`; static assets `/extensions/<id>/`; CSS class
   prefix `.mfx-<id>`. Server-side persistence is the extension's own affair
   (own endpoints + own file under `~/.mindflock/`, mode 0600) — there are NO
   per-extension groups in settings.json.
8. **Native look, mostly automatic.** The host renders bar/dialog/pane chrome.
   Extension CSS loads via a host-injected
   `<style>@import url("…/style.css") layer(components);</style>`, so a sloppy
   selector loses to the theme layer instead of beating the whole app, and
   every selector is namespaced under `.mfx-<id>`.
9. **Trusted, same-origin code (v1 trust model).** Extensions are local code
   with the same trust level as `~/.mindflock/hooks/`. No iframe sandbox in
   v1; documented as the escape hatch if a marketplace ever exists.
10. **Legacy never breaks.** v2 addons work untouched; v3 is a new `extension`
    manifest key that `slots.js` ignores.

### The manifest (`Addon.extension() -> ExtensionSpec`)

`Addon` gained one method, `extension()`, returning an `ExtensionSpec` — or
`None`, the default, so every existing addon is unchanged. The dataclasses
live in `backend/web/addons/base.py` and are serialized verbatim (`to_dict()`)
into the addon's `/api/addons` row under `extension`. The Database Client's,
as built:

```python
ExtensionSpec(
    module="/extensions/dbclient/index.js",   # the ES module the host imports
    bar_label="Database",
    buttons=[
        ExtensionButton(command="dbclient.explorer", label="Browse",
                        title="Browse connections, tables and data"),
    ],
    commands=[
        # Declarative: the host opens the surface before the module has loaded.
        ExtensionCommand(id="dbclient.explorer", title="Database: Explorer", surface="main"),
        ExtensionCommand(id="dbclient.add-connection", title="Database: Add connection",
                         surface="main", ref="new"),
        # Code-backed: the module registers the handlers in activate().
        ExtensionCommand(id="dbclient.sql", title="Database: SQL query pad"),
        ExtensionCommand(id="dbclient.new-query", title="Database: New query"),
    ],
    surfaces=[
        ExtensionSurface(id="main", kind="dialog", title="Database Client"),
        ExtensionSurface(id="query", kind="pane", title="SQL", multi=True,
                         back_command="dbclient.explorer"),
        ExtensionSurface(id="table", kind="pane", title="Table", multi=True,
                         back_command="dbclient.explorer"),
    ],
    stylesheet=True,   # host loads <module dir>/style.css into layer(components)
    api_version=1,     # MINIMUM host API level this module needs
)
```

#### `ExtensionSpec`

| Field | Meaning |
|---|---|
| `module` | URL of the ES module the host `import()`s on first use. A built-in's lives under `backend/web/static/extensions/<id>/` and rides the main static mount; a discovered extension's `frontend/` dir is mounted at `/extensions/<id>/` — so the URL is `/extensions/<id>/index.js` either way. |
| `bar_label` | Label of the sidebar bar. |
| `buttons` | `ExtensionButton` list, rendered left to right on the bar. May be empty. |
| `commands` | `ExtensionCommand` list — the palette entries, and the only things a button may reference. |
| `surfaces` | `ExtensionSurface` list — the dialogs and panes the extension may open. |
| `stylesheet` | `True` → at activation the host injects `<module dir>/style.css` into `layer(components)`. Default `False`. |
| `api_version` | The **minimum** host API level the module was written against (default `1`). See `HOST_API_VERSION` below. |
| `badge` | Optional API path (must start with `/api/`) returning `{"count": n, "title": "…"}`. The host shows `count` next to the bar label (`0` = no badge, `title` as its tooltip) and refetches it on any `addon.<ext id>.*` bus event and about every 60 s — no extension code runs for it. Default `None`. The To-do extension's is `/api/todo/badge`. |

#### `ExtensionButton`

| Field | Meaning |
|---|---|
| `command` | The command id the click runs. Must be one of this extension's `commands` — a button carries no code. |
| `label` | Button text. |
| `title` | Tooltip (optional, default `""`). |

#### `ExtensionCommand`

| Field | Meaning |
|---|---|
| `id` | `<ext-id>.<verb>`, the verb matching `[a-z0-9][a-z0-9-]*`. The bar, the palette and `api.commands.*` all speak this id. |
| `title` | Palette text, in the `"Database: Explorer"` style — the extension's noun first, so its entries read as a group. |
| `surface` | Optional. Set → the command is **declarative**: the host opens that surface itself, from the manifest, without loading the module. Unset → the command runs the handler the module registers at activation. |
| `ref` | Optional instance ref for a declarative open (meaningful only with `surface`). The Database Client uses `ref="new"` to open its dialog straight onto the connection form. |

#### `ExtensionSurface`

| Field | Meaning |
|---|---|
| `id` | Surface id — same slug rule as an extension id, unique within the extension. |
| `kind` | `dialog` (the modal popup) or `pane` (a grid window). House vocabulary — never "popup"/"window". |
| `title` | Default chrome title; `SurfaceHost.setTitle` overrides it per instance. |
| `multi` | Pane only. `True` → many live instances at once; the host mints an opaque ref per instance when the opener passes none. |
| `back_command` | Pane only. The host draws a **Back** button in the pane head that runs this command (the verify-pane-back precedent — both Database Client panes go back to the explorer). |

**Id rules.** Extension ids and surface ids match `^[a-z0-9][a-z0-9-]*$`
(`EXTENSION_ID_RE`) — deliberately narrow, because an id doubles as a URL
segment, an event namespace and a CSS class. Command ids match
`^<ext-id>\.[a-z0-9][a-z0-9-]*$`. `validate_extension_spec(addon_id, spec)`
returns every problem in one list: a bad id; a duplicate surface or command
id; an unknown `kind`; `multi` or `back_command` on a dialog; a `back_command`
naming no command; a button referencing no command; a `ref` without a
`surface`; a declarative command opening an unknown surface; and a
declarative command opening a `multi` surface without an explicit `ref` — the
manifest defines no ref-minting, so such a command has no single instance it
could mean (pin one, or make the command code-backed and call `openPane`). It
returns rather than raises because its two callers want opposite severities:
a built-in's bad spec is developer error in this repo and `register_addons`
raises at import, while a discovered extension's bad spec must only skip that
extension.

**What the `/api/addons` row carries.** Alongside the v2 keys, every addon row
now has `extension` (the spec, or `null`), `enabled` (the absence of an
opt-out — see *Enabling and disabling*) and `origin` (`"builtin"` | `"user"`,
stamped by the registrar, never declared by the extension). `useExtensions()`
(`frontend/src/state/queries.ts`) selects the rows with a non-null
`extension`; the sidebar, the palette, Settings → Extensions and the host all
read that one cache, so none of them can disagree about which extensions
exist.

### Discovery and layout

User extensions live in `$MINDFLOCK_EXTENSIONS_DIR` (default
`~/.mindflock/extensions/`), one directory each:

```
~/.mindflock/extensions/<dir>/
├── extension.py     # def build(ctx) -> Addon
└── frontend/        # optional; mounted at /extensions/<id>/
    ├── index.js     # the ES module named in ExtensionSpec.module
    └── style.css    # loaded when stylesheet=True
```

`discover_extensions(ctx)` (`backend/web/addons/__init__.py`) scans the
subdirectories in name order and, for each one containing `extension.py`,
imports it under the module name `mindflock_ext_<dir>` and calls its
`build(ctx) -> Addon` with the same `AppContext` the built-ins get. The
addon is then checked before it is accepted: its `id` must match the id
regex, must not be in `RESERVED_EXTENSION_IDS` (the core `/api` segments and
namespaces — `addons`, `instances`, `settings`, `events`, `config`,
`providers`, `devices`, `logs`, `aliases`, `extensions`, `assistant`,
`server`, `auth`, `core`, `vendor`, `static`, `api`, `m` — plus every
built-in addon id), and must not collide with an already-registered addon or
an earlier user dir; its `ExtensionSpec`, if it has one, must validate.
Containment is per directory: any failure — an import error, a `build` that
raises or returns something that is not an `Addon`, a `router` that raises
when touched, an unsafe id, an invalid spec — logs `extension <dir> failed to
load: <err>` and skips that extension, never the server. An accepted addon is
stamped `origin = "user"`.

`register_addons` includes the built-ins first (raising on a built-in's
invalid spec), then the discovered extensions in dir-name order, and mounts
each discovered extension's `frontend/` at `/extensions/<id>` — all before
the main static catch-all, which is what lets those mounts win. Discovery
runs **once at server import**: a new extension, or an edit to
`extension.py`, needs a restart (the Settings screen says so). The frontend
is different — the module is fetched when it is first activated, so editing
`index.js` and reloading the page is enough.

**Test isolation.** `tests/conftest.py` pins `MINDFLOCK_EXTENSIONS_DIR` to an
empty temp dir at import (with `setdefault`, so a run that deliberately
targets a fixture tree can still export its own), so pytest never executes the
developer's real `~/.mindflock/extensions/`. Any hand-run `TestClient` or
server MUST do the same, alongside `MINDFLOCK_SETTINGS_FILE` (the settings
store) and — whenever the Database Client is involved —
`MINDFLOCK_DBCLIENT_FILE` (its profile file); otherwise it reads and writes
the owner's real `~/.mindflock/`. The Vite dev server proxies `/extensions`
to the backend (`vite.config.ts`), so extension modules load in development
too.

### Enabling and disabling

Extensions are on by default. The only per-extension state settings.json
carries is the opt-out list, `extensions.disabled` (`ExtensionsSettings` in
`backend/config/settings.py`): `POST /api/settings {"extensions":
{"disabled": ["dbclient"]}}` replaces the list, an empty list clears it, and
`Addon.manifest()` reads the store fresh on every `/api/addons` fetch (through
a local `load_settings` import — the house pattern for settings readers), so
a flip lands without a restart. Settings → Extensions shows one row per
extension — label, id, origin, bar label and command count, an enable switch,
and the last activation error the host recorded. Its switch writes the list
and refetches the manifests; it never talks to the host directly.

The host takes its enabled set from the manifest query, not from the toggle:
an `App.tsx` effect feeds `syncExtensions(list)` every successful
`useExtensions()` result, and that call deactivates every record whose
extension is now disabled or gone from the manifest. This is the one path a
disable takes whether it was made in this tab, in another tab, or by hand in
the settings file, so the host can never disagree with what the server says
is enabled. It is guarded on a *successful* query on purpose: an in-flight
first fetch or a failed refetch must not tear every extension down — typed
SQL and dirty grid cells included — over a network hiccup.

Disabling drains the extension's registrations, disposes every pane and
dialog body, closes its grid windows and its dialog if that is what is open,
removes its stylesheet and deletes its record. Re-enabling starts from
scratch, which is also how a failed activation is retried: a record in the
`error` state stays failed for the life of the page (so a failing module is
not re-imported and re-toasted on every click), and the Settings row says to
turn it off and on again. The caveat, printed on the row of every discovered
extension: this tears down the **frontend** only. A discovered extension's
backend — its router, its bus subscriptions, its `on_startup` work — stays
loaded until MindFlock restarts, because Python modules do not unload and a
half-removed router would be worse than a present one.

### The module and `activate(api)`

The module default-exports — or, the house idiom shared with v2 addons,
registers on `window.mindflockExtensions[<id>]` — an object with
`activate(api)`, which may be async. The host imports it on first use (a bar
button, a palette entry, a surface being mounted) and awaits `activate` once;
every caller of the same extension awaits the same promise. Before importing,
the host compares the manifest's `api_version` against its own
`HOST_API_VERSION` (`frontend/src/extensions/host.ts`, currently `2`) and
refuses with `needs host API level N (this app provides M)` when the
extension asks for more than the host has. The rule behind the number:
**`api_version` is the minimum host level the module was written against**,
and the host bumps its level on every *addition* to the API object — so an
extension that uses a member added at level 2 declares `api_version=2` and
degrades to one clear error on an older app instead of a `TypeError`
mid-click. Names are never renamed or removed: `ExtensionApi` and
`SurfaceHost` below are the forever contract, and `types.ts` is the file
that pins it.

```ts
interface ExtensionApi {
  readonly id: string;
  readonly apiVersion: number;          // the HOST's level (HOST_API_VERSION)
  readonly manifest: ExtensionSpec;     // structuredClone of the manifest, deep-frozen
  ui: {
    registerSurface(surfaceId: string, renderer: SurfaceRenderer): Disposable;
    openDialog(surfaceId?: string, ref?: string, ctx?: unknown): void;   // default: first dialog surface
    closeDialog(): void;                // GUARDED: no-op unless the open dialog is this extension's
    openPane(surfaceId: string, opts?: {ref?: string; title?: string; ctx?: unknown}): string; // pane key, "" on error
    closePane(surfaceId: string, ref?: string): void;
    toast(msg: string, opts?: {duration?: number}): void;
    focusSession(title: string): boolean;   // level 2: select/focus that session; false when none
    focusedSession(): string | null;        // level 2: the session the person is looking at
  };
  commands: {
    register(commandId: string, handler: (...args: unknown[]) => void): Disposable; // own prefix enforced
    run(commandId: string, ...args: unknown[]): Promise<void>;  // own commands only (v1)
  };
  events?: MindflockEvents;   // window.mindflock.events — shared, feature-detect
  sessions?: () => unknown[]; // window.mindflock.sessions — shared under the v1 trust model
  request(path: string, opts?: RequestInit & {json?: unknown}): Promise<unknown>; // the app's api() wrapper
  storage: { get<T>(key: string, fallback: T): T; set(key: string, value: unknown): void };
  log: { error(msg: string, err?: unknown): void };
}

interface SurfaceHost {
  el: HTMLElement;        // host-owned keep-alive container (class "ext-surface mfx-<id>")
  surfaceId: string;
  ref?: string;           // the instance ref (host-minted for multi panes)
  ctx?: unknown;          // the opts.ctx passed at open — in-memory only
  setTitle(title: string): void;
  close(): void;
}
type SurfaceRenderer = (host: SurfaceHost) => Disposable | void;
interface Disposable { dispose(): void; }
```

What each member does, and the rules the host enforces:

- **Frozen, per extension.** The api object and its `ui`, `commands`,
  `storage` and `log` sub-objects are fresh per extension and frozen; the
  manifest is a deep-frozen `structuredClone`. `events` and `sessions` are the
  *shared* live objects (`window.mindflock.events` mutates `lastSeq` and
  `connected` for the whole app) and are handed over unfrozen, and only when
  present — feature-detect them. Under the v1 trust model an extension sees
  the same session snapshot the SPA does.
- **`ui.registerSurface`** binds a renderer to a declared surface id. An
  instance already adopted into a pane and waiting for its renderer starts
  the moment it is registered, so registration order inside `activate` does
  not matter. A surface opened without a renderer ever being registered
  renders the error `surface "<id>" was never registered`.
- **`ui.openPane`** returns the full pane key (`"<ext>:<surface>[:<ref>]"`)
  or `""` after an attributed error — the surface is not a `pane`, or a `ref`
  was passed for a single-instance surface. For a `multi` surface with no
  `ref` the host mints one (`#1`, `#2`, … per surface — opaque; never parse
  it). The same surface + ref opened again *reveals* the existing pane and
  applies the new `title`; the body is never re-rendered. Opening a pane also
  closes this extension's own dialog if that is what is on top: the dialog →
  pane flow must not strand the new window behind a modal (the VerifyDialog
  precedent). `ui.closePane` on a `multi` surface requires the ref.
- **`ui.openDialog`** with no `surfaceId` opens the extension's first
  `dialog` surface. There is one shared modal (`ExtensionDialog`, store
  `DialogName` `"extension"`) and the target string rides in `dialogTarget`,
  so opening a different surface or ref of the same extension replaces the
  body. `ui.closeDialog` is a no-op unless the dialog on screen belongs to
  the caller — no extension can swat someone else's modal.
- **`ui.focusSession(title)`** (host level 2) selects and focuses that
  session in the app — the same as clicking its row — and returns `true`;
  `false` when there is no session with that title. A **quiet** session (an
  agent check of a to-do or a follow-up, the row's `quiet: true`: no pane, no
  rail row) is opened as an ordinary one first (`POST /api/instances/{title}/
  unquiet`), so `focusSession` is also the extension's "Open as session".
  **`ui.focusedSession()`**
  (level 2) returns the title of the session the person is looking at now,
  or `null`. Both were added at level 2, so an extension that must also run
  on a level-1 host keeps `api_version=1` and calls them feature-detected:
  `api.ui.focusSession?.(title)` / `api.ui.focusedSession?.() ?? null` (the
  To-do extension does this for its "go to session" links). One that cannot
  work without them declares `api_version=2` instead.
- **`commands.register`** refuses (attributed error, no-op disposable) an id
  without the `<ext-id>.` prefix. **`commands.run`** runs the extension's
  *own* commands only in v1 and resolves immediately otherwise. A registered
  handler always wins the routing (next subsection), which is what makes
  `run` safe from inside your own `activate()` — provided the command is
  registered *before* it is run; running a not-yet-registered command during
  `activate` is reported instead of deadlocking on the activation promise.
- **`request`** is the app's own `api()` wrapper: same-origin `fetch` with
  the session cookie; `{json: …}` turns the call into a JSON `POST`; the
  parsed body is returned; a non-2xx throws `ApiError`; a 401 reloads the
  page. Talk to your own `/api/<id>/…` routes through it.
- **`storage`** is `localStorage` under `mfx:<id>:<key>`, JSON-encoded,
  every read and write in a `try/catch` (a private window simply returns the
  fallback). Per-browser convenience state only — server-side persistence is
  your own file under `~/.mindflock/`.
- **`log.error`** prefixes `[extension <id>]`, so a broken extension reads as
  itself in the console rather than as a host bug.
- **`SurfaceHost.setTitle`** retitles the pane's grid slot, or the dialog's
  heading. **`SurfaceHost.close`** closes this instance (a pane by its key; a
  dialog through the guarded close), which disposes it.

### Commands, the bar and the palette

The bar is 100% host-rendered (`ExtensionBar.tsx`: `.ext-bar#ext-bar-<id>`,
a label, and one `.ext-btn` per manifest button with its `title` as tooltip),
so no extension code runs until a button is clicked. Its sidebar key is
`"ext:" + id`; it drags and hides exactly like the built-in bars because it
lives in the same `BarSlot` machinery and the Customize dialog's Sidebar tab, and it is
visible by default. Ordering (`orderedSections`, `barDefs.ts`): a saved order
is honored for the keys it knows; a missing *built-in* key is appended at the
tail, as before; a missing *extension* key is inserted immediately **above
the session list**, so a freshly installed extension lands where the eye is
even for a user with a years-old saved order.

**The badge.** A manifest `badge` (an `/api/…` path returning `{"count": n,
"title": "…"}`) makes the host draw a small pill right after the bar label,
with `title` as its tooltip. The host fetches it when the bar mounts, polls
it about every 60 s, and refetches at once on any `addon.<ext id>.*` bus
event — so an extension that emits on every change (`ctx.emit("<id>.changed",
…)`) gets a live count for free. Nothing is shown when the count is `0` or
the fetch fails (an error never paints a stale or wrong number), and a count
past 99 reads `99+`. Like the rest of the bar it runs no extension code: the
module is not loaded for it.

The command palette adds one action per command of every enabled extension —
labelled with the command's `title`, hinted with the extension's label — from
the same `useExtensions()` cache. Listing needs no extension code.

Every entry point — a bar button, a palette action, the pane-head Back
button, `api.commands.run` — goes through `runCommand(extId, commandId)`,
whose routing decision is a pure function (`routeCommand`, unit-tested) with
four outcomes, tried in order:

1. **A registered handler** → invoke it (try/catch; a throw is attributed and
   toasts `Extension <label>: <command> failed`).
2. **Else a declarative manifest command** (one with `surface`) → open that
   surface from the manifest alone — `dialog` → the shared dialog, `pane` →
   a grid pane — and start activation in the background, because the body
   will need the module. This is why the Database Client's Explorer opens
   instantly on a cold page.
3. **Else the module is idle or loading** → await activation, then invoke the
   handler if it is registered now; if the module activated without
   registering it, an attributed error and an `unknown command` toast.
4. **Else** (active or failed, with neither a handler nor a surface) → an
   attributed error.

A command of a disabled or unknown extension is refused with an attributed
error. Activation failure itself is contained the same way: status `error`,
the message recorded (the Settings row shows it), one toast `Extension
<label> failed: <msg>`, and every registration from the partial `activate`
drained, so a half-activated extension cannot keep half-working.

### Surfaces and the keep-alive contract

Dialog targets and pane keys share one format, `"<ext>:<surface>[:<ref>]"`
(`buildTarget` / `parseTarget`). Parse with `indexOf` slices, never
`split(":")`: extension and surface ids cannot contain colons, but a ref is
an opaque token that may.

**The host owns every surface instance's root element.** `SurfaceHost.el` is
a detached `<div class="ext-surface mfx-<id>">` created in the host's module
registry — the same idiom as the terminals registry. The React shell
(`ExtPaneBody` for panes, `ExtensionDialog` for the dialog) *adopts* it with
`appendChild` on mount and *detaches* it — without disposing — on unmount,
and renders nothing of its own inside the mount point, so React never
reconciles around nodes it does not own. A grid drag, a row reflow, the Terminals view (formerly the Grid)
re-keying its panes: each unmounts and remounts the React shell, and the
extension's DOM, with everything closed over it, is untouched. That is the
whole reason typed SQL and dirty grid cells survive a drag with no
save/restore code in the extension.

The lifecycle that follows from it:

- **The renderer runs once per instance**, at first mount, after activation
  has resolved. Its return value (a `Disposable`, or nothing) is kept with
  the instance.
- **Dispose happens only on an explicit close or on deactivation**: the pane's
  Close button, `SurfaceHost.close`, `api.ui.closePane`, the dialog closing,
  or the extension being disabled or leaving the manifest. Never on unmount.
  `dispose()` runs in a host try/catch and the element is then removed.
- **Dialog bodies are transient.** The one dialog body is kept for the *same
  target* while the dialog stays open (a re-render of the modal does not
  restart it) and disposed when the dialog closes or another target of the
  same extension replaces it — closing a dialog *is* the explicit close. An
  extension that wants a dialog to reopen where it left off keeps that state
  in module variables; the Database Client's explorer caches its expanded
  tree, fetched levels and selection per connection this way and repaints
  from them.
- **Every post-await mount checks an epoch token.** Each open takes a fresh
  token; when activation resolves, the mount compares its token against the
  live registry, and a stale instance — Escape pressed during a slow module
  load, or the extension disabled meanwhile — disposes itself and renders
  nothing, rather than rendering into limbo.
- **While loading or failed, the shell speaks.** The pane body and the dialog
  body show `Loading <label>…` until the renderer has run, and an activation
  or render failure inline as `<label> failed: <why>` with a pointer to
  Settings → Extensions.

Pane chrome (`SpecialPane.tsx`, kind `"ext"`): the standard `.pane-head` with
grip, live title, an optional host-rendered **Back** button when the surface
declares `back_command` (tooltip: that command's title), and Close. Pane
slots live in the UI store (`extPanes`, keyed by pane key; `openExtPane` is
idempotent by key) and are deliberately **not persisted**, like the verify
panes: the keep-alive DOM behind them lives only in this page, so a reload
could only restore an empty shell — the extension reopens them on demand.
While an extension dialog is open, `"extension"` sits in
`MODAL_DIALOG_NAMES`, so the app's global shortcuts stand down: a stray
Delete or Ctrl+W meant for an editable grid must never reach the session
behind it.

Styling: the host puts `.mfx-<id>` on every surface root, so an extension's
selectors have a guaranteed ancestor (`.mfx-<id> .toolbar`), and its
`style.css` is imported into `layer(components)` when `stylesheet=True`. Use
the app's tokens (`--panel`, `--panel-2`, `--border`, `--text`, `--muted`,
`--accent`, …) rather than colours and the surface follows the theme and
every accent for free. Icons are inline monochrome SVG with `currentColor`
strokes; no emoji in chrome.

### Worked example: the Database Client

`dbclient` (label "Database Client") is a DBeaver-style client inside
MindFlock and the reference for every piece above. Its manifest is the code
block at the top of this section: a **Database** bar with an Explorer button,
two declarative commands and two code-backed ones (the SQL query pad rides the
palette and the Explorer, not the bar), one dialog, and two `multi` panes
whose Back button runs the explorer command.

**Surfaces.**

- **`browser` — the Explorer as a pane** beside the sessions (single
  instance; command `dbclient.open`, "Database: Open beside your sessions").
  The door ⋯ More's Database row and Ctrl+Shift+D open (SPEC §9.6); the same
  renderer as `main`.
- **`main` — the Explorer dialog.** Left, the connection tree: connections →
  [databases → [schemas →]] then **"Tables (n)" / "Views (n)"** group nodes
  (expanded by default; the Views group only where views exist) whose tables
  unfold one level further into their **columns** (name · type, a key icon on
  the primary key, one lazy `/table` call per unfolded table); one lazy
  `/tree` call per scope level; an approximate row-count badge only when the
  engine had a cheap estimate, and a size badge on databases and schemas
  where the engine has cheap size statistics — that catalog query runs on the
  pooled connection under its lock, so it is capped by
  `SIZE_STATS_TIMEOUT_S` (5 s, `adapters.py`) and falls back to plain names on
  timeout: a size badge can silently disappear on a slow catalog, and a level
  of the tree is never held up by one; a filter box (matching real
  objects, never group labels or columns) and a Reload, plus per-scope hover
  actions (New query here, Refresh). Right, a context panel that follows
  the selection: the connection list with New connection; the connection
  form (an engine strip SQLite | PostgreSQL | MySQL, per-engine fields, a
  read-only toggle, Test and Save, and a driver-missing notice with an
  **Install driver** button — one click puts the driver into the server's own
  environment; the paste-into-a-shell command stays underneath as the
  fallback, and is all the notice shows where an in-app install would have to
  break a system-managed Python) — `ref="new"` opens the dialog straight onto
  it; or, for a table, the **unified table view embedded in place** (the same
  view the `table` pane renders — SQL bar, grid, STRUCTURE/DDL tabs) with an
  **Open as window** action that opens it as a grid window instead. Expanded
  nodes, fetched levels and the selection live in module state keyed by
  connection, so a reopened dialog repaints instantly even though dialog
  bodies are disposed on close. Opening a pane from here goes through
  `api.ui.openPane` with `ctx = {connId, database, schema, table}`, and the
  host closes the dialog.
- **`table` — the unified table view** (`multi`, Back → explorer; the same
  renderer is embedded in the explorer's table detail): DATA | STRUCTURE |
  DDL. DATA leads with the **SQL bar** — the SELECT behind the page
  (`buildTableSql` in `sql.js`), visibly regenerated by every sort click,
  filter, page turn and page-size change; the page itself still loads
  through `/table-data` with bound parameters, the bar is the faithful,
  runnable mirror. The text is editable: Ctrl/Cmd+Enter (or Run) with
  pristine text reloads the page, with edited text runs a **custom query**
  through `/query` whose result set renders read-only in the same grid (a
  badge says so) until the Table button — or any sort/filter/page action —
  returns to the managed page. Below the bar, the editable page grid —
  header-click sort, a per-column filter row, checkbox selection
  (**shift-click a checkbox** to extend from the last one you ticked — the run
  takes the state the clicked box just took, so it unticks a range as readily
  as it ticks one), double-click editing with a Set-NULL control, Insert /
  Delete selected / Save, CSV/JSON export through a plain anchor GET, and a footer with
  prev/next and "rows X–Y" (" of ~N" only when the server had an estimate).
  Save is a two-step conversation with `/rows`: `preview: true` returns the
  generated SQL, shown in a confirm bar; the confirmation resends for real.
  Views and tables without a primary key render read-only with a badge
  saying why. Bytes cells are chips; strings past 8 KB get a magnifier to a
  read-only overlay; the first 200 columns render, with a notice
  (`RENDER_CAP` in `grid.js`). **Columns are resizable** — drag a header's
  right edge to size one, double-click that edge to fit it to its widest
  rendered value. A column's *default* width is the width of its own **name**
  (header text + type + the pk key, capped), not of its content: a column is a
  header you cannot read yet, and sizing to content spends the window on
  whichever column holds a long URL while ellipsising every other header. The
  table runs in fixed layout with a filler column taking the slack, so one drag
  moves one edge instead of nudging its neighbours, and widths are keyed by
  **column name** — one survives a sort, a filter, a page turn and a re-run of
  the same query, while a result set with different columns simply starts from
  the name-width defaults again. This lives in `grid.js`, so it is the same
  behaviour in the SQL pane's results. Identity comes from `host.ctx`; a pane
  opened with none (from the palette) asks with a picker first.
- **`query` — the SQL pane** (`multi`, Back → explorer): connection, database
  (and schema, where the engine has them) selectors; a monospace textarea;
  Run (Ctrl/Cmd+Enter — the statement under the caret, found by the splitter
  in `sql.js`); Run All (sequential, stops on the first error); a history of
  the last 50 statements in `api.storage`; CSV/JSON export of the statement
  at the caret; results in a read-only grid with an info line (`n rows · x
  ms` / `affected n` / a truncation note) or the error inline. The typed SQL
  and the last result live in the keep-alive DOM. `dbclient.sql` reveals the
  newest open query pane — the module tracks the host-minted refs in a `Map`,
  since only it knows which panes exist — and opens one only when none is
  open; `dbclient.new-query` always opens a fresh one.

**Endpoints** (`APIRouter(prefix="/api/dbclient")`; every handler is `async
def` and pushes adapter work through `asyncio.to_thread`, so a slow database
never stalls the event loop):

| Route | Purpose |
|---|---|
| `GET /drivers` | `{drivers: [{engine, available, driver, install_hint, can_install, install_blocked, reinstall, reinstall_note}], installer, install_blocked, target}`. Drivers are import-detected, never required; sqlite always works. `can_install` says whether the server can install the missing driver itself; when it cannot, `install_blocked` says why and the UI shows only the command. `reinstall` is the self-heal's state for a recorded driver the venv lost: `""` (none), `"running"` (`reinstall_note` "Reinstalling psycopg after the update…", and `can_install` is false meanwhile) or `"failed"` (`reinstall_note` "last reinstall failed: <installer output tail>"; the button and the manual command stay). Each call also kicks the self-heal (a no-op once it has run). |
| `POST /drivers/install` | `{engine}` → `{ok, engine, driver, target, already?, method?, output?, error?, install_hint?, busy?}`. Installs that engine's driver into the venv serving the app (`uv pip install --python sys.executable`, falling back to `pip`, then `ensurepip` + `pip`) and re-checks importability in-process, so no restart is needed. The body names an *engine*, never a package spec — the spec comes from the adapter, which is the whole security model. A failure is a report carrying the installer's own output, not an exception. Capped at `INSTALL_TIMEOUT_S` (300 s — a wheel is seconds, a source build is not); one install runs at a time, so a second click while one is going gets `busy: true` rather than racing it. The install lands in the **live** process (import caches invalidated, `available()` re-checked) and is recorded in `~/.mindflock/dbclient/drivers.json` so it **survives engine updates** (see *Drivers survive updates* below). Where the server runs on a PEP 668 system interpreter the route refuses rather than breaking the OS's Python, `can_install` is false, and the driver-missing notice shows only the paste-into-a-shell command. |
| `GET /connections` · `POST /connections` · `DELETE /connections/{id}` | Profile CRUD. Reads mask `password` with `SECRET_MASK`; a write carrying the mask (or `""`) keeps the stored one; a *new* id with a masked password on a password engine is a 400 naming the field. |
| `POST /connections/{id}/test` | `{ok, error?, server?}` |
| `GET /connections/{id}/tree?database=&schema=` | One lazy level following the engine's hierarchy: `{level: "databases" \| "schemas" \| "tables", items}`. Table items are `{name, kind, approx_rows \| null}` — never a `COUNT(*)`. Database and schema items are `{name, size_bytes?}` — the size only where the engine answers it from cheap statistics (`pg_database_size` / summed `pg_total_relation_size` / `information_schema.tables` lengths), `null`/absent otherwise, and never a scan. |
| `GET /connections/{id}/table?database=&schema=&table=` | `{columns: [{name, type, nullable, default, pk, autoinc}], indexes: [{name, columns, unique}], ddl, kind}` |
| `POST /connections/{id}/query` | `{sql, database?, schema?, max_rows?, timeout_s?, confirm?}` → `{ok, columns: [{name, type}], rows, row_count, affected, elapsed_ms, truncated, needs_confirm?, error?}` |
| `POST /connections/{id}/table-data` | `{database, schema?, table, page, page_size, sort: [{column, dir}], filters: [{column, op, value}]}` → `{columns, pk, kind, rows, page, page_size, has_more, total_approx \| null}`. `has_more` comes from fetching one row past the page; `total_approx` only from a cheap estimate, and never once a filter is set. |
| `POST /connections/{id}/rows` | `{database, schema?, table, operations: [{action: insert \| update \| delete, values?, where_pk?}], preview}` — one transaction. `preview: true` returns `{ok, statements: [{sql, params}]}` without executing. |
| `GET /connections/{id}/export?database=&schema=&table=&format=csv\|json` | Streams a whole table. A plain GET, so an anchor download carries the session cookie and nothing is buffered. |
| `POST /connections/{id}/export` | Ad-hoc SQL export (`{sql, database?, schema?, format?, timeout_s?}`) through the same chokepoint and the 10 000-row cap; `{ok: false, error}` on failure. |

Error shapes, chosen for the JS on the other side: a bad request is a 400
`{"error": …}` (plus `"field"` for profile validation); an unknown connection
a 404; a database failure while *introspecting* a 502; a database failure
while *running SQL* a 200 `{"ok": false, "error": …}`, so the query pad shows
it inline like any other result.

**Safety rules**, all in one place — `service.py`, the single execution
chokepoint behind the query pad, the table page, the row batch and export:

- **Concurrency.** Connections are cached per `(profile id, database,
  profile fingerprint)`, each guarded by a `threading.Lock` held for the
  whole duration of any use — the only reason
  `sqlite3.connect(check_same_thread=False)` is safe. The fingerprint means
  an out-of-band edit to `dbclient.json` misses the cache instead of reusing
  stale credentials; every profile write drops that profile's cached
  connections; a handler error rolls back and drops the dead connection so
  the next call reconnects. Connect timeout 5 s. `on_shutdown` closes every
  pool.
- **Read-only profiles** are enforced by the database session, per engine:
  sqlite opens `mode=ro` and refuses `ATTACH` and `VACUUM INTO` (another
  file would open writable), PostgreSQL gets `default_transaction_read_only=on`,
  MySQL runs `SET SESSION TRANSACTION READ ONLY`. A session setting outlives
  one call, so every checkout of a read-only profile's pooled connection
  re-asserts it first (`Adapter.hold_read_only`: `ROLLBACK`, then the session
  default back to read-only) — a `BEGIN READ WRITE` or a `SET` in one query
  cannot reach the next. A **new** connection is read-only unless the request
  turns it off (1.0; it was off by default); a saved one keeps its own choice.
  For a database that matters, a user with read grants only is still the
  strongest guard: a stored procedure that already exists on the server can
  change its own session. So a read-only **MySQL** connection refuses `CALL`
  before it is sent, and with it the other statements that run SQL of their
  own or act outside the transaction (`PREPARE`/`EXECUTE`, blocks, `LOAD`,
  `LOCK`, `INTO OUTFILE`, a `SET` that lifts read-only).
- **Guards on user SQL.** A quote/comment-aware scanner (the Python twin of
  the frontend's `sql.js` — the client's splitter is a convenience, never the
  guard) counts statements and rejects more than one server-side, and powers
  the no-WHERE guard: an `UPDATE`/`DELETE` without `WHERE`, judged **after**
  stripping strings and comments (so `SET note = 'where'` cannot fool it),
  answers `needs_confirm` until the client resends with `confirm: true`.
  Statement timeouts default to 30 s and clamp to 1–300 s; `max_rows`
  defaults to 500 and clamps to a hard ceiling of 10 000, with `truncated`
  saying when the cap bit.
- **Row batches** run in one transaction and roll back on the first failure.
  Update and delete require a primary key — no where-all-columns fallback, so
  tables without one are read-only in v1; NULL key values match with `IS
  NULL`; any update/delete touching ≠ 1 row is *stale* (the row changed
  elsewhere) and rolls the whole batch back, so nothing is ever half-saved.
- **Value codec.** Outbound cells are made JSON-safe: `Decimal` → str, dates →
  isoformat, bytes → `{"$type": "bytes", "len": n}` (not editable), strings
  past 8 KB → `{"$type": "truncated", "text": head, "len": n}`, NULL →
  `null`, which stays distinct from `""`. Inbound edits are coerced by the
  column's declared type, and `{"$null": true}` binds SQL NULL.
- **Identifier safety.** Every table and column a client names is checked
  against the introspected schema *before* any SQL is generated; sort
  directions and filter operators (`eq ne contains gt lt null notnull`) come
  from whitelists; every identifier goes through the adapter's `quote_ident`;
  values are always bound parameters — the service never interpolates a
  value into SQL text.
- **Persistence.** Profiles live in `~/.mindflock/dbclient.json`
  (`MINDFLOCK_DBCLIENT_FILE` overrides it), mode 0600, written atomically
  (tempfile + `os.replace`, the `save_settings` pattern) — never in
  settings.json, never through `/api/settings`.
- **Drivers survive updates.** An engine update (`uv tool install --force`,
  `pipx install --force`, install.sh, a hand-run `uv tool install --force
  --editable`) rebuilds the venv from `mindflock[web]` alone, which used to
  drop every driver installed here. Two layers keep them:
  1. *Remember and self-heal.* A successful install records the engine and
     its package in `~/.mindflock/dbclient/drivers.json` (`$MINDFLOCK_HOME`
     honoured; `{"version": 1, "drivers": {"postgres": {"package":
     "psycopg[binary]", "installed_at": "…", "python": "3.12"}}}`). At addon
     startup and on `GET /drivers`, any recorded driver whose adapter is not
     available is reinstalled in a background thread with the same installer
     — at most once per engine per boot, serialized by the install lock. The
     reinstall uses the adapter's own package spec, never one from the file.
     A failure keeps the record (the next boot tries again) unless the
     installer said the package no longer exists ("No matching distribution",
     uv's "not found in the package registry"), which drops it.
  2. *Carry through updates.* The server's updater and `mindflock update`
     add `--with <package>` per recorded driver to `uv tool install` (uv keeps
     them in the tool receipt, so a later plain `uv tool upgrade` does too);
     after a pipx install they run `pipx inject mindflock <packages…>` (a
     failed inject only logs — layer 1 covers it). Only plain names with
     extras reach an argv; a URL, path or flag in the file is ignored.
  install.sh is shell and does not read the record: layer 1 is what restores
  a driver after a reinstall through it. `mindflock doctor` lists the record
  as an informational *Database drivers* row under Optional. Removing a
  driver (an Uninstall) is not implemented: delete its entry from the file.

It emits `addon.dbclient.query` with `{connection, elapsed_ms, ok}` — timing
and outcome only, never SQL text.

Files: `backend/web/addons/dbclient/{__init__,store,adapters,installer,
service}.py` (manifest and router; profile store; one adapter per engine;
the one-click driver install; the chokepoint)
and `backend/web/static/extensions/dbclient/{index,explorer,tableview,
querypad,grid,sql,ui}.js` + `style.css` (entry; the three surfaces; the
shared grid; pure SQL text utilities; DOM helpers and the monochrome SVG icon
set). Tests: `tests/unit/test_dbclient.py` (sqlite-backed, every guard above)
and `frontend/src/__tests__/dbclientSql.test.ts` (the splitter).

### Worked example 2: the Usage Optimizer

`optimizer` (label "Usage Optimizer", bar **Usage**) is the second built-in
extension, and the one to copy for a *dashboard* rather than a tool: no
per-instance panes, one dialog surface (`main`) and one single-instance pane
surface (`board`) rendered by the **same** renderer, so "Open as window" is
`api.ui.openPane("board")` and nothing else. It also shows an extension that
owns a background loop: `on_startup` registers `sampler.loop()` through
`ctx.register_task`, and the loop pushes its probing to a worker thread.

**What it measures.** A subscription plan's window is use-it-or-lose-it, so
the headline is the **capacity score**: over the selected range a provider
with an H-hour rolling window could have filled `range / H` windows; the
score is the share of that ceiling the observed windows reached (a window
that reset at 40 % counts 0.4, one never opened counts 0; capped at 100,
and the ceiling counts only the time the optimizer was watching, never
less than the windows it scored). Around it: the live window and the weekly
cap with a **pace** reading (share used ÷ share of the window elapsed — 1×
is "exactly on course to finish the window full"; above it the limit lands
before the reset, below it capacity goes unused), the projected percent at
reset and, from the recent burn rate, when the limit would land. **Advice**
follows from those: draining hot *while attended* is a warning to move
routine work to a cheaper model so the lockout does not fall in working
hours; a window about to reset half-empty, or unattended hours that sat
idle, are tips to queue work (the Queue tab, a looping prompt, a team
run); a lockout that fell during attended time in the last day is called
out. **Attended** means someone typed into a MindFlock window in the last
10 minutes (`server._HUMAN_INPUT_AT`, the stamp every web keystroke, /send
and queue send-now leaves) — keystrokes through a raw `tmux attach` are
invisible, so the split errs toward "unattended".

**Charts** (inline SVG, theme tokens, no library — `charts.js`): the window
fill bars (one per reset, tinted by attended share, the live one outlined),
the uptime strip (working / idle / locked out / no sessions / not watching,
with a thin "you were here" row), the attended-vs-unattended time split, and
tokens per bucket for Claude (its window carries a token count).

**Files.** `backend/web/addons/optimizer/{__init__,sampler,store,analysis}.py`
— the manifest and routes; the sampler (one sample per watched provider per
minute from the same window reading the cost panel shows,
`core.usage_api._usage_window_for`, plus session counts by activity and the
attended bit; written when something changed and at least every 5 minutes);
the JSONL store (`~/.mindflock/usage_optimizer.jsonl`, mode 0600, append-only
with a 35-day compaction that runs when the file is over 4 MB or its oldest
sample is a day past retention, checked at the first use after a start and
every 500 samples, and reads that parse only the lines appended since the
last one, `backend/web/addons/jsonl_store.py`; `$MINDFLOCK_OPTIMIZER_FILE`
redirects it and
`tests/conftest.py` does so for every test); and the pure analysis (window
segmentation by reset time, the score, pace, timeline, time split, token
rate, advice — all functions of `(samples, now)`, pinned by
`tests/unit/test_optimizer_addon.py`).
`backend/web/static/extensions/optimizer/{index,view,charts}.js` +
`style.css`.

**Routes** (`APIRouter(prefix="/api/optimizer")`):

| Route | Purpose |
|---|---|
| `GET /summary?range=24h\|7d\|30d` | `{now, range, period_s, bucket_s, attended_now, overall, providers: [{name, label, mode, window_hours, weekly_hours, score: {score, windows, avg_fill, ceiling, used, basis}, live, weekly, windows, timeline, tokens, split, split_24h, advice}]}`. `basis` is `"estimate"` when any scored window came from the transcript estimate rather than the provider's meter. Never 500s. |
| `POST /sample` | Record a sample for every watched provider right now (`{ok, written, samples}`). The "Sample now" button and the `optimizer.sample` command. |

### Worked example 3: the Workflow Optimizer

`workflow` (label "Workflow Optimizer", bar **Workflow**, button
**Where time goes**) answers "where does the time go between starting a piece of
work and the commit that finishes it?" — a commit is the end of a unit of
work, so the headline is **time to commit**, and pushing, the PR and review
are reported apart, after it. Same shape as the Usage Optimizer — a `main` dialog and a
`board` pane on one renderer, a background loop, its own JSONL store, a pure
analysis — plus the one thing that example doesn't show: an extension that
**subscribes to the bus** (`ctx.subscribe("*", …)` in `on_startup`, undone
in `on_shutdown`). Recording is off under pytest.

**Why it records its own timeline.** Nothing else keeps one: bus events live
in a 100-entry in-memory buffer, and the activity / stage clocks reset on
restart. The recorder samples the published session rows every 5 s and
appends a row only when a session's **phase** changes (plus a heartbeat every
5 minutes, so server downtime is a visible gap — `untracked` — rather than
the last phase stretched over it). Bus events give it the moments a sample
would blur: `stage_changed` / `activity_changed` (the second pre-commit
hooks start), `pr_state_changed` → `MERGED` (no row field says merged — the
stage just falls back), `session.created` (the ticket id) and
`session.deleted`. Remote devices' `<device>::<title>` rows are skipped;
each device records its own.

**Commits.** Each sample also reads every session's `HEAD` from its `.git`
files (`recorder.read_head`: a linked worktree's `gitdir:` file, its
`commondir`, loose refs, then `packed-refs` — no git process). The first
sight of a branch writes `{"k": "head", "sha"}`; when HEAD moves on the same
branch one `git log old..new` (`recorder.new_commits`, outside the
recorder's lock) writes `{"k": "commit", "sha", "n", "merge"}`: `n` counts
the single-parent commits authored since the old HEAD was first seen (less
a 2-minute slack), `merge` says the new tip has two parents. A pull, a
rebase, a cherry-pick or an amend keeps the old author time, so it brings
`n` 0; only a commit written just now finishes a unit. The rows are
additive: older rows keep parsing, and a timeline recorded before them gets
**estimated** commits instead (below).

**Phases** (`recorder.phase_of`, "what is holding the work right now", in
precedence order): `paused`; `setup` (provisioning, loading, setup commands
running); `precommit` (stage — the commit's hooks are running); `question`
(clarify); `limit`; `hook_fix` (stage `interrupt`: a commit failed its hooks
and is being fixed); `agent` / `rework` (working; `rework` once a PR is
open); `offline`; `review` (PR open, nothing working); `to_pr` (pushed, no
PR); `to_push` (committed, not pushed); `your_turn` (the agent's turn ended,
nothing committed). The idle phases (`your_turn`, `to_push`, `to_pr`,
`review`) carry the attended bit (a keystroke into MindFlock in the last 10
minutes); the analysis splits idle time into `your_turn` (you were there: a
steer bottleneck) and `away` (idle capacity).

**Your own time is left out by default.** `analysis.PERSON_PHASES` —
`question`, `your_turn`, `away` — is the person's time, and unless the
**Include my time** switch is on the analysis assumes the person moves at
max speed: that time is cut out of the clock, not just hidden. Each unit's
time to commit and elapsed time are the wall span less the person phases
inside it; its `to_commit` drops them; its timeline is compressed (later
pieces move earlier by the cut, each keeping its real start as `at`) and it
carries `your_time_s`. So every median, p90, share (they sum to 100 % of the
counted time), group, advice item and the weekly trend ranks only agent,
tooling, limit and untracked time; the report leaves the person phases and
the You / Idle groups out of `phases` and `groups` and adds `excluded:
{phases, total_s}`. A unit that was nothing but the person before its commit
reads 0 s to commit. Unit ids, boundaries, status and epochs are the same
either way. With the switch on, the report is the full wall clock (pinned by
a golden file).

**Any phase can be hidden.** Each chip in the legend under the
time-to-commit bar is a switch: click it to hide that phase, click the struck-out chip to
bring it back — for when only some parts matter (say, just the agent
writing code and the pre-commit hooks). A hidden phase is cut out exactly
like your own time: out of every duration, median, share, group, advice
item and the trend, with timelines compressed. It stays in `phases` (so
the legend can offer it back), each unit carries `hidden_s`, and the
report adds `hidden: {phases, total_s}`. The person phases keep their own
switch: hiding one while your time is already left out changes nothing.
Hiding nothing is the report unchanged.

**The handoffs after the commit can be counted too.** The same legend ends
with *After the commit:* chips for `analysis.AFTER_PHASES` (Committed, not
pushed · Pushed, no PR yet · PR open — waiting), **off by default**.
Switching one on (`count_after`) adds its waits — the same seconds the
*After the commit* table shows for each committed unit — to that unit's
clock: its `to_commit`, lead time and timeline (placed right after the
commit, `at` keeping the real start), so they join the bar, the groups,
the KPIs ("…, plus committed, not pushed") and the trend. The *After the
commit* table keeps every handoff either way; a hidden phase is never
counted. The report then carries `count_after`; empty, it is unchanged.

These are the extension's settings, `include_me` (default `false`),
`hidden` and `count_after` (phase ids, default none; unknown ids are
ignored),
in its own file beside the timeline,
`~/.mindflock/workflow_optimizer.settings.json` (mode 0600, written
atomically; it follows `$MINDFLOCK_WORKFLOW_FILE`'s directory) — never in
settings.json, so they are per device, like the timeline they read. A flip
saves the setting and reloads with an explicit `include_me=` / `hide=`
override, so the numbers change at once without a blank flash.

**Units of work** (`analysis.build_items`). A unit runs from the first real
work (agent, setup, hooks, a question) to the **commit** that finishes it.
Everything recorded for the same `repo@branch` shares one timeline — two
windows on one branch are one unit, and at each moment the busiest window
speaks for it. A commit closes the unit; the next one starts at the next
stretch of real work that begins after it (the rest of the committing turn —
the agent summing up — is no unit of its own). Recorded commits are the
`commit` rows with `n` > 0 that aren't merge commits (one sha seen by two
windows counts once). Before a branch's first `head` / `commit` row, commits
are **estimated** from the phases: hooks that finished without failing, a
branch with nothing committed first showing a commit, push or PR (a branch
is assumed to start with nothing committed), and the end of the last real
work before a merge; such units carry `estimated: true`. Inside a unit an
idle agent is the person's move whatever the stage — a branch with an
earlier commit reads "committed, not pushed" between turns — so `to_push` /
`to_pr` / `review` become `your_turn` / `away` there, and `rework` becomes
`agent`. After the commit, `after_commit` holds the handoffs up to the next
unit or the merge — but only waits that ended in a further handoff (a push,
a PR, the merge) or are still waiting now: a stage the work sat in until the
next agent turn was the person's time. The open unit at the end of a branch
is `in_progress` (or `abandoned` once its windows are gone); it isn't listed
on `main` / `master` / `develop` / `trunk` (often just a conversation) or
after an earlier commit once its windows are gone (a finished branch's
leftovers). Per unit: time to commit, active time to commit (without `away`
and `untracked`), seconds per phase before and after the commit, hook runs
and failed hook runs, and the phase timeline. The report adds the medians /
p90, the phase and group shares (Agent · You · Tooling · Limits · Idle), the
after-commit table, a weekly trend, and **advice** for the phases worth ≥ 5 %
of time to commit (your turn → put the whole task in the first prompt;
questions → front-load the prompt; slow hooks → move slow checks to
pre-push/CI; failing hooks → put the formatter in the agent's instructions;
setup; limits; idle while away; agent-dominated → split tickets), plus one
context line when committed work waited ≥ 15 minutes to be pushed or get a
PR (autopilot depth "push" / "pr" ships it on its own).

**Files.** `backend/web/addons/workflow/{__init__,recorder,store,analysis}.py`
(store: `~/.mindflock/workflow_optimizer.jsonl`, mode 0600, append-only,
100-day compaction on the same rule as the Usage Optimizer's store,
`$MINDFLOCK_WORKFLOW_FILE` redirects it and
`tests/conftest.py` does so for every test; pinned by
`tests/unit/test_workflow_addon.py`, the full-clock golden in
`tests/unit/data/workflow_report_include_me.golden.json`) and
`backend/web/static/extensions/workflow/{index,view}.js` + `style.css`.

**Routes** (`APIRouter(prefix="/api/workflow")`):

| Route | Purpose |
|---|---|
| `GET /summary?range=7d\|30d\|90d[&include_me=0\|1][&hide=<phase>,…][&count_after=<phase>,…]` | `{now, range, include_me, hide, count_after, period_s, tracking_since, phases, groups, kpi: {items, committed, estimated, median_to_commit, p90_to_commit, median_active_to_commit, in_progress}, basis, to_commit: [{phase, label, group, total_s, share, median_s, p90_s, items}], to_commit_groups, after_commit, advice: [{phase, level, title, detail, at_stake_s, share}], trend: [{start, end, items, median_to_commit}], items, excluded?: {phases, total_s}, hidden?: {phases, total_s}}` — units without their timelines. `basis` is `"committed"` (the units committed in the range) or `"all"` when none was. `include_me` is the saved setting unless the query overrides it; `excluded` is there only when your time is left out. `hide` is the hidden phases in effect (the saved setting unless `hide=` overrides it; `hide=` empty shows all); `hidden` is there only when one is. `count_after` is the after-commit handoffs counted in the headline (saved setting unless overridden). Never 500s. |
| `GET /item?id=<repo@branch#n>[&include_me=0\|1][&hide=…][&count_after=…]` | One unit with its `timeline: [{ph, start, end}]` (`at` too when compressed; 404 when unknown). |
| `GET /sent-back[?weeks=8]` | `{now, weeks: [{start, end, rejected, accepted, judged, rate, enough}], current, previous, trend, advise, total: {rejected, accepted, judged}, repos: [{repo, name, rejected, accepted, judged, rate}], notes: [{ts, kind, session, repo, surface, note}], min_sample, since}` — the **Sent back** card (`core/rework.py`). `weeks` (default 8, at most 26) are 7-day spans ending now, oldest first; `current` is the last one, `previous` the one before. `rejected` counts the person's Ready to check **Send back**, a Verify answered **Not verified…** (the run settled failed) and a person's Fail that turned a walkthrough failed (two of these on one Verify run count once); `accepted` counts **Looks good**, a Verify a person confirmed or walked to passed (also a route's Verified), and a merged PR — once per round of work (the same repo + branch accepted again within 14 days with no rejection in between is one). `rate` is rejected / judged (`null` with nothing judged); `enough` is judged ≥ `min_sample` (5). `trend` is `up` / `down` (both weeks enough and the share moved ≥ 10 points), `flat`, or `too_little`; `advise` is `trend == "up"`. `repos`: the repos with the most sent back (top 5); `notes`: the person's own words when sending back, newest first (6). `since`: the oldest record read, `null` when none. Never 500s (`{error}` with 200). |
| `GET /settings` · `POST /settings {include_me?, hidden?, count_after?}` | The extension's settings (`{include_me: false, hidden: [], count_after: []}` by default); a POST merges the known keys of the right type and returns the result. |

### A minimal third-party extension

Two files make a working extension: `extension.py` (the manifest and, if you
want one, a router) and `frontend/index.js` (the renderers and handlers).
This one adds a **Hello** bar whose button opens a dialog showing a greeting
fetched from the extension's own route, plus a palette-only command that
toasts.

`~/.mindflock/extensions/hello/extension.py`:

```python
"""hello — a minimal Addon API v3 extension: one bar, one dialog, two commands."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.web.addons.base import (
    Addon,
    ExtensionButton,
    ExtensionCommand,
    ExtensionSpec,
    ExtensionSurface,
)


class HelloAddon(Addon):
    id = "hello"          # a slug: URL segment, event namespace, CSS prefix
    label = "Hello"

    def __init__(self, ctx=None):
        super().__init__(ctx)
        self._router = APIRouter(prefix="/api/hello")   # namespaced under the id

        @self._router.get("/greeting")
        async def greeting() -> JSONResponse:
            return JSONResponse({"text": "Hello from the server"})

    @property
    def router(self) -> APIRouter:
        return self._router

    def extension(self) -> ExtensionSpec:
        return ExtensionSpec(
            module="/extensions/hello/index.js",      # served from frontend/
            bar_label="Hello",
            buttons=[ExtensionButton(command="hello.open", label="Open", title="Say hello")],
            commands=[
                # Declarative: the host opens the dialog before index.js has loaded.
                ExtensionCommand(id="hello.open", title="Hello: Open", surface="main"),
                # Code-backed: index.js registers the handler in activate().
                ExtensionCommand(id="hello.toast", title="Hello: Toast"),
            ],
            surfaces=[ExtensionSurface(id="main", kind="dialog", title="Hello")],
            api_version=1,
        )


def build(ctx) -> Addon:
    return HelloAddon(ctx)
```

`~/.mindflock/extensions/hello/frontend/index.js`:

```js
/** hello — entry module. The host imports this lazily and calls activate(api)
 * once; everything registered here is disposed when the extension is disabled. */

const extension = {
  activate(api) {
    // The dialog body. host.el is the host-owned container: build plain DOM
    // inside it and return a dispose() for anything that outlives the element.
    api.ui.registerSurface("main", (host) => {
      const p = document.createElement("p");
      p.textContent = "Loading…";
      host.el.appendChild(p);
      api.request("/api/hello/greeting").then(
        (r) => {
          p.textContent = r.text;
        },
        (err) => {
          api.log.error("greeting failed", err);
          p.textContent = "Could not reach the server.";
        }
      );
      return {
        dispose() {
          p.remove();
        },
      };
    });

    // A code-backed command: the palette entry "Hello: Toast".
    api.commands.register("hello.toast", () => {
      api.ui.toast("Hello from " + api.id);
    });
  },
};

// The house idiom: default-export AND register on the window, so either
// loading path finds activate().
window.mindflockExtensions = window.mindflockExtensions || {};
window.mindflockExtensions.hello = extension;
export default extension;
```

Restart MindFlock. A **Hello** bar appears just above the session list (drag
or hide it from Customize → Sidebar); **Open** runs `hello.open` — the host
opens the dialog from the manifest, imports `index.js`, awaits `activate`,
then runs the `main` renderer into the body — and the palette lists "Hello:
Open" and "Hello: Toast". Settings → Extensions shows the row with its
`~/.mindflock/extensions` origin and its switch. If `extension.py` is wrong,
the server log says `extension hello failed to load: <why>`, Settings →
Extensions lists the file and the error (with the restart note), the Connections
dashboard shows it as *needs attention*, `GET /api/addons` carries it under
`failed` — and nothing else
changes; if `index.js` throws in `activate`, the dialog shows the error inline
and the Settings row records it. To add a grid window, declare a
`kind="pane"` surface (`multi=True` for several at once) and call
`api.ui.openPane("<surface>", {title, ctx})` from a handler; to add styles,
ship `frontend/style.css` with every selector under `.mfx-hello` and set
`stylesheet=True`.

### Non-goals (v1)

No extension keybindings or `when` clauses; no marketplace or signing; no
iframe isolation (documented as the escape hatch if a marketplace ever
exists); no OS windows; extension panes are not persisted across a reload;
`commands.run` reaches an extension's own commands only; a discovered
extension's backend unloads only on restart. Database Client: no ER diagram,
mock data or structure diff; no SSH tunnels, Redis or Mongo (roadmap); tables
without a primary key are read-only; binary cells are read-only.

## `window.mindflock` client API reference

Provided by `static/core/events.js` (loaded with the SPA); addon modules
receive the relevant pieces via `init(ctx)` but may also feature-detect the
global:

| Member | Contract |
|---|---|
| `mindflock.events.subscribe(eventNameOr"*", cb) -> unsubscribe` | `cb(envelope)` gets the full envelope for matching events (`"*"` = all) |
| `mindflock.events.lastSeq` | `seq` of the last envelope received (used for `?since=` resume) |
| `mindflock.events.connected` | Whether the `/api/events` socket is currently up |
| `mindflock.events.onStatus(cb)` | Called on connect/disconnect transitions |
| `mindflock.sessions()` | The latest sessions snapshot array (same shape as `GET /api/instances`) |
| `mindflock.displayName(title)` | What a session is **called** — its rename, else the label the rail shows (`(tix) add-dark-mode/sc-12345`), else the raw title. Published by the SPA (`lib/windowName.ts`); feature-detect it, because a non-SPA page has no rail to agree with. Use it wherever a user reads a session's name: the event envelope carries the machine slug, and naming a window nobody can find under that name is worse than saying nothing. |
| `mindflock.slotNumber(title)` | The session's **slot number** in the rail — `"1"`…`"9"`, or `""` when the row shows none (tenth row on, filtered out, verify sessions). The rail's numbers are how people locate a window, so a notification carrying one must show the number the rail shows *right now* — drag order and the live filter applied. Same publish point and the same feature-detect rule as `displayName`; the notify addon renders it as a `[3] ` prefix on the name. |
| `mindflock.toast(msg, opts?)` | Show a toast. Assigned by `app.js` (F3), so it's present whenever the SPA is loaded — still feature-detect in addon modules for non-SPA pages. `opts` is optional: `{onClick, duration}` makes the toast clickable and/or overrides its lifetime (ms). |
