# MindFlock vocabulary — the words a user sees

The one list of user-facing words, decided by the owner (2026-11-03; it
replaces `ux-lab/round-consolidate/VOCAB.md` of 2026-11-02). **Every** label,
tooltip, aria-label, toast, hint, empty state, tour/guide step, menu item,
error message the UI shows, notification, voice line, CLI help text, MCP tool
description and doc uses these words. Internal names — types, ids, CSS classes,
store keys, API paths (`/api/flights/*`, `plans`, `steps`, `/api/test-plans`),
the `#flyways` / `#flights/*` deep links, component and file names like
`SkyChain.tsx` — **stay**: rename copy, never code.

## The picture in one breath (what a first-time user must get)

> **MindFlock runs AI agents for you, several at once, side by side.** Each
> **session** is one agent on one task, on its own branch (its own copy of the
> code). Its **route** is the steps the work goes through until it is merged —
> the agent, its checks, your OK, the pull request (PR). The **Overview** shows
> every route at once, and what **needs you**.

Two layers, on purpose: the first sentence is plain, for anyone; the rest is
the precise model a programmer relies on, each term glossed where it first
appears. In the usability study (ux-lab Orla A/B, E03) a plain-only card won
non-programmers but lost programmers badly and a precise-only card did the
reverse; this form gives up least on either side. The same rule holds for
other first-run and empty screens: a plain line first, the precise term or
detail right under it or in its tooltip.

Overview (formerly the Sky) in one line: **air traffic control for your agents — every piece of work in
flight, the route it's cleared to fly, and the ones that need you.**
Terminals (formerly the Grid) in one line: **inside the work — your sessions side by side, talk to the
agents.** Same sessions, two views (Ctrl+Y switches).

The test for anything new in the Overview: does it show where work is, set the route
a kind of work takes, or handle something that needs you? A stop must **move
the work, check the work, or ask a person**.

## The words

| Say (UI copy) | Means | Never say (in copy) |
|---|---|---|
| **session** | one agent working in one folder/branch (a worktree + an agent CLI) | instance, workspace (as a noun for a session), frame, line |
| **agent** | the coding CLI working in a session (Claude, Codex, …) | robot, bot, assistant (for the agent) |
| **route** | the row of stops a piece of work goes through — a session's route, or a route on the Overview with no session yet | **chain**, line, flight (as a thing), flyway, plan, pipeline, "stops-only line" |
| **stop** | one box on a route, every kind | block, box, tile, node, step (in copy), card (for a stop) |
| **group** | a stop with stops inside | Multi-step, sub-steps |
| **saved route** | a route kept on the shelf to reuse (ticket to merge, nightly chores, …) | **saved chain**, saved stop, flyway, plan, preset, template (for these) |
| **Route** (pane tab) | the session pane tab that shows its route | Chain, Flight (as the tab) |
| **Run** / **Run now** | start a route (or a template) now | Fly, Fly now, Fly these stops, Take off (as a button) |
| **Starts:** By hand / Ticket / Schedule / … | what starts a saved route. Its dialog, **When “<route>” starts**, asks **By hand** · **On a schedule** · **When something happens** (then *A ticket*, *A pull request*, *An issue*, *Main moves*, *Main is red*, *A hook fires*); its on/off is **Starts by itself** (off = Paused) | Takes off… (as a dialog/menu name; "takes off" may stay as a verb in a sentence); a switch labelled *Paused* |
| **Stop the route** | cancel a running route | Stop the chain, Cancel flight |
| **Paused** (**Pause** / **Carry on**) | a person holds the route where it is; **Carry on** picks it up. A session's chip says **Paused by you** (calm); at a halt point **Paused before <stop>** (amber: it needs you) | Halt now, Halt (for a pause) |
| **Held** | the stop a running route is at waits on the session's agent, which is offline or at its usage limit: "Held · agent offline" (Restart), "Held · usage limit" — never shown as working | Working (for it), Paused (for it) |
| **Step failed** (was Halted) | a stop failed and the route waits (red): **Retry**, **Skip** or **Let the agent fix it**, on the stop | Paused (for a failure), perch, recovery |
| **halt point** (**Add halt point** / **Remove halt point**) | a breakpoint a person sets on a stop: the route **pauses** before it until you press Carry on | Halt here, Carry on past here, Pause here |
| **Add a stop** · **Jump here** · **Retry** · **Skip** · **Let the agent fix it** | the stop actions | Tack on, Fly here |
| **If it fails:** Halt · Let the agent fix it · Skip · Ask me | a stop's failure option | on_fail, recovery ladder |
| **Wait for me** | the stop kind that waits for your OK — a session parked at one reads **Needs you: <stop>** | Perch, You (as the kind's name); "Wait for me: …" as a session's state |
| **Needs you** | everything waiting on a person (the bell's word). A sidebar chip says just **Needs you** (or **Paused** at a halt point) and puts the stop on the line under the name — the phone and the bell say the whole "Needs you: <stop>" | Perched on you, Waiting on you, Needs attention |
| **Decisions** | the ONE place for what waits on you: what needs you (**One at a time** as cards, or as a **List**) and your own list, as tabs — the top bar's item, Alt+J. To-do folded into it | To-do (for this place), Inbox, Needs-you view |
| **Your list** | your own to-dos and notes (some an agent asked of you): Decisions' tab and the top bar's door to it, Alt+T. The **To-do** extension still holds it | My list, Notes, To-do (as the tab's or button's name) |
| **Verify** | the session's own agent checking its own work — on demand from the session, or as a stop on its route — and the verb (2026-11-10: replaces "behaviors") | behaviors, checker, checklist, verify session, test plan; Verify dialog/tab (it is not a place) |
| **steps** | what Verify's agent checks, each with its result and evidence; a step only a person can do is **yours** | behaviors, check items, test steps |
| **Verifying** · **Needs you** · **Verified** · **Verify failed** · **Verify blocked** | Verify's states; Needs you's actions are **Confirm verified** / **Not verified…**; progress reads "3 of 5 steps done" | Checking…, Not checked, Writing…, partial |
| **Agent, then me** · **Agent only** · **Agent, then my sign-off** | a Verify stop's Who (`both` · `agent` · `you`): the agent does its steps then waits on you for yours · the agent attempts every step with evidence, waiting only if something ends blocked or failed · the agent verifies, then always waits for your confirm | Only me |
| **Goes as far as** | how far a session's work goes by itself: Agent only · Commit · Push · Open PR · Merge when green — it IS the last ship stop of the route | Fast-track (as a noun/control name), autopilot, depth |
| **Merge when green** | the top rung of Goes as far as | Merge (as the rung) |
| **CI checks** | the stop that waits for CI | Checks (as that stop's name) |
| **workers** | sessions a session starts to split its task; on the sidebar they start folded under the parent ("▸ 3 workers") | pieces, sub-sessions, children, Flock (as a button) |
| **Find a session** (`/`) | the quick switcher: every live session, by name, branch, task or device | filter (the sidebar no longer has one), search box, jump to |
| **this device** | the device you are looking from; the sidebar's first device header | local, here, host (in copy) |
| **Incoming work** | where work arrives by itself: tickets, PRs, issues — each **source** says which route its items take | inbox, ingestion |
| **Schedule** | sessions and saved routes that start on a timer | cron, scheduled stops |
| **template** | a saved way to start a session (folder, agent, task) | preset |
| **Finished** / **Merged today** | the strip of work that landed | Landing, Landed today |
| **Overview** / **Terminals** | the two views of the main area | canvas, board (for the Overview itself) |
| **What's new** | the pop-up that explains a release's features | changelog, release notes (in the UI) |
| **Shared files** (the sidebar row, the drawer's title; "in Shared files", "to Shared files") | the one shared place per computer for files and text every session can use. Renamed 2026-11-23 from "Hub", which the owner found unclear; code, API, MCP tool, settings and folders keep `hub` (stored and called names), people never read it | Hub, hub, clipboard, shelf, shared drive, inbox, attachments (for the place) |
| **item** | one thing in Shared files: a file, a picture or a **snippet** (text) — its kind reads **Picture**, **Snippet** or "PDF file" | attachment, upload, asset, blob, entry; Image/Text (for the kind) |
| **code** (`file:k7m2`; "Copy code", "code copied to clipboard") | the short name of an item you put in any prompt; MindFlock gives the agent its path. Changed 2026-11-23 from "reference" after the usability review: people read "Copy" on its own as four different things. Shown as `file:` since the rename; the first codes, `hub:k7m2`, are still read everywhere | reference, handle, token, link, id (in copy) |
| **Send to session…** → **Point the agent at it** (it reads the file from Shared files) · **Save a copy in its project folder** (**Save copy**; you still commit it) · **Copy code** · **Pin** · **Add to message** (the phone) | the verbs for one item | Share, Attach (except the composer's paperclip, "Attach from Shared files"), Put in prompt (as an option name), Copy (alone) |
| **selected** ("3 selected", **Select all**) → **Send to session…** · **Put in ‹session›'s prompt** · **Copy codes** · **Pin N** / **Unpin N** · **Remove…** (one confirm naming the count; **Keep**) | several items at once (a checkbox per item; the phone: **Add N to message**) | checked, marked, bulk, batch (in copy) |

Bird flavour stays where it explains itself — the bird that moves along a route
to show where the work is, "takes off" as a verb in a sentence, the Overview — but a
user is never asked to learn a bird word as a noun.

## Process for a copy change

Grep `frontend/src/__tests__` and `tests/unit` (bundle/source pins) for every
string you change and update the pins deliberately — many tests pin copy.
`backend/web/static/` is build output: workers never commit it; the integrator
rebuilds it once.
