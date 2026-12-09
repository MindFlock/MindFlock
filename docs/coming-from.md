# Coming from Conductor, Claude Squad or Orca

All four tools start from the same idea: one task gets its own git worktree on
its own branch, with an agent working in it. So moving to MindFlock is mostly
a matter of names, plus three things MindFlock adds: tickets assigned to you
start sessions by themselves, a **route** carries each piece of work toward
merge, and agents can talk to each other.

Facts about the other tools come from their own docs and READMEs, read
2026-12-09; they change often. A "—" means we found nothing for it in that
tool's docs, not that it cannot be done. If something here is out of date,
please [open an issue](https://github.com/MindFlock/MindFlock/issues).

## How the concepts map

| You know it as… | Conductor | Claude Squad | Orca | In MindFlock |
|---|---|---|---|---|
| one task | workspace (a worktree and branch) | session/instance (tmux + worktree) | worktree | **session**: a git worktree + an agent CLI in tmux (ConPTY on native Windows) |
| start one | new workspace | `n`, or `N` with a prompt | new worktree | **+ New**, or `mindflock new [folder] -p "…"` |
| pick the agent | in the app | `-p "codex"`, `profiles` in `~/.claude-squad/config.json` | agent picker | the agent picker in New, `--program`; any other CLI is a [TOML file](providers.md#adding-a-cli-with-a-toml-file--no-python) |
| setup script | Settings → Scripts → setup | — | `scripts.setup` in `orca.yaml` | `setup_commands` in a committed `.mindflock.toml`, or your own per-repo recipe in settings ([below](#setup-scripts-ports-and-variables)) |
| copy `.env` in | in the setup script | — | `.worktreeinclude` | `copy_untracked = [".env"]` |
| run / dev server | Run button, `CONDUCTOR_PORT` (10 ports) | — | Quick Commands | `$PORT` from a 10-port block per session, and **Open preview ↗** in the sidebar |
| check after each change | — | — | — | `check_command`, run after each commit; until it passes, Push asks before going ahead |
| look inside | the workspace view | attach (`↵`/`o`), detach `ctrl-q` | terminal tabs | click the session (its live terminal), or `mindflock attach <title>` (detach `Ctrl-b d`) |
| review | diff view | `tab` to the diff | diff viewer | the session's **Diff** tab |
| ship | commit, PR and checks in the app | `s` commits and pushes the branch | commit & push, PR | **Commit… → Push → Open PR → Merge**, one click each; or let a route do it (**Goes as far as**) |
| pause | — | `c` commits and pauses, `r` resumes | — | **Pause** / `mindflock pause`, `resume`; **Sleep** frees memory, opening it wakes it |
| put it away | archive (an archive script runs first) | `D` deletes it | delete the worktree | **Close** keeps the worktree and branch (Recently closed, reopen later); **Delete** removes both. There is no archive script |
| auto-accept prompts | — | `-y` / `--autoyes` (experimental) | — | the agent's own flag as a launch flag (New → Launch flags, e.g. `--dangerously-skip-permissions`), shown with a warning |
| tickets | — | — | GitHub and Linear tasks; bots reached from Slack, Linear or GitHub need an Orca account | **Intake**: tickets assigned to you in Jira, Linear, GitHub Issues, Shortcut or Asana start sessions with nothing typed; no account |
| agents working together | — | — | orchestration | the [MindFlock MCP](mcp.md): read, message and spawn other sessions |
| from your phone | — | — | native iOS and Android apps | the phone page at `/m` in your phone's browser, over your tailnet (no app store app) |
| away from your laptop | Conductor Cloud | — | remote server, SSH hosts, cloud VMs | no MindFlock cloud; run MindFlock on another computer you own and send sessions there ([devices.md](devices.md)) |

What MindFlock does not have: a chat view of the agent (sessions are the
agent's own terminal), a built-in editor (`mindflock open <title>` opens your
IDE), or hosted machines.

## Open the worktrees you already have, in place

A worktree another tool made is an ordinary folder on a branch. MindFlock can
run a session directly in it: nothing is copied or moved, and uncommitted
changes stay where they are.

1. **Find the folder.** In your main checkout, `git worktree list` lists every
   worktree of the repository and its branch.
2. **Start a session in it.** In MindFlock, **+ New** → pick that folder
   (📁 Browse… or paste the path) → under **Works in** choose **This folder
   directly** → pick the agent → start.
3. **What you get.** The agent runs in that folder on whatever branch is
   checked out there. No new worktree and no new branch are made, and no setup
   runs (the folder is already set up). Diff, commit and push work as usual;
   the **Diff** tab counts from the commit the folder was on when the session
   started.

Things to know before you rely on it:

- In New, **Goes as far as** stays at *Agent only* with **This folder
  directly**: committing for you needs a worktree of MindFlock's own, so
  picking Commit or further switches Works in to **Separate worktree**. You
  can still press Commit… and Push yourself.
- MindFlock never deletes a folder it was opened in: closing or deleting the
  session leaves the folder and its branch alone (Delete says so in its
  toast).
- Two sessions may work in the same folder, but they edit the same files;
  New warns you when another session already works there directly.
- The *"idle with uncommitted changes"* reminder is off for these sessions,
  because the changes may be yours.
- From the API: `POST /api/instances` with `{"repo_path": "<folder>",
  "in_place": true}` ([web-api.md](web-api.md)). `mindflock new` has no flag
  for it yet.
- Before you tidy up in the old tool, check what its archive or delete does
  to the folder: if it removes the folder, it removes the one your MindFlock
  session is working in.

**Or continue the branch in a fresh MindFlock worktree.** Push the branch from
the old tool, close the old worktree, then in **+ New** pick the remote
branch (`origin/<branch>`) as **Base branch** and choose **Work on <branch>
itself**. MindFlock refuses this while the branch is still checked out in
another worktree of the same repository, and names the folder.

## Setup scripts, ports and variables

A setup step that ran in each new Conductor workspace (or Orca worktree) goes
in a `.mindflock.toml` at the repository root, committed so your team shares
it ([configuration.md](configuration.md)):

```toml
[workspace]
setup_commands = ["bun install"]      # run in every new worktree, in order
copy_untracked = [".env"]             # files copied from your main checkout first
check_command = "bun test"            # run after each commit; Push asks first until it passes
```

A step only you want, or one for a repository you don't control, goes in your
own settings instead (`repository.worktree_setup`, keyed by `owner/name` or
the checkout's path). Setup runs in the new worktree, in the background; a
failed setup holds the agent's queued prompts instead of losing them.

**The first time, you approve the commands.** `setup_commands` and
`check_command` from a repository's `.mindflock.toml` run only once you have
approved their exact text for that repository. Until then the worktree is
made, nothing of the repository's runs, the agent's queued prompts wait, and
the session pane shows the text with **Approve and run** / **Don't run**
(plus a To-do item). An approval is remembered, so switching branches never
asks again; a pull or an edit that changes the text asks again. Commands in
your own settings need no approval
([configuration.md](configuration.md#mindflocktoml--per-repo-workspace-config), "Trust").

**Variables.** `setup_commands` and `check_command` run in the new worktree
and see:

| Variable | Means | Conductor's name |
|---|---|---|
| `MINDFLOCK_ROOT_PATH` | your main checkout | `CONDUCTOR_ROOT_PATH` (also set) |
| `MINDFLOCK_WORKTREE_PATH` | the new worktree (also the current directory) | `CONDUCTOR_WORKSPACE_PATH` (also set) |
| `MINDFLOCK_WORKSPACE_NAME` | the worktree's folder name | `CONDUCTOR_WORKSPACE_NAME` (also set) |
| `PORT` | the first of this session's 10 ports | `CONDUCTOR_PORT` (**not** set: use `$PORT`) |
| `MINDFLOCK_PORT_BASE`, `MINDFLOCK_PORT_COUNT` | the port block's first port and size | — |
| `MINDFLOCK_AGENT_SERVER_PORT` | the MindFlock server's own port | — |

The `CONDUCTOR_*` names (and GhostX's `GHOSTX_ROOT_PATH`) carry the same
values as MindFlock's own, so a setup script written for Conductor or Orca
runs unchanged, except one that reads `CONDUCTOR_PORT`
([configuration.md](configuration.md)).

## Picking up a conversation

Agent conversations live with the agent CLI (for Claude Code, under
`~/.claude`), not with the tool that started it. A session MindFlock wakes
from sleep resumes its own conversation. To continue a conversation
another tool started, open the folder in place (above) and resume it with
your agent's own command (for Claude Code, `/resume`) in the session's
terminal.

Once your work runs in MindFlock sessions, session search (off by default:
`Ctrl+P`, type a search, **Search past sessions**) finds their Claude Code
and Codex conversations, live or recently closed, and **Hand off to a new
session** starts a fresh session with a prompt summarising one of them
([web-ui.md](web-ui.md#searching-past-sessions-and-handing-off)). It does not
search conversations another tool started.

## Next

- [Your first session](first-session.md), ten minutes start to finish.
- [Let your tracker start sessions](reference/usage.md#next-let-your-tracker-start-sessions).
- [Routes](flights.md): how far work goes by itself, and where it waits for you.
