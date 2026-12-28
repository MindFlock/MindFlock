# Moving to 1.0

This page is for you if you used MindFlock 0.24 and are updating to 1.0. It
says what stays the same, where each thing moved, the new names, what the
update never turns on by itself, how to get an old look back, and how to go
back to 0.24.

1.0 is not released yet. This page describes the 1.0 work as it stands.

## In one minute

- **Nothing you used is gone.** Some things moved, some have a new name, and a
  few sit behind a switch in Settings › Experimental.
- **Your sessions keep running** through the update. Your settings, keys,
  accounts, routes, schedules, ideas and notes stay as you left them.
- **The window has three bars.** The upper bar is for doing things: **+ New**,
  the box in the middle, the bell, ⋯ More, Help and Settings. The lower bar is
  where you are: **Incoming › Routes › Needs you**, then **Terminals** and
  **Reports**. The bottom bar tells you what is true right now: the session you
  are on at the left, and usage and your computers at the right.
- **Decisions is now Needs you.** It shows one card at a time, and every
  button says what it will do.
- **The Overview is now Routes › Canvas.**
- **The Router is now the box at the top.** Its name in the docs and in Settings
  is Dispatch.
- **One thing works differently:** a route you pick now starts at once. In
  0.24 it waited until you pressed Run. See
  [A picked route starts at once](#a-picked-route-starts-at-once).

The first time you open 1.0, a sheet called **MindFlock 1.0: what moved**
lists eight of these changes. **Show me** points at the new places once. Help ›
**What's new in 1.0** opens it again.

## What stays exactly as it was

- **Your sessions.** An update restarts the server, not your agents. Each
  session keeps its screen, its waiting question and its place on a route.
- **Your settings.** This includes your theme, light or dark, bird and accent.
  It also includes the sidebar's bars and their order, the tile head, budgets,
  sleep and close times, and your folders.
- **Your keys.** A key you changed in 0.24 still does what you set it to. The
  Ctrl+K chords (Ctrl+K C to commit, Ctrl+K P to push, and so on) and
  Alt+1…9 are unchanged.
- **Your accounts.** Your default account, the account each session runs
  under, and your keys all stay as they were.
- **What starts by itself.** Ticket sources, schedules, saved routes on a
  schedule or a hook, and ideas set to start by themselves all keep running.
  Each one does exactly what it did in 0.24.
- **Your notes and lists.** To-dos (now **Your list**), follow-ups, review
  notes, notes on the canvas, renames and Recently closed are all kept.
- **Links you saved.** Old addresses open the new place. For example, `#sky`
  opens Routes › Canvas, `#decisions` opens Needs you, `#intake/tickets` opens
  Incoming › Arrived › Tickets and `#schedule` opens Incoming › Scheduled.
- **The `mindflock` command and the MCP tools.** Every 0.24 command still
  works. Every MCP tool keeps its name. The server still answers every API
  call that 0.24 answered, so scripts and the phone keep working.
- **The sidebar's Tools bars.** If you had Tickets, Assistant, Shared files or
  an extension's bar showing in 0.24, it still shows. A new install starts with
  them off.

## Where things are now

Find the thing you used to click in the left column.

### The main views

| In 0.24 you clicked | In 1.0 |
|---|---|
| The view switch › Terminals | Lower bar › **Terminals** (Ctrl+Y cycles there) |
| The view switch › Overview | Lower bar › **Routes** › **Canvas** |
| Decisions | Lower bar › **Needs you** (Alt+J) |
| Incoming work | Lower bar › **Incoming** (Alt+I) |
| Schedule | Lower bar › **Incoming** › **Scheduled** (Alt+S) |
| Ideas | Needs you › **Your list**, the **Ideas** section (Alt+T) |
| To-do, Your list | Needs you › **Your list** (Alt+T) |
| The Router (Alt+P) | The box in the middle of the upper bar (Ctrl+Space, ⌘K on a Mac, or Alt+P) |
| The command palette (Ctrl+P) | The same box: Ctrl+P opens it. Its last row, **All commands…**, lists every command |
| Find a session (`/`) | The same box: type a name, or press `/` |
| A route's Running list | Lower bar › **Routes** › **Running by itself** |
| The Usage and Workflow bars | Lower bar › **Reports** (Projects · Work · Sent back · Usage · Couldn't do) |
| Settings (a dialog) | Upper bar › gear (Ctrl+,). Settings is now a page with a search box (Ctrl+F) |

### The upper bar of 0.24

| In 0.24 you clicked | In 1.0 |
|---|---|
| The theme button | Upper bar › ⋯ More › Light theme or Dark theme, or Ctrl+Shift+L |
| The usage gauge | Bottom bar › the usage item at the far right |
| The CPU and memory gauges | Bottom bar › the computers item, or › **This computer** › **Details** |
| The version number | Upper bar › Help (?): the version is at the foot of the menu |
| The Schedule button with its failed count | Incoming › Scheduled; the tab shows how many runs failed |
| The Ideas button | Needs you › Your list › Ideas |
| "Left over — tidy up" | Needs you › Your list › **Left over** |

### A session

| In 0.24 you clicked | In 1.0 |
|---|---|
| The pane header's next-step button (Commit… / Push / Open PR) | Tile ⋯ › **Git** › Commit… / Push / Open pull request… (Ctrl+K C / P / R still work) |
| "Goes as far as" on the pane header | The route chip on the tile's status line, or Tile ⋯ › **Route** › Put on a route… |
| The Workers button | Tile ⋯ › **Workers** (Alt+G still works) |
| The account chip | Tile ⋯ › **Account** (the chip comes back once you switch) |
| The memory and cost numbers on the header | Tile ⋯ › **Memory** and **Cost**. Settings › Appearance › Tile head pins them back |
| ↺ Reset a stuck session | Tile ⋯ › **Reset** |
| The Map tab | Its facts are on the **Diff** tab: "also changed by …" and "N files import it". The tree picture needs Settings › Experimental › **Code tree** |
| Session menu › Move to device… | Tile ⋯ › **Move to ›** a computer, or drag the row onto a computer in the sidebar |
| The marks on a sidebar row (checks, ports, background job…) | Rest the pointer on the row for a moment. A card opens with the marks, and each mark is a button |
| The ★ on a favourite's row | The row's hover card says "In Favorites". The list is at the sidebar foot › Favorites |
| Panes on screen, in the sidebar foot | Lower bar › **Terminals ▾** › Panes on screen |

### Cards and routes

| In 0.24 you did | In 1.0 |
|---|---|
| Approve / Reject with → / ← | **Y** / **N** (→ and ← still work in this release) |
| Later (↓) | **Not now** (J or ↓) |
| Steer (↑) | **Tell it something…** (S). The card stays open |
| Retry on a failed stop | **Run it again** (R) |
| Let the agent fix it | **Please fix it** (with Plain button words: Let the agent fix it) |
| Looks good, Send back… | **Looks great: …** and **Not quite…**. The words after the colon say how far the work goes |
| Have an agent check all | On a card to check: ⋯ › **Have an agent review it** |
| Pick a route, then ▶ Run | Pick a route. It starts at once, and you have 10 seconds to undo |
| Saved routes on the Overview's shelf | Lower bar › **Routes** › **Saved** |

### Settings

Settings has five groups: **You**, **Agents**, **Work**, **Computers &
people** and **MindFlock**. Use the search box if you can't find something.
These are the moves people ask about:

| 0.24 screen | 1.0 section |
|---|---|
| General › budgets, Resume when usage comes back | **Accounts & limits** › Spending |
| General › keep awake, fair CPU share, sleep after | **Health** › This computer |
| Agent orchestration | **Agent teams** |
| Connections | **Connections**, its own page under Work |
| Doctor | **Health** › Tools on this computer |
| Workspace, Editor | **Projects & git** |
| Workspace › Goes as far as | **Routes & checks** |
| Your devices | **Your computers** |
| Your devices › Placement › Offload | Your computers › **When this computer runs short** |
| Security | **Access & security** |
| Updates & restart | **Updates** |
| "Show all settings" | Not needed: every section is always listed. Extra rows sit under each card's **More options** |

## New names for old words

| 0.24 said | 1.0 says |
|---|---|
| Decisions | **Needs you** |
| Overview, the Sky | **Routes › Canvas** |
| Router | **the top box** (Dispatch in the docs and in Settings) |
| Intake, Incoming work | **Incoming** (its tabs: Arrived · Scheduled) |
| Schedule, templates | **Incoming › Scheduled**; a template is a **saved setup** in New |
| To-do | **Your list** |
| Goes as far as | a **route**: Commit, Push, Open a PR or Merge when green. "Just the agent" means no route |
| Agent only | **Just the agent** |
| Retry, Run again | **Run it again** (a stop or a route); **Try again** when a list did not load |
| End route, Stop the route… | **Stop** (one route); **Stop all** (everything that runs by itself) |
| New work (the Settings section) | **New** |
| Approve & ship | **Looks great: commit, push, open PR** (the words after the colon say how far) |
| Running routes, Autopilot | **Running by itself** |
| Ready to check | **Review it** |
| device, machine | **computer**: Your computers, This computer, Add a computer |
| offload, send away | **Move to ›** and **Bring back** |
| low on memory, overloaded | memory is **tight**, the CPU is **busy**, this computer **runs short** |
| Repo stats, Workflow, Optimizer | **Reports** |
| Tour, Guide | **About this page** (at the right end of the lower bar) |
| flying | **working** |

The full list is in [vocabulary.md](vocabulary.md).

## What the update never turns on by itself

The update was checked on a copy of a real 0.24 home ([how](qa/1.0-migration.md)).
It does none of these:

- **No session starts or wakes up.** That is true when the agents keep
  running, and after a restart of the computer too.
- **Nothing is committed, pushed or merged.** No branch moves in any repo.
- **No idea starts by itself** unless you had that switched on in 0.24. If
  you did, the What moved sheet says so: "Your ideas still start by
  themselves. Turn that off in Your list."
- **No route moves on.** A route paused before Push stays paused. A stop that
  waits for you still waits, and a timed wait keeps its time.
- **No account switches.** If an account hits its limit, its sessions wait
  for the reset, as in 0.24. Switching to another account happens only if you
  set an account pool to **Switch and continue** in Settings › Accounts &
  limits. A 0.24 setting of "auto", which did nothing in 0.24, is read as
  **Ask me**.
- **No session moves to another computer**, and no computer is set to take
  sessions from this one. Needs you asks once for each computer you linked:
  "Can mac-mini take sessions when this computer runs short?" Only a
  Yes turns it on. You can change it later in Settings › Your computers ›
  When this computer runs short › **Move them to**.
- **No new notification.** "Work ready to check" stays off for you. It is on
  only for new installs.
- **No birds appear on the Canvas.** Birds on the Canvas stays off unless you
  turn it on in Settings › Appearance.
- **Your theme is not changed.** A new install starts dark, with the Swallow
  bird and the violet accent. You keep whatever you had.

### A picked route starts at once

This is the one change in behaviour, and it is on purpose. In 0.24, picking
a route for a session made it wait until you pressed ▶ Run. In 1.0 the route
starts as soon as you pick it, and you have 10 seconds to undo.

To get the 0.24 way back, turn on Settings › Experimental › **Picked routes
wait for Run**.

### Y and work that leaves your computer

In 0.24, Y approved any card. In 1.0, Y does not press a button that pushes,
opens a pull request or merges. You click that button. On such a card with
no failed check, the button shows ⇧Y and Shift+Y presses it.

## Getting the old look back

These switches bring back how something looked or worked in 0.24. All of them
start off for a new install.

| To get back | Turn on |
|---|---|
| The state word on each sidebar row ("Asks you", "Failed") | Settings › Appearance › Optional items › **Show the state word on rows** |
| How long each session has run, on its row | Settings › Appearance › Optional items › **Show running time** |
| The version beside the logo | Settings › Appearance › Optional items › **Version in the bar** |
| Memory and CPU numbers when nothing is wrong | Settings › Appearance › Optional items › **Memory and CPU when calm** |
| A one-click Schedule button with its failed count | Settings › Appearance › Optional items › **Scheduled button in the bar** |
| A one-click Ideas button | Settings › Appearance › Optional items › **Ideas button in the bar** |
| The sidebar's Tools bars (Tickets, Assistant, Shared files, extensions) | Sidebar foot › ⚙ Customize, which opens Settings › Appearance › **Sidebar**; switch a bar on there |
| Numbers on the tile head (memory, cost, diff) | Settings › Appearance › **Tile head** |
| The card button words of 0.24 ("Looks good", "Send back…") | Settings › General › Card buttons › **Plain** |
| A picked route that waits for Run | Settings › Experimental › **Picked routes wait for Run** |
| The Map tab's tree picture | Settings › Experimental › **Code tree** |
| The Canvas or Needs you in its own window | Settings › Experimental › **Views in their own window** |
| Queue loops (Loop, every N min) | Settings › Experimental › **Queue loops** |
| System logs as a pane | Settings › Experimental › **Logs as a pane** |
| A block per linked person on the Canvas | Settings › Experimental › **People blocks on the Canvas** |
| Each computer's fit score and report | Settings › Experimental › **Placement details** |
| Mirror, joint tasks and contracts with a linked person | Settings › Experimental › **Tasks shared with a linked person** |
| Trusted Tailscale accounts, remote control or a pasted token | Settings › Experimental › **Other ways to trust a computer** |
| The phone page as it was | On the phone: ⋯ › Experimental › **Classic layout** |

If you used your own extensions or shell hooks in 0.24, their switches
(**Your own extensions**, **Shell hooks folder**) are already on. Settings ›
Experimental marks them "you used it before".

Three things from 0.24 are gone on purpose: the bird on the Workers button
and on the route strip, tours that open by themselves, and "Replay a tour".
**About this page**, at the right end of the lower bar, explains each screen
instead. To see the welcome again: Settings › General › **Show the welcome
again**.

## Keys

| Key | In 0.24 | In 1.0 |
|---|---|---|
| Ctrl+P, Ctrl+Shift+P | Command palette | The top box (same key) |
| `/` | Find a session | The top box, sessions first |
| Ctrl+Space (⌘K on a Mac) | — | The top box |
| Alt+P | The Router | The top box |
| Alt+J | Decisions | Needs you |
| Ctrl+Y | Terminals ⇄ Overview | Cycles Terminals → Routes → Needs you |
| Alt+R | — | Routes |
| Alt+N, Ctrl+N | New | New |
| Alt+I | Incoming work | Incoming |
| Alt+S | Schedule | Incoming › Scheduled |
| Alt+T | Your list | Needs you › Your list |
| Alt+A | — | Go to the card in the corner, so Y and N answer it |
| Ctrl+Shift+L | — | Light or dark theme |
| → ← ↑ ↓ on a card | Approve, reject, steer, later | **Y**, **N**, **S** (tell it something), **J** (not now). → and ← still answer in this release |
| Ctrl+K and a letter | Commit, push and the rest | Unchanged |

There is no default key for the Canvas. Give it one in Settings › Keyboard ›
Navigation › **Canvas**; that key then goes to the Canvas and back.

## Going back to 0.24

1.0 keeps 0.24's files readable, so 0.24 can open your home again. Your
settings, keys, accounts, notifications, ideas, templates, routes, notes and
Recently closed all come back as they were.

1. First stop updates from bringing you forward again. In 1.0, set Settings ›
   Updates › **Install updates** to **Off**. Or run:

   ```bash
   mindflock update --auto off
   ```

2. Install 0.24 over 1.0:

   ```bash
   mindflock update --ref v0.24.0
   ```

   This restarts the server and leaves your sessions running. With the
   desktop app, download 0.24 from the
   [releases page](https://github.com/MindFlock/MindFlock/releases) and
   install it over 1.0.

Two things to know:

- Settings that only 1.0 has (for example the Experimental switches) are
  dropped the first time 0.24 saves its settings, which it can do by itself
  soon after it starts. 0.24 cannot keep keys it does not know. Nothing you set in 0.24 is lost.
- 0.24 marks the 1.0 What's new as seen.

## Something missing?

Every 0.24 item was checked, one by one, against 1.0. The list, with the way
to each thing now, is in [qa/1.0-parity.md](qa/1.0-parity.md). If you still
can't find something, type its 0.24 name in the top box. If that finds
nothing, use Help › **Report a problem…**.
