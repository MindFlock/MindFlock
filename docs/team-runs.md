# Team runs and their routes

"Work on these tickets together, 3 at a time, PR each." A **team run** takes a few ticket IDs and task lines, starts one session
per item, keeps at most N running with the rest queued, ships each
one **as far as** you chose, and surfaces only what needs you. The server
does the plumbing — spawning, queueing, retries, nudges, restart safety —
deterministically; an agent only does the work.

- [Routes: Commit, Push, Open a PR, Merge when green](#routes-commit-push-open-a-pr-merge-when-green)
- [Starting a team run](#starting-a-team-run)
- [What the server does on its own](#what-the-server-does-on-its-own)
- [What needs you](#what-needs-you)
- [Restarts](#restarts)
- [Limits, budgets, duplicate sessions](#limits-budgets-duplicate-sessions)
- [Notifications](#notifications)
- [One PR for all](#one-pr-for-all)
- [Splitting one task](#splitting-one-task)
- [Where it lives](#where-it-lives)

## Routes: Commit, Push, Open a PR, Merge when green

In 1.0 these are four built-in routes in the route picker, with **Just the
agent** as Off (docs/flights.md "The four lane routes"); 0.x called the
choice **Goes as far as**, the name the rest of this page still uses. It is your answer to "when it's done, what then?" — the one
name every screen uses (the session's route, the New and Commit dialogs,
Settings, Incoming work); it IS the last ship stop of the session's route. The API
calls its target a `lane` (`POST /api/instances/{t}/lane`, the row's `lane`,
the MCP's `lane` parameters); this page says Goes as far as and keeps `lane`
only where it names a field.

| On screen | `lane` | MindFlock, once the agent is done |
|---|---|---|
| Agent only | `leave` | Nothing. The work stays in the tree for you. |
| Commit | `commit` | Commits it, with a message written from the diff. |
| Push | `push` | Commits and pushes the branch. |
| Open PR | `pr` | Commits, pushes and opens a pull request. |
| Merge when green | `merge` | …and merges it once CI is green. |

Plus **Ask me before it ships**: the session stops one rung short of its first
outward step (a Commit target before the commit, the others before the push)
and waits in the bell (🔔 → **Needs you**); approving it (`POST /ship-now`) ships it at once. A
Commit target that parks for approval has its message written from the diff
right then: the card shows the exact message, and approving it unedited
commits exactly that text. The card's size is what will be committed.

Goes as far as is **one engine** — the same record whichever
control set it, with its guards intact: the
30 s idle dwell, proof the agent worked, the usage-limit freeze, the
pre-commit retry allow-list, the push gate's check, CI before a merge. One
driver per session, whoever asked. `POST /api/instances/{t}/lane` sets one on
any session (`/fast-track` is its alias, and never drops an "ask first"
someone chose); every row carries `lane: {target, ask_first, owner, by}` —
`by` is who chose it (`user`, or `agent:<title>` for an agent's
`set_autopilot`).

When a run stops on something the agent can fix, the stop's detail carries
`fix` (`precommit`, `check`, `ci` or `conflict`), and the driver posts the
agent a one-line mailbox note (`kind: "note"`) saying what failed and where
to look (`repository.fasttrack_failure_notes`, on by default). The run does
**not** halt: it hands the failure back (`fixing` on the record, the `note`
says what it waits on), waits until the agent has worked the fix and settled
idle for 30 s, and then picks the ladder up from wherever git is — the
agent's own commit goes on to the push and PR, an uncommitted fix is
re-committed, a stale check is re-run. A fix turn that moved nothing (same
HEAD, clean tree) halts with the original reason and the note `The agent was
told what failed but changed nothing.`; after `MAX_FIX_ROUNDS` (2) hand-offs
the next fixable stop is told and halts as before. A team run's members never
get a note: their run sends its own fix prompt (below), so they are not told
twice, and they halt.

**Nothing ships beyond what you chose for that session or team run:**

- A session with Goes as far as past Agent only gets its own worktree (the New dialog never
  creates it in place — choosing "Work directly in this folder" there turns
  Goes as far as Agent only), and a Goes as far as on an in-place session whose folder another
  session shares is refused (409 `shared_with`): it would commit every
  sharer's work as one.
- A copy session on the same branch shows the target of the session that
  drives it (`owner`) and is never armed: `/lane`, `/fast-track` and
  `/ship-now` answer **409** on it (naming the driver; Off — `leave` — is
  always allowed).
- `POST /ship-now` (the bell's approval) ships the Goes as far as the session's own
  record holds — never the Settings Goes as far as default: a session with no
  Goes as far as of its own is refused (409).
- A team run's **lead** ships once, through the team run's release, and a
  **one-for-all member**'s work is the team run's one PR: neither takes a
  Goes as far as of its own (409; the Route tab greys its routes and says so). A **paused** team run's member cannot be
  shipped now; a Goes as far as set on it while paused is recorded and armed on resume.
- A Goes as far as (and "ask first") you set on a member of an each-their-own team run is
  recorded on the task (`task.lane`, `task.ask_first`): every re-arm — a fix
  after a failed hook, a resume, a retry — keeps it.
- An agent (MCP) never raises a Goes as far as you set, never lifts your "ask first",
  never ships a team run's member or lead, and never releases or resumes a
  team run you started (see [mcp.md](mcp.md)).

## Starting a team run

From your own Claude (the MindFlock MCP): `start_team_run(items=["PAY-412",
"PAY-415", "Per-user rate limit on /webhooks"], lane="pr", concurrency=3)`,
then `wait_for_run(until="needs_you")`. See [mcp.md](mcp.md#start_team_run).

Over HTTP (batches only — Incoming work's Start together, MCP `start_team_run`; New's
typed box is never parsed into a list): `POST /api/runs/preview {text}` parses (one thing per line; a line
of only ticket IDs is that many tickets), resolves each ticket against the
Incoming work (formerly Intake) ticket list and then each configured source, and says which items
already have a session. A ticket that resolves nowhere is an error on its row
— never silently turned into a task. `POST /api/runs` starts it. See
[web-api.md](web-api.md#team-runs).

- **Tickets** start exactly like Incoming work's Begin work (`ticket_start.launch`):
  a provisioned session on the ticket's own branch, its source's agent CLI.
  They are **reserved** in the ingestion ledger when they are *queued*
  (`in_flight`, tagged `reserved_by: "run:<id>"`), so the pipeline never also
  picks one up. A reservation is handed back — exactly that one entry, never
  the ticket's history — on every path that drops a queued ticket: cancel,
  skip, a create that kept failing, a team run whose lead could not be created
  or was removed. A ticket the pipeline (or another team run) is already
  starting is left out with a warning; one that is started elsewhere while
  queued is skipped, never armed with the team run's Goes as far as. The pipeline's
  startup reaper keeps a live team run's reservations and hands back a gone
  team run's.
- **Task lines** start like the New dialog (`session_create.create`): a
  worktree of `repo_path`, titled from the line ("per-user-rate-limit-webhooks")
  — never a title whose branch a closed session left behind (it would start
  on, and ship, those old commits).
- A ticket or title **that already has a session is adopted**, not restarted.
- Every prompt ends with a short server-owned brief: do only this task, stop
  when it is done and tested, don't push or open PRs yourself — MindFlock does
  that per its Goes as far as.

The sessions are **MindFlock's**, not the calling agent's: no parent, not in
its managed set, so an orchestrator cannot steer, close or delete what the run owns.

## What the server does on its own

A loop (`core/team_run_driver.py`, every 5 s or right after a change) re-derives
every task from what is really there and moves it along:

```
queued ─start─▶ starting ─row seen─▶ working ─autopilot acting─▶ shipping ─lane reached─▶ shipped
starting ─create failed─▶ queued after 30 s, 60 s ─▶ failed
working ─dialog─▶ needs_you(prompt) ─answered─▶ working
working ─idle with proof of work, no progress 10 min─▶ nudge ×2 ─▶ needs_you(stuck)
shipping ─hook failed─▶ fix prompt + re-arm ×2 ─▶ needs_you(ship_halted)
any ─you deleted the session─▶ cancelled (never re-created)
one for all: committed ─▶ integrating ─merged (ancestry)─▶ integrated
             integrating ─conflict─▶ the lead resolves | needs_you(conflict)
```

The record keeps **facts and intent** — reserved titles, the incarnation
(the session's `created_at` when the run started it), attempt and nudge
counts, PR urls, terminal states — never a position in a chain. That is what
makes first start and resume-after-restart one code path (the Goes as far as engine's
rule).

- **Concurrency.** Active = starting, working, needs you, shipping. A task
  that needs you holds its slot on purpose: it keeps parallel prompts down
  while you are away. *Start now* jumps the cap once.
- **Nudges** go through the prompt queue (which never types into a dialog):
  *"If you're done, make sure tests pass and stop; if you're stuck, say
  what's blocking you in one line."* Only after the agent's work was
  corroborated in this incarnation (`agent_state.worked_at` — a CPU blip
  never stamps it), 10 minutes idle with no new diff, commit or report, and
  each nudge actually delivered.
- **A failed commit** (a hook, a check) is handed back to the agent once per
  attempt, twice: *"MindFlock's commit failed at `mypy`: …. Fix it, keep the
  change scoped to this task, then stop."* — then its Goes as far as is re-armed. What
  only a person can fix (no origin, on the base branch, a red zone, no GitHub
  credentials, a rejected push) escalates at once. A commit that died on git's own
  `index.lock` (another git process held it for a moment) is not a hook
  failure: Goes as far as retries it, and only a lock that never clears
  escalates. A message you edited on the approval card survives every re-arm
  (a fix, a resume, a retry); the task line is only a placeholder, replaced at
  commit time by a message written from the diff — and never previewed as the
  message (nor is a subject a model wrote for an earlier commit). A pause keeps
  an edited message on the task and the resume commits it as written. Red CI
  on a Merge target is *shipped, not merged*.
- **The agent never answers a permission prompt for you.** Neither does the
  run.

## What needs you

Everything that does lands in the bell's **Needs you** list — one
badge, one list (the `waiting` group of `GET /api/outbox`, merged with the
per-session attention rows): the sessions on a dialog (any session, grouped
or not), ask-first sessions waiting for your go (with the commit message and
diff stat, editable before you approve), and a team run's escalations — stuck
after two nudges, hooks failed twice, a session gone after a restart, a
create that failed after retries, the budget spent — each with its next
action (Retry, Retry fresh, Skip, Open, Raise budget).

There is no separate log beside it. A team run's own controls live on its rail
header's ⋯ menu: its queued lines (Start now / Take out of run), Pause, Add lines,
Cancel, and once it has finished **Copy summary** (the team run's summary as
Markdown). A split or one-for-all team run has no header (it is a family under
its lead): its lead's Team run tab carries Start now / Take out of run on a queued piece
and, once it has finished, **Copy summary**. What is shipping shows on each
row's status line.

Controls (routes, or `control_run` from the MCP): **Pause** (nothing new starts,
merges or ships — not even a session whose create was already under way, nor
in the pass the budget is crossed; a releasing lead is disarmed and the team run
goes back to "ready to release"; agents keep working; resume re-arms exactly
what it held, never a member already merging back), **Cancel** (stop starting
and shipping; sessions and branches stay), **Retry** (only the task's own
session — a title an unrelated session took is refused, use Retry fresh;
fresh: a new `-2` title on a new branch, the old one kept and its Goes as far as
disarmed so it ships nothing; a vanished one-for-all member's committed
branch is merged back rather than forked around), **Start now**, **Skip** (a
running task is detached: its session keeps running and keeps its Goes as far as),
**Add lines** (to a one-for-all team run they fork off the lead; refused while
its plan is pending or its release running; a checking or ready team run goes
back to running so the release never ships without them), **Adopt** a live
session.

## Restarts

On boot the driver reconciles every run once, **silently** — what was already
standing is not re-announced; what the reconcile itself finds (a member gone
after the restart) is said once, after the boot quiet window:

| Stored | Observed | Result |
|---|---|---|
| starting / working / shipping | its row, same `created_at` | carries on (the Goes as far as record carries on by itself) |
| any | the title, a different `created_at` | needs you — "the title is used by another session"; never adopted silently |
| starting | no row, a provisioning row | waits |
| starting / working | no row, the branch exists | needs you — Re-create it on the existing branch (no double spawn) |
| starting | no row, no branch | retries the create (with backoff) |

A lease file per run means a second server (the desktop app plus a CLI
server) only reads it. The lease records its process: a restarted server
takes over a dead process's lease at once (and the old one hands its leases
back on shutdown), so the boot reconcile always runs; the run store's lock is
a file lock too, so two servers never both claim a run or lose each other's
updates.

## Limits, budgets, duplicate sessions

- **Usage limits.** While a member is limited, the team run starts nothing new on
  that CLI (`waiting_for_usage`); the stuck clock stops. The existing resume
  watcher brings members back.
- **Memory.** While the [memory guard](session-engine.md#memory-guard) reads
  low or critical, the team run starts no queued task (one marked `start_now`
  still starts) and sets `waiting_for_memory` (persisted, in the run DTO), which
  shows a *memory* badge on its rail header. Tasks stay queued and start once
  the reading recovers. The run's own members are exempt from the spawn 409.
- **Budget.** When the members' summed cost reaches `budget_usd` the team run
  pauses and asks once ("Raise to $N" = resume with a new budget).
  Per-session budgets still hold Goes as far as as before.
- **Duplicate sessions** (`foo` + `foo-copy`) share one branch: ownership is
  keyed on `(repo, branch)`. Adopting a branch another team run owns is refused;
  the copy shows the owner's Goes as far as and is never armed; `GET /api/outbox` and
  the bell list the branch once.

## Notifications

One emitter (the driver) feeds every channel at once. `run.needs_you` fires
once per (run, task, reason, incarnation) — persisted, so a restart never
repeats one — and only for escalations the team run originated: a dialog is
already announced by `needs_input`, an approval is something you asked for.
Each carries its announce `key` (a team run's ask is keyed per round: a plan's
second round, a new release head, a later check failure, a second budget
pause), which the bell dedupes on.
`run.finished` fires once per team run, after the boot quiet window even if it
finished while the server was down, and says what the team run did — a
one-for-all team run "one PR opened", "its branch was pushed; the PR was not
opened", or "N merged into one branch, nothing pushed", never "N PRs". Its
`left_out` lists the tasks that did not run to the end (`["1 skipped", "2
cancelled"]`); the app says them, and such a finish is not shown green. Rules: `run_needs_you` and
`run_finished` (on), `run_task_shipped` (off). In the web UI a `run.needs_you`
toast opens the lead's Thread when the team run has a lead and the bell
otherwise; a `run.finished` toast reveals the team run's header on the rail
(scrolled into view and pulsed once), and for a team run with no header (a split
or one-for-all team run, a team run of one) opens its lead's Thread, else a member
row still open.

## One PR for all

Pick **PRs: One for all** (`policy.grouping: "together"`) and the lines are
worked on in parallel but ship as **one** branch and one PR:

1. MindFlock first starts the team run's **lead**: a session of its own
   (`<group>-lead`, a worktree of the repository) whose branch everything
   merges into and whose agent is there to resolve conflicts. Every line then
   starts as a **worker of the lead** — `parent` = lead, cut from the lead's
   current commit (`base_ref`), its diff measured against the lead's branch —
   so the rail draws the team run as one family, and each worker's
   `report_result` lands in the lead's Thread.
2. A member's Goes as far as is always **Commit**, whatever the team run's: its brief asks
   it to commit on its branch and report "done" with a `Tests:` line — but a
   member that committed and then sat idle for a minute on a clean tree is
   done whether or not it reported (its armed record mutes the turn-end
   event, so the server checks its commits beyond its base itself). So a
   one-for-all team run's Goes as far as is never `leave` (refused: it would commit
   unasked) and its "ask me first" is the team run's release, which asks. Done is
   a done report (or a turn that ended) on a clean tree with commits beyond
   its base — or Goes as far as finishing the commit for it.
3. Done members join the **merge queue**: one at a time, oldest first, and
   only while the lead is idle (or its CLI exited — a merge is plain git),
   its tracked tree clean, no merge or rebase half-done, and on the team run's
   branch. That branch is **pinned** when the lead is created: a lead that
   checks out something else (or detaches) is not followed — merges,
   ancestry, new members and the release all stay on the team run's branch.
   The server runs `git merge --no-ff` in the lead's worktree
   (`core/git_merge.py`) and marks the member **merged back** only once its
   branch head is in the team run's branch history — ancestry, never anyone's
   word. A merge the server itself left half-done (it died mid-merge) is
   unwound on the next pass.
4. A **conflict** is aborted (the lead's tree is left exactly as it was) and
   handed to the lead as a message naming the files and the task id; the
   queue waits. The lead merges it itself, resolves, commits and calls
   `report_integrated` (accepted only from the lead, for a member waiting to
   merge that has commits of its own — or MindFlock simply notices the
   merge). Two hand-offs that end with the lead idle and nothing merged, a
   conflict in a red-zone file, or a lead blocked for 10 minutes (a dirty
   tree, a MERGE_HEAD it left and stopped on, a rebase, the wrong branch, its
   agent offline with a conflict to resolve) → **needs you**; Retry puts it
   back in the queue. A lead that is gone (lost, not removed — removing it
   cancels the team run) for 10 minutes is a team-run-level ask with *Cancel the
   team run*.
5. Everything merged → the **check** runs on the merged branch (the repo's
   `.mindflock.toml` `check_command`; with none the card says so). A pass is
   credited only to the commit the check started on: a commit landing during
   (or after) it runs the check again. A failure
   goes back to the lead twice ("make the suite pass, commit, stop"), then to
   you (the bell → Run the check again).
6. **Release** — the ONE outward step, and yours: the lead's Thread shows the
   ship card (title, base ← branch with the diff, "one commit per piece, kept
   as written + N conflict fixes by the lead", the body). Its buttons follow
   the team run's Goes as far as: **Open the PR** never merges (only the explicit **merge
   when checks pass** does — the primary on a merge team run, next to *Open the
   PR only*), and a push team run's button pushes the branch. The release ships
   exactly what the card and the check showed: it is refused while the lead
   is mid-turn, has uncommitted or half-merged work, sits on another branch,
   or the team run is paused; a HEAD that moved since the check sends the team run
   back to checking. It arms the lead's Goes as far as,
   with a server-built title (the team run's name, then what each member did)
   and a body with a section per member — what changed (its report), its
   paths, its commits, the tests it ran — plus the conflict fixes and the
   check. No `gh` and no token: the branch is pushed and the card links
   GitHub's prefilled compare page (a non-GitHub origin has none: the card
   offers Copy title / Copy body); the lead's record is finished, not
   left as a red ✗. A lead whose `origin` is a **folder on this machine** (a
   provisioned workspace cloned from a checkout that has no forge remote of
   its own) can only push there: the card says so before the click, offers
   one button (*Push to the local folder*), the release arms `push` whatever
   the Goes as far as, and it ends in a hand-off naming the folder — "pushed
   `<branch>` to `<folder>`, a folder on this machine, not GitHub, so no PR
   was opened" — with Copy title / Copy body, never a PR it did not open
   (`release.local_origin`). The PR title is built from whole words — never a cut
   name or a literal "…". A team run whose Goes as far as is `leave` or `commit`
   ends right after the check — the merged branch is the result, nothing is
   pushed. `policy.release: "auto"` (API only) releases without the click.

The lead's rail chip reads **`→ PR?`** while the release needs you, and the
bell lists it under Needs you.

## Splitting one task

Tick **Auto-split into up to N sessions if it's worth it** on New's form (off by
default; N defaults to 3 and ranges from 2 to `MINDFLOCK_MAX_CHILDREN`,
default 8), or pick *Split
into parallel pieces…* on a session — that session becomes the lead — and the
team run is a one-for-all team run whose lines come from the lead's plan. New's
Prompt is the whole task however many lines it holds: line breaks never split
anything, the lead does.

New's split is **optional** (`POST /api/runs` with `split_optional: true,
max_pieces: N`). Its lead is named for the work, not `-lead`, because it may
stay the only session: its brief says to decide first, and
`propose_run_plan(run_id, pieces=[], why)` means *no split*. The team run then
**dissolves** — the run is removed, the lead is an ordinary session doing the
task itself, armed with the team run's Goes as far as (asking before a push, PR or
merge, as the team run's release would have), and the UI toasts "*<session>*
didn't split it — it's doing the task itself". A team run with Goes as far as `leave`
arms nothing, a `commit` Goes as far as never asks first, an adopted lead (`lead:` over
HTTP) keeps whatever Goes as far as it had, and if arming fails the session is
simply left unarmed. *Split into parallel pieces…* on a session is not
optional: there, `pieces=[]` is refused like any plan with
fewer than two pieces.

1. The lead gets the task plus a server-owned brief: read the code, commit
   shared groundwork, and **propose** 2–N pieces (N: the user's cap, else
   `MINDFLOCK_MAX_CHILDREN`, 8) with
   `propose_run_plan(run_id, pieces=[{title, prompt, paths}], why)` — never
   spawn sessions. The team run waits in `planning`. A lead on its trunk is
   told to commit nothing there (shared groundwork goes into a piece).
2. The server **validates** the plan against the lead worktree's
   `git ls-files` and red zones: no two pieces may share a file (nor a new
   literal path one names and the other's globs cover, nor two globs that
   can match one new path), a piece may not sit
   wholly in a red zone, at most N pieces (the user's cap, else
   `MINDFLOCK_MAX_CHILDREN`). Problems go
   back to the lead to fix (`422`); a good plan is `plan_ready`.
3. **You approve** — one click on the plan card in the lead's Thread (each
   piece with its prompt and an `only here:` chip; Edit is inline), or
   **Start N workers** in the bell (separate worktrees). The card asks **where the
   pieces run** — one short line each:
   - **In separate worktrees (merge back)** — the default. Each piece in its
     own worktree, merged back into the lead's branch; conflicts go to the
     lead.
   - **In this folder (no merge)** — each piece an extra agent in the lead's
     own folder; MindFlock commits each piece's paths when it is done. No
     worktree to set up, nothing to merge; no per-piece undo.

   *Ask for a different split* sends it back with your note. Approval
   refuses a lead with uncommitted changes: the pieces start from its last
   commit (and, in its folder, they would mix with them).
4. The server starts every piece at once as a worker of the lead and
   **fences** each to its paths — worktree green zones ("edit only here"),
   the red/green-zone guard enforcing them; tests and lockfiles stay
   writable, red always wins. The fence lands just after the worker starts,
   so nothing it changed before is exempted (those are breaches); a piece
   none of whose paths could be fenced stops shipping and needs you.
   *Split into parallel pieces…* on a session turns that session's own
   Goes as far as turned off: the team run ships it once, at the release (a session that
   only plans — in place, or on its trunk — keeps its own until you pick
   "in this folder"; split into separate worktrees, it is never touched).
5. From there it is the one-for-all path above: committed, merged back one at
   a time, conflicts to the lead, the check, and your release.

### Any session can split

*Split into parallel pieces…* works on every session in a git folder — also
one that **works directly in its folder** (in place, your own checkout) or
sits on its **base/trunk branch** (`main`, say). Such a session plans the
split like any lead; what happens at approval depends on where the pieces
run:

- **Separate worktrees.** Merging the pieces into your checkout (or onto
  `main`) is exactly what a split must not do, so MindFlock starts a **new
  lead** for them: `<session>-split` (numbered when taken), a plain worktree
  of the same repository on a fresh branch (`<branch prefix><session>-split`)
  cut from the original session's **last commit**, with the integration
  brief. The team run continues on it — the pieces fork from it and merge back into
  it, its branch is the one PR — and it is a normal session in the rail, in
  the team run. The original session keeps running and is **never** merged
  into, switched or pushed: its branch, HEAD, index, worktree and
  uncommitted files stay exactly as they were (`run.origin` records it).
  Its uncommitted tracked changes would not be in the split, so approval
  refuses them first: "commit them first" (409 `origin_dirty`). Its own
  Goes as far as is left alone (it was never the team run's lead).
- **In this folder.** The session itself is the lead and the pieces work in
  its folder. That folder must be on its **own** branch: on `main` (any
  trunk, or detached) the card offers **Start a branch here first** —
  `git switch -c <branch prefix><session>-split` in that folder, only on
  your click (`POST /api/runs/{id}/lead/branch`; uncommitted changes come
  along) — or separate worktrees. MindFlock never commits to a trunk on its
  own (409 `trunk`).

### In this folder (no merge)

`mode: "same_folder"` on the approval (`run.mode`). Every piece is an extra
agent session **in the lead's own folder** (in place, like a copy session,
`parent` = the lead) — no worktree, no branch, no merge:

- **Fenced per session.** A worktree's green zones fence *every* session in
  it (the guard file is per folder), which would let each piece edit every
  other piece's paths. So each piece gets its own fence instead: the zone
  store keeps `worktrees[<folder>].sessions[<tmux session>]`, the folder's
  guard file carries them as `sessions`, and the guard hook — which already
  resolves the session that fired it from its own pane (`tmux display -t
  $TMUX_PANE`, never the focused window) — uses its own entry as its green
  scope: only its paths are writable (no test or lockfile companions in a
  shared folder), and `git add / commit / stash / reset / switch / merge /
  rebase / cherry-pick / revert / am / push` are refused ("MindFlock commits
  exactly your paths"). The other pieces' paths are *siblings*: the
  git-status backstop never blames a piece for a file another piece is
  writing at the same moment. The lead (and any session of yours) has no
  entry and is not fenced. A CLI without the guard hook gets the brief only
  — the post-hoc checks below still hold.
- **MindFlock commits, one piece at a time.** A piece is done on its own
  "done" report, or idle a quiet minute after a turn that ended — with
  changes under its paths. Then, under a per-folder lock and one piece per
  pass, MindFlock commits **exactly** that piece's changed paths: a temporary
  index read from HEAD takes them, `write-tree` / `commit-tree` make the
  commit, and `update-ref HEAD <new> <old>` moves the branch only if HEAD
  did not move meanwhile. The working tree is never touched, the other
  pieces' edits (staged or not) stay where they are, and **no commit hook
  runs** — a hook that stashes "unstaged" changes would pull the other
  pieces' work out from under them mid-turn; the team run's check
  (`check_command`) runs on the whole branch before the release. One commit
  per piece: its subject is the piece's report, its body names the paths,
  and its trailer `MindFlock-Piece: <run>/<task>` is how MindFlock knows the
  piece is committed — from the branch's history, after a restart too.
- **A piece that commits by itself** (against its brief, e.g. a CLI with no
  guard hook): a commit whose files are all that piece's is kept as its
  commit; one that mixes pieces' files (or adds files no piece owns) cannot
  be split per piece — every piece in it needs you ("keep it as it is
  (Retry) or undo it"). A "done" with nothing under its paths is said, never
  committed empty.
- **Changes no piece owns** (a file outside every piece's paths that was not
  already dirty at approval) are never put in a piece's commit: the team run
  says so once (a `stray` item in the bell). The release waits while the folder holds
  **any** change — tracked or untracked, stray or there since before the
  split: the lead's Goes as far as commits everything in its folder before it pushes,
  and a person's scratch never ships with the pieces. Commit it elsewhere,
  discard it or `.gitignore` it, then release.
- **Release** = the lead's branch, one PR (one commit per piece), exactly as
  above. **No per-piece undo**: the pieces share one branch with no merge
  commit to revert as a unit — undo a piece by reverting its commit by hand.
  Two pieces touching one file cannot happen (the plan's disjoint-paths rule).

**The lead's repository is its worktree's**, never its `Path`. A ticket
session (the ingestion pipeline, Incoming work *Begin work*) is created with
`path="."` — its `Path` is the server's cwd — and its worktree is a
provisioned one. So the pieces' repository is read from the lead's worktree
(`git rev-parse --git-common-dir`, `git_merge.repo_of`): MindFlock's
`_base_<repo>` clone for a worktree-strategy lead, the lead's own clone for a
clone-strategy one, the picked repo for a plain session. The pieces are plain
worktrees of that repository, cut at the lead's HEAD, and merge back into the
lead's own branch — a ticket lead stays on `feature/sc-<id>/…` and keeps its
ticket-ledger entry. Branch-taken probes, the team run's `repo_root`, and a
one-for-all ticket line's same-repository check (which also accepts the base
clone's origin, clone source and `_base_`-less name) all use it; a piece's
rail row names the repository, not the `_base_` folder.

A lead whose launch lost its MindFlock tools (after a restart) cannot propose:
its Team run tab says "Restart the lead to give it the MindFlock tools".

## Where it lives

| What | Where |
|---|---|
| Goes as far as | `backend/web/core/lanes.py`; routes `/lane`, `/ship-now`, `/fast-track` |
| Run record + planner (pure) | `backend/web/core/team_runs.py` |
| Driver, reconcile, operations | `backend/web/core/team_run_driver.py` (loop registered in the lifespan, off under pytest) |
| Waiting list (`GET /api/outbox`) | `backend/web/core/outbox.py` |
| Starting sessions | `backend/web/core/ticket_start.py` (`launch`), `backend/web/core/session_create.py` |
| Merge-back / same-folder commits | `backend/web/core/git_merge.py` (merge, ancestry, subjects, diff stat; `commit_paths`, `changed_paths`, `commits_since`) |
| Per-session fences | `backend/config/red_zones.py` (`set_session_fence`, guard `sessions`), the hook's `_mf_session_view` (`backend/providers/_tool_hook_src.py`) |
| MCP tools | `backend/mcp/runs.py` (incl. the lead's `propose_run_plan`, `report_integrated`) |
| Store | `~/.mindflock/runs/` (`MINDFLOCK_RUNS_DIR`) |
| Tests | `tests/unit/test_team_runs_*.py` (incl. `_split`), `test_team_run_driver.py`, `test_team_run_split_driver.py`, `test_team_run_split_modes.py`, `test_team_run_ticket_lead.py`, `test_team_run_events.py`, `test_git_merge.py`, `test_outbox.py`, `test_lanes.py`, `test_mcp_team_runs.py` |

