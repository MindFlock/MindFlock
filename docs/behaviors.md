# Behaviors in the Overview (the Verify redesign) — contract

2026-11-03. The owner: "Verify is a very confusing thing even for me, the
creator of the app. It may be better suited to being more integrated with the
Overview (formerly the Sky) instead of being a tab on the top. A redesign with more of a focus on
behaviors in the Overview."

## 2026-11-10: Verify is the session's own agent

The owner: "I think I want verification to be a pill like other states where
it says verifying, and just have it be like an agent that comes up with some
actionable testing steps within the session itself and then works on them. I
really don't love the steps we come up with right now. Also if a human needs
to do anything the agent should just tell them. Humans must validate that
validation is complete if there are human steps."

What that changed (the rest of this contract is amended where it says so):

- **Verify** (a session's ⋯ / ⋮ menu, the Behaviors card's one action —
  `POST /api/instances/{title}/verify`) has the session's own agent write its
  own actionable steps and work them **in its own terminal**. It tells the
  person in its reply whatever only a person can do.
- The session row's `verify` drives a **pill**, like every other state
  (`lib/sessionState.ts`; docs/web-ui.md "One session state"): **Verifying**
  (its own violet tone, out of the bell, "3 of 5 steps done") · **Confirm
  verified** (needs you, in the bell, listing the person's steps) · **Verify
  failed** / **Verify blocked** (red, in the bell) · **Verified** (calm, ten
  minutes).
- **A person confirms verification is complete** when there are human steps:
  **Confirm verified** / **Not verified…** (with a note; never
  `window.prompt`) → `POST /api/test-plans/{plan}/confirm`. The buttons sit
  under the person's steps on the pane's verify row, the bell's row, the
  Behaviors card and a Verify stop parked on you (`VerifyConfirm`).
- **The steps are read-only.** Nobody rewrites, adds, edits, removes or answers
  them one by one: §2's per-step answers, keys, Edit/Remove, "+ Add a
  behavior", Rewrite behaviors, the "after #n" needs picker and "Let the agent
  walk every behavior" are gone.
- **Words.** On screen these are the agent's **steps** (the owner's word); a
  person's part is to **confirm verified**. (Flow polish, below: the card is
  now titled "Verify" too.)

## 2026-11-10 (flow polish): one set of words, one place to go

- **Words.** Verify's states read **Verifying · Not verified · Needs you ·
  Verify failed · Verify blocked · Verified** (· Verified live) on every
  surface — the pill, the card, the verdict chip, the Ship menu, the bell
  (`lib/behaviors.ts` `verifyStateLabel`). The needs-you action is **Confirm
  verified**; progress reads "n of m steps done"; the card is titled
  **Verify**, with a tally in its head ("4 passed · 1 failed · 1 needs you").
  "Behaviors" is no longer a word a person reads, apart from the leftovers
  listed at the end of this section.
- **Starting.** Verify on the session's ⋯ menu (or Verify again on its pane
  row) opens a form in the pane: what it should prove (optional) and, when the
  repo has environments, where. Unshipped work is checked on its own branch.
- **The pane's verify row** says which step it is on ("Step 4 of 5: …", "·
  quiet 3 min"), or that it waits for the agent's turn, with **Steps** and
  **Stop verifying**; a failed row offers **Let its agent fix it** (the
  session's own agent fixes the failed steps, then verifies again) and
  **Verify again**; failed and blocked rows have **Dismiss** — they stay
  until dismissed or verified again, and only a pass fades after ten minutes.
- **Confirming** can mark each step ✓ / ✗ (a ✗ needs a note); a sign-off with
  no steps for you reads **Sign off**; a step the agent left for you says why
  ("the agent couldn't: …"). Not verified… is delivered to the session's agent.
- **The card's** failed primary is **Let its agent fix it** (**Fix in a new
  session** is under its ⋯). Each step shows its result, who answered it, the
  full evidence and a blocked step's *Why:*. A self-run whose agent wrote no
  steps reads "Verify blocked — its agent wrote no steps" with **Verify
  again**, and an empty plan no longer counts as waiting on you.
- **Agents** start and answer it with the MCP tools `verify_session` and
  `confirm_verify` (docs/mcp.md).
- **Leftovers in the code** (not yet renamed): the rail's session menu still
  has a "Behaviors…" item (`lib/sessionMenu.ts`), the bell's Wait-for-me row
  on a Verify stop still has a "Behaviors" button
  (`components/outbox/WaitingRow.tsx`), and Alt+V's shortcut help reads
  "Behaviors — the next that needs you" (`lib/keymap.ts`).

## What was wrong

- Verify was a **separate place** (top-bar button, Alt+V, a big dialog) for
  something that is a fact *about one session's work*. You left the work to
  look at its checks, then came back.
- **"Checklist" meant four things** (a Verify plan, the Setup checklist, a Wait-for-me
  stop's tick items, the peer joint check) and "test plan" survived in places.
- **Six groups, nine verdict keys, seven button actions**; two on/off switches
  (dialog + sidebar bar); the same verdict in five places; eight ways in.
- **The chain and the dialog fought over one checklist**: a Verify stop parked
  on you showed a bare "Done" that passed every item unseen ("Done on the
  chain"), and a chain parked on Verify was counted on Verify's badge, not the Overview's.

## The idea in one sentence

**A session's behaviors live on its frame in the Overview**: what this work should do
in real use, each one checked by the agent or by you, drawn as the last tile of
the session's chain, opened in place, answered in place.

## Words (copy only; internal names — test_plans, /api/test-plans, TestPlan,
verify_enabled, the `verify` stop kind — stay)

| Say | Never say (in Verify copy) |
|---|---|
| **behavior** — one thing the work should do, checked in real use | step, check item, test step |
| **behaviors** — a session's set of them | checklist, test plan, plan |
| **Verify** — the stop that checks them, and the verb | |
| **checked by the agent** / **checked by you** | actor, human |
| statuses: **Writing… · Not checked · Checking… · Needs you · Failed · Verified** (+ "Verified live") | Not written yet, In progress, Not verified, partial |

US spelling: **behavior**.

## 1. The Behaviors tile (on the session's chain)

- Every session frame whose branch has behaviors (a `TestPlan` matched by
  `planForSession`, `lib/behaviors.ts`) draws a **Behaviors tile** as the LAST
  tile of its chain — after the last stop, or right of the agent tile when the
  session has no chain. It is wired like any stop (a plain wire in), but it is
  not a flight step: it is derived from the plan, it never runs, it cannot be
  dragged off or deleted from the chain (its ⋯ has "Delete these behaviors").
- If the chain HAS a Verify stop, that stop IS the tile (no second one); the
  Verify stop's tile shows the same summary.
- Tile face: ✓-shield icon, title "Behaviors", sub line = `summary.short`
  ("3 of 5 verified", "Needs you · 2", "Failed · 1", "Writing…", "Not checked"),
  tone class `is-<tone>` (quiet | busy | you | bad | ok).
- The **frame** carries the tone too: a thin red top edge when failed; the
  session's Needs-you bell (the existing waiting mark) when a behavior waits on
  you.
- **Click the tile → the Behaviors card opens in the tile's place** (the same
  "open in place" rule as a sub-session card; Esc / × folds it back).

## 2. The Behaviors card (`components/behaviors/BehaviorsCard.tsx`)

The ONE editor/answerer — replaces VerifyDialog's per-plan row, VerifyPlan,
VerifyStep. Props are frozen in the seam (`BehaviorsCardProps`).

*Amended 2026-11-10 (read-only steps, one confirm — see the top).*

- Head: the status sentence and ONE primary action, read from the session's
  `verify` when there is one (`verifyCardView`, cardModel.ts): **Verify** /
  **Verify again** (the session's own agent; with the session gone, the older
  `POST /api/test-plans/{plan}/run`), **Open its agent** while it verifies,
  none while it waits on you. ⋯ menu: Verify again (when it isn't the
  primary) · It's merged into `<live branch>` (while it waits for its merge;
  `POST /api/test-plans/{plan}/shipped`, for a squash through another
  branch's PR that Verify can't see) · It's deployed — check now · Fix in a
  new session (on failure) ·
  Open the checking run · Cancel the check · Open the work session · View
  diff · What could break · Open PR · Delete these behaviors.
- When the verify waits on a person: their steps (text + what should happen)
  with **Confirm verified** / **Not verified…**. When it failed: what failed,
  with the agent's note.
- Body: one READ-ONLY row per step — its text (+ expect), who does it
  (🤖 agent / 🙋 you, a mark, not a toggle), its result chip, the agent's
  evidence, and **Fix** on a failed one. Rows start collapsed; Expand all.
- There is **no blanket Done**: a Verify stop parked on you moves on when a
  person confirms (or on Skip).
- Honest timing line where it applies: "Checked before merge · checks again
  once live" (pre-merge run vs live, from planVerdict's logic).

## 3. The Behaviors board (an Overview object, `behaviors` key)

Behaviors with **no session frame in the Overview** (closed session, "another
branch", a watched repo's push) live on a calm Overview object, the **Behaviors
board** (same look as the Incoming work lane (formerly Intake) / Finished strip): rows grouped by tone
(Needs you, Failed, Checking, Not checked, Verified today), each row expands
into the same BehaviorsCard. Shown when it has a row that needs you or failed,
or when turned on from the Overview ⋯ ("Show the Behaviors board", per device,
`mf_sky_behaviors`); × hides it.

The board's ⋯ holds what the dialog's header held:
- **Write behaviors on every push** (the `verify_enabled` switch — the ONLY switch;
  the sidebar Verify bar goes). Off pauses only what MindFlock does by itself
  (behaviors a push wrote: not written, watched or brought due); behaviors a
  route's Verify stop or a person asked for are still followed until they ship,
- **Watched repositories** (per-repo live branch, prompt, deploy delay, target;
  "Watch a GitHub repository for every push"),
- **Check another branch…** (repo + branch → POST /api/test-plans/branch).

(*Start empty behaviors for a session…* and the *Start empty* entry points
were removed in the flow-polish round, 2026-11-10.)

## 4. Ways in (one destination: the Overview)

`openBehaviors(target)` (`lib/behaviorsFocus.ts`, seam) switches to the Overview,
flies the camera to the session's frame (or the board) and opens the card.
Every former Verify entry calls it:

| Was | Now |
|---|---|
| top-bar **Verify** button | **gone** (top bar: Terminals·Overview / Incoming work / Schedule / Settings) |
| Alt+V | `openBehaviors({ next: true })`: the next behavior that needs you, else the next failed, else the board |
| palette "Verify…" | "Behaviors — next that needs you" (+ "Show the Behaviors board") |
| `#verify`, `#verify/<branch>`, `#flights/checklists[/<b>]` | redirect to `#behaviors[/<plan id>]` → openBehaviors |
| session menu "Verify checklist…" | "Behaviors" |
| verdict chip on a sidebar row / pane head | click → openBehaviors({ title }) |
| bell rows for verify events | openBehaviors({ planId, title }); titled "Verify failed — <session>", "Verify needs you — <session>" or "Verify blocked — <session>" (2026-11-10) |
| the session menu's Ship group | ONE **Verify** item (`withVerifyVerdict`, key `verify`) that shows the steps once a verify exists; none before (2026-11-10) |
| Overview drawer "Needs you" checklist rows | fly to the tile (openBehaviors) |
| sidebar Verify bar | gone |
| read-only "Verifying" watch pane | stays; its back button → openBehaviors |
| Verify tour (lib/tours/verify.ts) | rewritten as a 3-step Overview tour of the tile, the card, the board |

The Flight tab of the Terminals view (formerly the Grid) draws the same SkyChain, so the tile shows there
too; openBehaviors from the Terminals view switches to the Overview.

## 5. The Verify stop

- Parked on you: when the session's `verify` waits on a person, the stop shows
  their steps with **Confirm verified** / **Not verified…** (2026-11-10 — it
  moves on when they confirm; "I did it — check again" is not offered then;
  a check that couldn't finish or couldn't start for memory offers **Retry**
  and **Skip**, and Done there checks again);
  otherwise its card is the BehaviorsCard. The blanket "Done" (`_verify_done`
  → "Done on the chain") is removed — the server refuses Done on it (409
  `answer_behaviors`): the stop moves on when the verify is confirmed, or the
  person presses **Skip**. In the pane's one-line strip only Skip shows: the
  pane's verify row carries the confirm.
- **Failed: the route HALTS** (`on_fail` halt is the default). The reason leads
  with the count ("Failed · 2: login works; logout works"); the card says
  "Failed · 2 — halted…" and offers **Retry · Skip · Let the agent fix it**
  (`POST /api/flights/{id}/steps/{sid}/op/fix` — the agent gets the failure,
  the stop runs again after its turn). A Retry or a fix checks again: a
  failure answered before the attempt began is re-run by the agent, and a
  person's old Fail is theirs to answer again. No recovery ladder.
- No behaviors yet: running the stop writes them (the face reads "Writing…",
  then the summary).
- `who=you`: only behaviors checked by you park the chain on you; agent
  behaviors under `who=you` are run by the agent first (or, if the person
  chose "you" for all, they are shown as yours AND recorded when answered).
- A chain parked on a Verify stop counts in the Overview's Needs-you badge.

### Where, ready, who, notes, post to the PR (2026-11-09)

A Verify stop used to know only *who* and *wait until live*; *where* was
hidden in the repo's card, and "live" meant "the plan's commit is an ancestor
of the live branch" — which a squash merge into an environment branch never
satisfies, so the stop waited forever. The stop now carries its own answers:

1. **Where** — `branch` (this branch's own code: a fresh checkout of the
   plan's newest commit, nothing deployed, the checker starts the product
   itself) or the **name of one of the repo's environments**. Environments
   come from the repo's settings (`verify_repo_settings[slug].environments`,
   see configuration.md); the repo's own target / live branch / deploy delay
   are always one called `live`. For an environment the **deployment is what
   is checked** (its `reach`), and `origin/<its branch>` is checked out only
   so the checker can read the code — the prompt names the environment and
   says so.
2. **Ready when** — `now`, `on_branch` (the work has reached the
   environment's branch — `test_plans.env_reached_at`, first sighting kept on
   the plan as `env_seen[name]` — then its `deploy_minutes`), or `after_prev`
   (N minutes after the previous stop finished — the answer for a branch that
   only takes squash PRs).
3. **Who checks** — `both` "Agent, then me" (default), `agent` "Agent only",
   `you` "Only me".
4. **Notes** — free text for this stop only. They steer the writing (added to
   the generation's focus) and reach the checker after the repo's standing
   notes as "Notes for this check: …".
5. **Post the results to the PR** — when the stop finishes, the route's driver
   (never the checker, which may only write its results file) comments
   `test_plans.results_markdown(plan)`: where it was checked, then one line
   per behavior — ✅ pass · ❌ fail · ⏸ blocked · ⬜ open — with its actor and
   note.

The checklist is still always written (behaviors, actor agent|human). Backend
seams: `test_plans.environments(repo_root)`, `environment(repo_root, name)`,
`env_reached_at(plan_id, env)`, `results_markdown(plan)`;
`server._ensure_test_plan(title, manual=True, environment=…, notes=…)`;
`POST /api/test-plans/{id}/run` `{"environment", "notes"}`;
`GET /api/test-plans/environments`. A run started with a where stamps it on
its run record (`where`, `target`, `checkout`) so the finish keeps that
target and the tree check compares against the checkout it asked for.

## Seams (pre-committed; do not change their signatures without the integrator)

- `frontend/src/lib/behaviorsFocus.ts` — `openBehaviors`, `useBehaviorsFocus`,
  `findPlan`, `behaviorsHash`, `parseBehaviorsHash`.
- `frontend/src/lib/behaviors.ts` — `BehaviorTone`, `BehaviorSummary`,
  `behaviorSummary(plan)`, `planForSession(plans, row)`, `orphanPlans(plans,
  rows)`, `nextNeedingYou(plans)`. Owned by vs-card (fills the bodies).
- `frontend/src/components/behaviors/BehaviorsSettings.tsx` — `BehaviorsSettingsProps` + a placeholder (the board's ⋯ settings). Owned by vs-card.
- `frontend/src/components/behaviors/BehaviorsCard.tsx` — `BehaviorsCardProps`
  + a placeholder. Owned by vs-card.

## As built

Each worker writes its notes to `docs/behaviors/<task>.md` (card, tile,
board); the integrator folds them in here.

**Connected (behaviors-connect, 2026-11-03):** the tile, the card in the
tile's place, the board (with its rows' cards and ⋯ settings), the drawer's
rows (`openBehaviors({ planId })`), the old `#flights/checklists[/<b>]` links
(→ `openBehaviors`, address `#behaviors` / `#sky`) and a `#behaviors[/<plan
id>]` link (load + Back/Forward → `openBehaviors`). Seen rendered against the
demo mocks in light and dark.

**Connected (vz-verify, 2026-11-03 — docs/vision/verify.md):** every §4
way in now flies the Overview — the top-bar Verify button is gone, Alt+V is
`openBehaviors({ next: true })`, the palette has "Behaviors — next that needs
you" + "Show the Behaviors board", `#verify` / `#verify/<branch>` land on the
behaviors and read `#behaviors`, the session menu says "Behaviors", the verdict
chip and the bell's rows open the behaviors, the sidebar Verify bar is
deleted, the watch pane's back button returns to its behaviors, and the Verify
tour is a 3-step Overview tour (stop, card, board). The Verify dialog
(VerifyDialog/Plan/Step/Chrome) is deleted; any leftover
`openDialogFor("verify")` lands in the Overview (`installVerifyRedirect`). §5 is
built: a failed Verify stop halts the route ("Failed · 2: …"), its card offers
Retry · Skip · Let the agent fix it (`…/steps/<id>/op/fix`), a Retry or fix
checks the behaviors again, and the blanket Done is refused.

**Still to connect (files vz-verify did not own — see docs/vision/verify.md
"Wanted"):** the halted face suffix "— halted" (`verifyStopFace` in
`withBehaviors`), "Let the agent fix it" in FlightStrip's halted actions,
`ON_FAIL_LABEL` words, verifyActions' "in Verify" toasts, the `verify` bar in
barDefs / SidebarBarsPicker, replayTour's `verify` surface.
