# To-do: one place for what waits on you, and for checking work

Owner ask (2026-12-08): "think about the todo system as a whole … make the user
very capable of checking on their own work or the work of agents … todo might
make more sense as a top bar next to intake." Decisions the owner approved:
build all four phases; Needs you leaves the bell (the bell becomes a feed);
Ready-to-check cards only for work with commits that haven't shipped.

Mockup the owner saw: the To-do dialog — left a list in four groups, right the
selected item's check card, a verdict bar at the bottom.

## The model

- **Intake** = work coming in (tickets, PRs, issues → sessions).
- **To-do** = work coming back to you. A top-bar item right after Intake.
- **The bell** = what happened (a feed). It no longer has a Needs you section;
  its badge counts only the unread feed items that need you
  (`lib/notifClass`); the rest is listed, dimmed, never counted.

To-do's badge is **one** count: **red** = what needs you now (agents blocked
on you + your own to-dos that need you); with none, the work ready to check as
a quiet outlined count; nothing, no count. The breakdown (*3 need you · 5 to
check · 12 open*) is its tooltip and the dialog head's.

## The To-do dialog (top bar → To-do, `openDialogFor("todo")`, key `t`)

A wide dialog like Intake/Schedule. Left: the list. Right: the selected item's
detail (a check card, or the to-do's own detail). Header: title, a one-line
intro, **History**, **Pin as pane** (opens the old grid pane instead and
remembers it), **Close**.

Groups, in order (a group with nothing in it is not drawn):

1. **Blocking an agent** — `needsYouRows` (frontend/src/lib/needsYou.ts) of the
   kinds `asking`, `approval`, `wait_for_me`, `halted`, `plan`. Each row's
   primary action runs in the row (the same actions the bell's Needs-you rows
   have today: Answer/open, Approve, Done, Retry/Skip, Go). Ticking does the
   real thing. `broken`, `checks`, `behaviors`, `ready` rows stay on the
   sessions (chips, Sky) and are not To-do items.
2. **Ready to check** — check cards (below), from `GET /api/todo/review`.
3. **Your list** — the To-do extension's items (person- or agent-added), each
   with "Have an agent check" (v0.15.3). Rendered by the extension's `list`
   surface mounted inside the dialog with `ctx.embedded = true`.
4. **Watching** — follow-ups (already part of the extension's list).

## Dedupe (one item per thing)

The server stops copying needs-you things into the To-do store
(`backend/web/addons/todo/auto.py`): no more To-do items for a route at a
Wait for me stop, for Verify steps waiting on you, or for team-run
escalations — the Blocking group shows the real thing. Existing auto items of
those kinds are closed by the reconcile pass (`auto_closed`). Follow-up
needs_you mirrors stop counting in the badge. Agent-added to-dos are kept.

`GET /api/todo/badge` keeps its shape and adds `{needs_you, open, ready}`:
`needs_you` = open to-dos of kind needs_you/manual_test, `open` = all open,
`ready` = open check cards. The top bar's one count is computed in the
frontend (`lib/todoHub` `todoTally`): the Blocking rows of `needsYouRows` +
`needs_you` from the badge, else `ready`.

## Check cards ("Ready to check")

A card per **top-level session** (no parent) whose branch has commits not on
its base branch and not merged, once its agent is idle (turn ended) — and per
explicit `report_result` from a top-level session. Workers report to their
parent, never here. A card closes when its branch is merged/pushed by a
"Looks good", when the session closes with nothing unshipped, or when the
person dismisses it.

### `GET /api/todo/review` → `{cards: Card[]}`

```
Card = {
  id: string,                 // "rv_<session>" stable per session+branch
  session: string, title: string,   // title = the task headline
  branch: string, base: string,
  ahead: number,              // commits not on base
  diff: {files: number, added: number, removed: number},
  pr: {number, url, state} | null,
  finished_at: number,        // epoch s, the turn that made it ready
  claims: Claim[],            // what the agent says it did
  steps: Step[],              // "check it yourself"
  verdict: {state: "open"|"looks_good"|"sent_back"|"dismissed", at, note} ,
  check: {session, state} | null   // an independent agent check in flight/done
}
Claim = {text, evidence: {result: "pass"|"fail"|"none", how, by: "agent"|"independent"|"you", at, link?, output?} }
Step  = {text, expect, result: "works"|"doesnt"|null}
```

Claims/steps come from, in order: the session's `report_result` (new optional
args below), its Verify plan for that branch (steps + evidence:
`backend/web/core/test_plans.py`), else one claim = its last turn's summary
with `evidence.result = "none"`.

### MCP

- `report_result` from a **top-level** session (today an error: "no parent")
  now files/refreshes its card instead. New optional args on report_result
  (both worker and top-level): `claims: [{text, evidence?, how?, link?}]`,
  `how_to_check: [{text, expect}]`. A claim without evidence shows as
  "claim only".
- `add_todo` gains optional `steps: [{text, expect}]`, `branch`, `pr_url`.
- The MindFlock MCP instructions tell agents: back every claim with evidence;
  write how_to_check for anything only a person can verify.

### Actions

- `POST /api/todo/review/{id}/step {index, result}` — Works / Doesn't on a step.
- `POST /api/todo/review/{id}/verdict {verdict: "looks_good"|"send_back"|"dismiss", note?}`
  - looks_good: carries the work as far as the session's Fast-track
    (autopilot level) says, else marks it reviewed; never merges unless the
    autopilot level is merge.
  - send_back: a MindFlock note to the session with the note + the failed
    steps/claims.
- `POST /api/todo/review/{id}/check` — an independent agent re-checks every
  claim on a clean checkout of the branch (reuses `todo/check.py`'s session
  start); its findings fill `evidence` with `by: "independent"`.
- Events: `todo.review` (card added/changed) — the dialog and badge refresh on it.

## Phone (/m)

The phone home gets a **Ready to check** group after Needs you (cards: title,
diff, claims-with-proof count, Looks good / Send back / Have an agent check);
Needs you stays as is (it already mirrors `NEEDS_YOU_KINDS`). The To-do group
stays, minus the auto copies.

## Not doing

No new evidence storage beyond the card file; no changes to Verify's own UI;
the Sky strip stays.
