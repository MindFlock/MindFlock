# Your first session, in about ten minutes

One agent, one change, from install to a commit you made. You need a git
repository you can push to and an account for one agent CLI (Claude Code is
the default). The desktop app does the same steps with buttons; this page
uses the terminal so every step has an exact command and an exact thing to
look for.

Prefer the app? Download it from the [README](../README.md), click **Set up
MindFlock**, sign in to your agent, pick a folder, and continue at
[step 4](#4-start-a-session).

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

(Your ticks will differ. Nothing is wrong yet; step 2 fixes the ✗ rows.)

## 2. Set up the tools, the sign-in and the folder (about three minutes)

```bash
cd ~/code/your-repo        # the repository you want the agent to work in
mindflock init
```

`init` offers to install whatever is missing (git, tmux, your agent) in one
go, runs your agent's own sign-in, and remembers this folder.

**What you should see:** the same three steps, now all ✓, under **You're
set.** If something still shows ✗, `mindflock doctor` says what and
`mindflock doctor --fix` installs it.

## 3. Start MindFlock

```bash
mindflock serve
```

**What you should see:** a boxed line *Open http://127.0.0.1:8765 in your
browser*. It listens on this computer only (`127.0.0.1`). Leave it running
and open that address; the browser shows MindFlock's setup checklist the
first time.

## 4. Start a session

In the browser click **+ New**, keep the folder, pick your agent, type a small
task, and start it. Or, from a second terminal in the same folder:

```bash
mindflock new . -p "add a short Usage section to the README"
```

**What you should see:** `new` waits up to about 15 seconds and prints
`ready (status: …)`. In the browser the session appears in the sidebar and
its pane shows the agent's live terminal, working on its own branch in a new
git worktree. Your own checkout is not touched.

## 5. Watch it

```bash
mindflock ls
```

**What you should see:** one row with the columns `NAME STATE SINCE NEEDS`,
then a line that counts what needs you. `STATE` moves between `working` and
`idle` as the agent works, and says `asks` when it waits on your answer
(`NEEDS` then says what it asks).

To be inside the agent's terminal from your own shell:

```bash
mindflock attach <title>   # any unambiguous prefix of the title works
```

Detach with tmux's `Ctrl-b d`; the agent keeps running. (On native Windows
there is no tmux: watch it in the app.)

If the agent asks you something, the session's chip says **Question** and the
🔔 bell lists it under **Needs you**. Answer in its terminal.

## 6. Read the diff

When the agent is idle, open the session's **Diff** tab. Read the change the
way you would read a colleague's pull request.

Want something different? Type into the agent's terminal, or send a message
it receives when idle:

```bash
mindflock msg <title> "keep the section under ten lines"
```

## 7. Commit (and, if you like, push and open a PR)

The pane shows one next-step button at a time:

1. **Commit…** asks for a message and runs `git commit` in the session's
   Terminal tab, so you see your pre-commit hooks run.
2. **Push** runs plain `git push` over the remote your repo already has (SSH
   or HTTPS).
3. **Open PR** uses `gh` when it is signed in, else a GitHub token, else opens
   a prefilled compare page in your browser.

**What you should see:** the stage chip moves *Agent → Committed → Pushed → PR
open*. Nothing is pushed or opened until you press the button.

## 8. Clean up

```bash
mindflock close <title> --yes    # stop the agent; keep the worktree and branch (Recently closed)
mindflock delete <title>         # or: delete the worktree AND the branch (asks y/N; unpushed work is lost)
```

**What you should see:** `closed session <title> (worktree and branch kept;
see Recently closed)`, or the delete question first.

## Next

- **Let your tracker start sessions:** in the app, **Incoming work (formerly Intake) → Tickets**
  (Alt+I) → **+ Add ticketing source**, then switch on **Automated ingestion**.
  Tickets assigned to you arrive within about 20 seconds as sessions like
  this one ([usage.md](reference/usage.md#next-let-your-tracker-start-sessions)).
- **Your phone:** `mindflock serve tailscale` prints a QR code for the phone
  page at `/m` on your tailnet ([web-ui.md](web-ui.md#mobile-ui-m)).
- **More at once:** start a second session beside the first; each has its own
  worktree. Then try a route that carries the work further by itself
  ([flights.md](flights.md)).
- **Something wrong?** `mindflock doctor`, then
  [TROUBLESHOOTING.md](../TROUBLESHOOTING.md).
