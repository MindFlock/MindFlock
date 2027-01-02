# Your first session, in about ten minutes

This page takes one agent and one change from install to a commit you made.
You need a git repository you can push to and an account for one agent CLI
(Claude Code is the default). The desktop app does the same steps with
buttons. This page uses the terminal, so every step has an exact command and
an exact thing to look for.

Prefer the app? Download it from the [README](../README.md) and pick the
agent you have an account for. The app opens on Home. One line under the box
says where the agent will work and with which agent, or the one thing still
missing, with a button for it: install the agent, sign in, start a new
project, or save a new project's files as its first commit. Then type what
you want done and press Enter. Continue at [step 4](#4-watch-it).

## 1. Install (about two minutes)

Linux, macOS, or a WSL2 shell on Windows:

```bash
curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.sh | sh
```

Native Windows, in PowerShell (no admin rights):

```powershell
irm https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.ps1 | iex
```

**What you should see:** the commit it pinned, then the three steps to your
first agent, each with ✓ or ✗, ending on one line: `Next: run mindflock init`.

```
MindFlock is installed. Three steps to your first agent:
  ✓ 1. Install the tools      git, tmux, Claude Code
  ✗ 2. Sign in to your agent  run claude, sign in, then type /exit   ← you are here
  ✓ 3. Pick a project folder  /home/me/code/webapp
```

(Your ticks will differ. Nothing is wrong yet: the next step fixes the ✗
rows.)

## 2. Answer four questions (about three minutes)

```bash
cd ~/code/your-repo        # the repository you want the agent to work in
mindflock init
```

`init` asks four questions, one at a time:

1. **Who does the work?** Pick the agent you have an account for.
2. **How much should it ask you?** **asks before it acts** is the default.
   **doesn't ask** is faster, but the agent can then change anything in the
   project. Pick it only for code you trust.
3. **Which project?** The folder you are in is offered first. You can also
   type a path or a git URL to clone.
4. **What should it do first?** Type a task the way you would say it to a
   colleague, or pick one of the safe first tasks it lists ("Improve the
   README", for example).

Between questions 2 and 3, `init` offers to install anything missing (git,
tmux, your agent) and runs your agent's own sign-in.

**What you should see:** "Welcome to your flock" at the top. At the end, a
line saying which agent is working on which session, and a `mindflock attach
…` command to watch it. `init` starts MindFlock in the background if it isn't
running yet.

If something still shows ✗, `mindflock doctor` says what and
`mindflock doctor --fix` installs it.

## 3. Open MindFlock

If `init` started your session, MindFlock is already running: open
http://127.0.0.1:8765 in your browser. Otherwise start it:

```bash
mindflock serve
```

**What you should see:** a boxed line *Open http://127.0.0.1:8765 in your
browser*. MindFlock listens on this computer only (`127.0.0.1`). Open that
address.

Your session is in the sidebar on the left, and its tile shows the agent's
live terminal. The agent works on its own branch, in its own copy of the
project (a git worktree). Your own checkout is not touched.

Want a second session? Click **+ New** (Alt+N), type a task and press Enter.
From a terminal in the same folder:

```bash
mindflock new . -p "add a short Usage section to the README"
```

## 4. Watch it

```bash
mindflock ls
```

**What you should see:** one row per session with the columns `NAME STATE
SINCE NEEDS`, then a line that counts what needs you. `STATE` moves between
`working` and `idle` as the agent works. It says `asks` when the agent waits
for your answer, and `NEEDS` then says what it asks.

In the app, the line under the tile's head says what the agent is doing, in
one sentence. When it waits for you, the session also shows in **Needs you**
in the lower bar (Alt+J), as a card with two buttons. Each button says what
it will do. **Y** presses the main one and **N** the other one.

To be inside the agent's terminal from your own shell:

```bash
mindflock attach <name>   # any unambiguous start of the name works
```

Detach with tmux's `Ctrl-b d`. The agent keeps running. (On native Windows
there is no tmux: watch it in the app.)

## 5. Read the diff

When the agent is idle, open the tile's **Diff** tab. Read the change the way
you would read a colleague's pull request.

Want something different? Type into the agent's terminal, or send a message
that it receives when idle:

```bash
mindflock msg <name> "keep the section under ten lines"
```

From a terminal, `mindflock diff <name>` prints the same change.

## 6. Commit (and, if you like, push and open a PR)

In the tile, open ⋯ › **Git**:

1. **Commit…** asks for a message and runs `git commit` in the session's
   terminal, so you see your pre-commit hooks run.
2. **Push** runs plain `git push` over the remote your repo already has (SSH
   or HTTPS).
3. **Open pull request…** uses `gh` when it is signed in, else a GitHub token,
   else it opens a prefilled page in your browser.

The keys are Ctrl+K C, Ctrl+K P and Ctrl+K R.

If the agent reported its work as done, Needs you shows a card that says
**Review it**. Its main button says how far it will carry the work, for
example **Looks great: commit, push, open PR**, and it does exactly that.
You click it: Y never presses a button that sends work out of your computer.
**Not quite…** sends the work back with your note.

**What you should see:** nothing is committed, pushed or opened until you
click. The session's state goes to **Landed** once its pull request is
merged.

## 7. Clean up

```bash
mindflock close <name> --yes    # stop the agent; keep the worktree and branch (Recently closed)
mindflock delete <name>         # or: close it and put its folder in Left over (asks y/N)
mindflock reopen <name>         # either way: bring it all back, its agent included
```

**What you should see:** `closed session <name> (worktree and branch kept;
see Recently closed)`, or the delete question first.

Cleanup is one story, the same in the app, on the phone and here:

- **Close** stops a session. Its folder stays where it is, and the session waits in Recently closed.
- **Put away** moves a closed session's folder, whole, to Left over.
- **Delete** is Close and Put away in one. Its branch goes too when every commit on it is merged or pushed.
- **Reopen** (Recently closed) brings back the session, its folder and its agent. **Put back** (Left over) brings back only the folder.
- **Move to Trash** (Left over) is the only step that leaves MindFlock. **Remove from the list** (Recently closed) only forgets the row.
- **Disk cleanup** (Settings) puts folders away for you (Ask me or Off): a closed session's a day after the close (an agent's, 10 minutes), any other copy after the days you set.

## Next

- **Let your tracker start sessions:** in the app, **Incoming** (Alt+I) › **Arrived** ›
  **Tickets** › **+ Add source**. Pick Jira, Linear, Shortcut, Asana or a
  GitHub repository. Then open **Auto-start…** and switch on Tickets. Tickets
  assigned to you then arrive as sessions like this one
  ([usage.md](reference/usage.md#next-let-your-tracker-start-sessions)).
- **Let the work go further by itself:** put a session on a **route**, for
  example commit, push, open a PR, wait for the checks
  ([flights.md](flights.md)).
- **Your phone:** `mindflock serve tailscale` prints a QR code for the phone
  page at `/m` on your tailnet ([web-ui.md](web-ui.md#mobile-ui-m)).
- **More at once:** start a second session beside the first. Each has its own
  worktree.
- **Updating from 0.24?** Read [Moving to 1.0](moving-to-1.0.md).
- **Something wrong?** `mindflock doctor`, then
  [TROUBLESHOOTING.md](../TROUBLESHOOTING.md).
