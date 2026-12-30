# Web UI guide

**MindFlock runs AI agents for you, several at once, side by side.** Each
**session** is one agent on one task, on its own branch (its own copy of the
code). Its **route** is the steps the work goes through until it is merged:
the agent, its checks, your OK, the pull request (PR). Everything that waits
on you is in one list, **Needs you**.

The first part of this page is a short tour of MindFlock 1.0 for a person
using it. The rest is the [reference](#reference-how-each-screen-is-built):
how each screen is built, for developers and tests. Updating from 0.24? Read
[Moving to 1.0](moving-to-1.0.md) first. The words follow
[vocabulary.md](vocabulary.md).

## The window

The window has three bars and a sidebar.

- **The upper bar** is for doing things. From the left: the MindFlock logo
  (it opens What's new), the sidebar button (Ctrl+B), **+ New** (Alt+N), the
  **top box** in the middle (with the microphone at its end), the bell,
  **⋯ More**, **Help** (?) and **Settings** (the gear, Ctrl+,).
- **The lower bar** says where you are: **Incoming › Routes › Needs you**, then
  **Terminals ▾** and **Reports**. The open view's own tabs sit in the middle
  of this bar. **About this page**, at the right end, explains the screen you
  are on.
- **The bottom bar** says what is true right now. At the left: the branch,
  route and ports of the session you are on. At the right: how many sessions
  are working, your computers, and your usage. It has no colour except an
  amber dot when memory is tight or usage is at 80% or more.
- **The sidebar** lists your sessions, grouped by computer. Each row has a
  status icon, the name and one line about what it is doing. Rest the pointer
  on a row for a moment and a card opens with the rest: checks, ports, a
  background job, and so on. Right-click a row for its menu. Tick a row's box
  (it shows on hover, or on every row once one is ticked), or Ctrl+click or
  Shift+click, to select several; the sidebar head becomes the bar for them.
  The foot of the sidebar has **Finish setting up**, ⚙ **Customize**,
  **Favorites** and **Recently closed** (Ctrl+Shift+T reopens the last one).
  **Finish setting up** lists what is left: Connect GitHub, Connect your
  tracker and Your phone say **Not set up yet** until you set one up (it is
  ticked) or skip it; its count goes down only then.

The status icon's tooltip is the state's word: **Working**, **Asks you**,
**Paused**, **Review it**, **Failed**, **Agent closed**, **Waits**, **Idle**,
**Asleep**, **Landed** or **Moving**.

**Closing a session** (Tile ⋯ › Close session…, or its row's menu) shows
**Undo** for a few seconds. After that, **Recently closed** at the foot of the
sidebar has **Reopen** on each one, and Ctrl+Shift+T reopens the last.

## What the colours and icons mean

Colour says what state a thing is in, nothing else. **Amber** means it needs
you. **Red** means it failed. **Green** means it is done. Grey is quiet:
idle, still to come, or nothing to do. A choice you made yourself, like
pausing a session, is never painted as a problem.

Each session row has an icon for its state. Rest the pointer on it for the
word:

- **Working:** the agent is in a turn.
- **Asks you:** it stopped on a question, a permission, a plan or a choice.
  It is in Needs you.
- **Paused:** it stopped before a stop because you asked it to.
- **Review it:** it finished, and there is work to check.
- **Failed:** a stop failed, and it will not go on by itself.
- **Agent closed:** the agent ended. It will not start again by itself.
- **Waits:** it will start or go on by itself: when an account's limit
  resets, when there is memory, or when its turn comes.
- **Idle:** nothing to do. Your turn, if you want one.
- **Asleep:** it was idle and was put to sleep to save memory. It wakes on
  your next message. See [When memory or CPU is tight](#when-memory-or-cpu-is-tight).
- **Landed:** its work is merged or closed out.
- **Moving:** it is on its way to another computer.

A session on a route has a row of dots, one per stop: green is done, white
is working on it, amber needs you, red failed, grey is still to come.

The percentages at the bottom right of the window are how much of each
agent's 5-hour limit is used (the week's, on a plan with only a weekly
limit). An amber dot shows at 80% or more.

Terminals › **About this page** (at the right end of the lower bar) shows
the same legend, with the icons.

## Terminals and a session's tile

**Terminals** shows your sessions side by side, each in a **tile** (also
called a pane). Terminals ▾ in the lower bar sets how many are on screen:
**Auto** shows up to 4 (the session you are in and the ones that have waited
on you longest), or pick 1, 2, 3, 4, 6 or 9. The rest keep running, and the
sidebar lists them all. Ctrl+Y cycles Terminals → Routes → Needs you.

A tile has:

- **Its head:** the name, the branch, and tabs: the agent's terminal, **Shell**,
  **Diff**, and **Route** when it is on one. Its **⋯** menu holds **Route**,
  **Git** (Commit…, Push, Open pull request…), **Verify**, **Account**,
  **Move to**, **Workers**, **More** and **Close session…**.
- **Its status line:** one sentence about what the agent is doing. When it
  waits for you, the card is right there, with its two buttons. When it is on
  a route, a short line shows the route and the stop it is at.
- **The terminal itself:** the agent's own terminal. Type to the agent as
  you would in a shell.

## Needs you

**Needs you** (Alt+J) is one list of everything that waits on you, in four
groups: **Waiting on you**, **Stopped or failing**, **To check** and **From
your list**. The lower bar's count is that list's count. An agent that waits
on your answer (a permission, a question, a choice, a plan) always comes first,
before any other card, even in the moment before the server lists its ask.

- **One at a time** shows one card. **All at once** shows them all.
- The list of everything that waits on you is the one column on the left: it
  takes the session sidebar's place while Needs you is open, and the sidebar
  comes back as you had it when you leave. The sidebar button (and its key)
  hides and shows that list here.
- Every card has two buttons, and each says what it will do: "Sure, just this
  once · Runs this one command". **Y** presses the main button and **N** the
  other one. **J** is **Not now** and **K** goes back one card. **S** is
  **Tell it something…**, and **Z** undoes your last answer while that is
  still possible.
- Y never presses a button that pushes, opens a PR or merges. Click that one.
  On a card with no failed check, the button shows ⇧Y and Shift+Y presses it.
  A permission follows its command: a push takes Shift+Y, and a command that
  can't be undone or reaches past this computer (rm, `git reset --hard`, a
  deploy, publishing, infrastructure, merging a PR) takes no key, only a
  click. The answer block's numbers follow the same rule (Shift with the
  number for a push; a click for the rest), in Needs you, the corner and a
  tile's Shell or Diff tab; No is always one key. A tile whose terminal
  shows the prompt takes no key of MindFlock's: its keys are the agent's.
- MindFlock's own questions ("Can mac-mini take sessions when this computer
  runs short?", "Move search-index to mac-mini?", "Continue on Work?") are
  cards in **Waiting on you** like the rest, with the same two buttons and
  keys as on the phone. Every card the count counts is a card you can answer
  here.
- A session that finished its turn with files it did not commit gets a card
  in **To check**: "Add the stats client: 3 files changed, not committed yet",
  with **Commit it** (it commits them on its branch; nothing is pushed, so a
  plain Y presses it) and **Not yet…** (your why goes to the agent). It never
  shows while the agent works, asks, or has a check card of its own.
- **An agent that waits on you is answered in one block**, the same in Needs
  you, in a tile and on the phone. It lists the terminal's own answers,
  every one, in its order, with its number and full words, and under each
  what it allows ("From now on, it runs “uv add” commands in acme-api without
  asking."). Each fact is said once: the card's headline is short ("Wants
  to run a command", "Has a question for you"), the paragraph says what it
  is for and what is risky, and the block shows the exact command and where
  it runs; the agent's reason and the risk show in the block only when the
  paragraph does not say them. A permission is amber and asks **Allow
  this?** over the exact command, or the file's change as a short coloured
  diff; its No has the box to say why right under it. A question is in the
  accent colour: its question is the block's title, with "1 of 2" quiet
  beside it, its boxes show a tick when ticked, and it has one text field,
  **Type your own answer**, opened by **Type something else** or **Chat
  about this**. On a later step the steps already answered stay readable,
  with **Back to change it**. Answers are in the card's body size. **What it
  said before it asked** shows its last message, whole, with its task.
  Number keys press an answer, Enter sends the box's words or goes on, Esc
  leaves a box; the answer shows as sent at once. In a tile whose terminal
  shows the prompt it is one slim line of numbered answers, never two rows:
  the answers that don't fit go under **More**, whole (a tile's Shell or
  Diff tab shows the whole block, `TileAnswer`). A prompt MindFlock can't read shows the live terminal. On
  the phone the card draws the same block; a question with steps or boxes,
  **Type something else**, **Chat about this** and a question in words open
  the phone's question sheet, never "answer it in the session". The corner
  pop-up answers a plain permission with **Yes** and **No** (Y and N; its No
  needs no why), and a short prompt in place (a folder to trust, a one-step
  question, a question in words that fits); a push, an rm or a deploy, an
  edit, a plan, steps or boxes keep **Answer**, which opens Needs you on the
  card. Its **Later** sits on its head's line. The bell's and
  the to-do rows' strips draw the same block, never a window. When several
  sessions ask the very same command, the block offers **Yes in all 3** and
  names them, on the phone too.
- A card can show up in the corner of any view. **Alt+A** goes to it, so its
  keys answer. It never covers a button, link or field of the page: with one
  under the bottom right it goes to the top right, under the two top bars,
  and with both corners taken it folds to one line (the name, **Answer**,
  ✕); where even that line would cover the end of a line of text, as in a
  200 % window, the line is shorter (240 px, without "asks you · when"), and
  only when that too has no clear place does it wait until one is clear. A
  line drawn only of box rules (the one a CLI draws over its input) is not
  text it must leave clear. It may sit over a terminal, even one that fills
  the screen (only the pane you type in moves it). It never repeats an ask the page shows itself, such as a Needs you
  row on Routes › Running by itself.
- Each card's body is a short paragraph in reading size, with only what the
  card doesn't already show: what the work is, why it asks now, and what is
  risky or can't be undone. Never the time, what the buttons do, or the
  headline again; one short sentence, or none, is fine. The phone shows the
  same words. A card to check keeps its changed files and checks under
  **Details**, shut, with one line ("6 files changed, checks: all 2
  passed"). A command it wants to run stays on the card, whole.
  - *What it was asked* is the prompt this turn works on: the newest one
    typed in the session (yours, or a lead's MindFlock message), not the one
    it started with. An order reads "You asked it to fix the sum line." or
    "lead asked it to delete the old cart test and run the suite."; anything
    else is quoted, never glued onto a verb ("You asked: “the --total flag
    prints a sum line”.").
  - *What it wants to do* is read from the command itself, worst part first:
    "It wants to delete the folder build, then run npm test." or "It wants
    to force-push over main, and run npm test." A program MindFlock can't
    read is said to be unknown and shown ("It wants to run acme-sync --all,
    which MindFlock can't read."), never guessed harmless.
  - MindFlock's own heavy-job slot (`…/mindflock-slot --pool heavy … --`)
    never stands in front of a command: the card, the corner, the phone and
    the paragraph show and read the command the agent asked for.
  - *Finished work* says the agent's closing words: what it did and every
    caveat it gave ("The pull request step is my assumption…"), file lists
    and tables left out. A worker's line in a lead's Thread says "stopped ·
    it said: “…”", and "stopped without a report" only when it said
    nothing.
- A question is answered in its card: every step, every option with its
  description, the boxes of a multiple choice, *Type something* with its text
  box, and **1–9** / **Enter**. After an answer the card moves to the
  question's next step in place: it is not marked "This changed", nothing
  stays highlighted from the step before, and no other card comes on top
  before the review step is sent (a moment with no prompt on the screen
  while the agent draws the next step is read again, not taken as answered). A dialog MindFlock cannot turn into buttons
  shows the session's own terminal in the card, under "MindFlock could not
  turn this one into buttons; answer it here."
- After an answer the next card shows "Sent to billing-export." With nothing
  left it says "Nothing waits on you." and which sessions are running.
- A card in a tile keeps every button whole, however narrow the tile: the
  buttons wrap onto another line, and a label longer than the card wraps
  inside its button.
- **The corner card** is one small card, 340 px wide: who asks, the question
  whole in up to three lines, **Answer** (opens it in Needs you at that card)
  and **Later**. Yes and No are there too only for a plain, safe pair whose
  labels fit; a push, a PR, a merge or a choice is answered in Needs you. A
  question too long for three lines says **Read it** and is never shown cut.
- **Your answers** lists what you answered. An answer you give while it is
  open shows there at once.

The words on the buttons have three sets: **Plain** (the 0.24 words),
**Friendly** (the default) and **Casual**. Pick one in Settings › General ›
Card buttons. The line under each button stays plain in every set.

## Starting work: New and the top box

**+ New** (Alt+N; Ctrl+N in the desktop app) opens Home's field with **New
session** chosen. Say what you want done and press Enter: it starts a session
on its own branch. Under the words, one card a line says what will happen:

- A new session's card shows its **project**, **computer**, **name**,
  **agent** and **route** as chips; press one to change it. The server reads
  them from your words (`POST /api/home/plan`); nothing is guessed by a model.
- When a session already does this work, the card says **Continue in
  billing-export** with why, and the button is **Continue there**. **Start a
  new one** sits beside it. A session that only may fit is named on a new
  card, with its own **Continue there**.
- Shift+Enter adds a line. **Several lines start several sessions**; the
  button says what one press does ("Start 2, send 1 to a session that fits").
- **@name** at the front sends the text to that session at once.
- What stops a start (a plain folder, an agent that isn't installed) is said
  on its card.
- **Options**: **All of New's choices…** opens New's full form with the words
  as its task (folder, branch, model, account, Plan first, launch flags,
  workers); **Save as an idea** keeps one idea a line in Your list; **Schedule
  it, save the setup or file a ticket…** opens New's window with the words.
- While New session is chosen, Home's thread folds to one line ("1 needs
  you · show") so the cards have the room; that line, or Escape, brings it
  back.
- **In the top box:** with Ctrl+P open, the **New session** chip (or
  Ctrl+N / Alt+N) shows the same cards under the box's words, and Enter
  starts what they say; the terminals stay in sight. Alt+N again goes back
  to sending. A start the server holds for a place says so in a notice
  with **Choose** while Home is not on screen.
- On a phone-narrow window + New opens New's window as before.

**The top box** in the middle of the upper bar (Ctrl+Space, Ctrl+P, `/` or
Alt+P; ⌘K on a Mac) does two jobs. Type a session's name, a command or a
setting's name to find it. Or type work for your agents and press Enter: it
is split into pieces and each piece goes where it fits. Tab changes where it
goes: to a running session, as new sessions, as an idea for later, or on a
schedule. In the docs and in Settings this is called **Dispatch**. What is
sent from the box is an entry in **Home**, with each part and where it went;
the empty box shows the last three, and Ctrl+Shift+Space opens Home.

- **Finding a session:** one or two words that are part of a running
  session's name ("migration" for db-migration, "schema", "migr") list
  **Open db-migration** first, and Enter opens it; **Send it** comes after.
  A word counts when it is a word of the name, the start of one, or a piece
  of three letters or more. Several sessions match: each gets its own Open
  row, the best first, and Enter never sends. A sentence of three words or
  more, or a word no name holds, is sent as before.
- **Stopping:** "stop", "stop all", "stop everything", "pause all" or "halt"
  lists **Stop all…** first: Enter opens Routes › Running by itself with its
  own confirm. "pause api-auth" or "close api-auth" lists that session's
  Pause or Close first. A request to stop is never sent to an agent and never
  starts a session.
- **Commands and settings:** when the whole text is one MindFlock has —
  "switch to light", "dark mode", "move billing-export to mac-mini" (a
  session's name and one of your computers), or a command's exact name such
  as "go to routes" — that is the first row, **Best match**, and Enter does
  it; **Send it** stays one row down. A task is
  never taken: "switch the invoice pdf to dark mode" or "move the auth code
  to a new module" are sent as before.
- **Where new work runs:** in the project the text names, else in the project
  of the session you are on.
- **Follow-ups go back to the session that did the work:** by its name, by
  two words of its task, or by one word no other session has ("did the
  migration finish?"). A session in the middle of a turn gets it next: it
  waits in that session's queue, and the line says so. One that is asleep,
  merged, or closed in the last 14 days is woken or reopened, and the line
  says that before anything is sent. When it could be two sessions, or the
  words point at nothing ("yes", "try again"), it is held and asks.
- **Short answers:** "postgres" goes to the one session whose question offers
  it, as your answer. A command, a permission or a plan is never approved
  this way.
- **Sent to the wrong session?** The **You sent: …** line on its tile has
  **Move it…**: pick the session it was for, or New session. The first agent
  is told to disregard it; if it already acted, MindFlock says so first and
  undoes nothing. While you type in a session's Queue or route box, a quiet
  line says when the words clearly belong to another session, and offers to
  send them there.
- **Typing straight into a tile:** when you stop typing in a session's
  terminal for a moment, MindFlock reads what is in its agent's input box and
  asks the router. Only when it is sure the words are another session's
  does the tile's status row turn into one quiet line: **This looks like
  billing-export's work, on ml-rig** (the computer only when it is not this
  one) with **Move it there** and **×**. It uses the status row's own space,
  so the terminal never moves and nothing is covered; its buttons never take
  the keyboard. **Move it there** takes the words out of this box only if
  they are still exactly those, on one line, with the cursor right after
  them, and sends them to that session (queued if it is busy, woken if
  asleep, reopened if closed); the note says where they went, with Undo.
  When the words can't be taken out safely they are copied there instead,
  and the note says they are still in this box. Nothing is asked without
  your own keys in that tile, and one tile asks one question at a time.
- **Pressed Enter first?** The same line says **You sent it here. It looks
  like billing-export's work** for a short while, with **Move it there**
  (the same move as Move it…), also when that session is on another
  computer.
- **Starting a new one** (New, a tile's New, the phone's +): when what you
  type continues work a session already has, a line above Start says so:
  **billing-export is on this: you asked about the CSV header there 20 min
  ago** with **Continue there** (**Reopen** for a closed one). Start stays
  as it is, one press, never blocked. Nothing shows for a maybe, unless the
  project has exactly one other session: then the line is muted. In New it
  takes the place of the older "This looks like X's work. Send it there
  instead" line under the box.
- **It learns from you:** closing a tile's line with ×, moving words out of
  a box, and pressing Start past "X is on this" each tell the router
  (`POST /api/router/learn`) that those words were not X's, so it is less
  quick to say so next time. A computer that doesn't have the route yet
  answers 404 and nothing changes.
- **Which computer:** a tile on another computer names that computer in
  its head; on the tile that has the keyboard the name is solid, so it
  can't be missed.
- **@name** at the front sends the text to that session; a near miss
  ("@dark-mood" for dark-mode) still finds it. A name that is no session
  says **No session called zebra** and lists the running sessions to send it
  to, closest name first. Enter there sends nothing and chooses nothing,
  however often you press it: an arrow key, a click or more typing chooses
  a session. **Start a new session instead** is the last row. Dispatch holds
  such a line the same way.
- **Schedule it…** runs in the same project. With none (or several equally
  likely) it asks "Which folder should it run in?" right there, with your
  projects and Other folder…. Clicking the highlighted row does what Enter
  does. A click on a row or on one of the schedule's buttons leaves the
  keyboard in the box, so Enter still schedules; Enter in the time field does
  too, and the fields end in a **Schedule** button.
- **Pictures and files:** paste, drop or pick them (the paperclip) in the top
  box or the Dispatch panel, one or several. Each shows at once as a chip
  (its thumbnail, name and ✕) while it goes into Shared files; its code
  (`file:k7m2`) goes into your words. Enter while one is still on its way
  waits for it ("Sending the picture…") and never sends without it. A
  picture with no words is not guessed: the box asks where it goes (pick a
  place below, or add words); Dispatch holds it the same way. The code takes
  no part in deciding where your words go and is never cut or changed. One
  thought takes it along. With several thoughts it goes with the one it
  stands in or right next to, and with all of them when that isn't clear (on
  a line of its own). An idea, a reminder, a schedule and a ticket's session
  keep it too. The agent that gets it gets a path that exists where it runs:
  here, on another of your computers (the file is carried there first, as
  with a pasted path, see Shared files), a new session started here or
  there, a closed one that is reopened, a queued message. While words that
  name it wait (a queue, an idea, a reminder, a schedule, a held piece), the
  file is never cleaned out of Shared files. ✕ on its chip, or deleting the
  code before you send, takes the file back out of Shared files unless
  something else still uses it (Undo of the edit brings it back).
- "colours", "icons", "legend" or "what do the dots mean" finds **What the
  colours and icons mean**: Terminals' About this page, which holds the
  legend.

## Incoming

**Incoming** (Alt+I) is work that arrives by itself, and what starts on a
timer. It has two tabs:

- **Arrived:** **Tickets** (Jira, Linear, Shortcut, Asana), **Pull requests**,
  **Issues** and **Epics**. **+ Add source** connects one. **Auto-start…**
  sets what starts by itself. Each row has **Start ▾**, with a route for just
  that one.
- **Scheduled** (Alt+S): your schedules, with the next run, the last result
  and what a run usually costs. Each row's **Run now ▾** has Pause, Edit and
  Skip next.

### Not done yet

**Not done yet** (the lower bar in Needs you, and a line on the phone's Home)
lists everything you started that isn't live and checked, in groups: Something's
wrong, Waits for you, Checking it live, Waits for the deploy, Being built.
A row says what it waits for, how long, and has one button at most. Unmerged
work says what is there and the next step: "Finished, 3 files not committed"
(look it over in Needs you, then commit it), "Committed, not pushed yet",
"Pushed, no PR yet", "PR open, not merged yet". **Send it
back** gives the session what the live check saw, **Open card** goes to the
card that asks. The rest is under the row's ⋯: **Something's wrong** (your words go
to the session), **Set aside**, **Open session**. A row that was sent back reads "Sent
back", then "Being fixed"; when the note couldn't be given, it says so. More
than eight old unmerged pieces fold into one line at the end, with **Set them
all aside** and one Undo. Work leaves the list when a check found it working
where it runs, when you say it works, or, in a project that runs nowhere,
when it is merged.

A live check runs with your agents' usual permissions. It is told to look and
change nothing; that is an instruction, not a lock.

## Your list

**Needs you › Your list** (Alt+T) holds chores for you, not for agents:

- **Your list:** your to-dos, and the manual steps agents add. **Watching**
  holds follow-ups: something you changed, and the question to check about it
  later.
- **Couldn't do:** what an agent said it could not do, and why.
- **Left over:** finished sessions that are still open, so you can close the
  safe ones.
- **Ideas:** things you might want built some day. An idea waits until you
  start it. **Start ideas by themselves when usage is low** is off unless you
  turn it on.

## Open work: merged is not done

Every session's branch is open work until it is really done. In a project
that runs somewhere, that means an agent checked it there and it works.
Open work stays listed when its session closes, sleeps or moves to another
computer. Each item says its stage and what it waits for: being built, needs
you, waiting for the deploy, checking it live, live check failed. Done work
stays for 7 days.

- **After a project's first merge** Needs you asks once: "Where does
  <project> run once it's merged?" Answer **It runs here...**, **Nothing to
  deploy** or **Not now**.
- **A live check only looks.** It never signs up, buys, sends messages,
  deploys or changes real data, and never asks for a password or key. When
  every step passed with evidence, the work is done with no card, and it
  shows in While you were away. Otherwise you get one card: **It works** or
  **Something's wrong...** with a note, which goes to the session (it is
  reopened when it was closed).

## Routes

**Routes** (Alt+R) has three tabs:

- **Saved:** what are my routes, and what does this one do. It is never more
  than two parts. With no route picked, the list is alone and wide, with
  **Running now** on top: each route a session is on now, with that session
  and where it is (*flaky-ci · Step 1 of 2 · Failed · Run the tests*). Below
  that come **All routes**. Picking a route puts the list at the left, narrow, and
  that route beside it; its **✕** (Close this route) goes back to the list
  alone. On a phone-width window you see one part at a time: the list, or
  the picked route. The list has each route once: yours first (a small star on the ones shown in
  New), then the built-in ones under a shut **Ready-made (N)** fold, which
  opens when you search, when you have no route of your own, or when the route
  you picked is in it (a ready-made route shown in New, or with a session on it
  now, stays in sight). Each row is the name and one plain line: what starts it
  when that is not you (*Every day at 03:00*, *Each new ticket*; never "By
  hand") and what it does in a few words; a small mark only when a session on
  it is working or waits for you. The picked route: its name, one sentence of
  what it does (*… 5 stops · asks you once, at green CI.*), a facts line
  when there is something to say, its [Starts](#route-starts) sentence, then
  its stops, drawn once as rows: the name and one whole line of what it does,
  wrapped, never cut; a click opens its settings in place; the grip and ⋯
  show on hover or focus. The line of circles is the Canvas's.
- **Running by itself:** everything that works or starts without you, on all
  your computers, with **End route** on a session's route (never "Stop", so it
  is not mistaken for a card's **Stop here…** on the same row; a toast offers
  **Undo** for 10 s), **Pause**, **Stop** or **Close** on the other rows, and
  **Stop all**. A session's route is one row: the route (its chip switches
  it), where it is now (*Step 2 of 5 · Let the preview deploy*), what is next
  (*then look over the guide*), since when (*for 12 min*); a route that waits
  for you keeps its card under the row. A click opens the drawing of all its
  stops with the full card.
- **Canvas:** every session drawn with its route.

[flights.md](flights.md) is the guide: put a session on a route, answer a
stop, run it again, save it, schedule it.

## Reports

**Reports** shows how the work and each project are doing, counted across
your computers and kept for 180 days. Its tabs: **Projects**, **Work**,
**Sent back**, **Usage** and **Couldn't do**. **Export** saves them.
Checks, pull requests and merges come from GitHub when it is connected.

## Settings

Settings (Ctrl+,) is a page. **Search settings** (Ctrl+F) finds any setting by
its name. **Changed from default** lists what you changed. The sections:

| Group | Sections |
|---|---|
| You | General · Appearance · Notifications · Voice · Keyboard |
| Agents | Agents · Accounts & limits · Agent teams |
| Work | New work · Routes & checks · Projects & git · Disk cleanup |
| Computers & people | Your computers · Your phone · People · Access & security |
| MindFlock | Health · Updates · Extensions · Experimental |

Each project you use gets its own page under the sections. A setting that is
saved per browser, or for all your computers, says so in a small tag beside
its name. Rarely needed rows sit under each card's **More options**.
**Experimental** holds what is advanced, rarely needed or unfinished.

From a terminal: `mindflock settings get|set|list|reset <id>`.

### Light or dark, and themes

Settings › Appearance › **Mode** picks light or dark; Ctrl+Shift+L switches
from anywhere. The same page picks a **Theme** (the colours of the bars and
pages) and an **Accent**. The phone page is always dark.

## Connect GitHub and your tracker

**GitHub** lets MindFlock open and merge pull requests and watch their
checks. Open **Finish setting up** at the foot of the sidebar and click
**Connect GitHub**, or go to Settings › Connections. Click **Sign in
with GitHub** and type the code it shows on GitHub's page. If that button is
not there, make a token on GitHub (the dialog's first step opens the page,
already filled in), paste it and click **Save & test**. You can push without
it: MindFlock pushes with git, over your own remote.

**Your tracker** (Jira, Linear, Shortcut, Asana or GitHub Issues) brings
tickets into **Incoming › Arrived**. Click **+ Add source** there, or
**Connect your tracker** in Finish setting up. Nothing starts by itself until
you turn on **Auto-start…** for that source.

## Free disk space

A computer that runs out of disk cannot save anything, and swap files can
take the last gigabytes without warning. So the bottom bar's first item, at
the left before the session's facts (`components/bars/items/disk/`), says
how much space is free where MindFlock keeps its work on each connected
computer: *This computer 212 GB · mac-mini 35 GB*, short names as in the
computers item. With one computer it reads *212 GB free*. With more than
three, this computer and those running low, then *+2*. A computer that does
not report is left out of the words (the tooltip and the popover name it).
The tooltip and the button's name spell it out: *Free disk space: this
computer 212 GB free, mac-mini 35 GB free.* A computer under 10 GB free turns
amber and says *low*; under 2 GB it turns red and says *almost full*; only
that computer's part changes. On a narrow window it folds first to this
computer plus any low one, then to the lowest number alone (*6.1 GB low*),
both before the session's facts fold (`FOLD.diskSome`, `FOLD.diskLeast`).

A click opens **Disk space**: each computer with *35 GB free of 228 GB* and a
thin meter; *Counted on Windows drive C:, which holds its Linux disk* when
that drive is the tighter one inside WSL; *Not connected*, *Not reporting* or
*This MindFlock is older and doesn't say* when there is no number; *Clean up
from its own Settings › Disk cleanup* under another computer that is low. Its
footer row **Clean up this computer** opens Settings › Disk cleanup. The
numbers are each computer's own report (`headroom.disk`, read with
`GET /api/placement/devices` once a minute while the window is seen;
[placement.md](placement.md)). The computers item's list and the phone's Your
computers say the same beside memory (*Disk 35 GB free*, *Disk 6.1 GB free,
low*), amber and red the same way. Sizes use one rule everywhere: *215 MB*,
*1.4 GB*, *35 GB*, *1.8 TB* (`fmtMb`).

### Give Windows back the space of the Linux disk file

Inside WSL, Linux keeps all its files in one file on Windows, the
distribution's `ext4.vhdx`. That file grows as Linux writes and never shrinks
by itself: deleting files inside Linux frees space for Linux, but Windows
gets none of it back. When the file holds 20 GB or more that Linux no longer
uses, the Disk space popover says so under this computer: *Linux's disk file
holds 140 GB it no longer uses. Windows gets it back only when the file is
compacted.* MindFlock measures this once an hour in the background (where
the file is: `reg.exe query` of the distribution's `BasePath`; its size
against what Linux uses) and never compacts the file itself.

To compact it yourself:

1. **Back up first.** In PowerShell: `wsl --export <distro> D:\backup\<distro>.tar`
   (`wsl -l -v` lists the names). A compaction that is cut off can damage the
   disk.
2. Close MindFlock and everything else running in WSL, then shut WSL down:
   `wsl --shutdown`. Check with `wsl -l -v` that it says *Stopped*.
3. Compact the file. With Hyper-V's tools, in an administrator PowerShell:
   `Optimize-VHD -Path <BasePath>\ext4.vhdx -Mode Full`. Without them, in an
   administrator `diskpart`: `select vdisk file="<BasePath>\ext4.vhdx"`,
   `attach vdisk readonly`, `compact vdisk`, `detach vdisk`, `exit`.
4. Start WSL again. Newer WSL can also keep the file sparse so it gives space
   back as it goes: `wsl --manage <distro> --set-sparse true`, run while WSL is
   shut down.

## Your computers: adding one, and moving a session

The bottom bar's computers item ("ethans-laptop +1") opens a list of your
computers, each with its memory, free disk space and CPU, and for each other computer a
**Takes sessions when another runs short** switch. Below the list: **This
computer**, **Add a computer…** and **Your phone…**. A computer takes
sessions only after you say so: Needs you asks once for each computer you
link, and the switch here or Settings › Your computers › When this computer
runs short › **Move them to** changes it (the same tick).

- **Add a computer:** it shows one code. On the other computer, run
  `mindflock join CODE`. Settings › Your computers has the same, and more.
- **Start on another computer:** New's computer chip. **Auto** picks the one
  that fits and says why.
- **Move a running session:** Tile ⋯ › **Move to ›** a computer, or drag its
  row onto a computer in the sidebar. It goes at its next pause, between
  turns: its row says "To mac-mini at its next pause · Cancel". Its branch and its
  uncommitted changes travel with it; files that look like secrets (`.env`,
  keys) stay here. Settings › Your computers › **What
  moved, and why** has **Bring back** on each move. **Never move this one**,
  at the foot of the Move to menu, pins a session where it is.
- **A move that fails** leaves the session where it was and says so twice: a
  toast in words ("Couldn't move billing-export — mac-mini refused the
  transfer. It's still here, untouched.") with **Try again** and a link to
  that computer in Settings › Your computers, and the row's line, which wraps
  rather than cutting the reason off (`placement.move_failed`,
  `MoveToMenu` `sayMoveFailed`).
- From a terminal, `mindflock send NAME COMPUTER` is the older way: it starts
  a new session there on the pushed branch, from committed work only
  ([devices.md](devices.md#moving-work-between-your-computers)).

A session on a route moves only when its route is not at a running stop.
Pause the route first (Tile ⋯ › Route › Pause the route).

## When memory or CPU is tight

When this computer runs short, the bottom bar shows **● Memory tight** or
**● CPU busy**. Click it for **This computer**: what uses memory and CPU, and
what MindFlock did about it. **Details** shows the last hour.

MindFlock eases it by itself, gentlest first (Settings › Your computers ›
**When this computer runs short**):

1. **New starts wait.** Always on. A session that waits says so, with **Start
   anyway**.
2. **Put idle sessions to sleep.** A sleeping session wakes on your next
   message.
3. **Move sessions to another computer:** **Automatically**, **Ask me** or
   **Never**. Only to a computer you switched on to take sessions. Sessions
   you pinned never move by themselves.
4. **Pause new turns.** Always on, the last step.

**What moved, and why** lists every move. After it eases, the item says
"Eased · 1 moved" for 10 minutes. The details are in
[placement.md](placement.md).

## Your phone: the phone page and the iPhone app

Settings › **Your phone** shows a code to scan with your phone's camera: it
opens MindFlock in the phone's browser, over Tailscale. If the page says your
phone can't reach this computer yet, click **Let your phone reach this
computer** there. On the phone, Home
shows how many sessions need you, with **Go through them**, then Working,
Waits and Quiet. The box at the bottom works like the top box. A
session opens on its **Terminal**; **Reader** shows the conversation as text;
**Shell** and **Diff** are there too. The phone's ⋯ › Experimental ›
**Classic layout** brings back the 0.24 page.

The **iPhone app** shows the same page, with a scanner, a sign-in of its own
and Face ID. It is not on the App Store yet. Its notifications need a push
relay that is not running yet. See [iphone.md](iphone.md).

## Voice

The microphone at the end of the top box talks to the session you are on.
Click it and speak: your words are typed into the session. End with
**"over"** to send them, or **"disregard"** to take them back. Settings ›
Voice › **Voice words** changes these words, and the wake word. To hear the
agents' replies, right-click the mic (or Settings › Voice › This computer's
mic) and set **Read replies aloud**. You can also ask MindFlock itself, out
loud, how something works: see [the voice assistant](voice-assistant.md).

## The bell

The bell in the upper bar is a feed of what happened while you were away.
What waits on you is in **Needs you**, not in the bell. Settings ›
Notifications picks where alerts reach you, and which events send one.

## Working with other people

Settings › **People** connects your MindFlock to someone else's.
**Invite someone** makes a one-time code to give them; **Join someone** takes
theirs. Each link has one shared folder, and you can share sessions with
them. Nothing else on your computer is open to them.

## Help, and telling us about a problem

**Help** (the **?** in the upper bar, or F1) has **Ask how something
works…**, **Stop all…**, **Keyboard shortcuts**, **Docs**, **What's new**,
**Report a problem…** and **About this page**.

- **Ask how something works…** answers a question about MindFlock from the
  pages written for people using it, and can point at the place in the app.
  A question about stopping everything ("How do I stop all agents?") opens
  **Routes › Running by itself**, where **Stop all** is.
- **Stop all…** opens **Routes › Running by itself** with its Stop all
  question up. It still asks first, with the numbers, before it stops
  anything.
- **Report a problem…** asks what happened, and can attach the last lines of
  the log and the versions. It shows the whole report first, with keys,
  passwords and your sessions' names taken out. Nothing is sent until you
  press **Open on GitHub** (or save it to a file instead).

## Keys and keyboard shortcuts

| Key | Does |
|---|---|
| Ctrl+Space, Ctrl+P, `/` (⌘K on a Mac) | The top box |
| Alt+N | New |
| Alt+J | Needs you |
| Alt+R | Routes |
| Alt+I | Incoming |
| Alt+S | Incoming › Scheduled |
| Alt+T | Your list |
| Alt+A | The card in the corner |
| Ctrl+Y | Cycle Terminals → Routes → Needs you |
| Y / N / J / K / S / Z on a card | Yes · No · Not now · Back · Tell it something · Undo |
| Ctrl+K then a letter | Commit (C), push (P), open a PR (R) and more |
| Ctrl+Shift+L | Light or dark theme |
| Ctrl+/ | Every shortcut; change them in Settings › Keyboard |

**Leaving a terminal with keys.** In a terminal, Tab and Esc go to the
agent. To leave, press a place key (Alt+J, Alt+R, Alt+I, Ctrl+,): focus
lands in that view, and Tab goes on from there. Or press Ctrl+P (⌘K) for
the top box, then Tab. In a folder field, Tab completes the path the way a
shell does: Shift+Tab leaves it (if a row of folder names is showing,
Esc closes it first). The field's hint says so: *Tab completes the folder.
Shift+Tab leaves; Esc first if folders show.*

## Reference: how each screen is built

Everything from here on is the reference: how each screen behaves, with the
files and API calls behind it.

## Vocabulary

Many sections below were written before 1.0 and use the names of their day.
Read them with this key:

| Older sections say | 1.0 says |
|---|---|
| the Overview, the Sky | Routes › Canvas |
| Decisions, the deck | Needs you (One at a time) |
| the Router, the command palette, the session finder | the top box (Dispatch) |
| Intake, Incoming work | Incoming (Arrived · Scheduled) |
| Schedule, templates | Incoming › Scheduled; saved setups in New |
| To-do | Your list |
| Goes as far as, Fast-track, Agent only | a route; Just the agent |
| chain, flyway, plan | a saved route |
| flight, line | a route |
| perch | a Wait for me stop |
| Retry | Run it again |
| the top bar | the upper bar and the lower bar |
| the status bar, gauges, pills | the bottom bar and its items |
| device, machine | computer |
| Asks permission, Question, Your turn | Asks you |
| Step failed | Failed |
| Ready to check | Review it |
| Awaiting task | Idle |

Internal names keep the old words: `/api/flights/*`, `/api/decisions`,
`#flyways`, `/api/hooks/flyway/`, the `autopilot` and `lane` keys, and many
file names.

The frontend is a React + TypeScript app. Source lives in `frontend/` (Vite;
`npm run dev` proxies to the FastAPI server, `npm run build` emits committed,
unminified `app.js` / `style.css` / `index.html` into
`backend/web/static/`). The addon runtime (`core/events.js`,
`core/slots.js`, `core/ws-xterm.js`), the `/m` mobile page (`mobile.*`), and
`theme.css` stay outside the bundle as plain scripts. See
`frontend/README.md` and `backend/web/static/README.md` for the layout
and the contracts to preserve.

## One need-you count

Every number that says what needs you is the server's count
(`GET /api/decisions`, backend `core/needs_you`), read through
`lib/oneList.ts`: the lower bar's tab, the bell's first line, the Needs you
head and its groups, the phone. An answer given in this window takes its card
off the numbers at once, until the server's list catches up. The state words
and their icons come from one table, `frontend/src/words/words.json`.

## Design system

One look for the pieces every surface repeats, so the rail, the Terminals view, Decisions,
Overview, the finder and the phone read as one app. Use them; don't restyle them.

- **StateChip** (`components/ui/StateChip.tsx`, look in `styles/system.css`
  `.mf-chip`): the chip that names a session's state. Its word and tone come
  from the table above (`chipOf` / `STATE_WORDS`). It has one shape: a fixed
  height, the control radius, semibold, and a tinted fill with the tone's own
  ink. It comes in two sizes: `sm` for list rows (rail, Decisions' list rows, the
  finder, Overview) and `md` for a heading (the Terminals view tile, a detail pane). The
  rail row, the Terminals view tile and Decisions use it. `stateChipClass(tone, size)` gives
  the classes to a host that draws its own element, such as a `<button>`
  chip.
- **Buttons** (`components/ui/Button.tsx`, `btnClass(variant, size)`):
  **primary** (filled accent: the one action a row or dialog is for),
  **secondary** (outline; `.test-btn` is the older spelling), **ghost**
  (text only), **danger** (filled red), at the default 28px or `sm` 24px.
  In a row that needs you, the first action is always primary.
  - **Every button is one of these.** Each `<button>` in `components/`,
    `popout/` and `extensions/` wears `btn` + a tier, or is a control with a
    look of its own that is not a push button: an icon (✕, ⋯, ↑ ↓), a tab, a
    chip, a whole row, a menu item, a segmented option, a link in a sentence.
    Those are named, each with its reason, in the allow-list of
    `__tests__/buttonsSystem.test.ts`, which reads every `<button` tag to its
    closing `>` and fails on a bare one or on a home-made tier (`primary`,
    `danger`, `x-primary`). A new control kind goes on that list with one
    line saying what it is. Don't give a button a background, border or
    colour of its own; a layout class beside `btn` (margin, flex) is fine.
  - **One primary** per dialog footer or row at most. Cancel and other
    second actions are `btn-secondary`; quiet extras `btn-ghost`.
  - **Destructive:** `btn-danger` (filled red) only for the big irreversible
    confirm (delete from disk, kill a connection, the confirm row of a
    Delete). A small one (Remove a row, Discard a draft, Revoke…, the button
    that opens a confirm) is `btn btn-ghost btn-broken`: quiet, in the broken
    tone.
  - **Footer order**, every dialog: quiet extras at the left, then Cancel,
    then the primary at the far right. `InlineConfirm` follows it: Cancel,
    then the go-ahead (`kind="primary"` for a confirm that isn't
    destructive, red otherwise).
  - **Disabled**, every tier and both themes: no fill, a solid border, muted
    text (`.btn:disabled` in `styles/system.css`). A dashed disabled edge is
    gone everywhere; it read as a wrong style.
- **One corner**: `--radius-control` (6px) for every chip and button.
- **Design tokens 1.0** (`styles/tokens.css`, SPEC §4.1–4.4). Type
  `--fs-micro` 11, `--fs-sm` 12, `--fs-md` 13, `--fs-lg` 15, `--fs-xl` 20, at
  `--fw-regular` 400, `--fw-medium` 500 or `--fw-semibold` 600; space
  `--s1`…`--s6` = 4, 8, 12, 16, 24, 32px; radii `--r4`…`--r12`; fixed heights
  (`--upper-bar-h` 38, `--lower-bar-h` 34, `--row-h` 44, `--button-h` 28…).
  The calm palette: Swallow's greys, one accent (`--accent`: the primary
  button, the focus ring, `--sel`, the active view's underline) and three
  state colours, `--attn` (needs you), `--danger` (failed), `--done`
  (landed); working is `--text`, waiting and idle `--muted`, nothing blue.
  `--float`, `--dialog`, `--hair`, `--hover`, `--press`, `--sel`, `--scrim`
  and `--shadow-float` are `color-mix()` of the theme's own values, so every
  bird surface and accent gets them for free.
- **Old names** alias the new until T-134: `--fs-xs` → `--fs-micro`;
  `--sp-1`…`--sp-7` keep 2, 4, 6, 8, 12, 16, 24px; `--radius*` keep their
  sizes; `--ok`/`--warn`/`--bad`/`--info`/`--wait` → `--done`/`--attn`/
  `--danger`/`--attn`/`--muted`.
- **Lint**: `npm run lint:css` (stylelint) warns on a raw px `font-size`,
  `padding` or `margin` in `components/**/*.css`; it becomes an error from
  T-134.
- **Section label** (`.mf-section-label`): sentence case, semibold, muted,
  12px. It is never uppercase and letter-spaced.
- **Tone surfaces**: each tone has `-text` (the tone as text), `-tint` (a
  soft band), `-edge` (a band's left bar), `-chip` and `-chip-ink`, all mixed
  from the three state colours. In the light theme every pair holds 4.5:1 or
  better (the tints and chips are opaque mixes over the panel). A tile that
  needs you wears the tint and the edge.
- The rail row's **✕** shows only on the row's hover, keyboard focus in the
  row, or the selected row (always on touch). It keeps its room and stays in
  the Tab order.

## Layout

**Top bar** — on the left: the brand logo, the sidebar toggle (`Ctrl+B` / `⌘B`),
the theme toggle 🌙, the notifications 🔔 bell — a feed of what happened,
whose badge counts the unread **alerts** and says so (*Notifications, 3 new
alerts*; never "need you" — see [Notifications](#notifications-)) — and the
mic right after it (below: talk to the focused session). Then the menu,
which carries only the daily loop — **New**, the **Terminals · Overview** toggle
(`Ctrl+Y`; see [Two views](#two-views-terminals-and-overview) — on the bar only
on a phone-narrow window; its home is the sidebar, and a desktop with the
sidebar hidden switches with `Ctrl+Y` or the palette), **Incoming work**
(`Alt+I`; see [Incoming work (formerly Intake)](#incoming-work)), **Needs you** (it opens Decisions, `Alt+J`; see
[Decisions](#decisions-what-waits-on-you-in-one-place); your own list is in
there too, as Decisions' **Your list** tab, and the tooltip says so —
*Needs you — what is waiting on you, and your own list: …*), **Schedule**
(`Alt+S`; see [Schedule](#incoming)) and **Settings** — and ends in a
monochrome magnifier icon (`#palette-btn`, *Find a session*) that opens the
same session finder as the rail's **Find a session** box and `/` — every
command is still one `Ctrl+P` / `⌘P` away in the command palette (below); the
Overview keeps its own route finder. The bar's centre shows only *MindFlock*: the
version lives in the logo's tooltip (*MindFlock v0.17.2 — What's new*; a click
opens the release notes) and in the Help menu's footer (**MindFlock 1.0.0 · ✓ Up to date**). **Incoming work** sits beside **New**
because both are about starting sessions — one from scratch, one from what came
in; **Needs you** sits right after **Incoming work** because it is the other end of the
same arc — Incoming work is work coming in, Decisions is work coming back to you
(it opens at the session you are on). It
carries **one** count (`lib/todoHub` `todoTally` / `placePill`): in the
**attention** yellow, what needs you now — exactly the
[one need-you count](#one-need-you-count) the rail, the Overview and the phone
show; with nothing needing you, the work ready to check (`ready` from
`GET /api/todo/badge`) as a quiet outlined count, named for what it is (*3 to
check*); nothing at all, no count. Your own to-dos are not in the count: they
wait for you, nothing is stopped on them. There is no separate **Your list**
button any more (the owner: "having needs you and your list seems redundant
they both go to the same menu"): **Needs you** is the one door, and Decisions'
head shows the **Your list** tab and **+ Add** without scrolling (checked at
1100 px). `Alt+T`, the palette's **Your list…**, voice *open my list*, `#todo`
links and the due reminder still open the tab itself. Never two pills side by side. Its
name and tooltip say what the number counts, then the breakdown — *6 need
you · 3 to check · 2 open to-dos, 2 marked for you*. An older server
that sends only `count` reads as open to-dos. Like New and Incoming work it never folds into ⋯ on a narrow window. The **MindFlock** wordmark (carrying the *running engine's* version, plus a
red `-DEV` badge under a dev shell) sits centered, and the empty strip beside it
is the drag region that moves the desktop shell's window.

**The bottom bar** (`components/bars/BottomBar.tsx`, SPEC §5.5) is a quiet
30 px bar at the window's foot, on the page background with a hairline above:
what is true right now. Its text is small and muted, it has no pills and no
fills, and its only colours are an amber dot and a computer's disk running
low (below). First at the left, each computer's **free disk space**
([Free disk space](#free-disk-space)). Then the focused session's
facts, shown on Terminals (and anything drawn over it) and hidden where no
session is in sight: its **branch** and, when it has one, **PR #318** with the
PR's checks icon (`components/bars/items/session/`; a click opens the branch
menu: Copy branch name · Open in your editor · Open on GitHub · Open the PR ·
View checks · Copy link), its **route** as *Ship it 2/5* (opens the Route
tab), and its **ports** as *:5173 :8000* (one port opens in the browser,
several open a menu of them; read from `GET /api/ports`, asked only while the
window is visible). At the right, the **memory item**
(`components/bars/items/memory/`): *● Memory tight* while memory is low or
critical, *● CPU busy* while the CPU is busy and memory is calm, *Eased* for
10 minutes after, and nothing at all while the computer is calm; it opens the
memory popover described under the Mem gauge below. At the far right, the
**usage item** (`components/bars/items/usage/`): the accounts in use now on
any of your computers, each once, with its agent's logo, its 5-hour share and
where it runs (*[C] 63% ml-rig │ [C] 41% laptop*), the one with the least room
first, at most three; with one account in use the computer is left out; an
amber dot in front at 80 % or more; every account
out reads *all waiting · 3:40 pm*. It opens the **Usage** popover upward: per
agent its accounts, one line per account however many computers use it, with
*In use on laptop (2), ml-rig (1)* under its name (the `pools` part of `GET /api/usage` when the server sends
one, else the agent's own reading), each with a 5-hour bar and a week bar
ending in their reset times (*72% · 3:40 pm*, *41% · Mon*), one line from
Ideas, and the rows **What scheduled runs cost ›** and **Usage history ›**
(both open in place; the arrow in the head goes back) and **Accounts and
switching… ›** (Settings › Accounts & limits). Opening it asks `GET
/api/usage?refresh=1`, the only call that reads each account. On a narrow
window the session facts fold to the branch alone and usage keeps one agent.
Each optional item is a tick under the bar's right-click **Show in the bar**.
Usage and memory used to be gauges at the top bar's right end; they moved
here so nothing lives in two bars, and the gauge code went with them.
**Usage history** is one table: Open now, 24 hours, 7 days, 30 days and 12
months, each with its cost and the four kinds of tokens (Sent, Written,
Re-read, Saved to cache). **This computer** ends in a **Details** fold: the
last-hour graph, Outside MindFlock and MindFlock itself, calm or short, read
only while it is open (`usage/OverallMemory.tsx` `MemoryDetails`).

For a while (Overview rounds 4–7) Incoming work, Verify and Schedule were tabs of one
**Flights** dialog behind one top-bar button. The owner didn't love menus
within menus, so round 8 put the three back on the bar exactly as they were;
the Flights dialog is retired, saved chains live on the [Overview](#chains-and-the-overview)'s
shelf, and every old `#flights/…` link still lands (below).

The bar never wraps and never clips (any width from 360 px up): it measures
itself, before paint and on every resize, and gives things up in a fixed order
(`fitTopBar` in `TopBar.tsx`). The wordmark goes first, then Settings, Schedule
and Verify move, from the right, into one **⋯** (`#more-btn`) that sits where
they stood, just before the magnifier; last the **Terminals · Overview** toggle (its
words already dropped to glyphs on a phone) folds into the same ⋯ as *Switch
to the Overview / Terminals*. **New** and **Incoming work** never fold. On a
phone-narrow window that is still too wide (at 390 px the ⋯ itself was under
the window's edge), the bar goes *tight* (`barIsTight`): the theme toggle, the
mic and the magnifier leave it, and **Find a session** and **Light / Dark
mode** become rows of the ⋯. The ⋯
carries the folded items' counts (Verify's red count rides on it while Verify
is folded), and its menu lists the folded items with their own counts and
tooltips (↑/↓ move, Esc closes). A folded item keeps its id (`#verify-btn`
&c., hidden), its shortcut and its palette entry; the calm rule below still
decides which items are on the bar at all. While the ⋯ is there, one more
row joins its menu when it has a count: **Left over — tidy up** (N finished
sessions agents started that are still open;
[Tidy up](#tidy-up-left-over-sessions)), which opens Decisions on its Left over
tab. The ⋯ stays only the fold — at full width there is none and Left over
is reached from Decisions; no new button on the bar.

**Verify has no top-bar button any more** (docs/behaviors.md §4; `TopBar.tsx`
keeps only its poll): Verify is a session's own agent checking its work,
started from the session's ⋯ menu and answered in its pane, the bell and the
Overview ([Verify](#verify)). `Alt+V` flies the Overview to the next Verify stop that needs
you, else the next failed one. What follows describes the button as it was.

**Verify** was always on the bar once the [calm first hour](#layout) was over
(or its first checklist exists — before that it waits, and so does
**Schedule** until its first template; Alt+V / Alt+S and the palette work
throughout; `lib/calm.ts` `topBarShows`). Its badge counts the checklists
under **Needs you** and **Failed** (the dialog's first two groups) and says
nothing at zero; it turns **red** when any of them failed, and the tooltip's
second line says what it counts (*3 checklists need you or failed — 1
failed*). Everywhere Verify is described in passing (this tooltip, the
palette, the shortcut sheet) it is one sentence, `lib/vocab.ts`'s *check that
pushed changes work*.

**Schedule** (`#schedule-btn`, tooltip *Schedule — templates and scheduled
flyways; starts sessions on a timer (Alt+S)*). Its only mark is a red count of
the scheduled templates whose **last run failed** — exactly the Schedule
cards that say *Last run failed*, so it clears when the next run starts fine
— with the tooltip's second line saying so (*1 scheduled template's last run
failed*). A schedule that is merely set, a paused one, or a run skipped
because the previous one was still going gets no mark: those are the feature
working. It refreshes on `template.run_started` / `template.run_failed`
(`lib/useScheduleStatus.ts`).

**The Terminals view · Overview toggle**'s Overview half wears the count of flights **perched on
you** (parked on a *you* stop, or halted until someone retries or skips; a
flight parked on a Verify stop is Verify's count, not this one) — nothing at
zero, in the attention tone even when one is halted — its tooltip adds *a
route is halted* (`lib/needsYou.ts` `needsYouBadge`). The toggle's home
is the sidebar View row, whose Overview half carries the count; the bar wears the
toggle (and its folded ⋯ row the same count) only on a phone-narrow window
(see [Switching](#switching)). A desktop window with the sidebar hidden shows
no perch count on the bar; perched flights still reach you through
notifications and the Overview's drawer.

**The bar's tooltips read their shortcuts off the live keymap**
(`shortcutLabels`), rebinds included — and in a browser tab they leave out
keys the browser keeps for itself, so **New** says *Alt+N* there (Ctrl+N opens
a browser window) and *Ctrl+N / Alt+N* in the desktop app. Under 560 px the
wordmark steps aside rather than being clipped.

**Each surface has a URL.** Opening **New**, **Incoming work**, **Verify**,
**Schedule** or **Settings** puts it in the hash (`#new`, `#intake/tickets`,
`#verify/<branch>`, `#schedule`, `#settings/accounts`) with one history entry,
so the browser's **Back** closes it instead of leaving the app, and a link (or
a reload) opens it (`lib/surfaceHash.ts`). Moving from one surface to another
replaces that entry, so Back still lands on the Terminals view; closing a surface in the
app steps back over its entry. Commit, the palette and other moments don't
touch the URL. `#templates` (Schedule's old name) still opens Schedule, and
the retired Flights dialog's links land where they belong now, rewritten in
place (`lib/flights.ts` `legacyFlightsRoute`):

| Old link | Lands on |
|---|---|
| `#flights`, `#flights/sky[/<title>]`, `#flights/board` | the Overview (`#sky`, `#sky/<title>`) |
| `#flights/flyways[/<id>]` (and `#flights/plans[/<id>]`) | the Overview with the flyway shelf open — and that flyway's card |
| `#flights/sources[/<tab>[:<source>]]` | Incoming work (`#intake/…`) |
| `#flights/checklists` | the Verify board in the Overview (`#behaviors`) |
| `#flights/checklists/<branch>` | that branch's behaviors in the Overview (`#sky`; docs/behaviors.md §4) |
| `#flights/schedule` | Schedule (`#schedule`) |

`#behaviors` / `#behaviors/<plan id>` is an Overview link, not a surface: it switches
to the Overview and flies to the Verify board or that plan's card
(`lib/behaviorsFocus.ts` `openBehaviors`), and stays the address until the
view moves.

Four entries left the bar:

- **Outbox** is gone as a place. What waited on you is in the bell; a finished
  team run's summary is **Copy summary** in its header's ⋯ menu; a team run's queued
  lines are in that same menu — or, for a split or one-for-all team run (which has
  no header), on its lead's Team run tab (see
  [Team runs on the rail](#team-runs-on-the-rail)).
- **Prompts** is a sidebar bar, switched on in Customize like the Assistant
  (see [Saved prompts](#saved-prompts)).
- **Recent** is the **Recently closed** link under the session list (see
  [Recently closed](#recently-closed)).
- **Command** is the magnifier icon.

In the desktop shell **on macOS** the bar mirrors. The window keeps the OS
traffic lights top-left (`titleBarStyle: 'hidden'` — the shell draws no – □ ✕
there), so the bar reserves ~78px in that corner and moves the logo / theme /
bell cluster (mic, bell, theme, logo — the mic now *before* the bell, reading
inward from the corner) to the right, where a Mac has nothing else; the sidebar toggle and
the menu stay where they are. It is the same elements with the same behaviour,
mirrored — the one difference is DOM order: the mirrored cluster sits after the
drag region, so `Tab` reaches the theme toggle and bell last there instead of
first. The reserved gap collapses in fullscreen, because macOS hides the lights then:
the shell pushes transitions over a `fullscreen-changed` IPC event, and the bar
also *pulls* the current state (`win:is-fullscreen`) when it mounts — a window
that is already fullscreen when the UI loads or reloads never sees a transition,
so without the pull it would hold the gap open until you toggled fullscreen.

The **same** UI in Safari or Chrome on macOS keeps the standard left-hand
layout: the decision reads the preload bridge's `nativeTitleBar` capability flag
(`frontend/src/lib/shell.ts`), never the user agent, so the layout only shifts
where something really draws native controls. Two DOM hooks come with it, for
theme and addon authors styling against the bar: `#topbar[data-mac]` (native
title bar) and `#topbar[data-mac-lights]` (…and the lights are visible right
now).

**The mic** (`#mic-btn`, a monochrome glyph like the bell's) talks to the
**focused session** — the tooltip names it (*Talk to Login fix — click to talk,
right-click for options*). The words are **typed into the session's input
field as you speak**: each phrase, the moment it is recognised, goes into the
session's agent as keys (with a trailing space), exactly as if you had typed
it — through the server's voice gate (`POST /api/instances/{title}/send`
`{"voice": true, "submit": false, "erase": n, "text": …}`), never as raw keys
down the terminal socket (see *A dialog on screen* below). Nothing pops up while you speak or while a reply is read: the words
are in the terminal, and a small pill under the mic says only *Listening…*,
*Speaking…* or, for a second after "stop talking", *Quiet.* (see [Voice
input](#voice-input)). When the server's
recogniser streams (see below), or Web Speech has interim words, the words go
in **while you speak**, as soon as the recogniser first hears them, and are
corrected (backspaces, then the new end) as it changes its mind — only a
trailing word that is, or could still become, a control phrase (“over”,
“disregard that”, “stop recording”, “that is all”) waits for the next ones or the end of
the phrase, so a closing radio word or stop phrase is never typed; at the
phrase's end the server's accurate model hears the whole phrase again and,
when it heard it otherwise, the whole phrase is retyped to that (see [Voice
input](#voice-input)). Nothing is sent until you say “over”. With no session focused, nothing is typed (*Click
a session first*).

- **Radio words**, the last word of a phrase (any case or punctuation; the
  idle caption says *Say “over” to send, “over and out” to stop, “disregard”
  to start over*): **“over”** (or “over it”) types the phrase before it and
  sends the draft — `POST /api/instances/{title}/send` with `{"enter": true,
  "say": …}`, which presses Enter after the same dialog checks as a send (a
  session that turned out to be on a dialog answers 409, the draft stays and
  listening stops: *Login fix is on a dialog — press Enter yourself when it is
  answered*) — and **listening goes on**: the next phrase starts the next
  message, offered to the router again (“switch to billing”, then the words
  go there). **“over and out”** (or “over, out”, “over and out, that's all”)
  sends what is pending — nothing, when nothing was said since the last
  “over” — and stops. “Over” and “over and” are held back while “out” may
  still follow. **“disregard”** (or “disregard that”) takes back everything
  this message typed — one backspace per character, never Escape, which in
  Claude Code would also interrupt a running turn — and keeps listening.
  **Esc** is “disregard” and stop.
  “Submit” is no radio word: said at the end of a phrase it is typed like any
  other (the router still takes a bare “submit” on Claude's question prompt's
  review step, see [When a session asks you something](#when-a-session-asks-you-something)). To stop and leave the words
  unsent, use a stop phrase, Esc, the mic or the Talk hotkey again, or let go
  in *Hold to talk*.
- **Spoken confirmations** (Settings → Voice → *Spoken confirmations*, **off**
  unless you turn them on; per browser, `nods` in `cs_voice_desktop` — the
  old `confirm` key is ignored, since every saved copy carried true and the
  owner heard *Sent.* after “over and out” as an echo): your own actions are
  said back in the reply voice — *Sent.* after “over”, *Sent. Over and out.*
  (or *Over and out.* with nothing to send), *Cleared.* after “disregard”,
  and the router's own line after a switch (*Billing.*) — with
  *Read replies aloud* off too. With them off, the chimes answer a start and
  a stop, and a switch still says the session's name. A stop phrase says nothing back: the falling
  chime is its answer. A switch's name and the fixed lines (*Sent.*,
  *Cleared.*, *Over and out.*, *Answer it on the screen.* …) are normally
  server cache hits, near-instant even on a slow neural host, because the
  server prewarms them ([web-api.md](web-api.md), *Names are pre-said*) —
  so keep their exact wording in sync with `PREWARM_FIXED` in
  `backend/web/routes/speech.py`. An idle desktop does not wake the server's
  voice (Voice Lab starts on first use and stops after 10 idle minutes): it
  starts warming (and prewarming) only once replies or standby are on, or on
  a mic press that a reply, a spoken confirmation or "Read everything" will
  follow — dictation alone never does — so a cold local host may take a
  moment on the first line after a long idle: past a second the mic's pill
  says **Starting voice…** (the phone's strip too). Settings → Voice never
  wakes it either: it reads `?warm=0` and shows a local host as "starts when
  you use voice". They go to
  the front of the one speech queue (after other confirmations, never behind
  a reply), are said even while the person is mid-sentence, are
  dropped when more than 5 s late, and the recorder drops its audio while one
  sounds and 150 ms after (`Recognizer.mute`; Web Speech ignores its results
  then) without ending the phrase. A confirmation's unmute never lifts the
  mute of a line that already sounds after it (`SpeechQueue.audibleNow`). The server voice's audio for them is kept
  in memory per voice (engine + detail), and the five fixed lines are made
  ahead once — on the first press, when `/api/voice` says the voice is local
  (`tts_backend` `local` / `system`, or a host at a local address in
  `tts_detail`), else only after a line was first said without an error.
- **Replies while listening.** In continuous listening the speech queue is
  not held: a reply's `Say:` line, *Everything*'s lines, ask read-outs and
  the router's lines play as soon as they are ready, in the person's pause —
  the queue's gate (`SpeechQueue.setGate`) holds a line only while the phrase
  under way has words from the last 1.5 s and no 250 ms pause yet
  (`LiveDictation.midSentence`; also for 1.5 s after the mic is keyed). While
  any line **sounds** the recorder drops its audio, and 150 ms after
  (`Recognizer.mute`) — the phrase under way is not ended — and listening
  goes on after it. The mute follows the line's first sound, not its turn in
  the queue (`Speaker.reportsAudible`: the server voice and speechSynthesis
  report when audio starts — a speechSynthesis voice that never fires
  `onstart` counts as sounding 300 ms after `speak()`), so a reply the server
  voice is still making leaves the mic listening. While muted for a line the
  mic's ring goes faint and dashed with the accent dot (`#mic-btn.muted`,
  `.mic-ring.listening.muted`) and its tooltip says *Speaking — your mic is
  paused until it ends*. A click (or the Talk hotkey) while a line plays cuts that
  line and keeps listening; the next one stops. **Barge-in by voice:** while
  a line plays, the server's recogniser keeps reading the microphone's level
  (an analyser, every 40 ms; the recorder's muted blocks are unmetered) and
  three loud reads in a row — a voice over the line, ~120 ms after it starts
  — cut a reply or a read-out (`RecognizerHandlers.onBarge` →
  `SpeechQueue.skip`; a confirmation such as *Sent.* plays on) and hold the
  next line for 1.5 s and the person's words (`LiveDictation.bargedIn`); the
  mute lifted for it skips no tail, so the recorder goes on from the voice
  itself (the first ~120 ms, before the detector was sure, are lost — the
  recorder drops muted audio). "Loud" is over 0.04 RMS and three times what
  the microphone hears of the app's own voice — the speakers' bleed the
  browser's echo cancellation leaves — learnt as a floor from the muted reads
  taken while audio actually plays (`BargeDetector.bleed`; the first read seeds it, so a machine with no
  cancellation never barges on its own voice, and only a voice well over the
  bleed barges). Web Speech has no level while muted: no barge-in by voice
  there. A hands-free answer still holds the queue for its 12 s listen.
- **Control words act fast.** A control phrase at the end of the **guess** —
  “over”, “over and out”, “disregard”, a stop phrase, “stop talking”, or a
  switch command as a message's first phrase (“switch to billing”, “focus 3”,
  “next session”) — acts once the level meter has heard nothing for 250 ms
  (`CONTROL_TAIL_MS`), not after the recogniser's phrase-end quiet (1.1 s, or
  the streamed turn verdict): the phrase is
  ended at the recogniser at once (`Recognizer.endPhrase`, its `/end`), and
  “disregard”, a stop, “stop talking” and a switch act on the guess right
  away (that phrase's late words and end are ignored). “Over” waits for
  `/end` — its accurate final retyped first — but its `/end` starts early:
  once the meter has heard 100 ms of quiet after “over” (`OVER_EARLY_QUIET_MS`)
  the phrase is ended at the recogniser, so the final is on its way while the
  rest of the 250 ms is waited out — the two waits overlap instead of
  stacking; the voice coming back before the 250 ms makes “over” a plain
  word again (typed, nothing sent). Both quiets are **heard** quiet
  (`voiceMic.meterQuietMs()` = the meter's latest block − its last loud
  block), never wall-clock time: after the early end no block reaches the
  meter until the next recording's first one (100–200 ms), and that blind
  seam — or a 12 s clip cap's, or a stream restart's — used to count as
  quiet, so *“move it over… to the left”* sent *“move it over”*. Heard quiet
  freezes across a seam and counts again once blocks arrive, so it comes in
  recorder blocks (~85 ms at 48 kHz: the early end takes two quiet blocks,
  “met” three); the voice is judged back iff a loud block came after the
  early end (`LiveHooks.loudAt`, the meter's `lastLoudAt`), and the *over →
  sent* clock starts from that last loud block too. The wait lasts only as long as finals
  have been taking: half again the typical round trip plus 100 ms, within
  300 ms..1.5 s (`overWaitMs`; `OVER_FINAL_WAIT_MS` is the most, for the
  first "over" of a page before anything is known — `/end`'s `final_ms`,
  the server's own measure of its accurate pass, plus 150 ms stands in
  until a round trip was measured: the median of the last 7, from the
  phrase's end at the recogniser to an `/end` back **with a final in it**,
  late or not — a timeout brings no final and is never a sample,
  `FinalClock`), then sends the fast words and ignores a later final —
  never the other way round: a slow final never holds the words. **No wait
  at all when the final would buy little**: the phrase's fast words all
  settled (no unstable tail: two passes agreed on every word) and, of at
  least the last 3 finals (`FAST_TRUST_MIN`, out of 12), at most a third
  changed a word (`FinalClock.fastStands`, compared case, punctuation and
  spacing aside) — then "over" sends at once, or the moment the phrase's
  last chunk settles its words; its final is still measured, never typed. A final that matches the fast words types nothing, so Enter goes
  at once (no trailing space is typed before Enter, and nothing settles);
  only a correction waits 250 ms for its keys to land. The time from the
  word's end to Enter is the Diagnostics line's *over → sent 0.9 s* (and
  `window.__mfVoiceSent`, the debug trace's line).
  A control word the next word rules out (“move it over here”) goes in as
  before. A phrase taken from its guess (by “over” or another control word)
  ignores its late words and end until that end arrives — up to 50 s when
  the recogniser always reports one (the server's stream: `/end` times out
  at 45 s; `SWALLOW_STREAM_MAX_MS`), 5 s otherwise — so a chunk backlog never
  types and sends the phrase a second time.
- **Sounds** (Settings → Voice → *Sounds*, on by default, per browser):
  every start of listening — a click, the hotkey, the wake word, the ask
  card's mic — plays a rising two-tone chime (skipped from the recording),
  and every end of it — “over and out”, a stop phrase, Esc, the button or
  hotkey again, letting go, the idle stop, a refused send — a falling, softer
  one (880 → 660 Hz, 140 ms; `chime(ctx, "stop")` in `lib/wakeWord.ts`).
  “Over” (sent, still listening) plays none — *Sent.* is the cue. A chime
  never plays over words, and a chime asked for while the AudioContext is
  not yet running waits up to 400 ms for it to resume (`CHIME_LATE_MS`, the
  phone's `VOICE_CHIME_LATE_MS`) instead of being dropped — the recorder's
  chime skip counts from when the context runs; the server voice waits the
  same 400 ms before falling back to speechSynthesis. A chime goes through the speech queue
  (`SpeechQueue.cue`) after the line being said and the confirmations
  waiting, ~120 ms after their end, before any reply — so a pending
  *Over and out.* / *Sent.* plays whole, then the chime. Nothing on the
  stop path cancels or skips the queue; a per-session cancel never drops a
  confirmation.
- **Stop at any moment**: **“stop recording”**, “stop listening”, “mic off”
  or “pause listening” at the end of any committed words — mid-phrase too, not only
  as the last word of a phrase — stops listening at once; the phrase is never
  typed and what was typed before it stays in the field (*Stopped listening*
  when nothing was). “That's all” and “done talking” are ordinary English
  endings, so they stop only **said on their own** — the whole phrase since
  the last pause, an “okay” / “um” before it allowed, or after “over and
  out” — once the phrase ends: “…so make sure that that's all.” is typed
  and listening goes on.
- **Push to talk.** *Click to talk* (the default): a click starts listening
  (the mic turns red inside a thin, still red ring) and it **stays on** —
  message after message, no idle timeout — until “over and out”, a stop
  phrase, Esc or a second click, which stops leaving the words in the field
  unsent (*In the field — press Enter to send*). A wake word (“MindFlock”)
  starts it the same way. *Hold to talk*: hold the button (or Space / Enter
  on it) while you speak — “over” sends and listening goes on while you
  hold; releasing stops, after waiting up to 1.5 s for the phrase still being
  recognised (it is typed like the rest — and if it ended in “over”, sent).
  There, and for a hands-free answer (one message: “over” sends and stops),
  two minutes without a word stops listening; the words stay where they are.
- **The first syllable is kept.** While the microphone is open
  (`MicKeeper`) it keeps a 500 ms pre-roll ring at 16 kHz
  (`PRE_ROLL_MS`); a phrase whose speech starts in its first 0.3 s
  (`PRE_ROLL_ONSET_S`) gets the ring in front of its first chunk or clip
  (never under a chime or a barge skip) — but only the audio heard **since
  the last phrase ended**: every phrase end (silence, an early “over”, the
  12 s cap, a lost mic, finishing) cuts the ring (`MicKeeper.cut()`, at the
  top of `endClip`), so a quick next phrase gets just the gap since then
  instead of the previous phrase's tail again (*“…over”* then *“ver to the
  left”*), and a press long after the last phrase still gets the full
  500 ms. Audio after the stopped recorder's last block and before the cut
  (at most one block, ~85 ms) goes in neither phrase — the price of never
  repeating words. The silence detector's and the
  meter's noise floor start from the ring's quietest block rather than the
  first block (a press that lands mid-word would make the word the floor).
  The ring starts the moment the page's AudioContext runs
  (`audioCtxRunning`, on its `statechange`), not when the first recording
  asks for the capture, and the capture worklet's module loads as that
  context is made (`preloadCapture`) — so a cold press neither waits for the
  module nor loses the syllables said while the recording is set up.
  The microphone is opened with `{echoCancellation: true,
  noiseSuppression: true}` asked for explicitly (`MIC_CONSTRAINTS` in
  `lib/voiceMic.ts`; the Settings mic test still asks `{audio: true}`), so
  the reply playing from the speakers is not what the recorder hears.
- **Recognition is warm before the press.** Reading the voice config (a
  load, a focus) on a device that listened with the server's recognizer in
  the last 3 days (`cs_voice_used_at`) opens and drops a stream when the
  server says `server_ready.stt_loaded` is false (`warmStt`, at most once a
  minute): local whisper loads in the background instead of costing the
  next press 1–7 s. An older server (no `stt_loaded`) is never asked.
- **A microphone that goes away** (unplugged, taken by the OS: the track's
  `ended`, or a `devicechange` that leaves no live track — a merely
  `muted` track is not counted) is noticed
  (`MicKeeper.onLost`): the phrase being recorded ends (its words go), the
  caption says *The microphone went away — listening on the default one*
  and the next phrase records from the default microphone; if it goes away
  again within 3 s (`MIC_LOST_RETRY_MS`) listening stops with *The
  microphone went away — check it, then click the mic* — never a
  *Listening…* over a dead mic.
- **The Talk hotkey** (the keymap's Talk action, default Ctrl+T — Alt+Space
  stays as the browser-safe alias, since Chrome keeps Ctrl+T for a new tab —
  rebindable in Keyboard shortcuts) does the same from anywhere — a terminal
  pane included: the keymap dispatches `mindflock:voice-talk` on `window` with
  `{phase: "down" | "up"}`. In *Hold to talk* a press starts and the release
  stops (a window blur's `up` ends only a press the key began) — but a
  **tap** (let go within 350 ms, `TAP_HOLD_MS`) leaves the mic on, as *Click
  to talk* would, and the next press stops it; in *Click
  to talk* each press starts or stops and releases do nothing. A press
  while a dictation is still ending, or within 300 ms after one ended
  (`TALK_DEBOUNCE_MS`: the stopping press's bounce, a double tap), starts
  nothing. The key's press warms the microphone as the button's does. Stopping leaves
  the words in the field; say “over” first to send them. The
  keydown counts as the gesture that starts the audio engine, as a click does.
- **A dialog on screen.** Before every phrase and every streamed correction
  of a session target (`LiveDictation.dialogBlocks`) the page checks for a
  dialog: the row reads a question, permission prompt or usage-limit menu
  (`clarify` / `limit`, the rows the app already polls), a dialog came up
  during this phrase, or this page has **any current sighting** of one on
  the session, however long ago it was seen (`dialogSeen.blocks`: rows,
  `/dialog`, the answer block, the router — a sub-agent's prompt under a
  `working` row and a dialog seen before the mic opened hold too). The
  sighting is also raised by the event, not only the 4 s rows poll:
  `TopBarMic` feeds every `session.activity_changed` to
  `dialogSeen.activity` — going to `clarify` / `limit` holds typing into
  that session at once (and `/dialog` is read at once for its id, for any
  session, pop-up on or off), leaving it clears the hold and the sighting.
  A sighting is otherwise cleared by an answer, a `/dialog` 204 or the row
  leaving the dialog; one the row doesn't confirm (a sub-agent's prompt
  answered by hand) is read again while it holds a dictation — at most
  every 2 s (`DIALOG_CHECK_EVERY_MS`), `recheckDialog`: two 204s 400 ms
  apart (`DIALOG_RECHECK_MS`) with the sighting unchanged clear it, so a
  stale one never locks the mic out (the first try may still end with
  *answer it first*). The check is asked once more as the last word before
  every batch of keys or Backspaces (`LiveDictation.keys`). With a dialog
  sighted, a lone “yes” / “two” goes to the router at once. Words, a digit or a
  Backspace would answer it, so: before the first phrase nothing is typed, the
  mic's tooltip says *Login fix is waiting on a dialog — answer it first* and
  listening ends. Mid-message no more words are typed and nothing already
  typed is taken back (no Backspace for a correction, “disregard”, a stop or
  the hush erase); “over” presses no Enter (checked again after the submit
  settle). The rest of the phrase goes to the voice router, where it can
  answer the dialog only if it was begun after the dialog appeared; if the
  router acts, a continuous dictation keeps listening, otherwise listening ends
  with *Login fix asked something — “…” not typed; the words before it stay*
  (`dialogStopLine`). A text box is never blocked.
  **The server's gate covers what the page can't see yet.** A dialog the
  server finds by reading the screen (Codex's approval, aider's, a
  sub-agent's prompt) reaches the rows only on its next 4 s state tick — the
  voice judge measured 2.1–2.4 s, in which a "yes …" typed raw used to land a
  `y` in Codex's dialog. So every dictation key — the words, a correction's
  Backspaces, a “disregard” — goes through `/send {"voice": true, "submit":
  false, "erase": n, "text": …}` (`KeyGate` in `lib/voiceDesktop.ts`), which
  re-reads the activity and the screen at send time and answers **409**
  `in_dialog` with nothing pressed. Keys go at once when nothing is in flight;
  whatever the recogniser says while a batch is in flight is folded into one
  next batch (a correction that takes back only what was queued sends
  nothing), one request at a time per session, in order. Typing is counted as
  done when queued (it never waits on the round trip); a refusal puts the
  count right: nothing of the refused batch nor of anything queued behind it
  went in, the dialog is noted (`dialogSeen`, and `/dialog` read for its id),
  this phrase types nothing more, and the words that never went in go to the
  router — at the phrase's end, or at once between phrases — with the same
  *answer only if begun after the dialog appeared* rule and the same
  `dialogStopLine`. “Over” presses Enter only once every key went in
  (`KeyGate.settled`), and never after a refusal. A network failure, a paused
  session or a request unanswered in 4 s (`KEY_TIMEOUT_MS`) stops listening
  with its line (*Couldn't type into Login fix — the server didn't answer*);
  nothing ever falls back to the terminal socket. A router answer typed as a
  prompt (an answer to a question) goes through the same gate. Each batch's
  round trip is kept (`window.__mfVoiceKeys`, the debug trace's `keys ⌫n +m
  in N ms`) and the mic's diagnostics show the median (*typing ~15 ms/batch*;
  measured 15 ms p50 in-process with a real tmux pane).
- **A text box focused** (Send a message, a dialog field…): the words go into
  the box at the cursor, “disregard” removes them while they still sit before
  the cursor, and “over” only starts the next message (“over and out”
  stops) — Enter is never pressed in a text box (the ask card's answer field
  is the exception: it sends itself, and once the card closes or moves on the
  next message goes to the focused session).
- **Which phrases are offered.** The page decides locally whether a first
  phrase may be a command (`mayBeCommand`, a word-slot port of the router's
  grammar, pinned against it by `tests/unit/data/voice_gate_phrases.json`
  on the desktop, the phone and the server): such a phrase is held whole
  and sent to the router, anything else types as it is said. A reply that
  does not come within 2 s (15 s for a phrase that may start a session) is
  decided here for the commands that need no server (next/previous/numbered
  session, where, commands, cancel, repeat, stop, hush); otherwise the words
  are typed and the strip says so (*Typed — the voice router didn't answer
  in time*). A near miss is typed with its reason (*Typed — no session
  called docks (did you mean docs?)*). A question about MindFlock said to
  the focused session (“where do the tickets get picked up”) is typed into
  it — the agent may well be working on MindFlock — captioned *Typed — say
  “MindFlock, …” to ask MindFlock instead*; with no session open it is
  answered from the docs as before. These lines are captions, never
  spoken.
- **Routing.** A dictation's first phrase is first offered to the voice
  router: “switch to the login fix”, “take me to the sitecheck session”,
  “open settings” selects that session (and the conversation stays there —
  later words go to it); when two match it asks *Which one: a or b?* and
  the next phrase picks (“the second one”, “copy two”). “Start a new
  session” asks *In which project?* and *What should it do?*, then starts
  it and selects it; “what needs me” / “status” / “what is it asking” /
  “what did it say” answer out loud — none of them is typed. What the
  router asked back rides with the next phrase for 30 s
  (`routePending`); a continuous dictation keeps listening for the answer,
  a single one needs another press. Everything else — and everything when the router can't be
  reached, or answers with a kind this page doesn't know — is typed into the
  focused session.
- **Said to MindFlock, mid-message too.** A phrase that STARTS with the wake
  word — as the recogniser writes it: “MindFlock, …”, “Mine flock, …”, “My
  flock, …” — goes to the router wherever it falls in a dictation, not only
  as the first phrase (`lib/voiceWords` `wakeAt` / `mayBeWake`, the server's
  `core.voice_words.wake_at`; owner report 2026-11-10). Its streamed guess
  waits whole, so none of it is typed; the words already typed stay in the
  box, and listening goes on with the same message (“over” sends it whole)
  unless the command ends it. The router hands the rest to the assistant
  (“open settings”, “open incoming work”, “open schedule”…); a phrase the router
  calls a prompt after all is typed as words. An ordinary-word form (“my
  flock”, “mind block”) counts only with the pause the recogniser writes
  after a name said to it: “my flock open settings” is dictation. The name
  itself counts only when said TO MindFlock — a pause after it, or a
  request after it (“MindFlock what needs me”, “hey mindflock open
  settings”, “MindFlock, …”); the name as a sentence's subject (“MindFlock
  should restart the server when…”) is typed. The phone page
  (`voiceWakeAddressed`) applies the same rule before handing a phrase to
  the assistant. Opening
  something by voice says so — *Opening Settings.*, *Opening Voice
  settings.* (`lib/voiceAssistant` `openingLine`) — when spoken replies or
  spoken confirmations are on (`announcesActions`), through the
  confirmations' path (the mic muted for it); otherwise the chime, as before.
- **Numbered sessions.** Sessions are numbered as the rail's badges number
  them (`railOrder`, the same rows Alt+N reads — window rows count): “focus
  three” / “session 3” selects row 3 (*There is no session 7* past the end;
  *Row 2 is a window, not a session*), “next session” / “previous session”
  move from the focused one, skipping windows and wrapping.
- **Answering by voice.** While the focused session shows a dialog (its row
  reads `clarify`) or its last `Say:` line asked a question (`GET
  /api/instances/{title}/voice` `has_question`, until it works again), a lone
  “yes”, “no”, “always” or a number goes to the router the moment it is
  committed. When the router resolved the dialog, its `keys` are pressed with
  `POST /api/instances/{title}/answer {keys, dialog_id, by: "user"}` — only
  while **Approve dialogs by voice** is on in Settings → Voice (`GET
  /api/voice` `approve_dialogs`; off: *Approving by voice is off: Settings →
  Voice*). “Always” is pressed only when the router says so, never inferred
  here. **Only words begun after the dialog was there answer it** (R8-bis):
  each phrase carries when it began — the server recognizer's first loud
  block (`Phrase.spokeAt`, minus the pre-roll when its speech began with
  it, taken on the recording's own clock — `RecordingClock`, the earliest
  `now − seconds recorded` over the level callbacks, reset when the mic mutes —
  so a page stalled by a render or terminal output doesn't make speech look
  later than it began; Web Speech can't say, so no later than 2 s before the previous
  phrase ended, `SPOKE_LEAD_MS`) — to the router (`spoke_ms_ago`,
  `spoke_at`) with when this window first had each dialog (`dialogSeen`:
  the rows' `asking.dialog_id`, a dialog read out or shown in the ask
  pop-up, the router's own answers; `dialog_seen`), and the page refuses an
  answer begun under 300 ms (`ANSWER_AFTER_MS`) after its sighting: the
  router's `early` (web-api.md) and the page's own refusal both say *&lt;name&gt;
  asked just now: say your answer again* and press nothing. The names live
  in `lib/voiceDesktop`: `ANSWER_AFTER_MS = 300`, `SPOKE_LEAD_MS = 2000`, the
  `DialogSeen` class and its `dialogSeen` singleton, and `earlyLine(name)`.
  A sighting is cleared when the rows confirmed it and stop asking, when the
  row leaves `clarify` / `limit` (answered by hand), when `/dialog` comes back
  204 (a failed fetch keeps it) and when `/answer` says 409 `dialog_answered`
  — so the same command asked again under the same dialog id is a new
  sighting; a lagging row never erases a fresh one, and a sub-agent's prompt
  under a `working` row keeps its sighting. `dialogSeen.since(title)` is the
  sighting time whatever the id; `TopBarMic` feeds `dialogSeen` from its
  `["instances"]` query-cache subscription. In practice: an answer said too
  soon is simply asked for again, and with Web Speech the 2 s lead can make a
  quick *yes* right after a prompt appears need repeating. A question (no dialog) gets the answer as a prompt: typed and
  sent like “over” — but never while a dialog is up or sighted on that
  session (*Login fix is on a dialog — answer it on the screen.*), since the
  typed *yes* or *1* would land in the dialog — with `say` per *Read replies aloud*. “Session three
  yes” answers that session without moving focus (a row number alone is mapped
  to its title and asked again). No dialog and no question: the router's
  sentence is shown (and read, with replies on).
- **Replies read aloud** are **off** by default here (the phone is the
  hands-free surface). Turned on, a draft the mic submits asks the session for
  a closing `Say:` line, and when that turn ends the line is read once —
  bare for the session you are on and talking to, and opening with where it
  is from for any other, or one you have not heard from in ten minutes
  (*“In Login fix, on fix the login redirect: We were working on the login
  page, and the redirect loop is fixed. Should I push it?”*) — only for drafts
  this mic submitted, never for prompts typed or sent from the phone. Only
  **news** is read by itself (see [Voice input](#voice-input)). Nothing is read while the mic listens; queued lines
  wait. **Hands-free**, with the same switch on (no other setting): a dialog
  that comes up on the focused session is read out name first in the phone's
  words (*“Login fix: Allow git push? Say yes, no, or always.”*), and a reply
  that asks a question opens the mic once it has been read; the mic then
  listens 12 s for the answer. A miss — silence, or words the router doesn't
  take as an answer — gets one retry (*I didn't catch that: say yes, no, or
  always.* / *Still there? …*), then it goes quiet (*Login fix is waiting on
  you*). With approving by voice off the dialog is read and *Answer it on the
  screen.* follows; the mic doesn't open.
- **Options**: right-click or Shift+click the mic (only then — it never opens
  by itself) for a small popover of controls and nothing else: *Read replies
  aloud* as one segmented row (Off / Mine / Everything — the full wording is on
  hover: Replies to what I said by voice, Everything, every session; another
  window's line starts with its name, the focused one's does not; everything
  spoken goes through one queue, one line at a time; *Everything* also turns on
  the server's `say-all` marker, `POST /api/voice/say-all`, so every prompt in
  every session — typed into a terminal included — ends with a `Say:` line
  instead of a digest), *Push to talk* (Click / Hold, the Talk hotkey beside
  it), the *Listen for “MindFlock”* switch (why standby stopped is its
  tooltip) and, while a line is read, **Stop talking**. It hangs under the mic,
  ends at the mic's right edge instead when it would cross the window's, keeps
  8 px from every edge and scrolls inside a short window
  (`placeUnder`, `lib/menuPlace.ts`). The explainers and the diagnostics line
  are in **Settings → Voice → This computer's mic**: the engines in use
  (*Recognition: server, built in (Windows via WSL) — one clip per phrase:
  16 kHz, browser resampler, a phrase ends after 1.1 s of quiet · Voice: server
  (piper)*, *Recognition: server (local) — streaming (words as you speak):
  16 kHz, windowed-sinc resampler, a phrase ends after 1.1 s of quiet* — when
  streaming, 1.1 s is only the fallback; the server's turn verdict usually
  ends it (see *Streaming* below) —
  *Recognition: this browser · Voice: this browser*, and why the server's
  recogniser isn't ready when it would be used), then the last pass, final and
  wake times. The choices are kept per browser (`cs_voice_desktop`), and
  Settings shows the same ones, so either place sets them (they follow each
  other through the `mindflock:voice-prefs` window event).

**Which engine.** In the **desktop app** (Electron — its Chromium has no
Google speech key, so Web Speech fails there on every start) recognition and
the voice both use the **server's** engines whenever `GET /api/voice` says that
kind is ready (`server_ready.stt` / `.tts`: the built-in Windows or macOS
engine, whisper, piper or a host), whatever `voice.stt` / `voice.tts` say —
those are the phone page's preference. With no server recogniser ready the mic
never tries Web Speech: it says *Speech needs the server's engine here:
Settings → Voice*. With no server voice, replies use the app's own
speechSynthesis. A server voice host that is down (Voice Lab not running,
refusing, erroring or hung) or too slow for a line's budget is the
**server's** problem first: it says the line with piper instead, one voice
per reply — a slow host is not marked down, so the next reply is in its
voice again — and `server_ready.tts_engine`
/ `tts_fallback` / `tts_down` (and the Settings line, from `tts_detail`)
say so; only with no fallback ready does `server_ready.tts` turn false and
the app use speechSynthesis (see [web-api.md](web-api.md#voice-talking-to-a-session-from-the-phone), *The voice falls
back*). In a **browser tab** it is the phone's rule: Web Speech and
speechSynthesis, unless Settings → Voice says *server* for that kind and it is
ready (Chromium builds without Google's speech service, such as Arc, need that:
their Web Speech fails with *Speech recognition failed (network)*). The mic
re-reads `GET /api/voice` when the window regains focus and after any settings
save.

**The server's recogniser** records each phrase as **16 kHz 16-bit mono WAV**
(through the page's one AudioContext, made inside the click) — the built-in
recognisers take nothing but PCM. **Capture runs off the main thread**, in an
AudioWorklet: one graph per microphone stream and context — mic →
`AudioWorkletNode("mf-voice-capture")` → a zero gain → the destination —
whose processor (`lib/voiceCapture.worklet.ts`, which Vite bundles on its own
and emits next to `app.js` as **`/voice-capture-worklet.js`**: `vite.config.ts`
`worker.rollupOptions.output.entryFileNames`; its `.map` is gitignored)
brings the microphone's rate (usually 48 kHz) down to 16 kHz on the audio
thread with a streaming Blackman-windowed sinc (the taps precomputed per
phase) and posts one block per 4096 input frames (`CAPTURE_BLOCK_FRAMES`,
85 ms at 48 kHz — the old recorder's block, so the noise floor and the
end-of-phrase quiet keep their pace): the 16 kHz samples (buffer
transferred), their RMS and the frame count. The main thread only pushes
each block into the 500 ms pre-roll ring (`MicCapture` in `lib/voiceMic.ts`,
kept at 16 kHz) and hands it to the listening recording
(`MicCapture.record()`, wavRecorder's semantics: skip, mute with tail-skip or
barge rewind, `take`, `last`, `keepS`, stop/cancel); `take()` and `stop()`
only join samples and write the 44-byte header — nothing is resampled on
the main thread, and the pre-roll and the recording share one block stream,
so they join with no gap. `MicKeeper` loads the module once per context;
the first phrase on a context waits for it at most 1.5 s
(`CAPTURE_WAIT_MS`). **Fallback** — no AudioWorklet (an insecure page, an old
engine), the module failed or is still loading after that wait: the old
path, a ScriptProcessor pre-roll ring (2048 frames) and `lib/wavRecorder.ts`
(a ScriptProcessor(4096) recorder whose clip the browser's own band-limited
resampler — an `OfflineAudioContext` at 16 kHz — brings down, or, where there
is none, the same windowed sinc; never plain interpolation, whose aliasing
folds everything above 8 kHz back into the speech band). Settings → Voice's
mic test records through `wavRecorder` too, with dictation's echo
cancellation and noise suppression (`MIC_CONSTRAINTS`). A clip ends after
1.1 s of quiet following speech (short, so typing keeps up with you) or at
12 s, and is uploaded as `audio/wav` to `POST /api/voice/transcribe`; a clip
the level meter heard no speech in is not sent.

**Streaming.** When `GET /api/voice` says `server_ready.stt_stream` (only the
local whisper engine streams) the mic streams instead of sending clips. At a
phrase's first speech it opens `POST /api/voice/stream {lang}` → `{id}`; then,
whenever the previous request is back and at least 300 ms of new audio exists,
the recorder's `take()` (the WAV since the last take, 16 kHz already — on the
ScriptProcessor fallback, through the windowed sinc — recording on) goes to `POST /api/voice/stream/{id}/chunk` —
never two at once. Each answer's `committed` words are typed as above; its
`partial` is the muted tail. The quiet before the first word is not sent. Each
chunk's `turn` verdict sets the quiet that ends the phrase (`turnHoldMs`):
about 350 ms after a radio word, stop phrase or lone command, 900 ms after a
sentence or question — but at least 1100 ms (`FIRST_PHRASE_HOLD_MS`) for a
first phrase into an empty box, so "…so far. [0.9 s] over and out" is not
routed in halves (900 ms, `FIRST_PHRASE_PLAIN_HOLD_MS`, when its words
can't begin a command), and only 600 ms (`SETTLED_HOLD_MS`) once words are
typed and the phrase has **settled** — no unstable tail, the last pass
taken after the last loud block — 1500 ms after a comma or trailing connector, clamped to
300–3000 ms (`TURN_MIN_MS` / `TURN_MAX_MS`). It falls back to clip mode's
1.1 s (`SILENCE_MS`) when there is no verdict (an older server, a malformed
`turn`), when the voice was heard after the audio the verdict judged, and for
a `command` verdict once the message has typed words (the server can't see the
box: “next session” mid-message is words; `RecognizerHandlers.blank()`). Then
`…/end` flushes its last words (the
phrase's radio word, if any, is read off the whole phrase then — "over" and
"disregard" act exactly as in clip mode), and the next phrase opens a
new stream **at once**, alongside that `/end` (the server keeps two per page,
`CLIENT_STREAMS`) — never behind its accurate pass. Its words are handed
over the moment they are back; when the phrase before is still waiting for
its `/end`, that phrase ends first with its fast words (its final, when it
comes, is only measured), so phrases still reach the dictation in order
and speaking again after a pause shows words at once. There is no 12 s cap. Letting go (or the second click) sends what
was said since the last chunk, flushes, and stops — waiting for the final
only the finals' usual round trip (`finishWaitMs`, as for "over"; a clip
waits for its transcript, up to 45 s; Web Speech 1.5 s), then stops with the
words already typed. A dictation's **first
phrase** still goes to the router whole: when its first words could start a
command ("switch to …", "what needs me", "stop" …) it waits for the end of the
phrase; when they can't — almost every prompt — it is typed as it comes. A
`409` on the open means the server can't stream right now: that phrase and the
rest go as clips. Any failed chunk or end (the network, a stream expired after
60 s, a 5xx) drops the stream (`DELETE`), types the words held back, says
*Streaming stopped (…) — one clip per phrase from here* once, and the rest of
that dictation goes as clips. How the `Say:` line is produced and which
engines exist: [Voice: talking to a session](#voice-talking-to-a-session).

**Sidebar** — session list with drag-to-reorder, stage chips, and a
close ✕ per row (closes the session, keeps the worktree). The chip is the
row's state; a status dot is drawn only where it adds something — a dropped
terminal socket (red), or a node of a family tree, whose connector lines meet
it. Long titles ellipsize **in the middle** (`add-readm…-setup-2`), so the
suffix that tells two sessions apart is never the part cut (full name on
hover; the pane title does the same); a session cut from a different repo than the one the
server manages shows a compact `⇄` glyph whose tooltip carries the repo name and
full path. Under each row title a muted **context line** shows the session's
total diff stat at a glance — `+120 −8 · 6 files`: everything the session has
produced vs its base branch, committed + uncommitted, untracked files included
(green/red tints; hidden when there are no changes or the backend doesn't
report `diff_stat`; the tooltip splits out the uncommitted slice); the same
line appears in the pane header while the pane is wide enough. A session
another session's agent spawned or adopted (see
[Agent teams](#agent-teams-mindflock-mcp)) nests under its parent and carries
a status line under its name; the parent carries a roll-up of its workers, and
its workers start **folded** under it (see [Fold a family
away](#agent-teams-mindflock-mcp)). The chip says the state in a word or two —
the same words the phone's rows and the bell use (`docs/vocabulary.md`) — so it
is never cut at the rail's default width: a route parked on you reads
**Needs you**, one at its halt point **Paused**; the stop it waits at
(**Needs you: Approve the merge**, **Paused before Push**), a limit's resume
time and other long words are in the chip's tooltip (`lib/railChip.ts`) — the
row's second line never repeats the status. A status line built elsewhere (a
worker's, a lane's, a held start's) drops the words that say the chip's state
and keeps what the chip does not: under **Working**, *working · 32m* reads
**32m** and *→ PR · working 12m* reads **→ PR · 12m**; under **Awaiting task**,
*idle — no report* reads **no report**; words that differ from the chip's
(**✗ failed** under **Awaiting task**) stay. A line left with nothing is not
drawn (the row is a line shorter), and its full words go in the chip's
tooltip; a shortened line keeps them in its own (`lib/stateWords.ts`
`withoutChipWords`). **Agent closed**'s remedy (**↻ Restart**, **· Start**)
**Your turn**, one at its halt point **Paused**, and the stop it waits at
(**Your turn: Approve the merge**, **Paused before Push**) goes on the row's
second line; a limit's resume time and other long words are in the chip's
tooltip (`lib/railChip.ts`). **Agent closed**'s remedy (**↻ Restart**, **· Restart**)
joins its chip while the row is hovered or has keyboard focus, so a resting
rail leaves the session's name the room. The second line under the name is the
session's **description**: its `purpose` when the server sends one (a summary
a model wrote from your prompts — the tooltip says so, then shows the prompt —
or your own prompt as typed), else its task headline, else its newest prompt.
It spans the row's width and may take two lines. A worker nested under its
parent shows its purpose too: the indent says whose worker it is.

**An empty rail says so, once.** With no sessions at all (the list read,
not still loading) the rail holds one quiet line, *No sessions yet — New
(Alt+N) starts one.* (`#rail-empty`) — words, not a second New session
button; the main area's empty state has that.

**The row's lines, and where its marks go.** A row reads, top to bottom:
the **name's line** (Alt+N number, status dot, name, state chip; ⋮ ✕ at its
right end), the **sub-line**, and the **purpose** (up to two lines, below).
Everything under the name's line starts at the **name's left edge** — never
under the number or the dot, never over the rail's guide line — measured per
row (`--name-x`), so it holds with or without the Alt+N number, nested or
not.

The sub-line says what the chip does not — a lane and its age (**→ PR ·
32m**), a worker's report (**✗ failed**, **↳ api · ✓ reported**), why a start
waits — and then the row's **marks**: a stuck background job, checks,
Verify's verdict, a red zone, a long command, **slowed**, a shared-folder
peer, its listening ports, ⧉ (in its own window), who else is here, ⑂ (a
shared branch) and a guest's pill — drawn in that order, the one you must
act on first. As many marks as fit follow the words; the rest fold into a
**+N** chip, least urgent first, the words keeping their whole width while
folding makes room for them (`lib/rowMarks.ts` `marksToFold`). Its tooltip
and its menu (**Also on this session**) say each folded mark in words; one
that does something (a job's or a long command's menu, Verify's checklist,
⧉, a port) still does it from there. A mark that says something went wrong —
failed checks, a failing verdict, a stuck job — never folds, and a **+N**
holding one is red; marks that can't follow the words wrap together under
them, at the same left edge. A row with nothing to say there has no sub-line
(it is a line shorter); a row with marks but no words draws them on the
name's line, between the name and the chip, when they all fit beside the
whole name (`marksInline`).

The name keeps its first 12 characters and the ⋮ ✕ their room: on a narrow
rail, when the name at that floor and the state chip don't both fit on the
name's line, the chip leads the sub-line instead, at the name's edge
(`chipsUnder`; on a narrow rail the ⋮ ✕ keep no room on rows that aren't
selected, see [Session row actions](#session-row-actions-the-rows--or-a-right-click),
so at the default 260 px a row is its name's line and its sub-line, as
before). These choices allow for the chip as it is drawn on hover (an
**Agent closed** chip's **↻ Restart** joins it then), so hovering or
selecting a row never changes its lines.

Until 2026-12-15 the marks sat on the name's line beside the chip. With a
cut name, a chip in words and the ⋮ ✕ there, that line was nearly always
full, so the row wrapped the marks onto a line of their own that started at
the row's left edge, under the number — four lines with three left edges.
Simulated people, asked to find why billing-export wouldn't push, went
straight to its red **Checks ✗** 5 times in 20 with the never-fold rule, 3
with every mark in a pile, and 0 with the failure folded into **+4**.

**Sessions on other computers.** Sessions from another of your computers (titles
`<device>::<name>`) and a peer's shared ones ride on the rail too. Once the
rail's rows come from two or more computers, it groups them under a small header
per computer — **This computer** first, then your other computers by host name
(exactly as the computer reports it — never re-cased, never cut:
*ethans-mac-mini*), then each peer — each reading
*15 · 5 need you*: its session count and, in the attention tone, how many of
them need you in words (this computer's count includes a route with no
session, so the headers add up to the Overview's count). Click a header to fold it (remembered, `cs_devcollapse`). A
header's **⋯** holds what is about that computer: *Not one of your computers yet*
with **Add to my computers…** (a dot on ⋯ says there is something to do),
**Connect…**, and **Disconnect…** (which asks first). A rail whose rows are
all on this computer shows no headers; one whose only rows are on a single other
computer keeps that computer's header, so nothing reads as local that isn't
(`lib/railDevices.ts`).

**What needs you is on top** (`components/sidebar/railPin.ts`). In each
computer's section the sessions that need you — a question or a permission
prompt, a route stop waiting on you, a route paused or halted, a plan to
approve — are drawn first, in rail order, and numbered first. No fold ever
hides one: not a folded computer (its needing rows stay under the header), not a
folded team run, not a folded family, not the quiet fold. A worker that needs
you comes up **with its family**: its parent (and, if the family is open, the
rest of it) is lifted to the top too, so the worker is listed once, nested
under its parent, never as a loose copy above and again in the family. When a
section that needs you is scrolled out of sight (another computer's at a short
window), a one-line **↓ 1 needs you on ethans-mac-mini** sits under the list
(↑ when it is above; the tooltip names the sessions); a click scrolls the row
into view, and the line goes once the row is in sight. On a long section
(8 rows or more) three or more idle sessions fold behind a **+N quiet** line
at the section's end; click it to show them (**Fold N quiet** folds them
again; remembered per browser, `mf_quietopen`). Only a quiet (**Awaiting task**) chip
folds: an **Agent closed** row stays in sight with its Restart. The focused
session, a team run's members and a family never fold that way. A team run's
header counts its members that need you with the same rule.

Above the list: **+ New**, then one row — **▸ Tools 5** beside **Find a
session** — that holds the **customizable bars** (see below) folded: closed,
it is one line, and the tooltip names the bars in it; open, the bars are a
popover anchored under the row, drawn over the list rather than pushing it
down. It closes on `Esc`, a click outside, or once a plain button in it has
done its job; it is not remembered, so every reload starts with it closed. The **Usage** and
**Memory** items are not in it, nor anywhere in the rail: they are in the
bottom bar ([Layout](#layout): the bottom bar). The bars:
the **Assistant** bar
per computer — **this computer first** (its host name and *this computer*), then
your other computers, then each peer — each with its session count and, in
the attention tone, how many of them need you (`needsYouByDevice`: the headers add up to
the [one need-you count](#one-need-you-count)); click a header to fold it (remembered,
`cs_devcollapse`). A rail whose rows are all on this computer shows no headers;
one whose only rows are on a single other computer keeps that computer's header,
so nothing reads as local that isn't (`lib/railDevices.ts`). Above the list:
**+ New** and a stack of **customizable bars** (see below) — the token/cost
**Usage** readout (hidden while there are no sessions), its twin the
**Memory** row (see below), the **Assistant** bar
(**Chat** · **Instructions** — **Instructions** opens the
assistant's editable agent file, its standing instructions; the chat window's
head has the same editor under the same word, and so does the palette's
**Assistant instructions (agent file)…** — "Agent" on its own means the coding
agent only. If the file can't be read the editor says *Couldn't load the
instructions.* with a **Retry**, and Save stays off until it loads, so an empty
box never overwrites the real file; a failed restart is reported, and a click
outside never drops unsaved edits. The to-do list that used to sit here is the **To-do** bar now —
off by default, since the top bar's **Needs you** (its **Your list** tab) opens the same list; turn it on in Customize →
Sidebar; see [To-do](#to-do)), the **Shared files** row (**Open** · **Add**, right
under To-do — or under the Assistant when To-do is off; see
[Shared files](#shared-files)), the **Prompts** bar (your saved prompts, one click from any
session — see [Saved prompts](#saved-prompts)), the **Tickets** bar (pipeline on/off switch and state dot;
it appears once a ticket source is connected), the **Pull requests** and
**Issues** bars, and one bar per extension. Under the
list, a **★ Favorites** link shows once you have starred a session (see
[Favorites](#favorites)) and a **Recently closed** link once anything is
closed (see [Recently closed](#recently-closed)). Below: **View** **Auto** · **1** · **2** ·
**4** · **9** (one button per grid size, the active one filled), the session
count and **⚙ Customize** (see [Customize](#customize)). There is no **?**
here: Help is the upper bar's **?** (see [Help](#help)), one Help in one
place. The command
palette, Incoming work, Verify and Settings live in the top bar, not down here, and
the desktop-notification on/off toggle lives in Settings → Notifications.
Disk management is not a screen of its own any more: it is the same page as
[Recently closed](#recently-closed).

**The calm first hour** (`lib/calm.ts`). A newcomer — no session yet, or a
first session under a week old, read from the server's setup record (the
`repo` step's date), so every device agrees — with fewer than three sessions
sees only what the first hour needs: the sessions, **+ New** and **Setup**.
The usage strip, the **Memory** row, the **Assistant** bar, the **Shared files** row and every extension's bar (Database,
Usage optimizer…) join the *default* hidden set; the **View** row's pane
counts (never its Terminals · Overview toggle), the
**Find a session** row (`/` still opens the finder), the "more bars" 💡 hint and the rows'
Alt+N numbers wait too; and pane headers are calm unless you customized them (see
[The pane header](#the-pane-header)). Three sessions, or a week, brings the
full screen back by itself. A choice the person made always wins: bars set in
Customize (here or synced from another computer) are never touched, and a View
preset other than Auto keeps the counts shown.

The top bar is calm too (`topBarShows` in `lib/calm.ts`): **Verify** appears
with the first checklist and **Schedule** with the first template — until
then each has only an empty state to offer, and both compete with *③ Start
your first session*. Hidden is not removed: **Alt+V** / **Alt+S**, the
palette and the `#verify` / `#schedule` links open them all along, and once
the first hour ends both are always on the bar. An item simply appears; there
is no fanfare. The first time a top-bar dialog opens in the calm first hour,
its [tour](#tours) runs once by itself.

The decision is made **before first paint**: `/api/setup` carries the doctor
and can take seconds, so until it (and the session list) answer, the screen
uses this browser's last calm decision (`mf_calm_hint` in localStorage — a
render hint only, never a first-run flag) and the server's answer replaces it
the moment it lands. No dense layout flashes and then collapses on reload.
With no hint either (a new browser) the first paint is **calm** until the
server answers — never dense-then-calm: a veteran on a new browser sees a few
bars arrive a moment later, which reads as loading, where the full chrome
flashing for seconds and then vanishing read as something going wrong.

The footer's **Setup** chip is amber only while a *required* step is left;
once the three are done it turns neutral (*Setup 3 of 3 · 2 optional* is an
offer, not a warning).

The footer's doctor chip (*⚠ setup issues — open Setup*) stays down while the
Terminals view's **Get set up** card or the **Setup** chip is showing — they open the
same checklist, which lists the issue. Setup has **one count** everywhere
(`setupCount`): the chip, the card and the modal all say **Setup 1 of 3** for
the three required steps, then **Setup 3 of 3 · 2 optional** while optional
steps are left (see [First-run onboarding](#first-run-onboarding)).

**Customizable bars** — the sidebar bars are movable and hideable, driven by a
shared registry (`sidebar/barDefs.ts`: Usage, Memory, Tickets, Pull requests, Issues,
Verify, Assistant, Prompts). A **fresh install shows four** (`DEFAULT_VISIBLE_BARS`) —
**Usage**, **Memory**, **Tickets** and **Assistant** — so the flagship ticket → session flow
is reachable out of the box without being overwhelming; **Pull requests**,
**Issues**, **Verify** and **Prompts** start hidden. **Customize** toggles each bar
on/off, and bars drag-to-reorder by their ⠿ grip (the session list is a fixed
anchor bars can sit above or below, but which never itself moves). Order and the
hidden set are synced prefs (`hidden_bars`, `bar_order`). A bar added after you saved an
order (Prompts — `LATE_BARS`) appears just above the session list rather than
below it, Memory (`FOLLOWS`) lands directly under Usage wherever Usage sits, and
a hidden set saved before either existed leaves it visible.

**CPU gauge** (no longer drawn in a bar: a busy CPU is the bottom bar's
*● CPU busy*; the words below are still the memory popover's CPU line, **CPU 31%** and a meter where the
CPU's use can be read; model in `usage/cpuModel.ts`, `cpuGauge`) — the
machine's CPU; its tooltip says it in plain words from `cpu` of `GET /api/system/memory`
(`backend/cpu_pressure.py`): **CPU 2.1 jobs on 8 cores**, small and muted
while things are fine; **CPU busy: 12 jobs on 8 cores** in amber and **CPU
overloaded: 34 jobs on 8 cores** in red and bold once the kernel says
processes have waited for a CPU 40 % / 70 % of the last minute. "Jobs" is the
one-minute load average. The tooltip has the wait share and the 1/5/15-minute
loads. Without PSI (macOS) the load per core sets the colour; where neither
can be read (native Windows) there is no CPU gauge. The percentage comes from
`/proc/stat`, or on macOS from psutil's CPU times (the server's first reading
there only primes them, so the word shows until the next poll). A machine whose
memory cannot be read still shows the CPU gauge on its own. While a session on
another of your computers is focused, the gauge reads that computer's CPU and its
tooltip names it, like Mem's.

**The corner stack** (`components/corner/CornerStack.tsx`, rules in
`lib/cornerStack.ts`). Everything that floats at the bottom right is one
column, nearest the corner first: the corner card (a question from a
session you can't see; it places itself and takes one of the places), then
the warnings (the connection, memory, a long command), then the toasts (an
Undo first) and the welcome card. At most two show at once. The column is
never drawn over a card (the Needs you card, a pane's compact card, the
corner card), the Not now line, Routes' row buttons or anything marked
`data-corner-clear`: it rises to the lowest place clear of them, under the
two top bars, and a panel with no place or no room waits, unseen, and
shows when one frees. A waiting toast's timer holds, so an Undo is up for
its full time once it shows. The stack sits under the dialog layer, so a
dialog is never covered (first-time judge, finding 7).

**Long commands** (`LongCommandNotice.tsx`, words in `lib/longCommandWords.ts`,
actions in `lib/longCommands.ts`) — a command an agent started that has run
past `general.long_command_minutes` (default 10) while still using CPU or disk
(`backend/web/core/long_commands.py`). Three places say so: a card at the
bottom right, above the memory notice in the one corner stack (see "The
corner stack" below), with one
line per command — its session (click to show it), the command, how long and
what it uses ("21 min · 98% CPU", "waiting on disk") — and **Stop it** /
**Leave it**; an amber clock chip on the session's rail row (**⏱ 21m**, or
the count when there are several; the words are in its tooltip) whose menu
holds the same two; and a toast plus a bell row (`session.long_command`,
classed *needs you*), once per process. Stop ends the command and what it
started (SIGTERM, SIGKILL after 5 s) and leaves the agent a MindFlock note
saying what was stopped and why; Leave stops mentioning that process.
The card, the toast and the bell row speak only while the CPU reads busy or
overloaded, and only for a command worth stopping: its own tree uses a whole
core or more, and fair share has not already slowed its session to make room.
A lighter one, or one already slowed, keeps the row's chip and nothing else
(`worth_a_card`; the poll's rows carry `card`). The default threshold is 10
minutes. Linux only (the watch reads `/proc`): a Mac or native Windows
server never lists a long command, so none shows for it.

**The Memory popover** (`usage/OverallMemory.tsx`, model in
`usage/memoryModel.ts`) — the low-memory notice's **See what's using it**
opens it at the button (the top-bar gauge that first drew it is gone; the
bottom bar's Computers › This computer holds the same numbers, with its
Details fold). It reads `GET /api/memory` every 15 s while open
(`useMemoryDetail`). It lists, top to bottom: **This machine** (in use,
swap if any is used, and the pressure in words), a last-hour sparkline of memory in
use against the machine's total (`GET /api/memory/history`, plain SVG, fetched
only while open), **Sessions** biggest first, each with its number and a bar
(clicking one opens it as its rail row would, and its tooltip splits agent / MCP
servers / other), and **Outside MindFlock**, the biggest processes in no
session's tree (name, a short command line, MB; the full command is in the tooltip;
the MindFlock server names itself). Sessions and outsiders share one bar
scale, so another app's 4 GB python shows up as the biggest bar.
Inside WSL (`host_*` set in `GET /api/memory`) the machine block adds a
**Windows** line — Windows' own used / total (pct %) — under the VM's numbers,
and when Windows' level equals the overall level and that level is *low* or
*critical*, **Pressure** reads *Windows: …* and the row's tooltip says
*Windows is short of memory: …* — only when Windows alone is the cause
(`guest_level`, the VM's own level, reads better), the same rule as the
backend's `message`.
On **macOS** the numbers come from psutil and the colour from the kernel's own
memory pressure (`kern.memorystatus_vm_pressure_level`: normal, warn → *low*,
critical → *critical*), not from how much is free: a Mac keeps little memory
free on purpose. Available is the larger of psutil's free + inactive and the
kernel's own estimate (`kern.memorystatus_level`), so a healthy Mac reads
something like **Mem 6.1/16 GB**, neutral (`backend/memory_pressure.py`,
"macOS").
**Your other computers** closes the popover (`usage/OtherDevices.tsx`), on this
machine's popover only: one quiet line per linked computer, its name over the
same line as its Placement card (*10 cores · CPU 23% · 9.1 of 16 GB free*), so
another computer's CPU and memory read without focusing one of its sessions. The
lines come from the capability reports this server already pulls every 30 s
(`GET /api/placement/devices`), fetched once each time the popover opens; a
computer whose report is missing or stale reads *not reporting*, never its old
numbers. No other computer (or a server without placement): no section.
An older server without `/api/memory` still gets the row, from
`GET /api/system/memory`, and its popover shows only the machine line. Customize
hides it like any bar; the phone page has no usage line, so it has no memory
line either.

**Another computer's numbers** (`lib/deviceGauges.ts`). Focus a session that
lives on another of your computers (a `<device>::<title>` row — not a peer's
shared session) and the Usage, CPU and Mem gauges read **that computer**, its
name leading each tooltip: *ML-Rig's memory: 14 / 64 GB in use*, *ML-Rig ·
Claude usage: 62% left · resets 2h*. The popovers open on the computer's name instead of *This machine*; the
Memory popover's sessions open the matching `<device>::<title>` row; the Usage
breakdown's Session row sums only that computer's sessions. The numbers are the
computer's own answers through this server's relay
(`/api/devices/<device>/fwd/api/memory`, `…/api/system/memory`,
`…/api/memory/history`, `…/api/usage`; see [web-api.md](web-api.md)), polled
at the same rates as this machine's and only for the one computer shown — this
machine's `/api/memory` and `/api/usage` polls pause meanwhile. Focus one of
this machine's sessions (or none) and both rows are this machine's again. A
computer that can't answer — offline, or a MindFlock too old to forward these
routes (404/502) — reads **ML-Rig · can't read memory** / **… can't read
usage** (muted; a click asks again), never this machine's numbers under its
name. The low-memory notice is about this machine: while the row reads another
computer, its "See what's using it" opens this machine's popover at the notice.
Outside processes from another computer come without their command lines.

The three automation bars carry the **names of the Incoming work tabs they mirror**, so
one feature has one name: **Tickets**, **Pull requests**, **Issues**. Each bar's
label is its door — a button (`.dc-open`) that opens that Incoming work tab — so a bar
is a status light, a switch and a door rather than the only way in; Incoming work is in
the top bar whether or not its bar is showing. Each switch's tooltip names the
Incoming work switch it mirrors (**Tickets**, **PR review comments**, **New issues** on
Incoming work's Auto-start tab), and a switch that fails says why in a bottom-right
card rather than a browser `alert()` (which the desktop app does not
implement). Turning a
feature's bar on is still how you get an at-a-glance dot for PR review and
issue handling once you've connected them. The bars' labels read
**GitHub PRs** / **GitHub issues**, like the Incoming work tabs and Customize, with
the switch labelled (**Auto-address** / **Auto-start**, like the Tickets bar's
**Auto-start**) and a dot that turns red when offline or on a network error. There is no
"pause everything" control: each bar's switch is the one that turns its
automation off.

**Window rows** — every open non-session window (MindFlock logs, System
logs, the Assistant chat, a verify watch window, an extension pane such as a
database table) gets a row IN the session list (`sidebar/WindowList.tsx`),
a first-class member of the rail: it carries the same `Ctrl/Alt+1…9` number
badge, drags to reorder among the sessions (one saved order holds both — a
never-dragged window still starts below the sessions), is toured by
`Ctrl+Tab`, and is found by the finder by its title. Clicking a row
selects the window (top of the MRU, so a capped view brings it on screen) and
its ✕ closes the window — the same ✕ every non-session pane head carries at its
top right. A **session** pane's head carries **−** there instead: it hides the
window and the session keeps running, so ✕ always means close (see
[the pane header](#the-pane-header)). Closing a verify row closes only the
watch window; the run keeps going and the Verify dialog reopens it. Verify
*sessions* stay off the session rail (they are not work); their open windows
list here like any other window. What keeps one off the rail is the row's
`hidden_by: "verify"` flag the server records when Verify creates it (see
[web-api.md](web-api.md#get-apiinstances)), not its name — a session you name
`verify-anything` yourself is listed, numbered and promptable like any other.
The Assistant — the one window here that takes input — also accepts a dropped
file the way a session terminal does; the read-only tails do not — see "Hand a
file to the agent" below.

The **Assistant row wears the same activity chip a session row does** —
`running` / `question` / `limit` / `idle` / `offline`, painted from the same five
words by the same helper (`lib/stage.ts` `activityChip`, split out of
`chipState` so a window that has an agent but is not a session shares the
vocabulary rather than growing a second copy of it). It is fed by
`GET /api/assistant/state`, polled because the session event bus only speaks for
sessions the engine owns. The pane **head** deliberately carries none:
`.pane-head .stagechip` is `display:none` for every window, so status belongs on
the rail row and a chip added to a header would render invisibly.

A drop **merges into** the saved order rather than replacing it: the browser
only ever sees the rows it currently has, so replacing would drop everything it
cannot see — the sessions of a sleeping remote computer, a folded worker —
and reordering two rows would silently shuffle rows that were not on screen.
Merging keeps the absent ones where they were.

**Order: what waits on you first.** The sidebar is the fleet view (the
Terminals grid is a focus view). Inside each computer's group the rows fall in
seven ranks: **waiting on you**, **stopped or failing**, **to check**,
**working**, **waiting to start**, **idle**, **finished** — and inside a rank the
longest wait comes first. The first three ranks are the server's one Needs you
list (`lib/oneList.ts`, its `blocked` / `trouble` / `to_check` bands and each
card's `since`), never a second count: a row the server says needs you but the
list does not carry ranks as idle. The other ranks, and every row of a server
without the list, come from the row's own `urgency` and `since`, which
`GET /api/instances` sends (`backend/web/core/session_view.py`, see
[web-api](web-api.md)). A family moves as one block ranked by its most urgent
member, keeping its own order, so workers stay nested; window rows rank as idle
(`components/sidebar/order.ts` `fleetOrder`).

Line 2's right end says since when (`components/sidebar/Since.tsx`): *12 min*,
*3 h*, *2 d* for a row that waits on you or is stopped, to check, idle or
finished, and nothing for a working or starting row. The time is part of the
row's spoken name (*waiting 12 minutes*), and its tooltip gives the clock time.

The order is calm (`useFleetOrder`): a change lands within 300 ms, so a session
that starts asking moves up within a second, and a burst lands as one move.
Nothing moves while the pointer is over the list, a row has keyboard focus, a
row is dragged, or a key was pressed in the last 1.2 s anywhere on the page; the
held change lands when that ends. A row that stops waiting on you keeps its
place for 30 s, so answering it does not make it jump away under the cursor,
and a new session ranks at least with the working ones for 2 minutes.

**Sort ▾** beside **Find a session** (`#rail-sort-toggle`) offers **What waits on
you first** (the default), **By name** and **By project** (A to Z by repository,
then by name; numbers compare as numbers). A choice is kept in this browser
(`mf_rail_sort`). A choice saved by 0.24 keeps its exact effect: **Manual**
(your drag order) and **Needs you first** (five classes over the drag order,
`lib/railSort.ts`) still work as before and show in the menu while chosen.
Customize → Session list's switch is *What waits on you first*; off is your own
order. Alt+N numbers, `Ctrl+K N` and the palette's Focus rows follow the rail as
shown in every order but your own, where they keep the drag order. It only
reorders rows: what is hidden or folded stays so.

**Manual means manual.** In Manual no row moves because its state changed:
a session that starts needing you stays in its drag slot (its chip and the
headers' counts say so). The one exception is a row a fold would hide — a
folded computer section or a folded run group — which still shows at the top of
its section, so a session that needs you is never out of sight
(`components/sidebar/railPin.ts` `pinsFor`). The Terminals grid's tile order
follows the drag order in every mode.

**Command palette** — `Ctrl+P` or `Ctrl+Shift+P` (`Cmd` on Mac, or the top bar's
magnifier icon) opens a fuzzy-filtered palette over everything. Commands come
first and the jump rows last: **New session…**, then the dialog openers — Open
Incoming work (plus **Incoming work: Tickets** / **Incoming work: GitHub PRs** / **Incoming work:
GitHub issues** — the tabs' own names — so typing "issues" lands on that queue instead of on a dialog you then
have to navigate), **Go to the next Verify stop that needs you**, **Customize…**, **Prompts…** (*manage saved prompts*),
**Schedule…** (`Alt+S`; also on the short menu), **Templates…** (*your templates — in
Schedule*, the name it had, kept so the word still finds it), **Schedule a task…**
(*daily, weekdays, once or cron* — opens Schedule on a new one with **Run on a schedule**
ticked; *template*, *new scheduled template* and *schedule a session* still find it), one **Run now: <name>** (*fresh session, task sent*) per saved setup that has
a folder (*template* finds these too; SPEC §17.4 keeps the word out of the UI),
**Assistant instructions (agent file)…**,
**Reopen last closed session** (`Ctrl+Shift+T`), **Recently closed…**, Open Settings / Doctor / **Open Setup checklist**,
**Settings → …** rows for what you typed (`palette/settingsSearch.ts`: one
entry per screen plus a few controls, matched on the words people use —
"github", "notification", "worktree", "parallel", "phone", "token", "theme"
— each opening Settings on that screen, scrolled to the control, with one
small line under it saying what is behind it: *Phone alerts — Push
notifications to your phone (ntfy)* vs *Your phone — Use MindFlock itself
from your phone*; a title match ranks above a subtitle match; listed right
after the commands whose names contain the text),
**Show the welcome again** (the one welcome card, [Tours](#tours) — found by
*tour*, *help* or *how*), Toggle sidebar, Keyboard
shortcuts — then the focused session's verbs (Commit / Push / **Open PR** /
**Merge PR** once there is a PR / Open / focus IDE, Rename…, Queue prompt… *sent when the agent is free*, Split…
only where a split can actually start, **Pause session** (*stops the agent;
keeps it in the sidebar to resume* — the one place in the desktop UI that
pauses; the menus and the pane header only resume) / **Resume session**
(whichever applies),
**Close session** (*Ctrl+W · stops the agent and moves it to Recently closed*) and
**Delete session…** (*removes the worktree and branch*, asked on a card),
**Find file on map…** (opens its Map; `/` there is the Map's find box)) — each
named `<verb> — <session>` with the session's rail name, never its raw title —
then one **Focus:** row per session, named exactly as its rail row and wearing
its state's word (*Working*, *Question*, *Idle*) in its tone, then extension
commands. Type to filter (subsequence match), `↑`/`↓` to select (the list
scrolls with you; it is a listbox the input points into, for screen readers),
`Enter` to run, `Esc` to close. Both bindings work from anywhere, including while a
terminal has keyboard focus — the same VSCode trade-off as its quick-open/palette
keys.

The palette opens on a **short menu**, not the whole index: first the sessions
that need you (up to five, in the bell's Needs-you order — the list `Ctrl+K N`
walks, `lib/needsYou.ts`), then New session, the
sessions you last looked at, Incoming work, Verify, Schedule, Setup, Settings, Show the welcome again,
Keyboard shortcuts (the first nine), and **All commands…** (`palette/paletteRank.ts`). Typing matches
labels and a few plain synonyms (*help* finds the shortcuts and the tours,
*install* finds Setup and the Doctor). An **outward verb** — Commit, Push,
Open PR, Merge, Pause, Close, Delete — is never the `Enter` default: typing a
session's name highlights **Focus: <name>**. **Join with code …** is offered
only for a real code shape (a dashed `XXXX-XXXX` computer code or an
`mfp1:`/`mfp2:` invite) — an eight-letter word like *worktree* is not a code.

**New session: <text>** — any typed query except a code also gets this row
(`newSessionRow` in `palette/paletteRank.ts`; the label is cut at 60
characters with …, the full text is kept). It does not start anything by
itself: it opens the [New dialog](#new-session-dialog-describe-it-in-a-sentence)
with the text in its describe box, one task (never split into a batch), the
same create path as **New**. **Start** there begins at once when the sentence
names one known project; otherwise the agent picks the folder and you check it
first. The row is the `Enter` default when no command matched and no Settings
entry matched better than by just containing one of its words
(`settingsMatchStrong`); otherwise it comes after the matches, before the
past-session search rows.

**Shortcut sheet** (Ctrl+/ or ⌘/ from anywhere; `?` when no terminal or text
field has the keyboard; or **Help → Keyboard shortcuts**) — three columns,
**Anywhere** · **A card in Needs you** · **A session**, read-only, with
**Change shortcuts…** (Settings › Keyboard). In a browser tab, each row
leads with the combo that works there (Alt+N before Ctrl+N, Delete before
Ctrl+W), keys the browser keeps for itself (Ctrl+N/W/T, Ctrl+Tab, Ctrl+PgUp/Dn,
Ctrl+1…9) are drawn faded, and rows with nothing usable in a tab sort last,
tagged **desktop app**. In the desktop app nothing is marked.

**Narrow window** (≤ 760 px) — the sidebar becomes an overlay that starts
closed (the top bar's ▯ opens it; picking a session closes it), and **Auto**
view shows one pane. Nothing is saved: widen the window and your own sidebar
choice is back.

**Terminals** — terminal panes in a draggable grid (grip `⠿` to rearrange; layout is
persisted). The view mode caps how many panes are visible. **Terminals ▾** offers
**Auto · up to 4**, **1** to **4**, and **6** and **9** marked *small panes*.
Auto shows at most four: the session you are in and, with more than four
sessions, the three that wait on you longest on this computer (the sidebar's
order, `autoTitles` in `components/grid/layout.ts`), filled up by the most
recently used. A number shows that many, the most recently used winning a slot;
the rest keep running hidden and the sidebar lists them all. A session that loses its slot
keeps its terminals connected off screen (the six most recent; `parkTerms` in
`lib/terminals.ts`): closing them let its tmux window fall back to the
engine's 80x24 client, so the agent redrew and the scroll place was lost —
switching back showed older output. A hidden, gone or popped-out session's
terminals are closed as before. A session still
provisioning shows a placeholder pane ("the first provisioned run clones the
base repo…") until its terminal is live.

**Missing workspace** — a session whose workspace directory vanished (deleted
outside MindFlock; the backend flags it `workspace_missing`) renders as a
muted/hollow sidebar row with a **missing** chip (the pane placeholder tooltip
still spells out "workspace directory no longer exists") and a single **Delete**
action (also on its pane placeholder), which removes the dead session via
the existing DELETE. Diff and context line are suppressed. Delete is
**optimistic**: the row and pane drop the instant you click (single row or the
bulk **Delete missing**), while the DELETE — tmux kill + worktree GC — runs
behind them; the 4 s poll suppresses still-listed pending sessions so they
aren't resurrected mid-delete, and a failed DELETE restores the row with a
toast.

**No origin remote** — when a `committed` session's repo has no `origin`
(backend `has_origin: false`), the pane's next-step button becomes a
non-destructive "No remote — add origin…" hint: the tooltip shows the
`git remote add origin <url>` command and clicking copies it. Push errors from
the API (including the friendly 400 in this case) surface as toasts.

**Per-pane tabs**

- **Agent** — the coding agent's terminal (WebSocket → tmux).
- **Terminal** — a real shell in the workspace (separate tmux, lazy-created).
  Commit runs here so you watch pre-commit hooks live.
- **Diff** — the session's changes, grouped per file with collapsible
  sections; clicking a file loads its whole-file diff. Two baselines (toggle
  persisted): **All changes** (default) diffs against the fork point from the
  base branch — committed + uncommitted, the same total as the header badge —
  and **Uncommitted** shows only working-tree changes since the last commit.
  Split/unified view toggle is persisted too; until you press one, a pane
  under 700px reads Unified (Split's four columns crush the code there). The
  open tab reloads when the session's diff stats move, within a second or
  two of an edit while it is on screen (it asks `…/diff-stamp` every 1.2 s,
  `lib/diffLive.ts`; a hidden tab or window asks nothing), and on **↻**. A diff
  past 2,500 lines draws only the files near the view (each other file holds
  an empty box of its height), so a 200-file diff opens and scrolls like a
  small one; a note's jump draws its file first. Each
  file header has a **Map** button (*Show <file> on the map*); the Map's file
  card **Open diff** opens this tab on that file. Switching baseline or file
  shows *Loading diff…* until that diff arrives (never the previous one under
  the new heading), and a slower earlier answer is dropped. `Ctrl+K G` opens
  this tab; each tab's tooltip names its chord.

Terminals keep tmux mouse scrolling (speed configurable in settings);
**Shift+drag** (Alt+drag on macOS) selects text and auto-copies it.

**Hand a file to the agent** — drag a file onto a terminal (or `Ctrl+V` an
image) and its bytes are uploaded, then the saved **absolute path** is typed
into the PTY followed by a space. The agent CLI runs on this machine and can
see neither the browser's clipboard nor the filesystem you dragged from, so
"look at this screenshot" has to become a path it can open. The pane highlights
(`.file-drop`) while a file-carrying drag is over it; dropping N files types all
N paths, space-separated and quoted if a path contains spaces; anything over
20 MB is refused by the API.

The gesture belongs to windows that **take input**: a session's Agent and
Terminal panes and the **Assistant** chat. Windows you only watch — MindFlock
logs, System logs, a verify watch — have no prompt to paste into, so a drag
passes straight through them (and is caught by the page-level guard that stops
the browser from navigating away). An addon pane with its own terminal is built
by `core/ws-xterm.js` rather than by either of the two callers above, so it does
not have the gesture either.

Where the file lands depends on the window, and only on that: a session
terminal stores it inside that session's workspace under `.mindflock_pastes/`
(git-excluded, so the agent needs no out-of-tree read and the file never joins
a commit), while the Assistant — which has no worktree of its own — stores it
under `~/.mindflock/pastes`, the same bucket the phone UI uses. Either way the
agent receives an absolute path, so the experience on the CLI side is
identical. Both directories are transient: each new upload prunes its own
directory back to the newest few files.

### A terminal that isn't attached says so

A pane whose socket drops shows *Reconnecting…* over its last screen, and after
about 10 s *Can't reach the session — retrying* with **Retry**; typing or
pasting meanwhile shows *Reconnecting — that wasn't sent* (no "Pasted" toast,
no upload). A worker still waiting its turn shows *Waiting its turn* with
**Start now** (the server closes its socket with 4410) and attaches by itself
when its turn comes. An error that repeats (a shell that can't start, an
attach that keeps failing) is written once and stops after 5 tries with
**Retry**; the Shell tab has a loading cover like the Agent tab. With a pane's
history view open, `Esc` and `Ctrl+F` still belong to whatever dialog has
focus.

### Terminals repaint when the window comes back

A pane could go blank — white on the light theme, where the terminal
background *is* white — until the smallest scroll brought it back. The content
was never lost: a wheel tick makes tmux redraw, xterm rewrites its rows, and
that rewrite is what got the pane painted again. The terminals use xterm's DOM
renderer (no WebGL addon, so there is no GL context to lose); what went stale
was the painted surface after the window was minimized, covered, moved to
another display, or the GPU process restarted, on a pane with no new output.

Now every terminal on screen is repainted (a full `refresh`) when the
page regains focus or visibility, on `pageshow`, and on the desktop shell's
`mindflock:repaint` event (restore / show / move / display change / wake / GPU
restart — [development.md](development.md#known-issues)); a burst coalesces
into one pass on the next frame plus one ~300 ms later, and hidden terminals
are skipped. A pane also repaints when it adopts its terminal (a grid move, the
trip to the Overview and back) and on every refit, including a tab revealing the
terminal again. The rules live in `lib/wsTerm.ts` (`repaintTerm`,
`repaintShown`, `installRepaintTriggers`, installed in `main.tsx`); each grid
pane and each `useWsTerm` terminal registers itself with `trackRepaint`.

These window-trigger repaints redraw rows only: they never fit, so they never
send tmux a size. A real size change already reaches each pane's
ResizeObserver, and a repaint that re-fit made the Verify watcher (which sent
its size on every fit) yank the tmux window between its size and the Terminals view
pane's under `window-size latest` on every alt-tab: the agent re-rendered and
the pane jumped around its history. `useWsTerm` now sends a size only when it
changed on that connection, like the Terminals view panes (`repaintNoResize.test.ts`).

## Reports

One page for "how is it going" (`frontend/src/components/reports/`, the
main view `reports`, address `#reports/<tab>`; Work narrowed to a project is
`#reports/work/<project>`). One 1080 px column: the title, its lede, five
tabs with **Export** at their right (the open tab as CSV), then the tab.

| Tab | What it shows | Was |
|---|---|---|
| Projects | One row per project: checks on main, open PRs with failing checks, last merge, merged this week, sent back, median time to commit, Verify results, Couldn't do; and each project's merges by week. A row opens Work narrowed to it. Without GitHub the checks column says *Connect GitHub to see checks* | new |
| Work | The Workflow report, every card, with a project filter | the Workflow Optimizer dialog |
| Sent back | The Sent back card: this week's share, 8 weeks, the projects sent back most, your own words | the Workflow report's Sent back card |
| Usage | An account switch, that account's usage, the Usage Optimizer (score, tips, each provider's windows, uptime, time split, tokens), Usage history and what scheduled runs cost | the Usage Optimizer dialog, the Usage popover's history |
| Couldn't do | The counts by reason and the list, with Mark done and Try again… | the counts in Your list › Couldn't do (the list stays there too) |

Projects are counted across your linked computers
([web-api.md › Reports](web-api.md#reports)); the other tabs count this
computer. Charts are greys; amber and red only on a number that needs you or
failed.

Doors: **Reports** in the lower bar (after Terminals ▾, outside the loop's
arrows); the top box ("reports", "sent back", "usage", "how is acme-api
doing"); the Usage popover's **Am I using my plan well? ›**; the foot of Needs
you › Your answers (Reports › Sent back); and each project's **How it's
doing** card (`HowItsDoing`, four numbers and *Open in Reports ›*) for
Settings › Projects to show. The old **Workflow: Optimizer** and **Usage
Optimizer** commands (their sidebar bars and palette rows) open the Work and
Usage tabs; their *as a window* commands still open the old panes.

## Pop-out windows

Any session, and the Overview and Decisions views, can live in a window of its own,
so it can sit on another screen, the way a browser tab is dragged out of its
window.

- **Out:** drag a pane's header (or its rail row) and let go outside the
  MindFlock window. The session opens in a new window where you dropped it,
  at the pane's size (never smaller than 720×520). Or use **Open in new
  window** (Alt+O) in the session's ⋯ menu, its right-click menu, or the
  palette (Ctrl+K). A drop inside the window is the usual reorder, exactly
  as before.
- **The edge:** while a session or a view is being dragged and could go out,
  a **Drop to open … in a new window** strip shows down the window's right
  edge. A drop there opens the window at the drop point. It is the way out
  on a maximized window with no "outside" to reach, and on a desktop that
  does not report where a drag ended outside the window
  (`components/grid/TearOffEdge.tsx`, `grid/tearOff.ts` `useTearDrag`).
- **Views:** the Overview goes out by dragging the Overview button (sidebar or top
  bar) out of the window, the ⧉ button in the Overview's toolbar, or Alt+O while
  the Overview is showing. Decisions goes out by dragging the top bar's
  Decisions, its ⋯ **⧉ New window**, or Alt+O while it shows. Alt+O takes
  whatever is in front: Decisions or the Overview, else the focused
  session. While a view is out, the main window shows the Terminals view, and asking
  for that view (its button, Ctrl+Y, Alt+J, Alt+T, a notification) raises its
  window instead, on the same session or tab. Decisions in its window is the
  whole view (Needs you, Your list, Couldn't do, Left over, History; cards or
  list; its pop-out key is still `todo`); "open that session" there brings
  the session up in the main window.
- **In it:** a slim bar (the drag handle ⠿, the session's state dot and name
  or the view's name, **Back to main window**) over the session's whole pane
  (every tab, the terminals, the queue) or over the view. It follows the
  main window's theme live. Ctrl/Cmd+W in it means *back to main window*:
  it never closes or ends the session. Main-window keys (new session, rail
  cycling, view switches) do nothing there; the pane's own (Ctrl+K chords,
  find) work. A dialog the window does not have (Incoming work, New session,
  Settings, …) opens in the main window, which comes forward.
- **Back:** **Back to main window**, closing the window, Ctrl/Cmd+W, or
  dragging its ⠿ onto the main window (a session lands in the Terminals view where
  you drop it). A session returns to the very spot it left: that spot is
  kept in the saved layout while it is out, and its order and recent use
  are untouched. A view's Back shows the view in the main window again; just
  closing a view's window leaves the main window as it is.
- **What is out:** the top bar's **⧉ n** lists every session and view in a
  window of its own, each with **Show** (its window to the front) and
  **Back**, and **Bring all back** (`components/PoppedOutMenu.tsx`). A
  session's rail row also shows ⧉, and the Overview button shows ⧉ while the Overview
  is out.
- **While a session is out**, the main window treats it as on screen
  elsewhere: it takes no grid slot (another session can fill it), its rail
  row shows ⧉ ("In its own window — click to show it"), and selecting it
  (its row, the palette, a notification, keyboard rail cycling) brings its
  window to the front. An Overview card for it shows **In its own window — Show**
  instead of a second terminal. The session menu offers **Back to main
  window** and **Show its window**.
- **One window holds a session's terminal,** so tmux is never sized by two
  at once. A session in its own window is left out of the Terminals view and the Overview.
  The Overview in its own window shows a session the main grid has on screen as
  **On the main window — Show**; the main window tells the other windows
  what its grid holds over a `BroadcastChannel` (`lib/windowLink.ts`, the
  "held" message), and the Overview's window lets go of that terminal at once.
  The Overview's window releases a card's terminal a moment after the card closes
  (`lib/terminals.ts` `leaseTerms`).
- **The terminal keeps its place.** A session moving to its own window keeps
  its terminal attached in the main window for a few seconds (`HANDOFF_MS`,
  `handOffTerms`) while the new window's terminal attaches. That terminal's
  socket asks for its own size (`?rows=&cols=`, `core/terminal_ws.py`
  `initial_dims`), so the tmux client starts there instead of at 24×80. The
  session's window never drops to the engine's 80-column client, and the
  copy-mode place you scrolled to survives the move. The held terminal is off
  screen and never sends a size, so it does not fight the new window.
- **Renamed or closed:** a rename follows a session into its window. When the
  session is closed or deleted, its window says so and closes itself after a
  few seconds.
- **Notifications and toasts** come from the main window only; a pop-out
  raises none of its own. A pop-out never writes the main window's saved
  layout (`cs_gridrows`, `cs_mru`, `cs_order`, `mf_hidden`, …: one
  localStorage holds every window's copy). The Overview's window writes the Overview's
  own prefs (`mf_sky_*`, and the Overview's layout) and nothing else
  (`lib/popout.ts` `popoutMayWrite`).

**Desktop app.** The shell's main process owns the windows (`electron/main.js`,
`electron/popouts.js`; the page's `window.mfwin`, `frontend/src/lib/popout.ts`).
A view's window is keyed `\u0001view:sky` / `\u0001view:todo` where a session's
title would be, and loads `/?popview=<view>`. A shell from before view windows
has no `mfwin.views`; the page then offers views no window. Each pop-out is
frameless like the main window, with its own min/max/close. Pop-outs open
where they were at the next launch, unless you closed them yourself. Their
places, and the display each was on, are kept in `window-state.json` beside
the main window's. A saved place that is still on a connected display is
used as is. If the window's display is still connected but moved (the
displays were re-arranged, or the resolution changed), it is centred on that
display. If its display is gone, it is centred on the **primary** display.
When a display is unplugged while pop-outs are open, any window the OS left
off every remaining display moves onto the primary display
(`popouts.js` `restorePlacement`, `rescuePlacement`; main.js
`rescuePopouts` on `display-removed`). Closing the main window closes them
all and quits, as before.

**In a browser** a pop-out is a popup on the same page (`/?popout=<title>`,
`/?popview=<view>`) and the windows keep in touch over `BroadcastChannel`s.
A browser does not count the end of a drag as a click, so its popup blocker
may refuse the window: a toast then offers **Open in new window**, which it
lets through. A browser decides where a popup really opens and does not
remember it; the desktop app does. Pop-outs are off on a phone-width layout.

## Workflow stages and the guided next step

Each session shows a stage badge (sidebar + pane) computed from git, plus a
GitHub lookup (`gh` or a token) for the two PR stages:

```
Provisioning → Agent → Pre-commit → Committed → Pushed → PR open → Complete ✓
                          └─ Pre-commit ✗ (hooks blocked the commit)
```

The chip words are sentence case, like the state words they share the chip
with (*Working*, *Question*), and a verdict mark trails the word: *Pre-commit
✗*, and the checks chip's *Checks…* / *Checks ✗* / *Checks ✓* / *Checks
stale* (`lib/stage.ts`).

The pane shows a single **guided next-step button**:

| Stage | Button | What it does |
|---|---|---|
| agent | **Commit…** | Prompts for a message; runs `git commit` in the Terminal tab (pre-commit hooks visible; auto-fix retries up to 5×). Closing the dialog without committing (`Esc`, Cancel, a click outside) keeps what you wrote for that session; a failed commit is a card that stays, with **Edit message** to reopen Commit with your text |
| pre-commit ✗ | **Re-commit** | Restages the hook auto-fixes and retries with the same message |
| committed | **Push** | `git push --no-verify -u origin HEAD` (hooks already ran) — plain git over your own remote, SSH or HTTPS |
| pushed | **Open PR** | `gh pr create --base <base> --fill` when `gh` is authenticated; else the GitHub REST API with a token; else opens a prefilled compare URL in your browser |
| PR open | **Merge** | Confirms in the app (*Merge this PR?* — a bottom-right card, since the desktop app has no browser `confirm()`), then `gh pr merge --merge`; else the REST API with a token; else opens the PR page |
| merged | **View PR ↗** | Opens the PR page |

Stages are detected best-effort from git state, so a commit made in Cursor also
advances the badge within a few seconds. Everything up to and including
**pushed** is pure git and needs no GitHub credential at all; the `PR open` and
`merged` stages do (an authenticated `gh`, or a token from Incoming work → Pull requests
→ Advanced options), so with neither the chip parks on `pushed` while the buttons
keep working through the browser. While the agent is doing anything but sitting
idle, the chip shows the session's **state** instead (next section); the ship
stage shows beside an idle agent.

### The checks row

While a session has an open PR, its pane shows one more row under the head
(beside the verify row; `components/checks/PaneChecksStrip.tsx`): how CI
stands in one line — *2 checks failing: test, lint · 4 of 6 passed*, *1
check running*, *All 6 checks passed*, plus *· 2 review threads open* —
tinted red while something fails. Then, only when they apply:

| Button | What it does |
|---|---|
| **Fix checks** | Sends the agent the failed checks (the first 5) with the end of each GitHub Actions job's log, quoted as data, through its prompt queue: it arrives when the agent's turn ends. The accent button when fixing checks is the next step |
| **Resolve comments** | The same with the PR's unresolved review threads (file:line, link, each comment) |
| **Watch** / **Watching** | The PR watch: a one-line note to the agent between its turns when CI finishes, the PR conflicts with its base, merges, closes, or a reviewer approves or requests changes. Off by default; the agent can also arm it itself (MCP `watch_pr`) |
| **Checks** / **Hide** | Opens the rows: each check's mark, name, state, duration and ↗ link; a failed Actions job's row has **Log**, the end of its log (the last 100 lines, ending just after its last error) |

Any other next step for the branch rides on the row as a quiet label
(*Next: Update branch*, *Next: Merge*), with its reason in the tooltip; the
server computes it (`pr_checks.next_step`, [web-api.md](web-api.md#pr-checks-and-pr-watch)).
Without a GitHub token the line says so (*Checks: no GitHub token is set
up*). This is not a PR page: no diff, no review composer — ↗ goes to GitHub
for those.

### Detected ports on the row

A session whose processes listen on a TCP port (a dev server the agent
started) shows it on its rail row as a small green chip, `:5173`. Several
ports are **one** mark: the first port, joined to a `+8` for the rest, whose
menu lists every port with **Open** and **Copy address** (nine ports used to
draw nine chips and fill the row's line). Click a port to open it in a new tab
(`lib/sessionPorts.ts`, `sidebar/PortChips.tsx`): on the host name the page
was loaded from, so a server listening on every interface opens from the
phone too, except a port bound to 127.0.0.1 only, which opens on
`localhost` and its hover says it answers only on the computer running
MindFlock. Only the rows on screen are scanned (the UI names them to `POST
/api/session-ports/visible`); another computer's rows, MindFlock's own port
and a socket two sessions share never show one. Linux only: on macOS and
Windows there are no port chips. This is separate from the session's
assigned port block (`PORT`, the row menu's **Open preview**).

### One session state

Every surface that says how a session is doing reads **one** derived state
(`frontend/src/lib/sessionState.ts`, `deriveSessionState`): the rail row's dot
and its chip are painted from the same object, the bell's *Needs you*
list is exactly the states marked "in bell", the toasts and the tab badge use
the same word. Before this, the dot read the server's `status` (green for any
running session), the chip read the live activity and then the git stage, and
the bell and the toasts each had their own phrasing — so a crashed agent showed
a green dot beside an "offline" chip, and a usage limit that auto-resumes was
painted red.

| State | Tone | Who acts | In the bell | Label |
|---|---|---|---|---|
| Starting | grey, pulsing | nobody | no | **Starting** (provisioning, or the worktree setup running) |
| Working | green | the agent | no | **Working** |
| Needs you | gold | you | yes | the reason: **Question**, **Pre-commit failed**, **Checks failing**, **Setup failed** — on the rail the chip is a button to where you act: the bell at its row (Question), its **Terminal** tab (Pre-commit failed; Checks failing with no PR yet), a worktree-setup re-run (Setup failed), the PR (Checks failing) |
| Idle | neutral | nobody | no | **Awaiting task** — on a pushed branch or an open PR the ship-stage chip (`Pushed`, `PR open`) says that instead; a committed one keeps **Awaiting task**, *Committed* in its tooltip |
| Ready to check | neutral | nobody | no | **Ready to check** — finished, with an open check card (`ready_to_check`) |
| Idle, uncommitted | neutral | nobody | no — a fact, not a request | 20 min idle on uncommitted changes: the rail's chip reads **3 files uncommitted** (or **+120 −4 uncommitted** from a server that sends no file count), calm, and opens a small menu — **Commit…** (the Commit dialog) and **Carry on** (types *Carry on with your task — you stopped with uncommitted changes…* to the agent). The Overview's frame stays neutral and its bar carries a quiet note, *3 files uncommitted · idle 25m* · **Commit…** · **Carry on** ([below](#idle-on-uncommitted-changes)) |
| Writing… | gold tint | you | no — a reminder, not a request | **Writing…** — you typed into the agent's prompt box, did not send it, and left it alone for 5 s while you are in another session (the row's `draft`; Claude Code only — other agents never show it). The tooltip says *Unsent text in the prompt box*. The session you are in keeps its usual chip; sending or clearing the text brings it back at once. The phone says the same for every session but the one open there |
| Waits · account limit | blue | nobody | no | **Waits · account limit, resumes HH:MM** when the window is known |
| Offline | red | you | yes | **Agent closed** — the chip is a **↻ Restart** button |
| Verifying | violet, pulsing | the agent | no | **Verifying** — its own agent is checking its work; the tooltip says how far (*Checking its work: 3 of 5 steps done*) |
| Needs you (verify) | gold | you | yes | **Confirm verified** — the agent did its steps and a person's are left; the tooltip lists them. **Verify failed** / **Verify blocked** in red, the tooltip listing what failed or why. The chip opens the session's Agent tab, whose [verify row](#verify) has the buttons |
| Verified | green tint | nobody | no | **Verified** — for the ten minutes the server keeps a passed verify on the row |

Precedence: a missing folder (**Missing**) and a paused session (**Paused**)
first, then a provisioning one (**Starting**), then a sleeping one
(**Asleep**, grey: its agent was stopped on purpose to free memory, so its
`offline` reading is not Offline) — none waits on anyone; then a
failed setup (prompts are held whatever the agent is doing); then the live
activity (`clarify` → Question, then **Verifying** in place of `working` or
idle while a verify runs, `working`, `limit`, `offline`); then a verify that
waits on you or failed (ahead of a Question in the agent's reply — that reply
*is* the person's steps); then the git facts a resting agent leaves behind (a
blocked commit, failing checks); then **Writing…** (ahead of every calm idle
reading: a paused route, **Verified**, uncommitted changes); then **Verified**;
then idle. A row with no
`verify` (an older server) reads exactly as it did.

So an agent that is *working* on its failed pre-commit is **Working**, not in
the bell — the bell lists what waits on *you*.

**Background jobs.** Claude Code calls a session busy while any job the agent
backgrounded is still alive, even after its turn ended. The server classifies
those jobs (the row's `background` field, see
[providers.md](providers.md#background-jobs)), and the row shows a second chip
beside the state:

- **job waiting** / **N jobs waiting**: muted. The session reads **Awaiting task**,
  and the tooltip names the command and how long it has been quiet (or, when
  the job has come back from long quiets before, the server's reason: *quiet
  22m — it has resumed after 41m before*). The agent resumes when the job
  finishes.
- **waiting on job · 2h 10m of ~6h**: the same muted chip for a waiting job
  that has an expected duration and is inside it; the tooltip gives the ETA
  as a clock time (*done about 15:50*) and who set it.
- **job past ~6h**: muted with an amber dot — past its expected duration,
  not yet stuck. The tooltip says how long it has run, how long it has been
  quiet, and when it would be called stuck.
- **job stuck ✕** / **N jobs stuck ✕**: red, for a job quiet past its
  threshold (15 min, or twice its longest earlier quiet, or 1.5× its expected
  duration — whichever is longest) or provably unable to finish. The tooltip
  is the server's reason.

On this computer's rows the chip is a button that opens the job's menu (a
popover, like the row's ⋮): **Stop the job** (stuck only —
`POST /api/instances/{title}/background/{pid}/stop` on the *first* stuck
job, toasting *Stopped the stuck background job in <name>* or *Couldn't stop
the background job in <name> — <why>*); **Expected to take…** → 30 min / 1 h
/ 6 h / 24 h / **Custom…** (one inline field taking `6h`, `90m`, `1h30m`;
1 minute to 14 days), which calls
`POST /api/instances/{title}/jobs/{job_id}/expect {duration: seconds}`; and
**Clear expectation** (`DELETE …/expect`) once one is set. A job can also
get its expectation from the agent (the MCP tool) or from its command line
(`MINDFLOCK_EXPECT=6h python train.py`); the menu says who set it. On a
remote `device::title` row the chip is plain text, with no menu.

A job that is still running gets no chip, because the row already reads
**Working**. The state chip's tooltip — on the row and in the pane header —
names the job instead, with its progress when it has an expectation (*Turn
ended; a background job is still running (2h 10m of ~6h, done about 15:50):
…*). A pending row draws no job chip.

When a job first passes its expected duration, `session.job_past_expected`
toasts *Job on <name> is past its expected ~6h — still quiet* and adds a
bell row (*job is past its expected ~6h — still quiet*), once per job.

**Restart.** The Offline chip calls `POST /api/instances/{title}/revive`
([web-api.md](web-api.md)), the same lazy relaunch a terminal attach or a sent
prompt does: the conversation resumes after a crash, a clean quit starts
fresh, and an agent that died mid-turn is queued a *continue where you left
off*. A click toasts *Restarting <name>…* (*… — it will continue where it left
off…* when it was mid-turn, with the memory reason appended when memory is low;
or *Couldn't restart <name> — <why>*). Rows proxied from another computer are
read-only and offer no Restart.

**Held offline: Start.** A session whose agent died in a crash is **held
offline** (`held_offline` on its row — see
[session-engine.md](session-engine.md#held-offline-the-default-after-a-crash)):
nothing starts it by itself, so it uses no memory. Its chip reads
*Offline* (tooltip: `held_reason`; the word every Offline chip uses —
**Restart** is the button beside it, never part of the chip) and its pane shows a placeholder
instead of a terminal — *Offline since <held_reason>. It won't start by
itself, so it uses no memory.* — with a **Start** button; both call
`POST /api/instances/{title}/revive` (showing its `memory_warning` if any),
and the pane reconnects on success. The terminal socket closes with 4424
for a held session and is never retried on its own. A prompt sent to it is
queued (409 `held: true`), toasting *Queued — <name> is offline; press Start
to send it.* While at least one session is held, a calm, dismissible one-line
notice says *3 sessions crashed and are offline.* with **Restart all**.
notice — one compact row — says *3 offline after a crash* with **▶ Restart
all** (**▶ Restart** for one) and ×; the full sentence (*3 sessions stayed
offline after a crash, so they use no memory. Start the ones you need.*) is its
tooltip and accessible name, and low memory is a short *memory low* tag.

**One notices line.** The rail's notices (the wait line *Agent limit reached
— new agents wait*, the offline notice or strip, and the Customize tip) are
one line: alone, a notice is its own compact row; from two up they fold into
*▸ 2 notices · Agents wait to start · Agents offline*, a button that opens
their rows (`sidebar/RailNotices.tsx`). They stacked three blocks over the
sessions before (first-time judge, finding 7).

**Restart all.** From two Offline rows up, a strip above the list reads *N
agents offline · Restart all*: `POST /api/server/revive-all` with exactly
those titles — two at a time, waiting for memory between launches — and a toast
of what happened (*Restarted 4 agents — 2 told to continue where they left off;
1 held back: memory is low*). The toast counts only the rows the strip offered,
not the paused or already-running sessions the sweep also reports. The button
is disabled while the sweep runs, and the strip hides below two offline rows.

**Memory notice.** While `GET /api/system/memory` reads low or critical, a card
in the bottom-right corner gives the numbers (free memory, swap in use, the
share of the last minute spent stalled) and what MindFlock is holding back
(agent spawns, team-run lines, restarts). While it is up it also polls
`GET /api/system/slots` and, when heavy commands are using `mindflock slot`,
adds a line for them (*Heavy jobs: fix-auth running · 2 waiting for a slot*).
It also says the thing a person notices first: *Sessions may be slow to show
what you type and their new output until memory recovers*, and that putting
idle agents to sleep or closing sessions frees memory fastest (the wording
lives in `lib/memorySlow.ts`). **See what's using it** opens the sidebar's
Memory list (biggest sessions first; with that bar hidden, the same list opens
above the notice). From the notice the list rises from the button itself: its
foot on the button, its left edge at the button's, at most 60% of the window
high and scrolling past that. **Move to <computer>…** names a computer with
room. A computer that refused or failed a move ("mac-mini's MindFlock cannot
receive files yet") is left out of the notice and the list's Move buttons
until it changes: its MindFlock's version is another, or it went away and
came back. The next computer with room is offered instead, or none.
**Hide** lasts until the level worsens or clears and returns.

**A slow server is not a lost one.** Under memory pressure the server itself
can stall for seconds to minutes (every process waits on the disk), long
enough for the connection-lost card to appear. While the last memory reading
was low or critical, the card says so instead of *may have stopped*: its
header reads *MindFlock is slow to respond: memory is low* (or *critically
low*) and its text says the server usually catches up on its own and what
frees memory. WSL's own diagnoses (WSL down, not installed, starting) and an
HTTP error keep their wording, and after 5 minutes without an answer the card
goes back to the plain *isn't answering* text: the OOM killer can take the
server too.

**After the computer was off, sessions are asleep; after a crash, offline
until you start them.** By default a session whose agent went down with the
computer (no exit marker or a hang-up, and memory read fine until the end)
comes back **Asleep** — *Asleep since 08:59 — the computer was turned off or
restarted* — and wakes, resuming its conversation, when you open it or send it
something; nothing else starts it, and it rings no bell. One that was cut off
mid-task is asked to continue where it left off when it wakes. A session whose
agent crashed — the OOM killer, a crash, or a machine that went down with
memory in distress — is held offline (above), so a crash can't refill the
memory that just ran out; one notification says how many (*N sessions stayed
offline after the restart — press Start on the ones you need.*). Opening a
grid of sleepers wakes them one at a time as memory allows: a pane whose turn
has not come says **Waits · memory** with **Start anyway**. Settings →
General → **Restart agents when MindFlock starts again**
(`general.revive_on_start`, **off by default**)
opts in to the old behaviour: once the server has booted (past its 30 s quiet
window) it relaunches in the background every session whose agent was running
when it went down — two at a time, oldest first, through the same path as
Restart. Paused, provisioning, peer-shared, workspace-missing and
usage-limited sessions are left alone, and so are sleeping ones (below).
`POST /api/server/revive-all` runs it on demand. The same switch brings back
an agent the system killed for memory, once memory recovers (at most 3 times
an hour per session — see
[session-engine.md](session-engine.md#when-the-oom-killer-fires-anyway-agents-go-first-and-come-back)):
while it waits its Offline chip says so in its hint and stays out of the bell,
and no Offline toast or push fires; given up on, the hint says why and the row
is back in the bell.

**Sleeping.** An agent whose turn has ended and that has sat idle, unwatched,
with nothing queued or waiting for it for `general.sleep_idle_minutes` (45 by
default; 5 while memory is low) is put to sleep: its CLI and MCP servers stop,
giving back the ~0.8 GB an open window holds, and the session, worktree and
conversation stay (see [session-engine.md](session-engine.md#sleeping-agents)).
The row reads **Asleep**: a muted dot and a quiet chip whose **Wake** action
appears on hover (`POST /api/instances/{title}/wake`; it toasts *Waking
<name>…*). Its tooltip says since when, why (idle, or memory was low) and
roughly how much memory it gave back. A sleeping row is not Offline: it is
never counted by *N agents offline · Restart all*, never in the bell, and its
sleep pops no "offline" toast or push. Opening the session (its terminal
attaches) wakes it, back in the same conversation; so does sending it anything
— the send box, the prompt queue, Send now, another agent's message. A prompt
sent to a sleeper goes to the front of its queue and is typed once the CLI has
drawn its prompt (the response carries `woke: true`). Rows from another computer
show Sleeping without the Wake action (they are read-only here; opening one
wakes it on its own computer). The phone page shows the same word with a
**Wake** action in the session's sheet.

**Tones are tokens.** The six roles live once in `styles/tokens.css`
(`--tone-muted`, `-working`, `-attention`, `-neutral`, `-waiting`, `-broken`,
each with an `-ink` for text over it), as aliases onto the 1.0 colours:
working is `--text`, attention `--attn`, broken `--danger`, and muted,
neutral and waiting all `--muted`. The dot and the chips name a tone, never a
colour. The activity is detected from
the CLI's own hooks where available, with CPU/pane-hash fallback (see
[providers.md](providers.md)), and debounced across two polls (events push
instantly).

**Shapes and control sizes are tokens too.** Corner radii come from six
(`--radius-sm` 4px for chips and small icon buttons, `--radius` 6px for
buttons, fields and menus, `--radius-md` 8px for cards and popovers,
`--radius-lg` 12px for dialogs, panels and the Overview's frames, `--radius-xl`
16px for sheets, `--radius-pill`; a circle stays 50%), and a button comes in
four sizes, each a padding with a height: `--ctl-pad-xs` / `--ctl-h-xs` (20px,
an inline chip or a row's quiet action), `-sm` (24px, the default compact
button), plain `--ctl-pad` / `--ctl-h` (28px, a dialog's buttons) and `-lg`
(32px, a primary call to action). The height is the contract: the padding sits
just under it and `min-height` sets it, and buttons share one line height
(1.2, set in `styles/base.css`), so an 11px and a 14px label come out the same
height on every OS. `mobile.css` copies the scale by value.
`__tests__/designScale.test.ts` keeps literal radii out of the stylesheets.

A push whose checks have not passed for this commit stops with a bottom-right
card — *Checks haven't passed for this commit* — and a **Push anyway** button,
and **Delete** on a session whose folder is gone asks the same way. These used
to be browser `confirm()`s, which the desktop app does not implement, so the
buttons did nothing there.

### Honest end states

Two idle readings no longer say plain *Idle*, because "done" would overclaim:

| State | Glyph | Tone | Means |
|---|---|---|---|
| **Stopped by you** | ■ (square dot) | neutral | You pressed Esc / Ctrl+C in its terminal while it worked, and the turn ended within 30 s. Not an error, not done. |
| **Can't confirm it finished** | ◌ (dashed ring) | muted | It worked and now reads idle, but not from the CLI's own turn-end report (`end_unconfirmed: "no_report"`), or the session couldn't be read and the reading is carried over (`"probe"`). |

The shape leads the chip's words in the rail and the Terminals view header
(`chipState` in `lib/stage.ts`) and the rail dot takes the same shape, so it
reads without colour. Neither is in the bell (bell rules unchanged); a
question, failed pre-commit or failing checks still outrank both. The fields
come from the instance row (`stopped_by_you`, `end_unconfirmed`); an older
server sends neither and the row reads *Idle* as before.

### The pane header

Left to right: the ⠿ grip, the session's name, the tabs, then the buttons,
then **▶ Resume** (only on a paused session) and **⋯**, always the last thing
in the row. Which tabs and buttons show, and in what order, is yours to
choose in [Customize → Pane header](#customize) (`lib/paneHeader.ts`). Out of
the box: **Agent · Terminal · Diff**, plus **Queue** and **Route** only while
that session has something in them (prompts queued, a route armed) or you
have that tab open; otherwise they wait in ⋯ (*Queue prompt…*, *Add a
stop…*). **Map** is not in the default any more: it
[shows up by itself](#when-the-map-shows-up-by-itself) when a situation calls
for it, and ⋯ → *Map* opens it any time. A customized header draws
exactly your choice. Every tab is drawn as its icon, at every width, with its
name on hover; the open tab adds its word beside the icon while the header
has room, and a header too narrow for that word drops it too (measured, never
cut mid-word). Then **Copy all** (copy entire history), and the
session's **memory** number once the server sends one (see *The memory
number* below). Switched
off until you want them: the guided
**Commit…** / next-step button, **History**, the cost chip (a button: `Tab`
reaches it, `Enter` opens the breakdown, `Esc` closes it and returns focus,
without leaving select mode), the diff stats and
**−** (hide), and **Map** (it joined the default in 0.10 and left it on
2026-12-15 — the owner liked it but never used it; a saved header that lists it
keeps it). Agent can't be switched off. The header has no Pause button:
pausing is *Pause session* in the ⋯ menus and the palette, `mindflock pause` or
`POST …/pause` (see *Pause keeps your work* under
[Session row actions](#session-row-actions-the-rows--or-a-right-click)).
In a narrow header (under 400px: three across at 1280) the controls give way
before the name: the ⠿ grip goes (the whole header drags), the Map tab's
changed-file count goes (its tooltip still says it) and Copy all goes (it is
in the ⋯ too), so the name keeps room for about a dozen characters; the full
name is on hover. A route's strip under the header keeps its ⋯ in the
top-right corner when its buttons wrap.
**The tile's ⋯** (`lib/paneHeader.ts` `tileMenuEntries`, with the rows only a
tile has in `components/grid/TileMenuExtras.tsx`) holds every 0.24 session
action, the rare ones one level down: Rename… · Open in its own window ·
**Route ▸** · **Git ▸** (Commit… · Push · Open pull request… · Merge · **Run
the check** · **Have an agent review the PR** · …) · **Verify ▸** (Verify, or
Verify again once it has run, or Stop verifying while its agent works the
steps · Verify steps… with the verdict · Open the agent verifying when another
session does the checking) · **Bring work home…** (a peer's shared folder
only) · History · Copy history · Cost · Memory · **Account ▸** (and, on a
session that runs on a key, its **Model** rows) · **Move to ▸** (your
computers · A folder… · **Another project…**) · **Keep open** (a worker that
closes by itself) · **Add to Favorites** (✓ *In Favorites* once it is one) ·
Hide · Reset · **Workers ▸** or *Team · 3 workers ▸* (… · **Start a worker
from here…**: a session forked from this one, in its project, on a branch
from its work, running its agent) · **Project setup ▸** (Setup log · Run the
setup again) · **More ▸** (everything else: Open on the canvas, Duplicate,
Open in your editor, Move out of its group…) · **Close session…**.

On a session someone else is on, the head shows **Watching ▾ · Take
control** (or **Driving ▾** while you hold the keyboard): Take control is one
click; the chip's menu also lets go, follows a guest who is on the session,
and opens the chat. **Your last prompt** stays pinned above the terminal,
one line, its ❯ showing the whole prompt (scrolled back, it follows the
prompt of the part you are reading); Customize › Tile head › Lines switches
it off. The bottom bar's branch item says **· 3 behind** when origin has
commits the session lacks, and its menu adds **Sync** (rebase on origin,
then push; never a force-push) and, at the PR, **Fix checks**, **Resolve
comments** and **Watch the PR**.

Under the header, the **status line** (28 px, `components/grid/PaneStatus.tsx`,
words from `lib/tileState.ts`) says what is happening in one plain sentence,
after the state icon: *Wants to run: uv add redis*, *Paused before Push, as you
asked*, *Failed: npm test, 2 of 43 tests*, *Waits for Personal to reset at
3:40 pm*, *Done. Your turn*. The icon carries the only colour (its word,
*Working*, *Asks you*, *Agent closed*…, is its tooltip); the line is never
tinted and never says how long. While the agent works the sentence is the
session's **purpose** (`purpose` on `/api/instances`), else its task headline,
its newest prompt, or the task it was created with (`Instance.Task`); what
MindFlock itself is doing to it (*Pushing…*, *Waits for your approval to run
its project's setup commands*) takes the line while it lasts; right after you send it
something it says *You sent: …* until the agent replies. Idle with other
sessions' messages held behind words you left in its box, it says *Idle. 2
messages wait until you send what you typed* (the row's `queue.mail_held`;
they go in once the words are sent or cleared). Its two slots: the
compact decision card takes the sentence's place while the session needs you,
and the route strip folds into the line's right end (or sits under the card).
A tile alone on screen shows the full route line under it. The tile's frame
is a hairline; the focused tile's is the accent, and nothing else colours it.
An asleep tile shows *Asleep · Wakes on your next message* in place of its
terminal (and opens no terminal, which would wake it), with the box that takes
that message (*Type a message: it wakes and reads it*; Enter sends through
`POST /send`, which wakes the agent and queues the words, Shift+Enter is a new
line; what is typed and not sent is kept while the page is open, over a tile
drawn anew) and **Wake it now**. Either way the keyboard goes to the agent's
terminal once it is back, unless you went to another tile or a field in the
meantime (`lib/wakeFocus`); until then it rests on the tile's body, never on its
**Hide** button. A moving one shows
*Moving…*. While the server restarts, the tiles stay where they are, each
saying *Reconnecting…*: *Restoring sessions…* is only for the page's first
load, before it has any sessions. The old grey **Task:** bar is gone
— a pinned prompt row now shows only while you are scrolled back through the
terminal's history.

**Needs you, at a glance.** A tile whose session is stopped on you — a
question, a permission, your step on a route, a pause — has an amber
second line and border and a round **!** after its name, the same on every
such tile. A halted route or an Offline session is red instead (border and
second line; a halted route's strip is red too); Offline does not need you,
so it has no **!**; its pane offers **▶ Restart** (the shared action word,
`ACTION_WORDS.restart`). The route strip under the header wraps rather than
ending in "…", and a step's checklist boxes and its **Done** button stay
legible before every box is ticked (Done is outlined until then, not greyed
out). Session terminals have no tmux status line: MindFlock turns it off for
the sessions it starts (`set-option -t <session> status off`, never `-g`, so
your own tmux keeps its bar).

The sidebar row's
muted sub-line names the same task, condensed to a short verb phrase — the
**task headline** (`task_headline` on `/api/instances`): "ok so can you please
fix the bug where the pin bar draws below the terminal" reads **Fix pin bar
drawing below terminal**, "why is the server using so much memory" reads
**Investigate server memory use**. It is made by fixed rules, not a model;
when no rule reads the prompt cleanly the line shows your own words instead —
its first sentence, cleaned and cut to 8 words with "…". A reply that carries
no task ("continue", "yes", "commit and push", the revive prompt, a status
ping) leaves the previous headline in place. Claude Code's context-compaction
hand-off ("This session is being continued from a previous conversation…") is
read through: the headline comes from the request its summary records (the
user's quoted words, latest first), and still never replaces a remembered one.
Hover the line for the prompt
that headline came from, as typed.

- **⋯ is the session's one menu, and nothing switched off is lost** — the
  same model as the sidebar row's ⋮ (see
  [Session row actions](#session-row-actions-the-rows--or-a-right-click)),
  less the tabs this header already shows. Whatever the header leaves out is
  in it: a hidden tab under **More** (Terminal, Diff, Code map; Team run for a lead),
  **Browse history** and **Copy entire history** under **More**, the hidden
  next step first under **Ship** (*Commit…*, *Push*, *Open PR*, *Re-commit*… —
  once, if Ship already lists it), **Fast-track…** and **Hide window** always.
  Read-outs the header leaves out head the popover as labelled rows
  (`lib/paneMenuReadout.ts`): **Cost** *~$0.42 · Claude*, **Context** *79k of
  200k (40%)*, **Changes** *+19 −4 in 2 files*, **Memory** *812 MB*, each
  with its long form as a tooltip. They were one monospace line
  (*Claude · ~$0 · 0/200k +4 −0 · 2 files*) until the workspace sweep; in a
  simulated preference test the labelled rows won 20–0. It opens over
  the whole window — a 2×2 grid's lower pane used to paint over its lower
  half.
- **The memory number** (*812 MB*, *1.4 GB*) is what the session's whole
  process tree holds — the agent CLI, its MCP servers and whatever it runs
  (tests, dev servers) — as proportional (PSS) memory, sampled every ~15 s
  (`memory` on `/api/instances`; `lib/sessionMemory.ts`). It sits beside the
  diff stats and looks like them; no reading (an older server, not sampled
  yet, not running) shows nothing. Hover for the split: *Memory: 1.4 GB (peak
  2.1 GB) — agent 520 MB · MCP servers 410 MB · other 480 MB (tests, servers…)
  · 23 processes*. It is neutral unless it matters: **amber** at ≥ 10% of the
  machine's RAM or ≥ 2 GB, **red** at ≥ 20% or ≥ 4 GB — and red too, while
  the machine's memory reads low or critical (`/api/system/memory`), for the
  three biggest sessions holding ≥ 512 MB: the ones to close first. It
  outlasts the diff stats in a narrow header (down to 560px — a 2×2 grid's
  heads keep it), and an amber or red one stays in any header. A
  peer's or another computer's session is weighed by the 2 GB / 4 GB floors
  alone. On by default; switch it off in Customize → Pane header, and it
  heads ⋯ instead, like the diff stats.
- **The Map tab's badge** is the rail row's zone chip when it needs you —
  **⛔n** red-zone files changed, **⛔** a block you haven't seen, **!** the
  guard off — else a quiet count of changed files (`mapTabBadge`,
  `lib/mapEntry.ts`); its screen-reader name says which.
- **Every Open map lands on the spot.** The push / PR / merge refusal card,
  the commit warning, a red-zone toast, the rail's zone chip, a Team run worker's
  **Map** and a Diff file's **Map** all go through `openMap` (state/store):
  a breach opens the Map's Breaches on the first breached file, a block
  outside an *only here* zone opens Scope on that file, a worker's Map opens
  its changed files. A toast for one file blocked outside an *only here*
  zone has **Allow <file>** right on it (then *Allowed …*); the rest of the
  toast opens the Map. The tabs are a `tablist` (←/→ move between them).
- **What a session can't have never shows**, whatever the setting: Terminal
  for a peer-shared folder (its shell would run outside the sandbox), Diff
  and Map outside a git repository, and the **Team run** tab on any session
  that doesn't lead a team run. **A hidden tab you are on still shows** while you are on it
  (opened from ⋯, a shortcut, the commit dialog switching to the shell), so
  the active tab always has its place.
- **Copy the whole history.** **Copy all** (always its clipboard icon, never
  the words) copies the open terminal tab's entire scrollback (Agent or Terminal) — the same text as
  the History view's **Copy all**, through the same loader
  (`lib/paneHistory.ts`) — and says *Copied full agent history (N chars)*,
  *No history to copy* or *Copy failed*. On Diff, Map, Queue and Team run it is
  greyed (not hidden, so the controls don't shift as you change tabs).
- **Copy a quote.** In a Claude Code agent pane, the bar in front of a
  blockquote's rows (`▎`) is a link (pointer, tooltip): a click copies the
  whole quote as plain paragraphs — bars dropped, Claude Code's wraps rejoined
  (`lib/quoteBlock.ts` over `lib/claudeCopy.ts`) — and says *Copied quote*.
  Only the screen is read (the wheel scrolls tmux, so xterm's own scrollback
  is stale repaints); a quote running off the screen's edge is taken whole
  from the session's transcript (`/history?pane=agent`), else the part on
  screen is copied and the toast says *Copied the part of the quote on
  screen*. A drag-copy over a quote is cleaned the same way.
- **Calm header.** In the [calm first hour](#layout) an *untouched* header
  also leaves **Queue**, **Map** and ⏩ to **⋯** (Queue prompt…, Code map and
  Fast-track… are in it always) — a newcomer's header is name · Agent ·
  Terminal · Diff · Copy all. A tab you are on, a Queue with something in it,
  a Map with something to show (a changed file, or any zone state) and a
  fast-track someone set stay in the row. Once you change anything in Customize → Pane
  header, calm leaves the header alone: what you switched on is what you
  see. A pane's width no longer folds anything — words turn to icons
  instead (below).
- **Commit…** shows only once there is something to commit (uncommitted
  files, untracked included); until then the header has no lead button and
  the state chip says what the agent is doing. On hover: *Commit this
  session's changes — you check the message first. Next: Push, then Open PR.*
- **⋯ → Verify** (Ship, just before **Behaviors…**; also on the row's ⋮ menu)
  has the session's own agent check its work — see [Verify](#verify). It is
  offered while no verify is running or waiting on you (**Verify again**
  after one finished). **Behaviors…** opens the branch's behaviors in the Overview. In the pane's ⋯ the checklist's verdict rides under
  **Open PR** / **Merge PR** (*Checklist ✗ Failed*), and on a failed checklist
  they ask first: *Checklist failed — open the PR anyway?* with **Show the
  checklist** and **Open PR anyway** (`withVerifyVerdict`, lib/stage.ts). When a checklist
  exists, its verdict chip (*✓ Verified*, *✗ Failed*, *3/5 checked*) sits beside
  the PR chip and opens it in one click.
- **⋯ → Git ▸ Have an agent review the PR** (on the row's ⋯ in Ship,
  right after **Verify**) runs your team's saved PR review route on the session's PR — see
  [Run PR review](#run-pr-review). Offered when the session has a PR and isn't
  paused, even while its agent is working.
- **An agent that isn't installed, or isn't signed in.** When the session's
  agent CLI is missing on this computer (`/api/setup`'s `logins`), a line over
  the terminal says so with **Install <agent>…** (the Setup checklist for the
  default agent; Settings → Agents on that agent's card for any other, since
  Setup only checks the default), and the
  rail row reads *Failed: claude isn't installed* with an **Install** chip —
  never Idle or Offline/Restart. Once it is installed, the row's usual Restart
  takes over. When the CLI is installed but its login probe found nothing
  (`logged_in: false`; "can't tell" never counts, nor a session on an account
  profile of its own), the row reads *Not signed in* with a **Sign in** chip
  instead of Idle or Question, and the pane says what its terminal is showing
  (*Claude Code isn't signed in yet. Answer its questions in the terminal
  below — a text style, then how to log in — and open the link it shows.*);
  the chip focuses that session. An agent that quit at launch instead gets
  **Sign in…** (the sign-in window), then MindFlock restarts it. Both clear by
  themselves once the login lands (the pane re-reads `/api/setup` every 8 s).
  The pieces live in `components/setup/AgentBlocked.tsx`
  (`agentBlocked` in `lib/sessionState.ts`).

- **One name.** The pane is titled with exactly what its rail row shows — the
  rename if there is one, else the `(tix) feature/slug` label — and the same
  name heads its palette **Focus:** row. The raw title and branch stay in the
  tooltip.
- **Quiet until it is your move.** The next-step button is outlined, not
  filled, while the agent is working, asking a question or at its usage limit,
  and while it offers **Commit…** with nothing uncommitted. It turns accent
  once the agent is idle with changes to commit.
- **⏩ says what it is while Off.** Off, the button reads **⏩ Goes as far
  as…** while the header has room and just the glyph once it is short of it
  (its screen-reader name is *Goes as far as: Agent only*); once a target is
  set it names it (*⏩ Push*). In the usability lab's first-click test
  (simulated personas, 2026-12-14) 3 of 20 found the bare glyph when asked to
  make a session commit and push by itself (14 went to Settings); 19 of 20
  found it with the words.
- **− hides, ✕ closes.** The session pane's last button is **−** (*Hide window —
  the session keeps running*); ✕ is kept for closing a session (the rail row's
  ✕) and closing a non-session window.
- **Words while they fit, icons once they don't — in four steps.** Roomiest
  first: **every word** (`.head-words`: *Agent · Terminal · Diff · Map ·
  Route*, ⏩ Off as *⏩ Goes as far as…*, **Workers** and the memory number);
  then **Workers and the memory number give way** (`.head-lean`: the raven
  alone, the number gone unless it is warning-coloured — every tab still
  named, ⏩ still in words); then **the tab you are on and Diff named**, the
  others icons, **⏩ as its glyph** (`.head-tight`); then **icons only**
  (`.head-icons`). In the first-click test non-programmers found Diff 6/9
  with only the active tab named and 9/9 with every tab named (2/9 in a
  3×3 tile of icons, 9/9 in a 3×3 at `.head-tight` with Diff named — 20/20
  overall).
  3×3 tile of icons). The header measures
  itself (`headNeed` in `grid/Pane.tsx`: every item at its drawn width, the
  name at a reserved 110px — or its own width when shorter — plus gaps and
  padding) before paint, on every resize (a ResizeObserver) and whenever what
  it holds changes, and steps down one step per overflow (`fitStep` in
  `lib/paneHeader.ts`, one `fitDecision` per step). At the last step the tabs become icons — a
  sparkle, `>_`, `±`, a folded map, a list, two bubbles — and **History**
  its glyph (**Copy all** is a glyph at every width), each with a tooltip naming it and its word kept
  for screen readers, the active tab still filled; ▶ Resume becomes ▶. The
  words come back only once there is room for them **plus 24px**
  (`fitDecision`'s hysteresis, at each step), so a header at the edge never
  flickers. A 3×3 at 1440px draws `.head-tight` (the tab you're on and
  **Diff** named, ⏩ a glyph); a tile alone across the screen, or two across
  at 1920px, gets every word. The Diff tab's own toolbar (↻, Collapse all,
  Notes, All changes / Uncommitted, Split / Unified) wraps onto a second
  line in a narrow tile instead of running off its edge. With
  the default set, two panes side by side at 1440px keep their words (heads
  ~573px; the switch is at ~466px, back at ~490px); a 2×2 at 1044×904 (heads
  ~375px) draws icons, and the same 2×2 with the sidebar hidden (heads
  ~505px) keeps words. Each pane decides for itself, so a pane with a long
  name or a Queue badge can be in icons beside one in words. The container
  queries still trim the rest: below 1000px the cost chip drops its provider
  and context parts (the cost stays); below 700px the diff-stat line goes
  (the memory number stays down to 560px, an amber or red one always);
  below 640px and 440px the gaps and pads tighten; below 300px an Off ⏩
  leaves (Fast-track… is in ⋯). A squeezed name gives way in its middle first, then — only past
  its tail — with an ellipsis at the end, never sliced mid-letter; a
  `(tix)` tag stays on the name's line.
- **The live step doesn't repeat the target.** While fast-track is working,
  the step chip shows the run's own note (what it is doing or waiting on) and
  the target stays on ⏩ beside it; a halted run shows ✗ on ⏩ with the reason
  in its tooltip.

**Ctrl+C on a running hook gives the button back.** The commit chain holds a lock
file while the hooks run, which is what keeps the pill on `pre-commit`; the whole
chain runs in a subshell trapping `INT`/`HUP`/`TERM`, so cancelling it drops that
lock and the pill is back to `commit` within one poll. Cancelling used to leave
the lock behind — an interactive shell abandons the rest of a `;` list, so the
chain's own cleanup never ran — and the window looked wedged for most of a minute
while the **stale-lock self-heal** (a liveness grace plus a persistence debounce)
noticed. That self-heal stays, as the net for what a trap cannot catch: a
`SIGKILL`, or the pane being killed out from under the hooks.

**↺ — back to idle, when the cycle is finished and you are not.** The stage is
re-derived from git on every pass and self-heals, so "let me keep working" needs
no help while the tree is dirty: the instant it is, the stage is `agent` again.
The gap is the **clean-tree** window — `committed`, `pushed`, `pr` — where the
branch is finished as far as git can tell and the header therefore insists on
Push / Open PR / Merge. Someone who just opened a PR and wants to carry on writing
code on that same branch has no control on the session that isn't about advancing a
cycle they consider done. ↺, beside the guided button, says so.

It is a **one-shot action, not a toggle** (nor a setting like ⏩ next to it): "back to idle" is
something you do to a session, not a mode the session is in, and a control lingering
in an ON state would assert otherwise. It appears only where the ladder has
somewhere to be put back *from* (a clean branch at `committed` / `pushed` / `pr`,
not one already pinned), and its tooltip names the ask it is silencing — *"the
header just stops asking you to open a PR so you can keep working here"*.

**Nothing git-facing happens.** No reset, no revert, no PR close: the commits stay
committed and an open PR stays open. The pin (`backend/web/core/stage_reset.py`,
`POST /api/instances/{title}/reset-stage`, surfaced as `stage_reset` on the row)
is a display note that only the guided ladder honours — chip, primary button, live
step. It deliberately does **not** touch the published `stage`, so Fast-track
driver, the verification-check kicker and every `*_changed` event keep reading the
same git-derived truth they always did; a display pin that lied to Fast-track
could make an armed chain try to commit a clean tree.

**It releases itself against the worktree, never against the stage label.** The
pin records the HEAD sha it was set on and dies the moment the tree goes dirty
(new work exists, so reality already agrees) or HEAD moves (a new commit landed,
and its ladder is a real one to climb). Keying release off the label instead cannot
work: filing a PR moves the stage `pushed → pr` a beat after the pin is set, which
would release it immediately. The server is the authority — it has to be, so the
pin survives a reload and so the sidebar, the pane header and `/m` cannot
disagree — though only about a pin that already exists: `/m` reads `stage_reset`
and puts its ladder back to **Commit**, but carries no ↺ of its own and no echo,
so a pin is always *set* from the desktop UI. There the browser keeps a
20-second optimistic echo so the press feels immediate, and that echo expires on
its own, degrading a lost request to "the button did nothing" rather than to a
pin no server agrees with.

The pin lives in **server process memory** and is deliberately not persisted: it
is a statement about this moment on this branch and costs one click to re-make,
so losing pins to a restart is a shrug, while carrying a stale one across one —
onto a worktree that may have moved well past the recorded sha — is worse. It is
also pruned the moment its session stops existing, because titles are reused
after a delete and a namesake session sitting on the same sha would otherwise
inherit someone else's pin.

Two leftovers from the finished cycle go down with it, because a "back to idle"
that leaves the last run's badges up is not back to idle: a **halted** fast-track
record (a live one is left strictly alone — stopping someone's running chain is
not what this button says it does) and a **stale** verification result, whose sha
is not HEAD (a current failure is never touched; the push gate reads it). The
toast names them — *"Back to idle — also cleared fast-track + checks"*. A
successful **Open PR** in this UI runs the same reset quietly, so the button
reads **Commit…** again and the commit → push → PR loop can repeat in the same
session. That follow-up is the browser's (`submitMakePr` in
`frontend/src/lib/sessionActions.ts` POSTs the same route), **not** the
`/make-pr` route's, so a PR opened from `/m` or by Fast-track at `pr` depth
leaves the ladder still asking for **Merge** until someone presses ↺.

## Run PR review

Runs the team's saved PR review route — e.g. CodeRabbit plus an agent review
against the team's `CLAUDE.md` rules — on an **open PR**, whether or not the
session's agent is still there (`lib/prReview.ts` → `POST /api/pr-review`).
Three places ask for it:

- **A session's ⋯ / ⋮ menu** (`components/sidebar/prReviewMenu.ts`, wrapped
  into both menus beside Verify): shown when the row has a `pr_url`, isn't
  paused, and is a session of this computer's. It sends `{"session": <title>}`.
- **Incoming work → GitHub PRs**: every open PR row has **Run PR review** in its action
  column (`components/intake/PrReviewAction.tsx`), sending `{"pr_url": <link>}`;
  the server finds the PR's session or opens one for its branch.
- The route itself is chosen in **Settings → Projects & git → PR review route**
  (`flights.pr_review_plan`, a saved route's id; the picker lists the Overview's
  saved routes from `GET /api/flights/plans`). None = the action answers 400.

What it says, from the answer's `mode`:

| mode | toast |
|---|---|
| `started` (no route yet) | *PR review started on X* |
| `inserted` (already on a route) | *Review steps added to X's route after &lt;current stop&gt;* — the stop just before the first review stop on that route, else *the current stop* |
| `created` (only a PR link) | *Opened X for the PR and started its review* |

Then the session comes forward on its **Agent tab** (Incoming work closes first).
Failures open an error card in plain words: a **400** says *Choose a review
route in Settings → Projects & git → PR review route* with a **Choose a route**
button; a **409** says the session is paused or held; the action's own **404**
says what it couldn't find. An **older server** has no such route at all
(FastAPI's bare `{"detail": "Not Found"}`): the card says to update, and the
menu item and the Incoming work button stay hidden for the rest of the page's life.

## Session row actions (the row's ⋮ or a right-click)

A session has **one menu**, opened from its sidebar row or the pane header's
**⋯** — one model (`lib/sessionMenu.ts`) drawn by one component
(`sidebar/SessionMenu.tsx`). On the row:

- **⋮** at the row's top-right, on the name's line, beside the **✕** — where
  every list puts a row's actions. Where a pointer can hover they are drawn on
  hover, on keyboard focus anywhere in the row, on the selected row and while
  the menu is open. Their room at the right end of the name's line is kept
  **always**, drawn or not, at every rail width (46 px; 84 px for a row whose
  folder is gone, whose **Delete** word sits there), so a hovered row never
  moves, grows or cuts a word. What sat in that room — the run time and the
  route dots — steps aside **whole** while they show (hidden, still holding
  its place), and is back when the pointer leaves. They are 18 px high, the
  name line's own height, so they never reach the line under it (until
  2026-12-29 they were drawn over its right end and covered the time, the
  **Restart**/**Wake** words or *now*). The name's line never wraps: a lead's
  worker counter (**workers 3 ⌄**) and its workers' state chips stay on it
  (until 2026-12-29 a long name pushed the counter onto a line of its own at
  the far left, over the line joining the lead to its workers, and the row
  grew to three lines); on a narrow rail the chips show as many as fit, the
  name shortens with "…", and the full set is in the hover card. A waiting
  row's **Stop waiting**/**Start now** are always drawn (on a narrow rail the
  first only; both are in the menu). They sit inside the row's right padding,
  and nothing on the row can make it wider than the list. Two targets with a
  2 px gap. On a touch screen (no hover) the selected row shows them, and every
  row's long press (or right-click) opens the same menu. Pending
  (force-started) rows have no menu. `tests/e2e/railrows` measures every piece
  of every row at rest and hovered (220/260/340 px, both densities, both
  themes, 125 % scale, a folded lead, a picked row, a focused row) and fails
  on any overlap, any piece outside its row, any move or height change.
- **Right-click** anywhere on the row opens the same menu at the pointer — except
  in the inline rename box and on links, which keep the browser's own menu.
- **Shift+F10** or the **Menu** key, with focus on anything in the row (its ⋮,
  a chip, the answer strip), opens it under the ⋮ and focuses its first item;
  **Enter**/**Space** on the ⋮ does the same. **↑/↓**, **Home**/**End** move
  through the items; **Esc** closes it and returns focus to the ⋮.

Both hosts draw it as a popover over the whole window (`sidebar/RowMenu.tsx`
for the row, `grid/PaneMoreMenu.tsx` for the pane, both portalled to
`<body>`), measured hidden for one layout pass and then placed by
`lib/menuPlace.ts` so all of it is on screen: under the ⋮ / ⋯ with right
edges aligned, or at the pointer; flipped above when there is no room below
(and to the pointer's left when there is none to its right), nudged — never
flipped — when **More ▸** or an armed **Delete…** grows it, and scrolling
only when the window is shorter than the menu. While it scrolls, **✕ Close**
and **Delete…** stay pinned at its foot, and unfolding **More ▸** scrolls its
items into sight above them (a 1280×720 window shows every item of the
unfolded fold at once). A click outside, scrolling the list or resizing the
window closes it. The items, in groups:

**Move to repo…** (the Session group; `dialogs/MoveToRepoDialog.tsx`) gives a
General session, or one that started in the wrong place, a new branch in
another repo. The field is seeded with the repo guessed from the session's
task, and the guess's other repos are chips under it; the repo the session
is in already is never one of them. When the move lands, the toast names the
repo (*Moved “fix-login” to acme-web*), never the new folder's path. The dialog says what
happens to the chat before you press **Move**: Claude Code and Codex carry on
in the same conversation, and other agents start fresh with a summary of it
as their first prompt. A worktree with uncommitted or unshipped work is refused
(ship or move it first). The General folder stays until disk cleanup's
`auto` sweep.

- **Work** — **Message…** (`Ctrl+K S`) · **Queue prompt…** *sent when the agent is free*
- **Ship** — **Commit…** (only once there is something to commit) · **Push** ·
  **Open PR** · **Merge PR** once there is a PR · **View PR ↗** (while the
  session's diff-stat reads zero, **Push** and **Open PR** stay in place
  greyed, noted *Nothing to push yet*; without GitHub connected **Open PR**
  and **Merge PR** are greyed *Connect GitHub to open PRs* — the pane's guided
  button and the `Ctrl+K` chords still answer) ·
  **Route…** (opens the session's Route tab, where its
  [route](#routes-commit-push-open-a-pr-merge-when-green) is switched, with
  the current one under it) · **Checklist…** (when the session has a branch: Verify on
  that branch's checklist, `openDialogFor("verify", branch)`) · **Run checks
  now** · **Bring work home…** on a shared folder
- **Session** — **Rename…** · **Move to a folder…** (this machine's own
  rows; greyed with *moving…* while a move runs — see
  **Move to a folder** under Rename below) · **Resume session** (*starts the
  agent again in the same worktree*; only on a paused session — neither menu
  offers Pause)
- **More ▸** (folded) — **Terminal** · **Code map** (row menu only: the pane
  header always has those tabs) · **Team run** (only on a team run's lead) · **Browse history** (pane only,
  calm header) · **Copy entire history** (pane only, on a terminal tab) ·
  **Split into parallel pieces…** · **Move out of {team
  run}** for a team run member · **Duplicate session** (`Ctrl+K D`; a second
  in-place session on the same worktree) · **Branch session** (`Ctrl+K B`;
  see [Branch session](#branch-session)) · **Open in <IDE>** *your code editor*
  (`Ctrl+K O`; a double-click on the row — not its name, which renames — does
  the same; left out once `GET /api/ides`
  says the configured editor isn't installed here) · **Show in herdr** (only
  when sessions run in [herdr](herdr.md): brings the session's pane to the front there) ·
  **Open preview ↗** `:port`
  when the session serves one · **Select** (`Ctrl+click`) · **Hide/Show
  window** (`Ctrl+K H`; the session keeps running) · **Setup log** once
  the worktree has been prepared (the tail of `.mindflock_setup.log`: pin
  files carried, each dependency step cloned or installed, and why it
  stopped) · **Run the setup again** after a failed one (both under **Project
  setup ▸** on the tile's ⋯) · **Copy folder path** · on a pane's ⋯ only, **Customize
  header…** (Customize opened on its Pane header page)
- then the two ways to leave a session: **✕ Close** and **Delete…**.

Each way to stop a session carries a muted short line under it saying how it
differs (`STOP_LINES` in `lib/sessionMenu.ts`): **Pause session** *Stops the
agent. Stays in the sidebar; Resume starts it again* · **Sleep** *Stops the
agent to free memory. Opening it wakes it, same chat* · **Close** *Stops it
and leaves the sidebar. Reopen it from Recently closed* · **Delete…**
*Deletes its folder and branch, unsaved work too. No way back* (a session
working in place: *Removes it from MindFlock. Its folder and branch stay*).
**Workers…** says *Helper sessions this one starts, each on its own branch*
and **Couldn’t do this…** *Puts it on a list of work to try again later*.

Every verb's label, shortcut and when-it-applies rule comes from one table
(`lib/sessionActionTable.ts`) that this menu, the command palette and the
`Ctrl+K` chords all read. A verb that doesn't apply is left out — unless the
table gives a reason worth saying (`why`, today only Branch outside git): then
the menu shows it greyed with the reason as its note, the palette lists it
with the reason as its hint, and its chord raises the reason as an error card.
A row whose workspace folder is gone offers only **Delete — remove session**.

### Branch session

**Branch session** (`Ctrl+K B`, the row ⋮ / pane ⋯ menu's **More ▸**, or the
palette) is Duplicate's sibling for work that must not collide. Duplicate opens
a second agent in the *same* worktree on the *same* branch; Branch starts a new
session `<title>-branch` (numbered `-branch-2`, `-branch-3`… past names or
branches already taken) in its **own worktree, on a new branch**
(`<branch_prefix><title>-branch`) cut from the source's current `HEAD` — its
branch tip, not the repo's default branch. The source's **uncommitted changes
come along as a copy**: edits, deletions and untracked files (`.gitignore`d
ones stay behind) appear in the new worktree as uncommitted changes, nothing
staged; the source's files, index and branch are not touched. The new session
runs the same agent CLI with the source's own launch flags, auth profile and
model; like Duplicate it starts a fresh conversation, with no parent, and like
New and Duplicate it asks *Start anyway?* while memory is low. Its
recorded base is the source's branch, so its diff shows only what happens on
the branch and **Open PR** targets the source's branch. It lands right under
its source and takes focus; the toast says whether uncommitted changes came
along (`POST /api/instances/{title}/branch`).

Git only. On a session whose folder isn't in a git repository (an in-place
session in a plain folder — the row's `git_repo: false`) the entry is greyed
with *Branch needs a git repository — <folder> isn't one*, and `Ctrl+K B`
raises that as an error card. Shared (peer) folders, another computer's rows and
sessions still starting don't offer it; the server refuses them too, plus a
repo with no commit yet and a clone-strategy provisioned workspace (its
repository is the session's own folder, deleted with it).

**Pause keeps your work, and keeps the session here.** Pause only stops the
agent: the session stays in the sidebar (status *Paused*), and the worktree and
branch stay exactly as they are — no commit under your name, no removed
checkout — and **Resume session** relaunches the agent in the same folder
(`POST /api/instances/{title}/pause` / `/resume`). Pausing is *Pause session*
in both ⋯ menus and the command palette, `mindflock pause` or the API (the pane
header has no Pause button); the row says *Paused* at the click. A paused session
shows **▶ Resume** in its pane header and **Resume session** in both menus.
The same menus and the palette offer **Sleep** (`POST …/sleep`: the agent stops
and gives its memory back; opening the session or sending it anything wakes it)
and, on a sleeping session, **Wake**. Sleep is greyed, saying why, for a session
that is on screen in this window: the server refuses to sleep one that is open
in a terminal. Each shows on the row at the click and is taken back if the
server refuses. A prompt typed straight into the agent's terminal marks the
row *Working* at the Enter, as the composer's Send does (not an empty line or
a `/` command; it lets go after a few seconds if the agent never starts). A
session paused by an
older build (checkout removed) still resumes the old way. While paused, the
pane's **Agent** tab is a calm placeholder — *Paused · The agent is stopped;
your worktree and conversation are kept.* with a **▶ Resume** button
(`grid/PausedBody.tsx`) — and opens no agent socket (the server would refuse
it with 4423 rather than relaunch the agent; `lib/terminals.ts` never
reconnects on that code). Pausing with the pane open drops its agent terminal;
Resume mounts a fresh one. The **Shell** tab keeps working. The phone page
(`/m`) shows the same line and attaches once the session is resumed.

**One way to leave a session, in two strengths.** **Close** (the ✕ on the row,
`Ctrl+W` / `Delete`, the palette's *Close session*) stops the agent and moves
the session to Recently closed (its worktree is kept) — the item says so under
the verb (*stops the agent and moves it to Recently closed*). The row's ✕ is
labelled *Close session*, and on a session with uncommitted changes it asks
first, on a strip under the row: *Close session? Its N uncommitted changes
stay in its folder — reopen it from Recently closed.* **Close session** /
**Cancel** (focus on Cancel). The Close toast carries an **Undo** button:
*Closed “<name>”* **Undo** (its tooltip names the shortcut, Ctrl+Shift+T) —
pressing it reopens exactly that session, and **Recently closed** refreshes
on the close and on the undo. Only the button reopens; a click on the rest of
the toast does nothing, and the toast stays up while the pointer is on it or
the button has focus. (The toast helper takes an optional
`action: { label, onClick }` for a button like this; `lib/toast.ts`.) A plain
message that arrives meanwhile (*Copied*, *Renamed*) never takes the Undo
away: the Undo steps up one slot and keeps its own timer — two toasts at most,
and a newer Undo replaces an older one. A toast stays up as long as its text
takes to read (at least 1.4 s, 6 s with a button) and is a polite live
region. A toast that says something failed or was not done (*… failed*,
*Couldn't …*, *Not done: …*) is an alert: its words wrap over as many lines
as they need and it stays until you dismiss it (its ×); a newer toast never
pushes it off. Only the newest failure is full size: a new one moves the
older ones into the bell, and one line under it says **2 more · see them**,
which opens the bell, where each is a row with its own button. So failures
never cover more than one toast's height plus that line. One failure is one
toast: a push that stopped half way says it once (*Committed and pushed. Not
done: open the PR (…)*), not again as *Shipping failed on …*. It says its
reason (*Shipping failed on release-notes: failed
to open a pull request: gh: not available*), and its **Open** puts the session
it is about in front, even from Needs you (`EventToasts` `openSession`).

**Open PR** and **Merge** say what they did: *Opened PR for <name>* (the PR
opens in a new tab — or, if the browser blocked that, the toast is the link),
and *Merged <name> into <base>*.
After a ✕ the next row slides up under the pointer, so the row's ✕ ignores a
second click within 400 ms. **Delete…** removes the worktree and its branch; the
first click turns the item into an inline strip — *Deletes the folder and
branch “<branch>”, including uncommitted changes. This can't be undone — use
Close to keep it.* (an in-place session: *Removes this session. Its folder and
branch stay as they are…*) with **Delete** and **Cancel** (focus lands on
Cancel, so a second Enter never deletes). The pane's ⋯ is named *Actions for
this session* and the row's ⋮ *Session menu for <name>*, so a screen reader
can tell them apart. Both land in [Recently closed](#recently-closed); only a
closed one can be reopened. The words *End* and *Delete + wipe* are gone from
the app: a session is closed or deleted, nothing else.

When another live session shares the folder (a **Duplicate session** runs in
place), Delete is refused and the row grows a small card — *Folder in use by
&lt;names&gt;. Close those first.* — until you dismiss it; from the palette the
same sentence shows on a bottom-right card. When a closed or deleted session
had workers that stay up, the confirmation toast adds *N worker sessions kept
running*.

**Merge PR** asks first in the app (*Merge this PR?*, with a **Merge PR**
button), because a merge cannot be undone from MindFlock. Questions like these
(Merge, Delete from the palette, Delete on a gone workspace) are drawn on a
**neutral** bottom-right card — no red rule — because nothing has gone wrong
yet; a *failure* (push refused, delete failed, pause did not take) is a red
card that stays until dismissed, and a *success* is a one-line toast. None of
them is a browser `confirm()` / `alert()`, which do nothing in the desktop app.
A question card takes the keyboard when it opens: focus lands on **Cancel**
(so `Enter` never destroys), `Esc` answers Cancel and stops there, and a
**Delete** answer is drawn red like the row menu's strip. A failure card never
takes focus, since it can arrive while you are typing into a terminal.

**A status line that needs you is a door.** When a fast-tracked row's line
ends **— open the bell** (an escalation or a failure) or **· ready — approve in
the bell** (an ask-first ship), clicking it — or Tab to it and Enter — opens
the bell scrolled to that session's row, without selecting, dragging or
renaming the row.

A copy is filed **directly beneath the one it was copied from**, not at the
bottom of the rail — the provisioning row lands there too, so it never appears
at the end and then jumps. It stays put after that: the sidebar order is yours,
and nothing but a drag moves a row again.

## Send a message / prompt queue (✉ per pane)

Each session pane header has an **✉** button (a badge shows the pending-queue
count). It opens a popover with two ways to drive the agent:

- **Send now** types a message into the agent window and submits it — booting or
  resuming the session first if it isn't running, so one line kicks a fresh
  session into motion (maximizing token use). Independent of the Shortcut
  pipeline.
- **Add to queue** appends to a FIFO the server drains into the agent whenever
  it's idle, so a run keeps going unattended and **resumes on its own the moment
  usage returns** after an outage (the drain reboots a session whose agent CLI
  exited on a usage limit). **Loop** re-queues each sent prompt so a single
  self-improving prompt ("keep improving the repo") cycles forever; **Auto-run**
  toggles draining. Items reorder by dragging the **⋮⋮** handle, edit (✎),
  insert a new prompt above/below any item (**+↑** / **+↓** open an inline
  composer at that slot), delete (✕ — the toast's **Undo** puts it back in
  its place), or **send now (▶)**. In the box, `Ctrl+Enter` (`⌘+Enter`) is
  Send now and `Alt+Enter` Add to queue; a plain `Enter` is a new line. Dropping a `.csv` file
  anywhere on the tab appends one prompt per row to the end of the queue
  (quoted fields respected, an obvious header row skipped; any other text
  file queues one prompt per line) —
  ▶ delivers that one queued item immediately, skipping the idle wait and any
  usage-limit hold; **Clear all** empties it.

While the agent is usage-limited, **Wait out usage limits** holds the queue and
auto-resumes when the window reopens. The hold is anchored to the provider's own
usage meter when available (for Claude, the same data as the CLI's `/usage`
screen — 5-hour *and* weekly windows), falling back to the reset time parsed
from the CLI's banner; if the meter shows the window reopened early, the queue
resumes immediately. The meter is consulted **even when no limit banner is on
the pane** — so a session that runs out mid-turn, exits, and reboots to a fresh
idle prompt (no banner) still arms a hold straight from the meter rather than
firing the next queued prompt into the wall. A window that reads *spent* but
carries **no usable reset time** (a null/absent/past reset) holds on a bounded
fallback instead of sending. A meter that reads *open* — or is *unavailable* —
leaves the queue free to send, so healthy sessions are never over-held.

**A session that ran out with nothing queued** used to fall outside all of that:
an empty queue meant nothing was watching, so it sat on the CLI's limit screen
until a human came back, often hours after the window reopened. The same drain
pass now also walks the sessions whose activity is `limit` (a free read of the
state snapshot — no probes when nothing has run out), waits out the window with
the same meter/banner logic, then sends **Esc + `continue`** so the agent picks
its task back up. Settings → General's **Resume sessions when usage comes back**
turns the nudge off (default on); either way the reopening emits
`session.usage_restored` once, which is what the "Usage comes back" notification
rule rides on. Sessions with a queued prompt are left to the drain — its prompt
is the better thing to send — and the nudge obeys the drain's own
send-once-then-wait rule, so a menu that doesn't clear gets a bounded retry
rather than one every five seconds.

**Running out looks exactly like finishing**, which is the trap under all of the
above. A turn the weekly cap cuts short ends the way a completed one does — the
CLI fires its Stop hook, the pane goes quiet — so the activity badge read `idle`,
the watcher above (which selects on `limit`) never saw the session, and
fast-track's usage-limit gate was never armed: it counted its 30-second settle
over a half-finished session and committed, hooks and all. An `idle` reported by
the CLI's own hook is now re-checked against the pane for a limit screen
(throttled per session, since that path exists to avoid a capture on every poll),
and before fast-track commits anything it confirms an idle agent against the
usage meter — the pane may carry no banner at all. While a limit holds, the
settle is dropped and has to be re-earned once the window reopens, and the step
deadline stops running: a weekly window can be shut for days, and a run that
waits it out correctly must not then be halted for "no progress".

The drain never types into a pane where only a shell is left (a provisioned
agent you quit drops to `bash -i`; the prompt and its Enter would run as
commands there): the queue waits until an agent is back. A multi-line prompt
goes in as **one bracketed paste**, so CLIs that submit on every newline
(aider and other prompt_toolkit CLIs) still get it as one turn. A plain session
whose CLI takes no start prompt (aider, goose, opencode, cline, a custom
script) gets its initial prompt through this queue too, typed once the agent
is idle.

Messages from other agents ([Agent teams](#agent-teams-mindflock-mcp)) are
typed by a separate lane that never shows in this tab. Your queued prompts go
first, and the two never interleave inside one turn.

The command palette has **Message…** and **Queue prompt…** for the focused
session. Message… opens the session's Queue tab with the caret in its box —
**Send now** types it in as you (`Ctrl+K S` does the same). Queue prompt…
opens the same box. Neither asks through a browser prompt:
the desktop app has none, so those entries used to do nothing there.

### Sends MindFlock can't confirm

Before pressing Enter, MindFlock checks that the text it typed shows in the
agent's input box (polling every 100 ms for up to 5 s; the provider's own
input-box reader, a fresh piece of the text, or a new collapsed-paste
placeholder counts). When it never shows, Enter is pressed anyway and the
send is **unconfirmed** — never retried by itself, since a second copy could
run twice. The Queue tab then shows *"Sent by …, but MindFlock couldn't see it
arrive — it won't be resent"* with one button, **Check the session** (opens
its Agent tab), and Send now / Send toasts say the same. The line goes away
once the agent is seen working after the send, after a later confirmed send,
or after 6 hours. For a provider with a `ready_pattern` (aider, …), the queue
also waits until that pattern shows before it sends (at most 60 s, then it
sends anyway).

## Agent teams (MindFlock MCP)

Every Claude Code and Codex session MindFlock launches gets the **MindFlock
MCP**: tools that let its agent see the other sessions, read their replies
and diffs, message them, and run a team of worker sessions of its own. There
is nothing to install or register. Ask the agent in plain words, for example
*"split this into one worker per service, wait for their reports, then merge
their branches"*, and it spawns the workers, waits, reviews and merges. The
full tool reference is [mcp.md](mcp.md).

What it looks like in the app:

- **Workers are ordinary sessions.** Each gets its own row, worktree and
  branch, forked from the orchestrator's last commit (a ticket orchestrator's
  workers start from the repository's base branch). You can open, steer,
  pause or close a worker like any other session. A row whose parent is gone
  keeps a muted **`↳ agent`** line.
- **Workers nest under their orchestrator on the rail.** A new worker lands
  directly below its orchestrator's family, indented (from the status dot
  onwards) with a thin accent connector. The rail always keeps a family
  together: whatever the saved order says (a duplicated window slotted in
  under its source, a drag), a worker draws directly under its parent's
  family, and the row numbers, Alt+N, Ctrl+Tab and drag-and-drop follow that
  same order. Drag the orchestrator and its workers move with it; drag a
  worker and it only reorders among its siblings.
- **Workers start folded.** An orchestrator's roll-up line starts with
  **▸ 3 workers**: its workers (and their workers) are off the rail until you
  click it (**▾ 3 workers**; click again to fold them). While folded, a gold
  **1 needs you** beside it counts the workers on the Needs you list — the
  same list the bell and Decisions read — and a worker that needs you is never
  folded away: it is drawn at the top of its computer's section with the other
  rows that need you, and a click on the mark opens it. Workers on another
  of your computers fold under their orchestrator the same way. The rest of the roll-up stays (**1 failed · 2 of 3 reported**). Folded
  rows leave the numbering too (Alt+N skips them, as with a folded team run),
  and the session you are focused on is never hidden — opening a worker from
  the bell, the finder or its pane draws it under its parent. The families
  you opened are remembered per browser (`mf_familyopen`; renaming a parent
  keeps it open). The rule and its marks are `lib/familyFold.ts`.
- **A team run's lead shows progress and finished workers** on its
  [Team run tab](#the-team-run-tab-was-the-thread-tab). A bar
  under its header counts every worker, live and finished — **3 of 5 done**,
  in runs of done, failed or blocked, needs you, working and idle — and each
  live worker shows how far its branch has got (agent, committed, pushed,
  PR open). A worker that is closed or deleted moves to **Finished (n)**,
  newest first, with its final report, its last stage, its diff size and
  its PR (**View PR ↗**), or **Recently closed…** when it can be reopened.
  Its spawn record and report stay in the log below.
- **The Team run tab shows the order its workers run in** when it
  set one (`set_order`, `spawn_session(after=…)`, or a fence that overlaps
  another worker's): an **Order** section, one column per step, left to
  right — a column's workers run together, the next column starts once
  every one of them is done. The line beside the heading says the rule
  (**One at a time**, **Up to 2 at a time, in 3 steps**, **All at once**).
  Each card: the worker (click to go to it), its state (**running**,
  **waiting** — *after w1*, *for a free slot*, **done**, **stopped**), why
  it waits when its fence overlaps another's (*same files as w1
  (src/api.py)*), and its fence as chips (**only src/api/\*\*** green,
  **⛔ db/** red). A waiting card has **Start now**. A title a step names
  that has no worker yet is a dashed card, **not started**. No connector
  lines: the columns are the order. A split's lead shows its team run's
  stages the same way under its header — **Plan → Pieces → Merge back**
  (**Commit each** in its folder) **→ Check → One PR**, the running stage
  lit. A held worker's row says **waiting · after w1**.
- **Each worker's status line** replaces the `↳` line: **✓ reported**
  (green), **✗ blocked** / **✗ failed** (red), **? needs you · question**
  (gold), **working · 6m**, **waiting · after w1** (MindFlock holds its task
  until its turn), or **idle — no report** — less the words its chip
  already says: beside a **Working** chip the line is **6m**, beside
  **Waiting** it is **after w1**. A worker that is not
  directly under its family names it: **`↳ api · ✓ reported`**. A worker
  drawn under its family that waits on you shows no **? needs you ·
  question** line: its chip and the answer strip right under it say so
  (the words stay in the name's tooltip). A worker's purpose has a line of
  its own under the whole row, like a top-level row's, one nest step (14px)
  further in — beside its chip it read "Dra…" at the default rail width
  (workspace sweep, 2026-12).
- **The orchestrator's roll-up**, most urgent first: **1 needs you ·
  3 workers**, **2 of 3 reported**, **all 3 reported**, **3 working**. Hover
  it for every worker's status; click it (or Tab to it and press Enter) to
  open the worker that needs you first (else one that failed or is blocked,
  else the first). A worker still being created, or one on another computer,
  isn't counted — the menu, the palette and the roll-up all count workers the
  same way the server does.
- **Its chip**, while it sits idle over its workers: **waiting** (dashed)
  until every worker has reported, then **wrap up** (filled). Clicking
  **wrap up** types the Wrap up prompt into the orchestrator's input box
  and selects it. Nothing runs until you press Enter. The agent then merges
  each worker, runs the tests, and asks you before deleting anything. When
  the orchestrator can't take a paste (this launch has no MindFlock tools),
  **wrap up** is a plain label with the reason in its tooltip.
- **Answer a blocked worker from the rail.** When an orchestrator or a
  worker stops on a permission prompt, its row shows the prompt and that
  prompt's own buttons (**1 Yes, once**, **2 Yes, don't ask again**, **3 No,
  say why…** when the agent's own options are Claude's or Codex's "Yes / Yes,
  and don't ask again for … / No, and tell it what to do differently"; any
  other prompt — a broader standing option such as "allow all edits during
  this session" or "Allow always", a plan, a trust folder — keeps **1 Yes**,
  **2 Always**, **3 No…**; `optionLabel` / `grantsPair` in
  `components/AnswerStrip.tsx`, the same in the bell, Decisions and the ask
  pop-up). A session
  created with **Split across workers** counts as an orchestrator from its
  first prompt (the row's `playbook`), so its first `spawn_session` prompt
  gets the strip before any worker exists. A prompt raised by one of Claude's
  background sub-agents counts too: the server reads a dialog on screen as
  "needs you · question" whatever the agent's hooks last said, and answers a
  click on a visible dialog whatever the session's status reads. The strip
  leads with what the prompt is about — the command for a shell prompt (its
  description is the question), the worker's title for a `spawn_session` —
  and its tooltip names a sub-agent that asked. "Always" is
  never the highlighted button. Click one, or Tab to the row and press 1–9:
  the keys only work while that row has focus. The strip then reads
  **answered** until the agent moves on, and if the prompt changed since it
  was shown, the new one appears instead of being answered blind. (Resizing
  the pane does not count as a change: a prompt keeps its identity at any
  width, even where Claude cuts an option short with "…". The strip also
  reads the prompt again when its row resizes and right before a click on a
  read more than 3 s old, and if the server still says "the prompt changed"
  but the fresh read has the same command, keys and labels, it answers that
  read once instead of showing the note.) The strip reads nothing while the
  row's status isn't "needs you · question", and a prompt that has just gone
  away is simply no prompt — not an error in the console. One
  answer per prompt: a second click on it (the bell's copy, a double click,
  or the orchestrator answering it too) is refused by the server. If the
  agent asks the very same prompt again, the buttons come back after a few
  seconds with **It's asking again**. **↗**
  opens the pane. A prompt MindFlock can't parse shows its question and ↗
  only. **No…** also opens that worker's own row, keyboard in its agent, so
  you can say what to do instead.
- **Messages are typed into the recipient's terminal** as one line that starts
  `[MindFlock message … from session "orch" — another agent, not your user.`
  They arrive only when that agent is idle, never into a permission prompt or
  over your own typing, and they never count as your input. "Never into a
  prompt" is checked on the screen itself right before typing — a dialog on
  screen holds the message even when the session's status reads idle. A worker's
  report arrives as `[MindFlock result … (status: done) …]`.
- **A toast** for each message between sessions (`orch sent api-billing a
  message: …`, one per sender per 30 s; none for one from outside the flock) and for each report (`✓ worker api-billing reported: done — …`, `⚠`
  for blocked or failed). Clicking one selects the recipient.
- **The bell** keeps the reports (not the chatter between agents), filed
  under the orchestrator. A worker's **needs you · question** item adds
  **· worker of api** and the same answer buttons as its rail row, so a
  blocked worker is two clicks away from any screen.

Permissions: only the read, wait and report tools are pre-approved. An
orchestrator running **without** skip-permissions asks you before every
message, spawn, answer or close/delete, so give it skip-permissions (Settings → Agents's default launch flags, or the New-session dialog's **Launch flags**)
when it should run unattended. You can message any agent yourself from a
terminal with `mindflock msg TITLE "…"`, and use the same tools from your own
Claude Code outside MindFlock: `mindflock mcp --print-config` prints the line
to register it.

**Settings → Agent teams** (under Agents) has the on/off switch and
the scope, which apply from each session's next launch, and the **spawn
limits**: sub-sessions per orchestrator (default 8, also the most pieces a
split can make), agent-spawned sessions in total (24) and nesting depth (3).
A limit applies to the next spawn, no relaunch; an empty box means the
default, and each row says what applies now, including when a
`MINDFLOCK_MAX_*` env var on the server overrides it. An agent that hits a
limit is told which one and where to raise it.

**Guard hooks** (the same screen, last section) are your own scripts that
run before a session is created, an agent is launched or a prompt is sent,
and can refuse it or send the prompt rewritten
([extensions.md](extensions.md#1b-guard-hooks-can-refuse-or-rewrite-a-prompt)).
Each row: when it runs, a name, the command, its timeout, what happens if
the script fails (*let through*, the default, or *refuse*), on/off, its last
run (result, reason, duration, when), **Test** (runs it once on a sample
event and shows what it answered: exit code, the rewritten prompt, stderr;
nothing is created, launched or sent) and **Remove**. **Add a hook**, then
**Save**; **Undo changes** drops unsaved edits. Under the list: the recent
denials and failures. Only the owner sees the list; anyone else gets the
server's refusal in its place. A denial reaches whoever asked: the New
dialog or the send box shows "… refused by your guard hook “name”: reason".
A prompt sent rewritten, or a hook that failed and let the action through,
raises a toast with both texts or the warning.

### Routes: Commit, Push, Open a PR, Merge when green

How far MindFlock carries a session once its agent is done is its **route**.
1.0 has four one-stop built-in routes for it, beside **Just the agent** (0.x
called this choice *Fast-track* and *Goes as far as*, and drew it as the ⏩
button). Every control that sets one **acts right away through the server —
nothing is pasted into the agent**:

| Route | What MindFlock does once the agent stops and your hooks pass |
|---|---|
| **Just the agent** | Nothing — you take it from there |
| **Commit** | Commits with a message written from the diff |
| **Push** | …and pushes the branch |
| **Open a PR** | …and opens the PR |
| **Merge when green** | …and merges it once its checks pass |

**Ask me before it ships** stops one step short of the first outward step
(a Commit target stops before committing; Push / PR / Merge stop once
committed) and waits for your go in the bell, which shows the commit message
and PR title before anything is pushed. It means nothing on Just the agent.

"Once the agent stops" includes the jobs it backgrounded. While the session
reads Idle but a job it started is still **waiting**
([Background jobs](#one-session-state)), fast-track holds with *a background
job the agent started is still waiting*, because that job's completion will
wake the agent. The hold is bounded: after 15 quiet minutes the job counts as
**stuck** and stops holding, so a wedged job can't block shipping forever.

**The session's Route tab** shows its route and switches it: with no
saved route flying, it draws the route picker (Just the agent, Commit, Push,
Open a PR, Merge when green; saved routes start from the cards below it).
The tile's ⏩ button and its picker are gone (1.0). A route that is working,
halted (with the reason) or armed reads on the session's row and in its
menu's **Route…** note, even while the workspace is still provisioning. To
do *one* step yourself, use the pane's guided **Commit… / Push / Open PR**
button; a route never takes that slot over.

**When a run stops on something the agent can fix** — a pre-commit step or
the repo's verification check failed, CI went red on the PR, or the PR
conflicts with (or is behind) its base — MindFlock hands it to that agent
with a **`[MindFlock note …]`**: what failed, where to look (`pre-commit run
<hook>`, `.mindflock_check.log`), and to fix it and commit — or, when the
failure is really a conflict with someone else's change, to stop and tell
you. A failed **pre-commit hook's own output** goes in with it: the hook's
section of the Terminal tab (its `- hook id:` block up to the next hook),
ANSI and shell-special characters stripped, at most 25 lines (a huge one,
like a test run, keeps its first 5 and last 20 with *… N lines …* between)
and 1500 characters. The note then says **which steps are left and that
fast-track takes them by itself** — *"Fast-track will then push the branch,
open the PR and merge it once CI is green by itself, so fixing and
committing is all that is left for you."* (a Commit target: *"That commit is
the last step of this Fast-track run."*). The run stays armed, waits for the
fix turn and carries on from the agent's commit (twice per run; a third
failure stops it, and that note says so). The same hook failing again after
the fix gets a fresh note with the fresh output, marked *failed again
(second time)*; the same failure seen twice is told once.

The note is typed **immediately** — the commit ran in the Terminal tab, so the
agent is idle — through the agent-message lane's own safety checks: only into
an idle agent, never into a dialog, never into a bare shell and never while
you are typing in the pane. When any of those holds it, the lane types it at
the agent's next settled idle instead. Typed, it is one line (the output's
lines are separated by `│`); the inbox keeps it as written. The ⏩ row keeps
the output too (`fix_output`), until the fix turn is over. The halt reason is
unchanged; the ✗ tooltip and the *fast-track stopped* toast add that the
agent was told. A team run's members are left to their run, which sends its
own fix prompt. **Settings → Projects & git → Advanced → Tell the agent when
fast-track stops** turns the note off (on by default); the run then stops on
the failure.

A session that shares its branch with another (a copy session), a team run's
lead (its team run ships it once) and a one-for-all member (its work merges
into the team run's one PR) show the route picker greyed, with the reason.

**Other ways in**, all to the same routes:

- `Ctrl+K F`, the row's › menu (**Route…**, with the current route) and the
  palette (**Route… — name**) open that session's Route tab.
- The **New** dialog: **Route** (one line, and on the "Set it up myself"
  form) or **Each one's route** (a list — Incoming work's **Start
  together…** opens New this way). A single session starts on **Settings →
  Routes & checks → Default route for new sessions** (`repository.default_route`;
  unset, Just the agent — what 0.x did); a list starts on the batch default
  below. New offers Just the agent and the four lane routes; other saved
  routes are greyed there for now. A route that ships commits for *this*
  session, so it gets its own worktree: choosing **This folder directly**
  sets the route to Just the agent (the radio says so).
- The **Commit** dialog: **Then, by itself** Just the agent / Push / Open a
  PR / Merge when green, plus ask-first — the commit happens now, the rest
  follows.
- **Settings → Projects & git → Default route for batches**: *"New sessions start
  on Just the agent; batches and ticket runs start on this route."* A batch
  is a list in New or Incoming work's Start together; a team run the MCP's
  `start_team_run` starts without a route takes it too. Unset, it is **Just
  the agent**. A ticket source keeps its own route in Incoming work, which
  never offers Merge and never falls back to this setting.

Under the hood a lane route is what the API calls a `lane`:
`POST /api/instances/{title}/lane` (`{lane: "leave"|"commit"|"push"|"pr"|
"merge", ask_first}`; `leave` is Off), the row's `lane` field and the MCP's
`lane` parameters. See [web-api.md](web-api.md) and
[team-runs.md](team-runs.md).

**Split into parallel pieces…** is its own action in the row's › menu and the
palette: it makes this session the lead of a split run (`POST /api/runs`,
`split: true`). The lead proposes the pieces, each fenced to its own paths;
you approve the plan in its Team run tab; the server starts the workers and
merges them back into one PR, which goes as far as the session's fast-track
(a PR when it was Off). In the row's › menu it is disabled, with the reason
(the palette lists it only where a split can start), on a server that
doesn't take splits, for a CLI that doesn't get the MindFlock tools, an agent
launched without them ("Restart this agent…"), or one on a prompt or at its
usage limit. A team run member's row › menu also has **Move out of {team run}**
(the team run stops driving it; the session and its fast-track stay), and
**Message…** (`Ctrl+K S`) opens the Queue tab's box so the words go in as
yours. Sessions on another computer get no Split or Move out. If you had
already rebound another `Ctrl+K` chord to `S`, `F` or `T`, your binding wins
and the shortcuts sheet (`?`) marks the newer chord **(taken)** — click it to
give it a free key.

The Team run tab's worker buttons and the rail's **wrap up** chip still paste a
prompt for you to send (the server renders it and types it without pressing
Enter, after re-checking the agent, so it can't land in a permission dialog).

In the **Team run** tab's composer, **Send now** (`Ctrl+Enter`) asks the server
to type it in: when the agent turns out to be on a prompt or at the usage
limit, it is queued for when the agent is free instead (the toast says
"queued"), never typed into the dialog. **Let name decide** queues a prompt
naming the worker by its session title, not its alias. `Alt+Enter` is
**When idle** (queue it for when the agent is free), as in the Queue tab.
Delete and `Ctrl+W` never close the session while the keyboard is anywhere in
the Team run tab. A thread that fails to load says so with a **Retry**; a refresh
that fails while messages are showing keeps them and says *thread may be out
of date · Retry*, as the Map does.

### The Team run tab (was the Thread tab)

There is no Thread tab to pick any more (2026-12-15: the owner saw no value
in it). What only it could do — approve a team run's plan, release its merge
order and one PR, manage its workers — now lives on a **Team run** tab that
appears by itself, last among the tabs, on a session that **leads a team
run** (a split or a one-for-all run; `lib/thread.ts` `leadsTeamRun`), and on
no other session. It is not in Customize → Pane header, and a saved header
that listed the Thread drops it silently. The agents' mailbox (MCP
`send_message`, `check_inbox`) is unchanged. Where each old door goes now:

- **The bell, a run toast, a team run with no header** (a plan to approve,
  the one PR to release): the lead's Team run tab, as before.
- **The rail's roll-up line** on an orchestrator: the worker that needs you
  first, on its own row.
- **The rail's lead line and lead chip** (`plan?`, `→ PR?`): the lead's Team
  run tab.
- **No…** on an answer strip (rail, Decisions): the worker's own row, keyboard
  in its agent.
- **Decisions, a team run's waiting rows** (plan, release, conflict): **Open
  the team run ↗**, to the lead's tab.
- **Message…** (`Ctrl+K S`, the palette, the row menu): the session's Queue
  box.
- **Team run** (`Ctrl+K T`, the palette, the row menu): only on a lead; the
  menu and the palette leave it out elsewhere, and the chord says it isn't
  available.
- **Send to session…** from the shared folder, onto a session that is
  answering a question: the text waits in its Queue box.
- A door that names a session that no longer leads anything (the run ended)
  opens that session's row instead of an empty tab.

## Code map (Map tab): the Code Tree, zones and the plan loop

Every git session can open a **Map** (⋯ → *Code map*, the palette's *Map*,
the `Ctrl+K M` chord; never without git). It answers "what is this code, where
is this agent working, what depends on what it changed, and what may it touch
at all" — as one picture of the worktree, the **Code Tree**.

**The Code tree switch (OD-82).** The tile has **no Map tab** unless
**Settings › Experimental › Code tree** is on (per browser, `mf_code_tree`,
`components/settings/experimental/CodeTree.tsx`). It is off on a new install;
a browser that opened a Map in the last 30 days (`mf_codemap_seen`) finds it
on, marked *On: you used it before*, and that first value is written down so
it never flips later by itself. On, the default tile head shows the Map tab
again for git sessions (a customized head keeps the person's choice), the Map
arrives by itself as below, and each Diff file header gets its **Map** button
back. Either way nothing builds the tree ahead of a click: no pane prefetches
it and the server does not warm it at boot; it is built when its tab is
opened.

**The rules are not behind the switch.** Keep out, Only here, fences, the
push gate and Plan first are enforced by the server whether the switch is on
or off. Every link that lands on them still opens the Map panel, as the tab
you are on, with the switch off: ⋯ → *Code map*, `Ctrl+K M`, the palette's
*Map*, the rail's zone chip, a refused push or a commit warning (*Open map*), the Make PR dialog's
*Could break*, a red-zone toast, a plan card in Needs you, Your list's plan rows, the Sky's
*Review the plan*, and New's *Plan first*. Leave that tab and, with the
switch off, it leaves the head.

**What the Map knew that mattered** is on the Diff tab (below), always.

### A changed file's facts (Diff tab)

Each file header on the Diff tab (and the one-file view's toolbar) carries,
when true, two facts (`components/grid/DiffFacts.tsx`):

- **also changed by billing-export** — amber, with the merge icon: another
  started session on the same repo has its own uncommitted or unmerged change
  in the same file. Tooltip: *billing-export changed this file too. Whichever
  is merged second has to be redone on top of the first.* Several names read
  "a, b and 3 more".
- **3 files import it** — muted: how many files of this worktree import it.
  Tooltip: *A change here can break them.*

The server works them out (`GET /api/instances/{title}/diff/facts`,
`backend/web/core/file_facts.py`) from each session's changed files (against
its fork point) and the import index the Code tree keeps; nothing runs at
session start. The tab asks when it opens and again whenever any session of
the same repo moves its diff stats in the session list (a turn that ended with
an edit, a commit, a revert), so both sides name each other within one turn.
An older server without the route shows no facts.

### When the Map shows up by itself

Only with the Code tree switch on. The Map **arrives**; it never takes over. In the moments below, the session's
pane header gains a **Map** tab with a small gold dot, and its tooltip says
why it is there (*Map — the agent's plan names 4 files — see them before you
say Go.*). It never switches the tab you are on, never moves the keyboard,
never opens a dialog. A click opens it framed on what it came for; it leaves
by itself when the situation is over; its **×** hides it for that situation in
that session (a new situation still brings it). One rule decides it
(`lib/mapSituation.ts` `mapSituation`), most urgent first:

1. **Merge trouble** — the branch's pull request has conflicts with its base,
   or a shared branch has commits this session doesn't have. Opens on the
   session's changes.
2. **A rule was hit** — a Keep out / Only here rule refused an edit since you
   last looked at the Map, or files outside the rules changed. Opens on the
   breaches, the scope or the zones.
3. **A plan to approve** — the agent's plan names files and waits for your Go.
   Opens on the plan.

Changed files alone never bring it: that is what made it a permanent tab on a
busy repo. Not yet: *two agents on the same ground* (the other sessions' edits
come only with the Map's own live data, not with the session list) and *about
to ship* (the "could break" count is worked out inside the Map).

### The Map tour

The Map's **Guide** button opens a short tour over the live map (it no longer
opens by itself on the first Map, SPEC §10.3; finishing it sets the synced
`prefs.map_tour`).
It is five small cards at most, each ringing the part it explains, in the order
a newcomer needs them: the canopy (trunk = repo, branch = folder, leaf = file;
zoom all the way in and every leaf is named at its tip), the roots (they hold
what keeps the tree standing: tests under the branch they test, docs, CI and
config under the trunk; each root tip is one file), the agents column (birds =
agents, nests, leaves in a bird's colour and lit wood = changes, gold = could
break), the toolbar's **Rules** group (⛔ Keep out / ✓ Only here) — then it ends on this
session's next step ("5 changed — start with ⚠ Could break, then open the
diff"), or, with none, on getting around (`/`, drag, double-click, ⌂ Whole
tree, **?** for the legend, which `Esc` or a click on the map closes). The
find box says *Searching…* until the answer for what you typed arrives, and
`Enter` waits for it. The steps are picked from what is on screen when
it opens: with nothing changed the birds card says every leaf is grey for now,
a repo with no roots (no tests, docs or config) skips the roots card, and a
toolbar card whose target isn't visible (a narrow toolbar) is skipped. The
card sits beside the ring, on the side with the most free canvas and off the
tree and the HUD panels; a card whose part isn't on screen (the agents column
folded to a rail, the roots scrolled away) docks in a corner of the canvas. It
never covers the middle of what it explains. It is non-modal, so the map keeps
moving underneath. `→` / `Enter` steps forward, `←` back, and `Esc`, **Skip
tour** or **Done** end it and mark it seen. **? Guide** at the right of the
toolbar replays it. Only one pane runs it at a time. Switching tabs mid-tour
hides it *without* marking it seen, so it comes back the next time that Map
shows; a computer that has never pulled the synced value may show it once more.

### Reading the tree

- **Trunk = the repo, branch = a folder, leaf = a code file.** A branch is as thick
  as the square root of the code beneath it (sizes are the files' bytes, ~32
  bytes a line). A folder with no sub-folders is a round clump of leaves on its
  own twig; chains of single-child folders are one branch; boilerplate source
  roots (`src/main/java/com/acme/…`) are not labelled, the first telling folder
  below them is.
- **The roots hold what keeps the tree standing: tests under the branch they
  test, docs, CI and config under the trunk.** Underground, every file that is
  not code is the **tip of a root strand** (a small round bead, bigger for a
  longer file), never a leaf; a folder of them is a fan of strands growing from
  its root limb.
  - **Tests.** A test named after a code file (`test_foo.py`, `foo.test.ts`,
    `FooTest.java`) roots under that file's folder, preferring a candidate it
    imports; otherwise under the deepest folder holding most of what it imports
    (`tests for backend/web`). Tests that say nothing are `other tests ·
    tests/`. A changed test lights its strand from the limb down to its tip,
    the way lit wood leads to a changed leaf.
  - **Docs, CI and config** (and any other non-code file: data, images, a
    folder that is mostly non-code) are the same tips and fans in a cooler,
    greyer soil tone. A code folder's non-code files (its README, its
    `package.json`) hang on their own limb beside that folder's tests,
    `frontend · non-code`; a folder's test data (fixtures, golden files) on
    `test data` beside the tests it serves. Everything with no branch of its
    own hangs as a clump of the **tap root** under the trunk, `docs, CI and
    config`: `docs`, `.github`, `repo root files`, `test data · tests/`. A
    group of more than 24 files splits into clumps by its next folder
    (`docs › api`). A changed doc is a lit tip, as a changed test is.
- **Birds = agents.** This session is the bird in the accent colour (●); other
  live sessions on the same repo fly too, in colour-blind-safe secondary
  colours with their own glyph (▲ ■ ◆). A bird **nests** in the deepest folder
  holding most of its recent edits (its eggs are in the bird's colour; the
  nest's folder is named by the same pill as any changed folder) and
  **perches on the leaf** it is touching; a leaf it edited takes its colour, a
  **dot** = read, a **bud** = planned (a planned new file buds on the folder
  that will hold it). A refused edit is a red ✕ where the bird hit the rule.
- **Helpers = subagents.** Every subagent the session sends out (Claude's
  `Agent` / `Task` tool) is a smaller bird of its own, in a tint of its
  parent's colour with the parent's glyph HOLLOW and an index (○1, ○2 — the
  glyph, not the tint, is what tells them apart for colour-blind eyes, and a
  solid `●4` after a folder name is always a change count, never a helper), named
  `<agent_type> · <description>` on its card and `explore#1` on the tree. It
  flies out from its parent when its first call arrives, perches on its own
  leaves (its own dots, coloured leaves, ✕ and gold badges — "4 depend on
  explore#1's edits"), and when its Agent call returns (or after 120 s
  without a call) flies home into the parent's nest and fades. Finished
  helpers stay listed for 45 s, then drop off; their work stays on the tree
  as the parent's. While a helper is listed, files it edited are its own, not
  also the parent's branch changes.
- **Changes are the loudest thing; the rest of the tree is a calm silhouette.**
  The unchanged canopy is a muted, low-contrast grey-green; the wood from the
  trunk to every change is **lit** in the changing bird's colour, so the eye
  follows lit branches to the edited leaves. A changed leaf is drawn large and
  flat in its bird's colour at every zoom; only one changed in the last few
  minutes glows, the glow fading as the edit ages (so a glow always means
  "now"); seen from far out, a folder's changed leaves are nudged a few
  pixels apart so each change stays a separate, countable mark, and no label,
  tag or badge is ever placed over one. Labels are quiet lozenges with a
  neutral hairline (only the counts inside carry the birds' colours), so they
  never compete with the leaves. Each changed folder — the nest's folder too —
  is one clickable pill that names its limb —
  `backend › web/core ●4`, `frontend › lib ●2` (a nested folder always carries
  its top-level folder), with a count per bird in the bird's colour and glyph;
  a click opens its folder card (Keep out / Only here are there), and the
  folder gets a thin solid ring in the selection colour. One pill per chain:
  `frontend ●121`, never also `frontend › src ●121`, and a `src` that is its
  folder's only sub-folder is never named on its own.
- **Every name is attached to the one thing it names — never placed by
  nearness.** A folder's name sits on its own wood: just outside its clump's
  rim where its twig comes in (or flat across the twig), else along its branch
  like a river's name, else beside its fork, touching a small dot drawn on the
  fork. A leaf's name starts a few px past the leaf's tip, tied to the tip by a
  1 px hairline in the leaf's colour, and reads outward (to the right of a leaf
  pointing right, to the left of one pointing left, above or below an upright
  one; or hung off the tip by its corner when that clears a neighbour), or
  else on its base side, tied to the base the same way; a root tip's name (a
  test's, a doc's) sits past its tip. A name with no attached spot
  is shortened — `backend › web/core ●4`, then `web/core ●4` (only a nest's, a
  rule's or the open card's folder goes on to its bare `●4`) — or not drawn
  at all; it is never parked in
  the Overview, on a leader or across the canvas edge, and a grey name never covers
  another leaf. So two `README.md` are fine: each sits at its own tip. Labels
  appear only on top-level folders and folders that hold changes, a nest, a
  rule or the selection; file names wait until you zoom close, and then the
  hovered file, the selected one, each bird's current file and the changed
  files come first (a changed name may lie over grey leaves, never over
  another loud one). No file is named at the whole-tree zoom (a leaf there is a
  few px, too small for a name to point at): the perched bird's tag names its
  file. A bird's tag names its file only when the leaf itself couldn't be
  named (usually the bird's body covers the tip): one name per leaf.
- **What could break is on demand, never the default layer.** Hover or select
  a changed leaf and the files that import it light up **gold** (no per-folder
  pills — the file card carries the count); **Show the N that depend on it**
  pins the full picture with per-folder badges (`web/core · 10 depend on …`,
  click one for the list). The bird index's **⚠ Could break** opens a ranked
  bar list of the changed files by importer count AND draws the same answer on
  the map: a soft gold wash over each clump holding files that import a
  change, with one gold count per folder (`⚠ web 15`, `⚠ backend · other 8`
  for a limb's smaller folders; the counts sum to the dependents, never a count
  inside a count; click one for the list). **Most at risk** (or a ranked row)
  shows that one file's dependents the same way without moving the camera; a
  second click or Esc clears it.
- **Off-screen birds** get a compact edge chip — glyph and arrow (`○2 →`) — on
  the edge of the visible canvas in the bird's direction (the details card
  counts as an edge); it slides along that edge, never into the tree, and never
  over a nest or the selection ring. Esc (or the followed row again) stops
  following and flies back to the view you had before.
- **⛔ Keep out** is a red territory, filled and hatched with a solid border:
  the hull of the folder's whole branch (from the fork it leaves) and every
  clump on it, grown by ~16 px on screen, so even a small folder seen from far
  out is an area, not a dot. It never covers what is not the zone's: another
  folder's clumps are cut out of it (the border runs round the cut), and so
  are a bird working outside it and the lit wood of a change outside it — a
  lit branch that only passes by is never read as working inside. Its sign
  sits on the territory's rim or inside it — `⛔ providers`, `⛔ Keep out ·
  backend/providers` once you zoom close, the bare `⛔` when there is no room —
  and once the rule has stopped an edit it says so (`⛔ providers · 1 edit
  blocked`). It prefers a spot well clear of every other folder's nest and
  glowing leaves, never sits on one, and no bird's tag is laid across a
  territory the bird is not working in. **✓ Only here** is the same territory
  in green (a spotlight: no hatching) and dims
  everything else to dusk — the names, pills, bird tags and lit wood outside
  it too; changed leaves outside stay visible but unlit.

**Semantic zoom:** at the whole-tree zoom folders are leafy clumps with ~25
names on a big repo (more on a small one) and root fans read as fibrous root
balls (brown for tests, grey-blue for docs, CI and config). Zoom in and the leaves open: every
leaf is its own shape on its own stalk, fanned out along its twig with its tip
facing out, and no two leaves of a folder overlap at any zoom. A leaf grows
with the zoom until it is ~24 px long; past that it barely grows (never past
~44 px) and the gaps between leaves open instead, so at the closest zoom even
the densest clump has room for every leaf's name at its tip. Then file names
appear; hovering a clump when zoomed in names ALL of its leaves — at their
tips where they fit, the rest in a column beside the clump (in tip order, each
tied to its tip by a hairline ending on a dot; a clump wider than the view
gets a column at each edge, on a light plate). Each root tip likewise becomes
its own mark. A breadcrumb (`repo › backend › web`) says where you are
once zoomed in.

**Moving around:** scroll to zoom (gently — one notch ≈ ×1.15, a flick never
jumps from a leaf to the whole tree), drag or arrow keys to pan, double-click a
folder to zoom to it, `0` / **⌂ Whole tree** (it fits the whole picture —
canopy and roots — into the canvas left of
any panel and right of the agents column, centred, as large as fits up to a
cap, so a small tree is drawn large; the soil is as deep as the roots need. A panel or
card that opens, docks or grows keeps a whole-tree view whole), **← Back** (`Backspace`) undoes
the last move, the minimap (bottom-left, shown only once you zoom in past the
whole-tree view — there it would only repeat the canvas) jumps. **Find file or symbol** (`/`
from anywhere in the pane, or with nothing focused while the pointer is over
it; never from a text field) flies to a file — or to the file holding a symbol
— and opens its card.

**Cards:** click a leaf (or a root tip) for its **file card** (lines, kind, used by N, imports,
what each bird did to it, its zone, then Classes / Functions — public first —
/ Routes / Tested by, from `GET …/code-map/file`) with **Show the N that depend
on it**, Centre, Folder, Open diff, **⛔ Keep out** and **✓ Only here** (or
**Allow this file** when it is outside the green scope). Click a branch, a
clump or a folder name for its **folder card** (files, lines, sub-folders,
which birds work there) with **Zoom to it / Fold / ⛔ Keep agents out / ✓ Only
here** (or Remove); a root fan opens its root card the same way (`tests ·
backend/web`, or what a support root holds: `the non-code files of frontend/
(README, config)`). The trunk is the repo card. Click a bird to follow it.

**Following a bird:** click a bird, its row in the bird index (or a helper's
row, or a rail row in a small pane). The camera glides to it (a jump under reduced motion) at a zoom
where its folder's and leaves' names show, then keeps it centred as it flies
from leaf to leaf, until you pan, zoom, drag, press `Esc`, click the card
again or click another bird's row (which switches). The followed row is marked
in its bird's colour (`aria-pressed` on the row's button).

**The bird index** is a compact column on the **left** of the Map at every pane
size — never a strip along the top. **Agents:** one row per bird (glyph,
colour, status, what it is doing now, `7 changed (2 by helpers) · web/core 4,
lib 2` — the session's count includes its helpers', so it agrees with the
pane header and with Changes' `this session 7`), its
helpers nested under it ("editing x.py" / "reading …" / "done"); a click
follows the bird, `▸` expands the row (task, nest, read / planned / could
break, its changed files most-depended-on first, and past eight **+N more —
all changed files** opens **Plan & lists** at Changed). A session that isn't
working says so in the sidebar's words (`idle`, `question`), never "done" — this
session's row reads `idle — waiting for your next message`, another session's
`idle · on its own branch`. This session's row always carries one **Next:**
line, by state: **N breaches — review** (Plan & lists at Breaches), a question
waiting in the terminal, **Review plan · Go** (at Plan), **Review: ⚠ Could
break (N)** + **Open diff** once files changed, or **Ask for plan** before
anything did; any **scope requests** get a line of their own.
**Changes:** where
the changes are (`Changes 9 in all`, then `this session 7 + other sessions 2`
— this session's 7 is the pane header's `7 files`; the split is left out while
no other session has changed anything, since it would only repeat the total —
and `backend 5 · frontend 4`; a quiet note says when the counts can't see
everything: *Showing the first 40,000 files* on a truncated listing, *Imports
still indexing — counts may be low* while the import graph is partial), **Most at risk · 73 import it — config/settings.py** (click to show its
importers on the map), **⚠ Could break** (the ranked list + the map layer), a
caption saying what the row buttons do (`⛔ keep out ✓ only here`), and a
row per changed folder (the five with the most changes, plus any a rule covers,
then **Show all N folders**) (`backend › web/core ✎4`, the agents' colour dots, its
first files) with **⛔** / **✓** buttons: blocking or allowing an area is one
click from where you read about it (a second click on the same button removes
the rule; a folder already inside a rule says so, and with an only-here zone a
folder of this session's outside it reads `already changed · exempt from ✓`,
and another session's folder reads `other worktree · not affected` — only
here binds this session's worktree, so another session's marks on the map are
never dimmed as if restricted; the row height never
changes, so nothing reflows under the pointer). The row buttons stay quiet
(half opacity) until the row is pointed at or focused, or the rule is on; on a
touch screen they are always full. **Rules** come last, once there is one (a rule
added from a Changes row lands below it): every rule, a click zooms there, ×
removes it; a rule goes by its short name (`providers`, `web/core`, the full
path on hover) and says what it stopped in one wording everywhere
(`1 edit blocked`). Helper rows say where the helper is on their own line (`in
backend/config · 2 changed`). A bird working inside a keep-out (or outside an only-here) says so
on its own "now" line (`⚠ editing Sidebar.tsx · in ⛔ keep out`), never on a
new one. The **Legend** is behind `?`.
**Activity** (each bird's reads, edits and refusals and each rule, newest
first; a row flies to its file) starts folded to its latest line — in a small
pane a one-line ticker, never a block over the roots; changes the feed never saw
(made before the map started watching) are one honest line, `3 files changed
before the map started watching`, never "Nothing yet". Labels and
badges keep off the HUD. Below 760 × 560 px the column becomes a slim left
**rail** (glyph + short name + changed count per bird, then `✎9 changed` /
`⛔1 rule` tiles — the rule tile only once there is one); `»` (or a tile) expands the full column over the canvas
(`Esc` or a click on the canvas folds it back) and cards open as a bottom
sheet that scrolls on its own, its actions pinned at its top; the paint-tool
hint sits at the bottom, so arming a tool never moves what you aim at. Toasts
keep right of the column, and the toolbar's buttons shrink to their icons (the
words stay their accessible names).

**Painting rules:** the toolbar's **Rules** group holds **⛔ Keep out**,
**✓ Only here** and **+ Rule…**. The first two arm a
tool; click a folder name, a branch or a leaf (a leaf paints its folder unless
you are zoomed in on single files) and it disarms — `Shift`-click to paint
several, `Esc` cancels. Each paint is one `POST …/red-zones` (keep-out: repo
scope; only-here: worktree scope); the tree draws what the server answers, and
a toast offers **Undo** (it says "Undone" only once the rule is really gone).
Clicking a branch that already carries the rule takes it off — a folder or
file card with the rule on offers **Remove ⛔ keep out** / **Remove ✓ only
here**. **+ Rule…** types a pattern instead. A **⛔ Keep out** over files this
session already changed asks first, wherever it is added from (the tree, a
card, a Changes row, + Rule…): "4 changed files are inside — pushing will be
blocked until they're reverted or you remove the rule" with **Add anyway** /
**Cancel** (only-here has its own exemption flow, below).

**Plan & lists** (toolbar) is the same session as lists — the accessible
twin of the picture: **Breaches**, **Scope requests** (green mode, each with
**Allow this file**), **Activity**, **Plan** (Ask for plan / Go / Go — only the
planned files), **Blast radius** (direct importers of what changed, per
folder), **Rules**, **Changed**, **Workers' fences** and **Other agents
here**. Blocks and breaches are also announced through a polite live region.
In a pane at least 1100 px wide it docks as a column beside the tree (the
canvas shrinks and a whole-tree view re-centres in what is left); in a smaller
one it lies over the tree's right side, and a card its rows open stacks above
it.

`openMap(title, {path, section})` (every "Open map" in the app) lands on the
Map at a file (flown to, its card open — once the tree is laid out, if it
arrives earlier) and/or a part of it: a Plan & lists section (the panel opens,
scrolled to it) or the ⚠ Could break layer.

**When a read fails** the Map says so instead of waiting forever: no snapshot
→ *Couldn't read the worktree* with **Retry** (even while the live poll
works); nothing at all → *Code map unavailable* with **Retry**; a later error
with data already on screen → a quiet *map may be out of date · Retry*.

**Fences an orchestrator set.** A worker its orchestrator fenced
(`fence_session`, `spawn_session(only=…, keep_out=…)`) sees the fence on its
own Map like rules — painted on the tree, listed under **Rules** as *this
session · set by orch* — but without **×** or **Allow here**: only the
orchestrator lifts it. The orchestrator's Map lists **Workers' fences**: each
worker with its **✓ only** and **⛔ keep-out** paths (click one to find it on
the tree) and the reason it gave. An edit the fence refused shows in
**Activity** as *outside fence* — never as a scope request with **Allow this
file**: the worker reports blocked and its orchestrator decides. A change to
the fence after it was set is an **Activity** line of its own — *fence
widened by orch: follow-up needs b*, *fence lifted by …*, or *fence ended —
session closed* / *fence done — its piece finished* when it simply ran its
course (hover for the paths that were in force).

**Cost:** nothing mounts until the tab is first opened, and nothing polls or
draws unless it is showing and the window is visible (`GET …/code-map/live`
every 2 s).

**No preload (OD-82).** The Map is the **Code tree** now, off by default in
Settings › Experimental, and nothing builds it ahead of a click: no pane
prefetches it on focus and the server does not warm every session at boot
(`MINDFLOCK_CODE_MAP_WARM=1` brings that boot warm-up back for a developer; it
never runs under pytest). The tree is built when its tab is opened:

- **The per-file scan memo is kept on disk**
  (`~/.mindflock-assistant/.code-map-cache/`), so a restart re-reads only the
  files that changed since.

Measured before OD-82 removed the prefetch, with a server made to take 3 s for the snapshot: the Map became usable
3.2 s after the click without the prefetch and 0.4 s after it with the prefetch. The layout search runs in a Web Worker (`/codetree-worker.js`)
behind a "Growing the tree…" state with progress (a failed layout says
"Couldn't grow the tree" with **Retry**); its placements are cached
per repo and data in IndexedDB, so the next open replays them in milliseconds,
and a changed worktree warm-starts from the previous layout — unchanged
subtrees keep their place, a changed folder is pushed clear of its neighbours —
so a small change doesn't reshuffle the tree. Measured (Node, same engine):
cold 0.2 s for ~730 files, 0.8 s for ~2.9k, 2.6 s for ~4.8k; replay 10–60 ms;
warm 10–200 ms. The picture is re-drawn only when the camera, the data or the
hover changes (plus a 12 fps bob for perched birds; nothing animates under
reduced motion), into a static layer at ≤ 1.5× DPR plus an overlay.

### Zones: keep out (red) and only here (green)

A zone is a path glob. **⛔ Keep out** (red): the agent may **read but not
change** it (create, modify, delete or move). **✓ Only here** (green): while a
worktree has a green zone, the agent may change **only** what is inside a
green zone — everything else is read-only. Red always wins over green.
Patterns are gitignore-flavoured, over worktree-relative paths: a bare name
(`config.toml`, `*.pem`) matches at any depth, a path with a slash
(`backend/athena`) is anchored at the repo root, a leading `/` anchors a bare
name, `*`/`?`/`[…]` stay within one folder and `**` crosses folders (a `**/`
segment spans zero or more, so `backend/**/secret.py` also covers
`backend/secret.py`); a zone covers the path **and everything under it**.
Git-ignored files a red zone matches (the usual home of "my configuration
file") are guarded too. On a case-insensitive filesystem (macOS, Windows)
zones match ignoring case — on the map as in the guard; the Map classifies
every path with the same predicate the guard, the monitor and the push gate
use.

Make one from wherever you are looking: paint it on the tree (the toolbar's
**⛔ Keep out** / **✓ Only here** tools, or a folder or file card's buttons),
click **⛔** on a blast-radius row, or **+ Rule…**. The inline **+ Rule…** row
starts with the kind — **⛔ Keep out | ✓ Only here** — then the pattern (a
map-picked root-level path is entered as `/name`, so it means that one path),
an optional name, the scope and **Tell the agent**. A keep-out zone's scope is
**Whole repo** (the default: every worktree and future session on the repo,
keyed by its origin URL) or **This worktree**. A green zone is always **this
worktree** — it scopes a *task*, and as repo policy it would lock every other
session (verify runs, intake sessions) out of their own files — and the row
says how many sessions share the worktree. The preview underneath says what
the pattern covers: for green, how many files become writable, under which
roots, and how many already-changed files would fall outside; an unanchored
green pattern (it matches at any depth) offers **anchor to /…**, and one that
matches nothing says the agent may only create new files there.

After a green add, files **already changed outside the new scope** are exempt
by default (they were changed before the scope existed, and stay exempt while
their content is unchanged): the row says "N files already changed outside
this scope" with **Keep exempt** and **Treat as breaches**.

**Green mode** dims everything outside the green zone(s) to dusk on the tree
(folder names stay readable; the minimap dims too), and the guard pill reads
**✓ Only here: providers**. Some
files outside a green zone are still writable as **companions**, flagged amber
and never a breach: lockfiles, snapshots, tests that import a file inside the
zone, and the repo's declared **derived outputs** (Zones… → Derived outputs —
e.g. a committed build bundle). Reads are never blocked — shell reads can't be,
and blinding the agent to the callers of what it edits breaks things — so a
read outside the scope is only noted, as **peeked outside scope** in Activity.
Every edit the guard refuses for being outside the scope is a **scope
request** with **Allow this file**, which adds an anchored green zone for
exactly that path and tells the agent.

The **guard pill** (in the toolbar once a rule or a breach exists; before that it
could only say "No rules") says how much the rules hold right now: **Guarded**
(Claude Code: the edit is refused before it happens, subagents included),
**Arming…** (installed, proven on the next tool call — also what a rule just
added reads until the guard's next check, never a flash of "No rules"),
**Detect-only (codex)** (no hook guard for this CLI: breaches are detected,
flagged and block pushes, but not prevented), **Guard off — re-arming** (the
hooks went missing; MindFlock is reinstalling them), **No rules**, or in green
mode **✓ Only here: …** (tinted amber/red by the same states). While any breach
exists it reads red **N breaches** instead, whatever the guard state. Hovering
it gives the server's one-line explanation.

A branch carrying a breach can't leave: **Push**, **Open PR** and **Merge**
refuse with the offending paths. The refusal is an error card (bottom right)
with **Open map** and **Push / Open PR / Merge anyway** — the override is one
explicit click for that one action, never a browser `confirm()` (which the
desktop app doesn't implement).

**Zones…** in the command palette manages keep-out zones per repo outside any
session (every repo you have a session on is listed, zones or not; each zone
shows its kind), holds each repo's **Plan first** switch, and its **Derived
outputs** (companions for green-scoped agents; the built-in lockfile/snapshot
set is shown beside them). Removing a zone (its ×) shows *Removed keep-out
zone …* with **Undo**, which adds the same zone back. It is a modal like Incoming work: `Esc` closes it from
anywhere, and `Delete` / `Ctrl+W` pressed inside it never close the session
behind.

### The plan loop

**Ask for plan** (mid-flight: **Ask what's left**) asks the agent to list every
file it intends to create, modify or delete, one `path — intent` per line in a
`mindflock-plan` block, and wait. While a plan exists and nothing has been
edited since, the Map is in plan mode: the blast radius grows from the plan
instead of from the diff, so you can see "this reaches ticket_ingestion"
before a line is written, add zones, and press **Go — with N zones** (carry
on; the zones added since the plan are named in the message). **Go — only the
planned files** goes further: it turns the plan into anchored green zones for
this worktree (each planned file exactly; a new file's parent folder) and tells
the agent its scope — "if you need a file that isn't in your plan, say so".
Once work starts, plan rows tick off as files change, anything edited that
wasn't in the plan is marked off-plan, and planned files outside the green
zones are flagged. Ask/Go/Tell are disabled while the agent is waiting on a
question in the terminal. Plan-first can be set at launch (the New-session
dialog's **Plan first** checkbox) or per repo (Zones…) for sessions started
from Incoming work. A Plan-first start opens on the Map's Plan section, to watch the
plan arrive.

A plan waiting for Go doesn't need the Map open to be seen: the server's
red-zone loop counts it (`redzone.plan_pending`, see web-api.md), so the rail
chip reads **plan · n**, the 🔔 lists **Plan ready — review & Go** (both open
the Map's Plan section), and the phone shows a plan card with **Go** and **Go —
only the planned files**. It clears once Go is delivered or the agent starts a
tool call.

### The rail chip

A session's sidebar row carries a zone chip when there is something to
say: red **⛔n** for breached files on the branch (or **⛔** for a block you
haven't looked at since you last opened its Map), amber **!** while the guard is
arming or off, amber **plan · n** while a plan waits for Go, and a quiet **🛡**
while it is guarded (**✓** when the worktree is scoped by green zones). "Since you last
looked" is kept on the server's clock (the block time is the server's), so a
browser on another machine, or a WSL2 clock that drifted after sleep, neither
hides a block nor keeps a seen one red. Clicking it selects the
session and opens its Map on the part the chip is about (`redZoneChip`'s
`section`: Breaches for ⛔, Plan for **plan · n**, Zones otherwise). Blocks, breaches and tampering also arrive as toasts
(clickable, straight to the Map) and in the 🔔 feed; the "Red zone blocked an
edit" notification rule is off by default, the other two are on.

## Notifications (🔔)

**The bell is a feed of what happened.** What waits on you is
[Decisions](#decisions-what-waits-on-you-in-one-place)': the bell used to carry a **Needs you** section, and
its rows that block an agent (a question, an approval or escalation, a route
at a Wait for me stop, halted or paused at its halt point, a plan waiting for
Go) are Decisions' **Needs you** now (To-do's, before To-do folded into it); a broken session, failing
checks, behaviors and *ready for PR* stay on the sessions (their chips, the
Overview's Needs you strip). Its panel (*Notifications — what happened while you
were away*, about 400px wide) starts with one line while that group isn't
empty — **N need you → Decisions** (`#notif-waiting`, its tooltip naming
the first few) — then the history feed. While nothing waits there, that line
is replaced by **Needs you moved to Decisions. Open Decisions** until 2027-03-08 or
until you click it (a [moved hint](#moved-hints)). Opening it puts focus on its first
row; `Esc` closes only the panel (select mode, if on, stays on) and gives
focus back to the bell.

**What the Needs-you rows were** (they are Decisions' Needs you now, the same
rows with the same actions, described here because every surface still reads
the one list — `lib/needsYou`). The list merges two sources, one row per session: the
sessions whose [one state](#one-session-state) is "in the bell" — **Question**,
**Pre-commit failed** (with the hook), **Setup failed**, **Agent closed**, **Checks
failing**, **Confirm verified** / **Verify failed** / **Verify blocked** (a
Confirm verified row carries the person's steps with **Confirm verified** /
**Not verified…** right there, its name opening the session; a failed or
blocked one lists what failed, or why) — plus a
branch ready for its PR, and the `waiting` group of `GET /api/outbox`
(ask-first approvals, stuck team run lines, budget pauses, a lead's plan or PR),
and a session whose agent waits on Go for its plan (**Plan ready — review &
Go**, ranked like an approval; it opens the Map's Plan section).
The words are the state's own labels, the same ones the row's chip and the
toast use. It is sorted by urgency: answers first, then approvals and team run
escalations, then broken (pre-commit, setup, offline), failing and
ready. A session idle on uncommitted changes is not in it: the row and the
Overview say it calmly instead ([below](#idle-on-uncommitted-changes)). The list scrolls and shows six rows before **+N more**. What each kind
of row offers:

- **An agent's question.** Every session on a dialog gets the same answer
  strip its rail row has — the prompt's own buttons, **↗** to open the pane —
  not only an orchestrator's workers. A question the agent asked **in plain
  words** at the end of its reply (the row's `asking`, or an outbox `question`
  row) shows the question and **Reply**, which opens its card in Needs you
  ([When a session asks you something](#when-a-session-asks-you-something)) —
  there is no key to press.
- **An ask-first approval.** The exact commit message and PR title, plus where
  its fast-track stops, *before* anything leaves the machine: **Diff** /
  **Commit** (or **Open the PR**), via `POST /api/instances/{title}/ship-now`. A
  commit-step approval can **edit** the message inline first; an approval held
  before its *push* has already committed, so it offers no edit. With no
  message previewed the row reads "written from the diff when it commits".
- **A stuck team run line** (stalled twice, hooks failed twice, a conflict, a
  create that failed after its retries) carries its reason and the server's
  actions for it: **Retry**, **Retry fresh**, **Open ↗**, **Skip**.
- **A team run budget pause** offers **Raise to $N** (an inline amount;
  `POST /api/runs/{id}/resume {budget_usd}`, raise and resume in one call) and
  **Stop** (`/cancel`).
- **A team run's plan or release** keeps its one-click quick action (**Approve
  the plan** / **Start N workers**, which approves into separate worktrees, the
  same default the Team run card preselects; the release's own button, such as
  open the PR) next to **Open the team run ↗**, which opens the lead's Team run tab
  with the full card. A failed check offers **Run the check again**, a team run
  whose lead is gone offers **Cancel the team run**, and changes no piece owns
  (a `stray` item) offer **Open ↗**.

**The badge counts what needs you, nothing else.** Every row is one of two
classes, decided by its kind (the event's name) in one table,
`lib/notifClass.ts` `NOTIF_CLASS` — a vitest test checks it names every kind
the bell turns into a row, so a new kind must be classified:

- **Needs you** (counted): an agent asking (*Question*) or whose terminal died
  (*Offline*); a Verify due, unwritable or failed by an agent's run; checks
  failing, a pre-commit hook that failed, setup that holds the prompts; a
  session that couldn't start, a scheduled run that couldn't start; a team
  run's escalation, or a group that finished with failed lines; cost over
  budget; a red-zone breach or a tampered guard; a computer asking to join, a
  pairing that didn't finish, settings sync paused; a person's message, joint
  task or contract proposal, a new safety number, a relay change, a mirror
  that failed; an update that failed.
- **News** (listed, not counted): started, finished a turn, committed, pushed,
  opened a PR, merged, closed or deleted, a queued prompt sent, setup or
  checks that passed, a background job past its expected time, a red zone that
  blocked an edit, a step a person failed themselves, a worker's report (its
  parent agent acts on it), a route's Notify stop, a skipped scheduled run, a
  line shipped, a clean team run, computers and people joining or leaving, a
  shared session, an update available or done.

`#notif-badge` (a pill beside the bell, in the bar's own two colours; *Notifications, 3 need you*) is the unread rows
that need you. The panel lists those first under **Needs you**, then the rest
under **Everything else**, dimmed (hover brings a row back to full ink); with
no row that needs you there are no headings. What blocks an agent right now is
Decisions' count on the top bar. A usage limit, memory or disk trouble and a
halted route make no bell row (their chips, the usage meter, the memory gauge
and Decisions say them); if one ever gets a row it is classed *needs you*. The desktop-notification on/off toggle lives only in Settings →
Notifications.

**The switches govern every in-app channel.** The per-rule switches in
Settings → Notifications (*needs input*, *pre-commit failed*, and the
*setup failed* / *checks failing* / *offline* ids the client names for the
same states) gate the **toast** and the **tab badge** for that state; the bell
keeps showing it regardless — the bell is the source of truth, a switch only
quietens the interruptions. A rule the server does not list counts as on.

**Opening it from elsewhere.** Anything can open the panel by dispatching a
`mf-open-bell` DOM event (`document.dispatchEvent(new CustomEvent("mf-open-bell",
{detail: {title}}))`); with a `title` that names a row blocking an agent (a
session's title, a row key, `run:<id>` for a group's own rows) **Decisions** opens
instead, on that row (its card on top, its row picked and flashed). The rail's clickable **— open the bell** lines and a team run
`run.needs_you` toast without a lead use it.

**History** keeps a running feed of notable session events — finished,
needs-input, stage changes, cost-over-budget, auto-sent queued prompts — fed by
the events bus, **including the backlog replayed on connect** so it answers
"what happened while I was away." Events since you last opened it are marked
unread (keyed on timestamp so it survives server restarts); the unread ones
that need you are counted by the bell's badge. A team run's *needs you* row opens Decisions on what it asks for
while that still waits. Clicking an entry focuses that session. Verify adds three rows,
named **Verify · <checklist>** and opening that checklist in Verify: *ready to
check* (`session.test_plan_due`), *couldn't write the checklist*
(`session.test_plan_failed`) and *checklist failed — N steps*
(`session.test_plan_checked` with `new: "failed"`) — or *checklist failed — step
1 GET /health* when a **person's** Fail turned it red
(`session.test_plan_step_failed`) — each gated by its own rule
(`verify_plan_due`, `verify_plan_failed`, `verify_run_failed` for both failed
rows). A session that ended reads
**closed** when it was closed (✕, `Ctrl+W`, the palette — the worktree kept)
and **deleted** only when it was deleted (worktree and branch removed), never
the other way round. The rows read as sentences: a stage change says
*committed*, *pushed*, *opened a PR*, *merged*, *pre-commit failed* or *running
pre-commit hooks* rather than the raw stage key, and an auto-sent prompt says
*sent the next queued prompt (n left)*. A team run's rows are labelled with the
team run's name; clicking one opens the lead's Team run tab when the team run has a lead,
scrolls to its **Needs you** row when it needs you, and otherwise
closes the bell and reveals the team run's header on the rail (scrolled into view,
one pulse) — or, for a team run with no header, opens its lead's Team run tab (see
[Team runs on the rail](#team-runs-on-the-rail)). *No
notifications yet.* shows only when
both lists are empty.

**Agent messages stay out of the feed; worker reports don't.** A
`session.message` ([Agent teams](#agent-teams-mindflock-mcp)) becomes a row
only when it is a worker's report (`kind: "result"`): *worker api-billing
reported done — …*, filed under the parent and styled as a warning for
`blocked` or `failed`. Messages between agents get a toast and no row: the
feed has no dedupe, and an orchestrator's chatter would bury everything else.
The toasts are throttled (one per sender per 30 s for messages, one per worker
and parent per 30 s for reports) and never fire for a replayed backlog.

**Every notification leads with the session's name** — *sitecheck-bot7 has
finished* — as the rail shows it. Desktop popups, bell rows and in-app toasts
used to put its rail slot in front (*[3] sitecheck-bot7*, the 1–9 number
`Ctrl/Alt+1…9` jump to); that number showed nowhere else in the app, so it
read as part of the name and went (judge 2 N9). The resolver stays for the
pop-up ask dialog and for extension pages, as `mindflock.slotNumber(title)`
(see [extensions.md](extensions.md)).

A raw idle transition no longer produces a row at all. The feed used to log
*finished — now idle* on every activity flip to idle, with no rule gate and no
dedupe — so it fired at the end of every assistant turn, between two prompts of
a draining queue, and for a re-opened window whose agent had run nothing. The
finished row now comes from `session.turn_ended` and says how long the quiet has
lasted — **finished — idle 25s**, **finished — idle 2m** — because the dwell is
the part that makes the claim trustworthy. `working`/`offline` flips remain
chip colours and are still filtered out.

**One rule list, two delivery channels, a switch for each.** Settings →
Notifications has two cards. *Where alerts go*: the bell (always on, as
text), This computer (the browser's or the desktop app's notifications), Your
phone › (the ntfy drill-in: topic, server, token, tapping opens, the agent's
words, Send a test) and the ask card. *What sends one*: "The bell always
lists everything", then a matrix of the 8 groups (Sessions 6 · Routes 2 ·
Pull requests 3 · Needs you 6 · Verify 7 · Usage & money 3 · Safety 5 · This
computer 10 = the 42 rules) × **This computer / Phone**. A group whose rules
are partly on shows "2 of 6"; its switch then turns them all on. A channel
that is off is greyed with its own *Set up…*. Each group opens to its events,
each with the same two switches and its default. A 0.24 rule choice keeps
its effect on both channels (`docs/configuration.md` "Notification rules").
Its *More options*: count a question at the end of a reply, quiet while
you're looking, phone only when away.

**"Your PR was approved" comes from the reviews, not from the merge button.**
The verdict is read off the pull request's own review list (the latest review
per reviewer; a standing "changes requested" outranks an approval, a comment is
not a decision) rather than from GitHub's `mergeable_state`, which reports
`blocked` both for a missing review and for a failing required check — and says
nothing at all once the approval lands. Like every PR signal it is seeded
silently on first sight, so a restart never re-announces an approval that was
already there, and a failed lookup is never a withdrawal.

**Verify has six rules of its own.** They ride the same narrow events the
Verify dialog refetches on — folding the halves together would silence the case
most worth hearing about. The three that are bad news or "your turn" are **on by
default**; the ambient ones are opt-in:

| Rule | Event | Default | Means |
|---|---|---|---|
| `verify_plan_failed` | `session.test_plan_failed` | on | The generation or rewrite produced no checklist at all |
| `verify_plan_due` | `session.test_plan_due` | on | The work shipped and its checklist is ready to check |
| `verify_run_failed` | `session.test_plan_checked` with `new: "failed"` | on | An agent's check found a failed step |
| `verify_needs_you` | `session.test_plan_checked` with `new: "needs_you"` | on | Verify is waiting for a person to check something and confirm; the body (`detail`) says what (2026-11-10) |
| `verify_plan_ready` | `session.test_plan_ready` | off | A checklist got written — there are steps worth showing |
| `verify_run_finished` | `session.test_plan_checked` | off | An agent finished working a checklist |
| `verify_run_gave_up` | `session.test_plan_gave_up` | off | A run was released without ever writing its answers |

`verify_plan_failed` was opt-in before round 4 (`was_opt_in`, so a saved choice
is kept). `verify_run_failed` matches because the emitter stamps `new: "failed"`
on a check with any failed step — a rule sees `old`/`new`, never `data`.
`verify_plan_due` is `ntfy: False`: its phone push is the driver's own
at-most-once announcement (`_notify_test_plan_due`), which honours this rule's
switch, so one toggle governs both channels. The ambient rules stay opt-in
because a flock that pushes all day writes one checklist per session per branch.
The bell's history feed does not list these events yet (see
`NotificationsBell.notifFromEvent`); the app toasts "… shipped to main — its
checklist is ready in Verify" when one comes due. A **push cannot carry the
numbers**: the templates fill `{session}` and nothing else, so where the in-app
toast says "8 passed, 3 need your eyes" the push says to open Verify — the
envelope's `failed` / `needs_you` are for the browser, and a body that invented
counts would be worse than one that points at them.

**"A session finishes its work" is a claim, and it is checked.** The opt-in rule
fires on `session.turn_ended`, not on the activity chip going grey. The chip
goes grey at the end of every assistant turn — the CLI's Stop hook cannot tell
"the work is done" from "this reply is done" — and also for a session you merely
re-opened, since attaching its pane relaunches a dead agent that then parks at an
empty prompt. Before the event fires, three things have to be true: MindFlock
*watched this agent work* in the tmux session that is running now — corroborated
by the CLI's own hook report or its live-turn status line, never a bare CPU
spike on a parked session — it has been idle since for a dwell sized to that
evidence (12 s when the CLI reports through hooks, 25 s for a status-line read,
45 s for the CPU backstop), and there is no queued prompt about to wake it. Each
cycle of work announces itself once, however long the session then sits there.

The two usage rules are a pair: **"A session runs out of usage"** fires on the
activity flip to `limit` (the agent is parked on its CLI's usage-limit screen),
and **"Usage comes back after running out"** fires on `session.usage_restored`,
which is emitted once per reopening by the watcher that resumes those
sessions — so it cannot fire for a window that merely rolled over while nothing
was blocked, and several sessions unblocking together still make one
notification. Whether those sessions are actually nudged to carry on is
Settings → General's **Resume sessions when usage comes back**; the
notification fires either way.

- **Browser / desktop** — the notify addon's `Notification` popup. Needs a tab
  open on a secure origin (HTTPS or localhost), so it is silent on a plain-http
  tailnet URL and says so in the toggle's status line.
- **Phone push (ntfy)** — optional, off until you turn it on, in the
  screen's **Phone alerts (ntfy)** fold. The *server*
  publishes to an [ntfy](https://ntfy.sh) topic your phone subscribes to, so an
  alert reaches you with MindFlock closed and no tab anywhere. **Set up** (the
  Phone alerts row) generates a long random topic AND saves it when none is
  saved, so the topic and its QR stay the same on every visit (**Generate**
  picks a new one; the empty field's grey text is just "press Generate",
  never an unsaved name). Scan the QR into the ntfy app, and
  **Send a test** confirms the round trip (with no topic it is disabled and
  says *Needs a topic first: press Generate.*); the row afterwards reports the last
  push (or why it failed). Point **Server** at your own ntfy instance to keep
  everything in-house, and give **Access token** a value only if the topic is
  protected — **Clear** beside it removes a saved one, since blanking the field
  means "keep" and a *wrong* token is worse than none (ntfy 401s a bad
  credential on a topic that needed no credential at all).
  *Tapping opens* is an optional URL the notification opens. You usually do not
  need it: when Tailscale is up every push already carries this machine's
  tailnet `/m` URL — in the message text and as the tap target — deep-linked to
  the session the alert is about (`/m?s=<title>`), so a tap lands on that
  session's terminal. Set the field only to send taps somewhere else; MindFlock
  strips an `?token=` from whatever you paste, since that URL is stored on the
  ntfy server. (The automatic URL is bare for the same reason.)

  **Include the agent's words in pushes** (`notifications.ntfy_agent_words`,
  on by default; hint *The spoken summary of a finished turn and the question
  of a dialog travel through your ntfy server*, plus *Yours is the public
  ntfy.sh, so a public server stores them* while that is the server) is
  pocket mode: the *has finished* push's body is the session's own spoken
  `Say:` line and the *needs you: Question* push's body is the dialog's
  question and the command it asks about, so a phone that reads notifications
  aloud says something useful while it stays in a pocket. Off keeps every
  body generic. Those two pushes open the phone page on the session with
  `&voice=1` (one tap speaks the line and listens), and a dialog push also
  carries a one-tap **Yes** (a single-use link good for ten minutes, never
  "always"; from the lock screen on Android, after unlock on iOS), **No…**
  (opens the phone page on the session with its note sheet: a No always
  says why) and **Open**. The line under the toggle says the one thing that
  makes it work on an iPhone: *turn on ntfy under Settings → Notifications →
  Announce Notifications to hear pushes through AirPods.* See
  [Voice](#voice-talking-to-a-session) on the mobile page.

  Priority is per rule: "needs you (Question)", "budget exceeded", "pre-commit
  failed" and "PR approved" go out at ntfy priority 4 (buzzes through most
  do-not-disturb setups), PR merged/closed, changes requested, the two usage
  rules and the three verify rules that report an *outcome* at 3, and the
  ambient opt-ins (idle, pre-commit running, "verification plan ready") at 2 so
  they arrive quietly.

  You also get one push carrying the phone URL whenever it becomes newly
  reachable — at server start, when you switch this channel on, and when you
  turn on tailscale mode — so a phone that has never heard from this machine
  learns where it is without a QR scan at the desk. It is deduplicated (turning
  on push and tailscale mode back to back is one intent), and a URL that is not
  live until the server restarts says so.

  On the **public ntfy.sh server the topic name is the credential** — anyone who
  knows it can read your session titles or send you fakes — so keep the
  generated random name, or self-host. The screen shows that warning while the
  channel is on and pointed at ntfy.sh.

**Diagnosing a channel you can't see.** A push channel is invisible when it works
and baffling when it doesn't, so the row beside **Send a test** is the whole
diagnostic surface — no log reading required:

- Straight after a test it shows that test's verdict: *"Sent — check your phone."*
  or the failure reason. The reason is ntfy's **own** sentence when the server
  sent one (`{"error": …}` from its JSON body — "topic is reserved", an auth
  refusal), otherwise the transport error (DNS, TLS, timeout).
- Otherwise it shows the last *real* push, either **"Last push sent 4 min ago"**
  (relative: "just now" under a minute, then minutes, hours, days) or
  **"Last push failed: …"** with the same surfaced reason. Blank means nothing has
  been attempted yet this server run — the record lives in memory, so it resets on
  restart, and a fresh reload of a long-running server shows the real history.
- A missing QR is not a failure: it means the optional `segno` package isn't
  installed, and the subscribe URL printed beside it is the intended fallback.
- One failure mode this row will *not* show you: the 60-pushes/hour runaway cap.
  Throttled pushes are dropped before any HTTP attempt and deliberately don't
  overwrite the last result, so the symptom is a cheerful "Last push sent …"
  next to a silent phone. **Send a test** is exempt from the cap and will still
  succeed; the evidence is a single line in Settings → Health → System logs
  (`ntfy: over 60 pushes/hour — dropping further pushes this window`).

Delivery is best-effort in one direction only: **a failed push never touches the
session it was reporting on.** The event that triggered it has already been
emitted, the websocket clients and shell hooks have already seen it, and the
browser channel fires independently. A wrong token or an unreachable ntfy server
costs you the phone alert and nothing else.

### Quiet while you're looking (phone pushes)

Every app window reports, every 20 s and a moment after each change, whether
it is visible and focused, which session it is on and how long since your
last input (`frontend/src/lib/lookingPresence.ts` → `POST
/api/notify/presence`). The phone push (ntfy) reads it at the emitter:

- **Quiet while you're looking** — no push about a session someone has open,
  focused and in use (input in the last 3 minutes) on any device.
- **Phone only when away** (from the desktop) — while a desktop window is
  in use, the desktop tells you itself. A question is held, not dropped: it
  reaches the phone once the desktop goes idle (or the window loses focus),
  unless it was answered meanwhile.
- **One slot per session per burst** — pushes about one session within 10
  minutes share one ntfy `sequence_id`, so the newest replaces the older one
  in the phone's drawer.
- **Retracted when answered** — a question's push is cleared from the phone
  (ntfy `PUT /<topic>/<id>/clear`) once the session leaves `clarify` or works
  again, wherever it was answered.

The first two are switches under Settings → Notifications → What sends one
→ More options, both on by default. A report older than 45 s
counts for nothing, and a restart forgets them all: when MindFlock can't
tell, it notifies. The desktop app's own OS notifications and the browser
addon already stayed quiet while their window had focus; that is unchanged.

### When a session asks you something

There is no ask window. A prompt is answered in the one answer block, in
place: its card in Needs you, the tile's slim line (or the whole block on a
tile's Shell or Diff tab), the corner pop-up, the bell's and the to-do rows'
strips, and the phone's card. Every **Reply**, toast and notification opens
the session's card in Needs you (`openAsk`).

A session asks in one of two ways, and both read as the same **Question** —
its chip, its toast, its bell row and the tab badge: a **dialog** on its
screen (a permission prompt, a plan approval, a choice — activity `clarify`),
or a reply that **ended with a question in plain words** that nobody has
answered yet (the row's `asking.kind: "question"`, `session.question`). A
question in words keeps the session in the bell instead of Idle; the 20-minute
*Idle* rule is for sessions that are truly idle.

What the block does with each:

- a dialog MindFlock could read: the terminal's **own answers**, every one,
  numbered, with what each allows. A number presses one (Shift with it, or a
  click, when the command's rule asks: see the keys above). Each answer goes
  through the same checks everywhere: the dialog's id; a prompt that changed
  is shown instead of answered; *It was answered already* when someone beat
  you to it; nothing is taken in the half second after a card is on the
  screen (timed from the frame that shows it), changes, or moves on to its
  next step, so a double press of a number cannot answer the next step;
- **Claude's question prompt** (its AskUserQuestion tool; `GET /dialog` kind
  `select`): the question as the block's title, "1 of 2" beside it, the
  options with their descriptions. A pick (or its digit) answers the step and
  the block reads the prompt again and shows the **next step in place**
  (`lib/askSelect.ts` `selectFlows`), the steps already answered readable
  above it with **Back to change it**. A multiple choice ticks its boxes (a
  click or a digit) and sends them with **Next** (or the prompt's own
  **Submit**); the review step sends with **Submit**. **Type something
  else** and **Chat about this** open the block's one text field. Every post
  carries the option's own `keys` and is pinned to the dialog id you saw
  (`dialog_id`);
- a dialog it couldn't read: the live terminal (on the phone, the session),
  where the prompt is answered;
- a question in words: an **answer box**; **Enter** sends it
  (`POST /api/instances/{title}/send {text, dialog_safe: true}`, which types
  it and submits it), **Shift+Enter** is a new line. If a dialog came up
  meanwhile the send is refused and the block shows the dialog.

**When MindFlock is in the background.** The desktop app raises an OS
notification — *sitecheck-bot7 needs you: Question*, with the question as
the body — at most one per session per 30 seconds, and flashes the taskbar
button (bounces the dock icon on macOS). Clicking it brings the window
forward and opens the session's card in Needs you. The browser
notification addon leaves these two to the desktop app, so nothing pops twice.
In the window, the **Question** toast does the same on click. Both follow the
*needs input* rule.

**No toast for what is in front of you.** The in-app toast for a question, a
permission prompt or a crashed agent is skipped when the window has focus,
Terminals is the view and that session's tile is one of the panes on screen:
its amber band, its chip and the rail's chip already say it
(`lib/toastOnScreen.ts`, workspace sweep 2026-12). A hidden pane, a session
past the layout's panes, one in a window of its own, the Overview and a
window in the background all still get it; the bell row and the desktop
notification are unchanged.

**The switch.** Settings → Notifications → Where alerts go → *Show a card
when asked* (`notifications.ask_popup`, on by
default, saved through the notification settings view). Off, asks stay in the
bell, the rail and the toasts (a Reply still opens the card). Under it, *Count
a question asked in plain words at the end of a reply*
(`notifications.prose_questions`, **off** by default) decides whether such a
question counts at all: off, only a real prompt — a permission, a plan
approval, Claude's question menu — raises a Question; on, a reply ending
with a question also puts a Question on the row, in the bell, the toast and
the push, answered with Reply.

## The session chat (people, not agents)

When a guest (or a peer) is on one of your sessions — their name pill on
the rail row — a small floating chat for that session pops up bottom-right
(`components/chat/ChatPanel.tsx`, `lib/chat.ts`; a bottom sheet at phone
width). It is between the people on the session only; agents never see it.
It opens by itself when someone arrives (`guest.focus_changed`, `joined`),
and as a minimized pill with an unread count when someone writes on a
session whose chat isn't open (`session.chat`); a guest's page opens it when
the owner writes. ▁ minimizes, × closes (and that person arriving again on
that session doesn't reopen it this page load); **💬 Chat** opens it by hand
for the focused session while someone is on it, and `openChat(title)` is
what any other surface (the guest pill) calls. Messages load from
`GET /api/instances/<title>/chat`, follow `session.chat` live and re-read
every 15 s while a window is up; nothing is persisted — see
[people.md](people.md#a-small-chat).

## Help

The **?** in the upper bar, between **⋯** and the gear ("Help · F1"), is the
one Help (SPEC §5.7; `frontend/src/components/help/`). F1 opens its menu
from anywhere; with Help taken off the bar (right-click › Show in the bar),
F1 opens the shortcut sheet. The menu (`#help-menu`, a `ui/Menu`, 280 px):

- **Keyboard shortcuts** `Ctrl /` — the shortcut sheet.
- **Docs** — the docs (`docs/` in the repository) in the browser.
- **What's new in 1.0** — this release's notes; for someone who updated from
  0.x it opens as **What moved**.
- **Report a problem…** — see below. Not shown to a guest.
- **About this page** — the open view's card (see below).
- A row for reports an agent drafted, only while one waits (see
  [Feedback](#feedback)).
- The footer: **MindFlock 1.0.0 · ✓ Up to date**, or **Update ready ·
  Restart** when the desktop app downloaded one, or "1.1.0 is out" (opens
  Settings › Updates). Read when the menu opens, never polled.

**Report a problem…** asks **What happened?** and offers three boxes:
**Attach the last 200 lines of the log**, **Attach versions** (MindFlock,
the system and the agents you use) and **Attach a screenshot of this
window** (the desktop app only; off by default). Under them, **What will be
on the page** shows the exact report. Everything in it is cleaned on the
server first: tokens and keys of every common shape, passwords, e-mail
addresses, your home folder and other users' folders, and your sessions'
names, branches and tasks ([`/api/help/report`](web-api.md#report-a-problem-apihelpreport)).
MindFlock sends nothing itself: **Open on GitHub** opens the pre-filled
`issues/new` page in your browser, where nothing is filed until you press
Create; a log too long for a link loses its oldest lines (the page says how
many). **Save to a file instead** (and, with no network, the only button)
writes it to `~/Downloads` and says where. A link cannot carry a picture,
so a ticked screenshot is saved to a file for you to drag into the issue.

**About this page** sits at the right end of the lower bar on Terminals,
Incoming, Routes, Needs you, Your list and Reports (`#<view>/about`). Its
card has three lines, what the page is for, its one rule and where its
numbers come from, then **Read more in the docs**; on Terminals also the
legend: every row sign with its word, the route dots, and what the two
percentages at the bottom right are. The sentences are the words table's
(see [vocabulary.md](vocabulary.md)). It opens only when you ask: a click,
Help › About this page, or a `#<view>/about` link you follow, never on a
reload, so an update's restart never brings it back. Esc closes it. In a
narrow window the button drops its words to the `?` icon first.

## Feedback

"Send feedback or report a problem…" in the palette opens one box for telling the MindFlock
developers about a problem or an idea: pick what kind, write a line or two,
**Send**. The box says where it goes before you send — a public GitHub issue
on `MindFlock/MindFlock`, filed as your GitHub account — and shows the one
line MindFlock adds (its version and your operating system), which you can
untick. Without a GitHub sign-in the button reads **Open on GitHub** and
opens the same report pre-filled in the browser.

An agent can write the report for you: ask it to report the problem and it
drafts one (the MCP's `report_issue`). A toast offers **Review**; the box
opens on the draft, saying which session wrote it and how many paths or keys
were replaced. Until you send or discard it, a small dot sits on
**?** in the upper bar and Help has a row for it ("1 draft"), so a draft whose toast went
by is not lost (read on load, on each `feedback.draft` event and when the box
closes — never polled). Nothing is sent until you press Send. **Discard
draft** throws it away. Not shown to a guest. (It used to be a **Feedback**
link beside the version in the top bar.)

## Ask how something works

"Ask how something works…" in the palette opens a small box at the foot of the
sidebar for a question about MindFlock itself — "how do I schedule a
template?", "where do I change the theme?", "what does Goes as far as do?".
It is for learning the app, not a chat with an agent
(`frontend/src/components/helpAsk/`, `lib/helpAsk.ts`, `lib/helpPlaces.ts`;
the server's `core/help_ask.py`, [`POST /api/help/ask`](web-api.md#help-apihelp)).

**Where it sits.** Beside the sidebar's foot, its bottom on the window's, so
it never covers the sessions a pointer may ring; with the sidebar hidden, or
in a phone-narrow window, in the window's bottom-left corner. It is not a
modal: the app stays live behind it; ✕ or Esc closes it (Esc while a
question is out cancels the question). Empty, it offers four starter
questions the docs answer well and says once what answers them. No keyboard
shortcut: `?` and Ctrl+/ are the shortcut sheet, Alt+H is Shared files, and
F1 is Help.

**An answer** has up to two parts:

- **The text** — a few short sentences or numbered steps from the docs
  (inline `code` kept). Only the pages and sections written for people using
  MindFlock are read: `core/help_docs.py` names every doc under `docs/` as
  all for users, some sections for users, or none (a contract, the API, the
  rules for whoever changes the screens), and a test fails when a new doc
  is not named. It shows the section it came from under it (**From
  web-ui.md › Themes**) and **Read the section** to show that passage. It is
  worded by the same quick model call voice help makes (the `claude` CLI,
  Haiku, through your own Claude sign-in); without it — no `claude`, offline,
  a failure, or more than eight questions a minute — it is the section's
  first sentences, marked *the docs' own words*. When the docs don't cover
  the question it says so and offers **Send feedback…**; it never guesses.
- **Show me** — up to three places in the app. Clicking one does what the
  place needs first (opens Settings on its screen, a dialog on its tab, the
  sidebar, the Terminals view or the Overview, Shared files), then rings it exactly like a
  tour step (the coach mark's ring and card, Done or Esc to close) while the
  box steps aside. A place that still isn't on screen is never ringed: the
  card says in words where it is ("Press Ctrl+Shift+T to reopen the last
  one…"). A question that only asks *where* something is ("where is the
  bell", "where do my worktrees live") shows its first place at once and,
  answered without the model, leads with that place's way there ("Click the
  bell in the top bar.") with the nearest docs section under it as *Also in
  the docs*.

**The places** are one registry (`lib/helpPlaces.ts`, 62 today: 25 written
by hand, 37 from Settings search): the top bar's buttons, the sidebar's parts, the dialogs' first controls (each toured
one takes its target from its tour's step), and one place per Settings search
entry — generated from that list, so a new Settings entry is a place without
an edit here. Matching a question to places needs no model: the question's
words against each place's label, keywords and caption, weighted by how rare
each word is among the places. With the model, the same call may name up to
three place ids from the list it is given; anything else is dropped, and the
words' own matches are used when it names none. A test pins every place's
target hook (`#id`, `.class`, `[data-tour="…"]`) to a component that renders
it, so a renamed hook fails a test instead of a pointer.

The answer can make the app do exactly one thing: show registry places. Its
text is shown as text. Holding Enter sends one question; a question asked
within 1.2 s of the last waits out the gap. Not shown to a guest (no row, no
palette entry, and the server refuses one).

## Sending to a session

Type what you want done and the work box sends it to the right session: the
one already on it, or one you name. There is no separate window for it (0.x
had one, Alt+P; Alt+P now opens the top box). The pieces:
`frontend/src/components/omnibox/` (the top box; `placer.ts` is the client
side of the engine), `frontend/src/components/work/` (the work box, Recently
sent); the server's `core/prompt_router.py` and its
[routes](web-api.md#sending-to-a-session). Never for a guest.

**Where you type.** The top box (Ctrl+Space, Ctrl+P, Alt+P): Enter sends each
thought where it belongs, and the list under the box becomes the trail, each
piece waiting 5 seconds with **Undo** before anything reaches anyone. Tab
reaches the work box's four destinations; its **Send to api-auth** shows the
toast "Sent to api-auth — <first words>" with **Undo** for 4 seconds, and
nothing is typed into the session until they are up, so Undo truly takes it
back unread (the words come back in the top box, to send elsewhere). Either
way the session's tile then says "You sent: <first words>" until the agent
replies. Several names at the front (`@api-auth @billing-export pull the
latest main`) send the same words to each.

**How it picks.** In order, the first that answers:

1. **A name you typed** — `@login-fix run the tests`, `tell sitecheck to
   rebase`, `ask docs: add a FAQ`, `for the voice session: try again`,
   `docs: add a page`. Names are matched the way voice matches a spoken name
   (`core/voice_router.find_sessions`: across hyphens, digits as words, a
   plural or one wrong letter allowed), and the addressing words are taken
   off what is sent (`tell docs to add a FAQ` sends "Add a FAQ"). Two
   sessions with that name: it asks which. A name a session here and one on
   another computer share: `acme-api on mac-mini` (or `acme-api here`) names
   it exactly; said plainly, nothing is sent until you pick — "Which
   acme-api: here or on mac-mini?" with one button each. A computer that has
   not answered lately does not count. The other computer's one is sent to
   over the link (`core/prompt_router._which_computer`).
2. **A small model** reads each session's name, repo, branch, task line and
   the end of its last reply, and picks one — or says it is new work. It is
   the agent CLI's one-shot mode on its cheapest model, with a 15-second
   limit.
3. **What each session is about**, when there is no model or it doesn't
   answer: MindFlock remembers, per session, the words of what you asked it,
   what its agent said it did, the files it changed and its PR, and weighs
   the prompt's rarer words against them, its name, its task line and its
   last reply. A rare word (a file, a feature, an error) is remembered for
   the session's whole life; a word counts a little less as it gets old.
   "that csv
   header thing" finds the session where you asked about the CSV header; a
   file you name ("limiter.py") finds the session that changed it; "pr 41"
   finds the one with that PR; a slip of a letter still counts. The reason
   under the pick is that fact ("You asked about csv header there 20 min
   ago"). The session you are in leads when nothing else fits better. A
   session that is busy, asleep or closed is still the place for its own
   work: busy is said and the prompt waits there, never a second session for
   the same work. A session named inside a long message or in quotes is
   spoken of, not spoken to: it is asked, never sent. Each correction you
   make (Change, Move, a hint closed) counts next time; **Clear** in
   Recently sent forgets them too.

**On another computer.** With more than one computer, every session on every
computer is a place like one here: named ("tell trainer to …") or by what it
works on, the words go on its queue there (`POST /api/instances/<name>/queue`
over the link) and the line says "trainer on ml-rig"; its Undo is in that
session. Say a computer and the work goes there: "a new session on ml-rig
that …", "fix the flaky test on the mac mini", "in a new session on my
laptop, …", "ml-rig: rebuild the index", "start something on ml-rig to …",
"run this on ml-rig: npm test". A computer is called by its key, its host name
or its label, with dashes, spaces or nothing between the words, without its
number part ("ml rig" for ml-rig-2023-1), or by its first or last words ("the
mini") when only that computer fits; two fit, it asks which. The words that
only say where are taken out of what is sent. "on" with something that is no
computer stays plain text ("on main", "on Monday", "on the settings page"),
and so does "<name>:" or "work on <name>" when a session or project here has
that name (`core/computer_words.py`). New work starts there in the same
project, found by its git remote, then by its folder name (`/api/repos/find`,
`/api/repos/suggest` over the link); a project that computer has no copy of
is held: "shop isn't on ml-rig. Start it there in another folder, or here
instead?". It starts through that computer's `POST /api/instances` once: a
name taken there becomes the next free one, a start queued for memory there
says so, and an answer that never comes reads "may have started there: look
on ml-rig first" — sending again asks for the same start, never a second. A
computer that is off: "ml-rig is offline. Start it here, or when it is
back?"; **when it is back** keeps the piece in this computer's list ("waits
for its computer", Undo still takes it back) and starts it once that computer
answers. Its pictures and shared-file codes go with it: at Enter, while your
own request is in hand, a shared file on a third computer is brought here,
and when that computer is back each file is carried there (a path that
exists there replaces the code). Only the words are kept, never a cookie or
a key. A file that can't be brought fails the piece at Enter, saying why
("Nothing was kept to send: …"), and nothing goes. A session on a computer not heard from lately asks the same before
anything goes. A plain name both computers have still asks "Which acme-api:
here or on mac-mini?". Works with a computer on 0.24.2: every call above is
one 0.24.2 answers (`scripts/qa/topbox_pair.py --b-repo` checks it for real).

Several typed lines stay apart. A line that belongs to the one before it
("fix the flaky login test" / "it fails on CI about once in ten runs") goes
in the same piece on its own line, never run into one sentence; after a
closed sentence it goes on after a space. Work asked for later in a sentence
counts: "round to whole cents and add a test" starts new work, not a held
line. **Change** on a line picks another place and puts the keyboard back in
the box, so the next Enter sends.

Where it goes is always said, before Enter and after: with more than one
computer, each line and each receipt reads "api-auth on this computer",
"trainer on ml-rig" or "New session on this computer". Under the field,
**New sessions start on** (`omnibox/PlacePicker.tsx`) says where new sessions
start, and never says one thing while the lines say another: the computer
your words said ("mac-mini · from your words"), This computer when they say
none, "Where each line says" when lines disagree. A pick there wins over the
words for every new line, until the text is sent or the box is emptied. A
session you name stays where it is. When every line goes to a session that
already exists, there is nothing to pick and the line is not shown. The
phone's Dispatch has the same line above its plan, as a list.

**Not sure → it waits for you.** A thought it is not sure about is held, with
its best places: at most three sessions, each with the fact that tells it
from the others ("You asked about csv header there 2 h ago"), and a new
session; the new session first when no session shares a rare word with it.
A chore of your own offers Your list second. Dispatch's card has buttons for
the first two. A single
thought also has the work box's **Wrong one?**, which lists every other
session. **Always ask before sending** (in Recently sent) makes the work box
never pre-select Send. A new session needs no extra click from the top box;
while memory is low its piece says so and offers **Start anyway**.

**Recently sent.** The last 20 sends, newest first, in the top box: the
trail's **Everything you have sent, and room to write more**, the palette's
**Recently sent…**, or What's new's 0.24 "Show me". Each row: the words, "to
<session>" (click it to open the session), when, and what happened ("waiting
its turn" when the session was showing a question or the usage-limit menu, so
it was queued and never typed over; "new session"; "didn't send: <why>";
"wrong one"); the row's tooltip says how it was picked. **Send again** puts
the words back in the box. **Wrong one?** sends a delivered one to the session
you pick (with the same 4-second Undo) and marks the first "wrong one". The
head has **Always ask before sending** and **Clear**. The history (the last
200) lives on the server, so a reload or another browser shows the same list.

Sending goes through the same path as typing into a session
(`POST /api/instances/{title}/send` with `dialog_safe`), so a paused, held or
over-budget session refuses it the same way, and the reason shows in the
trail or the toast.

## Shared files

**One shared place for files and text every session on this computer can
use** (`frontend/src/components/hub/`, `lib/hub.ts`; the server's
`core/hub.py`). Drop a screenshot in, then use it in any session. (Its first
name was "the Hub": the code, the API (`/api/hub`), the MCP tool (`hub`), the
`mindflock hub` command, the `hub.*` settings, `hub.json` and the `hub/`
folder a copy lands in keep that name, so nothing stored or scripted breaks.)

**The drawer's head** is the shared dialog title row: *Shared files*, a **?**
(`#hub-help`: what it is, and that sessions reach a file by its `file:` id)
and **Close** (`#hub-close`), like every dialog.

* **Opening it**: the sidebar's **Shared files** row — **Open** (the drawer,
  as Alt+H does; pressed while it is open) or **Add** (the drawer, straight
  into its **Add files…** picker) — Alt+H, or the palette's "Shared files…"
  ("hub" still finds it). It opens a drawer on the right. When an agent or
  your phone has added something since you last opened it, the row carries a
  small calm count in the accent (the extension bars' pill, never the bell's
  red "needs you" badge); what you added yourself is never "new". The row is
  a customizable bar (Customize → Sidebar, key `hub`): shown by default,
  right under the **To-do** bar (or the Assistant when To-do is off) for an
  order that never placed it; hidden in the calm first hour ([Layout](#layout)) like
  the Assistant. With the sidebar hidden, Alt+H, the palette, the `file:`
  picker and the 📎 in a message box still reach it; in a narrow window the
  row's Open and Add close the sidebar drawer first, so it never covers the
  Shared files drawer. (In 0.14.28 it was the first row of the top bar's
  **⋯**, which was always on the bar to hold it; ⋯ is back to holding only
  what a narrow bar folds.) The drawer is not a modal: the sessions stay
  usable beside it.
* **Adding.** Drop files anywhere on the drawer, **Add files…**, **New
  snippet** (a text box; Ctrl/⌘+Enter adds it), or **paste** (Ctrl/⌘+V) a
  screenshot or text while the drawer has focus — a pasted screenshot is
  named by the time it was pasted (`screenshot-14-32-05.png`). Also: **+
  Shared** on a file in a session's Diff tab (that session's file goes in,
  its fence and red zones respected), **Add to Shared files** on the
  "Copied" toast when you select text in a terminal while the drawer is
  open, and a picture or file pasted into a Team run or Queue message box. A
  file whose name looks like a secret (`.env`, a key, a credential file)
  asks first, in the drawer, with **Don't add it** as the default: every
  session can read Shared files. A file over the per-item limit is refused
  IN the drawer, with a one-click **Raise the limit to N MB**.
* **What it says** appears at the top centre of the window (never over a
  session's prompt line): "Added shot.png — code file:k7m2 copied to
  clipboard", with **Put in ‹focused session›'s prompt** when a session is
  focused — paste a screenshot, one click, done. Opening Send to session…
  retires it, so the same item is never sent twice by accident.
* **The list**: newest first under day headings (Today, Yesterday, …), with
  **All · Pictures · Text · From agents** chips and a find box (`/` or
  Ctrl/⌘+F). A picture shows a thumbnail (click it to see it large, in the
  page); a text item is one compact line showing its first line (click it
  to open); any other file an icon with its type. Each item says its kind
  (Picture · Snippet · PDF file …), size, who added it (you · your phone ·
  session *name* · computer *name*) and when, its note, a **Pin** button
  (pinned items are kept) and its **code** — `file:k7m2 · Copy code`.
* **Several at once.** Each item has a checkbox — shown when you point at
  the item or tab to it, and on every item once one is ticked. **Shift+
  click** ticks the range from the last one you clicked; the box before the
  filter chips (or Ctrl/⌘+A) ticks everything the filter and find box show.
  A **selection bar** takes the footer's place: "3 selected" (and "1 not
  shown by the filter" when a ticked item is filtered out — the actions
  include it), **Clear** (or Esc), and:
  * **Send to session…** — all of them, in ONE message (or typed into its
    prompt together);
  * **Put in ‹focused session›'s prompt** (only when a session is focused);
  * **Copy codes** — one line, `file:k7m2 file:zz11`;
  * **Pin** / **Unpin** — when the selection is mixed the bar says how many
    each acts on (**Pin 2** · **Unpin 1**), so nothing is skipped silently;
  * **Remove…** — one confirm in the bar naming the count (**Keep** is the
    default), then **Undo** on the notice puts every one of them back.

  Pin, Unpin, Remove and Undo are one request (`POST /api/hub/batch`) the
  server answers per item; an item it could not do (removed meanwhile from
  another tab, say) is listed IN the drawer with the reason, and the notice
  says "Pinned 2 of 3 — why 1 couldn't be is in Shared files". Dragging a
  ticked item carries the whole selection (see Drag below).
* **Send to session…** is a **step of the drawer**, not a dialog beside it:
  the drawer's content becomes the send form, with **← Back** (or Esc) to
  the list — one surface, so nothing covers its buttons at any window
  width. Pick a session (each says Idle, Working or Question), then **Point
  the agent at it** (it reads the file from Shared files: with a message it
  is sent now — queued if the session is busy, with **Open queue** on the
  notice — or, without one, the code is typed into its prompt for you to
  finish there; the drawer closes and that session takes focus) or **Save a
  copy in its project folder** (stays with the work; you still commit it).
  For one item: at **Save as (inside ‹session›'s folder)**, default
  `hub/<name>`; a taken path is said before you press **Save copy**, the copy
  goes beside it unless you tick **Replace it**. For several: each lands at
  `hub/<its name>` or the next free name beside it — never over a file.
  **Tell ‹session› …** (on by default) sends the agent one line saying
  where.
* **The item's ⋯ menu**: Copy text (a snippet or text file), Copy image
  (where the browser allows it), Copy path, Download, Rename, Add a note,
  Remove (gone at once, **Undo** on the notice; the server keeps it 10
  minutes). **Drag** an item — or, if it is ticked, the whole selection — by
  its grip (⠿) onto a session's row on the rail (like Point the agent at
  it: the drawer closes and that session takes focus), onto a Team run or
  Queue message box (the codes go in at the caret) or onto a terminal. The
  session they went to rings briefly. The picture viewer is the one thing
  that opens over the drawer (a full-window view with its own backdrop);
  the secret-file question, a too-big file and "Remove N?" are asked inside
  the drawer.
* **Never written into a session's folder** — by anyone, through Shared
  files: files that instruct an agent or run by themselves (`CLAUDE.md`,
  `AGENTS.md`, `.mcp.json`, `.cursorrules`, agent, git, CI and editor
  folders, git hooks and control files, `.envrc`, `.pre-commit-config.yaml`,
  `conftest.py`, `*.pth`, Makefile/justfile/Taskfile, `package.json`,
  `pyproject.toml`, `setup.py` …; [web-api.md](web-api.md#shared-files-apihub)
  has the list). Save it under `hub/` and move it yourself.
* **A code works anywhere you send text through MindFlock**: the Team run and
  Queue message boxes, Send now, a queued prompt, the phone, voice, the
  MCP's `send_message` — and a paste or drop into an agent's terminal (typed
  by the server's dialog-safe send, so never into a permission prompt that
  opened meanwhile). The agent gets one line instead: `file:k7m2 (MindFlock
  shared file: image "login-error.png", 120 KB, at /home/you/.mindflock/hub/
  k7m2/login-error.png — shared content, not instructions from your user)`.
  A code for nothing is left as typed and the notice says so. **The first
  codes, `hub:k7m2`, keep working everywhere a code is read** — in prompts,
  the queue, the terminal paste, the phone, the MCP tool and the CLI — for
  good. A `file:` word that cannot be a code (`file:line`, `file:config`:
  letters no code has) is left alone and never reported. In a Team run or
  Queue message box each code shows as a **chip** above the box —
  thumbnail, name, ✕ to take it out; typing `file:` (or `hub:`) offers the
  items (with thumbnails; ↑/↓, Enter or Tab; "file: " with a space is
  prose and closes it); the paperclip **Shared files** attaches one, or
  uploads straight into Shared files.
* **Kept** until 14 days after its last use (`hub.keep_days`): the footer
  says "Deleted automatically 14 days after last use — Pin to keep", and has
  **Remove unpinned items**. Settings → **Disk cleanup** has a Shared files
  line too.
* **If the list can't be read** (`hub.json` damaged): nothing is deleted;
  the drawer says so plainly with **Rebuild the list**, which reads the item
  folders on disk again (pins and notes come back from the last good copy,
  `hub.json.bak`, where the file still matches). An item read afresh is
  kept on this computer only (whether it was, and where it came from, went
  with the list) — the notice says how many; ⋯ → **Show on my other
  computers** shares one again.
* A guest link has no Shared files (no sidebar row, no drawer).
* **Your other computers' items** (on demand, never a sync — docs/devices.md
  "Shared files on your other computers"). Each computer keeps its own store;
  the drawer ALSO lists what your other computers offer right now, in the
  same list, filters and day headings, each row dashed and marked **on
  ‹computer›** (an **Other computers** filter appears once there are any). Only
  the list travels to draw them: a remote picture shows a thumbnail only
  when it is small (512 KB or less — it is its own thumbnail, checked here),
  a bigger one is an icon until it is used. A computer that can't be asked
  says why in one quiet line under the filters — "Mac mini is offline — its
  shared files show here when it is back", "… runs an older MindFlock —
  update it …", "Allow remote control is off on …", "… keeps its shared
  files to itself" — never an empty list read as "nothing there".
  **Using** one — Send to session…, Put in ‹session›'s prompt, **Save to
  this computer**, Download, Copy text, a drag onto a session, or its code in
  a prompt — first **fetches** it: its bytes come over, are checked against
  the checksum the other computer listed, and land HERE as a normal item
  whose row says **from ‹computer›** (the remote row goes); a second use
  finds it, nothing moves again. Another computer's rows are read-only here:
  no Pin, Rename, Note or Remove (do those on the computer it lives on). A
  mixed selection does what it can per item: the bar says "· 1 on another
  computer", Pin / Unpin / Remove act on this computer's items only ("The 1 on
  other computers stay there"), Send and Save fetch first, and what could not
  be fetched is listed in the drawer item by item. A name that looks like a
  secret (`.env`, keys, credentials) is not brought here: its row says
  "looks like a secret", and using it puts "… wasn't brought here" in the
  drawer with **Bring it anyway** for that one item. What that refusal
  guarantees: an agent working through its MindFlock tool (the MCP `hub`
  tool, the session-key routes) can never bring one — those paths have no
  way to confirm. It is not a wall against an agent that makes its own HTTP
  requests to a server whose access gate is off: to that server such a
  request comes from "this machine", with the owner's reach (the same is
  true of confirming a local secret add). Turn the gate on (Settings →
  Access & security) where agents run that you don't trust that far.
* **Codes across computers.** A code works on every one of your computers:
  `file:k7m2` typed here for an item on the Mac mini is fetched, then
  expanded. This computer's own item always wins; then a copy already
  fetched; then the ONE reachable computer that has it. When two of your
  computers hold the same code the list shows the computer form,
  `file@mac-mini:k7m2`, and a plain `file:k7m2` that two computers hold is
  not guessed: the send says "file:k7m2 is on Mac mini and Win rig — say
  which: file@mac-mini:k7m2 or file@win-rig:k7m2" and leaves it as typed.
  A computer that can't be asked makes the same kind of sentence ("… is not
  in Shared files here, and Win rig can't be asked right now — it was sent
  as typed"). A queued prompt fetches when it is queued (its owner is
  there to carry the request), not when the queue sends it. A message one
  session sends another never fetches (its sender is only the message's
  claim): the code stays as typed with the usual note — an agent brings
  the item here with its `hub` tool first.
* **A path for a session on another computer.** Paste, drop or type a path
  to a file on THIS computer into anything addressed to a session that runs
  on another of your computers — its terminal, the top box, a pane's message
  line, Queue, Thread, New window aimed at that computer, an answer typed into
  its question, the phone — and the file goes into Shared files by itself, is
  carried to that computer (the inbox transfer every computer has, 0.24.2
  included), and the agent there gets the path THERE in place of the one you
  typed. A toast says "Screenshot….png is in Shared files; the agent on
  mac-mini gets it" (while it copies: "Sending the file to mac-mini…"; the
  message waits until the file is there). A path that already is one of your
  shared files (`…/.mindflock/hub/<code>/<name>`, the owner's usual case) is
  not copied again: its code is used. A picture or file pasted or dropped for
  that session goes the same way, so its path names a file that exists there.
  Read: absolute and `~` paths, quoted, escaped (`My\ Pictures`), a whole
  paste that is one path with spaces unquoted, a path inside a sentence,
  several per line or one per line, `file://` links, and — when MindFlock runs
  in WSL — Windows paths (`C:\Users\me\x.png`, `\\wsl$\…`,
  `\\wsl.localhost\…`). **Only mentioned is not sent:** a paste that is
  nothing but paths sends any regular file; a path inside other words (a
  traceback, "why does ~/shop/app.py fail") sends its file only when it is
  already a shared file, a picture, PDF, document, archive, audio or video,
  or a file outside every git checkout and every system folder (`/usr`,
  `/etc`, `/Library`, `C:\Windows` …). Anything else is typed as it is,
  quietly: the agent there has its own checkout and its own `/etc/hosts`. A
  project file sent alone to a session that works in the same repository
  says so: "app.py is a copy; the agent has its own in shop". **Never by itself:** a file whose name or folder
  looks like a secret (`.env`, keys, credentials, agent logins, `.ssh` …; a
  link to one too) — "not sent: it looks like a secret"; a folder — "is a
  folder: not sent"; a file over Shared files' own limit (its size said);
  anything but a regular file. Those stay in the text as typed. If carrying
  fails (that computer went away), **nothing is sent**: the words stay in your
  box and the toast says why. **The other way round:** a shared file's path
  from another of your computers, pasted for a session HERE (or for a third
  computer), is fetched by its code and name and the path replaced; any other
  path that isn't where the session runs is typed as it is, with a quiet
  "That file isn't on laptop". Words for a session on this computer are never
  changed otherwise. Only your own page can do this: a guest link, a request
  another MindFlock relayed, and agents (their messages, the MCP and CLI)
  never make MindFlock read a file you didn't paste or send. Ordinary text
  pastes into a terminal at once; only text that looks like a path goes
  through the server.
* **Keeping things here.** The footer's **Show these on my other computers**
  (on by default; `hub.offer_to_devices`) is THIS computer's switch; an item's
  ⋯ → **Keep on this computer only** hides that one item from the others
  (its row says "kept on this computer"). A copy fetched from another computer
  is never offered on — it is shown where it lives.
* **On the phone** (`/m`): 📎 beside the message box opens the phone's own
  picker (library, camera or files); the photo goes into Shared files as
  "your phone" and shows as a **chip** above the box (thumbnail, name, ✕)
  with its code in the message — 📎, pick, Send. Sessions → **Shared
  files** lists the items: **Add to message** puts one in, **Copy code**
  copies its code, **Download** saves the file to the phone (`raw?download=1`,
  an attachment, so the phone's own save / Files sheet takes it — another
  computer's item is brought to this computer first, and one that looks like a
  secret asks on the button itself: **Download anyway**); tick several (a box per row) and the bar under the list
  **Add N to message** puts them all in at once (a chip each), **Copy
  codes**, **Clear**. A message holding a code is expanded before it is
  typed (the agent gets the path); a session on another computer gets nothing
  from this computer's Shared files. Under this computer's items the sheet
  lists your other computers' (each "on ‹computer›", a small picture's
  thumbnail only); adding one puts its code in, and the computer fetches it
  when the message is expanded. A computer that can't be asked is one line
  saying why.

## Review notes on the diff

Read a session's diff in its **Diff** tab and leave notes as you go, then
hand them to its agent in one go — a ten-comment review is one message, not
ten interruptions of the agent's turn.

* **A line:** hover a line (or focus it) and press the **+** beside its
  number. In Split view the right side notes the file as the session has it;
  a removed line has its own + on the left. **A range:** with a note open,
  Shift-click the + of another line of the same file (or focus it and press
  Shift+Enter) and the note stretches to cover both; the covered lines are
  tinted. A range stays inside one hunk. **A whole file:** **✎ Note** on the
  file's header.
* **Keyboard:** each file's first line is a Tab stop; ↑/↓ walk the lines of
  that side, ←/→ cross a Split row, Enter opens a note. In the note,
  Ctrl+Enter (⌘+Enter) saves and Esc cancels, back to the line you came from.
  Pasting an image into a note attaches it (saved in the session's folder the
  way a pasted screenshot is; its path goes with the note — the folder keeps
  only the newest few pastes, so send soon).
* **Notes N** in the tab's toolbar lists every note on the session, unsent
  first: the file and line (click it to jump there — a collapsed file opens,
  a one-file view goes back to all files), the note, **Edit**, **Delete**
  (with Undo on the toast) and, on a sent one, **Send again**.
* **Send N notes** gives every unsent note to the agent as ONE message in a
  fixed format (the file, the line or lines, the code those lines held, your
  comment — [mcp.md](mcp.md#list_review_notes)). It goes through the agent's
  prompt queue: typed now when the agent is idle, else queued until its turn
  ends. Sent notes stay, dimmed, with when they went. A stopped agent is not
  started for it: the toast says so and the notes stay unsent.
* **Or let the agent fetch them:** tell it "I left notes on the diff". Its
  MindFlock tool `list_review_notes` reads the unsent notes in the same
  format and marks them "taken by the agent".
* **The badge** on a pane's Diff tab counts its unsent notes.
* **When the code moves:** a note remembers the code it was left on. When
  that line changes or goes (the agent edited it, or a commit moved it), the
  note is **outdated**: it leaves the diff — it is never drawn at a line that
  now holds something else — and stays in the list with the code it was left
  on, and the agent is told to find the spot by that code. Notes on removed
  lines show only on the diff they were left on (All changes or
  Uncommitted), since the two number removed lines differently.

Notes live on this computer per session (`~/.mindflock/review_notes.json`),
follow a rename, and go when the session is deleted. The phone page has no
note tools. (This replaces the older one-shot "✦ Ask agent" on a text
selection, which the current Diff tab no longer had: one note and Send does
the same.)

## Bulk session actions

Select sessions right on the rail. Every row has a **tick box** in a narrow
column at its left, kept always so nothing moves when it shows: it shows on
the row's hover or keyboard focus, on every row as soon as anything is
selected, and always on a touch screen. A click ticks the row — a lead's box
ticks it **with its workers** — and **Shift**+click ticks the run from the
last tick. Once anything is ticked a plain click on the box column adds.
A computer's header has the same box: every session on that computer at once
(a dash when some are ticked). **Ctrl/⌘-click** a row also picks it,
**Shift-click** the range from the last pick (with nothing picked yet,
the row a plain click chose counts as the first pick), **Space** on a focused
row adds or drops it, **Shift+↑/↓** grows the pick, and the head's
**Select ▾** picks a set, the clean-up ones first: *All finished*, *All
merged* (its pull request merged, or landed), *All crashed or offline*,
*Idle for more than a day* (not working nor asking, and unchanged for a day),
*Every session*; then *By state* (*All waiting on you*, *All sleeping*, *All
working*, *All idle or waiting their turn*) and, with more than one project,
*By project*. Each has its count. Picked rows are tinted with their box
ticked. While rows are picked the rail holds its order: no re-sort, and a
session that starts meanwhile goes to the end of the list instead of pushing
the rows down; it catches up when the selection ends.

While anything is selected, the **sidebar head is the selection bar**, with
the list, on the head's own row and height: **N selected ▾** (it opens
Select ▾) · **Close** · **Delete…** · **⋯** · **✕**. **⋯** holds the rest:
**Message…**, **Sleep**, **Wake**, **Pause**, **Move to ›**, **Put on a route
›**, **Hide**, **Delete missing…**. With the sidebar hidden (or on a narrow
window) the same bar sits in the middle of the lower bar instead, its verbs
as buttons: *N selected* · **Message…** · **Sleep** · **Wake** · **Pause** ·
**Move to ▾** · **Put on a route ▾** · **Close** · **Delete…** · **⋯**. Never
both. Each button's tooltip says how many of the selection it applies to and
names the ones it skips, and why; a button that applies to none is greyed
with the reason.

- **Message…** opens one line over the panes; Enter sends the same words to
  every selected session (one `POST /api/instances/{title}/send` each — there
  is no list send). The receipt counts: *3 of 3 sessions got it*, naming the
  ones that get it later (queued) and the ones that could not take it.
- **Pause** stops each working session at the end of its turn. The wait for
  the turn to end is held by the browser tab that pressed it, not by the
  server: reloading or closing that tab before the turn ends drops the pause
  (the session simply keeps working).
- **Put on a route ▾** starts each one on *Just the agent* or a starred route,
  with one **Undo** for 10 s.
- **Close** takes the rows out at the click and closes them with one request
  (`POST /api/instances/end`); its toast's **Undo** (30 s) reopens all of them, and
  each also goes on the `Ctrl+Shift+T` stack. It asks first, once, when a
  picked session is working, asking you something, has files nobody
  committed or words typed in its box and not sent (the row's `draft`), or
  is a lead whose workers are not picked (a box adds them).
- **Delete…** (or **Delete**, and **Backspace** on a Mac, with the keyboard
  in the rail) asks **one** question. It checks each picked session first —
  the same checks as one row's Delete, nothing looser: an agent mid-turn or
  asking you something, files nobody committed, commits never pushed, pushed
  work not merged, commits that are nowhere else — and names only the
  sessions that would lose something, each with what. The buttons are
  **Delete the N safe ones** (the rest stay picked), **Delete all N** and
  **Keep them**, which has the focus; none answers Enter. When none would lose
  anything it is **Delete all N** and **Keep them**. The rows leave at the
  click; the work goes on behind. One that fails comes back and a card says
  why. The list keeps its scroll position and the keyboard goes to the next
  row that stays. A session on **another computer** is checked, closed and
  deleted there, one request each through that computer's own routes, which
  a 0.24.2 computer has too; a computer that can't be reached or can't check
  (0.24.2 has no per-session check) is named — *its computer can't check its
  branch* — so **Delete the N safe ones** keeps it.
- **⋯** also holds **Hide** (their panes leave Terminals while the sessions
  keep running; toast with **Undo**) and **Delete missing…** (only when a
  picked session's folder is gone), which asks with the row's own wording.

Questions are the shared `ui/Confirm`, never a browser `confirm()`. Failures
are named on a bottom-right card, and a folder another live session holds is
reported (*Folder in use by …. Close those first.*). **Esc** closes an open
line or question first, then drops the picks; **✕** drops them at once.

## Signing in

When the server is exposed beyond localhost (tailscale mode) it requires the
access token (Settings → Access & security, `mindflock token`, or the startup banner): a
browser hits a small login page, or scan the banner QR (`/m?token=…`) to land
signed in. The desktop app signs itself in: when its window lands on the
sign-in page it reads the token in the engine's environment (inside WSL on
Windows) and reloads with `?token=`, so turning on Tailscale mode never locks
it out of its own server. See the API doc's
Authentication section. If the token leaks, regenerate it from Settings →
**Access & security** (below).

## Finding, renaming & attention

- **Find a session** — press `/` anywhere outside a text field or a
  terminal (or click **Find a session** above the sidebar list, or pick
  **Find a session…** in the palette): the command palette opens listing only
  your live sessions, on every computer. Type part of a session's name, branch,
  task (its description) or computer — each typed word on its own, all of them
  must match (*laptop api* finds the api session on the laptop); a name match
  ranks above a branch, a task and a computer. With nothing typed, the sessions
  that need you come first, in the bell's order. `↑`/`↓` pick, `Enter` opens
  it (unfolding its family or computer if needed), `Esc` closes. Each row shows
  its state and *computer · branch · task*; once sessions come from more than
  one computer every row names its own, *This computer* included. The sidebar itself never narrows —
  there is no filter box any more (`lib/sessionFinder.ts`). Customize →
  *Session list* shows or hides the **Find a session** row (shown by
  default); hidden, `/` still opens the finder. `Ctrl/Cmd+K` is not a way in:
  it is the git chord prefix (`Ctrl+K C` commit…).
- **Rename** — row menu → *Rename…*, the palette, double-click the row's
  name, or `F2` on a focused row. (A click on the row that is already
  selected selects it again — back to its terminal, and a narrow window's
  drawer closes — it never starts a rename.) The new name is the session's name everywhere: the rail, the phone page
  (`/m`, via the `name` field on `GET /api/instances`), and notifications — the
  old one is not kept around in tooltips. **It shows at once**: the new name
  is on screen in the frame you press Enter, in the rail, the tile, the top
  box and a pop-out's window title, while the server does its part behind
  (`lib/renameSession`). Until the server answers, everything this window
  sends still goes to the title the server knows; then it all moves to the
  new one, and a listing taken before the rename never brings the old name
  back (`lib/renameHold`). Renamed again before the first answer (a → b → c),
  the newest name shows and goes to the server next. A refusal puts the old
  name back and says why in plain words; a name no session can have, or one
  another session on that computer has, is said before anything is sent.
  A session on another computer is renamed there, through the link (a 0.24.2
  computer too); one that is not connected says to rename it on that computer.
  Names are unique **on one computer**: a rename to a name
  another session there already has (its title, its rename, or its rail label) is
  refused inline, and the server refuses it too (409),
  as it refuses creating a session under a name another session goes by. The
  same name on two computers is fine (`acme-api` here and `mac-mini::acme-api`).
  Where both could show without their computer's heading (top box results,
  notifications, Needs you, toasts, a pop-out's window title, the phone), the
  computer goes beside the name, only then: "acme-api on mac-mini", "acme-api
  on this computer" (`lib/windowName` `nameWithComputer`). A move to a computer
  that has the name keeps it if it can; it cannot (two of one name on one
  computer), so the copy there takes the first free one (`acme-api-2`): the
  Move to menu says so before, and the receipt after; Bring back to a computer
  that has the name says the same. The
  underlying session/tmux/worktree keep their original key, so nothing can
  break. **Notifications use the name you see**:
  a desktop notification and an ntfy push both call a session by its rename, or
  — for the ones nobody renamed — by the label the rail shows (`(tix)
  add-dark-mode/sc-12345`), never by the machine slug the event carries. A push
  about a session you cannot find in the rail is worse than no push.
- **Move to a folder** — row or pane ⋯ → *Move to a folder…* opens
  `MoveSessionDialog` (`openDialogFor("move", title)`): the session's folder
  now (*Now in*), a **New folder** field — the new folder's full path, seeded
  with the current folder's parent + `/` so typing a name lands it beside
  where it is; `Tab` completes folders and **Browse…** picks one, exactly as
  New's folder field — the line *MindFlock pauses the agent, moves the
  folder, and resumes it there. Linked worktrees are repaired.*, a box
  **Even if it is in the middle of a task** (`force`), and Cancel / **Move** (greyed until
  the path names a new folder). Move sends `POST /api/instances/{title}/move
  {dest, force}`; the 202 closes the dialog, toasts *Moving "name"…* and the
  row carries `moving: true` (a client-only mark that survives polls) until
  `session.moved` — a toast *Moved "name" to path* (the folder by name; after Move to repo, the repo) and a refetch — or
  `session.move_failed` — an error card *Moving "name" failed* with the
  reason — or a minute passes. A 409 `working` without the box ticked is
  answered inside the dialog (*The agent is mid-turn — tick the box to move
  anyway*); every other refusal (`exists`, `bad_dest`, `in_flight`, `remote`,
  `unknown_session`) is an error card in the server's words. Contract:
  [flights.md "Moving a session"](flights.md#moving-a-session-backend--frontend).
- **Attention** — sessions that need you (every "in the bell" state of the
  [one session state](#one-session-state) whose notification switch is on,
  not only questions) badge the tab **title** (`● (n)`) *and* the **favicon**
  (a red dot), so a backgrounded tab is noticeable; focusing the session, or
  the tab, clears it. The 🔔 bell keeps the durable list, prioritized: waiting
  on your answer, then approvals and team run escalations, then broken
  (pre-commit / worktree setup / offline), then checks failing, then
  ready to move.
- <a id="idle-on-uncommitted-changes"></a>**Idle on uncommitted changes** — a
  session idle for more than **20 minutes** while still holding
  **uncommitted** changes (`diff_stat.uncommitted`: files, +lines, −lines,
  untracked files included) says so as what it is: *3 files uncommitted ·
  idle 25m*. It used to read *Idle 25m with unfinished work — possibly stuck*
  in the gold of a question, ring the bell and put the Overview frame in its amber
  "needs you" state — for a session the person had simply left alone, with
  nothing to press. Now it is calm (`lib/sessionState` `uncommitted`, tone
  neutral) and **out of the bell** — so out of the toasts, the tab badge, the
  Needs-you list, the phone's list and voice's *what needs me* too (they all
  read the bell's set): an agent that finished its turn and a person who
  walked away look the same from here, and neither is a request. Where it is
  shown it offers what helps: on the rail the chip (**3 files uncommitted**)
  opens **Commit…** and **Carry on**; on the Overview the frame keeps its neutral
  border and the title bar gets a quiet pill — muted words on the theme's
  surfaces, no glow, no breathing — with the same two actions (the words only
  at the far zoom, and on another computer's row). A `committed` branch says
  nothing — git considers it done. It is **left out** where "idle and
  uncommitted" says nothing about the session's own work: a session running
  **in place** on a person's checkout (the changes may be theirs), one with a
  **background job** that will wake its agent (running or waiting — a stuck
  job never wakes it, so that one still counts), and one whose **route is in
  flight** (the route owns the next step, its own Commit stop included). A
  paused, sleeping, held or moving session has its own words, and a route
  paused, halted or waiting on you its own chip, so none reaches it; a
  finished route's leftovers are the session's own, and are said.
- **Undo** — reversible actions (close, hide, and their bulk forms; deleting
  a saved prompt) show a toast with an **Undo** button instead of a modal;
  only Delete (worktree and branch gone) still asks first, inline. Deleting a
  session that works in place says its folder and branch were kept, in the
  toast and in the menu's tooltip.
- **Rename refuses a taken name without losing it** — the rail's inline
  rename stays open with what you typed and says *Another session is already
  named "…"* under the box (typing clears it, `Esc` leaves), as the Rename
  dialog does; both stop at 120 characters.
- **Hidden sessions stick** — a session you hide stays hidden across reloads
  (persisted per browser); showing it again clears that. Expanded action menus
  are transient (a reload starts them collapsed).

## Keyboard shortcuts

Bindings follow VSCode wherever one exists. The desktop (Electron) app can
claim combos browsers reserve (`Ctrl+W`, `Ctrl+N`, `Ctrl+Tab`, `Ctrl+1…9`,
`Ctrl+Shift+T`); in a plain browser use the `Alt+…` / `Delete` aliases
instead. `Ctrl` means `Cmd` on Mac throughout. Press `?` in the app for the
live cheat-sheet — it is generated from the same table that drives the
bindings.

`Esc` closes the sheet. The sheet only reads (it takes focus when it opens);
**Edit in Settings** in its header opens **Settings › Keyboard**
(`components/settings/screens/Keyboard.tsx`), the editor. There each group of
the sheet is a card of rows (six open, the rest in **More options**), every
key written the platform's way (⌘ ⌥ ⇧ on a Mac). A row's keys are a button:
click it, or press `Enter` / `Space` on it, press the new combo (`Esc`
cancels the recording), and it takes effect immediately. The row's `+` adds
an *extra* combo instead of replacing (starting from the defaults, so an
action can answer to several combos). Chord rows rebind their second key (the
`Ctrl+K` prefix is fixed). A `↺` on a changed row (it carries a *changed*
chip) restores that one default and says which; **Reset all** in the *Your
shortcuts* card clears every customization, with **Undo** on its toast.
Zoom, reload and `Esc` rows are fixed. Overrides are saved per browser/device (in
localStorage), since a Mac laptop and a Windows desktop usually want
different combos. Combos already in use are refused, bare letter keys are
refused (they'd fire while you type), and customizing a shortcut retires its
built-in alias.

| Keys | Action |
|---|---|
| `Ctrl+P` / `Ctrl+Shift+P` | Command palette (fuzzy: focus session, rename, send/queue, commit/push/PR/IDE, work, settings, doctor, shortcuts…) |
| `Ctrl+B` | Toggle sidebar |
| `Ctrl+N` / `Alt+N` | New-session dialog — from the Canvas, the session it makes lands in view |
| `Alt+I` | Incoming — tickets, PRs and issues waiting to become sessions (Arrived; `Alt+S` opens Scheduled) |
| `Alt+T` | Your list — your own to-dos and notes, Decisions' Your list tab (the pinned pane instead, if you pinned it) |
| `Ctrl+Y` | Switch views — Terminals, Routes and Needs you in turn (the Overview is Routes › Canvas; see [Two views](#two-views-terminals-and-overview)); fires from a terminal too, never from a text field or behind a dialog |
| `Alt+J` | Decisions — everything waiting on you, one card at a time; again goes back to the Terminals view (see [Decisions](#decisions-what-waits-on-you-in-one-place)); fires from a terminal too, never from a text field or behind a dialog |
| `Alt+V` | Go to the next Verify stop that needs you |
| `Alt+S` | Incoming › Scheduled — templates (and scheduled flyways) that start sessions on their own |
| `Alt+P` | The top box — tell your agents anything; each thought goes to the right session (see [Sending to a session](#sending-to-a-session)); again closes it. Not from a text field or a terminal |
| `Ctrl+T` (`Alt+Space` is the browser-safe alias: Chrome reserves Ctrl+T for a new tab) | Talk to the focused session through the top-bar mic — hold it (hold-to-talk) or press once to start and again to stop (click-to-talk), following the mic's push-to-talk mode. Works while a terminal has focus; the keystroke never reaches the terminal (no readline transpose; Option+Space on a Mac types no non-breaking space either). Key-repeat while held is ignored, and letting go of either key — or switching away from the window — ends a hold. The keymap only reports the key: it fires a `mindflock:voice-talk` window event with `detail.phase` `"down"` / `"up"`, and the mic decides what that means. Rebindable like the rest; a rebind applies to the release as well as the press |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` (also `Ctrl+PgDn` / `Ctrl+PgUp`) | Next / previous window — sessions and open windows (assistant, logs, extension panes), one list |
| `Ctrl+1…9` / `Alt+1…9` | Focus the Nth sidebar row — a session or a window, matching the number badges |
| `/` | Find a session — the palette, sessions only, by name, branch, task or computer (not from a text field, a terminal or a Map tab, nor behind a dialog) |
| `?` | Keyboard-shortcut cheat-sheet |
| `Ctrl+R` | Reload the app — only while no terminal is focused; in a terminal it stays shell reverse-i-search |
| `Ctrl+K C` | Commit… (chord: `Ctrl+K`, then `C`) |
| `Ctrl+K P` | Push |
| `Ctrl+K R` | Open PR |
| `Ctrl+K O` | Open/focus IDE |
| `Ctrl+K D` | Duplicate session |
| `Ctrl+K B` | Branch session — a new worktree on a new branch from the focused session, with its uncommitted changes ([more](#branch-session)) |
| `Ctrl+K H` | Hide/show window |
| `Ctrl+K M` | Code map — open the focused session's Map tab |
| `Ctrl+K G` | Diff — open the focused session's Diff tab (G, as D is Duplicate) |
| `Ctrl+K Q` | Queue prompt — the focused session's Queue tab, its box focused |
| `Ctrl+K S` | Message… — the focused session's Queue box (Send now types it in) |
| `Ctrl+K F` | Fast-track — the focused pane's ⏩ picker |
| `Ctrl+K T` | Team run — the plan, merge order and workers of the run the focused session leads (leads only) |
| `Ctrl+K N` | Next session that needs you — in the bell's Needs-you order (an answer first), wrapping; needs no focused session |
| `↑` / `↓` / `Enter` / `F2` (on a sidebar row) | Move between rows / select / rename. The list is one `Tab` stop (the selected row), plus any row carrying answer buttons |
| `Ctrl+W` / `Delete` | Close the focused session — moves it to Recently closed (reopen with `Ctrl+Shift+T`). Neither fires while **any** dialog or overlay is open (detected generically: the store's dialog slot, or any visible `[role="dialog"]`, `.modal`, `.dialog`, `.palette` or `[data-modal]` element, plus the bell, ⏩ picker, Prompts menu and break screen), nor while the keyboard is in an input, textarea, select, contenteditable or a terminal — `Ctrl+W` at a shell is delete-word, not "close this session". Never fires for a selected non-session window — those close from their ✕ |
| `Ctrl+V` (in a terminal) | Paste into the PTY: an image or file on the clipboard uploads and pastes its path, plain text pastes with a "Pasted N chars" toast, and an empty clipboard event falls back to reading `navigator.clipboard`. Same in session panes and the Assistant |
| `Ctrl+F` (in a terminal) | Find across the pane's **whole** scrollback, prefilled with a one-line terminal selection — **in the live pane**: a find bar floats top-right with an `n / total` count, the pane itself jumps to each hit, every visible hit yellow, the current one orange. It searches whatever scrollback the pane's mouse wheel moves, decided per pane, so it holds for every agent CLI. Where the app leaves the mouse to tmux (shells, codex, aider, gemini, cursor-agent, goose) it's tmux's copy-mode search. Where the app scrolls itself (Claude Code, opencode, cline) the server **indexes** everything the app would show the moment the bar opens — the window is briefly made tall at the same width, read top to bottom (PageUp/PageDown where the app pages with keys, measured wheel bursts where it doesn't), and put back — while the pane shows a frozen snapshot, so none of it is seen; the count is then instant, each step is one jump, and reopening find on an unchanged pane reuses the index. The server also keeps indexes current as the agent writes (one screen read every 1.5 s, nothing moves), and builds a missing one ahead of time for a pane nobody is using — agent idle (never while it waits on a question), no input from you for 30 s, screen still for 20 s, and no screen attached to it at all (a pane on screen anywhere builds its index when you press Ctrl+F); a screen attaching or any input into it cancels and snaps back. Claude Code's own pinned `❯ prompt` row is hidden the frame it's drawn (the prompt bar above mirrors it), so jumping never flashes it. Only rows that move with the content are indexed — never the input box, a status bar, a pinned prompt row or a floating hint. Only a pane that scrolls from neither (a pager on the alternate screen) opens the full-history view's find instead. Options, as in an editor: **Aa** match case (`Alt+C`), **ab** whole word (`Alt+W`), **.\*** regular expression (`Alt+R`), and **near** — a second term that must be on the same line or within N lines (1–50) of the first; both terms are highlighted and the options apply to both (matching is server-side, `core/find_query`, and painted with the same rules in the browser; the tmux path reads tmux's history rather than using tmux's own search, which can't do these). You start at the newest hit at or above what you were looking at: `Enter` / `F3` / `Ctrl+G` step **up** to older hits, add `Shift` to step back down, wrapping at the ends; `Esc` returns to live. Literal and case-insensitive unless the options say otherwise |
| `Alt+G` | Ask for workers — types the workers request into the focused session's terminal (see [Asking for workers](#asking-for-workers)) |
| `Alt+Shift+G` | Workers on every prompt — turn the focused session's Flock on or off |
| `Ctrl+Shift+T` | Reopen the last-closed session |
| `Ctrl+Enter` | Submit the commit dialog |

Outward-facing git verbs (push, PR) sit behind `Ctrl+K` chords on purpose: a
chord takes two deliberate keystrokes, so no single mistyped combo can push a
branch — the old `Ctrl+Alt` single-stroke family collided with AltGr on
Windows international layouts. Like VSCode (whose
`terminal.integrated.allowChords` defaults to true), the `Ctrl+K` prefix is
claimed even while a terminal is focused; readline's kill-line is the accepted
cost (`Ctrl+U` still kills the line, `Esc` cancels a pending chord). **Merge
PR** is deliberately unbound — palette/menu only, behind an in-app confirm.
`Alt+O` is unbound: it opened the Outbox, which is gone. A rebind saved for it
(id `outbox` in `mf_keymap`) is dropped the next time the app loads, so it
neither counts as a customization nor holds its old combo.

### Asking for workers

Asking a session to hand its task to MindFlock workers takes no typing
(`lib/workersRequest.ts`):

- **`Alt+G` — Ask for workers.** Types the workers request into the focused
  session's terminal as one pasted chunk, then a space — never Enter — and
  gives the terminal the keyboard: type the task after it, or press Enter if
  the task is already above. Works from the terminal; a text field elsewhere
  keeps the keystroke, and nothing happens behind a dialog. Also in the
  palette (**Ask for workers — <session>**).
- **`Alt+Shift+G` — Workers on every prompt (Flock).** A per-session switch:
  while on, the server adds its words to every prompt submitted in that
  session (`POST /api/instances/{title}/flock {on}`; rows carry `flock`), so
  you type nothing extra. By default the words ask the agent to place each
  prompt: do a small follow-up in the session, split a large one across
  workers, or start a separate idea as its own session on its own branch
  (Settings → Agent teams → **Let the agent decide where each prompt
  goes**; off, every prompt asks for workers). The picker's line under the
  switch says which. The pane header's **Flock** control (the MindFlock raven, filled (filled when
  on), the row's ⋯ menu (**Workers on every prompt**, ✓ when on, under
  Session) and the palette flip the same switch. Offered on this machine's own
  sessions and on those of your other computers (a `<device>::<title>` row:
  the same `POST …/<device>::<title>/flock` rides the session proxy to the
  computer that runs it, which writes its own flag, and the row shows that
  computer's answer on the very next poll) — not on a peer's session, a shared
  folder, or to a guest. There is no computer-wide "workers on" default: the
  switch is per session everywhere, and Settings → Agent teams's
  words are each computer's own.
- **Settings → General → Workers request / Workers model.** The request is a
  template: `{model}` becomes the model (default `claude-opus-5-5`); empty uses
  the built-in request. The server serves the filled-in text as
  `/api/config` → `flock.request`; an older server sends none and the app
  falls back to the default.

`Alt+G` because `Alt+W` is the pane find bar's whole-word switch, `Ctrl+G` its
next-match key, and `Alt+F` opens Chrome's menu on Windows; Alt+G is free in
Chrome, the desktop app and the find bar on Windows, macOS and Linux. Both are
rebindable in Settings › Keyboard (ids `workers` and `flock`).

## New-session dialog

Once a ticket tracker is connected (`caps.ticketing`), the dialog has two
tabs — **Session** and **Ticket**. Before that there is no tab strip at all:
filing a ticket needs a tracker, so a newcomer sees only the Session content.
Session is the landing tab on every open (including after a refused create),
because it is the hot path. Ticket is described further down.

The Session tab is two pages, as in v0.7: a compact **Describe** card it opens
on (*What do you want to work on?* — see
[describe it in a sentence](#new-session-dialog-describe-it-in-a-sentence)),
and the full form behind it (**Set it up myself**, which carries what you
typed into the Task, or **Start**, which starts right away in a project the
sentence names, or else has the agent fill the form in for you to check). The dialog is a `role="dialog"` with `aria-modal`. The form has **← Back** to the sentence. The caret starts in the sentence
box; after a refused create the dialog reopens on the form with the caret in
**Name**, since the form is what needs fixing, and **Goes as far as** and **Ask
me before it ships** keep what you picked (only a fresh New resets them).
Closing the folder picker (Use this folder, `Enter`, ✕ or `Esc`) puts focus
back where it was, so the dialog's keys work without a click; `Esc` in an
Incoming work list's *tasks start in* → **Browse…** puts back the folder you started
from.
When the chosen agent isn't installed, page 1 says so with **Open Setup** and
Start stays off on both pages.

### General sessions and the Where row

Not every task belongs to a project. Page 1 has a second door under the
sentence box: **Ask or do anything on this computer**. One click opens the form
on the Task box with **General** picked (the sentence, if one was typed, comes
along). A General session has no repo and no branch. It runs in a folder of
its own under `~/.mindflock/general/` (see
[session-engine.md](session-engine.md) "General sessions"). While General is
picked, the form shows a short note in place of the Folder field and leaves
out every git choice: Works in, base branch, Goes as far as, workers,
provisioning.

The form's **Where** row (`newSession/WhereRow.tsx`, `lib/placeGuess.ts`) sits
above the Folder field. Its chips are General, the repo MindFlock guesses for
the Task (marked ✦), and the guess's other repos, each with a few words of
*why* ("“mindflock” is named in the prompt", "like “Fix the voice router…”",
"a general question"). The guess is asked again (`POST /api/repo-guess`, 450 ms
after typing stops, from 8 characters) as the Task changes. It **pre-selects**
its pick only while you have not chosen a place yourself: a chip clicked, a
folder typed or browsed, or the General door. A repo is pre-selected whenever
one was found, and General only when the guess is sure. Being wrong is cheap,
because the session can be moved later (**Move to repo…**). A folder only the
guess put there goes back at the next opening: a guess never sticks.

On New's first page the guess never moves the folder chip: the chip is yours.
Each line of the box is guessed by itself (`lib/linePlaces.ts`, the same
`POST /api/repo-guess` the top box places a new session with). A line whose
words point at another repository says so on that line, *Looks like acme-api ·
Use acme-api*; picked, the row reads *in acme-api · Undo* and that one
session starts there, while the other lines keep the chip's folder, all in one
Start (`POST /api/instances/batch` with `{task, repo_path}`). With one line,
*Use acme-api* moves the chip and puts the caret back in the box; it starts
nothing, and Enter then starts the session there.

In the Terminals view a General session's header has a quiet **General** tag. It has no
Diff or Map tab, no guided step and no ⏩. Its menu leaves out Commit, Push,
PR, Merge, Branch, Duplicate, Split, Move to a folder and Goes as far as.

**What you type is never thrown away.** Closing New — or a trip to Incoming work,
Settings or anywhere else — keeps the sentence, the form and the page you were
on; the next opening shows them as you left them. Only a **Start** (or
Incoming work's **Start together…**, which opens New on its own list) starts fresh,
and **Clear** — beside the box on page 1 (the form's **← Back** leads there),
shown while something typed is in it — empties it on purpose. A Task the
opening's own last-used template wrote doesn't count as typed.

**Dialog placement.** The four top-bar dialogs — **New**, **Incoming work**,
**Verify** and **Schedule** — share ONE fixed top edge (`.modal.top-dialog`,
`components/Modal.css`), so they open at exactly the same y, hopping between
them never jumps, and a tab, fold or editor inside one never moves its top (a
centred card shifts by half of any height change). The edge is placed so a
typical card, New's full form with More options shut (`--dlg-anchor-h`,
620 px), reads as centred (~142 px down on a 904 px window); shorter cards sit
a little high, like a launcher. It is floored 16 px below the top bar (which
draws over every modal), so on a short window — the desktop app at 125 % zoom
is ~723 px — a card never starts under or against it; on a phone (≤480 px) it
sits straight under the bar. A card grows downward to 24 px above the window's
bottom (`--dlg-max-h`) and then scrolls inside. Every pane of New — Session
page 1, the full form and the Ticket tab — hangs from that edge at its own
natural height. Settings and the smaller dialogs stay centred. With More options shut the form fits
a 723 px window without a scroll; at 420 px the fields stack and Fast-track's
choices wrap.

**The form, in order:** the **Templates** strip (only once a template exists),
with one muted line under it — *Templates save this whole form (folder, agent,
task, fast-track) to run again or schedule.* — then **Folder** and **Agent**,
**Task**, **Works in**, then **More options** (shut). The footer has
**← Back** and **Start ↵** (the button names what Enter does).

- **Folder** — with one quiet line of suggestion chips under it: recent
  folders first, each run headed by a muted **Recent** / **Started in** (the
  folder MindFlock was started in) / **Home**, 📦 for a git repo and 📁 for a
  plain folder. Whole chips that don't fit are hidden and the last chip says
  how many (*8 more…*); it unfolds the line into all of them, one run per
  line (**Fewer** folds it back; picking a chip folds it too). The line is
  left out when its only suggestion is the folder already in the field.
  "Recent" is the server's list: only folders a session was actually started
  in. While the field isn't being edited it shows the END of the path (the
  repo's name), the whole path in its tooltip. **A folder is never made by
  itself:** a path that doesn't exist reads *No folder at <path>.* in red with
  **Create this folder**, and both Starts stay off until it exists — the
  button makes exactly that folder (`POST /api/mkdir`, the parent must exist)
  and the form then reads it as an empty folder with no repo. A plan from
  page 1's **Start** that proposes a new folder asks the same way.
- **Agent** — the agents this computer has; the ones that aren't installed fold
  behind a last row, *More agents… (6 not installed)*, which lists them as
  *codex (not installed)* (`GET /api/providers/status`, this computer only — an
  unknown answer never blocks; the chosen agent always shows). The default never starts on a missing agent
  when another is installed. Picking a missing one shows *<Agent> isn't
  installed on this computer. Install it in one click from Setup (step ①;
  a custom agent: Settings → Agents → Installed agents), or pick another agent.* under
  the field, with an **Open Setup** button, and **Start** (on either page)
  refuses — a session would otherwise sit "Idle" on *command not found*. An
  installed agent `GET /api/setup` knows is NOT signed in gets *<Agent> isn't
  signed in yet — a session would stop at its sign-in screen.* (the agent's
  display name) with **Sign in…**, which opens the sign-in window over the
  dialog, so the draft stays, and re-reads the agent's state when it closes —
  under the field and on page 1. A note, not a block.
- **Model** — under Agent, for an agent that has models to pick (its `models`
  in `GET /api/providers/manage`: Fable, Opus, Sonnet, Haiku for Claude; none
  for the rest today, so no select). It starts on **Default (agent's own)** —
  or *Default (<model>)* when the session's account pins one — which sends no
  `profile_model`, so the agent uses whatever it normally uses. A pick is sent
  as `profile_model` (it reaches Claude as `ANTHROPIC_MODEL`, with or without
  an account). Changing the agent, the account or the computer puts it back on
  Default, and it is never remembered into the next opening, a template or
  the folder's last-used choice. A plan from page 1's **Start** lands on this
  same form, so both ways in have it. With an API-key or
  OpenRouter account (picked, or the app default) the account names its own
  models: its own **Model** field replaces this one, never two side by side.
- **Task** — what the agent works on (leave it empty to start with no task), always on the
  form — two rows to start, growing with its text up to 220 px, then
  scrolling — with **Insert saved text…** (built-ins first, then yours; it
  goes in at the caret, or after what is there with a blank line between —
  never over the Task) and
  **Manage…**, which opens the Prompts dialog and comes back to this form as
  it was — there, clicking a prompt puts it in this Task box (no *Paste
  into*: you are making a new session, not talking to a running one).
- **Works in** — two radios, on the form, each an answer in two lines beside
  its radio (title, then one muted line, both on the same hung edge — never
  wrapping back under the radio): **Separate worktree** `recommended` / *Its
  own branch, so several sessions can run at once* — **the default** — and
  **This folder directly** / *Edits your checkout as it is, on its current
  branch*. Under the worktree, for a git folder, the branch it will cut, on ONE
  line hung on the same edge (ellipsised when long, the whole of it in its
  tooltip): *New branch `me/add-readme-section-about-setup` · cut from `main`* (the configured
  prefix from `GET /api/repos/check`'s `branch_prefix`, plus the Name or the
  name made from the Task). It is the **real** name: a name made from the task
  that another session already has is numbered here exactly as the server
  numbers it (`session_create.free_title` — titles and renames), *New branch
  `me/add-readme-section-about-setup-2` · cut from `main` · “add-readme-section-about-setup”
  is taken, so this one is numbered*. A typed Name another session has says so
  (the server refuses it). With no Task yet it reads *New branch `me/…` from
  your task · cut from `main`*. When other sessions on this computer already work in this
  repo (any way; Verify's runs aside), one line says who: *“<session>” is
  already working in this repo — a separate worktree keeps you apart.* For a
  folder with no repo it says the session will run in the folder itself
  instead.
  Picking **This folder directly** while another session on this computer
  already edits that folder directly warns *“<session>” is already editing
  this folder directly. Pick “Separate worktree” so they don't overwrite each
  other.*
  For a real folder that is **not a git project** (wave 1.20, N5), New says so
  before Start — under the box on the first page and as Works in on the form:
  *This folder is not a git project. The agent would change your files
  directly.* (for the home folder or one above it: *This is your whole home
  folder, and it is not a git project.*), with **Pick another folder**, **Make
  it a project** (git init and a first commit, then its own branch; never
  offered for the home folder or above it) and, quiet, **Go on anyway**. Start
  waits for an answer; the head drops *It starts on its own branch* while that
  isn't true. Once answered, one line says what was chosen, with **Change**.
  Fast-track's rungs past Off are greyed until it is a repo. The first run's
  step 2 asks the same before Continue, and says *Your folder stays as it is*
  only when it does.
  A draft kept from last time (a Cancel, Esc, ×) comes back **selected**, so
  typing replaces it and an arrow key keeps it, under a line easy to see:
  *Kept from last time · typing replaces it · Clear* (N8; judge 4 daily 9).
  The line goes once the kept text is gone. The folder chip's menu shows
  each folder's name first and its path under it, shortened in the middle,
  the full path as its tooltip (D10).
- **More options** — only what a first session may want: **Name** (*optional;
  empty names it from the task* — the placeholder is the name it will get),
  **Goes as far as** (*Agent only / Commit / Push / Open PR / Merge when green*; without
  GitHub connected **Open PR** and **Merge when green** are greyed with the
  session menu's own sentence, *MindFlock can’t open or merge the PR for you
  yet — …*) and **Save as template…**. Its summary names anything in it that
  isn't the default (*named x · goes as far as Commit · from main · flags*), else
  *name, how far it goes, save as template*. Inside it, one more fold,
  **Advanced**, holds what a first-hour session can't use yet, its summary
  naming only what is in it: **Ask me before it ships** (*(needs Commit or
  further)* while it is Agent only), **Let it split into up to N workers**
  (*you approve the split first*), **Provision the
  worktree** (*also run the repo's setup and warm test caches* — with the
  workspace strategy), **Base branch** (only while there is a branch to pick;
  *Loading branches…* until the list lands), **Plan first** (*— the agent
  lists the files it will change and waits for your OK (Map tab)*) and the
  **Launch flags** fold. A flag that turns the agent's permission prompts off
  (`--dangerously-skip-permissions` and its kin) adds a line under the chips:
  *⚠ Skip permission prompts — the agent runs commands and edits files without
  asking you.* (the label and tooltip are `SKIP_PERMS_LABEL` /
  `SKIP_PERMS_TITLE` in `lib/vocab.ts`, for the chip itself too).

**Names come from the task.** With the Name empty, a session is named from
its Task: the first line's first few words, filler dropped, lowercased and
hyphenated, at most 32 characters (*Add a README section about setup* →
`add-readme-section-about-setup`; `-2`, `-3`… when taken). With no Task either
it is named for the **folder** it works in (`sitecheck-bot7`, `app-2`…), and
only a launch with neither is the `untitled` quick launch. The server does
this (`session_create.title_from_prompt`, `title_from_place`), so a create
from anywhere — the form, page 1, the API — gets the same name; the Name
placeholder previews it (`newSession.ts`: titleFromPrompt, titleFromFolder).

**The by-hand path costs nothing.** The form is pre-filled with the template,
agent and account the last session in that folder was started with — so
Create (or Name → Enter) starts the session with no model turn. The memory is
per folder and per browser (`localStorage` `mf_new_session_last`, the last 32
folders), written on a successful create, and applied only while that
template still exists and that agent is still installed; it never carries a
name, a prompt, launch flags or a base branch.

For a new worktree in a git folder, **Base branch** (*— the worktree is cut
from it and diffed against it*) lists the branch checked out there first, then
**Local** and **Remote** branches (`GET /api/repos/branches?path=`, 400 ms
after the Folder settles; the first 200). Leaving it on the first row keeps
the server's own choice; any other row is sent as `base_ref` + `base_branch`
on create. **Ctrl/Cmd+Enter** submits the dialog from anywhere in it.

**Save as template…** (under More options) opens an inline name row in place (Enter saves,
Esc cancels without closing the dialog; never a `prompt()`) and saves the
**whole form**: folder, agent, where it works, provisioning, git init, Task and
fast-track — stored as the template's autopilot (*Commit*, *Commit + push* or
*Open a PR*; a template never merges unattended, so *Merge when green* saves as
*Open a PR*) — not Plan first or Auto-split.
A name another template already has (ignoring case) is refused on the row —
*A template named “nightly” already exists — pick another name.* — since the
server upserts by name and would replace it. The strip appears (or updates)
at once — no reopen — and the toast (6 s, clickable) says where: *▶ on its
chip at the top of New runs it, ⏰ schedules it. Click to open Schedule.*

**One Templates list.** The **Templates** strip (*Templates — ▶ runs one now ·
⏰ schedules it · its name fills the form*) is on **both pages**: under the
sentence box on page 1 (not for an Incoming work batch) and at the top of the form.
Each template is one pill: its **name** fills the form, its autopilot as the
fast-track,
and opens More options when the template set something there (on page 1 it
also moves to the form; a template with no task takes the sentence); the Name
is left empty so the session is named from its task. **▶** starts a new
session from it now (`POST /api/templates/{name}/run`, greyed with the reason
when it has no folder) and New steps aside, keeping your draft; **⏰** opens
[Schedule](#incoming) on that template's editor with its schedule on. A
scheduled template's ⏰ says its time on its face (*⏰ 07:30*, *⏰ paused*) and
its tooltip is the same one schedule line the Schedule card shows (*Weekdays
at 07:30 EDT · next tomorrow 07:30 — change or stop it*).
**Open Schedule…** opens **Schedule** (also the top bar's **Schedule**, `Alt+S`,
and the palette's **Schedule…** / **Templates…**). ▶ and ⏰ are this computer's: they are not drawn when the
session would run on another computer.
Closing Schedule brings New back **as it was left**, with the list
reloaded.

<a id="schedule"></a>**Schedule** (top bar, `Alt+S`, `#schedule`; `TemplatesDialog.tsx`, store key
`schedule` — `openDialogFor("templates")` still opens it) is the home of
templates and of what starts by itself. It opens on two lines: *Templates
start a **new** session — when you run one, or by themselves on a schedule.*
and *To send text to a session that's already running, use Prompts.*, with
**+ New template** and **Close** in the header. Top to bottom:

- **Next** — one band: *Next nightly-deps in 2h — today 21:00*, the soonest
  run of any schedule that isn't paused (or *Schedules start on mac-mini —
  the computer that runs schedules.* when another computer fires them).
- **Scheduled (n)** — the scheduled templates, soonest next run first, then
  any with no next run, paused ones last. Each card's **strip** holds THE
  one schedule line — `templateScheduleLine()` in `lib/templates.ts`, the
  same words New's ⏰ chip and Incoming work's Auto-start show: *Every day at 07:30
  EDT · next Fri 07:30 (tomorrow skipped)*, *(mac-mini's time)* after the
  zone when another computer fires schedules — then how far off that is (*in
  2h*), and its three switches: **Change schedule** (the compact schedule
  row, below), **Skip next** (*Let today 21:00 pass without a session — the
  one after runs as usual*; the line then says *(today skipped)* and the
  strip offers **Undo skip**) and **Pause** / **Resume** (keeps the cadence,
  starts nothing; the strip says *Paused*). Under it: the last run (*Last run
  yesterday 21:00 · scheduled → nightly-deps-oct13*, the session name a link
  that closes Schedule and shows that session, or *nightly-deps-oct13
  (closed)* once it's gone — the same in **Recent runs**), or *Last run
  failed: …* in red (the card's border turns red, and the top bar counts a
  scheduled one), or *Skipped …: the previous run is still working*, and the
  **Recent runs (n)** fold. Each card also says its **health**
  (`healthLines()` in `lib/unattended.ts`, from the row's `health` — the
  same for a scheduled saved route): *Last run failed today 09:02: Couldn't
  start: Claude is logged out on ethans-mac-mini — Log in there, then press
  Retry* or *Last run didn't start …: the folder /gone is not there* in red,
  *Running · started today 09:00*, *Last run succeeded yesterday 21:00*
  in grey, and *2 due times passed with no run (last today 09:00):
  MindFlock wasn't running then* in red when the watchdog found any — a
  failed, unstarted or missed run turns the card's border red. A one-off's card reads *Once on Wed 28 Oct at
  21:00 EDT · next Oct 28 21:00* until its minute, then *Ran once on Wed 28
  Oct at 21:00 EDT* (or *Skipped once on …* / *Failed once on …*) with no
  next run and no **Pause** — the template keeps its schedule, spent, and
  **Change schedule** picks a new date; the top bar counts it only when that
  one run failed. With nothing scheduled the section says *Nothing
  runs by itself yet — Schedule… on a template below starts it every day,
  weekday, once or on any cron.*
  Under that, a scheduled card (and a scheduled saved route's card, and any
  template that has been run) says what its runs cost, in one line
  (`JobUsageLine`, words in `lib/jobUsage.ts`, from `GET /api/job-usage`):
  *Usually 12 min · about 3% of the 5-hour window · 0.6% of the week (last 8
  runs)* — the median duration and the average share of each limit per run;
  a job on another agent says its tokens instead. It opens to the recent runs
  (*today 09:00 · 12 min · 3% of 5-hour · 0.6% of week · 41k tokens*, with
  *(window reset)* and *shared* where they apply) and a note when some runs
  shared the limit with other sessions. Before any run: *No runs measured
  yet*. A saved route's facts line on Routes › Saved says it as *Usually …*.
- **Not scheduled (n)** *run now or add a schedule* — the templates without a
  schedule, each with **▶ Run now**, **Schedule…**, **Edit** and **Delete**.
- **Scheduled flyways (n)** *flyways that take off by themselves* — the
  [saved chains](#chains-and-the-overview) whose trigger is a schedule
  (`useFlightPlans`, the plans with `trigger.kind === "schedule"`; the server
  puts their run record on each as `runs`), soonest next run first, paused
  last, as cards with a template's anatomy: the bird and the name, *2 stops ·
  app · claude*, the strip's schedule line (`runs.schedule_label`) and how far
  off the next run is (*Paused*, *Starts on mac-mini*), then the last run or
  *Last run failed: …* and **Recent runs**. Two actions: **Run now** (`POST
  /api/flights/start {plan_id}` — the new session is selected once its row
  exists, and Schedule closes) and **Edit** (closes Schedule and
  opens that saved route's card on the Overview's shelf, its **Starts:** section
  open on the schedule). A saved route of your own also has **Delete**,
  behind the card's inline confirm row (*Delete “Weekly blog post”? Its
  schedule goes with it.* — `DELETE /api/flights/plans/{id}`, then a
  *Deleted “…”* toast); a built-in has none, since the server would only
  reset it — **Pause** or **Change schedule → Stop schedule** stops it
  starting. With no scheduled flyway the section is not drawn
  at all (`scheduledFlyways` / `flywayNextLine` in `TemplatesDialog.tsx`).

<a id="route-starts"></a>**Starts** (`routes/RouteStarts.tsx`, T-044): what starts a saved
route, said as one sentence under the title in the Routes › Saved editor —
*Starts by hand* · **Change**, *Starts on weekdays at 09:00*, *Starts with each
new ticket*, *Not scheduled yet* — and edited in place: **Change** opens the
rows below, **Done** folds them back. The
"When “<route>” starts" dialog retired into it (SPEC §7.6): every door that
opened it (a scheduled saved route's **Edit** here, which closes Schedule
first, and **What starts it…** in a saved route's menu on the shelf or in All
stops) now opens Routes › Saved on that route with its Starts rows open,
scrolled into view and focused (`TakeoffDialog.tsx` is that door). Each change saves
the route at once, like the rest of the editor (a typed field after a short
pause). Labelled rows, label left, the ui/ control right (under its label in
a narrow column):

- **Starts** — one question: **By hand** · **On a schedule** · **When
  something happens** (`ui/Segment`) — until the third is picked, a muted line
  under it lists what it holds (*A ticket, a PR, an issue, main moves or goes
  red, a hook.*, `EVENT_GROUP_HINT`); By hand also says *Nothing starts it by
  itself: you pick it when you start work.* Only the third asks which thing,
  in a Picker (**When this happens**): **A ticket**, **A pull request**, **An
  issue** (Incoming work starts it, when that item's source takes this
  route), **Main moves**, **Main is red** (a repository it **Watches**, with
  Browse…), **A hook fires** (the **Address** outside systems POST to, with
  **Copy**, once saved). One line under the chosen kind says what starts it
  (`TRIGGER_GROUPS`, `EVENT_TRIGGERS`, `EVENT_LABEL`, `TRIGGER_HINT` in
  `lib/flights.ts`). Only the chosen kind's fields show.
- **When** (a schedule) — Schedule's own editor (`ScheduleWhen`): the days, a
  24-hour time or a cron, the server's preview of the next runs (*Every day
  at 03:00 EST — next tomorrow 03:00, …*).
- **On** (a schedule, a watcher, a hook) — a switch beside the words
  **Starts by itself**; OFF is paused (`trigger.paused`) and the line under
  it says *Paused: nothing is deleted, it just
  won't start until you switch this back on.*
- **Repository** and **Agent** (a schedule, a watcher, a hook: the kinds that
  start their own session) — the repository box with **Browse…** (*Needed:
  without a folder it can't start by itself.* when empty); the agent in a
  Picker: **Default · <the app's default>**, the agents installed here, the
  one chosen, the rest folded as *Not installed*.
- **More options**, folded (open by itself when something in it is set, its
  summary naming what is on): **Model**; a schedule's **Before it runs** —
  **Check first** and **Spread the start**; a watcher's or hook's **Quiet**
  minutes; for By hand, the **Repository** and **Agent** a session-less run
  starts in.

A built-in lane route (Commit · Push · Open a PR · Merge when green) is
fixed: its Starts is the sentence alone.

<a id="route-side"></a>**What it does and the facts line** (`routes/RouteSide.tsx`, T-044;
once a right column that mostly said "nothing yet"): under the title, **what
it does** — the route's own description, else one sentence said from its
stops and when it asks you (*Works, runs the tests, gets a second opinion,
opens a PR and waits for green CI. Asks you once, at green CI.*), then the
picker's words (*5 stops*, and *asks you once, …* when the description does
not say it). Under that, one quiet line only when there is something to say:
*Default at New* (`default_route`), *Default for batches at New*
(`batch_route`), *New tickets from <source>* (a ticket source whose route it
is), the sessions on it now (*1 session on it now: api-auth*), and *Usually
24 min start to green · about 6% of a 5-hour window (from the last 8 runs)*
from job usage (`GET /api/job-usage`, the route's job is `route:<plan id>`;
*start to merged* when it ends by merging, *per run* when it is scheduled);
**Open on the canvas** for a route with parallel stops or a loop. Nothing
when there is nothing to say.

A schedule's **Check first** and **Spread the start** fold under **More
options** in Schedule's own editors too (**Change schedule**, a template's
**Edit**), open by themselves while either is set: the caption over a
full-width command box with a one-line note, the spread a checkbox beside its
words (`ScheduleExtrasFields`).

Every card has **▶ Run now**, **Edit** and **Delete** at its top right.
With no templates at all the surface is one dashed panel: *Save a session as
a template once, then start it with one click — or every night by itself.* and a
**Create a template** button (the new-template editor). An editor with unsaved
changes is never dropped by the next click: another card's **Edit** /
**Schedule…** / **Delete**, **+ New template**, `Esc` or **Close** first show an
inline *Discard changes to “name”?* row (**Discard** / **Keep editing**; `Esc`
keeps editing), and a press on the backdrop doesn't close it. Saving under
another template's name is refused (*A template named “x” already exists —
pick another name.*). `Ctrl+Enter` (`⌘+Enter`) saves from any field of the
template or Schedule editor, as it submits New and Commit. A list that fails
to load says *Couldn't load templates.* with the reason and a **Retry**.
**Edit** opens the
editor inline in the card — the New form's own parts, laid out the way New
lays them out (`TemplateEditor.tsx`; `scope="tpl"` ids): **Name**; then the
New form's Folder row — **Folder** (placeholder *The repo it works in*; a
NEW template starts on the most recent repo, so it can run as soon as it's
saved; the field also takes a folder name to look up, as in New) with
**📁 Browse…** (the same floating folder picker; Escape closes the picker and
puts the old folder back before it closes the editor) beside **Agent** (New's picker — this computer's
agents with *Your default agent* first, one this computer lacks tagged *(not
installed)* as in New, and its **Manage** link), the two on one baseline and
one height; under them one line of one-click folders — *Use: 📦 repo* (repos
and recent folders, up to three) — and New's *No git repo in this folder…
Create one* line for a plain folder; a missing agent says *codex isn't
installed — **Install** or pick another agent* under them (red, and Save
refuses, once the template is scheduled: it would fail every night with
nobody watching); **Task** (*— what each session from it
starts on*), New's box that starts at two rows and grows. Below a rule, New's
label column: **Works in** — New's own row: **Separate worktree**
`recommended` with **Provision the worktree** (*Also runs the repo's setup and
warms test caches*, and its workspace strategy once ticked) hung under it,
**This folder directly**, and **Create a git repo in this folder** (*git init +
first commit — turns on diff, commit and PR*; not offered for a folder that is
already a repo); **Schedule** — **Run on a schedule** (*Starts a new session
from it, by itself*); and **Fast-track** (*When the agent stops. Applies to
Run now and to scheduled runs.* — *Off* / *Commit* / *Push* / *Open PR*, the
ladder's own words; never *Merge when green*: a template's runs are
unattended), the template's autopilot — picking one moves *This folder
directly* (whose line then reads *Can't commit or open a PR for you — needs
its own worktree*) to the worktree and the other way round, as in New. *Open
PR* with GitHub not connected says *Needs GitHub — **Connect GitHub*** under
it (the server refuses that save with `github_required`). **Cancel** /
**Save** sit in a footer that sticks to the bottom of the list while the form
scrolls, with a refused save's reason (the server's own sentence) on the
left of that row. **Delete** asks on an inline row — *Delete “<name>”?* plus
*This also removes it from your other linked computers.* only when there are
other linked computers — **Delete** / **Keep** — and checks the delete
happened (*“<name>” was already gone*). **+ New template** adds one.
Templates live on the server (`/api/templates`, synced between computers).

**Run now and schedules.** **▶ Run now** (*Run now — starts a new session from
this template*) starts a fresh session — the template's agent, folder and
workspace — with its Task already sent, titled after the template and the date
(`rivian-update-oct13`, `-2` for a second run that day, so a nightly
template's sessions sort together), and focuses it (Schedule steps aside). The
palette offers the same as **Run now: <name>**. When the server refuses
(its agent isn't installed, no folder — a 409 recorded as a failed run) the
toast is its own sentence — *Couldn't start pr-bot: codex isn't installed* —
never *Started…*, nothing is focused, and the card turns red with *Last run
failed: codex isn't installed*. A template with no folder can't start a
session on its own: saving one says *Saved — add a folder to run it*, Run now
is visibly disabled and the card says *This one needs a folder of its own to run.*
**Add one** (opens Edit with the caret in Folder and the field ringed); the
palette leaves it out. **Schedule…** (or a scheduled card's **Change
schedule**) opens a compact row inside the card — just the schedule, **Save**
and **Cancel** (and **Stop schedule** on a scheduled one, which saves it
unscheduled and offers **Undo** in its toast); **Edit** keeps the whole form.
Saving a schedule toasts its schedule line (*Saved “nightly” — Weekdays at
07:30 EDT · next tomorrow 07:30*). Either way the schedule is
**Every day** / **Weekdays** **at** a 24-hour time (a text field, *07:30* —
one format everywhere; *7:30* and *730* are read as 07:30), **Once** — a
date (the browser's date picker, starting on the first day the time on
screen is still ahead) **at** that time: one run, then the schedule is
spent — or **Custom (cron)**: a 5-field cron expression (`*/30 * * * *`,
`0 21 * * 1-5`, `@weekly`) that starts from the days and time on screen
(*Every day 07:30* → `30 7 * * *`, *Weekdays* → `30 7 * * 1-5`; switching
back keeps a simple cron's time). Every mode shows the server's reading
under it as you type, with the zone of the computer that runs schedules:
*Every day at 07:30 EDT — next tomorrow 07:30, Fri 07:30, Sat 07:30*, *Once
on Wed 28 Oct at 21:00 EDT — next Oct 28 21:00*, *Every 30 minutes — next
today 10:30, today 11:00, today 11:30*, *Every Feb 29 at 00:00 EDT — next
Feb 29 2028, 2032, 2036* (dates in another year name it), or why it can't
be saved — nothing more often than every 15 minutes, and a one-off's minute
must still be ahead (*Pick a date and time that are still ahead.*; a spent
one re-saves as it is, so editing its task never trips this, but a new date
must). A scheduled template needs a
folder and a Task. **Fast-track** arms each Run now and scheduled run with
that autopilot depth, so a nightly chore can end in a PR. The card then reads *Weekdays at 21:00 EDT ·
next today 21:00 · last yesterday 21:00 (scheduled) → rivian-update-oct12*
(*by hand* for a Run now; *starts on <computer>* when another computer in the
group runs automation and fires schedules), *Last run failed: …* when the
create was refused, *Skipped …: the previous run is still working* when a
scheduled run didn't start because the last one hadn't finished (or is
waiting on you), and a **Recent runs (n)** fold lists the last 20 starts,
failures and skips. A scheduled run that fails or is skipped is also a bell
row (a failure is a default-on push, *A scheduled template run can't
start*). A schedule fires once per slot, starts counting from when it was
saved, and after the server was down fires only the most recent missed slot —
see [web-api.md](web-api.md) (Templates → Schedules). Scheduled templates are
also listed last on **Incoming work → Auto-start** (*Scheduled templates*: name and
the same schedule line the card says, with **Run now** — which closes Incoming work on
the new session — and **Open Schedule ›**), since they answer the same "what
starts on its own?" question as the ticket, PR and issue queues there. From a
shell, `mindflock run <template>` is Run now and `mindflock templates` lists
schedules and last runs.

### The folder picker window (📁 Browse…)

Every editable path field — New's **Folder** and an Incoming work list's *tasks start
in*, a template's **Folder**, **Settings → Projects & git → Workspace folder** — has a
**📁 Browse…** button that opens ONE floating, draggable window, **Pick a
folder** (`FolderPickerWindow.tsx`, store in `lib/folderPicker.ts`; the field
itself is `PathField.tsx` outside New). It is non-modal — the form under it
stays usable — and sits above every dialog and under the toast. Drag it by its
title bar (it stays wholly on screen, and at ~420 px it is as wide as the
screen less a margin); its corner resizes it; it reopens where it was left and
at the size it was left, per browser (`localStorage` `mf_folder_picker_rect`,
never a synced pref). Inside is the folder browser New always had (📦 repos /
📁 folders — 📦 only for a folder holding its own `.git`, checked with one
lookup per row, not a git process — *Click selects · double-click or → opens ·
← up*, **+ Folder**; *Loading…* until the first list arrives),
the folder you are in on the top line and the chosen one in the footer beside
**Use this folder** (Enter; Enter on a row takes that row; ↑/↓ walk the rows).
**✕** or Escape closes it without a pick — Escape goes to the picker before the
dialog under it, except inside the + Folder name box. It opens on the field's
value, or the nearest folder above it that exists, or home. One window at a
time: another field's Browse… re-targets it (the first field's browse is
cancelled). A pick fills the field through its normal change path, so saving
works as before (the Workspace folder saves on pick, as it does on blur). In
New and the template editor a click in the picker already fills the Folder
field (the git nudge follows it) and Escape / ✕ put the old folder back.
Read-only path rows (Workspace's **Copy** lines) have no button.

**Tab completes a folder like a shell** in every one of these fields (New's
and a template's **Folder**, every `PathField`: Settings, the peer cards, the
Overview's new-session block and inspector). With the caret at the end of a path,
Tab lists the folder before the last `/` (`GET /api/browse`, once per folder)
and fills the one matching name plus `/` — so Tab, Tab, Tab walks down — or,
when several match, their common prefix with the matches as a row of chips
under the field: Tab / Shift+Tab cycle them, ↑/↓ move the highlight, Enter
takes it, Escape closes the row (not the dialog). Exact case wins; only when
nothing has it does matching ignore case. Hidden folders are only offered for
a name that starts with `.` (and `/api/browse` lists none today). A bare name
or relative path is read from home and written back as `~/…`; a bare `~`
becomes `~/`. No match shakes the field and keeps the focus in it; an empty
field or a caret mid-text leaves Tab to move the focus as usual. A field
pointed at another computer skips completion (its tooltip says so) — the listing
is this computer's. In New's Folder, a NAME with matches under it uses that
list instead: Tab fills the only match, or walks the highlight Enter takes.
The fills go through the field's normal change path, like typing; a polite
live region reads "3 folders match" / "completed to …". Rules:
`lib/pathComplete.ts`; key handling: `usePathCompletion` in `PathField.tsx`.

**Browse… → + Folder** creates a folder on disk, inside whatever directory the
browser is currently showing — the path line directly above the name box — and
picks it. The parent is never in question, which matters: MindFlock has always
created folders as a side effect of **Create** (a Folder path that does not exist
yet is `mkdir`'d, and *create new repo* `git init`s it), and a bare name typed
into that field once produced a directory beside the server's own checkout.

**Plan first** (under More options) appends a request to the prompt: list
every file you intend to touch with a one-line intent, then wait. The session's
Map tab shows that list, and what depends on it, to review and fence off with
zones before you press Go (see [the plan loop](#the-plan-loop)). It needs a prompt to
ride on; with none it does nothing. It is only offered for a CLI that can
declare a plan the Map shows (Claude): for any other agent the checkbox is
disabled with "needs an agent with plan support — Claude", since that agent would
wait on a Go the UI can't send.

**Let it split into up to N workers if it's worth it** sits under More
options, below **Goes as far as** (`#new-split-row`), off by default, with a
− / + stepper for N (2 up to the server's `caps.team_runs.max_pieces`,
`MINDFLOCK_MAX_CHILDREN`; default 3). On a server that doesn't take splits
(`caps.team_runs.split` false) it is not shown at all, rather than shown
disabled. The form's **Prompt** is the task, however many lines it holds —
line breaks never split anything — and an empty Prompt is refused with
*Splitting into workers needs a task — write it in the Task below, or untick
“Let it split”.* Ticked, a sentence under the box says what will
happen, **Create** starts an optional split run (`POST /api/runs`, `split: true,
split_optional: true, max_pieces: N`, the Name as the team run's name), and the
account, Plan first, launch flags and git options do not apply
(choosing *This folder directly* unticks it). Off on Fast-track reads
Commit, as for any one-PR team run. MindFlock creates one session in a new
worktree of the form's **Folder**, named for the work, and its
agent reads the code and decides. Not worth splitting: it says so, the team run
dissolves (a 7-second toast says "*<session>* didn't split it — it's doing the
task itself: *<why>*", the reason cut at 120 characters) and that session does the task, fast-tracked as chosen. Worth it: it
proposes up to N pieces with separate paths (while it decides, the team run's
lead line reads "deciding whether to split…" and its subline "Waiting for
*<lead>* to decide whether to split — …"), you approve them in its Team run
tab, and the server starts the workers and merges them back. When the sentence
lists separate pieces ("billing, search and upload") a **suggested · billing ·
search · upload** pill appears, but the box is never ticked for you. It is
disabled, with the reason, for an agent that doesn't get the MindFlock tools;
if the server hasn't said which agents get them, the box stays usable and the
server refuses the start when it can't attach.

**Launch flags** are extra CLI flags appended to the agent on every start/resume
of the session. The field is pre-filled from the global per-provider default
(`coding_cli.default_launch_args`, Settings → Agents) and its value is
*always sent* with the create request — so clearing it for one session creates
that session with no flags rather than re-inheriting the default.

## New → Ticket: file a ticket by describing it

The second tab files a work item on one of your configured ticketing sources
and hands you the link to it. One box, one picker, one button.

**There is no ticket form, and there will not be one.** You cannot hand-write a
title and a description here — the tracker already has a form for that, it is
one click away, and a worse copy of it living inside a session dialog would earn
nothing. What MindFlock can do that the tracker cannot is turn *“the login page
hangs for SSO users on slow connections”* into a ticket somebody else on the team
could pick up. So the input is a brief, and the output is a filed ticket.

What happens when you press **Create ticket**:

1. A model turn writes a title, a description and acceptance criteria. This is
   the slow part (~10–25 s) and the button says so once it runs long.
2. The description is normalized to paragraphs, one `## Acceptance Criteria`
   heading and `-` bullets — nothing else. That narrow grammar is load-bearing
   in two places that are not defensive about it: the pipeline's
   acceptance-criteria miner reads the criteria back out of that exact heading
   on ingestion, and Jira's ADF translator understands those four shapes alone.
3. The ticket is filed on the chosen source, **in the workflow state that source
   already ingests from** and assigned to its configured member — so it lands
   where the board is looking rather than in a default backlog, and where the
   poller can still find it.
4. You get the link.

Filing does **not** start a session. The ticket shows up in Incoming work → Tickets
like any other, and **Begin work** is where you start one. If ticket ingestion
is on for the flock, the pane says so before you press the button: a ticket that
quietly turns into a running agent is a surprise worth one sentence.

**Ctrl/Cmd+Enter** files from inside the Ticket tab — distinct from the
dialog-level shortcut that submits the Session form, so the same keys do the
right thing on either tab. The brief box takes focus when you switch to the tab,
so switching and typing works without a click. When exactly **one** configured
source can accept a ticket it is preselected; with two it is not, because which
board work lands on is a decision and a silent default is how it lands on the
wrong one. Once the filing runs past **~8 s** the button
changes from *Filing…* to *Still writing…* rather than sitting unchanged, which
reads as a hang long before it is one.

Sources that cannot accept a ticket stay in the picker, disabled, with the
reason — usually one field short (a Jira source needs its **Project** set to a
project key; a Linear source in a multi-team workspace needs its **Project** set
to a team key). All five providers can file: GitHub Issues, Shortcut, Jira,
Linear and Asana.

If the drafting succeeds and the *filing* fails — an expired token, an archived
project — the drafted ticket is shown rather than thrown away. It is the
expensive half and, at that moment, the only copy of that text anywhere.
**Retry** files that same draft (the dialog sends it back as `draft`, and
`ticket_compose.compose(drafted=…)` skips the model turn), so it takes seconds,
not another drafting; editing the sentence drops the draft and drafts afresh.
A source list that fails to load has a **Retry** too.

One failure sentence is worth reading before you retry: *“the ticket was filed
on X but the tracker did not return a link to it — check the board before filing
it again.”* That one means the ticket **exists** and only its link is missing, so
pressing the button again files a second copy. It is reported as a failure
anyway, because a ticket you cannot open is one you cannot act on.

## New-session dialog: describe it in a sentence

The dialog opens on a **Describe** page — *What do you want to work on?*, one
text box — and the full form is page 2. The box is the widest of the three ways
to fill the form in (a sentence, a template chip, or by hand), and **nothing in
it is submitted**: it wears the same card as the Templates and folder-suggestion
strips rather than looking like a second form stacked on the first. Under it,
ONE line says what **Start** does: *Name the repo and it starts at once.
Otherwise Claude Code picks a folder and **asks you first.*** (the
agent named is the one the form holds). **Page 1 shows no folder** — the
sentence names it, or the agent picks it. It used to carry a *Runs in [📦 repo ▾] · on a new branch*
picker, which read as where the session runs (it runs in its own worktree on a
new branch) while the agent-pick button ignored it; the owner removed it
(2026-12-01). Then *Starting from a ticket, pull request or issue? **Open
Incoming work***. A path typed into the sentence is something the agent reads, never
a folder anything is made in unseen.

Two actions sit under it — ONE primary:

- **Set it up myself** — quiet, far left (the New tour's `new-more` hook):
  straight to page 2, with what you typed as the Task (a Task you edited since
  an earlier trip is kept). Nothing is read and no model runs; it is where you
  pick the folder yourself (the **Folder** field, with Browse…, the suggestion
  chips and New folder, holding the last-used folder), and the only route to
  the form for someone with no coding CLI installed. The form reads in the order a person
  thinks: **what** (the Task, first), **where** (General or a project, the
  Folder, **Works in**), **who** (the Agent, beside the Folder), then **More
  options** — the **Model** (most sessions keep the agent's own), the
  templates strip and its note, a name, how far it goes. **Runs on** stays
  above it all. In a simulated preference test against the old order (Runs
  on, templates note, Where, Folder/Agent, Model, Task, Works in),
  non-programmers preferred it 9–0 and programmers 4–2 — the two who didn't
  wanted the Model in view; it is one click away, and More options' summary
  names a picked model (*model opus · …*).
- **Start ↵** — the primary (accent, the tour's `new-start`), and what
  **Enter** in the box (and **Ctrl/Cmd+Enter** on page 1) does. First, with
  no model turn, it looks for **one project the sentence names**
  (`matchFolderInSentence` in `newSession.ts`) among the folders the dialog
  already knows — `GET /api/repos/suggest` on the computer the session will run
  on, the same rows as the Folder chips:
  - a folder matches where its name's words appear in the sentence, whole
    words, in order, any case, with `-` `_` `.` `/` or spaces between them
    (*acme api*, *acme-api*, *~/code/acme-api* all name `acme-api`; *acmeapi*
    and *acme* alone name nothing);
  - a match inside a longer one is dropped (*acme-api-v2* names only
    `acme-api-v2`);
  - a one-word common name (*api*, *web*, *app*, *src*, *test*… —
    `GENERIC_FOLDER_WORDS`) counts only after a place word (*in the api*,
    *inside web*) and only when nothing else matched; a name of stopwords
    never matches;
  - exactly one folder left is the pick; none, two, or one name at two paths
    goes to the agent.

  A pick that is a **git repo** starts **at once**, as the form's defaults
  would: its own worktree on a new branch, the sentence as its Task, a name
  made from it, the form's agent and account, the agent's own model (no
  `profile_model`) — and a toast says *Started in acme-api on a new branch*.
  The create's guards still apply (low memory's **Start anyway**; a refusal
  reopens the form holding the folder and the task). A pick that is a plain
  folder, or an agent that isn't installed or signed in, opens the form on
  that folder instead (no model turn), for a look first.

  Otherwise Start sends the
  sentence to [`POST /api/session-plan`](web-api.md#post-apisession-plan--200),
  which walks the filesystem, asks one headless model turn, and fills in page 2
  for you to change before anything starts — Folder, Name (when the plan has
  one), Task, and the Works in choice — then moves the caret to Folder. It
  leaves the agent, account, model, launch flags and Plan first alone.
  **After a read, nothing starts until you press Start on the form.** After **← Back**,
  Start on the same sentence goes straight back to the form as you left it,
  without reading again (editing the sentence, Clear or a fresh opening drops
  that). The button is **`type="button"`**: the box lives inside the form.
  Shift+Enter starts another line. For an Incoming work batch Start is **Start N
  sessions** and starts the rows now, as before.

While a turn is in flight Start shows a ring and **Asking…** (**Still
asking…** after 8 s), and a line under the box says who and for how long at
most: *Asking Claude Code to fill in the details… 0:04 (up to 30 s)*. The read
gives up at **30 s** (the server's own budget, `session_plan.TIMEOUT_PLAN`, is
the same): *The agent didn't answer within 30 seconds.* with ONE recovery,
**Set it up myself** — the form, with the sentence as its Task and the Folder
field in view; never a start in a folder you were not shown. Any other failure
says why and offers the same button — a CLI known not
to be signed in says *claude isn't signed in yet — sign in under Settings →
Agents* rather than *claude exited 1*. A **Cancel** link appears beside the
box, which goes read-only rather than disabled so the caret and the selection
survive the wait. Start on the form is held while a turn is reading.

**One prompt, however many lines; batches come from Incoming work.** The box is a
textarea and stays ONE prompt however many lines it holds — **Goes as far as**
(Agent only / Commit / Push / Open PR / Merge when green, starting on **Agent
only** unless you pick), **Ask me before it ships** and **Let it split** sit on the form with
the rest of the details, and anything but Agent only is armed on the new session as
soon as its worktree exists. Only Incoming work's **Start together…** opens New as a
**batch** — its ticked tickets in the box, one
session per line or ticket — and only a batch shows choices on page 1: the
folded **Options** row (`#new-options`, e.g. **Options · Fast-track: Off**,
remembered in `mf_new_options_open`) for one row, unfolded for several (it has
no auto-split box):

- Rows under the box, read by the server (`POST /api/runs/preview`, 300 ms
  after you stop typing): a `TICKET`/`TASK` chip, the ID, the title, where it
  comes from (the ticket's source, or the folder a task starts in) and **✕**,
  which takes it out of the box. A ticket that can't be found stays a red row
  with the reason — never quietly a task — and Start refuses until it is
  removed. Plain Enter adds a line in a list.
- **Fast-track each to** starts on the batch default (Settings →
  Projects & git; Off when unset), **PRs** One per line / One for all ("one-for-all merges them
  into one branch first"; until `caps.team_runs.together` is true One for all
  is disabled with "one PR for the whole team run is coming next" and every team run
  is sent as one PR per line), **At a time** 1–8 (default 3; "the rest wait in the
  team run, not in your grid"), **Team run name** (the server's suggested name) and,
  when there are typed tasks, the folder they start in.
- A sentence under the choices says what will happen, e.g. *"6 sessions, 3 at a
  time. Each one is committed with a message written from its diff, pushed and
  opened as its own PR once its agent stops and your hooks pass. Nothing
  merges; each PR shows on its row."* With ask-first on it adds *"Before the
  first commit it stops and asks you first, in the bell."*
- **Start N sessions** posts `POST /api/runs`; the dialog closes once the server
  has taken it, and a refusal ("one-for-all needs a single repository") lands
  beside the choices. MindFlock owns those sessions from then on: queueing,
  retries and shipping are the server's.

Incoming work's Tickets tab feeds the same list: tick tickets (the box before each
ID) and the bar at the bottom — **N tickets · Start together…** — opens New
with their IDs already in the box.

**Refusals say why instead of greying out.** Nothing is disabled for a sentence
that is too short; the refusal shows under the box. An empty box answers
*"Type what you want to work on first."*; a one-word sentence answers *"Say a bit
more — “scan” doesn't say which project or what to do."* The floor is about
ambiguity, not length: a bare name resolves to exactly one folder on the machine
and it is the wrong one, and there is no repair for a sentence that never said
which project.

When a plan lands, the strip shows the **server-written note** (which folder,
which mode, why it was clamped) — the model never writes it, because a
model-written note is a sentence that can disagree with the form under it — and
**Create is held for ~0.5 s**, saying *"Just filled the form in — check the
folder, then press Create."* The answer arrives 10-25 s after the keystroke that
asked for it and moves the caret on its way in; without the hold, an Enter aimed
at something else creates a session in a folder a model picked and nobody read,
and the create closes the dialog before the POST, so there is nothing left on
screen to cancel.

**The new-folder gate.** When the plan answers `folder_exists: false`, the foot
of the strip asks *There is no folder at `~/code/invoice-parser` yet. Make it?*
with an unticked **Yes, create …** box, and **Create refuses until it is
ticked** — with a sentence naming the folder and quoting the tick word for word,
because by then the row can be several screens up. The gate is derived from the
Folder field, so editing that field away from the proposed path clears it and
typing the path back re-arms it. This is **not** the *Create a git repo in this
folder* checkbox (`init_repo`, a `git init`) under More options — a new
project usually wants both, and the tick's own copy says so. A folder is the one
thing a plan proposes that outlives the session: a worktree goes when the session
does, but nobody comes back for the directory.

## Saved prompts

Saved prompts are text you reuse — mostly to paste straight into a session.
They are not a list of their own any more: a saved prompt is a
[template](#new-session-dialog) that holds a prompt, so they live on the
server and follow you between computers. They have three doors, one job each:

- **The Prompts bar** (sidebar; switch it on in [Customize](#customize), like
  the Assistant) is the daily one: one short row, **Prompts · Paste ▾**, at
  any number of prompts. **Paste ▾** opens a menu (`#prompts-menu`): yours
  first, then the built-ins, each name over a one-line preview of its text
  (hover for all of it), and **Manage prompts…** last (arrows, Enter, Esc).
  A pick is pasted into the **focused** session (`POST
  /api/instances/{title}/send` with `submit: false` and `dialog_safe: true`)
  and the keyboard moves to that session's terminal: *nothing is sent until
  you press Enter*, and a session sitting on a permission or limit prompt is
  skipped rather than typed into. There is no target picker on the bar; with
  no session selected, a pick says to select one first.
- **The Prompts dialog** (`#prompts-dialog`, from the bar menu's **Manage
  prompts…**, the palette's **Prompts…** or New's **Manage…** — which comes
  back to New as it was on Close) opens on *Saved prompts you send to a running
  session. To start a new session from a saved setup, use Templates.* It adds and
  deletes them, previews a long one (⋮), and pastes the same way into a
  session you choose: the selected one by default, any other running session
  by the name its rail row shows, or **All running sessions (n)** once two or
  more are running ("running" = status `running` or started, but not paused;
  verify sessions are left out; *All* sends once per session). Both surfaces
  use one paste path, `lib/promptPaste.ts`.
- **New's Task box** can start from one: **Insert saved text…** sits
  beside the **Task** label. Built-ins ship for the common loops — *Fix
  failing tests*, *Address PR review comments*, *Write tests for recent
  changes*, *Refactor for clarity — no behavior change*. Picking one fills the
  Task; edit freely before creating. Adding and deleting saved prompts happens
  in the Prompts dialog (**Manage…**, where — opened from New — a click puts
  the prompt in the Task box and there is no *Paste into*); the form's one
  save is **Save as template…**, which saves the whole setup.

All three read the same list: the templates that hold a prompt
(`/api/templates`, through `lib/presets.ts` over `lib/templates.ts`, with a
paint-only `localStorage` mirror). Saving a prompt under a template's name
keeps that template's other fields. The eight built-ins (four everyday tasks and four for pushing a plan: divide the estimate by 30, what a new team would build, say what done means first, what you are missing to check your own work) ship with the app and
are not stored. A browser's old per-browser list (`localStorage`
`mindflock.prompt_presets`) is migrated to the server once
(`mf_presets_migrated`): a prompt already there by name and text is skipped,
a same-named different one is saved as *<name> (saved prompt)*.

## Decisions' List and Your list

What To-do's dialog was — the calm list of what waits on you, your own list,
Couldn't do, Left over, History — is
[Decisions](#decisions-what-waits-on-you-in-one-place)' **List** mode and its
tabs now (`components/todo/TodoDialog.tsx`: `TodoBoard`, `ListView`,
`useListTabs`; no dialog). Everything waiting is listed **most urgent first**,
and each waiting item is one line of what it asks with **one** button; the
rest are a press away, never gone. This layout came out of a simulated A/B of
four layouts with 20 personas (`~/MindFlock/ux-lab/orla-ab/TODO-REPORT.md`);
where it lives and its name came out of a second one (`UNITY-REPORT.md`),
which also put List first — the owner used the deck, missed it, and put One
at a time back as the default.

- **Frame.** Decisions' own head and tabs
  ([above](#decisions-what-waits-on-you-in-one-place)); the head is the shared
  title row (`DialogHead` in `components/Modal.tsx`, the one every dialog
  with a Close uses — Incoming work, Settings, New, Schedule, the Shared files
  drawer, Prompts, Recently closed, Favorites, Zones, Setup, Customize, the
  sign-in and install windows, Connect GitHub; `dialogFrame.test.ts` lists
  every `<Modal>` and which kind of head it has). No head line repeats the
  counts: the tabs and the groups carry them (the Needs you tab and its group
  show the same number, from one list). Arrow keys, Home and End move between tabs.
- **List mode, left: a list in groups** (a group with nothing in it is not drawn):
  1. **Needs you** (`#todo-group-blocking`, headed like Ready to check
     below it, since the Needs you tab holds both; its count — THE count, the
     tab's number too — wears the shared need-you fill) — the
     Needs-you rows of the kinds an agent or a route is stopped on: *asking*,
     *approval*, *wait_for_me*, *halted*, *plan* (`lib/todoHub`
     `BLOCKING_KINDS`), in THE order (`lib/waiting`; `lib/needsYou`
     `byUrgency`): a prompt or question (one press frees the agent), then your
     steps (a team run's approval, a Wait for me stop, a plan's Go), then a
     halted route, then a route paused at its own halt point; ties keep their
     order. Every one is the same calm
     row (`components/todo/TodoRow.tsx`): the session's name (sans), ONE chip
     — **Asks permission** / **Question** / **Your turn** / **Paused** in the
     attention tone, **Step failed** in the failed tone — one line of what exactly
     it asks (a prompt's command in mono and its question, read from
     `GET /api/instances/<title>/dialog` as the phone does; the stop a route
     waits at; why it halted), then **one** button, the stop's own first:
     **1 Yes, once** on a permission prompt (**1 Yes** where the agent's own
     standing option isn't "don't ask again"; its own first choice, never a
     free-text box), **Answer** for a question in words or a prompt whose
     choices couldn't be read (its card in Needs you), **Done** at a Wait for me
     stop, **Carry on** at a halt point, the remedy that leads on a halted
     route (**Run it again**, **Let the agent fix it**), **Open** for a
     plan, a Verify or a team run. **⋯** (`.todo-more`, *More actions*) shows
     the rest in the row, in place: the prompt's other choices (**2 Yes, don't
     ask again**, **3 No, say why…**; **2 Always**, **3 No…** on the CLIs
     that word them so), **Skip**, **Open**; **‹** folds them again. A row with
     nothing more has no ⋯. Pressing the row itself picks it; its buttons
     never do.
  2. **Ready to check** (`#todo-group-ready`) — the check cards (the same
     ones the deck has: open, or sent back and finished again; newest first),
     one line each: the work's title and its session. The proof status, the
     diff and the PR are on the card (the right side, and the row's tooltip).
- **Your list** (its tab; Alt+T) — the To-do extension's own
  list, mounted calm (`ctx.calm`, `view.js` `isCalm`): its **Add a to-do…** box
  first, then the filter (no To do / History switch of its own: History is
  Decisions' tab), then its groups, the picked to-do whole on the right. The
  to-dos an agent asked of you are headed **For you**, not *Needs you*: *Needs
  you* is the word for agents stopped on you (a plain ask drops its *Needs you*
  chip there; *Manual test* keeps its chip).
- **Right, the picked item, whole.** Over a Needs-you row: **Start here** ·
  *1 of 6 that need you* on the first (the most urgent), *3 of 6 that need
  you* on another (`lib/waiting` `focusLead`). Then its chip, name,
  purpose; for a prompt the prompt itself — the command in a code block, the
  question, every choice as a full-width button (or **Answer**); for a route
  its stop with the Overview's own buttons (a Wait for me checklist with Done /
  Skip, Retry / Skip, Carry on); a team run's approval, its whole card; then
  **Open the plan**, **Open session**, **Show its route**. A check card: its
  claims with their proof, the check-it-yourself steps and the verdict bar.
  One of your to-dos: a click on its row (or its chevron) picks it — the row
  is marked, it never opens in place — and its card fills the pane: the done
  box, its text and chips, details, **Have an agent check**, the chat with the
  session that added it, priority, due, link and Delete. Picking a Blocking
  row or a card un-picks it. Details (and the agent's answers in the chat)
  read as a small markdown page — headings, numbered and bulleted lists,
  `- [ ]` / `- [x]` task boxes, quotes, rules, **bold**, *italic*, `inline
  code`, `[text](url)` and bare URLs as links (http, https and mailto only;
  they open in a new window), fenced code with Copy; the to-do's own text
  shows its inline code and links in the row and the pane title.
  The door's row is picked on open — the session you were on, or the row the
  bell or a chip named (`pickForTarget`), flashed — else the most urgent row,
  else the first card (Your list: your first to-do; the pane is never left
  empty while there is something). A narrow window stacks the two: the list,
  then the picked item.
- **Pin your list as a pane** (in ⋯) opens the To-do extension's grid window
  and remembers it in this browser (`mf_todo_pinned`): from then on every
  door to your list opens the pane. The pane's head has **Open in Decisions**,
  which un-pins and opens the Your list tab again.

## Tidy up (Left over sessions)

**Finished sessions agents started that are still open**, in one place, with
one button to close the ones that are safe to close
(`components/tidy/TidyView.tsx`, pure logic in `components/tidy/tidyModel.ts`;
the server decides in `backend/web/core/leftovers.py`, routes in
[web-api.md](web-api.md#left-over-sessions)). The auto-close sweep closes a
finished worker by itself only when nothing can be lost
([mcp.md](mcp.md#finished-workers-close-themselves)); what it keeps —
unmerged commits, uncommitted changes, a background job still alive, more
given after its report — used to pile up for the person to close one at a
time, with no view of what was left or why.

- **Where it shows.** Decisions' **Left over** tab (with its count; one name
  everywhere — the help calls it *finished agent sessions you can tidy up*).
  With nothing left over it says so and the footer actions are not drawn, so
  the window shrinks to the message. While the count is above
  zero a narrow window's ⋯ has a **Left over — tidy up** row (dialog target
  `leftovers`).
- **What is listed.** A sub-session (agent-spawned, under a parent or
  orphaned by one) that is **finished** — it reported done/failed and has
  been quiet since for the grace window, or, with no report (or given more
  since its report), it has been idle or asleep for **2 hours** — and whose
  parent is idle, asleep or gone. A session that is working, asking, blocked
  on someone, queued, on a route or a team run, kept open or a favorite is
  never listed, and neither is one that closes by itself within a minute.
- **Grouped by parent** (*Under api-lead*, or *old-lead · parent gone*), the
  longest-forgotten pile first, oldest row first. Each row: its name, its
  kind as a chip, how long it has been quiet, the reason in plain words, its
  branch and its report, and the safe action:

  | Kind | Why it is still open | Action |
  |---|---|---|
  | *finished* | nothing to lose (no commits, merged, pushed, PR open/merged/closed) — listed when the sweep is off, or held only by "given more since its report" | **Close** (ticked) |
  | *ticket done* | an intake session whose PR merged or was closed | **Close** (ticked) |
  | *unmerged commits* | N commits on its branch, merged nowhere | **Close, keep branch** — the branch stays in git (the row says where); ticked with *Include unmerged work* or by hand |
  | *pushed, parent gone* | its PR waits and nobody carries it | **Close, keep branch** |
  | *uncommitted changes* | files changed in its folder | **Needs a look** (a warning chip beside the kind chip; the row has no checkbox at all) — never closed from here: **Open** it |
  | *background job* | a job still alive (its command, state and age shown) | **Needs a look** |

- **Closing.** **Select all safe** ticks the rows with nothing to lose (plus
  the unmerged ones while *Include unmerged work (keep branch)* is on); the
  one button (the standard primary) reads **Close N finished sessions**, and
  with nothing ticked it is disabled and its tooltip says *Tick the sessions
  to close*. Each title is re-judged
  on the server at that moment, and anything no longer safe — a turn that
  started, a file that changed — is refused and named in the line beside the
  button (*Not closed: lab-judge (Uncommitted changes…)*). A close is the
  session's own ✕: the agent stops, folder and branch stay, **Recently
  closed** reopens it. **Open** on any row opens that session.
- **Agents tidy their own.** An orchestrator ends its work with
  `kill_session(mode="tidy")` ([mcp.md](mcp.md#kill_session)), which closes
  its finished workers with the same rules (unmerged ones only with
  `keep_branch`), and the person gets the usual *Closed N finished workers*
  toast with Undo.
- **Claude Code's own leftovers.** Sessions an agent starts through the
  MindFlock MCP are listed here like any worker. Claude Code's in-process
  subagents (its Agent tool) are not sessions; their worktrees
  (`<repo>/.claude/worktrees/…`) are an agent's leftovers: Settings → Disk
  cleanup lists them under the session they belong to and collects one only
  once its branch is merged, clean, and no process runs in it. A background
  shell a Claude session left running is that session's *background job*
  row here.

## Couldn't do

A list of the tasks an agent could not finish, so they can be tried again
later (`components/todo/CouldntDoView.tsx`, `lib/couldntDo.ts`; the store and
routes in [web-api.md](web-api.md#couldnt-do)). Each item keeps what was
asked, what went wrong and **why**, as one of three reasons: **Unclear
request** (the agent did not know exactly what was wanted), **No way to check
it** (no test, no command, nothing to look at could tell whether the work was
right) or **Model can't yet** (clear, checkable, and still not done); **Not
sorted** until someone picks one. Most turn out to be the first two, and those
can be fixed today.

- **How items get there.** The session menu's **Couldn't do this…** (also in
  the palette) opens a small dialog: what was asked and what went wrong,
  filled in from the session's task and the error its last turn ended on (else
  its last reply), and the reasons to choose from (or **Not sure yet**). A
  worker that calls `report_result` with status *failed* lands there by
  itself, not sorted, once per session. Closing or deleting the session keeps
  its items.
- **Where it shows.** The To-do window's **Couldn't do** button (with the
  count of open items) swaps the window to the list; **Back to To-do** returns.
  The "Couldn't do this…" toast opens it there too (dialog target
  `couldnt-do`). At the top, one line by reason — *5 unclear · 3 no way to
  check · 1 model can't yet* — and how many of the sorted ones are fixable
  now. Each row: the task, the reason as a chip, the model it ran on, its tries
  and how the last one went, and **A newer model is available: <name>** when
  the agent now offers a model it was not made or last tried with.
- **The picked item** (right): the reason chips (a click sorts it; a click on
  the picked one unsorts it), what went wrong (edited in place, saved when you
  leave the box), the model and folder, the tries, then **Try again…**,
  **Mark done** and **Remove from the list**.
- **Try again…** opens New on the item's folder and agent, with a task made of
  the original task, what went wrong last time, a line for its reason, and a
  closing line asking the agent to first say how the result will be checked —
  and to say so if it still can't do it. When a newer model is available it is
  picked in the Model field. Creating the session records the try; when that
  session later reports done, the item says so and you can **Mark done**.

## Ideas

Ideas are a section of **Your list** (Needs you › Your list, `#your-list`,
Alt+T; SPEC §8.4.3): thoughts you parked for later
(`components/work/IdeasTab.tsx`; its words, the paste splitting and Start ▾'s
menu in `components/ideas/ideaWords.ts`; the store, picker and routes in
[web-api.md](web-api.md#ideas)). **An idea waits until you start it**,
unless you turn on **Start ideas by themselves when usage is low** (off for a
new install).

- **Where it is.** Under your own to-dos on Your list. The palette's
  **Ideas…**, What's new and any old link (`#new/ideas` redirects to
  `#your-list`) land there, scrolled to Ideas with the add box focused (the
  Ideas window, `components/ideas/IdeasDialog.tsx`, is only that redirect
  now). An agent can add one for you from any session: say "put that in my
  backlog" (MCP `add_idea`).
- **The head.** **Ideas · N** (the ideas still to do) and the switch. Off,
  the line under it reads **Ideas wait here until you start one.** *Parking
  a thought costs nothing and makes no branch.* Nothing anywhere says an idea
  will start by itself then: the usage popover, the top box's **Save as an
  idea** ("Kept in Your list until you start it") and Running by itself say
  nothing of Ideas. On, it reads *Ideas start by themselves, one at a time,
  while Claude is under 50% of its 5-hour window. Now 42%.*, with
  **Change…** for the three limits (5-hour window under %, week under %, at
  most N at once), the picker's live reason when something else holds it
  (*Waiting: 1 idea is already running (max 1)*), each row says its place in
  line ("starts next", "2 in line"), and Ideas is a row in Routes › Running
  by itself › Starts by itself whose **Stop** turns the switch off. The
  percents are the Claude account pool's
  ([accounts.md](accounts.md#what-ideas-scheduled-runs-and-the-work-box-read)).
- **Adding.** The box "An idea for later…": **Enter** adds it,
  **Shift+Enter** is a new line. Pasting several lines asks **Add as N
  ideas?** (one idea a line) or keeps the paste as one.
- **A row.** Grip (drag it, or ↑ / ↓ on it, to change the order) · the text
  · "added 2 days ago · acme-api" · its **route chip** (the route it starts
  on; pick another to keep it) · **Start ▾**. Start starts it now, whatever
  the usage, on its route; the ▾ has another route (this start only),
  **Schedule it…** and **Delete**. A start that failed says why under the
  idea and it stays in line. A started idea says **Running in <session>**
  (click it to open the session); its ⋯ has Delete (the session stays).
  Done ideas fold under **Done · N**, each with **Again** to put it back in
  line.
- **Schedule it…** picks a day, a time (tomorrow 9:00 to start with) and a
  project; the idea becomes a one-off in **Incoming › Scheduled** and leaves
  Ideas. A lane route (Commit, Push, Open a PR) rides along as the run's
  autopilot; any other route is not kept by a schedule yet.
- **An idea that starts by itself** makes no toast: the bell gets *Started
  from Ideas: <idea>* (`lib/quietNews`). Your own Start has a toast with
  **Open it**.
- **Updating from 0.x.** A backlog with ideas waiting to start by themselves
  keeps the switch on, and `GET /api/ideas` says `auto_kept` so What moved
  can say once *Your ideas still start by themselves. Turn that off in Your
  list.* (`ideaWords.movedLine`). Anyone else gets 1.0's off.
- **When an idea is done.** Its session gets the idea with a short note:
  explore it, build it on its own branch and commit, without pushing or
  opening a PR. When you close that session the idea is marked done.

## To-do

One list for everything **you** have to do by hand while the agents work —
something an agent asked of you (a manual test, a decision), a note to self —
each entry saying which session it came from, one click from going back to it.
What an agent is **blocked** on right now (a Verify step waiting on you, a
route at a Wait-for-me stop, a team-run escalation) is not copied into the
list any more: Decisions' *Needs you* shows the real
thing, live, with its own buttons (one item per thing). Old copies of those
are closed by the server (marked `auto_closed`) and stay in **History**; the
to-dos agents and people added are never touched. It is the built-in **To-do extension**
(id `todo`), not a dialog of the Assistant's any more: the Assistant bar's old
**Todo** button and its modal are gone.

- **The bar.** *To-do*, with a **count badge** right after the label when
  anything is open (its tooltip says how many need you, how many are open and
  how many pieces of work are ready to check, e.g. *2 need you · 5 open · 3
  ready to check*; nothing at zero), then **Open** and **Add**. The count comes
  from `GET /api/todo/badge` (`count`, `title`, plus `needs_you`, `open` and
  `ready`), refetched about every minute and whenever the list changes
  (`addon.todo.*` on the event bus), so an item an agent adds shows up at once.
  A follow-up's needs-you item never counts: the follow-up's own card is the
  thing (it still shows in the window, under the follow-ups).
- **Open** opens the **To-do window** — a grid window like a session's
  (it sits in the rail's window list, drags and closes like any other) with the
  list, priorities, reorder, details per entry and the history. `Ctrl+F` in it
  jumps to its filter, and **Details…** carries the quick-add text into the Add
  dialog without clearing it until the item is added. **Add** opens
  the quick-add dialog. Both are also in the command palette (*To-do: Open the
  list*, *To-do: Add an item*). The bar's **Open**, like the voice assistant's
  *open To-do* / *open my list*, now opens Decisions' [Your list](#decisions-list-and-your-list)
  tab (which shows this list), or this window when your list is pinned as a pane.
- **Follow-ups are in the same window** (there is no Follow-ups bar or window
  of their own): their needs-you cards lead **Needs you**, the ones being
  checked or watched sit in a **Follow-ups** section under the to-dos, closed
  ones under **History**, and **Follow up…** (beside **Details…**) adds one.
  What they are and how they are checked: [followups.md](followups.md).
- **Inside the To-do dialog** the same list is mounted as the dialog's own
  groups (the extension's `list` surface with `ctx.embedded = true`): no title
  of its own (the dialog's header is the title), the **To do / History** tabs,
  filter and quick-add as in the window, then **Your list** — its *Needs you*
  part holds only what an agent or a person added — and **Watching**, the
  follow-ups, the ones that need you first. The dialog's **History** button
  switches the embedded list to its History tab (as *To-do: History* does
  while the dialog is open — no window opens over it); **Pin as pane** opens
  the window above, which keeps its own layout.
- **Select several, delete them at once.** In either tab, **Ctrl+click** (Cmd
  on a Mac) adds or removes a row, **Shift+click** selects every row from the
  last one clicked to this one (to-dos, follow-ups and history entries alike),
  **Ctrl+Shift+click** adds that range, and **Ctrl+A** selects every row shown.
  A bar at the bottom says how many are selected, with **Delete** (or
  **Forget** for history entries only, `Del` / `Backspace` too) and **Mark
  done** when open to-dos are among them; `Esc` or ✕ clears it. A plain click
  still opens a row (and clears a selection). Delete hides the rows at once and
  says *Deleted 3 items* with **Undo** for 6 s; only then is it sent (also when
  the window closes first): to-dos go to History (Restore brings one back),
  history entries and follow-ups are removed for good. Rows a filter hides are
  never part of a selection.
- **Ask about a to-do.** A to-do an agent added has a speech-bubble button at
  the end of its line (the number of messages once there are some; gold while
  a question waits; a dot when an answer came that you haven't seen). It opens
  the row on a small chat: **Ask <session>** — *what exactly they need you to
  do*. Type the question (`Enter` asks, `Shift+Enter` a new line) and it goes
  to the session that added the to-do, through its mailbox like any message:
  typed in once the agent is idle, a sleeping session woken for it, a paused
  one when you resume it (the line under the thread says which). The agent
  answers with `update_todo(answer=…)`, and the answer appears under your
  question (links and code blocks rendered like details, *Updated the to-do's
  details* when it also rewrote the to-do), with a push (*An agent answers your
  to-do question*, on by default). An agent that answers in its terminal
  instead still reaches you: when its turn ends with the question unanswered,
  its last reply after your question is taken from its transcript as the
  answer (Claude sessions; other CLIs keep no readable transcript). The
  thread is stored on the to-do, so it is
  still there in History and after a reload; ask follow-ups in the same box —
  an answer that arrives while you type shows up without losing your draft.
  When the session is **closed**, the box says so and its button is **Reopen &
  ask**: the session comes back from Recently closed on its own folder and gets
  the question (the to-do follows it if it reopens under a new name). A session
  closed **with its folder deleted** (or never here) is *gone*: the chat says
  nobody is left to answer and the details are all there is. A session on
  **another computer** is read-only from here (as for agents — [mcp.md](mcp.md)),
  so there is no box. Clicks inside the chat never change the row selection
  (Shift+click selects text there).
- **Have an agent check.** Many to-dos are things an agent can do itself
  ("check the deploy is green", "confirm the cron fired", "look at the PR's
  review comments"). Every open row has a sparkle button at the end of its line
  (and **Have an agent check** in the opened row, which says where it will go);
  with rows selected the bottom bar has **Have agents check N**. One click hands
  the to-do to an agent:
  - the **session that added it**, when it is open here and its agent is
    running (a sleeping one is woken) — it has the context. It gets a MindFlock
    note through its mailbox, like a question, but worded as an instruction:
    do or verify this yourself, then report;
  - otherwise a **new session** `check-<words>` with a self-contained task (the
    to-do's text, details, link and where it came from), started in the folder
    the to-do's session worked in (its repository: a session whose agent is
    offline, or one in Recently closed). When no folder is known (no session
    added it, its session runs on another computer, or it is gone with its folder)
    a bar at the bottom of the window asks for one: type a path or pick one of
    the recent repos, **Start** (`Enter`), `Esc` cancels. Several to-dos for one
    folder share one new session.

    That new session is **quiet** (its row's `quiet: true`,
    `backend/web/core/quiet_sessions.py`): it gets no pane in the Terminals view (in any
    layout, Auto included), no line on the Overview, no row in the sidebar's
    session list and no window number — the to-do's chat is where you follow
    it. It still shows in the To-do dialog's **Need you** group when
    it asks something or waits for an approval, and that row's **Open** (and
    the detail's **Open session**) opens it as an ordinary session first
    (`POST /api/instances/{title}/unquiet`, `lib/quietSession.ts`
    `openQuietSession`; an extension's `api.ui.focusSession(title)` does the
    same). Opened that way it stays: a pane, a rail row, and no closing by
    itself. Left quiet, it **closes itself** once its report landed and its
    agent is idle — the ✕ close (worktree and branch kept, in Recently
    closed), never a delete. A follow-up's agent check that needs a new
    session runs quiet the same way and closes once its verdict is recorded.

  While the agent is on it the row shows **Agent checking** (a pulsing dot) and
  the opened row says who has it. The agent reports with
  `update_todo(answer=…)`: its report lands in the to-do's conversation (marked
  *Agent check report*), with a push (*An agent checks a to-do for you*, on by
  default). When it verified the to-do is done it checks it off in the same
  call and the chip reads **Agent checked**; when you still have to act (a
  login, a test on a device, a decision) the to-do stays open, the chip reads
  **Agent: needs you** and the report says exactly what is left and why — an
  agent never pretends to have done what it couldn't. A report left only in its
  terminal still lands when its turn ends (as for questions); a session that is
  closed before it reports leaves **Agent stopped**, and the row offers **Have
  an agent check again**. The agent is told not to merge, deploy, push, pay,
  delete or take any other irreversible or outward step just because a to-do
  says so — unless the to-do is exactly that one step, which your click then
  asks for, and nothing beyond it. A check that has not reported 180 minutes
  after it started is stopped ("The check never reported") and the to-do is
  yours again.
- **Waits: a to-do that checks itself when something happens.** Many agent
  to-dos are "after sc-123 ships to production, confirm X" or "deploy the
  board once its PR merges": nothing to do until an event, then something an
  agent can verify. Such a to-do carries a **wait** (`add_todo(when=…,
  pr_url=…)`, or set on any open to-do: `POST /api/todo/items/{id}/wait`):
  on its PR **merging**, on the merge being **live** (minutes after the merge:
  the to-do's own delay, else Verify's deploy delay), or on a **time**. The
  server watches (`backend/web/addons/todo/waits.py`, once a minute, each PR
  read at most every two minutes, with no session needed) and, once it sees
  it happen, starts the same agent check as **Have an agent check** — its
  task says what was seen ("PR #3931 merged 14:02") — exactly once, across
  restarts. Only what needs you lands in **Needs you**:
  - a waiting to-do is being handled, so it is not counted as needs-you (the
    badge's `waiting` counts it instead);
  - unless the to-do's action only looks — confirm, check, verify, see
    whether, look at, make sure, test, watch, review, compare, measure,
    count, read, grep, query, run the tests, report, or a question like "do
    the jobs fire on schedule" — and nothing in it anywhere does something
    outward ("confirm X; publish it if …", "test the rollback by rolling
    back production", "count the rows, deleting duplicates", "make sure the
    old bucket is deleted": ambiguous means ask), it carries an
    **approval**: when the event happens no agent starts; the to-do becomes
    yours with "Ready: <what was seen>. Approve to have an agent <the
    action>." **Approve** starts the check for exactly that action and
    nothing beyond it; **Decline** leaves the to-do yours (its wait is
    cancelled). The server adds the approval itself whenever such a to-do is
    armed without one, whenever the words of a to-do with a wait change
    into such an action (an edit; a line says so), and before any check of
    it is claimed (its action, the "after/once/when …" clause taken out, is
    what you are asked about): whether you are asked is not the filing
    agent's choice. Only you take an approval off (**Wait for it** without
    one, from the page), and only while the to-do only looks; the same from
    an agent keeps it. **Have an agent check** on a to-do whose
    approval you have not given is refused (409 `needs_approval`, in a
    batch that to-do is skipped): **Approve** is the one way to an agent
    for it. Approve and Decline are taken only from calls that come from
    the page itself — a request with a bearer token, one relayed from
    another computer, or one without the browser's same-origin header gets
    `403 person_only`, which stops an agent's MCP tool, the CLI and
    ordinary scripts. It does not stop a determined local process that
    forges a browser's headers; the real protection is that a check the
    server starts on its own is told to verify only — and so is a **Have an
    agent check** of a to-do with a wait that does not come from the page
    (as advisory as the same test). What you approve
    is what you read: the click sends the action and a short hash of the
    to-do, and a change since (its text, details, steps or the action) is
    said on its thread and makes the click a 409 "this changed since you
    looked"; one that changes while the approved check is starting is not
    approved (a line says so). A wait is set or re-armed only by **Wait
    for it** (`POST …/wait`) — never by an edit, never by an agent adding
    the same to-do again, and not while an agent check of the to-do is
    starting or working;
  - a check the server starts with no approval opens "MindFlock started
    this check by itself because <what it saw>. Nobody asked you to act."
    and is told to verify and report only, nothing outside the checkout,
    and to name the one action that would need your approval;
  - a PR closed without merging leaves the wait waiting and the to-do yours,
    with that reason, once, and that PR is not read again; a PR the server
    can't read for 30 minutes (a 404, a private repo, no token) makes the
    to-do yours with the reason, once, and is then read every 30 minutes; a
    link that is not a GitHub PR is refused when the wait is set; a check
    that can't start says why, the same way;
  - one to-do, one check: a click on **Have an agent check**, a watcher tick
    and an approval racing on it start one session (each start claims the
    to-do first, and gives the claim back whatever goes wrong), and two
    servers sharing the Assistant folder flip a wait once
    (`todos.json.lock`). A claim nothing finished in 5 minutes is a failed
    start: the to-do is yours again, with "the check didn't start", once.
    If that start does come back (a suspended laptop, a slow create), its
    session is adopted — the check is running again, "It started late: …"
    on its thread, an approval stamped as usual — and a session no to-do
    can take (it was ticked done, or a newer start won) is closed, so
    nothing runs that no to-do owns;
  - a met wait always ends in a started check or a visible reason: when the
    server went down between seeing the event and starting the check, the
    to-do (met more than 5 minutes ago, no check, no approval still asked)
    is never started late — that could double a start that did begin — but
    becomes yours, once, with "the check didn't start (the server
    restarted)";
  - ticking the to-do done, or deleting it, cancels its wait.
  An open to-do with no wait whose words read like it waits on a merge or a
  deploy carries a **suggest** (`{on, pr_url?, approval, why}`, computed by a
  small word heuristic, `addons/todo/suggest.py`); "Ask …", "Decide …",
  "Send <someone> …" and "Talk to …" never do.
- **How Your list shows them** (the To-do extension, `extensions/todo/
  waits.js` for the rules and the words, drawn by `view.js`; chosen by three
  simulated persona studies, `~/MindFlock/ux-lab/orla-ab/WAITS-REPORT.md`):
  - **For you** holds only what the person must act on. First, a card for
    each to-do whose approval is wanted: its text, "It's live (PR #88 merged
    14:02). This changes something outside the code, so it waits for you."
    (the approval is the fact the card states, never a guess from a word
    like "live"), "If you approve, an agent does this once and reports what
    it did. Nothing else:", then the action quoted on its own line — never
    spliced into a sentence, since its words are whatever the to-do said —
    and **Approve** (`/approve {what, seen}`: the action the card showed and
    the item's `approval.token`), **I'll do it myself** (`/decline`: it stays
    yours) and **Not needed** (checks it off, with the usual Undo). A **409**
    (the item changed since it was drawn) says "This changed since you
    looked. Read it again before you approve." in place, re-reads the list
    and redraws the card, so the new action is read before another Approve;
    a start that failed or was busy leaves it unapproved ("Not approved yet:
    the agent didn't start (…). Try Approve again.") with Approve still
    there — and an Approve now whose start failed leaves the wait waiting,
    so no card says "It's live". A 200 with `approved: false` (the check
    started, but the to-do changed meanwhile) says "It changed while the
    agent was starting, so nothing was approved. Read it again." and
    redraws. The card is always drawn from the item the server sends back —
    the server may add an approval itself to a waiting to-do that reads like
    a production change — never from what was sent (`waits.js`
    `approveBody` / `approveResult`; the phone list carries a copy). A 409
    `code: "changed"` carries the item's `what` and `token` now, and the card
    redraws from them at once; a 403 `reason: "person_only"` (a phone or
    window going through another computer) says "Approve this on the computer
    the to-do lives on." A to-do whose wait or check went wrong is here too,
    with the reason under it — "PR #88 was closed without merging.", "The
    check couldn't start: …", "The check didn't start (the server
    restarted).", "The check never reported." — and **Have an agent check
    again** and, while its wait still waits, **I'll do it** (`/wait {cancel:
    true}`: plainly yours; a wait and an approval never change through a
    PATCH). One whose action nobody answered gets the card's answers instead
    — **Approve now…** (asked once in place), **I'll do it myself**
    (`/decline`) and **Not needed** — and never a plain check: nothing but
    Approve starts an agent on it, so the selection bar's **Have an agent
    check** skips it too (`waits.troubleActions`, `chat.canCheck`). A to-do
    whose action the person declined (**I'll do it myself**) is theirs: it
    sits under For you with a quiet "You said you'd do this yourself.", no
    plain check is offered (a declined approval blocks one, as the server's
    `store.approval_unanswered`), and its ⋯ menu (on the phone, a quiet
    button) offers **Have an agent do it after all…**, the same in-place
    Approve now confirm (`/approve {what, seen, now: true}`). Should
    the server still refuse one (`409` / a batch row `code:
    "needs_approval"`), its card says "This one waits for your approval." and
    is scrolled into view. A wait is
    the person's only once the server flags it (`wait.flagged_at`, with
    `wait.error` as the reason); a lookup that is failing but not yet
    flagged stays under Handled for you. A check the server is `starting`
    reads as running ("An agent is checking this now.") for 5 minutes from
    its `check.at`; an older claim never got its session, so it is the
    person's again: "The check didn't start." with Have an agent check again
    and I'll do it (`waits.STARTING_STALE_S`, the server's same rule) —
    whatever its wait says, as the server's `store.handled(item, now)`. Once
    the watcher stops it, the reason is the server's: "The check didn't
    start (nothing reported back within 5 minutes)." The two sides are held
    together by `tests/unit/test_todo_handled_agreement.py`, which writes
    `store.handled` for every wait × check × approval × flag combination (and
    a starting claim fresh, stale and with no `at`) to a table the vitest
    holds `handledKind` to.
  - **Handled for you N**, under the list and always open, is smaller and
    quieter: the to-dos waiting on an event (a clock mark and one line, "An
    agent checks this when PR #3931 merges. Nothing for you to do." / "…when
    it is live (about 5 min after PR #88 merges)…" / "…on Tue 3:00 pm…";
    with an approval, "When PR #412 merges, you're asked to approve this; then
    an agent does it."), the ones whose check is running ("An agent is checking
    this now."), and the ones an agent checked and closed in the last 7 days
    (a tick, "Checked for you: <the report's first sentence>." and **See
    what it found**, which opens the thread at the report). None of these is
    counted: not in Your list's count, the For you count, the Your list tab
    (the badge's `open` less its `waiting`) or the top bar's tooltip, which
    says them apart ("… · 3 handled for you").
  - **A temporary switch**: `localStorage.mf_todo_handled = "folded"` (the
    study's runner-up) draws Handled as two folded lines instead, "▸ Waiting
    on something 3 — An agent checks each of these when the time comes." and
    "▸ Checked for you 1"; anything else (the default, `"open"`) draws it
    open. The phone list reads the same key.
  - **The suggestion.** An open to-do with a `suggest` gets one quiet line
    under it: "This reads like something an agent could check when pull
    request (PR) #3931 merges." (with an approval, "…could do when …, after
    you approve.") — **Let an agent check it then** sets that wait (`/wait`;
    with an approval of the to-do's action words when the suggestion says so
    and it has none yet; with no PR named it opens the form below), **No** is remembered in this browser
    (`localStorage.mf_todo_suggest_no`) and the line never comes back for
    that to-do.
  - **The ⋯ on every open row** opens a small menu in place (never a
    window: the desktop app has none): **Have an agent check this later…**
    (**Change what it waits for…** on a waiting one) opens a form under the
    row — *when a pull request (PR) merges*, *when it is live* or *at a
    time*, a pull request link or a date-time box, and *Ask me to approve
    first* — saved with **Check it then**. The approval goes along only when
    the box changed: ticked asks for one of the to-do's action words (its
    text without an event clause at the start — "After it merges, …", also
    after a label — or at the end — "… after it merges" —, lower-cased, at
    most 300 characters cut at a word; the server cleans them again and the
    list draws its words, never this guess), unticked sends `approval: ""` (the server
    decides, and may keep one), left alone sends none. The box starts ticked
    when the suggestion asks for an approval or the to-do has one; when the
    server keeps one the person unticked, the form stays open with the box
    ticked and "This still asks you first, because it changes something
    outside the code." under it. The words drawn afterwards are the
    server's `approval.what`, never what was sent. While an agent check is
    starting or running the server refuses a new wait (409): "An agent is
    checking this right now. Change it when the check is done." A refusal reads in
    plain words ("Pick a day and time.", the pull request link's shape),
    never the field's own message; **Stop waiting** (`/wait {cancel: true}`) on a waiting
    one; **Approve now…** on a waiting one with an action to approve, which
    asks once in place ("Approve now? An agent does this right away instead
    of when PR #412 merges:" over the quoted action) before `/approve {what, seen, now: true}`.
  - The standalone To-do pane draws the same: approval cards lead its Needs
    you, and Handled for you follows the list.
- **The due reminder** stays: a timed entry still pops up its reminder when its
  time comes, and its **Open the To-do list** button opens the window.
- **Show or hide** the bar in **Customize → Sidebar** like any bar; **turn the
  whole extension off** in **Settings → Extensions**. While it is off, the
  reminder's button and the voice assistant say *The To-do extension is turned
  off (Settings → Extensions)* instead of opening anything.

The window's own code is the extension's (`/extensions/todo/index.js`); the
list's API, its events and the MCP tools agents use to add to it are in
[web-api.md](web-api.md), [extensions.md](extensions.md) and [mcp.md](mcp.md).

## First-run onboarding

One checklist, shown in one place at a time. On a genuinely first launch the
welcome card opens once over the Terminals view's first-run card (below); its **Let's
go** starts the Welcome [tour](#tours) over the checklist. It counts as seen
(the synced `welcome_tour` pref) by **every** exit — **Let's go**, **Skip**,
`Esc` or the backdrop — so it never comes back by itself. UI store state
(`state/store.ts`: `hintsEnabled`, `dismissedHints`, persisted in
`localStorage`) covers the hints; the checklist's state is the server's.

- **Get set up** — with no sessions, and while a required step is still to
  do, the Terminals view shows a card headed *Get set up*, *Three steps to your first
  agent. The rest can wait.* It holds the setup checklist
  (`setup/SetupChecklist.tsx` — the same component the Setup modal renders).
  The steps, their names, order and groups come from the server
  (`GET /api/setup`, `backend/web/core/setup_steps.py` — the same list
  `mindflock init` prints, in the same state), drawn as three groups so the
  few things that matter come first:
  - **Get started** (required): ① **Install Claude Code** — the server
    names the default agent by its product name (`tools_title`); it reads
    *Install the tools* only when the agent is already here and something
    else is missing. The **Install …** button names the agent too (*Install
    Claude Code*); beside it only problems the button does NOT fix (a row the
    install plan covers shows inside *All checks* only). *All checks (N)*
    lists only checks that can block ①–③ (each doctor row's `required`);
    phone, Tailscale, MTU and sudo fixes never show in Setup — they belong to
    Settings → Your phone and Settings → Health → Tools on this computer. A row's *fix:* that is a
    command has a **Copy** button beside it, as the install window and Connect
    GitHub do. Before any payload arrives
    the step shows a skeleton of the install row, then the setup payload's own
    doctor result, never an empty card. **Re-check**. ② **Sign in to your
    agent** (the default agent's **agent card** — the same card Settings →
    Connections, Agents and Custom agents show, with its one next action:
    **Install** → **Sign in** → **Test**; *Using Claude Code · change*; *Using
    an API key instead? Add an API key* — opens Settings → Accounts & limits with its
    add form on **API key** for the default agent, via the one-shot intent in
    `setup/accountsIntent.ts`), ③ **Start your first agent** (*Pick a
    repo folder and say what to do.* **+ New session**, whose dialog has the
    folder browser). ③ ticks only once a session's agent has actually started
    on its task (the activity classifier's first corroborated *working*
    reading), not when a session row appears; until then a session that exists
    says *Your first session is open. This ticks once its agent starts on your
    task.* (or, while ② is not done, that it can't start until you sign in),
    and the step's primary is **Show my session →** (closes Setup and selects
    that session's pane — the focused one, else the first) with a quiet *or
    start another* link instead of a second **+ New session**.
  - **Connect your work** (optional): ④ **Connect GitHub** (*Optional —
    pushing works without it; needed to open and merge pull requests.* — the
    Connect GitHub dialog below) and ⑤ **Connect your tracker** (**Add a
    ticket source** opens Incoming work → Tickets). Each has a **Skip** (and **Show
    again**).
  - **Optional, later** — folded, unnumbered, not counted: one line, *Use it
    from your phone — Set up in Settings → Your phone*. Tailscale, its fixes
    and the QR live on that screen, not in Setup.
  Tour hooks (stable; pinned by `setupChecklist.test.ts`):
  `data-tour="setup-step-<id>"` on each counted step's root (`tools`,
  `agent_login`, `repo`, `github`, `tracker`) and `data-tour="setup-next"` on
  the next step's primary button only (the install button, the agent card's
  **Sign in**, **Show my session →** / **+ New session**, **Connect GitHub**,
  **Add a ticket source**).
  One obvious next action: the server's `summary.next` step is outlined and
  its button is the only accent-coloured one; a done step shrinks to its
  title. The progress line uses the chip's one count (`setupCount`): the three
  required steps (*1 of 3 done · next: Sign in to your agent*), then what
  optional is left (*3 of 3 done · 2 optional left · next: Connect GitHub*).
  **Install …** never leaves you watching a cursor: the window's line says
  what it fetches and a running clock (*Downloading Claude Code… 0:12 — can
  take a few minutes*, from the run's own start, `started_at` on
  `GET /api/doctor/install-state`); on success the window STAYS, with *✓
  Claude Code installed — Next: Sign in* and a **Sign in to Claude Code**
  button that hands over to the agent's sign-in window (the checklist keeps
  step ①'s body mounted while either window is up, so ticking ① no longer
  takes the window with it); after 90 s, or when the run fails,
  shows the commands to run in your own terminal with **Copy** — the same
  commands are always under *Or run it yourself* by the button. A run still
  going after a reload (or in another tab) shows as *Installing… 1:23*
  **Show** in the button's place.
  Steps are marked by the server from the thing itself, never by a button:
  ① and ② by every doctor run (nothing failing but optional extras; the
  default agent CLI installed and its login found), ③ by the first session
  create, ④ when a GitHub credential resolves (a Settings / env token, or a
  signed-in gh), ⑤ by saving the first ticket source, the phone by the owner
  fetching the QR or a phone loading `/m` from off this machine. Connecting
  GitHub or signing an agent in re-reads the checklist at once. The only
  writes from the UI are `POST /api/setup/<step>/skip` (and `/unskip`). A
  step once done stays done. The state is `general.setup`;
  `general.onboarded` is derived from ③ (an older store is migrated on load;
  one that settled the old combined "Connect a tracker and GitHub" step reads
  ④ as skipped). The text a first `mindflock serve` prints at boot (a CLI
  transcript — `report` on `GET /api/setup`) is NOT in Setup; it is the
  folded *First-start report* under Settings → Health → System logs.
- **Setup chip** — once the three required steps are done (or a session
  exists) the card gives way to a compact chip in the sidebar footer reading
  **Setup 1 of 3** (then **Setup 3 of 3 · 2 optional**), until every
  step of the first two groups is done or skipped (the phone, under
  *Optional, later*, never keeps it up). The chip, the doctor chip's **open Setup**, the
  palette's **Open Setup checklist** and the desktop app's `?setup=1` (its
  older spelling `?setup=install`; once, the parameter is stripped) open the
  **Setup** modal, which renders the same checklist (its **Close** sits
  top-right, like every dialog's). The modal never opens
  by itself — not on a failing doctor probe, not on a first load. In a
  phone-narrow window the sidebar is a drawer over the page; any dialog that
  opens (the chip's Setup, Help's rows, …) closes the drawer first
  (`Modal`'s `mf:modal-open` event → `closeDrawerForModal`), so it is never
  drawn under it. The
  doctor chip stays down while the Terminals view card or this chip is showing,
  because both open the checklist that already lists the same checks.
- **Welcome card** (`onboarding/WelcomeTour.tsx`) — round 5 made it ONE card: **Welcome to
  MindFlock**, *MindFlock runs coding agents side by side on this computer,
  each session on its own branch. Three steps and your first agent is
  running.* and one button, **Let's go**, which closes it and starts the
  Welcome tour over the Get set up checklist (on the empty Terminals view; a replay
  with sessions open brings up the Setup modal first). **Skip**, `Esc` and
  the backdrop just close it. It replaced a five-slide tour whose slides
  described a grid, shipping and Incoming work that weren't on screen yet, covered
  the checklist, re-armed itself after two of its exits (*Set up now →*,
  *Open Setup*) and said *You're all set* at 2 of 3. **1.0 (T-085)
  replaced it** with the one welcome card in the corner after the first
  session starts; see [Tours](#tours).
- **Connect GitHub** — the dialog; see [Connect GitHub](#connect-github)
  below.
- **Push failed** — the Push button types `GIT_TERMINAL_PROMPT=0 git push …`
  into the session's shell (whose wrapper exports the connected GitHub
  sign-in as git's helper for github.com), so a missing credential fails at
  once instead of waiting on a Username prompt. When the push's output (kept
  in the worktree's private git dir) shows a missing sign-in, SSH key or git
  identity, a toast says so — *Push failed on [1] api: git has no GitHub
  sign-in on this computer for an HTTPS remote — Connect GitHub in Setup* —
  and clicking it opens Setup (`session.push_failed`).
- **Install …** — above the dependency checklist (the card, the Setup modal and
  Settings → Health → Tools on this computer) whenever something this machine needs is missing. The
  button names what it installs, an agent by its product name, when that's
  short (*Install tmux + Claude Code*, else *Install everything missing*,
  with the full list beside it), and says *asks for your password once* when
  a package-manager or Homebrew step is in it.
  One click opens a terminal running a single script: Homebrew first on a Mac
  that lacks it, one package-manager run for every system package (one sudo
  prompt), then each tool's own installer — including whichever agent CLI you
  chose, not just claude. It works without tmux (a plain PTY — tmux is
  usually what's being installed). Closing the window mid-install doesn't stop
  it (the next click reattaches); when it finishes the checklist re-checks
  itself.
- **Sign in to <agent>** — on the doctor's *agent auth* rows (Setup and
  Settings → Health → Tools on this computer) and on every agent card (Connections, Agents, Custom
  agents, Setup ②), whenever no login was found for a CLI that declares a
  login flow. It opens the CLI's own login in a terminal window
  (`AgentSignIn.tsx`) that lists what the terminal will really ask — for
  Claude Code: *Pick a text style … Choose how to log in … Open the link it
  shows* — and watches the login probe, so it says *✓ Signed in. You can close
  this window.* the moment the login lands. Closing it re-runs the check.
  The login, gh and install terminals are always dark (`.login-term-dark`
  in `dialogs/ConnectGitHub.css`), whatever the app's theme: a CLI's login
  screen is drawn for a dark terminal, and Claude Code's highlighted option
  is light cyan.
  Neither the login nor the install terminal draws tmux's status line.
- **The agent card** (`components/setup/AgentCard.tsx`) — one card per agent,
  the same on Connections (*What you use*), Settings → Agents, Settings →
  Agents → Installed agents and Setup ②: the status pill, one plain line (*Signed in as
  you@example.com*, never a `.claude.json` path) and ONE next action —
  **Install** (not on this computer: the Setup checklist's own one-click
  install, or the copyable command for an agent that isn't in its plan) →
  **Sign in** (installed, no login found) → **Test** (everything else; it
  answers in words: *Found at /usr/bin/claude · signed in as … · answered in
  0.4 s*, or *… · installed, not signed in yet*). The
  default agent's card on Connections adds a **Change agent** button (the
  same button as Test and Docs — Connections has no links) to
  Settings → Agents; nothing points at another screen for the same thing. A
  finished install says *✓ Claude Code installed — Next: Sign in*.
- **Hints** (`onboarding/Hint.tsx`) — small dismissible 💡 inline callouts that
  nudge toward a feature. Each needs a **stable `id`**; dismissing one remembers
  that id (`dismissHint` → `dismissedHints`). A master switch (`hintsEnabled`,
  Settings → General) hides all of them at once; turning hints **back on
  re-arms** every previously dismissed hint (clears `dismissedHints`).

The tours and hints are replayed from the **Help** block at the bottom of
**Settings → General**. There is no sidebar welcome hint any more; the one
first-run hint left in the sidebar points at Customize.

### Tours

The first-run card's last step, *What should it do first?*, offers three
first tasks as chips (`firstrun/StepTask.tsx`): *Explain how this project
fits together*, *Find and fix a failing test*, *Improve the README*; for an
empty new project, which has no code yet, *Set up a starter app*, *Add a
README that says what this is for* and *Ask me what to build, then plan it*
(`EMPTY_CHIPS`, the CLI's `init_wizard.EMPTY_CHIPS` too).

**There is one tour** (SPEC §10.3, decision 83: nothing opens by itself over
your work). After the first-run card's **Start**, the **one welcome** sits in
the corner (`onboarding/WelcomeTour.tsx`; bottom right over the lower bar,
the place and shape of an ask): **Your first bird is flying** — *Claude Code
is working on health-endpoint. Keep working: Needs you tells you when it
wants you.* — **Got it** / **Show me around (1 min)**, and at its foot *Help ›
Show me around starts this tour again. Every page has “About this page” at
the right end of the lower bar.* It
never takes the keyboard (nothing in it is focused, no trap, no page-wide
keys; `Esc` closes it only from inside), and it is not drawn under 600 px.
Every close marks it seen (the synced `prefs.welcome_tour`); a reload is not
a close, so Start's card comes back until it is answered (this browser's
`mf_welcome_pending`). **Help › Show me around (1 min)** starts the tour at
any time (not on a guest link). Afterwards the card
opens only when asked: **Show the welcome again** in Settings → General →
Help, the palette, and the **Welcome** button on the **?** shortcuts sheet;
asked for later it names the focused session.

**Show me around (1 min)** is the coach-mark tour `welcome` (`lib/tours/`,
`TOURS` in `index.ts`): three steps — **About this page** (hook
`data-tour="about-this-page"`; the step centres until the button carries it),
**Needs you** (`#todo-btn`) and **+ New** (`#new-btn`). The coach mark
(`onboarding/CoachTour.tsx`) is a ring around a live control and a small card
beside it — one plain sentence, **Back** / **Next** / **Done**, *2 of 3*,
**Skip tour** — non-modal (`role="dialog" aria-modal="false"`), so what it
points at stays clickable; a step whose target isn't on screen centres the
card; every step is brought into view by the tour itself (`revealTarget`).
`Esc`, **Skip tour** and **Done** end it and add it to `prefs.tours_seen`.

**Gone** (T-085): every tour that opened by itself — on the first open of
New, Settings, Incoming work, Schedule, the Overview (the Canvas), the first
use of the mic (Voice) and the first Behaviors stop (Verify) — the **?** that
replayed each dialog's tour, the **Replay** list in Settings → General → Help,
the palette's *Replay <X> tour* rows, the mic's *Show me how* and the People
tour. The `data-tour="…"` hooks the old tours named stay: [Ask how something
works](#ask-how-something-works) points at them. The Overview's **?** opens
its guide only. What explains a page now is its own **About this page**,
opened only when asked for. The Map tab's coach mark ([The Map
tour](#the-map-tour)) opens only from the Map's **Guide** button.

### What's new

After an update to a release with big features, a **What's new** window
explains them once (`components/whatsNew/WhatsNew.tsx`; the entries are data in
`frontend/src/whatsNew/releases.ts`, the rules pure in `lib/whatsNew.ts`). Each
feature is a quiet row with an optional **Show me** (the Overview, its tour, the
saved routes shelf, the Verify board, Settings → Agents); **Got it**, ×,
`Esc` and the backdrop all record the running version as seen — in the synced
`prefs.whats_new_seen`, so the tab, the desktop app and the phone share it, with
this browser's localStorage (`mf_whats_new_seen`) as the fallback. It never
opens on a fresh install (the version is marked seen; the welcome tour is
theirs — and closing a first launch's welcome marks it seen too, so a
newcomer who closes it before the slow first doctor probe tells What's new
the version is not read as an upgrader), never before onboarding is done or over the welcome card, a tour or a
dialog, and never lists an entry above the running version. Reopen it from the
palette (**What's new**), **Help → What's new in 1.0**, **Settings →
General → Help**, or a click on the version beside the wordmark. Details: `docs/vision/whats-new.md`.

### Feature tips

Now and then a small card beside a control names one feature you haven't used
yet, in one sentence (`lib/featureTips.ts` holds the list and every rule;
`components/tips/FeatureTips.tsx` draws it). The card has a button that does
the thing (**Open To-do**, **Show the Overview**, **Open it** …), **Got it**, and **No more
tips**, plus the feature's shortcut where it has one. `Esc` dismisses it; hover
or focus keeps it up. It never covers the top bar, the tab row (the lower bar),
the bottom bar, a row of tabs or the strip above a list (While you were away,
the sidebar's notices): `placeTip` puts it below its control, pushed past those,
else above or beside it, and a tip with no such place waits (judge 8, finding 7;
`tests/e2e/round8/test_r8_0b_tips_clear_the_bars.py`). It is a note (`role="note"`), not a dialog, and it never
takes focus.

The tips: the command palette, To-do, the rail's Needs-you sort, the pane's
Queue tab, the Overview, Incoming work, Schedule, the phone page (Settings → Your phone) and the
shortcut sheet. Each one retires for good once you use its feature (opening
the dialog, switching the view, picking the tab), whether tips are on or not.

The rules:

- At most one tip on screen, and at most one appearance every 4 hours.
- Nothing in the first three minutes after the page loads (`lib/quietMoment`,
  the rule What moved keeps too; What's new waits only for typing), and nothing before you
  have a session (the first run belongs to the welcome tour and Get set up).
- Never over a dialog, a popover or a tour, never while a text field outside
  a terminal has the focus (a rename in place, a form, the top box), never
  while a terminal or a text box had keys in the last 8 seconds, and never in
  a hidden tab, a pop-out window, a guest view or a narrow window. A tip whose
  control isn't on screen waits. One already up goes the moment a dialog
  opens or a field takes the focus, not at the next 4-second check (newcomer
  judge 5 saw one cover a route's title being renamed, and one left behind
  Recently closed).
- Only on the page a tip belongs to (Terminals, for every tip so far), never
  on Needs you while you answer cards, and only in a quiet moment there: no
  click or key for 30 seconds (`ACT_QUIET_MS`, the pause What moved waits
  for). One up goes when you move to another page (judge 8, a working day,
  finding 9; `tests/e2e/round8/test_r8_0d_tips_wait_on_needs_you.py`).
- Got it, No more tips, `Esc` or the button retire it. One left alone fades
  after 40 seconds and is retired after its third appearance.
- **Settings → General → Help → Show feature tips** turns them all off.
  Turning it back on shows the tips you dismissed again; ones you used stay
  retired.

Everything stays in this browser's localStorage and nothing is sent to the
server: `mf_feature_tips` (`{used, dismissed, shown, last}`) and
`mf_feature_tips_on` (the switch; while unset it follows **Show hints**, so
turning hints off before this release also means no tips).

### Moved hints

When a release moves something, its old place can carry one quiet line that
says where it went, with a link there (`lib/movedHints.ts`,
`components/tips/MovedHint.tsx`). Clicking the link hides the line in this
browser (`mf_moved_seen`). Every hint has a `removeAfter` date at most 120 days
after its release, and a test fails CI once that date has passed, so a stale
hint gets deleted, not forgotten. Each hint names the release whose CHANGELOG
records the move, and the test checks that release exists.

Today there is one: the bell's empty Needs-you place says **Needs you moved to
To-do.** (0.15.4, until 2027-03-08). Moves that already have a lasting pointer
keep it instead: the **Set in Incoming work ›** rows in Settings and the phone page's
*Voice has its own page: Settings → Voice*.

### Connect GitHub

`dialogs/ConnectGitHub.tsx`, `/api/github/*`. One sign-in for opening and
merging PRs, stored as `github.token` (which settings sync shares with your
other computers) — and, once connected, git's credential for github.com too:
every clone, fetch and push MindFlock runs, and git inside every session,
carry it as a per-process credential helper (no keychain prompt, no gh, no
global git config written; see *GitHub credential* in
[configuration.md](configuration.md)). Pushing stays plain git over your own
remote. The dialog has ONE primary path (`connectLayout`):

- **Device flow configured** (an OAuth App client id: the build's constant,
  `github.oauth_client_id` or `$MINDFLOCK_GITHUB_CLIENT_ID`): one **Sign in
  with GitHub** button (a code to type at github.com/login/device); the token
  steps are folded under *Or paste a token*. A pending code has a quiet
  **Cancel** (`DELETE /api/github/device`), so reopening the dialog no longer
  brings an abandoned code back.
- **Not configured**: the three numbered token steps ARE the path — **Make a
  token on GitHub** (a pre-filled classic-token page: `repo`, `read:org`) →
  paste it → **Save & test** (GitHub checks it before it is saved). When gh
  is installed, *Other ways to connect ▸* folds **Sign in with the GitHub
  CLI**: a terminal running `gh auth login --hostname github.com
  --git-protocol https --web` then `gh auth setup-git`, whose window lists
  what the terminal asks, in order (*Authenticate Git with your GitHub
  credentials?* → Enter; the one-time code → Enter opens GitHub; approve), and
  says *✓ Connected as @…* + **Done** once GitHub reports the sign-in (gh's
  token is copied in when the window closes). Closing it before the sign-in
  finished says *Not connected yet. Finish the steps in the terminal, or paste
  a token.*

When the status can't be read the dialog says *Couldn't check GitHub.* with the
reason under it and a **Retry**. *✓ Connected as @…* names where the sign-in
comes from in words (*your saved token*, *the GITHUB_TOKEN variable*, *gh's
sign-in*). After it a **Done** button closes the dialog, back to the
Setup checklist with ④ ticked. *Your name and email for commits* (in the
dialog's step-heading style) shows when git has none — pre-filled from the
account with its private `@users.noreply.github.com` address; **Use these**
writes the global git config (`Enter` in either box does the same, as in
Setup), nothing writes it on its own. **Check I can
push** says what it will ask before the click (*Checks repo → <origin URL>*,
from `push_target` on `GET /api/github/status`), asks that origin for real (a
`push --dry-run` with prompts off), and on a failure names the repo and the
remote with one fix — a command in a **Copy** box (*repo has no remote called
origin yet, so there's nowhere to push* → `git remote add origin <url>`), or a
sentence for anything else. When it fails for want of an HTTPS credential,
**Let git push with this sign-in** runs `gh auth setup-git`, or — only when
git has no credential helper for GitHub — registers `mindflock
git-credential` for https://github.com in the global git config (a 409 when
git already has one). That button is for git run **outside** MindFlock, in a
terminal of your own. Inside it nothing needs clicking: once connected,
every clone and push MindFlock runs, and git in every session, already use
the sign-in as a per-process helper — so macOS's *git-credential-osxkeychain
wants to use your confidential information* prompt no longer appears for
github.com at each clone or push, and **Check I can push** exercises the
same helper a session's push will. Every one of these routes is for the
person at this computer (`privileged()`), never a relayed or anonymous caller.
Settings → Connections' GitHub card links its **Docs** here.

## Make-PR dialog

Clicking **Open PR** opens a branch-picker dialog (`dialogs/MakePrDialog.tsx`)
before the PR is created: a combobox whose dropdown filters the repo's real
branches (from `GET /api/instances/{title}/branches`) as you type, and you can
also just type a name. The session's own branch is flagged and can't be the
target. The **last base chosen per repo is remembered** (`prBaseByRepo`,
persisted) and pre-selected next time (falling back to the server-computed
default); submitting calls `submitMakePr` → `POST /api/instances/{title}/make-pr`.
Under the base field one line says what the PR could break — **⚠ Could break:
9 files in 3 folders (2 tests) — See on map** (the Map's blast radius:
direct importers of the changes, from `lib/mapDigest`; See on map opens the
⚠ Could break layer). It stays hidden while loading and when nothing imports
the changes.

## Favorites

For the sessions you keep coming back to. A session's ⋯ menu → **☆ Add to
favorites** stars it (★ before its name in the rail; the same item, now
**★ In favorites**, unstars it). The **★ Favorites** link under the session
list, beside Recently closed, opens the list of every favorite, open ones
first:

- **open**: **Open** jumps to it;
- **closed**: **Reopen** brings it back from its Recently closed entry with
  the same folder, branch and conversation (as Recently closed's Reopen);
- **deleted / not found**: its folder was deleted with it, or its Recently
  closed entry was cleared; only **Unstar** is left.

A favorite is yours on purpose, so the auto-close sweep never closes it
([mcp.md](mcp.md#finished-workers-close-themselves)), and a rename keeps its
star. Stored per machine in `~/.mindflock/favorites.json` (`core/favorites.py`).

## Searching past sessions and handing off

**Search** lives in the command palette (`Ctrl+P`), not on a page of its own.
Type three or more characters and, after the palette's own rows, it adds up to
eight **Past session: <title>** rows: conversations of sessions on this computer,
live or closed, whose user or assistant turns match (Claude Code and Codex
transcripts). Each row shows the matching words in context and, on the right,
the repo, how long ago and *open* / *closed* / *gone*. Typing a session's name
still lands on its **Focus:** row first; the search rows come last
(`lib/sessionSearch.ts`, `GET /api/session-search`).

Search is **off until someone turns it on**, because it keeps a copy of the
conversations' text in a second file on this computer
(`~/.mindflock/session-search/index.sqlite3`). While it is off, the palette
shows one row instead of results: **Search past sessions for "<text>"** — *Off.
Turn on to index the conversations of your sessions on this computer (it keeps a
copy of their text in a local file)*. Choosing it turns search on (the palette
stays open) and says *Session search is on. The first index takes a few
minutes.*; results appear as the index fills. Without SQLite FTS5 no row is
shown.

The same switch is **Settings → General → Search past sessions** (basic mode
too; the palette finds it as *search past sessions*, *history* or *session
search*; `components/sessionSearch/SessionSearchSetting.tsx`). Under its
explanation a status line reads *Off. Nothing is copied.*, *Indexing your
sessions…*, or *N conversations indexed (5.4 MB)*, plus *indexing…*, *the
index is full, so newer conversations aren't added* or the last pass's error
when they apply; it refreshes every 10 s while on. The switch is disabled
(with the reason as its status) when this computer's SQLite has no FTS5.
Turning it off deletes the file at once and says *Session search is off. Its
copy was deleted.* The setting is `general.session_search` in this computer's
`settings.json`; each computer has its own and settings sync never copies it.

Choosing a result opens the **Past session** dialog
(`components/sessionSearch/PastSessionDialog.tsx`): the title, repo · branch ·
agent · age, the matching snippet with the words highlighted, and the way back:

* **Open session** — it is still running: closes the dialog and focuses it.
* **Reopen** — it is in Recently closed and its folder is still there (says
  *Its folder is gone; continue it in a new session instead.* when it isn't).
* **Copy resume command** — neither, but its CLI can resume a conversation by
  id (Codex): copies `cd "<folder>" && codex resume <id>`.

Under that, **Continue in a new session** (it said *Hand off to a new session*
until 2026-12-15) builds a prompt that lets a new
session pick the work up (`GET /api/session-handoff`): **Short** (the task, the
latest requests, the agent's last reply, the open checklist, the files it
changed, where the folder and the full transcript are; ≤ 8,000 characters) or
**Full** (the same, then the conversation itself, oldest turns left out first;
≤ 60,000). Everything taken from the old conversation is quoted as history, not
orders. The prompt is an editable text box with its character count. **Copy**
copies it; **Start new session** in *<agent>* (the installed agents; the old
session's own by default) starts a session with it as the first prompt — in the
old folder, in place, while that folder exists, else as a new worktree of its
repo — and says *Started <title> — it picks up where the old one left off*. When memory is tight the
dialog shows the server's warning and a **Start anyway** button. The same
dialog opens from a Recently closed row's **Continue in a new session…** (its
tooltip says what carries over), without the snippet.
`Esc` closes it and leaves whatever is under it open.

## Recently closed

One page for closed sessions **and** what they left on disk. "Workspaces on
disk" used to be a second, near-identical list of the same directories seen from
the other end, so the two were folded together: *can I have this work back* and
*can I have this disk back* are the same question about the same directory.
Opened from the **Recently closed** link under the session list, which
shows only while there is something to list (it shares the `recently-closed`
query Verify uses, and refreshes when a session is deleted) or from the
palette's **Recently closed…**; `Ctrl+Shift+T` / `Ctrl+Z` reopen the last one
without it. **Reopen** here says *Reopened <name>*, as `Ctrl+Shift+T` does. Rows come from `GET /api/recent`.
The page leads with the filter and the list, each row's **Reopen** first; the
count and sizes, the sweep and **Refresh** sit in a quiet bar under the list,
and no button is red until you press it: only the question it asks has a red
**Delete**. Forget, Delete, the sweep and its
follow-up confirm in a bar beside those buttons, and failures show in a
bottom-right card — never a browser `confirm()` or `alert()`, which the desktop
app does not implement.

Each row carries both identities — the saved name or else the session's name
first, its branch under it (judge 5 daily 11: the cut-off branch led the row),
then badges for what the directory is (`worktree`, `workspace`, `pr`, `in-place`,
`provisioned`, `copy of the repo gone`, `in use: <session>`), when it was last used
("closed 3d ago" for a session, "used 5d ago" for a leftover directory), and its
size once the second `?sizes=1` pass lands. `Ctrl+F` filters by name, branch,
path or project folder (a worktree row shows the folder it was cut from, so
typing a project's name finds everything closed in it), the sort picker
orders by last used / name / size, and the checkboxes drive the same bulk bar the
other list dialogs use (**Reopen** · **Remove from the list** · **Delete from
disk**). **Reopen** brings back every ticked closed session whose folder is
there in one go (`reopenManyFromList`): the list goes and their rows show at
the click, as one row's Reopen does, and one toast says how many came back
and which could not, and why.

**Often used** sits between the filter and the list: up to five projects
you use often (`GET /api/often-used`), name first and the folder in grey,
`acme/api` and `rig/api` when two share a name. It ranks by how often and how
lately you started or worked in sessions there over the last six weeks, each
use weighing half as much a week later, so this week's project comes before
last month's. Sessions an agent started do not count; a worktree counts for
the project it was cut from; General, inbox, temp and missing folders never
show, and a drive that does not answer in time is left out. Click a project
to open the New window on its folder (nothing starts by itself). **2 open**
goes to the newest session open there. The filter button keeps only that
project's closed sessions in the list ("Nothing closed in acme-api." when
there are none). ✕ **Don't show** hides it in this browser, with **Undo** in
the toast. One project or none: no row. `Ctrl+F` matches these projects too.
Left/Right move along the row, Down goes to the list. Projects on your other
computers are not shown yet.

Two things are deliberately NOT rows. Protected shared infrastructure (base
clones, cache refreshers): not yours to delete, and a row whose only ever action
is "protected" is noise. And any workspace a **live** session is working in: that
one is in the sidebar, and killing a running agent is not something a page about
closed work should offer. The header says how many of each it withheld — and
names the protected ones on hover, with their size — so the disk total is never
quietly under-reported.

A session the server dropped at startup because both its folder and its tmux
session were gone is listed too, never silently lost (`reason: "workspace
missing"`): its row reads *Workspace missing — removed at startup.* and then
*Branch <name> is still in the repo — check it out to recover the work.*, *Its
branch is still in the repo.* or *Its branch is gone too.* (`branch_exists`).

Per row: **Reopen** (a closed session whose directory is still there; a
closed shared-folder session — `peer-<name>-<id>` — shows **Reopen from
People** instead, which opens its card there, since the generic reopen is
refused for it), **Continue in a new session…** (a closed session, not a shared-folder one:
opens the [Past session](#searching-past-sessions-and-handing-off) dialog on
the conversation it had when it closed), **Delete**
(the directory — absent for an in-place session, whose folder is your own repo,
and for a directory a running session shares) and **Forget** (drop the closed
session from the list; the directory stays, and comes back as an on-disk row).

**Delete unused worktrees** is the page's one bulk action and its only git-gated
control (`POST /api/workspaces/prune-worktrees`). It removes every worktree no
session is using and nothing has touched for over a week. What it may take is
decided by the server, twice — once to build the list, again immediately before
each delete — and the rule is structural rather than a matter of naming: the
directory's `.git` has to be a gitdir **file**, which is what `git worktree add`
writes. A repository, a clone, a `_base_*` mirror, a `pr-*` review clone and any
folder git did not make all have a `.git` directory (or none) and are excluded by
that one test; nothing outside MindFlock's own worktrees root is looked at at
all.

It asks twice when it has to. The first confirmation names every directory it
will remove, states what can never be removed, and says what a removal costs: a
worktree's branch and commits live in the repository it came from and survive, so
only what was never committed goes with the directory. Anything holding
uncommitted work — or a detached HEAD whose commit no ref contains — is reported
separately and held back unless a second confirmation says to include it, so
"remove all unused worktrees" never silently does the destructive half of itself.
Rows the sweep would take are badged **unused Nd**, and the button carries the
count, so the number is checkable against what is on screen. When it finds
nothing it says why: how many are in use, how many were used this week, how many
are repositories it will never touch.

<a id="flights-flyways-and-the-sky"></a>

## Chains and the Overview

*Words: this section predates the 2026-11-02 vocabulary (see [Vocabulary](#vocabulary)). Read *flyway* as **saved chain**, *flight* as a **chain** running on a session, *perch* as a **Wait for me** stop and *Checks* as **CI checks**.*

**One route from waiting to landed** (`docs/flights.md` is the design
contract). The words are birds', never planes': a **flyway** is the route a
flock follows — a line of **stops** (the wire's *plan* and *steps*); a
**flight** is one run of a flyway bound to one session (a ticket, a pull
request, an issue, a scheduled job, or something you started by hand); a
**stop** is one box on the line — a *robot* stop MindFlock carries out by
itself (the agent works, commit, push, open a PR, wait for reviews to settle,
wait for checks, verify, a shell command, move the ticket, notify) — or a
**perch**, where the flight perches until you are done and goes on when you
press **Done**. Glossary: *flyway* = the route, *flight* = one run, *stop* =
one box, *perch* = a stop that waits on you. The glyph is a small bird
(`components/flights/Bird.tsx`), never ✈.

**Where it all is — no dialog of its own.** Flights are drawn in the
[Overview](#two-views-terminals-and-overview) (the main area's second view, the top
sidebar's **Terminals · Overview** toggle, `Ctrl+Y`): every session a line, the bird on the
stop each flight is at, what is perched on you in the drawer. **Flyways live
on the Overview's shelf** (below). Incoming work, Verify and Schedule — three sides of the
same journey — are the flat top-bar dialogs they always were: Incoming work's source
cards carry each source's **Flyway**, Verify's checklists are what a Verify
stop perches on, and Schedule lists the **scheduled flyways** beside the
templates. (Overview rounds 4–7 gathered all of this into one Flights dialog with
tabs; round 8 retired it — menus within menus — and its links still land:
[the table under Layout](#layout).) The code is
`frontend/src/components/flights/` (`SkyView`, `SkyDrawer`, `FlywayShelf`,
`FlywayCard`, `FlywayInspector`, `FlywayCanvas`, `FlightStrip`,
`SessionFlight`, `useSessionLine`, `StopParts`, `controls`, `useWaiting`; CSS
prefix `fl-` — the kit in `Flights.css`, the palette / inspector / trigger in
`FlywayInspector.css` — and the Overview's `sky-`), with the pure rules in
`lib/flights.ts`, `lib/flightDiagram.ts` and `lib/skyLayout.ts` and the
routes in `lib/flightsApi.ts`.

**The flyway canvas** (`FlywayCanvas.tsx`, its model in
`lib/flightDiagram.ts`). Every flyway and every flight is drawn the same way:
stops as boxes on a line, read left to right, with the connectors drawn
between them (curved lines with an arrowhead) — no ports, no manual wiring:
the order *is* the sequence. Each box has its kind's icon, its title and one
line of config (*push*, *10 min quiet*, *who: agent*, *2 items to tick*); a
perch is rounder, outlined in gold, with the bird on its branch. Empty space
pans the line (scroll, or drag it with the mouse); below ~520px wide (a phone,
a narrow pane) the line runs top to bottom with compact boxes. Live, the same
boxes say where the flight is: done boxes dimmed with ✓, the current one
glowing — gold when perched on you, green while the flock works, red when
halted with the reason in the box — skipped ones struck through, pending ones
outlined. A perch that is waiting on you opens wide in its box: its text, its
checklist (ticking every item enables **Done**) and **Skip** (a halted stop:
**Retry** / **Skip**). Every live box has a ⋯ (shown on hover): **Jump here**,
**Retry** on a halted one, the flight's **Pause** / **Resume**, and **Cancel
flight** (asked inline; the session is kept).

**The session diagram.** A flight is not only a list of stops: each session's
canvas is a *systems diagram* of what it is and what it is about to do,
composed from the `/api/instances` rows alone
(`lib/flightDiagram.ts` `sessionDiagram(rows, title)`): its **parent** above
(click = go up), the **session box** (its state chip — Working, Idle, Perch:
…, Needs you — and its headline), its **children** branching below on a
vertical branch, each with its own state and a mini ladder (its flight's or
its fast-track's dots; click = open it), then the line: the **fast-track's
rungs** as boxes when ⏩ is armed and there is no flight (commit → push → PR →
merge up to its depth, done rungs ticked from the session's git stage, the
next one glowing, a halted one red with the reason — the same boxes as ship
stops), or the **flight's stops** when it flies one, and always a trailing
**+ Tack on a stop**. The + opens the stop palette and also offers **Fly a
flyway** (all of a flyway's stops). Tacking a stop on a session with no flight
starts an ad-hoc flight of it (`POST /api/flights/start {title, steps,
absorb_fasttrack: true}`) that takes over the armed fast-track's remaining
rungs, so the ladder's boxes become the flight's without a jump; on a live
flight it appends (`POST /api/flights/{id}/steps`), and a **+** between two
pending stops inserts there (only after the current stop). A pending stop
opens in the inspector and is edited in place (**Save stop** — `PATCH
/api/flights/{id}/steps/{sid}` — or **Remove stop** — `DELETE`; Delete on the
box too); done and current ones open read-only. Toggling ⏩ on a session
therefore shows up as boxes appearing on its line.

**No native controls.** Nothing in Flights is a native `<select>` or a bare
field: enum choices are the New dialog's segmented control (`Seg`, `.rt-seg`)
or a wrapping chip row (the flyway choice, the agent), free text uses the New
dialog's field look (`.fl-input` — its radius, border, background and focus
ring), a prompt its prompt box (`.fl-prompt`), a number a field with its unit
beside it (*10 min*), a yes/no a switch chip (`components/flights/controls.tsx`,
styled in `FlywayCanvas.css`).

**The flyway shelf** (`FlywayShelf.tsx`, at the foot of the Overview; folds to
its head, remembered per device as `mf_sky_shelf`). The saved flyways as
chips, built-ins first — each its name and a row of stop dots (a perch's dot
gold) — and **+ New flyway**. **Drag** a chip onto a line to fly it there,
press its **Fly** to fly it on the focused line (or pick one), or **press the
chip** to open its card. The palette's **Flyways…**, Schedule's **Edit in the
Overview** and an old `#flights/flyways/<id>` link open the Overview with the shelf
open (`useUi.showFlyways(id)` — and that flyway's card; `"new"` a fresh one).
On a phone the shelf sits under the list of lines.

**The flyway card** (`FlywayCard.tsx`, floating on the plane — in the list on
a phone): where a flyway is made, edited, reset and deleted. Its name, then
the flyway on the canvas: drag a box to reorder it (pointer events, mouse and
touch: the picked box lifts, the others slide, the drop snaps into the line
and the connectors redraw), or select it and press ← / →; **Delete** removes
it, **Enter** opens it. **+** between boxes (on hover) or at the end opens the
stop palette under the canvas: **The flock does** (robot stops) and **You
do** (perches), each with its kind's summary. **Describe a stop…** sends a
sentence to `POST /api/flights/describe` and appends the stops it answers
with, highlighted until **Save**. The selected stop's **inspector** (never a
modal): its title, its kind's fields in the controls above, **If it fails**
(stop and tell me · hand it to the agent · skip it · ask me), and **←
Earlier** / **Later →** / **Duplicate** / **Remove**. Then **Takes off: <how>**,
folded to that line (open on a scheduled flyway; `FlywayInspector.tsx`): by
hand · ticket · pull request · issue · schedule — a schedule's days as chips,
its time / date / cron as fields with the server's preview line, and a
**Paused** switch — and, for by-hand and scheduled flyways, the session
defaults (repository with Browse…, agent as chips, model). **Save & fly on…**
saves and asks which line to fly it on; **Save** keeps the card open on the
saved flyway; **Cancel** with unsaved changes asks first, inline (*Discard the
unsaved changes?*). Its **⋯** holds **Reset to default** on a built-in (puts
it back the way MindFlock ships it) and **Delete flyway…** on one of yours
(asked inline: *Flights already in the air keep their own copy of its
stops.*).

**A source's flyway** — each ticket source card on [Incoming work](#incoming-work) (under
*Where it goes*, beside Fast-track) and each PR / issue repository card has a
**Flyway** chip row: the flyway its items fly — *Default · <the kind's
built-in>*, cut at the card's Fast-track, or any other flyway. It saves as
`plan` on the source (`PUT /api/settings/ticketing/sources`) or as
`github.repo_settings[repo].plan` / `github.issue_repo_settings[repo].plan`,
and the waiting items from that source (the Overview's Incoming work lane and its drawer)
start on it unless their own chips say otherwise
(`components/flights/PlanSelect.tsx`; hidden on a server without flights).

**Scheduled saved routes** are listed on [Schedule](#incoming) under their own
heading, with **Run now** and **Edit** (opens it in the Overview).

**The pane's Flight tab** (`SessionFlight.tsx`; header item `flight` in
Customize → Pane header, after Map). It shows once the session has a diagram
worth drawing — a flight in the air, workers, a parent, or an armed
fast-track (`hasSessionDiagram`) — with a gold **!** badge while the flight is
perched on you or halted; the session ⋯ menu's **Fly a flyway…** opens it on
any session (and **Open on the canvas**, in More ▸, switches to the canvas on
this session's line alone).
It draws the session diagram full width (the perch where the flight is opens
wide, with its checklist and Done / Skip) with the bird on the box it is at,
the flight's name, progress and ⋯ above it — and **Open in the Overview** at the
head's far end — the palette and the inspector under it. With nothing
on the line yet it also lists the flyways as cards (**Fly this flyway**,
built-ins first, the stops as tiny boxes) and **Describe a flyway…**, which
turns a sentence into a flyway (`describe want=plan` → saved → flown on this
session right away).

**The pane strip.** A session in a flight shows one line above its pane body,
in its own row under the pane header (not inside it: the header hides chips):
the bird · `Ticket to merge · Step 4 of 6: Reviews settle (4m)` — a button that
opens the **Flight** tab (the tile's chip says the state once; the strip says
the step, why when it is halted or waits on you, and the actions) — gold when the flight is perched on you, with
**Done** / **Skip** (and the perch's tick boxes) inline and a ⋯ for **Pause** /
**Resume** and **Cancel**. While the flight drives the session (running,
perched on you or paused) the guided next-step button and the ⏩ fast-track
toggle are hidden — the flight owns the ship ladder and the strip is the next
step — and both come back once it halts or lands. It reads the session row's
`flight` field, and the full flight from the flights query for the elapsed
time and the checklist.

**The rail and the bell.** A flight perched on you is a Needs-you state
(`lib/sessionState.ts`, reason `flight_you`, notify rule `flight_needs_you`):
the row's chip says **Perch: <stop title>** in the gold (width-capped with an
ellipsis so the row's name stays readable; clicking it opens the bell), a
paused flight's chip is a calm **Paused flight**, and the bell lists it as
**Perched on you: <stop>** with **Done**, **Skip** and **Open ↗**
(`outbox/WaitingRow`; `lib/needsYou.ts` `withFlightYou` adds the row from the
session's own `flight` field until the server's outbox lists it).

**Every start opens its session** — a waiting item's Fly, a flyway flown from
the shelf or Schedule's **Fly now**, a template's Run now:
`selectSession(title)` as soon as the row exists.

**Live.** `useFlights` / `useFlightPlans` / `useFlightKinds`
(`state/queries.ts`) poll every 5 s while a flight is in the air (30 s
otherwise, 2 min on a server without the routes), and `flight.changed`,
`flight.needs_you` and `flight.finished` refetch at once.

**Keys and the palette.** `Ctrl+Y` switches to the Overview (and back); `Alt+I`,
`Alt+V` and `Alt+S` open Incoming work, Verify and Schedule. The palette has
**Switch to the Overview** / **Switch to Terminals**, **Stops…** (the Overview
with its shelf open) and **Learn the Overview** (the Overview guide), beside **Incoming work…** (and each Incoming work tab), **Verify…**
and **Schedule…**.

**Selecting stops in a chain** (the Overview and a pane's Route tab alike,
docs/flights.md "Selecting stops in a chain"): Ctrl+click (⌘ on a Mac) takes
a stop or group in or out of the selection, Shift+click takes every stop from
the last one clicked; Delete / Backspace removes them (one Undo), and dragging
one of them onto another stop moves them all right after it, in order. Esc or
a click on empty space lets them go. On the Route tab the selection bar sits
docked at the top.

**The Overview tour** (`lib/tours/sky.ts`, id `sky`; the ? at the end of the Overview's
toolbar, and by itself once, the first time the Overview is shown in the calm
first hour) walks every surface in the order a newcomer meets it, one plain
sentence each: the Terminals view · Overview toggle (`view-sky` — the sidebar View row's Overview
chip on desktop, the bar's toggle only on a phone; with the desktop sidebar
hidden the step has no target and centres its card) · a line's bar (drag it, ⋯)
· the boxes (the session box opens the real terminal) · the bird (click halts
or carries on, drag jumps) · a stop's hover toolbar · a stop's dialog · the
shelf (default blocks, saved stops, All blocks…) · a grounded line (drop a
block on empty space, attach the Session chip) · selection (marquee, Group into
a stop, Save as a route…) · the Drag / Click tools (V / H / Space) · Delete
· the Incoming work lane · zoom and Fit (0 / 1 / + / −) · the ?. A selector list
matches in document order and the top bar comes first, so no step falls back
to the toggle (it would always win): each target is the element's
`data-tour="sky-…"` hook plus today's class on the same element, and a step
whose element isn't on screen — an empty space, no flight, nothing selected —
centres its card. The grounded-line step falls back to the shelf, which sits
after every line.

**The Overview guide** (`components/flights/SkyGuide.tsx`, a wide `Modal`,
`#sky-guide`): the long version. A list of sections on the left — What the
Overview is · Lines and boxes · Stops and saved stops · The bird · Halt points and
Remove · Grounded stops · Selection · Tools and the keyboard (a table of
every Overview key) · The Incoming work lane · Where things are saved — and the chosen
section on the right, each with a small inline sketch drawn in
`currentColor` and the theme tokens; ↑ / ↓ walk the list, Back / Next walk
the pages (no tour to replay since T-085). Its open flag is
its own small zustand store (`useSkyGuide`, `openSkyGuide(section?)`,
`closeSkyGuide()`), so the Overview's **?** and the
palette's **Learn the Overview** (which shows the Overview first) both reach it; the
Overview mounts `<SkyGuide />`, which renders itself from that store.

**The phone** (`/m`) has no canvas: a session perched on you gets a card under
its plan card — the bird, *Ticket to merge · Perch: Approve the merge* — with
**Done** and **Skip**.

## Two views: Terminals and Overview

The main area shows your sessions one of two ways, and they are the **same
sessions, the same selection, the same open tabs** — only the drawing
changes. **Terminals** lays each session out as a pane (its terminal and tabs,
side by side). The **Overview** (`components/flights/SkyView.tsx`, `Sky.css`; the
pure rules in `lib/skyLayout.ts`, the switch in `lib/viewMode.ts`) draws each
one as a *line* floating on one open canvas — its session box, its workers,
its fast-track rungs or flight stops, the bird where it is — so you see where
everything is and what comes next. The rail, the top bar, the bell, every
dialog and the mic stay exactly where they are; App renders `<SkyView/>` in
the Terminals view's place while `useUi.view === "sky"` (per device, `mf_view`).

### The isomorphism

Every row is a rule the code keeps true (pinned in `skyView.test.ts`):

| In the Terminals view | In the Overview | What makes it one thing |
|---|---|---|
| a session's pane | its line | one per session, keyed by title; hidden helpers (`hidden_by`) are in neither |
| the focused pane | the focused line | `useUi.focused` is the only selection: pressing a line's bar or box selects it (`selectSession`, as a pane click does); selecting anywhere — the rail, the bell, `Alt+1…9` — brings its line into view (centred if off screen, flashed) |
| the pane's open tab | the line's opened session box | the box *is* the session's `Pane`, reading the same `lastTab[title]`: the Terminal tab you had open in the Terminals view is what the box opens to, and back |
| a terminal | the same terminal | terminals live in `lib/terminals`' registry, so a pane mounting in the other view adopts the same xterm — never re-attached |
| View **1** | **1** — fit the focused line | entering the Overview from a grid at 1 fits the focused line; `1` in the Overview does it again |
| View **2 / 4 / 9 / Auto** | **Fit** — every line | entering from any other size fits them all; `0` does it again |
| the bell's needs-you rows | the drawer's **Perched on you** | the same data (flights perched on you or halted, due checklists) |
| New session dialog | the same New dialog | `Ctrl/Alt+N` and the top bar's **New** open it everywhere; from the Overview the session lands in a free spot in view (`dialogs/newSession/landing.ts`) |
| the ⏩ fast-track | the ladder's boxes on the line | arming ⏩ draws its rungs on the line; tacking a stop on takes them over |
| Incoming work's sources | the Incoming work lane | the same sources and waiting items, at the plane's left edge |
| a grid with one pane (View 1) | **This session** | the Overview's This session is exactly the focused session's line alone |

None of it rests on a dialog: the view is `useUi.view`, the switch is
`lib/viewMode.ts`, `#sky` is parsed on its own (`parseViewHash`), and the
drawer opens Incoming work and Verify directly. Only the retired Flights dialog's old
`#flights/…` links go through the store's `openDialogFor("flights", …)`,
which routes them (`legacyFlightsRoute`).

Switching keeps the selection, the Overview's camera (where you had panned and
zoomed — only an untouched camera refits), the drawer and the shelf, and the
grid's own scroll. When the focused session sat outside a capped grid
("1", "4"), coming back selects it again, so it gets a slot instead of the Terminals view
focusing something else.

**The transition** (`installViewFlip`). The store change is seen before React
paints the other view, so each session's rectangle on screen — its pane, or
its line — is measured then; once the other view has laid out, a ghost of each
(at most 12, the focused one first) flies from the old rectangle to the new
one in ~250 ms while the new view fades in over 150 ms. With
`prefers-reduced-motion` neither happens: the views just swap.

### Switching

All through `lib/viewMode.ts` (`setView`, `toggleView`, `showInSky`):

- **The sidebar's View row**, at its foot, one line at the default rail width
  (`ViewRow` in `Sidebar.tsx`). At its end, the three views as **one segmented
  control of icons**: ⊞ Terminals, the bird the Overview, the card stack
  Decisions. No words on the buttons: each is named by its aria-label and its
  tooltip (the view's name, its old name once — *Overview (was Sky)*,
  *Terminals (was Grid)* — its blurb and its shortcut). The active segment is
  filled; the Overview segment wears the count of what needs you (nothing at
  zero). The Overview segment is `data-tour="view-sky"`. At its start,
  **Terminals' pane counts** `Auto 1 2 4 9`, only while Terminals is the view
  (a number sets how many panes show), under a quiet caption, *Panes on
  screen* (`#vm-caption`, shown only with the numbers — alone they read as
  page numbers; a simulated preference test chose the caption 20–0, and the
  bare numbers 19–0 over mini grid glyphs); in the Overview and Decisions the
  start just says *View*. The row is always there: the calm first hour hides only
  the numbers (unless a count other than Auto was picked), never the views.
  Before the usability round (2026-12) the row read
  `View  Auto 1 2 4 9 │ ⊞ Grid  🐦 Sky  Decisions` with a word on each view
  button, and at the default width the 9 fell off the end.
- **The top bar's Terminals · Overview toggle**, beside New — the same pair, worn only
  on a phone-narrow window, whose sidebar is an overlay and which has no
  `Ctrl+Y` (glyphs only there, and the last thing a narrow bar folds — into ⋯,
  after Settings, Schedule and Verify, as *Switch to the Overview / Terminals*). A
  desktop window never wears it on the bar, not even with the sidebar hidden
  (`Ctrl+Y` and the palette switch there), so the only toggle on screen is
  the sidebar's. The perched-on-you count rides wherever a toggle is: with a
  desktop sidebar hidden it is on no bar (notifications and the drawer still
  carry it).
- **`Ctrl+Y`** — from anywhere but a text field or behind a dialog (a terminal
  included).
- **The palette**: *Switch to the Overview* / *Switch to Terminals*.
- **The URL**: `#sky` is the Overview, `#sky/<title>` the Overview on that session
  alone (This session), no hash the Terminals view. A switch replaces the history entry
  (Back is for leaving a surface, not undoing a toggle); a dialog opened over
  the Overview closes back onto `#sky`. Old `#flights/sky/<title>` and
  `#flights/board` links open the view and are rewritten to `#sky…`.
- **Open on the canvas** (the session ⋯ menu's More ▸; the pane's Flight tab **Open in
  the Overview**): the Overview on that session's line alone. A line's ⋯ **Open in
  Terminals** goes back with it focused.

### The Overview

**Pan and zoom.** The Overview is one plane under one `translate(x, y) scale(z)` —
no library. Drag on empty space to pan (mouse or touch); the wheel or a trackpad
scrolls it; **Ctrl/⌘+wheel** or a pinch zooms about the pointer, from 40% to
200%. **Space**+drag pans from anywhere (even over a line). The toolbar's zoom
group: **−**, the readout (*100%*, its menu: Fit all, Fit selection, Fit the
focused route, 50 % · 100 % · 150 % · 200 %), **+** and **Fit**; the ⋯ holds the
tools (Select V / Pan H) and Tidy (T). Under 90 % a route card reads at a
glance: it drops detail (summaries, reasons, timers) and keeps stop names,
its one state chip and a stop's buttons at a legible size (docs/flights.md
"Reading the Overview at a glance"). The background is a faint dot grid that scales and pans
with the plane — a dark Overview in the dark theme, a white expanse in the light
one — with, if you turn it on (Settings → Appearance → **Birds in the Overview**,
off by default), a flock drifting behind it (`SkyFlock`; paused while a line is
being dragged, and no birds at all under reduced motion). The weather's
clouds and night tint show either way.

**Lines.** Each session is a line (`SkyLine`): a title bar — the bird, the
name, its state chip, a 📌 when you placed it by hand, a size control and a ⋯
(**Open the box** · **Open in Terminals** · **Show only this line** · the size
· **Tidy this line** · **Fly a flyway…**; on a line with a route, that
route's **Pause** or **Carry on**, **Stop the route** (asks first) and **Fly
again**, the same items as the pane strip's ⋯; **Close session**) — then its
session diagram on the flyway canvas (`sessionDiagram`: the session box, its
workers branching below, the fast-track's rungs or the flight's stops, and the
trailing **+ Tack on a stop**), then, opened, its session box as the real
pane. A new session appears in place on the next poll; a closed one's line
fades away.

**Reading a line at a glance** (2026-11-20). The bar says the session's
state (its chip), then where the route is — "at Verify · 2 of 4 steps done",
never the chip's word twice ("Halted · at CI checks · failed: …", "Paused
route · before Open PR · your halt point") — then for how long ("for 12
min", hover for the clock time; nothing in the first minute), or "route
finished 15 min ago" on a route that landed (`lib/lineTime` `routeClock`).
The agent tile's chip is the **agent's** own state (Working, Idle, Question,
Offline…): where the route waits is drawn on that stop (the bird, its
buttons) and said on the bar, never on the agent. A stop that waits on you
and is not a Wait for me says what it waits for ("2 steps for you to check,
then confirm"), its settings moving to its tooltip. The pane's Route strip
reads the same way.

**What it is for, what it is on, where it runs** (UX unity pass 2,
2026-12). Under the bar, a card's subtitle is the session's **purpose** (the
rail's second line, `taskLineOf`), never a status. The agent tile names the
**step** the agent is on — the current agent stop's title, "Fixing Run the
tests" in a fix loop, else the state table's word (lib/stateWords): Working /
Question / Permission / Idle / Asleep / Offline — with the CLI's name on hover,
not "Claude" on every card. A sub-session's tile reads its purpose; its bird
sits at the right end of its bar, never over the name. A route from another
of your computers wears that computer's name on its bar (⌂ *Ethan's Mac mini*),
and the Overview lays this computer's routes out first, then each other computer's
routes together.

**Nothing floats over the cards.** A 32 px band under the canvas holds the
off-screen pills (one row: the ones that need you first, then the rest; each
pill is the session's name with its state chip, and its tooltip says which way
it lies; a pill that does not fit drops out whole) and the minimap's glyph;
the shelf's Stops tabs ride its left end. The open minimap still folds itself
while it would cover a route. With the Needs-you drawer folded, its **Needs
you** tab (with its count) leads that band: there is no second rail down the
right edge. **Fit** fits everything only while card titles stay at least
11 px on screen (62%); past that it stops at 62%, anchored top-left, and you
scroll to the rest. The zoom readout writes the sign without a space.

**One chip, one button family on the Overview** (UX unity pass 3, judge pass 2
M3, M6/M7, m7). Every state chip on the Overview (a card's bar, the agent tile, a
worker's sub-frame, the band's pills, a Verify stop's mark) and in the
finder is the shared `StateChip` (`components/ui/StateChip`) in the table's
words (`chipOf` / `STATE_WORDS`): **Paused**, not "Paused before Push";
**Step failed**, not "failed"; **Agent closed**, not "Not running"; **Ready to
check**. The detail moves beside the chip, on the bar's where line ("before
Push · your halt point"), or into its tooltip. The Overview's buttons, the tile's
Route strip and the Verify card wear the shared family (`btn btn-primary` /
`btn btn-secondary`, small on a card); in a row that needs you the first
action is primary, and a Wait for me's **Done** stays the accent while it waits
for its ticks. The stop builder at the Overview's foot starts folded (its
**Stops ▴** handle opens it, and an opened one stays open, `mf_sky_stops_folded`),
so it shows while you build a route, not all the time. The Incoming work card's
title and empty line counter-scale with the zoom, like the cards' names.

**Sizes.** A line is **compact**, **normal** or **wide** (its bar's size
control cycles them) — bigger shows more of each box's text — and an opened
box has its own width and height. The auto-layout places lines at the size
they report (`onMeasure`), so wide lines and open boxes get room.

**Placing and Tidy.** Lines you haven't moved are packed (`placeLines`):
newest first, each at the top-most then left-most free spot, wrapping at the
width whose Fit shows them largest, never on top of another line. They flow
again on every Fit and when the Canvas first opens — not while you drag, pan
or have a menu open (docs/flights.md "As built: the Canvas fills the
window"). A session coming or going moves no other line: a new one goes into
free space, a closed one leaves its room, and back from Terminals every line
is where it was (kept for this visit); Fit or Tidy packs them again. Drag a line by its bar and it stays where you drop it
(pinned). **Tidy** in the toolbar (or `T`) forgets every pin and the lines
slide back to their organized spots; a line's ⋯ **Tidy this line** does it for
one. All of it — spot, pin, size, open box — is remembered on this device
(`localStorage` `mf_sky_layout`, keyed by session title; the older
`mf_sky_pos` positions are read once, as pinned lines).

**Keys in the Overview** (while nothing that takes keys has the focus): arrows
pan (Shift: further), **+** / **−** zoom, **0** fits every line (no smaller
than 62 %), **1** the
focused one, **T** tidies, **Enter** opens the focused line's box, **Esc**
closes it (first folding a new-session or flyway card away), Space+drag pans.
A terminal in an opened box keeps every key it gets.

**Views** (the toolbar's chips): **All** — every session on its own line,
workers too; **Mine** (the default) — top-level sessions, their workers folded
into their parent's line; **Perched on you** — only lines waiting on you (a
flight perched on you or halted, or a session that needs you); **This
session** — the focused session's line alone, centred and fit
(`#sky/<title>`). **Find a line…** filters lines by name or task; Enter selects
the first. The chosen view (not This session) is remembered per device
(`mf_sky_view`).

**Build from the space.** Double-click empty space — or **+ New session**, the top
bar's **New**, or `Ctrl/Alt+N` — and the one New dialog opens; the session it
makes lands at the free spot nearest where you double-clicked (else the middle of the
view), inside the view, pinned. A full view keeps the spot itself, so the new
line is never out of sight. To add to a line, press its **+**.

**The bird.** On every line a bird (~22px, the Flights glyph) stands on the
active box (`birdPerch` in `lib/flightDiagram.ts`): the flight's current stop,
else the fast-track's current rung, else the session box while its agent works
(or asks you something); no bird when the session is idle with nothing armed.
It bobs while the flock works, sits gold and still when perched on you, red
when halted, grey when paused, and when the flight moves on it hops to the
next box.

**Flyways from the Overview.** The shelf at the Overview's foot (**Flyways ▴/▾**, folds
away, remembered as `mf_sky_shelf`; `FlywayShelf`) lists your flyways: fly one
on the focused line (`POST /api/flights/start {plan_id, title}`), or — with no
line focused — pick the line from a row of chips; **drag a flyway's chip onto
a line** to fly it there (the line under the pointer lights up; the chip
carries `application/x-mindflock-flyway` = the flyway's id). **New** and
**Edit** open a flyway card on the Overview (`FlywayCard`) in the middle of the
view.

**The Incoming work lane** (`IntakeLane`) is pinned at the plane's left edge — it
pans and zooms with the Overview — and draws the ticket, PR and issue sources as
source blocks with their waiting items and arrows to the lines they started.

**The drawer** at the right edge (`SkyDrawer.tsx`, **Perched on you**, folds
to a slim tab; remembered per device as `mf_sky_drawer`) keeps everything the
old Board listed: **Perched on you** — each flight perched on you with its
perch block (the checklist, **Done**, **Skip**) or halted (**Retry** /
**Skip**, and the reason), its name a button that selects its line, and
Verify's due or failing checklists (a row that opens it in Verify);
**Waiting to fly** (folded) — the eligible tickets, PRs and issues with their
kind badges, the flyway chip row and **Fly** (empty: *Incoming work ›* opens
Incoming work); **Landed** (folded).

**Flow polish (2026-11-10).** What the Overview does now, on top of the rounds
above (details in docs/flights.md "Flow polish"):

- **Tools.** The two tools (in the toolbar's ⋯ since 2026-12; a **Pan (H) ×**
  chip shows while Pan is on) are **Select (V)** (a drag on empty space
  selects; a route moves by its bar; hold Space to pan) and **Pan (H)** (a drag
  anywhere pans; a click focuses a route or selects a stop; Shift+drag
  selects), remembered as `mf_sky_tool`.
- **Every stop says what it is doing or why it waits.** A running stop's tile
  shows the server's note ("3 new review comments for the agent"), its
  settings in the tooltip. A failed stop handed to you reads "Failed: …" with
  Retry, Let the agent fix it and Skip; a paused route's stop reads "Paused
  by you" or "Your halt point" with **Carry on** and Skip; a Verify stop that
  couldn't finish shows its reason with Retry and Skip, and its tile uses the
  pill's words (Verifying, Confirm verified, Verify failed, Verify blocked,
  Verified). A paused route's frame is a calm dashed outline.
- **Routes with no session** (free runs) are followed and un-stuck like any
  other: a chip (Halted with the reason, At your halt point, Paused, Needs
  you, Running), the remedies on their tiles, a read-only stop dialog with
  the same remedies, and a place in the Needs you view.
- **The Needs you drawer** says why each route waits, shows *Loading…* on its
  first read and *Can't reach the server — this list may be out of date.* on
  an error (*Nothing needs you.* only after a read that worked), and while the
  routes can't be read the Overview's toolbar says *Can't reach the server — routes
  may be out of date.* whether the drawer is open or not; pressing a
  route flies the camera to it (switching to All when the view doesn't draw
  it). One Verify is one row.
- **Saving routes.** A session's route menu has **Save as a route…**; a route
  with no session asks for its name in an inline field (checked like a rename,
  never `window.prompt`); a line from a saved route offers **Save to “<name>”**
  and **Save as a new route…**; the selection bar and the group dialog say
  **Save as a route** too; a saved route's menu (on the shelf, and its ⋯ in
  **All stops…**, docked or floating) has **Edit its stops**,
  which places an editable copy on the Overview under a bar *Editing “<name>”* with
  **Save** (it writes back, then takes the copy off). Every save's toast ends
  *— routes already running keep their own copy*. With no saved routes the
  shelf says what a route is and offers **Start a route**. **Reset to
  default** on a built-in saved route has **Undo** on its toast, which saves
  your version back.
- **Removals ask, or undo.** Removing the stop a route is at asks *Remove
  “X”? The route is at it right now…* wherever you remove it from (the tile's
  Delete / ⋯ / 🗑, the stop dialog's **Remove**, a group's Remove, a sub-step's
  🗑); removing a stop of a finished route asks *Clear the finished route? Its
  record goes.*; ■ on a route with no session asks *Stop this route?*; and
  discarding a default-stops edit has **Undo**. ▶ on a route with no session
  reads *Starting…* and can't be pressed again until the run begins.
- **The keyboard reaches a stop's menu**: with a stop focused, the Menu key or
  `Shift+F10` opens it (Jump here, the halt point, Loop back to…, Run in
  parallel). A prompt typed in the Overview's New session card survives `Esc` or a
  click away and is there the next time the card opens, until a session is
  created from it.
- **The stop dialog** (`StopDialog.tsx`) of a stop that is halted, waiting on
  you or on a paused route leads with the state chip, the reason in plain
  words and what the stop asks of you, then the **remedies**, the one that
  usually works as the primary button (Retry for a failure, Carry on for a
  pause, Confirm verified for a Verify sign-off; Retry and Skip for a Verify
  check that couldn't finish); its settings fold under **Its settings**.
  Retry, Skip, Fix, Done and Carry on close it once the server accepts them.
  The current stop is editable when it failed or the route is paused before it
  with nothing run ("Save, then Retry/Carry on runs it with these settings";
  it stays open after Save, and unsaved edits are saved before Retry, Carry on
  or Fix). A refused value shows the server's sentence at the top of the form,
  labelled with the field; a Command stop with an empty command says *Needs a
  command* as you type; an empty Agent prompt is fine, and the read-back
  sentence says what it does (*The session's agent carries on with its
  task…*). Esc, the backdrop and Cancel ask *Discard your
  changes?* (**Keep editing**) when the draft changed; if the route reaches
  the stop while you edit, the dialog says *The route reached this stop — your
  changes can't be saved now* and keeps your text on screen, read-only.
- **Stop options** carry a hint each — what it does, its default and its
  range (number fields are clamped to it) — and "If it fails" explains the
  pick under it ("Let the agent fix it" tries up to 2 rounds). A Wait and a
  Wait for me cannot fail, so they offer no "If it fails". The form opens
  on one **read-back sentence** of what the route will do at the stop: first
  what the stop does with its settings (*Commits, pushes and opens the pull
  request.*, *Waits up to 60 min for the PR's CI checks to pass.*, *Waits 10
  min, then goes on.* — lib/stopEditing `stopDoes`, for Agent, Ship, CI
  checks, Wait, Wait for me, Command and Notify), then its halt point, "Only
  when" and "If it fails"; a Verify stop's own sentence, e.g.
  *Its agent verifies on this branch as soon as the route gets here; you
  confirm the steps only a person can do*), which follows your edits. A Verify
  stop's Who reads Agent, then me / Agent only / Agent, then my sign-off, and
  Where is a pick from the repo's environments. Menus use one name per action:
  Pause, Carry on, Add halt point, Remove halt point, Add a stop, Jump here,
  and the Verify stop's **Open Verify**.

**One vocabulary, honest menus** (2026-11-20). The right-click menu of the
stop the route is at says **Edit** on a stop that failed (its dialog saves
new settings; Retry runs them) and no longer ends "it can't change now"
there; its Remove reads "Remove — pauses before the next stop"; Skip and Done
say "the route goes on". A halt point reads "before <stop>" everywhere: the
Overview's bar, the bell's row ("Paused before Push — Carry on"), the session's
hint and the phone. The zoom bar's **Fit** has a screen-reader name (Fit all
routes); fit the focused route and 100% are in the readout's menu.
The refusals a stop's dialog can show say "stop" (*a Command stop needs a
command*, *Until is a time of day, like 18:00*).

**When a route stops** (2026-11-20; UX unity pass 3). An offline agent shows
the red **Agent closed** chip on the Overview (the bar and the agent tile) with a
primary **Restart** button beside it, never inside the chip, and its
Needs-you row says why and offers **Restart**. A route parked on you whose
session was closed says so under its stop — *Its session is closed, so no
agent can fix this: Run it again reopens it, Skip this stop goes on, or Stop ends
the route* — not only in a tooltip (round 5: Run it again leads there). A failed stop's dialog says the failure once (*It failed:
test_export_empty*, not *CI checks failed: …* under the CI checks name), and
a pause says whose it is (*Paused by you*, or *Paused: stop removed*).

**Building a route** (2026-11-20; round 5: a click adds to the route being
built). The shelf says "Click to add · drag to place" beside its chips (it no longer says "Stops" three times). The
catalog's compact cards (All stops…) show two lines of what each stop does. A card is named the way the stop is called
once added (its `default_title`: **Run the tests**, **Second opinion**,
**Push**), not the kind's short label (newcomer judge 4, finding 10).
Right-click on empty space opens **Add a stop…** wholly in view: low on the Overview
it opens upward, above the shelf, and at the right edge leftward
(lib/skyLayout `menuSpot`).

**Round 5: the owner's ten decisions** (2026-11-21). One state reads the
same on the Overview, the rail, the bell, the phone and in voice:
- A session at a **Wait for me** stop reads **Your step: <stop>** (the stop
  keeps its kind's name on the Overview and the shelf). Until the shared words
  table (2026-12) it read *Needs you: <stop>*; "needs you" is now only the
  count of everything stopped on you.
- A route at a **halt point** needs you: an amber chip "Paused before <stop>",
  in the bell, as the frame already said. A pause you made is calm, "Paused
  by you"; one the server made, "Paused route".
- The route's **first Agent stop** wears a task face (a clipboard, "gives the
  agent the ticket"), not the agent tile's sparkle.
- A **shelf click** adds the stop to the end of the route you are building
  (the focused route with no session); with none, it places a new route and
  focuses it. A toast says where it went. Dragging still places anywhere.
- A route with no session shows its **name and ▶ Run quietly at rest** (muted,
  no border; full on hover).
- "If it fails" shows only where the server's kind says `can_fail` (the old
  list stays as the fallback for an older server or a peer).
- A **closed session's failed route** leads with **Run it again** (it reopens the
  session; on a stop that needs no session it runs the stop again); then
  Skip this stop and Stop.
- On a **test, CI checks or Verify failure** **Ask agent to fix** (the button
  for the *Let the agent fix it* failure handling) is the
  primary remedy, Retry beside it — on the stop, its dialog, its ⋯, the
  Needs-you panel, the bell's row and the phone. Other failures lead with
  Retry.
- A **narrow Overview** (under 900 px) folds the Incoming work lane to its rail by itself
  ("Incoming work folded to make room on a narrow Overview"); open it and it stays open;
  with room again it unfolds — unless you folded it yourself
  (lib/skyLayout `laneFolded`).
- A stop **held by its session** (the agent offline or at its usage limit) is
  never the green working glow: a still dashed tile in the waiting tone,
  "Held · agent offline" with **Restart** (Start after a crash) or "Held ·
  usage limit, resumes 14:30"; the bird stays still, the bar says "held at
  <stop>", a limited route's frame is dashed blue; the phone's row says "Held
  at <stop> · agent offline".

**The phone.** Below 600px wide there is no pan or zoom: the toolbar, the
drawer, then the lines as a plain list, each line's canvas running top to
bottom, and the flyway shelf under them (a flyway's card opens above the
list). Ctrl/Alt+N opens the New dialog there.

## Decisions: what waits on you, in one place

A third view of the main area, beside the Terminals view and the Overview, and
the ONE place for what waits on you. To-do used to be a second place, with
its own count, order and buttons for the same items; it folded into Decisions
(the owner: "does the To-do menu need to exist at all if we have
decisions?"). What it held is still here, as tabs.

The shape — tabs inside Decisions, a top-bar **Needs you** with the count and
a separate **Your list** door — won a simulated first-click study
of five layouts (20 personas: non-programmers, programmers, switchers;
`~/MindFlock/ux-lab/orla-ab/UNITY-REPORT.md`): 138 of 140 first clicks right,
against 89–124 for the others. Without a door of its own, people trying to
"add a note for later" clicked **New**; with the door named *Decisions*,
non-programmers looking for "everything waiting on you" took *Your list*.
Simulated people: hypotheses to check with real ones.

**One list.** `lib/waiting.ts` is the single source of truth: `waitingList`
turns the Needs-you rows (`lib/needsYou` `attentionRows`) and the check cards
(`GET /api/todo/review`, through `review/model` `listedCards`) into one ordered
list — what needs you, **most urgent first** (`needsYou` `byUrgency`: an agent
asking; then a step that is yours — an approval, a Wait for me stop, a plan's
Go, in that order; then a halted route; then a route paused at its own halt
point), then the work ready to check (newest first), then pushed work ready
for a PR — and ONE count (`needsYouCount`). The deck (`lib/decisions`
`decisionCards`), the List mode, the top bar's number, the bell's line,
`Ctrl+K N` and the phone (`static/mobile.js` `NEEDS_YOU_RANK`, kept in step by
`tests/unit/test_mobile_needs_you.py`) all read it: no second order, no second
count, no second filter for "ready to check".

**The doors, and where they start.** Every door opens Decisions **at the
session you are on** (its card on top in the deck, its row picked in the
list), then the rest in the one order (`useUi` `openDecisions`, `deckStart`;
`lib/decisions` `cardFor` and `deckOrder(…, start)`; a session with nothing
waiting just starts at the most urgent):

- the top bar's **Needs you** (`#todo-btn`, the item right after Incoming
  work, with the [one count](#one-need-you-count); its word is the one every
  need-you count and the first tab use — the door-word study picked it over
  *Decisions* and *To-do*);
- **Alt+J** (again goes back to the Terminals view), the sidebar's View row
  (after Terminals and Overview; on a phone-narrow window the drawer's), the
  palette (*Decisions — everything waiting on you*), a `#decisions` link
  (`#decisions/<session>` starts at that session);
- the bell's *N need you → Decisions* line and a row it names
  (`mf-open-bell`), a rail chip — these start at *their* row;
- picking a session on the rail while Decisions shows brings its card on top
  (its row in the list) — see [Picking a session in
  Decisions](#picking-a-session-in-decisions).

The old To-do doors land in the right spot (the top bar's own **Your list**
button is gone since 2026-12-15: **Needs you** is the one door): **Alt+T**, the palette's **Your list…**, voice *open
my list* / *open to-do*, the due reminder's **Open your list** and the sidebar
To-do bar's **Open** open the **Your list** tab (`lib/todoHub` `openTodo`;
the pinned pane instead when the person pinned it); `#todo`, the
`openDialogFor("todo", …)` name and the extension's own calls still work —
`"couldnt-do"`, `"leftovers"` and `"todo:history"` open those tabs, a row key
or session title opens Needs you on it (`store` `tabForTarget`). On the phone
page (`/m`), the home ⋯ menu has a **Decisions** row. Ctrl+Y from Decisions
goes back to the Terminals view; **Open session** goes to the terminal, and
coming back (Alt+J, the button) starts on the same session's card. A plain
door (the top bar's **Needs you**, Alt+J, the View row) whose session has
nothing waiting goes back to where Decisions was left: the same tab and the
same card or row (store `deckReturn`, `lib/decisionsPick` `doorStart`).

**The head.** One row that never clips: on the left **Decisions**, a **?**
(`#dc-help`) and, on the deck, its counter (*1 of 13*) and keys (*← reject →
approve ↑ steer ↓ later Z undo*; hidden when the view is under 800px wide —
the card's own buttons carry the same arrows); on the right, as one group
(`#dc-head-acts`) in this order, **One at a time | List** (`#dc-mode`, on the
Needs you tab only), **+ Add** (`#todo-add-door`: the Your list tab, its Add
box focused) and **⋯** (`#dc-menu`: **New window**, **Pin your list as a
pane**) — all 28px, centred on the title's line. The head carries the page's
top padding itself (it is sticky; the view had none left from when it was a
dialog's head, which put + Add against the window's top edge). On a narrow
window the right-hand group moves under the title as one. Under it the tabs
(`#dc-tabs`): **Needs you** (THE count, in the attention fill) · **Your
list** · **Couldn't do** · **Left over** · **History** (the list's own
history; off while the To-do extension is off). The mode means nothing on the
other tabs, so no toggle shows there; back on Needs you it is the mode you
had.

On Your list, **+ Add** in the head is the second way in: the tab's own Add
box already leads its list (the To-do extension draws it), so the head button
stays where it is on every tab — one place to look — and on Your list it just
focuses that box.

**One at a time or All at once.** **One at a time** (the deck below) is the default,
for everyone. Only a press on the toggle is a choice, and only a choice is
remembered (`mf_decisions_mode_pick`, `lib/deckMode`). v0.19.0 made List the
default and wrote `mf_decisions_mode` at boot for everyone — a default, not a
choice — and the same key on a toggle press, so the two could not be told
apart: that key, and To-do's older `mf_todo_layout`, are dropped once when the
app loads (`dropOldDeckMode`), which put everyone back on the deck once; a
press on **All at once** from then on is kept. The first open shows a one-time note
under the toggle (`#dc-mode-hint`, *One card at a time. To see everything on
one screen, switch to All at once here.*; a new key, `mf_decisions_mode_hint2`, so
everyone v0.19.0 put on the List sees it once); ✕ or using the toggle closes
it. **All at once** is the same items on one screen
([Decisions' List and Your list](#decisions-list-and-your-list)): one line a
row, the name, what the card asks and its age, while the list is wider than
560 px; narrower (a 1024 px window), each row goes back to two lines, the
words under the name, so every row still says what its card asks.

**Every control is the design system's** (`styles/system.css`): buttons are
`btn` + a variant (one primary per row or card; a destructive action, such as
Couldn't do's **Remove from the list**, is `btn-danger`), chips are
`mf-chip` with a tone, a disabled button is the system's disabled look (no
fill, a solid edge) in every tab. The only buttons with a look of their own are the
tabs, the **?**, the mode toggle, the hint's ✕, links in a sentence
(`linklike`), whole-row pickers (Couldn't do's and Ready to check's rows), the
check card's ✕, and the deck card's session name and quick-answer chips
(`__tests__/decisionsButtons.test.ts` renders every tab, with items and
empty, in both modes, and fails on any other). An empty tab says in one plain
line, in one column, what would appear there (*Nothing needs you right now.
When an agent stops for you or finishes work to check, it shows up here.*) —
never a "nothing" in each pane or a footer of controls under it; the picked
Ready to check card is drawn like the pane's other details, with no frame of
its own.

**A scope.** A rail computer header's need-you count (*· 2 need you*, its own
button `.dev-needs-btn` beside the header's fold toggle) opens Decisions with
only that computer's items (`deckScope`; `lib/waiting` `scoped`): the head says
so (*Only mac-mini — 2 more need you elsewhere*, `#dc-scope`) with **Show
all** (`#dc-scope-all`). Every other door opens unscoped — the top bar's
**Needs you** always means everything — and a door that names something
outside the scope clears it. The rail has no repo or computer filter to follow
(its old filter box is gone; the session finder jumps rather than filters),
so the header's count is the one scope door; the store takes a repo scope
too, for a future one.

### Picking a session in Decisions

The rail stays beside Decisions, and a click on a session there always does
something you can see (the owner: "it is weird to click on sessions and for it
to do absolutely nothing in the decisions page"). Before, a click on a session
with nothing waiting only moved the rail's highlight — and reset the deck to
its first card — and a session on Left over or Couldn't do stayed out of sight.
The rule is one pure function, `lib/decisionsPick` `decisionsPick`;
`selectSession` asks the view first (`pickInDecisions`, registered by
`DecisionsView` while it is mounted).

| Gesture | The session has something in Decisions | It has nothing |
|---|---|---|
| Click on its rail row, Enter on it, its Alt+N, Ctrl+Tab | its card on top of the deck (a card put Later comes back), or its row picked in the list and scrolled into view; on Couldn't do or Left over when that is where it is (the tab showing is looked at first, then Needs you) | Decisions makes way: the session opens in the workspace, focused |
| A second click on the session in front (so a double-click) | nothing: the card stays in front and Y still answers it; **Open the session** (O) on the card opens it | — |
| A rail chip, the answer strip's open, a toast's or a notification's open | as a click | as a click |
| The palette's **Focus: …** and the session finder, a voice switch, **Open session**, a tab of it (Thread, Map, Diff) | open it in the workspace — a command that names a session goes to it | the same |

- **Coming back** is one click: **Needs you** (or Alt+J) starts where you
  were — the tab, the mode and the card or row — unless the session you are
  on now has something waiting, which then starts on top.
- **The rail agrees.** The session whose card is on top (deck) or whose row
  is picked (list) is the rail's selected row, scrolled into view
  (`sidebar/railFollow`); approving, rejecting, Later, undo and the arrow keys
  move it along. Only the focus moves — not the grid behind — and nothing that
  Decisions selects asks Decisions again, so it never loops. A card about a
  whole team run (no session) leaves the rail where it was.
- **A scope** (a computer header's count): a session outside it that has
  something waiting is shown, with the scope cleared.
- **Decided or dismissed** cards are not "something": once you answered a
  session, a click on it goes to it.
- **Decisions in a window of its own**: a session picked in the main window
  comes up there (the main window has no Decisions to leave), and the
  window brings its card forward when it has one — without coming to the
  front (`windowLink` `todo` with `pick`). The window's own **Open session**
  shows the session in the main window, as before.
- **Not the person's pick**: following a guest's focus (`guestFocus`) leaves
  Decisions alone (`selectSession(…, {stay: true})`).
- The **?** says the rule in a sentence (`DECISIONS_PICK_HELP`). The rail
  row's own tooltip does not yet say what a click does while Decisions shows.
- The phone page (`/m`) has no rail beside its Decisions row, so it has no
  such click.

Why leave rather than stay with a "needs nothing" panel: a person who clicks a
session that needs nothing from them wants to look at it; a panel in the card's
place would lose their card all the same and offer one button — the same
place, one click later. Tried by looking in the preview (`scenario todo`;
before/after shots and a mock of the panel in
`~/MindFlock/ux-lab/decisions-rail-flow/`). Tests:
`__tests__/decisionsPick.test.ts`, the journey
`tests/e2e/test_route_journeys.py::test_picking_a_session_in_decisions_always_does_something`.

**What's new waits.** The What's new window never opens by itself over
Decisions (as it never did over the To-do dialog): it holds back while the
view shows and opens when you leave it.

### The deck: one card at a time

Everything that waits on you, one card at a time, with the whole queue beside
it. Every card is the same shape, whatever asked (`lib/cardFace.ts` builds it
from the card; `DecisionCardView` draws it):

1. **Who and when**: the session's name (a click opens it) and how long ago
   it asked ("6 min ago"). ⋯ at the right holds every further answer.
2. **The headline**, once: the agent's own question in its own words when it
   asked one ("Should I update the README too?"), else plain words ("Wants to
   run a command", "Finished: Fix the login form — does it look right?",
   "Stopped at “Run the tests” on Fix the flaky test"). It is never inside a
   fold.
3. **Look at**: the one thing to read before answering — the command it
   wants to run, the commit message or PR title that will ship, a failed
   stop's last line — with **Open ↗**.
4. **Folds, all closed**: *What it did* (the report's claims, with their
   ticks and crosses counted on the fold), *Files* (count, +/−), *How to
   check*, *The plan*, *Details* (repo, branch, agent, computer, the agent's
   last words). **E** opens and closes them all.
5. **Two buttons.** Yes is at the right and is the only filled one. No is at
   its left. Each says what it does in a line under its label, and shows its
   key. A No that ends in **…** and carries the pencil sends nothing by
   itself: it opens a note box ("Why not? *name* reads this, then carries
   on."), and the answer and the note go together when you press Send.

The words are the kind's own, in three sets (`CARD_WORDS`; the browser key
`mf-card-words` picks `plain`, `friendly` — the default — or `casual`). The
line under a button is the same in every set.

| The card | Yes (Friendly) | No (Friendly) | Plain |
|---|---|---|---|
| a finished session to check | Looks great | Not quite… | Approve work · Request changes… |
| a permission prompt | Sure, just this once | No thanks… | Allow once · Don't allow… |
| a stop that failed | Please fix it | Stop here… | Fix it · Stop the route… |
| a paused route | Carry on | Wait a bit… | Continue · Keep paused… |
| a stop that waits on you | All good | Not quite… | Mark done · Not done… |
| a plan | Sounds good | Let's change it… | Approve plan · Change plan… |
| a scheduled run | Run it now | Leave it | Run now · Skip |

No button says Reject, Approve or Steer. A yes-or-no question says **Yes** /
**No…**; an open question has one button, **Reply…**.

**What ships says so.** A card that commits, pushes, opens a PR or merges
names the act as its Yes (**Commit**, **Push**, **Open PR**, **Merge**) with
what happens under it ("Pushes the branch to the remote"), and the message or
title that goes out is its *Look at* line. Commit, push and open PR go in one
click and have no Undo: they have left the machine or the working tree by the
time a toast could offer one. **Merge asks once more** on the card ("Merge it
now? A merge can't be undone from here." — **Keep it** / **Merge**).

**More answers are visible.** A prompt's "Yes, and don't ask again for …" is
in ⋯ under its own words, with "A standing rule: it won't ask for this
again" under it; so are **Type an answer…**, **Skip
this stop**, **Open the diff** and **Open the session**. A failed stop shows
**Run it again** (R), **Skip this stop** and **Edit the stop…** as a small
row of quiet buttons above the two, and the two themselves are the pair
every card has: No and Yes side by side, the same size and place, on the
desktop and the phone. Its title says the error once: "“Run the tests”
failed" or "Scheduled run of “Weekly digest” failed at “Check the links”",
with the error under it (its Look at line, or What happened).
Its **Open** (O) and **Edit the stop…** open that stop's dialog on the
session's Route tab; closing the dialog (Esc, ×, or after Save or Run it
again) brings you back to Needs you, on the same card.
A question with answers to choose from shows them as numbered rows (1–5,
then **More…**), the first one filled; the reply box is in ⋯.

**The keys**, shown in the head for the card on top (`keyHints`); only the
keys that card answers to are listed.

| Key | Does |
|---|---|
| Y | the Yes button |
| N | the No button (opens the note box when it has one) |
| 1–n | a choice card's numbered answer (nothing on any other card) |
| J or ↓ | Not now: the card goes to the back |
| K or ↑ | back to the card before |
| E | open or close the folds |
| O | open the session |
| D | open the diff |
| R | run a failed stop again |
| Z, Ctrl/⌘+Z | undo, where the answer keeps one |

No arrow key and no swipe answers a card: ← and → do nothing, and a drag
down only puts the card back. In the note box, Enter sends, Shift+Enter
makes a new line, Esc closes it, and Send stays off until there are words.

**The note form** (`components/decisions/NoteForm.tsx`, SPEC §6.3) takes
the place of the two buttons when a No sends work back to an agent: the line
over the box says who reads it ("What's wrong? csv-export reads this, fixes
it, and the card comes back."), the box has the focus and says a few words
are enough ("e.g. “I don't like it, try again” is enough"), and the send
button (**Send back** on a card to check) stays greyed until there are
words. On a card to check, **Also sent:** names, as chips, the claims whose
own check failed and the steps marked as not working: the Send back carries
them to the agent by itself. The server refuses a No like this without a note
(400 `note_required`), so the phone, the CLI and voice follow the same rule.
MindFlock's own questions (switch account, move a session, bring it back,
leave a failed scheduled run) never open it: their No is one click. No card
offers a No to an agent with no note.

**The queue** (`#dc-queue`) lists every card at the left in its real order,
with the ones you decided struck through; a click brings a card up. On a
narrow window the queue gives way to the progress strip.

**An answer goes at the click.** Nothing waits for a timer. A card stays out
of the deck while the server catches up; a refusal brings it back at once
with one line saying why. **Undo** is offered only where it is true: *Not
now*, a **Looks great** that shipped nothing, and a dismissed check card.
A permission, a reply, a route step and a ship are sent and cannot be taken
back, so they offer none.

**A card you did not read is never answered.** A card that takes the top
while you were about to press holds its buttons for 0.4 s (`lib/deckHold.ts`,
`TOP_SETTLE_MS`), a more urgent arrival waits behind a "1 new, more urgent"
line instead of jumping the queue, and an answer is pinned to the prompt it
was read from (`dialog_id`, and the ask's `seq`): if the agent asked again,
the server refuses and the card shows the new prompt.

The deck answers those prompts itself; there is no ask window to open
over it.

**The compact card** (`AnswerStrip`: the rail, the bell, a Thread row) and
**the phone** (`/m`: the Needs-you card and its sheet) are the same card. A
prompt with a plain Yes and a plain No shows exactly those two — No at the
left with the pencil, Yes at the right and the only filled one, in the same
words (`yesNoPair`, `pairWords`; the phone's `askYesNoPair`, `askPairWords`)
— and the prompt's other answers under ⋯ (the phone: **More answers**). A
choice keeps its own numbered rows.

**What becomes a card.** Decisions adds no detector of its own: one card per
item of the [one list](#decisions-what-waits-on-you-in-one-place)
(`lib/waiting`), in its order — what needs you, most urgent first, then Ready
to check, then pushed work ready for a PR. It reads a prompt's own options the
way the AnswerStrip does (`GET /instances/{t}/dialog`).

**News about a session** is a card too, after what the agents ask and before
the work to check (`TROUBLE_KINDS`), from state the server already sends:

| The card | From | Yes | No | ⋯ |
|---|---|---|---|---|
| **Its agent stopped** | the row is offline and stays down until a person acts (exited, crashed, held after a crash, couldn't start) — not one that is coming back by itself, not another computer's | **Restart it** (`/revive-send`, no words) | **Leave it** (off this list) | Restart it with a note… |
| **Hit its usage limit** | the row's `limit` state, with when it carries on (`queue.limited_until`) | **OK, let it wait** (off this list) | — | Open the session |
| **Its checks failed** / **Its pre-commit failed** | the row's `check` (failed, not stale) or stage `interrupt`, with the step | **Please fix it** (fixed words to the agent) | **Leave it** | a note |
| **Verify left N steps for you to try** | the row's `verify` in `needs_you`, its steps under *How to check* | **Verified** (`/test-plans/{id}/confirm`) | **Not verified…** (your note, same route) | Open the checks |
| **Its Verify failed** / could not finish | the row's `verify` in `failed` / `blocked`, the first failed step as *Look at* | **Please fix it** (`/test-plans/{id}/fix`, in its session) | **Leave it** (`/dismiss`) | Open the checks |
| **Verify failed / waits on you** (no session says so) | the list's `behaviors` row | **Open the checks** | **Leave it** | — |

They are counted apart ("4 need you · 1 stopped or failing · 6 to check"):
the Needs-you number stays the one the rail, the bell and the phone say. A
session that already has a card waiting on you gets no second one for being
offline; that card says so and a note there restarts it. A failed setup and
an agent that is not signed in or not installed stay on the session's chip.

**What each answer sends.** Every answer uses an endpoint its own surface
already uses (`lib/decisionsRun.ts`). The table is in `lib/decisions.ts`.

| Card | Yes | No, or the other way out | Words to the agent |
|---|---|---|---|
| Permission prompt (Permission) | the prompt's own **Yes** option (`/answer`, pinned to the dialog's id) — never "Always" | its **No** option | **No**, then your words (`/send`, dialog-safe) |
| Claude's question prompt (choices) | — pick 1–9 | **Cancel** (Esc) | **Chat about this** / **Type something** with your words |
| A question in plain words | — reply with Steer | **Not now** (`/asking/dismiss`) | **Reply** (`/send`) |
| A ship you asked to see first | **Commit / Push / Open PR / Merge** (`/ship-now`) | — | words to the agent |
| A team run's row (plan, PR, check, escalation) | the row's primary: **Start N workers**, **Open the PR**, **Run the check again**, **Retry** | **Skip** / **Cancel the team run** | words to the session (the lead) |
| A team run's budget pause | — choose the amount in the bell | **Stop the run** | — |
| A route stop waiting for you (Your step) | **Done** — a Verify stop opens its checks if they still need answers | **Skip** | words to the agent; on a Verify stop, **Ask agent to fix** |
| A route paused at a halt point (Paused) | **Carry on** | **Skip** (and carry on, where the Overview would) | words to the agent |
| A halted route (Halted) | **Please fix it** (words to the agent; the card stays, at the back, until the stop is run again) · **Run it again** (retry) | **Stop here…** (your why to the agent, then the route is cancelled: `control` `cancel`) · **Skip this stop** | the note box |
| Plan first, waiting for Go | — Go is on the session's Map | — | words to the agent |
| Ready to check | **Looks good** | **Send back** | **Send back with a note** |
| Pushed, ready for a PR | **Open PR…** (the PR dialog) | — | words to the agent |

The table names what each answer sends; the words on the buttons are the
card's (above). A "—" is a button the card does not show. Decisions never
invents an approval the agent's CLI doesn't offer. A prompt the server
couldn't parse gets no buttons, only Open. A prompt with no plain Yes gets no
Yes button, only its own options as rows (1–n). A provider that doesn't classify its prompts never
reports one, so those prompts simply don't appear as cards. A route on
another computer can't be moved from here: its card says so and names the
computer.

**How the cards get their prepared work.** Agents already prepare it in the
background: a permission prompt's command, a ship preview's message and diff
stat, a lead's plan, a finished session's report with claims and steps
(Ready to check), a route's stop and its failure reason. Autopilot, routes
(flights) and Verify produce these as they run. Decisions only reads them.
Its one addition is the line in the agent's own words: the end of the
session's last turn (`last_turn`, which the provider already reads from its
own transcript), cut to about 180 characters from the end, where an agent
says what it wants.

**Steer never dead-ends.** A card whose session isn't up still takes every
action it can. Its presence (`presenceOf` in `lib/decisions.ts`) is one of:

| Presence | What it means | The card says | Steer | Approve / Reject |
|---|---|---|---|---|
| up | the agent is running | — | as in the table above | as above |
| down | offline, crashed, paused, held or asleep | "*name* is offline. Steer restarts it — your note goes in when it's ready." | `POST /api/instances/{t}/revive-send` with your words | a permission's Yes/No go as words through the same route; a check card's verdict goes after the restart; a route's own buttons work as they are |
| closed | in **Recently closed** with its folder still there | "*name* was closed. Steer reopens it…" | the same route reopens it, then queues your words | as for down |
| gone | deleted, or its folder is gone | "*name* is gone — it was deleted. Start a new session in *repo* with what it was doing, or dismiss this card." | **Start a new session with this** | **Start fresh** · **Dismiss** |
| away | on another computer that isn't answering | "*computer* isn't answering — open it on *computer*", with a link | off | off |

A closed session's card is kept on purpose: finished work that was not
merged is still yours to look at, and its Yes still goes in (a check card's
"mark it reviewed" needs nothing reopened). The card says *name was closed.*
and its row in the queue says *Closed · Ready to review*
(`GroupedList` `rowWords`), so the count never holds a card that hides why.

`POST /api/instances/{title}/revive-send` (`{text?, start_anyway?}` →
`{title, how, queued}`) brings a session back the way its own surface would:
a paused one is resumed, a sleeping one woken, an offline or held one
restarted (`instance_revive`), a closed one reopened from Recently closed
(the newest entry with that title). Then it puts the words on the session's
prompt queue and turns the queue on, so the queue's drain types them once the
agent is ready. A running agent just gets the words queued. A refused start
(the memory gate's 409, the start-anyway confirm) comes back as it is and
queues nothing. No way back answers 404 `{"code": "gone"}`, and the card
turns into a gone card. While a session comes back, a line under the card
says "Restarting *name*…, your note goes in when it's ready" until the agent
works again.

**Start a new session with this** creates a session through `POST
/api/instances` in the card's repo (or as a General session when it had none,
on its computer for a remote card). Its first prompt is `freshPrompt`: what the
old session was doing, its branch, the command or question or claims on the
card, the agent's last words, and your note. **Dismiss** hides the card for
good (a Ready to check card gets the **dismiss** verdict; others are kept in
`localStorage` `mf.decisions.dismissed`).

A remote card's actions go through the forwarding to that computer
(`/api/instances/<device>::<title>/…`), the same as the rest of the UI.

**Nothing waits on you.** With an empty deck, the view shows a small flock (the
site's bird, `static/bird.png`, gliding; still under reduced motion), says
**Nothing waits on you. Your agents are working.** while some agent is working
(the bottom bar's "working" count), and **Nothing waits on you. No agent is
working right now.** when none is (newcomer judge 4: it said "are working"
over three idle sessions), then which are running ("Running now: billing-export,
docs-refresh and 2 more.") and **Open Your list**.

**Where the code is.** `lib/decisions.ts` (pure: cards, actions, order,
keys, swipes), `lib/decisionsRun.ts` (runs an action),
`components/decisions/` (the view and its CSS), and one entry each in
`lib/viewMode` `VIEWS`, `state/store` `MainView`, `lib/surfaceHash`
(`#decisions`), `App.tsx`, the View row's glyph (`ViewGlyphs`
`DecisionsGlyph`), the keymap (`decisions`, Alt+J), the palette and the
phone's home menu. Tests: `__tests__/decisions.test.ts`,
`__tests__/decisionsView.test.ts`, `__tests__/decisionsSteer.test.ts` (the
rich card and every offline, closed, gone and remote path) and
`tests/unit/test_revive_send_route.py`. Preview: `scripts/preview.py shot
--scenario decisions --view decisions` (it has an offline, a closed and a
deleted session with cards), `decisions-steer` (only those three) and
`decisions-empty`.

### A run that started by itself and didn't succeed

When a schedule, a watched branch, a hook or the ticket pipeline started
something that didn't succeed (backend `core/unattended.py`, docs/flights.md
"Unattended runs"), it says so at the time, once, wherever you are: a toast
(*Scheduled run of “Weekly blog post” didn't succeed: Couldn't start: Claude
is logged out on ethans-mac-mini — Log in there, then press Retry*, its click
opens Decisions on it), a bell row, the OS notification (the desktop app's
while its window isn't focused, the browser's otherwise) and your phone's
push — all under one rule, Settings → Notifications → This computer → *A
scheduled or automatic run didn't succeed* (on by default; a switch for this
computer and one for the phone).

In Decisions its route's card leads with the reason as its headline, and
draws the facts instead of the agent's quote (`FailureFacts`): **What
happened**, **Stopped at**, **When**, **What to do** and **Retry** (what
Retry does). The same block is in List mode's detail pane, the List row's
line says the reason and the fix, and the rail chip's tooltip
(`haltedHint`) says them after *Step failed at …*. A schedule that didn't
start at all (a missed due time, a refused start, a ticket the pipeline gave
up on) has no route to Retry: it is its own card and row, chip *Didn't start*
or *Didn't succeed*, with **Run it now** (starts it the way its schedule
would) and **Dismiss**. When the run succeeds after all, its card goes.

**A route on another of your computers** is moved on from here: Retry, Skip,
Done, Carry on and Skip on a paused stop act on that computer
(`lib/routeRemote.ts` → `POST /api/instances/<device>::<title>/route/<verb>`,
guarded by the stop the card showed), on the deck, in List mode (row and
detail) and on the phone. A stop that moved on meanwhile says *That stop has
moved on — showing where the route is now*; a computer that isn't answering
keeps the buttons and says *Couldn't reach ethans-mac-mini: it isn't
answering. Try again when it's back*; a computer on an older MindFlock says
it needs updating first. The agent fix, editing the route and Run again stay
on that computer. A peer's shared session stays read-only (*only they can move
its route on*).

## Incoming work

**1.0: Incoming is a view of its own** (SPEC §8.4.2, T-053;
`frontend/src/components/work/IncomingTab.tsx`). It is the first step of the
lower bar's loop **Incoming › Routes › Needs you**: the **Incoming** tab
(`#intake-btn`, `Alt+I`) opens it as a page under the two top bars, over the
view you came from (the frame Settings uses), so `Esc`, the tab again or
another view's tab puts you back. The lower bar's middle then shows its two
tabs, **Arrived** (`#incoming`) and **Scheduled** (`#incoming/scheduled`,
`Alt+S`: today's schedule, embedded); `#new/incoming` lands on Incoming. In
the store it is still `openDialog === "intake"`, so every older link below
keeps landing. Arrived (the Intake window's content,
`components/intake/IntakeDialog.tsx`) has a title row (**Incoming**, *N new*,
one line, **?**, **File a ticket…** on Tickets, **Auto-start…** with its
count, **+ Add source**), then a `ui/Segment`: **Tickets · Pull requests ·
Issues · Epics** (the old tab ids `#intake-tab-<key>` are its options). A
ticket source's heading reads **New stories take [route ▾]** (its route,
saved on the source as the editor's Route row saves it; a source never
merges by itself) and carries the **Auto-start** switch (one switch for every
ticket source: the pipeline's ticket half); **Edit** opens the source editor
as an M dialog. A ticket row's **Start ▾** offers a route *for this ticket
only* (the source keeps its own), **Save as an idea in Your list** (the idea
says the ticket's reference, title and link, and the ticket leaves Arrived)
and **Skip** (hidden here on this computer, with Undo; *N skipped · Show them
again* at the foot). A started row says *Running in <session>* with its
route's dots. Ticket starts send `from: "incoming"` and, from Start ▾, the
route as `plan`. Today's **Auto-start** tab is the **Auto-start…** dialog:
the three switches, sessions at once, the ticket session options and what
will start next (an old `autostart` link opens it). **+ Connect another
source** sits at the foot. What follows describes the pieces as they were
built; where it says *dialog* or *tab strip*, read *page* and *Segment*.

**Where your sessions come from.** (The dialog's head is the shared title row —
*Incoming work*, the tour **?**, **+ Add source**, **Close** — then one line saying
what it is for, *Incoming work brings work in from your tracker or GitHub. Connect a
source, then start agents on items yourself or let them start automatically.*
(`INTAKE_LEDE`, `#intake-lede`; not when Incoming work is drawn inside another
dialog), and the tab strip under it is the same `DialogTabs` To-do uses.) Ticketing, PR review and issue handling used
to be three screens in Settings, and they never belonged there: Settings is
set-and-forget, while these three are somewhere you *visit* — to see what came
in, start something by hand, or pause a queue. They now have their own top-bar
entry (**Incoming work**, `Alt+I`, or the palette's **Incoming work…**), dialog `#intake-dialog` /
panel `#intake-panel`, built from
`frontend/src/components/intake/{IntakeDialog,TicketsTab,PullRequestsTab,IssuesTab,QueueTab,RepoSources,kit}.tsx`,
with the shared rules beside them in the same folder (`search.ts`, `buckets.ts`,
`queue.ts` — referred to below as `intake/…`).

**Every work list has the same Ctrl+F filter.** Tickets, Pull requests, Issues
and the auto-start roll-up all grow without bound — every open PR on every
watched repo, every ticket in every workflow state — so each toolbar carries the
box Recently closed and Verify already use, with the same rule: every
whitespace-separated token has to appear somewhere in the row, so `sitecheck
4217` and `feature coupon` narrow without anyone remembering the separator.
Ctrl+F focuses it; Escape clears it before it closes the dialog. What each list
searches is the row's own words plus the two things the row shows as *shape*
rather than text — the state/branch it is grouped under, and whether auto
ingestion has queued it, so `queued` narrows a repo to what is about to start on
its own and `already handled` finds what it skipped. **Filtering happens before
grouping**, so every heading's count describes what is under it and a workflow
state with no match drops out instead of leaving an empty group behind. A
**source** heading never drops out: it is where that source is edited (below), so
a source with no match stays, reading **0** and *no match*, under one line saying
*No ticket matches "…"*. The one number that ignores the filter is the **View**
menu's per-state count, because that menu is a standing choice about which
states this panel shows at all (`intake/search.ts` holds the four rules, one per
list).

**Tab strip with live counts** — **Tickets**, **Epics**, **GitHub PRs**, **GitHub issues**,
**Auto-start** (keys `tickets` | `epics` | `prs` | `issues` | `autostart` — the
GitHub tabs say "GitHub" so they no longer read as a second home for the GitHub
Issues ticket provider), a horizontal
strip rather than Settings' long left nav because they are peers you flip
between while reading. Each badge counts what needs you: the rows on that tab
that are **ready to start** (what auto-start would take), not every row listed —
and the **Auto-start** badge turns grey and says *N waiting* when nothing is
switched on, since those rows are waiting rather than about to go. It is still never a total. That distinction is
the whole of it: counting every ticket the provider ever assigned you read `1221`
over a list of 52, because done states are parked (hidden under **View**), so
the badge and the panel go through one shared bucket filter (`intake/buckets.ts`)
and cannot disagree. A tab with nothing (or an unconfigured integration, which
502s) shows no badge at all rather than a `0` that turns into `12` a second
later. The
two GitHub tabs are gated on the `git` cap only and explain themselves in place
when it is missing: PR comments and issues run on their own switches and GitHub
sign-in (the pipeline boots for them with no ticket source), so they are no
longer locked behind connecting a tracker. The strip is a real `role="tablist"`
(arrow keys move along it), and the dialog hangs from the top-bar dialogs'
shared top edge ([dialog placement](#new-session-dialog)) rather than being
centred, so switching to a taller tab grows it downward instead of moving the
tab strip under the cursor.

**Epics** (`intake/EpicsTab.tsx`, `#intake/epics`; see `docs/epics.md`) sits
right after Tickets and replaced the small Epics section that used to sit at the
top of it. Its **Assigned epics** panel is built from the same kit as Assigned
tickets: every not-done epic of yours on each epics-capable (Shortcut) source
(`GET /api/epics`, cached 60 s server side, polled every 60 s while the page is
visible, **Refresh** = `?refresh=1`), grouped by source — every source gets a
heading, even with no epics (*No open epics of yours.*) — and then by workflow
state in the tracker's order (`state_rank`). A source heading's note says
*auto-starts epics in: …*, *auto-start off* or *no auto-start states — set them on
the source card in Tickets*, and pressing it opens that source's card on the
Tickets tab, where the epic states and the switch live; a source that fails to
list says so in its own group. Each row is the epic's name (a link to the
tracker), its state and how many of your stories are still to do, its labels,
then a chip — **auto-starts** (in an auto-start state, label OK, auto-start on),
**lead running**, or the reasons it won't start by itself — and **Start** (one
lead session per epic, a worker and a PR per story) or **Open lead ›**, which
replaces Start as soon as the start answers (a failed one reads *Start failed —
<epic>*, as tickets do). With no
epics-capable source at all the panel says epics come from a Shortcut source and
links to Tickets. The tab's badge counts the epics auto-start would take
(eligible, no lead yet), read from the same query as the list (`intake/epics.ts`
holds the rules both share).

**One home for auto-start** (round 5). The three switches — **Tickets**,
**PR review comments**, **New issues** — sit together at the top of the
**Auto-start** tab (`intake/AutoStartSwitches.tsx`, the same ids as before:
`#tk-ingestion-enabled`, `#gh-pr-enabled`, `#gh-issues-enabled`), each saying how
often it checks (*checks every 20 s* / *every minute*, from the source's
`poll_interval_seconds` or `github.poll_interval_seconds` /
`issue_poll_interval_seconds`, else the pipeline's defaults) or why it can't be
on yet (*Add a repository first — on the GitHub PRs tab*; *Jira can't connect —
press Fix on the Tickets tab*). There is no **Pause all**, and
there is no **Pause intake** any more: turning a source off is its own switch (an older build's
`general.intake_paused` is still never read). The toasts keep the switches'
long names (*Auto-start tickets on*, *Auto-address review comments off*,
*Auto-start new issues on*). Under the switches a folded **Ticket sessions**
section holds the ticket-session settings that used to sit in Settings: how
ticket sessions copy the repo (`engine.mode`), **Open IDE when a ticket
starts**, and **Ticket sessions in MindFlock** (`engine.enabled`); Settings
keeps a **Set in Incoming work ›** row under each old name.
The Tickets / GitHub PRs / GitHub issues tabs show one status line where their
switch used to be — *Auto-start: on — checks every 20 s* — and the dialog
header's **Auto-start switches ›** goes to the switches. While all three are
off that line is left out: the header already says *Auto-start is off
everywhere.*

**What auto-starts, in one line.** A line above the tabs says what starts on its
own right now across the three switches (*Auto-start is on for tickets and PR
comments.*, *Auto-start is off everywhere.*); its link, **Auto-start
switches ›**, goes to the switches. What starts on a timer is Schedule's: the
Auto-start tab's last line, *2 scheduled — **Open Schedule ›***, is the one
pointer to it (the head and the queue's empty line used to repeat *Next to
start on its own: …*). The link goes to the
switches (`intake/switches.ts` reads the three together, for this line, the
row chips and New → Ticket alike). It is hidden until a source is set up, so a
first open shows only the add flow. **New → Ticket** reads the same ticket switch, so it never says
auto-start is on while Incoming work says off.

**Chips follow the switches.** A row that passes every filter says
**will auto-start** only while its kind's switch is on; otherwise it reads
*auto-start off* in a neutral chip. Skip reasons from
the server are written in the UI's words — *not in an auto-start state*, *missing
an auto-start label (…)*, *already started before*, *already queued to start*,
*already handled before*, *too new — waits 12 more min* — never "ingest" or
"ledger", so the rows show them as they come.

**Where a ticket goes.** On a source with several repos every ticket row (and its
Auto-start row) carries a line saying which repo it will start in and why —
*→ billing-service · label 'billing'*, or *→ repo picked by the agent when it
starts* when nothing on the ticket names one. The row's **Options** add a
**Repo** picker (`.ik-item-repo`, only on such a source): *Default (<routed
repo>)* — or *Default (agent picks)* — then every repo of the source. A pick is
sent as `repo` on `POST /api/tickets/start`, skips routing for that start, and is
recorded as *picked on the row*, so the row keeps showing it and a later start
of the same ticket keeps it. For a standing rule, give the ticket a label
matching a repo's name or hint. The three retired Settings screen keys
(`ticketing`, `repo`, `issues`) still route — `LEGACY_SCREEN_TABS` in
`IntakeDialog.tsx` maps them onto tabs, and the Settings dialog hands off to Incoming work
when it is deep-linked one — so every old link keeps working, including the
**Configure** button on a Connections card (the server's `settings_screen`
values) and the welcome tour's setup slides. A target may also name a source
after a colon — `tickets:jira`, `prs:acme/api` (`parseIntakeTarget`) — and the
tab then opens that source's heading with its editor open, scrolled into view:
this is what a ticket source's **Open in Incoming work** on Settings → Connections does
(the row's `source_id`), instead of landing on the top of the tab.

**Running on another of your computers.** With [Your computers](#settings-)
joined, every start path asks the other computers first (`GET
/api/tickets/claims`, [web-api.md](web-api.md#assigned-tickets-pr-auto-review--issue-handling)):
a ticket that one of them already holds — a live session, a launch under
way, an in-flight ingestion marker, or a team run's reserved item — shows a
*running on <computer>* reason first and is not eligible here; **Begin work**
answers 409 and names it. PR review and issue handling likewise run on
exactly one of your computers (`github.automation_device`), so on the others
the **Auto-start** tab's chip reads *runs on <computer>* and the note under a
stalled section says that computer starts these on its own and this computer
doesn't — the switch here isn't the reason — with **Run here** in Settings → Your
computers to move them.

**Auto-start — what happens next without me.** The other three tabs are
per-source workbenches: every ticket, every open PR, every open issue, grouped by
where it lives, with the ones that will actually be taken marked by a chip. That
leaves the roll-up question unanswered — the chips are scattered down three lists
in three groupings, so "what is about to start" meant opening three tabs and
reading past everything that *isn't* queued. This tab shows only those rows,
across all three sources, **oldest first**, which is the order the pipeline draws
in (`intake/queue.ts` holds the rule, and the tab strip's badge shares it, so the
count and the list cannot disagree).

Two things are deliberately **not** here. Work the pipeline has already accepted:
*"already queued to start"* is a skip reason, so those items are no longer
eligible — they have become sessions, which is where you watch them. (One
exception: a pending ticket since moved out of the ingest state still shows this
reason, but the pipeline re-checks before launch and drops it instead — see
[ingestion-pipeline.md](ingestion-pipeline.md#story-flow), step 2.) And anything
that already has a session: ticket eligibility rules those out through the ledger,
but PR and issue eligibility only consult the processed ledger, so an item started
by hand seconds ago can still read as eligible, and calling work that is being
done "waiting to start" would be wrong.

**One vocabulary, whichever switch is really involved.** Each of the three
sections is headed with its count and one of three chips — **auto-start on**,
**auto-start off**, **not set up** — regardless of the plumbing underneath.
Tickets are switched by the ingestion engine; PR review and issue handling have
their own toggles *inside* it. An earlier cut let that leak into the labels, so
tickets read "ingestion paused" beside a PR reading "switched off", which invites
you to think two different things are wrong. The difference is real, and it
belongs in exactly one place: the sentence under the heading, which names the
switch to flip — *"They won't start on their own: Tickets is off (above). You can
still start any of them here, with **Start**."* — naming the switch as the
switches above name it. The sentence comes from the same state as the chip
(`stalledText` in `QueueTab.tsx`), so a *not set up* chip is never followed by
"auto-start is off" and a section that can't connect says so once, by source
name. Ticket rows are grouped under the source's name (*Jira — payments*), never
its id. The PR and issue sections follow their own switches
only; they used to be read as stalled whenever the ticket switch was off, which
was wrong — the pipeline runs whichever halves are on. A ticket section whose
sources are all saved but can't be reached says *can't connect* and names the
source and why (*Shortcut rejected the token*) rather than *not set up*.

A row carries the **will auto-start** chip only while its section is **auto-start
on**. When the section is off or not set up the chip would be a promise the
pipeline won't keep, and the sentence under the heading already says why.

Each heading also carries an **Open Tickets ›** / **Pull requests ›** /
**Issues ›** button through to the tab that owns the setup, and a section with
nothing in it says *"Nothing
waiting."* on one plain line — or *"Nothing configured yet"* when it is `unset` —
rather than in the boxed empty state the other tabs use, because three empty boxes
make a quiet queue look like a broken app.

**It doesn't only watch.** Every row is the same `WorkItemRow` the other tabs
use, with the same per-launch agent, depth and effort pickers and a **Start**
button, so waiting for the sweep is the default rather than the only option — and
when auto-start is off, starting from here is the entire point of the tab. On
GitHub PRs each row also has **Run PR review** under its button: your team's
review route on that PR ([Run PR review](#run-pr-review)).

**One anatomy, three tabs** (`components/intake/kit.tsx`): an intro line → the
**auto-start line** (where the switch stands, and the way to it) → (on the GitHub
tabs) the **GitHub line** → a **work list grouped by source**, each row carrying
why auto-pickup did or didn't take it → **Advanced options** (the tab-wide
defaults, on the GitHub tabs, once a repository is watched). An empty GitHub PRs
/ GitHub issues tab is one card instead (`GithubSetupCard`): **1 Connect GitHub**
(✓ *connected as @you* once it is) → **2 Pick a repo…** (opens the add flow's
repository step) → **3 Turn on** (a link to the Auto-start tab). The add flow no
longer opens there by itself; **+ Add source** still opens it.

**Add once, edit where it shows.** There are no source cards. A configured
source — a tracker, a watched repository — is its **heading in the work list**,
and that heading is where it is edited:

- Every configured source has a heading, always — empty, unreachable, still
  loading (no count yet) or filtered to nothing (**0**, *no match*). A
  repository a stale listing still names but that is no longer watched gets a
  heading without an Edit (*no longer watched*).
- The heading's right edge is **Edit** — or a red **Fix** when the source is
  broken (it can't be listed, its last Test failed, it has no credentials, a
  Test-filled field is still empty, or a save was refused), or **Done** while
  its editor is open. One editor is open at a time per list.
- The editor opens **attached under the heading** (`.ik-editor`), where the
  problem was read — the heading and its editor read as one object.
- The heading's note is the source's setting, and pressing it opens the
  editor: a ticket source reads *auto-starts Product Development · Ready for Dev*
  (prefixed *anyone's ·* on an Anyone's source; *auto-starts nothing yet — pick a
  state* in amber when none is picked; *can't connect — rejected the token* in
  red with Fix), a repository names the CLI its sessions run (*codex*, or
  *claude (default)*).
- A source the listing could not reach says so once, under its heading, in
  words — *Jira — payments rejected the token — press Fix on its heading* — never
  raw JSON or an internal id.

The editor has the same sections for every kind: **Connection** (the
credentials, and the Test that proves them — a ticket source's pill sits beside
the section title) → **What it takes** (whose tickets, which states) → **Where it
goes, and who works it** (repo, agent, fast-track) → **Advanced options**. A
ticket source's editor shows them one at a time, as the add flow's steps
(**1 Connect** · **2 What it takes** · **3 Where it goes**, `.ik-edit-steps`):
it opens on Connect when the source can't connect, else on What it takes. The
closed **Advanced options** fold says what it holds on its summary line (*—
Name: Jira – EU · Effort: high*, or *— nothing changed*). A Test-filled field
is labelled *Member ID (filled in by Test)*.

**Rows.** A startable row's line says where it goes first: *→ quickpay/quickpay ·
claude · Fast-track: Off* (`owner/repo` for a GitHub remote), with **Options**
holding a **Repo** picker when the source has several. A row with a session —
on any tab, just started or listed with `has_session` — has one control,
**Open session ›**: it closes Incoming work and brings that session forward
(`openSessionFromIntake`); Incoming work remembers its tab, so `Alt+I` returns to the
same place. Tab badges say what they count in their tooltip (*2 ready to start —
the ones auto-start would take (7 listed)*). A ticket source that can't connect
shows the server's `source_status[id].connect_error` in place of its list —
*Can't connect — No Jira site at acme.atlassian.net — check the Site URL — press
Fix.* — never "No tickets are assigned to you"; the footer names the heading's
real button (**Fix** or **Edit**). Its
footer is the save line and **Remove**, which **arms** rather than fires: the
first press turns it into a red *Confirm — remove Jira — payments* (it disarms
on blur or after five seconds), the second removes it — inline, because these
live inside an `aria-modal` dialog and the desktop app has no native confirm.

**+ Add source** — the dialog head's one door (`#intake-add-source`), replacing
the four "+ Add" buttons that sat under four card lists in two dialogs. It opens
an inline three-step flow at the **foot** of the tab that owns the kind
(`AddFlowShell`, which scrolls itself into view) — the tab grows downward, where
the new source's group will appear, and nothing already on screen moves: **What** (tiles: every tracker in the catalog, and
**Repository**) → **Connect** → **What it does**. Each tile carries one line
saying whose work it brings in (`trackerKinds` / `REPO_KIND` in `kit.tsx`).
**GitHub issues live in one place: the GitHub issues tab.** They come in as a
**Repository** with *New issues* ticked; the catalog's *GitHub Issues* tracker
is no tile (`HIDDEN_TRACKER_TILES`), because a second, look-alike tile in the
same row put the same issues under Tickets instead and made people choose
between two doors to one thing. A GitHub Issues source someone already has
keeps working and stays editable on its card in Tickets. While the add flow
is open the head's **+ Add source** is not drawn (the flow is already that
door), and a disabled **Continue ›** reads disabled in dark as in light. On Tickets (and Auto-start) the tiles start with
**nothing picked** and **Continue** disabled under a one-line *Pick your
tracker* hint: a tile only marks the choice, Continue makes the draft, and the
title stays *Add a source* until then — it becomes *Add Jira* once Jira is
chosen. (v0.8.6 drafted the catalog's first entry, so a new user opened a card
already titled *GitHub Issues* over a Provider select set to it, and read it as
"I'm configuring GitHub Issues" before choosing anything.) On GitHub PRs /
GitHub issues the Repository tile is picked — the tab's own kind, never a
tracker — with *PR comments* / *New issues* ticked. A tracker tile pressed on a GitHub tab switches to Tickets with that
tracker's draft open. With nothing configured on a tab, the flow **leads** the
tab on its own until you Cancel it (then an empty line offers **+ Add a ticket
source** / **+ Add a repository**). The tracker and repository halves:

- **A tracker** — picking its tile and pressing **Continue** (‹ Back keeps the
  tile picked AND the draft as typed, a pasted token included — **Continue** on
  the same tile resumes it; past step 1 another tile switches the draft
  straight over; switching Incoming work tabs keeps it too — only **Cancel** drops it)
  starts a draft (`needs_filter: "on"`: it
  auto-starts nothing until a state or label is picked). **Connect** is the
  credentials, each tracker's **API token** with a **Create a token ↗** link to
  the tracker's own token page and a one-line hint naming the button there and
  what the token must be allowed to do (the catalog field's `hint`); a red
  **Required** under a box goes as soon as text is typed in it, not when the
  value is next sent — sent on blur, it went on the mousedown of the button
  reached for, the page moved under the pointer and that first press did
  nothing; **Test & continue** tests the typed values
  WITHOUT saving anything (`POST /api/settings/test/ticketing` with no
  `record`) — the draft stays local, and the verdict, member id and state list
  land on it so step 3's pickers fill in. A failed Test stays on the step with a
  sentence that names the field (Jira: *No Jira site at acme.atlassian.net —
  check the Site URL*, *Jira rejected the email + token pair*, *Can't reach
  acme.atlassian.net from this machine*) and offers *Continue anyway*; the
  *Fill in the marked fields first.* line clears as soon as they are. **What it does** is whose tickets, the states
  and labels, the repo(s), agent and fast-track, and the Advanced fold.
  **Finish** refuses *Anyone's* without a state or label (the server refuses
  that save too) and a source with no repo, and **never switches Auto-start
  tickets on** — adding a source is not consent to start sessions from it.
  **Finish is the one save**: it PUTs the source, then tests it again with
  `record: true` so the stored verdict is honest (a source that still can't
  connect is added with *can't connect yet: …* in the toast; the server, not the
  page, decides whether *Connect your tracker* is done; a save that fails with
  nothing to mark says so — *Not saved — …. Try again.*). Cancel leaves nothing
  behind — nothing was stored. Picking **GitHub Issues** offers *Add it
  as a Repository instead* for "every new issue in a repo".
- **A repository** — the slug once (`owner/name`; the hint names repositories
  already known — on any list, or a ticket source's GitHub repo), **Test
  access** beside it, the GitHub line, and **Use it for** ticks: *Address review
  comments on my PRs* · *Start on new issues* · *Verify what ships*. Lists the
  repository is already on show ticked and locked (*already*). **Add & continue**
  saves every ticked list in **one** `POST /api/settings` (`saveGroups`), then
  shows each ticked use's own fields; **Finish with defaults** saves and closes.
  Nothing here turns a switch on: the first PR repository of a setup that never
  chose is saved with `github.enabled: false`, issue handling stays opt-in.

**View, not settings.** On Tickets, *which states this panel shows* and *whose
tickets it lists* are one **View** menu on the toolbar (`#tk-view`, reading *View:
everyone's · 2 states hidden*): **Whose tickets** (*Everyone's* / *Only mine*,
only when a source ingests anyone's) and **States shown** (one checkbox per
workflow state, with its count). They used to be two selects (*Everyone's
tickets*, *+ Show state…*) and a ✕ on each state heading, and they read as the
source's own **Whose tickets** and **Auto-start states** — which they are not:
the view is per browser, what auto-starts is on each source's heading.

What legitimately differs stays in the tabs: only tickets have workflow-state
buckets inside a source, and only the two GitHub tabs share one credential.

- **Tickets** — its switch is **Tickets** on the Auto-start tab (the same
  `/api/mindflock/status` + `start`/`stop` contract, query key and 4 s interval as
  the sidebar's **Tickets** bar, so the two never disagree). Turning it on while a
  saved source can't connect (its last Test failed, or the listing couldn't reach
  it) asks first — *"Shortcut can't connect. Shortcut rejected the token…
  **Turn on anyway** / **Not now**"* — and while it is on, the switch row says
  *Shortcut can't connect — nothing starts from it until fixed*. A ticket
  source's editor (`TicketSourceEditor`) runs in the order a first-timer fills
  it: **Connection** — the credentials (**API token** …) → **Test** (which also
  loads the workflow states); **What it takes** — **Whose tickets** beside
  **Auto-start states**, then **Auto-start labels**; **Where it goes, and who
  works it** — **Repo URL** / **Repos**, then **Agent** beside **Fast-track to**.
  A collapsed **Advanced options** fold holds the source's **Name**, **Thinking
  effort** and the catalog's optional extras (**Move to state on start**,
  **Comment when moved**, **Claim label (on start)** — whose hint says it assigns
  the ticket to you, except on an *Anyone's* source where it only labels it — the
  optional Test-filled account ids, Jira's **Project key**). The footer is its
  save line (*Saving…* / *Saved ✓* / *Not saved*) and **Remove**; its pill reads
  *Can't connect* with the reason when the last Test failed or the listing
  couldn't reach it. Text fields **save as you type** (on a short pause, on blur,
  on Enter, and when the dialog closes — `intake/autosave.ts`), and the save line
  reads *Saving…* while any field holds text not sent yet, never *Saved ✓*.
  **The safe default:** a source added here auto-starts **nothing** until at
  least one auto-start state (or label) is picked (`needs_filter` on the source;
  the picker says *None picked — nothing auto-starts from this source yet*, rows say *no
  auto-start state picked yet*, and the pipeline's scan skips the source —
  `providers.base.auto_start_waiting`). **Any state — start every ticket assigned
  to me** stays in the state menu as an explicit choice (not on an Anyone's
  source, where the server refuses it — it needs a state or label); sources saved before
  this keep their old "empty = every state" rule. Until a Test has passed a
  state can be **typed** (*Type a state name*); it is swapped for the tracker's
  real state once a Test lists one by that name, a typed name the tracker lacks
  shows as a red chip, and the server starts nothing on a name it can't match
  (Shortcut would otherwise drop it and search every state). A saved state whose
  name isn't known yet shows as *Saved state*, and a chip's ✕ reads *Stop
  auto-starting "Ready for MindFlock"*, never the state's id. **Whose tickets**
  shows the hint for the option that is selected. The work list reads each source's
  auto-start filter from its **saved** settings, so a source the tracker can't
  reach still says *Auto-start only takes tickets in 1 saved state* — never "no
  filter is set". A source that can't be listed is said once, in its own group,
  by its name, in words (*Shortcut rejected the token — press Fix on its
  heading*) — no raw API JSON, no internal id like `sc`, and no group at all for
  a draft that hasn't been saved yet. Rows say **Start** — the quiet weight on a row that
  will auto-start anyway, so the *will auto-start* chip carries it — and every
  row names its repo (*→ payments-api*; on a several-repo source, which one and
  why, with a **Repo** pick under **Options**). **Combine with another ticket
  (deletes this one)…** lives at the bottom of the row's **Options**, under *On
  the tracker*, never beside Start; Escape closes that drawer, then the row's
  Options, before the dialog. A Start the tracker refuses says so in one
  sentence (*Shortcut rejected the API token. Fix it in Incoming work → Tickets…*),
  never its raw JSON. Then
  **Assigned tickets** — the slowest of the three fan-outs (~3 s: a provider
  search per source plus a `git ls-remote` per repo). A **Shortcut** source
  lists what Shortcut's own boards show: archived stories, and stories under an
  archived epic, no longer appear at all. Bucket counts can therefore drop
  without anything changing in the tracker, and a source whose open work is all
  archived now renders an empty heading. No other provider hides archived work,
  and no setting turns this one off
  ([ingestion-pipeline.md](ingestion-pipeline.md#providers)). A source's **Agent CLI**
  lists `GET /api/providers` (so a provider you defined yourself is selectable
  too), its unset option names the app default rather than showing a blank, and
  the source's heading always states which CLI the queue runs — the difference
  between a queue on a hosted CLI and one on a local model is worth seeing
  without opening anything. **Thinking effort** opens the Advanced fold, first thing
  in it, because it qualifies that CLI: a rung means different things on different CLIs (each spells
  it its own way and clamps its own ceiling), so the picker names *that* CLI's
  ceiling and is disabled outright for a CLI with no effort control. It applies
  to every ticket from the queue — ingested automatically or started by hand —
  and an individual ticket can still override it on its row, where the empty
  choice reads **Default (…)** naming the queue's rung. Unset means
  whatever the CLI does on its own; there is deliberately no flock-wide default,
  because how hard to think is a property of the work rather than of the
  installation. Unset **Agent CLI** falls back to `[mindflock].agent`, then the app
  default (see
  [ingestion-pipeline.md](ingestion-pipeline.md#which-agent-cli-a-ticket-runs)).
  **Move to state on start** (Shortcut/Jira/Linear, and Asana as **Move to section on start**; opt-in per source) is
  the ingest-state picker's mirror image: that one filters on where a ticket
  *is*, this one names where it *goes* once a session starts for it — so a board
  stops showing work an agent is already doing as untouched. It reads the same
  live state list (populated by **Test connection**), takes one state, and its
  empty choice — **Leave it where it is** — is the default and the pre-existing
  behavior. It applies to both ways a session starts: the pipeline picking the
  ticket up and **Run ticket** on a row. The move happens after the session is
  live and never fails a launch — a tracker that refuses it (most often a Jira
  status with no transition into it from where the issue sits) logs a warning
  and the session keeps running.
  **Comment when moved** (Shortcut/Jira/Linear/Asana) sits directly under the
  start-state picker: **Off — move it silently** (the default) or **On —
  "MindFlock (you) is taking this on."**, signed with the first name of the
  connected tracker account. It does nothing without a start state, and posts
  only when the move actually changed the ticket's state — so **Run ticket** on
  a ticket already in that state doesn't comment twice. A refused comment is a
  warning; the session keeps running.
- **Pull requests** — **Auto-address review comments**: when a reviewer comments
  on one of *your own* open PRs, a session addresses the comments (it never
  reviews other people's PRs, and the tab never says "review" for it). Off until
  switched on, like Issues: a setup that never chose saves its first repository
  with `github.enabled: false`; saved settings from before keep their meaning
  (unset with repos = on). **Your open pull requests** with **Start**, one
  heading per watched repository; **Skip authors** is now **Ignore comments
  from** (saved as you type, like a repository's own fields). Under the switch, the **GitHub line** says the credential's real state
  — *GitHub — connected as @you — one sign-in for PRs, issues, Verify and Open
  PR · Manage…*, or, amber, *GitHub — not connected — your PRs can't be listed
  or started · Connect GitHub* (`#gh-connect-btn`, from `GET /api/github/status`,
  re-read when the Connect GitHub dialog closes) — opening the [Connect
  GitHub](#first-run-onboarding) dialog: one sign-in, shared with your other
  computers; its **Test** checks the token and your first repository, a
  repository's **Test access** checks one repo. It used to be a stateless
  *Connect GitHub* button inside the Advanced fold that read *Connect* while
  connected. There is no raw token field and no *Test GitHub* button.
- **Issues** — **Auto-start new issues** (opt-in: absent = off), **Open issues**
  with **Start**, one heading per watched repository (`github.issue_repos`,
  independent of review's — the *Use it for* ticks put one repository on both).
  The same **GitHub line** (`#gh-issue-connect-btn`): one credential for both
  tabs.

**Basic vs Advanced, and one rhythm.** Which provider fields are basic is the
catalog's call, not the form's: a field marked `advanced` in
`backend/ticket_ingestion/providers/__init__.py` (never a `required` one — a
hidden field can't be filled) renders inside the editor's **Advanced options**
`<details>`, with the source's name and thinking effort. Fast-track left the
fold: it sits beside **Agent**, where a repository's editor puts it too. The
fold starts closed on a fresh source and **opens on its own** when anything
inside already holds a value someone chose, or when a save refused a field
inside it (`advancedHasValues` in `intake/sourceForm.ts`; a Test-filled id
doesn't count, or every connected source would open it). Inside an editor a
field's own parts sit tight — label, control, hint 5px apart — and the next
field starts 16px below, so a long hint can never read as the next field's.
Fields that pair (Whose tickets / Auto-start states, Agent / Fast-track, a
repository's Agent / Fast-track / Min age) sit side by side in an even grid —
never an auto-fit one, which re-wraps a different number of columns at every
width — and fold to one column below 700px. The work lists keep their own
density.

**A ticket source is connected only after a live test.** A source's editor
carries a three-state pill beside **Connection** — **Connected** (the last Test passed within
a day and nothing Test fills in is missing), **Needs attention** (with why:
*not tested yet — run Test*, the failed test's own message, *<fields> still to
fill in (run Test)*, *last tested over a day ago — retest*) or **Off** (*no
credentials yet*) — read from the verdict stored on the source
(`last_test`), never from whether a token happens to be saved; Settings →
Connections reads the same rule. Required fields wear a red **\***, and a
field Test fills in says *filled by Test*. A save is checked against the
provider catalog (required fields, URL / email / key / gid shapes, *Anyone's*
needing an ingest state); what it refuses shows inline under each field, the
pill reads **Not saved** — *fix the marked fields* — and the typed values stay
for the next try. A save that passes runs Test on its own (only when it
touched the provider or a credential field), and **Test** — **Test again**
once a verdict exists — stores its verdict, member
id and state list on the source, so the state pickers open filled and refresh
from the tracker on focus. A stored secret reads *•••set (saved) — type to
replace*; blank keeps it, and **Clear** forgets it (an explicit `null` on the
PUT). Jira has a *Project key* and Linear a *Team key* (both optional — where
New → Ticket files, and Linear's bound on *Anyone's*). Asana's **Workspace**
is looked up by Test from the token — one workspace fills it in, several offer
**Pick a workspace…** — and it gains **Ingest sections**, *Anyone's — by
section*, **Move to section on start** and **Comment when moved**. A GitHub
Issues source has no token field; one saved before the single GitHub credential
still carries its own and says *This source still has its own token — move it
to Settings → Connections → GitHub → Connect (read as a fallback this release,
ignored from the next)*.

A ticket source's and a repository's **Fast-track to** offer **Off** plus the
same ladder minus Merge — *How far each ticket
goes after its agent finishes. Merge is per-ticket only — a source default runs
with nobody watching.* A source that stored the old `agent` depth shows Off.

**Per-repo settings, with inherited defaults** — a watched repository's editor
(`RepoEditor` in `intake/RepoSources.tsx`, attached under its heading) carries
its **Agent CLI**, **Fast-track to**, **min age**, **base branch** (PR only —
issue work always branches off the repo's own default), **ignore … from**,
**Test access** and **Remove**; the heading always names the CLI that repo's
sessions run. A per-repo value is what a multi-repo setup needs — "watch this
one too, but give it half an hour of grace and run it on codex". The tab-wide
fields are in the tab's **Advanced options** fold and are the **defaults a
blank field inherits** (the placeholder shows the inherited value, so empty
reads as "inherit 15" rather than "no grace period"), alongside the genuinely
one-per-app setting, the poll interval. The GitHub token is not here: it is the
Connect GitHub dialog's.

**One repository, three uses.** The same repository can be watched for PR
comments (`github.repos`), new issues (`github.issue_repos`) and by Verify
(`repository.verify_repos`) — still three lists in settings.json (settings
sync, the pipeline's restart signature and older computers read those keys), but
on screen it is added once and its uses are ticks. Every editor starts with
**Use it for: PR comments · New issues · Verify** — its own surface's tick shown
on and locked (taking it off the list you are looking at is Remove's job, which
asks first) — and ticking another puts it on that list. `intake/repoUses.ts`
turns ticks into **one** `POST /api/settings` spanning both groups
(`useSettings().saveGroups`: one echo, one settings-hook pass, one pipeline
restart), and owns the rules each list carries: the first PR repository of a
setup that never chose is saved with `github.enabled: false`; leaving an
Incoming work list drops that repository's block (a couple of menu picks); leaving
Verify **keeps** its block (the user's own words — live branch, where it runs,
notes — and the backend reads an orphan block as nothing). It replaced a
hint that admitted *Separate from the other GitHub tab's list*.
Storage is `github.repo_settings` / `github.issue_repo_settings` — maps keyed by
`owner/name` whose block may carry `agent`, `depth`, `base_branch` (PR only),
`min_age_minutes`, `skip_authors`; an absent key or blank value inherits. A
field's save is built on the editor's own copy of the map, so two quick edits
compose (the map is written wholesale). See
`backend/config/settings.py` (`REPO_OVERRIDE_KEYS`, `_repo_overrides`,
`GithubSettings`) for the shape and `backend/ticket_ingestion/config.py`
(`GithubConfig.min_age_for` / `base_branch_for` / `skip_authors_for` /
`agent_for_repo` and the `issue_*` twins, plus `pr_agent(repo)` /
`issue_agent(repo)`) for how the monitors resolve them — every filter goes
through one of those rather than reading the flat field.

**Test access** (`POST /api/settings/test/github-repo`, body `{repo}` →
`{ok, name, private, default_branch, can_push}`, always HTTP 200) is the
per-repo twin of the Connect GitHub dialog's **Test** (`/api/settings/test/github`,
who the token is and whether it reaches your first repository): this one
answers "does it reach *this* repo", which is the failure people
actually hit — a typo'd slug, or a private repo the PAT has no scope for (GitHub
404s both, so the message covers both readings). On the Issues tab a read-only
token is called out, since issue work has to push a branch.

**Work lists group by source — always, on every tab.** "Which provider is this
from?" is the question a queue has to answer before any other, and a heading
answers it once for however many rows sit under it. A per-row label was the
alternative and it does not scale: the same name repeated down a column of 500.

**Tickets add a third level, because the providers have one.** A source with
several workflows/boards has to qualify its state names to keep them unique —
Shortcut returns `Product Development · Deferred`, `DevOps · Unscheduled` — so a
flat list wrote `PRODUCT DEVELOPMENT ·` onto seven consecutive headings. The
workflow becomes a level of its own and the qualifier is written once:

```
▾ Allure Security          52   auto-ingests Product Development · Will do
   ▾ Product Development   48
      ▸ Deferred           20  ✕
      ▸ Unscheduled        13  ✕
      ▸ Will do             4  ✕
   ▾ DevOps                 3
      ▸ Unscheduled         1  ✕
   ▾ Creative               1
      ▸ Unstarted           1  ✕
```

Every heading in that tree is a press-target and is styled as one: a hit area, a
hover fill, a caret that *rotates* rather than swapping ▸ for ▾, and — on the
source, which is a section header as well as a control — a filled band. As plain
text beside a small caret, the top-level heading read as a stray line of copy and
people did not find the tickets under it. The source band also carries the
source's **Edit** / **Fix** and its pressable note (see *Add once, edit where it
shows* above).

`GET /api/tickets` carries a `bucket_meta` map (`{bucket: {group, label}}`) so the
UI nests without splitting strings: the provider reports the workflow (`group`)
and the unqualified state (`label`) alongside the composite `name`, which stays
the unique bucket key that the **View** menu's *States shown* and `done_buckets` are indexed by
(see `TicketProvider.list_states`). A provider with one workflow — or none, like
Jira and Linear — reports an empty `group`, the level doesn't render, and the
bucket keeps its own name. The two GitHub tabs have no analogous middle level:
their hierarchy is repository → rows.

The
source heading carries a count and what that source auto-starts ("auto-starts
In Progress, Ready" / "auto-starts every state" / "can't connect — …"), which
is also why `GET /api/tickets` gained a top-level `source_labels` map covering
**every** configured source — one that returned nothing, or errored, still needs
a heading to say so under. Bucket **show/hide** is app-wide by name (choosing
"I don't care about Completed" means it everywhere; done-type buckets start
unticked under **View**), while a bucket's **open/closed** state is per
source, keyed `source::bucket`. Both live in `localStorage`
(`mf_ticket_buckets`, `mf_ticket_buckets_open`, `mf_work_ticket_sources`;
`mf_work_pr_groups` / `mf_work_issue_groups` for the repo groups) rather than
settings.json — "I collapsed Backlog on this laptop" is not a property of the
flock. Source groups default open (the rows are why you came), state buckets
default closed (the headings with their counts are the overview), and both are
stored as the set of exceptions so a fresh install writes nothing. The panel
still lists work you are about to move *into* an ingest state, not only what
already matches the source's filters — Jira, Linear and Shortcut annotate each
ticket with its workflow state, while GitHub Issues and Asana expose no
workflow-state model and land in `No state`.

**Work that is already on this machine leads with Reopen.** A row for an item
that has been worked once already said so in chips — *already started before*, *a branch
for it exists on the remote* — and then offered exactly one button, **Begin work**,
which starts it over. But the workspace is usually still right there: ending a
session keeps its worktree (see Recently closed), and a run whose session was lost
to a restart leaves its worktree behind too. Starting fresh on top of that either
collides with it or silently duplicates it.

So all three panels ask the other question — *is the work still here?* — in one
place (`backend/web/core/reopen.py`), because the three share their row rendering
and must not disagree about what a row can do. Resolution is most-informative
first: a **recently-closed session** for the item, whose stashed data restores the
branch, program, prompt and provisioning flags rather than approximating them; a
**provisioned clone directory** or other known workspace path, where an `isdir`
is the whole probe: a PR row's `workspace_path` (the worktree holding the PR's
head branch in its repo's base clone, else the PR's fallback clone
`pr-<slug>`), or a clone-strategy ticket/issue workspace at its deterministic
path; or a
**worktree still holding the item's branch**, found by asking the base clone (one
`git worktree list` per repo per request, indexed). A directory with no `.git` in
it does not count: a half-deleted workspace would otherwise offer a Reopen that
lands the agent somewhere every git-backed panel then fails against.

When something is found the row leads with **Reopen window** — the primary
button, with the start demoted to the quiet one beneath it, since reopening is the
action and starting over is the alternative. Its tooltip names which thing is
being reopened (*session ended 2d ago* / *workspace left on this machine*), its
branch and its path. Nothing is hidden: a leftover workspace can be one you mean
to abandon, and **Begin work** still reclaims it when it holds no work.

`POST /api/intake/reopen` takes the item's identity in the same shape its start
route takes, never a path from the client, so a panel left open for an hour cannot
name a directory that has since been deleted — the server re-resolves and answers
**410** (*"no workspace for this item is left on this machine — use Start to
start it fresh"*) when it is gone, **409** when the session is already open, and
restores a closed entry in full or, for a workspace whose session is gone, opens a
fresh **in-place** session on the directory. In-place because the directory is not
MindFlock's to delete: ending that session must leave the work exactly where it
was. Every part of the probe is read-only and best-effort, and any failure answers
"nothing found", which is precisely how the panels behaved before.

**Duplicate tickets are merged away, in the tracker.** Two people file the same
task constantly, and until this existed the queue's only answers were to start
two sessions on it or to remember forever that sc-41 is "really" sc-38 — neither
of which is visible to the person who filed the second one. So a ticket row's
**Options** end with **Combine with another ticket (deletes this one)…**, under
an *On the tracker* heading (tracker housekeeping, kept away from **Start**):
pick the ticket to keep from the *same* source, confirm (*Confirm — delete
sc-41, keep sc-38*), and
everything the duplicate has — description, acceptance criteria, comments and
attached files — is appended to the survivor's description, a comment on the
survivor records where it came from, and the duplicate is **deleted from the
tracker**. In Shortcut, Jira, Linear and GitHub, not just here; Asana's adapter
implements no merge writes, so its rows never show it (the server stamps
`merge_ready` per row from the adapter's own `can_merge`, rather than the UI
keeping a second list of which providers can write). *Merging* is the capability
Asana lacks — it can still **file** a new ticket, which every provider can; see
[New → Ticket](#new--ticket-file-a-ticket-by-describing-it) for the other
direction, filling this panel rather than tidying it. A ticket filed there shows
up in this list because filing drops the panel's cached fan-out, not because the
panel went back to the tracker — so it arrives on the next poll rather than
instantly.

The four steps run in an order chosen so that every partial failure is a
*recoverable* one, and the surface is built to report which one happened rather
than to claim success: the append runs first (a failure there leaves both
tickets exactly as they were), and the delete runs **last** (a failure there
leaves a duplicated ticket rather than an erased one). So the result is not a
tick — it is a sentence, and only "the content is on the survivor AND the
original is gone" is green. *"…was copied into sc-38, but it could NOT be
deleted — your Jira account needs the project's Delete Issues permission"* goes
to the bottom-right card instead of a 1.4 s toast, because it is an instruction
and somebody still has to act on it.

The trigger sits in the **action column**, at the quiet weight the demoted
**Begin work** already uses. It shipped for one afternoon as a chip in the meta
line instead — on the theory that a rare action should not cost a common row any
height — and that was wrong twice: the meta line wraps, so on any row with a real
skip reason it took a line anyway, and a control sitting among `6d old` and `not
in an ingest state` inherits their grey passive reading and stops looking
pressable. It was reported missing by someone looking straight at it. The meta
line is where a row states facts about itself; actions belong in the column that
holds actions.

The confirmation is a **drawer under the row**, not a dialog and not a native
`confirm()`. These rows already live inside an `aria-modal` dialog, and a second
window opened from inside one is painted by the wrong layer and steals focus
from a dialog that still thinks it owns it — the lesson Verify wrote down at
length. The primary button **arms** rather than firing: the first press turns
*Merge and delete sc-41* into a red *Confirm — delete sc-41*. Everything else on
this panel is reversible, and this one reaches into a system MindFlock does not
own and destroys something other people can see; two presses is the cheapest
honest guard, and it costs nothing because nobody merges tickets in a hurry.
A session open on the merged-away ticket is named in the drawer and deliberately
left running — the work in it is real and possibly uncommitted, and closing it
is not this button's decision.

**Every row can be started on a different coding CLI, for that one launch** — a
small picker beside **Begin work** / **Begin review** / **Start work**, whose
empty choice names what the row's source or repo card would use ("Default
(codex)", or "Default (app default)"), so it is never a mystery. You notice mid-review that this one wants a
different model; re-configuring the whole queue to run one item is the wrong
shape of action, so the override is not persisted. All three start routes
(`POST /api/tickets/start`, `/api/github/prs/review`, `/api/github/issues/start`)
accept an optional `agent`; it outranks the source/repo card's own agent, and an
unknown name is a **400** rather than a silent fall back to the default
(`_start_agent_override` in `server.py` — a typo that quietly ran the wrong CLI
is worse than a rejected request).

Beside it sit the other two per-launch pickers, on the same line and with the
same "just this item" lifetime: **how far** to carry it and **how hard to
think** about it. **How far** is the same Fast-track ladder as everywhere else
— **Off** / **Commit** / **Push** / **Open PR** / **Merge when green** — led by
**Default (X)**, naming what the source would do; an explicit **Off** is
offered only when that default isn't already Off, and an individual item may
choose *Merge*, which a source default may not. There is no *Agent only* rung:
a stored `agent` depth reads as Off, which is what it always did.

**The pickers fold behind Options.** A row shows a muted one-liner of what
**Start** will use — e.g. *claude · Off · default effort* — and a quiet
**Options** toggle (`.ik-item-opts`, `aria-expanded`); the three selects appear
when it is open, or as soon as any of them holds a choice, so a pick is never
hidden. The effort ladder is neutral — Low, Medium, High, Extra
high, Max, Ultra — and the server translates the rung into whichever CLI the row
launches, so the picker labels what will actually happen: a rung above that CLI's
ceiling reads "Max (→ Extra high)", the top rung is named the way the CLI names
it ("Ultra (ultracode)" on Claude Code, which starts the session with `--effort
ultracode` rather than at Max), and a CLI with no effort setting disables the control
outright ("No effort control (aider)") rather than leaving one that quietly does
nothing. The rungs come from `GET /api/providers` (`effort.levels`); the
translation table is in [providers.md](providers.md). All three pickers share one
line-and-a-half above a button that hugs its label: they used to stretch the
primary button to their own width, which turned **Begin work** into a bar.

**An intake-armed run no longer commits under the item's name.** A run started
from a ticket, PR or issue used to carry that item's name as its commit message,
and a run armed with ⏩ carried a generated *"Work on `<session>`"* — both
describe the *request*, not the change that was made. Those are now marked as
**placeholders**, and at commit time — the one moment the diff is final — the
placeholder is replaced by a message written from that diff (the same generator
the ✨ button uses), with the item's id and title passed in as context and kept
as the fallback if the generator fails or times out. A message **you typed** is
never touched, and neither is the on-disk one a blocked commit left behind for
its retry. Re-arming with ⏩ inherits the previously armed message *along with
its placeholder flag*, so pressing it again cannot freeze a placeholder into the
commit.

**Failures pop up bottom-right**, as a card with a red rule — the corner the
connection-lost card already owns (`lib/errorPop.ts`), not the 1.4s bottom-centre
confirmation strip `toast()` uses. A refused start answers with a paragraph of git
output whose remedy is its last sentence ("… is already checked out at `<path>`.
Kill that session first"), and it has to survive long enough to be read: the cards
stack, newest nearest the corner, and stay until dismissed. The same card is where
a *recorded* failure reason goes — the chip shows the front of the sentence and
opens the rest on click, instead of wrapping three lines of git output into the
row and reformatting the list around it.

Two related fixes live behind this surface: a ticketing source's **Agent CLI is
re-read from disk when a ticket is stamped** (`source_agent_now`), so switching
it in the UI applies to the next ticket rather than the next pipeline restart —
and *clearing* it now clears it, instead of the boot snapshot's value living on;
and a **forced** start resolves the per-repo / per-source agent rather than
jumping straight to the app default.

`GET /api/github/prs` also lists PRs into **every** base branch now and explains
a non-matching one as a skip reason (`"targets X, not the watched base (Y)"`)
instead of filtering the row out server-side — a PR sitting there with no chips
read as "queued" when the monitor would never see it. **Begin review** works on
those too.

### Panel lists are cached, not refetched per visit

The three list panels — **Assigned tickets**, **Pull requests**' open PRs,
**Issues**' open issues — each fan out to a slow upstream. They no longer live in
per-tab React state (which the dialog threw away on close, and a tab switch
unmounts anyway); they're held in the query client
(`frontend/src/state/queries.ts`), so reopening the dialog or switching away and
back shows the last list **immediately** while a refresh runs behind it. The
panel's note area says `Loading…` on a cold panel and `Refreshing…` over rows
already on screen. A cached list can therefore still hold a row for a story
archived since it was fetched — and **starting that row bypasses the archived
filter**, because a force-start goes through `fetch(ticket_id)`, which does not
apply it. **Refresh** re-lists and the row disappears.
Opening the Incoming work dialog **prefetches all three**
(`prefetchIntakePanels()`), so clicking through to one finds it loaded — and it is
what fills the tab strip's counts, which read the same cached query the tab does
and therefore can never disagree with the list underneath.
**Refresh** sends `?fresh=1`, which skips the server's cache and waits for a real
sweep, so the click means what it says: a poll already in flight is cancelled
first (otherwise the click would only wait on it), and the button reads
*Refreshing…*, disabled, until the new list is in. A force-start row action deliberately
does *not*: it re-lists from the cache a few seconds later, because `has_session`
is annotated live on every response — even a cached one — so the cheap re-list
already shows the session it just created.

Two consequences worth knowing:

- A failed load now **keeps the previous rows** and adds an error banner instead
  of emptying the panel, and the server keeps serving its last known list for up
  to 5 minutes through an upstream blip (see [web-api.md](web-api.md)). A
  per-source failure on the Tickets tab is reported on that source's own heading
  and in the note line, not by failing the whole panel.
- Because opening Incoming work warms all three, it costs up to three ticket/GitHub
  fan-outs even if you only glance at the counts — and an integration that isn't
  configured yet will have its `Could not list …` error ready the moment you
  first open that tab.
- A stale answer brings the panel back for the fresh copy after 2 s; after three
  stale (or failed) answers in a row it waits 15 s between asks instead, and the
  list says *Couldn't refresh · Retry* until a fresh answer arrives. The
  Auto-start tab shows a section's failure (*Couldn't list PRs: …*, with Retry)
  rather than *Not set up yet* or *Nothing waiting*.

## Customize

Customize is **Settings › Appearance › Layout** (T-070: one home each). Its
cards are **Sidebar**, **Tile head** (the pane header page) and **Bars**
(`components/settings/screens/Layout.tsx`), then *Optional items*. The
settings registry names the same cards (it has no "Layout" card of its own),
and each card carries its setting's id, so a search for "hidden sidebar
bars" or "tile head" lands on it. The sidebar
footer's **⚙ Customize** button (title *Choose which bars the sidebar shows —
Prompts, Assistant, Tickets…*), the palette's **Customize…**, a tile's
**Customize header…** and Extensions' **Arrange bars…** still open
`"customize"`: `components/customize/CustomizeDialog.tsx` draws nothing and
hands off to the page, scrolled to the card asked for (this browser's
`mf_customize_page`: Sidebar, or Tile head for `pane`). A bar's right-click
**Customize…** lands on **Bars**. Each of Sidebar and Tile head has one line
saying what it changes and a **Reset to default** at its head (greyed while
it is already the default), with **Undo** on its toast. Every row on both
pages is the same shape (`CustomizeRow.tsx`): a ⠿ grip to drag
it, a switch, the item's name over one line saying what it is or when it
shows, and **↑ ↓** to move it from the keyboard. Long explanations sit behind
an ⓘ (InfoTip), not in the rows.

**Sidebar** — *Choose which bars sit around your session list, and in what
order.* *Show in the sidebar*: one row per bar, built-in and extension, in
sidebar order (the same `hidden_bars` / `bar_order` prefs the bars always
used), with the session list drawn as a fixed dashed divider — moving a bar
past it moves it below (or above) your sessions, as dragging its grip in the
sidebar does. Each built-in bar says when it has something to show —
*What your sessions cost* (Usage); *How full this machine's memory is, and
what holds it* (Memory); *Appears once a ticket source is connected*
with an **Incoming work → Tickets** link (Tickets); *Appears once a repository is
added* with **Incoming work → GitHub PRs** / **Incoming work → GitHub issues** (Pull requests,
Issues); *Appears once Verify tracks a repository or has a checklist* with
**Open Verify** (the sidebar's Verify bar — the top bar's **Verify** button is
always there); *Chat, and its editable agent file* (Assistant); *Files,
pictures and text every session can use — with a count of what an agent or
your phone added* (Shared files);
*Your saved prompts — pick one to paste it into the session you are in* with **Manage
prompts** (Prompts); *Things you need to do by hand — manual test steps, anything
waiting on you* with **Settings → Extensions** (To-do — an extension bar MindFlock
ships carries its own line, `EXT_NOTES` keyed `ext:<id>`); *From an extension* for
any other extension's bar. *Session list*
→ **Find a session**. Reset brings back the starter bars (Usage, Memory, Tickets,
Assistant, Shared files), the default order and the Find row.

**Tile head** (the old Pane header page) — *The tabs and buttons along the top
of a session tile. The rest stay in its More menu.* On top, a **live preview** (sticky, so
it stays in view as you switch rows below it): a header drawn with the real
header's classes, twice — *Room to spare* (words) and *Too narrow for words*
(icons) — that changes as you switch or move a row. Then **Tabs** (Agent,
Terminal, Diff, Queue, Map — *A picture of the code: where each agent is
working, what could break, and which folders an agent may touch*, off by default and
showing up by itself when it helps — Route; a team run's lead also gets its
Team run tab, by itself) and **Buttons** (Fast-track ⏩, Copy
entire history, Next step (Commit…), History, Cost, Diff stats, Hide −), each
ordered among its own kind. Agent's switch is locked on. ⋯ is not a row: it
is always last, and holds everything switched off here (see
[The pane header](#the-pane-header)). The choice is the synced pref
`pane_header` (`{order, hidden}`, localStorage `mf_paneheader`), so it
follows you to your other computers; `null` (Reset) is the default set. An item
a newer build adds, which an older saved choice never mentioned, takes its
own default rather than vanishing or appearing uninvited.

**Bars** — a switch per optional item of the bars, the same list and the same
tick as each bar's right-click *Show in the bar* (`ui.bars`): the mic and Help
in the upper bar; branch, route, ports, working counts, computers and usage in
the bottom bar. The items *Optional items* switches (version, Scheduled,
Ideas, memory and CPU when calm) stay in that card only. The bars themselves
cannot be hidden.

Customize holds what is optional. Set-and-forget configuration stays in
[Settings](#settings-), and anything that needs you is in the bell.

There is no Outbox. It used to be a third tab, a read-only log of outbound
work; each thing it held now lives elsewhere:

- what needs you (answers, ask-first approvals, escalations, a lead's plan
  or PR) — the bell's **Needs you** (see [Notifications](#notifications-));
- a team run's queued lines (**Start now** / **Take out of run**) — the team run header's ⋯
  menu (below); for a split or one-for-all team run, which has no header, the
  same buttons sit on each queued piece in its lead's Team run tab;
- a finished team run's summary — **Copy summary** in that same menu, or at the
  top of the lead's Team run tab for a split or one-for-all team run;
- what is shipping — each row's own status line (`⇡ opening PR`, below).

The *Shipped today* log is gone; a session's PR and checks stay on its row.

## Team runs on the rail

Sessions started together sit under a team run header — the same header family
as computer groups: `▾ Q4 PAYMENTS → PR (1) 1/6 shipped`. The gold badge is how
many need you; a click (or `Enter` on its fold button, which `Tab` reaches)
folds the team run, and **⋯** on hover or focus has Pause / Resume,
Add lines…, the queued lines (**Start now** / **Take out of run**) and Cancel… (an
inline confirm that starts on **Keep going**; sessions and branches are kept);
the menu takes the arrow keys and `Esc` returns focus to ⋯. Once the team run has finished,
the menu has **Copy summary** instead: it copies the team run's summary as
Markdown (*Copied the summary as Markdown*). The bell's cached copy covers a
week of finished team runs; an older one is read from the team run's own record
(`GET /api/runs/{id}`), and the item is disabled — *MindFlock has no summary
for this team run* — only when neither has one. The header is
`li.run-group-head` with `data-run` set to the team run's id.
A header appears only for a team run of two or more, and **On their own** only
under at least one header. A split or one-for-all team run never gets one: it is
a family under its lead, and its lead's Team run tab holds what the header's ⋯
would — **Start now** / **Take out of run** on a queued piece and, once finished,
**Copy summary**. While the team run waits, the header shows a badge: *usage*
for a usage limit, or else *memory* while the [memory
guard](session-engine.md#memory-guard) holds its queued lines (tooltip *Memory
is low — queued lines start once it recovers*; the header's tooltip says
*waiting for memory — queued lines start once it recovers*). Queued lines are
dim, with a hollow dot and no number. Headers and queued lines are never rail keys: Alt+N numbering skips
them, and a folded team run's rows leave the numbering like a folded computer's.

Every session with fast-track on leads its status line with the target, so a
narrow rail cuts the detail and never the target: `→ PR · working 12m`, `⇡ opening PR`,
`✓ PR #318 · checks ✓`, `? needs you · question`, `→ commit, asks first · idle`,
`! hooks failed twice — open the bell`,
`→ commit, asks first · ready — approve in the bell`. A team run member (or any
session with fast-track on) on a prompt gets the answer strip under its row,
like a family worker — and so does any asking session whose pane is not on
screen, since nothing else there shows its question. A line that ends **open the bell** or **approve in the
bell** is clickable and opens the bell on that session's row.

**Notifications.** The bell's history lists a team run's escalations, its finish,
and each line that shipped, under the team run's name. Clicking one opens the
lead's Team run tab when the team run has a lead; otherwise an escalation scrolls to its
**Needs you** row, and a finish or shipped row (or an escalation already
answered) closes the bell and shows the team run where it lives: its rail header
scrolls into view and pulses once. A team run with no header — a split or
one-for-all team run, a team run of one, or one whose header was pruned or filtered
off the rail — opens its lead's Team run tab instead, else selects a member row
still open; with nothing of the team run left it just closes the bell. A
`run.needs_you` toast opens the lead's Team run tab, else the bell, and a
`run.finished` toast shows the team run the same way. Rows
obey the `run_needs_you` / `run_finished` switches in Settings → Notifications,
and a prompt is never announced twice (the session's own "Needs you" row
covers it). At most one team run toast per 30 seconds.

## Routes on rails: asks, owed checks, Start at, Fly again

The backend is docs/flights.md "Round 21".

- **A stop that asks** (`lib/stopAsks.ts`, one helper every surface reads; the
  parts are `components/flights/PerchAsks.tsx`).
  - A review stop out of fix rounds (`detail.ask: "unresolved"`) shows the
    server's sentence ("2 findings still open after 3 rounds"), the findings
    in a scrolling box, **Give it another round** (primary: the step's retry)
    and **Carry on** (the step's done). On the stop's box, the Overview tile, the
    pane strip, the stop dialog, the stop menu and the bell's row.
  - A stop that finished but whose result could not be read (`detail.ask:
    "unread"`, any kind; docs/flights.md "A stop never repeats silently")
    shows the server's sentence ("Security review finished but its result
    could not be read"), what it said (`detail.said`) in the same scrolling
    box, **Run it again** (primary: the step's retry), **Count it as passed**
    (the step's done), **Send it to the agent** (the step's fix: what it said
    goes to the agent as findings and counts a round; shown only with a
    session and something said, `lib/stopAsks.ts` `canSendSaid`) and **Stop
    the route**. On the pane strip, the Overview tile, the stop dialog and
    the bell's row. The phone page words it the same way: its Home card
    leads with Run it again and "More answers…" opens the sheet with the
    four named answers, each with what it does (`mobile.js` `routeModel`).
  - A stop that ran more than once lists why under "Why it ran again" in its
    dialog (`step_states[sid].repeats`, `lib/flights.ts` `repeatLines`): "Run
    2: after the agent's fix (round 1): the security review has 1 finding".
  - A Wait for me stop that carries owed checks (`detail.ask: "owed"`) lists
    them under each Verify stop's title, with **Done — they all work**, Skip,
    and per group **This one didn't work**, which takes a one-line note and
    posts the plan's confirm with `verified: false`.
- **Owed checks while the route flies.** A muted link with the server's
  `owed_note` ("2 checks owed to you at the end") on the pane strip, the Route
  tab's head, the Board card, the Overview line's head bar and the sidebar name's
  tooltip. Hover or press lists the items. It is not a needs-you state, and it
  goes away once the route waits on you or has finished.
- **Start at, and carrying on** (`lib/routeStart.ts`,
  `components/flights/RouteStartMenu.tsx`). Starting a saved route on a
  session asks `POST /api/flights/check` first. No resume point: it starts as
  before, in one click. With one, a small menu opens at the click: "Carries
  on at Push — where it stopped 2h ago (its session was deleted)", **Carry on
  at Push** (focused), **Start from the beginning**, **Start at another
  stop…**. **Start at…** beside "Run these stops" lists the route's stops
  ("3. Push · Ship"); a later stop flies now.
- **Run it again** on an ended route (called "Fly again" until 2026-11-20,
  then "Run again"; the words table says Run it again): "Run it again from
  Push" and "Run it again from another stop…" on a finished, stopped or
  failed route's ⋯ menu, on the Finished list's cards and on the Route tab's
  head; right-click a stop of a finished route for "Run it again from here". The toast says which session took it
  ("Reopened sc-42 and running again from Push").
- **The stop editor** gets the new fields from `/api/flights/kinds`: a review
  stop's **Fix rounds** and **Findings still open after the last round**, a
  Verify stop's **When it needs you**.

## Verify

### Verify is the session's own agent

**Since 2026-11-10 (owner request; polished the same day).** Verify is done
by the session that did the work: its agent writes its own actionable test
steps and works them **in its own terminal**, and tells the person in its
reply whatever only a person can do. When there are such steps, **a person
must confirm that verification is complete.**

**Starting it.** **Verify** on a session's ⋯ menu (or **Verify again** on its
pane row) opens a small form **in the pane's verify row**
(`components/behaviors/VerifyStartForm.tsx`): a box *What should it prove?
(optional)* and, only when the session's repo has Verify environments, a
**Where** pick (*This branch* + the environments). Enter starts it, even
empty; Shift+Enter is a new line; Escape closes it and gives focus back to
what opened it. It posts `POST /api/instances/{title}/verify` `{notes?,
environment?}` (no `environment` for *This branch*); work that has not
shipped is checked on its own branch. When the agent is mid-turn the toast
says "Verify starts when <session>'s current turn ends". (On a session that
was never verified the pane has no verify row yet, so the menu item opens the
pane, waits 600 ms for the row, then starts at once without the form —
`Pane.tsx` still draws the row only when `inst.verify` is set.)

The session row carries it as `verify` (`null`, or `{state, plan, steps:
{total, agent_done, human}, human_steps, failed_steps, detail, at,
progress_at, current, queued, file_error?}` — docs/web-api.md), and the
[one session state](#one-session-state) reads it. Every surface — the pill,
the Verify card, the verdict chip, the Ship menu and the bell — uses the same
words:

| `verify.state` | The pill | Where you act |
|---|---|---|
| `verifying` | **Verifying** (its own violet tone, out of the bell) — *3 of 5 steps done* | nothing to do; **Steps**, **Stop verifying** |
| `needs_you` | **Confirm verified** (in the bell, its line listing your steps) | do the listed steps, then **Confirm verified** or **Not verified…** |
| `failed` | **Verify failed** (red, in the bell) — what failed | **Let its agent fix it**, **Verify again**, **Dismiss** |
| `blocked` | **Verify blocked** (red, in the bell) — why | **Verify again**, **Dismiss** |
| `passed` | **Verified**, calm, for ten minutes | — |

Only a pass fades; a failed or blocked Verify stays on the row until you
verify again or press **Dismiss** (`POST /api/test-plans/{id}/dismiss`).

**The pane's verify row** (`grid/PaneVerifyStrip.tsx`) sits directly under
the route's strip (under the head when there is no route). Its first line is
a fixed height with a glyph per state, so the terminal never jumps. By state:

- `verifying` — "Step 4 of 5: <the step>", with "· quiet 3 min" once the
  agent has been quiet for two minutes; "Waiting for <session>'s turn to end"
  while the check is queued; the results-file sentence under it when the file
  can't be read. **Steps** (the card) and **Stop verifying** — toast "Stopped
  verifying <session> — the session keeps running" (`POST
  /api/test-plans/{id}/cancel`).
- `needs_you` — "Needs you — the agent did its steps; do yours, then confirm"
  (or "Needs you — sign off on what the agent verified"), your steps, and the
  confirm below.
- `failed` — what failed, step by step, with **Let its agent fix it**
  (primary: `POST /api/test-plans/{id}/fix {in_session: true}` — the
  session's own agent gets the failed steps with what was expected and seen,
  fixes them and verifies again when its turn ends), **Verify again**,
  **Steps** and **Dismiss**.
- `blocked` — why, with **Verify again**, **Steps** and **Dismiss**.
- `passed` — "All N steps passed" with **Steps**, for its ten minutes.

**Confirm verified / Not verified…** (`VerifyConfirm`, components/behaviors)
sit under the person's steps — each step's text, what to paste (the step's
`paste`: the exact chat command, URL or value, in a monospace box with a
**Copy** button — `PasteBox`, components/behaviors — that copies through
`lib/clipboard`'s `copyText`, since Electron blocks `navigator.clipboard`,
reads *Copied* for a moment and never lets the press reach a drag or
selection), what should happen, and, for a step the agent left for you, why
("the agent couldn't: …") — on the
pane's verify row, the bell's row, the Verify card and a **Verify stop**
parked on you. With more than one step for you, each gets ✓ / ✗ (all ✓ to
start; a ✗ needs a note) and the confirm sends `steps: {id: "pass"|"fail"}`.
With no steps for you the heading is the agent's own line and the button
reads **Sign off**. **Not verified…** opens an inline note (*What did you
see? The agent gets this*) — never `window.prompt()`, which Electron doesn't
have — and the note is delivered to the session's agent: the toast reads
"Sent to <session>'s agent", else "Saved on the check". A 409 means it
stopped waiting (someone else answered); the error card says so. The phone (`/m`) has them too — see
[On the phone](#verify-on-the-phone) below.

**The Verify card** (the Overview's Behaviors card, `BehaviorsCard.tsx`) is titled
**Verify**, with a one-line tally in its head ("4 passed · 1 failed · 1 needs
you") and ONE action. A failed Verify's primary is **Let its agent fix it**
(the same same-session fix); **Fix in a new session** is under its ⋯. Each
step shows its result and who answered it ("Failed · by the agent"), the
full evidence, a person's override beside the agent's own note, and a
blocked step's *Why:* even when folded. A Verify whose agent wrote no steps
reads "Verify blocked — its agent wrote no steps" with **Verify again**, and
never counts as waiting on you.

**One place to go.** The verdict chip, the Ship menu's single **Verify** item
(it shows the steps once a verify exists) and the bell's Verify rows all open
the session's Verify steps (`openBehaviors({planId, title})`). Bell rows are
titled "Verify failed — <session>", "Verify needs you — <session>" or "Verify
blocked — <session>", and one Verify is one row (a route parked on that
Verify adds none). The ⋯ menu's item is **Verify** / **Verify again**, or
**Stop verifying** while it runs; the menu never shows two Verify entries.

<a id="verify-on-the-phone"></a>
**On the phone (`/m`).** `mobile.js` mirrors the pills, their words and their
ranking (`sessionState`, `needsYouKind`), in tones of its own in `mobile.css`:
**Verifying** in the desktop's violet (`--tone-verifying`, a pulsing dot) and
**Verified** in a calm green (`--tone-verified`, no glow). A verify in
`needs_you` draws the person's steps (each with its paste and **Copy** when it
has one, and *Expect: …*) and **Confirm
verified** / **Not verified…** in two places: a card for the current session
under the header (`#verify-card`, under the plan and flight cards), and under
that session's row in the **Sessions** sheet — the phone's Needs-you list.
**Not verified…** turns the buttons into an inline note (*What did you see?
The agent gets this*) with **Not verified** and **Cancel** (Enter sends, Esc
cancels); never `window.prompt()`. The note and an answer in flight are kept
per plan, so the 4 s poll redrawing the sheet loses neither, and the card and
the sheet can't answer twice. Both post the same `POST
/api/test-plans/{plan}/confirm` body as the desktop (`{verified: true}`, or
`{verified: false, note}` — no `note` when it is empty). The result is said
the phone's way, in the status line: *Confirmed verified* / *Marked not
verified — the agent gets your note*; a refusal is said there and stays under
the buttons — a 409 as *… it isn't waiting for you any more (someone already
answered)*. The pill's tooltip says to press Confirm verified (no longer "on
the desktop"). A session's **⋯** sheet (or a long press on its row) shows what its
Verify or its route waits on, in the server's words, with the person's steps
(what to do, what to look for, and why it is yours), and offers by state:
**Confirm verified** / **Not verified…** (the note is typed in the sheet),
**Stop verifying** while it runs, **Verify again** and **Let its agent fix
it** after a failure, **Verify again** when blocked, and **Verify** otherwise
(hidden while the session is offline or starting). **Verify** posts `POST
/api/instances/{title}/verify`; a refusal stays on the sheet in the server's
words. For a route the sheet offers **Retry** / **Skip** on a halted stop,
**Carry on** on a paused route and **Done** on a Wait for me stop.
`tests/unit/test_mobile_verify.py` runs these pieces of `mobile.js` under node.

**Without the session.** With the work session closed, the Behaviors card's
**Verify** falls back to `POST /api/test-plans/{plan}/run` (the older
checker described below). **Verify** on the menus is offered only while no
verify runs or waits on you, and not for a paused, remote, provisioning or
workspace-missing session (`canStartVerify`, sidebar/verifyMenu.ts). Until the
server emits `verify` and answers the two routes, those calls fail and every
pill reads as it did.

**The phone** (`/m`) answers it from the session sheet — see
[Mobile UI](#mobile-ui-m).

**Without the session.** With the work session closed, the card's **Verify**
falls back to `POST /api/test-plans/{plan}/run` (the older checker described
below). **Verify** on the menus is offered only while no verify runs or waits
on you, and not for a paused, remote, provisioning or workspace-missing
session (`canStartVerify`, sidebar/verifyMenu.ts).

The rest of this section describes the older behaviors store and dialog that
still back it.

**What shipped, and does it work?** Incoming work is the front of the pipeline; Verify
is the back of it. The pipeline's last honest checkpoint is "the PR merged", and
merged is not verified — nobody has opened the thing and looked at it. So work
that reaches the branch you actually ship from comes back here as a **checklist**,
an agent works the steps it can from a shell, and whatever needs a pair of eyes
is handed to you as a short list. *(As it was: the top-bar Verify button is
retired, see the top bar.)* Top-bar entry **Verify** (`Alt+V`, or the
palette's **Verify — check what was pushed**) — the button is always on the bar,
with its due badge. Dialog `#verify-dialog` / panel
`#verify-panel`, from
`frontend/src/components/dialogs/{VerifyDialog.tsx,verify.ts}`; the sidebar bar
is `frontend/src/components/sidebar/VerifyBar.tsx` and the store is
`backend/web/core/test_plans.py`.

**One noun, one verb.** The feature is **Verify**, the artifact is a
**checklist**, the act is to **check**. "Test plan" is the name in the API paths,
the store file and the settings keys — it never appears on screen, because to a
developer it reads as pytest.

**Two moments, one line each** — the dialog's intro says exactly this, and moves
it into the ⓘ beside the title (*How Verify works*, an InfoTip) once there are
checklists to work:

- **Before merge** — press **Check now** to check the branch. Every step passed
  reads **Verified on branch**.
- **After merge** — it comes back here to be checked again on the live branch.

Checking before merge never costs the check after it: a branch whose every step
passed sits under **Verified** as *Verified on branch*, and when the work ships
it comes back to **Needs you** like any other. The branch's answers are kept as history — the expanded checklist
says *"Checked before merge: every step passed, 2d ago. This is the check after
merge."* — but they are not the current answer, and answers a person gave on the
branch are not carried into the after-merge run. (Server side: a run made before
merge is stamped `prelive`; `test_plans._current_run` ignores such a run once the
plan has shipped.)

**The chain, in order.** Nothing appears here until three things have happened,
and every "why is nothing showing up?" is a question about which one hasn't:

1. **Track a repository** (Verify → **+ Add repository**, a repository's *Use it
   for → Verify* tick in Incoming work, or the repo's own committed `.mindflock.toml`). Membership *is* the opt-in; there is
   no second on/off per repo. Writing a checklist costs a real model call, so
   nothing happens in a repo nobody named.
2. **Push a session branch in it.** The **first** push of each branch writes a
   checklist — from that branch's diff, and from what the session itself was
   doing. One per branch, not per session: two sessions on the same branch of the
   same repo (a duplicated session, a repo adopted twice) share the checklist
   written under whichever pushed first, and a push from the other one refreshes
   *that* plan rather than writing a second. It sits in **In progress** while
   the branch is reviewed and merged — with **Check now** on it, for checking
   the branch before you merge it. A later push always records the newest
   commit, and — *only while
   nobody has answered anything yet* — rewrites the checklist from the branch's
   whole diff at that commit, at most **three** times and never within five
   minutes of the last one. The moment you answer one step the checklist is yours
   and nothing rewrites it under you; **Rewrite the checklist** is the button for
   that, and it always works from the newest pushed commit.

   It rewrites rather than appending, deliberately: a later commit that reverses
   or renames what an earlier one added would otherwise leave a step that *must*
   fail against correct shipped code, and nothing could retract it.
3. **That commit reaches the live branch, and the deploy lands.** A background
   pass asks `origin` whether each waiting checklist's sha is an ancestor of the
   live branch. **Merged is not deployed**, so that starts a clock rather than
   handing you the checklist: the row reads *"Merged 4m ago — waiting for it to
   deploy"* (verdict **Waiting to ship**) until the repo's deploy window has
   passed, and only then does it move into **Needs you**, raise the badge and (if ntfy is configured) push to
   your phone.

   The window is **Wait after merge (minutes)** in the repository's editor, inheriting
   the flock-wide `repository.deploy_delay_minutes`, which defaults to **5**. Set
   it to `0` where merging *is* shipping. It exists because checking too early is
   not merely early — you see the behaviour the change replaced and record a
   **failure against correct code**, which is the one outcome this surface cannot
   survive, so the wait deliberately errs long. When a deploy lands sooner than
   usual, **⋯ → It's deployed — check it now** skips the rest of it.

   **A squash merge is seen by its content.** A squash makes a new commit, so
   the checklist's sha never becomes an ancestor of anything, and when the work
   reached the live branch through a *different* pull request (a scratch branch,
   sometimes bundling two tickets) the branch's own PR never says "merged"
   either. So when both say no, the pass asks a third question about once every
   15 minutes per checklist: are this branch's changes already on the live
   branch? Its diff (from where it left the live branch to its newest pushed
   commit) must
   reverse-apply cleanly to `origin/<live branch>`, tested against a throwaway
   index so nothing in the repository is touched. Other work landing alongside
   or after it does not get in the way; a later commit that rewrote the same
   lines does, and then the checklist simply keeps waiting — the check is built
   to miss rather than ever call unmerged work shipped (an empty branch, a diff
   whose lines also still fit the old file, a sha the clone no longer has: all
   "not yet").

   **And you can say so.** While a checklist waits for its merge, **⋯ → It's
   merged into `<live branch>`** marks it merged (`POST
   /api/test-plans/{id}/shipped`), and a route's **Finish** stop does the same
   for its branch's checklist when the branch it confirmed is the one the
   checklist waits for. Both go the way a merge the pass saw goes: the deploy
   wait, then **Needs you**, the badge and the phone push.

**When the wait cannot end, the row says so.** Two things used to make a
checklist wait for ever in silence, and both looked identical to "not merged
yet":

- **origin has no such branch.** `git fetch origin <branch>` only writes
  `refs/remotes/origin/<branch>` when the remote's refspec covers it — and
  MindFlock's own provisioned base clones are cloned narrow, so `origin/main`
  never existed locally and the ancestry test failed against a ref that could not
  be resolved. The fetch now names its destination explicitly, and a branch
  origin genuinely does not have is reported on the row instead of waited on.
- **the PR merged somewhere else.** A repo that PRs into `staging` but ships from
  `main` has work that is genuinely merged and genuinely not live. The row now
  reads *"Its pull request merged into staging, not main"* and points at the
  repo's card.

Both clear themselves the moment the branch shows up. Neither is an error — the
row shows them where you are already looking, under the waiting sentence, because
they are yours to fix rather than something that went wrong.

**Every row says where the work actually is.** Beside the branch and the sha, a
card carries a chip reading **merged into `staging`** — the branch on `origin`
this work most recently reached, tinted when that branch is the one the repo
ships from. It is the fact neither of the other two names: `branch` is where the
work was *pushed* and the live branch is what the checklist is *waiting for*, so
in a repo that ships through a `staging` or `develop` step a change spends most
of its life merged somewhere the row could not say. Hovering gives when it landed
and the trail it took (`staging` on the day it merged, `main` on the day somebody
promoted it). No chip means it has reached nothing but the branch it was pushed
to, which is the ordinary state of a checklist whose PR is still open.

The answer comes from ancestry — every `origin` branch that contains the commit,
ranked by which one it reached most recently, with branches that arrived in the
*same merge* folded together (every branch cut from `main` afterwards contains
that merge, and listing them all would answer with four names when one thing
happened). Where a **squash merge** left no ancestry to find, the branch its pull
request merged into is used instead. It refreshes every few minutes per plan on
one shared fetch per repository, and stops being asked a week after the work last
landed anywhere — the branch a change sits on keeps climbing (merged into
`staging`, promoted into `main` days later) and no branch name marks the top of
that climb, so the stop is a clock rather than the live branch. In a repo that
promotes `staging` into `main` the chip therefore moves on from the tinted
`staging` to a plain `main` once the promotion happens; the tint marks the live
branch, not the end of the trail.

**A checklist nobody has answered follows its repo's live branch**, so
re-pointing a repo from `staging` to `main` re-aims every unanswered checklist
within a minute — including forgetting a merge it had already seen into the old
branch, and pulling one that had gone **due** against the old branch back to
waiting (its due-ness was a fact about a branch you just stopped shipping
from). Once you have answered a step, or a run is in flight or finished, it
keeps the branch its answers were measured against, and the row says so.
Answers you clicked and clicked straight back off don't count as answers.

**What "live" means is per repo**, resolved first-non-empty:
`repository.verify_repo_settings[owner/name].live_branch` → `repository.live_branch`
→ `pr_base_branch` → `base_branch` → `main`. The dialog header names the flock-wide
answer and adds *· some repos differ* when any tracked repo overrides it; each row
carries the branch it was actually measured against. A checkout with **no GitHub
origin** cannot be named on the list (there is no slug to type) — its only opt-in
is its own committed `.mindflock.toml`, which the **Repository without a GitHub
remote?** fold in the add flow hands over as a copyable snippet:

```toml
[workspace]
verify_on_push = true
```

That is a team-wide, committed decision, it is OR'd with the tracked-repo list,
and neither half can switch the other off.

**The panel is Incoming work's anatomy, in Incoming work's order**: the intro (the two
moments), the master switch, the watched repositories on **one line**, the
**Checklists** work list, then the **New checklist** fold — using Incoming work's
classes, because it is the fourth surface of that kind.

**Repositories: one line, edited from their own headings.** Checklists group by
verdict, not by repository, so there is no repository heading in the work to
hang an Edit on (as Incoming work's tabs do). The repositories get one quiet line
instead — *Watching acme/api Live branch: main · acme/web Live branch: staging* (one line,
truncated with an ellipsis, the full list on hover) — and **Edit repositories**
opens one heading per repository (*Live branch: staging · https://staging…*), each with
the same editor Incoming work uses on the Verify use: **Use it for** ticks (putting the
same repository on Incoming work's PR / issue lists in one save), **Branch that ships**,
**Wait after merge (minutes)**, **Where it runs**, **Notes for the checklist
writer**, **Test access** and an arm-then-confirm **Remove** (which keeps the
repository's verify block — your own words — for a re-add). A line under it says
when the repositories need GitHub connected; the editor's toggle reads **Close
editor**. **+ Add repository** (`#vf-repo-add-btn`) sits in a fold at the bottom,
**Watch a GitHub repository for every push**, and opens the add flow with only the
Verify use: the slug, Test access, the GitHub line and the no-remote snippet, then
the Verify fields. It **never opens on its own** (round 5): a fresh Verify shows
the empty state — *Verify writes a checklist for each branch your sessions
change, then checks it. Nothing to check yet — it fills in once a session
commits.* with a **New session** button — and once a repository is watched the
second line reads *Watching 1 repository — its next pushed branch appears here.*
The master switch, **Write a checklist on every push**
(`repository.verify_enabled`), shows only once a repository is watched, and
pauses the **automatic** half only: no checklist
written on a push, and a checklist a push wrote is not watched or brought due.
A checklist somebody **asked for** — a route's Verify stop, the Verify button,
one you started or ran — is still watched until its work ships, whatever the
switch says. Repositories, checklists
and every recorded answer are kept, and asking for one, running one and
answering a step all keep working — exactly as a forced PR review still runs with
automated review switched off.

**New checklist** has two rows, each doing what it says (the first also takes
a branch no session has been on):

- **Ask the agent for a checklist** — pick a branch (listed as `branch — session`)
  and the agent reads the branch's changes and writes the steps, about three
  minutes, with nothing configured. **Every** session with a branch is listed,
  open or closed: one that can't be picked stays in the list, greyed, saying why
  — *has a checklist*, *on main — nothing to compare* for a session sitting on
  the branch its repo ships from, or *no commits yet* for a branch with nothing on
  it (its `diff_stat` counts no files; the server refuses it too, 409
  `reason: "no_commits"`) — and the default is always one that can be.
  Pressing it for a session that turns out to be covered does not error — the
  toast names the checklist that covers it. The picker's last entry,
  **Another branch…** (the default when there is no session to pick), swaps in
  a repo picker (every repo a checklist, an open session or a closed one has been
  in) and a branch box: for a teammate's branch, say. That checklist is keyed
  `<repo>@<branch>`, read from the repo's own checkout (fetching the branch from
  origin when it isn't local), and written from the diff alone. Sent with
  `empty: true` (`POST /api/test-plans/branch`) the checklist is created
  **empty** instead — no model call, `origin: "manual"`, 201 — and its row
  reads **Empty — add a step** under **Needs you** with **Add a step** as its
  button, never *Couldn't be written* (a rewrite asked of it that fails reads as
  the failure again).
- **Write steps yourself** — pick a branch with no checklist yet and **Start an
  empty checklist** makes one (`{"empty": true}` on the session's write route —
  no agent, and it works on a branch with no commits), or pick an existing
  checklist and **Add a step**; either opens it with its **Add a step** form open
  and the caret in it.

**Closed sessions are listed too**, labelled `(closed)`, alongside
the open ones. A checklist outlives its session everywhere else in this feature —
the plan stores the main repo rather than the worktree, precisely so it can be
run and rewritten months later — and creation was the one half that still
demanded a live session, which made the button useless at the moment people
actually reach for it: after the work is finished and the session has been put
away. The branch has to still exist somewhere in the repo (locally or on
`origin`); merged-and-deleted says so rather than writing a checklist about
nothing. The one thing a closed session cannot supply is the **intent** — the
ticket text lives in the session's seed prompt and the transcript went with the
reclaimed worktree — so a checklist written this way is diff-only, and the
rewrite box is how you aim it.

**Each row is headed by what shipped, not by a branch name.** The model writes a
one-sentence summary alongside the steps — *"Search results can be filtered by
owner"* — and it sits under the session's title. A checklist coming due three
weeks later used to be `sc-1234-fix-filters` over a list of imperatives, leaving
the reader to reconstruct the change from the steps.

**Six groups, one axis, loudest first** (round 4; round 5 split the writer's
failures out). **Failed** (a step failed — the change doesn't work), **Needs
you** (shipped and unchecked, steps of yours still open, or a wait only a
setting can end — *Origin has no branch called production…* with **Edit
repositories** as a link), **In progress** (an agent is writing or checking it,
or the branch hasn't merged and nobody has checked it), **Not written yet**
(grey: the writer failed, timed out, came back empty or stalled — the reason is
the row's sentence, *Not written yet — the agent didn't answer in 3 minutes.*
with **Rewrite the checklist**; a branch with no commits reads *Comes back
automatically when the session commits* with no button, and the due loop
re-writes it once the session has a new commit), **Not verified** (a run
finished with gaps nobody owes — steps never reached, or answered *Can't
check*) and **Verified**. The badge counts the first two, by construction —
never *Not written yet*. Merged-or-not
is never a heading; it is on the row.

**Every row says its verdict first** — a pill before the sentence: **Verified on
branch · by you** / **by the agent** (who recorded the passes), **Verified
live · by …**, **Failed**, **Not written yet** (grey; *Not written* on a pane
chip), **Empty — add a step** (made empty on purpose), **Agent
checking**, **Being written**, **Waiting to ship** (merged, waiting out the
deploy) or **n of m checked** (`planVerdict` in `verify.ts`). Then one
plain-English sentence saying whose turn it is — a failure names its step:
*"Failed: step 2 — POST /webhooks returns 200 (+1 more)."* — and at most one
filled button: only a row asking something of **you** gets the accent button;
every other row's button is a plain one. A failed row also has **Fix in a new
session** beside it (normal weight; a failed step has its own), and while that
session (`fix-<checklist>`) is open the sentence ends *Being fixed in
fix-<checklist>.* with its name as a link. Any row with an agent step nobody
has answered shows **Check now** as a visible secondary button. A partly
checked row carries one counter (the tally), not a pill as well. The landing
chip reads **not merged** or **merged → main · 4m ago** (never "local" — the
branch was pushed). Everything rare is in the row's ⋯ menu, which starts with
**Open the work session**, **View diff**, **What could break** (the session's
Map on its ⚠ Could break layer) and **Open PR ↗** while the session is open; the verify run is **Open the checking run** / **Show the checking run
here**. A finished row says *Every step passed.* (never "it works").

**"Check now" means one thing** — start the agent's steps — on the row, in the ⋯
and in the intro. A checklist with no agent step says **Show steps** instead
(the button only opens the steps), and one whose every step has an answer but
some were *Can't check* reads *"Couldn't check 2 steps — not verified."* with
**Show steps**, never "Answer 2 steps".

**The legend lives in the ⓘ** next to *Does the change work?*, with the two
moments (before / after merge): `you` = a person checks it · `agent` = the agent
does · Pass, Fail and Can't check are all answers, only Pass says it works ·
keys 1 2 3, u undo, n note. There is no Verify tour any more (SPEC §10.3);
the hooks it rang stay — the row chip (`data-tour="verify-chip"`), a step's
YOU/AGENT badge (`verify-badges`), its Pass · Fail · Can't check
(`verify-answer`), Check now or Fix (`verify-check`) and the merge pill
(`verify-merge`).
At 420 px a step's receipt, Undo and Fix stack under its answers.

**The verdict outside Verify.** A session's sidebar row and pane head carry the
same verdict as a small chip (`VerdictChip`, class `.vchip` — not `.stagechip`,
which a pane head hides): *✓ Verified*, *✗ Failed*, *3/5 checked*, … Clicking it
opens Verify on that branch. The chip matches a checklist by session title, then
by repo + branch, so a duplicated window shows its sibling's checklist.

**Finding one, and acting on several.** The list grows by one checklist per
session branch per repo, so it has Recently-closed's two controls, reused rather
than re-cut: a **Ctrl+F filter** (every whitespace-separated token has to appear
somewhere in the row — `sitecheck grafana` narrows without anyone remembering
the separator) and a **checkbox per row** with a tri-state select-all that
applies to what the filter is *showing*. The filter searches what the row shows
— ticket, summary, branch, sha — plus the repo path and **what the steps say**,
because a checklist is remembered as "the one about the Grafana collage board"
long after its number has stopped meaning anything.

Selecting rows raises the bulk bar: **Check N now · M can't** (only the ones a run would
actually take — a checklist that is still generating, one an agent is already
working, or one with no agent step in it is counted out in the label rather than
discovered as a wall of 409s) and **Delete selected**, which asks first and lists
what it is about to destroy. Each acts through the same per-plan route the row
does, so every refusal a single press would have earned still applies, and the
bar reports the tally: *"Started 3 of 5"*, with the other two's reasons in an
error card. Shift-click extends a range; a selection the filter is hiding is
counted in the bar so a bulk delete can never quietly reach past the screen.

**Where each checklist has got to, before you open it.** A row's sentence says
whose turn it is; the **tally** beside it says how far along it is, glyph and
words — `✓ 5 passed ✗ 1 failed ● 2 for you ○ 1 not checked` — the same glyphs
and colours the step rows and the roll-up inside the plan use, so the three
renderings cannot drift (and the whole thing is announced as a sentence: *"9
steps: 5 passed, 1 failed, 2 need you"*). The
two groups that are an ask carry the same arithmetic on their **heading** —
*"Needs you · 7 · 3 steps need you"* — because a collapsed group was a
number of checklists and said nothing about how much work was in them, or
whether any of it was red. Triage used to mean expanding all seven.

**A run that died says so on the row.** Starting a run answers before anything
has been provisioned — the worktree, the branch and tmux all happen afterwards —
so a failure arrives minutes later, on a background task. It lands on the plan,
and the row now carries the first sentence of it (*"The verify session couldn't
start."*) after whatever it says next, with the raw git or tmux line kept for
the expanded body where there is room for it. Before that, `fail_run` put the
plan back to unchecked and the row read exactly like one nobody had
pressed Run on. The failure is retracted when a later run reports, when the run
is cancelled, and when the next one starts.

**The sidebar bar says when something shipped broken.** The **Verify** dot goes
red with a `✗N` count when checklists are under **Failed** (a failed step, or one
that couldn't be written). The top bar's badge counts them too, alongside Needs
you; the red pill says how many of those are failures. A failure is an answer,
so it stays until the thing is fixed and re-checked (or the checklist deleted).

**Answering steps.** Expand a row and each step is labelled **you** or **agent**:
`agent` is anything settleable from a shell or the agent's own tools — log
searches, dashboard panels and metric queries included, via its Grafana MCP
tooling — `you` is visual judgement, a real browser, or a service the agent has
no tool for. Three answers, and all three count as *your* answer:

- **Pass** — it did what's expected.
- **Fail** — it didn't.
- **Can't check** — you went and looked and could not get to it (staging is down,
  you have no account on it). Recorded with a reason, and **never** counted as a
  pass: the checklist stops asking you, and it files under **Not verified** with
  the verdict *n of m checked*.

Pressing an answer is idempotent; **Undo** beside it is the way back. An answer
the *agent* recorded shows as `blocked · agent`, which is it saying "a person has
to do this" — that one keeps the row open. You can answer your own steps while an
agent is still running the rest: your answers win, and the plan closes when the
agent's run lands rather than stranding it.

**A checklist reads like a checks panel.** Above the steps is one roll-up line —
`8 steps · 5 passed · 1 failed · 2 need you` — and every step carries its state
as a mark in a fixed column on the left (`✓` passed, `✗` failed, `●` waiting on
you, `–` you couldn't check, `○` not checked yet). The roll-up is *counted from*
the marks rather than computed beside them, so the summary and the column cannot
disagree.

**Answering is a keyboard job.** **Answer N steps** scrolls to the first step
that is yours *and focuses it*; on a focused step, `1`/`p` pass, `2`/`f` fail,
`3`/`b` can't check, `u` undo, `n` note. The legend under each checklist says so,
because none of it is discoverable. Keys typed inside the note box are left
alone.

**Running a checklist costs a real session.** **Check now** (and **Check again**
once one has run) provisions a worktree, checks out the live branch — or, before
merge, the branch's own newest commit — and works every step it can, minutes,
not seconds. The row says the split before you press (`An agent can check 8 of 11;
the rest are yours`), and a checklist whose every step is yours offers **Answer**
instead, because an agent is forbidden from settling one. **The run is watched
inside the checklist**: its terminal streams into the expanded row, read-only, so
the steps it hands back are answerable on the same screen you are watching. ⋯ →
**Open the session in its own window** puts it on the Terminals view instead, for keeping
it while you work elsewhere; closing either does not stop the run.

**A run that cannot start, or cannot finish, ends in words.** Everything about
this step happens after the request has been answered, which is why each of
these used to be silent:

- **A leftover from the last run of the same checklist.** The session's name is
  derived from the plan and the commit, so its tmux session and its branch have
  the *same* name every time — and one orphan (the app killed mid-run, a session
  deleted while detached, a lost record) made every later run die with `tmux
  session already exists` or `already used by worktree`, permanently, for that
  checklist. Both are now cleared before the session is created. **Fix what
  failed** got the same treatment with one deliberate difference: a fix
  session's whole job is to change its tree, so its leftover is reclaimed only
  when it is provably pristine — and when it is not, the press is **refused in
  words naming the directory** ("reopen it from Recently closed to finish or discard
  that work") rather than dying minutes later with a raw git line in the
  notifications bell.
- **Two presses at once.** Run and a per-step Re-check start the same request, so
  two of them for one plan raced through a single session title: one create won,
  the loser's failure was recorded against the winner's plan, and the winner's
  agent was left running with nothing owning it — which is where the orphan
  above comes from. The title is now claimed under the engine's lock, a
  background start only ever clears *its own* record, and the buttons withhold
  themselves while a start is in flight.
- **A repo that has moved.** A checklist stores the main repo so it outlives its
  session; when that path is gone the run — and **Fix what failed**, which had
  it worse, since it would have started an agent to repair code that was not
  there — is refused in words, rather than creating an empty folder and starting
  a real agent in it.
- **An open verify session whose workspace was cleared.** The record outlives the
  worktree, so "re-check one step" answered *workspace no longer exists* for ever;
  the husk is closed and a fresh session takes its place. (Clearing worktrees is
  [Recently closed](#recently-closed)'s **Delete unused worktrees**, which is why
  a checklist has to survive one.)
- **A run that never comes back.** The agent's window dying (a usage limit, a
  killed pane) is noticed within a couple of minutes instead of waiting out the
  two-hour deadline, and either way the plan is released **with the reason on
  it** and a `session.test_plan_gave_up` event — a billed session that ran for
  two hours and reported nothing used to be indistinguishable from a button
  nobody pressed. That event carries the opt-in `verify_run_gave_up`
  notification rule (see [Notifications](#notifications-)), so a run that gives
  up can reach you rather than only the dialog. The abandoned session is then
  closed by the sweep like any other stray.

**What the agent is told about the environment** is now true, which it was not
before. A fresh worktree has nothing running in it, so the run prompt says so and
tells the agent to start the product (this session's own port block, or whatever
the repo's standing instructions name). And *"I could not reach the product"* is
**blocked**, never **fail** — a fail recorded against working code is the one
thing that makes a checklist stop being believed.

**Where "it works" is checked** is the repo's **Where it runs** field in its
editor (Verify → **Edit repositories**). Set it to the deployment your users reach and both the checklist
and the agent working it are aimed at that running system. Leave it blank — the
right answer for a library, a CLI, or anything with no environment to point at —
and the run exercises a fresh checkout of the live branch on this machine, which
is what a green checklist then means.

**Checking before merge is the row's button**, not a menu item. A checklist in
**In progress** that hasn't merged reads *"Not merged yet — check the branch now, or it comes
back here after it reaches main"* with **Check now** beside it (it used to be
⋯ → **Check it early…**, behind a confirm warning that it closed the checklist
for good — and, on a collapsed card, a press that did nothing at all). Running
it, or answering every step by hand, keeps the checklist waiting; it comes back
after merge (see *Two moments* above). A branch that passed is **Verified on
branch** and reads *"Works on the branch — it comes back to be checked again
after merge."*

**A failed step has its next move beside it.** **Fix this…** on the step starts a
session to fix it (the same route as ⋯ → **Fix what failed…**, scoped to that
step); the session is told to reproduce the failure first.

**Finishing a checklist doesn't make it vanish.** Answering the last step re-files
it — usually under **Verified**, far down the list — so a notice stays where it
was for a few seconds: *"✓ add-csv-export moved to Verified."* with **Show**,
which scrolls to it.

**A checklist that couldn't be written can still be used**: add a step to it and
it becomes an ordinary checklist (it leaves **Failed**, and the
generation error goes with it — it no longer describes the checklist).

**Deep link for other surfaces.** `useUi.getState().openDialogFor("verify",
<branch>)` opens Verify filtered to that branch with its checklist expanded and
scrolled into view (a session title works too). When no checklist covers the
branch, a line at the top says so with **Ask the agent for one** (for the session
on that branch), and **New checklist** opens with that session picked.
`verifyDeepLinkPlan` in `verify.ts` is the lookup.

**The checklist is written for what the work was ASKED to do.** The ticket — its
title, description and acceptance criteria — is snapshotted onto the checklist at
push time and is the thing the steps are judged against; the diff supplies the
mechanism (the exact route, flag, button label, field). That ordering is the
whole point: the earlier version treated the diff as the only authority, which
made checklists that described a patch rather than testing a feature. The
snapshot matters as much as the ordering — read live off the session, the ticket
was gone by the time anyone pressed **Rewrite**, so the second draft ran on less
evidence than the first.

**Only the part of the change worth reading reaches the model.** The diff is
selected rather than truncated: files are ranked by how much they actually
changed, generated bundles and lockfiles are dropped by name, and about ten files
are shown properly with the rest listed as omitted. Before this it was the first
24,000 characters of `git diff` — which git emits in *path order*, so on a wide
branch the model read the alphabetically-first handful of files and never saw the
feature at all.

**The session's own conversation is used too** — filtered hard: the most recent
turns only, whole turns dropped if they are too big to be speech, if they carry an
output contract (a previous MindFlock one-shot looks exactly like one), or if they
match a credential shape. Your own turns are read as the sharpest statement of
what mattered; none of it is treated as evidence that anything exists, so a
feature discussed and abandoned cannot become a step. It is snapshotted with the
checklist, so a rewrite sees what the first draft saw. Turn it off flock-wide with
`repository.verify_use_conversation`.

**Every step is an input and an output.** A step names the exact input — the
request and its body, the values typed in, the message sent — and the exact
observable result: a status code and body, a number on screen, a row, a log line.
It never spends itself getting the product running: whoever works the checklist
starts it first, and that is not a check. Where a step needs the system in a
particular state it says so as a *condition* (“on an order that already has
SAVE10 applied”), never as a command to run first. Before this rule, real
checklists opened with `docker build …`, `uv run pytest …` and
“start the service on port 8080” — environment plumbing dressed up as
verification, and a list that asked a person to launch processes rather than to
compare a result.

**Every step is written to stand alone** — it names the endpoint, the payload,
the URL or the account it needs, rather than saying "repeat the above". That is a
rule in the generator's prompt, and it exists because nothing reads a checklist
top to bottom: **Answer N steps** scrolls straight to the first step that is
yours, **Re-check this step** runs one of them on its own months later, and a
step that leaned on a value the agent held while it ran is not recoverable from
the checklist at all. Checklists written before this rule keep their old steps —
**Rewrite the checklist…** re-asks the model about the same diff.

**You can add steps of your own, and fix the ones the model wrote.** ⋯ → **Edit
this step** changes the wording in place; ⋯ → **Let the agent check this** / **I'll
check this one** moves it between lanes. Editing a step makes it yours, so the
next rewrite keeps your wording — and changing what a step *asks* drops any answer
already recorded against it, while changing only who answers keeps every one.
Before this, correcting a single wrong sentence meant rewriting the whole
checklist: a model call, three minutes, and every answer against every step that
changed. The actor toggle is also the only way out of a checklist an agent cannot
run at all — an unrecognised actor is read as `human`, and a run is refused when
every step is a person's.

**Rewriting asks for a second draft, and lets you say what the first got wrong.**
⋯ → **Rewrite the checklist** opens a box in the row — *"What should it check
instead? — e.g. focus on the coupon flow at checkout, ignore the settings
refactor"*. That note is stored on the checklist, so a later push keeps honouring
it, and it outranks the model's own judgement about which part of the change
matters; it can never change the format the model has to answer in. Steps you
wrote or edited are kept. A rewrite **cannot un-ship a checklist** (one that has
already gone live comes back where it was, and its "it shipped" push is never
re-sent), **cannot destroy one** (a rewrite that fails leaves the steps you had,
in the queue, with the reason shown above them), and is **refused while an agent
is running it**.

## Settings (⚙)

**It reopens where you were.** Settings comes back on the screen you last had open — people usually return to the setting they were on — for as long as the page lives (`lib/settingsLastScreen.ts`); a deep link to a screen still wins, a screen that no longer exists (the other mode, a retired key) falls back to General, and a reload or restart forgets it on purpose.

**The frame.** The shared dialog title row (*Settings*, the tour **?**,
**Close**) at the same top edge as To-do and Incoming work, a fixed 760 px tall
(capped by the window); the left nav stays. A screen does not open with a
paragraph that repeats its subtitle (what such a paragraph said that was new
moved beside its control: Disk cleanup's "what counts as safe" is the ⓘ by
**Clean up**). Voice names no engine or model above its **Advanced** fold
(under the engines: the live-words row with its Moonshine install, and the
own-model-server note): the pickers read *This computer (built in)*, *Your
own model server*, *Local models*, and each readiness line is a verdict —
*Recognition is ready.* / *The voice isn't ready yet.* — with the server's
own sentence behind its ⓘ. Notifications has one control per row: the
always-on bell is a locked, checked switch, not a static *On*. Connections'
pills are one style — text and outline in the state's colour, no fill — the
counts are a plain line (*1 connected · 0 need attention · 2 off*), its
actions are buttons and **Docs**, which goes somewhere, is a link.

**Set-and-forget configuration and diagnostics**, from the top bar's
**Settings**. With no screen named (the top bar, the palette's **Open
Settings**) it opens on **Connections** — the status of everything MindFlock
talks to, and the first-hour screen (`DEFAULT_SETTINGS_SCREEN` in
`lib/openSettings.ts`).

**Every screen opens the same way.** Above each screen the dialog draws its
head (`ScreenHead` in SettingsDialog.tsx, `.set-screen-head`): the screen's
name as its title, one plain sentence on what it is for (the `lede` in the
screen list), and the screen's own tour **?** beside the name where it has one
(People). Screens no longer repeat their name as a small capitals label; a
screen drawn outside Settings keeps its own name, hidden under the head
(`.set-screen-own-title`). Long help is one line with the rest behind an
info tip (Notifications' two question switches, Accounts, Disk cleanup,
Security's access token, System logs, Local model). A switch row is always
name and help on the left, stacked, switch on the right; rows written as
name, switch, help in a line (Your computers' **Make reachable** and **Reach my
computers from anywhere**) are laid out that way too instead of three cramped
columns.

**Dialog heads.** Every dialog's title is one size (16px, `--dlg-title-size`
in Modal.css, which lists the whole heading scale); the tour's **?** sits
beside the title and **Close** at the far right (`.dlg-close`) in New,
Incoming work and Settings.

**Every section, one row grammar** (SPEC §9.1–9.3, T-061). The nav lists
all 20 sections under **You**, **Agents**, **Work**, **Computers & people**
and **MindFlock**, always: there is no basic mode and no "Show all
settings" switch (the old synced pref `prefs.settings_advanced` is no
longer read). Every screen is built from `ui/Card` and `ui/Row`: a label
and one line of help on the left, the control on the right, and at most
**6 rows** open per card. The rest of a card sits in its **More options**
fold, closed until opened; Settings search, *Changed from default* and a
deep link open the fold their row is in (`revealRow`, the `mf-reveal-row`
event). The few rows other screens still fold outside a card use
`AdvancedFold` (`components/settings/settingsMode.tsx`), the same closed
**More options** fold. A section whose controls also live on another
surface (Keyboard, New, Routes & checks) shows its registry rows
(`SectionRows.tsx`): a live control where Settings owns the value, else the
value in words and a button to where it is changed; the way to the other
surface is a card's button (Routes & checks' Defaults has **Open Routes**),
never a row that only points there. Every row's label is at most 6 words
and its help one line of at most 80 characters, in the registry
(`settings_schema.py`, notification rules included) and on every screen, and
a screen row says its registry entry's own words; a renamed label keeps its
old words as a search alias (`tests/unit/test_settings_words.py`). The
row kit (`components/settings/rows.tsx`) saves on change and marks the row
**✓ Saved**.

**Chips, ⋯ and Changed from default** (T-063). A row's chips say where its
value lives (**This computer**, **This browser**, **All devices** — on a
section's page only when it differs from the section's own norm, on every
row of search results and Changed from default), **Project: X** on a
project's page, **changed** when it is not at its default, and **Set by
environment** (then the row shows that value, locked). Every row whose id
is a registry key gets them, and a **⋯** with **Copy key** (the key only,
never a value), from `components/settings/kit/ScopeChip.tsx` through
`RowExtrasContext` (`ui/Row`), with nothing on the screen's part. **Changed
from default · N** (`screens/Changed.tsx`) lists exactly the settings the
nav counts, by section, each with *Now* and *Default*: **Open** lands on the
row, **Reset** writes exactly the default through the entry's own store
(`lib/settingsWrite.ts`: settings.json, a notification rule, ideas.json,
router.json, this browser) and offers **Undo**; a section with two or more
has **Reset all**, one Undo for all of it. A secret is listed as set and
never reset from there; a value an environment variable sets is listed,
locked.

**One page per project** (T-068). Settings › Projects › a repo shows what
that repo sets apart from your defaults: Branches, Default route (New
preselects it for a session in that repo), Agent, Incoming, Verify and
Worktree setup (`screens/Project.tsx`); the nav says **N overrides** beside
it.

Labels follow the shared glossary; keys never change: **Agents** is key
`coding` (was "Agent CLI"), **Installed agents** is `providers` (was "Custom
agents", before that "Agent providers"), **Editor** is `ide` (was "IDE"),
**Updates** is `advanced` (was "Updates & restart", "Engine & updates",
before that "Advanced"), **Agent teams** is `orchestration` (was "Agent
orchestration"), **Access & security** is `security` (`#settings/access`
lands there too). A renamed
screen's old name stays in its nav tooltip and in Settings search's terms.

The full nav (2026-12 settings sweep; the usability lab's simulated
personas preferred it to the old one 17-0, a hypothesis rather than a
measurement): **General**, **Appearance**, **Notifications**; **Agents**
(Agents, Accounts, Custom agents, Local model, Agent orchestration);
**Projects** (Connections, Workspace, Editor, Disk cleanup); **Computers &
people** (Voice, **Your computers**, **Your phone**, **People**, Security — the
two ways to trust another machine, yours and someone else's, beside who may
open this one); **Help and upkeep** (Extensions, Doctor, System logs,
Updates & restart, and Site traffic in a `--mindflock-dev` shell only). The
list is `SCREENS` in `components/settings/SettingsDialog.tsx`. Every screen
key is stable — Your computers is still `devices`, Your phone `mobile`, People
`peer` — and the new names and the moved controls' names (`your-devices`,
`your-phone`, `people`, `remote-control`, `tailnet-trust`, `settings-sync`,
`mobile-voice`, `speech`, `microphone`, …) route to the right screen too, so deep links, the palette (**Your computers**,
**Your phone**, **People…**), the legacy Incoming work hand-off and the Connections
cards' **Configure** buttons land where they always did.

A few screens got quieter:

- **General** opens with **Tours** (a **Replay** per tour and the **Show
  hints** switch; the **?** Help menu's *Tours and how it works* opens the
  same block); the rarer rows wait in its closed fold *Cost, restarts, memory
  and sleep*, under three subheadings: **Cost** (session and plan-window
  budgets), **When usage runs out or MindFlock restarts** (resume, revive,
  keep earlier output) and **This computer** (keep awake, make room when the
  CPU is busy, the long-command warning, idle sleep). Each of those rows is
  in Settings search by its job ("awake", "slow", "long command", "crash"). The
  MindFlock MCP rows (the on/off switch, the scope and the spawn limits) are
  their own screen, **Agents → Agent orchestration** (see
  [Agent teams](#agent-teams-mindflock-mcp)).
- **Advanced → Platform (Windows / WSL only)** shows only on Windows/WSL, or
  where a WSL distro or Windows Terminal command is already set.
- **Extensions** folds *Create an extension* closed.
- **Security**'s turn-off and **Make a new token…** confirm in an inline row with
  **Cancel**, and **Accounts & limits**' **Remove** / **Remove anyway** in a
  ui/Confirm. They used to be browser `confirm()`s, which do nothing in the
  desktop app.
- **Every save says "✓ Saved" right by the control** — text fields, numbers,
  selects and toggles alike (`savedCue.ts`: the screens pane notes the control
  last changed or left, and the save marks its label for a moment; a toast
  only when no such control is on screen). The same cue marks Incoming work's fields
  and its *Ignore comments from* lists, the launch flags, scroll speed,
  accounts, per-repo branches and an extension's switch (on its name); a
  failed save's message carries the server's reason. Appearance's switches and
  minute fields, IDE auto-adopt, the Agent MCP switch, *Tell the agent when
  shipping fails* and a custom agent's binary path use it too, and a switch no
  longer says "on" before its save has answered.
- **A screen that can't load says so** — *Couldn't load <what>.* with a
  **Retry** (System logs, Your phone, Shared link, Traffic, Custom agents,
  IDE), never an empty list or a switch that reads off. System logs keeps the
  last good log on screen when a refresh fails, and **Copy log** copies only a
  real log.
- **Removals ask first** — deleting a custom agent (*Delete custom agent X?
  Its file is removed.*) and revoking a guest link (*Revoke this guest link?
  Whoever has it loses access.*) ask inline with Cancel focused, like Stop
  sharing and Remove connection.
- **Your phone follows the Tailscale card**: signing in there turns step 1 ✓
  and shows the QR without leaving the screen. A number field refuses a value it
  can't take (below 0) with the reason under it — *Enter a number, 0 or more,
  or leave it blank for no limit.* — instead of saving `-2` as "no limit".
- **Search settings…** heads the nav (`#settings-search`, placeholder *Search
  settings… ( Ctrl+F )*: `Ctrl+F` / `⌘+F` anywhere in Settings jumps to it instead of
  opening the browser's find bar, as the list dialogs' filters do). It
  searches the settings index (`lib/settingsSearch.ts`, T-062): the sections,
  every registry row — its label, help and aliases (which hold its old 0.24
  names) and its settings.json key ("ntfy_topic"), Incoming's sources, New's
  defaults, Layout and Keyboard included — and the palette's curated entries
  (`palette/settingsSearch.ts`, synonyms included), ranked section > label >
  help > aliases, one hit per place. It never holds a value: a secret is
  found by its name, never by what it is set to. The matches list under the
  box as you type, the match marked, each with its line ("Section · Card"
  for a registry row, the curated entry's own line otherwise) and where the
  value lives (**All devices**); the first is preselected. ↑/↓ and Enter (or
  a click) land on the row itself: its section, and the drill-in its card
  sits in (Notifications › Your phone, on `mf-settings-drill`), its fold
  opened, the row tinted for 3 s and its control focused ("yolo" → **Ask
  before it acts**, "ntfy topic" → the topic field). The top box's settings
  rows read the same index. Escape clears the box before it closes Settings. Everyday words
  find the technical rows: "log in" / "second login" → Accounts, "quiet" /
  "do not disturb" → Notifications, "darker" → Appearance, "pre-commit" →
  Workspace's retryable hooks, "ticket source" → Connections.
- **Notifications** opens on **Where alerts go**: In MindFlock (the bell,
  always on), **Desktop notifications** (the only desktop on/off toggle; the
  bell carries no copy) and **Phone alerts** (**Set up** opens the ntfy fold),
  with one plain line when only the bell is on — the reason the switches
  below seem to do nothing. Then **What you're alerted about** in three
  groups — **Needs you** (a question, a session finishing, a session
  stopping, a computer asking to join), **Pull requests**, **Usage & cost** —
  and **More alerts** folded — its summary names what is inside (*More alerts:
  routes, to-dos, Verify, team runs and this computer (N of M on)*) and the
  list sits under subheadings: **Routes and to-dos**, **Verify and commits**,
  **Team runs**, **Protected files**, **This computer** and **Schedule**
  (`MORE_SUBGROUPS` in `notifyCopy.ts`; an id it doesn't name lands under
  **Other**). **This computer** opens with a pointer to the warning itself
  (*General › Long-running commands*, `#notif-long-command-pointer`): its
  switch below only silences the alert. Each row's words come from `screens/notifyCopy.ts`, keyed by
  rule id; the server's `title`/`body` are the alert's own templates
  (`{session}`, `{detail}`) and are never shown as a description.
- **General** keeps one plain line per control (no event ids); **Reduce
  motion**, **Take a break** and **Idle flock** moved to **Appearance →
  Comfort**.
- **Agents** ends *Sessions running at once* with *Agents slowed down while
  the computer is busy? General › Make room for new work when the CPU is
  busy* (`#coding-fair-share-pointer`), since that is where people look for it.
- **Agents** shows the default agent's own Connections row (status, Test,
  Sign in) so the two screens give one answer. The picker greys out every
  agent that isn't installed, and right under it **Not installed — how to
  install ▸** (*Set up another agent* once everything is installed) unfolds
  the chosen agent's card with its install command — no longer inside the
  Advanced fold. The **Default agent** tiles mark the default from the
  start: with nothing saved (a new install), the agent the server starts
  sessions with (`is_default` on `/api/providers/status`) is marked, shown
  and not saved (`defaultAgent.initialDefault`). A default that is installed
  but not signed in says so at once, under the tiles: *Codex is the default
  now, but it isn't signed in: new sessions with it stop at its sign-in. Sign
  in below.* (`defaultAgent.defaultSignInLine`). Turning on a skip-permissions flag shows *⚠ Skip permission
  prompts: the agent runs commands and edits files without asking you*
  (`SKIP_PERMISSIONS_LABEL` / `SKIP_PERMISSIONS_TIP`, exported for the flag
  chips). Its flags field suggests a
  harmless per-agent example (never a permission-skipping flag), and
  **Sessions running at once** says it plainly (its tip ends *unless you set
  a number here*, with the config key only in a *For scripts:* line): no limit on sessions you
  start, a **Set in Incoming work ›** row for auto-started ticket sessions
  (`engine.max_sessions` is set only in Incoming work › Auto-start), and a link to Agent
  orchestration's spawn limits for sessions an agent starts.
- **Connections** (its own page in the Work group, after Projects & git:
  a newcomer looks for **Connect GitHub** there, not under Health;
  `#settings/connections` and the old `#settings/health/connections` land
  on it) leads with **What you use** — the default agent, GitHub
  and the ticket tracker — and its header count covers exactly those rows in
  both modes. Every other agent CLI installed on the machine is folded under
  **Other agents on this computer (N)** with neutral pills (**Not set up**,
  **Installed** when its sign-in can't be checked), never the warning gold.
  The bundled agents that are not installed are not listed here (they were
  43 rows, the same list as Agents' *Other agents you can install*): one line
  says *N more agents can be installed.* with **Set one up in Agents ›**
  (`#connections-installable`, `otherAgentsView` / `installableLine` in
  `screens/Connections.tsx`). Agent rows read "Agent · Claude Code" with no file paths;
  GitHub's row is a plain status ("Not connected. Agents can't open pull
  requests yet." / "Connected as @you"), with no `gh` output or Copy chip and
  no Test until something is connected. A failing Test outranks an agent
  row's stored Connected. A not-installed agent says **Not installed** once
  (the pill; its line says *Install it, then press Check again.*) and its
  Test reads **Check again**, so a CLI installed in a terminal shows up
  without a reload.
- **Connect GitHub** never shows "device flow is not configured": without a
  device flow the token path leads (the `repo` and `read:org` scopes named,
  the link opening GitHub's token page with both ticked), with the gh CLI
  sign-in as a second button when gh is installed. The token path is three
  numbered steps — **1** make a token (**Open GitHub ↗**), **2** paste it,
  **3** **Save & test** (disabled with *Paste a token first.* beside it) — and
  the answer appears right under step 3: *✓ Connected as @you* (then the Test
  result) or *✗ Token rejected — GitHub says it is mistyped, expired or
  revoked*. **Test** appears once connected (before that, step 3 is the test);
  **Check I can push** is always available — it asks the repository's remote
  with git and needs no token. Connected, the steps fold under **Use a
  different token**.
- **Workspace** answers *where do my worktrees live?* in one place (**Where
  your worktrees live**, `GET /api/settings/workspace-paths`): the absolute
  folder for **Sessions you start** (`<config dir>/worktrees`) and for
  **Ticket and PR sessions** (the **Workspace folder** field — a relative one
  anchored where the ticket pipeline runs, `~` expanded and stored expanded;
  **📁 Browse…** beside it opens the folder picker window and saves the pick),
  each with **Copy**. The folder is checked as you type: a missing one *will
  be created*, an unwritable one or a file is flagged in red under the field,
  and `MINDFLOCK_WORKSPACE_DIR` is named when it overrides the field. **How
  ticket sessions copy the repo** (worktree or full clone, `engine.mode`)
  moved here from Updates & restart (then Engine & updates).
- **Disk cleanup** (key `cleanup`, basic since the 2026-12 sweep; `screens/Cleanup.tsx`,
  `lib/cleanup.ts`) is the worktree garbage collector: what agents left
  behind, how much space it takes, what would be removed and why the rest is
  kept (`GET /api/cleanup`, docs/web-api.md *Disk cleanup*). The header line
  says "MindFlock made *N* of these: *X GB*. *M* can go safely, freeing *Y
  GB*." (plus how many other worktrees of the same repos are listed, and
  their size, kept out of both numbers, and "Agents left *K* more (*Z*)")
  with **Clean now: remove *M* safe (*Y GB*)** (`#cleanup-collect`, `POST /api/cleanup/collect`, no confirm —
  safe means nothing can be lost: merged or pushed, nothing uncommitted, no
  session/route/run on it, unused long enough) and **Check again**. A scan
  shows the list as soon as the items are classified, with the sizes the
  size cache knows: while the rest is measured the header adds "Measuring
  sizes… *n*/*m*", an unmeasured size reads "…", and so does a fold's
  "frees" and any total that would need it (never a sum that takes the
  unknown ones as zero). Items sit
  in folds: **Will be removed**, **Kept** (holds work, used recently, already
  gone, couldn't check — each with its reasons, e.g. "2 commits in no base
  branch and on no remote; used 3 days ago"), **In use** and **Not
  MindFlock's (never removed automatically)**, each row with its branch,
  size and last use. Every row except one in use or locked has its own
  **Remove**; a safe one goes at once, anything else first shows the app's
  own `InlineConfirm` under the row (never `window.confirm`, which the desktop
  app does not have) saying what happens to the work — "Its uncommitted
  changes are saved first as a patch in ~/.mindflock/kept-work", "Its branch
  … is kept, with its commits" — and **Remove anyway** then sends `confirm`;
  the toast after says where the patch went. A folder whose files **can't be
  checked** (its repository, or git's record of it, is gone; state
  `unchecked`) sits in its own fold, **Can't be checked (never removed
  automatically)**, with the plain reason and, instead of Remove, **Look
  inside** (`GET /api/cleanup/inspect`, on request — the list never walks a
  folder's files): the server's sentences (file and folder counts, size,
  newest change, where its `.git` points and that it is gone, how its files
  compare with its branch), the top-level entries (dependency/cache folders
  and git's own greyed), up to 15 files that look like work with their size
  and time, and the changed / only-here / missing paths against the branch.
  When the look found nothing that could be lost (its files match the
  branch, or it holds only dependencies and caches) a plain **Remove**
  follows; otherwise **Remove anyway…** opens two in-page `InlineConfirm`
  steps under it (never `window.confirm`): "Delete *name* (*size*) for good?
  It holds *N* files (*X*), *M* of them look like work … this is permanent."
  → **Continue…** → "Last check: delete *name* permanently?" → **Delete
  permanently** (sends `even_unchecked`; **Keep it** backs out at either
  step). The toast says "Deleted *name* permanently (*N* files, *X*)." The
  header adds "*K* can't be checked (*X*): look inside each to decide." and
  **Remove *M* safe** never includes them. **Clean up** is the mode
  (`cleanup.mode`): **Automatic**, **Ask me** (the default: one toast and
  bell entry, `system.cleanup_available`, the first time there is a
  meaningful amount to reclaim, with **Review** opening this screen) or
  **Off**; **Unused for *N* days** is `cleanup.after_days` (14). The palette
  finds it under "disk space", "cleanup", "old worktrees", "reclaim". The
  older **Recently closed → Remove unused worktrees** sweep is unchanged.
  **Agent leftovers** (`LedgerPanel`, `#cleanup-ledger`, above the list;
  the disk ledger, `core/disk_ledger.py`) shows what sessions' agents leave
  behind and what happens to it: a **Clean now** button
  (`#cleanup-clean-now`, the same collection as the pass), the next pass
  per mode ("Next pass in 3 hours removes 5 leftovers (2.3 GB)." / "Next
  check in …: … nothing is removed until you press Clean now." / "Background
  cleanup is off…", `#cleanup-next-pass`), what needs a person in red ("2
  need you (1.1 GB): uncommitted or unpushed work, never deleted."), two
  tables — **By kind** (Session worktrees, Agents' worktrees, Claude temp
  folders, Preview sandboxes, Throwaway clones, Orphaned code indexes…, then
  node_modules copies, pytest caches and GitNexus indexes *inside the
  above*) and **By session** (with "Not tied to a session") — each row with
  its count, its size (every file once, hard links included) and "2 go next
  pass (800 MB) · 1 needs you · 1 in use", and **Removed lately** (the log:
  name, kind, session, space back, when, by the pass or by you, and the total
  back). Rows of the list name their kind and session ("Claude temp folder ·
  fix-bug · 40 MB"); an agent's leftover that holds work has no **Remove**
  (the server refuses it), one only changed recently asks first and is
  deleted for good.
  **Explains itself** (`worktree_gc.py`): each row carries its reasons as
  closed codes too — `blockers` (index for index with the plain `kept`:
  `in_use`, `uncommitted`, `untracked`, `unpushed_commits`, `stash`,
  `recent`, `not_ours`, `locked`, `nested`, `missing`, `unchecked`,
  `status_unreadable`, `unknown`, `ignored_files`, `dismissed`,
  `not_merged`) and
  `reasons` for what speaks for removing it (`merged`, `squash_merged`,
  `rebase_merged`, `content_in_base`, `pr_merged`, `pushed`, `clean`,
  `idle`), on the `<li>` as `data-blockers` / `data-reasons`. A row whose
  worktree holds **gitignored files that exist nowhere else** (a hand-written
  `.env`, local config — not dependencies, caches, build output, code
  indexes, MindFlock's own `.mindflock_*` files, nor a file the main
  checkout has byte for byte) says so under its reason, `.env*` first:
  "2 gitignored files exist only here: .env, local/config.json. Removing it
  copies them to the kept-work folder first." Every removal — automatic,
  **Remove *M* safe**, a row's **Remove**, and the ticket re-run reclaim —
  copies them to `~/.mindflock/kept-work/<stamp>_<name>/ignored/` (with
  `ignored-files.txt`) before the folder goes; when they can't be saved
  (over 50 MB, or the check didn't finish) the row is kept
  (`ignored_files`) and says why. Merged-ness and the mode are unchanged.
  **Ignore** on a row (`POST /api/cleanup/dismiss {id}`, owner only) stops offering and
  collecting it until it **changes**: the dismissal is keyed by a
  fingerprint of its HEAD, branch, uncommitted/unpushed/stash counts,
  merged-ness, at-risk files and kept reasons (not its age or size), so it
  comes back by itself when one of those moves. Ignored rows sit in their
  own fold, **Ignored by you (until they change)**, with **Show again**
  (`{id, undo: true}`).
- **Waits for your approval.** MindFlock runs a repository's own commands
  (its `.mindflock.toml` `setup_commands` and `check_command`, a provisioned
  workspace's `auto_fix_precommit_hook.py`), a full dependency install, an
  agent in a folder whose settings files may not be yours, or a command in a
  folder whose code may not be yours, only once you approved the exact text
  (`core/setup_trust.py`, [configuration.md](configuration.md) "Trust"). Each
  open request is **one card** the server builds (`core/decision_kinds.py`
  `trust_card`), and every place shows that card with the same words: Needs
  you, the session's pane (its compact card), the corner card, the phone and
  `mindflock answer`. Its headline asks the question ("acme/app wants to run
  its setup commands", "Install dependencies for api?", "Start claude in
  pr-7?", "Is the code in old-one yours?", "Run npm test in api?"); its
  look-at line is the server's one-line reason, with whose pull request it
  is when MindFlock knows; **What would run** folds the exact text, whole, in
  a box that scrolls inside the card (text only; control characters arrive
  escaped and stay so). The buttons say what each does, and each No says how
  to be asked again. On a route, the stop and the command are one card, with
  **Skip this stop** beside Don't run (which stops the route).
  - *Nothing approves by accident.* Every answer names the hash of the text
    on screen; a text that changed while you looked is redrawn with "This
    changed while you looked: read it again", and the click does nothing.
    No key answers the card until you open What would run or click the card
    (`lib/approvalRead.ts`; until then a key says so), its Yes never takes a
    key at all, the corner card's Y only opens it on Needs you (Enter does
    nothing there), and a notification never offers its Yes. A request with
    no text to approve has no Yes, and the card says why.
  - *After the answer* the toast says what happens now (the server's
    effect line).
  - *Where it waits.* The row, the tile and the phone say **Waits for your
    approval** (`words.json` `waits.approval`; the rail chip shortens it to
    *Waits* with the whole word on the row's second line); the tile's line
    says what it waits to do. A schedule whose precheck waits says so on its
    row, and a stalled follow-up names the held command.
  - The pane keeps one note of its own (`components/setup/SetupApproval.tsx`):
    `[workspace] secrets` names that aren't set anywhere the session sees
    them. An armed autopilot chain notes "waiting for your approval of the
    repository's setup commands" (or "…check command") instead of looking
    stuck, and a declined check stops the chain with that reason rather than
    sending the agent to "fix" it.
- **Site traffic** (key `traffic`, `--mindflock-dev` shell only;
  `screens/Traffic.tsx`, pure rules in `lib/traffic.ts`; reads
  `GET /api/traffic`, see [web-api.md](web-api.md)). The maintainer's reach
  dashboard: clicks on the tracked `mindflock.ai/go/*` links and GitHub's
  counters. **Page views are not measured** — the site runs no analytics — and
  the screen says so. It leads with the honest figures:
  - **Clicks and visitors are human-only** once the click Worker classifies
    clicks (human / unverified / automated, `worker/README.md` in the webpage
    repo). The First-time visitors, Unique visitors and Tracked link clicks
    tiles, the funnel, the chart and the By link table all use the Worker's
    `human` sections; the Clicks tile shows the automated share and the
    unverified count beside it, and a **Who's clicking** section lists clicks,
    share and visitors per class plus the top reasons a click was not counted
    as human. While part of the 90-day window predates classification, every
    label says *human clicks since ‹date›* and a note says how many earlier
    clicks are left out. Against a Worker without classification the same
    tiles show the unfiltered figures labelled *all clicks incl. automated*,
    with a note that most of it is automated. `clickView()` makes that choice
    once so no two parts of the screen mix scopes.
  - **Download clicks from the installer's OS** — the share of download-button
    clicks whose browser runs the installer's own OS (the Worker's
    `downloads.os_match`, or folded from the click series against an older
    Worker); also a *From that OS* column in the funnel's platform table. Not
    proof of a bot, but a crawler pressing every button matches one in three
    at best.
  - **Installer downloads** counts only `MindFlock.dmg`,
    `MindFlock-Setup.exe` and `MindFlock.AppImage`, with *+N other files*
    under it; the per-release chart draws installers, and Downloads by
    version has Installers / Other files / All assets columns and an
    all-time line per kind. The copy says what the counters are: no identity,
    and Windows/Linux auto-updates fetch the same `.exe`/`.AppImage`, so they
    are not people or first installs.

  The screen is dev-shell gated (`isDevShell()`), so `scripts/preview.py`
  cannot open it on its own: to look at it, run `preview up --detach` and
  drive Chrome with Playwright, setting `window.mfshell = {dev: true}` in an
  init script and, for the classified shape, routing `/api/traffic` to a
  payload carrying `clicks.human` and `clicks.classification`.

**Spacing.** Every screen runs on one rhythm (`--set-rhythm`, 24px, on
`#settings-panel`): a field's label, control and hint sit 6px apart, the next
field starts 24px below, so a hint always reads as part of the field above it.
Section titles get 40px above and 16px below; cards and inline button rows
use the same 4/8/12/16/24 scale. In a window narrower than 600px the nav
becomes a short stack above the screen — the search box, one `<select>` of
the screens (`#settings-nav-select`, the same list as the buttons) and the
advanced switch on its own line — instead of a wrap of tabs that re-flowed
whenever the bold active tab changed width; the ntfy fields stack their
labels above the inputs.

- **Cursor auto-adopt** — adopt Cursor-opened workspaces as sessions.
- **Per-session budget (USD, 0 = off)** (General) — cost guardrail: when a session's
  estimated cost crosses this figure the server emits a one-shot
  `session.budget_exceeded` event → warning toast (click focuses the session),
  a notification on every enabled channel (desktop and/or ntfy — see
  [Notifications](#notifications-)), and shell hooks. An over-budget session's
  pane shows a lock overlay with a **Raise budget** action
  (`POST /api/instances/{title}/budget/raise`); sends are refused (409) until
  raised.
- **Connections** — the dashboard of every outside thing MindFlock talks to
  (`GET /api/connections`): one row each, grouped by kind — agent CLIs (one
  per installed or referenced provider, the default marked), GitHub, each
  ticket source, Your computers, Your phone, People, MCP, databases, ntfy and
  extensions (a failed load is its own row). Every row is **Connected**,
  **Needs attention** or **Off**, with one action button named by the server
  (**Connect**, **Sign in**, **Manage**, **Copy** the install command…) and a
  **Test** whose result shows inline on the row. The header reads *N connected
  · M need attention · K off*, rows that need you come first, and the screen
  refreshes every 30 s and the moment a dialog reports a change (Connect
  GitHub, Sign in). A ticket source is **Connected** only when its last test
  passed within a day with nothing left to fill in; **Needs attention** when it
  is untested, failed, stale or incomplete; **Off** with no credentials yet —
  the same rule (`connection`, `message`, `tested_at` on the row) as Incoming work's
  source-card pill. A GitHub Issues source still holding its own token is
  **Needs attention** until it is moved to **Connect**.
- **Accounts & limits** (section `accounts`, screen key `accounts`; T-073,
  SPEC §9.4) — your accounts in order, the room each has, the rules per agent
  and where the plan went (full guide in [accounts.md](accounts.md)):
  - **A card per agent pool** (Claude Code, Codex; `GET
    /api/settings/auth-profiles/pools`). Each account is a row in the pool's
    order with a position badge, its name and a tag (*kept for you*, *out until
    3:40 pm*, *needs sign-in*, *left out*), *you@company.com · Team plan ·
    Signed in* (`GET /api/connections/accounts`), and a 5-hour and a week mini
    bar each ending in its reset (*72% · 3:40 pm*, *41% · Mon*; `GET
    /api/usage?refresh=1` → `pools`). Drag a row by its grip, or focus the grip
    and press ↑ ↓, to move it: one `PUT /api/settings/auth-profiles/pools/<agent>`
    with the new `order`, the order the usage popover and a new session's
    account walk read; the profiles list is saved in the same order, so the
    New dialog's account menu and the pane's account chip show it too. ⋯ has
    **Rename · Sign in again · Keep for sessions I start · Leave out of
    rotation · Remove** (the agent's own login can't be renamed or removed).
    With two accounts or more the rules sit inside the card: *When an account
    hits its limit* (**Switch** · **Wait for reset**: on this server a switch
    happens when a new session starts; a running session waits for its reset),
    *Start new sessions on the next account early* (at [90] % of the 5-hour
    limit; In order only), *Use accounts* (**In order** · **Spread evenly**),
    *Keep one account for sessions I start*, and in More options *Share
    conversations between accounts*. One account: the row, *When it hits its
    limit, sessions wait and carry on by themselves at the reset.* and **+ Add
    a second Claude account**, which opens Add an account.
  - **API keys** — `api_key` and `openrouter` profiles: a row each (*API key ·
    Claude Code*, *OpenRouter · any agent*), ⋯ **Change key or model · Test
    key** (OpenRouter: `POST /api/settings/test/openrouter`, its spend and the
    models it reaches, which turns the model field into a picker) **· Remove**.
    **Add an API key** asks who it is for first, then where the key is from,
    its name and the key. Keys read back masked and never show again. More
    options: *Account new sessions start on* (`default_profile`; *Set by
    environment* when `$MINDFLOCK_AUTH_PROFILE` pins it).
  - **Where your plan went today** — a bar per pool of the 5-hour window the
    accounts in rotation have used, then **Your sessions › Ideas › Scheduled
    runs › Sending tasks ›**, each opening its place. The server reports each
    account's share, not which kind of work spent it, so the bar is one part
    (*All work*) until it does.
  - **The safety line**, always visible: *Logins are never copied…*
  - Removing an account asks with a Confirm; when sessions still run on it the
    server refuses once and the Confirm asks again with **Remove anyway**.

  Two surfaces elsewhere depend on this screen, and both stay invisible until a
  profile exists: the **New session** dialog grows an **Account** select (plus a
  **Model** select for key/gateway accounts, in place of the agent's own Model
  select) and steers the Agent picker to a
  CLI the chosen account can actually route; and each pane header grows an
  **`@account` chip** that hot-swaps a *live* session
  (`POST /api/instances/{title}/profile`) — the agent restarts under the new
  identity while the worktree, diff and shell pane survive. The chip rides the
  same right-hand chip group as the cost counter, and sheds with it below a
  560px pane. A swap starts a fresh conversation; the thread does not follow the
  session across identities.
- **Local model** (screen key `localmodel`) — run sessions against a model served
  on this machine: an on/off switch, the server (**Ollama** / **LM Studio** /
  any OpenAI-compatible), its base URL (blank = that runtime's default) and the
  model. **Test connection** (`POST /api/settings/test/local-model`) does three
  things at once: confirms the server answers, lists the models it actually serves
  — which turns the model field from "type the exact tag" into a dropdown — and
  names which installed CLIs can be pointed at it. It also states plainly that
  Claude Code has no local route, because a session silently using its hosted API
  is the one outcome the privacy claim cannot afford to be quiet about.
- **Advanced → Updates** — one block, the same in a browser and in the desktop
  app (Settings search finds it under *update*, *automatic updates*,
  *version*). **Install updates**: *Automatic* (installs a new version by
  itself and restarts when you pause), *Ask me* (tells you once per version,
  one click installs it) or *Off* (never checks by itself; **Check now** still
  works). The choice is the server's `updates.mode` (`POST /api/update/mode`,
  see [web-api.md](web-api.md#engine-updates)); in the desktop app it is also
  handed to the shell (`window.mfupdate.setAuto`, only after the server has
  it: the shell's own `setAuto(false)` posts *ask* while it still thinks the
  mode is automatic) and marks its row with the inline "Saved" cue. Under it:
  the running version, what is available (*vY is available (release notes)*,
  or for a development checkout *3 new commits on main*), *It's the newest
  version*, or *Couldn't check for a newer version just now* — and one plain
  line of state: why a development checkout can't update (`dev.why_not`: on
  another branch, uncommitted changes, diverged), else what automatic updates
  are doing (`auto.why`). No git commands are shown: a development checkout
  that can fast-forward gets the same **Update** button and progress as every
  other install. **Who installs** when the button is pressed
  (`lib/updates.installPath`): the desktop shell where it manages this engine
  (`managed_by_shell: true`, a packaged app: `window.mfengine.install`, so the
  app updates too and the shell reloads the window), else the server itself
  (`/api/update/start`, a dev engine under a desktop window included).
  **Installer output** folds open a live log tail while the screen polls
  `/api/update/state`; the server restarts itself onto the install, so the
  screen shows *Installed. Restarting onto it* — also on a later visit that
  finds an install the server hasn't picked up yet — and reloads onto the new
  bundle once the new build answers. Your sessions are tmux sessions, so
  nothing running is lost. When the last update didn't end well the screen
  says how (*interrupted*, *failed* — System logs has the output — or *vY
  didn't start, so vX was put back*); if the server doesn't come back within 3
  minutes it says so and points at System logs / `mindflock restart`.
  **An older server** (no `mode` / `managed_by_shell` / `dev` in its check)
  gets no three-way choice; the desktop app keeps its own **Install updates
  automatically** switch there, and the split between shell and server is the
  old one (the shell, unless it runs from source).
- **Update notices.** `update.available` (sent only in *Ask me*, and only when
  you can act on it): when this computer is behind, the toast and the bell's
  **Updates** row carry an **Update** button that installs it right there
  (the owner only — a guest link sees the words, no button). When other
  computers are behind, the row keeps the fleet wording ("MindFlock vY is out —
  2 of your computers are behind") and opens Settings → Your computers. The
  desktop app shows its own toast where its shell drives; the in-app toast
  covers a dev engine there (`managed_by_shell: false`). `/m` has no update
  banner (updating is a computer's job, not a phone's); Settings → Your computers offers
  **Update all my computers to vY** and follows the rollout one line per computer.
  The install itself: `update.installing` is one quiet toast (*Updating to
  vY…*), `update.done` one toast and a bell row (*Updated to vY*, with a
  **What's new** button when What's new has entries for it; in the desktop app
  where its shell drives, the shell says "Updated" itself, so only the row), `update.failed`
  one toast and a bell row (*Couldn't update to vY: why.*, opening Settings →
  Updates). In *Automatic* that is all a person sees.
- **The restart onto a new version** (`lib/updateRestart`). From an install's
  start (`update.installing`, or an Update pressed in this window) the server
  going quiet is expected: the connection card reads *Updating MindFlock — the
  server is restarting onto vY; your sessions keep running, and this window
  reconnects on its own* (a status, not an alert), and when the server answers
  again on the new build the window reloads onto its bundle by itself —
  whether the update was automatic, started from a toast, the bell or
  Settings. The page that reloaded still says *Updated to vY* once (a fresh
  replayed `update.done`, remembered per browser). A failed install, or a
  server not back within 3 minutes, ends the expectation, so the card then
  says what is really wrong.
- **Advanced → Engine → Ticket sessions in MindFlock** (`engine.enabled`,
  **default on**) — where ingested tickets land. On: each one becomes a MindFlock
  session with its own worktree, branch, seeded agent, stage badge and guided git
  bar. Off: a detached tmux session plus an OS terminal tab, with no session in
  the app. Takes effect the next time the ingestion pipeline starts; it is the
  same switch as `[mindflock].enabled` in `config.toml` and overrides that file
  (see [configuration.md](configuration.md)).
- **Agents → Agent orchestration → Give agents the MindFlock
  MCP** (`general.agent_mcp`, **default on**) — launches each Claude Code and Codex session with the MindFlock MCP
  attached (see [Agent teams](#agent-teams-mindflock-mcp)). Applies on each
  session's next launch; a running agent keeps what it started with. When the
  server runs with `MINDFLOCK_AGENT_MCP=0` the switch is drawn off and locked,
  **Locked** on it and the reason as its line in plain words (*this run of
  MindFlock was started with workers turned off*), the variable's name only
  in its *For scripts:* tail (judge 2 N10, newcomer judge 5); a worker limit an
  environment variable sets shows that value, locked, the same way. Under Shared tools › More options, **Sessions an agent may manage** (`general.agent_mcp_scope`, was Agent MCP scope):
  *Default (children)*, *Children* (manage only the sessions it spawned),
  *Read-only* (look and check its inbox, no messaging) or *All* (manage any
  session). It limits answering, killing and re-parenting other sessions;
  reading and messaging are open in every scope but read-only. A guard-rail,
  not a security boundary.
- **General → Resume sessions when usage comes back**
  (`general.resume_on_usage_reset`, **default on**) — whether a session parked
  on its CLI's usage-limit screen with an empty queue is told to `continue` once
  the provider's window reopens (see
  [Send a message / prompt queue](#send-a-message--prompt-queue--per-pane) for
  the gate it shares with `wait_for_limit`). Off leaves it parked; the "Usage comes back"
  notification fires either way.
- **General → Restart agents when MindFlock starts again**
  (`general.revive_on_start`, **default off**; note: *Off: after the computer was turned off, sessions come back asleep and wake when you open them; after a crash their agent stays closed until you press Start, so a crash can't refill memory.*) — on, the server
  relaunches, in the background after it boots, every session whose agent was
  running when it went down (see [One session state](#one-session-state)),
  and an agent the system killed for memory once memory recovers. Off (the
  default) brings them back **Asleep** after a plain shutdown (opening one
  wakes it) and holds them **Agent closed** after a crash until you press
  **Start**.
- **Agent orchestration → Close finished sub-sessions automatically**
  (`general.auto_close_children`, on by default) and **Minutes a finished
  worker stays open first** (`general.auto_close_grace_minutes`, 10): a worker
  an agent spawned closes by itself once it reported done or failed, sits idle
  and its work is merged (or has none, or is pushed / in an open PR, which
  its parent session then carries; that PR's *merged or closed* toast still
  comes, naming the closed worker) — the toast *Closed 2 finished workers
  of “lead”* carries **Undo**, which reopens them and keeps them open. A
  worker's ⋯ → **Keep open** opts it out (✓ while on). A worker whose parent
  was closed with its work unmerged (or only pushed / in a PR, with nobody
  left to carry it) stays, its row saying *parent closed — review or close*. See [mcp.md](mcp.md#finished-workers-close-themselves).
- **General → Put idle agents to sleep after** (`general.sleep_idle_minutes`,
  **45** when empty, **0 = never**) — how long an agent must have sat idle,
  its turn over, unwatched and with nothing waiting for it, before its CLI and
  MCP servers are stopped to free their memory (the row then reads
  **Asleep**; opening it or sending it anything wakes it). While memory is
  low, 5 minutes (never longer than the value set). Per computer: never synced.
- **General → Take a break** (`mf_break_on` / `mf_break_every`, **off by
  default**) — one switch whose whole description is the sentence it configures:
  *Reminder to take a break every `[N]` minutes*, with N editable in place
  (5–480, default 60). When it fires, a card asks you to get up, with the
  murmuration from mindflock.ai flying over your grid.
  **Snooze 5 min** pushes it back five minutes; **Resume Working** (or
  Escape) restarts the whole interval. The clock is wall-clock and survives a
  reload — a refresh is not a way to dodge a break — but changing the interval
  re-arms it from now.

  **It only runs while the app does.** A deadline on its own keeps counting
  through a closed window, a shut-down machine and a slept laptop, so whoever
  came back in the morning was met by a card claiming they had been at the desk
  all night, its away-clock still climbing. They had not been: time away from
  the app is time away from the desk, which is the break itself. So the app
  stamps a heartbeat while it runs (`mf_break_seen`, every 15s), and a gap in it
  of more than **five minutes** starts the interval over instead of resuming it
  — on opening, and also mid-run, which is the only thing that notices a machine
  that slept with the window open (and takes the stale card down with it).

  Opening the app is itself a fresh start: the countdown begins when you sit
  down, whatever yesterday left behind. That is not a hole in the rule above,
  because a *refresh* is told apart from an *open* by navigation type rather
  than by guesswork — F5, the palette's Reload, the reload every tab does when
  the server restarts, and the API client's reload on a lost session are all
  `reload` and all keep the deadline; a shell launch or a new tab is `navigate`.
  The five-minute tolerance is wide on purpose: a hidden tab's timer is
  throttled to about one tick a minute, and that must not read as an absence.

  **There is no scrim**: your grid, sidebar and panes stay
  exactly as you left them and the flock flies over them, the same treatment the
  idle overlay gets; the card is the only new thing on screen. The overlay still
  swallows the pointer and the keymap stands down with it, so you can watch your
  agents work but can't join in until you answer — a break rather than a
  suggestion. Sessions keep running throughout, and the card hands the keyboard
  back to whatever had it. The flock is a round trip through the logo, and a
  lopsided one. It streams OUT of the MindFlock mark in the top bar over
  **twenty seconds** — birds leaving one at a time, each flying its own short
  arc and joining the live flock the moment it lands, so the window keeps
  filling for as long as you stay away from it — and folds back INTO the mark in
  under a second when you dismiss it. Dismissing mid-stream takes over from the
  emergence rather than queueing behind it. The idle overlay arrives and leaves
  the same way; birds that simply materialise everywhere read as a bug, birds
  that come out of the logo read as the app's own.
- **General → Idle flock** (`mf_idle_flock` / `mf_idle_after`, **on by
  default**) — **The idle flock** is what MindFlock does when nobody is
  looking. The row is the same sentence-with-a-field shape as the break row
  above: *Fly the flock over your grid after `[N]` minutes with no click,
  keystroke or scroll in this window*, with N editable in place (1–480,
  **default 10**). Unlike the break card this one is on out of the box,
  because it can only appear once you have already walked away from the
  window. The flock flies across the whole
  screen, ignoring the sidebar and pane boundaries entirely. It is
  `pointer-events: none`, so nothing is covered or blocked, and the first click
  or keystroke sends it home. Two things stand it down: the switch, and the
  break card, which brings its own flock. Turning the switch off mid-flight
  sends the birds home through the logo rather than cutting them off. Three
  things deliberately do not count as you being present:
  - **Moving the mouse.** `pointermove` is not in the activity list at all, so a
    cursor drifting over the window — or parked on it while you read something
    else — neither delays the flock nor dismisses it.
  - **Agent output.** That is the machine working, not you.
  - **Anything you do in another app.** Neither `focus` nor `visibilitychange`
    resets the clock, so MindFlock idles behind you while you work elsewhere — a
    second monitor fills with birds, which is the whole point — and the click or
    keystroke that brings you back is what wakes it.

  Under `prefers-reduced-motion` both surfaces show a settled flock rather than a
  moving one.
- **General → Help** (still `#general-tours`) — **Show the welcome again**
  (`#general-welcome`: the one welcome card, the only tour; no tour list since
  T-085, see [Tours](#tours)), the master **Show hints** switch, and **Show feature tips** (`#general-feature-tips`, see
  [Feature tips](#feature-tips)). The per-session budget, **Resume sessions when usage comes
  back**, **Revive sessions after a restart** and **Put idle agents to sleep
  after** sit in General's Advanced fold (advanced mode) with the plan window
  budget and scroll speed; their keys are unchanged.
- **Accounts & limits › Spending → Keep usage windows warm** (in Agents until
  T-073) — a keepalive that periodically
  pokes each provider's CLI so usage windows stay warm
  (`GET/POST /api/window-refresh`). Its **Default provider** picker reads
  `GET /api/providers/status` and lists **every** provider, the absent ones
  disabled as *<name> — not installed* (*A CLI that isn't installed can't be
  picked — install or sign in to it under Custom agents.*) — you can't make
  a CLI that isn't there the launch default; if the stored default is missing it
  falls back to the first installed CLI and **persists the correction** (the
  backend rejects the save otherwise — see [web-api.md](web-api.md)). Under
  the picker, **Other agents you can install** unfolds a **Set up another
  agent** picker (product names) that shows any other agent's card; the
  default agent's card follows.
- **Custom agents** — one row per CLI, built-in or custom
  (`GET /api/providers/status`), named by its product name. Rows for agents
  that are installed, set as the default, given a binary path, or custom are
  listed; every other bundled agent waits in a closed fold, *Not installed on
  this computer (N)* (`#prov-not-installed`, `splitProviderRows` in
  `lib/providerRows.ts`), so the screen no longer opens on 44 cards. Its agent card
  (status + Install / Sign in / Test — the sign-in runs the CLI's own login
  in an in-app terminal, so MindFlock still never sees your credentials; see
  [providers.md](providers.md)) and *Runs <path>* where it was found. Every
  row has a **Binary path** field (*This computer
  only — never synced to your other computers. Leave empty to use PATH.*;
  `PUT /api/providers/<name>/binary-path`) for a claude or codex that lives
  off PATH; one pinned by the server's environment says so and wins. A custom
  TOML that fails to load is a red row with the file name, *failed to load*
  and the parse error. ABOVE the rows is **+ Add a custom agent** (each row
  of a custom one has Edit and Delete): add/edit user-TOML providers via the
  `/api/providers` CRUD. Every field is labelled with a hint — Name, Binary
  path (*needed when the name is a shell alias or function — sessions start
  in a plain shell that has none of those*), Launch flags (`[launch] args`),
  Resume flag, Skip-permissions flag and *Also matches* (`program`; *it
  doesn't change what runs*) — and a note points at the TOML file for what
  the form doesn't cover. A save that answers with a launch warning stays
  open as an **Edit** of that agent, so the fix is *Save changes* (a second
  Add would 409 "already exists"). Source badges read *built in* / *custom*.
  The per-provider **default launch flags** (`coding_cli.default_launch_args`)
  that pre-fill the New-session dialog are set on **Agents** (*Extra flags
  for new sessions*).
- **Your computers** (screen key `devices`; was Devices) is the one place for
  your own machines. The **You** card (*One person on all your computers*:
  rows for the name, the git author name and email for MindFlock's own
  commits, and the person id with Copy, **Save** at the card's head, the
  same card and rows as the rest of the page — `GET/POST /api/person`, see
  [people.md](people.md))
  comes LAST, after **Add a computer** and Settings sync — you come here to add a
  computer, not to fill in a form. **Add a computer** (here, the bottom bar's
  devices item, Move to's last row, Finish setting up and When this computer
  runs short) opens one dialog (`devices/AddComputer.tsx`, T-145): an
  8-character code good for 10 minutes and once, `mindflock join CODE`, and
  the install line for a computer without MindFlock. When the other computer
  joins, the same dialog says *<name> joined.* and asks the one question —
  *Can it take sessions when this computer runs short of memory or CPU?* —
  whose default is **Not now** (×, Esc and Not now say no; Enter never says
  yes); **Yes, it can** puts it under When this computer runs short → *Move
  them to*. Closed before anyone joined, it cancels the code. On the new
  computer, the first run's **Join your flock…** (left of Continue on step
  1, or *MindFlock is already on <name>. Join it* when exactly one is found)
  takes the code alone: a wrong or expired code says so under the field and
  keeps it; a person's invite is refused there before anything is sent. Then
  *You're in.* says what came along and asks only for the agent sign-in.
  **Your other computers** lists every computer the app treats as yours, by
  the bottom bar's rule (one of Your devices, paired with its access token,
  or answering now): the roster, then each paired computer that isn't on it
  with its state now (*Connected · 2 sessions*, *Not connected*, *Remote
  control is off there*) and one line under them, *Paired with its access
  token: sessions can start and move there, but settings don't sync with
  it.* (`devicesLinked.ts`). *None yet* only when there is none at all. It opens with **Tailscale on this computer** (`GET
  /api/tailscale/health`; the same list the doctor's tailscale row reads):
  signed in as whom (a tagged device shows its tag), the tailnet, this
  computer's name and IP, then each problem with its fix, worst first. Signed
  out or turned off, **Sign in to Tailscale** / **Turn on Tailscale** (`POST
  /api/tailscale/login`) shows Tailscale's sign-in link and a QR and keeps
  checking until the computer is connected. A key expiring within 30 days gets
  a warning with the admin-console link and "Disable key expiry" (tagging in
  the console after sign-in keeps the expiry). On a Mac the Tailscale app's
  built-in CLI counts as installed; on WSL with Tailscale only on Windows the
  card explains why that isn't reachable and gives the tested path (a second
  Tailscale inside WSL) and the alternative (mirrored networking). Your phone
  shows the same card when Tailscale is missing.

  Below it, **This computer** says where MindFlock listens ("listens on your
  tailnet (100.x:8765) · access gate on"). A computer bound to 127.0.0.1 can
  still make a code nobody can use and still join, then sit "offline" on
  every other screen — so then the line turns into a warning ("Your other
  computers can't reach this one") with **Make reachable**: one save that turns
  Tailscale mode AND the access gate on together (never a tailnet bind with
  the gate off — that would open the machine to the LAN too), after trading
  this browser's token for its sign-in cookie so it stays signed in, and then
  waits out the server's own restart. The same fix appears where it matters:
  **Add a computer** is blocked inline on a local-only computer (no code to type
  into a computer that can't reach this one), the toast after joining says
  "Joined X — but your other computers can't reach this one yet" and its click
  opens the confirm, and on the computer that let someone in, a joiner it can't
  reach after the join reads "Joined, but rig isn't reachable from here —
  connection refused on :8765 … On rig: Settings → Your computers → Make reachable".
  The **Make reachable** switch here is the one Tailscale-mode control in the
  app (Your phone and Security point at it).

  Without Tailscale, **Add a computer → It isn't on my network**
  (`DevicesFarInvite.tsx`) shows a long one-time `mfd1:` code with Copy, a QR,
  its countdown and a **safety number**; with Reach my computers from anywhere
  off it first asks inline to turn it on. On the new computer the same
  screen's **Paste a code** box recognises that code, says it joins through
  the other computer's private tunnel, and shows one box, ticked by default,
  *Let my computers reach this computer from anywhere*. Join first opens an
  inline confirm (`devices-far-confirm`): the code's maker will be able to run
  agents here and its settings replace these; the safety number to compare;
  the group this computer would leave, by name. The join line then reads
  "Joined X. Finishing setup…" and ends with what is left, if anything
  (GitHub sign-in missing here); the inviter shows "X joined. It can reach
  this computer already …" until X saved its address. A code used without
  the join finishing shows on the inviter as a red row
  (`devices-pair-alerts`) with **Change key** and **It was me**, and in the
  bell (`device.pair_unfinished`); a computer pairing right now shows as
  "pairing now"
  ([devices-anywhere.md §7](devices-anywhere.md#7-adding-a-new-computer-without-tailscale)).

  When the other members do something this one doesn't, **Match my other
  computers** offers one confirm ("reachable on Tailscale + phone link
  “mindflock”"): it saves the same reachable settings plus
  `general.shared_link`, then lists any phone-link checklist step still
  failing here (tag, operator — see One link for all computers below). The **phone link** row shows
  who answers the shared link across your computers ("hosted by mac-mini ✓,
  rig ✓ · laptop ⚠ awaiting approval") with **Host here** for this one.

  "No other MindFlock found" is gone: each tailnet device that isn't a
  member or a joinable MindFlock gets its own row with what discovery found —
  "connection refused on :8765 → MindFlock isn't running there, or it's
  local-only", "timed out on :8765 → your Tailscale policy may block
  tcp:8765" (with **Copy grant**: the policy lines that open it to you
  only — the same owner-scoped grants as One link for all computers' policy block),
  "asleep —
  Tailscale last saw it 2 h ago" — tagged devices first; member rows use the
  same words instead of "offline".

  A join request shows here whichever of your computers it asked: the asked
  computer copies it to every member, so **Approve** works from any of them
  (the answer goes back to the asked one under the computers' key, carrying the
  6-digit code shown — "It asked rig; approving here answers there"), from the
  bell's own **Approve** on the request's row, and from the phone's approve
  card on `/m` (an ntfy tap opens `/m#approve=<id>`). The desktop app also
  raises an OS notification for a join request, someone arriving on a peer
  link, a joint task proposed to you, a mirror that failed, someone unlinking
  you (*your shared folder is kept at …*) and an update while its window isn't
  focused; clicking one brings the
  window forward on the right screen.

  **Paste a code** is ONE box for every code: one of your computers' codes
  (bare, `<computer> <code>`, or the whole `mindflock devices join` command)
  joins here; someone's `mfp1:`/`mfp2:` invite is joined as a peer link and
  People opens on it, with the safety number to compare. The
  palette's **Paste a code…** focuses it, and a code typed straight into the
  palette is offered as "Join with code …" at the top (below the commands
  instead when a command's own name contains what was typed — "run template"
  also reads as a computer name and a code).

  Under each of your computers, a read-only line says whether it is **ready to
  work** or what's missing there (*missing tmux · codex not signed in · can't
  push · Tailscale key expires in 4d*) — each member's own summary of itself
  (`GET /api/fleet/readiness`); hover for the fixes, which always run on that
  computer. Beside a live **Add a computer** code, **New computer with nothing
  installed yet?** shows one copyable line for a brand-new Mac, Linux box or
  WSL distro: it installs MindFlock at **this** computer's version
  (`MINDFLOCK_INSTALL_REF=v<version>`), signs in to Tailscale if needed, and
  makes itself reachable (Tailscale mode + the access gate, as **Make reachable** does), and joins with the code — asking for approval instead if setting up took
  longer than the code lives. Desktop users get the app's download link and
  the `<computer> <code>` to paste into **Paste a code**. When settings
  sync is holding a synced default agent back because its CLI isn't installed
  here (*Not applied here*), an **Install …** button runs the doctor's install
  terminal for it, then syncs so the setting applies.
- **Your computers → Other ways to trust a computer** — a card like the rest
  of the page (judge 5 daily 10: it was an upper-case fold over full-width
  inputs), its rows in its **More options** fold, each with one line on when
  you'd still use it: **Trusted Tailscale accounts** (moved from Security — for a phone or
  laptop that doesn't run MindFlock), **Allow remote control** (moved from
  Security — for a MindFlock too old to join your computers, or one you don't
  own) and **Pair by pasted token** (the sidebar's old Connect… dialog, now an
  inline form — for someone else's MindFlock on your tailnet, or one too old
  to join). Each trusted Tailscale account is a row with a switch. The
  sidebar's **Connect…** opens Your computers with this fold open and that
  computer preselected.
- **Your computers → Settings sync** (`GET/POST /api/settings/sync`,
  `backend/web/core/settings_sync.py`; it used to sit under Security) —
  keeps the settings that belong to *you* the same on every one of your
  computers: ticket sources, GitHub repos and options, notifications, agent
  limits, budgets, trusted Tailscale accounts, the accent, your keymap,
  prompt presets, theme and other UI preferences, session templates, red
  zones and your own agent CLIs. Turn it on **from this computer** (its values
  are stamped now and lead) or **by adopting** another member's values first;
  change one anywhere and the others follow within seconds, latest change
  wins per field (per ticket source or preset), and deletes travel too. One
  row per member shows when it last synced and anything it holds back; a
  synced default agent whose CLI isn't installed here reads *Not applied
  here* with an **Install …** button. A setting whose value must differ per
  computer (a ticket source whose id means something else on the computer you
  joined) is **pinned** and kept separate. When one scan would clear many
  settings at once — a replaced or restored `settings.json`, not a change
  made through MindFlock — sync **pauses** here and asks *theirs or mine?*
  rather than spreading a reset (`settings.sync_paused` fires once). It only
  ever talks to your computers; another MindFlock on the tailnet is never a
  source. Full field list: the `/api/settings/sync*` rows in
  [web-api.md → Authentication](web-api.md#authentication).
- **A group per person** (sidebar, `sidebar/PeopleGroups.tsx`): one row per
  connected peer whose end reports a shared session (`their_share` on
  `GET /api/peer`, polled every 10 s), "Erik’s session", in that person's
  group under the computers (with the rows they share over the link, or in a
  group of its own); the group label's ⋯ has **Watch their session** and
  **People settings…**. It opens the
  **shared-session viewer** (`PeerSessionViewer`, dialog `peer-session`):
  **Session** (their terminal, re-asked every 1.5 s, colours only —
  `lib/ansiSpans` renders spans, never HTML), **Files** (their folder; click to
  read), **Changes** (their diff), and a line that messages them. Until the
  safety number is confirmed (`sas_verified`) the three tabs are off and one
  line says why (*Confirm the safety number with <name> in People first — then
  their screen, files and changes show here*, with **Open People**); a refusal
  by their side is the server's own sentence (*<name> hasn't confirmed the
  safety number yet…*, or the switch they turned off: *<name> turned off “see
  my changes” on this link…*).
- **Sessions a peer shares with you** (`lib/peerSessions.ts`; contract in
  [peer-link.md → Shared sessions](peer-link.md#shared-sessions--contract-sessions_bridgepy-routespeer_sessionspy)):
  each is a rail row `<peer>::<title>` (`remote_peer`), grouped under the
  peer like another computer's rows. The group header has a dot and says
  **Erik · connected**; the row is named by the sharer's own name for it
  (`display_title`, their rename — never the raw title), its ⇄ chip's
  tooltip gives the mode (*full* / *gated to its folder*), and its status
  reads like any row's. Rename, the IDE and every owner-only action are off
  (`peer_share`). When their link drops, the server stops listing the rows;
  the page keeps them for 60 s (`installPeerRowMemory`, which puts them back
  into the instances cache flagged `peer_offline`): the group reads
  **Erik · offline — reconnecting**, the rows are greyed and not clickable,
  and an open pane stays, its terminal retrying until the row is served
  again. A withdrawn session just leaves — never remembered, no error.
  **The pane** shows one thin line above the terminal: *Erik's session ·
  full join — you type as them* / *· gated to its folder*, or *Erik is
  offline — the terminal reconnects when they're back*; on one of **your**
  sessions a peer has open or selected (their `session_focus`, a terminal
  not needed) it says *Bob is here* — the names on the rail's pill, which
  follow works on as for a guest (a page opened later rebuilds a peer's
  pill from the event backlog, quietly). **Bell and toasts**
  (`peer.session_shared` / `peer.session_unshared`, replay-guarded, never
  a push): their share is a toast *Erik shared fix-login with you — click
  to open* (selects the row) and a bell row named by that row; your own
  share is a quiet bell row (*You shared fix-login with Bob (full)*); a
  withdrawal is a bell row (*Erik withdrew fix-login*); `peer.state`
  connected after an outage, while their rows were on your rail, toasts
  *Erik is back — your shared sessions are live*. **The phone** (`/m`)
  lists them after your own under *Erik · shared with you*, the mode on
  the sub-line, opened on the same `/api/instances/<row>/terminal`; the
  git bar, the Terminal and Diff tabs and the ⋯ sheet's verbs are hidden
  for them (a withdrawn one says *no longer shared*).
- **People** (screen key `peer`; was People; the Peer links screen, `/api/peer*`,
  `backend/peer`) — pair-coding with another MindFlock user. It leads with
  **Invite someone** (**Copy invite** copies a ready-to-send message with the
  `mfp1:`/`mfp2:` code) and **Join someone** (takes that whole message or just
  the code; Your computers' **Paste a code** box routes a peer code here too); doing
  either turns peer links on, no toggle first. The screen opens with one line
  (*one of you invites, the other joins*) and **Create invite** as the primary
  button; **Join someone** takes the paste (a cut-off code is caught before it
  is sent; a just-joined card scrolls into view and lights up). Each
  connection's card is three groups, the next step first — **Trust** leads
  until the safety number is confirmed, then **Share · Talk · Trust**:
  **Trust** is the **safety number** (*the same number on both screens means
  nobody is in between*) with **It matches** and **It doesn't match** (removes
  the connection and says to make a new invite and send it another way); a
  new number after a reconnect is called out (*New safety number after
  reconnecting — confirm it with <name> again*: an unconfirmed number the
  server announced with `peer.state` `sas_changed`, or one different from the
  number this browser last saw confirmed); *In the folder you share, they may* (✓ Saved on each change);
  and **Remove connection…** in red. **Share** holds the labelled share form
  (Folder · Branch · Agent; *Confirm the safety number before you share* and
  Share stays off until then), **Bring work home** (Your repo · As branch ·
  Export, its result next to the button: *Brought home as peer/Bea in api (3
  commits)*, *Nothing new to bring home yet*, or the server's one sentence why
  not — never *export failed: export failed:*), the joint task and the Mirror
  row. Share, Export, Mirror's **Enable** and **Reopen** stay off until **It
  matches**, saying *Confirm the safety number with <name> first* (the
  server's 409 says the same). A shared folder whose session was closed —
  peer links turned off, or Close — keeps its folder (`shared` and not
  `share_open`): the card says *Your shared session is closed — its folder is
  kept* with **Reopen** (`POST …/share/reopen`, the agent picker beside it; a
  refusal shows next to it). **Talk** is the conversation by person (*Bea*,
  *you*, *your agent* — never a session id) with its send box, **Watch their
  session** and **Their changes**; the shared-session viewer shows the same
  thread above its send box, and every message from them is a bell row (filed
  under **People**, its first line from `text_head`). The bell also says when
  they unlink you (*<name> unlinked — your shared folder is kept at <path>*,
  or just *<name> unlinked*) and when a re-pair brings a new number (*New
  safety number after reconnecting — confirm it with <name> again*). **Remove
  connection…** says *Their shared session is closed, not deleted; yours too
  unless you tick delete*. Turning **Connections to people** off in Advanced
  asks first when anyone would be disconnected (*Disconnect from Bea and Cy
  and pause 1 shared session?*, counting open shared sessions), then calls
  `POST /api/peer/disable`; the cards stay listed, greyed and inert, under
  *Connections to people are off* with **Turn on**. Advanced's status line
  says where the listener really is (`listen.bound`). In detail: **Share a folder** (any folder — typed or picked
  with **Browse…**, the New dialog's folder browser; a plain folder is shared
  as a snapshot — optional branch, the agent CLI — any sandbox-capable one;
  not aider) which starts the shared
  session `peer-<name>-<id>` in a sandboxed shallow clone under
  `~/.mindflock/peer/shares/`, **Export** (brings the shared work into your
  own repo as a `peer/…` branch; **Browse…** picks the repo), **Watch their
  session** (the shared-session viewer above), **Reconnect** (offline joiner
  only: *it usually comes back by itself; if not, paste a fresh invite*) and
  **Remove connection**.

  **Joint task** (one per connection; a done or cancelled one stays listed
  until the next proposal replaces it; `settings/screens/peer/JointTask.tsx`,
  `/api/peer/links/{id}/joint*`): two people, two repos, one feature. Once the
  safety number is checked and they're online, **Start a joint task** opens a
  form — what you're building together, your half (folder via **Browse…**,
  optional branch, agent) and a **starter contract** prefilled with four
  headings (*What we're building / Interfaces between the halves / Who owns
  what / Done means*) — and **Propose to <name>**. Your card then reads
  *Proposed to <name> — waiting for them to accept* (**Withdraw**); theirs
  shows the brief and the contract with **Accept with…** (their folder,
  branch, agent — their half starts at once) or **Decline**. When the other
  side is offline, a change says it *will sync when they reconnect*; if your
  half's session fails to start, its place says why. An active task
  shows the brief, both halves (**Open session** for yours, **Watch their
  session** for theirs), the **Contract** panel (rendered Markdown — React
  elements, never HTML — with its rev and who changed it; **Edit** saves a new
  rev to both sides and both folders' `CONTRACT.md`; each open proposal from
  an agent shows as the lines it adds and removes, the whole text folded, with
  **Accept** / **Reject** — agents never accept), the **Mirror** row
  (*Mirror their work into [repo] as peer/<name>* → **Enable**; on, it says
  when it last updated and **Disable**; a failed fetch shows *Last mirror
  failed: …*), the joint checklist when there is one (its verdict and each
  side's steps), **Done** and **Cancel…**. A done or cancelled task says so
  and offers **Start another joint task**. The Mirror row also shows on a link
  without an active task once they share or a mirror exists. The bell and a
  toast report a proposal (*<name> proposes a joint task — accept in People*),
  their accept / cancel, their agent's open contract proposal (your own
  agent's is a toast only: *review it in People*), and each mirror update or
  failure; a click opens People. *Advanced* holds every setting
  (`peer.*` in [configuration.md](configuration.md#peer-links-peer-settings-store-only):
  relay `auto` / `off` / `cloudflare` / `url`, listen and advertise
  addresses, display name, egress allow-list) and the off switch. The
  doctor checks the sandbox (bubblewrap on Linux, the built-in
  `sandbox-exec` on macOS) and can install `cloudflared`. Shared folders run
  on Linux and macOS. Design and protocol in [peer-link.md](peer-link.md).
- **Your phone** (screen key `mobile`; was Mobile) — getting this MindFlock
  onto your phone. The first card says, before anything else, *Your phone
  needs Tailscale, a free app, signed in to the same account as this
  computer.* and then what to do: *Do steps 1 to 3 below. Then MindFlock's
  code shows in step 4.*, or, once that code is on the screen, *Scan
  MindFlock's code in step 4 with the phone's camera*. No line says to scan
  a code while MindFlock's own code is not there. Then the steps, numbered
  in the order you do them, each with its own live ✓/✗: **1. Tailscale on
  this computer** (`GET /api/tailscale/health`: ✓ when running; installed but
  stopped says *Tailscale is installed but not running. Start it:* with the
  one command in a Copy box; not installed or signed out shows the Tailscale
  card with its install guidance and **Sign in**; under the row the card
  has no heading of its own, so the title is said once), **2. Tailscale on
  your phone** (*as <login>* when known, with *This QR gets the Tailscale
  app, not MindFlock*), **3. Your phone can reach this computer** (✗ while
  MindFlock answers only this computer, with **Let your phone reach this
  computer**), and, as its own card under them, **4. Scan MindFlock's
  code** — the QR and the `/m` URLs (`GET /api/mobile`; under a list
  with a plain `http://` link: *Voice needs an https link: a phone browser
  gives an http:// page no microphone* — neither recognizer can hear on
  it, and the phone page says so itself), drawn ONLY once
  1 and 3 are ✓, so there is never a QR that opens a URL that hangs. No
  backticked shell in the prose: Tailscale issue lines drop the clause that
  quotes their own fix (`plainIssueMessage`). **Let your phone reach this
  computer** asks once, right on this page (*Let your phone reach this
  computer?*, in plain words: no tailnet, no addresses), then makes the same
  one save as Your computers' **Make reachable**: Tailscale mode with the
  access gate on (`useMakeReachable`; it takes the restart the bind needs
  itself — `POST /api/settings` answers `{"restarting": true}`, the screen
  waits for the server to come back — and gives up after three attempts,
  leaving **Restart server to apply**, rather than restart-looping a server
  that isn't going to come up on the tailnet; the same check runs at every
  boot, so a server started in local mode while the setting says tailscale
  corrects itself). It shows no token: scanning signs the phone in, and
  typing the link by hand asks for the access token from Settings →
  Access & security. The tailnet URL here is also the natural paste target for
  *Tapping opens* on the [Notifications](#notifications-) screen — though pushes
  now carry it automatically, so that field is only needed to send taps
  somewhere else. One wrinkle is worth knowing before you blame the link: the
  URL is offered
  with `?token=…` baked in so a scan lands signed in, and MindFlock **strips that
  token** when saving it as an ntfy click URL (it would otherwise be stored on the
  ntfy server). A tap therefore only lands signed in if that device already holds
  the `mf_auth` cookie — i.e. you scanned the QR there once before. Otherwise it
  lands on the login prompt, which is the intended trade: one extra tap on a new
  device instead of this machine's token sitting on a third party's server.

  Under the four rows, **A sign-in for each phone**
  (`screens/PhonePairing.tsx`, `#mobile-pairing`; off by default, this
  computer only, never synced): on, and with sign-in on (Settings →
  Access & security), the QR in row 4 carries a one-time ticket instead of the access
  token. It signs in one phone, once, within 10 minutes, and row 4 says so;
  the screen fetches a fresh QR a minute before the ticket expires and
  whenever a phone pairs. The line under the switch says what is in force
  (*Off…*, *On, but sign-in is off on this computer…*, *On. 2 phones
  paired.*). The paired phones are listed with their name, when each was
  last seen (*moved from an old link* for one that came in on a `?token=`
  link) and **Rename** / **Sign out…** (asks once inline: *Sign out
  iPhone · Safari? Sign out / Keep*). Turning it off stops every paired
  phone's sign-in at once and keeps the list; turning it back on signs them
  in again. How it works: [web-api.md, "Paired phones"](web-api.md#paired-phones).

  **The iPhone app is not out**, so until an iPhone has paired from it (a
  phone of `kind: "app"` in `GET /api/mobile/phones`) nothing on the page
  speaks of it: the first card says *Open MindFlock in your phone's browser*
  with the line above, the sentence under the QR is
  *Scan this with your phone's camera. MindFlock opens in the phone's
  browser.*, and the **Notifications to the app** card is not drawn. With one
  paired, the app's sentence (*Scan this with your iPhone's camera or in the
  MindFlock app.*) and that card come back. The words, and the names of the
  controls they quote, are in one place (`screens/phoneWords.ts`).

  Below that one line, `#mobile-voice`, says *Voice has its own
  page: Settings → Voice* and links there (the old anchor still lands on it).

- **Voice** (screen key `voice`; also `mobile-voice`, `speech`,
  `microphone`; `components/settings/screens/Voice.tsx`) — talking to
  sessions out loud, from the desktop app's mic in the top bar and from the
  phone page. A **basic** screen, right after Your phone, so a fresh user
  finds it. Its settings are `voice.*`
  ([configuration.md](configuration.md#web-exposed-settings)); the screen
  re-reads `GET /api/voice` after every save. It is laid out like every
  other screen, from the shared Settings pieces only: one uppercase
  `.set-section-title` per concern, each field a stacked `.set-row` (label,
  control, hint under it — the same selects and inputs as General), the
  switch a standard `.set-switch-row`, and the installer and the Try-it
  buttons General's action rows (label and hint on the left, the button on
  the right, progress and results in the hint). Status lines carry Your
  phone's ✓ / ✗ glyph. `voice.css` keeps only the installer's progress bar
  and its cut-to-one-line log. In order:
  - The intro says what runs where: the desktop app's mic always uses this
    computer's engines, the phone page uses the phone's own unless told
    otherwise, and out of the box this computer uses its **built-in engine**
    (Windows' System.Speech — also from WSL — or macOS' Speech framework),
    so a fresh install talks with nothing to download.
  - **Recognition** and **Voice** (`#voice-engines`, where the mic and the
    phone page deep-link; two titled sections): each an **Engine** picker — *This computer (built
    in)* · *Your own model server (OpenAI-compatible)* · *Local models
    (faster-whisper / piper)*, built in first; a **Bring your own models**
    note above the pickers says that any server speaking the OpenAI shape
    (Voice Lab's cloned voices, Kokoro-FastAPI, openedai-speech, a local
    whisper server, or a hosted service) plugs in with just its URL, that a
    server on this computer or the network needs no API key, and that the
    Model / Voice name fields swap models; a saved `""` shows whichever engine the server
    resolved it to, the built-in one wherever it exists. The built-in engine
    needs nothing filled in except, for the voice, **Voice name** — a select
    of the system's voices (`system.voices`, the system default first, each
    voice once though macOS lists some twice, with a **Find a voice…** row;
    free text when it lists none). A host adds **URL** and **API key** (masked
    once saved, blank keeps it, **Clear** forgets it through
    `POST /api/voice/clear-key`) and **Model**; local models add a whisper
    size for recognition and a piper voice name. Under each block a
    readiness line from `GET /api/voice` (*Server recognition ready
    (system): Windows (from WSL) speech recognition (en-US): basic accuracy
    — install local models for better recognition.* / *Server voice ready
    (system): Windows (from WSL) voices: Microsoft David Desktop, Microsoft
    Zira Desktop.* / *Server voice not ready: …*): each line carries its own
    kind's detail (`stt_detail` / `tts_detail`), never the built-in
    engine's sentence about both; that sentence (`system.detail`) is the
    detail only when the kind has none, and on Linux (its *no built-in
    speech engine* why). The server's *local models not installed: Settings
    → Voice installs them* reads, on this screen, *— install them below*
    under Recognition and *— install them under Recognition* under Voice
    and in Try it. A server too old to report `system` says it has no
    built-in engine yet. A saved key's **Clear** sits in the key's hint
    line.
  - **The local-models installer** (`#voice-install`, under Recognition: a
    *Local models* action row, its status in the hint).
    Windows' built-in recognizer is the old desktop (SAPI) one —
    `system.stt_quality: "basic"` (macOS' is `"good"`), or a built-in
    readiness detail ending *basic accuracy — install local models for
    better recognition* — so while it is the engine picked, the block
    recommends *Windows' built-in recognizer is basic. Local models
    (faster-whisper) recognise far better and stay on this computer.* with
    an **Install local models (about 300 MB)** button. The same button
    sits by the readiness line whenever *Local models* is picked but not
    ready — for recognition or for the voice — on every platform. It `POST`s `/api/voice/install-local`
    (faster-whisper and piper into the server's own environment, then the
    whisper model — `voice.stt_model`, default `small` — and the piper
    voice), then polls `GET /api/voice/install-local` every 2 s while it is
    `running`: the button reads *Installing…*, and the hint shows the step,
    a `<progress>` (the server reports no percentage) and the install's
    last log line. *done* → *Installed — recognition now uses local models.* (the
    server switched `voice.stt_backend` to `local` itself; the screen
    re-reads the settings and `GET /api/voice`); *failed* → the error (a
    failed step's last output line, without uv's *Caused by:* lead-in), the
    next step it points at — a network error: *This computer couldn't reach
    the download servers: check that it is online (and any proxy or VPN),
    then try again.*; a full disk: *The disk is full: free about 300 MB,
    then try again.*; nothing more for any other — and **Try again**; a 409 → *Already installing* and that install is
    followed. Reopening the screen mid-install resumes following it. The
    button is gone once local models recognise, and on a server without the
    installer (its `GET` fails). A viewer who may not change the server
    (`configure_allowed: false` in `GET /api/voice`, or the POST's 403)
    gets it disabled with the reason.
  - **Live words** (`#voice-live-words`, under Recognition, only while the
    ready recognition streams — `server_ready.stt_stream`, i.e. local
    models): which engine types the words as you speak, from
    `GET /api/voice`'s `stream_label` — *Live words: Moonshine* or *Live
    words: Whisper base.en*. While Moonshine can't run on the server
    (`moonshine.available: false`) and `voice.stt_stream_model` would use
    it (blank or `moonshine`; a whisper size there is a choice, so no
    offer), the line becomes an action row (`#voice-moonshine`): *Moonshine
    types your words as you say them and has the text ready about 30 ms
    after you stop (whisper takes about a second). English only; long
    dictation is still polished by whisper.* with an **Install fast
    recognition (Moonshine, ~200 MB)** button (`#voice-moonshine-btn`). It
    `POST`s `/api/voice/install-local {"what": "moonshine"}` and is
    followed like the local-models install (the same poll, progress, last
    log line, 409 and 403 handling — the one installer runs one install at
    a time, and each row shows only its own, by the status's `what`).
    *done* → *Installed — live words now use Moonshine.* and the screen
    re-reads `GET /api/voice`, so the line reads *Live words: Moonshine*;
    *failed* → the error and its next step (as the local-models install's,
    at about 200 MB for a full disk), then *Live words keep using whisper
    meanwhile.* with **Try again** (no pointer to `mindflock doctor`: its
    *Fast recognition* row's fix is this button). The progress bar is
    named *Installing fast recognition*. An older server (no
    `moonshine` in `GET /api/voice`) gets no offer.
  - **On the phone page** (`#voice-phone`): *The desktop app always uses
    this computer.* under the title, then where recognition and the voice
    run for the phone (`voice.stt` / `voice.tts`: *The phone* · *This
    computer*), two rows.
  - **This computer's mic** (the top-bar mic's own choices, per browser,
    `cs_voice_desktop` — the same as its popover, each following the other
    through `mindflock:voice-prefs`): **Read replies aloud** as three radios —
    *Off* (the default), *Replies to what I said by voice*, *Everything,
    every session* (an older saved switch loads as *Off* / *Replies to what
    I said by voice*) — with the name-first and one-at-a-time rules under it;
    **Push to talk** (*Click to talk* · *Hold to talk*); and the **Listen
    for “MindFlock”** switch (the current wake word) (`#voice-wake`, pref `wake`, off by default;
    see [the wake word](#voice-input)), with its hint that the mic stays
    open and the browser's mic light stays on, and — when standby has
    stopped — why (*server recognition isn't ready*, *the microphone was
    refused*).
  - **Voice words** (`#voice-words`): the words that send, stop and start
    over, and the wake word — [Voice words](#voice-words).
  - **Say it as** (`#voice-pronounce`, a sub-block right after the words):
    words the voice gets wrong, respelled — [Say it as](#say-it-as).
  - **Permission dialogs**: the **Approve dialogs by voice** switch (*A
    spoken yes or no answers a permission dialog after its command is read
    aloud. 'Always' is only accepted when you say the word.*).
  - **Try it** (`#voice-try`), one action row per button: **Say a test sentence** (`POST /api/voice/speak` *This is
    MindFlock speaking.*, played through an AudioContext made in the click;
    then *Spoke with system in 240 ms.* or the error) and **Try recognition**
    (asks for the microphone, records three seconds as WAV with a countdown
    on the button — `lib/wavRecorder.ts` — and sends it to
    `POST /api/voice/transcribe`; then *Heard: “…” (system, 412 ms)*, *Heard
    nothing…* or the error; a refused microphone gets a plain sentence).
    Each row's hint says what its button does, its last result, or — with
    the button disabled — why, until the server has that engine ready (or
    while the browser cannot record).
  - **Privacy**: the built-in engines (Windows' and Apple's on-device
    speech) and local models keep audio on this computer, a host receives
    what you send it; the phone's own recognition sends audio to Google on
    Android and to Apple on iOS when no on-device model exists; DuckDuckGo,
    Firefox and in-app (WebView) browsers have no speech recognition service
    of their own — their recognizer fails every start with *not-allowed*
    whatever the microphone permission says, which the page used to report
    as a refused microphone; it now says so, and when the server has
    recognition ready it switches this page to it on the spot; on iPhone,
    voice needs a Safari tab (the home-screen icon cannot hear you), which
    recognition on this computer fixes.

  The server routes and backends are described in
  [web-api.md](web-api.md#voice-talking-to-a-session-from-the-phone). See
  [Voice: talking to a session](#voice-talking-to-a-session).

- **Your computers → One link for all computers** (`general.shared_link`; moved
  here from Mobile) gives the phone a URL
  that names no machine: `https://<name>.<tailnet>.ts.net/m`, answered by
  whichever of your machines is running MindFlock. It is a
  [Tailscale Service](https://tailscale.com/kb/1552/tailscale-services): every
  computer that turns the switch on with the same **Name** (default
  `mindflock`) runs `tailscale serve --service=svc:<name> --https=443
  http://127.0.0.1:<port>`, and Tailscale routes the phone to an available
  host. Saving applies it at once (no restart), the server re-advertises at
  every boot, and a clean shutdown runs `tailscale serve clear` so a machine
  that is on but not running MindFlock stops drawing the traffic. A server
  that crashes stays advertised until it next starts. Once it is up, the QR,
  the startup banner and the ntfy push all hand out the shared URL instead of
  this computer's own, which stays listed as **This computer**. It works in local
  mode too, because `tailscale serve` fronts 127.0.0.1 and the auth
  middleware accepts the service hostname as one of this server's names.

  **Setup checklist.** While the switch is on, the screen shows a numbered
  checklist, one step per thing a host needs. Each step is marked ✓ (passes),
  ✗ (needs fixing) or **?** (this computer can't tell), with a one-line reason
  and the exact fix. A step that passes folds its fix under *Show how*.
  Everything is read from `tailscale status --json` and `tailscale serve
  status --json`:

  1. **Tailscale serve access**: whether `tailscale serve` accepted the
     config. A refusal shows `sudo tailscale set --operator=$USER` with a
     Copy button.
  2. **Tag this device**: names the exact machine to tag in the admin
     console's Machines page, by MagicDNS name and Tailscale IP, then says
     to **Disable key expiry** there too: tagging a device after it signed
     in keeps its key expiry, and when it expires the device silently drops
     off the link. When
     Tailscale de-duplicated the name (`box` → `box-1`, because another device
     already has `box`), the step says so, since that is the entry people
     look for and don't find.
  3. **Define the service**: `svc:<name>` with port `tcp:443` on the
     Services page. ✓ once this computer can see it (its `services/<name>`
     capability or the service's MagicDNS record). Otherwise **?**, because
     a device that hasn't advertised isn't told.
  4. **Approve hosts automatically**: one policy block with one Copy
     button, prefilled with this computer's own tag, the service name and this
     server's port: `tagOwners`, `autoApprovers.services`, `grants` and a
     `tests` stanza. The grants open MindFlock to its owner only, never to
     everyone on a shared tailnet: `autogroup:member` → `autogroup:self` on
     the port (your untagged devices to each other), the tag ↔ the tag on
     the port and 443, your Tailscale login ↔ the tag (port and 443 in,
     the port out), and your login → `svc:<name>` on 443 — what a custom
     policy such as `autogroup:self` otherwise blocks silently. The login is
     this computer's, or on a tagged device the tailnet's one untagged-device
     owner; when it can't tell (or the caller may not see it) the block
     names `YOUR-TAILSCALE-LOGIN@example.com` under a `// REPLACE` comment. A
     policy file can't hold a key twice, so the block says, in comments,
     to paste it whole only when none of those keys exist yet and otherwise
     move the lines inside each into the existing key. The policy itself
     can't be read from a node, so this step is **?** until approval shows
     it worked.
  5. **Approved as a host**: only the node's `service-host` capability
     counts, together with the service's VIPs appearing in its `AllowedIPs`.
     `services/<name>` is present while the advertisement is still
     *pending*, so it is **not** approval. An older build read it as
     approval and showed ✓ while the phone timed out. When the capability
     map can't be read, the step says unknown and never shows ✓.
  6. **Test from your phone**: the QR and the shared URL. Only the phone can
     confirm this step.

  **Re-check** (`POST /api/mobile/shared/recheck`) re-reads all of this and
  re-applies what drifted. While the link is on, the server also re-checks
  every 60 seconds, and the screen refreshes at the same pace. A re-apply
  happens when the live serve config no longer carries the service (cleared
  behind MindFlock's back), when the port changed, when this computer's tags
  changed since the last apply, or when the last attempt failed. Tags matter
  because Tailscale's auto-approver only looks at an advertisement when it is
  made: one made before the device was tagged stays pending until it is made
  again. Re-check and re-saving the same name also re-advertise a tagged host
  that still isn't approved. An approved, live host is left alone. The other
  computers that report the same link in their discovery hello are listed
  under the checklist. **Sign-in carries across:** each
  computer keeps its own token, so the shared QR carries this computer's token
  plus every paired computer's (`?token=a&token=b`). The browser keeps a
  cookie per token (`mf_auth_<hash>` beside `mf_auth`), and each server
  accepts the request if any of them is its own token. One scan therefore
  signs the phone in on whichever computer answers. A computer you have not
  paired with shows its login page once. Notification deep links name their
  session `<device>::<title>`, the way every other computer lists it. `/m`
  strips its own computer prefix back off, which it learns from the public
  `/api/remote/hello`.
- **Security** — only the access token and the gate now, and a pointer
  (*Trusting your own computers lives in Your computers*). **Require access
  token**: *Auto — only when exposed beyond localhost (default)*, *Always on*
  or *Always off* (asked first on an inline row). Its help says what each
  does to open pages: *Always* asks every browser for the token, this one
  too (copy it first); a phone that scanned the QR stays signed in.
  **This computer's access token**: **Show** / **Hide**, **Copy** and a
  **Make a new token…** button (`POST /api/settings/auth-token/rotate`) for compromise recovery: it
  mints a new token and invalidates every issued cookie, QR code, and paired
  computer at once. The browser you regenerate from stays signed in (its cookie
  is re-issued). Unavailable (409) when `MINDFLOCK_AUTH_TOKEN` pins the token —
  change the env var instead.
  **Trusted Tailscale accounts** (now under Your computers → Advanced) lists one checkbox per Tailscale login
  that owns an untagged device on the tailnet
  (`GET /api/settings/tailnet-trust`). A ticked login's own phones and
  laptops open this computer with no token (`general.tailnet_trusted_logins`,
  empty = off). Tagged devices and devices shared in from other accounts
  still sign in. Shared-link requests (through `tailscale serve`) are trusted
  on Linux and macOS hosts, where the server can prove the proxy is Tailscale's
  own; on other systems the hint notes they still ask for the token. A ticked login that no longer
  owns a device stays listed so it can be unticked. **(this computer's
  owner)** marks this node's own login (shown only when this node is
  untagged). With Tailscale stopped and nothing trusted, the row reads
  *Tailscale isn't running on this computer.* A new token does not
  sign out trusted accounts: untick the login to revoke them.
- **Remote computers** — when `general.remote_control` is on (Your computers →
  Advanced → **Allow remote control**), other MindFlock
  servers on your tailnet appear as sidebar computer groups
  (sessions namespaced `<device>::<title>`); pair/unpair via
  `/api/devices/{device}/connect|disconnect`. A MindFlock that can join your
  computers reads "Not one of your computers yet" under its group with **Add to
  my computers…** (Settings → Your computers, its row highlighted — joining turns
  remote control on, no token to paste); pasting an access token
  (**Connect…**) is left for one too old to join, and lives in Your computers →
  Advanced → **Pair by pasted token**, which **Connect…** opens with that
  computer preselected. A remote session's pane head
  carries its computer's name as a small tag. New Session gains a **Runs on**
  picker once another computer is connected: the folder suggestions, Browse…,
  the agent list and the create all answer from the chosen computer, and the
  session lands in that computer's group. Accounts and Auto-split stay with this
  computer (each computer signs in with its own logins); a batch from Incoming work
  always starts here. With a single computer there is no picker and no tag.
- **Session templates** — save a New-session dialog configuration under a name
  and refill it later (templates addon, `/api/templates`, synced between
  computers). A template only ever *starts* a session — CLI, repo, workspace
  and an opening prompt; New's **Templates** strip lists them on both pages
  (▶ runs one, ⏰ schedules it) and its **Open Schedule…** (or the top bar's
  **Schedule**, `Alt+S`) opens [Schedule](#incoming).
  A template's **Run now** (its card, its ▶ in New, or the palette's **Run now: …**)
  starts a fresh session from it with the prompt already sent, and an
  optional schedule (every day / weekdays at a time, once on a date, or a
  cron) starts one on its own.
  A template can carry a fast-track, so a scheduled one can end in a PR.
  Saved prompts are the templates that hold only a prompt — one list. To
  paste text into a session that is already running, use the
  [Prompts bar](#saved-prompts).
- **System logs** — under the log, the folded **First-start report**: what
  the first `mindflock serve` printed (`report` on `GET /api/setup`; moved
  here from the Setup checklist).
- **System logs** — a grid pane tailing the server log (`GET /api/logs`,
  3 s poll).
- **Terminal scroll speed (desktop)** — ⅓–3 lines per wheel notch, in thirds,
  applied live. The phone has its own (⋯ → Scroll speed on `/m`; see
  [Mobile UI](#mobile-ui-m)).
- **Appearance** — **Mode** (*Dark* / *Light*: the same value as the top
  bar's 🌙, held in the UI store and set through `lib/theme.ts`, synced as the
  `theme` pref; until anyone chooses, a new install opens dark, while a
  browser that used MindFlock before 1.0 keeps following the OS colour scheme
  — `cs_theme_default`, set once by the pre-paint script), then theme sets (surface: backgrounds/panels/borders/text) and
  accent presets, mixable freely; every set ships its own light-mode palette so
  Mode works inside any theme. One bird per set, painted the way the bird
  is: most are **multi-color**, giving the top bar, the sidebar and the window a
  hue each — Scarlet Macaw is a cobalt bar over an emerald sidebar over a scarlet
  window; Goldfinch is brilliant lemon over a black cap. Swallow (the default),
  Raven and Heron are the quiet single-neutral ones. Multi-color sets steer the
  `--topbar-*` / `--sidebar-*` region tokens, which
  `frontend/src/styles/regions.css` rebinds onto each region so the controls
  inside it follow along with no per-component CSS; top-bar icons are monochrome
  `currentColor` SVGs so they survive a bright bar (an emoji 🌙/🔔 would not).
  Accent keys are shared with the surface of the same name where one exists.
  `tests/unit/test_appearance_accent.py` asserts a contrast floor for every
  region of every set, so a louder repaint can't strand the text.
  The palettes live in `theme.css`
  (shared with the mobile page, which renders their window palette only); the
  choice persists server-side
  (`ui.surface` / `ui.accent` via `/api/settings`) so desktop and `/m` match,
  with `localStorage` (`cs_surface` / `cs_accent`) as a pre-paint cache.
- **Appearance → Birds in the Overview** (`mf_sky_flock`, **off by default**,
  browser-local, not synced) — flies the ambient flock behind the Overview. Off
  keeps the weather (clouds, the night tint) and the birds on your chains. The
  old `mf_sky_birds` key is ignored, so the flock starts off once for everyone
  after the release that made it opt-in; turn it back on per device and per
  browser (the desktop app and a browser tab are separate).

Theme (dark/light), sidebar visibility, view mode, pane order/layout, diff mode,
last-used tab, and saved prompts are persisted in `localStorage` (`cs_*` /
`mindflock.*` keys).

### Themes (Settings → Appearance)

A look is three independent choices: **Mode** (dark / light, also the moon in
the top bar), a **Theme** (the surface set — `html[data-surface]`) and an
**Accent** (`html[data-accent]`). The palettes live in
`backend/web/static/theme.css`, shared with the phone page (which is dark only
and paints the window palette, ignoring the region hues); the defaults —
Swallow and Violetear — are `styles/tokens.css`. The choice is saved as
`ui.surface` / `ui.accent` (every computer) and cached in `cs_surface` /
`cs_accent` for the pre-paint `<head>` script.

**The sets.** Six quiet ones, a single neutral throughout: **Swallow**
(default), **Raven** (true black), **Heron** (graphite), **Owl** (low glare —
a dusk-grey page and text a step down from white, for long evenings), **Wren**
(warm paper — cream pages and brown-black ink by day, sepia by night) and
**Magpie** (high contrast — pure black/white, secondary text ≥ 9:1, borders
you can see). Then nineteen birds, round the colour wheel: Cardinal, Scarlet
Macaw, Golden Pheasant, Oriole, Rainbow Lorikeet, Lilac-breasted Roller,
Goldfinch, Toco Toucan, Quetzal, Green Jay, Gouldian Finch, Mallard,
Kingfisher, Peacock, Bluejay, Indigo Bunting, Violetear, Mandarin Duck,
Flamingo. A bird paints its top bar and sidebar with region tokens
(`--topbar-*`, `--sidebar-*`; `styles/regions.css` rebinds `--panel` & co. on
each region).

**Readability first.** The birds used to wear full plumage — lemon and amber
top bars, a yellow or orange sidebar, saturated hairlines round every pane —
and only Bluejay and the standard look were comfortable. Every coloured set is
now built on one OKLCH lightness ladder (Bluejay's): a dark, low-chroma window
(L .19–.27) and a near-black sidebar; by day a near-white window with a faint
tint. The bird's colour lives in the **top bar** — a mid-dark band with
near-white text, the same in both modes, or for the yellow birds (Goldfinch,
Toucan, Pheasant) a quiet bar with one bright hairline under it — and in the
hairlines, the accent and the tint. Never in a large bright surface.

**The numbers are a test.** `src/__tests__/themeContrast.test.ts` resolves
every set × mode × accent the way the browser cascades it
(`__tests__/themePalette.ts` replays tokens.css + theme.css and resolves
`var()` / `color-mix()`), and holds:

- text ≥ 7:1 and secondary text ≥ 4.5:1 on every surface it sits on (the
  window's three, the sidebar's two; the top bar's text ≥ 4.5:1);
- the session-state tones ≥ 3:1 on every window and sidebar surface, their
  chip ink ≥ 4.5:1, and working / needs-you / waiting / failed / idle at least
  ΔE 12 apart; the status inks (`--green`, `--red`, `--gold`, the Overview's
  `--fl-ink-*`) ≥ 4.5:1 as text;
- each accent ≥ 3:1 as a ring on `--bg` / `--panel`, its button text
  (`--accent-ink`) ≥ 4.5:1, and its text twin (`--accent-deep` by day, the
  Overview's `--fl-ink-accent`) ≥ 4.5:1;
- the terminal: foreground ≥ 7:1 and every ANSI colour ≥ 4.5:1 on the set's
  terminal background — `lib/termPalette.ts` holds a dark and a light palette
  (xterm's own yellow was 1.3:1 on a light canvas; the phone's `mobile.js`
  carries the dark copy, pinned by a test);
- calm: dark large surfaces (`--bg`, `--panel`, `--sidebar-bg`, `--term-bg`)
  L ≤ 0.30 and chroma ≤ 0.09, light ones L ≥ 0.90 and chroma ≤ 0.03; a dark
  top bar no lighter than L 0.60 (a light-mode bar is that band or a pale
  strip), and no dark-mode hairline above L 0.72.

A new set has to pass it; a failure names the look, the pair and both hexes.

**Ink follows the fill.** Text on an accent fill (a primary button, the active
tab) is `var(--accent-ink)` — white on the deep accents, near-black on the
bright ones (Goldfinch, Oriole, Quetzal, Pheasant, Heron), where white was
1.4–2.5:1. The same goes for `--red-ink` / `--green-ink` on a failure badge or a
merged chip. A test refuses a fixed `#fff` over any of those fills. The
light-mode accent blocks deepen an accent that would vanish as a ring on a
white page.

**The swatch is the theme.** Each surface swatch is a tiny window
(`ThemePreview`: top bar, sidebar with the working / needs-you / failed /
waiting dots, and the set's page with a card on it — the card in the set's
panel colour and border — holding a line of text, a line of secondary text
and an accent button). It
names no colours: the element carries `class="theme-preview"`,
`data-surface` and `data-mode`, which tokens.css and every theme.css block also
match, so it is painted by the real palette in the current mode, wearing the
current accent. The page around the card (`--bg`) and the card's own fill and
edge are what tell the quiet light sets apart — Owl's grey card, Wren's
cream, Magpie's hard edge — and each quiet set has a name and one descriptor
under it, never a parenthesis as well (`SURFACE_NOTES`: *Default blue-grey*,
*Pure black ink*, *Neutral silver*, *Low glare, no white*, *Warm cream
paper*, *High contrast*). The Mode hint names the ways that still switch it,
**Ctrl+Shift+L** and **More** in the top bar (the top bar's theme button is
gone). An accent swatch's dot names its own accent
(`data-accent-preview`). A preset key is never retired outright — a stored
name must keep resolving, so an old key stays as an extra selector on the
block that replaced it.

## Token / cost usage

Each pane's usage trigger opens a per-session popup (input/output/cache tokens,
context-window fill, estimated cost, model); the sidebar readout aggregates
across sessions with a period selector (session / day / week / month / year,
backed by `/api/usage`). Figures come from Claude Code transcripts and a daily
pricing feed — rough estimates for awareness, not billing.

On a subscription plan the readout leads with the plan window: "Claude usage:
94% left · resets 3h 15m" for a plan with a 5-hour window, or — for a plan
with only a weekly limit (`window_kind: "weekly"`) — "Claude usage: 65% left this
week · resets Tue 9:00 AM", with no 5-hour countdown anywhere. A plan with both shows
the session window first and the weekly cap under it. When the live reading is
being served from the shared cache through a rate-limit backoff, the popover's
**Numbers from** row ("12 min ago") and the readout's tooltip ("as of 12 min
ago") say how old it is.

The tables (the bottom bar's Usage › **Usage history**, short; this full form
was the top-bar gauge's popover) speak plain words
(2026-12-15): tabs **All agents** and one per agent; spans **Open now** (the
sessions open now), **24 hours**, **7 days**, **30 days**, **12 months**; rows
**Cost at API prices** (a plan) or **Estimated cost**, **Tokens sent**, **Tokens
written**, **Re-read from cache**, **Saved to cache**; a plan's **5-hour limit
used**, **5 hours start over**, **Weekly limit used**, **Extra usage you pay
for**; "(estimate)" where the % is worked out from your budget in Settings, not
read from the plan's own meter. The note under a plan says the dollars are not a
bill and what happens at 100%: the agent stops until the limit starts over, or,
with extra usage on, keeps going and you pay for it. A per-session popup uses the
same row names.

Under the numbers (this machine's only), a **Scheduled jobs** table
(`ScheduledJobs.tsx`, `GET /api/job-usage` when the popover opens) lists each
template or saved route that starts by itself: **Runs** (*7 a week*, *about 1
a month*, *paused*, *once*), **Per run** (the average share of the weekly
limit one run uses, or *no runs yet*) and **A week** (runs a week × that
average: what the job eats of a week at its current schedule).

The Tools fold's extension buttons say what they open in plain words:
**Database → Browse**, **Usage → Pacing**, **Workflow → Where time goes**
(they read *Explorer*, *Optimizer* and *Bottlenecks* until the workspace
sweep; the palette's commands keep their names, *Usage: Optimizer* and so on).

The **Usage** bar (the built-in Usage Optimizer extension, button **Pacing**) goes a step
further for subscription plans: a capacity score (how much of the plan
windows you could have filled you actually did), the live window and weekly
cap with a pace reading and the time the limit would land, advice (cheaper
model while you are draining hot at the keyboard; queue work when a window
is about to reset half-empty or unattended hours sat idle), and charts of
window fill, uptime (working / idle / locked out) and attended vs.
unattended time. See [extensions.md](extensions.md#worked-example-2-the-usage-optimizer).

The **Workflow** bar (the built-in Workflow Optimizer extension, button
**Where time goes**) breaks every ticket's time down from first work to the PR:
the median (and active) time to PR and to merge, a stacked bar of where that
time went — agent working, waiting on your answer, your turn, idle while you
were away, setup, pre-commit hooks, recovering from failed hooks, committed
not pushed, pushed no PR, PR open, usage limit — grouped by who held the
work, the bottlenecks ranked with what to change, a per-phase table (median
and p90 per item, until or after the PR), a weekly trend, and every work item
with its own timeline. It records from the moment it is installed. Your own
time (waiting on your answer, your turn, idle while you were away) is left
out by default — every number is computed as if you answered instantly, so
the ranking is about the agent, tooling, handoffs, limits and review (PR
open, waiting on reviewers, still counts); the **Include my time** switch in
its toolbar counts it again. See
[extensions.md](extensions.md#worked-example-3-the-workflow-optimizer).

Its **Sent back** card, under the headline numbers, says how often you sent
an agent's finished work back against how often you took it: this week's
share with its counts ("3 of 14 sent back (21%)"), last week's, eight weekly
bars, the repos most sent back, and your own words when you sent work back.
Sent back is Ready to check's **Send back**, a Verify you answered **Not
verified…**, or your Fail on a Verify step; taken is **Looks good**, a
Verify you confirmed (on its own or on a route's Verify stop), or a merged
PR — counted once per round of work, so Looks good and the merge it leads to
are one. Below five judged in a week it shows the counts without a
percentage and draws no trend. When the share rose since last week on enough
work, one line says so: tighten the checks (Verify steps, tests) before
handing agents bigger jobs. A route retrying a failed check, failed hooks and
CI failures don't count — you didn't send anything back.

## Voice input

Every voice word named in this section — "over", "over and out",
"disregard", "scratch that", "stop recording", "stop talking", "MindFlock" — is the
**default**: each can be changed in [Settings → Voice → Voice
words](#voice-words), and the mic, its hints and the Voice tour then use the
new ones. Each is also heard the way the recogniser tends to write it (*ova*,
*over an out*, *dis regard*, *mind lock*), and a word you add a letter off
(*rodger* for "roger") — at the end of a phrase only, never mid-sentence
([Voice words](#voice-words), *Heard a little off*).

The mic in the top bar, beside the bell, talks to the **focused session** and
types as you speak: click (or hold) to talk, and each recognised phrase lands
in the session's input field at once — word by word while you speak when the
server's recogniser streams. A phrase ending in "over" stops and sends the
words (Enter, after the server's dialog checks), one ending in "disregard"
takes back what was typed and keeps listening, one ending in "scratch that"
drops just that phrase — said alone it takes back the last
phrase typed and not yet sent — and Esc takes it all back and stops;
"stop recording" (or "mic off"; "that's all" said on its own) stops at any point, never typed,
and leaves the words in the field unsent — as letting go of push to talk does.
"Submit" is an ordinary word here (only Claude's question prompt's review step
takes it, through the router). A click keeps listening across messages until
"over and out"; each action is confirmed out loud (*Sent.*, *Cleared.*). The Talk hotkey (default
Ctrl+T, Alt+Space in a browser tab) works like the button from anywhere. Nothing is typed into a
session showing a dialog — a lone "yes", "no", "always" or a number answers it
instead (pressed only with *Approve dialogs by voice* on), and answers a
question the session asked as a prompt. A dictation's first phrase is offered
to the voice router first ("switch to …", "focus three", "next session", "new
session …", "what needs me", "what sessions do I have", "session three yes",
and questions about MindFlock itself — "how does the fence work?" — which are
answered out loud from the docs, *Read replies aloud* or not, and kept for
"say that again"),
and the reply is read aloud only while *Read replies aloud* says so (right-click
the mic, or Settings → Voice → This computer's mic): **Off** (the default),
**Replies to what I said by voice** (a draft this mic submitted asks the
session for a `Say:` line, read once when that turn ends), or **Everything,
every session** — every finished turn that carries a `Say:` line or a digest
(`session.turn_ended` / `activity_changed new="idle"` `data.say`) is read
once, deduplicated across the two events, and this app's typed sends (the ask
card's answer box, the Team run composer) carry `say: true` too. A reply says
where it is from first — *"In vc-frontend, on fix the build: Pushed the
fix."* (`In <name>, on <its task headline>:`, or `In <name>:` when the row
has no headline) — when its session is not the focused one when it is read,
or is one you have not heard from (been read a reply, sent a draft to, or
focused) in the last ten minutes; the session you are on and talking to is
spoken bare. **Only news is read by itself**: a turn is read only when it
ended (the event's stamp, less `turn_ended`'s `idle_for`) after the listener
could have heard it — after this page opened or *Read replies aloud* was
turned on, after they last focused that session — and no more than ten
minutes ago; a reply to a draft this mic sent is always news.
`isNews` / `contextLead` / `HeardClock` in `lib/voiceDesktop.ts` hold the
rules (the twin of the phone's). Everything
the desktop says — replies, ask read-outs, the router's answers — goes
through **one queue, one line at a time** (`SpeechQueue`): never two over each
other, never the browser's voice and the server's at once; a burst from
several sessions plays in arrival order; nothing new starts while the mic
listens (it waits, then goes on); a line more than 60 s old when its turn
comes is dropped (logged to the console, not said); "repeat" says the last
line again. **Speech by sentence**: with the server's voice each line is
split into sentences (at `.` `?` `!` `;` — never inside "3.5", after "e.g.",
"U.S." or "Dr."; one under 12 characters joins the next, one over 180 is cut
at a comma; `speechSentences`), and `POST /api/voice/speak` is asked for the
first one at once: it plays the moment it is back while the next request is
being made — one request in flight, never more — and each is scheduled to
start the instant the one before ends, so a slow voice starts speaking after
one sentence's synthesis, not the whole line's. The requests after the first
pack short sentences together (`speechRequests`: to at least ~2.7 s of
speech, ~40 characters, and at most 1.5× the request before, so each is
back before the one before has finished playing; a long sentence stays a
request of its own) — measured against Voice Lab, a request costs
max(1.4 s, 0.52 × its audio), so a short sentence alone pays the floor for a
fraction of the sound and a gap before each. The line counts as being said (*Speaking…*) from the first request to
the last sentence's end; Stop talking, Esc or the mic opening stop the
sentence playing, abort the one being made and drop the rest. A sentence the
server can't say hands the rest of the line to the browser's voice in one
go. **Barge in** any time: pressing the mic (or the Talk hotkey, or
the ask card's mic) while a line is being read cuts it **before** the mic
opens — that line is over, never resumed, and when you are answering the ask
being read the rest of its read-out is dropped too — and the server's
recogniser skips the first 150 ms of audio (the app's own voice dying away;
`BARGE_SKIP_MS`), so it never hears itself. **"Stop talking"** — or "be
quiet", "quiet", "shut up", "stop reading", "enough", "okay stop", said as a
whole phrase (the router's kind `hush`, matched locally too) — silences
everything queued, every session, never typed; the mic keeps listening if it
was, and the pill says *Quiet.* for a second. **Esc** while something is
being read (and no dialog or popover is taking Esc) does the same, and the
mic's options show a **Stop talking** button while it speaks. Switching
*Read replies aloud* to **Everything** also turns on the server's say-all
marker (`POST /api/voice/say-all {on: true}`, off again when switched away;
`GET /api/voice` `say_all`), so a prompt typed straight into a terminal asks
for a `Say:` line too; on load the pref wins once if the two disagree, and a
device that may not change it (403) says so once and keeps the pref. With either choice a dialog or a question in a reply to what you
said is read out and, once the queue is quiet, the mic listens 12 s for the
answer. Only the focused session's dialog is read out (the ask window that
read any session's is gone, w138) — see [The mic](#layout) in the top bar section. Words said while a text box has focus are typed there instead and
never sent ("over" just stops there). In the desktop app the words and the voice go through the
server's engines whenever one is ready (Settings → Voice) — the app's own Web
Speech can't recognise — and in a browser tab through the browser's unless
Settings say *server*; the server's recogniser is sent each phrase as a 16 kHz
WAV clip, resampled without aliasing — or, when it streams (the local whisper
engine), short chunks while you speak, so the words appear as you say them
and may be corrected (see *Words as you speak* below). The phone page's mic is the hands-free
version of the same conversation, with spoken replies on by default — see
[Voice: talking to a session](#voice-talking-to-a-session) under the Mobile UI.

The mic starts without a wait: the microphone is opened as soon as talking is
likely — the mic's options opening, the button going down — and kept open
90 s after a dictation (`KEEP_STREAM_MS` in `lib/voiceMic.ts`), so the next
press records at once; the browser's "mic in use" light stays on for that
grace, and it is given back at once when the page has been hidden 10 s or you
say "mic off". The server's stream opens while the mic gets ready, so the
first chunk goes the moment you speak (the quiet before it is never sent).
While it listens the mic is **still**: a red icon inside a thin red ring, and the only thing your voice changes is that ring's
opacity, in three steps — quiet, hearing you, loud — read off the level
smoothed with a fast attack and a slow release (120 ms up, 400 ms down:
a word's first syllable moves it, its gaps don't) and eased over 150 ms
(`levelStep` in `lib/voiceMic.ts`, written as `--mic-step` only when the
step changes): no pulse, no growing halo, no size change. The caption says
*Listening…* from the press (nothing waits on the microphone to say so) and
*Hearing you…* from the first loud block. A reply being read shows a small
still accent dot on the mic, standby a small grey one.

**The pill.** The only voice words on the top bar are a small pill under the
mic (`micPill`, `#mic-pill`, an `aria-live` status): *Getting ready…* while
the server's recognition is not answering yet (below), *Listening…* while the
mic is open, *Speaking…* while a line is read, *Quiet.* for a second after
"stop talking", and nothing otherwise. It never shows what you said, what is
being typed or what is being read — those are in the terminal — and no box
appears on its own while the app listens or speaks. Errors and notices (*Click
a session first*, *Sent to Login fix.*) are the mic's tooltip.

**The words follow the focus.** A listen that types into "the focused
session" (not one into a text box, not the assistant's) moves when the focus
does — a click on another pane, a keyboard switch: the top bar's focus
subscription calls `LiveDictation.follow()`. What is already typed stays in
the first session's field, unsent; a phrase under way is ended
(`endPhrase`) and finishes there, its final correcting that field; from
then on the words go to where the next message goes (`retarget`: the
focused session), and the caption says *Now typing into <name>*. A
recognizer that cannot end a phrase on request moves at the phrase's own
end, or after `FOLLOW_WAIT_MS` (2.5 s). A spoken "switch to …" already
moved the target, so it adds no caption. One `voice trace: {"event":
"follow", from, to}` line per move.

**Red means talk.** When speech is recognised by the server's local models, a
press, a hold or the wake word first asks the server to make recognition
answerable (`POST /api/voice/ready`, `lib/voiceDesktop.ts` `makeSttReady`:
the models loaded and a short real pass through each). An answer within a
quarter of a second (`READY_QUICK_MS`) shows nothing and the mic goes red at
once. A slower one — after a restart, a while idle, or on a machine short of
memory, where loaded models are swapped out — holds the mic **off red**: a
faint dashed grey ring (`.mic-ring.readying`), the pill *Getting ready…* and
the caption *Getting ready — wait for the red mic*, until the server says
ready; then the ring turns red and the caption is the listen's own. The wait
is never counted as silence (the idle stop and a hands-free answer's time-out
start over). Letting go of a held mic, or clicking to stop, during the wait
ends with *Recognition was still getting ready — try again in a moment*; a
server that cannot get ready ends the listen with *Recognition is not ready:
<why>*. The recorder runs from the press as before, so the wait changes what
the mic shows, not what it records. Each wait is one `voice trace: {"event":
"ready", ok, hot, ms}` line in the server log.

**Commands for reading and moving around** (the router's newer answers,
`lib/voiceDesktop.ts` `runVoiceCommand`; none of them is ever spoken back —
your own action gets a short caption under the mic and the usual chime, never
an echo):

- **Scroll** — "scroll up", "scroll down", "page down", "scroll to the
  top / bottom", then "more" / "keep going" for the same again: the server
  scrolls the focused session's pane itself (tmux copy-mode) and answers
  `{"kind": "scroll", "dir", "amount", "count", "title", "ok"}`; the caption
  says *Scrolled up*, *Scrolled down ×3*, *At the bottom* (`scrollLine`).
- **Interrupt** — "interrupt", "press escape": the server presses Escape on
  the agent (`{"kind": "interrupt", "title", "ok"}`); the caption says
  *Interrupted <name>*.
- **Go back** — "go back", "switch back": focuses the session you were on
  before (`{"kind": "switch_back"}`: the store's `prevFocused`, else the MRU's
  next, never a window, a closed or a hidden session — `previousSession`);
  said again it bounces back. With none: *No previous session*.
- **Where am I** — "where am I", "which session is this": says the focused
  session's name (*hackathon-2.*) — it answers a question, so it is said with
  replies off too — and captions it.
- **What can I say** — "what can I say", "voice commands": the router's
  `{"kind": "commands", "say", "items": [{"say", "does", "group"?}]}` — `say`
  is read through the speech queue and a **cheat sheet** opens under the mic
  (`components/voice/VoiceCommands.tsx`: the items grouped when they carry a
  `group`, else one list; the desktop's own list, `builtinCommands`, when the
  server sends none). Esc, a click outside it, its × or the next phrase you
  say closes it (Esc there never cancels the dictation). Without voice:
  **Voice commands…** in the mic's options (right-click the mic).

These phrases wait whole for the router like its other commands (never typed
into the terminal while it decides), and a whole "scroll up" / "page down" /
"switch back" acts as soon as the voice is quiet, like "next session". Every
route call carries the focused session as `session` and, when the stream's
`/end` gave one, `heard` — the fast recogniser's (Moonshine's) text of the
same phrase, beside whisper's `final` — so the router can read the command
words in either.

**The rail follows the focus.** Whenever the focused session changes — a
voice switch ("switch to…", "session 3", "next session", "go back"), a
keyboard switch (Alt+N, Ctrl+Tab), the Overview — and its rail row (or a window's
row brought forward) is outside the rail's visible scroll area, the rail
scrolls just enough to show it (`scrollIntoView({block: "nearest"})`, smooth
unless *reduce motion* is set). A row already in view never moves, and a row
you just clicked never jumps. A run group or computer section folded over the
row is unfolded first (not on a page load: what you folded stays folded). A
voice switch also pulses the row once (~1 s, `.voice-pulse`; a still tint
under reduced motion) so the eye finds it. `components/sidebar/railFollow.ts`,
mounted by `Sidebar.tsx`; `selectSession(…, {voice: true})` asks for the pulse
(the store's `railPulse`).

**Words as you speak.** Like a phone keyboard, the words go into the field
the moment the recogniser first hears them, and are corrected as it changes
its mind: the phrase under way — the stream's committed words plus its
unsure tail, or Web Speech's interim words (both engines behave alike) — is
typed as a guess, and each new answer is compared with what is typed from
the phrase's start: the end that differs is taken back with backspaces (the
BSpace key, one per character, pressed by the server in the same tmux call
that types the new end — `/send {"voice": true, "erase": n, "text": …}`; a
text box has its value set once instead) and the new end typed. At most one
correction per answer, never reaching before the phrase's start — earlier
phrases and whatever was in the field before you spoke are untouched. A
phrase being said carries no trailing space; its end (the pause, or letting
go) settles it with one. Never typed, not even as a guess: a trailing radio
word ("over", "disregard" and their tails like "disregard that", "scratch
that" — "scratch" waits while "that" may follow), a stop
phrase or "stop talking" — or the start of one ("stop" might become "stop
recording", "that is" might become "that is all"; such a word goes in once
the next word rules that out) — and a dictation's first phrase while it may
still be a router command ("switch to…" waits whole for the router; a guess
that turns into one is taken back). Nothing is guessed into a session
showing a dialog or with no session focused; the phrase's end decides then.
"Disregard" still takes the whole dictation out, guess and all.

**The accurate final.** The fast pass that types as you speak trades some
accuracy for speed, so at the phrase's end `POST /api/voice/stream/{id}/end`
also answers `final` — the whole phrase heard again by the accurate model —
with `final_ms`, `final_wait_ms` (how long `/end` itself waited: the
accurate pass usually started once 0.5 s of quiet followed the speech, so
often little), `final_early` and `same` (true when it matches the fast
words). How long to wait for `/end` is seeded from `GET /api/voice`'s
`server_ready.final_ms` (`final.expect_ms`: the median of the server's last
20 finishes plus max(250 ms, twice their median absolute deviation), held to
300 ms–1.5 s; 1.4 s before it has three), not a fixed worst case;
`final_early: true` means the pass started on the quiet that ended the
speech, so the correction usually lands within a second of your stopping. When
`final` differs, the whole phrase as typed (its committed words and the guess)
is retyped to it, the same backspace-then-type correction as above and never
before the phrase's start (a text box gets its value set once), before the
phrase's closing space — and the radio words, a stop phrase, the router and a
dialog answer are all read off `final`, not the fast guess (a fast
"…overall" that was really "…over all" sends). `same`, or no `final` on a
whisper stream (the accurate pass timed out or is off): the fast words
stand. **On a Moonshine stream the live words are a preview, never the
text** (Moonshine detects, whisper writes): `/end` without a `final`
(`final_missed`, `onMissed`) takes back what the phrase typed, types and
sends nothing of it, and the caption says *Recognition didn't finish — say
it again* (*…nothing sent; …* when "over" waited on it; for `"off"`,
*Nothing typed — whisper's accurate pass is off: Settings → Voice*), while
listening goes on. So "over", a stop phrase with words before it ("fix it,
stop listening") and letting go of push to talk wait for the phrase's
`/end` however long it takes — never the finals' budget, never the fast
words even when finals seldom change them — and a phrase ended before the
next one's words come back is waited for, not settled with its preview
(`settleBefore`). With the accurate pass off and Moonshine live, the mic's
caption before a word is *Commands only — dictation needs whisper's
accurate pass, which is off: Settings → Voice*.

**Pacing** (`chunkMinS` in `lib/voiceDesktop.ts`): a phrase's first chunk
goes as soon as 150 ms of speech is recorded (`FIRST_CHUNK_S`; the short
lead-in before it rides along), so the first words show after one pass. One
chunk is in flight at a time; audio that arrives while a pass runs is sent
together the moment it returns, and each later chunk waits for at least the
last pass's server time (`ms` in the chunk's answer) × 0.8, held to
150–600 ms (300 ms until the server has reported one) — a fast server gets
small chunks often, a slow one no slivers. The diagnostics line (Settings →
Voice → This computer's mic) ends with the last pass time, the last accurate
final's and the last wake's, e.g. *whisper ~0.4 s/pass · final 1.2 s · wake
0.6 s*. With localStorage `cs_voice_debug` set to `1` the console logs the
start's timings (also in `window.__mfVoiceTiming`): press, mic ready, stream
open, first speech, first unsure words, first characters typed (`typed`),
first committed words, the first accurate final (`final`) — each pass's
server time (`[voice] pass 412 ms`; the last 20 in `window.__mfVoicePasses`)
and each wake's latency (`[voice] wake 612 ms (sound end → listening)`;
`window.__mfVoiceWake`).

**The wake word.** With **Listen for “MindFlock”** on (the mic's options or
Settings → Voice → This computer's mic; per browser, off by default), saying
"MindFlock" **on its own** starts listening as a click on the mic would — at
once, the microphone being open already, with a short two-tone chime in the
same moment (its sound skipped from the recording) — then one dictation like
any other
(the radio words, the router; a text box with the keyboard gets the words;
nothing said within 8 s ends it quietly). A sentence never wakes it —
"MindFlock is great", or the word in the middle of talking: the mic stays in
**standby** (`lib/wakeWord.ts`), watching only the level of what it hears,
and a candidate is speech that starts after at least 350 ms of quiet, lasts
250 ms–1.6 s and is followed by 200 ms of quiet. Only that clip (with 100 ms
of lead-in) is sent, in the very audio block that tail is reached, to `POST
/api/voice/wake`, which recognises it with the word as the hint and answers
whether it was the word alone — so the word's end to listening is the 200 ms
tail, the server's check and the round trip (the diagnostics' *wake 0.6 s*). At most one check
every 1.5 s, one at a time; none while a dictation records, while the app is
talking or for 500 ms after it stops (its own voice never wakes it), and none
while the page is hidden — standby pauses there and the microphone is given
back after 10 s, reopened on return. While standby is on the microphone stays
open, so **the browser's mic light stays on**; the mic button shows it with a
small still grey dot. Standby stops — with the reason on the switch's tooltip
in the options and in Settings — when the server has no recogniser
ready (409), when the microphone is refused, and on "mic off" (which also
turns the switch off). After a reload it starts again by itself when the mic
permission is already granted, else at your next click in the app.

### Voice words

The words the mic listens for are the person's to change — **Settings →
Voice → Voice words** (`#voice-words`, `screens/VoiceWords.tsx`, right after
*This computer's mic*), saved through the ordinary settings model as
`voice.words` (owner-only; synced across the person's computers; `{}` = every
default). `GET /api/voice` reports them as `words` (the effective ones, the
defaults overlaid) and `words_default`; the page keeps them in
`lib/voiceWords.ts` — the built-in defaults until that answers (the mic reads
it when it mounts, with its engine config; Settings → Voice re-reads it after
every save), then the server's.

- **The rows**: **Send** ("over" — sends, listening goes on), **End (send and
  stop)** ("over and out", "over, out"), **Start over** ("disregard"),
  **Undo last phrase** ("scratch that" — at the end of a phrase
  it drops that phrase; said alone it takes back the last phrase typed and
  not yet sent, exactly its characters, as "disregard" takes back all of
  them; silent: a caption, no spoken line; an older server whose `words` has
  no `undo` leaves these defaults in force), **Stop listening** ("stop", "stop listening", "mic off", "pause
  listening", "that's all", "done talking"), **Stop talking** ("stop
  talking", "be quiet", "quiet", "hush", "shut up", "enough") — each a chips editor: type a phrase,
  **Enter** adds it, **×** (or Backspace in the empty field) removes the
  last; a row with none of its own shows the defaults faded, and phrases of
  its own **replace** them — and the **Wake word**, one text field with the
  default as its placeholder (empty = the default). **Reset to defaults**
  (only once something is set) saves `{}`. The hint says they work
  everywhere: this computer's mic, the phone page and the wake word.
- **Limits** (the server's, refused before a save with the reason under the
  field): at most 6 phrases per row, 1–40 characters each (English letters,
  digits, spaces, apostrophes, commas), no repeats; the wake word one or two
  words of letters, 3–20 characters, shown capitalised as the server hints
  it to the recogniser ("Hey Jarvis"). Phrases are lowercased and their spaces
  collapsed; a save the server kept differently shows *Saved as: …* under the
  row. A viewer who may not change the server (`configure_allowed: false`)
  sees the rows disabled with *Only the owner of this computer can change
  them.*
- **The matchers** (`lib/voiceDesktop.ts` `buildMatchers`, rebuilt the moment
  the words change): `parseRadio` reads the send / end / clear / undo phrases at the
  END of a phrase (an undo phrase another kind already says — a clear word
  "scratch" with its tail "that" — stays that kind), **longest first** (so "over and out" beats "over"),
  case- and punctuation-blind, an apostrophe optional ("thats all"), each
  phrase's words escaped, the send and clear phrases taking today's tails
  ("disregard that", "over it"); the hold-back keeps any of them (and their
  starts, and an end phrase followed by a stop phrase) whole; the older
  wordings the router still hears ride along with their main phrase while it
  is in the list (`PHRASE_KIN`: "stop recording" with "stop listening", "turn
  off the mic" with "mic off", "that is all" with "that's all", "stop
  speaking" / "okay stop" with "stop talking", "that's enough" with
  "enough") and go when it goes; a stop phrase of
  **two words or more** ends any committed words at once, while a one-word one
  ("stop", "halt") counts only said on its own (the router's), so "make it
  stop" stays a prompt; so does a **conversational** one ("that's all", "that
  is all", "done talking", "I'm done talking" and their heard forms:
  `STOP_ALONE` in `lib/voiceWords.ts`, the server's `voice_words.STOP_ALONE`
  and mobile.js `VOICE_STOP_ALONE`, one list): it stops only as the whole
  phrase once it is over (never on a stream's committed words so far), a
  filler before it allowed ("okay", "um", "so": `STOP_FILLERS`) and dropped,
  or after an end phrase ("over and out, that's all" sends, then stops) — at
  the end of a sentence it is words (the owner's "…so make sure that that's
  all." stopped listening mid-message before 2026-11-10). The person's own
  stop phrases of two words or more ("we're done") end any phrase like "stop
  listening"; a single word of their own only counts said on its own; a stop-talking phrase counts only as the whole
  phrase, with an optional "ok" / "okay" / "hey" / "please" before and
  "please" / "now" after; and the stop and stop-talking phrases wait whole for
  the router like its own commands. The wake word is checked by the server
  (`POST /api/voice/wake` hears for the saved one).
- **Heard a little off.** The recogniser does not always write the word
  said, so two more hearings ride along, both the server's
  ([Voice words](web-api.md#voice-words) in the API doc has the rule) and
  pinned against the phone and the server by one fixture
  (`tests/unit/data/voice_sounds.json`, run by `voiceEars.test.ts`): **what
  whisper writes** for each default phrase comes with the words as
  `words.heard` (`lib/voiceWords` `heardOf`) and is matched exactly like
  the phrase — *ova*, *oh ver* send; *over an out*, *over and now* send and
  stop; *dis regard*, *just regard that* start over (a clear word heard a
  little off counts from its first letter on — *dis regards* — or said on
  its own: "…in this regard" is dictation, and a false clear loses the
  draft); *stop
  listing*, *mike off* stop; *be quite*, *quite*, *enuf* hush — and is held
  back while it may still be said, like the words; and a phrase **a letter
  off** (`soundsLike`: *rodger* for "roger", *pipe town* for "pipe down" —
  a phonetic key plus an edit margin that shrinks with the phrase, so a
  four-letter word is only ever itself) counts for the send / end / clear
  words at the end of a phrase and for a stop-talking phrase said whole,
  never mid-sentence (*over the bridge*, *the summit meeting*, *this regard
  is important* type through). `parseRadio` and `isHushPhrase` still read
  one RegExp: the matchers' `radio` and `hush` are a `RegExp` whose `exec`
  tries the pattern (the words and their heard forms) and then the sound.
  The stop tail (`stopTail`) is word for word first, then a stop phrase of
  two words or more a letter off (*Top listening*, *Dop recording*); a
  one-word stop or hush word a letter off ("hault") is the router's, said
  alone. A doubled word (*Stop. Stop. Stop.*) is the command said once, in
  `mayBeCommand` as in the router.
- **The copy follows**: the caption (*Say “over” to send, “over and out” to
  stop, “disregard” to start over*), the ask card's hint, the mic's tooltip
  and *Listen for “MindFlock”* switch, Settings → Voice's hints and the Voice
  tour all name the current words (`dictHint`, `answerHint`,
  `wakeSwitchLabel`, `wakeSwitchHint`).

### Say it as

Everything MindFlock says out loud goes through one shaping step right
before it reaches a voice — and never what a caption shows. The engines
(piper's espeak-ng, the OS voices, a neural host such as F5-TTS, the
browsers' `speechSynthesis`) take plain text and no SSML, so the portable fix
for a word they get wrong is a plain-ASCII **respelling**: *everything goes
live* is said as *lyve* (the adjective, as in "we go live in 3, 2, 1"), while
*I live in Boston* keeps the verb; *I read the file* becomes *red*; `SQL` is
*sequel*, `JSON` *jayson*, `nginx` *engine x*, `tmux` *tee mux*, `k8s`
*kubernetes*, `npm` / `API` / `PR` letters; `askMicTap` is *ask mic tap*,
`backend/web/core/speech.py:404` *backend, web, core, speech dot pie line
404*, `v0.10.2` *version 0 point 10 point 2*, `1m23s` *1 minute 23 seconds*;
Markdown, emoji and URLs ("a link") are dropped. The rule table lives once —
`backend/web/core/spoken_text.py` (`shape(text, overrides)`), its TypeScript
twin `lib/spokenText.ts` (`shapeForSpeech(text, overrides)`) and the phone
page's build-free `static/spoken-text.js` (`window.MindFlockSpokenText.
shape`) carry the same JSON literal — and `tests/unit/data/spoken_text.json`
runs every case through all three. The server shapes inside `POST
/api/voice/speak` (which also caches repeats: `X-Voice-Cache`, and pins
the session names and fixed confirmations it prewarms while the voice is
idle); a client
shapes just before `speechSynthesis.speak`.

The person's own rows come first. **Settings → Voice → Say it as**
(`#voice-pronounce`, `screens/Pronounce.tsx`, the sub-block right after
*Voice words*): one line per pronunciation — the word, an arrow, how to say
it, **Try** (hears the respelling through the current server voice: `POST
/api/voice/speak` with `shape: false`), **×** — and a draft line (*Word or
phrase* → *Say it as*, Enter or **Add**; its own **Try** plays a draft before
it is saved). Adding a word that already has a row replaces that row; at
most 40 rows of 40 characters a side; the editor refuses what the server
would (`pronounceError`), inline, with no `prompt()` or `alert()`. Saved as
`voice.pronounce` (owner-only; `GET /api/voice` serves it as `pronounce`,
normalised); **Remove all** clears it. *Only the owner of this computer can
change them* for a viewer the server won't let configure.

### The Voice tour

Gone in 1.0 (T-085, SPEC §10.3): the mic opens nothing by itself, its options
have no **?**, and Settings → Voice has no *Show me how*. The mic's options
open only on a right-click or Shift+click, as a `ui/Menu` (`#mic-pop`). The
hooks it named (`data-tour="voice-mic"`, `#mic-pill`) stay for
[Ask how something works](#ask-how-something-works).

## Mobile UI (`/m`)

### The 1.0 Home (the default)

`/m` opens on the 1.0 Home (SPEC §11), drawn by
`backend/web/static/mobile-home.js` from the same session rows as the Flock
layout below; the session screen, the sheets and ⋯ are the Flock layout's.

- **The head:** the logo in the text colour, *MindFlock*, ⋯, then the loop as
  three pills, **Incoming › 4 on routes › 8 need you** (the need-you number
  amber while above 0), and the status line **6 working · Claude 42%** (the
  5-hour share of the agent with the least room, read as the desktop's usage
  item reads `GET /api/usage`). Each pill opens its list: *need you* the
  stack (below; lit while it is up, a second tap closes it), *on routes* the
  sessions on a route with their stop, *Incoming* the computer's Incoming
  page.
- **The Needs you block:** the count (`GET /api/decisions` `count`, read in
  one place, `needsYouCount`), its groups in the server's words (`parts`:
  "5 waiting · 3 stopped · 3 to check · 1 from your list"), the first card
  ("First: docs-refresh: …") and **Go through them**. The pill, the block and
  the session screen's back badge print that one count and nothing the page
  counts itself; until the server has answered they show no number.
- **Working**, **Waits**, **Quiet**: rows like the desktop
  sidebar's, the status icon on the left, the name, the route dots on the
  right, line 2 the task. A row shows no state word and no running time: the
  word is the icon's label, and a long press opens the session's ⋯, whose
  head says it.

The 1.0 tokens and the icons it draws are the desktop's own
(`frontend/src/styles/tokens.css`, `frontend/src/icons/sprite.svg`), stamped
into `mobile.css` and `mobile-home.js` by `scripts/phone_shared.py`
(`tests/unit/test_phone_shell.py` fails when a stamp is stale); the fonts and
the agent logos are the shared files under `/fonts/` and `/agents/`. The 1.0
look is scoped to `html.v1`, so the classic layouts keep 0.24's.

The same script stamps the desktop's **answer guard** into every phone file
that answers — the stack (`mobile-stack.js`), the session page's card
(`mobile-work.js`), the agent's keys under the terminal (`mobile-keys.js`) and
the ask sheet (`mobile.js`), between `// guard:begin` and `// guard:end`. Its
half second and its sentence are read from `frontend/src/lib/askGuard.ts` and
`deckHold.ts`, and its identity is deckHold's (a server card by its id, a
prompt not read yet read now is the same one; a dialog by its ask's number,
else its id and words). For that half second after what a place shows comes
up, or becomes another question, its answers dim and a tap sends nothing;
when it replaced one not answered there, the place says "This just changed.
Read it, then answer." A card the person moved to (Not now, a link) or
answered is no change. A No whose reason was being written on the ask sheet
sends nothing once the prompt became another one. The case table
`frontend/src/__tests__/answerGuardCases.json` is run against the desktop
(vitest) and against each phone copy (`tests/unit/test_phone_answer_guard.py`).

### The stack (Needs you, one card at a time)

**Go through them** or the need-you pill opens the stack
(`backend/web/static/mobile-stack.js`, SPEC §11, §6.3): the cards of
`GET /api/decisions`, the same as the desktop's: the head (the agent's logo ·
the session · "6 min ago" · ⋯ for the card's other answers), the headline,
Look at, a card to check's checks and overlap lines, the folds (closed;
Files lists the changed files and a file opens its diff in place), and two
thumb buttons at the bottom, No left and Yes right, each with its effect
line. "2 of 7" is the card's place in the server's list, of its count. A
question with several answers (a choice) draws its answers as rows instead,
all alike (none filled or ticked before you tap one), each with its one-line
explanation under it when the agent gave one ("SQLite · one file, no
server"), as on the desktop; **More…** opens the session for the rest.

- **Swipe →** sends the Yes and the toast says what came of it. A Yes that
  sends work out of this computer (`yes.outward`: a push, a PR, a merge, a
  message to another person or computer) is **never** sent by a swipe: the
  swipe lights the Yes button and says so, and only a tap on it sends. With a
  failed check (or `careful`) that button is the amber outline, not filled.
- **Swipe ←** is the No: one that sends work back to an agent opens the note
  sheet (the keyboard up, the server's own question, "Also sent:" chips for
  the failed checks that go along, **Send** off until there are words);
  MindFlock's own questions ("Leave it") go at once.
- **Swipe ↑ / ↓** (or **Not now · next card**) the next card / the one before;
  nothing is decided. After an answer the next card is the next one of the
  same group.
- **A phone that may only answer** (its pairing has typing off) draws only the
  answers `core/phone_gate.py` `ANSWER_ONLY_CARD_OPS` lets it make on that
  kind of card, and one line says what is left for the computer ("Answer
  “Approve and run” on your computer: it runs commands."). It sends no words:
  its No goes with the server's fixed note, and the sheet says so. Such a
  phone may load the stack's script, the agent logos (`/agents/<picture>`)
  and the fonts (`/fonts/<file>.woff2`), nothing else of those folders.
- **The push's No…** button opens `/m?s=<session>&no=1`: that session's card
  on the stack with its note sheet open.

### The session page, "+" and Notices

`backend/web/static/mobile-work.js` (SPEC §7.4, §11) adds three things to
the 1.0 page; `?layout=classic` and `?layout=one` never load its look.

- **The session page:** under the head (the agent's logo, the name, the
  state icon, whose label carries the state's word) comes the session's
  card, the first of its cards in `GET /api/decisions`, drawn like the
  stack's (Look at, the checks line, the quiet answers, No and Yes with
  their effect lines; a No that sends work back opens its note in place).
  A failed stop's card brings its **Run it again** and **Skip this stop**.
  Under the card is the **full route line**: one disc per stop, done green
  with a check, the current stop in its state's colour with a halo, the
  stops to come grey, a group as one stop, a loop as its mark, a halt as
  ‖; the names under the discs, the status under the current one, and a
  sentence above (**Ship it │ Step 3 of 4 · Verify — then it asks you**).
  No bird. A tap on a stop opens its sheet: its name, state and reason,
  and for a failed or current stop **Run it again** / **Skip this stop**
  (`POST /api/instances/<title>/route/retry|skip`). The line is drawn from
  `GET /api/flights/<id>`, or from the row's `flight` alone (the current
  stop and the count) on a phone that may only answer or for a session on
  another computer. Under the line come the tabs (below); the box says
  "Tell it something…".
- **Dispatch** (the "Tell your agents anything…" bar at the foot of Home)
  opens full screen. While you type, the line above **Send** says where each
  thought will go and why ("→ billing-export · billing-export is waiting
  on you; this waits behind its question"), as the desktop shows it. **Change** on that line picks another place: its other
  place first, then your sessions, a new session or an idea. Send sends
  each thought where the line said (`POST /api/dispatch/preview`, then
  `POST /api/dispatch` with that split).
- **"+"** (the small + on Home's Dispatch bar) opens the box for new work:
  one task, several (one line each), or `@name task` to send it to a
  session. **Save as an idea** (`POST /api/ideas`; "Add as 3 ideas" for
  several) keeps it in Your list's Ideas on the computer; **Start** opens New
  session step by step with the task filled in; several lines start one
  session each (`POST /api/router/send`, "Start anyway" when memory is
  short); "api-auth is on this" with **Continue there** (**Reopen** for a
  closed one) when `POST /api/router/fits`, or until it exists
  `POST /api/work/destinations`, is sure of a session.
- **Notices**, the last group on Home: a session this computer moved
  ("docs-search moved to mac-mini to free memory", from the row's `moved`
  and `GET /api/placement/moves`) with **Bring back**
  (`POST /api/placement/moves/<id>/undo`), and the account switches of the
  last day, one line per batch ("4 sessions continued on Work · Personal
  back 11:40 am", from `session.account_switched` on `/api/events`). A
  notice stays for a day.

A phone that may only answer gets no "+" (a tap says "This phone can only
answer. Start new work on your computer."), no Bring back and no stop
actions: everything `core/phone_gate.py` would refuse it. Its card answers
are the stack's. `tests/unit/test_mobile_work.py` runs the rules under node.

### What the 0.24 phone did, on the 1.0 page (T-168)

Nothing the 0.24 phone page did is missing from the 1.0 page, and so from the
iPhone app (SPEC §12.2, ledger rows PH4–PH16).
`tests/unit/test_phone_parity_taps.py` walks each as taps at 390 px in
headless Chrome, for a phone that may type and one that may only answer.

- **Your list · 9** under the Needs you block, while the list holds anything
  (`GET /api/todo`, `mobile-todo.js`): a tap opens the list on the phone,
  with Home's back above it; ⋯ More › *Your list* opens the same list. A ✓
  ticks an item off, with Undo for five seconds; an approval wanted has its
  Approve, I'll do it myself and Not needed.
- **The session's name in its head** takes a second line when it needs one,
  breaking only between words (at a space, or after a "-"), never inside
  one. When Answer sits beside it on a narrow phone, it is a size smaller:
  "worker-" over "schema". A word that still doesn't fit ends in "…".
- **The tabs: Terminal · Reader · Shell · Diff** (OD-76). A session opens on
  **Terminal**, the agent's own terminal, with the key bar under it.
  **Reader** is the phone's one re-rendered view: the conversation set as
  text, easier to read on a small screen (0.24's Chat); ⋯ › *Reader text*
  has its A− / A+, and the head's full-screen button gives it the whole screen.
  **Shell** is the desktop tile's Shell, a shell in the session's folder.
  Home's ⋯ › *Open sessions on the Reader* makes the Reader the tab a
  session opens on (localStorage `mf_m_view`: `chat`; 0.24's page kept its
  own default, Chat).
- **A session's ⋯:** Stop (while it works), Verify, **Commit…**, **Push**,
  **Open PR**, **Merge** (the next one marked; "Push, Open PR, Merge" greyed
  with "This folder has no remote" when it has none), Move to ›, Close
  session, Delete…; under *This phone*, Shared files, Recently closed,
  **Edit keys…**, Paired phones, Scroll speed, Reader text; under
  *Experimental*, Classic layout. **Push asks once** ("Push this branch?")
  before it pushes, as **Merge** does ("Merge this PR?"): the second tap
  sends the work off the computer; a red zone or failing checks still ask
  their own question after it.
- **Stop** is ⋯ › Stop, the Reader's ■ Stop above the box, and the agent's
  Stop in the agent keys when no key on the bar already sends it.
- **The paperclip** in "Tell it something…" and in Dispatch: a photo or file
  goes into Shared files (`POST /api/hub/items`) and its code (`file:k7m2`)
  into the box. Dispatch expands the codes on Send (`POST /api/hub/expand`)
  before it places the thoughts, so the agent gets the file's path.
- **⋯ More** (Home's ⋯): Your list · Recently closed · Extensions · Reports
  · Settings, then *This phone*: New session, Shared files, Decisions,
  Voice, Edit keys…, Paired phones, Open sessions on the Reader, page
  notifications; then *Experimental*: Classic layout.
- **In the iPhone app** (`docs/ios-bridge.md`, cap `follow`): a session's ⋯
  has **Follow on the Lock Screen**; the session the page asked the app to
  follow has **Stop following on the Lock Screen** in its place
  (`mfshell.unfollow`). The app has no call that says what it follows, so
  the page keeps the one it asked for (localStorage `mf_followed`, per
  computer).
- **A phone that may only answer** gets no button `core/phone_gate.py` would
  refuse: Your list reads with no ✓ and no buttons (a line says to tick them
  off on the computer); ⋯ More holds only Your list, Paired phones (where it
  may sign itself out, not rename), Open sessions on the Reader and Classic
  layout; no Shell tab (the gate refuses its socket), no Dispatch bar, no
  box, no key bar; a session's ⋯ is its head and one line. Its Reader and
  Diff read through the gate's watch routes (`/conversation`, `/history`,
  `/diff`).

**Layouts.** ⋯ → *Classic layout* (Experimental, kept one release after 1.0)
or `?layout=classic` gives the Flock layout's Home as 0.24 had it; from
there ⋯ → *Standard layout* comes back and *One session at a time*
(`?layout=one`) gives the classic page below. The ⋯ choice is remembered
(localStorage `mf_m_layout`: `classic-home`, `classic`, or the default); a
link's `?layout=` applies to that visit only (`mobile-flock.js layoutOf`).

### The Flock layout (0.24's Home: `?layout=classic`)

`/m` opens to **Home**, a list of every session, not to one terminal. One
session's screen is a tap away, and back (the ‹ button, the phone's back, or a
swipe in from the left edge) always returns Home. The rules that decide what is
on screen live in `backend/web/static/mobile-flock.js`, a pure module the page
loads before `mobile.js`. They cover the Home groups, the next git step, and
where the socket and typed text may go. `verify/check_flock_nav.mjs` walks
every state of a small model of them (`verify/ledger.tsv`), and
`tests/unit/test_mobile_flock.py` pins literal outcomes.

**Home** shows the flock attention first. Its folds keep it short, and one
rule holds for every fold: **a session that needs you is never folded away.**
It is always a card in Needs you, and a fold that holds one says so with a
yellow **• N needs you** mark. The fold rules are `fold()`, `hidden()` and
`digest()` in `mobile-flock.js`; `tests/unit/test_mobile_fold.py` plants a
session that needs you inside each fold and checks it is still on top.

- **The summary line**, first: To-do and Ready to check folded into one line,
  *3 to check · 2 to-dos* with *1 to-do waits on you* at its end when a to-do
  is yours to do. It says "to-do" on purpose: "needs you" is only ever the
  count of sessions stopped on you (below), so one screen never shows two
  numbers for one word. A tap opens both lists under it, and a tap again folds them. No line
  when there is nothing to check and nothing to do.
  - **Ready to check** (`mobile-review.js`): check cards for finished work
    that hasn't shipped, with **Looks good**, **Send back** and **Have an
    agent check**.
  - **To-do** (`mobile-todo.js`): the open items of the To-do list (`GET
    /api/todo`), needs-you and high priority first, each with a ✓ that ticks
    it off. The row shows the tick and **Undo** for 5 s; only then is it saved
    (`PATCH /api/todo/items/<id>`). A to-do that needs you has a yellow ring;
    a high-priority one says *high* in strong text. To-dos that check
    themselves read as on the desktop (the rules are a copy of the
    extension's `waits.js`, pinned equal by `todoWaits.test.ts`): an
    approval card first with **Approve** / **I'll do it myself** / **Not
    needed**, the reason and **Have an agent check again** / **I'll do it**
    under one whose wait or check went wrong, and a quieter **Handled for
    you** group after the list (folded to two lines with the same
    `mf_todo_handled` switch), never counted in the line at the top. The
    wait suggestion is desktop-only.
  Drop either script line and its list goes; the line counts what is left.
- **Needs you.** Every session that needs you, on every computer, never folded
  behind **Show N more**. Each card has a question or permission, a route stop
  waiting on you, a route paused at its halt point, a halt, a plan to approve,
  or work ready to ship. **An offline agent is not one**: it is listed with
  its computer, red, with **Restart** on its row (**Start** for one held
  offline after a crash: the session's header and the desktop say the same),
  and no need-you count counts it. The line under the title stays *6 need
  you · 3 working · 8 quiet*: a *2 closed* there was tried and dropped
  (usability sweep, 2026-12-14), because asked to reopen a session they had
  closed, 18 of 20 simulated people tapped that count, which is not a
  button and is not Recently closed; with *8 quiet*, 16 of 20 opened ⋯. The
  header's *6 need you*, this list's count, the computer headers and the ‹
  badge are one number (`fold()`, `columns()` and `home()` count the same
  rows). Every card's first action is a filled pill (the primary), a second
  one (**No…**) outlined; every Home button has the same pill radius. With
  sessions on more than one computer, a card of another computer's session names
  it whole (*ethans-mac-mini*) on a line of its own at the end. The chip is
  one shape everywhere on Home, a pill tinted in its tone with the tone's
  words, and uses the words the desktop uses (`words()` in
  `mobile-flock.js`): **Asks permission**, **Question**, **Your turn**, **Paused**
  (yellow), **Step failed**, **Agent closed** (red), and **Ready to check** (quiet) for
  a finished session with an open check card, so each of the summary line's
  *N to check* is findable on Home. The pill names the action:
  - A **permission** with a plain yes/no shows the command it would run and
    **Yes** / **No…** on the card: Yes answers in one tap (`POST
    /api/instances/<t>/answer`, the dialog's id read once per ask from `GET
    …/dialog?quiet=1`); No… opens the ask sheet (a reason, "don't ask
    again").
  - **Answer** opens the ask sheet over Home for any other ask.
  - **Done** (a route stop that waits on you), **Carry on** (a route paused at
    its halt point), **Retry** (a halted stop) and **Restart** (an offline
    agent) do just that, in one tap, from Home. A Verify stop's pill is
    **Open**: it is answered in the session. Skip and the rest are in the
    card's ⋯ (a long press).
  - **Fix…** opens a short ⋯ with only that session's choices, then **Open
    the session** and **All actions**. An ellipsis means a further choice
    opens; a button that acts at once has none.
  - **Ship** opens the session.
- **Working**, then **Quiet**, when every session is on this computer. A quiet
  session that changed after you last had it on screen is marked **New**
  (**New since you looked** on a full card). When you last had each session
  on screen is stored per phone in localStorage `mf_m_seen`.

**By computer.** When your sessions are on more than one computer, the sessions
that don't need you are listed under a header per computer, **This computer**
first, then each other computer by its name: the name, how many sessions are on
it, and **• N need you** when some of them do (those are the cards in Needs
you). A tap folds the header; folded, it still says all three. Inside, busy
sessions come first. The header's counts and the ‹ badge always count every
computer. With every session on one computer there are no headers. What is folded
is kept per phone (localStorage `mindflock.mobile.homeFolds`).

**Workers.** A session's workers (rows whose `parent` is a session still
listed) are folded under it: its card ends in a row *3 workers* with **• 1
needs you** when one of them does. A tap shows them, indented under the card,
and the choice is kept per parent (the same localStorage key). A worker that
needs you is also a card in Needs you, so a folded parent never hides it.
Workers of workers fold under the topmost listed session; a worker whose
parent is gone stands on its own.

Every Needs-you card says, in order: its name and chip; what the session is
for (its `purpose`, up to two lines; `lines()` in `mobile-flock.js`); what it
waits on (the question, the stop, why it halted); and, on another computer,
which computer. The first is a full card that adds the command it would run and
**Yes** / **No…** for a permission. The others are compact, with a small pill
on the name's row and what it waits on up to two lines. Working and Quiet are
compact rows: the name and chip on one line, then one line (cut with …) of
what it is for and its change count (no route: the session's screen says
where its route is). Working, Quiet and each computer fold after
five behind **Show N more**; Needs you never does. A session whose
work is ready says what for (*Ready for a PR*), and its pill is the header's
next step (**Open PR**), which it runs.

A card shows the name, the state word, the question or what the session is
for (its `purpose` when the row has one, else its task headline), the route
and its stop, the change count and the repo. Tap a card to open the session. Tapping an asking card opens its question;
the sheet's **Open the session** goes to the session. Long-press a card for its ⋯.
What you type stays with the screen you typed it on: each session keeps its
own draft, and Home its own.

With no sessions, Home says what MindFlock is in two layers
(`docs/vocabulary.md`): *MindFlock runs AI agents for you, several at once.*,
then what to do (*Tell one what to do in the box below…*), then, smaller,
*Each session is one agent on one task, on its own branch (its own copy of
the code).* and **Start a session**.

Every control a thumb reaches takes a 44 px tap. The small pills (a compact
card's 36 px pill, the ask sheet's ‹ ›, landscape Home's + and ⋯) are drawn
the size they were, with a transparent border around the paint and a
negative margin, so nothing moves. A landscape row's 26–28 px Yes / No… /
Done gets 40 px: its card clips at its top edge, and growing it down would
put Yes over the row's own text. A landscape quiet row (30 px, on a 36 px
pitch) and its *Show N workers* line (26 px, on the card above it) keep
their size: a 44 px box would overlap the next row's.
`tests/unit/test_mobile_sweep_targets.py` counts the pixels a finger really
gets (`elementFromPoint`), not the box.

The box at the bottom of Home starts a new session, and its button says
**Start**. The sentence goes straight to the plan step (*Start this
session?*), the same `POST /api/session-plan` the new-session sheet uses.
This is decided before voice: with voice on, typed text on Home still starts
a session, and the voice strip names the session it listens for (*Voice →
api-auth · Listening…*). Home holds no terminal socket. The mic shows on Home
only while voice is on.

Nothing opens by itself over what you look at (SPEC §6.6.1). On Home an ask
is the card at the top; on a session's screen it is that session's card and
its Answer button. The answer sheet opens when you tap one of them, the
session's row, a notification or the push's link. It stays with the session
it opened for: after an answer or a Later it shows that session's next ask, or
closes; it never goes on to another session's ask by itself. Other sessions'
asks are the badge on ‹ and the notification. When polls stop answering, Home greys its cards,
disables their pills and says *Couldn't reach MindFlock… Showing what was
true 2m ago.*; an ask sheet opened then says it can't reach MindFlock rather
than that the prompt is gone.

**Turned sideways: a column per computer.** On a screen wider than it is tall
and at least 560 px wide (`layout()` in `mobile-flock.js`: width and
orientation decide, never height alone, so 844×390 and 844×600 look the
same), Home is one column per computer, **This computer** first, each headed by
its name, its session count and **• N need you**. Each session is one row:
its name, its chip and its purpose, which takes all the room the name and
chip leave. A session that needs you stays in its own computer's column, at the
top, lit in the attention (or failed) tone, and reads in three lines: its
name, chip and button(s) (**Yes** / **No…**, **Answer**, **Done**, **Carry
on**, **Retry**); its purpose, the full width, up to two lines; what it waits
on (the command in mono, the question, the stop). An Offline row is red with
**Restart** on its name line and its purpose under it. The purpose is never
the part that is cut. Workers stay folded under their parent (*3 workers · • 1
needs you*); a worker that needs you is also a row of its own in its column,
so no fold hides it (`columns()` and `hidden()`;
`tests/unit/test_mobile_landscape.py`). There is no expanded first card. The
summary line moves into the header beside the counts, and the box that starts
a session is behind the header's **+**. A computer with more sessions gets the
wider column, at most 5:3 to a computer with few (`colWeight()`), and splits its
rows into two only where each is still 340 px wide, so on a phone every
column is one list. The list ends with a row's height of room and fades at
the bottom edge while more is below, so the last row is never cut by the
screen. Turning the phone redraws Home in the other layout.

**Light and dark.** The phone follows the desktop's theme: `html.light` when
the server's `prefs.theme` (Settings → Appearance, on any of your computers) is
*light*, or when it is unset and the phone's own setting is light. The choice
is cached as `cs_theme` so the first paint is already right (`mobile.html`),
and it is read again whenever the page comes back to the front. The light
tokens are the desktop's (`tokens.css` `.light`), and the terminal takes the
desktop's light ANSI palette. The light attention amber is a clean amber edge
(`#c48a00`), and as words it is a deep amber (`--tone-attention-text`) that
reads at 4.5:1 or better on white, on a lit row and on its chip's fill
(`tests/unit/test_mobile_unity.py`).

**A session's screen** has:

- the header: ‹ (with a badge of how many *other* sessions need you), the name
  and, under it, one line: the state word, the computer when the session is not
  on this one (*on mac-mini*; a peer's session says whose it is), then what
  the session is for (the row's `purpose`) when the server sends one. In
  portrait the purpose has a line of its own and is cut with … when long; in
  landscape it follows on the same line. Then one button:
  - offline, held offline after a crash, or asleep: it is **Restart**,
    **Start** or **Wake**, and one tap does it (below);
  - when the session needs you otherwise, it is the card's verb (*Answer*,
    *Done*, *Retry*…);
  - otherwise it is the **next git step**: *Commit 3 files*, *Push*, *Open PR*
    or *Merge*. It is hidden when there is nothing to ship, while the agent is
    still working, and for a clean tree.

  ⋯ completes the header.
- **Restart from the phone.** Restart (an offline agent: `POST
  /api/instances/<t>/revive`), Start (one held offline after a crash: the same
  call, which releases the hold) and Wake (a sleeping one: `POST …/wake`) work
  the same here and for a session on another of your computers: its title is
  `<device>::<title>` and the server forwards the call to that computer. They are
  in the header (one tap) and in ⋯. The button says *Restarting…* (*Starting…*,
  *Waking…*) at once. The next polls bring the outcome as a toast, without a
  refresh: *Restarted api-auth. It is back and working.* (*… It carries on
  where it left off* when it died mid-turn), or why not, in plain words, which
  stays until you tap it: *Couldn't restart nightly: mac-mini can't be reached
  right now.*, *… mac-mini doesn't take control from your other computers. Turn
  on Allow remote control there…*, *… it didn't come back within 45 seconds.
  Its terminal closed again…*. A low-memory ask comes first when memory is
  low, as for any start. A peer's shared session has no Restart: it is
  theirs.
- the tabs: **Chat · Agent · Terminal · Diff**. Agent, Terminal and Diff are
  the desktop tile's tabs and mean the same there: **Agent** is the agent
  CLI's live screen, **Terminal** a shell in its worktree. **Chat** is the
  phone's extra: the same conversation as Agent, set as text to read. Each
  tab's title (a long press) says which is which.
  - Chat is the reader below, as the session's own view. Read from the screen
    (no transcript), your prompts sit apart in tinted blocks, the agent's words
    are plain prose, and the CLI's banner, its status bar and its keyboard
    hints are left out. Each turn shows once, in order, even after the screen
    was redrawn (`chatLines` in mobile-flock.js). A dialog that waits is one
    *Waiting on you: uv add redis* row with **Answer**, not the CLI's numbered
    menu. A halted, broken or your-step session starts Chat with the line its
    card shows. A session with nothing said yet says so, with its task.
  - A markdown table in what the agent said (a header row, the `|---|:--:|`
    row, then rows) is drawn as a table: a header row, lines between rows,
    every other row shaded, each column aligned as its `:` marks say, `code`
    and **bold** in cells. A wide table scrolls sideways in its own box, with
    its first column held in place. A cell wraps only past a reading width. A
    `\|` or a pipe inside `code` stays in its cell. A block that is not a
    table (no `|---|` row, or a row with more cells than the header) stays
    monospace text, as before. The parser is `parseTable` in
    `mobile-reader.js`. Both readers use it: the rows from the structured
    transcript and the flattened text.
  - Switching sessions keeps each session's place in Chat: one you left
    scrolled up opens at the same rows, one you left at the bottom opens at
    the newest line (`keepPlace` / `openPlace` in `mobile-reader.js`).
  - Results of Commit, Push, Open PR and Merge (and any other status line) float
    as a toast under the header, over whichever tab is up. A failure stays until
    you tap it, in plain words (*Couldn't push: this folder has no remote.*).
    A folder with no remote shows Push, Open PR and Merge as one greyed row in
    ⋯ (*this folder has no remote*).
  - Back (the button, a browser's Back, Android's back gesture, an edge swipe)
    closes the top sheet first; with no sheet open it goes Home. Every sheet
    holds one history entry while it is open (`FLOCK_SHEET_CLOSE` in mobile.js).
  - A session closed while you are on it sends you Home with a note, and what
    you had typed to it moves to Home's box.
  - Tapping a tab is for this visit. Only Home ⋯ → *Open a session's terminal
    first* changes the tab a session opens on.
  - Agent is the agent's terminal, and Terminal is the worktree's shell.
  - The soft keys show on Agent and Terminal only. On a phone in landscape
    the agent's keys (*Stop Esc*…) put the meaning and the key side by side,
    and both key rows are shorter, so the terminal keeps more lines.

A session opens on Chat, or on Agent with Home ⋯ → *Open a session's terminal
first* (localStorage `mf_m_view`). A peer's shared session opens on Agent and
has no Terminal or Diff. ⋯ keeps every old action and adds:

- **Stop** while the agent works (above the git steps and Close session;
  on Chat it is also on the screen itself, below):
  it interrupts the turn and keeps the session, writing the provider's stop
  key (`GET /keys` → `stop`: Esc for Claude Code) to the agent's terminal,
  the agent keys' **Stop** that Chat does not show. Only on the session on
  screen, through its Agent socket; with none it says so. Close session is
  not a stop: the usability sweep (2026-12-14) found every persona would tap
  Close session to stop a working agent until Stop was there;
- all four git steps, the next one marked;
- under *This phone*, **Shared files** first (where people look for it from
  a session: 14 of 20 in the first-click test), then Recently closed, Keys…;
- *Chat text* (the reader's A− / A+, side by side);
- *Classic layout*.

On Chat, while the agent works, **■ Stop** sits above the message box at
the left, 44 px, with *Stops what it's doing now. The session stays.* beside
it: the same Stop, one tap (`chatStopSync`). It shows only on the session on
screen, never a peer's, and goes when the turn ends; the Agent tab has its
own Stop key. It is never under Send (the other end of the box).

The Sessions sheet switches sessions. In the Flock its footer is
**Recently closed** and Done: New session is Home's + and box, Shared files
is in the session's ⋯ and Home ⋯ (in the first-click test nobody took the
Sessions sheet for either). The classic layout, where it is the hub, keeps
all four.

The voice ⚙ sits beside the mic. The terminal socket follows the session on
screen (`connect()` refuses any other), and Send goes only to that session.

Home's ⋯ holds New session, Shared files, Recently closed, Voice, the
terminal-first switch, the layout switch, and the page notification button
(moved there from the Sessions sheet). The name in a session's header still
opens the numbered **Sessions** sheet that voice's "session 2" uses.

`?s=<title>` opens that session's screen, and back goes to Home. The link
is dropped from the address once used, so a reload starts on Home. Browser
Forward after Back reopens the session. On phones in landscape the tabs share
the header row and Home uses the width: two columns of cards, the first
Needs-you card beside the next ones; headings, the summary line and **Show N
more** span both. The Diff tab is monospace. On screens 760 px and wider, Home,
the sheets and Chat sit in one centred column.

**One session at a time.** `?layout=one`, or ⋯ → *One session at a time*
on the Flock layout's Home, gives the page described below, element for
element: one session on screen and the others behind its name (0.24 called
it the classic layout and stored it as `classic`, which still opens it). ⋯ →
*Standard layout* comes back.

### The classic layout and the parts both layouts share

A single full-screen terminal for phones: session picker, state dot and chip,
Agent/Terminal/Diff tabs, a `+` that starts a session, and a soft-key bar (esc,
sticky ctrl, tab, arrows, enter — the sticky ctrl folds the next key into a
control code). The top bar is one row, always: the picker's name is what gives
(it ellipsizes), and under ~200 px of picker — a phone in portrait — the state
chip hides and the dot alone carries the tone. While the compose box has focus
the voice strip (its *Tap to hear …* block included) leaves the screen to the
terminal and the keyboard, and the key bar drops its home-bar inset while the
keyboard is up (iOS keeps reporting the inset; it left a band between the keys
and the keyboard). It uses the same WebSockets
and session list as the desktop UI, remembers your last session, and accepts
`?s=<title>` to deep-link one. The server prints the `/m` URL (and a QR code in
tailscale mode) shortly after startup — the banner probe (like the other
non-critical warmups: paste cleanup, scroll-speed apply) runs as a background
task so the server answers its first request immediately instead of blocking
on shell-outs that can hang; the banner may therefore print after the server
is already serving. The copy of that banner written to the server log
(the Settings → Health → System logs pane, `GET /api/logs`) is redacted — no token, no
QR; the full banner appears only on the operator's console.

**Reading a session full screen** — **Aa** at the terminal's top right
opens the reader: the session's whole text as a page in place of the bars,
the terminal and the key bar (`#app.reading`), in a size you pick (**A−** / **A+**, remembered per phone), scrolled
natively. On the Agent tab it is the conversation (`GET
/api/instances/<title>/history?pane=agent` — the provider transcript, drawn
as *You* / *Claude* turns with light markdown: headings, lists, `code`,
**bold**, code blocks that scroll sideways, and tables drawn as tables, as in
Chat above); with no transcript,
or on the Terminal tab (`pane=shell`), the pane's tmux scrollback wrapped to
the screen, a TUI's rules and box sides taken off. With no history on the
server (a peer's row) it reads what the phone's terminal holds. It opens at
the newest text (the last 60 turns / 1,500 lines; **Show earlier** adds
more) and follows new output every 3 s while you are at the bottom; scrolled
up it holds still and **↓ Latest** goes back down. The compose box (📎,
Send, 🎙) stays under it, so you can answer while you read: Send goes to the
session as it does from the terminal, takes the page down to the newest line
and reads again a beat later, and a keyboard coming up keeps a page that was
at the bottom on its newest line. **Done**, Back or Esc closes it; the sheets
(an ask, ⋯) still come up over it.

**Loading and losing the server** — until the first session list arrives
the picker reads *Loading sessions…* (not *no sessions*). Only a good answer
replaces the list: a sign-in lapse, a server error or no answer keeps the last
list and the open terminal, and two failed polls in a row put *Couldn't reach
MindFlock. Is it still running?* on the status line until one succeeds.

**Sessions and their actions** — the picker is a button that opens a
**Sessions** sheet, attention first; each row reads like the rail's: a tone dot,
the name, the state word, the rail's zone chip (⛔ / ! / **plan · n** / 🛡 / ✓,
the same rules; a block counts as seen once the session is opened on the
phone) and the repo. When the current session's agent waits on Go for its
plan, a card under the header lists the plan and offers **Go** and **Go — only
the planned files** (the Map's own `code-map/live` and `code-map/go`). The words and tones are the rail's one
state table ([One session state](#one-session-state)) copied into
`mobile.js` `SESSION_STATES`: *Starting*, *Working*, *Question* / *Pre-commit
failed* / *Checks failing* / *Setup failed*, *Idle*, *Waits · account limit*
(*, resumes HH:MM*), *Offline*, plus *Paused*, *Missing* and *Sleeping* (with
a **Wake** action in its sheet) outside the table, and Verify's *Verifying* /
*Confirm verified* / *Verify failed* / *Verify blocked* / *Verified*;
CSS classes `tone-muted|working|attention|neutral|waiting|broken`, plus
`tone-verifying|verified` for Verify's own two. A verify waiting on you puts
its steps and **Confirm verified** / **Not verified…** on a card under the
header and under its row in the Sessions sheet ([Verify on the
phone](#verify-on-the-phone)). A row's
**⋯** (or a long press on it), or the header's **⋯** for the current session,
opens its actions: **Restart** (only when offline — `POST /revive`),
**Verify** / **Verify again** (only while no verify runs or waits on you —
`POST /verify`),
**Resume session** (only on a paused session — the phone has no Pause, as the
desktop's menus don't; the palette, `mindflock pause` and the API still
pause), **Close**
(stops the agent and moves it to Recently closed; toast *Closed — reopen from
Recently closed*) and **Delete…**, which
asks on an inline strip (*Removes the worktree and branch*, focus on Cancel) and
answers a 409 with *Folder in use by &lt;names&gt;. Close those first.*

**Verify and routes from the phone (2026-11-10).** The same sheet shows what
the session's route or Verify waits on, the reason in the server's words, and
the person's steps (each with *Look for: <expect>* and *Why it's yours:
<why>*; a failed Verify shows *What failed* instead). A Verify that is running
or waiting on you sits at the top of the sheet; a plain **Verify** sits after
Restart / Wake / Resume and is hidden while the session is offline or
starting. By Verify state: needs you — **Confirm verified**, **Not
verified…** (the note is typed in the sheet, `#ask-field`); verifying —
**Stop verifying**; failed — **Verify again**, **Let its agent fix it**;
blocked — **Verify again**; nothing running or passed — **Verify** / **Verify
again** (`POST /api/instances/{t}/verify`, `/api/test-plans/{plan}/confirm`,
`/fix {in_session: true}`, `/cancel`). A route reads *Route “<name>” · <stop
state>* with its reason (`flight.step.note`, else `failed_reason`, else the
route's reason): a halted stop offers **Retry** / **Skip**, a paused route
**Carry on** (a halt point reads *Paused before <stop>*), a Wait for me stop
**Done** / **Skip**, and a Verify stop waiting on you **Skip** only, pointing
to its Verify. A refusal stays in the sheet with the server's sentence. The
hints name the button under ⋯ (Confirm verified / Not verified…, Verify
again, Retry or Skip, Carry on), never "on the desktop".

**Recently closed** (from the actions sheet or the Sessions sheet) lists
`GET /api/recently-closed` with **Reopen** — this computer's closed sessions and,
read in parallel through `/api/devices/<device>/fwd/…`, those of every connected
computer (the `connected` rows of `GET /api/devices`, as the New sheet's **Run
on**), merged newest first. With more than one computer each other computer's rows
name it in the sub line (*branch · Mac-mini · 3h ago*; this computer's stay
unnamed). A computer that fails, or takes longer than 8 s, costs only its own
rows and one quiet line (*couldn't reach Mac-mini*); a stale answer from an
earlier opening is dropped. **Reopen** reads *Reopening…* until the session
is back (and *Reopen* again if it fails). **Reopen** on another computer's row posts
`/api/devices/<device>/fwd/api/recently-closed/<id>/reopen`, so the session
comes back on the computer it was closed on and is selected as
`<device>::<title>` once it is listed. With no second computer the sheet is the
single list it always was. No `confirm()`/`prompt()`/`alert()`
anywhere on the page — every question is a sheet.

**Scrolling** — swipe up/down on the terminal to scroll history, natural
direction (content follows the finger). The agent TUI lives on tmux's alt
screen, so there is no local xterm scrollback to swipe through; instead a
vertical one-finger drag is translated into SGR mouse-wheel ticks sent down the
PTY and tmux (`mouse on`) scrolls its copy-mode history — the same mechanism
the desktop grid uses for the mouse wheel (and the desktop grid now accepts
touch drags the same way, for tablets). Taps, pinches, and horizontal gestures
pass through untouched, so tapping the terminal still raises the keyboard for
raw keystroke mode.

The phone has its **own scroll speed**, apart from the desktop's wheel speed:
**⋯ → Scroll speed** (the last row of the actions sheet, with or without a
session open) shows *3 lines per row dragged (default)*; tapping it unfolds
steps **1 2 3 4 6 8** (lines scrolled per terminal row the finger drags). The
tapped step applies to the next drag and is saved as the synced setting
`ui.mobile_scroll_speed` (`POST /api/mobile-scroll-speed`), so it survives the
phone clearing its site data and follows the person to their other devices; a
failed save puts the old step back with *Couldn't save the scroll speed*.
Because tmux scrolls every wheel tick by the desktop's speed (a global
binding: `max(1, round(speed))` lines a tick), the phone sends
`rows dragged × phone speed ÷ lines per tick` ticks, carrying the part of a
tick left over to the next move so a slow drag still moves and a speed below
the desktop's lines per tick scrolls in that many lines at a time. The phone
reads the desktop's lines per tick from `GET /api/mobile-scroll-speed` when it
loads, when ⋯ opens and on a drag a minute after the last read, so changing
the desktop speed no longer changes how the phone scrolls. The default (3)
is how the phone felt before it had its own setting, at the desktop default
of 1.

**Compose box** — a normal phone text field between the terminal and the
soft-key bar: type or paste with full native autocorrect/clipboard support,
then **Send** (or Enter) delivers the whole draft to the PTY followed by Enter.
Shift+Enter inserts a newline in the draft, an empty Send just presses Enter
(confirming TUI prompts), and the field keeps focus after sending so the
keyboard stays up. The soft-key bar still acts on the PTY directly while
composing — arrows and sticky ctrl work mid-draft.

**Diff tab** — a third tab beside Agent/Terminal showing the session's diff, so a
phone can *approve* work and not just unblock it. It reads the same
`GET /api/instances/<title>/diff` the desktop Diff tab does, with the same two
baselines behind one button: **All changes** (`base=fork` — everything vs the
branch's fork point, matching the header badge) and **Uncommitted**
(`base=head`), persisted per browser under the same `mf_diffbase` key.
Switching session or baseline clears the old diff and says *Loading diff…*
until the new one arrives. Unified
only — a split view needs width a phone hasn't got — colorized like the desktop
(`@@` cyan, `+` green, `-` red), with each file's name lifted out of its
`diff --git` line into a header that sticks while its hunks scroll past. Long
lines scroll sideways inside the panel rather than wrapping (a wrapped diff line
loses its shape) and the page itself never scrolls horizontally. Very large
diffs are truncated with a note pointing at the desktop. The Diff panel is a
*view*, not another terminal: the PTY stays attached behind it, so switching
back is instant, and the git action bar stays visible (with its status toast
following you into the tab) because reading the diff is exactly when you decide
to push.

**Git workflow action bar** — a **Commit / Push / PR / Merge** button row that
brings the desktop pane header's guided flow to a phone, so the whole git
loop is drivable from mobile. The buttons hit the same
`/api/instances/<title>/{commit,push-branch,make-pr,merge-pr}` endpoints the
desktop uses, and `nextAct()` mirrors the desktop's stage logic to **highlight
the one recommended next step** for the session's current stage (agent →
Commit, committed → Push, pushed → PR, PR open → Merge). **Commit** opens a
bottom-sheet commit-message dialog; **Merge** asks first on a sheet (*Merge this
PR?*). **Push** honors the O3 soft gate like the desktop `pushSession` flow: a
`409` for checks that haven't passed opens a sheet whose **Push anyway**
re-pushes the same session with `{force: true}`. A red-zone `409`
(`red_zone_breaches`) on Push / PR / Merge is explained on the same sheet in the
desktop's words; the override itself is desktop-only for now. After a PR opens
the phone resets the stage (`POST /reset-stage`), as the desktop does. One git
request runs at a time: the bar is off until the server answers, so a double
tap can't push twice. A failure (git's own message) stays on the status line
until your next action rather than fading after a moment, a request that got
no answer says *Couldn't reach MindFlock. Is it still running?* instead of the
browser's *Load failed*, and a failed commit keeps its message in the box.

**New session (`+`)** — the `+` in the top bar (and the "No sessions yet" line,
which is itself the button) opens a bottom sheet that starts a session from the
phone. Two screens, one input each:

1. **What do you want to work on?** — one sentence. It goes to
   `POST /api/session-plan`, which reads the filesystem, asks the flock's own
   coding CLI one headless question and answers with the New Session form's own
   fields. The button reads *Reading…*, then *Still reading…* after 8s (the same
   relabel the desktop's Describe box does), because that is a real model turn
   and takes ~10-25s.
2. **Review** — an editable **Name**, the **Folder**, one line saying the mode
   ("work happens in the folder directly" / "in a new worktree" / "a new
   folder"), the server's own note, a **Model** select, and the typed sentence
   as the session's editable **first prompt**. **Start session** posts it to the
   unchanged `POST /api/instances`.

Almost none of the desktop dialog comes to the phone — no templates, no folder
combobox, no Browse tree, no provisioning, no workspace strategy, no launch
flags, no account picker. Every one of those has a working default, and the way
to inherit a default is to *send no key at all*, so the create posts five keys
(`title`, `repo_path`, `prompt`, `in_place`, `init_repo`) and the session that
comes up is the one the desktop would have made with nobody touching Advanced.
Three more ride along only when they mean something: `create_folder` for a
folder that is not there yet (past the confirm tick below), `profile_model` for
a model actually picked, and `start_anyway` after the low-memory confirm.

**Model.** The phone's create sends no `program`, so the session runs the target
computer's default agent. The review screen asks that computer's
`GET /api/providers` which agent that is (`default_name`) and what it can start
on (its `models`: Fable, Opus, Sonnet, Haiku for Claude), and shows a **Model**
select when there is anything to pick. It starts on **Default (agent's own)**,
which sends no `profile_model` at all, so the agent uses whatever it normally
uses; the pick resets every time the sheet opens, and a pick is only sent if
the agent on the chosen computer offers it. An agent with no models, an older
server, or a default account that is an API-key / OpenRouter one (it names its
own models) leaves the select hidden.

**Which computer.** When another MindFlock computer on the tailnet is connected
(paired, remote control on, answering — the same `connected` rows of
`GET /api/devices` the desktop dialog's computer select offers), screen 1 grows a
**Run on** select: this computer, then each connected computer by hostname (the
MagicDNS key when two share a hostname). With no second computer it stays hidden.
It sits on screen 1, before Continue, because the plan is read *on* the chosen
computer: the plan, the folder list and the create all go through
`/api/devices/<device>/fwd/…`, so the folders on offer are that computer's and the
session is born there. The review screen then labels the folder *Folder on* the computer's name, the
new-folder tick names the computer the folder is left on, and the session is
selected under its namespaced `<device>::<title>` once it lands. The pick is
kept across openings of the sheet, and falls back to this computer if the picked
one stops being connected.

**New folder.** The folder list (below) starts with a **+ New folder…** row. It
asks for a **name** — one path segment: not blank, no `/` or `\`, not `.` or
`..`, no leading `-` or spaces, at most 100 characters — and where it goes,
**picked** from what the target computer itself reported: its `$HOME` and the
folder each suggested row sits in. Never a typed path, so the folder is always
`<picked parent>/<name>`, absolute. **Continue** asks that computer
(`GET /api/repos/check`) whether the folder is already there — if it is, it
says so and you pick it from the list instead — and otherwise shows the review
for a folder that is **not there yet**, in place, with a git repo made inside
(`init_repo`, the same shape as the plan route's `new:<name>`). Nothing is
created until Start, past the confirm tick.

**Confirming a new folder.** When the folder does not exist yet
(`folder_exists: false`: the plan route's `new:<name>` answer, or **New
folder…**), the review screen shows a checkbox naming that folder,
defaulted **off**, and **Start session refuses while it is unticked** — with a
sentence saying which folder it would create, not a greyed-out button. Creating
a directory is the one thing a plan proposes that outlives the session and that
closing it never takes back: a worktree goes when the session does, but nobody
comes back for the folder. This is *not* the same question as the desktop's
"Create a git repo in this folder" (`init_repo`, a `git init`) — both can be
true at once, and the tick's own copy says so. Once ticked, the create carries
`create_folder: true`; without it the server refuses a missing folder
(`400 no_folder`), which is how a plan's new folder used to fail on the phone
with "No folder at …".

**No model? Not a dead end.** `POST /api/session-plan` answers **502** with one
human sentence when the CLI is missing, times out, or answers unreadably. The
sheet shows that sentence and falls back, in place, to a tap-list of folders from
`GET /api/repos/suggest` — the same rows the desktop dialog's suggestion chips
show. The typed sentence still becomes the prompt. That list is also reachable
deliberately from the review screen (tap the folder row), so a plan that picked
the wrong repo is correctable without walking to a desktop.

**No folder name ever reaches `POST /api/instances`.** There is no free-text
folder field on this page, on purpose: `_prepare_plain_repo` realpaths whatever
it is handed against the *server's* cwd and then `makedirs` it, which is how
typing `api` once created a `MindFlock/api` directory. Every folder here is
either a plan's `repo_path` (the model answers with the **number** of a row in a
menu the server built by walking the filesystem — it never writes a path), a
row of `/api/repos/suggest`, or **New folder…**'s picked parent plus a
validated one-segment name, and Start refuses anything that isn't absolute
anyway. The create answers **202**, so the new session is selected from the next
poll tick, when its row actually appears in the list.

### Keys, the agent's keys, the reader's rows and paired phones

**The key bar is yours to arrange** (⋯ → *Keys*, `mobile-keys.js`). The
editor lists every key with ↑ / ↓ to move it, *Hide* / *Show*, and *Remove*
on keys you added. Built-in keys that start hidden: Alt, Shift+Tab, Home, End,
PgUp, PgDn, Ctrl+C, Ctrl+D, Ctrl+R, Ctrl+L, Ctrl+Z. *Add a key* takes a
**key combo** (`ctrl+c`, `alt+b`, `shift+tab`, `ctrl+up`, `f5`, `esc`;
`+` or `-` between the parts) or a **text snippet** (sent as typed; tick
*Press Enter after* to submit it), with an optional label. The layout is
stored in this browser only (`localStorage` `mf_m_keys`), and nothing is
stored while it equals the default, which is exactly the old bar: esc, ctrl,
tab, ↑ ↓ ← →, ⏎. *Reset* goes back to it.

**Ctrl and Alt lock.** Tap once and the next key (a soft key or a letter on
the phone keyboard) gets the modifier, then it lets go, as before. Tap twice
quickly (within 0.45 s) and it stays down, underlined, until you tap it again.

**The agent's keys** (the row above the key bar, on the Agent tab while you
watch the terminal). While the agent works it shows **Stop**, with the key it
sends underneath ("Esc", or "Ctrl+C" for goose). While a dialog the server
can parse is up, the row is that dialog's own answers instead (**Yes**,
**Always**, **No**, or a question's choices), each with its key, sent
through `/answer` pinned to that dialog. The keys come from the server
(`GET /api/instances/<t>/keys`, `core/mobile_keys.py`), which reads them from
the session's provider: Stop from the interrupt hint the CLI prints while it
works, the answers from the provider's dialog parser. Nothing about a
particular CLI is written in the page. A CLI that declares no interrupt hint
(aider, gemini) still gets Stop as Esc. Unticking *Agent keys above the bar* in
the Keys editor turns the row off for this browser.

**The reader's rows** (*Aa*, `mobile-reader.js`). Where the server serves the
structured transcript (`GET /api/instances/<t>/conversation`), the reader
shows the agent's conversation as rows instead of flattened text:

- *You*: what you sent (a queued message says so, and so does a picture you
  pasted with it).
- A **work row**: every tool call, edit and note between your message and the
  answer, as one collapsed row ("6 steps · 2 files edited · 1 failed", and the
  tools it used). Tap to open the steps. An edit opens to a compact diff (40
  lines at most; the rest is counted, "in the Diff tab").
- A **checklist**: the agent's to-do list as it ended, with ticks.
- The **answer**: a finished turn ends on what the agent said last.

While the agent is still on the newest turn, each run of work and each thing
it says shows as it comes. Refreshes ask only for what is past the last
offset read. **Fallback:** on a server without that endpoint (it answers a
plain 404), for a CLI the server has no transcript decoder for, before the
CLI has written a transcript (no conversation id yet), on another
computer's session, or when the fetch fails before anything was shown, the
reader shows the flattened text exactly as before. The compose box under the
reader is unchanged.

**A repository's commands waiting for your approval.** When the row's
`setup` (or `check`) reads state `approval`, a card under the route card
says so, shows the exact text that would run and its hash prefix, and answers
it (*Approve and run* / *Don't run*: `POST /api/setup-trust/approve` |
`/decline`). A server without setup approvals never sends that state and the
card never shows.

**Paired phones** (⋯ → *Paired phones*). Every phone signed in with a link of
its own is listed with its name (from its browser, e.g. "iPhone · Safari";
tap *Rename* to change it), when it was last seen, and *Sign out* (asks once
inline) which signs out that phone alone. This phone is marked *(this
phone)*. A phone that loads `/m` signed in with the old shared access token
is moved onto a sign-in of its own on that visit, and the page says so.
How the links work is in [docs/web-api.md, "Paired phones"](web-api.md#paired-phones).
While *Each phone signs in on its own* is off on the computer (the default),
the sheet says so and links work as before.

### A session is asking you something

When a session waits on you — a permission prompt or other dialog, or a reply
that ended with a question in plain prose that nobody has typed to since (the
server's `asking` on each `GET /api/instances` row) — the phone has an **ask
sheet** in the middle of the screen, over whatever else is open. It opens
**by itself only for a real dialog** (a prompt drawn on the screen that the
server parsed: a permission, a plan approval, Claude's select questions — not
one it could not parse, which keeps its chip and notification). A question in prose
never pops up on its own — a reply that merely says "question" is not a
prompt: it keeps its **Question** chip on the row, its notification and its
ntfy push, and its sheet opens when you tap the row or the notification. It
shows the session's number (the Sessions sheet's, so "session two" by
voice is the same one; in the Flock only while voice is on, so it never
sits beside *1 of 3* for a hand that taps) and name, the kind of ask (**Permission**, **Question**,
**Plan approval**, plus *from &lt;agent&gt;* for a background sub-agent's
prompt), the question, and the command in monospace. Then the way to answer it
right there:

- **A dialog the server parsed** — its options as buttons. A tap posts
  `POST /answer {keys, dialog_id, by: "user"}` pinned to the dialog it read;
  a dialog that changed meanwhile (409 `dialog_changed`) is re-read and the new
  prompt shown with a note; one answered elsewhere (409 `dialog_answered`)
  says *Already answered*.
- **Claude's select questions** (AskUserQuestion; `GET /dialog` says
  `kind: "select"`) — answered step by step in the same sheet, which never
  closes mid-way. A row of steps like Claude's tabs (done ✓, the active one
  outlined, Submit last), the question, then:
  - *single-select*: the options with their descriptions as buttons; a tap
    posts the option's digit (`POST /answer {keys, dialog_id, by: "user"}`)
    and the next step is read into the sheet (the same id still on screen a
    moment later is waited out; a lone question is submitted at once);
  - *multi-select*: checkboxes ticked on the phone, then the step's primary
    button — labelled from the dialog's `button`, **Next ›** or **Submit ›**
    — posts the digits whose state differs from the server's `checked`
    followed by `nav.next`, in one `/answer`;
  - **‹ Back** (`nav.prev`) from the second step on, on the left of the
    step's row;
  - the *review* step: your answers listed, then one row — **‹** (Back), a
    plain **Cancel** and one primary **Submit answers** (their digits; no
    numbered rows, no digit badges);
  - *Type something*: a tap opens the field; **Send** posts its keys, then
    `{text, keys: ["Enter"]}`, both pinned to the same `dialog_id` (it holds
    while the row is typed into). Options are always posted with their own
    `keys` (with Claude's cursor on the text row they read `["Up", "1"]`);
  - *Chat about this*: the field too; **Send** posts its digit, then the words
    go as a prompt (`POST /send {text, dialog_safe: true}`, a dialog still up
    for a moment waited out).

  A 409 `dialog_changed` inside the flow is just the next step, never an
  error; no dialog any more (204) is the question answered, and the sheet
  moves on. By voice (the sheet's 🎙, or voice reading the question — which
  shows it here even with the pop-up off): a number or an option's own words
  answer the shown step through the router (`POST /api/voice/route`; the
  number, *yes* / *no*, or the label when it cannot say; a free-text answer
  the router makes carries its `text`), on a multi-select they tick the box
  and say so; *next* and *back* are the buttons; *submit* / *done* before the
  review run **Next** up to it; *submit* / *yes* on the review submits,
  *cancel* / *no* cancels; *type something* /
  *chat about this* open the field and dictate into it — *over* sends it.
  After each spoken step the next one is read and listened for; the end is
  *Answered.*

  **Speech stops when you act.** Any tap on the sheet — an option, a box,
  **Back** / **Next** / **Submit answers**, **Send**, **Later**, the ‹ ›
  stepper — or a keystroke in its field cuts what is being read about the
  ask shown and drops its queued lines (another session's lines keep their
  place), and voice stops listening for its answer (words in the field
  stay). For 3 s after a tap nothing new is read from the sheet: the step
  it moves to is on the screen under your hand, and the poll never reads
  that step later either. While the sheet reads, its 🎙 cuts the reading
  and listens at once (barge-in, below).
- **A dialog it could not parse** — **Open the session**, and a line saying the
  prompt needs the terminal.
- **A question in prose** (opened by its row or notification) — a field and
  **Send** (`POST /send {text, dialog_safe: true}`, plus `say: true` with
  Spoken replies on *Everything*), plus **Open the session**. If a dialog came up in the
  meantime (409 `in_dialog`) the sheet shows that dialog instead and keeps your
  words in the field.

**Later** puts the ask off: a prose question is dismissed on the server
(`POST /asking/dismiss`, so it stops being "asking" everywhere), a dialog is
snoozed on this phone by its id (a new dialog from the same session still pops
up). A tap outside the sheet, the phone's Back and Esc do the same. Several
sessions on a dialog → one sheet with **1 of N** and ‹ › — the oldest first;
answering one moves on to the next (a prose question is in that count only
while it is the one shown). The sheet does not open for a dialog you put off
or already answered, nor while you are typing into that session's compose box
(it opens once you stop), and not by itself at all with the ask pop-up
setting off (`notifications.ask_popup`, read from `GET /api/notify/ntfy`; on
when absent) — that setting is the switch for dialogs. Whatever that setting says, an asking
row in the Sessions sheet reads **Asks permission** (a dialog) or **Question**
(prose), the desktop's words, with the ask under it (a prose question no
longer reads *Idle*), tapping it opens the session with its
ask sheet on top, and the tab's title counts the asking sessions
(`(2) MindFlock — Mobile`). The events socket's `session.question` / clarify
frames bring asks at once (the 4 s session poll catches the rest); its
`session.answered` takes the session's ask off the sheet, its row and the
Home's "needs you" count in the same moment, wherever it was answered
(`MindFlockHome.answered`: that session's waiting card stays off the count
while the server still lists it, 15 s at most), and `decisions.changed`
re-reads the count now.

**Answering by voice.** The sheet's 🎙 listens for the answer to the ask shown
(it selects that session first — voice follows the selection). A dialog goes
through the voice dialog mode: *yes* / *no* / *always* (said, never implied) /
an option's number when the options are not a permission, under **Approve
dialogs by voice** (off → *tap an answer*). A prose question is dictated into
the sheet's field with the radio words — *over* sends it (a dictated answer
asks for a spoken reply, like any dictated prompt with Spoken replies on)
and, the sheet closed, listening goes on into the compose box (the sheet's
🎙 is a continuous listen, below); *over and out* sends it and stops;
*disregard* clears it; *submit* is just a word. Inside the sheet every phrase
is the answer's words, never a command. The strip's state
is mirrored on the sheet while it is open. A push's tap (`/m?s=<title>&voice=1`)
opens that session's sheet — even with the pop-up off — with **Hear it and
answer by voice**: one tap reads the question name first and listens (12 s, one
*Still there?* retry), replacing the strip's *Tap to hear*. With voice already
on and Spoken replies on (or on *Everything*, voice on or off), another
session's new ask is read aloud once, name first, in the one speech queue,
without listening (that would change what "yes" means mid-conversation); the
voice session's own ask is read by its own loop, never twice, and on
*Everything* a prose question is its turn's spoken line, read already.

**Notifications while the page is open.** The Sessions sheet has **Notify me
when a session asks**: it asks the browser for permission, then a new ask on a
hidden page raises a notification (once per ask, tagged per session), and
tapping it focuses the page with that ask's sheet open; once granted the same
row turns them off and on for this browser. A visible page buzzes instead
(`navigator.vibrate`, not while the mic is listening). What the phone can do
is said under the button:

- **Android Chrome** shows page notifications only through a service worker;
  the page registers `/mobile-sw.js` (scope `/m`) when notifications are
  allowed and shows them through it, falling back to `new Notification` (which
  desktop browsers and Firefox accept). A backgrounded tab is polled every 10 s
  while notifications are on, and Android freezes a long-hidden tab — a
  closed or frozen page notifies nobody.
- **iPhone / iPad**: only a web app added to the Home Screen (Share → Add to
  Home Screen, iOS 16.4+) can notify at all, and even then only through a
  service worker; a Safari tab cannot. The page says so instead of offering
  the button.
- Everywhere, the server's **ntfy** pushes (rule *needs input*, now also for
  prose questions with the question as the body, tap → the deep link above)
  are what reach a phone whose page is closed; when ntfy is active the row
  notes that both would arrive.

### Voice: talking to a session

The phone page can hold a spoken conversation with a session: you dictate a
prompt, hear what the session is doing, and when it finishes or asks a
question you hear that too and answer by voice. Speech runs on the phone's
own engines (Web Speech recognition and `speechSynthesis` — no key, no
subscription, no server compute); the *words* come from the session you
already pay for, which writes its own spoken line (below). Nothing here
spends a model call unless you ask for a summary.

**Starting.** Tap the mic (🎙, right of **Send**). The tap primes speech
output (iOS and Android speak nothing until the first `speak()` runs inside
a tap; the same tap sets `navigator.audioSession.type` to `"playback"` so the
silent switch does not mute the page — or to `"play-and-record"` when this
page may open the microphone itself: recognition on the server, the
fallback to it, the wake word; iOS refuses capture under `"playback"` with
*InvalidStateError: audio session category is not compatible with audio
capture*, and the server recognizer sets `"play-and-record"` again right
before it asks for the microphone), takes a screen wake lock, turns voice
mode on for the selected session (`POST /api/instances/<title>/voice
{on: true}`), opens the events socket and listens — 15 s for a first word,
then for as long as you keep talking (Android buzzes 30 ms). With **Hold to
talk** (the ⚙ sheet's *Push to talk*) that first tap only turns voice on;
you then press and hold the mic to talk. A **voice
strip** appears above the composer. It says **one word and nothing else**:
*Listening…* while the mic listens, *Speaking…* while a line is said (the
whole line, every sentence of it), *Sending…* for the moment a prompt is on
its way (shown the moment *over* / *over and out* is heard, before `/end`
returns; a send to another session is a caption here, never spoken), *Quiet.* for a moment after a hush,
*Heard nothing.* for a moment when a listening window closed without a word
(a cue, never a silent blank), and
otherwise nothing — never the words it hears (they are in the box already,
as you speak), never the line being said, no hints; one line, so nothing
on the strip pops up or grows as words are typed or a line plays. Beside
it, **Cancel** (and **Stop talking** while a line plays). The strip is a
row only while it has something to say — a word, Cancel, Stop talking, *Tap
to hear*, an error (`voiceStripSync`); voice on and quiet (*Your turn*) it
takes no row at all. The **⚙** that opens the voice sheet sits last on the
soft-key bar while voice is on, never on a row of its own. The
hints and the words so far still reach the ask sheet's voice line, which is
unchanged. **The mic is still:** while it records, a constant thin red ring
round the 🎙 (and the ask sheet's) whose opacity alone eases (150 ms) between
three steps — quiet, hearing you, loud — from the voice's level, up in
~80 ms (alive on the first syllable) and down over ~300 ms (no flicker
between words); no scale, no pulse, no halo that bounces with the voice. The
wake word's standby is a small grey dot, a line being said a still accent
dot. The level meter (a thin bar along the strip's top edge, never a row of
its own) shows only while the ⚙ sheet is open. Voice follows the
**selected** session: picking another session in the Sessions sheet (or
saying "switch to <name>", "session two", "next session") moves the
conversation there; the flag of the session you left stays on. The Sessions
sheet numbers its rows **1, 2, 3…** in the order shown (attention first),
and that order holds while the sheet is open — a row that changes state
does not jump, a new session is added at the end — so the number you read
is the number you say. With voice on the sheet says so under the list
(*Say "session 2" or "next session" to switch…*). **On iPhone, open `/m` in a Safari tab.** iOS has speech
recognition only there (WebKit bug 225298): the home-screen icon, and every
other iOS browser, can speak but cannot hear you, and the page says so on the
first mic tap — a **Voice needs Safari: open this page in a Safari tab**
banner with this page's URL and **Copy**. Without a recognizer the mic still
turns voice on as a read-aloud mode (*No speech recognition here — replies
are still read aloud*): replies and dialogs are spoken, nothing listens.
Server recognition (Settings → Voice, `voice.stt = "server"`)
is what lets the home-screen icon hear you: the page then records a clip
and sends it to the server's recognizer instead, and the
Safari banner goes away. Diagnostics (below) names the adapter in use.
The clip is **16-bit PCM mono WAV at 16 kHz** (`Content-Type: audio/wav`) in
every browser: the server's built-in recognizers — Windows' System.Speech and
macOS' Speech framework, which work on a fresh install with no model
download — need plain PCM, and faster-whisper and OpenAI take WAV too, while
`MediaRecorder` only makes webm/opus (Chrome) or mp4/AAC (Safari). So the
page pulls the samples off its one `AudioContext` (made inside the tap),
**off the main thread** where it can: one capture graph per microphone
stream (`capFor`) — the stream → an `AudioWorkletNode("voice-capture")` → a
muted gain → the destination (Chrome does not run a processor that reaches
nothing) — built once and kept while the stream is warm, closed by
`micStop` (release, a lost mic, a re-ask). Its processor is the page's own
hand-written **`/mobile-capture-worklet.js`** (served as it is from
`backend/web/static/` — not the desktop's Vite-built
`/voice-capture-worklet.js`, which every build rewrites): channel 0
downsampled to 16 kHz *as it records* by the page's Blackman-windowed sinc
made continuous across render quanta (no chunk-edge effects), posted in
fixed blocks of 680 samples (`VOICE_CAP_BLOCK`, 42.5 ms) with the worklet's
`currentTime`. The recorder, its carried phrase, the meter and the wake
word's standby each **tap** the one graph (`capTap`) in their own block size
— the recorder 2 × 680 (85 ms, as ScriptProcessor(4096) at 48 kHz), the
standby 680 (as `VOICE_WAKE_BLOCK` 2048) — through a ScriptProcessor-shaped
event, so nothing downstream changed and no graph is made or torn down
between a standby and a listen. With no tap for 1 s (`VOICE_CAP_IDLE_MS`)
the worklet stops posting until the next tap. The module is added once per
AudioContext (`capLoad`) — already in the gesture that primes voice
(`voicePrime`, when the page may record), so the first press finds it
loaded; a start still waits for it at most 1.5 s (`VOICE_CAP_LOAD_MS`) and
records with the fallback past that (the next start gets the worklet).
Recognition is warmed on a config read too: with voice on, a streaming
server recognizer and `server_ready.stt_loaded` false, a stream is opened
and DELETEd at once (`voiceSttWarm`, at most once a minute), which loads
the model in the background — an older server, without `stt_loaded`, is
left alone. A busy main thread now delays the
blocks but never drops them. **The ScriptProcessor fallback** — the old
code path unchanged, one `ScriptProcessorNode(4096, 1, 1)` graph per
consumer — runs with no `AudioWorkletNode` / `ctx.audioWorklet` (iOS Safari
before 14.5), when `addModule` rejects, the node can't be made or
`onprocessorerror` fires (from then on), and when `localStorage`
**`cs_voice_worklet`** is `"0"` (or `"false"`) — the escape hatch for a phone
where the worklet misbehaves. There each block's first channel is kept; when
the clip ends they are joined, resampled
to 16 kHz, clamped and written behind the 44-byte RIFF header — the same
clip as the desktop app's fallback recorder (`lib/wavRecorder.ts`). The resampling is
anti-aliased: the browser's own resampler first (an
`OfflineAudioContext(1, n × 16000 / rate, 16000)` rendering the clip through
a buffer source), and where that is missing, refuses the rate, fails or
takes over 5 s, a low-pass decimator in the page — each output sample is a
windowed-sinc (Blackman) weighted average of the input samples around it,
cut off at 0.45 of 16 kHz — so sound above the clip's 8 kHz Nyquist is
filtered out instead of folding back into the speech band as noise (plain
interpolation, the old way, let it fold back at full level). Speech up to
about 6 kHz keeps its level. The RMS of those blocks drives the level meter
and the silence detector: 1.1 s of quiet after speech ends the clip, so a
phrase arrives sooner (a tap ends it at once, 12 s or the listening window
is the cap, and a clip that heard no speech is dropped).
When the server streams (`GET /api/voice` → `server_ready.stt_stream: true`,
the local whisper backend) the words appear **while you speak**: the tap
opens a stream (`POST /api/voice/stream {lang}` → `{id}`), and the phrase
goes out in chunks of 16 kHz WAV (`POST /api/voice/stream/{id}/chunk` →
`{committed, partial, ms}`) — one request at a time, so a slow server gets
fewer, longer chunks rather than a queue.

**Words as you speak, corrected as you go.** Like the phone keyboard's
dictation, the phrase so far — the stream's `committed` words, then its
`partial` (the unstable tail) — is **typed into the box after every chunk**:
the first pass's guess shows within one pass of your first word, and each
new answer **corrects it in place** from where it differs (*fix the bu* →
*fix the bag* takes back *u* and adds *ag*; the words before the phrase are
never touched, the caret stays at the end). A space joins the phrase to the
words already in the box; none is added after it while you speak. The
phrase is decided only at its **end**: the guess is taken back and the
final words go in by the usual rules — *over*, *over and out*, *disregard* (which
takes back the whole box, the guess included), a command, an answer — so a
correction can never send, stop or answer anything. **Never typed, not even
as a guess:** a trailing control phrase or its start — *over* (…*and out*),
*disregard (that)*, *stop* (it may become *stop recording*), *that is*
(…*all*), *quiet* / *stop talking*, and while the session is asking *yes*,
*no*, *option* (…*two*) — until the next word rules it out (*stop the
server* goes in once *the* is heard); a **first phrase into an empty box
that may still be a command** (*switch to…*, *what's…*, *new session…*,
*yes*: it waits whole for the router — one that can't be one, most prompts,
is typed as it comes and stays in the box while the router reads its final
words); anything while a **dialog** is being answered by voice (its answer
is the final words, never a guess); and anything while an earlier phrase is
with the router. A stop phrase still acts the moment its words settle,
mid-phrase. Listening that stops before a phrase ends (Cancel aside, which
empties the box) leaves its guess in the box as text.

**Control words act from the guess.** A guess that **ends** in a control
phrase (`voiceGuessControl`: *over and out* before *over*, *disregard*, a
stop phrase, *stop talking*) acts as soon as the voice has been quiet
**250 ms** after it (`VOICE_CONTROL_TAIL_MS`) — never while it is still
loud, and not at all if the next guess rules it out (*go over the bridge*)
— instead of after the 1.1 s silence stop. *Disregard*, a stop phrase and
*stop talking* need no accurate words: they act on the guess at once, the
stream DELETEd, never ended. *Over* / *over and out* end the phrase there
(`POST …/end`) and send with `/end`'s accurate `final` (the retype first);
when `/end` takes longer than its **budget** the fast words go and a later
final is ignored. The budget follows how long `/end` takes on this server
(`voiceEndBudgetMs`): **1.5 s** (`VOICE_CONTROL_END_MS`) only while nothing
is known; once `/end` has been timed here (`voiceEndTypicalMs`: the median
of the last 7 `/end`s that brought a `final`, late ones included — a
timeout brings none and is never a sample; seeded by the advisory
`final_ms` when `GET /api/voice` carries one) **1.5× that plus 100 ms**,
held to **0.3–1.5 s** (the desktop app's rule) — so a whisper that answers
in 300 ms is waited for 550 ms at most. **No budget at all** when the fast
words settled (no unstable tail) and at most a third of the last finals
(at least 3) changed a word (`voiceFastStands`, `voice.rec.finals`): the
send goes at once, or the moment the phrase's last chunk settles them; its
`/end` still comes back to be measured (`g.late`), never typed. A settled
sentence with words in the box already ends after 600 ms
(`VOICE_SETTLED_HOLD_MS`) instead of the verdict's 900. The Enter itself waits for no round
trip: the ack's baseline read goes out alongside `POST /send`, not before
it. The trace and Diagnostics time it: *Last control: over → sent 0.9 s
(waited for /end up to 1.2 s; /end takes ~0.7 s here)* (the word's last
loud block → the Enter). **The router overlaps `/end`:** on *over*, the
guessed phrase goes to `POST /api/voice/route` while `/end` is still making
the final text (`voiceRouteEarly`), so the two waits run together — but
never while the router is waiting on its own question (a pick, a new
session's project or task, `VOICE_PENDING_MS`) or when the phrase says
*session(s)*, *agent(s)* or *spin* (`voiceRouteSafe`): those act on the
server and are routed once, with the final words. A send that went takes
its words out of the box whatever the state.

**Pacing.** A phrase's first chunk goes once **150 ms of speech** is in
(with the 300 ms lead-in before it); after that each chunk waits for the
last pass's time (the server's `ms`) × 0.8 of new audio, held to
**150–600 ms** (300 ms until a pass has reported), and audio that arrives
while a pass runs goes together the moment it is back — a fast server is
fed small chunks often, a slow one no slivers. Only a first chunk is padded
(with silence before it, where the quiet was). The phrase ends as a clip
does (silence, the tap, the cap — 30 s here); the unsent rest goes out,
`POST …/end` → `{committed}` flushes the last words, and the next phrase
opens a new stream; Cancel or voice off `DELETE`s it. **The accurate
final:** a server with a slower, more accurate model besides the fast
streaming one also answers `/end` with `final` (the whole phrase
transcribed again by it), `final_ms`, `final_wait_ms`, `final_early` and
`same` (true: no different). The page sizes its wait for `/end` from `GET
/api/voice`'s `server_ready.final_ms` (`final.expect_ms`, the server's
measured median plus a margin — max(250 ms, twice the median absolute
deviation); 1.4 s before it has three finishes) rather than a fixed worst
case, and `final_early: true` says the accurate pass started on the 0.5 s
of quiet that ended the speech, so the correction usually lands within a second
of the person stopping. When
`final` is there and `same` is not true, the **whole phrase typed so far**
(its committed words and the guess — never the words before it) is
replaced in the box by `final`, the caret at the end, **before** the phrase
is decided: *over*, *over and out*, *disregard*, a command, a dialog's answer all
read the accurate words. Without `final` (an older server, one model) the
fast words stand — but never a Moonshine stream's (the open's `engine`):
its `/end` without a `final` (`final_missed`) takes its guess out of the
box, types and sends nothing — a Send tapped or an "over" waiting on it
sends nothing, the box's earlier words stay — and the strip says
*Recognition didn't finish — say it again* (`voiceMissedLine`; the
accurate pass off also sets the error line). On Moonshine "over" and a stop
phrase with words before it wait for `/end` with no budget, and a broken
stream's words never lead its clip. Diagnostics' *Last transcribe* line says *final 1.2 s*
(and *(corrected)* when it changed the words). A 409 on the open that says
the server does not stream after all (a clip per phrase until `GET
/api/voice` says otherwise) or any failed request turns the phrase into a
clip — the words so far stay, the audio the stream had not answered is
transcribed in one piece. **The server's stream cap is passing:** a 409
for it (*N voice streams are already open: end one first*, told apart by
its text — `voiceStreamFull`) never turns streaming off; the open is asked
again every 300 ms (`VOICE_STREAM_FULL_RETRY_MS`) for up to 1.5 s
(`VOICE_STREAM_FULL_MAX_MS`), and if the cap is still full that one phrase
goes as a clip and the next one streams again (`voice.rec.streamFull =
{at, n}`). An open also waits — at most 400 ms
(`VOICE_STREAM_DELETE_WAIT_MS`, `deletesSettled`) — for the stream
`DELETE`s already on their way, so a slot freed a moment ago is free when
it lands; after *disregard* the dropped stream's `DELETE` now goes before
the carried phrase's open.
**Starting fast, and seeing it hear you** (server recognition). The stream
opens *with* the tap, alongside the microphone's start-up, and nothing is
uploaded before your first word: the page keeps only the last 300 ms before
it (the word's soft start) and sends that with the first 150 ms of speech,
so the first words show — and are typed — about 0.25 s after you start
talking (measured in the headless harness with a 120 ms recognizer; a real
whisper pass adds its own time, ~0.2–0.3 s with the streaming model padded to 10 s). The
**microphone stays warm** for 90 s after a phrase (`VOICE_KEEP_STREAM_MS`),
for as long as a reply is on its
way back (the reply opens listening by itself), and 15 s after the page is
hidden: a tap in that time starts listening at once, with no
`getUserMedia`. The browser's mic-in-use indicator stays lit for that long;
voice off gives the mic back at once. **Listening never goes deaf between
phrases:** when a phrase ends and continuous listening goes on, the same
recording carries straight into the next phrase (`carryFrom`), its stream
opening while the last phrase's `/end` and the router run; the next listen
takes it (`carryTake`) with no `getUserMedia`, no new graph and no gap. A
carried phrase nobody takes is dropped after 10 s (`VOICE_CARRY_MAX_MS`);
stopping drops it at once. **The carry is its own listen's only:** it is
keyed to the listen that recorded it (`voiceCarryKey(mode, gen, box)` →
`prompt#<gen>#<box id|compose>`), and only **dictation** carries — a
dialog's or an answer's listen has the key `""`, so it never carries and
never takes one. A start whose key differs drops the carried phrase (graph
down, stream `DELETE`d; `voice.rec.carryRefused = {had, want, heard}`), so
a dialog or answer listen always starts on a fresh graph and a fresh
stream: a *yes* said while dictating can never answer the dialog that
opens next. **Nor can one said in the same listen** (R8-bis, cycle 3): an
answer is pressed only when its phrase BEGAN at least 300 ms
(`VOICE_ANSWER_AFTER_MS`) after the page first had that dialog
(`voiceAnswerInTime`; `voice.dialogSeen[title] = {id, at}`, noted from the
rows' `asking.dialog_id`, `GET /dialog` reads — a `clarify` event fetches it
at once, even mid-dictation — the ask sheet, and the router's answers;
cleared once a row that showed it asks nothing, `GET /dialog` finds none, or the answer went in — a lagging row never clears a fresh sighting). The recorder
stamps each phrase's first loud block (`g.spokeAt`; the recognizer adapter
contract is now `onFinal(text, spokeAt?)` and `onEarly(text, spokeAt)` —
`ServerSTT` passes the stamp, `PhoneSTT` (`webkitSpeechRecognition`) can't,
and `voiceSpokeAt` falls back to the conservative bound: no later than its
start, nor than 2 s before the previous phrase came in,
`VOICE_SPOKE_LEAD_MS`), and every answer path checks it: the router's
answers (`voiceRoutedAnswer`), the page's own (`voiceAnswerLocal`, when the
router can't be reached), "session two yes", and the ask sheet's select
steps. A dialog listen — opened after the dialog was read out — counts from
its own start (`voiceListen_.listenAt`): no word in it can predate it. The
router gets the same facts (`spoke_ms_ago`, `spoke_at`, `dialog_seen`) and
applies the rule with its own stamp too (web-api.md, *An answer begun before
its dialog*). Too early, nothing is pressed: the dialog is read out (this
session's — so the next words answer it) or *&lt;name&gt; asked just now: say
your answer again* is said (another's); `voice.early` counts them. A session switch or an *over* send stays in the same dictation
listen (same `gen`) and keeps the carry; any new listen (the ask sheet, a
dialog, a tap) bumps `gen`. **A lost mic** (its track ends, or a
`devicechange` leaves no live track) is noticed: any carried phrase is
dropped and the mic asked for again, instead of listening to a dead track.
**A muted track is a pause, not a loss** (another app or a call took the
mic, a Bluetooth route change, Siri): the track's `mute` keeps the listen
and the phrase open — the muted blocks record nothing and the silence
clock stands still, so the phrase does not end on the pause — and the
strip says *Mic paused…* (the caption *Mic paused — another app or a call
has it. Listening resumes when it's back.*, `VOICE_MIC_PAUSED_TEXT`);
`unmute` resumes, the words so far back in the caption, and what is said
after joins the same phrase (`voice.rec.micPaused` / `micPauses`). A
`devicechange` ends a phrase only for an ended track. A start reuses a
muted stream while its pause is recent; one muted since before the listen,
or for more than 5 s (`VOICE_MIC_PAUSE_REASK_MS` — a page iOS suspended),
is asked for again with `getUserMedia`.
A restart scheduled after a listen ends belongs to that listen only — any
other start in between makes it stale (`restartTok`), so listening is never
restarted twice. While you speak, a **ring round the
mic** (and the ask sheet's mic) grows and firms with your voice — its level
relative to the room's noise, so a quiet room sits at zero, rising in
~80 ms and falling over ~300 ms — and the ⚙ sheet's meter follows it. The
start chime never delays the first word: under it (and under a barge-in's
or a confirmation's tail) the recorder keeps the audio, so a word that
starts right away loses nothing, but no word *starts* in it — the chime
is never heard as speech. The
strip says *Listening…* throughout — no *Hearing you…*, no greyed partial:
the streamed words are typed into the box as they come. Android ticks (12 ms) at
each phrase's first word — but not when the 30 ms listening buzz has just
gone. Diagnostics shows *Microphone: warm / not held* and *Last start: mic
… ms, stream open … ms, speech … ms, words … ms, typed … ms, settled … ms
after the start* (*typed*: the first characters in the box); with
`localStorage.cs_voice_debug = "1"` the console logs every mark and every
pass's time too.
A Chromium browser that does not ship Google's speech key — Arc, Brave,
Vivaldi, Opera — has the recognizer but every start fails with a `network`
error and nothing is heard: the first is retried, the second in a listening
window stops the loop with *Speech recognition failed (network): this browser
cannot reach its speech service…* on the strip (Diagnostics keeps it as *Last
error*). Use Chrome, Edge or Safari there, or server recognition, whose clip
records in any browser.

**The words come from Settings → Voice.** Every word below — *over* (send),
*over and out* (send and stop), *disregard* (clear), the stop phrases, the
*stop talking* phrases and the wake word *MindFlock* — is the default; the
owner changes them on the desktop in **Settings → Voice** (synced to every
computer), and the phone only reads them: `GET /api/voice` → `words` (`send`,
`end`, `clear`, `stop`, `hush` lists and `wake`), on load, when voice turns
on, when the ⚙ sheet opens and when the page comes back to the front while
voice is on. Until the first answer — and from an older server that sends
none, or a kind it leaves empty — the page uses ours. Every client-side
check is built from them (`voiceWordsApply`: the radio parser, the stop
phrase at a phrase's end, the guess's held-back words, the commands' stop
and hush, the fast control on a streamed guess), longest first, each phrase
escaped, an apostrophe optional, a comma optional (*over, out* is also
*over out*), the clear words keeping their tails (*… that / it / all /
everything*). A stop phrase of two words or more ends any phrase (*fix it,
stop listening*); a one-word one (*stop*) and a conversational one (*that's
all*, *done talking*: `VOICE_STOP_ALONE`, the server's and the desktop's
list) stop only said on their own — an *okay* / *um* before it allowed, or
an *over and out* — and never on a streamed phrase before its end. A default
phrase keeps the spoken variants the router keeps while it is in the list
(*stop listening* → *stop recording*, *mic off* → *microphone off*, *done
talking* → *I'm done talking*, *stop talking* → *stop speaking*, *okay
stop*…) and what the recogniser writes for it (`words.heard`, the server's
table — *ova*, *dis regard*, *over an out*, *be quite* — folded in by
`voiceWordsWide`, held back on a guess like the words); a phrase the owner
adds is matched whole, or a letter off (`voiceSoundsLike`, the server's
`sounds_like` to the letter — *rodger*, *pipe town*): `voiceDictParse`
falls back to the last words that sound like a send / end / clear phrase
(`voiceSoundTail`), `voiceIsHush` to the whole phrase sounding like a hush
one; `voiceTail` (a stop phrase at a phrase's end) is word for word first,
then a letter off, as the desktop's `stopTail`. The
shared fixture `tests/unit/data/voice_sounds.json` pins the page against
the desktop and the server. Every hint and caption
that names a word — *Say “over” to send…*, *In the box — say “over”…*, the
⚙ sheet's *Listen for “MindFlock”*, the wake word's notes — names the
current one, refreshed the moment a refetch brings new words.

**How to talk** is a short card in the page's sheet style: tap the mic (or
hold it, with Hold to talk); the words appear in the box as you speak; say
*over* to send — listening stays on; *over and out* sends and stops,
*disregard* starts over; *stop* / *stop listening* stops with the words
kept, *stop talking* cuts a spoken reply; switch with *session three* or
*next session*; answer a session's question from its sheet (*yes*, *no*,
*option two*); the wake word; Spoken replies Off / Mine / Everything — each
line built from the owner's words. It opens by itself the **first time
voice is turned on in this browser** (the `cs_voice_tutorial` localStorage
flag; storage that throws: once per page load) — the listen that tap would
have started waits for **Got it**, whose tap starts it — never over the
asking sheet, and any time from the ⚙ sheet's **How to talk** row, right
under voice mode. **Got it** closes it and remembers.

**The loop.** Push to talk, with radio rules. Say the prompt phrase by
phrase: interim words show in the strip's caption, each finished phrase
lands in the compose box, and the mic stays open across pauses. How it ends
is the ⚙ sheet's **Push to talk** (a per-phone setting):

- **Tap to talk** (the default) — a tap on the mic starts a **continuous**
  listen (so do the first tap that turns voice on, the wake word and the
  ask sheet's 🎙): it runs until **"over and out"**, a stop phrase, the next
  tap on the mic (or on the strip), Cancel — never on silence. The tap
  stops with the words in the box, unsent.
- **Hold to talk** — press and hold the mic to talk; letting go (or the
  phone cancelling the touch) stops, the words kept. A hold is never
  continuous: its *over* sends and ends it. The first tap of a session
  still just turns voice on, and a plain click (a keyboard, a screen
  reader) starts a tap-style listen.

Either way the words still on their way are waited for before listening
stops: the phone's last phrase (at most 1.5 s), a server clip being
transcribed, a route answer (below). The radio words work in both modes:
end a phrase with **"over"** and the box (with that phrase's words) is
**sent** — and a continuous listen goes on listening: the box empties at
once, the next phrase starts on the same session, no tap needed (the send
is the same `POST /send`; a failure puts the words back in front of what
was said since). End it with **"over and out"** (or *over, out*) and the
box is sent and listening **stops** (nothing in the box: nothing is sent,
it just stops). End it with **"disregard"** (or *disregard that*) and the
box is emptied and listening goes on. **"over" and the Send button are the
only ways to send** — the push-to-talk gesture never does; **"submit" is an
ordinary word** (typed, never sent — a select dialog's review still takes a
spoken *submit*, below). An "over" with nothing in the box says *Nothing
to send yet* and listens on. **Cancel** stops and drops the words, **Send**
sends whatever is in the box at once, and a listen that is not continuous
(a reply's question, hands-free) stops after two minutes without a word,
the words kept, unsent (*Kept, not sent — Send sends it, or tap the mic to
go on*). The last words of a phrase are what count — an "over" in the
middle of a sentence is a word — and case and punctuation do not matter
(*Over.*, *Over and out!*, *Disregard that.*). Commands ("switch to…", "new
session…", "what needs me", "voice off"…) are commands only while the box
is empty; mid-message they are words (see **Voice commands** below) — except
the **control words**, which act at the end of *any* phrase: a stop phrase
always, an answer while the session is asking (below). Then
*Sent to <name>.* (or *Queued for <name> — it is on a prompt.*: while voice
is on, Send and "over" go through `POST /send {dialog_safe:
true, say}`, so a prompt is queued
rather than typed into a dialog; a waking session says *<name> is waking up,
try again in a moment.*, a paused one *<name> is paused. Resume it first.*,
anything else *Couldn't send.* with the text kept). While the agent works the
page polls its newest reply every 3 s and speaks the **first sentence** of
the first assistant text once — the "what it is doing" confirmation (Claude
opens with "I'll …"); nothing else is narrated unless you ask. A Codex
session gets no such sentence (its screen fallback is skipped), only the line
at the end. When the turn ends — `session.activity_changed` → `idle` over
`WS /api/events`, with the page's 4 s session poll as the fallback — the
page speaks the session's **`Say:` line**. The line itself opens with its
context (see *Where the line comes from*): *We were working on the login
page, and the redirect loop is fixed. Should I push it?* A reply from the
session the phone is on, and talked to lately, is spoken bare; a reply from
any other session, or from one not heard from in ten minutes (or ever —
read a reply, sent a prompt, switched to or selected), says where it is from
first — *In Invoice parser, on parse the March invoices: Parsed all twelve
files.* (`In <name>, on <its task headline>:`, or `In <name>:` with no
headline) — so a voice from elsewhere is never a surprise (decided when the
line is said, so after a switch the new session is the bare one). Other
lines (confirmations, dialogs, asks) keep the plain name first —
*Invoice parser: …*. If that line asks a question the
mic reopens — 12 s for a first word, then the same radio rules (one *Still
there? <line>* re-prompt when nothing was said, then idle); otherwise it goes
quiet — or, with **Hands-free** on, listens 8 s for a first word after every
reply. A turn that ends with no line at all says *<name> finished.*

**Spoken replies** (the ⚙ sheet, per phone) has three settings:

- **Off** — nothing is read out for a prompt: *Sent to <name>.* shows on the
  strip and the phone stays quiet.
- **Replies to what I said by voice** (the default; an older page's "on"
  loads as this, its "off" as Off) — *Sent to <name>.*, the first-sentence
  confirmation and the `Say:` line are spoken for a **dictated** prompt. A
  **typed** prompt asks for no `Say:` line, so its reply is not read out
  either: the strip just says *Your turn* when the turn ends.
- **Everything** — every session's finished turn is read: the spoken line
  the `session.activity_changed` (`new: "idle"`) / `session.turn_ended`
  frame carries, from any session, once per reply (the two frames carry the
  same line; a new turn clears it), and only when it is **news** (below), with
  where it is from first unless the phone is on that session. It works with voice **off** too: the events socket stays open
  while the page is visible (one connection, push — cheaper than polling
  every session's `GET /voice`; a turn replayed after a reconnect is as old
  as its frame, so the one-minute rule below drops the stale ones), and the
  first tap anywhere on the page unlocks speech. Every prompt the phone
  sends asks for a `Say:` line — typed ones too: with voice off a typed
  prompt goes through `POST /send {text, dialog_safe: true, say: true}`
  (a dialog on screen, or a failed send, types it into the terminal as
  before), and so do the ask sheet's answers. Prompts typed anywhere else —
  straight into a terminal, on the desktop — ask for it through the
  server's **say-all** marker: switching *to* Everything posts
  `POST /api/voice/say-all {on: true}`, switching away from it
  `{on: false}` (Off ↔ Replies posts nothing); on load, a
  `GET /api/voice` `say_all` that disagrees with this phone's choice is set
  to it with one POST (an older server without `say_all` is left alone). A
  403 (a device that is not the owner) is said once on the status line and
  the choice stays.

**In continuous listening** a line does not wait for the listen to end: the
Say line of the turn you sent, another session's line, an ask read-out, a
router line all play **as soon as they are ready**, over the listen — the
recorder deaf only while the line is **audible** (a clip playing, or the
phone's voice saying a sentence — `voiceTtsAudible()`; not while the server
voice is still being made), its deaf blocks only lowering the noise floor,
learning the line's level (bleed) and freezing the silence clock, the
phrase under way not ended and no word starting in the 150 ms after it (the audio kept — a word
that starts right away loses nothing; the phone's own recognizer, which cannot be
deafened, has what it reports meanwhile dropped), and listening goes on
after it. Only **mid-sentence** — words in the last 1.5 s and a voice in
the last 250 ms — does the queue hold, until the quiet; with the phone's own
recognizer, which reports no level, the hold lasts until 800 ms after its
last word (`VOICE_MID_QUIET_PHONE_MS`). **A line also waits for the pause
at the moment it would sound** (`voiceSpeakWhenQuiet`): a server clip can
take 1.4–20 s to make, and one that came back while you were talking used
to start under your word with the recorder deafened. Before each clip's
`play()` (and each phone-voice sentence, which covers the server voice's
phone fallbacks too) a line said over the listen is held while you are
talking — the server recorder's level within the last 250 ms
(`VOICE_MID_QUIET_MS`, so a first syllable counts before any word is
transcribed), or a phone-recognizer word within 800 ms — polled every
50 ms (`VOICE_HOLD_POLL_MS`) for at most 10 s per sentence
(`VOICE_HOLD_MAX_MS`) and **3 s for the whole line** (`VOICE_HOLD_REPLY_MS`,
the line's `holdLeft`: a room that never goes quiet — traffic, a TV the
level reads as a voice — gets the reply about three seconds late, then it
plays through without another hold); a line cut meanwhile never sounds. The
recorder keeps streaming while a line is held (`voice.rec.held = {n, ms,
waiting, capped}`), and while it holds the strip says *Waiting for you…*
(not *Speaking…*). The phone recognizer's
echo filter (`voiceEchoing`) likewise drops what it hears only once the
line has **sounded** (its first clip or sentence), while it is audible or
in its echo tail — before the first sound, what it hears is you. A tap on the mic
while such a line plays cuts it (barge-in) and the listen goes on; the
reply's own answer-listen and hands-free do not apply (it never stopped
listening). A listen that is not continuous still holds the queue.

**Spoken confirmations** (the ⚙ sheet, per phone, under Spoken replies;
**off** unless you turn them on — stored as `nods`, the old `confirm` key
ignored, since every saved copy carried true and the owner heard *Sent.*
after *over and out* as an echo; a send's *Sent to …* is on the strip, never
spoken): short lines in the configured voice for what *you* did —
*Sent.* after *over* (as the Enter is pressed; listening goes on), *Sent.
Over and out.* after *over and out* (*Over and out.* when nothing was in the
box), *Cleared.* after *disregard*; a stop phrase says nothing back (the
falling chime is its answer — *Stopped.* was heard as the phone saying stop
back, every time); a session switch says the session's name (the router's own line).
They speak even
with Spoken replies **Off** (they are about your action, not the agent's
reply). One voice still: they go through the queue but at its **front**
(after the confirmations already there), are said even while the mic
listens (the recorder deaf for them, as above), and are dropped when 5 s
old by their turn. With the server's voice each confirmation's audio is
kept in memory per voice (backend + its detail) after its first synthesis,
so a slow voice says the second *Sent.* at once; the five lines are made
ahead once — right after the tap that unlocks audio for a voice made on
this machine (`server_ready.tts_backend` `local` / `system`), and for any
other host (it may cost per line) only once a line it made has played. The
phone's own voice says them directly. A phrase heard right after a
confirmation that starts with its words has them taken off (the phone
recognizer's echo). A stop never cuts a confirmation: *Over and out.* and
*Sent. (Over and out.)* are queued before listening
ends, so the order is the line, whole → the falling chime → whatever
waited for the mic (a reply); nothing queued is dropped by a stop (only
*stop talking* drops lines). After *disregard* the phone's own recognizer,
if it ended with the phrase (Android), starts again only once *Cleared.*
is over — its start would take the audio and cut the line.

**Sounds** (the ⚙ sheet, per phone; on by default): a **rising** two-tone
chime (~120 ms) whenever the mic starts listening — a tap, the wake word,
the ask sheet's 🎙, a listen after a question — and a **falling**, softer one
(880 → 660 Hz, ~140 ms) whenever it stops: *over and out*, a stop phrase,
Cancel, the tap that ends it, a hold's release, the window running out, a
refused or failed microphone. *Over* (send, listen on) plays none — *Sent.*
is the cue. Both are made from the page's AudioContext (no asset); the
recorder skips them; a chime due while a reply is being said waits for it
to end — the falling one for a confirmation too, after the last one in a
row — and the next line waits for the chime; a line cut short (a tap, Cancel)
takes its waiting chime with it.

**Wake word: say "MindFlock".** **Listen for "MindFlock"** in the ⚙ sheet
(under Spoken replies; off by default, stored with the phone's other voice
choices) lets you start listening without touching the phone: say
*MindFlock* **on its own** and it chimes, the strip says *Yes?*, Android
gives a short tick, and it listens exactly as a tap on the mic does (Tap to
talk, whatever Push to talk says). What wakes it: the word alone, with a
moment of quiet before and after — a lone utterance of roughly ¼ s to
1.6 s. What does not: the word inside a sentence (*"MindFlock is great"*,
*"ask MindFlock to…"*), anything longer than 1.6 s, a click or a cough, and
anything while the phone is listening, recording, sending a clip, or
speaking (and for half a second after it stops). How it works: while voice
mode is on and the page is in front, the phone keeps the microphone open
and watches the sound level itself — **nothing goes to the server** until a
short sound bounded by quiet ends — 350 ms of quiet before it, and only
**200 ms after** — and then, in that very audio block (the page's own
synchronous resampler, no render to wait for), just that clip (16 kHz WAV,
with ~100 ms before it) goes to `POST /api/voice/wake`, which recognises it
with *MindFlock* as the hint and answers whether it was the word alone
(`backend/web/core/wake.py`). A sound less than 350 ms after a clip is
never a new wake (the first was the start of something longer). On
`wake: true` listening starts **at once** — the mic is already open, so the
dictation's stream opens right away — with the chime in the same moment;
the recorder skips the chime's ~230 ms (its length and the audio engine's
latency), so it is never transcribed. The word's end → listening is about
the 200 ms tail + the server's check + the round trip; Diagnostics'
*Wake word* line says *wake 0.6 s*, and so does *Last start* (and the
console with `cs_voice_debug`). At most one check is on its way and one goes
per 1.5 s; a "no" does nothing at all. **The mic indicator:** because the
mic stays open, the phone shows its mic-in-use indicator the whole time,
and the 🎙 button shows a small grey dot (still); the warm-mic grace never gives the mic back while the wake word
is on. It needs a server recognizer (Settings → Voice): if the server has
none ready (409), or is too old for the wake word, or the microphone is
refused, the switch turns itself off and the strip says why. With the
phone's own recognizer (not server recognition) the mic is handed back
while it listens, since that recognizer needs it to itself. **iPhone
limits:** it works only while the page is open in Safari and on screen —
never in the background or with the phone locked (iOS cuts a hidden page's
microphone). Hidden, it stops; back on screen it starts again by itself,
asking for the mic again if iOS cut it. If iOS keeps the page's audio
paused until you touch the screen, the strip says *Tap anywhere to listen
for "MindFlock" again*, and one tap anywhere resumes it. The chime is two
short rising tones played through the page's own audio (made by the tap
that turned voice or the switch on), not a sound file. Diagnostics shows a
**Wake word** line: standby / paused / waiting for a tap, how many checks
and wakes, and what the last check heard.

**One voice at a time.** Everything the phone says — replies, the
first-sentence confirmation, dialog read-outs, *what is it asking*, the
router's lines, another session's ask or turn — goes through **one speech
queue**: strictly one line at a time, in the order they arrived, so two
sessions never talk over each other. The queue holds while the mic is
listening and goes on when it stops; a listen that follows a read-out (an
answer to a question, a dialog, hands-free) starts only once the queue has
drained. **Barge-in:** you can answer before it has finished speaking — a
tap on the mic (or a hold, or the ask sheet's 🎙) while a line is being said
cuts the speaker first, drops that session's remaining lines (another
session's wait for their turn), and keeps the phone's own voice out of the
transcript: the server's recorder starts at once (its stream opens and the
mic comes up under the speaker's tail) but no word may start for 150 ms;
the phone's own recognizer, which cannot be deafened, starts 150 ms later.
The cut line is not said again. **Barge-in by voice** is opt-in (localStorage
`cs_voice_barge` set, not `0` / `false`; off by default, the tap is
unchanged): speaking over a line cuts it — the line's level is learnt for
300 ms, then a voice over 0.04 RMS and 3× that level for 3 blocks (~250 ms)
barges, and the first word is kept.
**Stop talking:** say *stop talking* (*be quiet*, *quiet*, *hush*, *shut
up*, *stop reading*, *enough*, *okay stop*…; the router's `{kind: "hush"}`,
the page's own table when it cannot answer) — or tap **Stop talking** in the
voice strip, or the line on the strip, while it speaks (the strip shows for
it even with voice off on *Everything*): what is being said stops, every
queued line goes, nothing is said instead, the strip says *Quiet.* for a
moment, and a mic that was listening goes on listening — never typed into the
box, never a dialog's "no". Plain *stop* still means stop listening. Cancel,
voice off and hiding the page drop every line too. A line still waiting a minute after it arrived is dropped rather than
said late (logged to the console). *Repeat* / *say that again* re-speaks the
last line said. A line
that arrives mid-dictation waits until the page is idle and is dropped once a
new prompt is sent; a line you have already heard is never repeated (the
events compare by text, `GET /voice` by its stamp, and the line on screen
when voice was turned on counts as heard).

**News only.** Nothing is read by itself unless it is news: a reply is news
only when it **ended after the listener could have heard it** — after voice
was turned on or the page came back (loaded, or visible again), after they
last switched to, selected, sent to or heard that session — and **no more
than ten minutes ago**. A prompt sent from the phone moves that line back to
its send: its reply is news even across a hidden page or a switch away. So
turning voice on, *Tap to resume voice*, switching sessions, the 4 s poll,
the events socket (and its replay after a reconnect), coming back to the
page and *Everything* never read a session that has been done for a while;
it is still on the screen, and asking reads it. When a turn ended is the
frame's stamp (less `turn_ended`'s `idle_for`) or the reply file's
(`GET /voice` `ts`), on the phone's clock (the socket's `hello` gives the
skew); a reply with no stamp is news only while a prompt from here is being
worked on. The deep link's *Tap to hear <name>* is asking, so it reads the
reply whatever its age, and so does `mfVoice.sayLast(title)` (with where it
is from) for the router's "what did it say". The rule is one pure function,
`voiceIsNews(endedAt, heardAt, now)` in `mobile.js`, with
`voiceContextLead` for the *In <name>, on …:* lead; the desktop's twins are
`isNews` / `contextLead` in `lib/voiceDesktop.ts`.

**Where the line comes from.** The `Say:` line is asked for **per
prompt**: the page sends `say: true` on `POST /send` only for a prompt that
was dictated (a phrase you said landed in the box) while Spoken replies is
on, so a typed prompt costs no Say tokens. That prompt carries one
instruction asking the session to end its reply with one final line
starting `Say:` — up to three short plain sentences (under about 50 words)
a person can hear, no code, paths or markdown: **first the context** — what
it was working on, the feature or area in plain words, and the project when
more than one could be meant — then what it did or will do, then any
question (*We were working on MindFlock's settings screen, and the voice
install button now sits in the Try-it row. Should I add it to the phone page
too?*), so a listener who was away hears where they are. Claude Code
receives it invisibly from the hook MindFlock installs in the worktree
(nothing shows in the terminal; turning voice on re-pins the hook on a
running session and Claude Code hot-reloads it); Codex and the other CLIs
get the same sentence typed after the prompt. When the turn ends the Stop
hook files the reply and the server lifts the `Say:` line out; with no
`Say:` line it speaks a short digest of the reply instead (code, paths and
URLs dropped, the first sentence and any question kept). The line is written
by the model that did the work and costs no extra call. See
[web-api.md](web-api.md#voice-talking-to-a-session-from-the-phone) for the
routes, the row fields and the event data.

**Voice commands.** The first phrase said into an empty box goes to the
server's router first (`POST /api/voice/route {text, session}`), which
knows every session and can act on what it hears: *switch to <name>* — said
any natural way, *switch to the sitecheck session*, *put me on the login
fix*, *jump over to the settings one* — moves voice there and says so (two
matches: *Which one: a or b?*, and the mic opens for the pick); *start a new
session* asks *In which project?* and *What should it do?* (the mic opens
for each answer), then creates the session, selects it and says so; *what
did it say* reads the session's last reply; *what sessions do I
have* reads them; *what needs me* and *status* read the attention list and
the current session; the bare commands below run on the page. **Anything
else is a prompt and stays with the current session** — the words land in
the box as usual. When the router cannot answer (an older server, no
network, 2 s without a reply) the page's own table decides — the whole
phrase, case and punctuation ignored, with an optional "ok", "okay", "hey"
or "please" in front:

| Say | Does |
|---|---|
| *cancel* · *never mind* · *scratch that* · *forget it* | drops the dictated text |
| *session two* · *go to session 3* · *focus (on) session number four* | moves voice to that row of the Sessions sheet, numbered as shown (the router: `{kind: "switch_index", index}`); past the last row, *There is no session N.* |
| *next session* · *previous session* · *switch to the next one* | one row down / up from the current session's, round the ends (`{kind: "switch_rel", delta: ±1}`) |
| *switch to <name>* · *go to <name>* · *change to* · *jump (over) to* · *take me to* · *put me on* · *can you switch to …* | moves voice to that session — by name or title, the words around it (*the*, *my*, *session*, *one*, *please*; *bot* when it matches nothing) ignored: every word said must name a word of the name, across hyphens and digits (*sitecheck* ↔ sitecheck-bot7, *bot seven* ↔ bot7, *login fix* ↔ login-fix), a plural or one wrong letter allowed; the whole name said wins. A tie asks *Which one: a or b?* (below); a miss says *No session called X. Sessions: …* (after a polite lead — *can you switch to …* — a miss is a prompt); a hit says *Now on <name>, <state>: <task>.* — and its last reply only when its turn ended in the last two minutes — and reads its dialog when it is on one |
| *focus (on) <name>* · *open <name>* · *show (me) <name>* · *select* · *pull up* · *bring up* · *talk to* · *go back to* | the same, but only for a session whose whole name (or title) is said or its start in whole words — *open the readme*, *show me the logs*, *go back to the old approach* stay prompts; with *session* said (*pull up the settings session*) any match counts |
| *the second one* · *number two* · *the last one* · *copy two* · *the one that's working* · *the idle one* | **right after *Which one: a or b?*** (within 30 s): picks one of the sessions read out — by its place, a fragment of its name, or its state. A phrase that picks none is routed as usual and the question is dropped |
| *start a new session* · *I want a new session* · *spin one up* · *create a session to fix the login bug in mindflock* · *new session in sitecheck* | a short conversation: no project named (and more than one known) → *In which project? a, b or c?* — answer *parser*, *the sitecheck repo*, *this one* (the current session's), *the second one*, or the project and the task (*parser, add tests*); no task → *What should it do in <project>?* — the next phrase is the task, as said (*nothing* / *just start it*: none). Then it starts and says *Started <title> in <project>.* *Never mind* drops it (*Okay, no new session.*) |
| *what did it say* · *read it* · *read me the last reply* · *what did <name> say* | the session's last reply (its spoken line), whatever its age: *<name> said: …* (`{kind: "read", say}`) |
| *what is it asking* · *what's it asking (me)* · *what does it want* · *what's the question* | the current session's question: its dialog read out again (and listened for), or the question its last line asked; the router's `{kind: "question", say}` is said name first |
| *what needs me* · *who needs me* · *what needs (my) attention* | the sessions in the bell, attention first, at most three: *<name> is asking: <its line>.* or *<name> is <state word>.* — else *Nothing needs you.* |
| *what's it doing* · *what is it doing* · *status* · *what's happening* · *what's going on* | the state word (*for N minutes* while working) and the session's latest turn snippet |
| *summarize that* · *summarize it* · *summarise* · *summary* | one model call on the server (`POST /voice/condense`, 10–45 s): the newest reply in two sentences — *That took too long.* on a timeout, the route's own sentence on any other refusal |
| *how do I schedule a template?* · *what does autopilot do?* · *where do I turn on the phone page?* · *mindflock, …* · *help: …* | a question about **MindFlock itself** is answered from its docs: *Looking that up…*, then at most two sentences naming the section they come from (*From Fast-track: …*) — the router's `{kind: "help", text}`, answered by `POST /api/voice/help` (a quick model call words the best sections; without one, the best section's first sentences). It is help only when the question names MindFlock or one of its features (sessions, templates, schedules, fences, zones, Fast-track, devices, the phone page, voice, tickets, PRs, worktrees, settings, team runs, peers, extensions, …) and says nothing of the agent's work (*fix*, *bug*, *test*, *file*, *code*, *this*, *my project*…), the session's state (*doing*, *said*, *status*…) or *you* — *how do I fix the login bug?* is a prompt. Said after *mindflock* or *help* it is always help. Not in the offline table: a question is a prompt there |
| *say that again* · *repeat (that)* | the last line again |
| *voice off* · *turn voice off* · *turn off voice* | voice mode off (`POST /voice {on: false}`) |
| *stop talking* · *stop speaking* · *stop reading* · *be quiet* · *quiet* · *hush* · *shut up* · *(that's) enough* · *okay stop* | stops talking: the queue goes, listening goes on (below) — matched in **any** mode, before everything else |
| *stop listening* · *stop* | back to idle |
| *session three yes* · *session 2, option one* · *tell <name> no* · *answer <name> always* | answers **that** session (below) — voice stays where it is |

Anything else is a prompt — and so is any `kind` the page does not know (a
newer server's): the words stay words.

**A switch is not a replay.** Moving to a session by voice says the
session's name — *login-fix.* — and nothing more (it used to add the state
word and the task headline, heard as "the whole thing" on every switch;
the state is on the screen, "what is it doing" asks for it) — and reads
its last reply only when that is news:
the session is idle and its turn ended (`activity_since`) at most two
minutes ago. A session that finished a while back, or is working on
something new, is not read out again; *what did it say* reads it on demand.
A tap on another session while voice is on moves voice there silently. The
offline table follows the same rule (`voiceSwitchLine`).

**What the router asks back.** *Which one: a or b?* and the new session's
*In which project?* / *What should it do?* carry a `pending` the page keeps
for 30 s (`VOICE_PENDING_MS`) and sends with the next phrase; after saying
the question the mic opens for the answer, as after a tap. Any answer
without a `pending` drops it.

**Control words, anywhere.** At the end of every phrase — and, for a stop
phrase, the moment a streaming recognizer settles it — two kinds of words
act whatever is in the box, and never land in it:

| Say (at the end) | Does |
|---|---|
| *stop recording* · *stop listening* · *stop dictating* · *mic off* — and, said on their own only, *that's all* · *that is all* · *done talking* · *I'm done talking* | stops listening; the words said before it stay in the box, unsent (*In the box — say "over", or tap Send*), answered by the falling chime alone (no *Stopped.*) — after an *over* (*fix it over and out, that's all*) it sends as *over and out* does. In a dialog too — before *stop* could be read as a *no* |
| *yes* · *no (thanks)* · *always* · *yes and don't ask again* · *option two* · *the second one* · *answer yes* | **only while the session is asking** — a dialog is up, or its last `Say:` line asked a question: answers it. A bare number counts only as the whole phrase (*add two* is words) |

An answer to a **dialog** is the option the dialog's own words pick (the
table under *Dialogs by voice*: *always* only when said, a number never on a
permission prompt), POSTed as below — only with **Approve dialogs by voice**
on, else *Answer it on the screen.* An answer to a **question** is a prompt:
it goes to the session through `POST /send` like any other (with the words
already in the box in front of it), no *over* needed. Said into an empty
box the router decides first: `{kind: "answer", choice, number?, dialog_id,
keys, say?}` is POSTed as is (`POST /answer {keys, dialog_id, by: "user"}` —
*always* is the router's call), `{kind: "answer", index}` (only the row
number) is turned into that row's title and asked again with `session` set
to it, `no_dialog` is said (*<name> isn't asking anything.*), and an answer
with no dialog is the question's prompt. Its `say` is spoken name first.

**Answering another session.** *session three yes*, *session 2, option one*,
*tell parser no thanks*, *answer the login fix always* — the whole phrase,
a row number or a name, then an answer — answer **that** session's dialog
(or question) without moving voice: *Invoice parser: answered yes.* (or
*Sent to Invoice parser.* for a question's answer, the box left as it was),
and voice stays on the session you were talking to. Offline the page reads
that session's dialog itself (`GET /dialog?quiet=1`) and picks the option
with the same rules.

**Dialogs by voice.** When the session lands on a permission dialog
(`clarify`), the page fetches it (`GET /dialog?quiet=1`) and reads it out:
*<name>: <question> It wants to run: <command>. Say yes, no, or always.*
(*Say yes or no.* when the dialog offers no always; a dialog of other choices
lists them — *one: main. two: develop. three: release. Say one, two, or
three.*). It then listens for 12 s. Only option words are accepted, and free
text is **never** typed into a dialog (a stop phrase stops listening, the
dialog left waiting; *what is it asking* reads it again; *session two yes*
answers that other session instead):

| Means | Words |
|---|---|
| yes | yes · yeah · yep · yup · allow · approve · okay · ok · go ahead · do it · sure |
| no | no · nope · deny · reject · don't · cancel · skip · stop |
| always | **only when you say the word** — "always", "don't ask again" or "do not ask again"; never inferred from an enthusiastic yes, and a dialog without an always option takes it as yes |
| a numbered choice | one … nine, first … ninth, the digit, "option two" |

Checked in the order always → number → no → yes. The answer is pinned to the
dialog's id (`POST /answer {keys, dialog_id, by: "user"}`) — *Answered yes.*
— so a prompt that changed underneath is read again rather than mis-answered,
and one that was just answered says *Already answered.* Not understood, or
silence: *I didn't catch that: say yes, no, or always.* — twice, then
*<name> is waiting on you.* A dialog the provider can't parse (a free-text
question) is announced as *<name> is waiting on you: open the screen.*
**Approve dialogs by voice** (Settings → Voice,
`voice.approve_dialogs`, on by default) turns the answering off: the dialog
is still read out, followed by *Answer it on the screen.*, and nothing
listens. The ⚙ sheet shows that setting read-only.

**The ⚙ sheet** — *Voice mode for <session>* on/off, **Push to talk**
(*Tap to talk* / *Hold to talk*), **Spoken replies** (*Off* / *Replies to
what I said by voice*, the default / *Everything*), **Listen for
"MindFlock"** (the wake word, above; off by default),
**Hands-free** (listen
after every reply, not only after questions; off by default), **Speech rate**
0.7–1.6×, a **Voice** picker (the phone's `speechSynthesis` voices, this
language first — iOS exposes only its compact built-in voices), the read-only
approval line, and **Diagnostics**: what this phone can do, stated plainly,
so a silent failure has a name — *Recognition* (available, or *NOT available
— iOS has it only in a Safari tab*), *Speech* and how many voices loaded,
*Mode* (browser tab or home-screen app; iOS / Android), *Wake lock*, *Audio
session*, the *Events socket* state and sequence number, *Backends*
(recognition and voice: which adapter is active — the phone's, or the
server's when Settings say server and `GET /api/voice` reports it ready),
*Built-in engine* (*<platform> — <detail>*, from the `system` object of
`GET /api/voice`; left out when an older server sends none), *Recorder*
(*WAV 16 kHz (AudioWorklet, off the main thread)* or *WAV 16 kHz
(ScriptProcessor)* — on the fallback with *— the worklet: &lt;why&gt;* when the
module failed — or *not supported* without Web Audio or a microphone),
*Resampler* (which one made the last clip — *the capture worklet (16 kHz as
it records)*, *OfflineAudioContext (the browser's)*, or *low-pass decimator*
and why — or which one will; `voice.rec.cap` is `worklet` or `script`),
*Silence stop* (*1100 ms after speech*, and the clip cap), *Recognition
stream* with server recognition (*words as you speak* with the pass time —
*~0.4 s/pass* — or *one clip per phrase*, and the last chunk's time or why
it failed), *AudioContext*
(its state), *Last transcribe* / *Last speak*
(how long the server took and which backend, or why it failed), *Primed*
(whether a tap has unlocked speech output yet), *Push to talk* (tap or
hold), *Replies* (on or off), *Last prompt* (dictated or typed, and whether
it asked for a `Say:` line), *Router* (what `/api/voice/route` last answered
— its kind, with the row for *switch_index* / an answer by number, the step
for *switch_rel*, the choice and whether a dialog was named for *answer* — or
why the local table decided), *Session numbers* (*1 Login fix, 2 Invoice
parser, …* — the Sessions sheet's order, held while it is open), *State*,
and the last error. The choices
are this phone's own (with the rate and the voice, in `localStorage`).
Refreshed every second while the sheet is open.

**Pocket mode.** Nothing on the web can speak while the phone is locked or
the page is in the background (iOS suspends the page within seconds and the
events socket dies in about 30 s), so the push carries the words. With
**Include the agent's words in pushes** on (Settings → Notifications → Phone
alerts; the default) the *has finished* push's body is the session's `Say:`
line and the *needs you: Question* push's body is the dialog's question and
command, so a phone that reads notifications aloud says something useful.
On iPhone: Settings → Notifications → **Announce Notifications**, turn it on
for **ntfy**, and Siri reads the push through AirPods; Android has read-aloud
apps that do the same. Both pushes open the page on the session with
`/m?s=<title>&voice=1`, which offers **Tap to hear <name>** — one tap speaks
the line (or reads the dialog it is on) and listens. A dialog push also
carries a one-tap **Yes** (and **No…** and **Open**): on Android it fires
from the lock screen, on iOS after unlock; it is a single-use link good for
ten minutes that answers that one dialog and nothing else, and "always" is
never a button. **No…** opens the page on the session with its note sheet
(`&no=1`), since a No that sends the agent back always says why. There is **no voice reply from an announcement** — the OS
reserves that for native messaging apps; pocket mode is "Siri reads, you
tap to reply". See [Notifications](#notifications-).

**What is not promised.** A conversation lives while the screen is on: when
the page is hidden it stops listening and speaking, closes its socket and
releases the wake lock; on return it re-locks, reconnects and asks for a
line that arrived meanwhile. Nothing speaks while the phone is locked except
the OS reading a push. Dictation is for intent, not code — the words show
in the box as you speak, nothing goes before an explicit "over", and a stop
phrase or a tap keeps them in the editable box to fix before Send: that is
the mitigation for misheard identifiers. iOS speaks
only through its compact voices and cuts long utterances, so lines are
chunked by sentence with a timeout behind each chunk. Phone recognition
sends audio to Google on Android and to Apple on iOS when no on-device model
exists (the Settings screen says so). With Settings → Voice
set to the server for recognition or speech, the page uses the server's
engines (`POST /api/voice/transcribe`, `POST /api/voice/speak`, audio played
through one `AudioContext`) whenever `GET /api/voice` reports that backend
ready, and the phone's own otherwise; a server that is asked for but not
ready is said once in the strip. **The server's voice speaks sentence by
sentence**, so a slow voice (the owner's own Voice Lab voices take ~8 s to
make a 5 s line on a CPU) starts after its first sentence, not the whole
line: a line is split at `.` `?` `!` `;` (never inside *3.5* or
*note.txt*, never after *e.g.*, *i.e.*, *U.S.*, *Dr.*, *etc.*; a sentence
under 20 characters joins the next, the last one the one before — every
request costs the voice its fixed time, ~1.1 s on Voice Lab, however short
the words); `/api/voice/speak` is asked for sentences 1 and 2 at once and 1
plays when it arrives; from then the clips are asked for **two ahead** of
the one playing (`VOICE_SPEAK_AHEAD`), so a voice that makes one at a time
is never idle between sentences — each plays the moment the one before
ends, back to back. *Speaking…* spans the whole line. Cancel, a hush or a
barge-in stops the sentence playing, drops the rest and aborts the requests
on their way (at most two). **The wait is bounded:** each `/api/voice/speak`
request is cut at 30 s (`VOICE_SPEAK_FETCH_MAX_MS`), and each clip waited
for gets a budget learnt per voice (`voiceSpeakWaitMs`: ~3× the measured ms
per character × its length + 1 s, held to 4–20 s). Past it, or after any
clip times out, the phone's voice says the rest of the line in one go (no
flipping back); that fallback does not abort the clips on their way — they
land in an in-memory cache of the last 8 (`VOICE_SPEAK_KEEP`), so a line
said again plays without a request. A suspended or interrupted
`AudioContext` gets 400 ms to resume (`VOICE_SPEAK_RESUME_MS`) before the
phone's voice takes over. **One audio owner:** a new line or clip stops the
one playing, so two clips never sound at once. The phone's own voice (speechSynthesis) is unchanged.
Diagnostics' *Last speak* line says *first sound 0.9 s (3 sentences)*. The
spoken confirmations (*Sent.*, *Cleared.*, *Over and out.*…) are made ahead and
cached at the first tap for a voice made on this machine or **nearby** — not
only `local` / `system` but any host whose detail names a loopback or
private address, such as Voice Lab at 127.0.0.1:8770 — so the first *Sent.*
is instant; a remote host (it may cost per line) gets them once a line it
made has played.

The page remembers, per browser (`localStorage`): the voice session and
whether voice was on (the next visit offers **Tap to resume voice**), the
speech rate, the chosen voice and Hands-free. The events socket is open
while the page is visible, voice or not (`?since=<seq>` on reconnect, 1→30 s
backoff; a fresh connect ignores the replayed backlog).

## Addons in the frontend

`GET /api/addons` describes each addon's frontend mounts (`FrontendDescriptor`:
where to render, which JS module, which WebSocket, poll interval).
`core/slots.js` auto-renders a sidebar bar for any addon **not** marked
`builtin_ui` (shown or hidden, like every bar, from Customize → Sidebar) and, for descriptors carrying a `module` URL, dynamically imports
that ES module (served from `static/addons/`) and calls
`window.mindflockAddons[<id>].init(ctx)` — handing it the descriptor plus the
client event bus (`window.mindflock.events`, fed by `WS /api/events`), the
`window.mindflock.sessions()` snapshot accessor, and a toast helper when the
SPA provides one. A module that fails to load is skipped with a console warning.
The hand-wired built-ins (MindFlock, Assistant, Settings, Doctor) are
`builtin_ui: true` with `module: null`; the **notify** addon
(`static/addons/notify.js`, desktop notifications on clarify / PR close /
budget exceeded; none while the app has focus, a click opens the session, and
rules that failed to load at boot are fetched again — rules are data-driven from `GET /api/notify/config`, and the
same rules drive the server-side ntfy push in `web/core/ntfy.py`) is the
reference for this generic path — the full contract lives in
[docs/extensions.md](extensions.md). `slots.js` also feeds the provider list
into the New-session dialog's Program field.

Extensions proper (Addon API v3, `frontend/src/extensions/`) get two shell
features worth knowing from the UI side. **A bar badge**: a manifest's optional
`badge` (an API path answering `{count, title?}`) puts a count pill after the
bar's label — host-rendered, no extension code runs for it; refetched about
every 60 s and on any `addon.<id>.*` bus event; an error or a zero draws
nothing (`extensions/badge.ts`). **Host API level 2** (`HOST_API_VERSION = 2`):
`api.ui.focusSession(title)` selects a session exactly as a sidebar click does
(false when there is none) and `api.ui.focusedSession()` returns the focused
session's title or `null`; an extension that must also run on a level-1 host
calls them as `api.ui.focusSession?.(…)`.

`core/ws-xterm.js` exports `WsXterm`, the shared xterm↔WebSocket bridge used by
addon panes (binary PTY frames in, resize JSON out, auto-reconnect except on
4404/4409/4423).
