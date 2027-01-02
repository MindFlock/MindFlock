# Follow-ups

A **follow-up** is something you made (a change, a deploy, a long test, a
training run, a config tweak, an experiment) plus the question you need
answered about it later: *did it work?* At the time you choose, MindFlock
checks on it — by asking an agent to investigate, by reminding you, or by
running a command — records a **verdict**, and puts anything that needs your
call on your To-do list and your phone. Nothing you started quietly goes stale.

Why it exists: the owner runs many sessions; results that only show hours or
days later (an overnight eval, error rates a day after a deploy, autoscaling
under next week's load) are exactly the ones nobody comes back to. A To-do
says "do X"; a follow-up says "find out whether X worked", knows the baseline
and how to measure, and does the looking itself.

## Lifecycle

```
watching ──(next check due)──▶ checking ──(verdict)──▶ needs_you ──(you close)──▶ closed
   ▲                              │                         │
   └──── not_yet / inconclusive ──┘   (a later checkpoint)   └── check again ──▶ watching
```

- **watching** — a next check is scheduled (`schedule.next_at`).
- **checking** — a check is running: an agent is investigating, or a command
  is running. `checking` says how and where.
- **needs_you** — a verdict came back that you have to act on (worked / didn't
  / inconclusive with no later checkpoint / the check stalled / a "remind me"
  check came due). A To-do item (`kind: needs_you`, key `followup:<id>`) is
  open for as long as this lasts, and a `followup.needs_you` push goes out.
- **closed** — you decided: `outcome` is `worked`, `didnt_work` or `dropped`.

Verdicts (`checks[].verdict`):

| verdict | meaning | next state |
|---|---|---|
| `worked` | the success criteria are met | closed (outcome `worked`, the summary as `outcome_note`: you see it under closed with the evidence); needs_you when `auto_close` is false |
| `didnt_work` | measured, and it did not | needs_you |
| `inconclusive` | could not tell | watching if a later checkpoint exists, else needs_you |
| `not_yet` | too early (job still running, not enough data) | watching at `next_at` (or the next checkpoint / `every`); needs_you if none |
| `stalled` | a check started but never reported within `timeout_min`, or couldn't start at all (its folder is gone, no session could start); server-set. The reason reads "the check never reported" or "the check couldn't start", and the summary starts `Couldn't start the check:` for the second | needs_you |
| `due` | a `you`-mode check came due (server-set) | needs_you |

`max_checks` or `until` running out turns what would be watching into
needs_you with `needs_you_reason: "out of checks"`.

## Check modes

- **agent** (default) — the check is an agent investigation. If the
  follow-up's `session` (where it was made) still exists on this machine and is
  not asleep or offline, the
  check prompt is delivered to that session as a MindFlock message (it has the
  context) — `checking.via: "origin"`. Otherwise (or with
  `prefer_origin: false`) a new session is started in `repo_path`, read-only,
  titled `check-<slug>`, with the check prompt — `checking.via: "new"`. Either
  way the agent answers with the MCP tool `report_check` (or
  `POST /api/followups/{id}/checks`).
- **you** — just a reminder: the follow-up turns needs_you with verdict
  `due`; you look yourself and close it or schedule another check.
- **command** — `command` runs with `sh -c` in `cwd` (default `repo_path`,
  else home), timeout 600 s. Exit 0 → `worked`, else `didnt_work`; the last
  ~4000 characters of output are the evidence, and the summary is the last
  output line: `Passed: …`, `Exit N: …`, or `Timed out after 600 s: …`. A
  `cwd` that no longer exists is `stalled` ("couldn't start"), not
  `didnt_work`.

The check prompt (agent mode) carries: title, question, success criteria,
baseline, how to check, the session/branch/PR/links, every earlier check, the
follow-up id, and the instruction to investigate WITHOUT changing files and
call `report_check(id, verdict, summary, evidence, next_check)` exactly once.

## Data model

Stored in `$MINDFLOCK_FOLLOWUPS_FILE`, else `<config dir>/followups.json`
(`{"followups": [...]}`, atomic writes, one process lock, path through
`home_guard`). Times are epoch seconds (float).

```jsonc
{
  "id": "a1b2c3d4",                 // 8 hex
  "title": "Proxy: halve request rate",          // what you made/changed (≤200)
  "question": "Did errors stay flat while traffic halved?",  // (≤2000)
  "success": "Proxy 4xx rate ≤ last week's, volume ~50%",   // optional (≤2000)
  "baseline": "Last week: 1.2M req/day, 0.8% 4xx",            // optional (≤4000)
  "how": "Grafana dashboard X, panel Y; or `uv run scripts/api_stats.py`", // optional (≤8000)
  "mode": "agent",                  // agent | you | command
  "prefer_origin": true,            // agent mode: ask the origin session first
  "command": "",                    // command mode
  "cwd": "",                        // command mode (default repo_path)
  "session": "api-worker",       // where it was made (optional)
  "repo_path": "/home/…/api-worker",  // where a new check agent runs
  "branch": "", "pr_url": "", "links": [],  // context (≤20 links)
  "tags": [], "priority": "normal", // high | normal | low
  "created_by": "you",              // you | agent | assistant
  "auto_close": true,               // a `worked` verdict closes it outright
                                    // (default true for agent / command, false for you)
  "timeout_min": 180,               // a check with no report by then → stalled
  "schedule": {
    "next_at": 1796600000.0,        // null while checking / needs_you / closed
    "queue": [1796900000.0],        // later fixed checkpoints, ascending
    "every_min": null,              // repeat interval (≥15) after the queue is empty
    "max_checks": null,             // cap on checks made
    "until": null                   // no checks scheduled after this
  },
  "status": "watching",             // watching | checking | needs_you | closed
  "needs_you_reason": "",           // one line, while needs_you
  "checking": null,                 // {since, via: origin|new|command, session}
  "checks": [                       // oldest first
    {"n": 1, "at": 1796600100.0, "by": "agent", "via": "new",
     "session": "check-proxy-dec7", "verdict": "not_yet",
     "summary": "Only 6 h of data since the deploy.",
     "evidence": "…", "next_at": 1796686500.0}
  ],
  "outcome": null,                  // worked | didnt_work | dropped (when closed)
  "outcome_note": "",
  "created_at": 0, "updated_at": 0, "closed_at": null
}
```

When `session` is set and that session exists locally, the server fills
`repo_path` (the repository root, not a throwaway worktree, unless only the
worktree exists), `branch` and `pr_url` from it if they were not given.

## When text

`when` (create, snooze, reopen, update) is natural language, parsed server-side
in local time (`parse_when(text, now) -> list[float]`). Several checkpoints are
separated by `,` `;` or ` then `. Accepted pieces:

- `now`
- `in 30m`, `in 3h`, `in 2d`, `in 1w`, `in 90 minutes`, `in 2 hours`,
  `in 3 days`, `in 2 weeks` (also without `in`: `3h`, `2d`)
- `tonight` (21:00, tomorrow if past), `tomorrow` (09:00), `tomorrow 2pm`,
  `tomorrow at 14:30`, `eod` / `end of day` (17:00, tomorrow if past)
- weekday names / 3-letter forms, optional time: `mon`, `friday 4pm`
  (the next such day, 09:00 default; today counts only if the time is still ahead)
- `next week` (next Monday 09:00)
- a bare time: `9am`, `14:00`, `5:30pm` (today if still ahead, else tomorrow)
- dates: `2026-12-08`, `2026-12-08 14:00`, `2026-12-08T14:00` (09:00 default)

`every` is `30m` / `6h` / `1d` / `1w` (minimum 15 m). Unparseable text is a 400
with the piece that failed. `GET /api/followups/when?text=…` previews.

## REST API (`/api/followups`)

Errors are `{"error": "…"}` with 400 / 404 / 409 (wrong state) / 500.

A check that could never start is refused when it is made, while whoever made
it is still there: `repo_path` / `cwd` are `~`-expanded and must be existing
folders (create and PATCH), and an agent check needs a `repo_path`, or a
`session` that exists here to fill it from (400 otherwise).
Every change emits `addon.followup.changed` (`{reason, id, status}`).

| Method & path | Body | Returns |
|---|---|---|
| `GET /api/followups?closed=0\|1&limit=` | | `{followups, counts: {watching, checking, needs_you, closed, due_24h}}` — open ones ordered needs_you, checking, watching (by next_at); `closed=1` adds closed (newest first) |
| `GET /api/followups/{id}` | | `{followup}` |
| `POST /api/followups` | `title`, `question` (required); `when` (default `tomorrow`), `every`, `max_checks`, `until` (when text), `mode`, `prefer_origin`, `command`, `cwd`, `success`, `baseline`, `how`, `session`, `repo_path`, `branch`, `pr_url`, `links`, `tags`, `priority`, `created_by`, `auto_close`, `timeout_min` | 201 `{followup}` |
| `PATCH /api/followups/{id}` | any create field except `created_by`; `when` replaces the schedule | `{followup}` |
| `DELETE /api/followups/{id}` | | `{ok}` |
| `POST /api/followups/{id}/check-now` | | `{followup}` (409 when closed or already checking) |
| `POST /api/followups/{id}/snooze` | `{when}` | `{followup}` — status watching, next_at = first parsed time, rest queued |
| `POST /api/followups/{id}/close` | `{outcome, note}` | `{followup}` |
| `POST /api/followups/{id}/reopen` | `{when?}` | `{followup}` (default `tomorrow`) |
| `POST /api/followups/{id}/checks` | `{verdict, summary, evidence?, next_check? (when text), by?, session?}` | `{followup}` — records the verdict, applies the state table |
| `GET /api/followups/when?text=&every=` | | `{ok, times: [epoch], labels: [str], every_min}` or `{ok: false, error}` |
| `GET /api/followups/badge` | | `{count, title}` — count = needs_you |

## Events, push and To-do

A follow-up checks a RESULT at clock times. A to-do that should be checked
once something HAPPENS (a PR merges, the merge is live, a time comes) is a
To-do wait instead (`add_todo(when=…)`; docs/web-ui.md "Waits"): the agent
check starts when the event is seen, not on a schedule.

`auto_close` defaults to **true** for mode `agent` and `command`: a check
that reports `worked` closes the follow-up without the person (it shows under
closed with the check's summary and evidence). `didnt_work`, `stalled` and
running out of checks still go to needs_you. Mode `you` ("Just remind me")
never reports `worked` and defaults to false. A row saved before this default
changed keeps the `auto_close: false` it was stored with. A close of this kind
emits `followup.closed_worked` (`data: {id, title, summary, detail}`; no
push), so the activity feed still says it happened.

- `addon.followup.changed` on every change (clients refetch).
- `followup.checking` `{id, title, via, session}` when a check starts.
- `followup.needs_you` `{id, title, verdict, detail}` when one turns needs_you;
  the notify addon's `followup_needs_you` rule (default on) pushes it.
- While needs_you, a To-do item with key `followup:<id>` (kind `needs_you`,
  source `agent` for agent verdicts, `you` otherwise; session = the check
  session or the origin; text `Follow-up: <title> — <verdict in words>`;
  details = question + summary) is open. Leaving needs_you by the person's
  answer (Close, Snooze, an edit, Check now or Remove from their page) closes
  it (`auto_closed`); leaving it any other way (its own next check, an
  agent's `update_followup`, marked `X-MindFlock-Agent`) keeps it open,
  marked `agent_done` ("the agent thinks this is done") for the person to
  confirm. Checking it off in the To-do list does NOT close the
  follow-up — its card in the To-do window is where you decide.

## MCP tools

`add_followup`, `list_followups`, `update_followup`, `report_check` — see
docs/mcp.md. The server instructions tell agents: started something whose
result only shows later (training/eval, long test, deploy, infra/config
change, perf fix)? `add_followup` with the question, the baseline you can see
now, how to measure, and when.

## UI

The follow-ups live in the **To-do window** (one window and one sidebar bar
for both; docs/web-ui.md "To-do"). The `followup` addon serves the API and runs
the checks but has no window, bar or module of its own; the To-do extension
mounts the views in `backend/web/static/extensions/followup/` (`view.js` in
its embedded mode, `add.js` as its `followup-add` dialog, `style.css` through
an `@import` in the To-do stylesheet). In the window:

- **Needs you** holds the follow-up cards first (verdict, question, latest
  summary, evidence, It worked / Didn't work / Check again / Drop), then the
  to-dos that need you. The follow-up's own `followup:<id>` To-do item is not
  listed beside its card (it still counts in the bar's badge).
- **Follow-ups**, under the to-dos: the state in words (*1 needs you · 3
  watching, next check in 29 min*), **Follow up…**, then *Checking now* and
  *Watching*. With none open it says what a follow-up is for.
- **History** lists **Closed follow-ups** after the finished to-dos, each with
  Reopen.
- The window's filter filters the follow-ups too (every word, across title,
  question, session, branch and the last check's summary).
- **Follow up…** (beside **Details…** under the add box, and in the section's
  head) opens Add, with a live when-text preview and quick chips. The command
  palette keeps the names: *Follow-ups: Open* (`todo.followups`, the window
  scrolled to the section), *Follow-ups: Add one* (`todo.followup-add`),
  *Follow-ups: Follow up on this session* (`todo.followup-session`, Add
  prefilled from the focused session).

When "An agent investigates" is picked and no session came with the dialog,
Add asks where the agent should look: a session (the one in view preselected;
`check-*` sessions are left out) or a folder. A card whose last check stalled
leads with **Check again** instead of It worked / Didn't work.

Several follow-ups (and to-dos) can be selected and deleted at once:
Shift+click / Ctrl+click, see docs/web-ui.md "To-do". Deleting a follow-up
removes it (`DELETE /api/followups/{id}`), unlike Drop, which closes it.

## Limits

- Checks run on this machine. A follow-up whose session lives on another
  device can't be checked there: give it a local `repo_path`, or use
  "Just remind me".
- An agent with no MindFlock MCP tools reports by POSTing to
  `/api/followups/<id>/checks`, as its check prompt tells it. A check agent
  that does neither is `stalled` after `timeout_min`.
- "Read-only" is an instruction in the check prompt, not a sandbox. A check
  session runs with the provider's usual permissions.
- The scheduler ticks every 20 s while the server runs. A check that comes
  due while the server is down runs on the first tick after it starts.
