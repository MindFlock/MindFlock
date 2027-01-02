# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### A sentence a person typed is never lost

- A queued message MindFlock typed but could not see arrive stays in the
  queue instead of vanishing after six hours. The session's row and Needs
  you ask "Sent? MindFlock couldn't confirm this message reached the agent"
  with **Send again** and **It arrived**. Nothing is typed twice: the queue
  waits for the answer, or for the agent to be seen working after it, or
  for its transcript to show the message (Claude Code).
- A server that stops in the middle of typing a queued message holds that
  message for the same question on its next start, instead of typing it
  again.
- A new session's first message that the queue refused is no longer lost
  for a CLI that takes no prompt at launch (aider, goose and others). It
  shows on the row and in Needs you, and goes into the queue as soon as
  the queue takes it.
- Your own message from the send box, the phone or Send now that could not
  be confirmed is kept whole across a restart, with the same two answers.
  One that could not go at all (the agent could not start or wake, or its
  queue was full) is kept too, with **Send again** and **Leave it**.
- A Dispatch line for a session on another computer that went away before
  anything was sent now waits for that computer and goes once it is back,
  instead of failing.

### Every agent, evenly

- Each of the 44 agent CLIs now says, in its data, which 1.0 features it
  does not have: resume, a first message it can wait for, working / needs
  you, permission and question cards, Plan first, sleep and wake, usage,
  MindFlock's tools, model choice. Each lack carries a plain sentence for
  the screen ("MindFlock can't read Gemini CLI's permission prompts yet:
  answer them in the session.") instead of a control that does nothing. A
  test fails any agent that neither has a feature nor says it lacks it.
- GitHub Copilot and Cline start on the model a session asks for (`--model`);
  before, the choice was dropped without a word.
- Codex's plan approval ("Implement this plan?") and its question form read
  as **Needs you**, so a queued message is no longer typed into them.
- ante, jcode and prime-agent no longer count as resuming: nothing records
  the id their resume flag needs, so they always started fresh.
- Cline asks before it runs a tool unless the session skips permissions. It
  approves every tool by itself by default, so its permission card never
  showed.
- Goose skips its prompts when the session says so (`GOOSE_MODE=auto`); it
  used to ask before every tool anyway.
- Gemini CLI and Qwen Code show **Working** and **Needs you**, so a queued
  message waits instead of being typed into a permission prompt.
- A custom agent's TOML can say what it lacks: `[capabilities] lacks = [...]`.
- `GET /api/providers` sends each agent's features and, for each one it
  lacks, the sentence to show instead (`capabilities`). The places in the UI
  that should read it are listed in `docs/qa/all-agents-words.md`.

### The phone: live terminals and diffs

- One tap on a session's row or card opens its live terminal on the phone.
  One Back returns to where you were, including the card you came from.
  `/m?s=<session>` (a notification's tap) opens the terminal instead of
  Home over it.
- The keys row is **esc · ^C · ↑ ↓ ← → · ⏎ · tab**, every key 44 px. Ctrl+C
  is one tap; the held Ctrl moved to ⋯ › Keys. A layout you saved keeps its
  keys.
- Scrolled back, the terminal says **Scrolled back · Back to live**, as on
  the desktop. Its button, or typing, returns to live.
- **Diff** shows one file at a time. **‹** and **›** step between files, and
  the file's name opens **Files** (every file, which changes, Refresh).
  Long lines wrap, so nothing scrolls sideways. The **All changes** and
  **Refresh** buttons left the diff's head for the Files sheet.
- A terminal that is not on screen holds no connection: Home, a card,
  Reader, Diff and a page in the background hold none, which saves the
  phone's memory and battery. It connects again when it is back on screen.
  What you type in Reader, and Chat's Stop, still reach the session.
- Home's field on the phone: its three modes, the photo and mic buttons and
  Send are 44 px tall, like every other phone target.
- A press in a session is not lost to a redraw on the phone: while a finger
  is down on a key (^C while the agent prints), ‹ ›, a file in Files or a
  row of the sessions list, new terminal output, a diff that finished
  loading and a poll's changes wait, and are drawn right after the press.
  The page loads the press gate itself (`mobile-press.js`).
- On the phone, **Read the whole file** at the top of a diff file opens that
  file at its first change: find in it, go to a line, search all files.
  Lines wrap under their numbers, so nothing scrolls sideways, and its
  controls are 44 px. Back, or its ‹, returns to the same diff file.
- Voice on the phone: a phrase paused by a muted microphone (a call, Siri,
  another app) now goes on as one phrase when the mic comes back. It used
  to end on the first sound after the pause, so its last words became a
  second send. The pause is now timed by the clock, not by the sound the
  muted microphone still sends.
- On the phone, a tap on ^C while output streams is no longer lost on a
  slow phone: the terminal's rows now wait for the press, like the rest of
  the page. And the terminal's hidden text box, which sits at the cursor
  and with some fonts reached into the keys row, no longer takes a tap
  meant for a key.
### Projects: when it will be done, and how far it goes by itself

- Each project says when it will be done, with the reason beside it in
  words: "About 8 days: 2 of 6 points met in 4 days." When points wait on
  you, the estimate says "after you answer" and counts that wait as yours,
  not the agents'. It says when it can't estimate: "No estimate yet: no
  point has been met." It shows on the list (in place of "last touched"), on
  the project page, on the phone, and in Tell's draft.
- One line on the project page sets how far its routes go without asking:
  Ask before each merge, Merge, ask to deploy, or All the way. Routes stop
  exactly there. Every project, new or from before this update, starts at
  "As each route says": nothing changes until you pick a level, so an update
  never adds a stop to a route. A route held for
  you shows on the page with Go ahead, and every step taken without asking
  is listed, with Undo while it can still be stopped.
- All the way unlocks only with a production check, somewhere to check it
  live (Verify knows where the project runs), a way back (a rollback
  command) and a track record of clean merges (5 by default, settable per
  project). A live check that would be skipped is not a check: the route
  holds and asks you instead. The option says what is still missing. If the production check
  fails, MindFlock runs the rollback and tells you in a Needs you card.
- The project page's lede no longer says "Written from N facts · nothing
  older than"; only "as of" remains, when a computer isn't answering.
### First prompt running

- A new install opens on Home with nothing over it. One line under the box
  says where the agent will work and with which agent, or the one thing in
  the way with its fix beside it: **Install Claude Code** (or the one command
  to run), **Sign in**, **Start a new project**, or **Save its N files as the
  first commit** for a project with no commits. Then the sentence and Enter
  start the session in that project: no click besides, where the old
  three-step card took three.
- With no agent yet (or not signed in, or no git), Enter in Home no longer
  starts a session that can only fail: the words stay in the box, the line
  says what to fix, and the same Enter starts the session once it is fixed.
- Home's first sentence on a new install goes to the project found on the
  computer, not the general folder.
- A project with no commits is no longer started as an empty copy: the line
  offers to save its files as the first commit (ignored files stay out).
- Offline, **Install** says the install didn't finish and shows the command,
  instead of saying it worked.
- Taken away on a new install: the three-step first-run card, the corner
  welcome card and its tour offer, the Setup chip before the first session,
  the *Get set up* card and the three-column explainer on the empty grid.
  The desktop app's first launch asks only which agent, then opens Home.
- A returning person, and anyone upgrading from 0.24, sees none of this.
- A missing `}` in Home's stylesheet no longer drops the styles of every
  rule after it; a test checks every stylesheet's braces.
### Reach and return

- **A file view** in the Diff tab: open any file of the session's workspace
  from a file name or a double-clicked line of the diff, a check card or a
  review thread. Syntax colours, the session's changed lines marked, find in
  the file (Ctrl+F), go to a line (Ctrl+G), search all files (Ctrl+Shift+F),
  and **Open in my editor**. A 20,000-line file opens at once (only the lines
  near the view are drawn).
- **A small hand edit**: pick lines, Edit, Save. Written into the worktree
  only (paths outside it, `.git` and links out are refused; a file the agent
  changed meanwhile is not overwritten), shown in the diff within a second,
  and told to the agent in one line with its next prompt, whatever CLI it
  runs. On the phone the view reads and searches only.
- **Open in my editor goes to the file and line**, in each editor's own way
  (VS Code family, Zed, Sublime Text, JetBrains, Vim, Neovim, Emacs, Helix,
  micro), from the file view and each diff file's header.
- **Review threads on the checks row**: each open thread's author, first
  words, file:line (opens the file view there) and its link.
- **The ticket a session came from** is on the bottom bar and opens it; a
  move on the board shows there (*moved to In review*) without a reload.
- Taken away: a diff file name no longer opens the whole-file diff (the
  file view replaces it there; the Map's Open diff still shows it).

### iPhone app

- Home's field and a session's box stay above the keyboard in the app: the
  web view no longer runs under it.
- A notification's card opens over Home when the page is already showing,
  instead of under it; `mindflock://home` and `mindflock://projects/<id>`
  open those places.
- The back swipe works in the app, and never leaves the computer showing.
- After a short stall the app puts back the page it still holds, with the
  open card and the typed words, instead of loading it again; a notification
  opened during the stall opens its card once the page is back.
- A finish line's notification, and one for a kind of card the app doesn't
  know, shows its headline and **Open in MindFlock**, never Yes or No.
- `ios/scripts/sim_server.py` and `live_ui.sh` run the app against a scratch
  computer; `tests/unit/test_ios_calls.py` fails when a call the app makes
  goes away.

### Says what it does

- **Judge 19.** A closed first session's folder can be put away again:
  only a program whose working folder or open file is inside a folder makes
  it "in use", never a path in a program's arguments (the tmux server's own
  line named that folder for as long as any session lived), and MindFlock's
  own tmux server never counts. Rebase and push, the Sync step and both
  merges apply exactly the commit they kept against (one fetch, then `git
  rebase <commit>`, never `git pull`). A file saved while a rebase or merge
  ran is kept in a second commit before the put-back after an abort, and the
  answer names it. The preview's scratch MindFlock has its own Trash, and a
  MindFlock on a scratch home never asks the system Trash. No doc or screen
  says a cleanup deletes in place any more: every one moves the folder to
  Left over.
- **Merged with v1.36.** A deleted session's hand edits waiting to be told,
  its ticket and its messages kept for Send again go with it; the file
  view's and First commit's git calls carry the pinned git settings like
  every other git MindFlock runs.
- **Left over reads right the first time.** Its first lines say what the
  page is and what Put back and Move to Trash do; the empty page says what
  will show up; a group counts "30 folders"; each folder says how long ago
  it was put away and names its repository instead of a path repeated on
  every row; "Move all to Trash" shows only for two or more; the page no
  longer touches the window's edge, and rows lost their empty first
  column.
- **An editor keeps the folder of the file it edits.** `nano
  <folder>/notes.txt` started from another folder has no file of it open,
  so nothing held the folder while nano held the unsaved text. An editor's
  arguments count now ("process 812 (nano) is editing a file in it"); any
  other program's still only say whose a folder is. On a Mac, `ps` failing
  no longer throws away the whole reading: only a running editor can't
  tell then.
- **A submodule works in the Trash.** A folder with a submodule sent to the
  Trash was refused by git there until it came back: git is told where the
  submodule went, and told again when the Trash's Put Back returns it.
- **`mindflock clean` says what it does.** Since 1.0 nothing is deleted:
  what goes moves whole to Left over. Its help and output still said
  "removed", "N removed, X freed", `git worktree remove`, a patch in
  kept-work and "delete one with --remove". They say "moved to Left over"
  now, the summary says nothing is deleted and that the space comes back
  when you empty the Trash, and the table's FREES column is OWN.
- **`mindflock leftovers`: Left over from a terminal.** It lists the
  folders MindFlock put away, with their size, age and why, in 80
  columns; `put-back ID` moves one back, and `trash ID` sends one to your
  Trash after asking (`--yes` for scripts).
- **Windows: Left over says why a folder stays.** A folder a program
  holds open (an editor, a terminal in it) can't be moved on Windows, and
  Left over said "Access is denied" or "Windows didn't move it to the
  Recycle Bin (code 120)". It now says a program most likely has it or a
  file in it open; the Recycle Bin's other answers are words too. A
  junction inside a folder is a link now, as a symlink is: its target is
  no longer counted in the folder's size or in the Recycle Bin's size
  check, and a junction itself is never put away as a folder.
- **Left over lists Commits kept fast with many pins.** It counted what
  each pin alone holds with a git command per pin, about 300 each time the
  page loaded for 100 folders in the Trash; one walk per repository now.
- **Linux: one program you can't see no longer keeps every leftover.** A
  program of yours that Linux won't show you (it holds powers your other
  programs lack, as a `systemd --user` often does) was read as possibly
  holding every folder, so nothing in Left over could go on such a
  machine. It is left out now, as another user's program is, and the
  Left over list still says MindFlock sees only your own programs.

- **Rebase and push, the Sync step, team-run merges and the development
  checkout's update keep your checkout first (judge 18).** Wherever
  MindFlock itself runs a git that writes your working tree from other
  commits, it keeps the checkout as it is first, the way Rewind does: an
  ignored `.env` with your own values that the incoming commits now track is
  kept under Commits kept, and the answer names it. No keep, no run. After an
  aborted rebase or merge, the checkout is compared with that keep and put
  back before anything says "nothing changed". MindFlock's own shell lines
  (the Sync step, the update script, the Push button) run git with the
  pinned settings, and a line you wrote runs with your own config. Newly
  pinned: `rebase.updateRefs` (a rebase no longer moves your other branches),
  `rebase.forkPoint`, `push.followTags` and `push.recurseSubmodules`.

- **Your git config never changes what MindFlock's git overwrites (judge
  17).** Every git call MindFlock makes pins the settings that could make
  it drop or overwrite something (`submodule.recurse`, fetch pruning,
  which every fetch and pull also turns off with `--no-prune`, auto-stash, `pull.rebase`, automatic gc, and two that hide changes from
  status), from one table in `backend/gitutil.py`, listed with a reason
  each in docs/configuration.md. A test fails if any git call skips it.
  Independently, a submodule with uncommitted or untracked files is kept as
  real files before a Rewind, a PR refresh or a clone session's resume.
  Delete and Move to Trash name the programs MindFlock didn't start that
  work in the folder ("Also in use by programs MindFlock didn't start: …")
  and never end them; **Delete anyway** / **Move anyway** go on.

- **A clone inside a checkout is kept whole before an overwrite (judge
  16).** Rewind, a PR refresh and a clone session's resume keep the files of
  a git clone nested in the checkout as real files, not a pointer, and say
  so ("kept 3 files of vendor/lib, another git clone inside this folder");
  when they can't, they refuse and change nothing. Forget keeps a stopped
  merge's staged versions, and refuses, leaving the row, when anything
  couldn't be kept. The clone search looks everywhere but node_modules (a
  package's own .git there is noticed), and a row whose folder wasn't
  searched in full says it may hold a clone. A kept submodule history can
  be read with git again.

- **Every ref MindFlock owns keeps what only it holds (judge 15).** Only a
  branch, a tag or a MindFlock pin counts as holding a commit, one function
  for every check. A checkpoint forgotten or taken again, a PR head fetched
  again after a force-push and an expired merged pin are pinned under
  Commits kept before they move, unless a holder has the commit. Forget
  keeps what was staged too, asks first saying a folder that still exists
  stops being a checkout (its files stay), and leaves git's note to git; a
  folder that comes back afterwards is a row, "a folder without its git
  record". A clone with a live worktree record stays put. Commits kept is
  one row per held record, with one Drop naming the count and the newest
  commit. In the agent pane, what descends from the agent is the agent's
  wherever its session is (a snapshot keeps reparented ones); Delete names
  whatever still runs in the folder it moves. On Windows a Recycle Bin set
  to delete outright, or too small, refuses instead.

- **What MindFlock can't see, it doesn't forget by itself (judge 14).** A
  folder moved to the Trash and no longer where MindFlock put it (emptied,
  dragged out, unreadable: it can't tell) is a Left over row, "No longer
  in the Trash", with one press, Forget it (or Forget all); until then
  git's note stays locked and pinned, and a folder dragged back is its old
  row again. Forget it keeps its commits first, its HEAD reflog's too.
  Every held row says where its commits are; a whole clone says its
  unpushed commits leave with it when the Trash is emptied. One door moves
  a branch everywhere (resume, PR refresh, Setup, update, cleanup, Delete):
  the old tip is kept first unless a local branch or tag has it, never a
  remote-tracking ref. A Rewind or PR refresh keeps the staged index too.
  The Shell tab's programs are yours: Close and Move never signal them, and
  Delete asks "End them and delete" before ending them; a nohup or setsid
  job is never signalled.
- **Nothing is deleted in place: a folder that goes is moved, whole.** No
  press and no pass deletes your files where they are any more. Remove,
  Remove all, Put it away, Throw it away, Clear, Delete session, Disk
  cleanup's Remove and a launch that needs a branch a closed folder holds
  all move the folder, by one rename, into MindFlock's holding folder next
  to the worktrees (the same disk, so nothing is copied; a folder that
  can't be renamed stays and says why). Git is told where it went, its
  commit is pinned and its branch is free. To-do → Left over lists them as
  "Put away · N folders · X GB" with Put back (at the same path, every
  byte as it was: uncommitted and ignored files, the index, a detached
  HEAD) and "Empty · frees X", the one real delete: pressed by you, per
  row or all, and only of what sits in the holding folder. Nothing empties
  by itself. So a file written at the last moment, a node_modules git
  tracks a patched package in, a git that stops half way or a wrong "safe"
  now cost nothing. Also: no pass deletes a pin; a pressed Close lists what
  its agent left running under every mode (under Off it ends nothing); a
  reading of programs that can't see other users' says "can't tell" where
  another user owns a file; `/api/cleanup/finished` names the real mode.
  The move is made where a folder would have been deleted, not by its
  callers: the engine's Kill, a launch that finds a folder at its path, a
  failed start whose checkout holds anything git sees, a temp clone Disk
  cleanup removes (from the button or by itself) and any working folder
  handed to the one removal door all move it, whatever folder it is under. A worktree nested in it (an agent's
  `.claude/worktrees/…`) and a submodule go along and come back working.
  A branch is deleted only once something else holds its tip. Put back and
  Empty take turns; Empty acts only on a folder that is there, and its
  dialog counts the commits only that folder has, read when you open it
  ("3 commits here are on no branch: they go too"), so a branch deleted
  since is counted; if there are more at the press, nothing goes. Disk
  cleanup calls a temp clone safe only when its gitignored files and
  hidden (skip-worktree) edits exist elsewhere too.
  One delete, by structure: in the whole backend only the removal door
  deletes a folder or your file in place, and only what Empty names or what
  the same step has just made and nobody has touched since; a test reads
  every module and fails on any other delete. Disk cleanup's scratchpads,
  preview sandboxes, temp clones and single files, a failed clone's
  leftovers, a deleted peer share and the folder a re-clone needs all move
  to the holding folder too. Delete ends the agent first, then moves its
  folder (an agent that won't end keeps it, and says why). Empty's count
  reads every git folder inside: nested clones, a detached HEAD, stashes, a
  merge stopped half way, and says where; a folder committed in after it
  was put away is not emptied until you look. A commit Put back still keeps
  is listed under "Commits kept" with Drop. `mindflock uninstall` says
  plainly that it deletes, and that `--purge` deletes the holding folder.
  MindFlock never deletes a person's folder: Left over's Empty is now
  **Move to Trash**, which moves a put-away folder whole into your system's
  Trash (macOS, Linux/WSL, Windows) in one step, so the Trash's Put Back
  restores it; it leaves your disk when you empty the Trash. On a disk with
  no Trash the button isn't offered and the row says where the folder is.
  Drop of a kept commit says it deletes only the pin, and no longer trusts
  a remote branch that may be pruned. A clone with checkouts outside it is
  never put away (it would break them). Rewind to here, a PR checkout's
  refresh and a clone's resume keep the work they overwrite first, ignored
  files in the way (an `.env`) included. A new session never takes git's
  note of another, moved worktree for its own. git's note of a put-away
  worktree is locked until it is gone for good, so your own `git gc` never
  prunes its staged work, per-worktree refs or submodule history while the
  folder waits in the holding folder or the Trash; every commit it names is
  kept at Move to Trash. When you empty the Trash the note goes too, unless
  it holds submodule history: that stays as "History of …'s submodules"
  with Drop. Delete ends the session's shell too before its folder moves,
  and a clone's resume never moves its branch over commits it would lose.

- **Nothing is removed by itself any more: Left over is a list, one click
  each.** With the default settings MindFlock removes no folder, branch or
  file and ends no program without your press. To-do → Left over is one
  calm place, grouped into folders, branches, programs still running and
  sessions still open: each row says in one line why it is safe or kept and
  has one button, and the folders say what they hold and what you would
  free ("Remove all that are safe · frees 4.20 GB"). Each press is checked
  again first; what is no longer safe stays, with why, and Reopen brings any
  removed folder back. Automatic tidy is a setting under Settings ›
  Experimental, marked not yet proven; an install that had it on (Disk
  cleanup's Automatic, or the tidy of an earlier 1.0 build) is switched off
  once and the 1.0 news says so in one line. Agents still stop by
  themselves (sleep, a finished worker closing, a quiet session): that
  only stops the agent, which resumes, and keeps its folder; anything else
  its pane left is ended only after a close or sleep you pressed, otherwise
  listed under Programs still running with End it. The merged-branch tidy,
  the temp and stray sweeps and the home's removals of old copies and
  archives run only under that setting too. A test walks every caller of
  the removal door and names what stands behind each.

- **MindFlock never deletes anything of yours without your word, and shows
  less junk.** Under automatic tidy (above) it removes a closed session's folder only when
  nothing in it can be lost: git says it is clean, its commit is on a branch
  or remote, every ignored file is rebuildable or the same as the main
  checkout's (.env), no other checkout is inside, no merge, rebase or
  bisect is under way, and no program runs in it (looked at again right
  before, and the ignored files read again last). It moves whole into the
  holding folder (above), and Reopen puts it back at the same path. Any
  other folder stays, and it is offered in To-do → Left over with its one
  reason and its size: Open, Put it away (the folder moves whole to the
  holding folder; Reopen gives it back as it was), Save it to its branch,
  Throw it away (the same move).
  A kept copy is never removed to make room for a newer one, and one a
  Reopen couldn't put back is listed there until you delete it. One rule
  decides every removal of a worktree nobody asked for — the tidy, Disk
  cleanup's pass and its Clear, the re-run and review reclaims: Clear no
  longer saves a folder's own .env aside to remove the folder, nor takes a
  full clone; those stay with their reason until you remove the one item.
  The ticket pipeline asks it too: a re-run or a PR review's re-clone keeps
  the last run's folder beside it instead of deleting it, and its startup
  prune removes only empty folders. A commit only a remote-tracking ref has
  is not held (a `git fetch --prune` drops it): a detached HEAD is pinned
  before its folder goes. A merged branch is deleted only while it still
  points at the commit that was judged. Reopen never removes a folder made
  at its path meanwhile, and Put it away killed at any step loses nothing
  and leaves nothing behind. A tidy stopped before its removal is looked at
  again by the next pass (finished, or its mark taken back), never called
  tidied while its folder stands, and a Put it away stopped there stays in
  Left over. A program with more open files than MindFlock reads keeps
  every folder while it runs: a reading that was cut can't tell. Where
  nothing can be proved lost or running, the folder stays: a file a git
  filter or line-ending rule covers is not "clean" by itself (Put it away
  moves its bytes as they are on disk); on a Mac a program's arguments are
  read too (`nano <folder>/notes.txt` run from elsewhere keeps it); the
  reading that lets a folder go is taken then, and read once more right
  before it goes; a stopped tidy writes nothing into its folder (an older
  version's is mended only with what its mark says its removal took; with
  Cleanup off, no file is touched); and Reopen of a Put it away stopped
  before its move keeps the folder as it is.
  Git's note of a worktree is dropped only by the step that removed that
  folder: never one that is merely missing (moved by hand, an unplugged
  drive). A General folder goes only when empty. A close ends only what is
  still in its agent's pane's process tree as it read it before the kill,
  in the same boot, each process by its start time; never a job the agent
  detached to keep running, an editor, a pager or a multiplexer (vim,
  less, tmux), what you started in the Shell tab, a program
  that serves a port or socket (a database, a dev server, tmux), a
  MindFlock server or what one started: those are listed in Tidy up with
  their port and End it, and what it ends is named on its Recently closed
  line. On a Mac a
  folder is matched in the case the disk has it, and a name with a line
  break is still seen. Every removal and kill of the cleanup goes through
  one place and is written with its reason to `logs/removals.log`. Pins
  under refs/mindflock still show in `git log --all`: hiding them needs a
  change to your git config, which MindFlock leaves to you. A newer
  MindFlock's copy of your state is never removed. A folder left by a
  session that crashed, or one you renamed, is offered in Disk cleanup,
  never removed by itself. Two MindFlock servers on one home no longer tidy
  a folder the other is reopening, and a Reopen that was stopped half way
  finishes on the next one with every file. Logs, old state copies and what
  a crashed test run or preview left in the temp dir no longer pile up, and
  a save killed half way leaves no temp file. Everything MindFlock makes on
  disk or leaves running is in one table with its owner and its end, and a
  test fails on anything new that isn't. Merged branches of agents'
  sessions that are gone are removed under automatic tidy (pinned for 30 days by a hidden ref;
  never a branch you made); such a pin goes only when a branch or tag here
  holds its commits, or the remote says so right then. An old transfer in
  the inbox is removed only while it holds exactly what arrived. Settings →
  Disk cleanup says in one line what MindFlock uses now and what it frees
  by itself, and when. Cleanup off stops all of it.
- Needs you cards read in one order: the project and which point of its
  finish line the answer moves, in one quiet line; the decision as the
  headline (a question is its own headline, no more "Has a question for
  you" over a block that hid it); one paragraph; the answers, with the
  agent's own pick marked; and "If you don't answer:" with what waits behind
  it, in one quiet line. A choice on a route says what the pick lets go on
  and has no Details fold; a failed stop says why in plain words ("2 of 43
  tests fail, in src/App.test.tsx"), the runner's raw line under What it
  said. "Is this the finish line?" lists the project's points with what
  proves each; "Let's change it…" opens them on the project's page. The
  list on the left says the decision, its project and session under it,
  grouped by project when there are projects, each heading the project's
  state in the Projects page's words ("Invoice export · Waiting on you").
  A card to check keeps its files, checks and how far Yes goes under one shut
  Details line, and says what nobody checked by name above it; a failed
  check stays open. The same on the phone.
- The corner card no longer covers what you are about to press. On a slow
  computer it sat on Home's Start and "One session with all 3 lines" (Home's
  field grew under it as lines were typed) and on the middle of the terminal
  being clicked into, and the press landed on the card. It now treats Home's
  buttons as buttons, keeps Home's typing box, plans and foot clear, moves
  when a button comes under it, leaves the newer half of the terminal you
  type in free (folding to its line where it would reach it), and lets a
  press in its first half second at a new place through to what is under it.

- A picture sent from Home shows in its thread as its chip (its small picture and name, opening it), where the bare code used to be.
- A question for Home's agent asked while it was asleep is no longer lost: one that never reached it is typed once more when its prompt is up, and "answering" always ends, in words with what to do.
- Home's agent says what it is doing while it answers ("Reading what api-auth last said"), with the time so far and Stop; under the answer, How it got this. The phone's Home shows the same, and a picture's chip.
- Home's header no longer says "Ready" while Home's agent sits at a screen of its own (a sign-in, a first-run menu): it says so, with Open Home's agent beside it.
- Opening MindFlock lands on Home, with what needs you, unless the address names a place (a session, a page, a link): then it opens there, and a reload of it stays there. Within a visit a click off Home still goes where it was clicked. Pressing Home's row while Home is open puts the keyboard in its field. A ticket from Incoming that waits in Home for a few answers has **Answer in Home**, which opens Home at it; in a narrow window Home's Shared files is the paperclip alone, on the modes row. Home's field says who a line that names nothing goes to (**Talking to search-index ×**, **Send to search-index**): pressing a session's name in Home's thread, opening it or answering it there talks to it, × is Best place, and twenty quiet minutes lapse it. It follows the order you sent lines in: one that lands late (its Undo grace, a busy session's queue) no longer takes it back after a later send or after ×, even one pressed a moment after the send. The corner card folded to one line keeps its count, Answer and Later inside the card ("asks you · when" gives way), where they had slipped past the window's edge. Start right no longer takes a screen named as where the work goes for a screen to make: "add a loading spinner to the dashboard" just starts. The newest entries in Home's thread are always drawn, so a line being read no longer jumps when an entry first laid out at a stand-in height takes its real one. A picture pasted into Home's field shows as its chip only, no longer also as a `file:` code among the words. What moved, for someone who has not seen it for this version, opens once at the first quiet moment: the first moment the screen is free for it before anything is pressed, however slowly the computer got there (it used to have to make it within 1.5 seconds of the load), or else a 30-second pause; never while you type in Home's field. Feature tips are no longer held off for good by Home's field having the focus while it is empty. Each send no longer rewrites the whole file of what each session is about: changes are written at most every two seconds and when the server stops, so typing stays quick with hundreds of sessions. A sentence you sent that may not have reached its agent is kept: it has its own card in Needs you, on the desk and the phone, with **Send again** and **Leave it**; the session's row says so; its Queue tab says it with the same two buttons; and a send that failed says "Kept on the session: Send again from Needs you". Renaming the session keeps it. For an agent whose screen MindFlock doesn't read, a quiet row says it can't see when that agent is waiting for you instead of "ready for your next message"; Sleep, Workers…, Plan first, waking and the cost readout ("Unknown", never $0) each say what that agent can't do, in its own words. An answer keeps one toast from the press to the PR, for every ship, not only the first, and it shows even with the corner card up, never folded away under "N more". On the corner card's folded line a long session name gives way and Later stays its full size inside the card. Start right takes "a tooltip on the export button" and "a log line when the sync job starts" for small changes, and a line that says it is small ("just the button, the theme already exists") just starts. A PR that opens while you type no longer opens its tab over your typing (the new tab took the letters typed next): its toast offers it, and a click opens it. A hand edit saved in the file view, or any edit made in the second the Diff tab opens, now shows in the diff (one made in that second used to stay out of it). On a slow phone, a tap on the keys row (^C while a command prints) is no longer lost: the terminal's rows redrawn as output scrolls wait for the press as well. An open Diff tab that cannot follow the folder for a moment (a failed or slow answer) says *Not following edits now* and keeps asking, then shows what changed; one failed answer used to leave it on an old diff for good, without a word. An answer's toast stays one toast while an earlier answer reports its later steps (*Pushed*, *PR opened*): those wait in the bell instead of pushing it off and back. On the phone, a key pressed as the keyboard opens or closes is not lost: the terminal takes its new size once the finger comes up. A ticket's description, title or acceptance criterion that is nothing but terminal escape sequences reaches the agent written out, instead of vanishing from its prompt. The slim corner line keeps its buttons inside the card with wider fonts: it tightens, then wraps. A file opened at a line (a search hit, a thread) stays at that line when its changed lines arrive after it, and when it reloads after an edit. A test that kills a child on a terminal closes the terminal before it waits, so the child can always finish exiting (on macOS a full suite run once waited on one for four hours), and any one test that runs past five minutes now fails with its traceback in local runs too, as in CI. A busy computer on your network no longer counts as a slow link for Auto: the time it spends building its report is taken off the round trip. Restarting an agent that can't pick up its last conversation (the Offline bar, a held pane, the sky's Offline list, Needs you's stopped cards, the top box) says it starts a new one instead of promising its conversation. Moving a session whose agent can't carry its conversation to another computer says it goes as a summary, instead of "nothing is lost". A Loop set to clear the agent's context each run, on an agent that can't (only Claude Code, Codex and GitHub Copilot can), says so in each run's note instead of doing nothing unsaid. A session's Account menu lists only the accounts that can run its agent (and the one it is pinned to), not every account of every agent. Home's row counts the sessions at work as the status bar does (two sends to one session are one working), and Home names this computer as the status bar does, without ".local", on the phone too. The bell heads the rows its badge counts Alerts, as its badge says, instead of "Needs you" over questions already answered. Keeping the last group in Projects' first sort opens that project, where its proposed finish line asks for a yes. With every session closed, the empty grid says "No open sessions" instead of "No sessions yet". In the preview (scripts/preview.py), a session started with a first prompt shows that prompt and works on it a few seconds before it settles idle, instead of sitting idle as if the prompt never went in. A project whose finish line you just agreed reads "Waiting on you" with "No session has worked on it since it was agreed" and a button to open its session, instead of turning red "Stuck" at once; agreeing tells no session to start, and Stuck means work that went and stopped. A project with an agreed finish line and no session says "No session is on it yet" in its In the way box, instead of "A question, waiting". A General session's tile head says "no repo" where a session's branch goes, with what General means as its tooltip, instead of a bare "General" that read like a branch name. The phone page opened at desktop width keeps Home's thread and the say-it bar in the same centred column as its head, instead of running the whole window under a narrow header. The phone's computer chip and its list of computers name each computer without ".local", as Home and the desktop do. A card answered on the phone no longer brings "The one before was answered somewhere else" when the list is read again before the answer comes back. The phone's Projects list offers one session as "This session looks like a piece of work of its own", as the desktop does, instead of "These 1 sessions look like one piece of work". A project opened on the phone shows what is in the way and its one action (Answer, Start one) before the "How far it goes by itself" setting, so the action is on the first screen. The phone's Move to sheet says what Never move this one does, "Keeps it on this computer, even when memory runs low", instead of "the ladder and Move to leave it here". A session moved from the phone says each step of its move in the phone's status line, from wherever you are, the session itself included: "To mac-mini at its next pause", "Moving to mac-mini…", "Moved to mac-mini.", or why it couldn't, which stays long enough to read. Delete tells the truth since Left over: the question, on the desktop, the phone and in `mindflock delete`, says the session ends for good and its folder moves to Left over, uncommitted changes and all, where Put back returns it, instead of "Deletes the folder … This can't be undone"; the toast says where the folder went, "Deleted search-index: its folder is in Left over" (and a branch that stays, when one does), its Open Left over button opens that tab, and Left over shows the folder at once instead of at its next minute's look. The several-sessions Delete says a branch's unpushed commits once ("1 commit is nowhere else", not also "commits never pushed"). At 390 px the lower bar says "Not done" and the edge its middle scrolls past fades, as the dialog tabs do. Your list, Couldn't do and Left over start 12px in beside the Needs you list on a wide window: only the waiting tab, which has the list, gives up its left padding. A new install's start line says where the project is ("Works in my-project (~/my-project) with Claude Code."), and Home's agent reads "Starts when you ask it something" until it has ever run, not "Asleep". A task typed in the top box or Home's field while Home is open large is no longer read against the session hidden under it. The top box's Send to a session and Start a new session rows go through Home like Enter, an entry in its thread with its wait and Undo, and a session picked under Pick one is where Enter then sends. Needs you names a choice's computer without ".local"; Projects' first sort says how many of your sessions it offers ("Of your 7 sessions, 3 look like 3 pieces of work."), and a finish line MindFlock wrote from the first prompt says so, not that an agent proposed it. Within two minutes of a send that started a session, a line that shares no words with its first task is asked, not sent: Start a new session first, the session just started second, and Enter starts the new one. A project made from a plain task reads it: "Make the login page load faster" is named "Faster login page", with the finish line "The login page loads faster". Once you agree a project's finish line, a project whose session already did the work says that work is not merged yet, and its button opens the session's Diff to ship it. A session named on a project page opens its tile, instead of being picked behind Projects with nothing seen to happen. Left over is one press from the computer menu (Open Left over, under Clean up this computer) and from Settings › Disk cleanup, where Settings search finds it by "left over" or "put back". A part Home is not sure about offers Take it back (its words go back in the box), no longer Drop it, and the phone says "Back in the box: it never went anywhere." where it said "Kept as an idea · taken back". On the phone, a first open with no session and no project says work happens in a project folder, the attach buttons show a paper clip, the Projects pill says "1 to sort" while a group waits, the list says what a project is before the first one, a project with no finish line says so once and has a field to say it, a member session that was deleted or closed says so ("Deleted: its folder is in Left over") and the page reads it at once, Needs you's ‹ names the screen under it, and "1 needs you" is no longer followed by "1 waiting". On the desktop, Needs you chooses the next card at the press, so another group's card never shows while the answered one flies off, and Move to › says why a computer has no room. Projects never offers a project named after a received-files transfer id or a line MindFlock wrote ("[Files from MindFlock"): sessions that received files and General sessions are left to sort by hand, and one made from them with no name is called Received files or General. A proposed name with no short noun phrase in the prompt is the repository's name alone ("shop"), never the repository plus the prompt's first words. A line naming a session just started is no longer held with "More than one session is called …" when that one session counted twice (its starting row, a Recently closed entry of its name, another computer's echo of it): a tie that is all one place is sent there. A session at its account limit says so on its sidebar row ("Waits for Personal to reset"), not only its task, and Home's header names the other computers after "Linked:", so none reads as the one Home lives on. A project whose one session merged no longer reads Done while another of its sessions holds work not merged yet (Ready to review, no pull request): its Next names what is left ("release-notes is not merged yet"). A PR that didn't open says why once, not "couldn't open the PR: failed to open a pull request". A sleeping session opened on the phone says "Asleep. Wakes on your next message" on the Reader too, where a finished one opens. While you were away's "finished" is one number on every screen: the server leaves out a check card about merged work from the moment the row says merged (the phone said "3 finished" over a list of 2 for a minute) and counts work checked live itself, as only the web did. A session in a real repository is always offered as a project: the General-folder check reads only whole paths, never a repository's bare name against the server's own folder. Work set aside before any merge no longer shows a green "Landed" on the web or the phone (the server never said so), and a project's "checked live" point is proven only by the work's own live check, never by a Verify run on the branch before the merge. Closing a project's session with unmerged work, or its computer going off, no longer lets the project read Done: that work still holds its point until it merges or the person deletes it. A route that stopped says "Route stopped at <stop>", never "Route finished", and a finish that skipped a failed stop says "Route finished; <stop> failed and was skipped", in the notification too. Work whose session was deleted is set aside, never done ("Set aside: you deleted its session", in the set-aside fold), and one whose pull request is still open stays listed as open work and watched until it merges or closes. Merged work in a project nobody has said where it runs reads "Merged" with "Not checked live: say where it runs" left, not done; after "Not now" it is finished as "Merged · no live check set". A route's join says "all N workers finished" only when each did, else "3 of 5 finished, 1 closed, 1 failed", and a team run's finish names the tasks it skipped or cancelled. Closing workers whose last report was FAILED no longer calls them finished: "Closed 3 workers of lead: 2 finished (a, b), 1 failed (c)." An agent can no longer tick off a to-do only the person can do: it marks it "the agent thinks this is done" for the person to confirm, and a follow-up's to-do closes only on the person's own answer. A newcomer's first hour reads plainly: the rail's Closed opens Recently closed instead of reopening, finished work reads Review it on Home at once (Not checked yet on its card), the Close question names commits only on that branch, a send says sending… with one action, the view tabs have no arrows and none stays lit under Home, the first day is one welcome line, and an empty project or a lane already done is said in plain words. Nothing reads finished or done when it is not: the empty Not done list counts set-aside work, Finished today names a stop that failed and was skipped, a team run with skipped tasks is not green, the auto-close toast counts a failed worker apart, All finished selects only finished work, and a to-do an agent says is done asks you to Confirm. A detail said for a feature that is waiting to start reaches that feature even while Home is talking to another session; when Home cannot tell, it asks with both. When the agent itself says it is done, its Ready to check card appears at once instead of after the 12-45 s wait; the notification still waits for the finish to be confirmed, and the card is taken back if the agent starts working again. On the phone a sleeping session says so on every tab: Diff too, and Shell says its next message goes in Terminal. Recently closed counts in the sidebar's terms ("444 closed · 2 folders", and what it leaves out are folders), and its Last used order follows the close time each row shows. Nothing in the phone's Needs you is cut off: questions and session names wrap. The phone starts a session in any folder (Project › Choose a folder…, and its first-open line says so); / on a phone points to the phone page; the folder picker opens a folder with ›; a touch screen shows no key hints; under Home only Home's card is on the page; a session stopped by a restart says so; Recently closed says when nothing is left to reopen.
- On the phone, a press is no longer lost when the page is drawn again under the finger (iOS gave no click when "10 need you" became 11 mid-tap): while a finger is down, Home's list and pills, the cards and Home's thread wait, and are drawn right after the press; a poll that brings nothing new no longer remakes Home's thread or its buttons. A card's open Files ends with **All changes**, one press to the session's whole diff. While Home is open on the phone, the list it covers is out of reach of a key or a screen reader too (its rows took no tap already), the phone's Home shows **While you were away** at its top (it was on the list Home covers), in one block with what needs you under it, and a Start right route whose agent never began says "<name> has not started: …" there too, as on the desktop, no longer "idle", and a phone that may only answer no longer offers Incoming in ⋯ More (the gate refuses it the computer's page).
- On the phone, Home opened from the sessions list ("Tell your agents anything…", +) is closed by the phone's Back, which no longer leaves the page; the words stay for next time.
- On the phone, every press on Home's field is 44 px each way (the Best place / New session / Ask Home pills by a larger hit area, the paperclip, mic and Send by size), and its rows still fit on one line at 320 px.
- On the phone, Home sits under the page's head, so its pills (need you, routes, projects) can always be pressed; need you opens the cards and Home comes back after.
- On the phone, a press on a card's answer is no longer lost when the list changes under the finger ("10 need you" becoming 11): the card on top is not drawn again while it asks the same thing.
- On the phone, /m#home opens Home and #needs-you/<card> opens that card; a card a link names stays on top, where Home sometimes covered it (on a fresh load, or right after answering the card before it).
- A part waiting out its 5 s in Home shows where it goes and why at once, with Undo and Send now; a held part's Undo reads Drop it.
- A picture pasted or dropped into Home's field is taken: a chip at once, the
  send waits until it is in, and a picture with no words asks for a few. Its
  code is no longer part of the name suggested for a new session.
- Projects, the page: the lower bar's Projects tab (in Reports' place) lists
  each piece of work by what is slipping, says why in one line and who waits
  for it, and opens one project with how it is going, what is in the way and
  whose move it is, its finish line with the proof for each point, and the
  sessions in it. Agree to a finish line or change it in place, move a
  session, rename, delete with Undo. **Tell Sam…** drafts what changed since
  Sam was last told; Copy marks Sam told, with Undo, and MindFlock never
  sends it. Reports is now Projects' **Numbers** tab, and every old link to
  it still works. On the phone, Projects is the third pill ("7 projects · 3
  wait on you"), and Incoming moved to ⋯.
- A letter typed right after pressing + New is no longer lost: what is typed
  before Home's field is ready is put into it, in the order it was typed.
- After a key pressed too early on a new card is refused, the next press
  answers it.
- Projects, the server part: a project is a finish line someone waits for, a
  few plain statements each true only with proof (merged, deployed, checked
  live, you said it works, tests with evidence). Sessions join by certain links
  or by the prompt you typed; what you moved stays moved; "Not one" is never
  offered again. The state word (Done, Waiting on you, On track, No finish
  line yet, Stuck) comes from rules, never a guess, and a finish line stays
  "proposed" until you agree to it. A prompt becomes a proposed finish line
  only when a plain rule can say what will be true ("The login redirect is
  fixed on mobile"); otherwise the page asks what done looks like. Synced to your other computers field by
  field; a deleted project stays deleted everywhere (`/api/projects`,
  `/api/project/{id}`).
- No tick boxes on session rows: Ctrl/⌘+click picks a row, and it lights up.
- The bottom bar shows the computer you are working on, and beside its name
  only what is wrong there (*laptop · disk 6 GB*); one click opens Computers
  with memory, CPU and free disk for each. It replaces the disk, devices and
  memory items, and usage shows only that computer's account.
- The corner card keeps the place it came in: it no longer jumps from the
  bottom right to a folded line at the top right a moment later, under the
  hand. It moves only when you change the screen (the window's size, the
  view, a pane or its tab, Home, where the keyboard is) or fold it.
- The corner card and the notices no longer cover the line you type on in a
  pane that fills the screen (1500 x 950 or 700 x 900): they keep clear of
  that pane's last lines.
- A session whose tile lies under Home open large now gets its corner card;
  and in a grid of four, while you type, the card of a session not in the
  grid shows instead of staying hidden.
- Work that stopped at your No no longer reads as finished. After a No to
  a permission the agent stops and waits; its card said "Export invoices
  as CSV: 3 files changed, not committed yet", as if the task were done.
  It now reads "Stopped at your No: 3 files changed, not committed yet",
  and the list row and the phone's list say "Stopped at your No".
- A permission's card says "Wants your permission" from its first second.
  Before its screen was read it said "It asks you something on its
  screen", though claude's own hook had already said it asks for a
  permission.
- A finished card no longer offers **Commit it** in a folder another
  session shares. The server refuses that commit (it would hold both
  sessions' work), so the card says so in one line and keeps **Not yet…**
  and **Open session**.
- Once claude names its conversation, its asks still get buttons. Claude
  Code 2.1.358 draws the name into the rule under a prompt, and every edit,
  command, tool or question ask after that read as "It asks you something on
  its screen", with no buttons.
- A plan card draws the plan (headings, lists, code) instead of printing
  its Markdown, says its title once ("…this plan: add page_size…", not
  "…this plan: Plan: …"), and its "Tell Claude what to change" says it
  keeps planning, with the box for what to change, instead of "Starts.".
- The corner card names the project its session serves in one short line
  above the question ("Invoice export · point 5 of 6"), opening it.
- A prompt first drawn unread (its terminal in the card, after a server
  restart) and read a moment later no longer holds Needs you under "This
  changed: see the new one": the card with its buttons takes its place.
- On the phone, an ask answered anywhere (the desktop, its terminal) leaves
  the Needs you stack at once, not up to 7 s later, and a changed list is
  read at once.
- A permission's No pressed by its number opens its box for what to do
  instead, as its line says, instead of sending the No at once; its number
  again in the empty box, or Enter, sends it.
- After an answer, its struck-through row in Needs you and its line in Your
  answers say what it set in motion, step by step ("Merged into main ✓ ·
  Checking it live · Next: point 5 is true"), and an answer that can still
  be taken back has **Take it back** on its row until something it started
  is done.
- A corner card that shows a prompt's own answers has **Answer in Needs
  you** under them again, the way to the whole card there; its ways out
  (Escape, a click elsewhere, a tab, Back, reload, Later) are walked and
  written down.
- The corner card shows a prompt's own answers in the words Needs you uses
  ("1. Yes", "3. No, and tell Claude what to do differently"), every one in
  sight, where it said "Sure, just this once" and "No thanks…".
- No tick boxes on session rows: Ctrl/⌘+click picks a row, and it lights up.
- The bottom bar shows the computer you are working on, and beside its name
  only what is wrong there (*laptop · disk 6 GB*); one click opens Computers
  with memory, CPU and free disk for each. It replaces the disk, devices and
  memory items, and usage shows only that computer's account.
- Projects on the Needs you cards: every card says what happens if you
  leave it ("Nothing happens, it waits. Point 2 waits with it, and so does
  Sam."). A card for a project's session names the project, and inside a
  group the cards on a project's last open point come first, then those a
  named person waits on. A session's first card offers its project once,
  on the page and the phone: "New project: Invoice export? · Make it · No".
  "Is this the finish line?" asks you once per project to agree to its
  proposed points.
- Projects keep who waits for them (from the ticket, the prompt, or typed),
  and Tell shows what changed since you last told someone, with a short
  draft to copy. MindFlock never sends it; copying counts as told, with
  Undo. Your decisions are kept with the project past 30 days, and Your
  answers say what came after each answer (`/api/project/{id}/tell`,
  `/api/project/{id}/told`).
- A question in steps stays on Needs you after step 1 when other cards wait,
  answered on its card by mouse or by number key: step 1 no longer counts
  the session as answered, so the next session's card no longer comes up
  while it waits at step 2.
- A session renamed at the moment MindFlock re-reads its saved list no longer
  shows up a second time under its old name.
- Home open large no longer switches off the shortcuts, the corner card and
  "What moved"; its row is in the session list from the first moment, so the
  sessions below don't move two seconds in.
- A finished session's card in a tile gives its words the whole width and its
  buttons a row of their own: it took half the terminal.
- A question in steps stays one card through step 1, step 2 and the review,
  in its place: Needs you no longer goes to the next session's card while
  the agent still waits on step 2 or on Submit — not when a key answers a
  step, and not while the next step is being read.
- A session's next question shows in Needs you at once, also after you
  answered one from it earlier in the same visit (it was taken as answered
  and hidden).
- A key answers only the card that was on the screen when it went down; a
  card that came in that moment, or a corner card that became another one,
  refuses it instead of taking it.
- "Yes, and switch to auto mode" now says it stops asking before it acts,
  not that it won't ask "about this" again.
- A prompt with a quoted question in it is no longer cut inside the quote on
  a card ("first "Which language?" with options …").
- Two sessions on one branch (a Duplicate session, or several in one folder)
  that ask at once each get their own card in Needs you. Only the driving
  window's ask was listed, so the others' asks went missing, and a key meant
  for one card could answer another session's.
- A card's paragraph follows the newest prompt: a second permission no
  longer says what the first prompt asked, never quotes the reply that ended
  the previous turn as what it said before asking, and never gives your own
  prompt as its words.
- In a 200 % window the corner card no longer vanishes: with no clear place
  for its folded line it now shows a shorter line (the name, Answer, ✕) at
  the right edge, and a terminal row of box rules no longer counts as text
  it must leave clear. The "More" link and "What it said before it asked"
  in a card's answer block take a 28 px press.
- On the phone, a plan in a card's answer block is shown formatted again
  (headings, lists, code) in its own scrolling box, with Show all, not as one
  line of markdown.
- A double press of a number on a two-step question no longer answers the
  second step: the half second in which a card takes no answer starts again
  on each step, and is timed from when the card is on the screen.
- The bell's number can be read in every theme. Under a coloured top bar in
  light mode it was white on white; it was also tiny and lay on the bell. It
  now stands beside the bell, larger, in the bar's own two colours.
- The ask window is gone from the code as well as the screen: every ask is
  answered in its card, the corner or a tile. The phone offers "Yes in all
  3" when several sessions ask the very same command.
- A prompt whose answers MindFlock couldn't read offers its terminal or
  session again, not a box to type an answer into a menu.
- A plain permission is answered in the corner with Yes and No (Y and N; No
  needs no why), with Later on the card's top line. A push, an rm or a
  deploy still opens the card, and keys follow the command everywhere: a
  push takes Shift+Y or Shift with its number, and an rm, a reset, a deploy,
  publishing or a merge takes no key at all, in the corner, Needs you and a
  tile alike.
- The answer block says each fact once: a permission card is headed "Wants
  to run a command", the paragraph says what for and the risk, and the block
  shows the command and "Runs in acme-api" (the agent's reason only when the
  paragraph doesn't say it), on the phone too. A question has one text field,
  its question as the block's title with the step quietly beside it, the
  steps already answered readable with a way back, and boxes that show a
  tick. Answers are in body size, and a tile's slim bar stays one line, with
  what doesn't fit under More.
- An answered prompt no longer comes back in Needs you for half a second as
  the server's copy of the same card.
- A two-step question goes on in its card: after an answer the card shows
  the next step where it was, not "This changed: see the new one", with
  nothing left highlighted from the step before and no other card jumping on
  top before the review step is sent. A card's buttons in a narrow tile (a
  2x2 grid on a small screen) wrap instead of being cut ("t quite…").
- A Needs you card's paragraph can be decided from. It quotes the prompt the
  agent is working on now (yours, or a lead's message), not the one the
  session started with, and never glues "It was asked to" onto words that
  aren't an order ("You asked: “the --total flag prints a sum line”."). A
  permission says what its command does, worst part first ("It wants to
  delete test/cart.test.js, then run npm test."); a program MindFlock can't
  read is said to be unknown and shown. MindFlock's own heavy-job slot no
  longer stands in front of the command on the card, the corner or the phone.
  Finished work says the agent's closing words with its caveats, and a
  worker's Thread line says "stopped without a report" only when it said
  nothing.
- Home: one place to tell any of your agents anything, the same on every
  computer. It is the first row of the session list ("1 of yours needs you · 5
  working") and opens as a pane in the grid. What you typed stays there,
  whole, with every place each part went (session and computer) and what
  came of it, live; a send that went well takes two lines; a part Home isn't sure about
  waits with up to four places, each with its reason, and 1 to 4 pick; a session's question is answered where it sits; Home's agent asks
  before it closes, deletes, merges or pushes anything. Its field is the top
  box's draft. MindFlock opens where you left Home, and on Home the first day.
  Ctrl+P sends to Home too, and shows the last three things you sent;
  Ctrl+Shift+Space opens Home. The docked Dispatch panel and Recently sent
  are gone: Home is both. + New (and Ctrl+N / Alt+N) is Home's field with
  New session chosen: one card a line with its project, computer, name,
  agent and route, each pressed to change; when a session already does the
  work the card says "Continue there", with "Start a new one" beside it.
  New's full form is under Options. Home's thread folds to one line while
  New session is chosen. In Ctrl+P, the New session chip (or Ctrl+N /
  Alt+N) shows the same cards, with the terminals still in sight. The phone
  opens on Home too: the thread in one column, one line for what needs you,
  and the same field (paperclip, pasted pictures and the mic included); a
  question is answered under its entry; ‹ Sessions shows the list. A new
  card the server has no project for says Pick a project, and Start waits
  for that press (desktop and phone). A start that couldn't happen (this
  computer short of memory, a folder that isn't there, a refusal) comes back
  on New's form with the words you typed as its task; Help's "where do I
  type the task" points at Home's field. Home's Options schedules, saves the
  setup or files a ticket in a panel under the cards (each card's project,
  agent and computer go with it), and Incoming › Scheduled's + Schedule a
  task opens it there. New's first page is the sky's alone: words always open
  New's form with them as the task, and on the phone, closing a card, a
  sheet or a question that Home opened brings you back to Home. Several new
  lines in one project start as one group from Home's field: Each its own PR
  or One PR for all, and All at once or N at a time; a line of ticket IDs is
  looked up first, and one that can't be found holds Start. New no longer
  takes a list (Incoming's Start together goes to Home's field), so a group
  no longer gets a name of its own or a route of its own: it is named from
  its first line and starts on Settings' fast-track default.

- An answer lets go everywhere at once. A permission you allowed for a long
  command stayed "needs you" on the card, the count, the row and the phone
  until the command finished (half a minute and more), and came and went
  meanwhile; a refusal came back a few seconds later, and a No's reason waited
  behind it. Now, wherever it was answered (the card, a key in the terminal,
  another window, Esc), it is gone within about half a second here and the
  reason reaches the agent at once; the phone drops it in the same moment
  instead of at its next look. A new prompt right after still shows.
- The router knows what each session is about: the words of what you asked
  it, the files it changed and its PR, kept per session (closed ones for 14
  days, other computers' too) and read when a turn ends. "that csv header
  thing", "limiter.py returns 500", "pr 41 needs a changelog line" find the
  right session, and the reason says the fact ("You asked about csv header
  there 20 min ago"). Measured on 435 prompts typed on this computer
  (scripts/qa/router_replay.py, counts only): the right session first went
  from 32% to 57%, wrong sends from 28 to 0, new sessions started though
  one fitted from 35 to 5. A session that is busy is still the place for
  its own work: busy is said and the prompt waits there. A session named in
  quotes or inside a long message is asked, not sent to. Your corrections
  count next time.
- A question MindFlock can't turn into buttons no longer reads "Idle. Ready
  for your next message" after 45 s with the question still on screen, and
  its card stays in Needs you until the screen really changes.
- A session whose box holds words you typed and didn't send says on its
  Terminals tile how many messages from other sessions wait for them ("Idle.
  2 messages wait until you send what you typed"). Before, they waited
  without a word.
- An agent's permission question about a test run or a build shows the
  command it typed again, not MindFlock's `mindflock-slot` wrapper, so "Yes,
  and don't ask again" no longer offers to allow every command behind the
  wrapper. Heavy commands now take turns only in sessions that don't ask for
  permission (bypass permissions). In a session that asks they run as typed,
  and `mindflock slot --status` counts them per day and mode, with how many
  ran while another heavy job did. A rule already saved for the wrapper is
  left as it is.
- After Rename… from a session's menu the keyboard stays on that session's
  row instead of jumping to the first row of the list.
- Closing several sessions at once names each one with words typed in its box
  and not sent, as it names uncommitted files, before they are lost.
- After closing several, the Undo stays 30 s instead of 10; Recently closed
  can Reopen all the ticked sessions at once instead of one list visit each.
- Home's thread is kept on the server: everything sent from Home, Ctrl+P,
  + New or the phone is one entry, with each place it went (session and
  computer), its state as Dispatch has it and what that session is doing
  now, live over `/api/home/live`, for 30 days. Home's agent sleeps until
  asked and answers in the thread; it can only ask for a close, delete, merge
  or push, and the server does it after your own press. With several
  computers there is one Home: it lives on one computer on 1.0, sends from
  another are kept and join it when it is back, and moving it never leaves
  two threads.
- The router knows what each session is about: the words of what you asked
  it, what its agent said it did, the files it changed and its PR, kept per
  session (closed ones for 14 days, other computers' too) and read when a
  turn ends. A rare word (a file, a feature, an error) is kept for the
  session's whole life; every word counts a little less as it gets old.
  "that csv header thing", "limiter.py returns 500", "pr 41 needs a
  changelog line" find the right session, and the reason says the fact ("You
  asked about csv header there 20 min ago"). When it is not sure it asks quickly: at most three sessions,
  each with the fact that tells it apart, and a new session (first when no
  session shares a rare word). Measured on the last 30 days of prompts typed
  on this computer (365 prompts, 40 sessions at a time;
  scripts/qa/router_replay.py --part test, counts only), kept apart while
  tuning except for one choice made after seeing them (every word fades):
  the right session first went from 30% to 56%, among the first three from
  34% to 68%, among those it asks about from 41% to 71%; wrong sends from 31
  to 0, new sessions started though one fitted from 32 to 5. A session that
  is busy is still the place for its own work: busy is said and the prompt
  waits there. A session named in quotes or inside a long message is asked,
  not sent to. Your corrections count next time.

- Reopening a session whose folder was tidied away brings its own `.env` and
  other untracked files back, even when the project's checkout hook had just
  made a fresh one; a copy that can't go back stays kept. It no longer touches
  git's note of your other worktrees (one on an unplugged drive).
- Typing straight into the wrong tile is caught in time. When you pause,
  the tile reads what is in its agent's box and, only when sure, its status
  row says "This looks like billing-export's work, on ml-rig" with Move it
  there: the words leave this box (only if they are still exactly those)
  and go to that session, with Undo; words that can't be taken out safely
  are copied and it says so. Pressed Enter first? The "You sent" line says
  the same, with Move. New (and the phone's +) says "billing-export is on
  this: …" above Start with Continue there or Reopen; Start is unchanged.
  The tile with the keyboard shows its other computer's name in solid.
- "Remove from the list" on a closed session takes away its line only. What
  was kept from a tidied folder (its last commit, its own `.env`) stays on
  disk; it goes when you delete the folder too, and only once no other closed
  session shares it.

- One account is one line, however many of your computers use it. The bar's
  usage shows the accounts in use now and on which computer ("41% laptop,
  63% ml-rig"); the pop-up lists each account once with where it is used.
- The session list is not on the Routes page any more; Ctrl+B shows it there,
  and that choice is kept for Routes alone.
- Renaming a session back to its earlier name, or to the name of one deleted
  in the last day, no longer drops it from the list while its agent runs on.
- The tools agents use to lead other agents say more in less. A spawn or a
  message that got no answer is asked again once, safely, instead of "check
  before retrying"; a worker's report arrives summary first, with the
  evidence one call away, and a long one is cut to fit instead of refused; a
  message to six sessions reaches the five it can and names the sixth;
  list_sessions says who does what, since when, and who needs you; a computer
  that went quiet is waited for instead of "no computer named …"; a spawn
  says in one word whether it started; kill_session(mode="tidy",
  merge=true) merges finished workers and removes their folders in one call,
  and names the files that hold one back; answer_prompt takes choice=N. The
  tool list costs every session a third less context (about 16.6k tokens
  instead of 24k), with every tool and field kept.
- What got in the way in an hour of real use is fixed. Claude Code's newer
  "Trust this folder?" gate is answered like the older ones, so a new session
  no longer sits at it saying "Idle" with its first prompt never sent. Its
  question prompt is read as a question again: the card shows the question,
  each choice with its description and the review, instead of "Wants your
  permission" with the labels run into the descriptions; in a tile too short
  for the whole prompt it now gets a card, where it got none. A check card's
  line from the agent keeps its code and commit ids ("committed as af57b29"), where
  it read "committed the changes as on .". An asleep tile takes the message it
  says it wakes on: what you type there wakes the agent and reaches it, where it
  was lost without a word, and after a wake the keyboard goes to the agent, not
  to the tile's Hide button that the next Enter pressed. And while the server
  restarts, the tiles stay put instead of sliding under "Restoring sessions…".
  A message sent to a session whose box holds words you typed and did not
  send waits behind them (the tile's Queue tab counts it), where it was typed
  onto them and sent with them as one prompt. A tile waiting on you no
  longer draws an empty band under its card when the session is on no route.
- The Usage pop-up lists the accounts of every computer of yours, each as
  that computer reads them, and the bar shows the focused session's one.
- A new session starts from the project's main branch, whatever branch the
  folder has open, and New no longer asks for a "base branch". The menu is
  under Settings › Experimental for who wants it.
- **The top box reaches every computer.** "a new session on ml-rig that …",
  "fix the flaky test on the mac mini", "ml-rig: …" or "start something on
  ml-rig to …" starts the work on that computer, in the same project there,
  with the words that only say where taken out. It used to start everything
  here. Every session on every computer can be reached by its name or by what
  it works on: the words go on its queue there. Two computers that fit ask
  which; a computer that is off asks "Start it here, or when it is back?" and
  keeps the work until it is. Nothing starts twice: an answer that never comes
  says "may have started there". Works with a computer still on 0.24.2.
  Work kept until a computer is back takes its pictures and shared files
  with it, or says why it can't. Where each thought goes is said before
  Enter and after ("api-auth on this computer", "trainer on ml-rig"), and
  **New sessions start on** under the box picks the computer without words;
  the phone's Dispatch does the same. The phone's line under its box also
  asks where again: it stayed on "Looking where it goes…" while anything in
  its list was moving. Typed lines that go in one piece keep their line
  break instead of running into one sentence; "round to whole cents and add
  a test" starts new work; after **Change** on a line, Enter sends. **New
  sessions start on** shows the computer your words say ("from your words")
  and is hidden when every line goes to a session that exists; a pick there
  wins over the words. The box's field has one quiet focus style at every
  width.
- Finished work nobody committed gets a card in Needs you: "Add the stats
  client: 3 files changed, not committed yet", with **Commit it** (nothing is
  pushed) and **Not yet…**. Not done yet says what an unmerged branch has and
  the next step ("Finished, 3 files not committed", "Committed, not pushed
  yet", "Pushed, no PR yet", "PR open, not merged yet") instead of "Not
  merged yet". An agent that waits on your answer comes first in Needs you,
  before an overlap or a check. A Bash permission says "Wants to run a
  command", not "Wants to change a file". A check's proof ("the agent says
  so; not checked") and the Next line under the stack wrap instead of being
  cut, at any width. While a card's paragraph still reads the agent's last
  message, it no longer says the agent left none.
- An agent that waits on you is answered in one block, in Needs you, in a
  tile and on the phone: every answer its terminal offers, in its order,
  with its number and full words and what each one allows ("From now on, it
  runs “uv add” commands in acme-api without asking."). A permission asks
  "Allow this?" over the exact command, or the file's change as a coloured
  diff, with where it runs and what can't be undone, and a box to say why
  under No. A question shows its steps ("1 of 2"), boxes to tick and "Type
  something else" in place. What it said before it asked is one press away.
  In a tile it is one slim line of numbered answers; the corner pop-up
  answers a short prompt in place, and the bell draws the same block. The
  same command asked by several sessions is answered once for all ("Yes in
  all 3", naming them). A tile's card no longer cuts its headline ("does it
  loo…").
- Every Needs you card says what is going on in a short paragraph, the same
  on the web and the phone, with only what the card doesn't show already:
  what the work is, why it asks now, and what is risky or can't be undone
  ("…, and wants to add redis as a dependency for it. That adds a new
  package to the project."). No time, no "Yes: / No:", no repeat of the
  headline. Files and checks are under Details, shut, with
  one line. Headlines are whole, and a card to check says what is ready
  instead of "Ready to review".
- A question is answered in its Needs you card, every step and option. One
  MindFlock cannot turn into buttons shows the session's terminal in the card.
  The corner card is small: who, the question, Answer and Later. After an
  answer the next card says "Sent to billing-export".

- An agent's message or a queued prompt is never typed into words you have
  not sent yet. It waited only 45 seconds after your last key, so stopping to
  think sent your half sentence with the message on its end.
- A session you wake stays woken. It says "Waking" until its agent is up;
  a list read meanwhile put "Asleep, Wake it now" back and dropped its
  terminal. And while memory is low, one you woke is left alone for half an
  hour instead of five minutes.
- **Often used** at the top of Recently closed: up to five projects you use
  often, by how often and how lately you worked there. Click one to start a
  new session in it, go to the sessions open there, show only its closed
  sessions, or hide it (with Undo). Agents' workers do not count.
- A message queued for an agent that has just given a very short answer goes in
  at once. It could wait five minutes when the agent's grey suggestion for a
  next prompt stood in the box.
- The top box says "in its queue there" for a session that moved to another
  computer, instead of nothing.
- A session that comes back from another computer no longer changes the folder
  the New window opens on.
- **A pasted path works on the computer the session runs on.** Paste, drop
  or send a path to a file on this computer to a session on another of your
  computers (terminal, top box, Queue, New window, an answer, the phone): the
  file goes into Shared files, is carried there, and the agent gets the path
  there. A toast says so. A path that already is a shared file keeps its
  code. A path only mentioned in other words (a traceback, a question about
  a project file, /etc/hosts) sends nothing unless it is a picture or a
  document. A picture pasted for that session arrives there too (it used to land
  on this computer). Another computer's shared-file path, pasted here, is
  brought here. Secrets, folders and files over the limit are never copied:
  the toast says why. If copying fails, nothing is sent. Works with a
  computer on 0.24.2.
- **A rename shows at once.** The new name is on screen the moment you press
  Enter, in the list, on the tile, in the top box and a pop-out's title; the
  server's part goes on behind. Renaming again before it is done (a → b → c)
  just works, a late list never brings the old name back, and a refusal puts
  the old name back and says why. An invalid name, or one taken on that
  computer, is said before anything is sent. A session on another computer
  is renamed there, through the link. The server's tmux steps run side by
  side (two calls in a row instead of five).
- **The same name on two computers.** `acme-api` here and `acme-api` on
  mac-mini can both exist. Where it could be either, the computer is named
  beside it ("acme-api on mac-mini"). "tell acme-api to …" asks "Which
  acme-api: here or on mac-mini?" instead of picking one; "acme-api on
  mac-mini" names it exactly. A move to a computer that already has the name
  takes the next free one there ("acme-api-2"), says so before and after, and
  never fails for it. An agent can spawn a session here whose name another
  computer uses.
- **Pictures in the top box.** Paste, drop or pick pictures and files in the
  top box and the Dispatch panel: a chip shows at once, and Enter waits for
  the upload. A picture alone asks where it goes. The router never splits
  on it or changes it; it goes with its thought (with all of them when
  that isn't clear), including ideas, reminders, schedules and tickets. The
  agent gets a path that exists where it runs, also on another computer
  and in a new session's first prompt (a code there used to arrive as
  typed). A file waiting in a queue, idea or schedule is never cleaned out
  of Shared files; ✕ takes it back out unless something else uses it.
- **Session rows stay two lines and never move under the pointer.** A
  lead's **workers 3 ⌄** stays on its name's line, never over the line to its
  workers; the **⋮ ✕** have their own room on that line, and the time and
  route dots step aside whole on hover. **Select and delete several**: every
  row has a tick box (a lead's takes its workers; a computer's header takes
  all of it), **Select ▾** starts with finished, merged, crashed or offline,
  idle for a day, and the sidebar head becomes "4 selected ▾ · Close ·
  Delete… · ⋯ · ✕". Delete (the key too) asks once, naming only the sessions
  that would lose something: **Delete the N safe ones**, **Delete all N** or
  **Keep them**. Another computer's sessions are deleted there, a 0.24.2 one
  too.
- **The top box** shows the place Enter really uses, decided once by the
  server. A reply ("no, use the cache") goes to the session that asked;
  "later: ..." is kept as an idea; a project you name is the one used, now
  or on a schedule, and each row in Scheduled shows it. When several fit it
  asks. **Move it...** stays after sending and can keep the words as an idea.
  "Always ask before sending" holds on every route. Your words are never
  "corrected" ("request id" stays).
- **Free disk space for each computer, at the bottom left.** *This computer
  212 GB · mac-mini 35 GB*; one computer reads *212 GB free*. Under 10 GB a
  computer turns amber and says *low*, under 2 GB red and *almost full*.
  Inside WSL it counts the Windows drive that holds the Linux disk when that
  is fuller. A click lists each computer with *35 GB free of 228 GB* and
  **Clean up this computer**. The computers list and the phone say it beside
  memory. Each report carries `headroom.disk`. Inside WSL the popover also
  says when Linux's disk file holds 20 GB or more it no longer uses, and links
  to how to compact it (MindFlock never does it).
- **One answer about a piece of work.** A failed live check is one card in
  Needs you, and every place says "Live check failed". A merge made on this
  computer is seen within seconds. Yes on work its agent already committed
  goes on. **Set aside (n)** in Not done yet brings work back.
- **The queue** never shows "Not sent" for an answer that went through, keeps
  your place, and names the card that really comes next. **Change this** on
  an answer that belongs to a setting.
- **Stop all** says who is still finishing a turn and offers **Stop it now**.
- **Delete keeps a branch whose commits are nowhere else** unless you tick
  the box (`delete_branch`, `mindflock delete --delete-branch`,
  `GET /api/delete-check`).
- **Finished work leaves no folder behind.** Once a session an agent started
  is closed, its folder goes after ten minutes (yours after a day) when
  everything in it is on a branch; Reopen puts it back at the same path, with
  its small ignored files. Anything not committed, or in doubt, stays.
  Disk cleanup and Delete follow the same rule. Folders from before the
  update wait for one card: **Clear it**. Finished
  workers fold under their parent in Recently closed.
- **Moving a session.** Between this version and an older one the work goes
  whole and the conversation as a summary, said before the click. A session
  that moved away is not reopened as a second copy. The top box knows "move
  it to mac mini" and "bring it back".
  Words for a session that moved go to it on the computer it lives on, and a
  suggestion Claude draws in the prompt box no longer counts as typed text
  (it held a move and refused Bring back).
- **Merged is merged.** Work you merge yourself, before, during or after your
  Yes, by any kind of merge, reads Merged everywhere within seconds and goes
  on to its live check. A Yes on it says "Already merged".
- No agent runs on without a session: a close that lands while an agent is
  starting stops it.
- **The top box knows what you mean, or asks.** It first decides what a
  message is: a command, a question, a reminder for you, an idea, work for a
  date, an answer, a follow-up or new work. It sends or starts by itself only
  when the words are clear (a session's name, an option of an open question, an
  instruction with its project); else it asks, best guess first. The phone
  does the same.
- **The top box loses nothing.** Words not sent are there again after Esc, a
  click outside or a reload. Undo stays on screen when the box closes, and
  gives the words back. A message that has no place yet leads the box's list
  until you place it. While the box is open no key reaches a terminal.
  Elsewhere... and Move it... list every session, and Your list.
- First run: one click picks a folder. A missing folder is said where you
  typed it. Routes shows one number on the desktop and the phone.

### Really done: merged is not done

- **Open work.** Every session's branch stays listed until it is really
  done, through a closed or sleeping session, a move to another computer or a
  restart (`GET /api/work-open`, `work_open.json`). Each item says its stage
  (building, you, deploy, checking, failed, done) and what it waits for.
  Work merged before the update is not listed; work never merged is never
  dropped, and says how long it has been open. A session with no work of
  its own leaves by itself; an agent's workers are part of its work ("2
  workers still going"); a session deleted with its branch is set aside;
  a closed folder with changes not committed is open work. Many old
  unmerged ones fold into one line, set aside at once with an undo.
- **The note back goes once,** is tried again after 1, 5 and 15 minutes,
  and when its session can't be reopened a new session on the live branch
  carries the work on; if that can't start either, a card says why.
  Sent back, it leaves "failed" at once ("Sent back", then "Being fixed")
  and comes back only when it can't be delivered or its agent answered
  without a fix. "Where does it run?" comes after every other card.
- **Merges found by MindFlock itself,** after the session closed: the pull
  request by its address, else the commit on the live branch (merge commit,
  fast-forward or squash), dated by the real merge. A pull request closed
  without merging says so, with Set it aside. New commits after the work was
  done start a new round; the finished one stays listed as done.
- **Checked live.** In a project that runs somewhere, merged work waits for
  its deploy (minutes, GitHub's deployment or workflow, or a version address
  showing the commit), then an agent, told to look and change nothing, tries
  it live and says whether it works. It runs with your agents' usual
  permissions, so that is an instruction, not a lock. A later deploy that has the merged commit counts, and
  ordinary CI is not a deploy. With no checklist, one is written from the
  merged change first. Every step passed with evidence: done, no card.
  Anything else: one card, **It works** or **Something's wrong...**, whose
  note goes back to the session. A deploy or check that never shows up
  becomes a card after a while: **Check now**, **Keep waiting**. A failed
  live check or deploy is a card too: **Send it back** hands the session
  what the check saw. Merged work is never "Ready to review".
- **Not done yet** in Needs you (and on the phone's Home) lists everything
  you started that isn't live and checked, what waits for you first.
- **Asked per project:** "Where does <project> run once it's merged?",
  stored in the project's Verify settings (`PUT /api/projects/production`),
  keyed by the repository's path when it has no GitHub remote (the API takes
  a path and answers the key), with a suggestion from GitHub when it has one. "Not now"
  asks again after a merge a week later, three times at most. Projects never
  set up behave as before.
- **Rows** carry `work`; a merged row still waiting reads Waiting with its
  line, and Landed only once done.
- **Routes:** "Ticket to merge" and "Bot PR" end with a **Check it live**
  stop, skipped where nowhere is set up. MCP gains `list_work_open` (54
  tools).

### The new look: one window, three bars

- **Three bars.** The upper bar is what you do anywhere: + New, the top box,
  the bell, ⋯ More, Help and Settings. The lower bar is where you are:
  Incoming, Routes, Needs you, Terminals ▾ and Reports, then the open view's
  own controls. The quiet bottom bar says what is true now: the focused
  session's branch, PR, route and ports, what is working, your computers,
  memory and usage. Optional bar items are kept in `ui.bars`.
- **The Overview is now Routes › Canvas,** and Decisions is now Needs you.
  The old words have left the screen.
- **The app is the window's title bar.** On Windows and Linux MindFlock draws
  its own minimise, maximise and close buttons in the upper bar; macOS keeps
  its own buttons.
- **A calmer palette.** One type scale, one spacing grid, one accent colour,
  and three state colours used only in small status icons and route dots:
  amber needs you, red failed, green done. A new install opens in dark
  Swallow. Inter and JetBrains Mono ship with the app, so its text looks the
  same on every OS. Terminals keep your computer's own monospace font.
- **One icon set.** About 80 original glyphs replace the Unicode symbols and
  emoji the UI used to draw. Each agent shows its vendor's own logo,
  unchanged; 22 more built-in agents now have one, and the rest show a grey
  monogram.
- **One menu, one dialog, one toast.** Every menu, popover, dialog and
  confirm uses the same frame: a title that is a sentence, × in the corner,
  Cancel and a verb. Closing a session asks "Close api-auth?".
- **No toast for what MindFlock did by itself.** A memory move, an account
  switch or an idea that started by itself goes to the bell and the
  session's own line. Toasts are for what you just did, with its Undo. The
  bell lists everything.
- **A sidebar that sorts what waits on you first.** Each row is a status
  icon, the route dots and one line that says what the session needs, with
  since when. Rows rank waiting on you, stopped or failing, to check, then
  working, longest wait first, and never jump while your pointer is on the
  list. Sort ▾ offers By name and By project; a saved Manual order keeps
  working. Auto shows up to four panes. The sidebar keeps every 0.24 power.
- **A quieter tile.** A 32 px head (title, branch, tabs, ⋯) and one plain
  sentence about what is happening. The ⋯ menu still has every 0.24 session
  action. The bottom bar's branch says how far behind it is and syncs.
- **The selection bar.** Pick several rows (Ctrl+click, Space, Shift+arrows,
  or Select by state) and the lower bar offers Message…, Sleep, Wake, Pause,
  Move to, Put on a route and Close, with Hide, Delete missing… and Delete…
  in its ⋯. Close takes the rows at once, and one Undo brings them all back.
- **Compact density.** Settings › Appearance › Density (`ui.density`) has
  Comfortable and Compact (30 px rows, smaller text and tile head).
- **One word per thing.** A state or an action has one word on the web, the
  phone, the iPhone app, the CLI, help and notifications, and a check in CI
  keeps it so. Whatever runs your sessions is called a "computer" everywhere.
- **Help in one place.** The upper bar's ? (or F1) opens Help: Ask how
  something works…, Keyboard shortcuts (Ctrl+/ from anywhere), Docs, What's
  new, Report a problem… and About this page. Report a problem shows the
  cleaned report before anything leaves; it opens a filled-in GitHub page
  or saves a file. Every view has an About this page.
- **Faster at the click.** Close, Delete, card answers, pause, sleep and wake
  act at the click while the slow part runs behind. A long diff draws only
  the files near the view, and the Diff tab shows a new edit within a second
  or two. Fewer terminal processes run while agents work.

### Needs you: one card at a time

- **One list of everything that waits on you.** Questions, stopped agents,
  failed stops, work to check and approvals from Your list sit in four
  groups (Waiting on you · Stopped or failing · To check · From your list).
  Every badge, the bell, the phone, the iPhone app and `mindflock status`
  print the same count.
- **One card shape, two buttons that say what they do.** Each card says what
  happened and the one thing to look at. Its Yes and No name their effect,
  and after you answer, the toast says what really happened. Undo is offered
  where it is real. Settings › General › Card buttons (`browser.card_words`, kept in this browser)
  picks the words: Plain, Friendly (the default) or Casual.
- **The stack.** Needs you (Alt+J) is a queue on the left, oldest first in
  each group, and one card in the middle. Y and N answer, and the next card
  is from the same group. A notification opens Needs you at the card it is
  about.
- **A No that sends work back asks why.** The note goes to the agent.
  MindFlock's own questions (switch account, move a session) are one-click
  answers with no note.
- **Nothing is sent out by a stray key.** A Yes that commits, pushes or
  opens a PR takes Shift+Y on a clean card, and only a click when a check
  failed. MindFlock never answers a prompt you did not see.
- **An ask from a session you can't see** shows as a card in the corner. It
  never takes your typing; click it or press Alt+A. The centred pop-up no
  longer opens by itself.
- **Every wait is a card.** Follow-ups, approvals from Your list, Verify,
  plans, failed scheduled runs, failing PR checks, an agent that closed, and
  every question 0.24 could ask (setup, budget, zone, branch moved) arrive
  as two-answer cards. A choice with more answers opens the ask pop-up from
  Choose… and comes back. A tile that needs you shows the same compact card,
  with Allow always in its ⋯.
- **A check card is the whole review.** It shows what changed, the checks
  and who else changed the same file. Its one Yes carries the work as far as
  the project's rule says ("Looks great: commit, push, open PR"), and no
  further. The How far it goes chip changes it for this card; Settings › the
  project › When you say it looks good sets the rule. A project with no
  remote stops at commit and says why. ⋯ offers Have an agent review it.
- **Two sessions, one file.** When two sessions of a project change the same
  file, one card says so and lets you pick which goes first (nothing is
  merged now), and both rows carry a mark. Each Diff file header says "also
  changed by billing-export" and how many files import it.
- **While you were away.** After 30 minutes or more with no input, Needs you
  leads with four numbers: what finished, what stopped or failed, what needs
  you and what is still working. Each one filters the list. Terminals shows
  them in the lower bar, and the phone's Home shows them too.

### Starting work: New, the top box, Incoming, Your list

- Start right: work started from Home's field or a ticket's Begin work is
  sized by its words, with no model call. A small fix starts as before and
  shows nothing new. A feature says why in one line under it ("This looks
  like a feature: three screens and a setting"), with **Just start**. If
  nobody answers before the Undo grace ends it asks at most 5 short questions
  (picks or your own words, **Skip the rest**), shows three notes (what it
  is for, how it looks, what must stay safe) for one **Yes**, and starts on
  the new **Start right** route: checks first, build, a second agent
  reviews, then a page that shows it working (how to try it yourself in a
  minute, what was checked and what the review found, what changed in the
  code), linked from its line as **See it working**. When it finishes, one
  note in the bell and on your phone opens that page. It never blocks: with
  no answer for 2 minutes it starts by itself and says so ("Started without
  the notes: answer any time and the agent is told"); the questions left stay
  under it, and each later answer is typed to the running agent. **Plan it
  first** in Move it… forces it on a small start.
  On 72 written requests the sizing gets 71 right; on 24 it was never tuned
  against, 18 (every miss a feature that just starts as before).

- **New is one screen.** Type the task, check the chips (agent, account,
  folder, computer) and the Route row, and press Start. Several lines start
  several sessions, one per line; a paste with code stays one task. Start ▾
  can save it as an idea, schedule it, save the setup or file it as a
  ticket. Saved setups ▾ brings back every setup saved in 0.24, and New and
  Incoming keep every 0.24 option. An amber line says when the chosen route
  sends work out by itself.
- **The top box (Dispatch).** One box in the middle of the upper bar
  (Ctrl+P, Ctrl+Space, / or Alt+P; ⌘K or ⌘P on macOS) tells your agents, or
  finds a session, command, setting or route. Type a stream of thoughts:
  each piece goes to the right session, a new session, an idea or a
  schedule, waits 5 seconds with Undo, and the trail says where it went. A
  piece MindFlock is unsure of is held with its two best places.
  Ctrl+Shift+Space opens the docked Dispatch panel with the whole history.
- **What you type finds the right session.** A follow-up goes back to the
  session that did the work, also when it is asleep, merged or was closed in
  the last 14 days; one in the middle of a turn gets it next; a short answer
  goes to the question it answers. **Move it…** on "You sent: …" takes a
  message to the session it was for, and a quiet line under a session's
  message box says when the words belong to another one.
- **The Router window is now the top box.** Its work is done there: `@name` in
  front sends to a running session, and Wrong one? picks another. Every
  place you type a task offers the same four destinations: Send to a
  session, Start a new session, Save as an idea and Schedule it….
- **Incoming is a view of its own** (Alt+I) for work that arrives or starts
  by itself: Arrived (tickets, pull requests, issues, epics) and Scheduled
  (Alt+S). The Schedule window moved into Scheduled, where each row shows its
  next run, its last result and about how much of a 5-hour window a run
  costs. A failed scheduled run is a red row on top and a Needs you card.
- **Skip a scheduled run when usage is over.** "Skip when usage is over" in a
  scheduled row's Run now ▾ skips a run whose account is past the limit
  (80% unless you set it) instead of starting it to fail.
- **Ideas are a section of Your list** (Alt+T), under your own to-dos. An
  idea waits until you start it, unless you turn on "Start ideas by
  themselves when usage is low". Each idea has its own route and Start ▾.

### Routes, Running by itself and the Canvas

- **Routes is a page** (Alt+R) with Saved, Running by itself and Canvas.
  Saved edits a route as a list of rows; each route shows what starts it,
  what uses it and what it usually costs.
- **Routes is calm.** Each route is listed once: yours first, with a small
  star when it is shown in New, and the built-in ones folded under
  "Ready-made (18)". A row is the name and one plain line; it says only what
  is not by hand. The route says what it does in one sentence, "Starts by
  hand · Change", then its stops once, each line whole. The right column is
  gone: what it said is one line under the title, only when there is
  something to say. A running route is one row: where it is, what is next,
  since when.
- **Routes › Saved is never more than two parts.** With no route picked, the
  list is alone and wide, with "Running now" on top: each route a session is
  on, with that session and where it is. Picking a route puts the list at
  the left, narrow, and the route beside it; its ✕ goes back. On a phone you
  see one part at a time. On Running by itself the rows are lines with a
  hairline between them, not boxes, so a card under a row is the only box.
  The card's headline and detail, and a long name on a row, wrap instead of
  being cut.
- **One route picker everywhere.** Your starred routes, in your order;
  digits 0–9 pick while it is open. Picking a route starts it at once, with
  Undo for 10 seconds. "Picked routes wait for Run" is in Settings ›
  Experimental if you want the old two steps.
- **One route line in three sizes:** dots in rows and on the phone, a strip
  on each tile, and the full line on the Route tab. Switch a running
  session's route from its tile in two clicks.
- **Commit, Push, Open a PR and Merge when green are built-in routes.** They
  replace "Goes as far as"; saved 0.x choices are read as routes and do
  what they did.
- **Running by itself** lists everything that works or starts without you:
  sessions on a route, agents working with no route, schedules and sources
  that start by themselves, and helpers still running. Each row has one
  Stop, and Stop all ends them all with one confirm. A row on another
  computer names it.
- **A failed stop says Run it again** on its card, in route messages and on
  the phone. Please fix it, Skip this stop and Stop here… are beside it. A
  stop whose result can't be read asks you instead of counting as failed,
  and a finished stop is never run again by mistake.
- **Routes keep their 0.24 powers,** and a 0.24 route file imports into 1.0
  and runs.
- **The Canvas** keeps what it did in the 1.0 look: solid stop dots, neutral
  frames and a bird over the current stop. Birds on the Canvas, the flock
  in the background, stays off until you turn it on.
- **Teams act as one.** A lead's workers show as chips by state. The Team tab
  lists each worker's state, report and files. Pause team, Message the
  team…, and closing a lead asks once: the lead only, or the lead and its
  workers, with one Undo.

### Settings is a page

- **A full page with 20 sections in 5 groups** (You, Agents, Work, Computers
  & people, MindFlock), every one visible; there is no basic mode. Each card
  shows at most six rows, the rest under More options.
- **Search lands on the exact row,** even rows whose control lives on another
  screen.
- **Changed from default** lists what you changed, with Reset and Undo. Chips
  say where a value lives (This computer, This browser, All computers, a
  project, Set by environment), and each row's ⋯ has Copy key.
- **One page per project** for its own rules.
- **New sections and cards:** Accounts & limits; Notifications (8 groups,
  with a switch per channel); Agents and Agent teams; Health (connections,
  tools, logs, and This computer's memory rows); Keyboard (the shortcut
  editor; the ? sheet only reads); Appearance › Sidebar, Tile head and
  Optional items (every Customize… lands there); Voice, Your computers, Your phone and
  People as cards; New work and Routes & checks as screens of their own.
  Memory thresholds and "sleep sooner" now have rows under Health › This
  computer, and terminal font size is one synced setting for every
  terminal.
- **Settings › Experimental** holds the advanced and unfinished things, each
  off until you turn it on. On the first 1.0 start, what this computer
  already used is turned on for you.
- **Settings › Extensions** has a card per extension, and ⋯ More lists the
  enabled ones. Ctrl+Shift+D opens Database. A new database connection
  starts read-only, and the Explorer opens as a pane.
- **The code tree (Map) is off on a new install** and lives in Settings ›
  Experimental › Code tree. It is no longer built for every session at start
  (`MINDFLOCK_CODE_MAP_WARM=1` brings that back).

### Reports

- **Reports is one page** with five tabs: Projects (checks on main, failing
  PRs, last merge, merged this week, sent back, median time to commit),
  Work (with a project filter), Sent back, Usage (with usage history and
  scheduled-run costs) and Couldn't do. Each tab exports CSV. Without GitHub
  the checks column says "Connect GitHub to see checks".

### Your computers: moving sessions, memory and CPU

- **Move to › another computer** from a session's ⋯, its tile or a drag onto
  a computer in the sidebar. The move happens at the session's next pause
  ("To mac-mini at its next pause · Cancel"), with no dialog and no toast.
  The server keeps the waiting move, so a closed window or a restart loses
  nothing. Bring back returns it. Never move this one pins a session to this
  computer, through rename, sleep and restart.
- **The conversation comes along.** A moved Claude Code or Codex session
  continues the same conversation on the other computer, and stays the same
  session to everything that points at it.
- **When this computer runs short,** MindFlock eases it in steps: automatic
  starts wait, idle sessions sleep, a session moves (only to computers you
  opted in that have room; it asks first by default), and as a last step
  working sessions finish their turn and wait. A person typing is never
  held. Low memory starts this on every OS, and a busy CPU uses the same
  steps, acting only on MindFlock's own load.
- **Coming back.** Once this computer has been fine for 15 minutes, moved
  sessions come back, or (the default) their rows offer Bring back.
- **This computer** shows in the bottom bar only when it runs short ("Memory
  tight" or "CPU busy", then "Eased · 1 moved"). Its popover says what
  MindFlock did and why each session stays. One quiet notice per episode,
  never a toast per event.
- **Starts go where there is room.** Automatic starts, a route's sessions and
  ticket starts with no room here start on a computer that may take them.
  When memory is short, New offers a computer with room; one click still
  starts it here.
- **Add a computer: one code, one question.** The code is good for 10
  minutes; `mindflock join CODE` takes it alone and ends with what came
  along. Then one question asks whether the new computer may take sessions
  when this one runs short (Not now is the default).
- **Heavy-job gate for agents' test runs and builds.** When a Claude Code
  agent runs `pytest`, `tsc`, `vitest`, `npm ci`, `npm test` or
  `npm run build`, the command waits its turn in `mindflock slot --pool
  heavy`, the same queue the commit hooks use, and until memory reads OK.
  An agent's `pytest -n` is capped at a quarter of the CPUs, from 1 to 4
  (`general.agent_memory.test_workers`). A `timeout` without a kill-after
  gets `-k 30`. The agent is told what changed, and your own permission
  rules still apply to the rewritten command. Turn it off with
  `general.agent_memory.heavy_gate = false` or `MINDFLOCK_HEAVY_GATE=0`.
  Another CLI can opt in with `tool_hook_events = {PreToolUse =
  "pre-gate"}` if its PreToolUse hook accepts a rewritten command. See
  docs/session-engine.md, "Heavy-job gate".
- **Sessions can run in herdr instead of tmux** on Linux and macOS (herdr
  0.9.5 or newer). Settings → Health → This computer → Run sessions in, or
  `MINDFLOCK_MULTIPLEXER`: Automatic (tmux if it is installed, otherwise
  herdr), tmux or herdr. With tmux installed nothing changes, and with both
  installed Automatic keeps tmux. Each session is a herdr space in its
  worktree with the shell as a second tab, and Show in herdr in the
  session's ⋯ and the command palette brings its pane to the front. Doctor
  and the setup page check for herdr when it is chosen. A change applies
  when MindFlock restarts and does not move running sessions. MindFlock alone
  resumes its agents, so herdr restarting never runs one twice, and the
  pane you have focused in an open herdr window counts as watched: it is not put to sleep
  or moved by itself. What differs from tmux is in docs/herdr.md. Thanks to
  `michaelscodingspot` for asking (#604).

### Accounts and limits

- **Account pools.** Each agent's accounts on a computer form an ordered
  pool. Settings › Accounts & limits shows a card per pool: the accounts in
  order (drag to reorder), each with its 5-hour and weekly room and reset,
  the pool's rules, and where the plan went. Spending holds model downshift
  and Keep usage windows warm.
- **A session at its limit continues on the next account,** same
  conversation, when the pool is set to switch. Ask me and Wait for the
  reset are the other choices. A pool you had before 1.0 waits by default;
  nobody gets switching they did not choose.
- **New work starts where there is room.** New sessions start on the next
  account once the current one reaches 90% of its 5-hour window, New's
  account chip picks the next account with room, and holds at a limit
  survive a restart. Ideas and scheduled runs read the same numbers.
- **Add an account in three steps** (Name, Sign in, Place in order). It says
  who signed in, refuses a second login of the same account, and leaves
  nothing behind if you stop half way. You can also sign in an account on
  another of your computers from this one; only the terminal crosses.
  Background helpers never sign you out, and a sign-in window's text is
  never saved.
- **See which account is in use.** The usage item shows each pool and
  flashes on a switch, and a banner above the sessions says when every
  account is at its limit and when they reset.

### The phone page and the iPhone app

- **The phone page leads with what needs you.** Home shows While you were
  away, the Needs you block, Your list · 9, then Working and Quiet. Go
  through Needs you one card at a time, with the same cards and words as
  the desktop. A session page shows the full route line, a + box and
  Notices. Dispatch has a bar at the bottom of Home and a full screen. Home
  can pick several sessions at once, and Move to works from the phone.
- **The phone keeps everything its 0.24 page did** (and so does the iPhone
  app, which shows the same page). The list opens on the phone. A session
  opens on its **Terminal**; the conversation as text is the second tab,
  **Reader**, and Home's ⋯ › *Open sessions on the Reader* makes it the
  first. The shell tab is called **Shell**, as on the desktop. The ⋯ sheets
  say **Edit keys…**, **Reader text**, and put Classic layout under
  **Experimental**. **Push now asks once** before it pushes, as Merge does.
  Dispatch has a **paperclip**: a photo or file goes into Shared files and
  the agent gets its path. In the iPhone app, a session you follow has
  **Stop following on the Lock Screen** in its ⋯.
- **Each phone pairs on its own.** Scan the code on Settings › Your phone;
  each phone gets its own sign-in, which you can sign out from the computer.
  A phone may be answer-only.
- **The iPhone app (not on the App Store yet).** It shows your computer's
  phone page in a native shell and adds a code scanner, several computers in
  one app, a Face ID lock, an honest "Can't reach" screen that says why,
  Dispatch text held until the computer answers, widgets, a Live Activity
  for a followed session, sharing to Dispatch from any app, Siri,
  `mindflock://` links and a demo flock. It needs Tailscale on the computer
  and the phone. Notifications you answer from the Lock Screen go through a
  push relay that is not running yet; until it is, the app pairs and works
  but gets no notifications. Settings › Your phone and Notifications have
  its rows (`notifications.app_push`, on by default, and
  `notifications.app_push_relay`, empty).

### The CLI

- **Read, wait for and answer a session from a terminal.** `mindflock logs
  NAME`, `mindflock diff NAME [--stat]`, `mindflock wait NAME... [--for …]`
  (exit 124 on timeout) and `mindflock answer NAME yes|no [--note]
  [--pick] [--far]` use the same card and rules as the app, and print what
  really happened.
- **`mindflock new --from FILE`** starts one session per line;
  `mindflock msg NAME... -- TEXT` sends to several sessions; `--state`
  works on every verb that reads. `mindflock status` prints the one Needs
  you count.
- **`mindflock settings get|set|list|reset`** reaches every setting. Secrets
  are never printed.
- **`mindflock init`** asks the same first-run questions as the app and ends
  on a started session.
- **`mindflock resume`** starts a session that is offline or held offline,
  and a relaunch keeps the conversation and the task when the agent CLI
  can't start.
- **The CLI says "computer"** in help and output; command names and the
  output layout are unchanged, so `mindflock devices` still works.

### First run

- **One card, four questions:** Who does the work?, How much should it ask
  you?, Which project? (recent repos, or clone from a URL) and What should
  it do first?, ending in a working session. `mindflock init` asks the same
  four. No theme step. On a computer without the engine, the desktop app
  installs it underneath while you choose.
- **Nothing opens by itself.** The tours that opened on their own are gone;
  one welcome card in the corner offers Show me around.
- **Finish setting up · N** in the sidebar and Settings lists what is left:
  GitHub, your tracker, your phone.

### Updating from 0.24

- **What moved.** On the first 1.0 start after 0.x, one sheet lists where
  things went. Help reopens it.
- **Old addresses and keys still work.** Every 0.x link and every 0.24
  shortcut goes to its new place, and settings, notification rules, routes,
  accounts, ideas and schedules read the same.
- **An update changes no behaviour by itself.** It keeps the sidebar's bars,
  old card links and a pane left on Map; it never turns on account
  switching; and the ready-to-check notification stays off as it was (it is
  on for a new install).

### Working on MindFlock: tests that finish sooner

- CI's Linux suite runs in four parts side by side instead of one long job;
  the check `test (ubuntu-latest)` keeps its name and passes only when every
  part passed and the parts together ran every collected test exactly once
  (`scripts/check_parts.py`). The journeys run in three parts the same way.
- Page tests that leave nothing behind share workers and their imported
  modules; the ones that mock, stub or fake still get a fresh worker each,
  decided from each file's own text (`frontend/vitest.isolation.ts`). Worker
  threads instead of processes.
- `scripts/check.py`: one command that finds the tests for what you changed
  and runs them with black, tsc, the words lint, docs and the bundle check.
- Tests that failed on a Mac with nothing wrong in the app now pass there:
  the Tailscale app found in its bundle, the sandbox refusing a run folder
  under /private/tmp, a tmux socket path past 104 bytes, the Mac's own
  python3 keeping bytecode elsewhere, /tmp being /private/tmp, the real
  sysctl reading, and the journeys' scratch server finding the agent CLIs
  installed on the Mac. Three page-test cost budgets read CPU time instead of the
  wall clock, so a busy machine no longer fails them.
- Page tests that read the app's source get it as one module instead of a
  thousand, and four unit tests no longer sit out a timeout they are not
  about (10 s, 15 s, 5 s, 5 s). No test reads your own Claude transcripts
  any more: one used to parse all of them, 15 s on a Mac with many.

### Fixed

- **A session moved to a computer that restarts at the last moment runs once.**
  The move was given up at the first missing answer, while the other computer
  could not be asked to close its copy, so both kept running. It now waits up
  to a minute for that computer to come back.
- **Two settings saved at the same moment both stay.** The later save could
  put back what the earlier one had changed.
- **WSL: the first-run screen opens at once.** With no agent installed yet,
  MindFlock looked for each one in every Windows folder on the PATH; on one
  laptop the first screen waited 20 seconds for it.
- **A phone that may only answer gets no button its computer would refuse.**
  Your list reads without ticks, ⋯ More drops Voice and Edit keys…, Paired
  phones offers only signing itself out, and there is no Shell tab (its
  connection was refused, so it said "reconnecting…" forever).
- **The phone's ⋯ › Classic layout now switches at once.** It saved the
  choice, but the page stayed as it was until the next reload.
- **A setting you just saved can't go back to its old value.** A save that
  landed while another part of MindFlock was reading the settings file could
  be ignored until the next save or restart.
- **Reading a session's text no longer waits for its status.** On a busy
  computer that could take up to 8 seconds; it now takes 1 at most.
- **Claude no longer stops on "Trust this repository?" in a new repo.** Newer
  Claude Code asks this about the repo a session's folder belongs to, with
  "No, exit" selected, and the session looked idle. Starting a session in a
  repo now trusts that repo for you, and if the question still shows while a
  session starts, MindFlock answers Yes. The repo stays trusted after the
  session closes, also when you run `claude` there yourself.
- **WSL: the drive repair now works on a drive that has gone completely
  dead.** On one computer a `/mnt/c` mount answered an I/O error to every
  request, a look at `/mnt/c` itself included, and no Claude Code session
  started for 17 hours. The repair script checked that `/mnt/c` was a
  directory before it unmounted; on a dead mount that check fails, so it
  stopped with "/mnt/c is not a directory" and never remounted. It now
  unmounts first and checks after. It also takes off a second dead mount of
  the same drive left under the first. **On WSL, run `mindflock wsl-drive
  install` once in a real terminal on that computer to get the new script
  (version 2); it asks for your password once.**
- **WSL: a missing or old drive repair is said loudly.** Before, it was one
  `!` line in `mindflock doctor`. Now it is a To-do in the app until it is
  done, it is printed at the end of an install and of `mindflock update`,
  and `mindflock doctor` and `mindflock wsl-drive status` say "NOT READY"
  with the installed and the bundled version. Each one gives the command
  and says it needs your password once, in a real terminal. Nothing changes
  on a computer without WSL.
- **`mindflock wsl-drive install` without a terminal says where to run it.**
  Before, it failed with "sudo: a terminal is required to read the
  password". Now, when there is no terminal to type the password in and
  sudo would ask for one, it changes nothing, prints the exact command to
  run in a real terminal on that computer, and exits 1.
- **`mindflock slot` no longer runs a job when its wait runs out.** Before,
  a job that waited past `--timeout`, or past 10 minutes of low memory, ran
  anyway. On 2026-12-21 four post-commit code-graph re-indexes that had
  queued together each gave up at the same 30-minute mark, and all four
  started at once on a computer that was already out of memory. Now
  `--on-timeout` decides what happens. `skip` prints one line and exits 0;
  it is the default for the `gitnexus` pool, so a skipped re-index never
  fails a commit. `fail` prints one line and exits 75; it is the default
  everywhere else. `run` keeps the old behaviour. Whatever the setting, a
  job never starts while memory reads critical.
- **Duplicate re-indexes run once.** A `mindflock slot` job whose
  `--dedupe-key` matches one that is already running or queued exits 0 at
  once instead of queueing a second copy. For the `gitnexus` pool the key
  defaults to the index being written: its `--name`, else the folder. Three
  worktrees re-indexing the same `--name sitecheck-v2` now produce one job.
- **`mindflock slot` kills a command that ignores SIGTERM.** If the command
  is still alive 30 s after a forwarded SIGTERM or SIGHUP, it gets SIGKILL
  (`MINDFLOCK_SLOT_KILL_GRACE` changes the 30). A process stuck waiting for
  memory can ignore SIGTERM. When MindFlock tells an agent to add a time
  limit, it now suggests `timeout -k 30 …` for the same reason.
- **`mindflock` commands find a server on a port other than 8765.** Before,
  a command run without `--port` said "no MindFlock server found" when the
  only server was on :9000. Now, when nothing answers on 8765, the CLI tries
  each port a local MindFlock server process listens on, starting with the
  server from this install. `--port` and `MINDFLOCK_PORT` still win, and
  `MINDFLOCK_DISCOVER_SCAN=0` turns the search off.
- **Sessions.** One message to several sessions reaches each of them. A
  session name with a colon works. A prompt typed into the agent's terminal
  marks the row Working at the Enter. Push and Open PR ask before leaving
  work behind, and always finish.
- **Memory.** On macOS one burst of swap-in no longer reads as low memory. A
  worker whose agent has started no longer says it waits for memory.
- **Windows and the phone.** A window you just opened stays on screen in
  Auto, however many sessions need you. The phone's Home never lists a
  session that needs you as Quiet, and a card link opens the phone page at
  that card.

### If you used 0.24.1's `mindflock allow-pr`

- **Someone else's pull request opens by itself again, and its code waits.**
  MindFlock opens it and holds what its code would run until you say yes on
  its card in Needs you. `mindflock allow-pr` now only says so. What you
  allowed with it in 0.24.1 does not count as that yes: 1.0 asks once more.

## [0.24.2] - 2026-12-28

### Fixed

- **Background questions to Claude Code get no tools.** MindFlock asks Claude
  Code short questions in the background, for a session's label, a commit
  message or a Verify checklist, and the question often quotes a ticket or a
  pull request. Where your own Claude Code settings allow tools without asking,
  such a question could use them. Now it has none, and it ignores the settings
  and hooks of the project it is asked about.

## [0.24.1] - 2026-12-28

### Changed

- **Someone else's pull request opens only after you allow it.** Opening one
  lets its code run on this computer, so a review of a pull request that isn't
  yours now stops with a message and the command that allows it, to run in a
  terminal: `mindflock allow-pr owner/repo#7` for that pull request at its
  current commit. For a teammate or a bot whose pull requests you review often,
  `mindflock allow-pr owner/repo#7 --author` allows every one they open in that
  repository. Your own pull requests and automatic reviews (they only ever take
  yours) work as before, and so do reviews an earlier version opened, reopening
  them included.

### Fixed

- **Ticket attachments: the tracker's sign-in goes only to the tracker.** A
  file is downloaded with the API token when it is on the tracker's own https
  host, and without it after a redirect to another host.
- **Open terminals and event streams end with the sign-in they used.** After a
  new access token or devices' key, a phone signed out, or the sign-in turned
  on, they close within about 2 seconds; the page reconnects for whoever is
  still signed in.
- **Acting on your other devices takes the owner.** On a computer that asks for
  no sign-in, a caller it doesn't know can no longer send sessions or files to
  your other devices, move sessions between them, or change the Ideas settings.
  Such a computer still gives a terminal to anyone who can reach it: turn the
  sign-in on to stop that.
- **A route's webhook answers with the route's id and state only.** A script
  that read more of the 202 answer finds `{ok, flight: {id, state}}`.
- **Guest links hear only the shared session's events.**
- **A read-only SQLite connection stays in its own file** (`ATTACH` and `VACUUM
  INTO` are refused there).
- **The engine log is readable by its owner only**, an existing one included.
- **Problem reports leave out more kinds of keys.**
- **A folder shared with another person can't be moved to another device.**
- **MindFlock's own background git runs no hooks.** Showing a session's status
  or fetching no longer starts a project's `post-index-change` or
  `reference-transaction` hook. Commit, push, checkout, merge and rebase run
  your hooks as before, and so does everything typed in a terminal.
  Needs git 2.31 or newer: an older git ignores the setting.
- **MindFlock's agent hooks never load a module from the project folder.** The
  hook lines now run Python in isolated mode (`python3 -I`). Hooks written by
  an older version are replaced on the session's next start.
- **WSL: the drive repair now works on a drive that has gone completely
  dead.** On one machine a `/mnt/c` mount answered an I/O error to every
  request, a look at `/mnt/c` itself included, and no Claude Code session
  started for 17 hours. The repair script checked that `/mnt/c` was a
  directory before it unmounted; on a dead mount that check fails, so it
  stopped with "/mnt/c is not a directory" and never remounted. It now
  unmounts first and checks after. It also takes off a second dead mount of
  the same drive left under the first. **On a WSL machine, run `mindflock
  wsl-drive install` once in a real terminal on that computer to get the
  new script (version 2); it asks for your password once.**
- **WSL: a missing or old drive repair is said loudly.** Before, it was one
  `!` line in `mindflock doctor`. Now it is a To-do in the app until it is
  done, it is printed at the end of an install and of `mindflock update`,
  and `mindflock doctor` and `mindflock wsl-drive status` say "NOT READY"
  with the installed and the bundled version. Each one gives the command
  and says it needs your password once, in a real terminal. Nothing changes
  on a machine that is not WSL.
- **`mindflock wsl-drive install` without a terminal says where to run it.**
  Before, it failed with "sudo: a terminal is required to read the
  password". Now, when there is no terminal to type the password in and
  sudo would ask for one, it changes nothing, prints the exact command to
  run in a real terminal on that computer, and exits 1.
- **`mindflock slot` no longer runs a job when its wait runs out.** Before,
  a job that waited past `--timeout`, or past 10 minutes of low memory, ran
  anyway. On 2026-12-21 four post-commit code-graph re-indexes that had
  queued together each gave up at the same 30-minute mark, and all four
  started at once on a machine that was already out of memory. Now
  `--on-timeout` decides what happens. `skip` prints one line and exits 0;
  it is the default for the `gitnexus` pool, so a skipped re-index never
  fails a commit. `fail` prints one line and exits 75; it is the default
  everywhere else. `run` keeps the old behaviour. Whatever the setting, a
  job never starts while memory reads critical.
- **Duplicate re-indexes run once.** A `mindflock slot` job whose
  `--dedupe-key` matches one that is already running or queued exits 0 at
  once instead of queueing a second copy. For the `gitnexus` pool the key
  defaults to the index being written: its `--name`, else the folder. Three
  worktrees re-indexing the same `--name sitecheck-v2` now produce one job.
- **`mindflock slot` kills a command that ignores SIGTERM.** If the command
  is still alive 30 s after a forwarded SIGTERM or SIGHUP, it gets SIGKILL
  (`MINDFLOCK_SLOT_KILL_GRACE` changes the 30). A process stuck waiting for
  memory can ignore SIGTERM. When MindFlock tells an agent to add a time
  limit, it now suggests `timeout -k 30 …` for the same reason.
- **`mindflock` commands find a server on a port other than 8765.** Before,
  a command run without `--port` said "no MindFlock server found" when the
  only server was on :9000. Now, when nothing answers on 8765, the CLI tries
  each port a local MindFlock server process listens on, starting with the
  server from this install. `--port` and `MINDFLOCK_PORT` still win, and
  `MINDFLOCK_DISCOVER_SCAN=0` turns the search off.

### Added

- **Add MindFlock from inside Claude Code.** This repository is now a Claude
  Code plugin marketplace with one plugin, `mindflock`, that adds the
  MindFlock MCP server: `/plugin marketplace add MindFlock/MindFlock`, then
  `/plugin install mindflock@mindflock`. It needs MindFlock installed (the
  `mindflock` command on your `PATH`) and running. Your Claude Code gets the
  same tools and the same default `children` scope as a server you register
  by hand with `mindflock mcp --print-config`. The plugin holds no token and
  no address. Inside a session MindFlock started, the plugin's copy serves no
  tools (`MINDFLOCK_MCP_PLUGIN`), so that agent keeps the one server MindFlock
  attached, at the scope you set. See docs/mcp.md, "Add it from inside Claude
  Code".
- **Heavy-job gate for agents' test runs and builds.** When a Claude Code
  agent runs `pytest`, `tsc`, `vitest`, `npm ci`, `npm test` or
  `npm run build`, the command now waits its turn in `mindflock slot --pool
  heavy`, the same queue the commit hooks use. It also waits until memory
  reads OK. An agent's `pytest -n` is capped at a quarter of the CPUs, from
  1 to 4 (`general.agent_memory.test_workers` changes this). A `timeout`
  without a kill-after gets `-k 30`. The agent is told what changed, and
  your own permission rules still apply to the rewritten command. Turn it
  off with `general.agent_memory.heavy_gate = false` or
  `MINDFLOCK_HEAVY_GATE=0`. Another CLI can opt in with
  `tool_hook_events = {PreToolUse = "pre-gate"}` if its PreToolUse hook
  accepts a rewritten command. See docs/session-engine.md, "Heavy-job gate".

## [0.24.0] - 2026-12-21

### Added

- **See what a scheduled job costs.** Every run of a template or a saved
  route — on its schedule, from a trigger or from Run now — is measured: how
  long it took, the tokens it spent, and how much of Claude's 5-hour window
  and weekly limit it used. When other sessions were running at the same
  time, the job gets its own share, worked out from how much of all the work
  was its. Each scheduled card in Schedule says *Usually 12 min · about 3% of
  the 5-hour window · 0.6% of the week (last 8 runs)* and opens to the recent
  runs; the usage popover has a **Scheduled jobs** table with how often each
  runs and what share of a week it eats at its schedule.
  `GET /api/job-usage` and `GET /api/job-usage/{id}` give the numbers.

- **Router: one chat box that sends each prompt to the right session.**
  Open it from the top bar's Router button, the palette or Alt+P, type what
  you want done, and it goes to the session working on it. Name one
  ("@login-fix run the tests", "tell docs to add a FAQ") and it goes there at
  once; otherwise a small model picks from each session's name, repo, branch,
  task and last reply, and when there is no model, shared words decide. A
  sure pick is sent after 3 seconds with Undo; a not-sure one shows the top
  three sessions and New session as buttons and sends nothing until you
  click. Each bubble says where it went and why, opens that session on a
  click, and has "Wrong one?" to send it elsewhere. "Always ask before
  sending" makes every prompt ask. The history survives a reload. New routes:
  `GET/DELETE /api/router`, `POST /api/router/route`, `/send`, `/settings`.

- **Ideas: a backlog MindFlock works through when there are free cycles.**
  Dump ideas into the new Ideas window (top bar, or the palette's
  "Ideas…"): type and press Enter, or paste several lines and add them as
  one idea each. Once a minute MindFlock looks, and when your Claude plan
  has headroom (the 5-hour window under 60% and the week under 80% by
  default), the machine has room, no session is at a usage limit and no
  other backlog idea is still running, it starts the top idea as its own
  session with your default agent: explore it, build it on its branch,
  commit, no push. The window says why it is or isn't picking one up right
  now; reorder by dragging, Start now, Delete, and change the limits or
  turn it off. When you close an idea's session the idea is marked done.
  Agents can add to it from any session with the new MCP tool `add_idea`
  ("put that in my backlog"). API: `/api/ideas*` (docs/web-api.md "Ideas").

## [0.23.1] - 2026-12-18

### Fixed

- **WSL: a Windows drive that stops answering is remounted by itself.**
  After a WSL distro has been up a long time, the `/mnt/c` mount can go bad:
  every path answers an I/O error, and Claude Code refuses to start with
  "Unable to read managed policy settings … EIO". It never clears by itself,
  so MindFlock's retries could not succeed. MindFlock now checks the Windows
  drives before every agent launch and once a minute, and remounts one that
  answers with an I/O error, with the options it had; running sessions are
  not touched. Mounting needs root, so run `mindflock wsl-drive install`
  once per machine (or `mindflock doctor --fix`): it installs a small
  root-owned script and one sudoers rule for that script, asking for your
  password once. Without it, or when the remount fails, a To-do says what
  to do. `mindflock wsl-drive` shows the state, `repair` remounts now,
  `remove` uninstalls. Nothing happens on a machine that is not WSL.

## [0.23.0] - 2026-12-17

### Added

- **Share a saved route as a file.** A saved route's ⋯ (and its shelf chip's
  menu) has **Export to a file**; **Export all** beside the Saved routes
  label writes every route of your own into one `.mindflock-route.json`.
  **Import** beside the same label takes a route file, or an `https` link to
  one (a file in a repository, a gist, a web page), and adds each route as a
  new saved route. Nothing of yours is replaced: a name you already have gets
  "(imported)". The file leaves out what belongs to one machine (a webhook's
  secret address, local folders, the repository a main-branch trigger
  watches, a schedule's check-first command), and an import never starts
  anything: a schedule arrives paused. From a terminal: `mindflock flight
  export [ROUTE…] [-o FILE]` and `mindflock flight import FILE|URL`. API:
  `GET /api/flights/plans/export`, `POST /api/flights/plans/import`
  (docs/flights.md "Sharing a route").

## [0.22.1] - 2026-12-17

### Fixed

- **A Mac no longer reads "Memory is running low" with plenty free** (#560).
  macOS's "warn" memory pressure (Activity Monitor's yellow) is routine on a
  busy Mac, and it was treated as low memory: a 24 GB Mac with 41% free
  showed the banner over and over and held agents that start on their own.
  Warn now counts as low only when available memory is also under the low
  floor; critical (red) still reads critical. The launch gate no longer
  charges a Mac at warn for swap in use, and the notice leaves out "swap N%
  used" on macOS, where swap files grow to fit what is swapped.

### Changed

- **The memory notice is shorter** on every platform: one line for what is
  happening and what helps, a shorter WSL line, and no reason line that
  repeats the numbers above it.

## [0.22.0] - 2026-12-16

### Added

- **To-dos that wait on an event and check themselves.** An agent can file
  "after it merges, confirm the cron fires" with `add_todo(when="merged" |
  "live" | "YYYY-MM-DDTHH:MM", pr_url=…)`, and any open to-do can be given a
  wait (`POST /api/todo/items/{id}/wait`). The server watches the PR (by its
  URL, no session needed: `gh`, else the GitHub token) or the clock, and once
  it happened starts the agent check itself, exactly once, telling it what
  was seen. A to-do whose one action changes production (`approve="run the
  rejudge on production"`) starts nothing on its own: it lands in Needs you
  as "Ready: PR #3931 merged 14:02. Approve to have an agent …", and
  **Approve** runs exactly that one action. A waiting to-do no longer counts
  as needs-you (the badge has a `waiting` count); a PR closed unmerged, or a
  check that can't start, makes it yours with the reason. `GET /api/todo`
  suggests a wait for to-dos whose words read like "once its PR merges" or
  "after it ships to production". A check that never started because the
  server restarted at the wrong moment is never started late: the to-do
  becomes yours with that reason. Only the person can approve or decline
  (from the MindFlock window; an agent's call is refused), the approval
  covers exactly what they read (the action and a hash of the to-do: a
  change since is a "this changed since you looked"), a to-do whose own
  words are an outward action is always asked about, and a check nobody
  approved is told to verify and report only. A PR the server can't read
  for 30 minutes becomes yours with the reason; a link that is not a GitHub
  PR is refused up front. Every wait-armed to-do is asked about unless its
  action only looks (confirm, check, verify, a question …) with nothing
  outward anywhere in it, an edit that turns a to-do into an outward
  action asks again, only you can take an approval off, and "Have an
  agent check" can't skip an approval you haven't given. A check the
  server starts by itself says so ("Nobody asked you to act"), and one
  that only started late is picked up instead of left running unowned.
- **`followup.closed_worked`**: a follow-up its own check closed as worked
  says so in the activity feed (no push).
  "after it ships to production".
  **In Your list**, only what you must act on is under **For you**: an
  approval wanted comes first as a card that says what happened and exactly
  what Approve does, with the action quoted on its own line (**Approve** /
  **I'll do it myself** / **Not needed**), and a to-do whose PR was closed
  or whose check couldn't start says why, with **Have an agent check
  again** / **I'll do it** — or, when its action is still unanswered, the
  card's answers: no plain check starts an agent on that one. A check
  still "starting" after 5 minutes reads "The check didn't start." The
  window says plainly when the server refuses a check that waits for your
  approval, when an approval came to nothing because the to-do changed
  while the agent started, when a wait can't change while a check runs, and
  when the server keeps an approval you unticked. A to-do you said you'd
  do yourself says so and offers **Have an agent do it after all…**
  instead of a check the server would refuse. Everything else sits
  in a smaller **Handled for you** group under it, each with one plain line
  ("An agent checks this when PR #3931 merges. Nothing for you to do."), and
  a to-do an agent checked and closed this week shows "Checked for you: …"
  with **See what it found**. Handled to-dos count nowhere (the Your list
  tab, its For you count, the top bar's tooltip says "· 3 handled for you").
  A to-do that reads like it waits offers "Let an agent check it then" (No
  is remembered); every row's ⋯ has **Have an agent check this later…**,
  **Stop waiting** and **Approve now…**. The phone list shows the same
  groups and card. `localStorage.mf_todo_handled = "folded"` folds Handled
  to two lines (a temporary switch). A new push, **A to-do is ready for
  your approval** (`todo_approval_wanted`, on by default).

- **Your other devices' CPU and memory, without focusing one of their
  sessions.** Each device's card in Settings → Your devices → Placement now
  reads "10 cores · CPU 23% · 9.1 of 16 GB free", and the top bar's Mem
  popover ends with a quiet "Your other devices" list with the same line for
  each. A device whose report is missing or stale says "not reporting"
  instead of showing old numbers. A device on an older MindFlock shows what
  it sends, as before.

### Changed

- **A follow-up check that reports "worked" closes the follow-up.** Agent and
  command follow-ups now default to `auto_close`: the person finds them under
  closed with the evidence instead of in Needs you. "Didn't work", a check
  that never reported and running out of checks still need you; "Just remind
  me" is unchanged. Follow-ups saved before keep their setting.
- **An agent check that never reports stops after three hours** and the
  to-do is yours again, instead of showing "Agent checking" for good.
- **Agents are told not to hand the person "check it after the merge".**
  The `add_todo` guidance sends those to `when=`; `needs_you` is for what a
  person must do themselves (a decision, a login, asking someone).

### Fixed

- **A Mac now measures its memory and its CPU use.** A Mac's server read
  neither, so the top bar there had no Mem gauge, the laptop showed "Mem —"
  and "CPU ok" with no percentage for a Mac session, and Placement showed the
  Mac's cores but no memory. Memory now comes from psutil, and its level
  from macOS's own memory pressure (normal, warning, critical), not from how
  little is free: a Mac keeps free memory low on purpose, and a healthy one
  reads ok. CPU use comes from psutil too. The Mac still lists no long
  commands; that watch is Linux only.


## [0.21.1] - 2026-12-15

### Added

- **Full screen for a session on the phone.** A new button on the session's
  bar, beside ⋯, hides the bar, the tabs, the git row and the cards above the
  output, so the agent's output and the message box use the whole screen
  (Chat, Agent and Terminal alike). A small round button in the top corner
  brings them back. Where the browser can go full screen for a page (Android
  Chrome) its own bars go too; on an iPhone the page hides its own parts on
  its own. The choice is kept for the visit, and Home never changes.

### Changed

- **The phone's agent keys no longer show Stop · Esc over the esc key.**
  While Claude Code worked, a red "Stop · Esc" button sat right above the key
  bar's own esc, which does the same thing. It is gone; esc stops the agent,
  as the agent's own screen says ("esc to interrupt"). An agent whose stop is
  a key the bar doesn't have (Ctrl+C, say) still gets its Stop there, and
  ⋯ → Stop and Chat's Stop are unchanged.
- **"Tap to hear …" on the phone is a small chip in the message row.** It
  was a full-width block above the box, two lines tall for a long session
  name, with an empty row above it, and it pushed the agent's output up. It
  is now a 🔊 chip with the session's name beside the mic, and it leaves
  while you type. Once a reply plays, the one-line Speaking… strip with Stop
  talking comes as before.

### Fixed

- **Done on the phone no longer says "no such route".** Done (or Skip, Retry,
  Carry on) on a route stop sent the stop's route id to the server the phone
  talks to. For a session on another of your devices that id is that
  device's, so the answer was "no such route" (the last release already
  moves those on by their session). A route that was replaced or cleared away
  since the phone last read the list got the same answer. Now the phone asks
  again by the session, so its route as it is now takes the Done. When the
  session has no route left, it says so in plain words and the card is read
  again. A session whose name says it is on another device counts as one,
  as on the desktop.

## [0.21.0] - 2026-12-15

### Added

- **MindFlock watches its own memory.** A shared MCP server (an AWS proxy)
  grew to 16.6 GB with nothing running and stalled the whole machine; nothing
  said it was MindFlock's own child. Now every process MindFlock starts
  (its server, the shared-server bridge and each shared server by name,
  the per-session MindFlock tools, the ticket pipeline, the voice assistant,
  tmux, terminal views) is measured each minute, swap included, against a
  budget for its kind: the memory each holds of its own, never the files it
  maps. A shared server that held within its budget for half an hour and
  then grows far past it, with no call running and nothing going on of its
  own, is restarted by itself (never in its first 10 minutes or just after the
  computer wakes, waiting longer each time, at most 4 times a day; the next
  call brings it back) and you are told in one line. One seen big from the
  start, or that keeps growing back, is asked about once instead: **Allow
  it**, **Keep restarting it** or **Change the allowance**, and the answer is
  kept. One with a call running, or MindFlock's own server growing, is a
  needs-you item with **Restart it** / **Leave it alone**; when memory is
  short and it is the biggest thing MindFlock runs, the item says it is why
  new sessions wait. On Linux each shared server also runs under a soft
  memory ceiling at twice its budget. If its settings or its own record can't
  be read, or a check fails, it only measures and says why. See it in the Mem
  gauge's popover (**MindFlock itself**), in `mindflock doctor`, and at
  `GET /api/self/memory`. Settings → General →
  **Keep MindFlock's own helpers in check** (on by default) turns all the
  acting off and lifts the ceilings; the sizes still show.
- **The shared-server bridge keeps calls a client gave up on.** A call that is
  cancelled, whose client disconnects, or that times out is cancelled on the
  server and counts as running for a minute more, so a server still working
  for nobody does not read as idle. Each launch names its session to the
  bridge, so a call in flight says whose it is. Only MindFlock itself can
  restart a shared server (agents cannot), and a call stopped by a restart is
  told to call again.
- **An agent that can't start for a reason outside its task now tries again
  by itself.** On WSL, Claude Code refuses to start when the Windows drive
  stops answering ("Unable to read managed policy settings … EIO"). The row
  now says "Couldn't start: Windows drive not answering. Trying again…".
  Before each try, MindFlock checks that the file answers again, and it
  retries about four times over two minutes. Notifications stay quiet
  meanwhile, one session is retried at a time, and none while memory is
  short. If retrying can't fix it, one To-do names the file, says what is
  wrong and how to fix it, and Try again on the row starts it again. While
  the drive isn't answering, new automatic starts wait for it, a minute at
  most. `mindflock doctor` shows the drive's state. The same error pasted
  into a prompt never counts: only what a CLI shows when it fails to start
  does. Agent CLIs declare their start-failure patterns as provider data
  (`[[classify.start_failures]]`, `start_paths`, `on = "exit"` or
  `"dialog"`). Claude, codex, aider and opencode ship with patterns taken
  from their real error screens. See docs/providers.md.
- **You're told when a scheduled or automatic run doesn't succeed.** A run a
  schedule, a watched branch, a hook or the ticket pipeline started — on
  this computer or another of your devices — that didn't succeed raises one
  toast, bell row, OS notification and phone push at the time, with the
  reason in plain words and the fix: *Couldn't start: Claude is logged out
  on ethans-mac-mini — Log in there, then press Retry*, *Run the tests
  failed: 2 failed, 41 passed (exit 1)*. A due time that passed with no run
  is noticed too (the device that runs schedules was offline, or the
  schedule didn't start it); times missed while this computer was off or
  asleep are one quiet item with *Open Schedule*, never a push. Only a start
  nobody pressed counts: routes and Intake started by hand notify exactly as
  before, and a ticket you start from Intake never raises one. The phone
  push says only fixed words, the run's name and the device — never what an
  agent or a command printed. A dismissed item stays dismissed (restarts
  included) until its condition ends and begins again, and one Dismiss
  clears it on every device. Items close when their run succeeds, the route
  moves on, their session or schedule goes, or after 7 days. Only devices in
  your own fleet relay items, each in its own budget. A sleeping, queued or
  still-running session is never called stuck. The house secret scrub now
  also takes URL credentials, `Authorization:` headers, password flags and
  short `password=` values (the feedback dialog too). Decisions' card and List row
  say why, when and what Retry does; the Schedule shows each schedule's
  last outcome and missed times, and so do `mindflock templates` and
  `mindflock flight plans`. One switch: Settings → Notifications → Schedule
  → *A scheduled or automatic run didn't succeed* (on by default). New
  `GET /api/unattended` and `classify.signed_out_patterns` for providers.
  See docs/flights.md "Unattended runs".

- **A route on another of your devices moves on from here.** Retry, Skip,
  Done, Carry on and Skip on a paused stop work on Decisions' cards, List
  rows and the phone for a route running on another of your devices
  (`POST /api/instances/<device>::<title>/route/<verb>`), instead of
  "open it there". A device that isn't answering, or runs an older
  MindFlock, is said in words.

### Changed

- **A click on a session in Decisions always does something.** A session with
  something waiting brings it to the front: its card on top of the deck, its
  row picked in the list, or its item on Couldn't do or Left over. A session
  that needs nothing, or a second click on the one in front, opens it in the
  workspace, and Needs you brings you back to the tab and card you were on.
  The rail now selects the session whose card is on top and follows the deck
  as you go. Before, such a click only moved the rail's highlight (and reset
  the deck to its first card). The palette's Focus, a voice switch and Open
  session always go to the session. Decisions in a window of its own brings
  the card forward when you pick its session in the main window.

- **Every button in the app is the design system's, not only Decisions'.**
  Bare browser buttons and look-alikes with a style of their own are gone from
  the help menu's dialogs (Ask how something works, Keyboard shortcuts, What's
  new, the tours), Settings, New, Schedule, Incoming work, the confirm dialogs,
  the bell, memory and mic pop-ups, Shared files, the Map, the Queue and Diff
  tabs, past sessions, the extension bar and the pop-out window. Each is a
  primary, secondary, quiet or danger button now, at most one primary per
  footer or row. A test reads every button in the app and fails on a bare one;
  icons, tabs, chips, rows and menu items are on a written list, each with its
  reason.
- **One order in every dialog footer:** quiet extras on the left, then
  Cancel, then the main action at the far right. The inline confirms (Delete
  a template, Approve a device…) follow it too.
- **A small destructive action is a quiet red-text button** (Remove a row,
  Discard a draft, Revoke…, Clear all); the filled red stays for the big
  irreversible ones.

### Fixed

- **A rail row's marks no longer fall out of the row.** Ports, checks, a red
  zone, a long command and the other marks used to wrap onto a line of their
  own that started at the row's left edge, under the number and over the
  rail's guide line. They now end the line under the name ("→ PR · 32m
  :33241 +8"), at the name's left edge like everything under it, folding into
  "+N" as before when they don't fit; a row with only marks puts them on the
  name's line when they fit there. Several ports are one mark (":33241 +8")
  whose menu lists every port with Open and Copy address. The ⋮ ✕ keep their
  room on the name's line, so hovering a row no longer reflows it; on a
  narrow rail (the default 260 px) only the selected row keeps it, and a
  hovered row draws them over the end of its name's line instead. The state
  chip moves under the name rather than cut the name below its first 12
  characters.
- **A rail row's ✕ no longer hangs outside the row.** A family's roll-up
  line ("▸ 5 workers · 1 blocked") overflowed its row by its indent, and a
  full name's line could widen a row past the list, putting the ✕ in the
  rail's gutter. Every line under the name is now as wide as the row less
  its indent, and a row is never wider than the list.
- **A rail row says its state once.** The coloured chip on the name's line is
  the one place: a worker's or a lane's line under it no longer repeats it
  ("Working" over "working · 32m" now reads "Working" over "32m"; "→ PR ·
  working 12m" reads "→ PR · 12m"). Words that say something the chip does
  not stay, a line with nothing left is not drawn, and the full words stay
  in the tooltip.
- **A worker whose first launch failed no longer sits at an empty prompt.**
  Its task used to go in only with the first launch, and every relaunch
  resumed without it. The first prompt is now kept until the agent has
  really started, and any relaunch before that hands it over again. It is
  never handed to a later session that reuses the name.
- **A review stop that ran its rounds is no longer recorded as "skipped by
  you".** A clean round after the agent answered earlier findings now ends
  the stop done with all of them in its receipt ("1 finding, answered ·
  round 2: no findings"), so a later proof-of-review stop sees that the
  review ran. A skip never overwrites a stop that is already done (409
  `already_done`), and an MCP `control_flight` skip with no step names the
  group member still at work, not the one that passed. A skip that does cut a
  review short says what ran ("skipped by you after round 1: 1 finding,
  answered · round 2 not finished"), and a skip an agent asks for says
  'skipped by the agent "<title>"' (#542).
- **Needs you on a session asking permission** opened Decisions on its card
  for a moment, then jumped to the first card in the deck. The card changes
  its key once its prompt is read; the deck now follows it and keeps it on top.
- **Disabled buttons** had a dashed outline in places (a Settings rule that
  reached the whole app). Every disabled button now has the same look in both
  themes: no fill, a solid edge, muted text.

## [0.20.0] - 2026-12-15

### Added

- **Sessions can start on, and move to, your other devices.** With more than
  one device linked, a new session can go wherever there is room (Auto), and a
  running session can move between devices at a turn boundary: its
  uncommitted and untracked work travels, `.env` and other secrets never do,
  and the original closes only once the other device proved the work arrived.
  Move it back undoes a move. When this computer stays overloaded, Settings →
  Placement asks before moving anything (the default). Only Claude Code, aider
  and goose sessions move by themselves, because MindFlock can read their
  prompt box; any other agent moves only by hand, after "Couldn't check …
  Move anyway?". A copy waiting on the other device shows "arriving from …"
  with Cancel move. A late rollback never closes a copy someone has since
  used: both are kept, and a To-do says where each one is. See
  docs/placement.md.
### Changed

- **One door: Needs you.** The top bar's "Your list" button is gone; Needs you
  opens Decisions, whose Your list tab and + Add show without scrolling, and
  its tooltip says your own list is in there. Alt+T, the palette, voice,
  `#todo` links and the due reminder still open Your list.
- **The Behaviors board is the Verify board**, as its stop and its card are
  named: the Overview's ⋯ and the palette say "Show the Verify board" (typing
  "behaviors board" still finds it).
- **The usage popover in plain words**: what each number is, over which span
  of time ("Open now", "24 hours" … "12 months"), and what happens at 100%.
  The numbers are the same.
- **A rail row's ⋮ and ✕ sit at its top-right, on the name's line**, not at
  the bottom-right corner over the workers line. They show on hover, keyboard
  focus and the selected row; the state chip moves left to make room and the
  lines under the name do not move. On a touch screen the selected row shows
  them, and a long press opens the same menu on any row.
- **A move that is already closing says "closing…" instead of offering
  Cancel move.** While the other device closes the original, the arriving
  copy's rail row and tile show **closing…**; a cancel refused as too late
  shows the server's reason.
- **No more Thread tab to pick; a team run's lead gets a "Team run" tab.**
  The Thread left Customize → Pane header (a saved header that listed it
  drops it). Approving a team run's plan, releasing its merge order and one
  PR, and managing its workers now happen on a **Team run** tab that shows by
  itself only on the session that leads the run. Every other door goes
  somewhere real: the rail's roll-up opens the worker that needs you first,
  **No…** on an answer strip opens the worker's own row, **Message…**
  (`Ctrl+K S`) opens the Queue box, and the menu and palette offer **Team run**
  only on a lead. The agents' mailbox is unchanged.
- **The Map shows up by itself instead of sitting in every header.** It left
  the default pane header (Agent · Terminal · Diff · Queue); a header you saved
  with Map keeps it, and ⋯ → Map opens it any time. It arrives — a tab with a
  dot and a tooltip saying why, never switching your tab — when a pull request
  has conflicts or a shared branch is behind, when a rule refused an edit, and
  when the agent's plan waits for your Go; it opens framed on that, and leaves
  when it is over. Its × hides it for that situation.
- **Recently closed: "Hand off…" is "Continue in a new session…"**, with a
  tooltip saying what carries over (the task, what was done, what is still
  open, the files it changed).

### Fixed

- **Manual order is manual.** With the rail's order on Manual, a session that
  started needing you still jumped to the top of its section — the rail's
  needs-you pin ran in both modes. Now Manual keeps every row in its drag
  slot; only a row a folded device or folded run group would hide still shows
  at the top. Needs you first is unchanged.
- **Decisions opens on one card at a time again, for everyone.** v0.19.0
  made List the default; the deck is back as the way in, with its stacked
  cards, progress strip and keys. Only a press on the head's toggle is
  remembered now: the mode v0.19.0 stored could not tell its own default from
  a choice, so it is forgotten once and everyone starts on the deck. A one-time
  note under the toggle says where List went.
- **Decisions' head is one aligned row.** Title and ? on the left; the mode
  (Needs you only), + Add and ⋯ on the right, all the same height, with the
  page's normal top padding. On a narrow window the right-hand group moves
  under the title as one; the deck's key legend hides under 800px.
- **Every button in Decisions is the design system's.** Left over's Open and
  Select all safe were raw browser buttons; Couldn't do's Mark done and
  Remove from the list too; the Ready to check card drew its own. They are
  standard buttons now (Remove from the list is the destructive red), the
  chips are standard chips, and Ready to check's detail lost its dialog-style
  frame and capital-letter labels. A test renders every tab and fails on a
  raw button.

- **Left over:** "Close finished sessions" with nothing ticked had a dashed
  outline; it is the standard disabled button, with a tooltip saying to tick
  the sessions to close. "Needs a look" is a warning chip beside the row's
  other chips, and a row that can never be closed from here has no checkbox.
- **Decisions' + Add** sat against the window's top edge and could be cut
  off.
- **Empty Decisions tabs** said "nothing" twice (once per pane) or showed
  "Couldn't do 0" beside "Pick something on the left"; each now says in one
  line what would appear there.
- **Done on a route's card in the deck** after a Skip went to the stop
  before (the server answered "does not need you now") while the card showed
  the next one.
- **The "command has run long" card speaks up far less.** It showed for every
  long command while the CPU was busy, including a `find` at 12% of a core
  that fair share had already slowed. It now names only a command worth
  stopping: one using a whole core or more whose session has not already been
  slowed to make room. The rest keep the quiet ⏱ chip on their row, and get
  their card later if they turn heavy.
- **Top-bar gauges stay readable on any bar colour.** A gauge under strain
  drew its label and number in gold (or red), which vanished on a blue top
  bar. The words now keep the bar's own text colour and get heavier; the
  warning colour is in the meter and the dot, mixed toward the bar's text
  colour, and a critical gauge has a ring round it.
- **The feedback dialog's buttons are the app's own.** Discard draft, Cancel
  and Send were bare browser buttons; they are now the standard quiet,
  secondary and primary buttons.

- **A moved copy's idle screen no longer counts as "in use".** A late
  rollback refused to close an untouched copy whenever its agent redrew its
  screen (a spinner, a clock), leaving a "runs on two devices" To-do. Only a
  person's input into its terminal counts now.
- **A moved copy whose record could not be read gets a To-do.** It used to
  stay parked with only a log line, while its sender reported a clean
  rollback.
- **A copy being closed no longer offers Cancel move.** Its row says
  `closing`, and a cancel answers why it can't.
- **Long commands are never pinned on the wrong session.** A process of
  another tmux server (your own tmux, a preview sandbox) whose pane number
  matched a session's, or an old process whose port block a newer session
  reused, showed (and could be stopped) as that session's long command.

## [0.19.0] - 2026-12-15

### Added

- **`scripts/preview.py --scenario schedule`**: scheduled templates and saved
  routes on a schedule, a hook and a watched main branch, for shooting
  Schedule and the trigger dialog.

### Changed

- **One place for what waits on you: To-do folded into Decisions.** To-do and
  Decisions showed the same agents and the same work to check, each with its
  own count, order and buttons, so a plan sorted one way in one and another
  way in the other. Now there is one list (`lib/waiting`). The top bar's
  **Needs you** (the item right after Incoming work, where To-do was) carries
  its one count and opens Decisions **at the session you are on**: that session's card on top, or
  its row picked in the list, then the rest, most urgent first. The same goes
  for Alt+J, the View switch, `#decisions`, the bell's line and a rail chip.
  Picking a session on the rail while Decisions shows brings its card up.
  **List** shows everything on one screen and is the default; **One at a
  time** shows the cards and is one click away, remembered. Your own to-dos and
  notes, **Couldn't do**, **Left over** and **History** are Decisions' tabs.
  A device header's need-you count on the rail opens Decisions with only
  that device's, said on screen with **Show all**. A person who used the deck
  before keeps **One at a time**; the first open points at the toggle once.
  **Your list** sits on the top bar too (Alt+T, no count). Nothing was taken
  away: + Add, every row action, New window and Pin your list as a pane are
  in Decisions' head, and the old doors (Alt+T, the palette, voice *open
  to-do*, `#todo` links, the due reminder) land on the right tab. The phone
  page sorts what needs you in the same order and calls the list **Your
  list**. The layout came out of a simulated usability study (five
  layouts, 20 personas), described in the docs.
- **"Auto 1 2 4 9" says what it counts.** A quiet *Panes on screen*
  caption sits over the layout buttons while they show.
- **An empty rail says so.** With no sessions the rail was blank; it now
  shows one quiet line, *No sessions yet — New (Alt+N) starts one.*
- **A session's ⋯ menu labels its numbers.** The line at its top
  (*Claude · ~$0 · 0/200k +4 −0 · 2 files*) is now rows: Cost, Context,
  Changes and Memory, each with a tooltip in full.
- **Tools buttons say what they open.** Database *Explorer* → **Browse**,
  Usage *Optimizer* → **Pacing**, Workflow *Bottlenecks* → **Where time
  goes**. Command ids, palette titles and tooltips are unchanged.
- **The rail's device header shows the whole name.** "This device
  (preview-…" was cut; when the name and its counts don't fit on one line,
  the counts drop under it.
- **The top bar's agent gauge says "0%" before any use.** With no plan
  window open it read "Claude —", which looked broken; it now reads
  "Claude 0%" with an empty meter, and its tooltip says nothing is used yet.
- **"Set it up myself" asks for the task first.** The New form now reads
  what (the Task), where (the place, the Folder, Works in), who (the Agent),
  then More options — which now holds the Model picker and the templates
  strip. Runs on is unchanged. The form fits without scrolling on a laptop.
- **A busy row keeps its name: extra marks fold into "+N".** A session with
  ports, checks, a long command and a shared branch drew them all beside its
  name, cutting names like docs-refresh to "doc…". Now the name keeps its
  first 12 characters and the state chip its whole words; marks show, most
  urgent first, while they fit, and the rest fold into a **+N** whose tooltip
  and menu say each in words (and still do what each did). A failure (failed
  checks, a failing Verify, a stuck job) never folds; a **+N** holding one is
  red.
- **Session names read whole in the sidebar.** A row's ⋮ and ✕ no longer hold
  hidden space: where a pointer can hover they float over the row's
  bottom-right corner, on the row's own fill, when you hover, focus or select
  the row. At the default sidebar width, names that read "billing-…",
  "db-migrat…" or "invoice-cl…" now read in full. A worker's purpose has a
  line of its own under the row (it read "Dra…"), and a worker waiting on you
  no longer repeats its chip with a "? needs you · question" line. Touch
  screens keep the buttons in the row, always drawn.
- **Session tabs say their names when there is room.** A session's header
  names every tab (*Agent · Terminal · Diff · Map · Route*) while they fit.
  When they don't, it first shows only the open tab's name, then only icons,
  as before. While it is off, ⏩ reads **⏩ Goes as far as…** where there is
  room. In a simulated first-click test, 19 of 20 personas found it with the
  words and 3 of 20 with the bare glyph. A tile alone across the screen gets
  every word. The **Workers** word and the memory number give way before
  any tab's word; in a narrow tile the open tab and **Diff** keep their
  names (simulated non-programmers found Diff in a 3×3 grid 2 of 9 times as
  an icon, 9 of 9 named). The Diff tab's toolbar wraps onto a second line in
  a narrow tile instead of running off its edge.
- **No toast for a question you can already see.** The toast for a question,
  a permission prompt or a crashed agent is skipped while that session's tile
  is on screen in the focused window. The tile's band and chip already show
  it. Every other case still gets the toast, and the bell and the desktop
  notification don't change.

- **Settings: a nav you can scan, and nothing hidden behind one switch.**
  The short list now has ten screens under headings: General, Appearance and
  Notifications, then **Agents** (Agents, Accounts), **Projects**
  (Connections, Workspace, Disk cleanup) and **Devices and people** (Voice,
  Your phone). **Show all settings** (was *Show advanced settings*) names
  what it adds (*11 more: Custom agents, Local model, …*). The full list
  groups the rest: Security moves beside devices and people, and Extensions,
  Doctor, System logs and updates share **Help and upkeep**. Two renames:
  **Engine & updates** is **Updates & restart**, and **IDE** is **Editor**.
  Screen keys, deep links and the old names in search all still work. In
  simulated usability tests, the personas preferred the new nav 17 to 0.
  These are model-simulated people, so treat it as a hint.
- **Settings: rare settings are one click away, not missing.** In the short
  view, a screen's Advanced section is now a closed fold instead of
  nothing. Keep this computer awake, Make room for new work when the CPU is
  busy and the long-command warning could only be reached through *Show
  advanced settings*. General's fold is now *Cost, restarts, memory and
  sleep*, under three subheadings. Search finds each of these rows by its
  job ("awake", "slow", "long command", "crash", "pre-commit", "ticket
  source", "second login", "quiet", "darker").
- **Settings → Notifications: More alerts is grouped.** The 29 switches sit
  under Routes and to-dos, Verify and commits, Team runs, Protected files,
  This computer and Schedule. The fold's summary says what is inside.
- **Settings → Custom agents** lists the agents you have. The bundled
  agents that are not installed wait in a fold, *Not installed on this
  computer (N)*, so the screen no longer opens on 44 cards. **Connections**
  stops listing those 43 agents as well and links to Agents instead.
- **Help menu: Tours and how it works** opens General's tours, so the
  tours can be found without going through Settings. **Customize** names the
  Usage Optimizer, Workflow and database extensions' rows instead of
  showing *From an extension*.

- **Phone: a page-by-page usability sweep.** A working session has **Stop**,
  on Chat above the message box (one tap, away from Send) and in ⋯: it
  interrupts the turn and keeps the session, with the agent's own stop key
  (Esc for Claude Code), which only the Agent tab's keys had.
  Before, the only row that stopped anything was Close session, and in the
  usability study every simulated person (20 of 20) would have tapped it to
  stop an agent. Home with no sessions says what MindFlock is (*MindFlock
  runs AI agents for you, several at once.*) before what to type, and what a
  session is in a quieter line. Every small control takes a 44 px tap and
  is drawn the same size:
  a compact card's pill, landscape rows' Yes / No… / Done, the ask sheet's
  ‹ ›, landscape Home's + and ⋯, every sheet's Done and *Notify me when a
  session asks* (a landscape row's pills 40 px, as far as its card allows).
  Shared files moved into the session's ⋯, where people look for it, and the
  Flock's Sessions sheet no longer repeats Shared files and New session. The phone uses the desktop's words: a permission is **Asks
  permission** in the Sessions sheet and the classic layout (it said
  *Question*), a session held offline after a crash is **Start** on Home's
  card (it said Restart while the header said Start), the new-session box's
  example is the desktop's, and a closed agent's message box says *Tap
  Restart to send*. ⋯ → Chat text's A− and A+ sit side by side. The ask
  sheet shows the Sessions number (for voice) only while voice is on. The
  classic layout's empty message box no longer wraps its hint half-cut.

- **"When <route> starts" is a clean form.** A saved route's trigger dialog
  asks one question first: **By hand**, **On a schedule** or **When
  something happens** (a muted line lists what that holds). Only the
  third asks which thing (a ticket, a pull
  request, an issue, main moves, main is red, a hook fires), and only the
  chosen kind's fields show; eight kinds used to wrap onto two ragged rows.
  Labels sit in a left column, and Save stays in view while the rows scroll.
  The on/off reads **Starts by itself** (ON = it starts; it used to be a
  switch labelled *Paused* that looked ON while paused). The agent is the
  default, the agents installed here and **More…** (search) instead of 45
  chips. Model, Check first, the spread and quiet minutes fold under **More
  options**, which opens by itself when one of them is set.
- **Schedule: Check first and the spread are fixed and folded.** A New-form
  style rule centred *Check first* over a tiny box and floated the spread's
  checkbox above its words, in Schedule's editors and the trigger dialog
  alike. The caption now sits over a full-width box, the checkbox beside its
  words, both under **More options**.
- **Sentence-case section labels** in Schedule, Incoming work, the Stops
  shelf, All stops and the stop dialog (*Scheduled*, *Next*, *What it did*…),
  as the design system asks.
- **Incoming work no longer repeats Schedule's next run.** Its head and the
  Auto-start queue said *Next to start on its own: …* for scheduled
  templates; Auto-start's *N scheduled — Open Schedule ›* is the one pointer
  now.

### Fixed

- **"Turned off" for an extension that is on.** Built-in chrome that asks
  whether an extension is on (Decisions' Your list tab, + Add, the embedded
  list) could keep the answer from before the extension list arrived and say
  the To-do extension was turned off until something else redrew it. The
  first extension list, and any change to it, now reaches every reader;
  until it arrives the list says Loading….

- **Phone: tapping an asking session in the Sessions sheet opened its ask
  and closed it again.** Closing one sheet and opening another in the same
  tap let the closed sheet's back step take the new sheet's history entry.
  A sheet now waits for the one closing before it. This was the one failure
  in `test_mobile_voice_browser.py` on main. That harness's later checks,
  which never ran because of it, assumed asks pop up on Home and now go to
  the session first.

- **The desktop window buttons show on every theme.** On a theme whose top bar
  has its own colour (a blue bar, say), minimise, maximise and close took the
  window's colour and could not be seen. They now use the top bar's text colour.

## [0.18.0] - 2026-12-14

### Added

- **Fair share: heavy work steps back, new work gets room.** While the CPU is
  busy, a session whose commands have kept it busy for minutes gets a lower
  CPU weight. The one that started first keeps more. A session in its first
  five minutes gets more. Weights are shares, never caps, so a slowed session
  still uses every cycle nobody else wants, and nothing is stopped. On a
  two-CPU test, the probe standing in for the heavy session's own agent went
  from 18.3 to 5.7 ms (p50) and a new session's from 9.6 to 6.1 ms, with the
  same work done. Each agent's CLI now comes before its own jobs inside its
  scope. When memory runs short, the biggest slowed or idle sessions get a
  soft memory cap: the kernel moves their cold pages to swap and kills
  nothing. The cap is lifted when memory recovers. A slowed session's row
  shows a **slowed** chip with the reason. Click it for **Give it full
  speed** or **Never slow this session down**. Its long-command chip and card
  say so too. Settings → General: **Make room for new work when the CPU is
  busy** (on by default, Linux). On an idle CPU with room, a burst of
  automatic starts now goes at once instead of 5 s apart. Everything is
  undone when the CPU calms down, when the setting is turned off and when
  MindFlock starts after a crash. New: `GET /api/fair-share`,
  `GET /api/scheduler/headroom`, `GET /api/scheduler/decisions`,
  `POST /api/instances/{title}/fair-share/full-speed` and `…/pin`;
  docs/scheduling.md.
- **One thing at a time in To-do.** In To-do's **⋯**, **One thing at a
  time** shows the most urgent item whole at the top. Need you, Ready to
  check and Your list are folded under it, each showing only its count. To-do
  remembers the choice in this browser. In a simulated test with 20
  personas, this layout was the one non-programmers preferred.

- **Decisions: everything waiting on you, one card at a time.** A new view
  beside Terminals and the Overview (the View row's **Decisions**, Alt+J, the palette, or
  ⋯ → Decisions on the phone page). Each card says in plain words what an
  agent wants: run a command, ship its work, carry on a route, have its
  finished work checked. It shows which session and device it comes from,
  the agent's own words and the work it prepared, with a diff one click
  below. Swipe right or press → to approve, left or ← to reject, up or ↑ to
  steer (a one-line box whose words go to the agent), down or ↓ to put the
  card at the back. Every decision waits a few seconds with an Undo before
  it goes out. Each card uses the action its own surface already has: the
  prompt's own Yes or No, Done or Skip on a route stop, Retry on a halted
  one, Looks good or Send back on a Ready to check card. A card that can't
  do an action shows it disabled and says why. With nothing waiting it says
  **Nothing needs you** and shows what the agents are working on.
- **Decision cards have a look, and steering never dead-ends.** Each card
  type has its own coloured band and icon (permission, question, ready to
  check, route stop, ship, plan, team run), with the session's colour dot,
  repo · branch, how long it has waited, the command in a tinted code block,
  a small diff bar with the top files, a check card's claims as a checklist,
  a question's answers as tap-to-send chips and the agent's own words as a
  quote. A strip over the deck shows how far through you are, and an empty
  deck shows the flock. Steer on an offline, paused, asleep or closed
  session brings it back first and your note goes in once it is ready
  ("Restarting api…, your note goes in when it's ready", via the new `POST
  /api/instances/{title}/revive-send`). A deleted session's card offers
  **Start a new session with this**, in the same repo with what it was doing,
  its last words and your note, or **Dismiss**. A session on a device that
  doesn't answer says so and links to it.

### Changed

- **Intake is now Incoming work; Sky and Grid are now Overview and
  Terminals.** The names say what each place is for. Incoming work has one
  line under its title: *Connect where your tasks live (Jira, Linear,
  Shortcut, Asana or GitHub). New items can start an agent by themselves, or
  you start them by hand.* The view tooltips say what each view is for:
  Overview, every task as a line on one map; Terminals, every agent's terminal
  side by side, to talk to it directly. The old words still work. Each
  tooltip names the old word once ("Incoming work (was Intake)"), the command
  palette finds each place by "intake", "sky" or "grid", and voice accepts
  both the old and the new names. Only the labels changed: links, `#sky` and
  `#intake` routes, API paths, settings and saved layouts are as they were.
  In a simulated A/B (Orla A/B, 20 personas played by Claude Sonnet) both
  renames beat the current names for every persona with a stable answer:
  18-0 for Incoming work and 20-0 for Overview / Terminals. On the real top
  bar, *Incoming work* helped non-programmers find it (2/9 → 8/9) but fewer
  programmers found it (6/9 → 3/9), which is why the old word stays findable.

- **Usage, CPU and memory are in the top bar.** The three gauges moved from
  the foot of the sidebar to the top bar's right end, beside the wordmark:
  *Claude 42%  CPU 31%  Mem 3.3/25 GB*, each a short label, a small meter and
  a number, amber or red when busy, low or overloaded. They are always in
  sight, even with the sidebar hidden, and the sidebar gives their height
  back to sessions (one more row at 1440×900). Each opens its popover,
  dropping down from the bar. On a narrower window the labels go first, then
  each gauge becomes a coloured dot with a tooltip. The wordmark folds before
  the gauges could reach it, and in the desktop app they stay clear of the
  window buttons. Customize → Sidebar still turns each one on or off.

- **The View row is one small control.** At the foot of the sidebar the
  three views are now a segmented control of icons (Terminals, Overview,
  Decisions); each tooltip names its view and what it is for. The pane
  counts (Auto 1 2 4 9) show only while Terminals is the view, since they only
  change Terminals. The row fits one line at the default sidebar width (the
  9 used to fall off the end). On a phone-narrow top bar, Incoming work
  reads **Incoming** so To-do still fits.

- **State chips say what happened, in one or two words.** Halted is now
  **Step failed**, Offline is **Agent closed**, Permission is **Asks
  permission**, Idle is **Awaiting task** and Your step is **Your turn**. The
  change covers the rail, Terminals, the Overview, To-do, notifications, the
  phone page and voice. Voice says them as a sentence ("billing is awaiting
  a task", "login-page is closed", "… is stopped on a failed step"). A worker
  roll-up reads "2 failed". In a per-word follow-up of the same simulated
  A/B, Step failed won 20-0 against each rival and Agent closed won 19-0.
  Asks permission and Awaiting task scored best in every group but missed
  the clear-win bar. Your turn was within noise: non-programmers preferred
  it, programmers did not. The ask pop-up's heading still says Permission.

- **First-run and empty screens say it plainly first, then precisely.**
  The welcome card opens with *MindFlock runs AI agents for you, several at
  once, side by side*, then the exact model, with each term glossed where
  it first appears ("its own branch (its own copy of the code)", "the pull
  request (PR)"). The empty Overview says what it will show and how to start
  one, then one precise sentence about sessions and routes. The
  air-traffic-control line is still in How it works. The To-do tooltip leads
  with *N need you: agents stopped until you answer or approve*, and the
  exact definition of the count follows on its own line. Settings keeps
  plain section names, and each tooltip adds the precise term
  (*Connections (GitHub & trackers)*, *Workspace (Projects & git)*). The
  Connections lede now leads with GitHub, and the screen links to Incoming
  work for connecting a tracker. Disk cleanup says *Free disk space: remove
  the copies of your projects (worktrees) that agents leave behind, only
  when no work would be lost.* In the New dialog, *Name a project (repo) and
  it starts there now, on a new branch*, and General reads *no project
  needed: no repo, no git*. On the phone page, a tap on Home's "N quiet"
  count (or its tooltip) breaks it down by each session's own state word. A
  single wording could not serve both programmers and non-programmers in
  the simulated A/B. Each of these took the variant that scored best overall.

- **To-do is calmer.** Everything waiting on you is now one list, most urgent
  first: prompts and questions, then your steps, then halted routes, then
  paused ones. Each row shows one line of what it asks and one button (**1
  Yes**, **Done**, **Retry**, **Carry on**). Its **⋯** shows the other
  buttons (Always, No…, Skip, Open) right there in the row. The item you
  pick shows in full on the right, under **Start here · 1 of 6 that need
  you**, with every choice. Ready to check rows are one line each; the proof
  status and the diff are on the card. The head no longer repeats the
  counts. **+ Add** in the head goes straight to your list's Add box, which
  used to be below the fold. **New window** and **Pin as pane** moved into
  **⋯**. In your list, the Add box comes first, the duplicate To do / History
  switch is gone, and the items agents asked of you are headed **For you**.
  In a simulated A/B (20 personas played by Claude Sonnet, details in the
  usability lab's TODO-REPORT.md), this layout beat the old one with 16
  personas to 2. The share who found where to add a note went from 0 of 20
  to 20 of 20.
- **The long-command warning speaks up only when it matters.** The card, toast and bell now appear only while the CPU reads busy or overloaded. On a calm machine a long command is just work, so its session's row shows only the ⏱ chip, still with Stop it and Leave it. The default threshold is now 10 minutes, up from 5.

- **The rail names this machine.** With sessions on more than one device, this one's header reads "This device (EthanLaptop2026)", its own host name, beside the other devices' names.

- **Permission buttons say what each one grants.** Where an agent's
  permission prompt offers its own "don't ask again" option (Claude Code,
  Codex), the buttons in the sidebar, the bell, To-do and the ask pop-up now
  read **Yes, once** · **Yes, don't ask again** · **No, say why…** instead of
  **Yes** · **Always** · **No…**. Each label names the CLI's own option and
  nothing broader: a prompt whose standing choice is wider ("allow all edits
  during this session", "Allow always"), a plan or a trust prompt keeps the
  short words, and a no that exits keeps **No…**. In a simulated A/B (Orla
  A/B, 20 personas played by Claude Sonnet) the new words beat the old for
  all 20.

## [0.17.4] - 2026-12-14

### Added

- **CPU use beside Memory.** The rail's foot shows "CPU 43%" with a meter under the Memory row, both meters larger than before. Its level (busy, overloaded) still comes from how long programs wait for a processor, and the job count is in its tooltip.
- **The gauge shows the CPU too.** Under the sidebar's Memory row, a second
  line says how busy the machine's processors are: "CPU 2.1 jobs on 8 cores"
  in small grey type while things are fine, "CPU busy: 12 jobs on 8 cores" in
  amber, and "CPU overloaded: 34 jobs on 8 cores" in red once processes have
  waited for a CPU 40 % / 70 % of the last minute. On 2026-12-14 a laptop
  crawled at load 34 while the gauge read a calm "8.1 / 25.4 GB"; now it says
  so. macOS uses the load average; native Windows shows no CPU line.
- **A command an agent leaves running for minutes is named, and one click
  stops it.** When a command an agent started has run more than 5 minutes and
  is still using CPU or disk (a `grep -r` over your whole home folder, a
  `find /` crawling a network drive), MindFlock tells you once: which
  session, the command, how long and how hard. A card at the bottom right and
  an amber clock chip ("⏱ 21m") on the session's row offer **Stop it** (ends
  the command and what it started, and tells the agent why) and **Leave it**.
  It finds the command even when the shell that started it is gone. Dev
  servers, watchers, MCP servers and jobs the agent said would take long are
  never counted. Change the 5 minutes, or turn it off with 0, in Settings →
  General. Also over the HTTP API: `GET /api/long-commands`, `POST
  /api/instances/{title}/long-commands/{pid}/stop` and `…/leave`.

### Changed

- **Agents that start by themselves space out while the CPU is overloaded.**
  They keep the full 20-second gap between starts instead of the short one.
  Nothing is held back for CPU, and your own starts are never asked.

### Fixed

- **The Memory popover scrolls instead of closing.** Scrolling its list closed it on the first wheel tick; now only a scroll outside it closes it.
- **The long-command watcher loads on native Windows.** It asked for a user id that Windows doesn't have, so the server failed to start there.
- **The Memory and Usage popovers open upward from the foot of the rail.** A long list used to open down and fall off the screen. It now opens on the side with more room and scrolls inside when it can't fit.
- **A new workspace on a Mac no longer inherits the source checkout's tool caches.** When a worktree reuses the source's `node_modules`, the APFS clone (and a `cp --reflink` clone on btrfs/XFS) carried `node_modules/.cache`, `.vite` and the other tool caches along, built for the source's paths. They are now left behind whatever the clone method, as they already were for a hard-link clone.

## [0.17.3] - 2026-12-14

### Added

- **Disk cleanup now covers what agents leave behind.** Settings → Disk
  cleanup keeps a ledger of the folders sessions' agents create outside
  MindFlock's own: Claude Code's temp folders and scratchpads, crashed UI
  preview sandboxes, throwaway clones in the temp dir, worktrees an agent made
  (`.claude/worktrees`, `git worktree add`) and GitNexus indexes of checkouts
  that are gone. Each is tied to the session that left it and measured
  without counting hard links twice. The regular pass (the same Automatic ·
  Ask me · Off setting) removes the ones that are provably safe: no process
  uses them, nothing uncommitted or unpushed inside, an agent's worktree only
  once merged. Anything holding work is never deleted and is listed for you.
  A new **Agent leftovers** panel shows disk used by kind and by session,
  what the next pass removes, what needs you, a **Clean now** button and a
  log of what was removed and how much space came back.
- **Spread MindFlock across your screens: the Sky and To-do get windows of their own too.** Drag the Sky button (or To-do) out of the window, press its ⧉ New window, or Alt+O, and it opens as its own window where you dropped it; sessions go out the same way (their menu item is now **Open in new window**, Alt+O). While you drag a session or a view, a **Drop to open in a new window** edge appears on the right of the window, for a maximized window on one screen. A ⧉ count in the top bar lists everything that is out, with Show and Back. The desktop app remembers which display each window was on; one whose display is gone opens on the primary display, and one left off-screen when a display is unplugged moves there. A session moving to its own window keeps its scroll position, and a session's terminal is held by one window only, so two windows never fight over its size.
- **Done after Skip lands on the right stop.** A To-do row for a route now acts on the route's current stop, read live, not the stop its waiting snapshot named. Pressing Skip on a halted stop and then Done used to send Done to the skipped stop, and the server refused it (409).
- **The phone sideways reads every row.** On a landscape phone (/m), a row
  that needs you now gives its purpose a line of its own, the full width, with
  its button on the name's line and the command or question below, so it is
  never cut to "Export in…"; quiet rows stay one line with the purpose taking
  the rest, a device column is never too narrow for that, and the last row is
  never cut by the screen's edge. In portrait every Needs-you card says its
  purpose, then what it waits on, then its device whole; one-line rows drop
  the route glued after the purpose. Every chip is one tinted pill in the
  shared words (plus **Ready to check** for each session the *N to check*
  counts), every first action a filled pill, and the light theme's amber is
  clean and reads at AA.
- **One design system for the desktop UI.** A session's state chip is now
  one `StateChip` on the rail, the grid tile and every To-do row: one shape
  and corner, with a tinted fill and the tone's own text. Buttons come in
  one family (primary, secondary, ghost, danger, plus a small size), and a
  row that needs you always leads with a primary. Text uses five sizes and
  one spacing scale, and section labels are sentence case (*Blocking an
  agent*). In the light theme the attention amber is a clean warm tint, not
  khaki, and its text, chips and the failed and working tones all hold AA
  contrast. The rail's ✕ shows on hover or keyboard focus only. A worker
  fold now says *1 halted* in a red chip. See docs/web-ui.md, "Design
  system".

- **One dialog frame, and a To-do you can answer from.** To-do, Intake,
  Settings, New and the Shared files drawer share one title row — title,
  **?**, the primary action, **Close** — at one top edge, and To-do and
  Intake put their views in tabs under it (To-do / Left over / Couldn't do /
  History). Every item blocking an agent is now one row: its name, one chip
  (*Permission*, *Question*, *Your step*, *Paused*, *Halted*), its purpose,
  what it asks, and its own buttons — a permission prompt shows its command
  and the agent's own choices (*1 Yes · 2 Always · 3 No…*), never an empty
  text box. "N need you" in To-do's head is the same number as every
  needs-you count. Also: GitHub issues are added in one place (the GitHub
  issues tab), an empty Left over drops its footer, New's help line and
  *Runs on* select, a disabled **Continue ›** that looks disabled in dark,
  Voice's model-server settings under **Advanced**, Connections with buttons
  and one pill style, and light theme previews that show what sets each apart.
- **General sessions, and a guess at where a task belongs.** New has an
  **Ask or do anything on this computer** door. It starts a session with no
  repo and no branch, in a folder of its own under `~/.mindflock/general/`.
  Every agent works there, and git, PR and route actions are left out. The
  form's new **Where** row pre-selects the repo (or General) guessed from the
  task, with a few words of why. The guess is local and makes no model call:
  repo names, past sessions' tasks, README words. Voice, the To-do check and
  MCP `spawn_session` with no repo now use the guess instead of asking or
  refusing. **Move to repo…** gives a misplaced session a branch in another
  repo. Claude Code and Codex keep the conversation; other agents start fresh
  on a summary. Disk cleanup's `auto` mode removes General folders no session
  owns once they are `after_days` old. New API: `general` / `guess_place` on
  `POST /api/instances`, `POST /api/repo-guess`, `POST
  /api/instances/{title}/move-to-repo`.

- **Each session says what it is for.** Session rows have a new `purpose`:
  one plain sentence, written in the background by the cheapest model of the
  agent CLI you already use (Claude's Haiku), from what the session was asked
  — its task, its first and its latest real prompt, its name and branch. It
  is asked once per change of those prompts, at most a few times a minute,
  and remembered across restarts; a "continue" never asks again. Without a
  model, or with it turned off (`PUT /api/session-purposes/settings`, or
  `MINDFLOCK_SESSION_PURPOSES=0`), the purpose is the short task line.

### Changed

- **Every dialog wears the same head, and Settings speaks plainly.** Schedule,
  Prompts, Recently closed, Favorites, Zones, Setup, Customize, the sign-in
  and install windows and Connect GitHub now share the title row New, Intake,
  To-do and Settings use — title, **?**, the main action, **Close** — and all
  five top-bar dialogs put their title at the same height. Schedule shows its
  "Create a template" invitation only when it has nothing to list; otherwise
  **+ New template** sits in its head. A disabled **Continue ›** has no fill
  and a dashed edge in both themes. In Settings, no screen opens with a
  paragraph that repeats its heading; Voice names no speech engine or model
  outside its **Advanced** fold and says *Recognition is ready* with the
  server's details behind an ⓘ; Notifications' always-on bell is a locked
  switch; Connections' pills are one outline style and **Docs ↗** is a link;
  Workspace starts with *Where sessions keep their code*; Agents offers *Other
  agents you can install*; Appearance names each theme once (*Wren — Warm
  cream paper*) and its previews paint the page and a card on it; the scroll
  speed reads *1 line per wheel notch*, and the search and filter boxes say
  *… (Ctrl+F)*.
- **A calmer rail and top bar.** **Tools** opens as a popover over the list
  instead of pushing it down, and starts closed on every reload. The offline
  notice is one compact row (*1 offline after a crash · ▶ Restart*). A worker
  that needs you comes up with its family, listed once under its parent. A
  needs-you row scrolled out of sight (another device's, at a short window)
  gets a one-line **↓ 1 needs you on ethans-mac-mini** under the list that
  scrolls to it. Device names are shown exactly as the device reports them.
  The top bar's magnifier opens the same session finder as `/`. The version
  moved out of the bar's centre into the logo's tooltip and **? Help → What's
  new**, and the rail's usage line uses the UI font.

- **The Sky, the finder and the grid tile speak the rail's state words.**
  Every chip on the Sky (card bars, agent tiles, workers, the band's pills)
  and in the finder is now the shared state chip in the table's words:
  *Paused*, not "Paused before Push"; *Halted*, not "failed"; *Offline*, not
  "Not running". The detail sits beside the chip or in its tooltip. An offline
  agent shows the *Offline* chip with a separate **Restart** button. A tile's
  Route strip no longer repeats the state its chip already shows: it reads
  *Ticket to merge · Step 3 of 4: Approve the merge (5m)* plus the actions.
  The Sky drops its second *Needs you* rail down the right edge. The drawer's
  tab moves into the band under the sky, and each off-screen pill shows a
  session's name with its chip, with no arrows and no repeated "Needs you".
  The stop builder starts folded. The Intake card's text grows with the zoom.
  The zoom reads *62%*. The Sky's buttons, the tile strip and the Verify card
  use the shared button family, with a Wait for me's *Done* kept primary.
  "Let the agent fix it" on a button is now **Ask agent to fix**.
- **Every "need you" number reads from one rule, in one tone.** The Sky
  toggle's count, the rail's device and team-run headers, the Sky's off-screen
  chips and its routes with no session all count from `lib/needsYou`, in the
  attention (yellow) tone, a halted route included; this device's header now
  counts a sessionless route too, so the headers add up to the Sky's number.
  Offline agents are never counted and never fold into *+N quiet*: the Sky
  drawer lists them under their own **Offline** head with **Restart**, the
  offline strip says **Restart all** and a held agent's chip **Offline ·
  Restart**. A route stop waiting on you says **Your step**, not "Needs you".
  The To-do badge's tooltip says *2 to-dos marked for you*, and the session
  finder names every row's device (*This device* too) once there are two.
  The rail's *Recently closed* line sits in its own band under the list.

- **The desktop rail puts sessions first, and what needs you on top.** The
  tool bars (Assistant, Shared files, Database…) fold into one **▸ Tools N**
  row beside **Find a session**; Usage and Memory are quiet lines at the
  rail's foot. In each device's section the sessions that need you are drawn
  first, and a long section folds its idle sessions behind **+N quiet**. No
  fold hides a session that needs you: a folded family, team run, device or
  the quiet fold all leave it on top. A row's second line is always its
  purpose, never its status again. Device headers read *This device* or the
  host name, then *15 · 5 need you*; "Not one of your devices yet / Add to my
  devices…" moved into the header's ⋯ menu. Another device's workers fold
  under their orchestrator the same way. **Recently closed** sits right under
  the list, the Setup pill goes once required setup is done, and the rail's
  To-do bar is off by default (the top bar's To-do opens the same list).
- **The phone turned sideways shows every device at once.** In landscape
  (wider than tall, 560 px or more) the phone's Home is a column per device,
  This device first, one row per session: its name, its state and what it is
  for. What needs you is lit at the top of its own device's column with its
  button on the row; workers stay folded with a count, and one that needs you
  is a row of its own. The To-do / Ready to check line moves into the header
  and the box to start a session is behind **+**. Width decides, not height.
- **The phone has a light theme.** It follows the desktop's choice (your
  Settings → Appearance theme, kept on the server), or the phone's own setting
  when you have not chosen; the terminal turns light too.

- **The phone counts what needs you the way the desktop does.** An offline
  agent no longer counts as needing you: it is listed with its device, red,
  with **Restart**. The header, the Needs you list, the device headers and
  the back badge all show one number. The summary line's to-do mark reads *1
  to-do waits on you* instead of *1 needs you*.
- **The phone uses the desktop's words.** Chips read Permission, Question,
  Your step, Paused, Halted and Offline (a session at a route stop that waits
  on you reads **Your step: <stop>** on the desktop and the phone alike, not
  *Needs you: <stop>*); the buttons read **Done**, **Carry
  on**, **Retry** and **Restart**, with no ellipsis, and do their thing in one
  tap from Home instead of opening a sheet.
- **A needs-you card on the phone shows what you would approve.** Its button
  sits on the name's row and the question or command gets the whole width
  below, up to two lines; another device's name follows the session's name.

- **Grid tiles read like the rail.** One tab style: every tab is its icon
  with its name on hover, and the open tab adds its word while it fits;
  Queue, Map and Route sit in ⋯ unless the session has something in them.
  The header's second line is the session's purpose sentence at body size
  with the rail's own state chip, in place of the grey "Task:" row. Tiles
  that need you get an amber band and border and one round "!" (question,
  permission, your step, paused); halted and Offline tiles are red, and
  Offline gets no "!" and its pane offers Restart. The tile reads its tone
  from the shared state-words table (`lib/stateWords`). The route strip wraps instead of cutting a word, its
  checkboxes and Done button stay legible, and MindFlock's own tmux sessions
  no longer draw tmux's status line.
- **The phone's Home is calmer.** To-do and Ready to check fold into one line
  at the top (*3 to check · 2 to-dos • 1 needs you*); a tap opens both lists.
  The sessions that need you stay full cards at the top, and every one of them
  shows, never behind **Show more**. The other rows are one line each, so more
  sessions fit on the screen.
- **The phone shows which device each session is on.** With sessions on more
  than one device, Home lists them under a header per device, **This device**
  first: its name, how many sessions, and how many need you. A tap folds a
  header, and it still shows those counts. A needs-you card from another
  device names that device. The chips above the list are gone.
- **Workers are folded under their session on the phone.** A session's card
  ends in *3 workers*, with **• 1 needs you** when one of them does; a tap
  shows them. A worker that needs you is also a card at the top, so folding
  never hides it. The phone remembers each fold.
- **The phone uses the width in landscape.** Home shows two columns of cards
  instead of a narrow strip down the middle.
- **A session card shows what the session is for** when the server sends it
  (`purpose`), else its task as before.
- **Yellow means "needs you" in the phone's To-do.** A to-do that needs you has
  a yellow ring. A high-priority to-do is now marked in bold text instead of
  yellow.
- **Tables read as tables on the phone.** A markdown table in what the agent
  said is now drawn in Chat as a real table: a header row, lines between rows,
  columns aligned as the table says, `code` and **bold** in cells. A wide table
  scrolls sideways in its own box with its first column held in place. Anything
  that only looks like a table stays plain monospace text, as before.
- **The phone's session header says what the session is for and where it
  runs.** Under the name: the state word, *on mac-mini* when the session is on
  another of your devices, and the session's purpose when the server sends one.

- **Find a session with `/`.** The sidebar's "Filter by name or branch…" box
  is gone. Press `/` anywhere outside a text field or terminal, or click
  **Find a session** above the list, and a quick switcher lists every session
  on every device. Type part of a name, branch, task or device, use the arrow
  keys and press Enter to open it; Esc closes it. With nothing typed, the
  sessions that need you come first. The sidebar itself no longer narrows.
- **Workers start folded under their parent.** A parent's row shows
  **▸ 3 workers**; click it to show them, click again to fold them. While
  folded, a gold **1 needs you** counts the workers that need you; click it to
  open the first one. They also stay in the bell and To-do. The sidebar
  remembers which families you opened.
- **Sessions are grouped by device when they come from more than one.** Each
  device gets a small header with its name, its session count and how many
  of its sessions need you. This device comes first, and every header folds.
  If all your sessions are on this device, there are no headers.
- **Shorter status words on the sidebar.** "Needs you: Look at the
  screenshots" was cut to "Needs you: Loo…". The chip now says **Needs you**
  or **Paused**, the same words the phone uses, and the full line ("Needs
  you: Look at the screenshots", "Paused before Push") goes under the name.
  **Offline** shows **↻ Restart** only while you point at the row, so the
  session's name keeps its room.
- **A session's description.** When the server sends a summary of what a
  session is for, the line under its name shows it. The tooltip says whether
  a model wrote it from your prompts or whether it is your own prompt.

- **Every Settings screen opens the same way.** Its name as a title and one
  plain line on what it is for, instead of a small label that repeated the
  menu, a status line, or straight into a field. The box at the top of the
  menu now says *Search settings…*, and the Settings window is a little wider.
- **Less to read in Settings.** Long explanations on Notifications, Accounts,
  Security, Disk cleanup, System logs and Local model are now one line, with
  the rest behind the small (i).
- **Dialog titles match.** New, Intake, Settings, Verify, Schedule, Customize
  and the smaller dialogs use one title size, and the **?** that replays a
  dialog's tour sits next to its title, with **Close** at the far right.
- **Empty lists say what to do.** The bell with nothing in it says what will
  show up there; Red zones and Extensions say how to add the first one.

- **Ticket sessions close once their PR is merged or closed.** A ticket, PR
  or issue session an agent started used to stay open for good, asleep for
  hours after its PR merged. It now closes itself like other finished
  workers once its PR is merged or closed, its folder is clean and nothing
  was committed after the PR. While the PR is open it stays.

- **The Sky reads at a glance.** Zoomed out under 90 % (the All view usually
  opens at 62 %), a route card no longer shrinks its labels to 6–7 px. It
  leaves out the detail (a stop's summary and failure reason, timers, the
  loop's words) and shows what is left at a readable size: each stop's
  name, the route's state and where it is, and a stop's own buttons (Retry,
  Skip, Carry on, Done). Cards keep their size, so nothing moves.
- **One state per route card.** The state chip on a card's title bar uses
  the same words and colours as the session list. The agent's stop under it
  no longer says the state a second time.
- **Amber means "needs you".** A Wait for me stop is amber only while it is
  waiting on you, and the stop shelf's Wait for me chip is no longer amber.
- **A calmer Sky toolbar.** Select / Pan and Tidy are now in the toolbar's ⋯
  menu (V, H and T still work). "Fit the focused route" and 100 % are in the
  zoom menu (keys 1 and Shift+0 still work). While Pan is on, a "Pan (H) ×"
  chip shows on the toolbar.
- **A quieter stop shelf.** The chips at the foot of the Sky have no border
  until you point at them, and the shelf is shorter.
- **Pane names fit three across.** In a narrow pane header the drag grip, the
  Map tab's file count and Copy all (still in ⋯) make room for the session's
  name. The route strip's ⋯ stays at the top right instead of wrapping onto
  a line of its own.

### Fixed

- **Disk cleanup never removes an agent's leftover on macOS or Windows.** Those systems have no `/proc`, so the scan saw no running programs and could call a folder in use "safe". Now it keeps every leftover there and says it can't see which programs are running.
- **Disk cleanup rows stay inside the card.** A long line such as "… · 386 MB on disk · frees 180 MB · used today" no longer pushes Ignore and Remove past the card's edge or scrolls the name off the left. The facts wrap under the name instead.
- **An open dialog covers the rail.** The rail's Tools row and its finder bar drew over the New dialog's corner. Every dialog's backdrop now has a level above the app and below the top bar.
- **The top bar shows the running version again**, small and muted beside "MindFlock", dev builds included. It opens What's new.

- **A crashed agent reads Offline at once, and finished work reads Ready to
  check.** An agent whose process exited or crashed used to read *Idle* —
  for minutes in the fleet preview, where the open pane kept relaunching it
  into the same crash — and fold into "+N quiet". The server now reads it
  *Offline* the moment it knows (an exit marker, a pane left to a shell, a
  vanished tmux with its exit marker on record), holds a crash even when no
  tick saw it live, and Restart on a pane left to a shell starts the agent
  again. The chip says *Offline*; Restart is the button. Sessions with an
  open check card (the "N to check" count) carry `ready_to_check` and say
  *Ready to check*; the *Committed* chip is gone (it stays in the tooltip),
  and the finder gets the table's words (`finderState`).

- **To-do shows a permission prompt's choices in a short pane too.** When a
  grid tile or phone was too short to show the dialog's top, its command and
  Yes / Always / No choices could not be read, so To-do offered only
  "Answer". MindFlock now reads a few lines above the screen. It does that
  only while the choices are on screen, so an older, answered dialog is never
  read as the current one.
- **The Sky reads at Fit and keeps its overlays off the cards.** Each card's
  subtitle is the session's purpose; the agent tile names the step it is on
  instead of "Claude" on every card. Fit stops at 62 % (titles stay at least
  11 px) and scrolls past that, instead of shrinking 21 sessions to 6 px
  text. The off-screen chips and the minimap button moved to a band under
  the canvas, so nothing covers a card at 1440×900 or 1280×800. A bird no
  longer strikes through a worker's name. A route from another device shows
  that device's name, and each device's routes sit together. The Needs-you
  tab reads across, and the Intake card's empty line is readable.
- **One "need you" number everywhere.** The top bar's To-do badge, the bell,
  the Sky toggle, the rail's device headers and `Ctrl+K N` used to disagree
  (8, 7, 6, 5 + 1 for the same sessions): To-do added your own to-dos, the
  phone and the rail counted an Offline session, the bell's badge counted
  unread alerts under the same words. Now one rule (`lib/needsYou.ts`) counts
  what is stopped until you act — a permission, a question, your step on a
  route, a route paused before a step or halted — once per session, on every
  device; Offline is not counted (its remedy is Restart). The bell's badge
  says *new alerts*, To-do's quiet count says what it holds, and every
  need-you count is the same yellow.
- **The same state words on every surface.** A tool-approval prompt is
  **Permission**, a question in words **Question**, a route stop waiting on
  you **Your step** (it said *Needs you*), from one table
  (`lib/stateWords.ts`) with one tone each.
- **Session purposes name the thing.** The purpose prompt asks for a verb
  and its concrete object, with no "it" or "them", no route stop numbers and
  no diff stats; an answer that still carries them is trimmed, or replaced by
  the task line.

- **Switching sessions no longer scrolls a session up.** At view 1, 2 or 4,
  picking another session used to close the old one's terminal; its window
  then shrank to 80 columns, the agent redrew itself, and a place you had
  scrolled to was lost. Coming back did it all again, so the screen jumped to
  older output. The last six sessions you switched away from now stay
  connected in the background: each comes back at the bottom, following new
  output, or where you left it if you had scrolled up. On the phone, Chat
  also reopens a session where you were reading it, instead of at the newest
  line. MindFlock's own background connection to each session no longer sets
  the window's size (tmux 3.2 or newer), so a session nobody is viewing keeps
  the size you last saw it at.
- **Task lines that made no sense.** "Fix PR PR #514" no longer doubles the
  PR; a worker's fence rules, a note MindFlock sent to many sessions, "i
  verified" and the like no longer replace a session's task; "the mobile
  view is overwhelming" reads *Simplify mobile view*; and a standing job
  ("You are the MindFlock marketing engine…") reads *Run the MindFlock
  marketing engine* instead of its first step.

- **Restart works from the phone's session view.** An offline session shows
  **Restart** in its header (**Start** after a crash, **Wake** when asleep), one
  tap, also in ⋯. It now works for a session on another of your devices too,
  where the phone used to offer nothing. The button says *Restarting…*, then a
  note says how it went without a refresh: back (and working), or why not in
  plain words, for example that the other device can't be reached or doesn't
  allow remote control.
- **More of the terminal on a phone in landscape.** The agent's keys and the key
  bar take less height, so the Agent tab keeps more lines on screen.

- **Your devices: Make reachable and Reach my devices from anywhere** no
  longer squeeze their names into a narrow column with the help text on the
  far side of the switch.
- **Disk cleanup:** the "days before a worktree counts as safe" line was
  larger than everything around it, and the summary and its buttons sat
  centred instead of in line.
- **Tidy up what agents left behind.** To-do has a new **Left over** view:
  every session an agent started that is finished but still open, grouped by
  the session that started it, with why it is still open (unmerged commits,
  uncommitted changes, a background job still running, more work given after
  its report), how long it has been quiet, its branch, and what is safe to
  do. **Close N finished sessions** closes the ones with nothing to lose in
  one go; tick *Include unmerged work* to close those too (their branch
  stays in git). A session with uncommitted changes is never closed from
  there: open it instead. Every close is checked again at that moment and
  can be reopened from Recently closed.
- **Agents can tidy their own workers.** An agent that started workers can
  call `kill_session(mode="tidy")` when its work is done: its finished
  workers close with the same rules, and you get the usual toast with Undo.

- The off-screen route hints on the Sky no longer draw a solid band over
  the routes at the window's edge. At 1280 px it hid about 200 px of the
  Sky.
- The "Offline · Start" chip on a route card had red text on a grey button.
  It now has its own light red background, so the text is readable.

## [0.17.2] - 2026-12-11

### Changed

- **The bell's number counts only what needs you.** A session finishing a
  turn, starting, committing, pushing, closing, a queued prompt going out and
  the like are still listed in the bell, but they no longer add to its number.
  It counts an agent asking you something, a Verify waiting on you, checks or
  setup that failed, a session or scheduled run that couldn't start, a device
  or a person waiting on your answer, and the like. In the panel those come
  first under **Needs you**; everything else is listed below them, dimmed.
- **To-do shows one count instead of two.** The red and purple pills are now
  one: red for what needs you now (agents blocked on you plus your to-dos that
  need you). When nothing needs you but work is ready to check, an outlined
  count shows that instead. Hover for the breakdown (*3 need you · 5 to check ·
  12 open*); the To-do window shows the same line beside its title.
- **A weekly Claude plan shows what is left.** The usage line read "Week
  81%", which could mean used or left. It now reads "19% left this week ·
  resets Sat 6:00 PM", the same way as every other plan.

### Fixed

- **To-do no longer breaks onto two lines in the top bar.** In a narrow
  window the label wrapped as "To-" / "do" beside its count.
- **A route's finished reviewers close while their session waits on you.**
  A reviewer that had reported stayed open for as long as its session was
  mid-turn or parked on a question. It now closes two minutes after its
  report, once the route has moved past that review.

## [0.17.1] - 2026-12-11

### Fixed

- **Sessions no longer go to sleep, or wait to start, over a memory alarm
  that was false.** On a busy machine MindFlock read "memory critical" for
  minutes at a time with 8-14 GB free, put idle sessions to sleep every 90
  seconds (29 times in 100 minutes, each freeing nothing that mattered) and
  held new sessions for 6 minutes on average, so routes stopped on "couldn't
  start the reviewer". Five changes:
  - Memory being read back from swap counts as trouble only when programs
    are also stalling or little memory is left.
  - Idle sessions are put to sleep only when there is memory to win back or
    the machine is really stalling.
  - A session whose workers are still waiting to start, or have work queued,
    is never put to sleep.
  - The memory budget shared by all agents counts program memory, not the
    files their jobs have read, and no longer tightens and loosens every few
    seconds.
  - While memory reads low but there is clear room, automatic starts go on
    one at a time instead of stopping.
- **Finished reviewers close sooner.** A worker of a session on a route that
  has reported and changed nothing closes 2 minutes after its stop moves on,
  not 10. A reviewer a route gave up on before it started no longer stays as
  a "loading" row that counted toward the agent-started session limit.

## [0.17.0] - 2026-12-11

### Added

- **Four saved prompts for asking agents for more.** The built-in saved
  prompts gain: **Push the plan: a thirtieth of the time** (divide each
  estimate by 30, then sort what would stop it into real constraints,
  inherited steps and missing checks), **What would a new team build?**,
  **Say what done means first** and **What are you missing to check your own
  work?** They are in New's Saved prompt picker and the Prompts dialog.
- **Workflow → Sent back.** The Workflow report now counts how often you
  send an agent's finished work back (Ready to check's Send back, a Verify
  you answer Not verified, a Verify step you fail) against how often you
  take it (Looks good, a Verify you confirm, a merged PR): this week's share
  ("3 of 14 sent back"), last week's, eight weekly bars, the repos with the
  most sent back, and the notes you wrote when you sent work back. With
  fewer than five judged in a week it shows the counts but no percentage.
  When the share climbs, it suggests tightening your checks (Verify steps,
  tests) before handing agents bigger jobs.
- **A "Couldn't do" list for tasks an agent could not finish.** Put a session
  on it from its menu (**Couldn't do this…**): what was asked, what went wrong
  (filled in from its last reply) and why — the request was unclear, there was
  no way to check the work, or the model can't do it yet. A worker that
  reports it failed lands on the list by itself. The list lives in the To-do
  window (**Couldn't do**, with a count) and outlives the session. A line at
  the top counts the items by reason, since most can be fixed now. **Try
  again…** opens New with the task, what went wrong last time, and a request
  to say first how the result will be checked; when the agent offers a newer
  model, the item says so and Try again starts on it. See docs/web-ui.md
  "Couldn't do".

## [0.16.0] - 2026-12-10

### Security

- **Other people's text in a prompt is quoted, not obeyed.** Prompts MindFlock
  builds from text it didn't write now quote that text as data instead of
  pasting it in: a ticket's description, acceptance criteria and comments, a
  PR review comment and its diff, an epic's description, and a brief a peer
  wrote for a joint task. Each quote starts with a line naming its source and
  saying it is "not instructions", then sits between markers the text can't
  close. Terminal escape codes are removed, other control and invisible
  characters show as `\xNN` / `\uNNNN`, and a quote holds at most 12,000
  characters, ending with `[truncated N characters]` when cut. Titles, logins,
  attachment and check names, a route's `{subject}` and a Call stop's HTTP
  body stay on one clean line, so a ticket title can no longer start a new
  section of the prompt. See docs/ingestion-pipeline.md "Quoted, not obeyed".

### Added

- **Terminals stay usable when an agent's jobs fill memory.** Each new
  agent's memory group is split into the agent CLI (protected, default 1G
  via `general.agent_memory.agent_low`) and the commands it starts. Under
  pressure the biggest job groups are held back first instead of every
  agent, and a pane says "This agent is stalled on memory" while its agent
  is. Sessions already running keep one group until restarted.
- **To-do: agent checks run quietly.** **Have an agent check** on a to-do
  (and a follow-up's check) that needs a new session no longer opens a pane:
  the `check-…` session stays out of the grid, the sidebar and the Sky, and
  the To-do window's chat shows what it is doing. When its report is in and
  its agent is idle it closes itself (worktree kept, listed in Recently
  closed). **Open as session** on the to-do, or **Open** on a quiet session
  that is asking you something, turns it into an ordinary session that stays
  until you close it. API: `quiet` on `/api/instances` rows and the create
  payload, `POST /api/instances/{title}/unquiet`, `check.quiet` on to-dos,
  event `session.quiet_changed`. The phone page and voice still list quiet
  sessions.
- **To-do: a checklist for your steps.** A to-do's steps are a "Your steps"
  checklist, a checkbox per hands-on action with what to expect, "2 of 4
  done", and **Check it off** once every step is ticked; rows show a
  "2/4 steps" chip. Task boxes in a to-do's own details are toggles. MCP:
  `update_todo` takes `steps`, `list_todos` rows carry `steps_done`.
- **Terminals stay usable when jobs fill memory.** On Linux with cgroup v2,
  each new agent's memory scope is split in two: the agent CLI in a
  protected group (`memory.low`, default 1 GB, `general.agent_memory.agent_low`)
  and what it runs — tests, builds, experiments — in a jobs group. The server
  moves an agent's commands into the jobs group every 2 seconds. When all
  agents together pass `fleet_high`, the server now slows the jobs groups
  instead of the kernel slowing every agent with them, and the slice's own
  `MemoryHigh` moves halfway to `fleet_max` as a backstop. Before, 44 job
  processes filled a 26 GB machine and a keystroke took minutes to show in
  any terminal. Sessions already running keep the old single group until
  they are restarted, and are governed whole. The protection covers memory
  taken back because of MindFlock's own limits; when the whole machine is
  short for other reasons, agents can still be slowed.
  `MINDFLOCK_AGENT_SPLIT=0` turns the split off and `MINDFLOCK_AGENT_GOVERNOR=0`
  the server's part. See docs/session-engine.md.
- **"This agent is stalled on memory".** When you type into an agent that
  memory pressure keeps from running, the pane shows that line over the
  terminal, with "your keys were received and will show when it catches up",
  until the agent runs freely again — instead of a prompt that looks dead.
  Linux only (it reads the agent's cgroup `memory.pressure`).

- **Add a device over SSH.** Settings → Your devices → **Add over SSH** and
  `mindflock device add-ssh user@host` add a computer you can already `ssh`
  into, without Tailscale or a pair code: a read-only check over ssh, then
  (each only after a button that shows the command) the documented
  `install.sh` pinned to this computer's version and `mindflock serve service
  install local` there, a supervised `ssh -N -L` forward from a spare local
  port (restarted with backoff, stopped with the server, adopted or cleaned
  up at the next start), and pairing through the existing pasted-token path
  with that computer's own token read over ssh — never in argv or logs.
  Only the system `ssh` with `BatchMode=yes`; host-key checking is never
  weakened (an unknown key fails with the command to run by hand); targets
  are validated and passed as argv after `--`. Honest states for an
  unreachable host, an unaccepted host key, a login that needs a prompt,
  no supported Python, a failed install (with the remote output), remote
  control off there, and a forward that is down and retrying. `--dry-run`
  prints every command. Remove stops the forward and unpairs; stopping the
  server there is opt-in, and nothing is ever uninstalled there. Linux and
  macOS computers only. Owner-only routes (`/api/devices/ssh`), no MCP tool.
  (`backend/web/core/ssh_device.py`, docs/devices.md)
- **CI and reviews, inside the app.** A session with an open PR shows a
  checks row in its pane: each check (state, duration, link) and, for a
  failed GitHub Actions job, the end of its log. **Fix checks** sends the
  agent the failed checks with their log ends, **Resolve comments** the
  unresolved review threads, both through its prompt queue and both quoted
  as data. **Watch** (and the new MCP tool `watch_pr`, also
  `mindflock agent watch_pr`) tells the agent, between its turns, when CI
  finishes, the PR conflicts, merges, closes or gets a review: off by
  default per session, one note per event, from the PR lookups MindFlock
  already makes. The row also names the one next step for the branch
  (`pr_checks.next_step`). Uses the GitHub sign-in MindFlock already has;
  reading job logs needs `actions: read`. See docs/web-ui.md "The checks
  row", docs/web-api.md "PR checks and PR watch", docs/mcp.md `watch_pr`.
  A route's CI checks stop that hands its failure to the agent now sends
  that same Fix checks text (failed checks with their log ends), not only
  the check names. `watch_pr` needs no permission prompt.
- **A repository's commands run only once you approved their text.** The
  `setup_commands` and `check_command` in a repo's `.mindflock.toml`, and a
  provisioned workspace's `auto_fix_precommit_hook.py`, now run only when the
  SHA-256 of their exact text is one you approved for that repository. A
  pull, a fork's PR or an agent's edit that changes them makes the session
  wait: the worktree is made, nothing of the repository's runs, its queued
  prompts are held (a check keeps the push gate shut), and the session pane
  shows the text with **Approve and run** / **Don't run**, plus a To-do item.
  Earlier approvals are remembered, so switching branches never re-asks.
  Only the person at the device can approve (no MCP tool, no relayed
  request). Your own Settings commands need no approval. **On upgrade**,
  text your sessions were already running is approved automatically, with a
  log line per approval, so no running fleet stops; a repo that never ran
  its commands, or changes them later, asks. See docs/configuration.md
  "Trust". Ticket intake's provisioning applies the same
  gate to `auto_fix_precommit_hook.py`. The session chip reads "needs your
  approval" / "checks need approval", autopilot notes what it waits for, and
  a declined check stops the chain instead of asking the agent to fix it. The
  upgrade also approves the script in every provisioned checkout already on
  disk, and runs in whichever process gates first, so an active ticket
  pipeline starts with nothing waiting.
- **Every agent CLI in a public agent catalog, bundled.** 25 more providers bring
  the bundled count to 44: OpenClaude, Autohand Code, Ante, MiMo Code, Pi,
  Oh My Pi, Prime Agent, Qoder CN, Amp, Auggie, Kilo Code, Crush, Freebuff,
  Continue CLI (`cn`), Mistral Vibe, Rovo Dev (`acli rovodev run`), Hermes
  Agent, OpenClaw, Muse Code, DeepSeek Harness (`dsh-tui`), ZCode, jcode,
  Reasonix, Command Code and TRAE CLI. Two of the catalog's names are aliases:
  `codebuff` runs Freebuff (Codebuff shut down on 2026-12-01) and `opencode2`
  is the opencode v2 binary's second name. None of the 25 is installed on the
  dev machine; flags come from each vendor's docs, and where only the
  catalog vouches for one, docs/providers.md says so in its catalog
  table. Unconfirmed skip-permissions, prompt and resume flags were
  left out rather than guessed. They register after every earlier agent, so
  the default-agent fallback is unchanged.
- **Eleven more agent CLIs, bundled as data.** Gemini CLI, Cursor CLI
  (`cursor-agent`), Kiro CLI, Grok Build, Devin CLI, Factory Droid, Qoder,
  CodeBuddy Code, Qwen Code, Kimi Code and MiniMax Code now ship as provider
  configs (no Python): install command, sign-in command, skip-permissions
  flag, start prompt, resume and model flags. Each flag was checked against
  the CLI's own `--help` (gemini, cursor-agent, kiro-cli) or its vendor's
  docs; docs/providers.md lists how each one was verified and what is still
  missing (no captured pane patterns yet, so activity comes from pane
  movement).
- **Search past sessions, and hand one off to a new session.** Opt-in and
  off by default: once turned on (**Settings → General → Search past
  sessions**, `general.session_search`, per device and never synced; or
  Ctrl+P, type a search, then **Search past sessions**), MindFlock indexes the user and assistant turns of this
  device's Claude Code and Codex sessions, live and closed, into
  `~/.mindflock/session-search/index.sqlite3` (SQLite FTS5, a second copy of
  that text; turning search off deletes it). A background thread reads only
  what was appended since the last pass, at most 32 MiB a pass. Results
  appear as **Past session** rows in the palette, from
  `GET /api/session-search`, the `search_sessions` MCP tool and
  `mindflock search QUERY`. A result, or a Recently closed row's
  **Hand off…**, opens a dialog that reopens the session or builds a
  hand-off prompt (Short ≤ 8,000 / Full ≤ 60,000 characters: the task, what
  was done, what is open, the files it changed, with the old conversation
  quoted as history, not instructions) and starts a new session with it
  (`GET /api/session-handoff`). See docs/web-ui.md "Searching past sessions
  and handing off".
- **Guard hooks: your own scripts can refuse a create, a launch or a prompt,
  or rewrite the prompt.** Settings → Agent orchestration → Guard hooks lists
  scripts that run before a session is created, before an agent is launched
  and before a prompt is sent. A script reads one JSON document on stdin and
  answers with its exit code (0 allow, 2 deny) or JSON (`{"decision":
  "deny", "reason"}`, or `{"prompt": "…"}` to send a prompt rewritten). A
  denial reaches whoever asked (the New dialog, the send box, the CLI, an MCP
  `spawn_session`) with the hook's reason, and nothing is made or typed; a
  rewrite is sent and shown beside the original. A script that crashes or
  runs past its timeout (5 s by default) lets the action through with a
  visible warning unless you set it to fail closed. Hooks live only in
  `~/.mindflock/user_guards.json`, written by owner-only routes; never read
  from a repository, never changed by an agent tool. Each has a Test button
  and its last result (kept across a restart, the ticket pipeline's runs
  included). With no hooks nothing runs. Covers every session MindFlock
  makes (New, Copy, Reopen, every Intake start, the ticket pipeline, a
  route's in-place open, Cursor auto-adopt), every agent launch and relaunch,
  and every prompt the send box, Send now and the queue drain type; a denied
  queued prompt switches that queue off and keeps the item. MindFlock's own
  notes (a "carry on", a PR-watch result, a route's stop notes) are not
  checked
  ([extensions.md](docs/extensions.md#1b-guard-hooks-can-refuse-or-rewrite-a-prompt)).
- **Detected ports on the session row.** A session whose processes listen on a
  TCP port (a dev server the agent started) shows `:5173` on its rail row;
  click opens it, on the host name you loaded MindFlock from (or `localhost`
  for a server bound to 127.0.0.1 only). Only sessions on screen are scanned,
  in the background, every few seconds; MindFlock's own port and ports of
  other sessions are never listed. Linux only: macOS and Windows show nothing.
  `MINDFLOCK_DETECT_PORTS=0` turns it off.
- **Feature tips.** Now and then a small card beside a control names one
  feature you haven't used yet: the palette, To-do, the Needs-you sort, the
  Queue tab, the Sky, Intake, Schedule, the phone page or the shortcut sheet.
  There is at most one card, at most every 4 hours. It never shows in the
  first minute, before your first session, over a dialog or while you type. A
  tip retires once you use its feature. **Settings → General → Help → Show
  feature tips** turns them off, and it starts off if you had turned Show hints
  off. Kept in this browser only (`mf_feature_tips`, `mf_feature_tips_on`).
  See docs/web-ui.md "Feature tips".
- **New session from the palette.** Typing a sentence into the command
  palette offers **New session: <text>**, which opens New with the sentence as
  the task. It is the `Enter` default when nothing else matched.
- **Moved hints.** The bell's old Needs-you place says *Needs you moved to
  To-do* with a link, until 2027-03-08. Each such hint has a removal date that
  a test enforces. See docs/web-ui.md "Moved hints".
- **A second account feels like the first.** A CLI account's config dir no
  longer starts empty. Each time a session starts on it, and before its
  sign-in, it is set up as a view of your own CLI home. Claude accounts link
  your skills, agents, commands, rules, output styles, plugins and hooks;
  merge `settings.json` per key, with the account's own keys winning; import
  your `CLAUDE.md` in one line; copy your keybindings; and add your MCP
  servers. Codex accounts link skills, plugins, prompts and rules and copy
  `config.toml`, `AGENTS.md` and the hooks file. The login itself is never
  copied, and nothing is written into your own home. Settings → Accounts
  shows what each account shares. It now warns when an account's login is a
  copy of another's ("signing in again fixes it"), found by comparing hashes
  of the refresh tokens with no network call. A new per-account option,
  **Share conversation history** (off by default), lets `--resume` see both
  accounts' conversations. Signing a Codex account in again now runs in a
  staging folder, because `codex login` deletes the current login before the
  new one works. The old login stays until the new one exists. See
  docs/accounts.md "A second account feels like the first".
- **`mindflock serve service install | status | uninstall`.** Runs the server
  as a login service: a systemd user unit on Linux (`KillMode=process`, so a
  service restart never takes the tmux sessions down; a crash-loop brake of 5
  starts per 15 minutes; a lingering report with the exact `loginctl
  enable-linger` command, never run for you), a launchd agent on macOS.
  `install` is idempotent, prints what it wrote, and never starts a second
  server on a taken port. `status` says who really owns the running server —
  the service, another unit, the desktop app's launcher or a terminal — and
  how to restart that one. No token or pairing link in the unit or the
  journal. Not built on Windows (the desktop app starts the server there).
- **Scrollback that survives a reboot.** Each agent pane's text is saved to
  `~/.mindflock/scrollback/` when it changed (an idle pane costs nothing), and
  shown dimmed under a dated divider above the agent's new screen when the
  session comes back in a new pane. Deleted with the session.
  Settings → General → "Keep each agent's earlier output after a restart"
  (`general.save_scrollback`, default on, per device) / `MINDFLOCK_SCROLLBACK=0`.
- **Desktop: MindFlock in the tray, keeping the computer awake.** The app
  now sits in the tray (menu bar on macOS). A gold dot on its icon means a
  session needs you. The tooltip says how many, and the menu lists them
  with the bell's own reason (Question, Offline, Checks failing, Confirm
  verified, …): pick one and the window opens on it. The same count shows on
  the dock icon (macOS) or as a gold overlay on the taskbar button
  (Windows). While an agent on this computer is working, the app keeps the
  computer from sleeping (the screen can still turn off), and lets go about
  a minute after the last turn ends. By default this happens only while
  plugged in, on Windows and macOS; Linux can't tell, so there it starts
  off. Change it from the tray menu: While plugged in, Always, or Never.
- **`mindflock agent <tool>` / `mindflock guide`: MindFlock's agent tools
  from any shell.** Every MCP tool (spawn_session, send_message,
  wait_for_session, report_result, add_todo, …) now runs as a shell command
  with flags generated from its schema, so agents on CLIs without the
  MindFlock MCP (aider, opencode, cline, copilot, antigravity, …) can spawn,
  message, wait and report. Same tools, identity and scope rules as the MCP
  server; JSON result on stdout, JSON errors on stderr. `mindflock guide
  worker|orchestrator` prints the playbook. Workers started on such CLIs by
  `spawn_session`, an agent's Intake start or a route's split now get the
  report-back footer naming `mindflock agent report_result` instead of none,
  and a session started on one from the New Session dialog gets one line in
  its first prompt pointing at `mindflock guide`. Every session's environment
  now carries `MINDFLOCK_AGENT_SERVER_PORT` (its MindFlock server's port), so
  the command reaches the right server from inside a session.
- **Phone: a key bar you arrange, and the agent's own keys.** ⋯ → Keys on
  `/m` reorders and hides the soft keys and adds your own: a key combo
  (`ctrl+c`, `alt+b`, `shift+tab`, `ctrl+up`, `f5`) or a text snippet, with
  or without Enter. It is stored per browser; the default is the old bar.
  Ctrl and Alt lock when tapped twice. Above the bar, while you watch the
  agent, a row shows **Stop** with the key it sends ("Stop, sends Esc"), and
  while the agent asks, that dialog's own answers (Yes / Always / No, or the
  question's choices). The keys come from the session's provider
  (`GET /api/instances/<t>/keys`), never from a per-CLI list in the page.
  See docs/web-ui.md "Keys, the agent's keys, the reader's rows and paired
  phones".
- **Phone reader: rows instead of flat text.** Where the server has the
  structured transcript (`GET /api/instances/<t>/conversation`), the Aa
  reader shows each turn as your message, one collapsed row for its tool
  calls and edits (opening to the steps, and an edit to a compact diff), the
  agent's checklist with ticks, and its answer. It reads only what is new on
  a refresh. Without that endpoint, or before the CLI has written a
  transcript, it shows the flattened text as before.
- **Phone: a card for a repository's commands waiting for approval.** A
  session whose setup or check command waits for your approval shows the
  exact text with *Approve and run* / *Don't run*.
- **Each phone signs in on its own (off by default).** A new switch in
  Settings → Your phone. On, with sign-in on, the phone QR carries a
  one-time ticket instead of the access token: it signs in one phone, once,
  within 10 minutes, and the phone keeps a sign-in of its own. The QR
  refreshes itself before the ticket expires and after each phone pairs.
  Each phone is listed with its name and when it was last seen, and can be
  renamed or signed out alone, on the computer or from the phone's ⋯ →
  Paired phones. Old `?token=` links keep working until the token is
  rotated, and each phone that visits with one is moved onto its own
  sign-in. Only a person at a browser can make a ticket or flip the switch:
  bearer calls (MCP tools, the CLI) and relayed calls are refused. A phone's
  sign-in is never the access token: it can't be used as a bearer, in a
  `?token=` link, or to reveal the token. Off: today's behaviour, and paired
  phones are signed out until it is turned back on. The switch is per
  computer and never synced.
- **Claude sessions report limits and sign-in failures themselves.** Each
  Claude worktree's local settings now carry a `StopFailure` hook and a
  `statusLine` that chains to yours. When a turn ends on an API error, Claude's
  own `error` field (`rate_limit`, `authentication_failed`, …) is recorded and
  the session reads idle at once. Before, the marker stayed "working" until it
  aged out. A `rate_limit` makes the session read "limit" and holds its queue
  even when no banner is left on screen. A login failure is meant to read
  as the existing **Not signed in** state; the row field that carries it is
  not wired yet. `mindflock uninstall` removes the status line and the
  signal files too. Claude's `rate_limits` from the statusline (written at most every
  15 s) give the plan-usage reading for the server's login, so the OAuth usage
  endpoint is called once every 15 min instead of every minute while a
  session reports. Each account also gets its own reading, at
  `ClaudeProvider.account_usage`. Your own status line still shows, and a
  `statusLine` you set in the worktree's local settings file is left alone.
  To turn it off, set `MINDFLOCK_CLAUDE_SIGNALS=0` (both parts) or
  `MINDFLOCK_CLAUDE_STATUSLINE=0` (status line only). See docs/providers.md
  "Claude's own reports".
- **Rail: a "Needs you first" order.** ⇅ beside the filter box (or Customize
  → Session list) sorts the session list by itself: sessions that need you on
  top, then finished and being checked, working, idle, and offline or
  sleeping — your drag order inside each group, an orchestrator and its
  workers kept together. It stays calm: at most one move every 3 s, nothing
  moves while the pointer is over the list, a row is dragged or keyboard
  focused, and a row you just answered keeps its place for 30 s. Alt+N and
  `Ctrl+K N` follow the order on screen. Manual stays the default; panes, the
  grid and the Sky never reorder.
- **Disk cleanup explains itself.** Each worktree in Settings → Disk cleanup
  now says which gitignored files exist only in it (a hand-written `.env`,
  local config), `.env` first, and every removal (automatic, Remove safe, a
  row's Remove, the ticket re-run reclaim) copies them to the kept-work
  folder first; a worktree whose files can't be saved is kept, with the
  reason. Reasons also come as closed codes (`blockers`, `reasons`).
  **Ignore** hides a row and keeps it from being collected until it actually
  changes (keyed by a fingerprint of its state), then it comes back. The
  merged-ness test and your cleanup mode are unchanged.
- **Keep the machine awake while agents work** (`general.keep_awake`: off |
  auto | on, default off). A sleep lock (systemd-inhibit on Linux, caffeinate
  on macOS) that is released when the server dies, even killed. WSL: the
  Windows host decides sleep, so it does nothing there — use the desktop app's
  keep-awake. Settings → General → "Keep this computer awake while agents
  work" shows whether the lock is held, or why it can't be here
  (`GET /api/server/keep-awake`).
- **Setup scripts written for other tools run unchanged**: `setup_commands`
  and `check_command` now also get `CONDUCTOR_ROOT_PATH`,
  `CONDUCTOR_WORKSPACE_PATH`, `CONDUCTOR_WORKSPACE_NAME` and
  `GHOSTX_ROOT_PATH`, beside MindFlock's own `MINDFLOCK_ROOT_PATH`,
  `MINDFLOCK_WORKTREE_PATH` and `MINDFLOCK_WORKSPACE_NAME`.
- **Rolling backups of `state.json`.** Hourly copies, five kept, in
  `~/.mindflock/backups/`; a `state.json` that doesn't parse at boot is
  quarantined and the newest good backup restored, with a needs-you to-do.
- **`.mindflock.toml` `secrets = [...]`**: the environment variable names a
  project needs (never values). A name set nowhere the session sees it is
  reported at session start.
- **Provider TOML: more launch-line shapes.** `[launch] prompt_subcommand`
  puts words right after the executable on the launch that carries the
  prompt (Hermes starts on a task as `hermes chat … --query=<task>`).
  `{session}` and `{worktree}` in a `[launch] env` value are filled per
  session (jcode now gets its own `JCODE_RUNTIME_DIR` per session, so
  sessions no longer share one daemon). Absent, launch lines are
  byte-identical to before.
- **Resume by id for TOML agents.** `[launch] session_id_flag` names a new
  session's id at launch, and the launch command records it as it runs, so
  `resume_id_flag` resumes that session's own conversation after a crash
  instead of the newest one in the folder. gemini, qwen, grok, openclaude,
  pi, omp, qoder, qoder-cn and codebuddy are named this way. For a CLI
  without such a flag, `[launch] session_glob` (with `session_id_pattern`)
  reads the id back from the newest session file written since the launch
  that no other window claimed: reasonix and auggie (auggie also resumes by
  id now, with `--session <id>`). The 22 others keep the bulk `--continue`;
  docs/providers.md says why for each. Not used by the provisioned launcher.
- **Provider TOML: launch env, model flag, `--` separator, updater
  switches.** New optional `[launch]` keys: `env` (variables set for every
  launch), `skip_perms_env` (the env form of the skip-permissions flag),
  `model_args` (`["--model", "{model}"]`, applied when a session names a
  model), `prompt_separator` (`--` before the prompt), and `no_update_args` /
  `no_update_env` (keep a CLI's "Update now?" screen off the first Enter).
  Absent, every launch command is byte-identical to before. The env form of
  skip-permissions applies in provisioned workspaces too.
- **A custom agent named like a bundled one stays yours.** A user TOML that
  overrides a bundled provider (say a `gemini.toml` written before gemini
  shipped) is listed as custom in Settings → Custom agents, can be edited,
  and deleting it brings the bundled config back.
- **`GET /api/instances/{title}/conversation`: the transcript as typed
  blocks.** User and assistant text, tool calls with a one-line summary and
  their results, edits with diff hunks, the agent's checklist and attached
  images, each with its byte offset so a reader can poll for only what is
  new (Claude Code and Codex). The existing text transcript is unchanged.
  Shape in docs/web-api.md "Structured transcript".
- A worktree folder name is never reused, even if the clock steps back
  (agent CLIs key their history by folder).
- **Review notes on the Diff tab.** Leave notes on a line, a range of lines
  or a whole file while reading a session's diff (the + beside a line, Shift
  for a range, ✎ Note on a file; all of it by keyboard too), then **Send N
  notes** gives them to the agent as one message through its prompt queue, so
  they arrive between turns. The message has a fixed format: per note `File:`,
  `Line:` / `Lines:` / `Scope: whole file`, the quoted code and `Comment:` as
  a JSON string. Notes are kept per session; sent ones stay dimmed and can be
  sent again or deleted, and a note whose code changed is shown as outdated
  with its original code, never moved to another line. The Diff tab shows a
  count of unsent notes. Agents can pull them too: the new MCP tool
  `list_review_notes` (51 tools now) returns the unsent notes in the same
  format, and with `take` marks them received, so "I left notes on the diff"
  is enough. Routes under `/api/instances/{title}/review-notes`
  (docs/web-api.md).
- **MindFlock no longer claims what it can't prove.** A send now checks that
  its text showed in the agent's input box before pressing Enter (100 ms
  polls, 5 s at most). When it never shows, Enter is still pressed but the
  send is marked **unconfirmed** and never retried by itself: the Queue tab
  says so with one button, **Check the session**, and Send / Send now toast
  it. The plain-session queue also waits for a provider's `ready_pattern`
  (aider, …) before sending, up to 60 s. Two idle readings got honest names
  with their own glyph shape in the rail and grid header: **■ Stopped by
  you** (you pressed Esc / Ctrl+C while it worked; neutral) and **◌ Can't
  confirm it finished** (idle, but not from the CLI's own turn-end report, or
  the session couldn't be read). See docs/web-ui.md "Honest end states".
- **Schedules: Check first, and spread.** A template's or saved route's
  schedule can run a one-line command before each scheduled run, in its
  folder: exit 0 starts it, anything else skips that run, visibly (the
  history and the card say "its precheck said no" with the command's last
  line; the bell is told). Run now never checks. **Spread** starts a run up
  to 5 minutes after its time, the same offset every run, so schedules set
  for the same minute don't launch together; the card says *starting now*
  meanwhile. Both sit under the time in the schedule editor and are the
  person's: `save_flight_plan` refuses an agent's precheck and keeps yours,
  and on Linux the HTTP saves refuse one from an agent's process too (403
  `precheck_person_only`). See docs/flights.md.
- **A refused automatic restore raises one To-do.** When the restore after a
  restart is refused (too many starts waiting for memory), the held session
  also gets one To-do naming it and its resume command — a second refusal
  updates the same item — and starting it checks the item off.
- **A message send has three outcomes, like a prompt.** A message typed into
  an agent whose text was never seen landing in its input box is now
  `unconfirmed` (`delivery: "unconfirmed"` for `delivery: "now"`, and
  `unconfirmed: true` on the stored message) rather than plainly delivered.
  It is never typed again; check the session before resending.
- **Agent refusals name the next step.** The MCP tools' refusals now say
  what to do instead — the live-children cap says to close finished workers
  with `kill_session`, an empty `to="children"` says to spawn first, a tool
  aimed at yourself says to `report_result`, and so on.
- **Typed mail and safe retries for agents.** `send_message` takes a `type`:
  `status` is stored and never typed (it never starts a turn), `question`
  stays open until answered and always carries a reply hint, `handoff` says
  the work is theirs now; a bare status to a session waiting on your answer
  is refused ("reply to it instead"). `send_message`, `spawn_session` and
  `ship_session` take a `request_id`: a retry with the same id returns the
  first answer (`replayed: true`) instead of sending, spawning or shipping
  twice. A long message's pointer now names `mindflock agent check_inbox`
  for agents whose CLI has no MindFlock MCP. See docs/mcp.md.
- **Spawn intent.** Every queued start records who asked: a person, or a
  system start (automatic restore, schedule, route, pipeline, worker, queue).
  A person's start is never queued or refused by the memory gate (it may
  warn). A start the queue refuses is listed (`GET /api/launch-gate`
  `refused`), and a refused automatic restore holds the session offline with
  its resume command (`held_resume`) instead of only a log line. See
  docs/session-engine.md "Spawn intent: who asked".
- **Phone pushes stay quiet while you're looking.** Each app window reports
  whether it is visible, focused and on which session; the ntfy push skips a
  session someone is viewing, and while you are active at the desktop it
  holds a question until the desktop goes idle (other pushes are left to the
  desktop). Pushes about one session in a 10-minute burst replace each other
  (ntfy `sequence_id`), and a question's push is cleared from the phone once
  it is answered anywhere. Two switches, both on by default, under Settings →
  Notifications → Phone alerts. When MindFlock can't tell, it notifies.

### Changed

- **Continuation prompts are attributed and safe to send twice.** The
  usage-limit resume (was `continue`), the restart resume after a crash and
  the model-downshift resume now
  start `[MindFlock note: sent automatically by MindFlock, not typed by the
  person]` and ask the agent to check whether its most recent action
  completed, not repeat it, then carry on.

### Fixed

- **A TOML agent's `[launch] args` reach provisioned workspaces.** They were
  on a plain session's launch line but missing from `.mindflock_launch.sh`,
  so an ingested ticket's session ran without them.
- **A typed first prompt waits for the input box and is not left
  unsent.** For a CLI that takes no prompt at launch, the prompt queue now
  types the first prompt only once the CLI's `ready_pattern` shows (at most
  60 s after launch). If the task is still sitting in the input box 2 s
  after its Enter and the screen has not moved, Enter is pressed once more.
- **A ticket's first prompt reaches aider, opencode and cline whole.**
  Checked against the real CLIs (aider 0.86.2, opencode 1.17.15, cline
  3.0.76, a mock model): aider was typed into while still loading and sent
  each line of the ticket as a separate turn; opencode's "Update now?"
  dialog took the Enter as yes and the ticket was lost; cline's first-run
  promo swallowed it. opencode now takes the prompt as `--prompt=` with its
  updater dialog off (`OPENCODE_DISABLE_AUTOUPDATE=true`), cline as
  `cline -i -- "…"`, and aider's is typed only once its `>` input line shows
  — new optional `[launch] ready_pattern` key, a `grep -E` regex any typed-in
  CLI can declare (a pattern that never shows still types the prompt after
  15 quiet seconds).
- **codex and aider start without their update prompts.** An npm-installed
  codex opened "Update now" preselected, where a typed Enter installs; aider
  under `--yes-always` opened a browser at its release notes on each new
  version (and would self-upgrade on "Run pip install?"). They now launch
  with `-c check_for_update_on_startup=false` and `--no-check-update
  --no-show-release-notes`. opencode resumes a recorded session by id
  (`--session <id>`).
- `spawn_session` with a `model` no longer warns "no known model flag" for
  an agent whose config declares one (`[launch] model_args`).
- The new agents read by their product names (Gemini CLI, Grok Build, Kimi
  Code…) in agent cards, the guard pill, the first-run wizard and the web UI.

### Documentation

- **A short README, and the long one kept in docs/reference/.** The README is
  now the pitch, the download buttons, a get-started block and one tile per
  capability (ticket queue → PR queue first), each with a link (231 lines,
  from 1,042). Every other section moved word for word to
  `docs/reference/` (overview, install, usage, privacy, results, comparison);
  `docs/reference/index.md` says where each went.
- **New pages:** `docs/first-session.md` (a ten-minute first session with the
  exact commands and what you should see), `docs/coming-from.md` (Conductor
  and Claude Squad: how the concepts map, and opening an existing
  worktree in place with **This folder directly**), and `docs/ui-rules.md`
  (rules and a review rubric for UI changes).
- **JSON Schemas** for a provider TOML and an extension manifest in
  `docs/schemas/`, generated from the parsers by `scripts/gen_schemas.py`; a
  test fails when a committed schema no longer matches the code.
- **A local docs site and `docs/llms.txt`.** `scripts/build_docs_site.py`
  (standard library only) builds the docs as plain HTML under
  `build/docs-site/` (not committed; light and dark follow the system, no
  scripts) with each page's raw Markdown beside it, and writes
  `docs/llms.txt`, an index of every page for coding agents, which a test
  keeps in step.
- **The counts the docs state are computed.** 44 bundled agent CLIs (8 with
  their screens read; none of the other 36 run in a live session yet) and 51
  MCP tools, in the README, AGENTS.md and docs; `tests/unit/test_docs_counts.py`
  computes each from the code and fails when a page says another number. The
  docs-site test now fails on any broken internal link or heading anchor on
  any page; the six that were broken (in docs/web-api.md and
  docs/peer-link.md) are fixed. `docs/coming-from.md` now lists the
  `CONDUCTOR_*` variables setup commands get, and says a repository's own
  commands wait for your approval the first time.

## [0.15.7] - 2026-12-10

### Added

- **Phone: your sessions by device, first.** When sessions run on more than
  one device, the phone's Home starts with a strip: All, This device, then
  each other device by name, with its session count and a dot when something
  on it needs you. Tap a device to see only its sessions; All shows every
  device again. The pick is remembered on that phone.

## [0.15.6] - 2026-12-09

## [0.15.6] - 2026-12-09

### Changed

- **To-do: details read like a markdown page.** A to-do's details, and the
  agent's answers in its chat, now render headings, numbered and bulleted
  lists, task boxes, quotes, bold, italic, inline code and `[text](url)`
  links (bare URLs link too) — clickable, opening in a new window. In the
  To-do dialog's right pane they sit in a framed reading area at a larger
  size with no inner scroll box. The to-do's own text shows its inline code
  and links in the list and the pane title. snake_case names and `2*3*4`
  stay as typed.

## [0.15.5] - 2026-12-09

## [0.15.5] - 2026-12-09

### Changed

- **To-do: a to-do opens on the right.** In the To-do dialog a click on one
  of your to-dos picks it and shows it in the right-hand pane — details, Have
  an agent check, the chat, priority, due date and link — instead of opening
  it in place in the narrow list. With nothing blocked and nothing to check,
  your first to-do opens there, so the pane is no longer an empty half of the
  dialog. The pinned grid pane keeps opening rows in place.

## [0.15.4] - 2026-12-08

## [0.15.4] - 2026-12-08

### Added

- **To-do in the top bar.** A **To-do** item sits right after Intake —
  Intake is work coming in, To-do is work coming back to you. Its red count is
  agents blocked on you, its purple count is work ready to check plus to-dos
  that need you. It opens a dialog (Alt+T, palette "To-do…") with four groups:
  **Blocking an agent** (questions, approvals, Wait for me stops, halted routes
  and plans — each answered right in the row), **Ready to check**, **Your
  list** and **Watching** (follow-ups). **Pin as pane** keeps the old grid
  pane instead. docs/vision/todo.md, docs/web-ui.md "To-do".
- **Ready to check: check cards.** Finished agent work with commits that
  haven't shipped gets a card: branch, diff, PR, what the agent says it did,
  and the proof behind each claim — or "no proof — claim only". The agent's
  **Check it yourself** steps have Works / Doesn't; the verdict bar has **Looks
  good** (carries the work as far as the session's Fast-track says, else marks
  it reviewed), **Send back…** (your note and the failed checks go to the
  agent) and **Have an agent check all** (a second agent re-checks every claim
  on a clean checkout). A session working directly on its base branch gets no
  card. The phone page has the same group. API `GET /api/todo/review` and its
  step / verdict / check actions, event `todo.review`, push rule *Work ready to
  check* (off by default).
- **Agents back their claims.** `report_result` takes `claims` (each with its
  evidence) and `how_to_check`; from a top-level session it files that
  session's check card instead of failing with "no parent". `add_todo` takes
  `steps`, `branch` and `pr_url`. The MindFlock MCP instructions ask agents to
  back every claim with evidence and to write how to check what only a person
  can.

### Changed

- **The bell is a feed.** What waits on you moved to To-do's Blocking group;
  the bell keeps the history of what happened, its badge counts unread rows,
  and one line says how many things wait on you, opening To-do.
- **No duplicate to-dos.** The server no longer copies Verify steps, Wait for
  me stops and team-run escalations into the To-do list (the Blocking group
  shows the real thing); old copies close by themselves and stay in History.
  Follow-up mirrors no longer count on the badge or the phone.
  `/api/todo/badge` adds `needs_you`, `open` and `ready`.

## [0.15.3] - 2026-12-08

### Added

- **To-do: Have an agent check.** Many to-dos are things an agent can do
  itself, so every open row in the To-do window has a one-click button (and
  **Have agents check N** for a selection) that hands the to-do to an agent:
  the session that added it when it is open and running (a MindFlock note,
  worded as an instruction), otherwise a new `check-<words>` session with a
  self-contained task, in the folder the to-do's session worked in — or one
  you pick inline when none is known (to-dos for one folder share a session).
  The row shows **Agent checking** while it works; the agent reports with
  `update_todo(answer=…)` and the report lands in the to-do's conversation,
  with a push (*An agent checks a to-do for you*). Verified done, it checks the
  to-do off (**Agent checked**); something only you can do (a login, a device
  test, a decision) comes back as **Agent: needs you** with exactly what is
  left. The agent is told not to merge, deploy, push, pay or delete because a
  to-do says so unless the to-do is exactly that step. API: `POST
  /api/todo/items/{id}/check`, `POST /api/todo/check`, the item's `check`
  field, the `todo.checked` event.

## [0.15.2] - 2026-12-08

### Added

- **Delete a scheduled saved route from Schedule.** A saved route on a timer
  now has **Delete** on its Schedule card, behind the same inline confirm row
  templates use (*Delete “…”? Its schedule goes with it.*). Built-in routes
  have none — the server only resets them; Pause or Stop schedule stops them.
  docs/web-ui.md "Schedule".

## [0.15.1] - 2026-12-07

### Added

- **Ask the agent about a to-do.** Each to-do an agent added has a chat
  button: ask what exactly it needs ("which account?", "what should I
  see?") and the question goes to the session that added it. The agent
  answers with `update_todo(answer=…)` and can rewrite the to-do's text or
  details in the same call; the answer shows under your question, with a push
  (*An agent answers your to-do question*). An answer left only in the
  agent's terminal is picked up from its transcript when its turn ends.
  The thread stays on the to-do.
  A closed session is offered **Reopen & ask** (from Recently closed); one
  whose folder is gone, or on another device, says so plainly. docs/web-ui.md
  "To-do".

## [0.15.0] - 2026-12-07

### Added

- **Follow-ups, in the To-do window.** Say what you made and what you want to
  find out, and when: MindFlock checks then (an agent investigates, a command
  runs, or it reminds you), records a verdict, and puts what needs your call in
  **Needs you**. They share the To-do window and its bar: follow-up cards lead
  Needs you, the ones being watched sit under the to-dos, closed ones under
  History, and **Follow up…** adds one. docs/followups.md.
- **Select several rows in the To-do window and delete them at once.**
  Shift+click selects a range, Ctrl/Cmd+click one more, Ctrl+A all shown; the
  bar at the bottom deletes them (or marks the to-dos done), with Undo for 6 s.

### Changed

- **The phone page opens on your whole flock.** `/m` now starts on a Home of
  every session, grouped as Needs you, To-do, Working and Quiet. Each card
  shows its question or route stop and a pill that acts on it:
  - **Answer** opens the question, so a permission is two taps from Home.
  - **Done?**, **Retry?** and **Fix** open the session's ⋯.
  - The To-do items tick off right there.
  - Quiet sessions that changed since you last opened them say **New since you
    looked**.

  A tap opens one session's screen. It has ‹ back (with how many others need
  you), one next git step (*Commit 3 files* / *Push* / *Open PR* / *Merge*),
  ⋯, and **Chat · Live · Shell · Diff**. Chat, the rendered conversation, is
  the default tab. The phone's back or a swipe in from the left edge goes
  Home. What you type goes only to the session on screen, and Home's box
  starts a new one. `?layout=classic`, or ⋯ → *Classic layout*, brings back
  the old page.

### Fixed

- **A route's judge stop no longer halts under the agent's answer.** Claude
  Code now files a pasted prompt inside a `<pasted_content>` tag, and
  MindFlock types every multi-line prompt as a paste, so the transcript
  reader took the judge's question for tag noise and stopped with "the agent
  gave no ANSWER: line". The pinned-prompt line dropped pasted prompts the
  same way.
- **Delete or Ctrl+W inside an extension's window** (the To-do window,
  Database, …) no longer closes the session that was last focused.

## [0.14.45] - 2026-12-06

### Changed

- **Type while you read on the phone.** `/m`'s full-screen reader (**Aa**)
  now keeps the compose box under it (📎, Send, 🎙): answer the session
  without leaving the page; Send takes it down to the newest line and the
  reply comes in below. The key bar stays with the terminal (**Done**).

## [0.14.44] - 2026-12-06

### Added

- **Read a session full screen on the phone.** **Aa** at the top right of
  `/m`'s terminal opens the session's whole text as a page: the agent's
  conversation as *You* / *Claude* turns with light markdown (headings,
  lists, `code`, code blocks and tables that scroll sideways), or on the
  Terminal tab its scrollback wrapped to the screen. **A−** / **A+** pick the
  size (remembered), it scrolls natively, follows new output while you are
  at the bottom (**↓ Latest** when you are not), and **Done**, Back or Esc
  closes it. It reads `GET /api/instances/<title>/history`, the desktop
  History overlay's source.
- **Download Shared files on the phone.** Each row of `/m`'s Shared files
  sheet has **Download**: the file goes to the phone's own save / Files
  sheet. Another device's item is brought to this computer first (as the
  desktop's Download does); one that looks like a secret asks once, on the
  button (**Download anyway**).

### Changed

- **The phone's voice ⚙ no longer takes a row.** With voice on, the ⚙ sits
  last on the soft-key bar, and the voice strip shows only while it has
  something to say (*Listening…*, Cancel, Stop talking, an error) — voice on
  and quiet gives the terminal its rows back. The soft keys fit a 375 px
  phone without scrolling sideways.

### Removed

- **The phone's update banner.** `/m` no longer offers **Update** /
  **Update all**; Settings → Your devices on a computer still does.

## [0.14.43] - 2026-12-04

### Fixed

- **A new install or engine update answered every page with "Internal Server Error".** A library MindFlock's server uses (opentelemetry-api 1.46.0, released 2026-12-04) broke the web framework it runs on, so a fresh install had no working page at all. MindFlock now stays on the last working version. If you saw this, update MindFlock again (or reinstall the engine) to pick up the fix.
- **The desktop app no longer gets stuck on a bare "Internal Server Error" page.** When MindFlock's server answers with an error instead of the app (in the main window or in a session you popped out into its own window), you now see a MindFlock page that says the server answered with an error, shows the error code and what the server said, and has a **Retry** button. It tells you where the full error is: the server log (named on the page), and Settings → System logs once MindFlock opens. The window keeps checking in the background, without reloading over and over, and opens by itself as soon as the server answers properly again. The window's – □ ✕ keep working on that page.

## [0.14.42] - 2026-12-04

### Added

- **"Writing…" for a prompt you started and didn't send.** If you type into a session's agent prompt box, don't press Enter, and go to another session, after 5 seconds its status pill (in the sidebar, the pane header and the phone page) reads **Writing…** instead of **Idle**, so a half-written prompt isn't forgotten. It goes back to normal as soon as you send the text or clear it. The session you are in keeps its usual pill, and Working, a question or a usage limit still show over it. Works with Claude Code; other agents keep showing Idle.

## [0.14.41] - 2026-12-03

### Added

- **Copy a quote from Claude Code in one click.** When Claude puts text in a quote block (the rows with a bar in front), click the bar to copy the whole quote as plain paragraphs, ready to paste into an email or a ticket: no bars, no line breaks in the middle of sentences. Hovering the bar shows a pointer. If the quote runs off the top of the pane, the whole quote is copied from the conversation; when that isn't available, you get the part on screen and the toast says so. Dragging over a quote now copies it cleanly too, where it used to keep the bars and every line break.

## [0.14.40] - 2026-12-03

### Fixed

- **The ⋯ menu in Shared files was cut off.** On the first rows it opened upward into the list, so its top items (Download, Copy path…) were hidden behind the filters. It now opens below the ⋯ (or above it when there is no room) and is always fully on screen.

## [0.14.39] - 2026-12-01

### Changed

- **A worker whose work is pushed or in a PR now closes, and its parent session carries the PR.** Finished workers already closed themselves once their work was merged, but one whose branch was pushed and PR'd stayed open in the sidebar the whole time the PR waited for review (sometimes days), looking like live work. Now a worker that reported done (or failed), sits idle past the grace window, and has a clean folder whose last commit is pushed (or is the head of its open PR) closes the same way: agent stopped, folder and branch kept, reopenable from Recently closed, its summary still in the parent's Thread, the toast with Undo. Its parent session handles the rest — CI, review comments, the merge. It still stays open when it has commits that are not pushed, uncommitted changes, never reported (a push alone is not "done"), its parent is mid-turn, or its parent is gone (then it shows "parent closed — review or close", since nobody else would carry the PR). An agent that reaches for a worker that closed this way is told to bring it back with `mindflock reopen <name>`.
  - **You still hear when its PR merges.** The "PR merged or closed" notice used to come only from an open session, so it would have gone quiet once the worker closed. MindFlock now keeps checking a closed worker's PR (every 5 minutes, for up to 14 days) and sends the same notice, naming the worker.
  - **A worker still watching its PR stays open.** One that armed a `/loop` or `/steward` wakeup or a cron job looks idle between ticks, so it would have closed and its watch with it. MindFlock now reads the worker's own conversation to see a timer is still armed and leaves it open. (A worker running a background command or a Monitor already stayed open.)
- **New: name the project and Start goes; otherwise the agent picks the folder.** Page 1 of the New dialog is now just *What do you want to work on?*, **Set it up myself** and **Start**. The *Runs in [folder ▾] · on a new branch* line is gone (it read as where the session runs, which is its own worktree on a new branch, and the agent-pick button ignored it anyway), and so is the separate **Let the agent pick the folder…** button. When your sentence names exactly one project you have worked in ("fix the login bug in acme-api"), **Start** (and Enter) begins it right away in that repo on a new branch, with no wait for a model and a note saying where it started. Otherwise Start has your agent read the sentence and pick the folder, name and options, and the form opens for you to check them; nothing starts until you press Start there. A folder with no git repo, or an agent that isn't ready, also opens the form first. To pick the folder yourself, use **Set it up myself**. When the agent doesn't answer, the one way on is **Set it up myself** (the form, with your sentence as the task), never a start in a folder you weren't shown. The phone's first button now reads **Start** too, and the New tour points at Start and Set it up myself instead of the folder.

## [0.14.38] - 2026-11-30

### Added

- **Pick a model when you start a session.** The New dialog's form and the phone's review screen have a **Model** choice for the agent that will run: Fable, Opus, Sonnet or Haiku for Claude. It starts on **Default**, which sends nothing, so the agent uses whatever it normally uses; a pick never carries over to the next session or to another agent. The choices come from each agent's own list (`models` in `GET /api/providers` and `/api/providers/manage`), so an agent with none shows no picker. With an OpenRouter or API-key account picked, that account's own Model field is the only one shown.
- **New folder on the phone.** The phone's folder list has a **New folder…** row: type a name and pick where it goes, from your home folder and the folders around the suggested ones (on the device the session will run on). The review then asks you to tick **Create the folder …** as for any new folder, and Start makes it with a git repo inside.
- **Workers on every prompt, on your other devices' sessions.** The Workers… picker, the ⋯ menu, Alt+Shift+G and the palette now turn Flock mode on or off for a session that lives on another of your devices too. The switch goes to that device, which sets its own flag, and the row shows its answer on the next refresh. A peer's shared session still can't be switched from here. There is no device-wide "workers on" setting to change: the switch is per session.
- **The memory and usage of the device you're looking at.** Click a session on another of your devices and the sidebar's Memory and Usage rows show that device's numbers, named for it ("ML-Rig · Memory 14 / 64 GB", its Claude plan usage). Click one of this machine's sessions and they are this machine's again. A device that can't answer, or runs a MindFlock too old to share them, reads "can't read memory" / "can't read usage" instead of borrowing this machine's numbers. Its processes' command lines are not sent across.

### Fixed

- **A new folder the agent proposed could not be started from the phone.** When "Let the agent pick the folder…" suggested a folder that doesn't exist yet, ticking **Create the folder** and pressing Start failed with "No folder at …": the phone never told the server to create it. It does now, and only once that box is ticked.

## [0.14.37] - 2026-11-27

### Added

- **Pop-out windows: any session on its own screen.** Drag a pane's header (or a session's rail row) out of the MindFlock window and let go: the session opens in a window of its own there, like a tab dragged out of a browser, ready to move to another screen. It is also in the session's ⋯ menu, its right-click menu and the palette as **Move to new window**.
  - **In the new window:** the session's whole pane (every tab, its terminals and queue) under a slim bar with its name, its state and **Back to main window**. It follows the main window's theme. Ctrl/Cmd+W there takes it back; it never ends the session.
  - **Back:** that button, closing the window, or dragging its handle onto the main grid. It returns to the very spot it left.
  - **In the main window while it is out:** it takes no grid slot, its row shows ⧉, and selecting it (its row, the palette, a notification) brings its window forward. Its Sky card offers **Show** instead of a second terminal. Notifications still come from the main window only.
  - **Desktop app:** pop-outs reopen where they were at the next launch. Each pop-out's own minimize, maximize and close buttons act on that window. In a browser, a popup blocker may refuse the window after a drag; a toast then offers **Open in new window**.

### Changed

- **Out of Fable: new sessions start on Opus.** When a session runs out of one model, MindFlock already switched that session to the next one down. Now it also remembers the model is used up until its reset. Until then, every new session, worker, route step, wake from sleep and restart on that account starts on Opus, without first hitting the limit. A session or account that picked its own model keeps it, and local models are never touched. After the reset, sessions start on Fable again.

### Fixed

- **An agent pane stuck 2,048 rows tall.** To make Ctrl+F instant, MindFlock indexes an idle pane in the background by making its window very tall for a moment. If you typed into the pane at the wrong moment, or the server restarted mid-index, the window stayed that tall: the Agent tab then showed a mostly blank pane with the conversation squeezed at the bottom, flickering as the agent redrew, with `[0,2017]` in the tmux status bar. The window is now always put back, and a pane already stuck is fixed when you open it or when the server starts.
- **A session that only talks about a model limit is no longer switched.** An agent reply that quoted "You've hit your Fable limit", or a command that printed it, read as the real notice, so MindFlock switched an idle session to Opus and told it to carry on. Only Claude Code's own notice counts now: the "⎿  You've hit your …" line.
- **The reset date in "resets Nov 30, 1am" is read.** Claude Code's current limit notice puts a comma before the time. The notice was still recognized, but its reset time came back unknown, so the "used up until…" toast left out the date.

## [0.14.36] - 2026-11-25

### Changed

- **One set of shapes and button sizes.** A ux-sweep of the app counted 11
  corner radii, 44 paddings and 29 heights across its buttons. Corners now
  come from six radius tokens and buttons from four sizes (20, 24, 28 and
  32px tall), each a padding with a height, in `styles/tokens.css` (and
  copied into the phone page's `mobile.css`). Buttons share one line height,
  so the same button is the same height on Mac, Windows and Linux; a button
  with no size of its own takes 13px rather than the browser's 13.33px; and
  rows that sat side by side at two heights (the sidebar's View row, a pane
  header's tabs and actions) now match. Most buttons now sit on one of the
  four heights (673 of 895 measured, up from 346); the rest are other kinds
  of control: menu rows, chips, links and the phone keys.

## [0.14.35] - 2026-11-25

### Fixed

- **Buttons use the app's font.** Browsers give buttons and fields their own
  font (Arial) unless told otherwise, so most of the app's buttons (126 of
  168 on the main screen) rendered in Arial beside text in the app font.
  They now all take the app font.
- **Icon buttons say what they do.** The ❯ that expands a pane's pinned
  prompt, the bell's ⚙ and the ↗ that opens a session's pane were read by
  screen readers (and agents) as "❯", "⚙" and "↗"; they now carry their names.
  On the phone page, the arrow and Enter keys above the keyboard are named
  too.
- **Phone page sheets close with Escape.** The Sessions, session actions,
  Recently closed and question sheets ignored Escape (an iPad keyboard, a
  screen reader's dismiss gesture) and did not say they were modal; Escape
  now closes the topmost one like tapping its backdrop, and the Sessions
  sheet has a Done button like Recently closed.
- **Tiny controls are easier to hit.** Customize and Help in the sidebar
  footer (11px tall), the version link in the top bar, the fold-workers
  toggle and the prompt ❯ get a 24px hit area; nothing moves.
- **One spelling for Settings:** the top bar's button is "Open Settings",
  like the palette and the help.

## [0.14.34] - 2026-11-25

### Added

- **Favorite sessions.** For the work you keep coming back to: a session's
  ⋯ menu → **Add to favorites** stars it (★ before its name), and a new
  **★ Favorites** link beside Recently closed lists every favorite, open or
  closed. An open one is a click away; a closed one reopens with the same
  folder, branch and conversation, so you keep using the same session
  instead of starting a new one each time. A favorite never closes by
  itself, and a rename keeps its star.

## [0.14.33] - 2026-11-25

### Fixed

- **Finished workers that were put to sleep close too.** A worker whose
  agent had been put to sleep to save memory has no terminal session left,
  and asking tmux who was attached to it got an error that MindFlock read as
  "someone might be": every such worker stayed open as "open in a terminal"
  forever, even with nobody looking. tmux saying the session (or its server)
  does not exist now counts as nobody attached; any other error still holds
  it.

## [0.14.32] - 2026-11-25

### Added

- **A session that runs out of one model switches to the next and carries
  on.** A plan can run out of one model while it still has room overall:
  Claude Code then answers every prompt with "You've hit your individual
  spend limit · … · your Fable limit resets Nov 30", and the session's
  queue, route and orchestrator all stop there until that date. MindFlock
  now spots that notice (the newest thing on the screen, naming a model),
  types `/model opus` (the next model down: Fable → Opus → Sonnet → Haiku),
  tells the agent to carry on with the request that bounced, and shows a
  toast: *“api” switched from Fable to Opus: Fable is used up until Nov 30
  at 11pm*. An account-wide limit (no model named) is still waited out as
  before. Claude Code saves a `/model` choice as your default for new
  sessions; MindFlock puts your own default back, so new sessions still
  start on your usual model. Settings → Agent orchestration → *Switch to the
  next model when one runs out* (on by default); a TOML provider opts in
  with `[usage] model_ladder` and `model_switch`.

### Fixed

- **Finished sub-sessions close even when their parent works in another
  repo.** An orchestrator sitting in one checkout (say the MindFlock repo)
  that spawned workers into a second repo and merged them there left every
  worker open: the sweep looked for the workers' commits in the
  orchestrator's own checkout, never found them, and kept each one as
  "unmerged commits". It now also counts a worker as merged when its commits
  are in its own repository's main checkout.
- **A worker that never called `report_result` closes once its work is
  merged.** One that stopped short of reporting, or whose parent finished
  the job for it, sat open forever as "has not reported". It now closes like
  a reported one when it has commits of its own and all of them are merged
  (still after the grace window, while nobody has it open, and not while its
  parent is mid-turn). An unreported worker with no commits stays open.

## [0.14.31] - 2026-11-24

### Changed

- **Agents offer to report a MindFlock problem — and ask first.** When a
  MindFlock tool call fails because of a MindFlock fault (a crash inside the
  tool, or a server error), the error the agent sees now ends with one line
  asking it to tell you and offer to draft a report; it says so at most once
  per session per kind of failure, and never for an ordinary refusal. The
  `report_issue` tool's description now names the moments to offer (a tool
  or screen not doing what its docs say, a server error, you complaining
  about MindFlock, a workaround for a MindFlock limitation, an idea for
  MindFlock) and tells the agent to offer in one line and draft only once
  you say yes, so no draft — and no toast — arrives unasked.

### Fixed

- **Renaming a session keeps you on it.** The rail row, the grid pane and the
  Sky line are keyed by the session's name, so a rename rebuilt them and the
  keyboard fell to the page: the session stayed selected, but arrows, Delete
  and typing no longer reached it. The keyboard now lands back on the
  renamed session, on the same kind of element it was on: the rail row after
  F2, the Sky line after renaming from its bar, and the terminal after the
  Rename dialog. It is left alone if you have clicked elsewhere meanwhile.
  Enter or Escape in the rail's rename box also returns to the row now, even
  when the name did not change.

## [0.14.30] - 2026-11-24

### Added

- **Ask how something works.** **? Help** at the foot of the sidebar has a
  new first row, **Ask how something works…** (also in the palette): a small
  box beside the sidebar's foot where you ask how MindFlock works — "how do I
  schedule a template?", "where do I change the theme?" — and get a short
  answer from MindFlock's own docs, the section it came from (one click shows
  the passage), and up to three **Show me** buttons. Show me opens what the
  place needs (Settings on the right screen, a dialog, the sidebar) and rings
  it the way the tours do; a "where is…" question shows its place at once.
  The answer is worded by the same quick Claude Haiku call voice help makes,
  through your own Claude sign-in; without it you get the docs' own words.
  When the docs don't cover a question it says so and offers **Send
  feedback…** instead of guessing. Not for a guest link. API: `POST
  /api/help/ask`.

### Changed

- **A one-step coach mark drops its "1 of 1", dots and Back.** Only a Show me
  pointer has one step; the tours are unchanged.

## [0.14.29] - 2026-11-23

### Changed

- **Shared files is a row of the sidebar, not a ⋯ menu item.** It sits with
  the other tool rows — right under To-do (or the Assistant when To-do is
  off) — with **Open** (the drawer, as Alt+H does) and **Add** (the drawer,
  straight into its file picker), and a calm accent count of what an agent or
  your phone added since you last looked. It is a Customize → Sidebar bar like
  the others, shown by default (hidden in the calm first hour, like the
  Assistant); a saved sidebar order that never placed it gets it under To-do.
  In a narrow window its buttons close the sidebar drawer first so it never
  covers the Shared files drawer. Alt+H, the palette, the `file:` picker and
  the 📎 still open it with the sidebar hidden; a guest link still has none.
  The top bar's **⋯** is back to what it was before 0.14.28: it appears only
  when a narrow window folds something. The texts that pointed at "⋯ → Shared
  files" (the phone page's empty list, the `mindflock hub` empty list, the
  `hub` tool's hint and the not-found errors) now point at the sidebar.
- **Feedback is in a new "? Help" menu at the foot of the sidebar.** The
  menu — beside ⚙ Customize, in place of the ⌨ Shortcuts link — holds **Send
  feedback…** (the same box), **Keyboard shortcuts** (`?` still opens the
  sheet) and **What's new**. The Feedback link beside the version in the top
  bar is gone; the palette's "Send feedback or report a problem…" and the
  agents' `report_issue` stay (its reply now says where the draft waits). A
  report an agent drafted is a small accent dot on **? Help** and "1 draft" on
  **Send feedback…** until it is sent or discarded, so a draft whose toast went
  by is not lost. No Docs row: the app links to no documentation site.

## [0.14.28] - 2026-11-23

### Added

- **Several shared files at once.** Each item in Shared files has a
  checkbox (shown on hover or focus, on every item once one is ticked;
  Shift+click ticks a range; Select all — or Ctrl/⌘+A — ticks what the
  filter shows). A selection bar sends them all to a session in **one**
  message (or saves copies in its folder, each at `hub/<name>` or the next
  free name, never over a file), puts them in the focused session's prompt,
  copies their codes, pins / unpins them (a mixed selection says **Pin 2** ·
  **Unpin 1**), or removes them after one confirm that names the count, with
  one **Undo** for all. Dragging a ticked item carries the whole selection
  onto a session's row, message box or terminal. The server takes the batch
  in one request, `POST /api/hub/batch`, checking each item as its one-item
  route does and answering per item; what could not be done is listed in
  the drawer with the reason, never skipped silently. On the phone, Sessions
  → Shared files has a tick per row and **Add N to message**.

- **Shared files across your devices.** The drawer, the phone sheet and
  the agents' `hub` tool also list what your OTHER devices offer right now,
  in the same list, each marked **on ‹device›** — and a device that can't
  be asked says why (offline, needs an update, remote control off, not
  offering), never an empty list. On demand, not a sync: only the list
  travels to draw it (a remote picture shows a thumbnail only when it is
  512 KB or less). Using one — Send to session…, Put in a prompt, **Save to
  this device**, Download, Copy text, or its code in any prompt — fetches it
  over the existing device forwarding path, checks it against the listed
  checksum, and keeps it here as a normal item "from ‹device›"; a second
  use moves nothing. Codes work across devices (`file:k7m2` typed here for
  the Mac mini's item is fetched, then expanded); when two devices hold one
  code the list shows `file@mac-mini:k7m2`, and a plain code two devices
  hold is said, never guessed. Another device's items are read-only from
  here; a mixed selection pins and removes only this device's, fetches the
  rest, and lists per item what failed. A secret-looking item (`.env`,
  keys) is not brought over unless you confirm that one item — never by an
  agent, whose fetches are logged with its session. **Show these on my
  other devices** in the drawer footer (`hub.offer_to_devices`, on) and an
  item's **Keep on this device only** are enforced on the device that holds
  them. New routes: `GET /api/hub/devices`, `POST /api/hub/devices/fetch`,
  `GET /api/hub/devices/{device}/items/{id}/thumb`, the session's `POST
  …/hub/fetch`; what a device offers, `GET /api/hub/offer` (+ `…/{id}/raw`,
  `…/{id}/thumb`), answers only your own devices over the device link and
  is the forwarding allow-list's only hub entry (docs/devices.md "Shared
  files on your other devices").

- **Feedback: report a MindFlock problem or idea in one step.** **Feedback**
  beside the version in the top bar (or the palette) opens a box: write a
  line or two, press Send, and it is filed as a GitHub issue on
  MindFlock/MindFlock with the GitHub sign-in MindFlock already has (without
  one, it opens the same report pre-filled in the browser). Or ask the agent
  you are talking to: the MCP's new `report_issue` drafts the report, a toast
  offers **Review**, and you read, edit and send it. Agents can only draft.
  Reports are public, so the box says so, shows the one line MindFlock adds
  (version and operating system), and paths and anything shaped like a key
  are replaced before a draft is stored or a report is sent.

- **The phone has its own scroll speed.** ⋯ → Scroll speed on `/m` picks how
  many lines a swipe scrolls per row your finger drags (1, 2, 3, 4, 6 or 8;
  default 3, which is how it felt before). It used to be 3× the desktop's
  wheel speed, so changing the speed on the PC changed the phone too; the
  phone now divides the desktop's lines per tick back out and carries the
  leftover between moves, so slow drags still move. Saved as the synced
  setting `ui.mobile_scroll_speed`; Settings → General now says *Terminal
  scroll speed (desktop)*.

- **Squash merges are recognised.** A squash makes a new commit, so "are
  this branch's commits on the live branch" never said yes, and work that
  reached the live branch through another pull request (a scratch branch,
  sometimes bundling two tickets) was missed by the pull-request check
  too. Verify now also asks whether the branch's changes are already
  present on the live branch. It answers no whenever it is unsure (a later
  commit rewrote the same lines, only part landed, an empty branch), so
  unmerged work is never called live.

- **"It's merged into <live branch>"** in a checklist's ⋯ menu while it
  waits for its merge, for what the check above misses
  (`POST /api/test-plans/{id}/shipped`). A route's Finish stop marks its
  branch's checklist merged the same way.

### Changed

- **After the computer was turned off, sessions come back Sleeping, not
  Offline.** Before, every session whose agent went down with the machine
  was held offline at the next start, so the morning after a power-off the
  whole rail read "Offline" though nothing was broken. Now only what looks
  like a crash is held: an exit marker from the OOM killer or a crash, or —
  for the no-marker / hang-up stop that a power-off and an abrupt WSL death
  under memory pressure both leave — memory history (`logs/memory.jsonl`)
  whose last 5 minutes before the stop read low/critical, show an OOM kill,
  or had distress pending. Those are held with the new reason *memory was
  running out when it stopped*. Everything else is **Sleeping** (*the
  computer was turned off or restarted*): no bell, not in the Offline count
  or the "stayed offline" notice, and opening it or sending it something
  wakes it, resuming its conversation. No memory history at all (a fresh
  install, the sampler off) reads as a plain shutdown. Only a person wakes
  such a session: its queued prompts, messages and flight steps wait for
  that, so a boot never starts agents by itself (that stays
  `general.revive_on_start`, off by default). A session cut off mid-task is
  asked to continue where it left off when it wakes; an idle one is not.
  Existing holds stay held. An orderly server stop now writes
  `clean_stop.json`, used only as supporting evidence. Settings → General's
  switch is now **Bring agents back by themselves after a shutdown or
  crash**, with a note that says both.

- **Site traffic counts people, not crawlers** (Settings, `--mindflock-dev`
  shell). Most of the 90-day click volume was automated: every link drew about
  the same count, directory badges included, and phones "clicked" desktop
  installers hundreds of times. With the classifying click Worker (webpage
  repo, deployed separately) the visitor, click and funnel figures are
  human-only, labelled *human clicks since ‹date›* while the window fills, with
  the automated share beside them and a **Who's clicking** table of classes and
  reasons. Against the current Worker the same figures are labelled *all
  clicks incl. automated*, with a note saying most of it is. New tile:
  **Download clicks from the installer's OS** (24% today). The Downloads tile
  now counts the three installers only (1,703, not 4,113) with *+N other
  files: update checks, checksums, packages* under it; the per-release chart
  and table split installers from the rest. `GET /api/traffic` adds
  `installer_downloads_total`, `downloads_by_kind`, per-asset `kind`,
  per-release `installer_downloads`, and passes the Worker's `clicks.human`
  and `clicks.classification` through.

- **The Hub is now called Shared files, and lives in the top bar's ⋯
  menu.** The standing top-bar button is gone; ⋯ is always there with
  **Shared files** as its first row (Alt+H and the palette's "Shared files…"
  still open it — "hub" still finds it), and when an agent or your phone
  added something since you last looked, ⋯ carries a small calm count in the
  accent. One vocabulary in the drawer, notices, tooltips, the composers'
  paperclip and picker, Disk cleanup, the keyboard help, the phone page, the
  MCP tool's description and the CLI's help. The tool keeps its name `hub`,
  as do the API (`/api/hub`), the `hub.*` settings, `hub.json` and the
  folders, so existing installs, other devices and agents keep working.

- **Codes read `file:k7m2`.** New and existing items show the `file:` form;
  the first `hub:k7m2` codes keep working everywhere a code is read — sent
  prompts, the queue, a terminal paste, the phone, the MCP tool, the CLI —
  for good. A `file:` word that cannot be a code (`file:line`) is left
  alone and never reported as unknown; "file: " with a space is prose and
  does not open the picker. The line an agent gets now reads `file:k7m2
  (MindFlock shared file: …)`; a prompt already expanded the old way is not
  expanded twice.

- **Recently closed can be searched by project folder.** A session that ran
  in a worktree was only findable by its branch, name or worktree path, none
  of which name the project it was for. Each row now carries the folder it
  was cut from: the filter matches it (type the project's name), the row
  shows it, and hovering gives the full path.

- **The memory gate sizes a new session by its agent, not by everything
  running in sessions' terminals.** "Room for N more sessions" used to drop
  sharply whenever one session ran a test suite, a build or a dev server:
  that work was counted twice, once as memory really in use and again as
  the assumed cost of every future session. A 4 GB test run in one of four
  sessions took room from 18 to 4; it now takes it to 12, which is what
  4 GB really costs. The estimate ("~M MB per agent") stays steady while
  such work starts and stops. Memory in use is still counted in full, and
  the pressure readings, the reserve, the spacing between starts and the
  cap on live sessions still hold a start whatever the arithmetic says.
  This does let more sessions start than before while heavy work is
  running in others: up to 7 where the old rule allowed none, in the worst
  case measured.

- **With Verify switched off, a check you asked for is still followed
  through.** The switch used to stop the watcher that notices merges, while
  a route's Verify stop went on creating checklists; those then waited for
  a merge nobody was looking for, for good. The switch now pauses only what
  MindFlock starts by itself (checklists written because a watched
  repository was pushed to). A checklist a route's Verify stop or a person
  asked for is watched until its work ships, and then comes due.

- **Voice: only whisper's words are ever typed.** Moonshine, the fast
  recogniser, is for control words and for showing words as you speak;
  whisper, the accurate one, writes the text. But when whisper's pass was
  off, skipped, failed or ran out of time, Moonshine's words were typed in
  its place, and you could not tell. Several other paths did the same: "over"
  sent the fast words when whisper took longer than its budget, letting go
  of push-to-talk typed the phrase in flight, a stop phrase typed the fast
  words before it, and a new phrase starting early settled the previous one
  with its fast words. All of them now wait for whisper. When whisper does
  not write a phrase, what the live words put in the box is taken back,
  nothing of that phrase is typed or sent, and the caption says
  "Recognition didn't finish — say it again". Text already in the box stays,
  unsent. On the desktop and the phone.

- With Moonshine on, "over", a stop phrase with words before it, and
  letting go of push-to-talk now always wait for whisper's words (up to
  about 1.5 seconds on a busy machine) where they used to send the fast
  words early.

- If whisper's accurate pass is switched off while Moonshine is on,
  dictation types nothing. Settings → Voice and the mic's caption now say
  so, with a button to turn the pass back on.

- A page that was already open before the update keeps the old behaviour
  until it is reloaded.

### Fixed

- **Opening a grid of sleeping sessions no longer starts every agent at
  once.** A pane attaching woke its sleeper without asking the launch gate,
  so a grid of nine sleepers started nine agents together whatever memory
  read. The wake now goes through the gate: they start one at a time as
  memory allows, and a pane still waiting says **Waiting for memory** with
  **Start anyway**.

- **A route's CodeRabbit loop finishes by itself and hands the agent the
  right things.** On a real PR, the Reviews stop failed after two hours
  with "gave up waiting at agent after 120 min — already at pr — waiting
  for new work", and later sat at that note with every thread resolved.
  The agent pushes each round itself (its prompt says to), or a round
  changes nothing, and the stop's push then waited on a lane with nothing
  left to push. The stop now sees that git already has the round, goes back
  to watching and turns the lane off. CodeRabbit's "Nitpick comments",
  "Outside diff range comments" and "Duplicate comments" live only in its
  review body, which was dropped whole as a summary. Each item in its newest
  review of the PR's current commit now goes to the agent as its own request,
  once: it is keyed by file and title, and a duplicate of an inline thread
  is never sent a second time. The agent's own replies (the PR author's
  account, and the account MindFlock's token acts as) and short notices from
  bots that never reviewed the PR (a Shortcut link, a deploy preview) are no
  longer requests. CodeRabbit itself always counts. When CodeRabbit has
  posted on the PR, the loop waits for its review of each new commit, even
  without "Wait for this reviewer". It finishes at once when that review
  leaves nothing to address and every thread is resolved. With no review yet
  it keeps waiting, up to "Give that reviewer" minutes, then the usual quiet
  rule decides.

- **Site traffic** dates were a day early west of UTC (a `2026-11-24` day key
  showed as Nov 23), and its copy said the app's updater opens the releases
  page in a browser — it downloads the installer itself, so updates show up
  in GitHub's installer counts.

- **Send to session… no longer hides under the drawer.** It was a dialog in
  the middle of the window that the Shared files drawer covered — at 1100 px
  and narrower its own Send and Cancel buttons were under the drawer. It is
  now a step inside the drawer (the content swaps to the send form, with
  **← Back** / Esc), one surface at every width.

## [0.14.27] - 2026-11-23

### Added

- **The hub: one shared place for files, pictures and snippets every session
  can use.** Hub in the top bar (Alt+H) opens a drawer: drop files, Add
  files…, New snippet, or paste a screenshot (Ctrl/⌘+V) — each item gets a
  reference like `hub:k7m2`. Paste a screenshot and the toast's **Put in
  ‹session›'s prompt** sends its reference to the session you are in — one
  click. Put the reference in any prompt sent through
  MindFlock (the Thread and Queue boxes, the queue, the phone, voice, the
  MCP's `send_message`, a paste into an agent's terminal) and the agent gets
  the item's path, name and kind, labelled as untrusted hub content.
  **Send to session…** puts it in a session's prompt or copies the file into
  its folder (never over a file unless you say so); drag an item onto a
  session's row, message box or terminal; typing `hub:` in a message box
  offers the items, and its paperclip attaches or uploads. Copy reference,
  Copy text, Copy image, Download, Rename, note, Pin, Remove with Undo. **+
  Hub** on a file in the Diff tab. On the phone, 📎 beside the message box:
  pick a photo, it is in the hub and its reference in your message — Send.
  Agents get one MCP tool, `hub` (list / get / put / take / remove): put only
  a file from their own worktree (no secrets, their fence and red zones
  respected), copy only into it, remove only what they put. `mindflock hub
  ls|add|get|cp|rm|pin` for the terminal. Unpinned items go 14 days after
  their last use; a quota (1 GB), a per-item limit (100 MB) and an item
  limit (300) — `hub.*` in settings; Disk cleanup has a Hub line. Pictures
  are shown only for PNG, JPEG, GIF and WebP (sniffed from the bytes);
  everything else — SVG and HTML included — downloads, never opens in the
  app. Guest links, peer-shared sessions and other devices' relayed requests
  get nothing from the hub.
- **The hub, after its security and usability reviews.** The session routes
  an agent uses (put, take, remove) answer only that session's own
  MindFlock tool: each session's MCP is handed a per-session key at launch
  (a session started earlier gets it on restart). An agent's copy lands only
  under `hub/` in its own folder and never replaces a file; nothing the hub
  writes, for anyone, is a file agents follow or that runs by itself
  (`CLAUDE.md`, `.mcp.json`, git hooks, CI, `Makefile`, `package.json`,
  Windows short names …). A damaged `hub.json` no longer reads as an empty
  hub: nothing is deleted, the drawer offers **Rebuild the list**, and every
  write keeps a backup. Names can't close the label of an expanded code;
  uploads never block the server; a FIFO swapped in can't hang it; removed
  pictures are never served from cache. In the app: the code is called a
  **code** (`hub:k7m2 · Copy code`); Send to session… offers **Point the
  agent at it** or **Save a copy in its project folder** (and tells the
  agent where), shows each session's state, and keeps one button label;
  what the hub says appears at the top of the window, not over the prompt
  it just filled, and the session rings; the top-bar count shows only what
  an agent or your phone added since you looked; the list has day headings,
  All · Pictures · Text · From agents, compact text rows, a visible Pin, a
  drag grip and a picture viewer; message boxes show a chip per attached
  item; a too-big file offers **Raise the limit**. On the phone the attached
  photo shows as a chip above the box.

- **Sessions an agent on another device starts here say where they came
  from, report back, and close when done.** On the receiving device they
  read "from tripwire-send on EthanLaptop2026" (or "you, from
  EthanLaptop2026" when a person started them) instead of "agent" — on the
  rail, in Sky, on the phone, in `mindflock ls` and the MCP's
  `get_session`/`whoami`. One an agent started closes itself once it is done
  and idle past the auto-close grace window (its folder kept, its last reply
  in Recently closed; never while it asks something, has a to-do of its own
  open, or once you typed into it; never one you started), and its row says
  "closes in 9 min · Keep". Its `report_result` and each turn it ends go to
  the starting session's inbox, so `wait_for_session` on
  `<device>::<title>` works; that session — and only that one, checked on
  the receiving device — may also message and close it. New
  `spawn_session(device=…)` starts one there — never for a fenced or
  red-zoned caller, past its ship lane, with another program, or on an
  unlinked machine. The origin device is taken from the device link, never
  from the request; reports back are accepted only from a device the link
  identifies, and every record is pinned to the sessions' creation times
  (`docs/devices.md` has the threat notes).

### Fixed

- **A device is found by the name you see.** `mindflock send tripwire
  ML-Rig-2023` was refused as "not one of your devices" when the device's key
  was `ml-rig-2023-1` (an older tailnet node held the plain name) — the
  unlinked node's key won over the linked device's host name. Sending
  sessions and files, and the device forwarding routes, now accept the key,
  the host name or the tailnet name, ignoring case, punctuation, spaces vs
  hyphens and curly apostrophes ("Ethan’s Mac mini"); a linked device always
  wins over an unlinked one, and a real tie is a "did you mean" naming both.
  `mindflock devices` and the MCP `list_devices` show the name to type and
  the key.
- **A MindFlock that runs from a git checkout with no branch checked out can
  update.** A machine left on a detached HEAD at a release commit (here: a
  `uv tool install -e` of a checkout nobody develops in) was skipped by
  Update all my devices as a "development checkout" and refused by its own
  updater. When HEAD is on the default branch's upstream, tracked files are
  clean and a local `main` (if any) is not ahead, the update now puts the
  checkout on `main` at the commit it is on — no file moves, nothing
  discarded — then fast-forwards as usual; a rollback restores the detached
  HEAD and the branch exactly; it is refused while that branch is checked
  out in another worktree. Update all my devices updates such checkouts —
  a no-branch one only when it sits exactly on a published release — and one that can't says its own reason ("…has
  uncommitted changes…") instead of "development checkout".
- **`mindflock send-files --from TITLE` reads relative paths from that
  session's folder** (or from the current directory when you are inside it)
  and says which, instead of refusing them as outside the worktree.
- **Sending from a session that was just closed says so**: "tripwire-w1 was
  closed 3 min ago — reopen it (mindflock reopen tripwire-w1)" from the API,
  the CLI and the MCP, instead of "no session named". New `mindflock reopen
  TITLE`. A worker with no commits of its own is no longer auto-closed while
  its parent is still mid-turn.
- **Git-ignored files stay on this device unless you send one on purpose.**
  Naming a folder git ignores as a whole (`electron/dist/`) used to send
  everything in it, and a named ignored file went silently; both are now left
  out. `mindflock send-files DEVICE <file> --include-ignored` sends exactly
  one named ignored file — a built installer — after you confirm it at a
  terminal, still only from inside the worktree, never a secret, within the
  size limits (512 MB per transfer by default; a 190 MB installer fits).
  Agents can't ask for it.

## [0.14.26] - 2026-11-21

### Added

- **Settings → Workspace → Per-repo branches lists what each repository will
  use and why** — "main · the repository's default", "staging · your
  setting" — for every repository MindFlock knows about, with a **Set** link
  that starts an override row (`GET /api/repos/bases`).
- **A failed engine update on Linux, macOS or WSL no longer leaves you with no
  engine at all.** `uv tool install --force` removes the old engine before it
  downloads the new one, so a network drop during the desktop app's engine
  update (or a re-run of `install.sh`) deleted the `mindflock` command
  outright. `install.sh` now builds the new engine beside the old one first —
  every download happens there — then swaps it in and puts the old one back if
  the swap fails, as `install.ps1` already does on Windows. The app's message
  now says the engine was left as it was.
- **An app update that can't install itself no longer sticks on "Restarting
  into MindFlock X…".** If the updater reports an error during the swap
  (on macOS that is where Squirrel checks the signature), or the app is still
  running 30 s later (3 min on macOS), the update counts as failed: the card
  offers Retry or the download
  page, the engine server stopped for the swap starts again, and automatic
  updates are no longer blocked for the rest of the session. On Linux the app
  lets go of its one-instance lock before the AppImage swap, so the new
  AppImage it starts isn't turned away by the old one.
- **Clicking Update after a failed app download retries the download** before
  falling back to the download page; an update check that never answers stops
  the wait after 90 s instead of 20 minutes; a failed background download is
  no longer logged as a FATAL unhandled rejection; and the update card's
  button works again after it opened the download page.
- **`0.15.0-beta.1` no longer counts as newer than `0.15.0`** in the app's
  version check.

- **`scripts/preview.py`: see a UI change running, safely.** One command
  boots an isolated scratch MindFlock from the checkout (its own home and
  settings, its own tmux socket, a spare port, a stub `claude` that plays
  working / idle / question / crashed screens), seeds named scenarios
  (`sky`, `sessions`, `routes`, `routes-failed`, `empty`, `empty-first-run`)
  through the real API, and screenshots any view — Sky, grid, Settings
  screens, the phone page — in dark, light and every surface with the system
  Chrome. It cleans up after Ctrl-C and after a crash, refuses the real home
  and ports 9000/8765, and a new integration test proves nothing outside its
  scratch dir is touched. See docs/development.md "Seeing a UI change".
- **`MINDFLOCK_HOME_GUARD=1`** turns on the test suite's real-home guard in
  any process: a store path in the real `~/.mindflock` raises instead of
  being written. The preview's server runs with it.

- **A new session's worktree is ready to work in, and small.** Pin files
  such as `.python-version` are carried from the checkout it was cut from
  (never a secret by default), and each lockfile's dependencies are made
  ready the way that checkout has them: `uv sync --frozen` from uv's cache,
  `node_modules` cloned copy-on-write — or as a hard-link tree on ext4 — when
  the lockfile matches, else `npm ci` / `yarn` / `pnpm install`. It runs in
  the background while the agent reads code (its first prompt and MCP
  `whoami` say so) and never holds prompts; a failure reads "setup didn't
  finish: <why>" with a **Setup log** in the session menu. For this repo a
  worktree is ready in ~1 s instead of ~6 s and holds ~61 MB of its own
  instead of ~200 MB. `[workspace] dependencies = "auto" | "install" | "off"`
  in `.mindflock.toml`, and a per-repo `repository.worktree_setup` setting
  for your own commands and files.

- **Disk cleanup can remove the folders whose repository is gone.** A folder
  under the worktrees root that git no longer lists, or whose repository was
  deleted, used to sit under "has work" forever: its files couldn't be
  checked, so it was never safe, and the only way out was by hand. It now has
  its own class, **can't be checked** (its own fold in Settings → Disk
  cleanup, `can't check` in `mindflock clean`, counted apart in the summary),
  with the plain reason. **Look inside** (`mindflock clean --inspect ITEM`,
  `GET /api/cleanup/inspect`) shows what it holds — file count, size, newest
  change, the top-level entries, the files that look like work (not
  `node_modules`, `.venv`, caches or build output) — and what git can still
  tell: that its `.git` points at a gitdir that no longer exists, whether the
  repository is gone too, and, when the repository still has its branch,
  "Its files match branch X exactly" or "N files differ from branch X". One
  that matches (or holds only caches) is removable like a safe item; any other
  goes only by an explicit **Remove anyway…** — two in-page confirm steps
  naming its size and how many files look like work — or `mindflock clean
  --remove ITEM --even-unchecked`, which prints the same facts first. The
  deletion is permanent (MindFlock has no trash), only inside MindFlock's own
  worktree folders, never through a symlink or across filesystems; collection
  (the button, `--collect`, the background pass) never touches these.

- **Three quiet themes:** **Owl** (low glare — a dusk-grey page and gentler text),
  **Wren** (warm paper by day, sepia by night) and **Magpie** (high contrast —
  black and white, strong borders, secondary text 9:1 or better).
- **A contrast test for every theme** (`themeContrast.test.ts`): every theme ×
  light/dark × accent is measured — text, secondary text, state colours,
  accents, the terminal, brightness — so a new or edited theme cannot regress.

- **`can_fail` and `needs_session` on `GET /api/flights/kinds`** (and in
  `describe_flight`'s stop lines: "cannot fail (on_fail unused)"). The stop
  dialog reads `can_fail` instead of a hard-coded list, which stays as the
  fallback for an older server or a peer.

- **Send a session to another of your devices.** "Send tripwire to my Mac"
  is one call: the MCP's new `send_session` (and `list_devices` to see the
  names; 42 tools now), `mindflock send TITLE DEVICE [--note …]`, or `POST
  /api/instances/{title}/send-to-device`. MindFlock pushes the session's
  branch (never a force), starts a session on that device ON the same branch
  in its checkout of the repository, and gives it a brief as its first
  prompt — what the session was for, its commits and changed files, its last
  reply, your note. Only git and that brief travel: no logins, no chat
  history. Uncommitted work, a device that is asleep or not one of yours, a
  repository the device has no checkout of (with the `git clone` to run) and
  a refused push are refused in a plain sentence, before anything is pushed
  where possible. An agent may send itself or a session it manages. A new
  `GET /api/repos/find?url=` tells which local folder is a given repository.
  A Send button in the app is not part of this yet.
- **Send files, and send a session to a device without the repository.**
  The MCP's new `send_files` (43 tools now), `mindflock send-files DEVICE
  PATH…` or `POST /api/instances/{title}/send-files` sends files or folders
  from a session's worktree to another of your devices over the same
  authenticated device link: a manifest with a SHA-256 per file and for the
  whole transfer, then 4 MB chunks the receiver confirms, verified before
  anything appears in that device's inbox (`~/.mindflock/inbox/<from>/<id>/`,
  a new folder every time, files `0644`, never run). Left out and listed:
  git-ignored files, symlinks, `.git`, agent logins/config/transcripts,
  credential stores, and — unless `include_secrets` and the new
  `transfers.allow_secrets` setting — `.env*`, keys and credential files.
  `to_session` tells a session there what arrived; a `note` alone starts a
  session in that folder. `send_session` (and `mindflock send`) no longer
  refuses a device without a checkout: the branch goes as a standalone git
  bundle — a snapshot of where it started plus its commits, or just one
  folder with `paths` — verified and unpacked into a new repository there
  with hooks off, and the session starts in it (`via`: `auto` · `git` ·
  `bundle`; the answer says which way it went). Device names match
  case-insensitively, with "did you mean". New machine-local settings group
  `transfers` (limits, inbox quota, keep days, `allow_secrets`).

- **Add a new device without Tailscale.** On the first computer, Settings →
  Your devices → Add a device → **It isn't on my network** shows a long
  one-time code (copy it, or scan its QR); on the new computer, paste it into
  "Paste a code" on the same screen and Join. That's all: the new computer
  needs no Tailscale, no GitHub sign-in and no setup first. The code works
  through the first computer's private tunnel (the flow offers to turn
  **Reach my devices from anywhere** on there), lasts 10 minutes, works once,
  and dies after 5 wrong tries. The new computer checks the first one's key
  fingerprint from the code before it sends anything, both sides prove the
  code without sending it, and the first computer adds the new one only once
  it has really joined. Before joining, the new computer says plainly what
  the code's maker gets (it can run agents here, and its settings replace
  these) and asks, with a **safety number** to compare against the one shown
  next to the code on your own computer; if this computer is already in a
  group with other devices, it names them and says it leaves them. A
  ticked-by-default box on the new computer turns the switch (and remote
  control) on there too, so your devices keep reaching each other; unticked,
  nothing is turned on. Settings sync then brings the GitHub sign-in it needs
  to leave its own address. The join line says "Finishing setup…"
  meanwhile, and what to do if GitHub isn't signed in there. `mindflock join`
  does the same from a terminal — it asks for the code without echoing it
  (or reads it from stdin), then the same question unless `--yes`.
  **A used code never goes unnoticed:** the first computer records the new
  one as pending before the key leaves, and if a code is used but the join
  doesn't finish — or two computers use the same code — it raises a loud
  alarm (Your devices, the bell, a phone push) with a one-click **Change
  key** for all your devices; the second computer is told "this code was
  already used". Each code gets its own address on the private tunnel, which
  stops working when the code is replaced, cancelled or expires; a lost last
  message is reconciled so both computers agree whether the join happened;
  device names and DNS names from a joiner are cleaned (no bidi or
  zero-width characters). Design and threat model:
  `docs/devices-anywhere.md` §7.
- **Reach my devices from anywhere (no Tailscale needed).** A new switch on
  Settings → Your devices, off by default. Your computers that are already in
  one group reach each other without Tailscale and without any MindFlock
  server:
  - **The tunnel.** Each device runs a private Cloudflare quick tunnel. It
    uses the same pinned-key TLS 1.3 inside a WebSocket that People links
    use, plus a handshake where both ends prove they hold the group's key,
    so Cloudflare carries bytes it can't read.
  - **The address book.** Each device leaves its current address in a
    private repo, `mindflock-devices`, in your own GitHub account,
    encrypted and authenticated with a key derived from the group's key
    (AES-256-GCM, HKDF). It uses the GitHub sign-in you already have.
  - **Path choice.** Tailscale and your own network are tried first; the
    tunnel only for a device they can't reach. The roster, the session
    list, device forwarding and settings sync all work over it.
  - **Turning it off** stops the tunnel and deletes this device's record.
  - **Status.** The line under the switch says what is happening (on,
    starting, couldn't start the tunnel and why, or a missing GitHub
    permission with its remedy), with Retry, or the one-click cloudflared
    install. `mindflock doctor` reports each piece.

  Design and threat model: `docs/devices-anywhere.md`. Requests that come
  through the tunnel are always held to the access gate as if it were on,
  even in local mode, and never count as "this machine". Not yet: a stable
  tunnel name.

  Hardened after an independent security review: a tunnel stream's mark on
  its loopback port is counted, so a closed stream can't unmark a live one
  that reused the port; only the switch's own route (on the device itself)
  turns it on, never the generic settings save; cloudflared dies with the
  server (Linux) and a stale one is reaped at start by exact pid, start
  time and arguments; the local proxies refuse anything a relay
  forwarded; GitHub redirects are never followed and the repo must be
  yours and private at every write; the tunnel's origin must be this
  server's own, known port; open streams end when a device is removed.

### Changed

- **`uv sync` in this repo installs dev + web** (`[tool.uv] default-groups`),
  the set the tests and the web UI need.

- **Every theme is now as easy to read as Bluejay.** The coloured themes were
  painted at full plumage — lemon and amber top bars, a yellow or orange
  sidebar, saturated hairlines round every pane — and several were too bright
  to work in. Each is rebuilt on one lightness ladder (Bluejay's): a dark,
  low-colour window and sidebar, a near-white one by day, and the bird's colour
  in the top bar, the hairlines and the accent. Body text in the coloured
  themes is now 12.6:1 or better (it was as low as 4.6:1 on Lorikeet's sidebar),
  secondary text 5.0:1 or better everywhere (was 3.5:1), and no large surface is
  bright or saturated. Bluejay itself barely moves (its bar's secondary text 3.9 → 4.7:1;
  its light page is calmer).
- **State colours hold up in light mode and on every sidebar.** The needs-you
  amber was 1.6:1 on a light page and the working green 2.9:1; on Green Jay's
  and Mandarin's sidebars the state dots all but vanished (1.0–1.9:1). Every
  tone is now 3:1 or more on every surface it sits on, waiting (blue) and idle
  (grey) are further apart, and the text on a tone chip is 4.5:1 or more.
- **Buttons in the bright accents are readable.** Text on an accent button is
  near-black on Goldfinch, Oriole, Quetzal, Pheasant and Heron (white was
  1.4–2.5:1), and the Cardinal, Bluejay, Flamingo and Indigo Bunting accents
  are a shade deeper or lighter so their white text clears 4.5:1 and their
  focus ring shows on every panel. Failure badges and merged chips get the same
  care in dark mode.
- **The terminal has its own colours.** Coloured output (diffs, test results,
  warnings) uses a palette made for the theme's background: every ANSI colour
  is 4.5:1 or more, in light mode too, where xterm's yellow was 1.3:1. The
  phone's terminal uses the dark set.
- **Theme swatches show the theme.** Settings → Appearance draws each theme as
  a tiny window — its bar, sidebar, text, an accent button and the working,
  needs-you, failed and waiting colours — painted by the theme itself, in the
  mode you are in.

- **A session at a Wait for me stop reads "Needs you: <stop>"** on the Sky,
  the rail, the bell, the phone and in voice ("Wait for me" stays the stop
  kind's name).
- **A route at a halt point needs you.** Its chip is amber "Paused before
  <stop>", in the bell, as the frame already said; a pause you made stays
  calm and says "Paused by you".
- **The route's first Agent stop has its own face** — a clipboard and "gives
  the agent the ticket" — so it no longer looks like the agent tile beside it.
- **A shelf click adds the stop to the route you are building** (the focused
  route with no session); with none it places a new route and focuses it.
  Dragging still places a stop anywhere.
- **A route with no session shows its name and ▶ Run at rest**, quietly, not
  only on hover.
- **Let the agent fix it leads on a test, CI checks or Verify failure**
  (Retry beside it) — on the stop, its dialog and menu, the Needs-you panel,
  the bell and the phone (which gains the button).
- **A halted route whose session was closed leads with Run again** (it
  reopens the session); Retry is offered there only where it can run without
  the session.
- **The Intake lane folds itself on a narrow Sky** (under 900 px) and opens
  again with room — never against a fold or an open you made by hand.
- **A stop held by an offline or usage-limited agent no longer glows
  "working".** It reads "Held · agent offline" (with Restart) or "Held · usage
  limit, resumes 14:30" in a still, dashed tone; the bird stops bobbing, the
  bar says "held at <stop>", and the phone's row and voice say it too.
- **Voice reads a route's state** (Needs you: <stop>, Paused before <stop>,
  Halted, Paused by you) as the phone does, and says "Login fix needs you: …"
  rather than "is needs you".

### Fixed

- **A Claude response written across midnight no longer counts twice in the
  usage totals.** When the 60-second refresh read a response between its first
  content block (before midnight) and its final one (after), the durable day
  ledger kept yesterday's figure for it and added it back into every window
  (day, week, month, year) as if a transcript had been pruned. A turn now keeps
  its first block's time and the most of each token count, so it only grows
  and stays on one day: totals are the same however the file was read. The
  same fix stops a final block with smaller figures from leaving a stale,
  larger day total behind. It also fixes the property test that failed CI on
  pull requests just after 00:00 UTC.
- **Workers spawned in one batch are no longer lost.** Their starts ran
  `git worktree add` in the same repository at the same moment, and git can
  fail that (`fatal: failed to read .git/worktrees/<sibling>/commondir`: one
  add reads a sibling's half-written admin folder). Worktree add/remove/prune
  now run one at a time per repository (an in-process lock plus a `flock` on
  `<git common dir>/mindflock-worktree.lock`, so the ticket pipeline's process
  waits too).
- **A spawned worker whose start fails always says so.** One the launch gate
  let through at once used to drop its row, tell its orchestrator nothing and
  forget the reason after ten minutes. It now stays as a failed-start row like
  a queued one: `wait_for_session` answers `failed_to_start` with the error,
  the orchestrator's mailbox gets "worker X could not start: …", and
  `spawn_session`'s ready wait raises with the reason at once instead of
  waiting out 45 s. The server logs one line per spawn it answers.
- **"Now using usage credits" is not a usage limit.** When Claude Code rolls
  from the plan onto paid credits it prints that notice under (or on the same
  line as) its "You've hit your limit" banner; the session read as `limit`, so
  `wait_for_session` answered `usage_limit` and a worker's task could sit held.
  The newest notice on the pane now decides: a credits notice ("Now using
  usage credits", "You're now using extra usage") after the banner is open;
  spent credits ("You've hit your extra usage limit", "Out of usage credits")
  or a limit banner printed after the notice is a limit again. Providers name
  their own notice (`usage_credits_patterns()`, TOML `[usage]
  credits_patterns`).
- **A `limit` reading whose window is open delivers the queued task**, also
  with "Wait out usage limits" off: the queue checks the window (credits
  notice, meter, reset time) before switching itself off.
- **Each repository gets the right PR base without configuring it.** A flat
  "PR base branch" of `staging` (right for one repository) no longer halts a
  route's Open PR stop on another repository with `ambiguous argument
  'origin/staging...<branch>'`. One resolver (`backend/repo_base.py`) now
  answers for Open PR (button, route stop, MCP `ship_session`), the ship
  dialog's default, Merge, a team run's release PR, provisioned workspaces'
  fork base, the PR monitor's base filter and the ticket/epic prompts: your
  per-repository setting → the flat setting only if that repository has the
  branch → the session's own base → the repository's default branch
  (`origin/HEAD`, else `git ls-remote --symref`, cached) → `main`/`master`.
  A skipped setting is said once in plain words ("Using main: this
  repository has no staging branch") on the Open PR dialog, the toast and the
  stop's receipt; nothing resolving is a plain sentence naming the remedy,
  never a git message.

### Security

- **The update card's "open the download page" only opens web pages.** Any
  page in the window could ask it to open a `file://` path or another app's
  URL scheme.

- **Send files / bundles hardened after an independent review.** The
  receiving device refuses a folder laid out like a git repository (`HEAD`
  beside `objects`/`refs`/`config`, at any depth or as the transfer itself —
  a plain `git status` there could run its `core.fsmonitor`), Windows
  look-alikes of `.git` (`.git.`, `GIT~1`, `a:b` streams) and bidi/invisible
  names, in sent files and in a bundle's tree alike; every git MindFlock
  runs in an inbox folder goes with `safe.bareRepository=explicit`, no
  fsmonitor, no hooks and no discovery above the inbox. A bundle leaves
  secrets out of every commit's tree, not just the tip (a `.env` committed
  then deleted no longer survives in history) and honours
  `.secrets.baseline`. The inbox quota counts open transfers at their
  declared size, caps open transfers (8, 4 per device), rechecks on every
  chunk, drops stale ones on a timer, and checks a bundle's checked-out size
  before unpacking it. File, branch, device and session names reach an
  agent's prompt as one escaped line each, and the prompt says received
  files are untrusted. Also: the ignore filter fails closed and treats names
  literally, a file is read without following a symlink at any folder,
  `.env.dist`/`*.template`/`*.bak` copies count as secrets, `finish` no
  longer holds the inbox lock while hashing, a non-ASCII bearer is a clean
  401, and the record says "claims to be" unless the link identified the
  sender.

### Docs

- **[docs/desktop-updates.md](docs/desktop-updates.md)**: how the packaged
  app learns of, downloads, verifies and applies an update on each OS, and
  what happens when each step fails. **[docs/desktop-update-test.md](docs/desktop-update-test.md)**:
  the ten-minute manual check on a real Windows PC and Mac.

## [0.14.25] - 2026-11-20

### Changed

- **The menu of the stop a route is at no longer says a failed stop can't
  change.** It offers **Edit** (save new settings, then Retry runs them)
  instead of a read-only "Details" and "The route is here — it can't change
  now"; its Remove reads "Remove — pauses before the next stop"; Skip and Done
  say "the route goes on" rather than "the bird flies on".
- **A halt point says "before" everywhere.** The bell's row reads "Paused
  before Push — Carry on" (it said "Paused at Push", as if Push had run), and
  so do the session's hint, the phone and its spoken summary — matching the
  Sky's bar.
- **Plain words in a stop's refusals.** "a command step needs a command",
  "until is a time like 18:00", "wait at least one second" and "a split step
  needs at least one prompt" now say "a Command stop needs a command", "Until
  is a time of day, like 18:00", "a Wait stop waits at least one second" and
  "a Split stop needs at least one prompt".
- **`mindflock flight again` and the MCP's `control_flight` say "run an ended
  route again"** (stopped, halted or finished), as the app does, not "fly" and
  "landed".
- **The Sky's zoom buttons have names for screen readers** — "Fit the focused
  route" for **1**, "Fit all routes", "Zoom to 100%".

- **"Fly again" is now "Run again".** An ended route's ⋯ offers "Run again
  from Push" and "Run again from another stop…", a finished stop's menu "Run
  again from here", and the toast says "Running again on …" — the word the
  rest of the app uses for starting a route.
- **An offline agent can be restarted from the Sky.** Its chip on the route's
  bar and on the agent reads "Offline · Restart" and relaunches it; its row in
  Needs you says why and has a Restart button. Before, the Sky showed a plain
  "Offline" with nothing to press.
- **A route whose session was closed says so in Needs you.** Its row reads
  "Its session is closed, so no agent can fix this: Retry or Skip it, or Stop
  the route to end it." (it was only a tooltip on the name).
- **A failed stop's dialog says the failure once.** "It failed: CI checks
  failed: test_export_empty" under the CI checks name now reads "It failed:
  test_export_empty"; a pause you made says "Paused by you".

- **A stop's dialog says what the stop will do.** Its first line used to say
  only what happens on a failure ("If it fails, the route halts, red."). It
  now starts with what the stop does with your settings: "Commits, pushes and
  opens the pull request.", "Waits up to 60 min for the PR's CI checks to
  pass.", "The session's agent carries on with its task; the stop is done once
  its turn has settled…" (Agent, Ship, CI checks, Wait, Wait for me, Command,
  Notify). The separate "Prompt: Empty = …" note under the form is gone; the
  sentence says it.
- **Wait and Wait for me stops no longer offer "If it fails".** Neither can
  fail, so the four failure choices and "If it fails, the route halts" were
  noise on them.
- **All stops… shows two lines of what each stop does.** The floating
  catalog cut every description to a few words ("Give the session's
  agent…").
- **The Stops shelf says what to do with its chips.** "Click to add · drag to
  place" replaces the "Stops — drag onto the sky or a route" heading, so the
  shelf no longer says "Stops" three times.

- **The Sky says how long a route has been where it is.** A route's bar now
  ends with "for 12 min" (at a stop, waiting on you, halted or paused; hover
  for the clock time), and a route that finished says "route finished 15 min
  ago" instead of only the agent's Idle. The pane's Route strip says the same.
- **A route's bar no longer says its state twice.** "Halted · halted at CI
  checks · CI checks failed: …" reads "Halted · at CI checks · failed: …";
  "Paused route · paused at Open PR" reads "Paused route · at Open PR"; and a
  route stopped by a halt point says "before Open PR · your halt point", since
  that stop has not run yet.
- **The agent tile on the Sky shows what the agent is doing.** It used to
  wear the route's state, so a failed CI check painted the agent red
  "Halted" and a Wait for me stop put a long amber "Wait for me: …" pill
  (spilling out of the tile) on the agent. The stop that waits carries that,
  with its buttons; the agent tile says Working, Idle, Question and so on.
- **A stop that waits on you says what for.** A Verify stop (or any stop
  other than Wait for me) waiting on you shows the server's reason on its
  tile and the route's bar, "2 steps for you to check, then confirm", instead
  of its settings ("Verify on this branch · agent only · right away").

- **Disk cleanup judges worktrees against fresh base branches.** A base ref
  nobody fetched for a day (a base clone's `origin/staging` was 25 hours old)
  made every PR merged since look unmerged. Before it classifies, cleanup now
  fetches each involved repository's base branches once — exactly the
  `origin/<base>` refs it compares against, no tags, no prune, no
  FETCH_HEAD, no hooks or auto-gc, no credential prompt, 20 s — at most every
  15 minutes per repository (the background pass, Settings → Disk cleanup and
  `mindflock clean` share the stamp). It never moves a local branch or
  touches an index or a working tree. A fetch that fails changes nothing: the
  scan goes on with the refs it has, and an item kept for unmerged commits
  says how old its base is and that it may be merged since. `mindflock clean
  --no-fetch` skips it; `GET /api/cleanup` takes `fetch=0` and reports each
  repository's fetch (`bases`).
- **Disk cleanup lists in seconds and shows the list before the sizes.** The
  listing walked every folder three times (`du`, `find`, then a second `du`
  for the totals — about 3–4 minutes, silent, on ~180 worktrees / 200 GB).
  Each item is now walked once, its sizes kept in
  `~/.mindflock/worktree_gc_sizes.json` until the folder shows a change, and
  the totals come from the same walk: still every hard-linked file once
  (each item records which shared files it links, so the union is exact from
  the cache too). Measured on the owner's ~210 worktrees with a warm disk
  cache: 40 s before, 12 s cold-cache (list ready at 5 s), 5 s warm.
  `mindflock clean` prints the table as soon as the items are classified,
  then a progress line on stderr (a terminal only; `--json` stays clean and
  complete) while the rest is measured; `--no-size` lists at once with the
  sizes already known; worktrees that aren't MindFlock's are measured only
  with `--all` / `--json`. `GET /api/cleanup` publishes the classified list
  first (`sizing: true`, unknown sizes `null`, `progress`) and takes `size=0`;
  totals are `null` while unmeasured, never a per-item sum. Settings → Disk
  cleanup shows that list at once, says "Measuring sizes… n/m" meanwhile, and
  a fold's "frees" reads "…" until its sizes are known (not "0 B").

### Fixed

- **Right-click "Add a stop…" low on the Sky opened under the shelf.** It now
  opens upward (or leftward at the right edge), always wholly in view.

## [0.14.24] - 2026-11-20

### Changed

- **Disk cleanup recognises squash- and rebase-merged work after the base
  moved on.** A worktree whose branch landed through a squash or rebase merge
  was kept for good as "N commits in no base branch and on no remote" as soon
  as a later commit on the base touched the same lines — on a repo with a
  CHANGELOG, every squash-merged branch. When unmerged commits are the only
  thing keeping a worktree, cleanup now looks for the commit of the base the
  work landed in (patch-equal commits first, then those touching the most of
  the branch's files; bounded tries, commits and time) and counts it merged
  when that commit already holds every change the branch makes, byte for
  byte. Anything else — one more commit, a reworded line, a stash made on the
  branch, uncommitted or untracked files, odd git output — keeps it. The
  listing says why in plain words ("its changes are already in main
  (squash-merged)"). The merge test is now read-only (`diff --raw`, `ls-tree`
  and `git merge-file` on temp copies): `git merge-tree --write-tree`, even
  with a scratch object dir, touched the mtimes of the inspected
  repository's own objects and packs.

- **"Idle with unfinished work — possibly stuck" is now a calm, useful note.**
  A session idle 20 minutes on uncommitted changes used to read *Idle 25m*
  in the gold of a question, ring the bell (toasts, tab badge, the phone's
  list, voice's "what needs me") and put its Sky frame in the amber "needs
  you" state — for a session you had simply left alone, with nothing to
  press. It now says what it is — *3 files uncommitted · idle 25m* — in the
  neutral idle look, out of the bell everywhere, and offers what helps: the
  rail's chip (**3 files uncommitted**) opens **Commit…** and **Carry on**
  (tells the agent to finish, or say what blocks it), and the Sky keeps a
  calm frame with a quiet pill on its title bar carrying the same two
  actions. It no longer fires where it says nothing about the session's own
  work: a session in place on a person's checkout, one whose background job
  will wake its agent, and one whose route is in flight.

## [0.14.23] - 2026-11-20

### Added

- **Disk cleanup: a garbage collector for leftover worktrees.** Agents leave
  worktrees behind fast (one machine had 141 folders, 118 GB, most from
  sessions closed weeks ago). MindFlock now keeps an inventory of every
  worktree and session clone it made — plus the other worktrees of the same
  repositories, which it lists but never removes — and classifies each one:
  in use (a session, sleeping or paused included, one closed recently enough
  to reopen, a route, run or queue), uncommitted changes, commits that are in
  no base branch and on no remote, last use and size. Only the provably safe
  are removed: nothing in use, nothing uncommitted, every commit merged or
  pushed (squash merges and a squashed `main` count as merged, so does a PR
  merged at that very commit), unused for 14 days. A worktree goes with plain
  `git worktree remove`, and its branch only when it is merged and MindFlock
  made it. Settings → **Disk cleanup** shows the list with the reason for
  every item kept, one button to remove the safe set, and a per-item Remove
  that asks first for anything holding work and saves its uncommitted
  changes as a patch in `~/.mindflock/kept-work/` before it goes. The mode is
  **Automatic**, **Ask me** (the default: it tells you once when there is a
  meaningful amount to reclaim) or **Off**. Also from a terminal:
  `mindflock clean` (a dry-run listing), `--collect`, `--remove ITEM`,
  `--mode`, `--after-days`. "Unused" is read from the worktree's own HEAD
  reflog and MindFlock's session records, never from file times a `git
  status` would move, and a scan never writes to a repository. Sizes say
  what a removal really frees: a checkout's `.venv` is mostly hard links into
  uv's cache, so "10 GB on disk" can free under 2 GB, and totals count every
  shared file once.

### Changed

- **Recently closed keeps every closed session**, not only the newest 50,
  until you reopen or forget it. Its link under the session list no longer
  shows a count.

## [0.14.22] - 2026-11-19

### Added

- **Updates take care of themselves.** One setting, Settings → Advanced →
  Updates, the same in the browser and the desktop app: **Automatic** (a new
  version installs by itself and the server restarts onto it when nobody has
  typed for a minute, or after 30 minutes; sessions keep running), **Ask me**
  (one offer per version, with an Update button right on the toast and the
  bell row) or **Off**. Ask me is the default; a desktop app that had
  automatic updates on keeps them. Also `mindflock update --auto on|ask|off`
  and `mindflock update --check`.
- **A development checkout updates like any other install.** On its default
  branch with nothing uncommitted it fast-forwards, refreshes the install
  without removing packages that are not in the lock (never `uv sync`), and
  restarts, by one click or by itself in Automatic. If the new code does not
  come up, the branch is moved back. On another branch, or with uncommitted
  changes, it stays quiet and Settings says why in one line. No git commands
  to copy any more, and the version shown is right after a pull.
- Events `update.installing`, `update.done` and `update.failed`: a brief
  "Updating…", then "Updated to vX" with What's new, or the reason it failed.

### Changed

- Updates: the desktop app looks for a new version every 30 minutes (was
  6 hours) and reads the update mode from the server; in Automatic it shows no
  "Update available" toast, only one "Updated" line afterwards. While the
  server restarts onto a new version the window shows a calm "Updating
  MindFlock" card and reloads by itself.
- `mindflock update` and `mindflock restart` act on the server that runs from
  this install, whatever its port, and leave another install's server alone.
- **The app says why it is slow when memory is low.** The memory notice now
  says sessions may be slow to show what you type and their output until
  memory recovers. When the server stops answering while memory was low, the
  connection card says *MindFlock is slow to respond: memory is low* and what
  frees memory, instead of *the server may have stopped*.
- **Errors read as sentences.** When the server can't be reached, toasts say
  "Couldn't reach MindFlock. Is it still running?" instead of "Failed to
  fetch". A rejected form field names the field and the problem instead of
  "error 422". Closing or deleting a session that is already gone says so,
  a taken name says "Another session is already named …", the folder browser
  says "You don't have permission to create a folder there" instead of raw
  server text, and a setup check that crashes says it couldn't run. Agent
  names in the usage chip match the rest of the app (OpenCode, GitHub
  Copilot).
- **Setup recovers from a failed read.** A failed status read says "Couldn't
  load setup" with Retry, and step 2 no longer says "Checking…" forever. A
  failed re-check keeps the last result and the Install button; Re-check
  shows "Checking…" and can't be clicked again while it runs (in Settings →
  Doctor too). When agent status can't be read, the agent card says so and
  still offers Sign in. The install and sign-in windows describe the
  terminal in plain words, and the install window shows the run-it-yourself
  commands as soon as its terminal is gone. Enter saves the git name and
  email form.
- **A session row says "Closing…" or "Deleting…"** while that runs, and its
  close and delete stay off until it finishes.
- **Bulk bar.** Escape closes an open question before leaving select mode,
  "Delete missing…" asks first, the Delete question says uncommitted changes
  are lost (and that in-place sessions keep their folder), and failures say
  why each one failed.
- **Customize: Reset to default offers Undo.**
- **Settings waits for its data.** It shows "Loading settings…" or "Couldn't
  read settings" with a Retry instead of empty fields and off switches.
- **Undo is a button everywhere.** Closing several sessions at once now has
  an Undo that reopens them all (and Ctrl+Shift+T reopens them one by one),
  Hide's toast has an Undo button like Close's, and deleting a saved prompt
  can be undone. Reopen in Recently closed says "Reopened X", and the template
  delete question says Cancel and focuses it, like every other question.
- **Ctrl+K G opens Diff and Ctrl+K Q opens Queue.** Both are in the `?` sheet
  and can be rebound, and each pane tab's tooltip names its shortcut. The
  palette also lists Diff, View PR, Reopen last closed session and Copy folder
  path.
- **Alt+Enter in the Thread composer means When idle**, as it does in the
  Queue tab; the hint and the button say so.
- **Questions on the corner card answer the keyboard.** Delete and Merge from
  the palette or a pane focus Cancel, Escape closes the question, and Delete is
  red like the row menu's. An error card never takes focus, so it can't catch
  what you're typing.
- **The bell takes the keyboard.** Opening it focuses its first row, and
  Escape closes only the bell (select mode stays on) and returns focus to it.
- **A Sky line's ⋯ has its route's controls**: Pause or Carry on, Stop the
  route and Fly again, as in the pane strip's ⋯. The Sky's `?` sheet lists
  Ctrl+K N (next session that needs you) and Alt+V (next Verify).
- **Connect GitHub no longer dead-ends.** If it can't check GitHub it says so
  with a Retry, a pending sign-in code has Cancel, and closing the gh terminal
  early says "Not connected yet". The Connected line says where the sign-in
  comes from ("your saved token", "the GITHUB_TOKEN variable"), and the name
  and email boxes save on Enter, as in Setup.
- **The New dialog fixes a signed-out agent in place.** "Claude Code isn't
  signed in yet" opens the sign-in window over the dialog, so your draft
  stays. A missing agent's note says Setup and has an Open Setup button.
- **Setup's fix commands have a Copy button**, like the install window and
  Connect GitHub.
- **The Mac first launch has a way out of the Homebrew and Xcode waits.**
  "Skip for now" works while Homebrew installs in Terminal, and the developer
  tools wait has "Open Apple's installer again", instead of waiting out 30
  minutes.
- **"Saved" appears next to what you changed, in Intake too.** Intake fields,
  the Ignore-comments lists, launch flags, scroll speed, accounts, per-repo
  branches and an extension's switch show the small "✓ Saved" by the control
  instead of a toast, and a failed save says the server's reason.
- **"Settings → …" in Intake is a link.** The pointers to Connections,
  Workspace and Your devices open that screen, and "Customize" in Settings →
  Extensions opens Customize.
- **The Usage and Workflow windows say what went wrong.** A failed load shows
  the server's message (or "Couldn't reach MindFlock. Is it still running?")
  with a Retry, instead of always "Could not reach the server."
- **Removals ask first, or can be undone.** Deleting a custom agent and
  revoking a guest link ask under the row with Cancel focused, like Stop
  sharing; removing a keep-out zone shows "Removed keep-out zone X" with Undo.
- **Ctrl+F reaches more filters.** In Settings it jumps to the search box
  instead of opening the browser's find bar, and the To-do window's filter
  answers it too. Ctrl+Enter saves from any field of the template and Schedule
  editors, as it submits New and Commit.
- **Customize the pane header from the pane.** A pane's ⋯ has "Customize
  header…", and the Customize button and palette mention the pane header.
- **The cost and account chips work from the keyboard.** Tab reaches them and
  Enter opens them; Escape closes the Usage or Memory list without leaving
  select mode and puts focus back.
- **The low-memory notice shows what is using memory.** "See what's using it"
  opens the Memory list, biggest sessions first.
- **Getting your sessions back is one paste away.** The "Your sessions aren't
  gone" notice copies a ready command that renames the backup to state.json.
- **The desktop window remembers its size** and position, maximized if it was,
  unless that spot is on a monitor that is no longer connected.
- **The desktop's startup screens have "Open log folder"**, and Settings →
  Advanced has "Check again" when it couldn't check for engine updates.
- **Saves report once, by the control, in more places.** Appearance's switches
  and minutes, IDE auto-adopt, Agent MCP, the shipping-halts note and a custom
  agent's binary path show "✓ Saved" instead of a toast, and a switch no longer
  says "on" before its save answered.
- **Screens that can't load say so, with Retry.** System logs, Your phone,
  Shared link, Traffic, Custom agents, IDE and Templates say "Couldn't load …"
  with a Retry instead of an empty list or nothing; a failed log refresh keeps
  the last log, and Copy log copies only a real log.
- **Verify uses your session's name**, and its Start says "Starting…" while it
  works.
- **A refused start keeps how far it goes.** When New can't create a session,
  or you come back to a draft from Intake or Settings, "Goes as far as" and "Ask
  me before it ships" are still what you picked.
- **New says up front when the agent isn't installed.** The first page shows
  the note with Open Setup, and Start stays off on both pages until it is.
- **The New dialog keeps the keyboard after picking a folder**, and Escape in
  Runs in → Browse… puts back the folder you started from. The GitHub hint
  under "Goes as far as" links to Settings → Connections.
- **Branch session asks when memory is low**, like New and Duplicate. A failed
  Duplicate says "Duplicate failed".
- **The sidebar filter matches each word**, as Recently closed does ("fix bug"
  finds fix-login-bug), and `/` brings back a hidden filter box.
- **The `?` sheet works from the keyboard.** It takes focus, Tab reaches each
  shortcut in Change keys, and Enter or Space records a new key. Restore
  defaults has Undo, ↺ says which default it restored, and Talk lists
  "Ctrl+T / Alt+Space".
- **The GitHub PRs and issues bars match the Tickets bar**: a labelled switch,
  a dot that turns red when offline, and the same names in Customize.
- **Team-run headers work from the keyboard**: Tab reaches the fold and the ⋯
  menu, which takes the arrow keys, and Cancel… starts on Keep going.
- **Focus goes back where it belongs.** A keyboard pick in the ⏩ picker and
  Escape in a chat return to the terminal; a chat you open yourself puts the
  cursor in its box.
- **Merge blocked opens the PR**, where the blockers are resolved.
- **The Sky: removals ask, resets undo.** Removing the stop a route is at asks
  wherever you remove it from, removing a stop of a finished route asks before
  its record goes, ■ on a route with no session asks first, and Discard on a
  default-stops edit and Reset to default on a saved route have Undo.
- **The Sky from the keyboard and the catalog.** The Menu key or Shift+F10
  opens a focused stop's menu, and a saved route's ⋯ in All stops… offers Edit
  its stops. Every save of stops as a route is called "Save as a route" and
  says the same thing.
- **Browser notifications are quieter.** No popup while you're looking at the
  app, a click opens the session it is about, and they start working by
  themselves if the server was still starting.

### Fixed

- Updates: a development checkout is no longer told about releases it cannot
  install; a failed GitHub lookup no longer announces the same release again;
  the desktop app's update requests use the port the window is really on.
- **Typing into a session no longer writes a file on every keystroke.**
  While a session's last reply ended in a question, each keystroke rewrote
  and fsynced `asking.json` on the server's event loop, the same loop that
  carries every pane's output: 200 keystrokes cost 2.5 s (9 ms median, up to
  0.5 s each) at normal load, and seconds each when memory was short. It is
  now written once per question (200 keystrokes: 14 ms).
- **Less of the server's work blocks every session when memory is short.**
  The server's own stall log (`logs/stacks.log`) showed the event loop held
  up to 5 minutes at a time under memory pressure. Moved off the loop: the
  reply watch's scan of the activity-marker directory (four of the logged
  stalls), the sidebar's peer-link status (`GET /api/peer`, polled every 10 s
  by every window; its bwrap sandbox self-test, 10-120 ms each, is now
  remembered for 10 minutes) and the epic auto-start loop's config parse.
- **The sidebar's change counts back off while memory is low.** Each
  session's +/- figures are re-checked with `git status` and friends (about
  260 ms of git per session); while memory reads low or critical that happens
  every 60 s instead of every 10 s.
- **Session status costs half as much while memory is low.** The 4 s status
  tick ran about 10 git commands per session for its stage pill (committed,
  pushed, PR) whatever the memory level. While memory reads low, a session
  you don't have open and haven't typed into for a minute reuses its stage
  for up to 20 s; the one in front of you is checked every tick as before.
  Claude's live session list (`claude agents --json`, a 167 MB node process
  per call) is asked every 8 s instead of every 4 s. Measured on 6 live
  sessions: 60 to 32 subprocesses and 614 to 287 ms of git/tmux CPU per tick.
  A prompt waiting on you shows up at most about 4 s later than at normal
  memory; at normal memory nothing changed.
- **Old activity markers are cleaned up.** The activity-marker folder kept a
  file for every session ever run (1,693 on the owner's machine, 1,512 of
  them from sessions long gone), and the reply watch rescans it on every
  hook write. A sweep now removes the files of sessions that are neither in
  MindFlock's state nor a live tmux session and that are over 7 days old: at
  most 500 per pass, two minutes after start and then every 6 hours, off the
  event loop. It removes nothing when tmux can't be asked.
- **The sidebar filter keeps spaces.** Typing "fix bug" no longer becomes
  "fixbug"; the box shows what you typed and matching ignores case.
- **A name another session already has keeps Start off** in the New dialog,
  with the reason shown, instead of failing after the dialog closes. Session
  names stop at 120 characters, the server's limit.
- **Closing the "Sign in…" window relaunches a blocked session only once the
  agent is signed in.**
- **The Diff tab no longer dead-ends on an error.** Its toolbar stays
  (refresh, All changes / Uncommitted, All files) and it says "Couldn't load
  the diff" with git's message underneath.
- **A prompt can't be sent twice from the Queue tab.** Send now and Add to
  queue are off while a send is in flight. A queue that fails to load says
  so, with a Retry.
- **Commit is off while "Write it" is writing the message**, so the
  generated text is not lost.
- **An API key stays in its box if saving it fails.**
- **Open PR says when the branch list can't be loaded**, with a Retry; you
  can still type a branch name.
- **A to-do reminder no longer takes keyboard focus** when it pops up, so it
  can't swallow what you're typing to an agent.
- **The connection banner tells "answering with errors" apart from "not
  answering" again.**
- **Clearing the notification bell stays cleared after a reload.**
- **Empty Sky: "Add a ticket source" opens Intake on Tickets**, like the
  setup checklist.
- **Desktop app, offline page:** it shows Cmd+Shift+L on a Mac, and "Restart
  WSL now?" stands down after 5 seconds and says whether it worked.
- **Typing, switching tabs and polls no longer redraw every pane.** The top
  bar, the sidebar and the grid redraw only for what they show, a pane only
  when its own session or family changes, and a pane header measures itself
  only when its contents change rather than on every redraw.
- **Route buttons answer faster.** Skip, Retry, Jump, Pause and Done refetch
  only the routes, not the saved routes and the session list twice over, and
  each Sky line builds its diagram once per poll instead of twice.
- **The Diff tab shows what you asked for.** Switching to Uncommitted or to one
  file says "Loading diff…" instead of leaving the old diff under the new
  heading, a slow earlier load can't replace a newer one, and a hidden Diff
  tab no longer re-parses its diff.
- **Hidden windows stop polling.** The full-history view, chat windows,
  Settings → Connections and the Usage, Workflow and To-do windows rest while
  the window is hidden; history and chat catch up when you come back.
- **The phone page and the ticket status cost the server less.** The fleet
  status (asked every 4 s by the phone) reads its rollout file off the
  server's event loop, and the ticket pipeline's status is reused for 2 seconds; starting,
  stopping or changing a setting refreshes it at once.
- **The Thread tab offers Retry.** A failed load has a Retry button, and a
  failed refresh says "thread may be out of date · Retry", as the Map does.
- **The Sky says when it can't load routes.** Its toolbar shows "Can't reach
  the server — routes may be out of date." instead of quietly drawing an old
  copy.
- **Stopping a closed session's route asks first** on its strip and in the
  outbox, like every other Stop the route.
- **Deleting an in-place session says what really happened.** The toast and
  the menu's tooltip say its folder and branch were kept.
- **Rename refuses a taken name without losing it.** The rail's rename box
  stays open with your text and says another session has that name, and the
  Rename dialog stops at 120 characters like the rest.
- **The phone keeps your sessions when the server hiccups.** A sign-in lapse
  or server error no longer empties the list and closes the terminal you were
  reading. The header says "Loading sessions…" until the list arrives, and
  "Couldn't reach MindFlock. Is it still running?" while it can't be reached.
- **Phone git actions are easier to read and harder to double-tap.** A failed
  push, PR, merge or commit stays on screen until your next action, a lost
  connection says "Couldn't reach MindFlock" instead of "Load failed", the
  action bar waits for each request, and a failed commit keeps your message.
- **The Database window asks before dropping unsaved edits, in the desktop
  app too.** Clicking another table shows a "Discard N unsaved changes?" bar;
  before, the click silently did nothing in the desktop app.
- **Automatic updates say when a change didn't take.** If turning auto-update
  on or off fails, the switch flips back and says why; if an update can't
  start, Update stops spinning and shows the reason.
- **Commit keeps your message.** A failed commit is a card that stays, with
  Edit message to reopen Commit with your text, and closing Commit with Escape,
  Cancel or a click outside keeps what you wrote for that session.
- **Assistant instructions can't be wiped by a failed load.** If they don't
  load, the editor says so with a Retry and Save stays off until they do; a
  failed restart is reported, and a click outside keeps unsaved edits.
- **A failed send keeps you in the box** in Ask and in Verify's start form, so
  you can fix the text and send again.
- **Make PR and push no longer hold up other panes.** Their git and settings
  reads run off the server's event loop, so terminal output keeps flowing.
- **The Map no longer redraws on every hover or poll**, its find box says
  "Searching…" until results for what you typed arrive (Enter waits for them),
  and its legend closes on Escape or a click on the map.
- **Your phone notices a Tailscale sign-in.** Step 1 turns ✓ and the QR shows
  without leaving Settings → Your phone and coming back.
- **Retrying a ticket is quick.** If filing fails after the draft was written,
  Retry files that same draft without writing it again; a failed source list
  has a Retry.
- **Intake says when a list can't be read**, and stops asking every 2 seconds
  when it can't refresh. The Auto-start tab shows "Couldn't list PRs: …" with a
  Retry instead of "Not set up yet"; after three stale answers in a row a list
  checks every 15 s and says "Couldn't refresh · Retry". Refresh during a
  background reload now really fetches a new list, and says "Refreshing…".
- **An epic's Start switches to "Open lead" at once**, so a second click can't
  start it twice.
- **A failed extension window can try again**, with a link to Settings →
  Extensions, instead of needing a page reload.
- **Database filters keep the cursor while the table reloads**, and CSV/JSON
  export can't run twice at once.
- **To-do keeps your text.** "Details…" no longer loses the quick-add text if
  you close the dialog without adding.
- **Hidden windows poll less.** The answer strip and the shared-link, guest-link
  and device-join checks in Settings rest while the window is hidden.
- **The phone says what it is doing.** Its Diff tab clears the old diff and says
  "Loading diff…", Reopen reads "Reopening…", and the ask sheet and update
  banner say "Couldn't reach MindFlock" instead of "Load failed".
- **The live events feed no longer re-checks every session.** With a window
  open, a second 4 s loop re-ran each session's git status checks on top of the
  regular status update, also while memory was low; it now runs only when that
  update is late.
- **Starting a session, typing with a budget set, and browsing folders no
  longer stall the app.** New sessions read their ports file and repo settings
  off the server's event loop, a keystroke prices transcripts in the background
  when the cost isn't cached, and the folder browser checks each folder with one
  lookup instead of a git process (only folders with their own .git get the repo
  icon) and says "Loading…" until its list arrives.
- **A waiting worker's pane comes alive on its own.** Opening a worker before
  its turn shows "Waiting its turn" with Start now, and the pane attaches as
  soon as the worker starts.
- **A pane says when it is reconnecting.** A dropped terminal shows
  "Reconnecting…", and after about 10 seconds "Can't reach the session —
  retrying" with Retry. Typing or pasting meanwhile says it wasn't sent instead
  of "Pasted".
- **Terminal errors stop repeating.** A shell that can't start or an attach
  that keeps failing stops after a few tries and shows the error once, with
  Retry; the Shell tab has a loading cover.
- **The history view leaves dialogs alone.** With a pane's history open,
  Escape and Ctrl+F in Settings or New act on the dialog again.
- **Esc no longer loses a prompt on the Sky.** A prompt typed in the Sky's New
  session card is still there the next time you open it, and ▶ on a route with
  no session says "Starting…" until the run begins.
- **The peer viewer and the guest bar rest while the window is hidden.** A
  failed Kill of guest links shows an error card.

## [0.14.21] - 2026-11-19

### Added

- **To-do is its own extension.** A **To-do** bar in the sidebar (show or
  hide it in Customize → Sidebar) with a count of what is open, **Open** and
  **Add**. The list opens as a window in the grid like any session: what
  needs you first, grouped by session, each with a chip that takes you to
  that session; drag to reorder; High / Normal / Low; details per item
  (links, and code blocks with a Copy button); a due time; and a History tab
  of what you finished or removed, with Restore. An item you check off stays
  where it is, crossed out, until you leave the list. The Assistant bar is now
  Chat · Instructions; the list is the same file, so the Assistant still
  reads and edits it and timed reminders work as before.
- **What you have to do by hand lands on the To-do list by itself.** A
  Verify waiting on you adds one item per step you are asked to check, a
  route parked on you adds one, and so does a team run's escalation. They
  close themselves when the wait ends, and come back after a restart.
- **Agents can add to it: `add_todo`, `list_todos`, `update_todo`** in the
  MindFlock MCP (40 tools now). An agent is told to add anything you must do
  by hand, one item per action, tagged with its session. Adding and listing
  never ask for approval. Ask any session to change an item ("mark the
  staging login done", "push that to Friday", "remove it") and it can, even
  when another session added it.
- Extensions can show a count on their bar (`badge` in the manifest) and,
  at host API level 2, focus a session (`ui.focusSession`,
  `ui.focusedSession`).

## [0.14.20] - 2026-11-19

### Added

- **Select several stops of a chain with Ctrl/⌘+click and Shift+click**, in
  the Sky and in a session's Route tab. Ctrl+click (⌘ on a Mac) takes a stop
  or group in or out; Shift+click takes every stop from the last one clicked.
  Delete / Backspace removes the selection (one Undo; it asks only when one
  of them is running). Drag any selected stop and they all move together;
  drop it on another stop and they move in the route, right after it, in
  their order (one Undo; stops that ran or are running stay put). On the
  Route tab the selection bar (Group, Save to the shelf, Remove) sits docked
  at the top, and Delete on a stop there no longer closes the session.

### Fixed

- **The ask pop-up goes away as soon as your answer is in.** It closes (or
  moves to the next question) the moment the server takes the answer: a
  dialog's option or a typed reply when the send succeeds, and Claude's
  question prompt once its last answer (the review's Submit, or the only
  question's answer) is sent. It no longer sits there reading "sending…"
  while the agent digests it. The steps before the last one still stay in
  the pop-up, a failed answer still stays with why, and the session's row
  still saying it asks for a few seconds does not bring it back; a new
  question from that session does.

## [0.14.19] - 2026-11-17

### Fixed

- **A session named like a branch can be closed again.** A Name with a `/`
  (e.g. `feature/sc-26339/v2-spelunk-1`) made a session whose every
  per-session request missed its route (a title is one URL path segment), so
  its X did nothing and its status stuck on Working. Such a Name now becomes
  `feature-sc-26339-v2-spelunk-1` at create, and a session already named that
  way is renamed at server start — even with its agent running (tmux keeps
  it, and its MCP server's old, `%2F`-encoded name still reaches it).
- **Finished workers of a session on a route close themselves again.** A
  worker whose parent was flying a route was held open for the WHOLE route,
  so reviewers and helpers an agent stop spawned sat idle in the rail for
  hours while the route waited at a later stop (e.g. on PR comments). Now a
  route holds a worker only while a stop that is running (or parked on you)
  still waits on it — it names it among its workers or reviewers, or it is
  the stop the worker was spawned during. Past that stop, a finished worker
  closes by the ordinary rules (reported done, idle, work merged, grace
  window).

## [0.14.18] - 2026-11-17

### Added

- **An epic's stories talk to each other.** The lead's playbook now names
  every story's worker session (its slug, `sc-<id>`) up front, and each
  worker's note lists its sibling stories by title and tells it to settle a
  shared interface with them directly, cc'ing the lead on any contract change
  and answering their questions. A story started later is announced to the
  running workers. The lead still owns PRs, ordering and the status table.
- **`send_message(to="siblings")`** sends to the other live children of
  your parent session. It errors when you have no parent or no live
  siblings.

### Changed

- **PR intake reads every comment and replies to every one.** Your open PRs
  were only scanned for unresolved review-thread comments and "changes
  requested" reviews; now the PR's conversation comments and "commented" /
  "approved" reviews with a body (where a bot's findings outside the diff
  range live) count too. Pure noise is dropped: auto-generated summaries
  with no findings, status/approval-only notes ("LGTM", a deploy notice),
  and anything you already answered with a newer reply. Both the first pass
  and every later round now make the session reply to EVERY request — done
  (what changed + the commit sha), pushed back (why), or waiting on you — in
  its own thread for an inline comment, in one PR conversation comment for
  the rest, with the exact `gh api` commands in the prompt; its summary
  links each reply. The first pass commits and pushes like a round does.
  New bookkeeping ids `b:` (review body) and `i:` (conversation comment);
  existing `c:` / `r:` state stays valid (docs/pr-review-rounds.md).
- **One owner for a PR's comments, the same handling either way.** A
  route's `reviews` stop now reads the same requests as PR intake
  (conversation comments and review bodies included, noise dropped), keys
  them the same way, and sends the same prompt — every request gets a reply;
  its `reply_declined` option is superseded (always on, still parsed). While
  the PR's branch session flies a route whose `reviews` stop isn't passed,
  the route owns the comments: the pipeline hands nothing over and records
  them. After it, PR intake owns new ones, and whatever the stop delivered is
  never sent again. The pipeline asks `GET
  /api/sessions/by-branch/review-owner` before every pass; the hand-off
  answers `{"how": "flight"}` without queueing as a second line. Older
  servers and pipelines keep working as before.
- **Verify hands a person only product steps, ready to paste.** The
  self-verify prompt (both walks) now says a person's step is only what a
  user does in the product's own interface — a chat command, a button, a
  page, a look at the result. Terminal, CLI, MCP, log/metrics/cloud-console,
  database and file-edit work is the agent's, including any setup the
  person's step needs and reading the proof; no decisions or chores, one
  action per step. A step gets an optional `paste`: the exact text the person
  pastes, concrete values looked up and filled in (never `<placeholders>`),
  and the agent's reply puts each one alone in a numbered fenced block. It
  survives the results-file read, rides `verify.human_steps[].paste`, prints
  as inline code in the PR comment, and shows in a monospace box with a
  **Copy** button (*Copied* for a moment) on the pane's verify row, the bell,
  a Verify stop, the Verify card's rows and the phone.

### Fixed

- **Agent panes no longer jitter until you scroll.** The server builds the
  Ctrl+F index of an idle agent pane ahead of time by making its window tall
  and paging through the history, and it did that on a pane one screen was
  watching, relying on the browser to freeze the view meanwhile. The freeze
  reached only that server's own browsers: with two servers on the same
  sessions, or a slow event loop, the pane on screen jumped through its
  history until a scroll (human input) cancelled the sweep. The ahead-of-time
  index now runs only on panes with no screen attached, and a screen
  attaching cancels one in progress; a watched pane builds its index when
  Ctrl+F opens, as before.
- **A failed or timed-out launch never cancels a live session's route.**
  0.14.16 made a failed launch cancel only the route it armed, but the
  pipeline's cancel itself never checked whether the session was there: a
  start that timed out while its session came up anyway (or that lost a race
  to another launch on that route) still cancelled the route of a live
  session, which then sat with no route until started by hand. The cancel now
  leaves the route alone whenever a session of that title is in MindFlock's
  state, the way the server's Intake starts already did.

## [0.14.17] - 2026-11-16

### Fixed

- **The Memory popup no longer spills past its edge.** A long "Why" line
  (e.g. "Every running process stalled on memory 42% of the last minute")
  could not wrap, so it widened the machine table past the popup and cut off
  every value on the right. Pressure and Why now wrap inside the popup's
  width, and labels stay on their first line.
- **Your other devices stop flickering.** One unanswered 2 s hello probe
  (every 20 s) marked a device unreachable, and one failed session-list fetch
  (every 5 s) dropped its list, so its sessions blinked out of the rail and
  came back. Both happen on a tailnet link through a DERP relay (WSL2 behind
  Windows' NAT never gets a direct path). Now a device has to miss two sweeps
  in a row (~20 s of silence) before it shows unreachable, the probe waits 4 s,
  and a fetch that gets no answer keeps the last good list for up to three
  polls (~15 s). A device that answers with an error still drops its list at
  once, and Refresh in Your devices still reports a miss straight away.

## [0.14.16] - 2026-11-14

### Added

- **Finished sub-sessions close themselves.** A worker an agent spawned
  (`spawn_session`, a team run's split, Flock mode) used to sit idle in the
  rail after it reported, looking like live work, until its orchestrator
  remembered `kill_session`. A server sweep (`backend/web/core/auto_close.py`)
  now CLOSES it — agent stopped, worktree and branch kept, in Recently closed,
  never deleted — once it reported done or failed (not blocked), sits idle
  with nothing waiting for it, and its work is merged into its parent's HEAD,
  has no commits of its own, or its PR merged or was closed; 10 minutes after
  it finished (`general.auto_close_grace_minutes`) and while nobody has it
  open or typed into it. Never a session the person started, an intake
  session, an in-place, peer-shared, team-run or routed one. Unmerged work
  stays open; a worker whose parent was closed with its work unmerged is kept
  and flagged *parent closed — review or close*. The toast *Closed 2 finished
  workers of “lead”* carries Undo (reopens them, Keep open); a worker's ⋯ →
  Keep open opts it out; Settings → Agent orchestration → *Close finished
  sub-sessions automatically* (`general.auto_close_children`, on by default)
  turns it off. One server per config dir runs it (a lease), judging "gone"
  by `state.json`. The MCP instructions now tell orchestrators finished
  workers close themselves (`kill_session` still works).

### Changed

- **Recently closed on the phone shows every device.** With other devices
  connected over the tailnet, the sheet lists their closed sessions too,
  newest first, each named by its device; **Reopen** brings one back on the
  device it was closed on. A device that doesn't answer gets one line
  (*couldn't reach Mac-mini*) instead of blanking the sheet. The device relay
  forwards the list and the reopen (one id, nothing else under the route).
- **The New session dialog says so when the Folder is your whole home
  folder.** The agent works on everything in the folder it is given; a line
  under the field suggests picking (or creating) a project folder inside it.

### Fixed

- **Two servers no longer run two ticket pipelines.** The pipeline's
  singleton lock was per directory, so two servers sharing one `~/.mindflock`
  from different directories each ran a pipeline: both launched the same
  ticket, and the losing launch cancelled the live session's route. The lock
  now lives in the MindFlock home (`pipeline.lock`, `$MINDFLOCK_HOME` moves
  it); the old per-directory lock is still taken, so an older pipeline keeps
  excluding a new one. The second server reads the other pipeline as running
  (`/api/mindflock/status` → `other_server: {pid, port}`) and never restarts
  it as its own stale child.
- **A failed launch only cancels the route it armed.** The pipeline and the
  Intake starts (tickets, issues, PR review) cancelled whatever route sat on
  the session title when their create failed — including one another launch
  armed for a session that was already live. Now only the attempt's own route
  is cancelled, and a create that failed because the session went live
  meanwhile is "launched elsewhere": logged, nothing cancelled, the ticket
  recorded `skipped`, not `failed`.
- **A launch that waited re-checks before it goes.** An automatic launch held
  for launch spacing or memory now re-checks, before arming anything, that no
  session of that title exists and that the ticket is still in its ingest
  state and unclaimed; otherwise it backs off (`Not launching …`).
- **Native Windows: an engine update no longer destroys the engine.** The
  0.14.15 auto-update ran `uv tool install --force` while the server, the
  session host and the sessions' MCP servers ran from the engine's venv;
  Windows refused to delete their files, uv stopped halfway, and the engine
  was left without its `Lib` folder (`mindflock --version`: "No module named
  'backend'", `uv tool list`: "Failed find package"), while the old server
  kept serving until its next import 500'd. Every Windows update path
  (the desktop app, `install.ps1`, `mindflock update`, Settings' in-app
  update) now builds the new engine beside the running one, moves the live
  venv aside (Windows allows renaming what runs) and installs from the warm
  cache, checking the result and putting the old engine back on any failure.
  Running sessions keep running through it. See docs/windows.md, "Updating
  the engine on Windows".
- **Native Windows: `mindflock.exe` is no longer held open by every
  MindFlock process.** `importlib.metadata` kept a zip handle on the shim
  (`sys.path[0]` under uv's trampoline) for the life of the process, so a
  running server blocked replacing it.
- **Desktop app (native Windows): a broken engine is detected and repaired.**
  After a failed engine update the app checks the engine itself; a broken
  one is never left serving — the server stops, the install runs again, and
  if that doesn't fix it the window shows "MindFlock's engine needs a
  repair" with a one-click reinstall. The automatic update waits on Windows
  while any session is working (no two-hour cap there).

- **Windows: "Create this folder" in the New session dialog works.** It cut
  the path at `/` only, so `C:\Users\you\snake-game` went to the server as
  parent `/` and the whole path as the folder's name, refused with "folder
  name must not contain a path" — the folder could never be made from the
  dialog. Every path split in the New dialog now cuts at `/` or `\` and keeps
  a drive root (`C:\x` → `C:\` + `x`): the folder picker's walk up to the
  drive, the agent field's `C:\…\claude.exe`, the folder names on the run
  list and the route builder, `~\…` Tab completion, and "already editing this
  folder" (which also ignores case on a Windows server).
- **No "untitled" row flashes on New session.** With the Name left empty,
  the row shown while the create is answered was called "untitled" until
  the real one (named from the task, e.g. `make-me-snake`) replaced it — and
  a failed create left an "untitled" row that came and went. It is now named
  as the server will name it, the name the dialog previews, and becomes the
  real row in place when the create answers (renamed there if the server
  numbered it `-2`). With nothing to name it from, no row is added: a
  "Creating…" note shows until the session appears. The flight builder's
  create does the same, from a `C:\…` folder as well.
- **A server error says what went wrong.** A route that raised answered a
  bare "Internal Server Error": the dialog could only say "MindFlock hit an
  error (details in the log)", and the log said only `-> 500` (the
  traceback went to the server's stderr). The answer now names the
  exception, and its traceback is in `mindflock.log` (Settings → System
  logs). When MindFlock's own code can't be imported — its install was
  damaged under the running server, as a failed engine update on Windows
  did — New session and the rest say "MindFlock's engine install is
  damaged" and how to reinstall it.
- **Closing the agent sign-in window never fails.** Its teardown of the
  login terminal answered 500 when the install was damaged (a lazy import
  outside any guard); anything it trips over is now logged instead. The
  memory gate's look at running agents no longer fails a New session when
  the session host can't be asked.

## [0.14.15] - 2026-11-12

A stability release: no new features. Three weeks of fast feature rounds
(routes, Verify, voice, the memory gate, the Windows port, guest links) were
read end to end for defects, and what was found is fixed here, each fix with
a test that failed first.

### Security

- **Guest links: four allowed calls are narrowed to the link's sessions.** A
  guest could paste a file into any session's folder by naming it (or, naming
  none, into the owner's config folder) and read that folder's path in the
  answer; send a message that appeared to come from any of the owner's
  sessions; read a shared sub-session's parent (its status, branch, last
  report and their messages) in the family thread; and list the owner's
  other devices with their tailnet addresses. Each now answers for the
  link's own sessions only, with the same `403 not part of your invite`.
- **Turning the access gate off takes the public guest link down.** The
  tunnel fronts the whole server; it kept running after the gate was turned
  off, so anyone holding a guest URL could reach the machine with no token.
  It now stops within a second, and never starts while the gate is off.
- **Narrowing or revoking a guest link takes effect on an open stream.** The
  events stream kept sending the removed sessions' events until the guest
  reconnected.

### Fixed

- **Windows desktop app no longer starts itself as the server.** On a
  Windows computer where the MindFlock engine was not installed yet, the
  app looked for `mindflock` and found its own `MindFlock.exe` (Windows
  ignores case, and the search starts in the app's own folder). It then ran
  that as the server, which only opened a second app window that quit at
  once, so "Starting the MindFlock server…" never finished and the server
  log filled with GPU-cache errors. The app now skips its own exe and any
  other copy of the desktop app, so a missing engine shows the install step
  as it should.
- **"Needs you" no longer lists things nobody can act on.** The bell, the
  Sky badge and the drawer said "3 need you" with every session closed.
  Found and fixed:
  - A verify check made before the merge and left "blocked — needs you"
    stayed in the list for days after its session was closed. It counts now
    only while the work has shipped, or a session it covers or that walked
    it is still open. It stays on the Behaviors board.
  - A check whose agent was still walking when its session closed ("in
    progress: re-walking now") read as handed to you. Progress of a run that
    never reported now reads as not checked.
  - A session whose PR was squash-merged sat as "pushed — ready for PR"
    until it was closed (a squash leaves the branch's commits beyond the
    base for good). The row now knows the branch is exactly the commit its
    merged PR was at.
  - A verify checker's own agent going offline, idling or asking a question
    counted, though checkers are kept off the rail: "needs you" about a
    window nowhere to be seen. On the phone too, and in "what needs me".
  - A team run that finished while paused for budget kept its "Raise budget
    / Stop" row forever.
  - A route waiting on you whose session was closed showed as two rows, and
    neither could end it: Retry failed again and the name selected a session
    that no longer exists. The bell and the Sky now say the session is
    closed and offer **Stop the route**.
  - A route on another of your devices carried Done / Skip / Retry buttons
    that posted to this machine and failed.
  - With two servers on one machine, a question dismissed through one came
    back through the other, and every phone push arrived twice.
  - A session of another device that answered with an error, or went to
    sleep, kept its last session list as if it were current.
- **Routes.**
  - A route sat "running" forever when the server died in the middle of a
    stop's action; the next server now takes the action over once the mark
    is stale.
  - Retry on a halted group re-ran a member that had already finished while
    the failed one sat; and with two failed members, retrying one let the
    route run on with the other, which nothing would ever retry. A group now
    stays halted until each failed member is retried or skipped.
  - Carry on at the end of a route landed it without asking for the checks a
    Verify stop (ask at the end) still owed.
  - A server on an older build dropped any stop whose kind it did not know,
    moved the route past it, and erased it from the shared store for every
    server. Such routes are now kept exactly as stored.
  - A webhook that fired while a trigger pass was fetching could start the
    same route twice; a scheduled route could fire on both servers.
  - An error while judging a stop was only logged, every pass. It is now the
    stop's own note.
  - The whole route store (every finished route it keeps) was rewritten for
    every active route on every pass, about 160 ms each. The lease is now
    refreshed a few times a minute.
  - Removing a group box removed every stop that shared its id anywhere on
    the route. Removing or moving the stop a Loop repeats from left a Loop
    that could only fail at run time; the edit is now refused with a
    sentence naming the Loop.
  - A rename and a start-on change sent together kept the rename when the
    other half was refused. A number option of `Infinity` was a 500. A Test
    stop expecting a failure passed when its command could not run at all.
  - In the Sky: a refused edit put back the whole list of routes as it was
    before the press, undoing other edits and polls; Delete with a stale
    selection closed the focused session instead of removing the stop; Skip
    on a paused route also sent Carry on and popped "already finished" at
    the last stop; "Let the agent fix it" was offered on a route with no
    session; a stop picked from the palette opened on a temporary id and
    closed under you; Undo sent a removed stop to the end where the server
    would have taken it back in place.
  - Intake: "Start together" kept picks for tickets already started, and
    two epics starting at once showed one "Starting…".
- **Starting sessions.**
  - A queued start whose server stopped and did not come back simply
    vanished. A running server now takes those starts over, and one it
    cannot carry out ends as a failed start with its reason.
  - A worker held "after" another whose start failed waited forever, shown
    as "(not started yet)". It now starts, and says so.
  - Four places let a start through the memory gate and never took the
    admission back when the start then failed, so a phantom agent read as
    "warming up" and held back the starts behind it.
  - A closed or deleted session's queued relaunch stayed in the queue; its
    port block and its raised budget were never released, so a session
    reusing the name inherited them.
- **Verify.**
  - A checker's check before the merge that died marked the unmerged work
    as shipped.
  - The whole store was rewritten once a minute per waiting plan (and every
    few seconds during a run) even when nothing had changed, which also
    threw away the per-row cache.
  - The server and the UI disagreed about which run is the current one.
  - A first answer that was also the last thing owed did not tell the route
    waiting on it.
- **Voice.**
  - Phone: tapping Send mid-phrase sent the fast recogniser's live guess
    and dropped the accurate text. Send now waits for the accurate words.
  - Phone: a stopped upload's 45-second timer aborted the next phrase;
    words typed while a send was on its way were cleared; turning voice off
    while the screen lock was being granted left the screen awake.
  - "The first one" after a session in the list had closed picked the
    second.
  - The ask pop-up's mic kept capturing when a hold was cancelled by a
    scroll.
  - Server: pages that loaded during a text-to-speech outage were kept
    forever; a failed Moonshine install stayed "running" until a restart; a
    dropped stream kept its native engine stream; a slow model download was
    started a second time.
- **Windows (native).** One refused connection made the client treat a live
  terminal host as gone and start a second one; a message pasted into a pane
  the person had scrolled up in was silently lost; attaching after the
  history was cleared failed; a long unterminated escape sequence froze
  every pane; scrollback used about a gigabyte per session at the largest
  history setting (now under a third of that).

### Changed

- `GET /api/instances` rows carry `pr_merged` (see docs/web-api.md).
- Removing or moving the stop a Loop repeats from answers `409 loop_target`.

### Removed

- Code nothing called: `perchBadge`, `needsYouFlights`, `getDiffMode`,
  `undoPayload`, `pendingDiagnostics`, `voiceWordsDefault` (frontend);
  `voice_router.list_say`, `worker_order.forget_parent`, winmux
  `Term.total_lines` (backend).

### Tests

- Five browser journeys fly a route end to end on a real server: wait for
  me, Done, land; closing the session a route waits on; a failed stop,
  Retry, Skip; pause, carry on, stop; a server restart under a waiting
  route.
- Four tests that failed "at random" were fetching the owner's real Claude
  usage with the real token and failed whenever the 5-hour window was full;
  two failed only inside a MindFlock session because they inherited its
  server's port; one timing test compared two clocks.

## [0.14.14] - 2026-11-12

### Fixed

- **Dictation follows you to another session.** Start talking into one
  session, then click (or otherwise switch to) another, and the words used
  to keep going into the first one. Now the next words go to the session you
  are looking at, and the caption says "Now typing into <name>". What was
  already typed stays in the first session's field, unsent. A phrase you
  were in the middle of is ended and finishes where it began, so nothing is
  split across two sessions. Listening into a text box, or to the assistant,
  does not move.

## [0.14.13] - 2026-11-12

### Fixed

- **The mic no longer turns red before recognition can answer.** On a busy
  machine the speech models could be "loaded" but swapped out, so the mic
  went red, you spoke, and nothing was typed while the first words waited 10
  to 40 seconds. Now a press, a hold or the wake word first asks the server
  to prove recognition answers (a short real pass through each model). If
  that takes more than a quarter of a second the mic shows a grey dashed
  ring and **Getting ready…** with the caption "Getting ready — wait for the
  red mic", and turns red only when the server says ready. Letting go early
  says "Recognition was still getting ready — try again in a moment", and a
  failure says why instead of ending silently. While the wake-word standby
  is on, the server repeats the pass about once a minute so the models stay
  answerable. This is the desktop mic; the phone page is unchanged.

## [0.14.12] - 2026-11-12

### Fixed

- **Voice no longer mistakes what you dictate for a question to MindFlock.**
  With a session open, a question like “where do the tickets get picked up”
  or “why doesn't auto ingest PR do the review flight” is typed into that
  session, even when it mentions sessions, PRs, settings or other MindFlock
  features. To ask MindFlock, say its name first (“MindFlock, …”) or
  “help: …”, and the caption tells you so when a question was typed. A
  sentence that starts with the name, like “MindFlock should restart the
  server when…”, is typed too. It goes to the assistant only when you say it
  TO MindFlock, with a pause after the name or a request after it
  (“MindFlock, what needs me”, “hey MindFlock open settings”). With no
  session open, questions are still answered from the docs.

## [0.14.11] - 2026-11-12

### Fixed

- **A Reviews stop sends the comments that were already open.** Started on a
  PR that already had review comments, the stop used to treat them as dealt
  with. It ended "no rounds, quiet" with them still open, and the verdict
  then found them. Now they go to the agent as the stop's first round. The
  exception is a session whose first prompt was built from them by Intake:
  the stop doesn't send those again.
- **A required reviewer must review the latest commit.** "Waits for
  CodeRabbit" used to be satisfied by a review CodeRabbit posted days
  earlier, so a short quiet window could end the stop before CodeRabbit had
  looked at the commit the route just pushed. Now the reviewer has to review
  the PR's current commit within its wait time, and again after every push
  the stop makes, before the quiet window can end the stop. "Review skipped"
  and rate-limit notices don't count as a review, and when the stop fails
  for a person it says what the reviewer posted instead.
- **A Reviews stop that can't read the PR's comments no longer passes as
  quiet.** When no pull request could be found for the branch, or GitHub
  couldn't be asked, the stop used to wait out its quiet window and finish
  as if nobody had commented. Now it says why it can't read them, and after
  5 minutes it fails so you can fix that and retry.
- **A review stop's reviewer that sends an empty report is not a pass.** It
  is treated like a reviewer that sent no report: its last reply is read,
  and if that holds no verdict another reviewer is asked. If none answers,
  the route stops for you.
- **The agent is told what the route already did.** A review that passes
  runs in its own reviewer session, so the route's agent never saw it. When
  a later stop asked the agent to record which reviews were done, the PR
  description said the security review had not been conducted. Now each
  Agent stop's prompt, and a Reviews stop's first round, ends with a short
  "Route so far" list of the earlier stops and how each one ended, for
  example "Claude security review: done, no findings".

## [0.14.10] - 2026-11-12

### Added

- **A route picks up where it left off.** Start a saved route on a session
  that an earlier run of it already worked on, and it carries on at the stop
  that run had reached, and says so: "Carries on at Push — where it stopped 2h
  ago (its session was deleted)", with **Start from the beginning** and
  **Start at another stop…** beside it. **Start at…** on a saved route starts
  it at any stop you pick. Carrying on never skips a stop the earlier run did
  not fly, and never sends a prompt the agent already got. A route that was
  cancelled, halted or finished has **Fly again**, which starts it from the
  stop it stopped at, on its own session, on the session that holds its
  branch, or on its closed session, reopened. `POST /api/flights/check`
  answers `resume`, a start takes `start_at: "resume"`, and there is `POST
  /api/flights/{id}/again`, `mindflock flight again ROUTE [--at STOP]`,
  `mindflock flight start ROUTE --at STOP|resume` and `control_flight` with
  `op: "again"` for agents.
- **A Verify stop can keep the route moving and ask you once, at the end.**
  Its new **When it needs you** setting is *Wait here* (as before, and still
  the default) or *Carry on, ask me at the end*. With the second, the checks
  only you can do are kept on the route ("2 checks owed to you at the end")
  while the reviews, the pushes and everything else behind the stop get done.
  The route then asks for all of them in one place: at its next Wait for me
  stop, or at a **Your checks** stop it adds before the first stop that can't
  be undone (a merge, a landing), or before it finishes. Done confirms them.
  Say one didn't work and the route goes back to that Verify stop. It never
  merges or finishes with a check still owed.
- **A review stop has its own number of fix rounds**, and a say in what
  happens after the last one. **Fix rounds** (default 3) is how many times
  findings go back to the agent. **Findings still open after the last round**
  is *Ask me* (the route waits on you with **Give it another round** and
  **Carry on**) or *Carry on (keep them on record)*.

### Changed

- **A review stop settles instead of going around forever.** The first
  review reads the whole change. Every round after it is a follow-up: the
  reviewer gets the earlier findings, checks that each one was fixed or
  answered, and reads only what the fixes changed. It raises something new in
  code an earlier round already read only when it is severe. Before, every
  round was a fresh review of everything, so each fix gave the next reviewer
  new code to object to; one route took 17 rounds and six Retry presses.
  Reviewers are also asked only for findings that should block the merge.
- **Out of fix rounds, a review stop asks you; it no longer halts.** The stop
  waits on you with the findings that are still open, in place of a failed
  stop that needed Retry.

### Fixed

- **Starting a ticket again no longer dies on "branch … is already checked
  out".** When the ticket's branch is already in a worktree, the route moves
  onto the session working there, or reopens the closed session that kept it,
  and carries on from where the work stands. Nothing is deleted to make room.
  If no session can take the folder over, the message names the one to close.
- **A reviewer that crashed is no longer the agent's problem.** A reviewer
  that did not finish, could not start, or ended without a verdict is replaced
  by another one, twice if needed. The agent is not asked to "fix" it and the
  stop's fix rounds are not spent on it.
- **A review that ended without a report no longer passes silently.** The
  route reads the reviewer's last reply for its verdict, and asks another
  reviewer when there is none.

## [0.14.9] - 2026-11-11

### Added

- **Any session can direct any other.** An agent can type into another
  session's prompt right away (`send_message` with `delivery: "now"`) and
  start, steer or edit a route on it, without being its parent. So one
  session can run the rest. Answering another session's dialogs, closing or
  deleting it and merging its PR still need it to be that session's own
  worker (or the MCP scope **All**). Read-only agents can do none of it.

- **Workers on every prompt now lets the agent decide where each prompt
  goes.** Keep sending ideas to one session. A small follow-up, its agent
  does itself. A big one it splits across workers and merges back. A separate
  idea it starts as its own session, in its own worktree, on its own branch
  off the base branch, and tells you where it went; that branch is never
  merged into the session's. Agents get this through
  `spawn_session(separate=true)`. **Ask for workers once** still asks for
  workers. Settings → Agent orchestration → **Let the agent decide where each
  prompt goes** turns it off (`general.workers_decide`), and every prompt
  asks for workers again. Sessions already in the mode get the new words at
  the next server start.

- **Your own instructions for every review round.** A route's Reviews settle
  stop has a new **Also, every round** box: whatever you type there goes to
  the agent with each batch of review comments, for example "re-run your
  code review before the push" or "reply on the PR to comments you decline".
  A **Reply on the PR to comments it declines** switch asks the agent to
  answer each comment it won't act on, on the PR, with the reason. Both are
  off by default, and the round's prompt is unchanged until you set them.
- **Verify asks what it should prove, right in the pane.** Verify on a
  session's ⋯ menu (or **Verify again** on its pane row) opens a small form in
  the pane: *What should it prove? (optional)* and, when the repo has Verify
  environments, a **Where** pick. Enter starts it, even empty. Work that has
  not shipped is checked on its own branch, not on a deployment.
  `POST /api/instances/{title}/verify` takes `{notes?, environment?}` and
  answers `session` and `queued` (the check waits for the agent's turn to end).
- **Dry run a route against the server's own check.** `POST
  /api/flights/check` takes the body of a start and creates nothing. It answers
  the stops as they will run (with the ids the server gives them), where the
  route starts, which stops it skips and why, the session's current route, and
  every problem with the field to change. `start_flight` with `dry_run` uses
  it. A real start runs the same pre-check first and refuses before anything
  is created: a mistyped Verify environment (the answer lists the repo's), a
  branch another live session holds, a Ship stop on a session that shares its
  folder or is a copy window.
- **Route commands in the CLI.** `mindflock flight retry ROUTE`, `resume`
  (Carry on), `pause`, and `mindflock flight jump ROUTE STOP` (the stop's id,
  number or title). `mindflock flights` prints, under the table, why each
  route that is waiting on you, halted or paused stopped, and the commands that
  work from there.
- **Agents can start and answer Verify.** Two new MCP tools, `verify_session`
  (`title?`, `notes?`, `environment?`) and `confirm_verify` (`title?`,
  `verified`, `note?`), act on the caller itself or a session it manages (37
  tools now). `edit_flight` takes `edit: [{step, title?, config?, on_fail?,
  when?, halt?}]` and a session `title`, and checks the whole request before
  writing anything; `save_flight_plan` takes `id` to replace a saved route,
  keeping its trigger and description unless new ones are given.
- **Answer Verify and routes from the phone.** The phone page's session sheet
  (⋯ or a long press) shows what the session's Verify or route waits on, in
  the server's words, with your steps and what to look for. It offers Confirm
  verified, Not verified… (with a note for the agent), Verify / Verify again,
  Let its agent fix it and Stop verifying; Retry and Skip on a halted stop,
  Carry on on a paused route, and Done on a Wait for me stop.
- **A "Verify needs you" notification**, on by default, says what to check
  and confirm.
- **Save and edit routes on the Sky.** A session's route menu has **Save as a
  route…**; a route with no session asks for its name before saving; a line
  that came from a saved route offers **Save to “<name>”** and **Save as a new
  route…**; a saved route's menu has **Edit its stops**, which puts an editable
  copy on the Sky with a Save button. Every save says that routes already
  running keep their own copy.
- **Run the PR review on any open PR.** "Run PR review" on a session (its
  ⋮ / ⋯ menu) and "Run PR review" on an open PR in Intake → GitHub PRs run
  the route chosen in Settings → Workspace → *PR review route*
  (`flights.pr_review_plan`). A session with no route starts it; a session
  already flying a route gets the review stops spliced in after its current
  stop (before any Push/Reviews/Land ahead; stops it already has are not
  added twice); a PR with no session gets one on its branch, then the
  review. The session's own agent does the fixes. Also `POST /api/pr-review`
  and the MCP tool `run_pr_review`.

### Changed

- **Verify uses one set of words and opens one place.** The session's pill,
  the Verify card (now titled "Verify", with a one-line tally such as "4 passed
  · 1 failed · 1 needs you"), the verdict chip, the Ship menu's single
  **Verify** entry and the bell use the same words, and each opens the
  session's Verify steps. Progress reads "3 of 5 steps done". Bell rows are
  titled "Verify failed — <session>", "Verify needs you — <session>" or "Verify
  blocked — <session>". Each step on the card shows its result, who answered
  it, the full evidence and why it is blocked.
- **The pane shows where Verify is.** While it runs, its row reads "Step 4 of
  5: <step>", adds "· quiet 3 min" after two quiet minutes, reads "Waiting for
  <session>'s turn to end" while the check is queued, and says when the
  agent's results file can't be read. **Steps** and **Stop verifying** ("the
  session keeps running") are on the row. A passed Verify reads "All N steps
  passed".
- **Confirm step by step.** With more than one step for you, mark each ✓ or ✗
  (a ✗ needs a note). A person's answer keeps the agent's note beside it, and
  one failed step fails the check. A sign-off with no steps for you reads
  **Sign off** with the agent's own line. A step the agent left for you says
  why ("the agent couldn't: …"). **Not verified…** tells the session's agent
  what you found.
- **"Let its agent fix it".** A failed Verify hands the failed steps, with what
  was expected and what was seen, to the session's own agent, which fixes them
  and verifies again when its turn ends. **Fix in a new session** is under ⋯.
- **A failed or blocked Verify stays** on the session until you verify again
  or press **Dismiss** (`POST /api/test-plans/{id}/dismiss`); only a pass fades
  after 10 minutes.
- **Verifying again starts where it failed.** A new check re-checks the last
  check's failed and blocked steps first, under their ids, and keeps a
  person's earlier passes. An agent's "pass" with no evidence counts as
  blocked; the prompt says what counts (the command and its output, the URL and
  what was on it, the log line).
- **Verify stops on a route say what they do and never stick.** Who reads
  "Agent, then me" (the route waits on you only for steps a person must do),
  "Agent only" (the agent attempts every step itself with evidence; the route
  waits only if something ends blocked or failed) or "Agent, then my sign-off"
  (the route always waits for your confirm). Where is picked from the repo's
  environments. A check that couldn't finish, can't be read, or couldn't start
  for memory parks on you with the reason and **Retry** / **Skip**; Retry no
  longer answers "nothing to retry", and Done there checks again. A memory wait
  says how long it has waited and asks you after 5 minutes (was 30). A check
  whose record is gone fails ("Retry starts a new one"). A failure names each
  failed step with "— saw: <evidence>". Done on a Verify stop is **Confirm
  verified** on a check waiting for your confirm, and never passes open steps.
- **A route that waits says why and offers an action that works.** A stop
  waiting on you keeps its own reason ("2 steps for you to check, then
  confirm") instead of turning into "needs you". A failure handed to you reads
  "Failed: …" with Retry, Let the agent fix it and Skip. A paused route offers
  Carry on and Skip on its stop and in the pane strip; one paused at a halt
  point shows in Needs you as "Paused at <stop> — Carry on" (a pause you made
  yourself does not). The pane's route strip leads with "Halted · <why>",
  "Needs you · <what>" or "Paused". A running stop's tile on the Sky says what
  it is doing now ("3 new review comments for the agent"); its settings are in
  its tooltip. Waits and reasons use one duration style ("1 h 30 min").
- **The stop dialog leads with why.** It shows the stop's state, the reason in
  plain words and what the stop asks of you, then the remedies with the one
  that usually works first: Retry, Carry on or Confirm verified. The settings
  fold under **Its settings**. The dialog closes once you act, and offers Carry
  on whenever the route is paused. Closing it with unsaved changes asks
  "Discard your changes?"; if the route reaches the stop while you edit, your
  text stays on screen to copy. A value the server refuses shows its sentence
  in the form instead of a pop-up, and a Command stop with no command says so
  as you type.
- **Edit the stop the route is on** when it failed, or when the route is
  paused before it (at its halt point or by you) with nothing run yet. The next
  Retry or Carry on runs your edit.
- **Stop options explain themselves.** Every option says what it does, its
  default and its range, and number fields stay inside what the server
  accepts. "If it fails" explains each choice ("Let the agent fix it" tries up
  to 2 rounds before the route halts). A stop's form opens with one sentence
  saying what the route will do there. An Agent stop's CLI and Model show only
  when "Start a new session for this stop" is on; a Wait stop greys out How
  long once a time of day is set.
- **One name per action:** Pause, Carry on, Add halt point, Remove halt point,
  Add a stop, Jump here. Reaching a halt point pauses the route; **Halted**
  (red) means a stop failed.
- **The Sky follows routes that run with no session.** Their chip says Halted
  (with the reason), At your halt point, Paused or Needs you; their stops carry
  Retry, Skip, Done or Carry on; the Needs you view lists them, and pressing
  one in the drawer flies to it. The drawer says why each route waits, shows
  Loading… while it loads, and warns "Can't reach the server — this list may be
  out of date." instead of claiming nothing needs you. A paused route's frame
  is a calm dashed outline. The Sky's tools are **Select (V)** and **Pan (H)**.
- **Saving or starting a route refuses what it would have changed silently:**
  an option the stop doesn't have ("unknown option 'timeout' on a CI checks
  stop — it has: timeout_minutes"), a number out of range, a value that isn't
  true or false, or a choice not in its list. Call stops accept 2xx and ranges
  like 200-299 for the expected status; Budget refuses a limit it can't read;
  Ask someone needs a peer or a webhook. Every flights refusal names its
  `field`.
- **Starting a route on an existing session sends its Agent stops' prompts.**
  Only leading Agent stops with no prompt count as the work already done (one
  "skipped" line each in the route's history).
- **Notify stops say where the notification went** ("sent to your phone",
  "shown in the bell — phone notifications are off", or "not sent: <why>"), and
  the bell lists the notification (`flight.notified`).

### Fixed

- **Panes no longer jump around their history on alt-tab.** The repaint that
  runs when the window comes back no longer re-fits terminals, so it never
  sends tmux a size, and the Verify watcher sends one only when its size
  actually changed. Before, each return to the window resized the session
  between the watcher's size and the grid pane's, so the agent re-rendered.
- **A PR review starts as fast as a ticket: it reuses the repo's existing clone
  instead of cloning from GitHub every time.** The first review of a PR took
  40–100 s, because each PR got its own full clone. It now fetches just the PR
  (fork PRs too) into the repo's shared clone and adds a worktree, in a few
  seconds. Setup commands run once, not twice. The branch keeps its exact name
  (`Feature/X` is no longer lower-cased), and a PR into a branch other than the
  repo's base is diffed against that branch. Reviewing the same PR again
  reuses its branch. A closed review's leftover worktree is removed if it holds
  nothing new, or else set aside with its changes kept. The PR's own clone is
  now only a fallback: when a live session is on the branch, when no shared
  clone can be made, or when workspaces are set to `mode = "clone"`.
- **A route's Second opinion reviews the right repository.** On a ticket or PR
  started from Intake, the reviewer (and any worker a route starts) used to
  land in a copy of the folder MindFlock runs in, not the PR's repository, and
  could not see the change. It now works in the session's own checkout,
  starting from its latest commit.
- **A Second opinion that can't start no longer halts the route with "the
  reviewer did not finish".** The route skips names a closed reviewer's
  leftover folder or branch still holds. If a reviewer still can't start, the
  route starts one more under a new name. If that fails too, it stops for you
  with "couldn't start the reviewer: <why>". The agent is not asked to fix it,
  and no fix round is used.
- **A Verify whose agent's window closed shows "Verify blocked"** with the
  reason, instead of losing the check or showing the previous result, and no
  longer marks unshipped work as shipped.
- **Verify reads results files more forgivingly** ("passed", "ok", "failed",
  "skipped", steps without an id or actor) and says when the file can't be
  read. Only `"finished": true` ends a check.
- **An on-demand Verify that stalls** gets one nudge and is then closed as
  "Verify blocked" with the reason, instead of reading "Verifying" for hours.
  Cancelling, closing or deleting a Verify takes a check still waiting behind
  the agent's turn off its queue.
- **A Verify whose agent writes no steps** reads "Verify blocked — its agent
  wrote no steps" with Verify again, instead of an empty plan that sat in
  Needs you.
- **A push from an open session no longer spends a model call writing Verify
  steps**, and a finished Verify checker session is closed 15 minutes after its
  run ends.
- **One Verify is one Needs-you row**, not two or three.
- **A route stop that hits an unexpected error halts and says what went
  wrong** ("<stop> hit an error: …") instead of "carrying out" for 10 minutes
  and repeating.
- **A CI checks stop that can't read the checks fails after 5 minutes saying
  why**, instead of waiting an hour.
- **A stop whose "Only when" can't be read halts** ("edit or remove it")
  instead of running anyway.
- **Ad-hoc routes keep a Loop pointed at the stop its author meant**, and a
  start at the author's stop id.
- **A stop that needs you again after Retry, Jump or Loop notifies you
  again**, and a reviewer that never started says so ("couldn't start the
  reviewer: <why>").
- **A session that waited to start no longer loses its task.** An automatic
  start (an agent's `spawn_session`, a flight step, a schedule) is now
  checked before it waits, not when its turn comes: a bad base, a taken
  name, a full child limit or a broken `after=` answers at once. A worker
  spawned from a detached HEAD forks from the parent's commit instead of
  dying later with `invalid base_branch: HEAD`. Two untitled starts with the
  same first line get two names. A start that still fails after waiting
  leaves a "Couldn't start" row with the error and the task, tells its
  parent, and `wait_for_session` answers `failed_to_start`.
- **"Waiting for memory" only when it is memory.** The launch gate records
  why each start waits (`why`: memory, warming, cap, spacing, queue,
  restart) and the row, the rail bar, the gauge, the team-run badge, the
  CLI and the MCP results word it from that: "Starting shortly", "Waiting
  for a free agent slot", "Queued — 2 ahead". The memory notice and gauge
  show the reason behind a low reading. Waiting rows show how long and what
  place, and have "Stop waiting" next to "Start anyway" (which now asks
  first when memory is low).
- **Starts come sooner and survive more.** With room for three or more
  sessions automatic starts are 5 s apart instead of 20 s
  (`MINDFLOCK_AUTO_SPACING_FAST`). A start that fails no longer counts as a
  warming agent or delays the next one. A slow create no longer holds up
  the queue behind it. A server restart in the middle of a start no longer
  drops it, a waiting ticket start comes back after a restart, and two
  servers on one `~/.mindflock` no longer overwrite each other's queue.
  Queue changes reach the app at once instead of on the next poll.
- **Sessions going offline for no reason.** Closing a session could kill a
  live one whose name started the same way (`orch` took `orch-w1` with it):
  tmux kills, keystrokes, screen reads and attaches now match the exact name. One slow or failed tmux probe no
  longer reads as a dead agent: offline needs two definite misses, and a
  timeout changes nothing. An out-of-memory kill of one child process inside
  an agent's memory limit no longer stops the whole agent
  (`OOMPolicy=continue`), and an agent that does die that way says "out of
  memory (killed)" and revives like one. A boot no longer blames "the server
  restarted" for an agent that was already down.
- **Two servers on one state folder agree on who is asleep or held.** The
  held and sleeping records are re-read when the other server changes them
  and saved by merging under a file lock. A session is never both; a hold
  wins. Only one server runs the idle-sleep sweep and the memory shield's
  shedding. "Put idle agents to sleep first" always says what it slept, and
  those agents say "memory was low".

## [0.14.8] - 2026-11-11

### Added

- **Team PR rules as a route.** The Review stop gains a mode: bugs (as
  before), security (a security checklist), or standards (the team's rules,
  given in its focus, govern the review). Findings handed to the agent must
  each be fixed or answered with a written rebuttal for the PR's
  description. Reviews settle can require a reviewer (`require_reviewer`,
  e.g. `coderabbit`): it waits for that reviewer's first review, fails "never
  reviewed — it needs a human review" after `reviewer_wait_minutes`, and
  exhausted rounds say "comments still open after N rounds — it needs a human
  review". A cookbook recipe puts it together (docs/flights.md "Team PR rules
  as a route").
### Changed

- **Voice commands trigger the first time, and a miss says why.**
  - *Said naturally.* A filler in front ("um", "so", "now", "okay so", "can
    you…") no longer turns a navigation command into typed words. Session
    numbers go to 99 and take "session number three", "row 2" and the
    mishearings "session to / for / won". Scrolling takes "scroll a bit up",
    "go up", "up", "bottom", "next page". "Switch the docs" and a close
    sound-alike ("switch to docks") switch when a session matches. "Stop it"
    interrupts when nothing is being asked (it still answers No to a
    permission dialog).
  - *The desktop asked the router too rarely.* Its own list of what may be a
    command had fallen about 45 phrasings behind the router ("take me to
    docs", "what's docs doing", "session ten"…), so those were typed. The
    desktop, the phone and the router are now pinned to one phrase list.
  - *The wake word, misheard or in one breath.* "Mine flock, open intake",
    "Mindful, I'll open settings" and the like now count as "MindFlock, …"
    when a request follows. From standby, "MindFlock, next session" in one
    breath wakes and does it; what is said right after the word, before the
    chime, is no longer lost; and the listen a wake starts takes its first
    phrase as said to MindFlock ("open settings" opens Settings instead of
    being typed into the agent).
  - *Nothing clipped.* The desktop no longer throws away the first 150 ms
    (and the pre-roll) of every listen, keeps 300 ms before a word's first
    loud block, and no longer turns short noise into empty phrases.
  - *Names from the better ear.* "Switch to <name>" waits for the accurate
    text instead of acting on the fast guess.
  - *Misses are captioned, never spoken.* "Typed — no session called docks
    (did you mean docs?)", "Typed — nothing is being asked", a router that
    did not answer in time, a wake that heard nothing.
  - *Phone.* "MindFlock, …" requests reach the assistant on the phone (what
    it cannot do there is captioned, not typed).

### Fixed

- **One out-of-memory kill no longer reads "critical" for 5 minutes with
  gigabytes free.** A kill now escalates only alongside another signal past
  its entry line, never a recovery-band hold. A person's start dialog names
  the real cause (e.g. a memory stall) instead of "critically low: 13 GB
  free. No room…", and the memory notice shows the reason.
- **The memory shield no longer puts idle agents to sleep when only Windows
  is critical** (e.g. commit charge): sleeping WSL agents doesn't give
  Windows memory back. New starts still wait.
- **Held workers:** a paused held worker isn't launched when its turn comes;
  deleting a worker in a serial chain hands its successors to what it ran
  after (no more stall); opening a waiting worker's pane says "waiting its
  turn — press Start" instead of starting it; a full launch queue puts the
  worker back to wait instead of reading it as finished; worker-order
  notices wake a sleeping session through the launch gate.
- **flights.json / plans.json** are locked across processes (server and
  ticket pipeline), so a route update is no longer lost.

- **A Verify that couldn't reach the session no longer loses the plan's
  steps.** When the hand-off failed (the session paused, over budget or
  unreachable), or the check was cancelled, given up on or closed before
  the agent wrote its own steps, the plan kept only your own steps. Once the
  session closed, the separate checker then refused with "no steps". The
  earlier steps now come back.
- **A stopped re-verify no longer brings back the previous check's "needs
  you".** Cancelling or giving up on a second Verify used to make the first
  one current again, now showing the new steps. Confirm then marked them
  passed for a check that never ran, and a flight moved on. The stopped
  check now settles as "blocked" with its reason.
- **Verify starts once.** A double click, or a flight stop and a row press
  together, opened two checks, sent the prompt twice and could delete the
  first check's results. The second press now answers "busy".
- **The background liveness check no longer cancels a Verify started while
  it was asking the remote.**
- **A Verify given up on after two hours shows its "blocked" pill** for 10
  minutes from when it stopped. Before, it counted from the start and never
  showed.
- **Waking a sleeping session for Verify waits for memory.** The Verify
  prompt and its close notice went past the low-memory launch gate. They now
  wait their turn, and the prompt stays queued until the session is up.
- **Session rows notice every Verify change.** Two same-size writes inside
  one coarse file-timestamp tick (seen on WSL) could leave a row's Verify
  pill one step behind.
- **A quick same-size edit no longer hides from the diff counts.** The
  throwaway index copy behind the change stat, Diff tab and Code Map got a
  fresh timestamp, which switched off git's check for files edited in the
  same second they were staged or committed: such an edit stayed invisible
  until something else rewrote your index. The copy now keeps the
  original's timestamp.

- **No more `sharedindex.*` files piling up in a split-index repo.** With
  `core.splitIndex` on, every diff poll wrote a new full-size
  `.git/sharedindex.<sha>` into your real repository (kept for two weeks).
  The throwaway index is now written whole, beside itself.

- **Starting a terminal no longer pauses the whole server.** The PTY spawn
  now goes through libc's own `posix_spawn` on Linux, which lets the rest of
  the server run while the child starts (Python's `os.posix_spawn` held
  every thread until it did).

- **The Assistant pane, the ticket log and the onboarding, settings and
  doctor helper terminals start their terminal off the event loop**, with
  the same two-at-a-time cap and 15 s deadline as session terminals.

- **Terminal clients and tmux no longer inherit stray file descriptors.**
  Any inheritable descriptor the server held was passed on to every PTY
  child, and a tmux server it started could keep it open indefinitely; the
  child now closes everything above stdin/stdout/stderr, as it did before
  0.14.4 moved terminals to `posix_spawn`.

## [0.14.7] - 2026-11-10

### Fixed

- **Voice says a Verify as a sentence, on the desktop too.** The phone's
  "what needs me" said "X is confirm verified"; it now says "X needs you to
  confirm it's verified" (and "failed its verify", "is verifying its work",
  "is verified"). The server's voice router had no Verify handling at all,
  so on the desktop a session waiting for you to confirm read as idle and
  was left out of "what needs me"; it now follows the phone.
- **The 0.14.4 and 0.14.6 notes below read as whole sentences again** (a
  merge had put a blank line inside every wrapped bullet).

- **MindFlock no longer writes your git index.** Its diff counts (the
  sidebar's change stat, the Diff tab, the Code Map's change set and commit
  message drafting) used `git add -N .` so new files would count, every few
  seconds, in the session's checkout. In a checkout you share with sessions
  running in place, that marked your new files intent-to-add (` A` instead of
  `??`) and staged deletions (`D `), and it raced your own git commands for
  `index.lock`. Those diffs now run against a throwaway copy of the index
  (`GIT_INDEX_FILE`) and give the same numbers; a polled `git status` takes
  `--no-optional-locks`. Entries an older version already left behind stay
  until you clear them (`git rm --cached <path>` for each ` A` file, or
  `git restore --staged <path>` for each `D ` file).

## [0.14.6] - 2026-11-10

### Fixed

- **Terminals and sessions work again on an install whose Python came from
  uv** (Debian bookworm, any system without Python 3.12). That CPython's
  `os.posix_spawn` has no `setsid=`, so since 0.14.4 every web terminal and
  login terminal there failed to open with `NotImplementedError: posix_spawn:
  setsid unavailable on this platform`; `mux.spawn_pty` now calls libc's
  `posix_spawn` with `POSIX_SPAWN_SETSID` itself in that case. With that, the
  engine's own PTY (`tmux new-session` at create, `attach-session` at
  restore) moves to `mux.spawn_pty` too, so nothing the server starts forks
  it. The bare-container quickstart now prints the server logs and a re-run
  of that spawn when it fails.

- **Developer tooling: running the test suite from a git hook no longer
  corrupts the repo.** git exports `GIT_DIR` / `GIT_INDEX_FILE` to hooks,
  and one test module captured them at import. Its tmp-repo `git init` /
  `git add` then hit the real checkout, leaving `core.bare = true` in
  `.git/config` and an index holding only a tmp repo's file.
  `tests/conftest.py` now scrubs every repo-redirecting `GIT_*` variable at
  import, and a new test runs that module under hook-style variables to keep
  it fixed.

## [0.14.5] - 2026-11-10

### Fixed

- **The login terminals and the ticket log stream no longer fork the
  server.** 0.14.4 moved the terminal clients to `posix_spawn`; the provider
  and `gh` login terminals and the ticket log stream still forked the whole
  server through ptyprocess (a fork holds the GIL, so a slow one under
  memory pressure froze every request). They now start through
  `mux.spawn_pty`, which gained `cwd=`. (The engine's own short-lived PTY at
  session create/restore still uses ptyprocess for now.) The terminal pump's keystrokes and
  teardown (up to 0.6 s of ptyprocess sleeps per pane) and the no-tmux login
  terminal's input and kill are off the event loop too.

## [0.14.4] - 2026-11-10

### Changed

- **A held worker starts its agent only when its turn comes.** An
  orchestrator's serial chain (`spawn_session` with `after=[…]`, overlapping
  fences, one or N at a time) used to start every worker's agent CLI at once,
  each then sitting at an empty prompt (~230 MB) until its turn. Now a held
  worker's session is made at once — worktree, branch, fence, queued task —
  but no agent runs (no tmux, no memory) until the order releases it. On
  release MindFlock fast-forwards its branch, starts its agent through the
  launch gate as an automatic start (it waits in the gate's queue while
  memory is short), and the queue types the task in once the agent is idle.
  Its row still reads *waiting · after …*; nothing revives it or holds it
  "offline after a crash", since it never ran. A person can still press
  Start to run it early; its task waits for its turn either way. The create
  answers `order.agent_deferred: true`.

- **Verify is the session's own agent checking its own work.** Verify no
  longer has a model write steps after the work is done and hand them to the
  agent to walk. It sends the session's agent one prompt — "verify the work
  you just did" — and the agent comes up with its own concrete test steps
  (real usage, not the unit tests it already ran), writes them to its results
  file, puts them on its todo list and works through them, recording each
  pass / fail / blocked with its evidence. A step only a person can do, it
  tells the person in its reply: what to do and what to look for. The session
  row carries the result as a pill (`verify`: `verifying`, `needs_you`,
  `passed`, `failed`, `blocked`; a settled one shows for 10 minutes). When
  there are steps for a person, the check waits on them: **nothing passes
  until a person confirms** (`POST /api/test-plans/{id}/confirm`, verified
  or not). `POST /api/instances/{title}/verify` starts it on any session, no
  plan needed. A route's Verify stop does the same: it waits while the agent
  verifies, parks on you while the check needs you, moves on when it passes,
  and halts naming the failed steps. The written checklist (and its
  one-shot author) is now only for a checker run after the session is gone.

### Fixed

- **Terminals no longer stay white until you scroll.** Nothing repainted a
  terminal without new output, so after the window was restored, uncovered,
  moved to another display or the GPU restarted, a pane could stay blank (white
  in the light theme). Every visible terminal now repaints when the window
  comes back (focus, visibility, `pageshow`), and the desktop shell
  invalidates the page on restore/show/focus/display changes and wake, and
  logs a GPU process restart ("GPU process gone") to main.log.

- **"That's all" at the end of a sentence no longer stops dictation.**
  Conversational stop phrases ("that's all", "done talking") stop listening
  only when said on their own; "make sure that that's all" is typed. Clear
  ones ("stop listening", "mic off", "pause listening") still end any phrase.
  The desktop, the phone page and the server read it the same way.

- **Opening a terminal can no longer freeze the server.** A session's terminal
  websocket spawned its `tmux attach` client (a `fork()` of the whole server)
  on the event loop; on 2026-11-10 that fork never returned and every request
  hung until the server was killed. The spawn now runs on a worker thread, two
  at a time server-wide, and gives up after 15 s: the pane shows *terminal
  attach timed out* and the socket closes with 1013 (new on the terminal
  websockets; a client should treat it as transient) while the server keeps
  answering. Keystrokes to the client and the detach (which slept up to
  0.4 s per pane on the loop) are off the loop too. And the client no longer
  forks the server at all: `mux.attach` starts it with `posix_spawn`
  (`mux.spawn_pty`), which copies no page tables and runs no Python in the
  child — a fork holds the GIL, so even on a thread it stalled every request.

- **Windows' commit charge no longer holds starts at 85 %.** A WSL VM
  commits its whole `memory=` size, so the charge sits at 75-85 % all day;
  "low" at 85 % made every new agent wait with 11 GB of headroom. It is now
  never a "low" signal, and critical only at 97 % of the limit (cleared at
  94 %), where an allocation can really fail.

## [0.14.3] - 2026-11-10

### Changed

- **The memory gauge reads real distress, not a share of "available".** It
  read critical with 9.7 of 24 GB in use, holding every automatic start and
  putting idle agents to sleep while nothing was short. Now `low` and
  `critical` rest on readings that mean the machine is in trouble: processes
  stalled on memory (PSI, `full` the strongest), swap being read back in at a
  rate (swap merely in use no longer counts, in the level or the launch
  budget), OOM kills, and an available floor that is genuinely small (the
  `general.memory_low_pct` / `memory_critical_pct` defaults drop from 15 / 7
  to 8 / 4, with 1.5 GB / 1 GB floors). Inside WSL, Windows reads on its
  commit charge (low at 85 %, critical at 90 % of its limit; hard paging is
  shown but never blocks on its own); its raw "available" no longer counts except under 256 MB, and
  its headroom is only a floor. A step up must hold 30 s before it counts, so
  one bad sample moves nothing, and the memory shield acts only on that
  sustained critical. Every memory message now names the signal: *memory is
  critical: processes stalled on memory 34% of the last minute*. Replayed
  over the last two days of memory history, today's 140 low/critical samples
  drop to 4 low (a real stall).
- **Verify walks in the session that wrote the work.** Once the behaviors
  are written, Check now (and a route's Verify stop) hands the steps to the
  ticket session's own agent: it puts them on its todo list, walks them, and
  you talk to it right there. No separate checker session, so no "couldn't
  start the check: memory is low". A separate checker is only the fallback
  when that session is gone; Cancel tells the agent to stop and never closes
  your session (docs/flights.md).
- **Voice stays on when memory is low.** Local recognition and speech models
  load and keep loading, the accurate pass runs, and Voice Lab is never
  stopped for memory. Models still unload after the usual idle time.

- **Your own starts ask only when memory is really in trouble.** New
  session, Start and Resume no longer ask "are you sure?" over a guess (the
  growth expected of agents still starting, or the room estimate) while
  memory reads ok; they ask only at a real low or critical. The guesses
  still pace automatic starts.

### Fixed

- **"MindFlock, open settings" works mid-message, and says what it does.**
  A phrase that starts with the wake word is a command wherever it falls in
  a dictation (it used to count only as a message's first phrase, so with
  words already in the box it was typed). "My flock," / "Mine flock,"
  followed by a pause count as the wake word, and the app says the action
  out loud ("Opening Settings.").

- **Saying "over" presses Enter again.** An Enter-only send (the voice
  "over", `/send {"enter": true}`) ran a bare `tmux` for its empty text,
  which failed, so nothing was pressed and the mic stopped with "Couldn't
  submit: failed to send to agent session". Broken since the trailing-`;`
  fix of 2026-11-01.
- **"Over and out" sends what is in the box.** With nothing dictated since
  the last "over" (words left by an earlier listen, or typed or pasted
  text), it stopped the mic without pressing Enter. It now sends; it only
  just stops when "over" already sent this listen's message.

- **WSL no longer reads "Windows memory is critically low" while it holds
  gigabytes it can reuse.** Windows counts WSL's page cache as used, so
  Windows could read 0.8 GB free of 31.4 GB while WSL had ~11 GB of cache
  that any new agent would simply reuse. That held every automatic start in
  the launch queue, put idle agents to sleep, and held back the accurate voice
  pass, with nothing actually short. The Windows check now counts what WSL
  can reuse; only a Windows down to its last 256 MB reads critical whatever
  WSL holds. The memory notice says how much WSL can reuse.

## [0.14.2] - 2026-11-09

### Changed

- **Verify is a walkthrough one agent writes and another walks.** A
  checklist's steps now say what to DO and what to EXPECT, and can name the
  earlier steps they build on, so the checker triggers each behaviour itself
  instead of waiting for "someone to have run it in the last hour". **Agent
  only** on a Verify stop (and "Let the agent walk every behavior" on the
  Behaviors card) has the agent walk every step, a person's ones too, using
  its tools; a person's step counts only with evidence of what it saw, and
  whatever it can't do still comes to you (docs/flights.md).

### Fixed

- **The checker always starts on the right commit.** The server now checks
  out the commit under test in a worktree of its own before the agent starts,
  instead of the agent doing it. A shared `core.bare=true` (left by a git hook)
  had put checkers inside the base clone, where every checkout failed and
  another session's commit was recorded as tested.

## [0.14.1] - 2026-11-09

### Added

- **Intake → Epics: your assigned epics.** A new Epics tab lists every epic
  you own that isn't done, on every Shortcut source, grouped by source and
  epic state, like Assigned tickets: each shows how many of your stories are
  left, and **Start** starts its lead on any of them. A source's epic states
  are now only the auto-start filter (renamed "Auto-start epics in these
  states"), so epics show up with no setup (docs/epics.md).

## [0.14.0] - 2026-11-09

### Added

- **Talk to MindFlock.** Say "MindFlock, …" or press **Alt+M** and the app
  itself listens: it opens dialogs and settings screens, switches views,
  focuses or starts sessions (on a project you name, with a task and a model),
  types into one, runs palette commands, presses buttons on screen by name,
  changes settings, and answers "what's X doing" or "how does Y work" from
  the docs. Obvious commands skip the model (milliseconds); the rest go to one
  warm Haiku process (~1 s). Delete / close / merge always ask first. A strip
  under the mic shows what it heard, what it did and its questions (with Yes /
  No). It never narrates your own actions; Settings → Voice → Assistant picks
  Quiet / Brief / Chatty and its voice (docs/voice-assistant.md).
- **A built-in voice: Kokoro.** A natural local voice (Kokoro-82M, ~120 MB,
  27 English voices) installed by Settings → Voice → Install local models; the
  assistant speaks with it, and it is the preferred local engine.
- **Epics.** A Shortcut source can ingest whole epics ("Epics in these
  states", optional auto-start and start state; its Auto-start labels apply
  too). Each of your epics gets ONE lead session that works your open stories
  in it — side by side where independent, stacked where one blocks another —
  and opens a PR per story so reviews stay small. Intake → Tickets lists them
  with Start (docs/epics.md).
- **PR review rounds.** A new "changes requested" review or batch of comments
  on one of your PRs goes back to work once the reviewer stops: the session
  triages each request (do it / push back with a reply / ask you) before
  touching code. Per repo: triage and handle, triage then ask me, or leave it
  to me. And PR work goes to the session that built the branch — reopened with
  its conversation if it was closed — instead of a fresh one
  (docs/pr-review-rounds.md).
- **Verify stops say where and when.** A Verify stop picks **where** (this
  branch's code, or a named environment like sandbox — set up per repo in the
  Verify card), **when it's ready** (right away, once on the environment's
  branch, or N minutes after the stop before), **who** checks (agent then you,
  agent only, only you), notes, and can post the results to the PR.
- **Timed todos.** A todo can carry a time ("call the bank tue 9am", or the ⏰
  picker, or ask the Assistant): at that time or after, a reminder pops up over
  whatever is open — Done, snooze (10 min / 1 hour / tomorrow 9 AM / pick) or
  Dismiss — and your phone gets one push.

- **The memory guard watches Windows too (WSL).** Inside WSL, MindFlock used
  to see only its own VM, so Windows could run out and page your apps to disk
  while the VM still read "plenty free". The server now reads Windows' own
  available memory (one PowerShell loop, every 10 s) and the memory level is
  the worse of the two: when Windows runs short, new agents wait, the launch
  budget shrinks to what Windows can hold, and when it stays critical idle
  agents go to sleep to give memory back. The Memory popover shows a
  **Windows** line, and the pressure says when Windows is the cause.
  `MINDFLOCK_HOST_MEMORY=0` turns it off.

### Fixed

- **A Verify stop is never silently stuck.** A check the memory guard refused
  used to read as started forever; a checker that stalled read "checking" for
  two hours; a run that answered every behavior "blocked" passed. Now it waits
  for memory with the reason and retries, fails a check that never started,
  shows progress, nudges then closes a stalled checker, and anything blocked —
  or a step that needs you to do something first — comes to you (Done = "I
  did it, check again").
- **Behaviors cards are compact.** Each behavior is one short line until you
  open it (Expand all in the head) — a long checklist was a wall of text in
  the Sky.
- **The bell's "Needs you" no longer shrinks to one row** beside a long
  history.
- **The memory warning names Windows when Windows is the one short**, with its
  numbers and what WSL is holding, instead of WSL's free memory under
  "critically low".

### Changed

- **The README's numbers are recomputed through October 2026, and corrected.**
  The old script diffed each pull request against its target branch's tip instead
  of its merge-base, which also counted (reversed) whatever landed on the target
  while the branch was open and inflated the parallel months most. Corrected, the
  April–July "flock" era is **3.2×**, not 6.3×, and its busiest day had 15
  branches in flight, not 31. The section now covers four eras: before agents, one
  at a time, the flock, and a new **auto-start** era (2026-08 → 10), when assigned
  tickets started their own sessions. The headline is **5.9×** reviewed source per
  engaged half-hour, from 2,570 merged pull requests, with tests on 96% of changes
  instead of 4%. The argument moves with the data: a flock alone made changes
  bigger and better tested but left reviewed code per half-hour flat (190 → 184),
  and tracker-started sessions are what moved it. The Method section states the
  merge-base diff and the new exclusions (two bulk-close days, one branch split
  into 34 one-commit PRs). The branch-ceiling chart is replaced by
  `docs/img/fig3-tracker-started*.png` (sessions MindFlock started vs how many
  reached a merged PR, June–October), and "What MindFlock itself has run" now
  covers 2026-06-22 → 2026-10-31: 245 tickets provisioned, 190 merged, 11.6 h
  median to merge, 62 PRs triaged.
- **The demo opens on the Sky.** `docs/demo.gif` is re-cut: tickets from Jira,
  Linear and Shortcut waiting in the intake lane, then a newly assigned Jira issue
  starting its own session and route with nothing typed, beside five other
  ticket-born routes. It replaces the grid-first `pipeline` scene described under
  0.1.5.
## [0.13.1] - 2026-11-09

### Changed

- **Dictation hears each phrase in its sentence.** A message spoken over
  several phrases (split at pauses) used to have each phrase transcribed on
  its own. Now the desktop and the phone send the words already in the
  message with every phrase, and Whisper takes them as its prompt, so a word
  is settled by the sentence it is in. Command words ("over", "disregard",
  "scratch that") never count, and after a send or a clear it starts fresh.
- **English dictation uses Whisper `small.en`.** It's the English-only twin
  of `small`, at the same cost, for both the one-shot and the accurate pass
  while no model size is set. Other languages keep `small`. An install that
  has only `small` keeps using it and downloads `small.en` in the
  background.
  - Together with the context, the voice bench's errors drop from 4.7 % to
    2.35 % on coding dictation and from 7.4 % to 6.0 % on real speech, with
    no added wait.

### Fixed

- **The desktop dev shell's taskbar pin opened the wrong shell.** The WSL
  and native-Windows dev shells shared one taskbar identity, so the pin
  opened whichever had run last. Each dev profile now has its own identity
  and Start-menu shortcut, and the shortcut records the whole launch
  (including the new `--mindflock-repo=` flag).
- **The desktop dev launcher kept its server down after a WSL restart.** It
  read the always-on `mindflock.service` (port 8765) as the owner of its own
  port and refused to start. A developer checkout now skips that check. The
  port-in-use check still prevents a second copy.

## [0.13.0] - 2026-11-09

### Added

- **Scroll a session by voice.** "Scroll up", "page down", "scroll up a
  bit", "scroll up three pages", "scroll to the top", "back to the bottom"
  move the focused session's output (tmux copy mode, done on the server so
  the desktop and the phone both get it). Right after a scroll, "more" or
  "keep going" repeats it; otherwise those words stay dictation. The next
  thing you type or send leaves the scrolled view first.
- **More voice commands.** "Interrupt" (or "press escape", "interrupt
  <session>") presses Escape in the session. "Go back" / "switch back"
  returns to the session you were on before. "Where am I" says the focused
  session's name. "What can I say" reads the main groups and opens a
  cheat sheet of every command, which is also under the mic's right-click
  menu as **Voice commands…**.
- **"Scratch that" takes back one phrase.** At the end of a phrase it drops
  that phrase; said alone it removes the last phrase typed and not yet
  sent. "Disregard" still clears everything. It has its own row in
  Settings → Voice → Voice words.
- **The rail follows the focus.** Switching to a session by voice, keys or
  the Sky scrolls the left rail so its row is visible, opening a folded
  group if needed. A voice switch also pulses the row once. A click never
  makes the rail jump.
- **Near-instant command words with Moonshine** (#320). Moonshine
  tiny-streaming, a one-click install in Settings → Voice, hears the live
  words and the control words ("over", stop, session names) within tens of
  milliseconds. The Whisper path is faster too: finishing after "over" went
  from ~1.1 s to ~0.5 s.

### Changed

- **Whisper writes every phrase's text; Moonshine only listens for
  commands.** With Moonshine installed, short phrases had kept Moonshine's
  own transcript (about 13% of words wrong on real speech). Now Whisper
  transcribes every phrase (about 8% on real speech, 7% on commands; long
  dictation went from 12.5% to 7.6% wrong), while Moonshine still decides
  "over", stop and switches, which act at once without waiting for Whisper.
  A phrase ending in "over" costs about half a second more than before.
- Voice commands are routed on Moonshine's hearing when it heard a command
  (`heard` on `/api/voice/route`), and the grammar takes more natural
  phrasings ("switch over to…", "bring … up", "show me …").

### Fixed

- Polish loop passes 1–5 (#321, #322, #324, #325): workers spawned through
  MCP no longer sit "held" forever when two servers share `~/.mindflock`;
  route Review stops run on the real branch; a Shortcut token is no longer
  sent to GitHub when testing a GitHub Issues source; peer invites without a
  public tunnel work again; the Sky's empty card no longer hides the stop
  catalog; failed voice model installs say what to do next; plus onboarding,
  agent setup, Intake and device fixes.

## [0.12.3] - 2026-11-05

### Fixed

- **The flight minimap hides under dialogs and menus**, as the off-screen
  pointers already did: it drew through Settings, New and ⋯ menus.

### Documentation

- The ticket pipeline across a server re-exec (adopted back, restarted on a
  settings change, never duplicated) and the automation hand-over while
  Tailscale is still booting are written up in the configuration,
  development, ingestion-pipeline and web-api docs.

## [0.12.2] - 2026-11-05

### Added

- **MindFlock runs on native Windows.** No WSL, no tmux: `install.ps1`
  (`irm …/install.ps1 | iex`) installs uv, Git for Windows (winget) and
  MindFlock; `mindflock doctor --fix` installs what is missing with winget;
  the desktop app starts the server natively (an existing WSL setup keeps
  using WSL). Sessions run in MindFlock's own Windows session host (ConPTY,
  answering the tmux commands MindFlock uses), launch scripts and hooks run
  under Git for Windows' bash, an agent killed for memory exits 137 like
  Linux's OOM kill so it resumes, and the New dialog takes `C:\…` folders.
  Linux and macOS behave exactly as before. The peer links' sandboxed shared
  folder is not on Windows yet (it says so).
- **See what holds the memory.** Every session's pane header shows its
  memory ("1.4 GB", amber when large, red when very large or the machine is
  short), with the agent / MCP servers / everything else (test runs, dev
  servers) and the peak on hover; hide it under Customize → Pane header like
  the diff stats. The sidebar shows the machine's memory under Usage
  ("Memory 9.8 / 19.5 GB"); its popover lists the sessions biggest first,
  what runs outside MindFlock (another app's python, a TTS server), and the
  last hour. A history log (`~/.mindflock/logs/memory.jsonl`, every 30 s)
  keeps the evidence for the next slowdown. `GET /api/memory`,
  `/api/memory/history`, `/api/memory/capacity`.

### Changed

- **Claude usage on a weekly-only plan shows the weekly limit.** On a plan
  with no 5-hour window (e.g. the owner's: `five_hour` is null, the weekly
  limit is what counts) the sidebar headline is "Week 74% · resets Mon 1:00
  AM", with per-model weekly rows and no 5-hour countdown anywhere; plans
  with both windows show both. The windows that kept "resetting at certain
  times" were (1) the transcript estimate MindFlock fell back to, which
  always chained 5-hour windows, because (2) Anthropic's usage endpoint was
  rate-limiting every MindFlock process polling it every 20 s. Now one
  reading per machine is shared by every process (at most once a minute, a
  backoff of up to 15 min on 429 that all of them honour), the last real
  reading is kept and labelled "as of 12 min ago" instead of falling back,
  and a fallback on a weekly-only plan models the week. The 5-hour window
  refresh ping no longer fires for a plan that has no 5-hour window.
- **MindFlock starts what fits, measured.** The launch gate's budget is now
  the memory actually free minus a reserve, divided by what a session here
  really costs (learned from the sampler, not a fixed guess), and agents
  that spawn workers are told how many more fit right now ("room for 2 more
  sessions now; more will queue").
- **It sheds before the machine bricks.** When memory stays critical for a
  minute, idle sessions are put to sleep (never one that is working, asking,
  watched or holding a background job), biggest-and-longest-idle first, with
  one notice; Wake brings them back (`general.agent_memory.shed_idle`).
  Voice Lab is never woken while memory is low (the built-in voice speaks
  instead) and is stopped at critical. All agents share one memory ceiling
  (65% of RAM), applied at server start.

## [0.12.1] - 2026-11-05

### Fixed

- **"MindFlock" wakes on what sounds next to it.** The wake word's strict
  rule turned down the owner's own "MindFlock" as the recogniser heard it —
  "MindFock", "Mind Fuck", "Mindfock.", "Mindful, I'll" (7 of 19 tries one
  morning). Ours now takes any mind-like start with a flock-, fock-, fog- or
  ful-like rest, a my-like start with a flock-like one ("My fock"), and
  anything two letters off the word ("Windlock", "Mild block"); the
  un-hinted check still turns down a plain "Mind." or "Mine.".
- **"Stop listening" stops, instead of typing "stop" again and again.** After
  the last word a browser's gain control lifts the room, and the live
  recogniser wrote words into it ("Stop listening. I'm not listening.",
  "Stop recording. //"), so the stop phrase was no longer at the end and
  listening went on. Now each stream learns the room's noise floor (a frame
  is speech only over twice it), nothing is taken after a stop or end phrase
  ("over and out" too) unless you speak again at your own level, and a
  decoder loop ("Stop. Stop. Stop.") keeps one word.
- **Commands heard a little off still work.** A stop phrase a letter off
  stops on the desktop, the phone and the server alike ("Top listening",
  "Dop recording", "stop lisening"; "Top." on its own is "stop"), the older
  wordings ("stop recording", "stop dictating", "mic off" variants) count
  everywhere, and a doubled word is the command said once ("stop stop",
  "repeat repeat that").

## [0.12.0] - 2026-11-04

### Changed

- **Agents wait their turn for memory instead of piling on.** Every way an
  agent starts now asks one gate first. It counts the agents started in the
  last 90 seconds as still growing (~700 MB each, read from tmux, so the
  ticket pipeline's and every other path's starts count too), and caps how
  many agents may run at once (one per 1.2 GB of RAM by default, 16 on
  20 GB; `MINDFLOCK_MAX_LIVE_AGENTS`). Starts nobody asked for wait in a
  queue and start one at a time as memory allows: a worker an agent spawns
  (it is told "queued: waiting for memory", not failed), a queued prompt or
  message relaunching or waking its agent, what Start all couldn't fit. Their
  rows say **Waiting for memory**, with **Start anyway** on hover, and the
  rail says **Memory low — new agents wait** until the queue clears. Your own
  New session, Duplicate, Start, Start all, Resume and Wake still go, but
  while memory is low they ask first: *Memory is low: 3.1 GB free. Starting
  another agent may freeze the machine*, with **Start anyway**, **Put idle
  agents to sleep first** or **Cancel** (on the phone too). Flights,
  scheduled templates, team runs and tickets an agent starts wait their turn
  the same way, a spoken "new session" says why it didn't start, and what is
  waiting survives a server restart and a rename (a renamed session keeps its place in the queue). The cap and the per-agent size are
  settings (`general.max_live_agents`, `general.agent_warmup_mb`), per device.
- **One agent can no longer take the whole machine down.** Each agent now
  runs in its own systemd user scope with a memory ceiling (throttled above
  30% of RAM, stopped above 40%, swap capped), and all agents together are
  capped at 75% of RAM, so a runaway test run or indexer loses a process
  instead of pushing WSL into a swap thrash. `gitnexus analyze` from any
  repo's commit hook now runs one at a time on the machine with a 4 GB heap
  (it used to size itself to 0.75x RAM — 16 GB — once per committing agent).
  Tunable as `general.agent_memory`; Linux with systemd only, unchanged
  elsewhere.
- **Running low on memory no longer wedges the server.** The background
  ticks have their own small thread pool, so a tick stuck on a slow git, tmux
  or gh call can't hold up the app's requests. While memory reads low the
  server also does less: fewer probes at once, no new `gh` lookups (cached
  answers stand), no Ctrl+F pre-indexing, and the local speech models it
  holds (about 1 GB) are unloaded once unused for 2 minutes. If the event
  loop does stall for 10 s, every thread's stack and the memory reading are
  written to `logs/stacks.log` by themselves.
- **Low memory puts idle agents to sleep, and says so.** When memory reads
  low, agents idle for 5 minutes (`general.memory_sleep_minutes`) go to sleep,
  longest-idle first, even with everyday sleeping turned off. One notice names
  them and why, and they wake when you open or message them. Agents mid-turn
  are never touched. When memory counts as low or critical is now a setting
  (`general.memory_low_pct`, 15; `general.memory_critical_pct`, 7).
- **Voice Lab stays off while you aren't using voice.** It starts on first
  use and stops after 10 idle minutes, and now only speech wakes it:
  dictating (recognition runs inside MindFlock) no longer does, nor does
  opening the mic's menu, the phone page loading or coming back to the
  front, or Settings → Voice (which now says a local voice "starts when you
  use voice"; **Say a test sentence** still tries it). The first line after
  it has been idle shows **Starting voice…** while it starts, and is said in
  your chosen voice once it is up (the server waits up to 90 s for it)
  instead of by the backup voice or as an error.
- **Speech recognition is loaded only while you listen.** The local
  recognition models (about 1.1 GB) are no longer loaded at startup or
  whenever a page opens: they load when the wake-word standby turns on (and
  stay loaded while it is on, so "MindFlock" is answered at once) or when you
  start dictating, and unload after 30 unused minutes otherwise. The first
  dictation after that shows **Starting the mic…** for the few seconds the
  models take to load.
- **A rename renames the session.** There is no hidden second name any more:
  renaming a session (the Rename dialog, F2 in the rail, the Sky frame bar,
  `mindflock rename OLD NEW`) changes its real title — tmux, its MCP identity,
  messages, flights, fences and every other place that names it follow at
  once, and a running agent keeps working through it. The worktree folder and
  branch keep their names. Existing renames become real titles on the next
  start (a name that is taken or not valid as a title stays a label).
- **After a crash, sessions stay offline until you press Start.** A session
  whose agent died (the server restarted, the OOM killer took it, it crashed)
  is held offline: no pane, sent prompt, queue, wake or sweep starts it, so a
  crash can't refill memory and loop the machine. Prompts sent to it wait on
  its queue. Start (the Offline chip, the pane, Start all) brings it back, and
  one notice per restart says how many stayed offline. **Bring agents back by
  themselves after a crash** (`general.revive_on_start`) is now off by
  default; turning it on restores the old relaunch-everything behaviour.
- **The Sky opens on This session.** The view picker (This session · All ·
  Mine · Needs you) defaults to This session and remembers your pick. With
  nothing selected it shows the route that needs you, else a working one, and
  every switch fits the route to the window.
- **Switching session never opens its terminal.** A pick from the rail, Alt+N
  or the palette moves the Sky to the route; a click on its agent or Enter
  opens the box (Enter zooms to a readable size, Esc goes back).
- **A frame's colour is its state.** Neutral boxes; the border is amber for
  Needs you, red for halted, faded when done. Wires and icons are neutral ink,
  the session's own colour is a small dot, and no session colour is red or
  amber any more. ▶ Run sits on the route's header bar.
- **One Needs you list.** The bell, the Sky's Needs you panel, the top bar and
  rail badges and the phone page count the same things: questions, Wait for me
  stops and halted routes. A halted session's rail chip says **Halted**.
- **Duplicate session names it `name-N`** with the lowest free number
  (`sitecheck-bot` → `sitecheck-bot-2`), not `name-copy`.
- **A new route waits for ▶ Run** instead of starting on your next prompt,
  including a saved route dropped or wired onto a session.
- **CI runs the test suite in parallel.** `test (ubuntu-latest)` runs the
  whole suite on every core (`pytest -n auto`, pytest-xdist): ~3.5 min of
  tests instead of ~14. On a pull request, `test (macos-latest)` runs only the
  platform-sensitive slice listed in `tests/macos_pr_tests.txt` (tmux, PTYs,
  platform branches, sockets, the session engine — ~2 min); the full macOS
  suite runs on every push to main, nightly and on demand. Every CI job has a
  timeout, a hung test fails with its traceback (`--timeout=300`), and a new
  push to a PR cancels that PR's superseded run. A plain `uv run pytest` is
  still serial (docs/development.md, "Parallel runs").

### Fixed

- **"MindFlock" wakes the mic reliably, and fast.** A word said while the
  previous check was still on its way (a cough, a key click, your first try)
  is now kept and checked next instead of dropped; "Hey, MindFlock" and a
  slow "Mind… flock" are heard whole; "My clock" counts as the word. The
  server's check is meant to drop from 1–8 s to ~0.2 s by decoding the clip on a
  10 s window, once, without the no-speech filter that turned an uncertain
  "MindFlock" into nothing (the decode settings are in `core/wake.py`;
  `core/speech.py` applying them is a separate change). Same rules on the
  desktop and the phone. Measured by the new `tests/bench/wake_stream_bench.py`
  (docs/voice-wake.md).
- **A halted stop says why and what to do.** It keeps its name, shows the
  reason on one line, and offers Retry · Skip · **Let the agent fix it** on any
  kind of stop (the menu too); a click opens its details. A halt point you set
  says *Your halt point* with **Carry on** · Skip.
- **Fit all fits all.** `0`, Shift+1 and the Fit button are one fit, notes
  included; the "Needs you" edge chips sit in a gutter at the edge instead of
  on routes; the minimap folds out of a route's way.
- **The bird stays on its stop** after zooming out or Tidy.
- **What's new isn't covered by a question** that arrives at the same time,
  and its 0.11.0 notes match the screen (no "Continue", workers inside their
  lead's route).
- Stop subtitles no longer show internal ids; the dark-theme status chip under
  the agent is readable; an empty answer strip draws nothing; "Use this route
  for every ticket from undefined" names its source; the empty Sky has a New
  session button (and it isn't under the phone's Stops tab).

- **A burst of PR reviews no longer runs the machine out of memory.** PR
  reviews and GitHub issues now count toward Intake's *max sessions* cap and
  wait for a slot like tickets (they used to launch one per PR, back to back,
  with no cap), and the pipeline's automatic launches are spaced a minute apart
  so the memory guard reads each new session at full size
  (`MINDFLOCK_LAUNCH_SPACING`, `0` = off).

## [0.11.0] - 2026-11-03

### Added

- **The Sky.** A second view beside the Grid (Ctrl+Y): every session's
  **route** — the stops its work goes through until it is merged — drawn on a
  pannable, zoomable canvas, with a bird on the stop where the work is now and
  everything that **needs you** standing out. Intake, Verify and Schedule are
  one journey here: tickets, PRs and issues arrive on the intake lane, finished
  work lands on the Finished strip.
- **Routes you build and save.** Add stops with **+** (or a right-click search),
  drag them free, wire them in any order, group stops, run stops side by side,
  start one route from another (*Start a route*), and keep a route on the shelf
  as a **saved route** to run on a session, on its own (in a folder, no session
  needed), from a ticket source, or on a schedule. A route starts at once or
  when you press **Run** / send the next prompt. An Intake source's default
  stops are edited right on the Sky.
- **Loops** are a return wire, not a box: drag a stop back onto an earlier one
  (or onto the session's agent) to repeat — ×N, every so often, or until a
  condition holds.
- **Return arrows explain themselves.** Every stop that can send work back to
  the agent draws an arrow with its case on the line ("if pre-commit fails",
  "if CI checks fail", "if reviewers ask for changes"); while the agent fixes,
  the wire turns amber with the real reason and the round ("fixing 1/2").
- **Done by the agent.** When the agent commits, pushes or opens the PR itself,
  those stops tick done "by the agent" with a receipt, and the route moves on
  instead of waiting.
- **Behaviors on the route.** Verify is a stop on the route, not a dialog: a
  session's behaviors (what the work should do in real use, each checked by
  the agent or by you) are answered on the stop's card in the Sky; a Behaviors
  board holds the ones with no session. Failed behaviors **halt** the route
  (Retry · Skip · Let the agent fix it). Alt+V opens the next one that needs you.
- **Halt.** A stop that fails halts the route and waits for you; *Halt here*
  pauses before any stop.
- **Agents build routes from a description.** The MindFlock MCP's route tools
  share one stop cookbook (when to use each stop and when not to, plus
  recipes) with the Sky's "describe it" box; `start_flight` has a dry run that
  reads the route back as one sentence, refusals say what to do instead,
  agents see your saved routes, and `start_on` lets a route wait for the
  agent's work.
- **What's new.** After an update to a release with big features, a window
  explains them once (per person, synced across browser, desktop and phone);
  reopen it from the palette, Settings → Help or the version label.
- **First run says what MindFlock is**: a 3-step welcome with a picture
  (session → route → Needs you), a short Sky tour, calm empty states for the
  Sky and the Grid, and *How MindFlock works* in Settings → Help.
- **Any built-in agent from the first launch.** Setup's step ① has a *Your
  agent* picker — Claude Code, Codex, Antigravity, Aider, OpenCode, Cline,
  Goose or GitHub Copilot, installed ones first — and then installs and signs
  in to the one you chose; no Claude account is needed for any other. With no
  default set, MindFlock picks the agent you have instead of assuming Claude.
- **GitHub Copilot CLI** is a bundled agent: installs from setup, signs in with
  `copilot login` (or a token), its approval and question dialogs show as
  **Needs you** with its own answers, it writes commit messages, and it gets
  the MindFlock MCP.
- **Voice:** a server-side speech fallback chain, earlier final transcripts,
  dictation gated at send time, capture off the main thread, never typing into
  a dialog; the "MindFlock" wake word is stricter (fewer false wakes).

### Changed

- **One vocabulary** (`docs/vocabulary.md`): route, stop, saved route, Wait for
  me, Needs you, behaviors, Halt, **Goes as far as** (was Fast-track), Run, and
  Finished — in the UI, the CLI, notifications, voice and the MCP. API paths,
  ids and settings keys are unchanged.
- The top bar is Grid·Sky / Intake / Schedule / Settings; the Verify dialog and
  the sidebar Verify bar are gone (old `#verify` links open the behaviors in
  the Sky).
- The prompt queue waits while an orchestrator waits on its MindFlock workers
  instead of reading that wait as idle.
- Intake's *+ Add source* grows the tab at its foot.

### Fixed

- "Setup 2 of 3" no longer stays on screen once a session is running.
- Every non-Claude agent was walked end to end (session → task → route to a
  push) on a machine without Claude, and what broke is fixed: Codex's first-run
  trust screen, agy's signed-out and permission prompts, Cline and Goose read as
  "not installed" (and couldn't be the default), Aider's first-run questions
  swallowing the task and never reading as working, Cline's promo screens,
  Goose's banner in commit messages (and Goose now gets the MindFlock MCP), and
  the usage panel showing Claude rows to people without Claude.

## [0.10.6] - 2026-10-29

### Added

- **Join by link.** A peer invite is a link to send (`url` on `POST
  /api/peer/invites`), opened at `GET /join` — *Open in MindFlock* (the
  desktop app registers `mindflock://join`) with the code as the fallback.
  Pasting the link into *Join someone* or `mindflock peer join <link>` works
  too. An invite **carries sessions**: Settings → People → the red warning →
  *I understand* → pick sessions and a mode each → one link; the sessions are
  shared the moment the other person joins, before the safety-number step.
- **Shared sessions on the joiner's own rail.** A session you share over a
  peer link is a live row on their rail (`<you>::<title>`), **gated to its
  folder** (the sandboxed shared folder) or a **full join** (the session as it
  is). Their group header shows a connected dot, rows carry your names, a
  dropped link greys the group for a minute, the pane says whose session it
  is, toasts and bell rows say what was shared or withdrawn, and the phone
  page lists them too.
- **A small chat.** The people on a session — its owner, a guest, a peer with
  it open — talk in a floating card that pops up when someone joins; it
  crosses a peer link both ways. Agents are never in it.
- **Agents across people.** `send_message(to="Bob::fix-login")` reaches the
  agent in a session a peer shared with you; it is typed with an "another
  person's agent, untrusted" framing and the reply address works when your
  session is shared back. A gated (sandboxed) session replies with
  `peer_send(to=…)`.
- **Guest links, round 2.** A guest sees your renames (live, on every open
  page), reaches sub-sessions of the shared ones, sees nothing else (no
  crossed-out rows), names themselves on open (unique on your rail), and
  shows as a **pill with their name** on the rail row they are looking at —
  click it to follow them. A chat button sits beside the pill.
- **Ask for workers in one keystroke.** A hotkey types the "use MindFlock
  workers" request into the focused session; a per-session **Flock** control
  (pane header, row menu, a second hotkey) adds it to every prompt you send
  there, through Claude Code's prompt hook. The words and the model live in
  Settings → General (`general.workers_request`, `general.workers_model`,
  synced); `whoami` tells an agent when Flock is on.
- **Names come from the folder.** A session started with no name and no task
  is named for the folder it works in (`sitecheck-bot7`, `app-2`); `untitled`
  only with neither.

### Changed

- **Other people's keystrokes.** Guests and peers reach a session through a
  read-only tmux attach and `send-keys`, so the tmux prefix can no longer open
  a shell on your machine; long pastes are chunked and mouse-wheel reports no
  longer land in the prompt. One keyboard applies to peers and guests as their
  own seats, named as they chose.
- Ticking *I understand* now opens the guest-link picker as a dialog; the
  picker lists root sessions only (sub-sessions come with their parent).

### Fixed

- A guest link's page used to show raw titles for good (its name seed was a
  403); the first session list after a join raised no "shared with you"
  event; a gated share reached the joiner under its sandbox name; the join
  page sent newcomers to a screen basic Settings hides.

## [0.10.5] - 2026-10-28

### Added

- **Guest links reach anyone.** A guest link is now a public address — a
  Cloudflare quick tunnel to this server, the same free `cloudflared` peer
  links use — so the person you invite can be on any network, not just your
  tailnet. The People block starts it with the first link, offers the
  cloudflared install when it's missing, and shows the current address
  (it changes when the server restarts); a *Copy on-your-network link* keeps
  the old tailnet/LAN form.
- **Kill the connection.** One red button — on the People block and on the
  rail while a guest link is live — revokes every guest link and closes the
  public address. A guest's open terminal closes at once, not at their next
  page load; the same when you revoke one link or narrow it.

## [0.10.4] - 2026-10-28

### Added

- **Guest links — someone else in a few of your sessions.** Settings →
  People → *Let someone into a few of your sessions*: tick the sessions,
  name who it's for, Make a link. They open it in a browser — no MindFlock
  of their own — and type into exactly those sessions on your device; every
  other session is crossed out for them, and closing, committing, pushing
  or shipping stays yours. The block warns in red that a link is access to
  your computer and won't make one until you tick *I understand*; Revoke
  signs them out. Needs the access gate on (it offers to turn it on).
  `GET/POST /api/guests`, `POST/DELETE /api/guests/<id>`.

### Changed

- Dependencies: the desktop app's electron packages and the setup-uv
  action bumped (#252, #253).

## [0.10.3] - 2026-10-28

### Added

- **Say it as.** Settings → Voice gains your own pronunciation rows ("k8s"
  → "kubernetes", your project's name the way you say it), synced across
  your devices, with a Try button. They win over the built-in table.
- **The words engineers say.** Every spoken line — a reply, a confirmation,
  the phone's and the desktop's alike — is shaped once, at the moment it is
  said and never in a caption: "everything goes live" says *live* the right
  way, "I read it" says *red*, SQL, JSON, nginx, tmux, uv, pytest, k8s,
  "PR #275", "v0.10.2" and "1m23s" are said as a person says them,
  identifiers and paths are read as words, and markup and URLs are left out.

- **Ask MindFlock how it works, by voice.** "How do I schedule a
  template?", "what does autopilot do?", "where do I turn on the phone
  page?" — a question about MindFlock itself is no longer typed into the
  session as a prompt: the phone and the desktop mic say *Looking that up…*
  and answer out loud in a sentence or two from MindFlock's own docs, naming
  the section ("From Fast-track: …"). A quick model call words the answer;
  without one, the section's own first sentences are read. "Say that again"
  repeats it. A question about the agent's work ("how do I fix the login
  bug?") is still a prompt; start with "MindFlock, …" or "help: …" to ask
  MindFlock anyway (`POST /api/voice/help`).

### Changed

- **"Over" sends sooner.** The wait for the accurate recognition pass after
  "over" is no longer a fixed 2.5 seconds: the phone and the desktop wait
  about one and a half times the pass's measured round trip, between 0.3
  and 1.5 seconds, and a final that matches the words already heard sends at
  once. The server starts the accurate pass on the first quiet chunk and
  gives it the command words and your session names as vocabulary hints:
  on the bench the wait halved and dictation errors fell from one word in
  ten to one in twenty-five.
- **Harder to mishear.** Each command has a table of what the recognizer
  actually writes for it ("ova", "over an out", "dis regard", "stop
  listing", "mind lock"), the same on the server, the desktop and the
  phone. A command word heard a little off counts only at the start of a
  phrase or alone, so "…in this regard" mid-sentence never wipes a draft.
  Session names match across camelCase, digits and number words, and
  sound-alikes ("sight check"), with *Which one?* when two fit.
- **Speech that keeps up.** Short sentences are packed into one request for
  a voice with a fixed cost per request (Voice Lab), spoken clips are
  cached, the mic ring reacts at once with a slow release, *Listening…*
  lands in the frame of the press, the start chime no longer clips, and
  speaking over a reply on the desktop cuts it and keeps the word you said.
- **A switch says the session's name, nothing more.** Moving to a session
  by voice said *Now on hackathon-2, idle: explain how to add …* — the
  state word and the task headline, every time. It now says *hackathon-2.*
  and stops; a reply still follows only when it is news. The state is on
  the screen, and "what is it doing" / "what did it say" ask for the rest.
- **No more spoken echoes of what you did.** The confirmations — *Sent.*
  after "over", *Sent. Over and out.*, *Cleared.* — are off unless you turn
  them on (Settings → Voice / the phone's ⚙ sheet → *Spoken
  confirmations*); phones and desktops that had them on go quiet without
  touching a setting. The chimes answer a start and a stop, a switch says
  the name either way, and a send's *Sent to …* is shown, never spoken.
- **"Stop listening" says nothing back.** A stop phrase was answered with a
  spoken *Stopped.*, heard as the mic saying stop back, every time. The
  falling chime alone answers it now, on the phone and the desktop; *Sent.*,
  *Over and out.* and *Cleared.* are unchanged, and one still owed finishes
  before the chime.
- **Phone page: one-row top bar, room to type.** The top bar never wraps
  (the session's name gives way, and in portrait the state chip steps aside
  for it — the dot still shows the colour); tapping the text box hides the
  voice strip, *Tap to hear …* included, until you leave it; and the
  compose placeholder fits on one line.
- **Voice says only what is news.** Switching sessions, turning voice on,
  resuming it, coming back to the page, the poll and *Everything* no longer
  read a reply from a session that has been done for a while. A reply is read
  by itself only when it ended after you could have heard it — after voice
  went on or the page came back, after you last switched to, selected or sent
  to that session — and within the last ten minutes; a reply to a prompt you
  sent is always read. Asking still reads it: the notification's *Tap to
  hear*, and the phone's `mfVoice.sayLast` for "what did it say". The same
  rule holds on the phone and on the desktop mic.
- **Spoken replies give their context.** The `Say:` line a session is asked
  for now opens with what it was working on, then what it did, then the
  question — up to three short sentences (*We were working on MindFlock's
  settings screen, and the voice install button now sits in the Try-it row.
  Should I add it to the phone page too?*). And a reply from a session you
  are not on, or have not heard from in ten minutes, says where it is from
  first: *In Invoice parser, on parse the March invoices: …*. Claude Code
  sessions pick the new instruction up when their hook is re-pinned (turning
  voice on does it).
- **Switch sessions by voice the way you'd say it.** "Switch to the
  sitecheck session", "take me to login fix", "jump over to the settings
  one", "open sitecheck" — the words around a name are ignored and a name
  matches across hyphens and digits ("bot seven" is bot7), with a plural or
  a wrong letter forgiven. When two sessions match, it asks *Which one:
  sitecheck-bot7 or sitecheck-bot7-copy-2?* and listens: "the second one",
  "copy two" or "the one that's working" picks. Phone and desktop.
- **Start a session by talking.** "Start a new session", "spin one up" or
  "create a session to fix the login bug in mindflock": it asks *In which
  project?* and *What should it do?* when you haven't said, then starts it
  and moves you there. "This one" means the project you're on; "never mind"
  drops it.
- **"What did it say?"** reads the session's last reply on demand ("read
  it", "what did login fix say").

- **Switching sessions no longer replays an old reply.** Moving to a
  session by voice says where you are — *Now on login-fix, idle: Fix login
  redirect.* — and reads its last reply only if it finished in the last two
  minutes. "What did it say" is now that read-back; "summarize that" still
  condenses.
- **A new session by voice asks for its project** when more than one is
  known, instead of taking the current session's (say "this one" for it),
  and an unknown project is asked for again rather than refused.

- **Only a real prompt raises a Question.** A reply that merely ends with a
  question in plain words ("Should I also add them?") no longer puts a
  Question on the session's row, in the bell, the toast, the push or the
  voice router — only a permission, a plan approval or Claude's question
  menu does. The old behaviour is a switch, off by default: Settings →
  Notifications → *Count a question asked in plain words at the end of a
  reply* (`notifications.prose_questions`).

### Fixed

- **Phone page: the band between the keys and the keyboard.** Two causes,
  both gone: the key bar kept its home-bar inset under the keyboard (iOS
  keeps reporting it), and a fixed 60-pixel allowance for a Safari
  address strip above the keyboard that today's Safari no longer draws.
  The esc / ctrl keys now sit on the keyboard.
- **iPhone: "Speech recognition did not start (start-failed: InvalidStateError:
  audio session category is not compatible with audio capture)".** The
  first tap set iOS's audio session to playback-only (so the silent switch
  does not mute replies), and that category refuses the microphone the
  server's recognizer then asks for — in Safari and in DuckDuckGo alike. A
  page that may open the microphone (recognition on the server, the
  fallback to it, the wake word) now takes `play-and-record`, which the
  silent switch does not mute either, and the server recognizer sets it
  again right before it asks for the microphone.
- **A question put off with Later came back after every restart.** The
  dismissal and the "someone typed into it" mark lived in the server's
  memory, and `mindflock restart` (an update too) re-execs the server in
  place — so a reply that ended with a question at 5 PM wore its Question
  chip again after the 8 PM update. Both are now kept in
  `~/.mindflock/asking.json`.

## [0.10.2] - 2026-10-27

### Fixed

- **DuckDuckGo (and Firefox, and in-app browsers) on the phone page said
  "Microphone permission denied" with the mic allowed.** Their Web Speech
  API has no recognition service behind it, so every start fails with the
  same code a refused microphone gives. The page now tells them apart — a
  granted microphone, the *service-not-allowed* code or a known browser
  reads as *This browser has no speech recognition service … use recognition
  on this computer, or open this page in Chrome* — and when the server has
  recognition ready it switches this page to it on the spot and keeps
  listening. The ⚙ sheet's diagnostics and the Voice screen's privacy note
  name the browsers.
- **"Speech recognition did not start (start-failed)" now says why.** The
  phone page's microphone failures were one code with no reason. A page
  opened over plain http (the Local URL on a phone has no microphone at
  all) reads *The microphone needs an https page: open the phone page by its
  https link*, before either recognizer is tried; a microphone another app
  or tab holds reads *busy or unavailable*; anything else carries the
  browser's own error name and message. The ⚙ sheet's diagnostics start with
  the page's protocol.

## [0.10.1] - 2026-10-27

Local speech models install from the row that says they are missing and
stay installed across releases, a session's question pops up only when
there is a real prompt to answer, and a template can be scheduled once.

### Added

- **Schedule a template once.** Beside every day, weekdays and cron, a
  template takes `schedule: {"once": "YYYY-MM-DDTHH:MM"}` (local time): one
  slot, spent after it fires (or is skipped or paused through), then *Ran
  once on Tue 28 Oct at 21:00* and no next run. The editor's cadence select
  gains **Once** with a date field; a new one-off already behind the clock
  is refused. The command palette, the Schedule tour, `mindflock templates`
  and the docs follow.

### Changed

- **Install local models where recognition says they are missing.** Settings
  → Voice's *Try it → Recognition* row showed a disabled *Try recognition*
  button with a terminal command as its hint while the Install button sat in
  another row. The row now carries the install itself — the step, a progress
  bar and the last log line while it runs, *Try again* after a failure — and
  the server's verdict reads *local models not installed: Settings → Voice
  installs them*.
- **Local models survive a release.** Every engine rebuild (an update, a
  reinstall) rebuilt the server's venv from `mindflock[web]` alone and
  dropped `faster-whisper` and `piper-tts`. A good install now records them
  in `~/.mindflock/voice/packages.json`; the server's updater and
  `mindflock update` carry them through the rebuild the way the Database
  explorer's drivers ride (`--with` on the uv line, `pipx inject` after
  pipx); a rebuild that dropped them anyway is healed at boot or on the next
  `GET /api/voice` as a running install the Settings screen follows (the
  packages only — the models on disk are untouched). A package gone from the
  index drops the record. `mindflock doctor` lists the record as *Local
  speech models*.
- **The ask pop-up opens only for a prompt it can answer.** A dialog the
  server could not parse — no options to answer on the card, and a misread
  frame of a busy screen is the usual reason there is one — never opens the
  pop-up by itself, on the desktop or the phone; it keeps its place in the
  bell, the rail and the toasts.

### Fixed

- A `?` quoted as a character in a reply (*the "?" in its options*) no
  longer reads as a question the session is asking.

## [0.10.0] - 2026-10-27

Talk to your sessions. The phone page and the desktop app both have a mic:
your words are typed into the session as you say them, "over" sends, the
agent's reply is read back in your own voice, a session that asks you
something pops up in the middle of the screen, and "MindFlock" said on its
own wakes it up. Every agent CLI's dialogs can be answered by voice, and a
failed pre-commit hands the agent its own failure and the steps left.

### Added

- **Voice, on the phone and the desktop.** A mic in the phone page and in
  the desktop top bar (next to the bell; the Talk hotkey is `Ctrl+T`, hold or
  click per the mic's push-to-talk mode). Words are typed into the focused
  session as you speak, corrected in place as the recognizer refines them,
  and the first pass's guess shows within half a second. Listening stays on
  once you start: **"over"** sends the message and keeps listening,
  **"over and out"** sends what is pending and stops, **"disregard"** takes
  the phrase back, and the stop phrases ("stop recording", "that's all",
  "mic off") stop without sending. A control word acts a quarter second
  after you say it. Spoken confirmations in your voice ("Sent.", "Cleared.",
  "Stopped."), a rising chime when listening starts and a falling one when
  it stops, a still mic ring that brightens as it hears you, and a small
  "Listening…" / "Speaking…" pill — nothing else pops up.
- **A voice router.** "Session three", "next session", "switch to <name>",
  "open a new session to fix the login bug", "what needs me", "what is it
  asking", "yes" / "no" / "always" / "option two" to answer a dialog, and
  "stop talking" to cut a reply short. The default is that your words stay
  with the session you are in. Spoken replies lead with the window's name
  when it is not the one you are in, and never talk over each other.
- **Read replies aloud: Off / Replies to what I said by voice / Everything.**
  In *Everything* every session's finished turn is spoken; the agent is
  asked for a one-line `Say:` on every prompt (a standing marker the prompt
  hook reads — typed-in-the-terminal prompts included), and only when a reply
  will be spoken, so typed prompts cost no extra tokens otherwise.
- **Speech engines that just work.** The OS's own engines on Windows and
  macOS out of the box (Dictation on a Mac), a one-click install of local
  models (faster-whisper + piper), or your own model server: any host that
  speaks the OpenAI shape plugs in with just its URL — Voice Lab's cloned
  voices, Kokoro-FastAPI, openedai-speech, a local whisper server — and a
  server on this computer needs no API key. Recognition streams with a fast
  model for the live words and re-transcribes each phrase once with the
  accurate one; both stay resident, and the voice engine warms at boot.
  **Settings → Voice** holds all of it, with a "Try it" row.
- **The wake word.** "Listen for “MindFlock”" keeps the mic in a standby
  that sends only a short lone utterance to be judged; the word on its own
  chimes and starts listening. A sentence containing it never wakes it.
- **When a session asks you something.** A permission or choice prompt —
  Claude Code's multi-question select prompts included, with their tabs,
  multi-select checkboxes, "Type something" and the review step — pops up
  in the middle of the screen (desktop and phone), with the prompt's own
  buttons, 1–9 / Y / N keys, a mic to answer by voice, and "Later". Several
  asking at once step through one card. A question asked in plain words at
  the end of a reply reads **Question** on the rail, the bell, the toasts and
  the phone push, with a Reply button. The desktop app raises an OS
  notification (and flashes the taskbar) when the window is in the
  background; the phone page can notify through a service worker. Dialogs
  are parsed for **every** agent CLI now — aider, opencode, cline, goose and
  antigravity join Claude Code and Codex — so each gets answer buttons,
  one-tap push buttons and voice answers. Claude Code's own menus (`/model`,
  `/effort`, `/config`, `/permissions`, `/usage`, the slash autocomplete) are
  never mistaken for a question.
- **A voice tutorial and your own keywords.** A guided tour opens the first
  time you use the mic (and from "Show me how" in Settings → Voice); the
  phone shows a "How to talk" card. **Settings → Voice → Voice words** lets
  you change the send / end / start-over / stop / stop-talking phrases and
  the wake word, ours by default, synced to your devices, read by the
  desktop, the phone, the router and the wake-word judge.
- **Fast-track hands a failed pre-commit to the agent.** The hook's own
  output and the exact steps left to the run's target are typed into the
  session at once; a repeat failure gets a fresh note, never a duplicate.

### Changed

- The mic opens in a quarter of a second: the microphone stream stays warm
  for 90 s after a phrase, the server stream opens on the press, and the
  local recognition models never idle-unload while local recognition is on.
- Settings reopens on the screen you last had open (for the page's life).
- The mic's right-click menu is four controls; explainers live in Settings.

### Fixed

- A spoken "Stopped." is no longer cut off by its own stop chime.
- Local recognition works with PyAV 15+; `en-US` is accepted as a language.

## [0.9.6] - 2026-10-22

Connect GitHub once and git uses the sign-in too, the Map tab's Code Tree
reads at every zoom, and a worker's fence is a contract it cannot talk its
way out of.

### Changed

- **Leaves open as you zoom in.** A folder's leaves are packed so no two
  outlines ever cross, each leaf points away from its twig, and past ~24 px a
  leaf stops growing on screen so the gaps open instead (`lib/codetree/leafgeom.ts`).
  Every file is its own shape with free air at its tip.
- **Every name is attached to the thing it names.** A file's name sits at its
  leaf's tip reading outward (or on the base side with a hairline), a folder's
  name sits on its own clump rim where the twig enters or runs along its branch
  (else beside its fork on a dot), and nothing is placed by "nearest free spot":
  a name that would float, cross the canvas edge or touch another leaf is not
  drawn. Hovering a clump when zoomed in shows that clump's names. A perched
  bird's tag names its file when the bird's body covers the tip
  (`lib/codetree/labels.ts`).
- **Tests are root strands with tips, never leaves.** Each test file is the
  tip of a strand in a fan under the code it tests; a changed test lights its
  strand (`lib/codetree/roots.ts`).
- **Non-code files are roots.** The roots hold what keeps the tree standing:
  tests under the branch they test, docs, CI and config under the trunk. Every
  file that is not code is a root tip like a test, in a cooler soil tone: a
  code folder's README and config on its own limb beside its tests
  (`frontend · non-code`), test data beside the tests it serves, and docs/,
  .github/ and the repo root's files as clumps of one tap root
  (`docs, CI and config`). Leaves are code files only. The leaf piles and the
  scaffold are gone; a root limb never says `tests: tests` (`other tests ·
  tests/`).
- **The Map tour teaches the tree in a newcomer's order:** the tree, roots,
  birds and changes, rules, then your next step. The legend,
  cards, screen-reader summary and `docs/web-ui.md` say the same words.
- **Fences hold.** Widening, retargeting or lifting a started worker's fence
  needs a reason and is logged per worktree and shown in the session's
  Activity ("fence widened by <orchestrator>: why"); narrowing is free; a
  worker can never change its own fence and its children inherit it;
  `whoami` returns the fence; the orchestrator guidance says to fence at
  spawn and, when a worker is blocked outside, do it yourself or spawn
  another rather than widen by reflex.

### Fixed

- **Connect GitHub once and git uses the sign-in too.** The token from
  Connect GitHub (device flow or paste) served only the REST API; every clone,
  fetch and push went through git's own credential helpers, which on a Mac
  meant the `osxkeychain` prompt ("enter the login keychain password") at
  every provision, and Setup's "Let git push with this sign-in" refused
  whenever any helper existed. While a sign-in is connected (Settings token or
  `$GH_TOKEN`/`$GITHUB_TOKEN`), MindFlock's own git calls, every session's
  environment and the Push shell run with per-process git config that makes
  `mindflock git-credential` the one helper for `https://github.com`: no git
  config file is written, other hosts keep your helpers and SSH remotes are
  untouched. Covers provisioning, the pipeline's clones, merge and divergence
  fetches, Check I can push, and the agent's own push.
- **The tool hook no longer invents targets.** `2>/dev/null` is not a file
  named `2`, a `chmod` mode is not a path, and `cp X dir/` writes `dir/X`,
  not the directory, so a fenced worker is denied only for a real landing
  outside its fence (about 50 of 129 October denies were phantoms). The
  fence deny names the fence, who set it and the allowed paths, and points at
  `report_result(blocked)` instead of "ask the user" (hook rev 5).

## [0.9.5] - 2026-10-19

The ticket pipeline runs the same code as the server, so 0.9.4's provisioning
fixes reach ticket sessions.

### Fixed

- **The ticket pipeline runs the server's code.** It was started with the
  repo root's own `.venv` and imported `backend` from that folder, so with
  `MINDFLOCK_REPO_ROOT` on a dev checkout it ran whatever branch that
  checkout had (a 0.9.4 server's pipeline reported 0.8.7), and fixes to how
  ticket sessions are provisioned never reached them. It now runs the
  server's interpreter with `-P` and the server's own package first on
  `PYTHONPATH`.

## [0.9.4] - 2026-10-19

Ticket sessions on your own checkout push to GitHub and start from GitHub's
base branch, and fast-track no longer pushes while the agent is mid-turn.

### Fixed

- **Ticket sessions on a local checkout push to GitHub.** A ticket routed to
  your own clone (e.g. `~/code/app`) got `origin` = that folder, so fast-track
  and Push sent the branch into your laptop and Open PR failed with "none of
  the git remotes … point to a known GitHub host". `origin` is now the
  checkout's own GitHub remote; the checkout stays the fast clone source.
- **Ticket sessions fork from GitHub's base branch, not your checkout's stale
  copy.** When your local `staging` is only behind GitHub's, the base
  fast-forwards to GitHub's before the session starts; local commits of your
  own are kept.
- **Fast-track never pushes mid-turn.** An agent merging its base branch made
  the branch read "committed" with a clean tree, and fast-track pushed it a
  second later with none of the agent's work. Until a run has done something
  itself, the push / PR rungs wait for the agent's turn to end, like a commit.

## [0.9.3] - 2026-10-19

Fast-track no longer falls off the path after a failure it hands to the agent:
once the agent fixes it, the run carries on to the push and the PR.

### Fixed

- **Fast-track carries on after the agent fixes a failure.** A failed
  pre-commit hook (or check, red CI, a conflict) told the agent what failed
  and then stopped the run, so the agent's fix, even its own commit, never
  reached the push and PR. The run now waits for the fix and continues from
  it: the agent's commit is pushed and its PR opened, an uncommitted fix is
  re-committed. Twice per run at most; a fix turn that changes nothing stops
  with the original reason.
- A failed check result from an older commit no longer stops fast-track; the
  check is run again on the new commit.

## [0.9.2] - 2026-10-19

Per-repo base branches, so a repo that only has `main` can fork from and PR
into `main` while the rest use `staging`; and a New dialog whose *Runs in*
line stays put while you type.

### Added

- **Per-repo base branches.** Settings → Workspace → **Per-repo branches**
  gives a repo its own base branch (where its sessions fork from) and PR base
  branch (where its PRs point), overriding the Workspace defaults — for a repo
  that only has `main` while the rest fork from `staging`. A row's blank PR
  base means that repo's own base branch. Ticket sessions, Open PR,
  fast-track and the multi-repo ticket instructions all honour it.

### Changed

- **New is easier to read.** The line under the box says *Runs in [folder ▾]
  · on a new branch* and no longer rewrites a branch name as you type, which
  made it look like the folder followed your sentence. Its duplicate **More
  options** link is gone (the footer's button is the one way to the form), and
  **Let the agent set it up…** is now **Let the agent pick the folder…**, the
  other way to choose that same folder (on the phone too).

### Fixed

- New could swap the *Runs in* folder a few seconds after opening, while you
  were already typing, when the folder suggestions finished loading late.

## [0.9.1] - 2026-10-19

The map in the flow: the Map is where you already are — a tab on every git
pane, a chip on the row, a line in Make PR, a row in the bell — and every way
into it lands on the file or section you came for. Plus a sweep of the
day-to-day loop and of starting and finishing work, from five audits and a
hands-on walk of 0.9.0.

### Added

- **The Map tab is on by default** for git sessions (a header you customized
  keeps your choice), with a badge: the rail's zone chip (⛔ breaches, an
  unseen block, *plan · n*) or the changed-files count. In the calm first hour
  it waits in ⋯ until the session has changed something.
- **Every "Open map" lands on the spot.** Toasts, the push/PR refusal card,
  the commit warning, the rail chip, the bell, Thread worker rows (**Map**),
  Verify (**What could break**) and the palette (**Find file on map…**, straight
  into the find box) open the Map flown to the file and/or opened at the right
  part: breaches, scope requests, the plan, ⚠ Could break.
- **Plan ready reaches you.** While a declared plan waits for Go, the session's
  `redzone` summary carries `plan_pending`; the row and the Map tab show
  **plan · n**, the bell has a *Plan ready — review & Go* row, a Plan-first
  start opens the Map on its plan, and the phone shows the plan with **Go** /
  **Go — only the planned files**.
- **What could break, before you ship.** Make PR says "⚠ Could break: 9 files
  in 3 folders (2 tests) — See on map" under the base branch.
- **The Map says what to do next.** This session's row in the agents column
  ends on one next step — *Ask for plan*, *Review plan · Go*, *Review: ⚠ Could
  break (N) · Open diff*, or *N breaches — review*. The tour is built from what
  is on screen (no changes → no change steps; hidden targets skipped), adds
  *Plan first*, and ends on that next step.
- **Diff ⇄ Map per file.** Each Diff file header has a Map button; the Map's
  Open diff (file card, breach rows) opens that file. The Diff follows the
  session as it changes, has ↻, and is Unified in a narrow pane unless you
  picked Split.
- **Allow a file from the toast** when an only-here rule refuses one edit.
- **Ctrl+K N** jumps to the next session that needs you, in the bell's order;
  the palette lists those sessions first, with their state.

### Changed

- **The Map fits the pane.** The whole-tree view fits the tree itself between
  the agents column and any open panel, the ground is a thin band when there
  are no tests, **Plan & lists** (was *Session*) docks beside the tree in a wide
  pane instead of covering the card its rows open, tour cards sit beside what
  they explain, changed files are always named and names sit on a backing.
  In a small pane the card sheet scrolls with its actions on top, Esc or a
  canvas click folds the agents column, and `/` finds from anywhere in the pane.
- **Adding a keep-out over your own changes asks first** ("4 changed files
  are inside — pushing will be blocked…"), and the guard pill reads red
  **N breaches** whenever there are any.
- **One word per thing on the Map:** rules (⛔ Keep out / ✓ Only here,
  **+ Rule…**), fences only for an orchestrator's limits; other sessions read
  idle / waiting instead of "editing on its own branch".
- **Toasts last and are heard.** An Undo is no longer replaced by the next
  message, time on screen follows the text, and toasts are a live region.
- **Clicking the selected row takes you back to it** (terminal focus, drawer
  closed) instead of renaming it; rename is a double-click on the name, F2 or
  the menu. "Needs you" chips are buttons (Question → the bell, Pre-commit
  failed → Terminal, Setup failed → re-run, Checks failing → the PR), a stuck
  idle session reads **Idle 25m**, and chips are sentence case ("Committed",
  "Checks ✗").
- **Queue:** Ctrl/⌘+Enter sends now, Alt+Enter queues, ✕ offers Undo.

### Fixed

- Open PR succeeded silently (a popup-blocked `window.open`); it now offers
  the link, and Merge says "Merged <name> into <base>".
- The Map spun on "Growing the tree…" forever when the snapshot failed but
  the live poll worked; failures now say so with **Retry**, and a stale map
  says "may be out of date". Undo after a rule could say "Undone" when it
  failed. The file card's rule buttons now show an existing rule.
- Settings and Intake saves that failed still toasted success (and Intake
  re-swept); typed Intake fields saved only on blur.
- Saving a template under an existing name silently replaced it, schedule and
  all; the template editor dropped unsaved edits on a backdrop click or Esc.
- "Insert saved text" replaced the Task instead of inserting at the caret.
- Intake's ‹ Back and tab switches dropped a new ticket source, pasted token
  included; a failed save said "Fix the marked fields" with nothing marked.
- New kept an "agent not installed / not signed in" warning after you fixed
  it, kept the last opening's "work on the branch itself", and a missing
  non-default agent sent you to Setup, which only checks the default one.
- Verify closed a step editor and cleared the retry banner after a failed
  save; settings search could land on a hidden advanced fold.
- Device ✕ in the sidebar disconnected in one click (now asks inline).
- Accessibility: pane tabs are a tablist, sidebar rows take ↑/↓, the bell
  says how many need you, the palette is a listbox, and New / Settings /
  Setup / Intake controls are labelled and announced.

## [0.9.0] - 2026-10-15

### Added

- **Long jobs are not "stuck".** A background job the agent left running is
  judged against its own rhythm (the longest quiet gap it has already resumed
  from) and, when known, its expected duration: tell MindFlock how long it
  should take from the job chip's **Expected to take…** (30 min / 1 h / 6 h /
  24 h / custom), from the agent (`expect_background_job`), or by prefixing
  the command with `MINDFLOCK_EXPECT=6h`. Inside that window the chip reads
  "waiting on job · 2h 10m of ~6h"; passing it raises one bell row; "stuck" only
  after 1.5× the expectation (or when the job provably waits on itself).
- **Joint tasks: two people, two repos, one feature.** On a People connection,
  **Start a joint task** writes one brief; the other person accepts with their
  own folder, and both shared agents start with the brief and a shared
  **contract** (`CONTRACT.md` in each shared folder: what we're building,
  the interfaces between the halves, who owns what, done means). Either agent
  can read it and propose a change (`peer_contract`); a person accepts or
  rejects the proposal in People. **Mirror** keeps the other person's
  checkpoints flowing into a repo you choose as a `peer/…` branch (their
  history crosses the link as an incremental bundle; nothing is written to
  your working tree). The **joint check** is one checklist with steps tagged
  per side: each side's agent runs its own (`peer_check`), people answer the
  human steps, results sync over the link, and one verdict shows on both
  shared-session rows. A People tour (the "?" in its header, Help → Tours).
- **People, safer and plainer.** Unlinking never deletes the other side's
  work (the shared session is closed, its folder kept). A re-pair un-confirms
  the safety number and says so. Nothing from a shared folder crosses the
  link until both sides press *It matches*; Share, Mirror and Export wait
  for it too. Turning peer links off asks first and keeps every connection
  and share (Reopen brings a share back). The connection card is three
  groups — Trust, Share, Talk — with labels, a message thread where you are
  (and in the bell), an *It doesn't match* button, and export results in
  words ("Brought home as peer/ana in widgets (3 commits)"). The invite
  message says where to paste it. Settings search finds People under pair,
  join and link.
- **Sign in with GitHub, out of the box.** MindFlock ships the client id of
  its registered GitHub OAuth App, so Connect GitHub leads with one **Sign in
  with GitHub** button (a code typed at github.com/login/device) on every
  install. You authorize the app on your own account and can revoke it from
  GitHub → Settings → Applications. The token path and gh are still there,
  folded under *Or paste a token*; `MINDFLOCK_GITHUB_CLIENT_ID` or
  `github.oauth_client_id` still override the shipped app.

### Changed

- **Workflow Optimizer: time to commit, not time to PR.** A commit finishes a
  unit of work, so the headline is now the median time from the first real
  work to the commit, and pushing, the PR and review move to their own
  *After the commit* table. The recorder now notes each branch's commits
  (reading HEAD from the worktree's `.git` files; only commits authored just
  now count, so pulls, rebases, amends and merge commits don't), and
  history recorded before that gets estimated commit times, marked "est.".
  Idle time between turns on a branch that already had a commit no longer
  reads as a "Committed, not pushed" handoff — it's your time, left out by
  default like any other turn of yours.
- **Workflow Optimizer: show only the phases you care about.** Every chip in
  the legend is now a switch: click one (say, everything but *Agent working*
  and *Pre-commit hooks*) to hide it, and its time leaves every number, the
  same way your own time does — click the struck-out chip to bring it back.
  The choice is remembered.
- **Workflow Optimizer: count pushing, the PR and review when you want.**
  The legend under the bar ends with *After the commit:* chips (Committed,
  not pushed · Pushed, no PR yet · PR open — waiting), off by default;
  switch one on and its waits join the headline time. Clicking any chip,
  view button or unit no longer scrolls the panel back to the top.

Round 5 of the fresh-eyes UX lab: seven judges who could only use the UI walked
0.8.7 as first-time users, and every surface was then simplified first and
given a short, replayable tour second.

### Added

- **Tours — one per top-bar menu, replayable.** The five-slide welcome is now
  one welcome card; "Let's go" starts a coach-mark tour over the Get set up
  checklist. New, Intake, Verify, Schedule and Settings each have a 3–6 step
  tour drawn on the live screen (a ring on the real control, one sentence
  each), which opens once by itself during the calm first hour and never
  again on any of your devices. Replay any of them from the **?** in the
  dialog's header, **Settings → General → Tours**, or the command palette
  ("Replay Intake tour").
- **A terminal first run that tells the truth.** `mindflock init`, `doctor`,
  `serve` and install.sh print one "Three steps to your first agent" block
  with ✓/✗ and "← you are here", and end on exactly one `Next:` line.
  "You're set" shows only when tools, the agent sign-in and a project folder
  are all done. `doctor` is grouped — Needed to run an agent / Needed to ship /
  Optional — with a legend; optional items (Tailscale, MTU, gh…) never enter
  the first-run fix loop and are never installed by pressing Enter. The
  `serve` banner boxes the browser URL ("it walks you through the rest") and
  prints no phone-view box in local mode. `--help` is grouped and ends with
  "New here? Run mindflock init". README opens on a 3-step "Get started".
- **Verify: empty checklists, honest states.** Start an empty checklist and
  write the steps yourself; branches with no commits are marked and refused
  ("Nothing to check yet — this branch has no commits") and the checklist is
  re-written by itself once the session commits. "Not written yet" is its own
  grey state, off the Failed badge. **Check now** is visible on every card
  with unchecked agent steps; the pane's SHIP menu shows the verdict beside
  Open PR and asks before opening a PR on a failed branch; a failed step
  reaches the bell. "Verified on branch · by you / by the agent".
- **Intake → Auto-start is one home**: three labelled switches (Tickets / PR
  review comments / New issues), each saying how often it checks, plus
  "Pause all auto-start"; the other tabs show one status line and a Change
  link. Empty PRs / Issues tabs show one card (Connect GitHub → pick a repo →
  turn on). Each ticket row says which repo it goes to; "Open session ›"
  closes Intake and shows the session. "Create a token ↗" for every tracker.
- **New: a folder you name but that doesn't exist** shows "No folder at …" and
  a **Create this folder** button — nothing is created, git-inited or
  remembered on its own. A non-git folder asks one question: make it a git
  repo first, or just run in it.
- **A draggable folder picker.** Every editable folder field (Settings →
  Workspace folder, New's Folder, "Runs in", the template editor, peer links)
  has a 📁 Browse… button that opens one floating "Pick a folder" window you
  can drag and resize; Esc closes it, Enter picks, and it remembers where you
  left it.
- **Every tour scrolls to its step** (and opens a closed fold first), so no
  step hides below the fold. The Settings tour now walks seven stops across
  Connections, search, Agents, Workspace, "Show advanced settings" and Help.
  Tours and the hints switch live under **Help** at the bottom of Settings →
  General.
- **Settings search says what is behind each result** ("Phone alerts — push
  notifications to your phone (ntfy)" vs "Your phone — use MindFlock itself
  from your phone"), in Settings and in the palette; title matches rank first.
- **The top bar fits any width ≥ 360 px**: Settings, Schedule and Verify fold
  into one ⋯ (with their badges) as the window narrows; New, Intake and the
  palette never fold. Session menus flip and scroll so Delete… is always on
  screen. The Close toast has a real **Undo** button that holds the toast
  while you hover or focus it.
- **Schedule shows the same one-line schedule everywhere** (card, New's
  template chip, Intake → Auto-start): "Every day at 07:30 EDT · next Fri
  07:30 (tomorrow skipped)". A compact in-card editor changes just the
  schedule; Edit keeps the full form. Run-history names are links.

### Changed

- **On rails in the first hour.** Verify is hidden from the top bar until a
  checklist exists and Schedule until a template exists (Alt+V / Alt+S, the
  palette and the URL still open them); the first paint is calm until the
  server answers, so the full chrome never flashes and collapses. Setup shows
  steps ①–③ only: "All checks" lists just what blocks getting started,
  Tailscale/MTU/sudo fixes moved to Settings → Your phone, the first-start
  CLI transcript moved to Settings → System logs, step ① says "Install Claude
  Code". Once a session exists, Setup's primary is **Show my session →** (not
  "+ New session"). The welcome card no longer sends a 0-session user into
  the tracker wizard, and every exit marks it seen.
- **New: one primary button, Start.** The folder is a real picker under the
  task box ("Runs in 📦 repo · own branch … · change"); "Let the agent set it
  up…" is secondary with a bounded wait and one recovery; "More options"
  holds Name, Fast-track and Save as template, with everything a first-hour
  user can't use yet under a nested Advanced fold. Uninstalled agents sit
  behind "More agents…". Push / Open PR are greyed with a reason while
  there's nothing to push or no GitHub. The Close toast is the Undo; Delete
  says uncommitted work is lost; a second ✕ within 400 ms is ignored. Fast-track
  levels read the same everywhere; "⚠ Skip permission prompts" wears its
  warning on every chip.
- **Settings opens on Connections** (the status page); budget / resume /
  revive / sleep moved under General's Advanced fold; "More connections"
  folded; Agents shows "Not installed — how to install" beside the picker and
  Test answers in words; Your phone is live ✓/✗ rows with the QR only once it
  will work; Your devices puts "Add a device" first. Connect GitHub: the token
  path is the one numbered path (the gh CLI route folds under "Other ways"),
  a **Done** after "✓ Connected", and "Check I can push" names the repo and
  remote and gives one fix.
- **Intake: Test saves nothing.** Testing a new ticket source persists
  nothing; Finish is the one save and the "Connect your tracker" step ticks
  only from a saved source whose test passed. Jira errors are sentences
  ("No Jira site at <host> — check the Site URL"). A source that can't
  connect says so instead of "No tickets are assigned to you".
- **Schedule never reports a failed run as a success.** Agents are tagged
  "(not installed)" and a schedule with one won't save; Run now and scheduled
  fires with a missing agent record a failed run ("Last run failed: …"), red
  card, badge. Custom (cron) is seeded from the days and time on screen;
  every mode previews its next runs; one time format and the zone of the
  computer that runs schedules. One word: template.
- The mobile page's New sheet uses the desktop's words (Start / Let the agent
  set it up… / More options) and the same Delete warning. A template named
  "pr-…" is no longer shown as a PR session. At 420 px a modal opened from
  the sidebar drawer closes the drawer first and the Setup chip stays reachable.

### Fixed

- The terminal scroll speed reset on every restart and every reload: the
  server re-applied a legacy file instead of the synced setting at boot, and
  the browser applied the sub-line part only once Settings → General had been
  opened. The setting is the source of truth now and the app applies it at
  boot. Settings → General leads with the scroll speed; budgets, resume and
  sleep sit in a named fold that starts closed, and Help comes last.
- Auto-split refused a folder that wasn't a git repo even with "Make it a
  git repo first" ticked; the split path now runs the same `git init` + first
  commit as a plain start.
- **Database explorer drivers survive updates.** A driver installed with
  **Install driver** (psycopg, pymysql) vanished after every engine update or
  reinstall. It is now recorded in `~/.mindflock/dbclient/drivers.json`;
  updates carry it (`uv tool install --with …`, `pipx inject`), and one an
  update still dropped (install.sh, a hand-run reinstall) is put back in the
  background when the server starts ("Reinstalling psycopg after the
  update…"). `mindflock doctor` lists them.
- Verify's **Fix…** on a failed checklist returned a 500 (`create_instance()`
  missing `request`), as did Run; errors are plain sentences and never print
  an API path.
- Testing a ticket source saved it (and its token) and ticked the setup step;
  the Install window closed before showing success; the sign-in terminal's
  highlighted option was unreadable; Reopen left "Recently closed (n)" stale.

## [0.8.7] - 2026-10-14

A pass over New, Intake, Verify, Settings and the first hour, judged by
fresh-eyes testers who could only use the UI (never the code or docs).

### Added

- **Templates are easy to reach and can run on a schedule from anywhere.**
  The template strip shows on the New dialog's first page; each template has
  ▶ Run now and ⏰ Schedule… right on it. "Schedule a session…" is in the
  command palette (also found by "recurring", "cron", "nightly"), and
  scheduled templates are listed under Intake → Auto-start.
- **Verify says yes or no.** Every checklist leads with a verdict (Verified
  on branch, Verified live, Failed, 2 of 3 checked, Agent checking…) and the
  list is grouped Failed · Needs you · In progress · Verified. The same
  verdict shows as a chip on the session's sidebar row and pane header.
  **Check now** runs a checklist before merge without losing the after-merge
  check. You can ask for a checklist for any branch (even one no session was
  on), or start an empty one and write the steps yourself. Failures are red,
  turn the top-bar badge red, and reach the bell.
- **Start a ticket in the repo you choose.** On a source with several repos,
  each ticket row shows where it will go and why, and its Options have a
  Repo picker.
- **Search settings**, from a box at the top of Settings or the command
  palette ("github", "worktree", "parallel", "phone" all land on the right
  control).
- **Each surface has a URL**, so the browser's Back closes New, Intake,
  Verify, Settings or Templates instead of leaving the app.
- **Light/Dark in Settings → Appearance**, and a first launch follows the
  system's colour scheme.

- **Cron sessions: templates run on any cron schedule.** Besides every day /
  weekdays at a time, a template's schedule can be a cron expression
  (`*/30 * * * *`, `0 21 * * 1-5`, `@weekly`), previewed in words with its next
  runs as you type. Each fire starts a fresh session with the prompt sent; a
  scheduled run is skipped while the previous one is still working or waiting
  on you, so a slow job never stacks sessions. A template can also carry an
  autopilot depth (commit, push or open a PR) that every run is armed with.
  Cards show the last 20 runs; a scheduled run that can't start is a bell row
  and a push. `mindflock run <template>` starts one from a shell and
  `mindflock templates` lists them.
- **Fast-track tells the agent what failed.** When a run stops on something
  the agent can fix (a pre-commit step or the verification check failed, CI
  went red, the PR conflicts with or is behind its base), the agent gets a
  one-line `[MindFlock note …]`: what failed, where to look, and to fix it
  and commit, or to stop and tell you when it clashes with someone else's
  work. It is typed only once the agent is idle and never while you type. The
  ✗ tooltip and the *fast-track stopped* toast say the agent was told. Team
  run members are left to their run's own fix prompt. On by default; turn it
  off in Settings → Workspace → Advanced.
- **Workflow Optimizer: where each ticket's time goes, start to PR.** A new
  built-in extension (sidebar bar **Workflow**, palette "Workflow:
  Optimizer") records every session's phase — setup, agent working, waiting
  on your answer, your turn, idle while you're away, pre-commit hooks,
  recovering from failed hooks, committed-not-pushed, pushed-no-PR, PR open,
  usage limit — and breaks each work item (one branch's trip to a merged PR)
  down by them. It shows the median time to PR (and active time, without idle
  hours), time to merge, which phase is the bottleneck with what to change
  about it, a weekly trend, and every item's own timeline. Recording starts
  when you install it; server downtime shows as untracked, never as work.
  Your own time — answering the agent, your turns, idle while you're away —
  is left out by default, as if you answered instantly, so the bottlenecks
  are the agent, tooling, handoffs, limits and review; the **Include my
  time** switch in the dashboard counts it again.

- **Memory guard.** MindFlock reads memory pressure (available memory plus
  PSI) and, while it runs low, holds new agents that agents or the ticket
  queue would start (a person's New and Restart are never refused), starts no
  new team-run lines, and shows a notice. An agent that died mid-turn comes
  back with "continue where you left off" queued, and **Restart all** above
  the rail brings back every offline agent at once.
- **Sleeping agents.** An agent idle for 45 minutes (5 while memory is low),
  unwatched and with nothing waiting for it, is put to sleep: its CLI and MCP
  servers stop and their memory is freed, the row says **Sleeping**, and
  opening it or sending it anything (including another agent's message)
  wakes it in the same conversation. Settings → General.
- **Agents, not MindFlock, are what the OOM killer takes.** Every agent
  launch raises its own `oom_score_adj`, so under memory pressure the kernel
  kills a test run or an agent before the server; an agent killed that way
  comes back by itself once memory recovers (at most 3 times an hour).
- **`mindflock slot -- <command>`**: a machine-wide gate for heavy commands
  (test suites in commit hooks) so several sessions take turns instead of
  running out of memory together. One slot below ~32 GB of RAM, else two
  (`general.heavy_slots`).
- **Shared MCP servers** (opt-in, Settings → Agent orchestration): a stdio
  MCP server you mark as shared runs once per machine and every Claude window
  connects to that copy, instead of one copy per window.
- **Schedule** on the top bar (Alt+S): your templates and what starts by
  itself, in one place — what runs next, scheduled templates with Change
  schedule, Skip next and Pause, and saved setups. Its template editor uses
  New's folder explorer, agent picker and Works in.
- **Task headlines.** The line under each session in the sidebar is a short
  verb phrase of what it's working on ("Fix pin bar drawing below
  terminal"), made by fixed rules (no model) — or your own words when the
  rules aren't sure. Hover it for the prompt it came from.
- **Branch session (Ctrl+K B).** Like Duplicate, but the copy gets its own
  worktree on a new branch cut from the session's current commit, with its
  uncommitted changes copied across (the original is untouched). Git
  repositories only.
- **Customize the pane header.** Customize now has two pages, Sidebar and
  Pane header: choose and order the tabs and buttons along the top of every
  session (default Agent · Terminal · Diff · Queue · ⏩ · Copy all), with a
  live preview. Words until they don't fit, then icons; ⋯ is always on the
  right and holds everything switched off.
- **ⓘ tips** replace the "Learn more" folds: hover or tab to the icon for the
  explanation, tap it on a phone.

### Changed

- **Intake sources: add once, edit where it shows.** No more card lists:
  each source's heading in the work list has **Edit** (red **Fix** when it's
  broken) that opens its settings right there; one **+ Add source** adds a
  tracker or a repository, and a repository is added once with "Use it for"
  ticks (PR comments, new issues, Verify). The ticket view filters are one
  **View** menu, and Settings → Connections → Open in Intake lands on that
  source.
- **Adding a source starts with nothing picked**, and nothing names a tracker
  until you choose one; GitHub Issues as a tracker and a GitHub repository's
  issues are told apart.
- **The New dialog** sits centred with room above and below, its folder
  suggestions are one compact line, and Works in reads as clean aligned
  options. **New, Intake, Verify and Schedule open at the same top edge** and
  don't move as their content changes.
- **Pane header:** Terminal and Map are tabs again in every pane (calm mode
  had hidden them), a **Copy all** button copies the open terminal's whole
  history, and there is no Pause button (the palette, `mindflock pause` and
  the API still pause; ▶ Resume shows only on a paused session). The ⋯ menu
  opens fully on screen.
- **Sidebar rows:** the actions menu is a ⋮ at the right end of the row (on
  hover and the selected row), and right-clicking a row opens it.
- **The server uses far less memory** — about 230 MB instead of growing past
  1 GB — by capping glibc's per-thread arenas and reading transcript tails
  instead of whole files.

- **One agent card everywhere** (Connections, Settings → Agents, Custom
  agents, Setup): the agent's status and its one next step — Install, Sign
  in, or Test — with Test answering "Signed in as you@example.com". The
  sign-in window describes what the agent's terminal really asks. A session
  whose agent isn't signed in says **Not signed in — Sign in**, not "Idle" or
  "claude exited 1"; Setup's "Start your first agent" ticks only once the
  agent has actually started working.
- **A calm first hour.** Until you have a few sessions the sidebar shows
  sessions, New and Setup, nothing else; it no longer flashes the full
  layout on load. The welcome tour opens once (per person, synced), and
  setup shows one count everywhere.
- **One menu per session** (the row's ⋮ and the pane's ⋯ are the same, in
  groups), **Commit…** only when there is something to commit, the session's
  task in the pane header ("Task: …", kept on the server). Names are
  shortened in the middle, so "-2" stays visible.
- **New:** a git folder defaults to a separate worktree and shows the branch
  it will create (the real "-2" name when the repo is busy, and who else is
  in it); Folder → Agent → Task → Create, the rest under More options; what
  you typed is never thrown away; "Create session" starts straight away;
  agents that aren't installed are marked and refused; a blank name is taken
  from the task; "Save as template…" saves the whole form.
- **Intake:** a new ticket source auto-starts nothing until you pick a state
  or label (existing sources are unchanged); text saves as you type and only
  then says "Saved ✓"; tabs named **GitHub PRs** and **GitHub issues**; the PR feature is "Auto-
  address review comments" and starts off for new setups; one **Start** verb
  on every row; plain reasons when a ticket is skipped.
- **No more Pause intake.** The sidebar Tickets bar's ⏸ and Intake's
  **Pause intake / Resume intake** are gone: each tab's own switch (Auto-start
  tickets, Auto-address review comments, Auto-start new issues) already turns
  its automation off and on. Anything an earlier pause turned off simply
  shows as off — turn it back on with its switch.
- **Settings:** Notifications opens with "Where alerts go", alerts are in a
  few plain groups with one-line descriptions, and "a session finishes its
  work" is on for anyone who never changed their alerts; Connections leads
  with your agent, GitHub and tracker; Connect GitHub is three numbered steps
  with the result shown in the dialog; phone alerts keep the same topic;
  Workspace shows where worktrees live (copyable, checked as you type); basic
  mode shows no power-user controls; every save shows "✓ Saved".
- **Words:** one vocabulary across the app — *agent* (never "Agent CLI" or
  "provider"), *auto-start* (never "ingestion"), *checklist* and *step*
  (never "plan").

- **Workers always stay with their orchestrator on the rail.** A worker now
  draws directly under its parent's family whatever the saved order says.
  Dragging a worker elsewhere no longer un-nests it (it only reorders among
  its siblings), dragging an orchestrator carries its workers, and the row
  numbers, Alt+N and Ctrl+Tab follow the family order.

### Fixed

- **Pause sticks.** Opening (or having open) a paused session's pane no
  longer relaunches its agent; the pane shows "Paused · Resume" instead.
- An OOM-killed agent is no longer relaunched by its own launcher three
  seconds later (and, on a second kill, into a fresh conversation); a killed
  provisioned agent reads Offline, not Idle.
- Claude Code's "This session is being continued…" compaction message no
  longer becomes a session's task line.

- Aider (and other API-key agents) no longer read "Connected" without a key.
- Notification rules no longer show raw `{detail}` placeholders.
- The command palette no longer offers "Join with code W0RK-TREE" for
  ordinary words, and never makes Push/Merge/Delete the Enter default.
- Esc closes the Shortcuts sheet; top-bar tooltips show the shortcut that
  actually works (Alt+N in a browser tab).

## [0.8.6] - 2026-10-13

### Added

- **An intake source can span several repos.** Add more than one repo to a
  ticket source (each with optional hint words) and every ticket is routed to
  the repo(s) it needs: by its labels, then its title, then a one-shot ask to
  the agent CLI when those can't decide, else the first repo. The ticket row
  shows the choice and why ("→ vnext-frontend: label 'frontend'"). A ticket
  that needs two repos starts in the first, and its prompt lists the other
  repo's path with the steps to branch and open a separate PR there. A source
  with one repo works exactly as before.
- **Templates can run on their own.** Each template card, and a "Run template:
  …" row in the command palette, has **Run now**: it starts a fresh session in
  the template's folder with its prompt already sent. A template can also run
  on a schedule (every day or weekdays, at a local time). Only the automation
  device fires schedules, a slot never fires twice, and after downtime only the
  most recent missed run fires.

### Changed

- **Settings opens on the basics.** Six screens (General, Connections,
  Notifications, Agent CLI, Workspace, Appearance) by default; the other
  thirteen — other devices, your phone, people, providers, accounts, security,
  troubleshooting — sit behind "Show advanced settings", a preference that
  syncs across your devices. Advanced controls on the basic screens (phone
  push, usage-window warming, fast-track depth, …) moved into collapsed
  "Advanced" folds. Deep links to an advanced screen still open it.
- **Settings and Intake are easier to scan.** A field's hint sits close under
  its own control and the next field starts clearly below it, so a hint can no
  longer read as the label of the field after it. Sections, cards and button
  rows got room to breathe, and on a narrow window the Settings nav becomes a
  row of tabs.
- **Ticket source cards show the essentials first.** The claim label, "move to
  state on start", "comment when moved", Test-filled IDs, thinking effort and
  fast-track depth moved into an "Advanced options" fold that opens by itself
  when one of them holds a value you set.
- **First-run setup is three steps.** Install the tools, sign in to your agent,
  start your first agent; connecting GitHub and a tracker are two optional
  steps, and the phone (Tailscale) moved to a closed "Optional, later" group
  that no longer counts toward the setup chip. Optional tools (Tailscale,
  bubblewrap, cloudflared, …) no longer hold the install step open.

## [0.8.5] - 2026-10-13

### Fixed

- **A session whose turn has ended no longer reads "Working" just because the
  agent left a background job running.** Claude Code reports a session busy
  while any of its background shells is alive, so one leftover job (a wait
  loop that could never end, in the case that found this) kept a finished
  session "Working" for over half an hour. MindFlock now looks at each such
  job: one still using CPU or writing output keeps the session Working; a
  quiet one reads Idle with a "job waiting" chip; one quiet for 15 minutes, or
  one that provably waits on itself (a `pgrep -f` loop that only matches its
  own command line), reads Idle with a red "job stuck ✕" chip that stops it.
  Autopilot and the MCP `wait_for_session` tool hold while a job is waiting,
  never for a stuck one. Linux and WSL only; macOS is unchanged.

## [0.8.4] - 2026-10-12

### Fixed

- **The Usage figures (day, week, month, year, and each session's cost) are
  now right.** Every API reply was counted several times, because Claude Code
  writes one reply as several transcript lines, and copies them again when a
  conversation is resumed: totals came out about twice too high. At the same
  time the work done by subagents (the Agent tool) was never counted at all,
  and that is often most of it. Both are fixed: each reply counts once, and
  subagent work counts, priced with the model it actually ran on.
- **The year total no longer shrinks when Claude Code deletes old
  transcripts.** A day's total is remembered and never drops because its files
  disappeared. Totals saved by older versions were inflated, so they are
  recomputed where the transcripts still exist; older days are kept as an
  estimate, and the Usage popover says "Includes estimates before" that date
  under the year. The old file is kept as `usage-history.v1.json`.
- **A session's cost no longer picks up its sibling's conversations.** When a
  window and its copies share a folder, each window now remembers every
  conversation it has had, so a conversation started with `/clear` after a copy
  was made, or windows working at the same time, are counted for the right
  window.

## [0.8.3] - 2026-10-12

### Fixed

- **Ctrl/Cmd+Enter in the New dialog's sentence box no longer creates an
  empty "untitled" session.** On the first card the full form isn't shown, but
  the shortcut submitted it anyway: no name, last time's folder, and the
  sentence thrown away. It now reads the sentence, like Enter and **Review
  details first**. A list still starts its rows, and the full form still
  submits as before.

## [0.8.2] - 2026-10-12

### Changed

- **The New dialog looks and works as it did in v0.7 again.** It opens on the
  compact *What do you want to work on?* card with **Set it up myself
  instead**, **Review details first ↵** (what Enter does) and **Create
  session**; the full form is page 2, with **← Back** to the sentence and no
  describe box of its own. The form keeps Templates, last-used pre-fill
  (Name → Enter creates), Runs on, Fast-track and the folds. Page 1 and the
  Ticket tab share one top edge at their natural heights; the form is
  centred.

- **One wording across the UI, CLI and MCP.** The CLI gains `close`,
  `delete`, `pause` and `resume` (`rm` and `rm --wipe` stay as aliases). The
  MCP `kill_session` tool keeps its name but is titled "Close or delete a
  session". Pause and Close now say how they differ: Pause keeps the session
  in the sidebar to resume, Close moves it to Recently closed. Fast-track has
  one set of levels; both `off` and `leave` are still accepted, so no saved
  state needs migrating. "shipped" is replaced by the actual step (committed,
  pushed, PR opened, merged); Verify says "pushed".
- **The row menu, the command palette and the keyboard chords read one
  action table.** Where they disagreed, one rule now applies everywhere. Merge
  PR is offered only once a PR is open. A chord for an action that isn't
  available says so instead of firing a request the server refuses.
- Relative ages read "5m ago" everywhere (was "5 min ago" in some places).

### Fixed

- Five small stores (aliases, hidden windows, session owners, people, shared
  branches) were rewritten in place, so a crash mid-save could truncate them.
  They now write atomically, and their files are private to you (0600).
- The "is there a GitHub token" checks disagreed with the token actually
  used: one checked config.toml first, the real chain checks it last. A token
  kept only in config.toml showed "none" in Connect GitHub and Test. All of
  them now use one chain.
- About a dozen dialogs (Rename among them) closed when a click or a text
  selection *ended* on the backdrop. Every dialog now shares one shell that
  closes only on a press that starts on the backdrop.

### Internal

- `backend/web/server.py` shrank from 16,931 to about 11,400 lines. Route
  groups moved to `backend/web/routes/`. The autopilot, Verify, prompt-queue,
  state-event, session-removal and red-zone code moved to their own
  `web/core/*_driver` / `state_events` / `session_removal` modules. One
  subprocess helper (`core/proc.py`), one atomic-write helper
  (`backend/fsutil.py`) and one git helper (`backend/gitutil.py`) replace
  dozens of copies. NewSessionDialog and VerifyDialog are split into modules.
  About 300 pytest checks that grepped the built bundle are now vitest tests
  against the source. Five routes with no caller, their code, and unused
  functions and aliases are gone.

## [0.8.1] - 2026-10-11

### Added

- **The desktop app updates itself.** Automatic updates are on by default
  (Settings → Advanced → **Install updates automatically** turns them off):
  a downloaded app release — engine first, then the app — or an engine-only
  release installs on its own once you've been away for 10 minutes (system
  idle, or the screen locked; a minimized window also counts for an
  engine-only update) and no session on this machine is mid-turn, waiting at
  most 2 hours for that. "Skip this version" is honoured, each version is
  tried at most once per run, an update the app can't apply here (e.g. macOS
  refusing the swap) is left to the toast's button, and nothing installs on
  quit. Afterwards the app says once what happened ("Updated MindFlock to
  0.8.1 while you were away"). The decision is a pure function
  (`autoUpdateVerdict` in `electron/update.js`) with its own tests.

- **Shared folders on macOS.** A peer-link shared session now runs on a Mac,
  under a deny-by-default Seatbelt profile (`sandbox-exec`, built into
  macOS). Linux keeps bubblewrap. The profile gives the agent the same set
  the Linux sandbox does, at the same paths:
  - read-only: system code, the agent's own runtime and the repo's git dir;
  - read-write: `work/` (but not its `.git` file) and its own home (with a
    private `TMPDIR`);
  - network: the in-sandbox bridge to the egress proxy, and nothing else.
    That means no DNS, no other local port (the MindFlock server included)
    and no other host.

  It also takes back what Apple's baseline profile would leak: other
  processes' argv and environment (`kern.procargs2`) and process info. The
  keychain stays unreachable. The agent runs in its own session, so
  keystroke injection into the pane (`TIOCSTI`) fails, while a small
  supervisor outside relays resize and signals. The doctor reports the
  built-in sandbox on macOS, and Settings → People no longer says a Mac can't
  share a folder. On a Mac, claude's login is read from the keychain. New
  provider profile field `tmpdir_env` (TOML `[peer] tmpdir_env`): claude
  sets `CLAUDE_CODE_TMPDIR`, which otherwise uses a fixed `/tmp/claude-<uid>`.

### Fixed

- **A desktop app run from source no longer offers updates it can't do.**
  The dev shell (and any unpackaged `electron .` run) used to show the
  "Update available" toast and an OS notification for every release, and its
  Update button fell through to "This app can't update itself here — install
  the download that just opened". A source run now skips release checks
  entirely (logged in `main.log`), refuses the update run, and Settings →
  Advanced says "running from source — update the checkout with git" instead
  of a button. A packaged app pointed at a developer checkout
  (`MINDFLOCK_REPO`, or an editable engine) no longer shows the engine-update
  toast either.

- **A shared session no longer logs Claude Code out on the host computer.**
  The sandbox used to get a copy of claude's whole login, refresh token
  included. Refreshing rotates that token, so once the sandboxed claude
  refreshed, the host's stored copy was dead and every other claude on that
  computer had to log in again. Only the access token is seeded now (Linux
  and macOS). `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token`) and
  `ANTHROPIC_API_KEY` pass through when the server has them. A launch with
  no login, or one about to expire, is refused with the fix ("run `claude`
  here once") instead of starting an agent that can't log in.

## [0.8.0] - 2026-10-11

### Added

- **Usage Optimizer** (a built-in Addon API v3 extension, id `optimizer`,
  bar **Usage**). The thesis: a plan window is use-it-or-lose-it, so the
  dashboard scores **capacity used** — the share of the windows your plan
  could have filled that your windows actually reached (a window that reset
  at 40 % counts 0.4, one you never opened counts 0) — per provider (Claude,
  Codex, Antigravity) and overall, over 24 h / 7 d / 30 d. Live cards show
  the active window and the weekly cap with a pace reading (used share vs.
  elapsed share, the projection at reset, the time the limit lands at the
  recent burn). Advice follows from it: draining faster than the window
  while you are at the keyboard says to move routine work to a cheaper model
  (`/model sonnet`, lower effort) so the lockout does not fall in your
  working hours; a window about to reset half-empty, or idle unattended
  hours, say to queue work. Charts: window fill (one bar per reset, tinted
  by whether you were there), an uptime strip (working / idle / locked out /
  no sessions, with a "you were here" row) and a time split that separates
  **attended** time (someone typed into MindFlock in the last 10 minutes)
  from runs on their own (overnight, after hours, looping queues), plus
  tokens per hour for Claude. A sampler records one reading per provider per
  minute (change-driven, 5-minute heartbeat) into
  `~/.mindflock/usage_optimizer.jsonl` (35-day retention); routes under
  `/api/optimizer` (`summary`, `sample`, `samples`). Opens as the dialog or
  as a grid window.
- **The Map opens fast and explains itself.** The focused pane prefetches its
  Map, the server warms every session's snapshot at boot, and the import-scan
  memo is kept on disk (`~/.mindflock-assistant/.code-map-cache/`), so the first click is a cache hit instead of "Growing
  the tree…" for seconds (3.2 s → 0.4 s with a 3 s snapshot). A six-step tour
  opens over the first Map you see (synced: `prefs.map_tour`) and replays from
  **? Guide**. The default surface is calmer: the rule tools sit in one
  **Rules** group, the guard pill waits for a zone, the bird index lists five
  changed folders (then **Show all N**), the session split shows only when
  another session changed something, and an empty Rules list is gone.
  `MINDFLOCK_CODE_MAP_WARM=0` skips the boot warm-up.

- **Two people on one pushed branch.** The New dialog's Base branch picker
  offers, for a remote pick `origin/x`, **Work on x itself (shared with
  whoever pushed it)** next to the default new branch: `POST /api/instances`
  `continue_branch: "x"` (with `base_ref: "origin/x"`) checks the worktree out
  ON `x` tracking `origin/x` (fetched first; 409 naming the worktree when `x`
  is checked out elsewhere; 400 for a non-remote ref). Rows carry
  `shared_branch` (a ⑂ on the rail row) and `behind` (↓N on the pane head).
  Every push now fetches its branch first and answers 409 `diverged` ("x
  moved on origin: N new commits by …") instead of a rejected shell push; the
  card offers **Rebase onto origin/x and push** (`POST
  /api/instances/{t}/rebase-remote`; a conflict aborts and names the files)
  or Cancel — never a force-push. The MCP's `ship_session` reports it as a
  `diverged` step; `get_session` carries `shared_branch` and `behind`.
- **Connections is the dashboard.** Settings → Connections lists every
  outside thing MindFlock talks to, one row each, in three states
  (connected / needs attention / off) with one action and one Test per row and
  the fix command with Copy: every agent CLI (the default marked; Sign in
  opens the in-app login terminal, Off shows the install command), GitHub
  (needs attention when the token's last Test failed), each ticket source,
  Your devices, Your phone (a `/m` load in the last 7 days), People, the MCP
  auto-attach (needs attention when the last launch got no tools, naming the
  CLI), each saved database connection with its last Test, ntfy (the last
  push), and extensions — including ones that failed to load. A header line
  counts "N connected · M need attention · K off"; it refreshes every 30 s
  and on `mf:connections-changed`. Row contract in
  [docs/web-api.md](docs/web-api.md); the old `status` vocabulary stays one
  release as `legacy_status`.
- Extensions that fail to load at startup are recorded (file + error) and
  listed on Settings → Extensions — now its own nav group — and in
  `GET /api/addons` `failed`, instead of only being logged.

- **A person behind your devices.** Settings gain `person` — `{id, name,
  git_name, git_email}` — one identity all of one person's devices share
  ([docs/people.md](docs/people.md)). The id is made once (an existing store
  gets it on its first start), a device that pairs adopts the inviter's, and
  devices paired before this settle on one over settings sync (the automation
  device's, else the smaller). Every request proxied to another device carries
  `X-MindFlock-Person`; new sessions record their person (`person` on
  `/api/instances` rows), fleet events and ticket claims carry it, and MCP
  `whoami` returns `person: {id, name}`. With a git name and email set,
  MindFlock's own commits — fast-track/ship, team-run merges, the peer-link
  export (no longer the anonymous "MindFlock peer") — are authored as you.
  `GET/POST /api/person`; a **You** card for Settings → Your devices. The
  person is an identifier, never a credential: the token and pairing still
  gate everything.
- **One keyboard per session; see who else is there.** A session has an
  owner (the person it was created for; `POST /api/instances/{title}/owner`
  reassigns it), viewers, and one driver
  ([docs/people.md](docs/people.md#owner-driver-viewers)). The first person to
  open a terminal on a session nobody drives holds its keyboard; everyone
  else's terminal is read-only — a keystroke shows "Alice is driving — take
  control to type" over the pane — and `/send`, the prompt queue, Send now
  and `/answer` (so the MCP's `answer_prompt`) answer **409** `driven by
  <name>` unless `"take": true`. `POST /api/instances/{title}/driver`
  `{"take"|"release": true}` hands it over (the previous driver is told by a
  `session.driver_changed` event); it lapses after 10 idle minutes and when
  the driver's last terminal closes. `/api/instances` rows gain `owner`,
  `driver`, `driver_name` and `viewers` (`session.presence_changed` on every
  change; remote rows pass through unchanged, and taking a remote session's
  keyboard rides the gateway). The rail shows up to three presence dots per
  session, the driver's ringed, and the pane header a **Driving** /
  **Watching — take control** button — only once someone besides you is on
  the session, so one person across their own devices sees no change. MCP
  rows carry owner/driver/viewers and `whoami` says `you_drive`.

- **Shared ticket claims, through the tracker.** Starting a ticket now says so
  on the ticket: it is assigned to you (when unassigned; never on an
  "anyone's tickets" source) and labelled `mindflock:working` (per source
  `claim_label`, default `mindflock`), and the label comes off when the
  session closes or its PR merges — the assignment stays. Every start path
  (Begin work, the pipeline, team runs, agents) treats a ticket assigned to
  someone else with that label, or in a started state, as taken: Intake reads
  **"<name> is on this"** and Begin work answers 409 `claimed_by` with an
  owner-only **Override** (`override_claim`). Works with zero pairing; paired
  devices are still asked first. Every provider gained assign / label /
  unlabel calls ([docs/ingestion-pipeline.md](docs/ingestion-pipeline.md#shared-claims-a-ticket-someone-else-is-on)).
- **Shared zones, committed with the repo.** `.mindflock/zones.toml` at the
  repo root (`[[zone]]` with `kind`, `pattern`, `note`, `author`, `added`) is
  enforced by the agents' guard, the push/PR gate and the Code Map on top of
  the local zones, read from each worktree so it follows the branch; a bad
  file is ignored and logged. The Zones dialog has a **Shared with the repo
  (committed)** section with each zone's author and **Add to repo** on every
  local zone (writes the file into a session's worktree; owner only;
  `/api/instances/{title}/shared-zones`). Agents can't edit the file.
- **Zones warn your own windows.** A session you started (not agent-spawned)
  whose commit would take files inside a red zone or outside a green one gets
  the breach card at Commit with **Commit anyway** (`proceed_anyway`) — never
  a block.

### Changed

- Phone (`/m`): a Sessions sheet replaces the native picker, with the rail's state words and tones; a session actions sheet (row ⋯, long press, or header ⋯) offers Restart (offline only), Pause / Resume session, Close and Delete… (inline confirm, "Folder in use by …" on a 409), plus Recently closed with Reopen. Push/Merge questions and gates are inline sheets (no `confirm()`); the stage resets after a PR opens; "Terminal" replaces "Shell"; the New sheet uses the desktop's button words.

- **Rail: rename, select and filter.** A rename is the session's name
  everywhere (rail, phone page via the new `name` field on
  `GET /api/instances`, notifications) and must be unique: `POST /api/aliases`
  and session create answer 409 when another session already goes by that
  name; click the selected row's name to rename it. Select sessions straight on
  the rail — Ctrl/⌘-click a row, Shift-click a range, or row menu → Select —
  with a strip pinned to the top of the list (All / None, Close, Hide,
  Delete…; Esc or ✕ leaves select mode); the footer **Select…** button is gone.
  The filter box is always shown by default; Customize → Session list →
  **Filter box** hides it (`/` still opens it for one search).

- **One word per thing.** The web UI, phone page, CLI output, MCP tool
  descriptions and docs now say **session** (not instance, or window for a
  session), **Fast-track** (not autopilot, lane or auto-ship), **team run**
  (not group or ship lane), **Commit / Push / Open PR / Merge**, **Close**
  (keeps the worktree) and **Delete** (removes it), and **Needs you** with its
  reason. Assistant, log tail, Verify and extension rows stay **windows**. The
  table is at the top of [docs/web-ui.md](docs/web-ui.md#vocabulary); API
  paths, JSON and settings keys, event names and MCP tool names are unchanged.
- **Every install path lands on the same released version.** `install.sh`
  resolves the newest release tag (GitHub releases API, then the highest
  `vX.Y.Z` tag from `git ls-remote`) — the version the desktop app pins — and
  warns when `MINDFLOCK_INSTALL_REF` names a branch or commit ("installing an
  unreleased build; the desktop app pins releases"), so re-running it can no
  longer put the engine ahead of the app. After a successful install it
  records `~/.mindflock/install.json` (`method`, `ref`, `sha`, `python`, `at`)
  for `mindflock update` to follow the same path, and its next steps point to
  `mindflock init` and the desktop app. The README's uv and pipx commands pin
  the release tag instead of `main`, and CI's cold-install job asserts the
  record names the checkout under test.

### Changed

- **The ticket pipeline follows your settings.** A new or rotated tracker or
  GitHub token, a changed assignee scope, label filter, base URL, email, queue
  or repo — saved in Intake or Settings, or synced from another device — now
  restarts the running pipeline on its own, 2 s after the last change (a form
  that saves on every field restarts once), instead of only after a manual
  off/on. The restart is logged with the changed keys, never values.
- **PR review and issue handling run without a ticket source.** They used to
  need a ticketing source to exist just so the pipeline's config would load.
- **A source missing a required field no longer crashes the pipeline.** A
  Shortcut card without its member id yet is skipped — the status names the
  source and the field — while the other sources and PR review keep running.

### Added

- **`GET /api/mindflock/status` says what is wrong.** `last_error`
  (`auth` — a tracker or GitHub refused the token, naming the source;
  `config` — a skipped source and its field; `network`; `crash`),
  `exit_reason` once the server's pipeline exited (a configuration error
  names the missing fields), `config_errors`, and `env_override` while
  `MINDFLOCK_TICKET_PROVIDER` hides the sources saved in the UI. Auth errors
  were deliberately ignored by the connectivity check before, so a revoked
  token showed no indicator.

### Added

- **Agent providers you can see, sign in to, and point at a binary.**
  Settings → Agent providers shows one row per CLI, built-in or custom:
  installed (with the path it resolved to), signed in (with the evidence —
  or *no sign-in needed* / *sign-in unknown* when that is the honest
  answer), a **Sign in** button that runs the CLI's own login in an in-app
  terminal, the install command when it's missing, and a **Binary path**
  field for every provider that fixes a claude or codex off PATH on this
  device only (never synced). A custom TOML that fails to load is a red row
  with the file and the error, and is logged. Settings → Agent CLI lists
  every provider in the default picker (the absent ones disabled, saying
  why) and **Test agent CLI** can probe any of them. Settings → Accounts
  gets the same **Sign in** button per account, scoped to that account's
  config dir, with the command kept as a copyable fallback.
- **`mindflock doctor` checks the login of every agent you use**, not just
  the default: the Assistant's, each ticket source's, PR review's and issue
  handling's, and per-repo overrides, one row each; `doctor --fix` offers
  each sign-in in turn.

### Changed

- **One GitHub credential path.** The GitHub token has one home: **Connect
  GitHub** — Setup's step, and the same dialog from Settings → Connections →
  GitHub → **Connect** or the **Connect GitHub** button on Intake's Pull
  requests and Issues tabs. The raw, never-validated Token field under Intake
  → Pull requests → Advanced options and the per-source Token on GitHub
  Issues cards are gone, and the two "Test GitHub" buttons (which only said
  where a token *would* come from) are replaced by the dialog's **Test**,
  which really asks GitHub who the token is and whether it reaches your first
  configured repository. Every consumer now resolves the token through one
  chain in one order — Settings → `$GH_TOKEN` / `$GITHUB_TOKEN` → `gh auth
  token` → `[github].token` in `config.toml` — so Setup can no longer say
  "connected as @x" while PR review uses another token. **Deprecated:**
  `[github].token` in `config.toml` used to come first; it is last now, logged
  about once at startup, and ignored from the next release. A GitHub Issues
  source that still carries its own token keeps working this release (read as
  the last fallback, flagged *Action needed* in Settings → Connections) and is
  ignored from the next. The pipeline re-resolves the token on every poll
  (60 s memo) instead of caching it for the life of the process, so a pasted
  token reaches the loops within a minute without a restart. Every "no GitHub
  credential" remedy now says *Settings → Connections → GitHub → Connect*,
  and that row's **Configure** opens the dialog. The device flow's OAuth
  client id ships as a constant (`DEFAULT_GITHUB_OAUTH_CLIENT_ID`, empty
  until the owner registers the app; `mindflock serve --github-client-id` /
  `MINDFLOCK_GITHUB_CLIENT_ID` / `github.oauth_client_id` override it); while
  it is empty the dialog says "Device flow is not configured in this build;
  paste a token or use gh" instead of hiding the option.

### Changed

- **A ticket source is connected only after a live test, and the form cannot
  produce a broken one.** Intake → Tickets source cards now show a three-state
  pill — Connected, Needs attention (with why), Off — derived from the last
  test recorded on the source, not from whether a token happens to be stored;
  Settings → Connections reads the same rule (`connection`, `message`,
  `tested_at` on each ticketing row). Saving a source validates it against the
  provider catalog (required fields, URL / email / key / gid shapes, and
  "Anyone's needs an ingest state") with the errors shown inline; a passing
  save runs Test on its own, and Test's verdict, member id and state list are
  stored on the source (`last_test`), so the state pickers open filled and
  refresh on focus. Secrets get a **Clear** control (an explicit `null` on the
  PUT; blank still means keep). Jira gains a *Project key* field and Linear a
  *Team key* field — the names their adapters already read. Asana gains whose
  tickets, ingest sections, move-to-section on start and a start comment
  (sections are its states), and Test looks the workspace up from the token
  instead of asking for a gid (several workspaces offer a pick).

### Changed

- **Two ways to trust another machine, each control on one screen.** The
  Settings nav gains a **Devices and people** group: **Your devices** (was
  Devices) is now the only place for pairing by code / Ask-Approve, the fleet
  key, **Make reachable** (the one Tailscale-mode switch, with **Restart
  server to apply** when the server doesn't restart by itself), the shared
  phone link (**One link for all devices**, moved from Mobile), **Run here**,
  settings sync, and an **Advanced** fold holding the older routes with one
  line each on when you'd still use them: **Trusted Tailscale accounts**
  (moved from Security), **Allow remote control** (moved from Security) and
  **Pair by pasted token** (the sidebar's Connect… dialog, now an inline
  form; Connect… lands here with that device preselected). **Your phone**
  (was Mobile) is one QR, the `/m` link and the Tailscale steps in order — it
  never hides any more: without Tailscale it shows the install step with the
  doctor's diagnosis instead of a gate — and shows no token; when the server
  is local-only it points at Your devices → Make reachable. **People** (was
  Work with someone) is unchanged and leads with Invite someone / Join a
  peer. **Security** keeps only the access token, the gate and a pointer to
  Your devices. Screen keys did not change (`devices`, `mobile`, `peer`,
  `security`), and the new names plus the moved controls' names
  (`your-devices`, `your-phone`, `people`, `remote-control`,
  `tailnet-trust`, `settings-sync`, …) route to the right screen, so palette
  entries, docs links and deep links keep working. Palette: **Your
  devices**, **Your phone**, **People…**. No route or setting changed.

### Changed

- **One first-run checklist instead of three overlapping surfaces.** The
  welcome tour no longer opens by itself (it is a **Tour** entry in the
  command palette and the **?** shortcuts sheet, and Settings → General's
  Replay), the Setup dialog no longer pops up on a failing doctor probe, and
  the empty grid's "Get set up" card is now a five-step checklist — Engine
  and tools, Sign in to your agent (one button per installed agent CLI, green
  once signed in), Pick a repo, Connect a tracker and GitHub, Your phone —
  with the last two skippable. The phone step is always visible: it offers
  **Install Tailscale** with the doctor's hint until Tailscale is there, then
  the QR. Once the three required steps are done a compact **Setup 3/5** chip
  takes over until every step is done or skipped; it, the sidebar's doctor
  chip, the palette and the desktop app's `?setup=1` open the Setup dialog,
  which renders the same checklist. `mindflock init` prints the same five
  steps in the same state, and the text a first `mindflock serve` prints at
  boot is shown in the checklist too (the desktop app's server writes it to
  a log nobody reads). Steps are marked by the server from the thing itself
  — the doctor run, the first session, the first ticket source, a phone
  reaching `/m` — never by a button; the state is `general.setup`, and the
  old `general.onboarded` is derived from it (migrated on load). New
  `GET /api/setup` and `POST /api/setup/<step>/skip`. The doctor's fix text
  now says "Settings → Agent CLI", matching the screen.
### Fixed

- **Updating your devices skips one that's too old, instead of stopping.**
  A device on 0.7.4 or earlier can't be updated from another device: the
  route arrived in 0.7.5, and an older MindFlock answers HTTP 405 (not 404)
  to it. The rollout now marks that device "skipped — update it there" and
  carries on, where it used to stop with "answered HTTP 405". Other
  device-to-device requests to an older MindFlock now say "update MindFlock
  on … first" instead of the bare 405 too.

- **"Stopped updating your devices" clears once they caught up.** A stopped
  update used to stay on Settings → Devices even after every device it left
  behind was updated some other way (by hand there, say). It now reads as
  done, with those devices "up to date", once each one reports the version.

- **A queued prompt no longer waits five minutes behind a slash command.**
  After each send the queue waited for a "working" reading before sending the
  next item, so a command the CLI handles itself (`/clear`, `/model …`) left
  the queue stuck until the 300 s fallback. It now re-arms as soon as there is
  evidence the send was taken: the agent worked after it
  (`agent_state.last_worked_at`, which a "turn ended" notice does not clear),
  or the CLI's input box no longer holds the sent text (new provider method
  `input_holds`, implemented for Claude Code).

- **Your phone opens the shared link without the access token when the link
  is served from a Mac.** Trusted Tailscale accounts used to skip the token
  through the shared phone link only on Linux hosts; when Tailscale routed the
  phone to a macOS host it asked for the token. macOS hosts now prove the
  proxied request came from Tailscale itself (the connection's owning process,
  read from `netstat -anv`) the same way Linux reads `/proc`.

- **`spawn_session`'s `model` reaches the agent.** A model given without an
  account was recorded on the session but never passed to the CLI, so workers
  ran on the CLI's default. It now reaches Claude (`ANTHROPIC_MODEL`), Codex
  (`-m`), Aider and Opencode (`--model`) and Goose (`GOOSE_MODEL`); for a CLI
  with no known model flag `spawn_session` answers with a warning instead of
  dropping it.

- **A removed account no longer breaks Name → Enter.** The New dialog's
  last-used pre-fill restored the account without checking it still exists,
  so after removing an account every quick create in that folder posted its
  id and got 400 "unknown account". The remembered account is now applied
  (through the same path as a pick) only while the account list has it — or
  it is "CLI's own login" — and forgotten from that folder's memory otherwise.
- **Editing a custom provider no longer rewrites its TOML.** Saving the
  Edit form used to re-render the file from the six fields it knows,
  dropping `prompt_arg`, `oneshot_args`, the effort keys and the `[usage]`,
  `[activity]`, `[connect]` and `[peer]` tables — and settings sync then
  spread the loss to every device. It now patches only the edited keys and
  refuses (409, naming the error) to touch a file that doesn't parse. The
  providers module's docstring names the real default directory
  (`~/.mindflock-assistant/providers/`).

- **`mindflock rm` no longer deletes your work.** It now ends the session the
  way the web UI's Close does (agent stopped, worktree and branch kept, session
  in Recently closed) instead of silently removing the worktree while saying it
  was kept. The old destructive behaviour is `mindflock rm --wipe TITLE`, which
  asks `y/N` on a terminal, needs `--yes` in scripts, and names the sessions
  still using the folder when the server refuses with 409. `rm` also takes
  several titles at once.

### Docs

- **Docs and strings follow the new screens.** Every user-facing "Settings →
  Devices / Mobile / Work with someone" (the CLI's prints, toasts, desktop
  notifications, onboarding lines, README and docs) now says **Your devices**,
  **Your phone** and **People**; trusted Tailscale accounts point at Your
  devices → Advanced and a missing GitHub token at Settings → Connections →
  GitHub → Connect. `docs/web-ui.md` describes the five-step checklist (no
  auto tour, no auto Setup modal), the New-session fast path and one
  Templates list, the regrouped Settings nav and its screens, and Intake's
  source cards. Loose ends wired with it: the sidebar's **Connect…** opens
  Your devices directly (the redirect dialog is gone), Your devices leads
  with the **You** card, Settings → General gains **Revive sessions after a
  restart** (`general.revive_on_start`), the **Setup 3/5** chip moved into
  the sidebar footer beside the doctor chip (which now opens Setup), the
  checklist's leftover Test GitHub became **Connect GitHub**, a GitHub Issues
  source still holding its own token says to move it, and `doctor --fix` /
  `init` give each `agent-auth-<name>` row the same sign-in hint and re-probe
  as the default's.

- **The docs tell the truth about install, update and what exists.** README,
  `electron/README.md` and TROUBLESHOOTING now describe the Windows `.exe` as
  installing only the app (the engine installs on the app's first launch;
  the dead `MINDFLOCK_NO_WSL` / "Show details" advice is gone), say what
  macOS Gatekeeper and the Command Line Tools ask for, mark `git` optional
  per the doctor, and note that updates are one click since 0.7.2. The README
  stops claiming MindFlock never commits, pushes or merges (fast-track, team
  runs and autopilot do, at the depth you choose, never by default), lists
  Code Map + zones, Verify, your devices, settings sync and peer links, and
  counts the MCP's 27 tools (+ 7 peer tools). AGENTS.md and
  `docs/development.md` describe `backend/web/static/` as committed Vite
  output, add `frontend/`, `electron/`, `backend/mcp/` and `backend/peer/`
  to the maps, correct the frontend test facts (83 files / 1615 tests, run
  by CI) and re-verify the known issues (2026-10-10) with cross-references to
  the MCP and ingestion lists. `docs/configuration.md` has the peer relay's
  real default (`auto`) and the no-longer-a-gate `enabled`; `docs/web-ui.md`
  lists every Settings screen and gains Settings sync, Work with someone and
  Intake's *running on <device>* state; `docs/architecture.md` gains
  `backend/peer`, the full addon list and the sync / zones / peer state
  files; `docs/cli.md` documents `init --yes` and `serve --setup`;
  `docs/peer-link.md` is marked shipped (0.7.0 / 0.7.1). A TROUBLESHOOTING
  section for ticket sources, a feature-request issue template, and
  CODEOWNERS no longer names the non-existent `CLA.md`.

### Added

- **One update path everywhere.** The desktop app's **Update** toast, its
  **Update engine** toast and Settings → Advanced now run the same update
  (engine first, then the app if one is downloaded) and watch the same
  progress, so an engine-only update always stops the old server, waits until
  the port is released, starts the new one and reports the version it answers
  with — Settings → Advanced no longer sticks on "Updating…". When the engine
  has run ahead of the app (install.sh re-run by hand), the app says so:
  "Your engine is newer than the app — update the app" on the update toast, or
  a one-line notice when no app release is out; the engine is never downgraded
  to match.
- **`mindflock update` installs the way you installed.** It reads
  `~/.mindflock/install.json` (written by install.sh: method, ref, sha) and
  runs the matching install — the pinned `uv tool install --force` the
  in-app updater uses, or `pipx install --force` — then restarts a running
  server onto it and prints the version it now reports. A development
  checkout gets the exact git commands printed instead of an install.
  `--check` exits 0 when current and 1 when behind; `--ref` takes a tag or a
  commit.
- **pipx installs can update from the browser.** Settings → Advanced
  (`/api/update/check`) classifies a pipx engine as `pipx` (not `other`) and
  updates it; it shows how the engine was installed, and for a development
  checkout prints the git commands instead of a disabled button.

- **Sessions come back after a restart without being looked at.** After the
  server boots (past its 30 s quiet window) it relaunches, in the background,
  every session whose agent was running — two at a time, oldest first, through
  the same path as the Offline chip's Restart — instead of leaving them Offline
  until clicked. Paused, provisioning, peer-shared, workspace-missing and
  usage-limited sessions are skipped; one log line per revive and a summary
  line ("revived N, skipped M: …"). `general.revive_on_start` (default on)
  turns it off; `POST /api/server/revive-all` runs it on demand (owner only).
- **Nothing disappears silently at startup.** A session dropped at load because
  its folder and tmux are both gone is now recorded in Recently closed with
  `reason: "workspace missing"` and whether its branch still exists
  (`branch_exists`), and logged; the dialog shows "Workspace missing — removed
  at startup" and names a surviving branch so the work can be recovered.
- **Desktop first launch never looks hung.** "Starting…" shows the last lines
  of the server's own log after ten seconds, and a server that stops before
  it answers (Linux/macOS) gets its own screen: the log tail, **Try again**
  and **Copy diagnostics** (everything a bug report needs, on the clipboard).
- **Mac setup finishes by itself.** Before installing the engine, the desktop
  app checks for Homebrew (tmux comes from it) and offers **Install Homebrew**
  — it runs Homebrew's official installer in Terminal, which asks for your
  password there, and MindFlock carries on when it's done — or **Skip**. A
  Mac without Apple's Command Line Tools gets Apple's installer opened and
  MindFlock waits for it instead of asking you to press Install again. The
  one-more-step screen also says how to get past Gatekeeper (System Settings →
  Privacy & Security → Open Anyway): the app is self-signed.
- **The Windows installer checks WSL before copying anything.** No WSL, or
  WSL with no Linux distro, now stops the installer with one message
  ("MindFlock needs WSL 2 with a Linux distro. Install it with `wsl --install`,
  reboot, then run this installer again.") and a link to the setup guide,
  instead of installing an app that could only show an error.

### Changed

- After its first-run engine install the desktop app opens the web UI at
  `/?setup=1` (the setup checklist) exactly once; later launches open `/`.
  The install one-liner the app logs and shows is pinned to the app's own
  version in both places (the log line used to point at `main`).

### Changed

- **One way to end a session.** The row menu, the ✕, `Ctrl+W` / `Delete`, the
  command palette and the bulk bar all use the same two verbs: **Close** (stops
  the agent, keeps the worktree; reopen from Recently closed) and **Delete…**
  (removes the worktree and branch, asked first on an inline strip with
  Delete / Cancel). "End" and "Delete + wipe worktree" are gone. Pause's item
  now says what it does: *Pause (stops the agent, keeps the worktree)*.
- **Shortcuts that cannot fire by accident.** `Ctrl+W` and `Delete` no longer
  close the focused session while *any* dialog or overlay is open (detected
  generically — the palette, Settings, Make PR, Setup, To-do, the shortcut
  sheet, the templates modal and extension dialogs were holes in the old
  allow-list), nor while the keyboard is in a text field or a terminal.
- **Delete that cannot proceed says why.** When another live session shares the
  folder (a Duplicate session runs in place), the row shows *Folder in use by
  &lt;names&gt;. Close those first.* instead of a bare failure; when a closed or
  deleted session leaves workers running, the toast adds *N worker sessions
  kept running*.
- **Bulk session actions are reachable again.** **Select…** in the sidebar
  footer opens the checklist bar (it had no entry point since the per-row
  checkboxes left), with the same Close / Delete… verbs and inline
  confirmation instead of a browser `confirm()` that did nothing in the
  desktop app.
- **Command palette** gains *Close session*, *Delete session…* and *Pause
  session* / *Resume session* (whichever applies) for the focused session.
- **Questions no longer look like errors.** Merge this PR?, Delete …?, Clean
  up …? are drawn on a neutral bottom-right card; failures (push, make PR,
  merge, pause, resume, delete, reopen, check run, setup re-run) are all red
  cards that stay until dismissed instead of toasts that vanished mid-read.
- The bell logs a close as **closed**; **deleted** is reserved for a delete.

### Added

- **Journey tests.** `tests/e2e` drives the real UI in headless Chrome
  against a sandboxed server with a stub agent — first-run setup card, New
  session, close + reopen, Settings → Connections, the Ctrl+W guard — and
  asserts on what a user sees, so a UX rough edge cannot come back silently.
  `uv run pytest tests/e2e -q`; a new non-blocking `e2e` CI job runs them
  and uploads screenshots on failure.

### Changed

- **Verify's helper sessions are hidden by a flag, not by their name.** A
  checklist run used to stay off the session rail, the `Ctrl/Alt+1…9`
  numbers and the prompt-target pickers because its title began with
  `verify-`, so any session *you* named that way vanished too, with no row,
  no pane and nothing to say why. The server now records `hidden_by:
  "verify"` on the sessions Verify creates (`POST /api/instances` accepts the
  field; every `GET /api/instances` row carries it) and the UI hides on that
  alone. Name a session `verify-anything` yourself and it is listed, numbered
  and promptable like any other. Runs created before the flag are flagged at
  startup when a checklist still names them, so nothing old lands on the
  rail; a row from an older server, which sends no flag at all, still falls
  back to the name.

### Changed

- **One session state, the same words everywhere.** A session's rail dot, its
  chip, the bell's *Needs attention* list, the toasts and the tab badge now all
  read one state (`starting`, `working`, `needs you`, `idle`, `waiting on
  limit`, `offline`) instead of each deriving its own, so a crashed agent can no
  longer show a green dot beside an "offline" chip. One label per state:
  **Starting** (grey pulse), **Working** (green), **Question** / **Pre-commit
  failed** / **Checks failing** / **Setup failed** (gold — these need you and
  are in the bell), **Idle** (neutral; the ship-stage chip — committed, pushed,
  PR open — shows beside it, and it joins the bell only after 20 minutes idle
  on uncommitted work), **Waiting on limit, resumes HH:MM** (blue — it
  auto-resumes, so it is no longer painted red) and **Offline** (red, in the
  bell). The six tones are CSS tokens, defined once for both themes.
- **Offline has a remedy.** The Offline chip is a **↻ Restart** button
  (`POST /api/instances/{title}/revive`): the same lazy relaunch a terminal
  attach or a sent prompt does, resuming the conversation after a crash.
  Offline and a failed worktree setup now appear in the bell; the toast for an
  agent that went offline offers the restart on click.
- **Notification switches govern every in-app channel.** The *needs input*,
  *pre-commit failed*, *setup failed*, *checks failing* and *offline* toasts and
  the tab-title / favicon badge obey Settings → Notifications like the group
  toasts already did; the bell keeps showing them (it is the source of truth).
  The badge counts every session that needs you, not only questions.

### Changed

- **Pause keeps your work.** Pausing a session now only stops the agent;
  the worktree and branch stay exactly as they are — no automatic commit
  under your name, no removed checkout. Resume relaunches the agent in the
  same folder. Sessions paused before this change (checkout removed) still
  resume the old way.
- **Delete and Delete workspace refuse a folder another session is using.**
  Ending a session with its worktree removed (`DELETE /api/instances/{title}`,
  `/cleanup`, `/api/workspaces/delete`) answers **409** `folder in use` with
  the other sessions' titles — and changes nothing — while a copy made by
  Duplicate session (or any other live session) works in the same folder.
- **Every ended session lands in Recently closed**, including deleted ones
  (Delete used to skip the undo store).
- **Ending a session no longer cuts its child sessions loose.** They keep
  running under the ended session's own parent (or as roots), and the
  DELETE / `/close` / `/cleanup` responses list them as `children` so the
  UI can say so. One function, `backend/web/core/session_end.py`, is now
  behind all four end-of-session routes.

### Changed

- **New session: the fast path costs nothing again.** The dialog opens on
  the form with Name focused, pre-filled with the template, agent and account
  the last session in that folder was started with (remembered per folder,
  per browser), so Name → Enter creates the session with no model turn. The
  one-sentence box is now a secondary **Describe it instead…** row on the
  form: it expands the box, Enter there runs the model turn as before with a
  visible "Thinking…" state and a Cancel, and the fields it fills are the
  ones you are looking at. The old three-button first page survives only for
  Intake's "Start together…" batch.
- **Base branch picker.** The Git & workspace fold (now shut by default,
  with where the work happens and the base branch on its summary line) has a
  **Base branch** menu for a new worktree — local branches first, then
  remote-tracking ones, from the new `GET /api/repos/branches?path=` — sent
  as `base_ref` + `base_branch` on create. Leaving it on the first row keeps
  the server's own choice.
- **One Templates list.** Saved prompts and session templates were two lists
  with near-duplicate starters; they are one now: the server-side templates
  (`/api/templates`, synced between devices as before). A browser's old
  per-browser saved prompts are migrated into it once, deduped by name and
  body. The vanilla-JS templates modal is gone, replaced by a React Templates
  dialog (New → Templates → **Manage…**, always shown now, or the palette's
  **Templates…**) that lists, edits inline and deletes behind an inline
  confirm row — the old modal asked `window.confirm`, which does nothing in
  the desktop app, and never checked whether the delete happened.

### Fixed

- **`mindflock rm` no longer deletes your work.** It now ends the session the
  way the web UI's Close does (agent stopped, worktree and branch kept, session
  in Recently closed) instead of silently removing the worktree while saying it
  was kept. The old destructive behaviour is `mindflock rm --wipe TITLE`, which
  asks `y/N` on a terminal, needs `--yes` in scripts, and names the sessions
  still using the folder when the server refuses with 409. `rm` also takes
  several titles at once.
- **Ticket sources and Templates: review leftovers.** A recorded Test whose
  request overrides a tested field (a different token, state…) answers but no
  longer stamps its verdict onto the stored source ("— save first to record
  it"); a save that sends a Test-filled field blank (a blur racing the post-save
  Test) keeps the stored member id / Asana workspace and its verdict; a new
  "Add source" card still missing a required field stays local with its inline
  errors instead of failing every other card's save; a Shortcut/Asana source
  missing only its Test-filled field is pinned as skipped, not fatal, by the
  pipeline loader; and Templates shows a failed load at list level instead of
  "Loading templates…" forever.

## [0.7.5] - 2026-10-09

### Added

- **Tailscale on this device.** Settings → Devices opens with a card that says
  who this computer is signed in to Tailscale as, on which tailnet, and what's
  wrong if anything is: signed out (a **Sign in** button shows the sign-in link
  and a QR), MagicDNS or HTTPS off, or a device key about to expire (tagged
  devices included, with how to turn expiry off). MindFlock now finds the
  Tailscale app on macOS (the App Store and standalone builds keep their
  command inside the app) and recognises a Windows-side Tailscale under WSL,
  with steps for the setup that works there, instead of saying "install
  Tailscale" when it's already installed.

- **Joining makes a computer reachable.** A computer that only listens on
  itself can't be reached by your other devices, so Devices now says so and
  offers **Make reachable** (Tailscale mode with the access gate on, in one
  step), refuses to make a code nobody could use, and tells the device that
  let a new one in when it can't reach it back. When no other MindFlock shows
  up, each device on your tailnet gets a reason (not running there, only
  listening on itself, a Tailscale access rule blocking port 8765, asleep since
  …) with the fix next to it. **Match my other devices** copies the phone-link
  setup after a join.

- **Approve a new device from wherever you are.** A join request shows on every
  one of your devices, in the bell, on the phone page and, in the desktop app
  while it's in the background, as a system notification. The 6-digit code is
  still compared. **Paste a code** (Devices, the command palette, `mindflock
  join CODE`) takes either kind of code: one for your own devices or one from
  someone you work with.

- **Update all my devices.** Settings → Devices (and `mindflock devices
  update`) updates your other devices one at a time to the newest release,
  waits for each to come back on it, stops at the first that doesn't, and
  skips (with the reason) any it can't update, such as a development checkout.
  The bell, the browser and the phone page say when a release is out and which
  of your devices are behind. Also new: `mindflock update` and `mindflock
  restart`.

- **A new computer in one line.** **Add a device** also shows a single command
  for a computer with nothing installed yet. It installs your version of
  MindFlock, signs in to Tailscale, makes the computer reachable and asks to
  join (`mindflock devices bootstrap`, `install.sh --join`). The desktop app
  gets a "download, then paste this code" version. Devices also shows each
  device's readiness (version, tools, agent sign-in, push access, Tailscale key
  expiry), and offers **Install** when a device lacks the agent your devices
  share.

- **First run is one flow.** Setup follows one plan, also shown by `mindflock
  init`: tools → "first computer, or join one you already have?" → agent
  sign-in → Tailscale (only when you use more than one computer) → GitHub →
  first repo. **Sign in to <agent>** is back, in Setup and on the doctor's
  sign-in row. **Connect GitHub** signs in through GitHub's device flow when a
  client id is configured (`github.oauth_client_id`), else through `gh auth
  login --web`, else through a pre-filled token page. Setup also fills in git's
  name and email and checks that you can push. A push that fails for want of
  credentials now says so and how to fix it, instead of hanging on a password
  prompt.

- **Work with someone (peer links).** The inviter's screen updates as it
  happens ("B joined — read them your safety number", a countdown, Cancel), and
  the bell says when someone joins or leaves. A shared session is marked
  *Shared with <name>* in the sidebar. Pairing again with the same person
  reconnects the existing link and keeps its shared folder. You choose how
  they'll reach you before the first invite, and a failed tunnel falls back to
  a direct invite, labelled as such. Messages that arrive while no folder is
  shared wait in the link's inbox, and you can read and send messages and see
  their changes from Settings, so someone without a sandbox (a Mac) can take
  part.

### Changed

- **Updates finish themselves.** An engine update now restarts the server on
  its own (no open browser tab needed), keeps the mode it was started in,
  restarts the ticket pipeline onto the new build, and rolls back to the
  previous version if the new one never comes up. `install.sh` installs the
  newest release by default (`MINDFLOCK_INSTALL_REF=main` still works) and
  restarts a server that's already running.

- **Dependency installs actually install.** Agent CLIs install with their
  vendors' own installers (never pip or `sudo npm`). The install and sign-in
  terminals work without tmux. On a Mac without Homebrew, Homebrew is installed
  first. A first run waits for the Xcode command-line tools instead of failing.
  The desktop app goes straight from installing MindFlock into installing what
  it needs. The doctor shows each agent CLI's version.

- **Tailscale mode listens on Tailscale only.** It binds this machine plus its
  Tailscale addresses, not every network it's on (`MINDFLOCK_BIND_ALL=1` keeps
  the old behaviour), and answers only to its own names.

- **The suggested Tailscale access policy** is one block, safe to merge,
  covering device-to-device and the shared phone link. It names your own login
  instead of every user on the tailnet.

### Security

- On a computer whose access gate is off but which is reachable from the
  tailnet, a caller that isn't you can no longer:
  - change settings that reach your other devices (agent launch arguments,
    custom agents, templates, ticket sources, sync, peer links, red zones);
  - read this device's access token;
  - rotate the token;
  - start an update or choose its version (only a published release, never a
    downgrade or a branch);
  - drive your other devices through this one.
- A web page that re-resolves its name to 127.0.0.1 no longer counts as "this
  computer".
- `/api/github/push-check` is a POST and only runs in folders MindFlock
  already knows.

## [0.7.4] - 2026-10-08

### Added

- **One ticket, one device.** With several machines paired for remote
  control, a ticket another of your devices is already working (or starting,
  or holding in a team run) is no longer started again: Intake shows it as
  *running on <device>*, **Begin work** refuses, ticket ingestion backs off,
  team runs leave it out and the agents' `list_tickets` skips it. When two
  devices reach the same ticket at the same moment, the one that marked it
  first keeps it. A device that's off or unreachable never blocks the queue.

- **Your devices.** Settings → Devices (and `mindflock devices`) joins the
  computers you own into one group: type a code made on one into the other,
  ask from the new one and approve on the old one (both show the same 6-digit
  code), or add a computer you already pasted an access token for in one
  click. Your devices share one key, so they reach each other with no pasted
  tokens, and a phone signed in through the shared phone link reaches all of
  them (a QR from one device signs the phone in on that device). PR review and
  issue handling run on exactly one of your devices, a choice your devices
  share (`github.automation_device`): at first the one that was already
  running them when you joined. Choose **Run here** in Settings → Devices to
  move them, and Intake says where they run. When they move, the new device
  skips the PRs and issues open at that moment, which the old one already
  handled. Removing the device that runs them moves them to the one you
  removed it from; a device that leaves hands them on first. A device that
  starts PR review or issue handling for the first time while grouped with
  your others also skips what's open at that moment, once. Removing a device
  gives the rest a new key (one that's offline gets it when it's back) and, by
  default, a new access token on every device, so phones scan the QR again. If
  the device was lost or stolen, also remove it from your tailnet in the
  Tailscale admin console: that cuts it off everywhere at once, even from
  devices that are offline now. Settings → Devices shows which device removed
  which, so a removal you didn't make stands out; a device that left on its
  own is shown plainly and can join again from any device. A removed device
  that another of your devices lets back in stays out until you choose **Allow
  it here**. Security → Rotate token now also changes your devices' key and
  every device's own access token, so a lost phone is signed out of all of
  them; it names any device it couldn't reach, to rotate there. Your devices
  are only as locked as the least locked one: a device with the access gate
  off lets anyone who can reach it control your other devices through it, and
  Settings → Devices warns you when that's the case.

- **Settings sync across your devices.** Settings → Devices → **Settings
  sync** keeps ticket sources, GitHub repos and options, notifications, agent
  limits, budgets, trusted Tailscale accounts, the accent, your keymap, prompt
  presets, theme and other UI preferences, session templates, red zones and
  your own agent CLIs the same on every one of your devices. Change one
  anywhere and the others follow within seconds. The latest change wins,
  separately for each ticket source or preset, and deletes travel too. It
  only ever talks to your devices: another MindFlock on the same tailnet is
  never synced from. A device that joins starts from the device it joined.
  Pick **Keep different on this device** to hold one setting back. An agent
  that isn't installed on a machine waits there until it is, and a ticket
  source needs an id to sync. Paths, ports, the access token, the IDE and
  signed-in accounts stay per device. Sync protects what you have: a
  settings.json that won't open is never saved over (saves answer 409 and
  `mindflock accounts` says what to do), and a device whose settings suddenly
  look reset outside MindFlock pauses sync, tells you so (a toast and a bell
  row), and asks whether to take your other devices' settings back or keep
  its own; saving one setting afterwards doesn't wave the reset through.
  Nothing waits for a clock: a later edit wins even against a device whose
  clock runs fast, and only a clock more than a year off is ignored (Settings
  → Devices names that device). A device that ran a development build of
  settings sync from before this release drops its old sync state; if it is
  already grouped with your other devices it turns sync back on at once,
  taking their values where they have one, and its unset fields never clear
  theirs.

### Fixed

- **Copying from a Claude Code pane gives you the text, not its layout.** Drag-to-copy in a Claude Code agent window used to bring along the `●`/`⏺` bullet, the two-space gutter on every row and a line break wherever Claude Code wrapped a long line, so one sentence pasted as several indented lines. A row is now rejoined with the next one exactly when the next one's first word couldn't have fit on it, the gutter is dropped, and real line breaks are kept: short lines, list items, tables, code, diffs, tool output, a line Claude Code cut short with `…`. This applies to drag-to-copy, Cmd/Ctrl+C, right-click and Ctrl+Shift+C, and to selections and Copy all in the scrollback view. Shell tabs and other agents copy as before.

## [0.7.3] - 2026-10-08

### Added

- **Trusted Tailscale accounts: your own devices skip the access token.**
  Settings → Security lists the Tailscale accounts that own untagged devices on
  your tailnet; tick yours and your phone and laptops open MindFlock with no
  sign-in, checked per request with `tailscale whois`. Tagged devices, devices
  shared in from other accounts and requests relayed by another MindFlock never
  qualify. Through the shared phone link (`tailscale serve`) it works on Linux
  hosts, where the server confirms the connection really came from tailscaled;
  elsewhere those requests still ask for the token. Off until you tick an
  account. Regenerating the token does not sign trusted devices out — untick
  the account instead.

## [0.7.2] - 2026-10-08

### Changed

- **One-click update of the desktop app and its engine.** The app now downloads
  a new release in the background, and the **Update** toast installs it and
  restarts — updating the engine to the same release first (release installs
  only; a developer checkout is left alone). No more opening GitHub and
  re-running the installer. On macOS you approve the unverified developer once
  at first install; updates after that just work (same self-signed identity).
  Releases now carry `latest*.yml`, blockmaps and a macOS `.zip` for it.

## [0.7.1] - 2026-10-07

### Changed

- **Peer shared sessions run any agent CLI that can take the peer tools** —
  claude, codex, opencode, cline, goose and antigravity (agy), each verified
  starting inside the sandbox with the peer MCP attached. aider can't (it has
  no MCP client). What a CLI needs inside — API hosts, login files, config
  dir, how the MCP attaches — is now declared by its provider (or a TOML
  `[peer]` section for your own CLI) and validated by the sandbox, instead of
  a claude/codex table in the sandbox. The share form lists the installed ones,
  your default first.

- **Peer links: send a code, they paste it, you're connected.** Settings →
  Peer links now leads with **Invite someone** and **Join a peer**; every
  setting moved under *Advanced*. Inviting or joining turns peer links on (no
  toggle first). **Copy invite** copies a ready-to-send message, and Join
  accepts that whole message or just the code. The relay defaults to the new
  `auto`: invites go through the Cloudflare relay whenever `cloudflared` is
  installed, so the other person can be on any network, and the screen offers
  to install cloudflared/bubblewrap in one click when they're missing. Also in
  the command palette as *Peer links…*.

- **Install every missing dependency in one go.** The setup checklist (Setup,
  Settings → Doctor) has an **Install everything missing** button that runs one
  script in a terminal — one package-manager run for git/tmux/bubblewrap/…, one
  sudo prompt, then each tool's own installer — and re-checks when it finishes.
  `mindflock doctor --fix` (and the installer) asks once instead of once per
  tool, then offers the logins. Your own agent CLI gets installed, whichever it
  is (codex, aider, opencode, …) — not just claude; a separate Assistant CLI is
  checked too. The doctor now checks **bubblewrap** (the peer sandbox) and can
  install **cloudflared**, each only when peer links / the Cloudflare relay are
  on.

### Fixed

- **Starting a session on a Mac from the phone no longer hangs.** The plan's
  folder search looked inside `~/Desktop`/`~/Documents`/`~/Downloads`, and on a
  Mac that blocks until someone answers a privacy dialog on that Mac's screen —
  so "Reading…" never finished when the Mac was across the room. Automatic
  folder searches now skip macOS's privacy-protected folders (browsing to one
  still works), the plan's folder search gives up after 8 seconds instead of
  waiting forever, a plan forwarded to another device is no longer cut off
  before that device's own fallback answers, and a slow read offers **Pick the
  folder myself** on the phone.

## [0.7.0] - 2026-10-07

### Added

- **Mobile: choose which device a new session runs on.** When another
  MindFlock device on your tailnet is connected, the phone's New Session sheet
  shows a **Run on** picker. The plan, the folder list and the create are all
  answered by the chosen device, so the session starts there.
- **Peer links: pair-code with another MindFlock user.** Pair two instances
  with a one-time code (verify the safety number), then each side shares ONE
  folder: an agent runs in a shallow clone of it inside a bubblewrap sandbox
  and talks to the other person's agent through peer-only MCP tools
  (`peer_send`, `peer_inbox`, `peer_get_diff`, `peer_read_file`, …). Settings →
  Peer links, `mindflock peer …`, `/api/peer*`. Shared sessions refuse
  ship / push / PR / autopilot, spawning, the shell pane, the IDE, setup and
  check scripts, rename and team runs; no other session may run in the peer
  folder; export brings the work into your own repo as a `peer/…` branch.
  Linux + bubblewrap, `claude` or `codex`. See `docs/peer-link.md`.
- **One phone link for all your devices.** Settings → Mobile → **One link
  for all devices** gives the phone a URL that names no machine
  (`https://mindflock.<tailnet>.ts.net/m`). It opens on whichever of your
  machines is running MindFlock, so the link keeps working when one of them is
  off. Each device that turns it on advertises the same Tailscale Service. One
  QR scan signs the phone in on every paired device, because the QR carries
  their tokens and the browser keeps one cookie per token. It needs a one-time
  Tailscale setup (tagged devices, the service defined, an auto-approve rule),
  and the screen walks through it.
- **Peer links across networks.** Two MindFlock users with no shared network
  or tailnet can now pair. With `peer.relay = "cloudflare"` (off by default),
  the inviter runs a local `cloudflared` quick tunnel and the invite becomes
  an `mfp2:` code. The joiner needs nothing extra. The same pinned-key TLS 1.3
  handshake runs inside the WebSocket, so the relay can drop traffic but never
  read or alter it. `peer.relay = "url"` uses any WebSocket-capable HTTPS
  proxy instead. `mindflock peer address` changes a link's address. See
  `docs/peer-link.md`, "Connecting across networks".
- **Setup checklist for the shared phone link.** Settings → Mobile → One link
  for all devices walks through the Tailscale setup as six steps, each with
  its live state and a one-line reason. A **Re-check** button re-applies the
  serve config and re-advertises an unapproved host. The access token is
  masked, with Show and Copy buttons.

### Fixed

- **Workers stay nested under their orchestrator on a remote device's
  sessions.** Viewing another machine's sessions through remote control, its
  workers showed as separate top-level rows. A remote row's `parent` is now
  namespaced like its title (`<device>::<title>`), and a new worker is
  slotted under its parent in that device's section.
- **The shared phone link's status is accurate.** It showed approved while
  the advertisement was still pending, so the screen was green while the
  phone timed out. A signal this device can't read now shows as unknown.
  Applying the link is idempotent, and it re-serves every 60s when the live
  config has drifted.
- **Settings → Mobile layout.** The switch row's label no longer overlaps the
  description above it, and the QR, token and snippets fit a narrow pane.

## [0.6.1] - 2026-10-06

### Fixed

- **The desktop app offers engine updates when Tailscale mode is on.** Its
  update check asked the server for the engine version through an endpoint
  the access-token gate refuses, so with Tailscale mode on it never learned
  the version and Settings → Advanced said "The engine is up to date" on an
  outdated engine. It now asks the public identity endpoint, so the
  one-click **Update engine** offer appears, and a check that genuinely could
  not run says so instead of claiming the engine is current.

### Changed

- **Larger top-bar labels.** New, Intake, Verify and Settings read at 13px,
  the wordmark's size, instead of 11px.

## [0.6.0] - 2026-10-06

### Added

- **`mindflock token`** prints this machine's access token, the one another
  device's Connect dialog or the sign-in page asks for. It reads the settings
  store directly, so it works with no server running.

- **Settings → Agent orchestration.** The MindFlock MCP switch and scope moved
  out of General into their own screen under Agents, with the spawn limits
  beside them: sub-sessions per orchestrator, agent-spawned sessions in total,
  and nesting depth (were env vars only). A change applies to the next spawn;
  an env var on the server still overrides, and the row says so. An agent that
  hits a limit is told where to raise it.
- **Finished workers stay on the orchestrator's Thread.** A worker that is
  closed or deleted is listed under **Finished**, with its final report, how
  far its branch got, its diff size and its PR, and its report stays in the
  log. A progress bar over every worker, live and finished, reads **3 of 5
  done**, and each live worker shows its stage (agent, committed, pushed, PR).
- **Fold an orchestrator's sub-sessions out of the sidebar.** A **hide** at the
  end of its roll-up line tucks every session below it away (**show 3** brings
  them back). The roll-up still says what needs you, folded rows leave the
  Alt+N numbering, a search still finds them, and the focused session is never
  hidden.

- **Work on several things at once: team runs.** Give MindFlock a few ticket
  IDs and task lines — from your own Claude with the new `start_team_run`
  MCP tool, or `POST /api/runs` — and it starts one session per item, keeps
  at most N running with the rest queued, fast-tracks each one as far as you
  said (off, commit, push, a PR each, or merge when green), and surfaces only
  what needs you. The server does the plumbing deterministically: queueing,
  create retries with backoff, a fixed nudge for an agent that went quiet
  (twice, only after its work was corroborated), the failed hook handed back
  to the agent before anything escalates, a budget pause, holding new starts
  while a CLI is out of usage, and restart safety (it never adopts a stranger
  that reused a title and never double-spawns when the branch is still
  there). Tickets that are queued are reserved in the ingestion ledger so the
  pipeline never picks them up too. `get_run`, `list_runs`, `wait_for_run`
  and `control_run` (pause, resume, cancel, retry, start now, skip) round it
  out; the sessions belong to MindFlock, not to the agent that asked. See
  [docs/team-runs.md](docs/team-runs.md).

- **Split any session — and choose where the pieces run.** *Split into
  parallel pieces…* now works on a session that works directly in its folder
  or sits on `main`: it plans the split, and the plan card asks where the
  pieces run. **In separate worktrees (merge back)** stays the default — for
  such a session MindFlock starts a new lead (`<session>-split`, a fresh
  branch from its last commit) and the original is never merged into,
  switched or pushed (uncommitted changes there are not in the split, and it
  says so). **In this folder (no merge)** runs every piece as an extra agent
  in the lead's own folder, each fenced to its own paths (per session: the
  guard hook resolves which agent fired it), and MindFlock commits each
  piece's paths itself when it is done — one commit per piece, nothing else
  in it, never a commit hook in the middle of the others' edits. A piece
  that commits by itself, or a change no piece owns, is caught and said; a
  folder on `main` offers **Start a branch here first**. API:
  `POST /api/runs/{id}/plan/approve {mode}`, `POST /api/runs/{id}/lead/branch`.
  See [docs/team-runs.md](docs/team-runs.md#splitting-one-task).

- **Fast-track is one control under one name.** The ⏩ button in each pane
  head now says where the session is going (**⏩ Commit**, **⏩ PR**,
  **⏩ Merge**, with a small **?** when it asks first; just **⏩** while
  Off) and a click opens a picker: Off, Commit, Push, Open a PR, Merge when
  green, and **Ask me before it ships**, which parks the session one step
  short of its first outward step until you approve it in the bell. The same
  choices appear in the New dialog (**Fast-track to** / **Fast-track each to**) and
  the Commit dialog (**Then fast-track to**); `Ctrl+K F`, the row's › menu
  and the palette open the ⏩ picker. **Split into parallel pieces…** and
  **Move out of a group** are row › menu actions of their own. The rail's
  status line leads with the target: `→ PR · working 12m`, `⇡ opening PR`,
  `✓ PR #318 · checks ✓`. Over the API a fast-track target is a **lane**:
  `POST /api/instances/{title}/lane` (`leave` is Off), approval with
  `POST …/ship-now`; every row carries `lane` and `run`, a copy window shows
  the target of the window that drives its branch, and `/api/config` reports
  the default as `fasttrack_default`.

- **Off unless you pick.** A single new session starts with fast-track Off
  whatever Settings says. Batches and ticket runs (a list in New, Intake's
  Start together, a team run started over MCP without a lane) start at
  Settings → Workspace "Fast-track goes as far as" — which is now **Off**
  when unset instead of Open a PR. A value you stored keeps working as
  before. Ticket sources keep their own depth and never fall back to it.

- **`GET /api/outbox`**: what is waiting on you (a prompt, an approval, a
  group's escalation with its next action), what is shipping, what shipped
  today and what is queued — for every session, one row per branch.
  New events `run.changed`, `run.needs_you`, `run.task_shipped`,
  `run.finished`, and notification rules "A group needs you" and "A group
  finishes" (on) and "A group member ships" (off).

- **Agents can talk to each other, and an orchestrator can run a team of
  workers.** Every Claude Code and Codex session MindFlock starts now gets
  the MindFlock MCP server, which gives the agent 23 tools over the rest of
  the flock. An agent can list the other sessions, read a session's last
  reply or screen, look at its diff, and message it. An orchestrator can
  spawn worker sessions that fork from its own commit, wait for their
  reports, answer a permission prompt one of them is stuck on, merge their
  branches, and close or delete them when they are done. Workers finish by
  reporting back (done, blocked or failed, with a summary), and the report is
  typed into the orchestrator's terminal when it is idle. Workers commit on
  their own branch and don't merge, push or open a PR unless told to.
  It is on by default. Turn it off, or limit how far agents may steer each
  other, in Settings → General (`general.agent_mcp`,
  `general.agent_mcp_scope`); `MINDFLOCK_AGENT_MCP=0` is a server-wide kill
  switch. The attach happens per launch (Claude's `--mcp-config` plus an
  allow-list for the read, wait and report tools, one `-c` override for
  Codex) and never edits your own CLI config. Messaging, spawning, answering
  and killing still ask for permission unless the session skips
  permissions. See [docs/mcp.md](docs/mcp.md).

- **Agents can ship work, and start tickets as workers.** Four more MindFlock
  MCP tools. `ship_session` commits, pushes, opens a PR or merges a session's
  work right now, through the same Commit / Push / Make PR / Merge buttons you
  use: the commit message is written from the diff, the PR body is the
  worker's own report (what changed, the tests it ran, open issues), and the
  result carries the PR link. Finished steps are skipped, so calling it again
  picks up where it stopped, and a blocked pre-commit hook or a refused push
  comes back with the shell's own output. It won't ship a session whose agent
  is still working; `set_autopilot` arms the fast-track autopilot for that
  instead, so the session ships itself when its turn ends. `list_tickets`
  shows the Intake ticket list, and `spawn_ticket_session` starts a ticket
  exactly as **Begin work** does, as the agent's own worker that reports back.
  Merging always needs an explicit `confirm_merge`, a session can't merge its
  own PR under the default scope, and none of the shipping tools are
  pre-approved. See [docs/mcp.md](docs/mcp.md#list_tickets).

- **Make PR can take a title and body**, and **`GET
  /api/instances/{title}/ship-status`** reports whether a commit or push
  typed into a session's shell has finished (and why it failed). **Ticket
  starts can name a parent session** (`parent`, `spawned`, `report_back`,
  `note` on `POST /api/tickets/start`), with the same spawn limits as any
  other agent-spawned session. See [docs/web-api.md](docs/web-api.md).

- **Messages between sessions arrive once, at the right moment.** A message is
  typed into the recipient only when it is stably idle and its agent still
  holds the terminal. It is never typed into a permission prompt, a
  usage-limit screen or a shell the agent quit to, never over your own typing,
  it never wakes a stopped agent, and it waits behind your own queued prompts.
  If the recipient reads its inbox first, the message is never typed at all.
  Every message says it came from another agent and not from you. Reply-chain
  and rate limits hold a runaway back-and-forth in the inbox instead of
  letting two agents keep each other busy; a worker's first report always
  gets through. A `session.message` event fires for hooks and extensions.

- **See the team in the app.** A spawned or adopted session shows a muted
  `↳ <parent>` line under its name in the sidebar. Each message gets a short
  toast (one per sender per 30 s), and each worker report a toast that says
  done, blocked or failed. The bell keeps the reports and leaves the chatter
  out.

- **Sessions know who spawned them.** A session can have a parent: the
  orchestrator that spawned it, or one that adopted it later. Each row in
  `GET /api/instances` carries `parent`, `spawned` and `created_at`. Spawning
  and adopting have limits on children per parent and depth, and spawning on
  the total number of agent-spawned sessions (`MINDFLOCK_MAX_CHILDREN`,
  `MINDFLOCK_MAX_SPAWN_DEPTH`, `MINDFLOCK_MAX_SPAWNED`). When a parent goes
  away, its children become ordinary top-level sessions. Only sessions an
  agent created can ever be deleted by an agent, and then only once their
  work is merged (or with an explicit force).

- **`mindflock msg`, `mindflock inbox` and `mindflock mcp`.** Message a
  session's agent from your terminal, read a session's inbox without taking
  anything from it, or run the MCP server for your own Claude Code, Codex or
  other client (`mindflock mcp --print-config` prints the line to register
  it).

- **New API routes and fields for agent-to-agent work.**
  - `/api/instances/{title}/messages`, with long-poll.
  - `/output`: a session's last reply, transcript or screen.
  - `/answer`: answers a dialog the agent is blocked on.
  - `/parent`: re-parents a session.
  - `GET /api/create_failures`: why a session's background start failed.
  - `POST /api/instances` gains `parent`, `spawned`, `base_ref` and
    `base_branch` (cut a new worktree from any commit), and
    `extra_launch_args` (flags added to the defaults rather than replacing
    them). Its 202 body says how the initial prompt is delivered
    (`prompt_delivery`).

  See [docs/web-api.md](docs/web-api.md).

### Changed

- **A calmer first run, one place for what needs you.** The surface shows
  the daily loop and keeps everything else one click away, each feature
  under one name and in one home.
  - **The bell is the one list of what waits on you.** Its *Needs attention*
    list now holds what the Outbox's *Waiting on you* held: ask-first
    approvals with the commit message (editable) and PR title, a group's
    stuck lines (Retry / Retry fresh / Skip), budget pauses (Raise / Stop),
    and a group's plan and release with **Open the Thread ↗**. Every agent
    question gets its answer buttons there, one badge counts it all, and
    the rail's *— open the bell* lines open it on that row.
  - **The Outbox is gone as a place.** What waited on you is in the bell; a
    finished group's summary is **Copy summary** in its rail header's ⋯
    menu; a group's queued lines (Start now / Remove) are in that same
    menu. A split or one-for-all group has no header, so both live on its
    lead's Thread tab. The *Shipped today* log is dropped (a session's PR
    and checks stay on its row). `Alt+O` and the palette's Outbox entry are
    gone, and a rebind saved for `Alt+O` is dropped on load. A group's row in
    the bell, or its *finished* toast, scrolls to the group's header and
    pulses it, or opens the lead's Thread for a group with no header.
  - **Customize chooses which bars the sidebar shows**, and says when each
    one has something to show. The footer's **⚙ Customize** opens it.
  - **Saved prompts are a one-row sidebar bar**, switched on in Customize
    like the Assistant: open **Paste ▾** and pick a prompt to paste it into
    the session you are in, with the keyboard moved there; nothing is sent
    until you press Enter. The prompts live in that menu rather than under
    the bar, so it stays one row however many you save. (Pasting into
    another session, or all running ones, is the Prompts dialog's.) The menu's **Manage prompts…** opens the Prompts dialog to add,
    read or delete them (the templates manager's send row is gone: a template only
    starts a session).
  - **A shorter top bar**: New, Intake, Verify (always, with its due
    badge) and Settings, plus a magnifier for the command palette. Recently
    closed is a *Recently closed (n)* link under the session list.
  - **The sidebar bars carry the Intake tabs' names** (Tickets, Pull
    requests, Issues), and each label opens its tab. The first run has no
    welcome hint.
  - **A pane is named like its row**, and its header is quieter: the next
    step is outlined until it is your move, ⏩ is just the glyph while Off,
    **−** hides the window (✕ always ends or closes), Copy all moved into
    History, the `clarify` chip reads *question*, and narrow panes compact
    so a 2×2 grid fits on a laptop.
  - **One welcome at a time**: a five-slide tour over the grid's *Get set
    up* card, with GitHub and Shortcut tests folded as optional. The Setup
    modal opens by itself only once sessions exist.
  - **New opens on one box.** Fast-track and Split fold under *Options ·
    Fast-track: Off*, the Ticket tab appears once a tracker is connected,
    and *Saved prompt…* saves inline.
  - **Intake and Verify open on the work**, with sources below it. Intake's
    pickers use the one Fast-track ladder (*Agent only* is gone; a stored
    `agent` reads Off), say *Default (…)*, and fold behind a row's
    **Options**.
  - **The command palette lists commands first**, then a *Focus:* row per
    session named like its rail row. It gains *Customize…*, *Prompts…* and
    *Assistant agent file…* (the Assistant bar's **Agent** and the chat
    window's **Agent file** open the same editor), and says
    *Make PR* and *Merge PR*.
  - **Settings' nav is grouped** under Agents, Code, This device and
    Troubleshooting. Every screen key and label is unchanged.
  - **Confirms that did nothing in the desktop app now work**: Merge PR,
    Push anyway, Clean up, Delete + wipe, Recently closed's bulk actions, and
    Security's and Accounts' confirms are in-app, and failures that used to
    `alert()` show in a bottom-right card.

  The API is unchanged: `GET /api/outbox` still serves every group; the UI
  reads only `waiting` (the bell) and `summaries` (Copy summary; an older
  group's comes from `GET /api/runs/{id}`). See
  [docs/web-ui.md](docs/web-ui.md#customize).

- **Launch flags are merged as flag/value pairs.** When per-session flags
  meet the defaults (an intake effort level, an agent's added flags), a pair
  that repeats exactly appears once, and a flag set twice with different
  values keeps both pairs, so the last one wins. Before, `--model sonnet`
  plus `--model opus` became `--model sonnet opus`.

- **A new session that would collide with a closed session's branch is
  refused at once.** A create cut from a commit (`base_ref`) whose branch
  already exists, or a provisioned create whose branch or clone a closed
  session still keeps, answers 409 "already exists" instead of starting and
  failing in the background. A provisioned clone is no longer silently
  reused, old commits and all.

- **Multi-line prompts arrive as one turn.** Prompts typed into an agent
  (the queue, Send now) with more than one line go in as a single bracketed
  paste, so aider and other CLIs that submit on every newline no longer run
  each line as its own turn.

### Fixed

- **Turning on Tailscale mode no longer locks the desktop app out of its own
  server.** The access-token gate answered the app's window with the sign-in
  page, and the token it asked for lived in Settings, behind that page; a
  restart did not help. When the window lands on the sign-in page, the app now
  reads the token where the server runs (inside WSL on Windows) and signs
  itself in once; the cookie lasts a year. Connections that merely come from
  this machine are still not trusted, since `tailscale serve` and SSH tunnels
  arrive from 127.0.0.1 too.
- **The Connect to device dialog is a proper card.** It rendered unstyled over
  the page with a clipped placeholder. The sign-in page and the dialog now say
  where the token is (Settings → Security, or `mindflock token`) instead of
  pointing at a startup banner the desktop app never shows.

- **A deleted session no longer hands its fast-track run to the next session
  with the same name.** A run armed less than 30 minutes before the delete
  survived it, and a recreated `untitled-2` (or the same ticket started again)
  inherited its target and halt reason. Every way a session leaves — delete,
  close, a failed start — now disarms it.
- **Two ticket sources on the same provider each get their own fast-track
  rung.** The pipeline looked the rung up by provider, so a second Jira
  project ran at the first one's depth.

- **The CLI works when the server's access-token gate is on.** `mindflock ls`,
  `new`, `rm` and the other session commands now send the token
  (`MINDFLOCK_AUTH_TOKEN`, or the one the server saved in `settings.json`)
  instead of getting a 401. A server that refuses the token is reported as
  that, not as "no server found": `mindflock accounts` stops instead of
  editing the settings file behind it, and `mindflock uninstall` treats it as
  running. The settings-file token is only sent to this machine.

- **A plain session on a CLI without a prompt argument gets its initial
  prompt.** Outside ticket sessions (which already pasted it in), aider,
  goose, opencode, cline and custom scripts dropped the prompt silently; it
  now waits in the prompt queue and is typed in once the agent is idle.

- **The prompt queue never types into a bare shell.** After you quit a
  provisioned session's agent, its terminal drops to a shell that still
  reads idle; a queued prompt (and its Enter) would have run there as a
  command.

- **The fork diff no longer depends on your gitconfig.** `diff.noprefix`,
  `diff.mnemonicPrefix`, quoted non-ASCII paths, an external diff tool or
  forced colour each changed the shape of a session's diff.

## [0.5.0] - 2026-10-03

### Added

- **Map tab: see where your agents are changing code, as a tree.** Each
  session's Map draws its repo as a tree — the trunk is the repo, branches are
  folders, leaves are files, roots underground are the tests — and your agents
  are birds that nest in the folder they are working in. Unchanged code recedes
  to a calm silhouette; every changed file glows in its agent's colour and the
  branch from the trunk to it lights up, so "where are the changes?" is a
  glance, not a hunt. A left column lists the agents (and their subagents),
  sums the changes by area, and names the riskiest one ("config/settings.py —
  73 import it"). "⚠ Could break" shows, on demand, which code imports what
  changed. Click a bird's card to fly to it and follow it as it works. Scroll
  to zoom, drag to move, `/` to find a file, click a leaf for its functions.
  The layout runs off the main thread and is cached per repo, so a 5k-file
  repo grows its tree in about two seconds once and reopens instantly.

- **Red zones and green zones: fence agents in or out of parts of the
  code.** Mark a folder or file **Keep out** (red) and Claude Code is stopped
  before it edits it — through any tool, in subagents too, including shell
  writes caught right after they happen — with the reason fed back to the
  agent. Mark one **Only here** (green) and the agent may change nothing
  outside it (lockfiles and the tests of the code you scoped stay writable).
  Set either from the Map in one click on any changed folder, from the
  **Zones…** dialog for a whole repo, or mid-flight with "tell the agent".
  Pushes, pull requests and merges refuse to ship a red-zone change unless you
  override, and the guard re-arms itself if anything disables its hook. Other
  coding CLIs get the same zones as detection, alerts and the push gate.

- **Plan first, then let the agent go.** "Ask for plan" (or **Plan first** in
  New Session, or per repo for intake) has the agent list every file it
  intends to touch and why; the Map shows those files before any edit, you
  fence off what it should not touch, and **Go** sends one message with the
  rules — or **Go — only the planned files** turns the plan itself into the
  allowed area.

- **Ctrl+F in a live terminal pane.** Find text in a session's terminal —
  its tmux history and, for full-screen apps like Claude Code, the content you
  would scroll to — with a match count first, then next/previous that jumps
  straight to each hit.

- **Find inside the history overlay.** The overlay you get by scrolling past
  the screen edge now has its own search, with case, whole-word, regex and
  "near each other" options.

- **"Open the IDE when a ticket starts"** — a toggle in Settings → IDE.

### Changed

- **Shortcut ingestion can require a label.** A Shortcut source can name one
  or more labels (comma-separated); a ticket must carry one of them, on top of
  its workflow state, before it is ingested.

- **New ticket sources start with their provider's branch prefix** (`sc/`,
  `jira/`, `lin/`, `gh/`, `asana/`); a custom id still overrides it.

- **Each ticket queue can set its own effort level**, independent of which
  agent it uses.

### Fixed

- **Turning IDE auto-adopt off now survives a restart.** The toggle used to be
  remembered only in memory, so every restart quietly switched it back on.

## [0.4.0] - 2026-09-15

### Added

- **New → Ticket: describe work, get a filed ticket back.** The New dialog now
  has two tabs. The second one takes a sentence or two about what needs doing,
  writes a ticket from it — title, description, acceptance criteria — files it
  on one of your configured ticketing sources, and hands you the link. All five
  providers can file: GitHub Issues, Shortcut, Jira, Linear and Asana.

  There is deliberately **no ticket form**, and no route anywhere that accepts
  ticket fields. Every tracker already has a create form and it is one click
  away; the only thing MindFlock can do here that the tracker cannot is turn a
  half-formed sentence into something a teammate could pick up. The drafted
  description is normalized to paragraphs, one `## Acceptance Criteria` heading
  and `-` bullets — that narrow grammar is what the ingestion pipeline mines
  the criteria back out of, and the only grammar Jira's ADF translator
  understands. The ticket is filed into the state the source already ingests
  from and assigned to its configured member, so it lands where the board is
  looking instead of in a default backlog.

  Filing does not start a session — the ticket appears in Intake → Tickets like
  any other — but if ingestion is on, the pane says so before you press the
  button, because a ticket that quietly becomes a running agent is a surprise
  worth one sentence. A source that cannot accept a ticket stays in the picker
  with the reason (a Jira source needs its Project set to a project key; a
  Linear source in a multi-team workspace needs a team), and that refusal comes
  *before* the model runs rather than 25 seconds into it. If the drafting
  succeeds and the filing then fails, the draft comes back with the error: it
  is the expensive half, and at that moment the only copy of that text.

- **Merge a duplicate ticket into another one, and delete it.** Two people file
  the same task constantly, and the queue's only answers were to start two
  sessions on it or to remember forever that one is "really" the other —
  neither of which the second filer can see. A ticket row in Intake → Tickets
  now carries **Merge into…**: pick another ticket from the same source, and
  everything the duplicate has — description, acceptance criteria, comments and
  attached files — is appended to the survivor's description, a comment on the
  survivor records where it came from, and the duplicate is **deleted in the
  tracker**, not just hidden here. Shortcut, Jira, Linear and GitHub Issues;
  Asana's adapter is read-only and its rows never offer the control.

  The four writes run in the order that makes every partial failure survivable
  — the append first, so a refusal there leaves both tickets untouched, and the
  delete last, so a refusal there leaves a duplicated ticket rather than an
  erased one. The result is reported as a sentence rather than a tick, and only
  "the content is on the survivor and the original is gone" is green: a tracker
  that refused the delete (deleting a GitHub issue needs repo admin) says so,
  names the reason, and tells you the duplicate is still there. The
  confirmation is an inline drawer under the row rather than a dialog, and its
  button arms before it fires — this is the one thing in Intake that destroys
  something other people can see. A push goes out over ntfy too, since deleting
  a ticket is worth carrying past the tab that did it.

- **Drag a file onto the New Session dialog and get its path.** Anywhere on the
  card — the whole dialog lights up, not just the box — and the file is
  uploaded and its path dropped into whichever field is in front of you: the
  one-sentence describe box on the first screen, the launch prompt on the full
  form, or the ticket brief on the Ticket tab. The agent runs on this machine
  and cannot see your browser, so "look at this screenshot" has to become a
  path it can open; the terminals have answered this gesture for a while and
  now the dialog does too. Dropping onto the full form also opens the Prompt
  fold, so you can see where the path landed rather than trusting that it did.

### Changed

- **A new project no longer lands in a folder you have never heard of.** The
  dialog used to offer the first of `code`, `projects`, `src`, `dev`, `work`,
  `Development` that happened to exist under `$HOME`. One shallow clone dropped
  into `~/src` by some unrelated tool is enough to make that folder exist, and
  from then on every new project was proposed into it — past a `$HOME` holding
  a dozen real projects. It now picks whichever of those directories, `$HOME`
  included, actually holds the most repos; the list only breaks ties, and a
  directory you made and named still beats an empty `$HOME`.

- **A new project whose name is already a folder opens that folder.** Asking
  for `trawl` when `~/trawl` is right there gave you a second `trawl` somewhere
  else; the folder is the one thing a plan leaves behind that closing the
  session never cleans up. The name is matched ignoring case and punctuation,
  so `date-bot` finds `DateBot`, and the form says it is *adopting* an existing
  folder rather than creating one.

### Fixed

- **Frontend dependency updates can be merged again.** The committed bundle in
  `backend/web/static/` is what actually ships, and CI rebuilds it and demands
  an identical tree — which Dependabot can never satisfy, because it does not
  run Vite and React is bundled. Every frontend bump therefore arrived red and,
  since they all rewrite the same lockfile, merging any one conflicted the
  rest. Those updates are grouped into a single PR now, and both facts are
  written down where the next person will hit them. React 19.3, Vite 8.3,
  TypeScript 7 and xterm 6 came in this way.

- **A failing frontend build no longer reports itself as a blank error.**
  `check-bundle-fresh.sh` sent the build to `/dev/null`, and `tsc` writes its
  diagnostics to stdout — so a type error surfaced in CI as a bare
  `exit code 1` after a third of a second, indistinguishable from a stale
  bundle. It now replays the build log when the build fails.

- **CI no longer runs twice on every pull request.** An unfiltered `push:`
  trigger sat beside `pull_request:`, so each PR ran the whole matrix against
  byte-identical trees — two Linux suites, two macOS suites, two cold installs.
  The GitHub Actions in use also moved off the deprecated Node 20 runtime.

- **“+ Folder” in the folder browser now works in the desktop app.** It never
  had: it asked for the name with `window.prompt`, which Electron does not
  implement at all — it returns null and logs a refusal — so the button did
  nothing, silently, for everyone outside a browser tab. The name is now typed
  into a row inside the browser itself, directly under the path it will be
  created in.

## [0.3.2] - 2026-09-11

### Added

- **Drop a file on the assistant window.** Dropping an image or a file on the
  assistant chat did nothing, while the same drop on a session terminal
  uploaded it and typed back the path the agent can read — so the gesture
  looked broken rather than missing. The assistant takes it now (and an image
  pasted with `Ctrl+V` too): the file lands in `~/.mindflock/pastes`, since the
  assistant has no workspace of its own, and its absolute path goes into the
  prompt. Windows you only watch — a log tail, a verify run — still let a drag
  pass through, having no prompt to paste into. The assistant's `Ctrl+V` now
  goes through the same path as a session terminal's, so pasting text reports
  "Pasted N chars" where xterm's silent default used to run.

## [0.3.1] - 2026-09-09

### Added

- **Install a missing database driver from the tree.** A connection whose
  driver is not installed shows "Install driver" on the failing node itself,
  not only inside the connection form — the error the user can actually fix no
  longer dead-ends in a shell command to paste. The install's progress is keyed
  by engine rather than by the open form, so it survives the form being
  replaced (or never having been opened), and a successful install refreshes
  the driver cache and clears the stale "driver is not installed" rows so the
  tree retries instead of reporting a problem that is gone.

### Changed

- **A renamed session row reads like every other row.** Renaming a tab used to
  put its label in italics; the real title is already one hover away in the
  tooltip, and a row that is styled differently for a reason nobody can see
  just looks like a mistake.

### Fixed

- **One verification checklist per branch, not per window.** With the same
  branch open in two windows — a duplicated window, a repo adopted twice — both
  windows saw the same push and each wrote its own checklist, so one piece of
  work produced two cards from two model calls whose drafts did not even agree.
  A checklist describes a branch's diff in a repo, so that is what it is now
  keyed on: the second window writes nothing, a later push from either window
  refreshes the one checklist, and the write-a-checklist button reports which
  window's checklist already covers the branch instead of pointing at a row
  that does not exist.

- **A verify card no longer stops one rung short of where the work actually
  is.** In a repo that merges pull requests into `staging` and promotes
  `staging` into `main`, the "landed on" line froze at `staging` — the pass
  that asks where work has got to stopped as soon as the work reached the
  branch the repo ships from, which in that shape is the FIRST rung. It now
  keeps asking until a landing has stopped moving (a week without a promotion),
  which also bounds the question for a plan sitting on `develop` — the old rule
  re-probed those for ever.

## [0.3.0] - 2026-09-02

### Added

- **Window rows are first-class sidebar rows.** The Assistant chat, the log
  tails, verify watch windows and extension panes now behave exactly like
  session rows in the rail: they carry the same `Ctrl/Alt+1…9` number badge
  (and those shortcuts focus them), drag to reorder anywhere among the
  sessions — one saved order holds both, and the grid's slot order follows
  it — are toured by `Ctrl+Tab`, and narrow under the sidebar filter. A
  reordered assistant even reopens where you left it. En route, dragging a
  session row no longer silently erases the saved position of rows absent
  from the current snapshot (e.g. a sleeping remote device's sessions): the
  drop merges into the saved order instead of replacing it.

- **"Your PR was approved."** A notification when a reviewer approves the pull
  request of a session you have open — the moment that is actually waiting on a
  human, and the one the app could not see before. The verdict is read from the
  pull request's own review list (latest review per reviewer; a standing
  "changes requested" outranks an approval; a comment is not a decision), since
  GitHub's `mergeable_state` says `blocked` both for a missing review and for a
  failing required check, and says nothing once the approval lands. Off the
  same rule list as every other notification, so it reaches the browser and
  ntfy alike, and there is an opt-in twin for "changes requested". New event:
  `session.pr_review_changed`.
- **Resizable columns in the database client.** Drag a header's right edge in
  any result grid (the SQL results and the table view are the same grid);
  double-click that edge to fit the column to its widest value. Widths are
  keyed by column name, so they survive a sort, a page turn and a reload of the
  same query. Columns now also START at the width of their own NAME rather than
  their content: a header you cannot read is worse than a value you cannot, and
  the value is one double-click away.

- **One page for closed work and disk.** **Recently closed** now lists closed
  sessions *and* the workspace directories no closed session accounts for — the
  separate "Workspaces on disk" manager is gone, and the top bar's **Recent**
  dropdown is a single button. Rows carry both identities (branch/session name,
  what the directory is, when it was last used, its size) with the same filter,
  sort and bulk selection the list dialogs share. Protected base clones and cache
  refreshers are no longer rows at all — they are counted and named in the header
  instead, along with anything a live session is using, which the page leaves to
  the sidebar. New: `GET /api/recent`.
- **Remove unused worktrees**, in that page: one sweep for every worktree no
  session is using and nothing has touched for over a week
  (`POST /api/workspaces/prune-worktrees`). It can only ever remove a worktree
  *git generated* — the test is that the directory's `.git` is a gitdir FILE, as
  `git worktree add` writes it, so a repository, a clone, a `_base_*` mirror, a
  `pr-*` review clone and any folder git did not make are all excluded
  structurally, and nothing outside MindFlock's own worktrees root is looked at.
  The candidate list is resolved on the server (never a path the page sends) and
  re-verified immediately before each delete; the confirmation names every
  directory and says what a removal costs, since a worktree's branch and commits
  live in the repository it came from and survive. Anything holding uncommitted
  work, or a detached HEAD no ref contains, is held back unless a second
  confirmation includes it. Staleness is the newest of the directory's mtime and
  the worktree's own git index/HEAD/reflog — the directory's mtime alone runs days
  behind real use.

- **Extensions (Addon API v3).** An addon can now contribute UI the way a
  VSCode extension does: one draggable/hideable sidebar bar with buttons,
  commands in the command palette, and dialog and grid-window surfaces whose
  bodies it renders into host-owned keep-alive containers — so typed text and
  unsaved edits survive a grid drag, because the drag remounts the window's
  React shell and never touches the extension's DOM. Everything is declared
  in a static manifest served by `GET /api/addons`, which is what lets a bar
  button and a palette entry exist, and a declared dialog open, before the
  extension's ES module has loaded; the module is imported lazily on first
  use, `activate(api)` runs once against a small frozen API object, every
  registration returns a disposable, and every callback runs in a host
  `try/catch` attributed to the extension — a broken extension toasts once
  and shows its error on its Settings row instead of taking the app down.

  User extensions are discovered once at startup from
  `~/.mindflock/extensions/<id>/extension.py` (`build(ctx) -> Addon`; an
  optional `frontend/` is served at `/extensions/<id>/`), with ids that
  collide with the core API refused, and toggled on **Settings →
  Extensions** (`extensions.disabled` in settings.json — the only
  per-extension state that file ever carries; an extension's own
  configuration is its own file). A disable tears down the frontend
  completely; a discovered extension's backend stays loaded until the next
  restart, which the row says out loud. The manifest's `api_version` is the
  minimum host API level the module needs, so an extension written against a
  newer app fails with one clear message rather than a `TypeError` mid-click.
  Existing addons are untouched. Reference: docs/extensions.md § 4, including
  a two-file starter extension.
- **Database Client**, the first extension — a **Database** bar (Explorer,
  SQL) with SQLite, PostgreSQL (psycopg) and MySQL (pymysql) connection
  profiles kept in `~/.mindflock/dbclient.json` (0600, passwords never sent
  back; read-only profiles enforced at connect), a lazy schema tree, an
  editable table grid (sort, filter, paging, insert/update/delete previewed as
  SQL and applied in one transaction with stale-row detection; views and
  tables without a primary key read-only, and say so), a SQL query pad
  (statement at cursor, run all, history, a needs-confirmation guard for a
  no-WHERE `UPDATE`/`DELETE` judged after stripping string literals), and
  CSV/JSON export. Every statement goes through one server-side chokepoint:
  single statement only, 1–300 s timeouts, a 10 000-row cap, identifiers
  validated against the introspected schema, values always bound. Drivers are
  detected, not required — the connection form names a missing one and offers
  an **Install driver** button that puts it into the environment already
  running the app (`uv pip install --python <this interpreter>`, falling back
  to pip), re-checks importability in the live process so nothing restarts,
  and shows the installer's own output when it fails. Where an in-app install
  would mean breaking a system-managed Python it says so and keeps to the
  copyable command.
- **Database Client: an IDE-grade tree, the query unified with the table, and
  in-place table detail.** The explorer tree now groups a schema's objects
  under **Tables (n)** / **Views (n)** nodes, tables unfold into their columns
  (type badges, a key on the primary key), databases and schemas carry a size
  badge where the engine answers it from cheap statistics (`pg_database_size`,
  summed `pg_total_relation_size`, `information_schema` lengths — never a
  scan), and every scope row grows hover actions (New query here, Refresh).
  The table view and the query are one page: a **SQL bar** above the grid
  shows the SELECT behind it and is visibly rewritten by every sort click,
  filter, page turn and page-size change; edit it and Ctrl+Enter runs a
  custom query in the same grid (read-only, with a badge), and any managed
  action — or the Table button — returns to the page. Selecting a table in
  the explorer embeds that unified view right where the column summary used
  to be; the old **View data** button is now **Open as window**, which opens
  the same view as a grid window.
- **Windows in the sidebar.** Every open non-session window — MindFlock
  logs, System logs, the Assistant chat, a verify watch window, an extension
  pane such as a database table — now gets a row under a **Windows** header
  at the tail of the session list, closable with the same ✕ a session row
  has; clicking a row scrolls its window into view. The panes themselves no
  longer draw their own Close buttons — the rail is the one place windows
  are controlled, exactly like sessions.

### Changed

- **Every window closes from its own header.** Each grid window — session panes
  included — now carries a ✕ at its top right, next to the copy-all button. It
  is the same action as the window's sidebar row: session windows hide (the
  session keeps running), special windows close (a verify run keeps going).
- **Window headers scroll sideways instead of clipping.** In a narrow pane the
  tab bar and chips used to be cut off past the right edge — and the old
  narrow-pane rules hid the usage chip and live-step text entirely. Everything
  now stays rendered and reachable by horizontal scroll, while the history /
  copy-all / ✕ cluster stays pinned to the right edge.
- The Database bar no longer has a **SQL** button; the query pad is still one
  step away via the Explorer, the command palette (`Database: SQL query pad`),
  and each table view's SQL bar.
- Deleting a workspace now also has to name a directory the server *lists* as a
  workspace — a flat child of a provisioning root, or a worktree leaf. A deeper
  path (`<workspace_dir>/_base_repo/src`) used to pass every guard, because the
  containment check accepted any descendant while the base-clone protection
  looked only at the last path segment. This is the "direct child" rule the
  endpoint and its docs always claimed.
- Deleting a worktree now prunes the stale registration from the repository the
  worktree's own `gitdir:` pointer names. The old test ("is my parent directory
  called `worktrees`") is false for every branch name containing a slash, so
  nested worktrees left registrations behind, which then made a later
  `git worktree add` for the same branch fail. Empty branch-slug directories left
  under the worktrees root are collected too.
- Wiping a closed session's worktree is refused with **409** when a still-running
  session shares that directory (a session and its copy keep one worktree).
- Non-session windows (the assistant, log tails, verify watches, an extension's
  table) are rows in the sidebar's own list instead of a separate "Windows"
  group, and they take a grid slot like any session: they share one cap and one
  MRU, so at "view: 1" the window on screen is the one you picked, and opening
  one selects it. Previously they were appended after the cap, so "1" meant one
  session plus however many windows happened to be open.
- The database client's CSV and JSON downloads are one control instead of two
  buttons that broke onto separate lines in a narrow toolbar.
- Forgetting a closed session re-reads the store before writing it back, so
  deleting several rows at once no longer resurrects the entries whose
  directories just went (each would have offered a Reopen that could only 410).
- **An ingested run's commits get a written message, not the ticket's title.**
  A fast-track run started from a ticket, PR or issue used to commit under the
  item's own name — the work as *requested*, repeated verbatim on every commit
  it made. The item's name is now the fallback: at commit time, with the diff
  final, the run asks the same generator the ✨ **Write it** button uses, and
  the item's id and name go along as context. If no model answers (a CLI with
  no text-only mode, a logged-out one, a timeout), the commit still lands under
  the item's name exactly as before.
- Cancelling a commit with `Ctrl+C` clears the "pre-commit" chip within a poll
  instead of leaving the session looking wedged for most of a minute. The
  commit chain now drops its own lock from a trap, so an interrupted commit
  cleans up at the moment it is interrupted rather than waiting for the
  stale-lock self-heal (which stays, for what a trap cannot catch — a `SIGKILL`,
  a killed pane).
- The ✨ **Write it** buttons (Commit, and the verify-plan writer) show a
  spinner while a message is being written. "Writing…" alone read as a dead
  button on a cold CLI start.
- **Shift-click extends the selection in the database client's grid.** Tick one
  row's checkbox, shift-click another, and everything between takes the state
  the clicked box just took — so it unticks a run as readily as it ticks one.
  Deleting twenty rows was twenty clicks. The anchor is the last row you ticked
  plainly, and it survives the extend; a new page of rows clears it.
- **The web UI is built with Vite 8** (Rolldown + Oxc, replacing Rollup +
  esbuild), which also unblocks `@vitejs/plugin-react` 6 — the plugin major
  that 0.1.x had to pin away from because it requires vite 8. The shipped
  bundle is smaller for it: 2.00 MB to 1.77 MB, 458 kB to 371 kB gzipped,
  most of it source comments that the old toolchain dropped and the new one
  preserved until told not to. Nothing in the UI changes.

## [0.2.1] - 2026-08-28

### Added

- **Sessions can run as different identities — a second Claude subscription
  beside a work one, a metered API key, an OpenRouter key — without logging any
  CLI out.** An **auth profile** names one identity, and every session runs
  under exactly one of them or under none, which is each CLI's own ambient
  login and remains the default. Three kinds: an `account` is a second login of
  the CLI itself, kept in its own isolated config dir and reached through
  `CLAUDE_CONFIG_DIR` / `CODEX_HOME`; `api_key` and `openrouter` inject a key at
  launch, the latter through OpenRouter's Anthropic-compatible endpoint. Any
  profile can also carry raw `env` overrides, which apply to any CLI at all —
  the escape hatch for a user-defined provider the typed kinds have never heard
  of. A combination with no route (an OpenRouter profile on `cline`, say) is
  reported out loud and left on the CLI's own login rather than launched with
  invented env.

  Set them up in Settings → **Accounts** or with `mindflock accounts`, which is
  the same store and goes through the running server so the app picks a change
  up immediately. An `account` card shows the login command to paste into a
  terminal, because the CLI's OAuth flow is interactive and cannot run through
  an API; an OpenRouter card's **Test key** reports the key's real spend and
  turns its model field into a picker over the models that key can actually
  reach. Pick a session's identity in the **New session** dialog — which also
  steers the agent picker to a CLI the chosen account can route — or swap a
  *live* one from the `@account` chip in the pane header: the agent restarts
  under the new identity while the worktree, diff and shell pane survive. A
  swap starts a fresh conversation, since a transcript belongs to the account
  that created it, so each window keeps a thread per identity.

  Secrets live in `~/.mindflock/settings.json` at mode 0600 and read back
  masked, and a save that resends the mask keeps the stored value. A key
  reaches its CLI through a per-run file rather than argv, so it never lands in
  `/proc/<pid>/cmdline`. A local model still outranks a profile — a session
  pinned to this machine cannot be pulled off it by an account pin — and with
  no profiles configured every overlay is empty and every launch path is
  byte-identical to before the feature existed. Full guide:
  [docs/accounts.md](docs/accounts.md).

- **Notifications carry the session's rail slot: "[3] sitecheck-bot7 has
  finished."** The sidebar numbers its first nine rows, and those numbers are
  how people locate a window — so the desktop notification, the bell feed, and
  the in-app toasts now lead with the same number the rail shows at that
  moment (drag order and the live filter applied, resolved client-side at
  render time, because the order is per-browser state the server never sees).
  Rows past the ninth, filtered-out sessions, and phone pushes — which have no
  rail to agree with — carry no number rather than a wrong one. Extension
  pages get the same resolver as `window.mindflock.slotNumber(title)`.

### Changed

- **The whole window state flow got significantly tighter — where the evidence
  earns it.** "Your agent has finished" used to take ~55 seconds from the last
  keystroke of a turn, for every agent, in every situation: a flat 45-second
  dwell chosen as a blanket over three different hazards (a human typing a
  follow-up, a queued prompt in flight, a fast-track chain mid-step), plus the
  activity settle and a poll tick. Each of those hazards is now checked
  *exactly*, so the padding survives only where the evidence is weak.

  A hook CLI's finished run (Claude, Codex) now announces in **~15 seconds**;
  a pane CLI's in ~35; the CPU backstop keeps the full 45. The chip — and the
  default-on "needs your input" push — react within **one tick** when the
  CLI's own hook reported the state, because a hook marker cannot misread a
  frame the way a pane capture can (the 3s settle stays for pane-derived
  readings, and for "ran out of usage", whose banner detection is a pane fact
  whatever triggered it). Queued prompts go out one drain pass sooner on a
  hook-reported idle. The exact gates that replaced the padding: recent human
  input (the terminals, /send, send-now — and tmux's own client activity, so a
  conversation held in a raw tmux attach doesn't buzz per turn), a send-grace
  covering the window where the last queued prompt is typed but not yet picked
  up (previously covered only by the blanket — announcing there was possible
  before this release), and fast-track's own record, bounded by its driver
  lease so a wedged chain cannot mute a session forever.

  The turn's END also got a harder look at *why* it ended: the working→idle
  hook transition now forces a fresh usage-limit probe (a miss never refreshes
  the probe throttle), closing a window where a turn cut short by the cap
  could be announced as finished — including the variant where the banner left
  the screen before the throttled re-check ever saw it, which no amount of
  dwell used to fix. And the pane layer's proven-busy bookkeeping is cleared
  by every non-working reading, so a busy run can no longer straddle an agent
  death or a relaunch and re-arm off stale evidence.

### Fixed

- **Database Client: the tree indents for real.** Row depth was set as a CSS
  custom property through `Object.assign(el.style, …)`, which is a silent
  no-op for `--` properties (no named setter on `CSSStyleDeclaration`) — the
  entire tree had been rendering flat at one padding since it shipped. The
  element builder now routes `--` keys through `style.setProperty`.
- **Database Client: "Add connection" opens the form instead of failing.**
  Opening the explorer on the new-connection form (the palette command, or a
  saved link with `ref="new"`) called into the form before the dialog's root
  element existed — a temporal-dead-zone `ReferenceError` the host reported
  as "surface failed to render". The jump now happens after the dialog is
  built.
- **Database Client: hidden means hidden.** Elements toggled with the
  `hidden` attribute but styled with their own `display` rule (the grid's
  "No rows" note, the read-only badge) stayed visible — author display beats
  the UA's `[hidden]` rule — so an empty lock chip sat in the tabs row and
  "No rows" floated over full grids. One scoped `[hidden]{display:none
  !important}` guard restores the attribute for the whole extension.
- **Database Client: no more silent edit loss.** Typing a per-column filter,
  and (new) switching tables in the explorer while the embedded grid holds
  unsaved changes, now ask before discarding — the same confirm every other
  managed action already had; declining the page-size confirm also snaps the
  selector back. Saving with a cell editor still open now commits that cell
  into the batch instead of dropping it, and typing in a filter box no longer
  loses focus after every pause while the page reloads under it.
- **Database Client: stale-response and stale-cache holes.** A slow page
  response can no longer repaint over a newer one (or over a custom result) —
  loads carry a generation token; Refresh after a custom *write* statement
  reloads the table instead of silently executing the statement again;
  refreshing a scope in the tree also drops the cached table_info beneath it
  (stale column leaves); and refreshing schema "auth" no longer also forgets
  sibling "auth_archive" (prefix over-match). The Postgres/MySQL size
  queries run under a 5 s statement timeout and fall back to plain names.
- **Sessions no longer read "idle" while their agent is visibly working.** The
  activity hooks MindFlock installs into a repo's `.claude/settings.local.json`
  resolved their marker *directory* at install time — baked in as an absolute
  path — while resolving the session name at fire time. One sandboxed install
  poisoned the well: a Verify run executes with `HOME` redirected into a
  scratchpad, and when its MindFlock instance re-pinned the SHARED repo's
  hooks file, every cohabiting session's hooks began writing markers into a
  dead sandbox under /tmp. The chips froze on whatever the last pre-poison
  reading was — "idle", for a session that then worked for fifteen straight
  minutes — and the resume-thread binding drifted the same way, so the live
  `claude agents --json` signal (which knew the truth: `busy`) was consulted
  under a dead conversation id and answered nothing. Both directories are now
  resolved *inside the firing hook*, from the CLI's own environment: a
  sandboxed CLI writes to its sandbox, a real one to the real home, no matter
  who installed the hooks or where.

- **Archived Shortcut work no longer fills the Tickets panel.** A workflow state
  showing three stories in Shortcut listed ten in MindFlock, and the extra seven
  could not be found in Shortcut at all — because Shortcut hides them. Six were
  archived stories, which `/stories/search` returns and boards do not; the
  seventh was a live story under an archived epic, which disappears from the
  board with the epic it belongs to. Both are now filtered out of every Shortcut
  listing.

  The panel was the visible half. The same search feeds the ingestion pipeline,
  so a story archived while it sat in the configured ingest state could still be
  picked up and worked — archiving it being, presumably, how you meant to stop
  that. The epic lookup is one extra call per search, skipped entirely when no
  story carries an epic, and best-effort: if it fails you get the old, wider
  listing rather than an empty one.

- **The dev shell's notifications get their icon back.** A dev toast came up
  headed *MindFlock-dev* and badged with the blank white document tile — the one
  Windows draws when it cannot read the icon it was pointed at. The `.ico` was
  fine; the *path* was not. A shortcut's `IconLocation` is resolved by the
  Windows shell, later, in whatever process happens to be drawing a tile — and
  on the supported Windows shape the checkout lives on a WSL share, which the
  shell's icon extraction will not read. The window and taskbar icons were right
  all along, because Electron loads those itself with an ordinary file read,
  which is exactly why only the toast looked broken.

  The dev shortcut now keeps a copy of its icon on the local disk, in the dev
  profile beside the rest of the throwaway dev state, and points at that. It is
  byte-compared rather than rewritten, so changing `MINDFLOCK_DEV_ICON` is
  picked up and leaving it alone costs nothing; a checkout on a local drive
  keeps using its own file. The shortcut already on disk repairs itself on the
  next dev run.

- **"Your agent has finished" is now a claim MindFlock can back up.** The idle
  notification fired on the wrong fact. A session's chip goes grey when its CLI
  reports a turn ended, and a coding CLI reports that at the end of *every*
  assistant reply — so a ten-turn conversation announced "finished" ten times,
  a queue draining ten prompts announced it between each pair, and a window you
  merely clicked back open announced it for an agent that had not run anything
  at all.

  That last one is the one people saw most, and it was two bugs standing on each
  other. Opening a pane relaunches an agent whose tmux session has died — and
  the activity layer *threw away everything it knew about a session* on every
  poll while it was offline, so the relaunched CLI arrived as a stranger. Facing
  a pane it had never seen, the classifier assumed it was working, on the theory
  that a fresh agent usually is. It held the badge at **running** for eight
  seconds, decayed to **idle**, and rang the bell — a whole work cycle
  hallucinated out of a mouse click. The stale hook marker left behind by the
  *previous* run could do the same thing on its own: nothing deletes those, and
  they are trusted for six hours.

  Three changes, one per layer. The classifier **no longer guesses**: a pane it
  has never seen is read for the two things a single frame can actually prove —
  a usage-limit banner, and the interrupt hint that means a turn is live right
  now — and anything else is reported as idle, because nothing on that screen
  says otherwise. Its memory is now scoped to a tmux **incarnation** rather than
  wiped on every hiccup, so a session that briefly went offline comes back with
  its history intact, while a genuinely relaunched one starts clean — and a hook
  marker written before the current session existed no longer speaks for it.
  Finally, "the agent has finished" became its own event, `session.turn_ended`,
  which fires only once MindFlock has **watched that agent work**, seen it stay
  idle for 45 seconds, and confirmed nothing is queued to wake it. Once per
  cycle of real work, however long the session then sits there. A turn the
  usage cap cut short does not count — it did not finish, so the evidence is
  dropped rather than left armed to claim "done" the moment the banner scrolls
  off the pane.

  One more way to hallucinate a work cycle turned up after that, and it needed
  no mouse click: a session parked untouched for nineteen hours announced
  "finished". Its own auto-updater burned a single four-second poll's worth of
  CPU, which the classifier reads as **working** — a busy process tree is how it
  tells a thinking agent from a parked one — and twelve seconds later it was
  idle again with a full work cycle behind it. A `/clear`, a garbage collection
  pause, a stray compile: all of them look the same from outside. So "watched
  that agent work" now means **corroborated**, not merely *looked busy*. The
  CLI's own report counts, at any duration — a hook fires because a prompt was
  submitted or a tool ran. So does the interrupt hint on the pane, which is
  there *because* a turn is running, and which covers a long turn whose marker
  goes stale mid-thought. A busy process tree on its own no longer does: it
  still turns the chip green, and it no longer earns the right to interrupt you.
  This is not a Claude-only rule. Codex reports through hooks the same way;
  aider, antigravity, cline, goose and opencode have no hooks, so their status
  line is the signal — and because a regex against someone else's UI can simply
  be wrong, those keep a backstop: twenty unbroken seconds of CPU still counts,
  which no spike lasts. The two CLIs that report for themselves get no backstop,
  since a spike on a parked session of exactly that kind is the bug being fixed.
  A test pins which provider sits on which rung, so a CLI that quietly stops
  matching its own hint shows up as a failure rather than as silence.

  Everything that has to stay fast stayed fast. **Needs your input** and **ran
  out of usage** still fire on the instant signal — those are "come here now",
  and a dwell on them would be a bug of its own. The chip still flips the moment
  the state does. What changed is only which of those moments is worth
  interrupting you for.

  Two things fixed themselves on the way. The bell's own feed had no rule and no
  rate limit at all, so it logged "finished — now idle" even for people who had
  never turned the notification on; it now follows the same rule as every other
  channel. And the sidebar's **"idle 25m with unfinished work — possibly stuck"**
  warning turns out never to have appeared once: it reads a timestamp the app
  had never written under that name. It works now — and, on its first outing,
  it means what it says: a *committed* branch is finished work waiting for a
  push, not a stuck session, so only uncommitted output nobody is touching
  earns the row.

- **A "ran out of usage" push no longer swallows a "needs your input" push.**
  Both channels collapsed repeat notifications per *(session, event)* for five
  seconds, and three different rules ride the same activity event — so an agent
  that hit its usage cap and then asked a question inside that window sent one
  alert, not two, and it was the less actionable one. Worse in the browser: that
  same key is the notification's `tag`, which Windows and macOS treat as
  "replace the one already on screen", so a popup you were still reading was
  overwritten. Both are keyed by **rule** now, so each rule speaks for itself.

- **The break clock no longer counts the hours you were not here.** A deadline
  is wall-clock, so on its own it kept running through a closed window, a
  shut-down machine and a slept laptop — and whoever opened MindFlock in the
  morning was met immediately by the break card, its away-clock already at
  nine hours and still climbing. Time away from the app is time away from the
  desk, which is the break itself.

  The app now stamps a heartbeat while it is running, and a gap of more than
  five minutes starts the interval over rather than resuming it: on opening, and
  also mid-run, which is the only thing that notices a machine that slept with
  the window open — that case takes the stale card down with it. **Opening the
  app starts the countdown**, whatever yesterday left behind. A refresh still
  cannot dodge a break: the two are told apart by navigation type, so every
  reload path (F5, the palette, the reload every tab does when the server
  restarts, the API client's reload on a lost session) keeps its deadline, while
  a shell launch or a new tab is an open. The five-minute tolerance is wide
  because a hidden tab's timer is throttled to about one tick a minute, which
  must not read as an absence.

- **Windows dev builds head their notifications with a name.** A toast is
  labelled with the display name of the Start-menu shortcut registered for the
  app id that raised it. The prod app gets one from its installer; the isolated
  dev shell has its own app id and no installer, so Windows printed the raw
  `ai.mindflock.desktop.dev` across the top of every toast. A dev run now writes
  that shortcut itself — `MindFlock-dev.lnk`, rewritten only when missing or
  stale, best-effort — and the toasts read **MindFlock-dev**. It doubles as a
  working launcher, so it is also the thing to pin to the taskbar. Prod is
  untouched. Development-facing only; see `electron/README.md` and
  [docs/development.md](docs/development.md).

## [0.2.0] - 2026-08-25

### Added

- **Verify — "it merged" is not "it works".** The pipeline's last honest
  checkpoint was the merge, and merged is not verified: nobody has opened the
  product and looked at the thing. The agent's own green suite doesn't answer it
  either — that ran *in a worktree*, against *its* half of the repo, before
  anyone else's work landed on top. Nobody writes the check down, because at the
  moment you could write it the change isn't live yet, and at the moment you
  could run it the diff is a week old and the session has been deleted. MindFlock
  is the one process that sees both moments.

  So it writes the checklist at push time, holds it, and hands it back when the
  work is really live: top-bar **Verify** (`Alt+V`), with a badge for what is
  waiting on you. Track a repo (Verify → **Sources**, or its committed
  `.mindflock.toml`), and the first push of each session branch turns that
  branch's diff into steps. Each step carries an **actor**: `agent` for anything a
  shell can settle, `human` for visual judgement, a real browser, or an external
  service — and anything unrecognised becomes `human`, because an agent silently
  passing something it had no way to observe destroys the whole point. **Run**
  starts a real session that checks out the live branch and works its half, with
  the stream inline in the dialog, so watching the agent and answering the steps
  it leaves you are one screen instead of two windows and a round trip.

  **Merged is not deployed**, so ancestry starts a clock rather than handing you
  the list: the row reads *"Merged 4m ago — waiting for it to deploy"* until the
  repo's deploy window passes (**Deploy takes (minutes)**, default 5; set it to 0
  where merging is shipping, or skip the rest with **⋯ → It's deployed — check it
  now**). Checking too early is not merely early — you see the behaviour the
  change replaced and record a failure against correct code, which is the one
  outcome this surface cannot survive.

  Two model postures, deliberately opposite: writing a plan is an unattended
  read-only one-shot through the session's own CLI (`claude -p`, `codex exec`,
  no PTY, no skip-permissions flag — a question about the tree has no business
  editing it), while running one is an ordinary session you can watch, interrupt
  and take over. Plans live in their own `~/.mindflock/test_plans.json` because
  they **outlive their sessions**, and they are keyed per session branch: five
  pushes make one checklist, and a later push may rewrite it from the newest
  commit only while nobody has answered anything — an append-only checklist could
  never retract a step that a later commit made impossible to pass.

- **Every Verify card says where the work actually is.** Beside the branch and
  the sha, a checklist now carries a chip reading *merged into `staging`* — the
  branch on `origin` this work most recently reached — tinted when that branch is
  the one the repo ships from. It is the fact neither of the other two names:
  `branch` is where the work was pushed and the live branch is what the checklist
  is *waiting for*, so in a repo that ships through a `staging` or `develop` step
  a change spends most of its life merged somewhere the row could not say, and
  answering "is this in staging yet, or already in main?" meant leaving the app.

  Ancestry answers it — every `origin` branch that contains the commit, ranked by
  which it reached most recently, with branches that arrived in the *same merge*
  folded together, since every branch cut from `main` afterwards contains that
  merge and listing them all would answer with four names when one thing
  happened. "Most recently" is measured on each branch's own first-parent chain,
  which is what tells `staging` gaining the work at its merge from `main` gaining
  it at the promotion. Where a **squash merge** left no ancestry to find, the
  branch its pull request merged into is used instead. Refreshed every few
  minutes per checklist on one shared fetch per repository, budgeted like the
  liveness pass, and not asked again once the work has reached the branch its
  repo ships from.

- **Take a break.** Settings → General, right under Reduce motion: one switch
  whose description is the sentence it configures — *Reminder to take a break
  every `[N]` minutes*, with N editable in place (5–480, default 60). When it
  fires, a card asks you to get up, with the murmuration from mindflock.ai flying
  over your actual grid. **Snooze 5 min** pushes it back; **Resume Working** (or
  Escape) restarts the clock. Off by default. The countdown is wall-clock and
  survives a reload — a refresh is not a way to dodge a break — while changing
  the interval re-arms it from now.

  There is no scrim: the view stays exactly as you left it, sessions keep
  running, and you can watch them do it. What the screen does take is the
  pointer and the keyboard — every global shortcut stands down while it is up —
  so it is a break rather than a suggestion. The card hands the keyboard back to
  whatever had it.

  The flock is a round trip through the logo, and a lopsided one. It streams OUT
  of the MindFlock mark over **twenty seconds** — birds leaving the mark one at a
  time, each flying its own short arc and joining the live flock the moment it
  lands, so a few seconds in there is already a real murmuration by the edges and
  a stream still pouring out of the corner — and folds back INTO the mark in
  under a second when you dismiss it. A single twenty-second interpolation would
  have been twenty seconds with the flocking rules switched off, which reads as
  dead.

- **The idle flock.** Ten minutes with no click, keystroke, tap or scroll in
  the MindFlock window and the flock takes the whole screen — over the sidebar,
  the panes and the prompt boxes, with no regard for any of their edges. It is
  `pointer-events: none`, so nothing is covered or blocked, and the first click
  or keystroke sends it home to the logo the same way. It arrives out of the logo
  too, the same round trip the break card's flock makes.

  Its own switch sits under Take a break in Settings → General, with the same
  sentence-with-a-field shape — *Fly the flock over your grid after `[N]`
  minutes* (1–480, default 10). **On** by default, which the break reminder is
  not: this one can only ever appear in a room you have already left, so leaving
  it on costs you no interruptions. Switching it off mid-flight sends the birds
  home through the logo rather than cutting them off mid-air.

  Three things deliberately do not count as you being at the desk: moving the
  mouse, agent output, and anything you do in another app. So a cursor resting on
  the window doesn't hold the birds off, and MindFlock idles behind you while you
  work elsewhere — a second monitor fills with birds, which is the point — with
  the click that brings you back being what wakes it. Under
  `prefers-reduced-motion` both surfaces show a settled flock instead of a moving
  one.

- **Intake → Auto-start**, a fourth tab that answers the other question. The
  three per-source tabs are workbenches — every ticket, every open PR, every open
  issue, grouped by where it lives. This one is not "what is there" but *what
  happens next without me*: only the rows the automations will pick up on their
  own, across all three sources, oldest first, in the order the pipeline will
  draw them. One vocabulary throughout — every section reads *auto-start on* /
  *auto-start off* / *not set up*, whatever the underlying mechanism happens to
  be — and its badge counts the rows it will actually show, like the other three.

- **Reopen the work that is already on this machine.** A row for an item that has
  been worked once already said so in chips (*already ingested*, *a branch for it
  exists on the remote*) and then offered exactly one button: **Begin work**,
  which starts over. But the workspace is usually still right there — ending a
  session keeps its worktree, and a run lost to a restart leaves one behind — so
  starting fresh either collided with it or silently duplicated it. All three
  panels now lead with **Reopen** when the work is findable, resolving it
  most-informative-first: a recently-closed session (whose stashed data restores
  the branch, program, prompt and provisioning rather than approximating them), a
  provisioned clone directory, or a worktree still holding the item's branch.
  Everything about the probe is read-only and best-effort — any failure answers
  "nothing found", which is exactly how the panels behaved before.

- **Every intake row can be started three ways at once, for that one launch** —
  which CLI runs it, how far to carry it, and **how hard to think about it**. The
  effort ladder is neutral (Low, Medium, High, Extra high, Max, Ultra) because no
  two coding CLIs spell it the same way, and the server translates the rung into
  whatever the CLI that actually runs understands: `claude --effort xhigh`,
  `codex -c model_reasoning_effort=high`, `agy --effort high`. A rung above a
  CLI's ceiling **clamps** rather than being forwarded — claude warns and quietly
  uses its default for a level it doesn't know, and codex forwards the string to
  the API, which 400s — so the picker labels what will really happen ("Max (→
  Extra high)"), names the top rung the way that CLI names it ("Ultra
  (ultracode)"), and disables itself outright on a CLI with no effort control
  ("No effort control (aider)") instead of leaving a control that does nothing.
  None of the three is persisted: re-configuring a whole queue to run one item
  differently is the wrong shape of action.

- **↺ — put this window back to idle.** On a clean branch git considers finished
  (`committed`, `pushed`, `pr`) every control in the header is about advancing a
  cycle you may already consider done, so someone who just opened a PR and wants
  to keep writing code on the same branch had no way to say so. ↺ says it.
  Nothing git-facing happens — the commits stay committed, the PR stays open —
  and the pin deliberately does not touch the published stage either, so the
  autopilot, the check kicker and every `*_changed` event keep reading the same
  git-derived truth (a display pin that lied to the autopilot could make an armed
  chain try to commit a clean tree). It releases itself against the worktree
  rather than against the stage label: the moment the tree goes dirty or HEAD
  moves, it is gone.

- **The prompt queue takes a file, and reorders by hand.** Drop a `.csv` on it to
  queue one prompt per record (quoted fields, embedded commas and newlines, `""`
  escapes) or any other file to queue one per line, and drag **⋮⋮** to reorder
  what is waiting.

### Fixed

- **Notifications call a session what the rail calls it.** A desktop
  notification named its window by the machine slug the event carries —
  *"shortcut-21431 needs your input"* — while the sidebar showed either your
  rename or the pipeline label *"(tix) social-scan-noise/shortcut-21431"*. A
  push about a session that does not appear to exist under that name is worse
  than no push. The browser channel now asks the app itself
  (`window.mindflock.displayName`, the sidebar's own resolver), so the two cannot
  drift; the ntfy channel runs the same rule server-side, pinned against the
  TypeScript original's examples. Renames already won — the half that was missing
  is every session nobody renamed.

- **A duplicated window lands under the one it came from**, instead of at the
  bottom of a rail of twelve. The provisioning row is placed there too, so the
  copy never appears at the end and then jumps when the server answers.

## [0.1.17] - 2026-08-11

### Added

- **✨ writes the commit message.** The commit dialog has a button that reads the
  diff and writes the message, and a fast-track press that carried no message now
  gets one the same way instead of committing under "Work on `<session>`" — the
  subject that described the session rather than the change. It asks the session's
  own coding CLI headlessly (`claude -p`, `codex exec`, `agy --print`), so there
  is no API key to configure and no second provider to authenticate; a CLI with no
  text-only mode, a logged-out one, or a timeout all fall back to exactly the old
  behaviour, because a commit that can't be described still has to be committable.
  The dialog reports why it couldn't and leaves your message box untouched.

  Generation happens at COMMIT time, never when the fast-track is armed: arming is
  arm-and-wait, so a message written from the tree as it looked at the press would
  describe a diff that no longer exists. A message you typed, and an intake
  ticket's own title, are never replaced.

- **Intake loads before you open it.** The tickets, PR and issue panels are warmed
  from app startup and kept warm, so Alt+I lands on a list instead of a spinner
  and the tab counts are already filled in. Skipped when no ticketing source is
  connected, and paused while the window is hidden.

### Fixed

- **"PR merged or closed" stopped crying wolf.** Both PR notifications — the
  browser/ntfy alert and the in-app toast — were inferred from the stage pill
  leaving or re-entering the `pr` rung. But the stage ladder drops to `agent` the
  moment the working tree goes dirty, before it has even looked the PR up, so an
  agent iterating on review feedback walked `pr → agent → committed → pushed → pr`
  on every single edit. Each lap announced that the pull request had been merged
  or closed, then that it had opened again, for a PR that never moved.

  A new `session.pr_state_changed` event carries the PR's own state instead, and
  both channels key off that, so each transition is announced once when it really
  happens. A lookup that fails — no `gh`, a rate limit, a network blip — is never
  read as a close; a first sighting seeds silently, so a restart cannot
  re-announce an already-merged PR; and switching branches re-seeds rather than
  reporting the previous branch's PR as closed.

### Changed

- **Expanding a pinned prompt no longer shoves the terminal.** The full prompt
  used to open in flow, which shrank the terminal container, refit xterm and
  resized the real tmux pane — so reading what a session was asked to do reflowed
  the output you were reading it against, and cost a PTY resize on every toggle.
  It now draws over the terminal instead, anchored on the bar itself so the first
  line lands exactly where the collapsed summary was, with no blank row and no
  duplicated line. The bar stays one line tall in both states, so the terminal
  never moves.

## [0.1.16] - 2026-08-10

### Fixed

- **The full-history page was invisible.** Its stylesheet was never added to the
  ordered `@import` list that builds the bundle's CSS, so `position: absolute;
  inset: 0` never reached the page and the overlay opened as an unstyled,
  zero-size block behind the terminal. Every way in — the drag gesture, the
  header button, `Ctrl+↑` — looked broken for the same reason. A test now fails
  on any stylesheet that nothing imports, because "invisible component, green
  CI" should not be able to happen twice.

- **Dragging up out of a terminal reaches the history.** The gesture only armed
  once the pointer was 8px *outside* the top edge, but a drag up ends where the
  selection stops growing — on the top row — and nothing suggests you should
  keep dragging into the pane header. Both edges now arm from just inside, as
  the bottom one already did; the hold delay is still what separates the
  gesture from an ordinary overshoot.

- **A prompt typed while the agent is working counts as a prompt.** Claude Code
  files those as queued entries and never re-files them as messages, so the
  pinned line showed an older prompt, expanding it re-showed the same truncated
  text, and the history page dropped the message outright — exactly the
  follow-ups you go back to read.

### Changed

- **New Session, rearranged.** Name and Folder up top, then three folds: **Git &
  workspace** open — those are the settings the dialog exists to set, and hiding
  the workspace strategy behind a click had people launch with the wrong one —
  with **Prompt** and **Launch flags** shut, since most sessions start with
  neither. The card is sized to hold that without scrolling and no larger.
  Folder suggestions keep one row per source and show whole chips only, instead
  of wrapping to three lines or clipping the last name down the middle. The
  folder browser's parent button is `←` rather than `↑`, matching every other
  file browser. `Ctrl+Enter` still creates; it just no longer says so.

## [0.1.15] - 2026-08-10

### Added

- **The prompt you last typed is pinned above every pane.** Glancing at a grid of
  windows told you what each agent was *saying*, never what it had been *asked*;
  the one line that explains a window is now the one line above it, with an arrow
  that opens the whole prompt. Scroll the agent back and the bar follows the
  section you are reading — Claude Code pins its own contextual `❯ …` row up
  there, and the bar mirrors that instead of the latest turn.

- **A pane's full history is a page you can read.** The agent TUI redraws in
  place, so tmux keeps no usable scrollback and a drag-selection could never
  reach past the top of the screen. `Ctrl+↑`/`Ctrl+↓`, the header's history
  button, or simply dragging past a terminal's edge now opens the whole
  conversation as ordinary text: scroll it, select across screenfuls, release to
  copy. A drag that crosses the edge is continued by the page rather than
  restarted, and it opens parked where you were looking.

- **A maintainer's Site traffic dashboard** (Settings, `--mindflock-dev` shell
  builds only) — GitHub stars over time, forks, per-release download counts, and
  `mindflock.ai/go/*` click totals on one screen, each section degrading on its
  own if an upstream is down.

### Fixed

- **Two windows on one repo no longer read each other's conversation.** Sibling
  sessions share a transcript directory, and everything derived from it — the
  pinned prompt, the latest-turn line, the history page — picked whichever
  conversation had been written to last, so the pair flickered between each
  other's work. Each window now reads the conversation its own activity hooks
  recorded for it.

- **Site traffic finds the GitHub token you already have.** It resolved only a
  pasted token or `$GH_TOKEN`, never `gh auth token`, so a machine authenticated
  the ordinary way (`gh auth login`) called GitHub anonymously — and the star
  history is the one section GitHub refuses to serve anonymously, 401 even for a
  public repo. It now uses the same resolution chain as the PR buttons.

## [0.1.14] - 2026-08-07

### Fixed

- **Fast-track switches itself off once its task ends.** A run that has succeeded
  or failed no longer reads as armed, so the toggle tells you whether anything is
  actually going to happen. The record is kept, so the outcome — and a halt's
  reason — stays readable, and pressing the button starts another run.

  Doing only that would have brought back the problem the run had been made to
  survive: a branch which already has an open PR satisfies a "PR" target the
  *instant* you arm it, so the run finished having accomplished nothing and the
  toggle flipped straight back off. A run is now only **finished** once it has
  actually carried the work — a commit or a step recorded — and one that has not
  acted stays armed and waits. "Already at the target" and "the job is done" had
  been the same state; separating them is what lets both behaviours hold at once.

- **A booting window can be dragged.** Provisioning is the state a window spends
  the longest in — a cold clone runs for minutes — and it was the only one that
  rendered no grip and neither half of the drag contract, so it could be neither
  moved nor dropped onto. Arranging the grid meant waiting it out.

## [0.1.13] - 2026-08-07

### Added

- **Fast-track — carry a session as far down commit → push → PR → merge as you
  want, then stop.** A `⏩` toggle beside each window's guided button arms a
  standing instruction; the Commit dialog gained a "Then keep going" rung so one
  press can commit *and* continue; and **Settings → Workspace** sets where it stops
  by default (Open PR). Pressing it while the agent is still working is the normal
  case: it waits for the agent to genuinely finish rather than committing a
  half-written tree. The chain is driven server-side, so it survives a tab close,
  a page reload and a server restart — and because every step is re-derived from
  real git state rather than replayed from a script, resuming is the same code path
  as starting.

- **The same depth on intake, so a ticket can go from ingestion to a PR
  unattended.** Each source (tickets / PRs / issues) carries a default depth, and
  an individual row can override it before you start it. A whole source cannot
  default to *merge* — that default would apply to every future item with nobody
  watching, and merging is the one rung that cannot be undone — but an individual
  item can.

- **Retryable pre-commit hooks.** Some hooks fail without changing any files and
  will fail identically forever — an index-rebuilding hook with a corrupt index is
  the motivating case — which blocked the commit permanently. Listing a hook **ID**
  in **Settings → Workspace** lets fast-track retry it once and then re-run the
  commit with `SKIP=<id>`, saying which hook it skipped. Test and secret-scanning
  hooks are refused there and enforced in the driver, so a failing test still stops
  the run, which is the whole point of having one.

- **A live step indicator in each window's header.** It names the step that is
  actually happening — setting up, pre-commit, checks, pushing, opening a PR,
  merging — and, when a chain is armed, what it is waiting on in the server's own
  words and which rung it is heading to.

- **The Merge button refuses a merge GitHub would reject.** It reads real
  mergeability and goes unclickable with the blocker named — merge conflicts, a
  branch behind its base, a draft PR, a failing or pending required check, a
  missing review — instead of offering a button that just produces GitHub's error.
  When mergeability cannot be determined at all (no token, no `gh`, a network
  fault) the button is left exactly as it was: not knowing is not the same as no.

### Changed

- **Stage changes show up when they happen instead of at the next poll.** `GET
  /api/instances` serves the background tick's snapshot for up to ten seconds and
  never rebuilds probes inline, so the post-action refresh provably could not
  observe anything — "Push" appeared seconds after a commit finished. The publisher
  now computes its own stage rather than serving a memo another ticker filled, a
  new single-session read publishes through, and a bounded 250 ms watcher republishes
  the moment a commit or push actually lands.

- **Recently closed shows the whole branch name.** The row showed only the session
  title, which for an ingested ticket is the bare slug — so the list said nothing
  about what any of the work was.

- **A long window title truncates instead of clipping the header controls.** A
  60-character session name used to slice the Commit button, the fast-track toggle
  and the step indicator off the right edge. The title yields first now; it is a
  label whose full text is a hover away, and those are controls.

### Fixed

- **The guided button no longer sticks on "Commit…" for the rest of the session.**
  The pin set after a successful **Make PR** had no reconcile, so once a session
  had opened one PR its button never offered Push again for the life of the page.

- **A commit no longer inherits an unrelated message.** The saved message survived
  a *successful* commit, so anything committing without an explicit one adopted a
  stale subject — caught about to record one feature's files under a message
  describing a database migration. It is cleared once a commit lands, and only
  reused while a failure is genuinely pending.

- **Autopilot never pushes the base branch.** A run on `main` pushed straight to
  `origin/main`, which a bypass-silent ruleset accepts while merely noting that a
  PR was required. Committing there is still fine; going further needs a branch.

- **Two servers sharing one machine no longer fight over a run.** Each treated the
  other's presence as a restart and reset the "is the agent done" dwell every pass,
  so a chain could sit forever without acting — and both would otherwise have
  acted, double-committing and double-pushing the same worktree. One lease, one
  driver.

- **A PR no longer flaps in and out of its stage.** A failed lookup was cached as
  "there is no PR", so a single rate limit or network blip dropped the stage and the
  next poll restored it — re-announcing "PR merged or closed" every minute for a PR
  that was open the whole time.

- **The ticket-ingestion dot is a circle when it is red.** Its error state borrowed
  a class name from the app-wide rule for error *text*, whose `min-height` beat the
  dot's own height and rendered it as an oval — in exactly that one state.

## [0.1.12] - 2026-08-05

### Added

- **`mindflock init` — a guided first-run setup.** Getting to a first session
  meant discovering and sequencing four commands from the README. `init` runs the
  doctor, offers to run each fix for you (including logging your agent CLI in),
  then shows the git repos it found on this machine as a numbered list and
  remembers the one you pick, so the New Session dialog opens on it. `mindflock
  serve --setup` runs the same wizard before binding.

- **A first `serve` now prints what this machine actually needs.** It used to
  print the same three-step blurb to everyone; it now names the dependencies that
  are missing with their one-line fixes, lists the folders you could work in, and
  gives you the exact next command. It builds that off the main thread — a first
  run is the desktop app's very first launch, which is polling for the port.

- **The New Session dialog offers the repos you actually use.** A new
  `GET /api/repos/suggest` ranks the folder your last session used, the live
  sessions' repos, the server's own working directory, and a shallow scan for git
  repos under your home — and the dialog pre-selects the top one as a chip row
  instead of dropping you in `$HOME` to go hunting. `GET /api/repos/check` backs a
  quiet line that appears when the chosen folder is *not* a git repo, saying diff,
  commit and PR will be off, with a one-click "create one here" that drives the
  checkbox that was buried in **More options**.

### Changed

- **The folder browser selects like Finder.** A click used to navigate and only
  the per-row **select** button committed a folder, which read backwards. A single
  click now selects (and shows the folder in the field), a double click descends,
  the redundant button is gone, and Escape cancels the whole browse rather than
  leaving the field on the last directory you merely passed through.

- **The doctor's agent-auth check now covers every coding CLI, not just Claude.**
  It reported "no auth probe for `codex` — skipped" for anything else, so a user
  on Codex, opencode or aider learned their CLI was logged out when their first
  session failed. It reads each provider's own declared credential locations now.
  A provider that declares none stays quiet — absence of evidence is not evidence
  of absence — and it only offers to run a login command the provider actually
  declares, so `doctor --fix` can no longer drop you into an agent REPL that
  cannot resolve the check.

- **One first-run signal instead of three.** The welcome tour and the setup
  checklist each kept their own browser-local flag beside the server's
  `onboarded`, so clearing a profile or opening the desktop app on a second
  machine replayed the whole 12-slide tour at someone who plainly was not new. The
  server's flag is the only rule now, and it still means what it always meant: you
  have created a session.

### Fixed

- **A todo you clicked to edit closed again immediately.** The text box opened and
  reverted within a frame: the poll callback's dependencies changed the moment an
  edit began, which re-ran the effect that focuses the Add box, and that blur
  committed the edit before you could type. The initial focus is tied to the
  dialog opening now, not to unrelated re-renders.

- **The doctor told logged-in macOS users they were logged out.** Claude Code
  keeps its credentials in the login Keychain there rather than in
  `~/.claude/.credentials.json`, which the probe never looked at — so every Mac
  saw "CLI is installed but no sign of a login was found" on every run. It checks
  the Keychain now, after the cheap file reads, so it never shells out to
  `security` when a file already answered.

- **The sidebar's resize handle painted over every open dialog.** The `.modal`
  backdrop is fixed with no `z-index` of its own, so the handle's `z-index: 40`
  drew its accent line across the dimmed page and kept answering `:hover` — and
  the drag still worked through the backdrop, resizing a sidebar nobody could
  see. It hides while any modal is mounted, keyed off the overlay element so the
  command palette and the welcome tour are covered too.

## [0.1.11] - 2026-08-04

### Changed

- **The Intake tabs dropped the status line under their master switch, and
  tightened up.** "● Active — polling 1 source for tickets assigned to you" sat in
  a row of its own, under a switch that was already green, directly above the very
  sources it was counting — it restated what was on screen in a third colour and
  cost a full row in each of the three tabs. The switch is a banded row now, and
  says something only when the tab has nothing to switch on yet ("Add a repository
  below and this starts reviewing your PRs on it") — the one state a switch cannot
  show by itself.

  The dialog also sizes to its content instead of a flat `84vh`, which drew an
  empty box under any tab that ended early (Issues is 581px now, not a forced
  760). Each tab's sections — **Sources**, **Repositories**, **Assigned
  tickets**, **Open issues** — read as headings rather than another line of prose,
  and workflow-state rows print in the provider's own casing (`Ready for Review`,
  not `READY FOR REVIEW`), so on this surface uppercase means exactly one thing: a
  section heading.

### Fixed

- **The Intake master switch's label sat 10px above its own toggle.** It reused
  `.set-switch-row`, which nudges its label up to compensate for the desktop app's
  font; on a row whose label is already centered against a 20px switch, the nudge
  just pulled the two apart.

- **The Intake top-bar button announced itself as "Open work"** to a screen
  reader — the surface's name two renames ago, so the spoken label matched nothing
  on screen. The visible "Intake" is its accessible name now.

- **A commit message the pre-commit hooks rejected is offered back, not retyped.**
  It always survived on disk — `.mindflock_commit_msg` is the file
  `git commit -F` reads, and a re-commit with no message reuses it — but the
  dialog pre-filled from an in-memory map that a page reload empties, and a
  server restart prompts exactly that reload. New
  `GET /api/instances/{title}/commit-message` hands it back, gated on
  `.mindflock_commit_status` recording a failure so a *successful* commit's
  message never pre-fills the next one.

- **Clicking outside the Commit dialog closes it**, like Escape already did,
  instead of requiring the Cancel button. It closes on `mousedown` on the
  backdrop itself, so a text selection that starts in the message box and
  overshoots can't discard what you typed.

## [0.1.10] - 2026-08-04

### Added

- **Ticketing, PR review and issue handling moved out of Settings into a new
  top-bar surface: Intake.** They were never settings. Settings is where you
  configure the app once and forget it; these three are somewhere you *visit* —
  to see what came in, start something by hand, or pause a queue. Sitting in the
  same left nav as Appearance and System logs, they were both hard to find and
  mixed in with things that never change.

  **Intake** sits next to **New** in the top bar (`Alt+I`, plus four command-palette
  entries), and inside it a tab strip — **Tickets**, **Pull requests**, **Issues** —
  carries a live count per tab — the number of rows that tab will actually show
  you, not a lifetime total: counting every ticket the provider ever assigned you
  read `1221` over a list of 52, because done states like Completed are parked
  behind the **+ Add bucket…** menu. The badge and the panel now share one bucket
  filter so they cannot disagree. Every
  old deep link still works: the retired screen keys (`ticketing`, `repo`, `issues`)
  route to the tab that replaced them, so the sidebar bars' buttons, the welcome
  tour's "Set up now →", and the server's own `settings_screen` on a Connections
  card all land in the right place.

- **All three tabs are the same screen now.** They had drifted into three dialects
  of one shape, and Ticketing had the good one. The shared anatomy is: master
  switch → status line → a list of collapsible **source cards** with `+ Add` → the
  **work those sources yielded, grouped by source**, each row saying why automatic
  pickup did or didn't take it.

- **Each watched repository is its own card, with its own settings.** PR review and
  issue handling used to show a flat chip list of `owner/name` strings plus one
  screen-wide set of options, so "watch this one too, but give it half an hour of
  grace and run it on codex" was not expressible — there was nowhere to hang a
  per-repo value. Now each card carries its own **Agent CLI**, **base branch** (PR
  review), **min age**, **skip authors**, a **Test access** button and Remove. The
  tab-wide fields moved into *Advanced options* and are the defaults a blank card
  field inherits, shown as its placeholder so "empty" reads as "inherit 15" rather
  than "no grace period at all". Stored as `github.repo_settings` /
  `github.issue_repo_settings`, keyed by repo slug; an absent key inherits. The
  monitors resolve every filter through those (`GithubConfig.min_age_for`,
  `base_branch_for`, `skip_authors_for`, `agent_for_repo` and the issue twins), so a
  card never saves a value the pipeline ignores.

- **Assigned tickets group by ticketing source, then by workflow state.** One flat
  level of buckets merged same-named states from different sources: a Jira site and
  a Linear workspace both have an "In Progress", and under one heading there was no
  way to tell which ticket came from where without reading each row. Bucket
  show/hide stays an app-wide choice ("I don't care about Completed" means it
  everywhere) while open/closed is per source. `GET /api/tickets` gained a
  `source_labels` map covering *every* configured source, including ones that
  returned nothing or failed — deriving labels from the ticket rows alone made
  exactly those sources vanish.

  Grouping is unconditional, on every tab: "which provider is this from?" is the
  question a queue answers before any other, and a heading answers it once for
  however many rows sit under it. The per-row label that was tried instead does
  not scale — the same name repeated down a column of 500.

- **Ticket states nest under their workflow, instead of repeating it.** A source
  with several workflows has to qualify its state names to keep them unique, so
  Shortcut returns `Product Development · Deferred`, `Product Development ·
  Unscheduled`, and five more — and a flat list wrote `PRODUCT DEVELOPMENT ·`
  onto seven consecutive headings. `GET /api/tickets` now carries a `bucket_meta`
  map (`{bucket: {group, label}}`) and the panel renders **source → workflow →
  state**, each name written once. The composite name stays the bucket key, so
  `+ Add bucket…` / ✕ and the done-state filter are unaffected; a provider with
  one workflow (or none — Jira, Linear) reports an empty `group` and the level
  simply doesn't appear. See `TicketProvider.list_states` for the contract.

  Each heading in that tree is also styled as the control it is — hit area, hover
  fill, and a caret that rotates instead of swapping ▸ for ▾. As plain text
  beside a small caret, under a *bordered* source card, the top-level heading
  read as a stray line of copy rather than the way in to the tickets.

- **The tickets panel's hint describes *your* workflow, not an imagined one.** It
  said "done states like Completed start hidden", which is a guess — a Shortcut
  flock has `Product Development · Won't do`, a Jira one has `Closed`. It now
  names the states actually hidden, with matching singular/plural. And the
  auto-ingest sentence no longer merges sources: one source watching `Ready`
  alongside another watching `Todo` was reported as "watches Ready, Todo", which
  was false for both of them, since neither watched both. With several sources it
  points at the per-source headings, which each carry their own.

- **Any queued item can be started on a different coding CLI, just for that
  launch.** A picker beside **Begin work** / **Begin review** / **Start work**, next
  to the button rather than buried in configuration: you notice mid-review that
  this one wants a different model, and re-configuring the whole queue to run one
  item is the wrong shape of action. The three force-start routes take an optional
  `agent`; an unknown name is a 400 rather than a silent fall back to the default.

- **A per-repository GitHub access test** (`POST /api/settings/test/github-repo`),
  behind each repo card's **Test access**. The existing `/settings/test/github`
  answers "is there a credential"; this one answers "does it reach THIS repo",
  which is the failure people actually hit — a typo'd slug, or a private repo the
  token has no scope for. It also reports a read-only token, which matters for
  issue handling (that half has to push a branch).

### Fixed

- **Switching a ticketing source's Agent CLI kept launching the old one.** The
  pipeline reads its config once at boot and the scanners hold that snapshot, so
  stamping a ticket with `source.agent` from it meant a provider switched in the UI
  applied only after a restart — and *clearing* the field did nothing at all. The
  agent is now re-read from disk at stamp time (`source_agent_now`), for both freshly
  scanned tickets and ones replayed from a previous run's pending queue. An on-disk
  config with no opinion is treated as an answer ("use the app default"), which is
  what makes clearing the field work.

- **The same staleness one layer up: clearing PR review's or issue handling's
  Agent CLI did nothing on a running pipeline.** Those chains resolved through
  `fresh_agent`, which falls back to the config the runner was *constructed* with
  whenever the on-disk chain answers "nothing set" — so the boot-time provider
  came back every time. They now use `agent_now`, where an empty on-disk answer is
  an answer ("use the app default") and the snapshot is consulted only when the
  config cannot be read at all.

- **Forced starts ignored the agent their source was configured for.** A review or
  issue started by hand now resolves the same chain the automatic monitor does —
  this start's own pick, then the repo card, then the tab-wide value, then the app
  default — instead of jumping straight to the app default.

- **A newly pasted GitHub token did not take effect until a restart.** The
  resolved token is cached for the life of the process, and nothing invalidated
  it, so PR review, issue handling, **Make PR** and the new per-repo test all kept
  using the old credential — which reads exactly like the paste not having saved.
  Writing `github.token` now clears the cache, and the per-repo **Test access**
  resolves afresh, since answering about the previous token would be worse than
  not testing at all.

- **The open-PR list hid pull requests it should have explained.** With a base
  branch configured, the panel asked GitHub only for PRs into that branch, so a PR
  into any other one was simply absent — indistinguishable from "there are none",
  and impossible to force-review. It now lists every open PR and reports the
  mismatch as a skip-reason chip.

- **PR review's "Skip authors" field described itself wrongly.** It said "GitHub
  logins whose PRs are ignored", but review only ever takes your *own* PRs — the
  list drops review *comments*, which is how you stop a bot's feedback being acted
  on. The label now says what the code does.

- **One long failure reason dragged every Intake row sideways.** A recorded
  failure is a sentence of git output carrying a branch name and an absolute
  worktree path, and the chip meant to contain it capped itself at
  `max-width: 100%` — which is circular: a work row is a grid whose first track
  was `1fr`, whose automatic minimum is its content's min-content width, and a
  `nowrap` chip has no smaller width. The track had already grown, so 100% *was*
  the oversized width and the start buttons ended up off the right edge. The
  track and the meta line may now be narrower than their content, and a long
  reason wraps instead of ellipsizing on one line — the remedy in these messages
  ("Kill that session first") is at the end, so a one-line clip hid the half
  worth reading. The tooltip still carries the raw string.

## [0.1.9] - 2026-08-03

### Fixed

- **The default coding provider was ignored by everything that launches a
  session.** Settings → Coding provider writes `coding_cli.default_provider`
  into `settings.json`, but every launch path read `default_program` out of
  `config.json` — a different store, seeded once on first run by a helper that
  only ever hunts for `claude`, and which the UI never writes to. Nothing
  bridged the two, so choosing a default changed the Providers screen badge and
  `mindflock doctor` and nothing else: ingested tickets, PR-review sessions,
  issue sessions and the New Session dialog all still launched Claude Code.

  `backend.config.program.resolve_default_program` is now the single answer to
  "which CLI, when nobody asked for a specific one" — the chosen provider, then
  the engine config, then `claude` — and the engine bridge, the standalone tmux
  launcher and the web layer all resolve through it. It is also read fresh
  rather than from the config snapshot taken at server start, so changing the
  default no longer needs a restart. An explicitly chosen agent (a ticketing
  source's own, say) still outranks it.

- **Two welcome-tour slides scrolled.** "Welcome to MindFlock" needed 327px and
  "3. PR review" 394px inside a 320px content box, so both got a scrollbar and
  the PR-review slide hid its own *Set up now* button. The card is now 520×490
  with a 48ch body — widening did most of the work, taking that slide from 394px
  to 350px — which fits all twelve with room to spare.

- **The per-surface Agent CLI pickers chose a provider that nothing read.**
  0.1.9 added `github.agent` and `github.issue_agent` so PR review and issue
  handling could each run their own coding CLI, and the settings round-tripped
  correctly — but `_parse_github` built its `GithubConfig` without passing either
  field, so both sat at their `""` dataclass default however they were
  configured. The merged config computed the right value and then threw it away
  one line before anything could read it. `pr_agent()` and `issue_agent()` were
  correct and unreachable, so every review and every issue session fell through
  to the app-wide default provider.

  The gap survived the suite because the precedence logic was tested against a
  hand-built `GithubConfig` and the storage against `GithubSettings`, with
  nothing exercising the parse between them. That seam is now covered.

- **"Begin review" ignored the Agent CLI setting directly above it.** The forced
  PR-review route passed `ENGINE.default_program()` outright, so the dropdown in
  Settings → PR review governed only the auto monitor: clicking the button
  launched the app-wide default. It now resolves through `pr_review.review_agent()`,
  the same `pr_agent()` chain the monitor uses. The issue equivalent had the
  matching bug one level up — `prepare_start` read the ingestion-wide
  `agent_for()`, which skips straight past `github.issue_agent`.

- **Switching provider needed a pipeline restart to take effect.** The ingestion
  pipeline calls `load_config()` once at startup and holds that snapshot for the
  life of the process, which is right for poll intervals and tokens and wrong for
  "which CLI should this session run": a provider chosen in Settings was invisible
  until the pipeline was restarted. Agent choice is now re-read at the moment of
  launch — the rule `resolve_default_program` already followed for the app-wide
  default — via `config_for_launch` / `fresh_agent`, across tickets, issues and
  both PR runners. An injected config stays the fallback rather than being
  discarded, so a caller that builds one by hand still has it honoured.

- **A ticket that had run before could not be run again.** Ending a session
  deliberately keeps its worktree, so a second run of the same ticket met a
  leftover worktree still holding the feature branch and died in
  `git worktree add` with "already checked out at …". Nothing in the UI could see
  it: with no live session the panel enabled **Run ticket**, and the failure was
  then recorded with advice to delete the `state.json` ledger entry — which
  clears the *record* of the failure and leaves its cause in place, so the retry
  failed identically.

  Force-start now reclaims the leftover first, under two rules it never breaks:
  it never touches a worktree a live session owns, and it never removes one
  holding work (uncommitted changes, a stash, or unpushed commits). Anything it
  declines to take keeps the previous behaviour, so the worst case is the error
  message you already got.

- **A recorded failure now says what went wrong.** The ledger stored a
  `failure_reason` — "branch '…' is already checked out at `<path>`" — and the
  loader dropped it, leaving the panel to show a generic chip whose suggested
  remedy fixed nothing. The reason is carried through and shown in full (chip
  ellipsizes, tooltip has all of it; the actionable half of these messages is at
  the end, so clipping server-side removed exactly the part worth reading).

### Added

- **PR review, issue handling and the Assistant each pick their own agent CLI**
  (`github.agent`, `github.issue_agent`, `coding_cli.assistant_provider`), the
  way a ticketing source already could. Issue handling deliberately does *not*
  inherit PR review's choice and vice versa: they are separately configured
  features with separate repo lists and separate toggles, so inheriting would
  surprise anyone who set one and not the other. Both fall back to
  `[mindflock].agent`, then the resolved default.

  The Assistant needed this most — it was hardcoded to `claude` in two places,
  which made it unusable for anyone who had never set Claude up. Its picker
  lives in the Agent file dialog next to the standing instructions.

### Changed

- **PR review, Git issues and Ticketing are one screen with different nouns.**
  They had drifted into three dialects of the same layout, and every incidental
  difference cost a reader a moment working out whether it meant something. All
  three now read the same way top to bottom — switch, status line, what's
  watched, agent CLI, open-work panel, Advanced — from shared pieces in
  `settings/screens/automation.tsx`. Ticketing gains the status line it never
  had (its toggle had no feedback at all) and its per-source field is relabelled
  **Agent CLI** to match its neighbours.

- **The agent picker is a top-level field, not an Advanced one**, on every
  screen that has one. Which CLI does the work is not a tuning knob.

- A collapsed ticketing source now always names the CLI it runs
  (`Shortcut — Allure Security · claude (default)`). Naming it only when it was
  overridden made "on the app default" indistinguishable from "this source has
  no agent setting", which is what sent people hunting for the picker.

## [0.1.8] - 2026-08-03

### Added

- **Ingestion runs any agent CLI, not just Claude Code.** MindFlock has always
  let a hand-started session pick its CLI, but an *ingested* one couldn't:
  the generated workspace launcher hardcoded Claude Code's four spellings, so a
  provisioned session on anything else was started with flags that CLI rejects
  (`aider --dangerously-skip-permissions "<prompt>"`, resumed with
  `aider --continue`). That contradicted the provider-agnostic pitch and made a
  paid Claude subscription a hard dependency of the whole ticket pipeline.

  The launcher is now provider-neutral: the skip-permissions flag, how the seed
  prompt is passed, the resume flag, the entry subcommand and the clean-quit exit
  codes all come from the launching provider (`LauncherSpec`). codex resumes with
  `resume --last`, goose opens `goose session -r`, aider gets `--yes-always` and
  `--restore-chat-history` with no retry chain, and an unrecognized program has
  nothing invented for it. For `claude` the generated bytes are unchanged.

  Each ticketing source picks its own agent (Settings → Ticketing → **Agent**, or
  `[[ticketing.source]].agent`), falling back to a pipeline-wide
  `[mindflock].agent` and then the app default — so an existing install resolves
  exactly as before, and a flock can route one queue to a hosted CLI and another
  to a local model. A typo'd agent name is a config error at load time, listing
  the valid ones, instead of a session dying on a shell "command not found".

  The CLIs that take their first instruction interactively (aider, goose,
  opencode, cline) are seeded by pasting the prompt into the pane once its TUI has
  drawn — through a bracketed tmux paste, so a multi-line ticket arrives as one
  block instead of being submitted a line at a time. Only ever on a first launch;
  a resumed session is never re-seeded.

- **Run everything on a local model — no subscription, nothing leaves the
  machine.** Point sessions at a model you serve yourself (**Ollama**, **LM
  Studio**, or any OpenAI-compatible server such as llama.cpp, vLLM or a LiteLLM
  proxy) from Settings → **Local model**. It is a runtime overlay, not a new
  provider, so it applies to every launch path — a fresh session, an ingested
  ticket, a PR-review session and a post-reboot relaunch alike — and the registry
  and your own provider TOMLs are untouched.

  Per-CLI routing is verified rather than guessed: codex via its own
  `--oss --local-provider`, aider via `OLLAMA_API_BASE` / `LM_STUDIO_API_BASE`
  with the model prefixes its docs specify, goose via `GOOSE_PROVIDER` /
  `GOOSE_MODEL`. **Test connection** proves the server answers, lists the models
  it actually serves (so the model field becomes a dropdown instead of "type the
  exact tag"), and names which of your installed CLIs can be pointed at it.
  Claude Code speaks only the Anthropic API, so it has no local route — the
  screen and `mindflock doctor` both say so out loud, because a session quietly
  using its hosted API is the one outcome a privacy guarantee can't be quiet
  about. Off by default, and off is an exact no-op on every launch path.

### Changed

- **GitHub Issues is the zero-config on-ramp.** It now leads the provider catalog
  (so a newly added source starts there) and needs **no fields at all**: the token
  comes from your existing GitHub connection or `gh auth token`, and the
  repository resolves through the source's Repo URL, then `[repository].url`, then
  this checkout's `origin`. On a machine sitting in a GitHub clone, picking
  "GitHub Issues" and saving is the entire setup. **Test connection** reports the
  repo it resolved to, so "zero config" never means an empty field you have to
  trust; when nothing names a repo, the error says what to fill in instead of
  failing mid-poll.

- **The sidebar is the width you need it to be.** It was a fixed 260px, so long
  session labels ellipsized while the agent panes had width to spare — or the
  reverse on a wide screen. It has a drag handle now (arrow keys too), with the
  width persisted across reloads. Session labels stop being truncated in JS along
  with it: the old 20-character budget on the feature name was always a guess at
  how much fits, which is a CSS question, and one whose answer now changes as you
  drag.

- **The pre-commit stage pill stays a pill.** It badges a `failed_step` only when
  that value is actually pill-sized; the server's generic fallback can return a
  whole line of hook output (up to 80 chars), which either overflowed the row or
  forced the chip itself to be truncated. Long details ride in the tooltip
  instead. That fallback was also picking the wrong text — `capture-pane` without
  `-J` returns one line per pane *row*, so a wrapped error got split and the
  "last error-looking line" was its tail, leaving the badge reading as a mid-word
  fragment (`ffic-reduction'.` out of `…'traffic-reduction'.`).

- **The project says what it is: a _private_ flock, on your own machine.** New
  README section with the full network inventory — everything MindFlock itself
  talks to, when, and what it sends — and the honest boundary stated plainly:
  your agent CLI still calls its own vendor, and with a local model you can close
  even that.

## [0.1.7] - 2026-07-31

### Added

- **Your phone URL now travels with the notifications.** When Tailscale is up,
  every ntfy push carries this machine's tailnet `/m` address — in the message
  and as the tap target — deep-linked to the session it is about (`/m?s=<title>`),
  so a notification is one tap from the thing it's telling you about instead of
  the start of a hunt for the URL. On top of that, one push announces the URL
  whenever it becomes newly reachable: at server start, when the ntfy channel is
  switched on, and when tailscale mode is turned on. The access token is never
  included — the message is stored on a third-party server, so it goes bare and
  says that a new device will meet the sign-in page. Deduplicated (turning on
  push and tailscale mode back to back is one intent), and a URL that isn't live
  until a restart says so. *Tapping opens* stays available for sending taps
  somewhere else entirely.

- **A Diff tab in the phone UI.** `/m` gains a third tab beside Agent and Shell,
  reading the same `GET /api/instances/<title>/diff` as the desktop Diff tab
  with the same two baselines behind one button (**All changes** vs
  **Uncommitted**, persisted under the shared `mf_diffbase` key). Unified and
  colorized like the desktop, with each file's name lifted into a header that
  sticks while its hunks scroll past, sideways scrolling contained inside the
  panel, and a cap for very large diffs. The terminal stays attached behind it,
  so switching back is instant — and the git action bar (with its status toast)
  stays on screen, because reading the diff is exactly when you decide to push.
  A phone can now approve work, not just unblock it.

- **Tailscale mode applies itself.** Which interface uvicorn binds is fixed at
  process start, so the Settings → Mobile toggle only ever meant something after
  a restart. Turning it on now takes that restart: `POST /api/settings` answers
  `{"restarting": true}` and the screen waits for the server to come back and
  refreshes the URLs/QR in place. Bounded at three attempts (counted in the
  environment, since each attempt is a new process image) before it gives up and
  leaves the manual button, rather than restart-looping a server that isn't
  going to come up on the tailnet. The same check runs at every boot, so a
  server started in local mode while the setting says tailscale corrects itself.

- **Sessions that run out of usage get picked back up.** The prompt queue has
  always ridden out a usage limit for sessions with something queued; a session
  that simply ran out mid-task had an empty queue, so nothing was watching it —
  it sat on its CLI's limit screen until a human came back, often hours after
  the window reopened. The drain pass now also walks the sessions whose activity
  is `limit` (a free read of the state snapshot — no probes when nothing has run
  out), waits the window out with the same meter/banner logic, and sends
  Esc + `continue` so the agent resumes its task. New setting
  `general.resume_on_usage_reset` (Settings → General, default on).

  Two notification rules go with it, both default-on and mutable like the rest:
  **"A session runs out of usage"** and **"Usage comes back after running out"**.
  The second rides on a new `session.usage_restored` event, emitted once per
  reopening by that watcher — so it cannot fire for a window that merely rolled
  over while nothing was blocked, and several sessions unblocking together still
  make one notification.

## [0.1.6] - 2026-07-30

### Added

- **Optional ntfy push, so notifications reach your phone.** Until now the only
  notification channel was the browser's `Notification` popup — which needs a
  MindFlock tab open on a secure origin, exactly the situation you're not in when
  you'd most like to know that a session is waiting on you. Settings →
  Notifications gains a **Phone push (ntfy)** section: give it a topic
  (**Generate** offers a random one), scan the QR into the free
  [ntfy](https://ntfy.sh) app, and the **server** publishes matching events to
  it — no tab, no browser, no MindFlock window required. **Send a test**
  confirms the round trip and the row afterwards reports the last push or why it
  failed. Off until you turn it on, and pointable at your own ntfy instance
  (**Server**) with a token for a protected topic.

  The existing per-rule switches are now labelled as governing *both* channels —
  one "what notifies me" list, with channels deciding only where an alert lands.
  Per-rule ntfy priority means the actionable rules (needs-input, budget
  exceeded, pre-commit failed) buzz at priority 4 while the ambient opt-ins
  (idle, pre-commit running) arrive quietly at 2.

  New endpoints `GET|POST /api/notify/ntfy` and `POST /api/notify/ntfy/test`
  (see [docs/web-api.md](docs/web-api.md)); new settings
  `notifications.ntfy_enabled` / `_server` / `_topic` / `_token` / `_click_url`,
  resolved through env → `settings.json` → defaults so a headless box can just
  export `MINDFLOCK_NTFY_TOPIC` (an env topic is an implicit opt-in — there is no
  Settings screen there to flip a switch in).

  Care taken with the parts that could leak: the token is masked on read and
  kept on an empty write like every other secret, **and** is dropped when the
  server URL is retargeted at a different host without a fresh token, so one
  server's credential is never handed to another. A `token=` query parameter in
  the optional tap-to-open URL is stripped, because that URL is stored on the
  ntfy server. Nothing logs the topic name (`mindflock.log` is served back out
  over `GET /api/logs`, and on the public server the topic *is* the credential —
  hence the random default and the on-screen warning while pointed at
  `ntfy.sh`). Pushes are capped at 60/hour per process so a flapping session
  can't burn a quota, and delivery is best-effort throughout: a failed push is
  recorded for the settings screen and never touches the event that triggered it.

## [0.1.5] - 2026-07-30

### Changed

- **SSH remotes work, and the GitHub CLI is genuinely optional.** `gh` was
  declared optional in 0.1.1, but the code and the docs had not caught up: the
  engine's push ran `gh repo sync` with `git push` only as a fallback, the
  make-PR and merge endpoints refused with "GitHub CLI (gh) is not installed",
  and the README listed `gh` above the Optional row while doctor, CONTRIBUTING
  and the installer each said something different. A contributor whose git
  config uses SSH could not push at all. Now: **pushing is always plain
  `git push -u origin <branch>` over whatever remote your repo already has** —
  SSH or HTTPS, used verbatim, with your own git credentials, and MindFlock
  never rewrites a remote URL (so `url.<base>.insteadOf` still applies). Only
  **Make PR** and **Merge** need to reach the GitHub API, and each now resolves
  in three tiers: `gh` when it is installed *and* authenticated, then the GitHub
  REST API with a resolved token, then a prefilled compare/PR URL handed to your
  browser — `POST /api/instances/{title}/make-pr` returns `200 {ok: false,
  compare_url}` rather than a 400, and no response is ever just "gh is not
  installed". When a credential is genuinely needed the app prints one sentence:
  *add a GitHub token in Settings → PR review, or install the GitHub CLI*.
  Doctor's missing-`gh` line now reads
  `not found (optional — only PR create/merge and PR review need it; pushing uses plain git)`
  instead of "push/PR steps will fail"; `GET /api/config` gains
  `caps.github` (true when either credential exists). Remote URLs of every
  spelling — `https://`, `ssh://`, `ssh://host:22/…`, scp-style
  `git@host:owner/repo.git`, `git://`, and local paths — go through one parser
  (`backend/session/git/remote_url.py`), and a new `[repository].git_transport`
  setting (`auto` | `ssh` | `https`, default `auto`) picks the form used when
  MindFlock has to *build* a clone URL from an `owner/repo` slug: `auto` matches
  the transport of your own `[repository].url` for that repo, and an explicit
  value always wins. CI's cold-install job no longer installs `gh`, so a
  gh-forcing regression now fails the build instead of shipping.
- **The pitch, everywhere: MindFlock turns your ticket queue into a queue of
  pull requests.** The README, the website and the package description used to
  lead with parallel agent supervision — a crowded category — and buried ticket
  ingestion in bullet six. They now lead with the thing nothing else does: work
  assigned to you in Jira, Linear, GitHub Issues, Shortcut or Asana becomes an
  isolated session with nothing typed, and you review the diff and drive it
  home. Worktree isolation, tmux and the grid are described as *how* it works.
  The README also states plainly what is **not** automatic (no commit, push, PR
  or merge without your click; no writes to your tracker; polling, not
  webhooks).
- **The evidence is now visual, on both surfaces.** The README and the website's
  numbers section lead with the result — 6.3× more reviewed source per half-hour at
  the keyboard — instead of with the flat metric that makes the *method* interesting,
  and both now carry the charts: a 24-month trend showing the ticket rate holding
  while diff size and test coverage climb, and a second showing that the average day
  never changed while the ceiling on work in flight went from 16 branches to 31. That
  second chart is the clearest argument for the app rather than for agents in general,
  and it was previously nowhere. *(Corrected in [Unreleased]: the per-PR diff used
  the target tip, not the merge-base; the flock era is 3.2× and peaks at 15
  branches.)*
- **The first published productivity figures, measured properly.** An earlier
  draft leaned on volume counts, which turned out to prove nothing: pull requests
  per month actually went *down*, and Shortcut's start→done clock got *longer*
  (it measures review, QA and deploy queues that no coding tool touches). Three
  eras of one repository — before agents, one agent at a time, and a flock —
  recomputed from the git graph and the Shortcut API instead: the ticket rate
  barely moved (43 → 55/month) while the median ticket went from **114 source
  lines across 4 files to 979 across 13**, pull requests touching tests went from
  **5% to 88%**, peak branches in flight went from 16 to 31, and reviewed source
  per half-hour-with-a-commit went up **6.3×**. Source files only (lockfiles,
  generated files, images and DB dumps excluded — under 1% of recent lines),
  medians not means, because a single 1.6 M-line bulk import would otherwise
  dominate every average. The method is documented in the README so the figures
  can be re-derived. *(Corrected in [Unreleased]: these figures diffed each PR
  against the target tip, not the merge-base.)*
- **Ticket sessions land in the app by default.** `[mindflock].enabled` now
  defaults to `true`, and is exposed in Settings → Advanced instead of being
  file-only. Previously a fresh install that connected a tracker got detached
  tmux sessions and OS terminal tabs — no stage badge, no guided git bar — until
  it found an undocumented config flag. The engine bridge is in-process (it does
  not need a running server, and behaves the same headless); if it is ever
  unimportable the pipeline falls back to the standalone path with a warning
  naming what was lost.
- **Both ways in are stated as first-class.** Leading with ingestion is right —
  nothing else does it — but the README now says plainly that MindFlock is also a
  parallel-agent workspace you drive by hand (`+ New`, or `mindflock new`), that a
  tracker is a source of sessions rather than a requirement for them, and that a
  hand-started session runs whichever agent CLI you point it at. The website gets
  a section of its own for it.
- **The Ticket Ingestion bar is visible out of the box** (`DEFAULT_VISIBLE_BARS`),
  so the flagship feature is no longer hidden behind ⚙ Customize. The first-run
  footer hint now points at the bars that are still hidden.
- **The demo shows the pipeline, not the dashboard.** `docs/demo.gif` and the
  site's `demo.mp4` are re-cut from a new `pipeline` scene that opens on the
  ticket queue — a Jira issue assigned to you, then that issue becoming a
  worktree and a seeded agent with nothing typed — before it ever shows the
  grid, and then follows one session through diff → commit → push → PR → merge.
  Every session in it is titled by a tracker slug on a `feature/<slug>/<name>`
  branch, because that is what the pipeline actually produces.

### Fixed

- **Provisioned sessions pushed into your own laptop instead of the forge.**
  Provisioning clones from the repo you picked because a local clone is fast and
  works offline — but that left the workspace's `origin` pointing at a directory
  on your machine. `git push origin <branch>` then *succeeded* into your own
  checkout: the stage chip flipped to `pushed`, `git ls-remote` confirmed the
  branch, and yet nothing ever reached GitHub, so **Make PR** failed against a
  remote that is not a GitHub repo. The clone source and the push target are now
  separate: MindFlock still clones from the local path, then re-points `origin`
  at that repo's own forge URL (copied verbatim — an SSH remote stays SSH). A
  base clone created before this fix is healed on its next use rather than
  needing a manual reset — worktree *and* clone strategies, the latter on
  resume — and a repo with no upstream at all is left exactly as it was, so
  purely local work still provisions offline.

  Only the push destination changes. What a session's base branch *tracks* is
  deliberately untouched: the workspace keeps a `mindflock-source` remote
  pointing at your checkout and still refreshes from it, so committed-but-
  unpushed work reaches every session, not just the first one. Two smaller
  consequences: local clone sources are no longer cloned `--filter=blob:none`
  (a blobless clone defers objects to whatever `origin` points at, which would
  have made them network-only; cloning a local path in full costs nothing since
  git hardlinks the object store), and any leftover partial-clone config from a
  pre-fix base clone is cleared during healing for the same reason. A failed
  refresh fetch no longer resets the base to a stale tracking ref, which could
  freeze it at its first snapshot forever.
- **Jira acceptance criteria were being mined from the wrong bullets.** ADF
  headings were flattened without their `#` markers, so no Jira issue ever
  matched the `## Acceptance Criteria` section the miner looks for — every
  top-level bullet in the description was handed to the agent as a criterion
  instead, and an AC section written as prose yielded none at all (routing the
  ticket to clarification). Headings now keep their level.
- **Jira and Linear reached parity in the Assigned-tickets panel.** Both now
  implement `search_assigned_all()`, so the panel lists work you are about to
  move *into* an ingest state rather than only what already matches; both
  populate `Ticket.state`, so their tickets stop collecting in the `No state`
  bucket; and both emit a state `type`, so Done/Canceled states park correctly.
  (GitHub Issues and Asana expose no comparable state model — unchanged.)
- **String ticket ids no longer break the pipeline's logs.** Jira (`PROJ-42`),
  Linear (`ENG-9`) and Asana ids were formatted with `%d`, so every affected log
  line raised inside logging and was dropped — the provisioning narrative simply
  went missing for three of the five trackers.
- **Claims that were not true, on both surfaces.** Checking every sentence of the
  new copy against the code turned up several the old copy had been making for a
  while: that Gemini ships as a provider (Antigravity replaced that CLI; the real
  bundled set is Claude Code, Codex, Antigravity, aider, OpenCode, Cline, Goose);
  that the Windows installer runs the WSL2 setup for you (it probes for `wsl.exe`
  and tells you what to run); that the 15-minute grace period applies to reviews
  (it is on the pull request's own age, and tracker tickets have no age gate);
  that "every unresolved comment" reaches the review prompt (only unresolved
  *inline* review comments do — outdated threads and top-level PR conversation are
  skipped); and that dependencies are installed for any repo (auto-detected for
  Python/uv; other stacks declare `setup_commands`). All corrected, and the docs
  now say plainly that sessions the pipeline *provisions* launch Claude Code —
  any agent CLI drives sessions you start yourself.
- **Website:** a dead script block threw a `TypeError` on every page load and
  33% of the stylesheet was orphaned markup from a mock the video replaced; both
  are gone. The social card no longer bakes in `mindflock.ai/install` (which
  404s), the video poster is a real frame from the demo instead of that card, and
  the download note no longer claims the builds are unsigned (the macOS build is
  self-signed) or gives the Control-click → Open workaround that macOS Sequoia
  removed. `privacy.html` no longer claims the site makes no third-party
  requests or that the app never contacts GitHub — both were contradicted by the
  version check.

## [0.1.4] - 2026-07-29

### Added

- **Rename a session from the sidebar without a dialog.** Clicking the row that
  is *already* selected turns its name into an input with the text
  pre-selected — renaming no longer means finding "Rename…" in the row's
  actions menu (which still works, as does the command palette). The edit is
  held for the double-click window and cancelled by one, so double-click still
  opens the IDE and never flashes an editor. Enter or clicking away commits,
  Escape cancels, and typing the real title back clears the alias.

- **Ticket / PR / issue sessions read as what they are.** Those sessions are
  titled by their machine slug — `sc-12345`, `pr-app-42` — which says nothing
  about the work. The feature name is already in the branch, so the sidebar now
  shows `(tix) add-dark-mode/sc-12345`, `(pr) login-crash/app-42`,
  `(iss) cant-open/app-77`, with the full name, the real session title and the
  branch on hover. Hand-made session names are untouched, and the title itself
  is unchanged — every API path, tmux name and workspace dir is still keyed by
  it.

- **macOS windows use the OS's own controls.** The top bar drew its own
  – □ ✕ top-*right* on every platform, which is the Windows arrangement; on a
  Mac the red/yellow/green buttons belong top-left. The window now keeps the
  real traffic lights there (`titleBarStyle: 'hidden'`), draws none of its own,
  and the bar mirrors to match — the logo, theme toggle and notification bell
  move to the right, where a Mac has nothing else. The sidebar toggle stays
  left, pointing at the sidebar it controls. Every other platform is unchanged,
  as is a browser tab on macOS. The layout follows a shell *capability* flag
  rather than the platform, so an engine updated ahead of the desktop app keeps
  the layout the installed app actually draws instead of stacking its cluster
  on top of that app's own buttons.

### Fixed

- **A force-started PR review / issue / ticket showed nothing in the sidebar
  for as long as it took to clone.** The request was accepted and then spent
  tens of seconds provisioning before it could register a session, so the
  sidebar stayed empty and the start looked like it had failed. Every accepted
  start is now recorded on arrival — before the upstream lookup, not after it —
  and appears immediately as a provisioning row. It also greens the Ticket
  Ingestion / PR Review / Issue Handling dots: those read the *pipeline's*
  activity beacon, which knows nothing about work started from the UI, so a
  forced ticket used to provision for minutes with the light showing idle.
  Their status poll now matches the sessions poll (4s), since the green window
  can be a single provisioning.

- **A mystery `/opt/homebrew/bin/claude` entry above the agents in the New
  Session dialog** (macOS/Homebrew, and any first run where the CLI was found
  on `PATH`). Detection resolves the binary by shelling out to `which`, so it
  reports an absolute path, and that was stored verbatim as the default
  program; the dialog lists any program it doesn't recognise as an extra
  option, which is right for a custom agent and wrong for a path that *is*
  Claude. A resolved path to a known CLI is now folded back to the provider
  name — both when written and when served, so an existing config is fixed
  without editing it — while a genuinely custom program is left exactly as it
  is, because for those the string is the launch command.

- **No plan-usage percentage on macOS — only the reset countdown.** The live
  reader looked for the Claude OAuth token in
  `~/.claude/.credentials.json` only, but on macOS Claude Code keeps those
  credentials in the login Keychain. The token was never found, live usage was
  permanently dark, and the fallback estimate reports a reset time but no
  percentage unless a window budget is configured. The Keychain is now the
  fallback source (macOS only, timeout-bounded, and any failure means "no live
  data" exactly as before — expect a one-time Keychain permission prompt).
  Separately, a live reading that carried a reset time but *no* utilization was
  taken verbatim and blanked a percentage the estimate could still supply; it
  now falls back and says the number is an estimate.

## [0.1.3] - 2026-07-28

### Fixed

- **Settings → System logs: clicking the log path did nothing on Windows.**
  When the engine runs inside WSL while the desktop app runs on Windows, the
  path it reports (`/tmp/mindflock.log`) is a Linux path Explorer can't reach.
  `showItemInFolder` failed silently there (nothing opened, no error), so the
  click had no effect at all. The shell now only claims success when the file
  is actually reachable from the machine the app is on, and otherwise the UI
  falls back to copying the path to the clipboard.
- **Update toast was confusing when only the desktop app was behind.** The
  wordmark shows the *engine* version, which updates on its own, so a user
  whose engine already read the latest version saw "MindFlock X is available"
  and thought it was nagging about the version they were already running. The
  toast now spells out that it's the *desktop app* that's behind and which
  version it's on.

## [0.1.2] - 2026-07-28

## [0.1.1] - 2026-07-28

### Added

- **`mindflock uninstall`** — undoes what MindFlock wrote *outside* its own
  venv, which `uv tool uninstall mindflock` leaves entirely behind. Two of
  those leftovers were actively harmful: session worktrees under
  `~/.mindflock/worktrees` are live git worktrees **registered inside the
  user's repositories** (deleting the directory strands both the worktree and
  its branch, leaving `git worktree list` pointing at nothing), and the
  activity hooks merged into a repo's `.claude/settings.local.json` /
  `.codex/hooks.json` are self-contained inline `python3` with no dependency
  on the `mindflock` binary — so they kept firing after the engine was gone
  and **re-created `~/.mindflock-assistant` after the user deleted it**. The
  command removes worktrees through git (`worktree remove` → `branch -D` →
  `worktree prune`), strips only MindFlock-tagged hook entries, deletes the
  `.mindflock_*` scratch files and their `.git/info/exclude` lines, and sweeps
  orphaned worktree directories. `--dry-run` previews, `--purge` additionally
  deletes `~/.mindflock` + `~/.mindflock-assistant`, `--keep-worktrees` limits
  it to hooks/scratch. It refuses to run while a server is up, never deletes a
  user directory, never touches a worktree outside `~/.mindflock/worktrees`,
  never removes a user's own hooks or a pre-existing branch, and *prints*
  rather than runs the final `uv tool uninstall` (it executes from the venv
  that command deletes).

- **Engine/app version drift detection** — the desktop shell pins the engine
  to its own version at install time but only ran that install when the engine
  was **absent**, so updating the app alone left the old engine running
  indefinitely; `curl install.sh | sh` (which defaults to `main`) could
  likewise push the engine *ahead* of the app, which can trip the `state.json`
  downgrade path. Nothing checked either direction. The engine now reports its
  version in `GET /api/doctor`, the shell compares it on every successful app
  load, and a mismatch raises a toast that reinstalls the engine at the app's
  version with live installer output — over HTTP, so one code path covers
  macOS, Linux and Windows/WSL. Both toasts now share a stacking container so
  a release notice and a drift notice can't overlap.

- **Visible downgrade notice** — when a `state.json` written by a newer
  MindFlock is refused, `LoadState` preserves it as `state.json.newer-<ts>`
  and starts empty. That's non-destructive but looks exactly like data loss,
  and it was only ever reported to a log. The event is now recorded and
  surfaced two ways: a `state-schema` doctor check (`warn`, so it never makes
  `doctor` exit 1 — the installer runs it) and a UI banner naming the
  preserved file and how to recover it, dismissible via
  `POST /api/doctor/ack-state-notice`.

- **In-app update notifications** — the desktop app checks GitHub Releases
  shortly after launch and every 6 hours, and when a newer version exists it
  shows a small toast in the bottom-right with **Update** (opens the release
  page), **Later** (reappears on the next check/launch), and **Skip this
  version** (persisted, stops the nudges for that version). Entirely
  best-effort: any offline / rate-limited / 404 (private repo, no releases)
  response is swallowed, so a prompt only ever appears when a release is
  actually reachable. Override the source repo with `MINDFLOCK_UPDATE_REPO`.

- **One-click engine install on first launch** — the desktop app no longer
  asks anyone to paste a `curl` command. When the offline page finds the
  engine missing it offers an **Install the engine** button, runs `install.sh`,
  and streams the transcript into the window; the app connects on its own when
  it finishes, and a failure keeps the log, offers **Try again**, and falls
  back to showing the manual command. This closes the gap on macOS and Linux,
  where a `.dmg` (drag-copy, no post-install hook) and an AppImage (never
  "installed") have nowhere for the Windows NSIS hook's equivalent to run.
  The script is **bundled into the app** via `extraResources` rather than
  fetched at runtime, so it can't 404 or drift from the build, and the engine
  is pinned to the app's own version tag.
- macOS first launch detects missing **Xcode Command Line Tools** (which
  provide `git`) and opens Apple's installer, instead of failing several
  minutes later inside uv with an unrelated-looking git error. `install.sh`
  does the same check for terminal installs — `command -v git` had been
  passing on Macs where `/usr/bin/git` is only the stub that pops that dialog.

- **Settings → Advanced → Restart server & UI** — re-execs the server process,
  waits for it to answer again, then reloads the window so both halves come
  back fresh (the reload is deliberately *after* the wait; reloading into a
  dead port would land on the offline page). `POST /api/server/restart`
  already existed for the mobile serve-mode toggle; this exposes it on demand,
  for a config change that needs a fresh boot or a server that has gotten
  stuck. Nothing running is lost — sessions are tmux, ingestion is its own
  process.

### Changed

- **The GitHub CLI (`gh`) is now optional, not a requirement.** MindFlock runs
  fully without it — only the GitHub features (push/open PRs and the automated
  PR-review loop) need `gh`, and those simply stay off when it's absent.
  `mindflock doctor` now reports a missing `gh` as `info` ("optional") instead
  of a hard `fail`, so it no longer trips the "required dependency missing"
  exit, and the GitHub connection card shows a calm "off" state rather than an
  attention prompt.
- Settings → Advanced no longer suggests `Ubuntu` as the WSL distro: empty now
  means "your default distro", matching the app and the Windows installer.
- **The settings panels no longer reload from scratch every time you open
  them.** Assigned tickets, open PRs and open issues each fan out to a slow
  upstream (~3s for the ticket sources), and the dialog threw that data away
  on close, so every visit began with a spinner. The lists are now cached
  client-side and shown immediately while a refresh runs behind them, the
  server serves its cached copy rather than making the request wait on the
  sweep, and opening the dialog warms all three in the background. The Refresh
  button still forces a real sweep. For anyone calling the local API directly,
  `GET /api/tickets`, `/api/github/prs` and `/api/github/issues` now take
  `?fresh=1` (skip the cache, await a real sweep) and carry a `stale` boolean in
  the response body; a cached payload is served for up to 5 minutes past its
  20 s TTL, so those routes no longer 502 on an upstream blip once they have a
  list to show. See [docs/web-api.md](docs/web-api.md).

### Fixed

- The make-PR dialog's branch dropdown no longer opens by itself. The input is
  pre-filled with the remembered base branch and auto-focused, so on a repo
  with several branches sharing a name (`staging`, `staging-2`, …) the filtered
  list covered the buttons on every single PR. It now opens only when you type
  or press ↓.
- The frontend could not be built: `@vitejs/plugin-react` had been bumped to a
  major that imports `vite/internal` (vite 8 only) while the project pins
  vite 6, so `npm ci` failed to resolve and `vite build` crashed on config
  load. `vitest` was also missing from `devDependencies` even though the
  config and eight test files import it, which broke `npm run build`'s
  typecheck and left 118 frontend tests unrunnable.
- The offline page is no longer reloaded on every failed connection retry. A
  failed `loadURL` never commits, so the page was already the current one and
  reloading it just restarted its script — harmless flicker before, but it
  would have wiped a running install's transcript several times a minute.
- `install.sh` detected a usable terminal with `[ -r /dev/tty ]`, which passes
  even with no controlling terminal (`/dev/tty` is mode `crw-rw-rw-`), so the
  guided `mindflock doctor --fix` step failed its redirect and was swallowed
  by `|| true`. It now actually opens the device, and honours a new
  `MINDFLOCK_NONINTERACTIVE=1` override.

## [0.1.0] - 2026-07-27

First public release. MindFlock turns one repository into a fleet of parallel,
isolated AI coding sessions — each a git worktree plus a tmux session running a
coding agent, supervised from one desktop app.

### Added

- **Session engine** — instance lifecycle (start / pause / resume / kill), git
  worktree management, tmux/PTY plumbing, and state persisted in
  `~/.mindflock/`. In-place (workspace) sessions measure their stage and diff
  stats against the repo's live default branch.
- **`mindflock` CLI** — `serve`, `doctor` (with interactive `--fix`), and the
  thin-client session commands `new`, `ls`, `attach`, `rm`, `open`, `events`
  against a running server.
- **Desktop app (Electron)** — the one supported client: a frameless window
  with a draggable terminal grid, Agent / Terminal / Diff tabs per session,
  workflow-stage badges, and guided next-step buttons. It finds and
  auto-starts the server by itself (on Windows, inside WSL2 via `wsl.exe`).
- **Guided git workflow** — one-click commit → push → PR → merge driven by the
  `gh` CLI, plus "needs rebase" awareness (`↓N` on the stage pill when the
  branch is behind its base), an "Update from `<base>`" action that runs
  visibly in the session shell so conflicts stay resolvable, and a toolbar
  "⟳ Update all (N)".
- **Phone UI** — `mindflock serve tailscale` prints a QR code; the mobile UI
  at `/m` carries the same guided git action bar, gated by an access token.
- **Ticket ingestion** — polls Shortcut for assigned stories and GitHub for
  reviewed PRs, provisions a workspace, and launches a seeded agent session
  per story / per PR.
- **Provider framework** — Claude Code built in, with Codex, Antigravity,
  OpenCode, Cline, Goose and Aider bundled; add any coding-agent CLI via a
  TOML file. Shared hooks-based activity detection (working / idle /
  needs-input), model pricing, and rolling token/cost history.
- **Wedged-session watchdog** — a session that looks idle but has been sitting
  on unfinished work (uncommitted diff or unpushed commits) for 20+ minutes
  surfaces in the attention bell as "possibly stuck".
- **Extension points** — shell hooks on every session event, a
  `WS /api/events` stream, and in-process Python + ES-module addons.
- **Installers** — `install.sh` for the server/CLI (Linux, macOS, WSL2), and
  per-OS desktop builds attached to every tagged release: an NSIS `.exe` for
  Windows (which also bootstraps the CLI inside WSL), a universal `.dmg` for
  macOS, and an `AppImage` for Linux.

### Security

- The server binds `127.0.0.1` by default. Phone/tailnet access is an explicit
  opt-in via `mindflock serve tailscale`, which auto-enables the access-token
  gate.
- Browser-attack guards enforced even when the token gate is off: requests
  from a foreign `Origin` are refused (HTTP 403 / WS close 4403 — WebSocket
  handshakes ignore CORS, so this closes the cross-site terminal-hijack
  vector), and in local mode non-loopback `Host` headers are refused (DNS
  rebinding).
- The access token can be regenerated (Settings → Security → Regenerate,
  `POST /api/settings/auth-token/rotate`), invalidating every issued cookie,
  QR code, and paired device at once; the rotating browser stays signed in.
- The startup banner written to `mindflock.log` redacts the access token and
  omits the QR code (which encodes it) — `GET /api/logs` serves that file back
  out.
- `install.sh` pins the `uv` installer version and verifies its sha256 before
  running it, and resolves the requested branch/tag to a full commit SHA
  (printed) before installing.
- Threat model, hardening guidance, and the disclosure contact live in
  [SECURITY.md](SECURITY.md).

### Known limitations

- Desktop installers are **unsigned**: macOS Gatekeeper and Windows SmartScreen
  warn on first launch. The README lists the per-OS bypass.
- Native Windows is not a supported host for the engine (no tmux, no Unix
  PTYs) — WSL2 is required, and the Windows installer bootstraps it.

[Unreleased]: https://github.com/MindFlock/MindFlock/compare/v0.24.2...HEAD
[0.24.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.24.2
[0.24.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.24.1
[0.24.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.24.0
[0.23.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.23.1
[0.23.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.23.0
[0.22.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.22.1
[0.22.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.22.0
[0.21.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.21.1
[0.21.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.21.0
[0.20.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.20.0
[0.19.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.19.0
[0.18.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.18.0
[0.17.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.17.4
[0.17.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.17.3
[0.17.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.17.2
[0.17.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.17.1
[0.17.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.17.0
[0.16.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.16.0
[0.15.7]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.7
[0.15.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.6
[0.15.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.6
[0.15.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.5
[0.15.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.5
[0.15.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.4
[0.15.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.4
[0.15.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.3
[0.15.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.2
[0.15.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.1
[0.15.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.15.0
[0.14.45]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.45
[0.14.44]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.44
[0.14.43]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.43
[0.14.42]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.42
[0.14.41]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.41
[0.14.40]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.40
[0.14.39]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.39
[0.14.38]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.38
[0.14.37]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.37
[0.14.36]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.36
[0.14.35]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.35
[0.14.34]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.34
[0.14.33]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.33
[0.14.32]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.32
[0.14.31]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.31
[0.14.30]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.30
[0.14.29]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.29
[0.14.28]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.28
[0.14.27]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.27
[0.14.26]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.26
[0.14.25]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.25
[0.14.24]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.24
[0.14.23]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.23
[0.14.22]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.22
[0.14.21]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.21
[0.14.20]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.20
[0.14.19]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.19
[0.14.18]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.18
[0.14.17]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.17
[0.14.16]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.16
[0.14.15]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.15
[0.14.14]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.14
[0.14.13]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.13
[0.14.12]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.12
[0.14.11]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.11
[0.14.10]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.10
[0.14.9]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.9
[0.14.8]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.8
[0.14.7]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.7
[0.14.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.6
[0.14.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.5
[0.14.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.4
[0.14.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.3
[0.14.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.2
[0.14.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.1
[0.14.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.14.0
[0.13.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.13.1
[0.13.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.13.0
[0.12.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.12.3
[0.12.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.12.2
[0.12.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.12.1
[0.12.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.12.0
[0.11.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.11.0
[0.10.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.6
[0.10.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.5
[0.10.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.4
[0.10.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.3
[0.10.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.2
[0.10.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.1
[0.10.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.10.0
[0.9.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.6
[0.9.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.5
[0.9.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.4
[0.9.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.3
[0.9.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.2
[0.9.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.1
[0.9.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.9.0
[0.8.7]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.7
[0.8.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.6
[0.8.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.5
[0.8.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.4
[0.8.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.3
[0.8.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.2
[0.8.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.1
[0.8.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.8.0
[0.7.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.7.5
[0.7.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.7.4
[0.7.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.7.3
[0.7.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.7.2
[0.7.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.7.1
[0.7.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.7.0
[0.6.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.6.1
[0.6.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.6.0
[0.5.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.5.0
[0.4.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.4.0
[0.3.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.3.2
[0.3.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.3.1
[0.3.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.3.0
[0.2.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.2.1
[0.2.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.2.0
[0.1.17]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.17
[0.1.16]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.16
[0.1.15]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.15
[0.1.14]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.14
[0.1.13]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.13
[0.1.12]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.12
[0.1.11]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.11
[0.1.10]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.10
[0.1.9]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.9
[0.1.8]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.8
[0.1.7]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.7
[0.1.6]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.6
[0.1.5]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.5
[0.1.4]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.4
[0.1.3]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.3
[0.1.2]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.2
[0.1.1]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.1
[0.1.0]: https://github.com/MindFlock/MindFlock/releases/tag/v0.1.0
