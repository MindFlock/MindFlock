# MindFlock vocabulary — the words a user sees

One word per thing. **Every** label, tooltip, aria-label, toast, hint, empty
state, About this page step, menu item, error message the UI shows,
notification, voice line, CLI output and `--help`, MCP tool description and doc
uses these words. Internal names (types, ids, CSS classes, store keys, API
paths such as `/api/flights/*`, deep links such as `#flights/*`, component and
file names) **stay**: change the copy, never the code.

This file has two parts:

1. **[MindFlock 1.0](#mindflock-10)**: the words of 1.0 (SPEC §17, the state
   words of §5.3, the card button words of §6.2, the bars of §5.1 and §5.5).
   They win over anything else, here or elsewhere.
2. **[Words from 0.x](#words-from-0x)**: the earlier list (owner, 2026-11-03).
   Its rows still hold where 1.0 says nothing; the rows 1.0 replaces are listed
   in [What 1.0 replaces](#what-10-replaces).

The states and actions tables below are generated from
`frontend/src/words/words.json` (T-171) by `scripts/check_words.py --write`
(`npm run build` runs it): edit the JSON, not the tables. The same script
copies the table into `backend/words.py` (the CLI) and stamps its words into
the phone files, and its lint fails CI on a word the table bans (the list
under [Say this, not that](#say-this-not-that)) and on a state's word written
out instead of looked up.

## MindFlock 1.0

Testers found the same state called five things ("running" in the CLI where
the UI said working, flying, busy, active, in flight) and the same action under
three verbs. 1.0 has one table of words, and the web, the phone, the iPhone
app, the CLI, the shortcut sheet, About this page, notifications and the docs
all use it.

### States: what a session is doing

One word per state. It is the tooltip and aria word on the web, the label on
the phone, and the STATE column in the CLI.

<!-- words:states (generated from frontend/src/words/words.json by scripts/check_words.py --write: edit the JSON, not this table) -->
| id | Word (UI, phone) | CLI (`mindflock ls`, `--json` `state`) | Means | Group in Needs you |
|---|---|---|---|---|
| `working` | Working | `working` | the agent is in a turn | — |
| `asks` | Asks you | `asks` | it stopped on a question, a permission, a plan or a choice | Waiting on you |
| `paused` | Paused | `paused` | it stopped before a stop because you asked it to | Waiting on you |
| `review` | Review it | `review` | it finished and there is work to check | To check |
| `failed` | Failed | `failed` | a stop failed and it will not go on by itself | Stopped or failing |
| `offline` | Agent closed | `closed` | the agent process ended; it will not start by itself | Stopped or failing |
| `waiting` | Waits | `waits` | it will start or go on by itself (account reset, memory, its turn) | — |
| `idle` | Idle | `idle` | nothing to do; your turn if you want one | — |
| `asleep` | Asleep | `asleep` | idle and put to sleep; wakes on your next message | — |
| `landed` | Landed | `landed` | its work is merged or closed out | — |
| `moving` | Moving | `moving` | on its way to another computer | — |
<!-- /words:states -->

The CLI never prints "running" for a session's state (a server is running; a
session is working). Sums use the same words: "3 working · 1 waits · 12 need
you".

### Why a session waits, and a computer that runs short

A session that waits says the state's word first, then why, short enough for
a Canvas lane head and a sidebar chip: **Waits · account limit**, never
"Waiting on limit"; **Asleep**, never "Sleeping" (`scripts/check_words.py`
fails on a label that starts with a state's word written by hand, the
`handwritten` forms of the table). A computer that runs short has one name in
the sidebar, the bottom bar and the corner card (OD-63).

<!-- words:waits (generated from frontend/src/words/words.json by scripts/check_words.py --write: edit the JSON, not this table) -->
| id | Word (UI, phone, Canvas) | Means |
|---|---|---|
| `limit` | Waits · account limit | its account hit its usage limit; it goes on when the window resets |
| `memory` | Waits · memory | its start waits until this computer has memory for one more agent |
| `slot` | Waits · free slot | the agent limit is reached; it starts when a running agent finishes or sleeps |
| `warming` | Waits · agents starting | other agents are still starting; it starts once they settle |
| `spacing` | Waits · a few seconds | automatic starts are spaced out; it starts in a few seconds |
| `queue` | Waits its turn | it starts after the ones ahead of it; with how many: "Waits its turn · 2 ahead" |
| `turn` | Waits its turn | a worker that starts when the workers before it finish |
| `drive` | Waits · the drive | a drive agents read at start isn't answering; it starts once it does |
| `signin` | Waits for sign-in | its agent isn't signed in on this computer; it can't start or go on until you sign in, so it is a card in Needs you (Stopped) |
| `approval` | Waits for your approval | MindFlock held back a command, an install or an agent in a folder whose code may not be yours; it goes on when you answer its card in Needs you (Waiting on you) |
<!-- /words:waits -->

<!-- words:pressure (generated from frontend/src/words/words.json by scripts/check_words.py --write: edit the JSON, not this table) -->
| id | Word | In a sentence | Means |
|---|---|---|---|
| `memory` | Memory tight | memory tight | this computer runs short of memory: new starts wait, idle sessions sleep, some move |
| `cpu` | CPU busy | CPU busy | this computer runs short of CPU: new starts wait, some sessions move |
<!-- /words:pressure -->

### State words on screen: tooltips and cards, never rows

The word for each state is fixed. It shows in the status icon's tooltip, in
screen-reader labels, in the tile's status sentence and on cards. **Rows never
print it**: a row shows the status icon, and the word is its tooltip. Colour
lives only in the icon (SPEC §4.3); the word itself is never coloured.

| State | Icon | Colour | Tooltip word | Tile status sentence (example) | Card glyph |
|---|---|---|---|---|---|
| working | `st-working` | text, turning | Working | "Writing tests for the reset token" | — |
| asks you (permission) | `st-asks` | amber | Asks you | "Wants to run: uv add redis" | `k-permission` |
| asks you (question / choice) | `st-asks` | amber | Asks you | "Asks which database to use (3 options)" | `k-question` |
| ready to review | `st-review` | amber | Review it | "Rewrote the guide. Look at docs/getting-started.md" | `k-review` |
| paused at your stop | `st-paused` | amber | Paused | "Paused before Push, as you asked" | `k-paused` |
| waits for you at a stop | `st-asks` | amber | Asks you | "Waiting for you at Look over the guide" | `k-stop` |
| failed | `st-failed` | red | Failed | "Failed: npm test, 2 of 43 tests" | `k-failed` |
| agent closed | `st-offline` | red | Agent closed | "The agent closed after a crash. Your work is kept." | — (Restart in the body) |
| queued / waiting for memory | `st-waiting` | muted | Waits for memory | "Waits for memory to start" | — |
| at its limit, waiting | `st-waiting` | muted | Waits · 3:40 pm | "Waits for Personal to reset at 3:40 pm" | — |
| asleep | `st-waiting` | muted | Asleep | "Asleep. Wakes on your next message" | — |
| idle, your turn | `st-idle` | muted | Idle | "Done. Your turn" | — |
| landed | `st-landed` | green | Landed | "Landed: PR #312 merged into main" | — |

### Actions: what you can do

One verb per action, with the consequence line that shows under a button, in a
tooltip, in a confirm and in `--help`. The card button words below change only
the Yes and No words on cards; these action names never change.

<!-- words:actions (generated from frontend/src/words/words.json by scripts/check_words.py --write: edit the JSON, not this table) -->
| id | Word | Key | Consequence line | CLI |
|---|---|---|---|---|
| `new` | New | Alt+N | "Starts a session on its own branch" | `mindflock new [--from FILE]` (one line of FILE per session) |
| `message` | Message… | — | "Types your words into the session; queued if it is busy" | `mindflock msg NAME... -- TEXT` (several names: each gets it; the receipt counts "2 of 2 sessions got it") |
| `answer` | the card's Yes / No | Y / N | the consequence is the effect line on the card | `mindflock answer NAME yes\|no [--note TEXT] [--pick N]` |
| `sleep` | Sleep | — | "Frees its memory. Wakes on your next message" | `mindflock sleep NAME...` |
| `wake` | Wake | — | — | `mindflock wake NAME...` |
| `pause` | Pause | — | "Stops at the end of its turn. Nothing is lost" | `mindflock pause NAME...` |
| `resume` | Resume | — | — | `mindflock resume NAME...` |
| `move` | Move to › | — | "Continues on {computer} at its next pause" | `mindflock send NAME COMPUTER` (alias move) |
| `bring-back` | Bring back | — | "Returns it to this computer" | `mindflock send NAME --back` |
| `route` | Put on a route › | 0–9 in the picker | "Starts {route} at its first stop, at once" | `mindflock route NAME ROUTE` |
| `stop-route` | Stop | — | "Ends the route where it is; the session, its work and its branch stay" | `mindflock route NAME --stop` (on Running by itself the button reads End route, beside a card's Stop here (SPEC §7.2)) |
| `run-again` | Run it again | R | "Runs the stop again as it is" | `mindflock route NAME --again` |
| `skip` | Skip this stop | — | "Moves on; the stop is marked skipped, not done" | `mindflock route NAME --skip` |
| `restart` | Restart it | — | "Starts the agent again in the same session, with its history" | `mindflock restart NAME` |
| `close` | Close | Ctrl+W | "Closes the session. Its branch stays; Recently closed brings it back" | `mindflock close NAME... [--yes]` |
| `delete` | Delete… | — | "Removes the session and its copy of the project. The branch stays unless you tick it" | `mindflock delete NAME... [--yes]` |
| `carry` | {word}: commit, push, open PR | click | the review Yes; its consequence is the project's rule, as a sentence; the CLI asks to confirm when it sends work out, unless --yes | `mindflock answer NAME yes --far review\|commit\|push\|pr\|merge` |
| `undo` | Undo | Z | "Takes back your last answer, while that is still possible" | `mindflock answer --undo` |
| `select` | Select ▾ | Ctrl+click | names or --state on any verb that takes NAME... | `--state asks\|working\|idle\|asleep\|review` |
<!-- /words:actions -->

### Cleanup: one model, six lines

Recently closed, Left over and Settings › Disk cleanup tell one story. Every
sentence on those pages, in `mindflock close`/`delete`/`reopen`/`clean`/
`leftovers` and on the phone follows it:

- **Close** stops a session. Its folder stays where it is, and the session waits in Recently closed.
- **Put away** moves a closed session's folder, whole, to Left over.
- **Delete** is Close and Put away in one. Its branch goes too when every commit on it is merged or pushed.
- **Reopen** (Recently closed) brings back the session, its folder and its agent. **Put back** (Left over) brings back only the folder.
- **Move to Trash** (Left over) is the only step that leaves MindFlock. **Remove from the list** (Recently closed) only forgets the row.
- **Disk cleanup** (Settings) puts folders away for you (Ask me or Off): a closed session's a day after the close (an agent's, 10 minutes), any other copy after the days you set.

One verb for the move: **Put away** (a folder that moved is never "removed",
"gone", "finished" or "deleted"). Delete's line is "Ends it and puts its
folder in Left over; Reopen brings it all back": it is never "for good".
Left over's "can go" and Disk cleanup's "Can go to Left over" are one
judgement of a closed session's folder (`finished_tidy.may_put_away`).

### The four plain CLI verbs

They use the words above and take one or several names.

| Command | Does | Output |
|---|---|---|
| `mindflock logs NAME [-n LINES] [--follow] [--since 10m]` | prints the session's terminal as text (the reader view: no control codes) | the lines; `--follow` streams until Ctrl+C |
| `mindflock diff NAME [--stat] [FILE...]` | the session's changes against its base branch | a unified diff; `--stat` prints the file list with the two facts ("also changed by billing-export", "3 files import it") |
| `mindflock wait NAME... [--for asks\|review\|idle\|landed\|any] [--timeout 30m]` | returns when a named session next needs you (default) or reaches the state | one line per session: `csv-export  review  "You can now download invoices as a CSV file"`; exit 0, or 124 on timeout |
| `mindflock answer NAME yes\|no [--note TEXT] [--pick N] [--far …] [--undo]` | answers the session's open card, the same op the button sends | the card's effect line, then the real outcome ("PR #412 opened into main"). A No that sends work back needs `--note` (the server refuses without it, §6.3). An outward Yes asks "This pushes feat/csv-export and opens a PR into main. Go on? [y/N]" unless `--yes` |

`mindflock ls` prints NAME · STATE · SINCE · NEEDS (the card's short line) in
the sidebar's order, and ends with the one count and its groups: "12 need you:
5 waiting · 3 stopped · 3 to check · 1 from your list". `mindflock status`
prints that line alone (for a shell prompt). Every command's `--json` uses the
ids of the states and actions tables.

### Card buttons: three word sets

The Yes and No words on a Needs you card come from one string table with three
sets. **Friendly is the default** (OD-44). Settings › General › *Card buttons*
(`ui.button_words`) switches the set.

- **The effect line under each button stays plain in every set**, so a casual
  label never hides what happens.
- A No that opens the note form ends in "…" in every set ("Not quite…").
- The review Yes is the set's word, a colon, and how far it carries the work:
  "Looks great: commit, push, open PR". Where the rule is to mark it reviewed,
  the label says so: "Looks great: mark it reviewed". With a failed check it
  reads "Do it anyway: …".

Each cell is Yes / No.

| Card kind | Plain (0.24 style) | Friendly (default) | Casual |
|---|---|---|---|
| review | Looks good: … / Send back… | Looks great: … / Not quite… | Ship it: … / Nah, fix it… |
| permission | Allow once / Don't allow… | Sure, just this once / No thanks… | Sure, once / Nah… |
| failed stop | Let the agent fix it / Stop the route… | Please fix it / Stop here… | Intern, please fix / Stop, I'll look… |
| paused | Carry on / Hold it… | Carry on / Wait a bit… | Carry on / Hold up… |
| stop (look it over) | Done / Not right… | All good / Not quite… | Nice / Nah, redo it… |
| plan | Go / Change the plan… | Sounds good / Let's change it… | Go for it / Nah, re-plan… |
| scheduled failure | Run it again / Leave it | Try again / Leave it | Run it again / Leave it |

Kinds not in that table keep one wording in all three sets. The full kind
table, in the **Friendly** set:

| Kind | Glyph | Yes · effect line | No · effect line (note) | ⋯ extras |
|---|---|---|---|---|
| Permission | `k-permission` | **Sure, just this once** · "Runs this one command" | **No thanks…** · "Answers No and tells it why" (note) | Allow always · Open session |
| Choice (select, a question with 3+ answers, team release choice) | `k-question` | — the answers as rows with 1–n keys, the first filled; More… opens the pop-up past 5 answers (§6.5) | — | Open session |
| Yes/no question in prose | `k-question` | **Yes** · "Sends “Yes”" | **No…** · "Sends No and your why" (note) | Open session |
| Ready to review | `k-review` | **Looks great: commit, push, open PR** · the effect in a sentence ("Commits, pushes and opens a PR into main"); with a failed check **Do it anyway: …**, not filled (§6.1.1) | **Not quite…** · "You say why and the agent fixes it" (note) | Have an agent review it · Open diff · Open session |
| Waits for you at a stop | `k-stop` | **All good** · "Goes on to “Build the docs”" | **Not quite…** · "The agent fixes it, then asks again" (note) | Skip this stop · Open |
| Verify stop | `k-review` | **Verified** · "Goes on to “Open a PR”" | **Not verified…** · "The agent fixes it; Verify runs again" (note) | Skip · Open |
| Paused at your stop | `k-paused` | **Carry on** · the stop's own effect ("Pushes the branch to origin") | **Wait a bit…** · "Stays paused; the agent gets your why" (note) [OD-7] | Skip this stop |
| Failed stop | `k-failed` | **Please fix it** · "The agent fixes it, then “Run the tests” runs again" | **Stop here…** · "Ends the route here; the work and branch stay" (note) | **Run it again** (R) · **Skip this stop** — shown as buttons on the full card, in ⋯ on the compact card (below) · Open [OD-6, OD-51] |
| Plan | `k-plan` | **Sounds good** · "Starts; only these 6 files" | **Let's change it…** · "It re-plans with your note" (note) | Go with zones (pop-up) |
| Ship (asked to see first) | `k-ship` | **Push** · "Pushes to origin" | **Not yet…** · "Holds; the agent gets your why" (note) | Open session |
| Pushed, ready for a PR | `k-ship` | **Open the PR** · "Into main, title from the commits" (no second dialog) | **Not yet…** · "The agent gets your why" (note) | Pick the base… |
| Team run step | `k-plan` | the row's primary · its effect | **Not this…** · e.g. "Cancels the run" (note) | Steer the lead |
| Scheduled run failed, or did not start | `k-failed` | **Try again** · "Starts it now in a new session" | **Leave it** · "Off the list" (no note: MindFlock's own) | Open in Incoming › Scheduled |
| Agent closed (a session or a worker stopped by itself) | `st-offline` | **Restart it** · "Starts the agent again in the same session, with its history" | **Leave it closed** · "Stays closed; the work and the branch stay" (no note) | Open session |
| Two sessions change one file | `merge` | **csv-export goes first** · "Nothing is merged now. billing-export is told to build on csv-export once that is merged" | **Leave both** · "Off the list. Each Diff still says who else changed the file" (no note) | Open both diffs |
| Approval from Your list | `check` | **Approve: publish 2.4** (the label names the act) · "An agent publishes it once and reports back. It goes to every customer" (outward: clicked, no key; amber outline, not filled, when the server marks it `careful`) | **Not needed…** · "Closes it with your why" (note) | I'll do it myself |
| Follow-up due | `k-followup` | **It worked** · "Closes the follow-up" | **Didn't work…** · "Back to its session, with why" (note) | Check again later · Drop |
| Standalone Verify | `k-review` | **Verified** | **Not verified…** (note) | Verify again |
| Account switch (Ask me mode) | `k-account` | **Continue on Work** · "4 sessions continue; their conversations come along" | **Wait for Personal (3:40 pm)** · "They wait and carry on at the reset" (no note) | — |
| Memory move (Ask me mode) | `k-move` | **Let it move** · "search-index continues on mac-mini at its next pause" | **Don't move it** (no note) | — |

A failed stop's buttons (on the full card, above the route line):

| Button | What it does |
|---|---|
| **Please fix it** (Plain: Let the agent fix it) | The primary action: the agent fixes it, then the stop runs again |
| **Run it again** (R) | Runs the stop again as it is, with no fix; the terminal says "↻ Running “Run the tests” again, as it is" |
| **Skip this stop** | Moves on to the next stop. The skipped stop is drawn grey with its name struck through and "skipped" under it, never as done; the terminal says "↷ Skipped “Run the tests”; on to Second opinion" |
| **Stop here…** (Plain: Stop the route…) | Ends the route here, with your why; the work and the branch stay |

### The bars and what is in them

| Say | Means | Not |
|---|---|---|
| **the upper bar** | the top row: logo, + New, the top box, the bell, More, Help, Settings, the window buttons; what you do, app-wide | the top bar (for either bar alone) |
| **the lower bar** | the row under it: the views (Terminals ▾ · Incoming › Routes › Needs you) and the open view's own controls; where you are | the top bar (for either bar alone) |
| **the bottom bar** | the quiet 30 px bar at the bottom: the focused session's facts at the left, the fleet, devices, memory and usage at the right; what is true right now | the status bar, footer |
| **the usage item** | the bottom bar's far-right item: each agent in use, its logo and its 5-hour %; opens Usage | Usage pill, gauge |
| **the devices item** | the bottom bar's item that names this computer and how many more are linked ("studio-laptop +2"); opens Devices | Devices pill, gauge |
| **the memory item** | the bottom bar's This computer item, shown only when this computer runs short: "● Memory tight" or "● CPU busy" (amber dot), "Eased · 1 moved" for 10 minutes after; opens the This computer popover | Memory pill, gauge, Mem |
| **the top box** | the always-there box in the upper bar that splits and sends, or finds ("Dispatch" is its name in docs and Settings) | the Router |

The bottom bar has no pills: its items are quiet text, and its only colour is
an amber dot when memory is tight or usage is at 80% or more.

### Say this, not that

| Say | Not |
|---|---|
| Needs you (the one list); its groups: Waiting on you · Stopped or failing · To check · From your list | Decisions (in the UI), Queue, Inbox, waiting for you, your turn, perched |
| **computer** (a machine that runs sessions): Your computers, This computer, Add a computer [round 5] | device, machine. "Your phone" stays its own item |
| Memory: fine / **tight** · CPU: fine / **busy** · either: this computer **runs short** · calm: "All fine. Nothing to do." | low on memory, short on memory, under pressure, overloaded, hot |
| **Move to** › · "To mac-mini at its next pause" · "Moving to mac-mini…" · "Moved to mac-mini…" · **Bring back** | Flew, offload, send away, Move it back |
| **Don't move it** (this once) · **Never move this one** (the pin) | Keep it here (collides with Keep on screen) |
| **Reports** (its tabs: Projects · Work · Sent back · Usage · Couldn't do), on the phone too | Repo stats, Workflow, Optimizer (as place names) |
| **Your list** (chores for you, and Ideas), on the phone too | To-dos |
| **Left over** (the page) the first time a sentence names where a folder went: "its folder moves to Left over", "Moved sc-41 to Left over"; **Put away** (its section), **Put back**, **Move to Trash** on rows and buttons there; `mindflock leftovers` in a terminal | "Left over › Put away" in a sentence (one place, said once), the holding folder (in the UI), Empty (for Move to Trash), removed, goes, finished, freed or deleted for a folder that only moved; "for good" for Delete (Reopen brings it all back) |
| Join your flock; Back to your flock (bird words stay only where §3.3 lists them) | pair, link a device |
| Asks you · Review it · Paused · Failed · Agent closed · Waits · 3:40 pm (tooltip and card words; never printed in rows) | Asks permission, Ready to check, Step failed, halted |
| the agent's logo | agent mark, agent icon (in the UI); "mark" stays a docs word for the monogram fallback |
| the usage, devices and memory items (bottom bar) | gauges, pills |
| route, stop | flight, flyway, chain, plan (for a route), line (as a noun) |
| Routes › Canvas | the Sky, the Overview (in the UI) |
| the top box (the always-there box that splits and sends; "Dispatch" is its name in docs and Settings); `@name`; Send to <session> | the Router |
| New; Incoming (Arrived · Scheduled); Your list › Ideas | Intake, templates (in the UI), New work (as a window name) |
| Let the agent fix it | Ask agent to fix, fix it |
| working | flying |
| the upper bar, the lower bar, the bottom bar | the top bar (for either one alone), the status bar, footer |
| Memory 11.8 / 25.4 GB | Mem |
| account, pool (docs only), kept for sessions you start, left out of rotation | profile, reserve, paused (for accounts) |
| moved for memory; Bring back | offloaded, handoff (in the UI) |
| terminal | tmux (in the UI) |
| **Running by itself** (the page of everything unattended); Stop | Running routes, Autopilot, background jobs, Kill |
| **Run it again** | Retry, Rerun |
| "Looks great: commit, push, open PR" (the word, a colon, how far) · "Do it anyway: …" when a check failed | Approve & ship, Ship it (alone), Force |
| also changed by <session> · N files import it | conflict (before there is one), blast radius, the Map |
| a team: the lead and its workers · Pause team · Close the lead and its 3 workers | swarm, children, sub-agents (in the UI) |
| While you were away | Catch up, Digest, Recap |
| About this page | Tour, Guide, Coach |
| since when ("12 min" on a row that waits) | age, elapsed, running time |

The lint (`scripts/check_words.py`, in CI) fails on these words in a UI string of
the web, the phone or the CLI, matched as written (case and whole words), and
on a state's word written out instead of looked up in the table. An old word
kept on purpose so a search still finds it (Settings search lists "your
devices" so a person who types it lands on Your computers) is marked
`/*w:old*/` after the string; the mark is refused outside
`frontend/src/components/palette/`, so it never hides a word a person reads:

<!-- words:banned (generated from frontend/src/words/words.json by scripts/check_words.py --write: edit the JSON, not this table) -->
| Not | Say |
|---|---|
| Asks permission | Asks you |
| Ready to check | Review it |
| Step failed | Failed |
| Halted | Failed |
| Awaiting task | Idle |
| Retry | Run it again |
| Rerun | Run it again |
| Ask agent to fix | Let the agent fix it |
| Approve & ship | Looks great: commit, push, open PR |
| Autopilot | Running by itself |
| Running routes | Running by itself |
| background jobs | Running by itself |
| Kill | Stop |
| Decisions | Needs you |
| Inbox | Needs you |
| waiting for you | Needs you |
| Perched | Needs you |
| this device | This computer |
| This device | This computer |
| Your devices | Your computers |
| Add a device | Add a computer |
| your devices | your computers |
| add a device | Add a computer |
| another device | another computer |
| your other devices | your other computers |
| my devices | my computers |
| My devices | My computers |
| every device | every computer |
| each device | each computer |
| device name | computer name |
| Devices & people | Computers & people |
| DEVICE | COMPUTER |
| low on memory | Memory: tight |
| short on memory | Memory: tight |
| under pressure | runs short |
| overloaded | CPU: busy |
| Flew | Moved to |
| offload | Move to |
| Offload | Move to |
| offloaded | moved for memory |
| Offloaded | Moved for memory |
| send away | Move to |
| Move it back | Bring back |
| Keep it here | Don't move it |
| Repo stats | Reports |
| Optimizer | Reports |
| To-dos | Your list |
| agent mark | the agent's logo |
| agent icon | the agent's logo |
| Flight | Route |
| Flyway | Route |
| Cancel flight | Stop |
| the Sky | Routes › Canvas |
| the Overview | Routes › Canvas |
| the Router | the top box |
| Intake | New |
| New work | New |
| the status bar | the bottom bar |
| Mem | Memory |
| blast radius | N files import it |
| the Map | also changed by <session> |
| swarm | a team |
| Swarm | A team |
| sub-agents | workers |
| Catch up | While you were away |
| Digest | While you were away |
| Recap | While you were away |
| Tour | About this page |
| Coach | About this page |
| running time | since |
<!-- /words:banned -->

## About this page (SPEC §10.3)

Each view's **About this page** card (the lower bar's right end; Help ›
About this page) says three things: what the page is for, its one rule, and
where its numbers come from, then links to the docs page named here. The
card, the Help menu and these docs read the same sentences from the words
table. A card opens only when asked for and closes on Esc.

<!-- words:pages (generated from frontend/src/words/words.json by scripts/check_words.py --write: edit the JSON, not this table) -->
| Page | What it is for | Its one rule | Where its numbers come from | Docs |
|---|---|---|---|---|
| Terminals | Every session as a pane: the agent's own terminal, where you type to it as you would in a shell. | Keys typed into a focused pane go to the agent, so ? there is the agent's own help; Ctrl+/ opens MindFlock's shortcuts from anywhere. | Auto shows up to 4 panes: the session you are in and the ones that have waited on you longest. The sidebar lists every session; the rest keep running. | `web-ui.md` |
| Terminals (legend) | Each row's sign is its state: every state above. Route dots, one per stop: done done · working working on it · attn needs you · danger failed · future still to come | — | The percentages at the bottom right: how much of each agent's 5-hour limit is used (the week's, on a plan with only a weekly limit). At most two agents, the one with the least room first; an amber dot at 80% or more. | — |
| Incoming | Work that arrived: tickets, pull requests and issues from the sources you connected, and what runs on a timer (Scheduled). | Nothing here starts by itself unless you turn on Auto-start for its source, or a schedule on Scheduled starts it. | Arrived counts the new tickets, pull requests and issues; Scheduled counts what runs on a timer. A count hides at 0. | `ingestion-pipeline.md` |
| Routes | A route is a list of stops a session goes through by itself: write the code, run the tests, open a pull request, and so on. | A stop that needs you holds the route and puts a card in Needs you; the route goes on once you answer. | The number on the Routes tab is the sessions on a route now. Saved counts your saved routes; Running by itself counts everything that works or starts without you, not only sessions. | `flights.md` |
| Canvas | The Canvas draws every session's route on one board: each line is a session, each dot a stop, and the bird flies over the stop it is on now. | Picking a route here starts it at once, with Undo in the toast. A stop you add here is for that session only; to change a saved route, edit it on Saved. | It has no counts: a line is as long as its route, so a longer line has more stops, and the solid part is how far it has come. | `flights.md` |
| Needs you | Everything that waits on you, in one list: questions, stopped sessions, work to check, and items from your own list. | Keys answer only the card in front of you. A Yes that sends work off this computer is never plain Y: Shift+Y on a clean card, or a click. | The count is every card in the list: the same number as the bell, the phone and the app's badge. | `web-ui.md` |
| Your list | Your own to-dos, notes and ideas, kept beside what the agents ask of you. | Couldn't do and Left over live here too: what a session could not finish, and finished sessions you can tidy up. | The count beside Your list is the items still open. | `web-ui.md` |
| Projects | Each piece of work and its finish line: which one is slipping, why, and what to tell the person waiting for it. | A project is Done only when every point of its finish line has proof: merged, deployed, checked live, or you saying it works. Stuck always means nobody's move. | Every state word and count comes from facts MindFlock already has (merges, deploys, live checks, cards, your answers), across your computers; each fact shows its age. | `web-ui.md` |
| Numbers | Projects' numbers: Repositories, Work, Sent back, Usage and Couldn't do. | Export, at the right of the tabs, saves the open tab as a CSV file. | Counted across your computers and kept for 180 days. | `web-ui.md` |
<!-- /words:pages -->

### Bird words

Bird words stay only where they are already loved and harmless: theme names,
"Welcome to your flock", "Back to your flock" (Settings), "Join your flock",
"landed", "Your first bird is flying". Everywhere else plain words: "working",
not "flying"; "paused", not "perched"; "route", not "flight" or "flyway";
"Moved to mac-mini", not "Flew to mac-mini".

## Words from 0.x

The list decided by the owner on 2026-11-03 (it replaced
`ux-lab/round-consolidate/VOCAB.md` of 2026-11-02). Its rows still hold where
1.0 says nothing.

### What 1.0 replaces

| 0.x word (below) | 1.0 word |
|---|---|
| **Decisions** (the place) | **Needs you** (the one list); its groups: Waiting on you · Stopped or failing · To check · From your list |
| "Waiting on you" in the *Never say* column of **Needs you** | allowed again as the name of a Needs you group |
| **Step failed** | **Failed** (the state word); the card's buttons are in the word set |
| **Retry** | **Run it again** |
| **Skip** (on a stop) | **Skip this stop** |
| **Stop the route** (cancel a running route) | **Stop** (the action); on a failed stop's card: Friendly **Stop here…**, Plain **Stop the route…** |
| **Goes as far as** | the four built-in routes **Commit** · **Push** · **Open a PR** · **Merge when green** in the route picker (its chip 0, **Just the agent**, was Off); "<word>: commit, push, open PR" on the review Yes (how far, after the colon); `--far` in the CLI |
| **Overview** (and "the Sky") | **Routes › Canvas** |
| **Find a session** | **the top box** |
| **this device**, device | **computer**: Your computers, This computer, Add a computer ("Your phone" stays its own item) |
| **Incoming work** | **Incoming** (Arrived · Scheduled) |
| **Schedule** | **Incoming › Scheduled** |
| **template** (in the UI) | **New**; **Your list › Ideas** |

"The picture in one breath" below still says "the Overview". The 1.0 first-run
copy replaces it; until then the code that pins it (`frontend/src/lib/onboarding.ts`)
keeps the 0.x words.

### The picture in one breath (0.x)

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

### The 0.x words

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
| **Starts:** By hand / Ticket / Schedule / … | what starts a saved route. Its **Starts** row in the route's editor (Routes › Saved; the *When “<route>” starts* dialog retired into it) asks **By hand** · **On a schedule** · **When something happens** (then *A ticket*, *A pull request*, *An issue*, *Main moves*, *Main is red*, *A hook fires*); its on/off is **Starts by itself** (off = Paused) | Takes off… (as a dialog/menu name; "takes off" may stay as a verb in a sentence); a switch labelled *Paused* |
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
| **Just the agent** · **Commit** · **Push** · **Open a PR** · **Merge when green** | how far a session's work goes by itself, as routes in the route picker (1.0: they replace "Goes as far as"; the lane machinery carries them out) | Goes as far as, Fast-track (as a noun/control name), autopilot, depth, Agent only (for Just the agent) |
| **Merge when green** | the route that merges once checks pass | Merge (as the route) |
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
