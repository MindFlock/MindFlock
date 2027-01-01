# Session engine

Packages: `backend.session`, `backend.config`, `backend.cmd`, `backend.log`.

## Instance lifecycle (`session/instance.py`)

An `Instance` is one session: title, program, git workspace, tmux session, status.
(`session/preflight.py` checks the required binaries before a session launches.)

**Statuses** (defined in `session/storage.py`, serialized as ints, Go wire contract):
`Running(0)` — agent working · `Ready(1)` — waiting for input · `Loading(2)` —
starting up · `Paused(3)` — agent stopped; worktree and branch kept as they were.

**Creation options** (`InstanceOptions`): `title`, `path`, `program`, `branch` /
`new_branch` (explicit branch instead of `<branch_prefix><title>`), `prompt`
(seeds the agent on first launch), `launch_args` (see below), and three workspace
strategies:

| Strategy | Option | Workspace |
|---|---|---|
| Default | — | New git worktree + branch off HEAD, under `~/.mindflock/worktrees/` |
| Provisioned | `provisioned=True`, `workspace_strategy="worktree"\|"clone"` (+ optional `provision_repo=<local repo>`) | Fully provisioned workspace (below) |
| Adopt | `workspace_path=<dir>` | Adopts an already-provisioned directory (a PR review's fallback clone) |
| In place | `in_place=True` | Runs directly in `path` — no worktree, no branch; several sessions can share one working copy; never deleted on cleanup |
| General | `general=True` | No repo at all: a folder of its own, `~/.mindflock/general/<title>` (below) |

`auto_yes` is accepted but **forced off** (matching the Go engine).

**Lineage and fork point**:

- `parent` (title) and `spawned` (bool) become `Instance.Parent` /
  `Instance.Spawned`. They persist in `InstanceData` under the keys `parent`
  and `spawned`, which are written only when set, so older entries serialize
  byte-identically. `Spawned` is set once, at creation.
- `base_ref` cuts a default-strategy (new-branch) worktree from that
  commit-ish instead of HEAD.
- `base_branch`, given with `base_ref`, is recorded as `BaseBranch` instead
  of the inferred one. Without it, `BaseBranch` is `base_ref` when that is a
  local branch, else the repo's current branch. A **provisioned** session
  honors `base_branch` on its own: it becomes `BaseBranch` and the branch the
  workspace's diff base is resolved against (a PR review into `develop` on a
  repo whose base is `main`).
- `carry_ref`, given with `base_ref`, is a snapshot commit of another
  worktree's uncommitted changes (`git.snapshot_changes`, below). The first
  `Start` lays it over the new worktree right after creating it and before
  the agent launches (`git.apply_snapshot`); a failure fails the start, which
  removes the worktree. Not persisted. Branch session passes it.
- Both refs are read only by the first `Start` and are not persisted. With
  `base_ref`, a branch that already exists is refused rather than reused: the
  start fails, and the branch is marked pre-existing first, so the failed
  start's cleanup never deletes it. The web server checks for the branch
  before creating anything and answers 409, so this refusal is a backstop.

**Continuing a pushed branch** needs no new field: the web server's
`continue_branch` readies the local branch (created tracking `<remote>/x`, or
fast-forwarded) and creates the session with `branch: "x"` — the
existing-branch path (`NewGitWorktreeFromBranch`), so `Branch` and
`BaseBranch` are both `x`, `isExistingBranch` is set and the branch is never
deleted on cleanup. The "shared" flag lives in web metadata
(`core/shared_branch.py`), not in `InstanceData`.

The web server owns the rules around them (spawn limits, orphaning); see
[mcp.md](mcp.md#lineage-parents-workers-limits).

**Launch args** — `launch_args` are extra CLI flags interpolated (shell-quoted)
into the launch command on **every** (re)start, after the provider's own saved
`[launch] args` (see [providers.md](providers.md)). Semantics turn on `None` vs.
list: `launch_args=None` means "not specified", so `new_instance` fills it from
the global per-provider default (`coding_cli.default_launch_args`, resolved by
the session's provider name); an explicit list/tuple — even empty — is used
verbatim, so a default toggled off for one session is honored rather than
re-applied. The resolved flags are stored on the instance as `LaunchArgs`,
**persisted in `InstanceData` (`launch_args`)**, and replayed verbatim on every
relaunch/resume — the global default is looked up once at creation, not re-read
later. The stored list is de-duplicated by **flag group** (a `-`-prefixed token
with the non-flag tokens that follow it), keeping first-seen order: a group
repeated exactly appears once, while the same flag with a different value is
kept in both places, so `--model sonnet` plus `--model opus` stays two pairs
and the CLI's last-flag-wins rule applies. (De-duplicating single tokens used
to tear such pairs apart into `--model sonnet opus`.)

`Resume()` rebuilds the launch command each time (the provider's resume
form, from the persisted `LaunchArgs`, the profile and local-model overlays,
and the MindFlock-MCP attach flags), so a resume after a server restart keeps
them too. There is one known exception: a session paused by a build **up to
0.7.5** (its worktree was removed) and resumed after a server restart takes
the legacy path, which reruns whatever command the tmux session holds — none
is persisted, so it is the bare program, without its `LaunchArgs`, profile and
local-model args or MindFlock-MCP flags. A relaunch from the web UI keeps
them. The MindFlock-MCP flags (see [mcp.md](mcp.md)) are added in front of the
launch args at each launch, and are never stored in `LaunchArgs`.

**`Start(first_time_setup)`** — builds the worktree (strategy above), resolves the
launch command through the **provider framework** (`providers.resolve(program)`),
writes a launcher script for provisioned sessions, and starts tmux in the worktree.
The tmux `launch_command` is set separately from `program` so the human-readable
program name still drives trust-prompt and idle detection. On any failure the
partial worktree/tmux is torn down before the error propagates.

**Launch environment.** The tmux session's env is the server's plus
`ExtraEnv`: an auth profile's env, split by name — credentials into a 0600
`~/.mindflock/run/<tmux name>.env` file the launch string sources, settings
on the env itself (`backend/session/secret_env.py`, so no key ever shows in
`ps`) — and, while a GitHub sign-in is connected (a Settings token or
`$GH_TOKEN`/`$GITHUB_TOKEN`; see *GitHub credential* in
[configuration.md](configuration.md)), git's per-process config
(`GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_n`/`GIT_CONFIG_VALUE_n`) that makes
`mindflock git-credential` the one credential helper for https://github.com,
so the agent's own `git push` uses the sign-in with no keychain prompt and no
global git config. `GIT_CONFIG_KEY_<n>` is explicitly **not** a secret despite
its name: count, key and value must travel together, and a key routed to the
file while the others stayed on the env would break every later pane's git
(*missing config key*). Without a sign-in nothing is added and the launch is
byte-identical. The same overlay goes on provisioning's clone and fetch
(`provisioned._noninteractive_env`, beside `GIT_TERMINAL_PROMPT=0` and SSH
`BatchMode=yes`) and is exported by the wrapper of a session's shell tab
(`agent_sessions._ensure_shell_session`), so the push the Push button types
there uses it too. The helper command embeds the interpreter that launched
the session, so after moving or reinstalling MindFlock a running session
should be relaunched before its next push.

**`Pause()`** — stops the agent (kills its tmux session and PTY) and keeps the
worktree and branch **exactly as they are**: no commit, no removal. The status
becomes `Paused` (set before the kill, so a terminal socket reconnecting the
instant its tmux dies already sees it) and the branch name is copied to the
clipboard. (Until 0.7.5 a pause committed the dirty tree as `[mindflock]
update from '<title>' on <date> (paused)` under the user's identity and
removed the checkout.)

A pause **sticks**: nothing but `Resume()` starts the agent again. The web
server's relaunch-on-touch helper (`agent_sessions._ensure_agent_session`,
which every lazy relaunch goes through — the agent terminal socket, `/send`,
Send now, the queue drain, a wake, a revive) refuses a paused session whose
agent is not running with `session is paused — resume it first` instead of
launching it; `sleep.ensure_awake` never wakes one; `/send` and Send now
answer **409** `{paused: true}`; the agent terminal socket closes with
**4423** and the pane shows a Paused placeholder with ▶ Resume rather than
reconnecting. The **shell** tab keeps working: Pause stops only the agent.
(Until the worktree was kept, the socket's "workspace no longer exists" masked
this; with it kept, an open pane relaunched a just-paused agent within a
second while the row still read Paused.)

**`Resume()`** — relaunches the agent in the same worktree: reattaches the tmux
session if one is still alive, else starts a new one; a failed launch leaves
the worktree alone. **Legacy:** a session paused under the old scheme is
recognised by its missing worktree (the `(paused)` commit on the branch is the
other fingerprint, but a clean tree left none) and takes the old path — refuse
if the branch is checked out elsewhere, re-run `Setup()` (provisioned
workspaces are re-provisioned), then reattach or restart tmux, cleaning the
rebuilt worktree up again if the launch fails.

**`MoveWorkspace(dest)`** — moves the session's workspace folder to `dest`
and carries on there (no Go original; the web side is `POST
/api/instances/{title}/move`). In order: `CheckMoveDest` (absolute — a leading
`~` is expanded —, not inside the current workspace, nothing there yet, parent
folder exists, not in the peer-link folder; a refusal is a `MoveError` whose
`code` the route answers with) and `_git_layout` (a folder that is a
sub-folder of its repo is refused: moving it would carry tracked files out of
their repo); stop the agent the way `Pause()` does (`Paused` first, then the
tmux session); move the folder — a **linked worktree** with `git worktree move`
then `git worktree repair` from the main repo (across filesystems, where git's
rename fails: a plain move then `git worktree repair <new>`), a **main clone**
or a **plain folder** with `shutil.move`, then for a repo `git worktree repair`
in the new place, naming any worktrees that lived inside it, so every linked
worktree finds it again; re-point every path the instance keeps (`Path`, the
worktree's `repoPath` / `worktreePath`); call the provider's
`carry_workdir(old, new)`; relaunch through Resume's path
(`_relaunch_in_worktree`: the provider's resume command) when the agent was
running — a paused session stays paused. After any failure the paths name
wherever the folder really is (a move that failed leaves them, and the agent
relaunched, in the old place); an agent that could not be relaunched leaves
the session `Paused`. The module-level **`MoveWorkspace(instances, title,
dest, save)`** is the engine's entry (Go style: it returns the error):
`unknown_session` for an unknown title, the move, then the same re-pointing for
every OTHER instance that kept the old folder (window copies sharing it in
place, worktrees cut from a main clone that moved), then `save()` — also after
a failure, so state.json names where the folder is.

**`carry_workdir(old, new)`** (provider hook, `providers/base.py`, default
no-op) — the CLI's per-directory state, carried after a move. **Claude** copies
`<config root>/projects/<slug of old>/` to `<slug of new>/` in every config
root that has one (`~/.claude*`, `$CLAUDE_CONFIG_DIR`, account-profile dirs;
the slug replaces every non-alphanumeric character with `-`) — a copy, so the
old folder's history survives a move undone by hand — and `--resume <id>` in
the new folder finds the thread; trust and hooks are re-pinned by the relaunch
itself. **Codex** carries nothing: its rollouts live under
`~/.codex/sessions/<date>/` keyed by session id (the folder is only a `cwd`
field inside) and the thread marker is keyed by the window, so `codex resume
<id>` still finds it. The generic (TOML) providers inherit the no-op.

**`Kill()`** — closes tmux, then removes the worktree and (unless the branch
pre-existed) deletes the branch.

**Persistence** — instances serialize into `~/.mindflock/state.json` (embedded
`instances` array). `from_instance_data(..., attach=False)` lets the web server
surface sessions created by another process (e.g. the pipeline) without opening a
server-side PTY. `Storage.DeleteInstance`/`UpdateInstance` splice the one
matching entry in the raw persisted JSON array (under the state lock; the other
entries pass through byte-untouched, same byte format as `SaveInstances`)
instead of reconstructing every stored instance — the old path re-attached
every stored tmux session as a side effect of changing one field.

### General sessions (`session/general.py`)

A General session is for asking or doing something on the computer, with no
project behind it ("Ask or do anything on this computer" in the New dialog).
`InstanceOptions(general=True)` forces `in_place=True`, `provisioned=False`
and clears the branch, base and carry fields. `Instance.General` persists as
`general` in `InstanceData`, written only when true.

**Where it runs:** one folder **per session**, `<GetConfigDir()>/general/<slug>`
(`~/.mindflock/general/disk-check`, then `disk-check-2`…, mode 0700). It is
made at the session's first Start, not at create, and `_GeneralWorktree`
makes it again on Setup if it went missing. It is per session, not one shared
folder, because `claude --continue`, `agy --continue` and aider's history all
resume *the newest conversation in the working directory*: with a shared
folder every General restart would resume whichever General chat was last.
It also keeps one session's scratch files apart from another's, and makes "is
this a General folder?" a single path comparison (`IsGeneralFolder`).

**No git:** Cleanup and Remove never touch the folder (it holds the person's
files). The web layer leaves out every git, PR and route action for it.
Providers get `LaunchContext.git_repo=False` (also for an in-place folder
with no `.git` up the tree), and a provider whose CLI needs telling says so in
its TOML: `[launch] no_git_args` (aider: `--no-git`). It is appended only
when `git_repo` is false, so launcher scripts for git sessions are
byte-identical (`test_launch_parity`).

**Orphan sweep:** `SweepGeneralFolders(live_paths, grace)` removes General
folders that no live session owns. It runs from the worktree GC pass
(`worktree_gc_driver.sweep_general`), only in `cleanup.mode = "auto"`, with
`cleanup.after_days` as the grace (measured from the newest mtime inside
the folder). The live set is every engine instance in any status, every
`state.json` instance (other servers' too), and Recently closed entries
younger than the grace. It never removes a live session's folder or a folder
that contains one. It touches only direct children of the General root and
skips symlinks. `tests/unit/test_general_session.py` pins this, and breaking
the guard fails three of its tests.

### Move to repo (`Instance.MoveToRepo`)

`MoveToRepo(instances, title, repo_path, handoff)` gives a session that
started in the wrong place (a General one, a plain folder, a wrong guess) a
fresh worktree in another repo. `CheckMoveToRepo` refuses a peer share
(`peer_share`), a provisioned session or a worktree that holds uncommitted
or unmerged work (`bad_source`: ship or move it first), and a destination
that is relative, missing, not git, has no commits or is the same repo
(`bad_dest`). Otherwise it:

1. pauses the agent and closes its tmux session;
2. cuts `<branch_prefix><title>` in the repo (`NewGitWorktree` + `Setup`);
3. if the provider `carries_conversation()` (Claude Code, Codex), copies the
   transcript over (`carry_workdir`) and **resumes the same conversation**.
   Any other agent **starts fresh** with `handoff` as its first prompt. The
   web layer builds the handoff from the session's transcript
   (`session_handoff`), or from its task and its last 80 screen lines when no
   transcript reader exists;
4. clears `General`/`InPlace`, removes an old (clean) worktree source and
   its branch, and leaves a General folder for the sweep.

## Git worktrees (`session/git/`)

- `GitWorktree` composes ops/git/diff/branch mixins. Worktree dirs live at
  `~/.mindflock/worktrees/<sanitized-branch>_<hex-nanotime>`. A folder name
  is never reused (the suffix steps past any path that already exists):
  agent CLIs key their conversation history by the working directory, so a
  new session in a deleted one's folder would open on its old conversation.
  (A provisioned **clone**-strategy workspace is `<workspace_dir>/<branch>`
  on purpose: a re-run of the same ticket resumes in it.)
- New branch names are sanitized (lowercase, spaces→dash, `[a-z0-9-_/.]`
  only). A provisioned worktree session whose branch already exists in the base
  clone under exactly that spelling uses it as spelled — a PR's `Feature/X`
  stays `Feature/X`.
  Default branch = `<branch_prefix><title>`; `branch_prefix` defaults to your
  lowercased username + `/`.
- **Diff** — `git add -N .` (so untracked files count) then
  `git --no-pager diff <baseCommitSHA>`; numstat variant for cheap +/- counts.
  Errors are returned in `DiffStats.error`, not raised.
- **Push** — `PushChanges` commits dirty changes (`--no-verify`) and pushes with
  a bare `git push -u origin <branch>` (cwd = the worktree, no `-C`). No `gh`,
  ever: the push goes over whatever remote the repo already has — SSH or
  HTTPS — used verbatim, with your own git credentials. MindFlock never rewrites
  a remote URL, so `url.<base>.insteadOf` and friends still apply as you
  configured them. (The Go original pushed through `gh repo sync`, which made
  the GitHub CLI mandatory; that is the one deliberate divergence from Go's
  argv. The web UI's guided flow uses its own commit/push endpoints instead —
  see [web-api.md](web-api.md).)
- **Remote URLs** (`session/git/remote_url.py`) — one transport-independent
  parser for every spelling git accepts: `https://`, `ssh://`,
  `ssh://host:22/…`, scp-style `git@host:owner/repo(.git)` and `git://`.
  `parse_remote()` yields a `RemoteRef(host, owner, repo)` with `.slug`
  (`owner/repo`, the form the GitHub API and `gh -R` take) and `.web_url`;
  `same_repo(a, b)` compares two remotes regardless of transport, so an SSH
  remote and an HTTPS config URL for the same repo match. `is_local_path()`
  recognises the path-style remotes provisioning itself creates (a base clone
  is cloned from your own checkout), and `branch_url` / `compare_url` /
  `pr_list_url` build the browser fallbacks the PR flow uses when there is no
  `gh` and no token. Parsing is read-only: nothing here writes a remote back.
- Existing branches (`isExistingBranch`) are never deleted on cleanup.
- **Carrying uncommitted changes** (`session/git/carry.py`, no Go original).
  `snapshot_changes(worktree)` records the working tree — tracked edits,
  deletions and untracked files `.gitignore` doesn't exclude — as one dangling
  commit on top of `HEAD` ("" when nothing differs). It stages into a *copy*
  of the index (`GIT_INDEX_FILE` in a temp dir, seeded from the real index so
  only changed files are re-hashed), so the source's index, files and branch
  are never written; the commit uses a fixed MindFlock identity and
  `--no-gpg-sign` (nobody pushes it; gc drops it). `apply_snapshot(worktree,
  sha)` runs `git restore --source=<sha> --worktree -- :/`: files match the
  snapshot, the index stays at `HEAD`, so everything arrives unstaged (a file
  staged in the source is an untracked file here).

### Preparing a new worktree (`backend/worktree_prepare.py`)

A fresh worktree has only what git tracks. `Instance.Start` calls
`OnWorktreeReady(path)` once the worktree exists (after a Branch session's
carry) and **before** the agent launches; the web server sets it to
`worktree_setup.start_setup`, which:

1. **Carries pin files** synchronously from the source checkout: the
   well-known untracked tool-version pins (`.python-version`, `.nvmrc`,
   `.node-version`, `.tool-versions`, `.ruby-version`, `.java-version`,
   `.go-version`, `.terraform-version`, `.sdkmanrc`) — regular files only, no
   symlink, ≤ 64 KiB, nothing whose name looks like a secret (`.env*`,
   `.envrc`, keys, `.npmrc`, `*credential*`, `*token*` …). A secret rides only
   when listed explicitly (`copy_untracked`). Never overwrites.
2. **Makes each ecosystem's dependencies ready** in a background thread, one
   step per tracked lockfile (≤ 6, ≤ 2 dirs deep), and only for what the
   source checkout has installed (`auto` mirrors the source):

   | Lockfile | What runs | Why |
   |---|---|---|
   | `uv.lock` (+ `pyproject.toml`) | `uv sync --frozen` | uv links every file from its cache (hard links on Linux, clones on APFS): seconds, ~2 MB unique. A venv is never copied — it embeds absolute paths, and its editable install points at the *source* checkout. `VIRTUAL_ENV` / `UV_PROJECT_ENVIRONMENT` are dropped so it can never sync the server's own venv. |
   | `package-lock.json`, `yarn.lock` (v1) | the source's `node_modules` **cloned** when the lockfile is byte-identical and npm/yarn recorded a finished install newer than it; else `npm ci --prefer-offline` / `yarn install --frozen-lockfile --prefer-offline` | Copy-on-write where the filesystem can (`cp --reflink=always` on btrfs/XFS, `cp -c` = `clonefile` on APFS); on ext4 (no reflink) a **hard-link tree** (`cp -al`). npm and yarn replace a package's files on install rather than editing them, so the worktree never writes through a shared inode; the files they *do* rewrite in place (`node_modules/.package-lock.json`, `.yarn-integrity`, `.modules.yaml`) are made private copies, and tool caches (`.cache`, `.vite`, …) are left behind. Never a symlink: the bundler writes a symlinked `node_modules`' real path into its output. Only when `node_modules/` is git-ignored. |
   | `pnpm-lock.yaml` | `pnpm install --frozen-lockfile --prefer-offline` | pnpm's store already hard-links every package. |

   A step whose tool isn't installed is skipped and logged. Each step's
   result (`how`: `reflink` / `clonefile` / `hardlink` / `install` /
   `skipped` / `held`, seconds, note, `safe`) lands in the status file.

   **Only a trusted tree's install runs as is** (`worktree_prepare.install_trust`):
   every file that decides what an install runs (manifests, lock files,
   build-backend files, files a setting names as code, package-manager
   settings, `.python-version`, anything committed named `.venv`; names in
   any case, a link by what it points at) must match the source checkout's
   working files, or the source's commit / `origin/HEAD`, or the worktree's
   commit must be reachable from one of those with nothing changed since —
   and the tree must not be someone else's pull request or built on one
   (`setup_trust.tree_untrusted`), nor made from such a tree (`source=`; a
   source checkout that is one never vouches), nor a folder MindFlock made
   before a trust record that couldn't be read (`setup_trust.marks_doubt`,
   which asks the folder's one "is this yours?" question, kind `folder`).
   In a marked tree npm, pnpm and yarn get no install at all before the
   approval (`InstallTrust.marked`); only uv's safe install runs. Otherwise
   each step runs its **safe install** (`safe_install_command`: uv
   `--no-build --no-install-project --no-install-workspace
   --no-install-local --no-python-downloads`; npm/pnpm/yarn
   `--ignore-scripts`, pnpm `--ignore-pnpmfile`, yarn 2+ `--mode=skip-build`;
   an allow-list — only when every package of every lock file the tool reads
   comes from a registry over https and nothing in the tree picks the
   interpreter, the environment or the tool's own code; none otherwise), and the full installs plus
   the declared commands wait for one approval (kind `install`, status
   `held` lists the steps); approving runs them (`start_setup(resume=True)`).
   `run_dependency_step` checks the same itself unless its caller passes
   `trusted=True`, so no caller runs a branch's code by default.

   The mark follows the tree, not only the title
   (`setup_trust.tree_untrusted`). It matches the title, its tmux name, a
   folder the session launched in (so a rename, reopen, copy or wake keeps
   it), and any HEAD built on the pull request's head commit, an earlier
   one before a force-push, or any commit its folder was at when it launched
   (`heads`, kept), that no base branch the person already has holds
   yet: the ones Settings name for the repository, or `origin/HEAD`, never
   the session's own base (a child session, a branch, a Verify checkout).
   `Instance.Kill` (a deleted session, not a closed one) frees the title and keeps
   only the commits marked (`setup_trust.session_gone`). For such a tree the engine's git runner
   (`GitWorktree.run_git_command`, and the clone strategy's checkout) adds
   `-c core.hooksPath=<null device>` to every command that can run hooks.
   Seen with git 2.43: a relative hooks path resolves against the folder
   git runs in, so a checkout in the tree or a child worktree made from it
   ran the tree's own scripts. And the agent starts with the tree's
   configuration switched off, or waits for one approval
   (`providers/tree_guard.py`, see
   [providers.md](providers.md#someone-elses-code-tree_config-tree_config_off_args)).
   A launch that was to carry the switch and whose command couldn't be
   built fails the start (`instance._refuse_unguarded`), never falls back
   to the bare program. MindFlock's scratch files in any tree
   (`.mindflock_launch.sh`, `.mindflock_prompt.md`, `.mindflock_started` …)
   are written through `backend/session/scratch.py`: a link or folder a
   tree commits under one of those names is taken away when the worktree
   is created and before the launcher is written, never written through.
   In such a tree the launcher, seed prompt and first-launch marker are
   not in the tree at all: they live in `<config>/tree_guard/launch/`
   (`provisioned.launcher_path`), and a launch line that names a launcher
   inside the tree is refused.
3. **Runs the declared setup commands** (the repo's `.mindflock.toml`, then
   the user's `repository.worktree_setup` block — see
   [configuration.md](configuration.md)), 900 s each, with the workspace
   variables (`MINDFLOCK_ROOT_PATH` / `_WORKTREE_PATH` / `_WORKSPACE_NAME`
   and the `CONDUCTOR_*` / `GHOSTX_ROOT_PATH` spellings). The repo's own
   commands run only once a person approved their exact text
   (`web/core/setup_trust.py`); until then none of the declared commands
   run, the status ends `state: "approval"` with `approval` (the request:
   repository, kind, SHA-256, text) and prompts stay held. Approving re-runs
   just this step (`start_setup(resume=True)`); declining ends it
   `declined`, which holds nothing. `[workspace] secrets` names that are set
   nowhere the session sees are written to the log and to
   `secrets_missing`.

Everything is logged to `.mindflock_setup.log`; `.mindflock_setup.json`
holds `state` (running → ok | failed | approval | declined), `hold`, `error` (one line: "npm ci in
frontend exited 1") and `steps`. **Only declared setup commands hold queued
prompts** (`hold: true`, the O2 contract); the automatic part runs beside the
agent, whose first prompt gets a one-line note naming the steps and the
status file, and MCP `whoami` / `get_session` carry it as `setup`. A failure
is said, never blocking: the chip reads "setup didn't finish", the toast and
bell give the why, and the session menu has **Setup log** and **Re-run
worktree setup**.

**Removing a worktree is always safe**: a hard link is a name, and the data
lives while any other worktree (or the source) links it; nothing is a shared
*directory*. Disk cleanup's per-worktree size is hard-link aware ("X on disk
· Y its own", `worktree_gc.walk_sizes`), so a prepared worktree reports the
little it really holds. A copy-on-write clone (btrfs/XFS/APFS) shares extents
the size walk can't see, so there it over-reports what a removal frees.

Known risk of the hard-link tree: a tool that edits a package file **in
place** (patch-package applying a *new* patch, a hand edit while debugging)
changes it in the source checkout and every sibling worktree too. Set
`dependencies = "install"` for such a repo. `MINDFLOCK_WORKTREE_DEPS=0` turns
the dependency step off machine-wide (the test suite does).

## tmux + PTY (`session/tmux/`)

Everything below is written for tmux. With herdr chosen instead, the same tmux
commands go to the session host and each program runs in a herdr pane:
[herdr.md](herdr.md).

- Session name: `mindflock_` + title with whitespace stripped and `.`→`_`
  (`to_mindflock_tmux_name`). Killing all engine sessions matches the `mindflock_`
  prefix.
- **One name.** A session has exactly one name, its title: what the rail
  shows is what tmux, the MCP identity, messages, flights and the CLI use.
  Renaming (`POST /api/instances/{title}/rename`, `core.rename`) renames the
  title everywhere at once — the engine key and state.json (old title
  tombstoned), `tmux rename-session` for the agent and its `_sh` shell (the
  agent keeps running; its hooks resolve the tmux name at fire time), the
  files named after the tmux name, and every store in the
  `core.rename_stores` registry (`tests/unit/test_rename.py` fails when a new
  JSON store is neither registered nor listed as not session-keyed). The
  worktree folder and branch keep their names. A running agent still carries
  the old title in its MCP config and exit-marker wrapper, so
  `session_renamed_from.json` (old → new) routes old-title requests to the
  renamed session and lets the MCP identity resolve (rows carry
  `renamed_from`); an entry goes with its session or once the agent's pane pid
  changes (a relaunch bakes the new name in). Aliases from before this are
  migrated to titles at server start, except sessions whose agent is running (their MCP server holds the old name; they migrate at a later start with the agent down; `rename_migration.json`) and from each
  browser's seed; one that is not a free, valid name stays a display alias.
- `start()` runs `tmux new-session -d -s <name> -c <workdir> <launch>`, waits for
  the session with exponential backoff, then sets `history-limit 10000` and
  `mouse on`.
- Terminal I/O goes through a real PTY (`ptyprocess`); resizes are `TIOCSWINSZ`
  ioctls. Capture (`capture-pane -p -e -J`) powers previews, trust-prompt
  detection, and activity classification.
- Trust prompts, idle prompts, and "waiting for user" patterns are supplied by the
  session's provider, not hardcoded.
- CLI attach (`Attach()`): Ctrl-Q detaches; a resize monitor uses `SIGWINCH` on
  Unix and 250 ms polling on Windows (WSL follows the Unix path).

### Web terminal attach: never on the event loop

Each terminal websocket (the agent pane `/api/instances/{title}/terminal` and
the shell `/shell`) gets its own `tmux attach-session` client in a PTY
(`mux.attach`). On 2026-11-10 that spawn ran on the event loop: ptyprocess
`fork()`ed the 1.7 GB, ~50-thread server under WSL memory pressure, the fork
never returned, and every request hung until the server was SIGKILLed — an
app reload reconnects every pane, so it forked once per pane, back to back.
`web/core/terminal_ws.py` now keeps every blocking step of a client off the
loop:

- **Attach** (`attach_off_loop`): the spawn runs on a daemon thread, at most
  2 at once server-wide (a reload's panes queue rather than fork together),
  within 15 s including the wait for a slot. Past it the socket gets an
  `error` frame with the reason and closes with **1013** (try again later),
  and the server keeps answering. The app's panes (`lib/terminals.ts`
  `closeAction`) treat 1013 like any non-final code and reconnect with backoff
  capped at 2.5 s, each retry a fresh 15 s attempt. A client that starts after
  its socket gave up is reaped, never leaked; a spawn that never returns keeps
  its slot, so at most 2 threads can ever be stuck. Guests' read-only attach
  (`guest_terminal.spawn_readonly_attach`) takes the same path and cap.
- **Writes** (`PtyWriter`): keystrokes reach the client in order on one thread
  per socket — a blocking PTY write to a client that is not reading (a wedged
  `tmux attach`, a long paste) would hold the loop.
- **Detach** (`reap`): ptyprocess's `terminate` sleeps 0.1 s per signal and
  `close` another 0.1 s; both now run on a thread (for the shell socket, whose
  `pump_pty` terminates the client itself, through the `detaching` wrapper).
  The fd closes only after the writer is done, so a late write never lands in
  a reused fd.
- Reads stay on the loop (`add_reader` → `os.read` of a readable fd), and a
  resize is one `ioctl`.

A thread alone does not make a slow fork harmless: CPython forks while
holding the GIL, and the copy of the page tables stalls every thread (≈13 ms
at 600 MB resident, measured; unbounded under memory pressure).
So `mux.attach` starts every client with `mux.spawn_pty`: `posix_spawn` (glibc's
`clone(CLONE_VM|CLONE_VFORK)`: nothing copied, no Python in the child, ~1 ms):
`openpty`, the window size set on the slave, the child a session leader that
opens the slave by path as fd 0 — on Linux that makes it the controlling tty
with the child's group in the foreground, as `forkpty` does, so resizes still
SIGWINCH the client and closing the master still hangs it up. It returns the
same `ptyprocess.PtyProcess`. Off Linux it is ptyprocess's spawn. Tests that
must not start a real client stub `mux.spawn_pty`.

Every PTY the server starts goes through it — nothing forks on Linux: the
terminal clients (`mux.attach`), the provider and `gh` login terminals
(`core.pty_run`'s command PTY), the ticket log stream
(`core.terminal.spawn_tail`) and the engine's own PTY (`session/tmux/pty.py`'s
`Pty.start`: the short `tmux new-session -d` at create, the `attach-session`
kept as `ptmx` at restore). `tests/unit/test_no_fork_pty.py` pins each site,
and runs them for real with `os.fork`/`pty.fork` made to fail.

**A CPython without `setsid=`.** `os.posix_spawn(setsid=True)` exists only if
the CPython was COMPILED against a libc whose headers define
`POSIX_SPAWN_SETSID` (glibc ≥ 2.26). python-build-standalone — the CPython uv
installs when the system has no 3.12, e.g. Debian bookworm (3.11), since
`install.sh` pins 3.12 — is built against an older glibc, so there it raises
`NotImplementedError: posix_spawn: setsid unavailable on this platform`
(before anything is spawned), even though the glibc it runs on has the flag.
That is why the first move of the engine's PTY here (PR #348) failed the
bare-container quickstart: every `tmux new-session` raised, and
`mindflock new` reported "failed to start" (found on PR #350; the
quickstart's failure diagnostic re-runs this spawn with the installed tool's
interpreter). A libc older than the flag refuses it with `OSError`.
`tests/unit/test_engine_pty_spawn.py` stands that interpreter in (an
`os.posix_spawn` that refuses `setsid=`) and checks the child is still a
session leader on its PTY, in the foreground, at the given size, and that
the engine's real tmux create and restore work, without a fork.

**libc's `posix_spawn`, always, on Linux.** `_spawn_session_leader` calls
libc's own `posix_spawn` through ctypes (`POSIX_SPAWN_SETSID` = 0x80, the
same file actions) on every Linux spawn, not `os.posix_spawn`, for two
reasons. The `setsid=` build gap above. And CPython's `os.posix_spawn` holds
the GIL until the child execs: glibc suspends the calling thread
(`CLONE_VFORK`) while the child runs its file actions, so a slow one (the
tty open on a loaded box) froze every Python thread, the event loop included
(a FIFO-opening spawn froze another thread for the full second it blocked).
A ctypes call releases the GIL, so only the spawning thread waits.
`os.posix_spawn` is the fallback only when ctypes or libc is not usable
(`_NoLibc`: no ctypes, no libc handle, a missing symbol).

**Inherited fds.** ptyprocess closed every fd ≥ 3 in its child;
`posix_spawn` passes on every *inheritable* one (`os.set_inheritable`, a
`pass_fds` leftover), and a long-lived child — the tmux server an attach or
`new-session` starts — would hold it open for good (a pipe that never sees
EOF, a deleted file never freed). So the child also gets close actions: one
`posix_spawn_file_actions_addclosefrom_np(3)` where glibc has it (≥ 2.34;
`os.POSIX_SPAWN_CLOSEFROM` on the CPython ≥ 3.13 fallback), else one close
per inheritable fd > 2 listed from `/proc/self/fd` (`_inheritable_fds`).
`tests/unit/test_spawn_review_fixes.py` covers the GIL, the libc-first
choice and its fallback, and the fds on all three paths.

`spawn_pty(argv, *, dimensions=(24, 80), env=None, cwd=None)` contract: it
returns a `ptyprocess.PtyProcess`; a missing command raises
`FileNotFoundError` with ptyprocess's exact message; the child inherits only
fds 0/1/2 (inheritable ones are closed in the child, above). The `posix_spawn` path is gated on `_POSIX_SPAWN_PTY` (Linux with
`os.posix_spawn`) — on macOS opening a tty does not make it the controlling
tty, so it falls back.

`cwd`: Python's `os.posix_spawn` has no chdir file action (glibc's
`posix_spawn_file_actions_addchdir_np` is not exposed), and `chdir`-ing the
server around the spawn would move every thread's cwd. So with a `cwd` the
child is `/bin/sh -c 'cd "$1" && shift && exec "$@"' sh <cwd> <command>
<args…>`: the directory (made absolute, so `CDPATH` never applies) and the
argv are positional parameters, never pasted into the script, so nothing is
quoted, split or expanded; `exec` replaces the shell (same pid, same PTY).
As with ptyprocess, `argv[0]` is then the resolved command path and
`launch_dir` is set. Differences from ptyprocess: the shell's `cd` sets `PWD`
to `cwd` (ptyprocess left the server's stale `PWD`), and a missing `cwd`
raises `FileNotFoundError` before anything is spawned (ptyprocess's forked
child raised it inside a copy of the server).

**Limits and recovery.** A spawn that never returns holds its slot for
good: after two, every attach times out after 15 s until the server
restarts (nothing frees a wedged slot, and no health signal shows it). Look
for these WARNINGs on the `mindflock.terminal` logger: *attach timed out
after 15 s (queued|spawning)*, *a PTY client started after its socket gave
up; reaped*, *PTY writer still blocked; leaving its fd open* (the writer was
still blocked 2 s into a detach, so the fd is left open rather than risk a
write into a reused fd number). Each terminal socket costs up to three
daemon threads (`pty-attach`, `pty-writer`, `pty-reap`). The Assistant
pane, the ticket log stream (`spawn_tail`) and `core.pty_run.serve`'s tmux
attach (the onboarding, settings and doctor helper terminals) take the same
path and cap through `terminal_ws.attach_or_close` (1013 on a timeout, 4500
on the spawn's own error, as before). Not yet routed through it:
peer-forwarded terminals (`term_open`), which spawn on the loop, but through
`mux.spawn_pty` — no fork, GIL released, ~1 ms.

`core.terminal.pump_pty` itself (every websocket terminal: session shell,
assistant, ticket log, login attach, peer terminals) keeps the same rules:
input goes through a `PtyWriter`, and its teardown — terminate, let the
writer finish, then close the PTY — runs on a `pty-detach` thread the pump
awaits, so the client is gone by the time it returns and no sleeping
`PtyProcess.__del__` is left for the loop. A `detaching` client (the shell
socket) is handed to `reap` together with the pump's writer. The no-tmux
login terminal (`core.pty_run.bridge`) writes through a `PtyWriter` too, and
`PtyRun.terminate` (`pty_run.kill`/`start`, called from request handlers)
kills on a `pty-run-kill` thread.

### Other people's keystrokes

The owner's own browsers attach a writable `tmux attach-session` client per
terminal socket — their own machine. Anyone else who types into a pane never
holds one: a guest link's browser (the agent terminal and shell sockets,
[people.md](people.md) "Guest links") and a peer typing into a session shared
over a peer link (`peer/sessions_bridge.py`). On a writable client the tmux
prefix key hands the typist tmux itself — `prefix c` opens a new window running
a plain shell outside the session's agent, `prefix s` switches to any other
session on the server, `prefix :` runs `run-shell`. So their terminal is split
(`web/core/guest_terminal.py`, shared by both):

- **Output** comes from a READ-ONLY client (`attach-session -r`), which tmux
  also marks `ignore-size`: it sizes the window while it is the only client and
  leaves the owner's size alone while the owner's client is attached. The only
  bytes written to it are the terminal's own answers to tmux's probes
  (`terminal.is_terminal_reply`: DA1/DSR/CPR…), so the pane never waits on a
  probe.
- **Input** goes into the exact pane (`=<name>:`) with `tmux send-keys -l`,
  straight to the program and never through tmux's key table; NUL goes as the
  key `C-Space`, and a long paste is cut into calls under tmux's ~16 KiB
  command cap. Mouse reports (the web terminal's wheel) are routed the way the
  root wheel binding would: to the program when it has the mouse (SGR only),
  else the wheel scrolls copy mode; clicks are dropped.

Peers type under the session's **one keyboard** too
([people.md](people.md) "Owner, driver, viewers"): the bridge's term holds a
seat as the person `peer:<link id>`, named after the peer, so the owner's rail
shows the peer as driver or viewer by name. The peer drives only when nobody
else does; a refused keystroke is dropped with a notice drawn on the peer's
bottom row (the opener renders only the byte stream, so the notice is output:
cursor saved, last row cleared, reverse video, cursor restored). The seat goes
when the term closes.

### Layered activity classification

`working` / `clarify` / `idle` / `limit` / `offline` is decided by
`web/core/agent_state._agent_activity`, which consults the cheapest
*authoritative* signal first and only falls back to looking at pixels:

1. **Exit marker** — the agent command ended in this tmux session → `idle`.
2. **The CLI's own report** — the hook marker (or Claude's live `claude agents
   --json`), returned as-is; it outvotes what the pane's foreground command
   looks like. It is gated on age *and* on belonging to the current tmux
   incarnation, and an `idle` marker is re-checked against the pane for a
   usage-limit banner, since the hook fires identically whether the turn ended
   or was cut off (see
   [providers.md](providers.md#activity-signal-activity_markerspy)).
3. **Process tree** — a bare shell holds the pane and no non-shell descendant is
   alive → the agent isn't running → `idle`.
4. **Pane inspection** — a normalized hash of the captured pane, the pane
   process's CPU jiffies, the provider's interrupt hint, and the turn-token
   counter, combined with asymmetric hysteresis so one changed frame can't flip
   the badge every poll.

**Never guess on a first sighting.** The pane layer used to seed a
never-before-seen pane as `working` ("a fresh agent usually is"). Two of its
four signals need two samples — a CPU *rate* and a *climbing* token counter —
so on frame one only two facts are available, and both are single-frame: a
usage-limit banner, and the provider's `working_patterns` interrupt hint, which
means a turn is live right now. A pane showing neither is reported `idle`, with
no idle-settle clock started, because nothing on that screen says otherwise.
`clarify` is deliberately not attempted there either: the waiting-prompt match
requires a *stable* pane, and one frame cannot establish stability — the next
poll catches it 4 s later.

**The per-title rolling record has a lifecycle, and it is short.** It holds the
pane hash, the CPU baseline, the hysteresis clocks and the layer-wide
*provenance* (`reported` / `state_since` / `worked_at` / `reading` — the
`(value, source)` pair as ONE atomic store, since it is read as one fact — /
`worked_evidence`, written on every return path, so a session reporting through
its CLI's hooks leaves a trail too), plus what the pane layer used to *prove*
its current busy run (`hard_since` / `proof`, cleared by every non-working
reading so a proven-busy run can never straddle an agent death or a relaunch).
`worked_at` is stamped only by a reading that CORROBORATES work — the CLI's own
report, or its live-turn status line; a busy process tree on its own moves the
chip and arms nothing (see `_verdict`'s `arms`, and the ladder in
[web-api.md](web-api.md)). `source` names the layer that produced the current
reading ("marker" / "exit" / "proc" / "trust" / "pane");
`reading_is_authoritative` is how the settle skip and the queue drain's fast
tier ask about it. Arming decides only that a turn-end *may* be announced;
whether it actually fires also passes the web layer's exact gates — recent
human input (either terminal socket, `/send`, send-now, raw tmux client
activity), the queue's send-grace, and fast-track's own record — see
[web-api.md](web-api.md). It is reset:

- when the **tmux incarnation** changes — the record is keyed to tmux's own
  `session_created`, so a relaunched session starts clean (its `_LIMIT_PROBE`
  verdict goes with it) while one whose tmux merely hiccuped keeps its history;
- on the **delete / close / cleanup routes** (`core.session_end.end_session` →
  `server._forget_session_state`),
  since titles come straight back and a namesake must not inherit a dead
  session's state;
- by a **per-tick sweep** (`server._prune_session_state`) for the removals that
  never reach a route — a workspace deleted from Settings, a tombstone converged
  from another MindFlock.

It is explicitly **not** reset on an offline poll (dropping it there guaranteed
the first-sighting branch the moment the session came back — the phantom
"running" flash after clicking a closed session), and **not** by the git workflow
verbs. Commit / push / make-PR / merge call `server._forget_probes`, which drops
only memoized probe *results* so nobody is served a stale stage; forgetting the
rolling record there would throw away `worked_at`, and with it the evidence
behind this session's next "the agent has finished" — pressing **Commit** must
not erase the fact that the agent worked.

## Provisioned mode (`session/provisioned.py`)

Opt-in provisioning that turns a session into a **fully-loaded workspace**
(setup commands + warm caches). Enabled per session (`provisioned=True`) or via
the pipeline. Works against **either** target:

- the configured `[repository].url` from `config.toml`
  (see [configuration.md](configuration.md)) — `load_provision_settings()`;
- **any local git repo** — `provision_repo=<path>` / `local_settings_for()`:
  setup commands are auto-detected from the workspace contents and no shared
  cache seeds are applied (they belong to the configured repo).

**Branch naming** — with a story id: `feature/sc-<id>/<slug>` (slug ≤ 40 chars);
without: `mindflock/<slug-of-title>`.

**Workspace strategies**

- `worktree` (default) — a git worktree off a canonical **per-repo** clone at
  `<workspace_dir>/_base_<repo-slug>`.
  The base is created once with a fast blobless single-branch clone and
  refreshed (fetch + hard reset) on later use, tolerating offline. Disk-cheap,
  fast, and native to pause/resume. When the clone source is your own checkout
  (the universal flow, or a ticket routed to a local repo), `origin` is
  re-pointed at that checkout's own origin (the forge) and the checkout is kept
  as the `mindflock-source` remote, so pushes and PRs go to GitHub. The base
  then fast-forwards to the forge's `<base_branch>` whenever your checkout's
  copy is merely behind it; a checkout with commits of its own keeps them.
- `clone` — a full standalone `git clone --depth=1` per session. Strongest
  isolation; the clone survives pause.

**PR review workspaces** — a PR review uses the `worktree` strategy too
(`pr_provisioner.prepare_pr_worktree`, called by `core/pr_review.py` before
the session is created). Against the PR repo's base clone it runs one
`git fetch origin +refs/pull/<n>/head:refs/mindflock/pr/<n>
+refs/heads/<base_ref>:refs/remotes/origin/<base_ref>` (fork PRs included),
then `git branch -f <head_ref> <head>`. The session is created with
`new_branch=<head_ref>`, so `Setup` takes the existing-branch path and
provisioning runs once. The PR's `base_ref` is recorded as
`branch.<head_ref>.mindflock-base` in the base clone's config, so the diff base
survives a restart. A base clone is only cloned here when none exists yet; an
existing one is refreshed by `ensure_base_repo` at Start, as for a ticket.

A leftover worktree on the branch (a closed review's kept worktree) is removed
when it holds nothing beyond the PR head. Otherwise it is detached in place, so
its uncommitted changes stay there. A local `<head_ref>` branch with commits
in neither the new PR head nor the one an earlier review fetched (a paused
session's branch, say) is never moved. The review falls back to the PR's own
clone (`PRProvisioner`, `workspaces/pr-<repo>-<n>`, adopted with
`workspace_path`) in five cases: a live session has the head branch, the base
clone has it checked out itself (a fork PR from `main` into `main`), the local
branch has commits of its own, no base clone can be made or fetched into, or
workspaces are configured `mode = "clone"`. In the
fallback `PRProvisioner` only does the git work, and the session's `Setup`
provisions it once.

**Provisioning sequence** (idempotent, mirrors the pipeline's provisioner):

1. Run the `[workspace].setup_commands` (auto-detected when unset: `uv sync
   --all-groups` + `uv run pre-commit install` for a uv/Python project) —
   only when the tree's install is trusted (`provisioned._install_waits`:
   its deciding files match `origin/<base>` or the local checkout it was
   provisioned from, or its commit is on the base branch; never for a pull
   request whose author isn't you). Otherwise the safe install runs and
   the commands, step 4 and step 6 wait for the person's approval (kind
   `install`; `resume_held_install` runs them)
2. Pin each cache's `env` (e.g. `TESTMON_ENV=shared`) into the pre-commit hook
3. Seed each `[[workspace.cache]]` warm artifact — e.g. `.testmondata` from the
   testmon cache — only where the workspace doesn't already have one
4. Install the pre-commit log wrapper if the target repo ships one
5. Add scratch artifacts (`.mindflock_*`, `.testmondata`)
   to `.git/info/exclude` (`workspace_setup.exclude_artifacts`, also used by the
   web commit endpoint for plain sessions)
6. Optionally open the workspace in Cursor (`[mindflock].open_cursor`)

Cache env pinning is the linchpin for testmon: it fingerprints by interpreter
path, which differs per-workspace `.venv`; pinning a constant key keeps the
shared seed valid everywhere, so `pytest --testmon` only runs diff-impacted
tests.

**Launcher** — provisioned sessions run a generated `.mindflock_launch.sh`. It is
**provider-neutral**: every CLI-specific spelling comes from the launching
provider's `LauncherSpec` (see
[providers.md](providers.md#the-launcher-vocabulary-launcherspec-launch_scriptpy)),
so an ingested ticket runs codex/aider/goose correctly instead of being handed
Claude's flags. For `claude` the spec reproduces the original spellings exactly,
so the generated bytes are unchanged (pinned by
`tests/unit/test_launch_parity.py`'s goldens, one per provider shape). For a
tree nobody here vouched for, the launcher, `.mindflock_prompt.md` and
`.mindflock_started` are written outside the tree instead
(`tree_guard.launch_home`); the script names them by absolute path and still
`cd`s into the workspace.

- exports each cache's env var (`export TESTMON_ENV=shared` etc.; generic —
  one export per `[[workspace.cache]].env` entry), plus any `[local_model]` env
- first launch seeds the agent with the prompt at `.mindflock_prompt.md` — as a
  launch argument via the provider's `prompt_arg` (`claude "$(cat …)"`, `codex
  "$(cat …)"`, `agy --prompt-interactive …`), or, for a CLI that takes no prompt
  argument, by pasting it into the pane once its TUI has drawn. A
  `.mindflock_started` marker makes later launches **resume** instead (the seed is
  never re-sent — re-seeding restarts the whole ticket in a fresh thread)
- resumes with the CLI's own flag: `--continue`, `resume --last`, `-r`,
  `--restore-chat-history`; a CLI with none relaunches fresh
- adds the CLI's own skip-all-prompts flag when `[mindflock].skip_permissions`
  (default on — every worktree is a new path and would otherwise trust-prompt each
  time). Claude's `--dangerously-skip-permissions`, codex's
  `--dangerously-bypass-approvals-and-sandbox`, aider's `--yes-always`; goose and
  cline have none, so nothing is appended
- the provider's natural exit codes (0/130 for most CLIs) drop to a shell; any
  other exit auto-resumes after 3 s (crash/reboot recovery)

## Command executor (`cmd/`) and logging (`log/`)

- `cmd.Executor` mirrors Go's `exec`: `run(cmd)` returns `None` on success or an
  exception; `output(cmd)` returns `(bytes, err)`. `MockCmdExec` injects fakes in
  tests.
- `log.Initialize()` opens `{tempdir}/mindflock.log` with Go-style
  `INFO:2026/07/02 12:00:00 file.py:10: msg` lines; `log.NewEvery(seconds)`
  throttles repeated errors (used by the resize monitor).

## After a restart: asleep or held offline, background revive, and nothing dropped silently

Agents revive **lazily** — `_ensure_agent_session` (`web/core/agent_sessions.py`)
relaunches a dead agent tmux when a terminal attaches, a prompt is sent, or the
rail's Offline → **Restart** chip calls `POST /api/instances/{title}/revive` —
except for a session that is **held offline** (below), which only a person's
Start brings back, and a session **asleep after a shutdown**, which only a
person wakes.

### Held offline (the default after a crash)

On 2026-11-04 the machine restarted twice under memory pressure: on each boot
the revive sweep relaunched every agent that had been running, the auto-revive
relaunched the ones the OOM killer took, and the Terminals view's panes relaunched every
agent they attached to — and memory ran out again. So with
`general.revive_on_start` **off** (the default since then) a session whose
agent **died** — not a clean quit, not Paused, not asleep — is **held**
(`web/core/held.py`): nothing starts it by itself, so it uses no memory (no
tmux, no agent) until someone presses Start.

- **When a session becomes held.** (a) At server start —
  `revive.hold_on_boot`, awaited in the lifespan *before* the server answers
  anything, so a pane reattaching a moment later is already refused: of every
  session the old sweep would have revived (persisted status running, not
  paused / provisioning / peer-shared / asleep, workspace present — a
  usage-limited one included) whose agent tmux is confirmed gone, the ones
  whose stop looks like a **crash**: exit marker 137 (or 143 right after an
  OOM kill) → `out of memory (killed)`; another unnatural exit →
  `the agent crashed`; no marker or a hang-up (129) while the memory history
  the previous run wrote ends in distress → `memory was running out when it
  stopped` (see [Asleep after a shutdown](#asleep-after-a-shutdown) for the
  rule). The rest come back asleep instead. Holds already on disk stay (with
  their first reason — a hold is never converted to a sleep); those of
  sessions no longer in the engine go.
  (b) While the server runs — `revive.observe`: an agent this server saw live
  that dies uncleanly — SIGKILL (137, or no marker while its hooks said
  `working`) → `out of memory (killed)`; any other unnatural exit code →
  `the agent crashed`. A clean quit (0/130), a sleep and a pause are never
  held; neither is a death with no marker and no sign of a turn in flight.
- **What refuses it.** `_ensure_agent_session` returns `HELD_REFUSED`
  (`"offline since a crash — press Start to bring it back"`, next to
  `PAUSED_REFUSED`) for a held session with no live agent, so every
  relaunch-on-touch path refuses it exactly like a Paused one: the terminal
  socket closes with **4424** (4423 is Paused) after an error frame carrying
  `held: true` and the row's hold fields; `/send` puts a submitted prompt on
  the prompt queue — never lost — and answers **409** `{error: HELD_REFUSED,
  held: true, queued: true}` (an unsubmitted paste, an Enter or dictation is
  409 `held: true, queued: false`); MindFlock's own composed messages queue
  the same way; Send now is 409 `held: true` with the item kept; the queue
  drain and the limit watch keep their items; a wake from sleep refuses; the
  sweeps skip it (`held offline`), the auto-revive never queues it.
- **What releases it.** A person's Start: `POST /api/instances/{title}/revive`
  (the hold is released, then the agent launched; a launch that fails puts the
  hold back) and `POST /api/server/revive-all`, plain or with `{titles}` (each
  hold released right before its launch; one skipped for `low memory` stays
  held). Also removing or closing the session, pausing it (Resume is a
  person's start), moving its workspace, and an agent found running again
  (started outside MindFlock — a live reading or an attach drops the stale
  hold). Resume of a Paused session is unaffected.
- **Persisted.** `<config dir>/held.json` (`title -> {since, reason}`),
  through `title_store` like `sleeping.json`, so a hold survives the next
  crash; `MINDFLOCK_HELD_FILE` points it elsewhere (the test suite does).
- **The row.** `_instance_json` gains `held_offline: true`, `held_since`
  (epoch s) and `held_reason` while held; the fields are omitted otherwise.
- **One notice.** When anything is held at boot, `revive.announce_held` waits
  out the boot quiet window and emits ONE `system.sessions_held` event
  (`data: {count, titles, detail}`), which the notify addon's default-on
  `sessions_held` rule turns into "N sessions stayed offline after the
  restart — press Start on the ones you need." — not an Offline alarm per
  session.
- **Opt out.** `general.revive_on_start: true` restores the old behaviour:
  nothing is held or slept at boot (the boot drops any holds on disk and every
  `shutdown` sleep record), the startup sweep and the auto-revive below run.
  The boot pass itself is off under pytest (`_HOLD_ON_START_ENABLED`) and,
  launching nothing, stays on under `MINDFLOCK_REVIVE_ON_START=0`.

A held record may also carry `resume` (the session's resume command) and
`intent` (core.spawn_intent) — set when the launch gate refused its
automatic restore (`held.hold_refused_restore`, reason
`REASON_RESTORE_REFUSED`); the row then has `held_resume`.

### A running agent whose turns fail outside its task

`backend/web/core/turn_guard.py`. The start guard covers a launch. The same
fault can hit an agent that has run for days: a Windows drive mount goes dead
under WSL, Claude Code reads a policy file on it on every turn, and every
turn from then on ends at once with "API Error: Unable to read managed
policy settings …". The session reads idle and nothing on its row looks
wrong (2026-12-22: seventeen hours of silence).

**Noticed.** The row already carries `turn_failure` when the CLI reported
that its last turn ended on an error. For such a row the tick asks the
provider whether the cause is outside the task (`BaseProvider.turn_fault`:
its `turn_fault_patterns()`, matched against what the turn said; see
[providers.md](providers.md#turn-faults)). A limit, a sign-in or an account
problem is never one. A row with no turn failure costs nothing.

**Repaired, then told to carry on.** On its own thread: under WSL the
Windows drives are checked and a dead mount is replaced
(`wsl_drvfs.ensure`); then the file the CLI named is stat'ed (the CLI's
`start_paths` when it named none). When it answers, one fixed note goes to
the front of the session's prompt queue (`send_outcome.CONTINUE_AFTER_FAULT`)
and is typed when the agent is idle.

**A person is asked at once** when the drive could not be repaired or the
file still can't be read: one needs-you To-do (`turn-fault:<title>`) names
the file, says what it means and what MindFlock did, and gives the fix. The
file is stat'ed again every 60 s while it is open (also after the CLI's
report is too old to count as current); once it answers, the agent is told
to carry on and the To-do closes. It also closes when a turn ends well.

**Bounded.** At most 3 continues per session in an hour (`MAX_CONTINUES`,
`WINDOW_S`). A turn that fails the same way after the last one goes to the
person, and nothing more is sent until a turn ends well. A continue still
waiting in the queue after 10 minutes, or a queue a person paused with
prompts in it, goes to the person too. The row carries `turn_fault`
(`row_state`). State is in memory.

### An agent that could not start

`backend/web/core/start_guard.py`. Sometimes the agent CLI refuses to start
for a reason outside its task: a file it reads at start can't be read. The
usual case is a Windows drive that stalls under WSL. Claude Code then exits 1
with "Unable to read managed policy settings … EIO". Before the guard, this
read as "Agent closed": the session was held offline as a crash, and a
relaunch resumed it with no prompt. So the first prompt was lost, and the
worker sat at an empty prompt.

**Noticed.** Every launch goes through `terminal._wrap_launch_cmd`. That
wrapper notes the launch time. When the exit code is not 0, it saves the
pane's last 200 lines next to the exit marker (`<name>.screen`). The save
runs after the marker is written, so nothing that reads the code waits on
it. The tick (`_instances_tick`) passes each reading to `start_guard.observe`
before core.revive sees it. A row whose CLI declares no start
failures is never looked at. A launch less than 2 minutes old
(`START_WINDOW_S`) that reads offline is checked against the provider's
`exit` patterns ([providers.md](providers.md#start-failures-classifystart_failures-start_paths)),
on the screen saved at its non-zero exit (or the pane its launcher's shell
took over). One that reads as a question is checked against the `dialog`
patterns only, on its live pane: Claude stays up on its "Settings Error"
dialog. A match must be at the bottom of the screen, so an error pasted into
a prompt, echoed above the agent's own frame, never matches, and a question
from a CLI whose hooks reported since the launch is a real question. The
classifier's own probe says whether the pane is up (`agent_state.last_probe`):
the guard asks tmux nothing for an offline row. A launch this server never
noted is dated by the tmux session's creation time the classifier recorded,
or by its saved screen, so an old failure is never retried at boot. Until a
match is judged, core.revive does not hold the session as a crash, and the
emitter rings no bell (`holds_quiet`, which covers a recorded failure only).

**Repaired (WSL).** A Windows drive mount can also go bad for good. After
the distro has been up a long time (about 22 hours when it was first pinned
down, 2026-12-18), every path under `/mnt/c` answers `EIO`, including a file
that was never there, and waiting does not help: the 9p mount has to be
replaced. `backend/wsl_drvfs.py` does that. It probes each mounted Windows
drive with a `stat` of a name that does not exist (a good drive says "no
such file"), and remounts one that answers with an I/O error:

```
umount -l /mnt/c && mount -t drvfs 'C:\' /mnt/c -o metadata,uid=1000,gid=1000
```

The options are the ones the mount had, read from `/proc/mounts`. Running
sessions are not touched. It runs in three places: before every agent launch
(`start_guard.before_launch`, one `stat` per drive, none when a launch
checked in the last 5 s), when the guard's probe of a failing path still
fails, and once a minute (`core/drive_watch.py`). A drive that does not
answer at all (a stall, not an error) is left alone, since that clears by
itself.

Mounting needs root. `mindflock wsl-drive install` (also part of `mindflock
doctor --fix`) installs two root-owned files, asking for the password once:
`/usr/local/sbin/mindflock-drvfs-remount`, a shell script that takes one
drive letter, does nothing when the drive answers and otherwise remounts
that drive only; and `/etc/sudoers.d/mindflock-drvfs-remount`, one rule
letting your user run that script with a single letter without a password.
`wsl.exe` can't be used for this: it lives on the broken drive. Without the
helper, or when the remount fails, one To-do says so (`wsl-drive:<letter>`,
closed by itself when the drive answers) and a start-failure To-do names the
command. `mindflock wsl-drive remove` takes both files away. Off WSL all of
it is a no-op.

The script unmounts before it looks at the mount point. On a mount that has
gone completely dead every `stat` fails, `/mnt/c` itself included, so `[ -d
/mnt/c ]` is false while `/proc/mounts` still lists the mount; the check
that the mount point is a directory therefore runs only once nothing is
mounted there. Version 1 of the script checked first and gave up with
"/mnt/c is not a directory" (on one machine: 17 hours with no session
starting).
The script carries its version (`# helper-version: 2`,
`wsl_drvfs.HELPER_VERSION`).

The helper has to be there before the drive breaks, and installing it needs
the person's password once, in a terminal. So on a WSL machine a helper that
is missing, older than the bundled one, unsafe, or not runnable without a
password is one needs-you To-do (`wsl-drive:helper`,
`drive_watch.check_helper`), raised when the server starts and closed by
itself once `mindflock wsl-drive install` has been run. The same words are
printed at the end of an install (`mindflock init --steps`) and of
`mindflock update`, and `mindflock doctor` and `mindflock wsl-drive status`
show "NOT READY" with both versions.

**Retried.** A retryable cause is retried after 10, 20, 30 and 45 s
(`RETRY_DELAYS`, 4 tries, about 2 minutes). Before each try, the failing path
is stat'ed under a 3 s timeout on a daemon thread. The tick never waits: it
reads the newest answer and starts a new probe when that answer is older than
15 s. While the path still fails or has not answered, the try waits 8 s more
and no try is spent; so does every due try while memory reads low or
critical. At most one session is relaunched per tick, as core.revive does.
Once its path answers, the session is relaunched through the one relaunch
path (`_ensure_agent_session(start_retry=True)`), on a thread. That path
first closes any pane the failed launch left, and launches nothing for a
session deleted meanwhile. A retry that comes up into an ordinary question,
or that could not be launched, ends the record: the question is announced,
and a death is core.revive's again. Automatic relaunches
meanwhile (terminal attach, queue drain, revive) are refused with "couldn't
start — trying again by itself". Retries skip the launch gate: they replace
a start the gate already let through.

**No fresh session in its place.** A relaunch after an unclean exit resumes:
`<resume> || <resume again> || <fresh>`. The fresh launch is there for a
resume with nothing to continue. When the resume failed because the CLI
could not start, a fresh session fails the same way or stops on the same
error dialog, and it would take the place of the conversation the session
had. So for a CLI that declares start failures the chain asks first
(`launch_script.unless_start_failed`): it runs the script named by
`$MINDFLOCK_START_CHECK`, which the relaunch writes beside the exit marker
(`<name>.startcheck`, `backend/providers/start_check.py`). The script pipes
the pane's screen to `python -m backend.providers.start_check <program>`,
which exits 0 when the provider's own patterns find a start failure at the
end of it. Then the chain prints one line, starts nothing and ends with
status 1; the screen stays, and the guard reads it as above. With no
variable set, or a check that fails for any reason, the chain starts fresh
as before. A provisioned launcher written before this is rewritten on its
next relaunch.

**The conversation pointer is kept.** A session's thread marker
(`.thread-markers/<name>.thread`) names the conversation a resume targets.
A CLI mints a session id the moment it starts and reports it from every
hook, `SessionEnd` included, even when it only ever showed an error screen.
The Claude hook therefore records an id only when the conversation is real:
the event belongs to a turn, or its transcript file exists. The id a new one
replaces is kept one step back in `<name>.thread-prev` (also when a fresh
launch clears the marker), and the full list stays in `<name>.threads`. A
marker that already names a conversation with no transcript is pointed back
at the session's newest earlier id that has one, before a resume
(`BaseProvider.repair_resume_thread`; Claude: `repair_thread_marker`).
Nothing is changed on no evidence: an empty marker, a transcript folder that
can't be seen, or no earlier id with a transcript all leave it alone. A
Claude session with no recorded conversation of its own never runs
`--continue`, which opens the folder's newest conversation whoever it
belongs to; it starts fresh.

**The task is kept.** The engine notes a fresh launch's first prompt as a
seed (`Instance._configure_launch_command` → `note_seed`) when that launch
carries it (a provisioned launcher, or a CLI with a prompt argument), in
`start_seeds.json` (mode 600). The ticket pipeline writes the same file from
its own process, so every read-modify-write holds a `flock` on
`start_seeds.json.lock`. A seed is bound to its session's creation time: a
later session reusing the title never gets it. It is cleared when the agent
is proven started: a working reading, the CLI's own hooks reporting a turn
since the launch, or idle/limit 15 s after it (`IDLE_PROOF_S`) with an agent,
not a launcher's bare shell, in the pane. Only a hook that belongs to a turn
counts (a prompt taken, a tool call, a reply finished:
`activity_markers.TURN_EVENTS`; the marker says which event wrote it). A CLI
closed on its error dialog still fires `SessionEnd` as it goes, a moment
after its relaunch was noted; that used to read as proof that the relaunch
had started, the seed was dropped, and the next start resumed at an empty
prompt. It is cleared on every such reading, not
only the first. A seed older than 7 days is dropped, and the tick's prune
drops seeds and records of sessions gone without a route (a workspace deleted
from Settings, a tombstone, a failed create) after a 10-minute grace.
While a seed is pending, `_ensure_agent_session` starts the agent fresh with
that prompt instead of resuming:

| Launch kind | How the seed goes back in |
|---|---|
| Plain launch | As `LaunchContext.prompt` |
| Provisioned launcher | `.mindflock_started` is removed, so the launcher types `.mindflock_prompt.md` again |
| CLI with no prompt argument (no `prompt_arg`) | First in the prompt queue |

Every other held prompt waits in the prompt queue: a held worker's task, a
route step's brief, a moved session's brief, a revive's "continue". An item
leaves the queue only when it is sent to an idle agent and the send is
confirmed; one MindFlock may already have typed (unconfirmed, or a restart
in the middle of its send) stays, marked `unsure`, and is never typed again
on its own (docs/web-api.md, "A sentence is never lost"). When the queue
refuses a new session's first prompt, a launch that carries prompts seeds
it at launch; a CLI with no prompt argument has no such launch, so the
prompt is kept on the session's row and in Needs you, and the drain puts it
first in the queue once the queue takes it (`prompt_delivery: "kept"`). While the guard owns
the start, the drain neither relaunches the agent nor sends anything.

**Words.** Each row carries `agent_start` (`row_state`). While retrying, the
row reads "Trying again", muted and out of the bell. Its hint starts
"Couldn't start: Windows drive not answering. Trying again…". The guard
gives up when the cause can't be retried, after 4 tries, or once 150 s pass
with the drive still down. The row then reads "Couldn't start", broken, with
Try again (the offline row's Restart, worded for this). It releases the record (`revive.relaunch(release=True)` →
`person_retry`), and the tries start over. On give-up the guard raises one
needs-you To-do (`start-failed:<title>`). It names the file, says what that
means in one sentence and gives the fix. When memory reads low or critical,
it adds that being nearly out of memory is the likely cause. The To-do closes
as soon as the agent starts.

**Launch gate.** If a retryable failure named a path in the last minute and
that path's newest probe still fails, `launch_gate.decide("auto")` waits with
`why="drive"`, "waiting: the Windows drive isn't answering inside WSL
(<path>)". The hold covers every automatic start. The gate is asked before a
create has an instance or a program, and the stall is machine-wide. The hold
lifts at the first passing probe, or a minute after the last failure. A
person's start is never held.

### Asleep after a shutdown

The laptop was turned off with agents running; the next morning every session
read "Offline" though nothing was broken. So `hold_on_boot` holds only what
looks like a crash, and puts the rest to **sleep** (`web/core/sleep.py`, reason
`shutdown`): painted **Asleep** ("the computer was turned off or restarted"),
outside the Offline count and Start all, no bell, not in `announce_held`'s
count, and woken — resuming the conversation — when a person opens it or sends
it something.

- **The rule.** Exit marker 137 / 143-after-OOM / another unnatural code →
  held, whatever else. No marker or a hang-up (129) — the marks a power-off
  leaves, and ALSO the marks an abrupt WSL/VM death under memory pressure
  leaves — is decided by `revive.stop_evidence`: the last
  `STOP_WINDOW_SECONDS` (300 s) of `logs/memory.jsonl` before this boot,
  measured back from its newest line however old (`memory_watch.tail`, which
  reads the rotated `.1` too), replayed through `memory_pressure.replay` with
  120 s of lead-in. Any line in the window that reads `low` / `critical`
  (replayed, or as logged live), shows an OOM kill, or — the very last line —
  had distress `pending` makes it a crash: held with `memory was running out
  when it stopped`. Otherwise: asleep. Computed once per boot.
- **Which way it fails.** No history at all (a fresh install, the sampler
  off, a box with nothing to read) reads as an ordinary shutdown: holding
  every session after every power-off is the confusion this replaced, and the
  sampler runs wherever memory can be read, so a machine that ran out has the
  lines that say so. An unreadable history reads the same way.
- **The clean-stop marker.** The lifespan's orderly shutdown writes
  `<config dir>/clean_stop.json` (`{at, pid}`; not under pytest). It is
  supporting evidence only: a history that ends more than the window before
  the last orderly stop (the sampler stopped writing while the server ran on)
  says nothing about the stop and reads as no history; a history that ends in
  distress holds whatever the marker says (systemd stopping the server over
  an OOM kill is an orderly stop too). Its absence means nothing — a laptop
  powering off kills WSL with no orderly stop.
- **Only a person wakes it.** `sleep.ensure_awake(person=…)` (default
  `not auto`): a terminal attaching, `/send`, Send now and the Wake chip are
  a person; the queue drain (its prompts stay parked — it never even asks the
  launch gate), the mailbox lane and `delivery: "now"` (the message stays in
  the inbox), MindFlock's composed messages (queued), a flight step (queued)
  and a wake saved in the launch gate by an earlier run are not, and get
  `sleep.BOOT_WAITS`. A boot therefore never starts an agent off its queue —
  that would be `revive_on_start` by the back door. Once a person woke it, it
  is an ordinary session.
- **The terminal wake is gated.** Opening a pane wakes a sleeper through the
  launch gate (`ensure_awake(auto=True, person=True)`), so a grid of nine
  sleepers restoring at once starts them one at a time as memory, the agents
  still warming and the stagger allow; a wait closes the socket **4410**
  with `{waiting_for_memory: true}` and the pane says "Waits · memory"
  with **Start anyway** (`POST /api/launch-gate/{title}/start`), checking
  again every 5 s. This holds for every sleeper, not only boot-sleepers.
- **Cut off mid-turn.** The boot reads `died_mid_turn` *as of the previous
  run's last sign of life* (its last history line or a later clean stop —
  `read_activity_marker(now=…)`, so a night off does not age the `working`
  marker past its 6 h freshness) and stores `mid_turn: true` in the sleep
  record. Its wake (`sleep.woke`, whoever caused it) puts revive's
  `CONTINUE_PROMPT` at the front of the prompt queue; an idle one gets
  nothing. `CONTINUE_PROMPT` is `send_outcome.CONTINUE_AFTER_RESTART`:
  attributed (`[MindFlock note: sent automatically by MindFlock, not typed by
  the person]`) and safe to send twice — it asks the agent to check whether
  its most recent action completed and not to repeat it. A queue that still
  holds the older wording counts it as the continue already waiting. Flights read such a sleeper as offline, not as a finished turn.

### The background revive sweep (opt-in)

With `general.revive_on_start` on, the server also runs a **background revive
sweep** (`web/core/revive.py`):

- **When.** Once per boot, registered by the lifespan, *after* the boot quiet
  window (`_BOOT_QUIET_SECONDS`, 30 s) so the notification settle logic sees the
  revives as real transitions instead of being flooded during startup. Gated by
  `general.revive_on_start` (unset = **off**); `POST /api/server/revive-all`
  runs the same sweep on demand — a person's Start all, which also starts
  sessions held offline. Never registered under pytest — `ENGINE` is the
  developer's real state there, and the sweep launches agents.
- **Who.** Every session whose persisted status says its agent was running
  (`Running` / `Ready`). Skipped, each with a reason in the summary: `paused`,
  `still provisioning` (`Loading`), `peer-shared` (relaunched by the peer
  service), `workspace missing`, and `usage limit` (a hold the prompt queue
  armed, or the provider's own live meter reading a spent window — the queue
  resumes those when the window reopens), and `sleeping` (put to sleep on
  purpose, see [Sleeping agents](#sleeping-agents): a reboot must not wake
  every sleeper at once), and `held offline` (unless the sweep is a person's
  Start all). A session whose agent tmux is still alive (a server restart that
  left tmux up) is counted as *already running*.
- **How.** Through `_ensure_agent_session` itself — the same path as the
  Restart chip, so there is one launch rule (resume after a crash, fresh after a
  clean quit). Oldest-first by last activity, at most **two** launches in
  flight, with a 1.5 s gap per slot; the skip rules are re-checked right before
  each launch. Each landed revive republishes the session's row, which emits
  `session.status_changed` / `session.activity_changed`, so the rail turns from
  Offline to Working/Idle by itself.
- **Memory.** Relaunching every agent straight after the OOM killer took them
  down is how it happens again, so before each launch the sweep reads
  `backend.memory_pressure` (see [Memory guard](#memory-guard)). While it reads
  low it waits up to 120 s for headroom; if none comes, the rest of the sweep is
  skipped as `low memory` and those rows stay Offline for a later Restart.
- **Continue.** A relaunch resumes the conversation, not the turn the agent was
  in: it comes back parked at its prompt. When the agent **died mid-turn** —
  not asleep, no live tmux, an unnatural exit (the same provider rule that
  makes the relaunch resume), a CLI that can resume (`resume_flag`), not in
  place, and
  its hook marker last said `working` (a turn began and no `Stop` /
  `SessionEnd` followed; a SIGKILL fires neither; over 6 h old reads as no
  signal) — `revive.relaunch` puts a short *continue where you left off* at the
  **front** of its prompt queue. The queue sends it once the CLI has drawn its
  prompt and settled idle, never over a dialog or a person typing; it is an
  ordinary item, visible and removable before it goes. A queue the user paused
  with prompts in it is left alone (enqueueing would switch it back on). The
  Restart chip and the sweep share `relaunch`; the lazy revive (terminal
  attach, a sent prompt) does not continue on its own.
- **Logs.** One line per revive (`revive <title>: agent relaunched (1.2s)`,
  `… — died mid-turn, queued a continue`, or `not started (<reason>)`), one
  summary per sweep (`revive sweep (startup): revived 3, skipped 2: 1 paused,
  1 usage limit; 4 already running; told 1 to continue`).

### Saved scrollback

tmux keeps a pane's history only while the tmux server runs, and a relaunch —
after a reboot, or waking a sleeping agent — always creates a new pane. So the
server saves each agent pane's text to disk (`core/scrollback_store.py`):
every 30 s one `tmux list-panes -a` reads a fingerprint per `mindflock_*`
session (created, last output, history size, cursor), and only a pane whose
fingerprint moved is captured (`capture-pane -p -J -S -`, plain text), at most
six per pass, off the event loop, into `~/.mindflock/scrollback/<tmux
name>.txt` (mode 0600, the newest 512 KB). A clean shutdown saves every
changed pane once more. An empty capture never replaces a saved one.

Every launch goes through `core.terminal._wrap_launch_cmd`; when the session
has saved text, the wrapper first `cat`s a one-shot `<name>.replay` into the
new pane — the saved text dimmed, then a reverse-video divider "earlier
output, saved <date time> · it is not part of this run" — and then starts the
agent. It is the pane's output, never the agent's input; it stays in the new
pane's tmux history (web, phone, `tmux attach`), and the next save carries it
forward. The file is deleted with the session (a session-removed hook; close
and delete alike), and files no session has used for 14 days are pruned (a
rename leaves one behind). Off: `general.save_scrollback: false` or
`MINDFLOCK_SCROLLBACK=0`.

### Sleeping agents

An open agent window holds its CLI and one copy of every MCP server the user
configured — measured at ~250 MB of Claude plus ~500 MB of MCP servers per
window — for as long as it is open, idle for hours included.
`web/core/sleep.py` gives that memory back and brings the agent back when
someone needs it.

- **Sleep.** The session's *agent* tmux session is killed (the CLI, its MCP
  servers, everything in that pane; the shell pane is left alone), and
  whatever of that process tree outlives the hangup gets SIGTERM after 3 s,
  then SIGKILL (a pid is signalled only while its start time still matches).
  The row, worktree, branch and conversation stay. A sleep record —
  `~/.mindflock/sleeping.json`, `title -> {since, reason: idle|memory|manual,
  freed_mb}` (`freed_mb` = the tree's PSS just before the kill) — is written
  *before* the kill, so no reader ever sees the dead agent unrecorded, and the
  exit code the hangup left is cleared. Killing the whole tmux session (not
  just the pane's process) makes the wake the ordinary path: a dead agent
  session is what `_ensure_agent_session` already brings back.
- **What the record changes.** `_ensure_agent_session` relaunches a sleeper
  **resuming** (claude: `--resume <this window's id>` from thread markers —
  never "the newest transcript in the folder", which a sibling window on the
  same folder could own; a provisioned launcher's `--continue` in its own
  worktree), whatever exit code is on disk, and its launch ends the sleep. The
  revive sweep skips it (`sleeping`), `died_mid_turn` is False (no
  *continue* prompt: it was not mid-turn), and the state emitter records its
  `offline` reading as `sleeping` and announces neither the sleep nor the
  wake back to an idle prompt (no "agent offline" bell row, toast or push);
  any other move out of it (a dialog after the wake, a turn starting) is
  announced with `old: "sleeping"`. The row's `sleeping` field carries the
  record; its `activity` stays `offline`.
- **When.** A background sweep every 60 s (after the boot quiet window; off
  under pytest and with `MINDFLOCK_SLEEP=0`) sleeps up to three sessions per
  pass, longest idle first. All of these must hold (each refusal has a name,
  `sleep.V_*`):
  - the CLI can resume (`launcher_spec().resume_flag`) and the session owns
    its workspace (not in place, not peer-shared); started, not paused or
    provisioning; its workspace exists; and when another window works in
    the same folder, the wake can name *this* window's conversation (a
    recorded thread id, and no provisioned launcher, whose resume is always
    `--continue`) — otherwise it would resume the folder's newest
    conversation, which may be the sibling's;
  - its turn has **ended**: the row reads `idle`, the CLI's own hook marker
    is not `working`/`clarify`, an uncached re-probe still reads `idle`, an
    agent (not a bare shell) holds the pane and no dialog is on screen;
  - no background job (the row's `background`, re-read live) — a job the
    agent left running past its turn keeps it awake until the job ends,
    however long that is, rather than killing the job;
  - nothing waiting for it: an empty prompt queue (any items, even in a
    paused queue), no pending mailbox message, setup not running;
  - nothing depending on it: not a team-run member or lead, no fast-track
    chain mid-flight, no child of it busy (working, on a prompt or a limit);
  - nobody looking: no terminal websocket attached (`ownership.terminals`)
    and no tmux client attached from outside this server (`tmux
    list-clients`, minus the server's own children — its web terminals,
    counted above, and the PTY the engine keeps attached to every session it
    started — so `mindflock attach`, a raw `tmux attach`, SSH all count);
  - quiet for the threshold, by every clock: since the activity reading last
    changed, the last human keystroke (web or raw tmux client), the last
    queue or mailbox send, and the last wake.

  The threshold is `general.sleep_idle_minutes` (unset = 45; `0` turns
  off the everyday sleeping). **Under memory pressure** — `memory_pressure`
  low or critical — it is `general.memory_sleep_minutes` (unset = 5; never
  above the everyday wait when that is on; `0` = never sleep for memory),
  which applies even with everyday sleeping off. Those sleeps record
  `reason: memory`; longest-idle first is what frees the most stale memory
  soonest. A pass that sleeps any for memory emits ONE `system.sessions_slept`
  event — the notify rule **Idle agents are put to sleep to free memory**
  (on by default): *"Memory is low: 2.1 GB free of 20.0 GB (10%), so 2 idle
  agents were put to sleep: a, b. They wake on your next message."* An agent mid-turn is never a candidate at any level (the *turn not
  ended* / *not idle* vetoes). `POST /api/instances/{title}/sleep` and `mindflock
  sleep` sleep one now: every rule above except the timing ones.
- **Wake.** `sleep.ensure_awake(inst, title, why)` is the one helper: it
  relaunches through `_ensure_agent_session` and opens the prompt queue's
  20 s post-boot grace, so nothing is typed into a CLI that has not drawn its
  prompt yet. Every path that types into a session goes through it when the
  session is asleep: the terminal websocket (opening the session — web,
  phone, desktop), `/send` and MindFlock's own composed messages
  (`_deliver_to_agent`: the text goes on the queue — at the front for a
  person's send — instead of being typed; an unsubmitted paste, or a looping
  queue, just wakes it and answers 409 `waking`), the queue's Send now (the
  item moves to the front), the queue drain (a queued prompt reads `offline`
  and is relaunched), the mailbox lane and `delivery: "now"` (the one boot
  the lane does: an MCP `send_message` to a sleeper wakes it, and the lane
  types it once the CLI is idle), `POST /api/instances/{title}/wake` (the
  rail's **Wake**) and `mindflock wake` / `mindflock attach`. Each wake logs
  `wake <title>: <why> (asleep 52m)`; each sleep `sleep <title>: idle after
  47m idle — freed ~780 MB`.
- **Keys.** Everything is keyed by session title, so duplicate windows on one
  folder and branch (`foo`, `foo-copy`) sleep and wake independently, each
  back into its own conversation. Remote `device::title` rows are never swept
  from here; opening one wakes it on its own device.

### One model runs out

A plan can run out of ONE model while it still has room overall. Claude Code
then answers every prompt with a notice instead of a turn:

```
⎿  You've hit your individual spend limit · run /usage-credits to ask your
   admin for a higher limit · your Fable limit resets Nov 30 at 11pm
   (America/New_York)
```

It is not the plan's limit screen, so the session reads as idle, and its
queue, its route and its orchestrator's messages all stop there until the
date. The model-downshift sweep (`backend/web/core/model_downshift.py`, every
15 s, one server per config dir via the `model-downshift` lease) does what
you would: it types the switch to the next model down (`/model opus`), then
one line telling the agent why and to carry on with the request that
bounced, and emits `session.model_downshifted` (a toast: *Switched “api” from
Fable to Opus: Fable is used up until Nov 30 at 11pm*). A limit on the new
model steps down again; the bottom of the ladder stays put.

It acts only when the newest notice on the session's screen is the CLI's own
(on a Claude Code screen, a `⎿` block that starts with it: "⎿  You've hit
your …"; an agent's reply, the person's prompt or a command's output that
merely quotes one does not count), a limit that NAMES a model of its provider's ladder (`BaseProvider.model_ladder`,
`model_limit`; Claude: Fable → Opus → Sonnet → Haiku) with nothing after it
but the prompt — no reply, no "Set model to …" — the agent is idle, no dialog
is up, nobody typed into it in the last 30 s, and it was not switched away
from that same model in the last 5 minutes (a switch that did not take is
retried after that, never in a loop). An account-wide limit names no model:
that is the prompt queue's limit hold, untouched. A TOML provider opts in
with `[usage] model_ladder = ["big", "small"]` and `model_switch = "/model
{model}"`. Off with `general.model_downshift: false` (Settings → Agent
teams) or `MINDFLOCK_MODEL_DOWNSHIFT=0`.

**Every launch remembers.** A limit notice the sweep reads is recorded in
`~/.mindflock/model-spent.json` (`backend/providers/model_spent.py`): that
model, used up until its reset ("resets Nov 30, 1am" → Nov 30 01:00 in the
printed zone; 5 hours when the notice gives no readable reset), per account
(keyed by `BaseProvider.model_default_file`, so two Claude accounts keep two
allowances). Until then, every launch whose model would be the spent one
starts on the next one down instead of bouncing off the same notice first:
a new session, a spawned worker, a route step, a wake from sleep, a restart
and a `--resume` all get `--model opus` (`BaseProvider.model_launch_args`).
The flag rides with the auth-profile flags (`launch_script.profile_overlay`,
which every launch path asks for), so a session's own `--model` (it comes
later and the CLI takes the last) and a profile's model pin win, and a launch
with local models on is never touched. The model a launch "would be" is the
`model` in the CLI's default file, else the top of the ladder (the plan's
default). Once the reset passes, launches are back on it by themselves.

Claude Code's `/model opus` also SAVES the model as your default for every
new session ("Set model to Opus 5.5 and saved as your default for new
sessions"), which would leave all new sessions on Opus long after Fable is
back. The sweep notes the `model` key of that settings.json (the session's
account profile's config dir, else `$CLAUDE_CONFIG_DIR`, else `~/.claude`;
`BaseProvider.model_default_file`) before it types, and puts your own value
back right after, watching it for a minute in case the CLI writes late. Only
that key is touched. A model chosen with `/model` outranks the settings
default in a running session, so the restore never switches the session
back.

### Memory guard

A big job — a team run, an orchestrator fanning out workers, a ticket queue
draining — can start agents faster than the machine holds them: each is a node
CLI plus whatever it runs, and once RAM runs out the box swaps (on WSL a
disk-backed swap that stalls everything) and the OOM killer takes agents down
mid-turn. `backend/memory_pressure.py` (stdlib only; the pipeline process
imports it too) returns `ok` / `low` / `critical` (`unknown` only where
memory cannot be read at all, which never gates: Linux and WSL read `/proc`,
macOS its kernel's pressure level plus the swap-in rate, native Windows an
available floor; on a Mac "warn" alone is `ok`, and reads `low` with
available under the low floor or 1 MB/s or more coming back from swap —
`GET /api/system/memory` in [web-api.md](web-api.md)). The level reads **distress**,
not a share of "available": until 2026-11-10 it was mostly MemAvailable as a
share of RAM (low at 15 %, critical at 7 %) plus Windows' raw available, and it
read critical at 9.7 of 24 GB used with PSI at 0.2 % and no swap-in. `low`
means distress is near (automatic starts wait); `critical` means the machine
is in trouble (held, it lets the shield put idle agents to sleep).

| Signal | low at | critical at |
|---|---|---|
| PSI `full avg60` (`/proc/pressure/memory`) — every non-idle task stalled | ≥ 5 % | ≥ 15 % |
| PSI `some avg60` — at least one task stalled | ≥ 20 % | ≥ 50 % |
| Swap-in rate (`pswpin` in `/proc/vmstat`, over the last ~60 s), **when it is felt** (below) | ≥ 256 pages/s (~1 MB/s) | ≥ 2048 pages/s (~8 MB/s) |
| OOM kills (`oom_kill` rising in the last 5 min) | any | any, plus another signal past its low *entry* line |
| `MemAvailable` (`/proc/meminfo`) | ≤ 8 % of `MemTotal` (`general.memory_low_pct`) or ≤ 1.5 GB | ≤ 4 % (`general.memory_critical_pct`) or ≤ 1 GB |

**A swap-in rate counts only when it is felt** (`memory_pressure.swapin_felt`):
PSI at half that level's own entry line (`full avg60` ≥ 2.5 % or `some
avg60` ≥ 10 % for low; ≥ 7.5 % or ≥ 25 % for critical), or `MemAvailable`
within three times that level's floor. Pages coming back from swap with GBs
available and nothing stalled are a capped job's own pages or an idle agent
being used again, not a machine in trouble: on 2026-12-11 the level read
critical for 46 of 100 minutes on swap-in alone (12-40 MB/s) with 8-14 GB
of 26 available and PSI `full` at 0.5-6 %. A kernel with no PSI keeps the
rate as a signal of its own.

Swap merely **in use** is not a signal (cold pages parked there cost
nothing); reading them back at a rate is. An OOM kill alone is only `low`:
the counter also counts kills inside a memory-capped cgroup (a test suite in
its own scope), which say nothing about the machine. The "other signal" that
makes it `critical` must be past an entry line: a reading held only by the
recovery band (PSI some at 11 % after the kill itself made the level `low`)
does not count — through 0.14.7 it did, and one kill read `critical` for the
whole 5-minute window with half the RAM free. The available floor is
genuinely small: under ~1 GB one agent starting or a test run pushes the
kernel into direct reclaim and swap whatever the box; the share keeps the line
proportional on a big box. The two shares are settings (per device, never
synced; `0` drops the share, leaving the floors and the other signals); the
rest is fixed.

**Sustained.** A reading past a line raises the level only once every reading
for 30 s (`SUSTAIN_SECONDS`) has pointed at least that high; until then the
snapshot carries `pending` (the level it is heading for) and `why`, and
`level` stays where it was. One bad sample moves nothing. Stepping back down
is immediate once every reading clears a recovery line a margin beyond the
entry one (share + 2 points / 2 GB / some 10 / full 2 / swap-in 64 pages/s to
leave `low`; share + 2 points / 1.5 GB / some 30 / full 8 / swap-in 512
pages/s to leave `critical`), so a box hovering at a line doesn't flap.

**macOS: a burst of swap-in is not pressure.** The swap-in rate is an average
over a minute, so one burst fills it: at warn pressure, going back to an app
that was swapped out reads 100 MB in a few seconds, which is 1.7 MB/s for the
next minute. That read `low` and held automatic starts on a Mac with nothing
wrong. On a Mac, entering `low` on swap-in now also needs both halves of that
minute to have swapped at a quarter of the line or more
(`swap_in_steady_mb_s`, the lower of the two halves' rates; `null` until
there are 20 s of history, which reads as not steady). Leaving `low` is
unchanged. The launch budget's swap penalty goes by the same figure.

**Explained.** The snapshot's `why` lists the signals that set the level in
plain words, and `describe()` (every refusal, the banner's message, the
shield's log, a person's start dialog, the banner's reason line under its
GB numbers) joins them: *memory is critical: processes stalled on memory
34% of the last minute*, *memory is low: swapping 1.6 MB/s back in from
disk*, *memory is critical: Windows commit charge is at 98% of its limit
(55.8 GB of 60.0 GB)*. A reading is cached for 2 s, and the level is per
process: the ticket pipeline keeps its own, so it and the server can briefly
disagree near a line.

`memory_pressure.replay(rows)` runs the rule over `~/.mindflock/logs/memory.jsonl`
history (each line's `system` dict) for a back-test; the sampler logs every
signal the rule reads (`psi_*_avg60`, `swap_in_mb_s`, `swap_in_steady_mb_s`, `oom_kills`,
`host_headroom_mb`, `host_commit_pct`, `host_pages_in_median`, `pending`,
`why`), so the replay of newer history is exact. Older lines lack MemFree,
commit and paging, so the back-test of 2026-11-10 approximated (PSI avg60
from the logged avg10s; WSL reusing half its available, where 81 % was
measured that day). Over 2026-11-08 to 11-10 (4,596 samples) the old rule
read 1,032 `low` and 421 `critical`; the new one 99 `low` and 44 `critical`
(the 44 on 11-08: PSI `full` at 50 %+ with 1.5 GB available, a real thrash).
Of 11-10's 243 samples the old rule read 96 `low` and 44 `critical`; the new
one 239 `ok` and 4 `low` (a real 12–19 % full stall during a 3 GB
`memory.reclaim`).

**Windows under WSL.** A WSL2 guest sees only its own VM: Windows can be
paging its own apps out while `/proc/meminfo` still reads plenty, because the
VM has grown into everything `.wslconfig`'s `memory=` allows and Windows
cannot take memory back from it. Inside WSL the web server starts
`backend/host_memory.py`: ONE long-lived `powershell.exe` printing, every
10 s, Windows' available physical memory
(`Win32_OperatingSystem.FreePhysicalMemory`, free + standby) and total, and
from `Win32_PerfFormattedData_PerfOS_Memory` the commit charge, the commit
limit and `PagesInputPersec` (`mem <avail kB> <total kB> <committed kB>
<limit kB> <pages/s>`; without perf counters the short `mem <avail> <total>`
line still goes, and the parser takes both). A daemon thread reads it. The
host has its own level, sustained on its own, and the level is the **worse**
of the guest's and the host's, so everything below (spawns waiting, the
launch gate's budget, a person's start asking) acts on a Windows in distress
too — except the [memory shield](#memory-shedding-before-it-bricks), which
sheds only on the guest's own critical. Windows' raw
available is **not** a signal — it swung between 0.7 and 3.4 GB within
minutes on 2026-11-10 with nothing short. The host's signals:

| Signal | low at | critical at | leaves low / critical |
|---|---|---|---|
| Commit charge / commit limit (at the limit an allocation fails) | never — a WSL VM commits its whole `memory=` size, so 75-85 % is normal | ≥ 97 % | — / ≤ 94 % |
| Hard paging (`PagesInputPersec`, the median of the last 6 readings) | reported only (`pages_in_median`) — never a level by itself: it counts file-backed reads too, and read 30-100 MB/s on 2026-11-10 with WSL barely stalled | — | — |
| Headroom (below) | ≤ 2 GB | ≤ 1 GB | ≥ 3 GB / ≥ 1.5 GB |
| Windows' own available | — | ≤ 256 MB | > 512 MB |

The median, not the mean: one 20000 pages/s spike (an app starting, a scan)
would hold a mean over the line for the whole minute. With GBs available,
page-ins are cold file reads, not memory being evicted and read back. The
**headroom** (`memory_pressure.host_headroom`) is a floor only:
Windows' available plus what the guest can reuse out of memory the VM already holds
(MemAvailable − MemFree: its page cache). Windows counts those pages as used,
but a new agent that reuses them costs Windows nothing — on 2026-11-10
Windows read 0.8 GB free of 31.4 GB with ~11 GB of WSL page cache, and every
start and the accurate voice pass were held back with nothing short. Freeing
that cache does not hand it back to Windows soon (a 3 GB `memory.reclaim`
moved Windows' available by nothing in 30 s). Only when Windows' own
available is at or under 256 MB does it read critical whatever the guest
holds. When the guest is critical too, the shield frees the bigger of the
two shortfalls, the host's measured on its headroom under the 2 GB floor
(`host_low_line`); the launch budget is
capped by that headroom over the same floor. The snapshot carries `host`
(with `guest_reusable`, `headroom`, `headroom_pct`, `commit_pct`,
`committed`, `commit_limit`, `pages_in_median`, its own `level`, `pending`
and `why`) and `guest_level`; refusals name the Windows signal when Windows
is the cause (*Windows has only 0.9 GB to give (0.9 GB available, 0.0 GB WSL
can reuse)*). A reading older than 45 s is ignored (never a
gate); the loop exits when its pipe breaks and restarts with a backoff that
doubles from 15 s to at most 300 s. If no `powershell.exe` is found the reader
stops for the life of the process. `MINDFLOCK_HOST_MEMORY=0` turns it off; the
ticket pipeline and the tests never start it, so the pipeline's level is
always the guest's alone — while Windows is short it can read `ok` where the
server reads `low`, for as long as the shortage lasts, not just near a line.
Each server process runs its own loop: two servers on one state dir (`:8765`
and `:9000`) mean two resident `powershell.exe`. The loop only notices its
pipe is gone on its next write, so after a hard kill (`SIGKILL`) of the server
it lingers up to one more interval (~10 s).

While the level is `low` or `critical`:

- **Agent spawns wait** — `POST /api/instances` with `spawned: true` (the
  MCP's `spawn_session`) and an agent's `POST /api/tickets/start` (the MCP's
  `spawn_ticket_session`) are queued in the [launch gate](#launch-gate) and
  answered 202 `queued: waiting for memory`. A person's New asks first
  (below); a team run's own members are paced by the run's planner.
- **Team runs start no new lines** — the planner holds queued tasks exactly
  as it does for a usage limit (a task marked `start_now` still starts); the
  run's `waiting_for_memory` puts a *memory* badge on its rail header.
- **The ticket pipeline holds its next launch** (`session_runner`), logging why
  every 5 minutes; after 30 minutes it starts anyway with a warning, so a
  misreading can never stall intake for good. The reading is taken only after
  the launch spacing (60 s from the previous automatic launch coming up,
  `MINDFLOCK_LAUNCH_SPACING`): a new session takes most of a minute to reach
  full size, so a reading right after a launch says nothing about it. On
  2026-11-04 one PR scan launched a review per PR back to back, every one past
  an `ok` reading, and ran WSL out of memory.
- **The revive sweep waits**, as above, and hands what it can't start to the
  launch gate's queue. A person's single Start asks first (below).
- **Idle agents sleep sooner** — after `general.memory_sleep_minutes` (5)
  idle instead of `general.sleep_idle_minutes` ([Sleeping agents](#sleeping-agents)),
  longest idle first, giving back their CLI's and MCP servers' memory, with
  one notice per pass naming them.
- **The server sheds its own background work** (`server._memory_low()`):
  the per-session probe pool narrows from 8 threads to 2; the PR, merge-state
  and review lookups serve their cached answer past its TTL instead of
  forking `gh` per branch per minute (a forced lookup — a person pressing
  something — still asks); Ctrl+F's background pre-indexing skips its pass
  (Ctrl+F still indexes on demand). Voice is **not** shed: the local speech
  models stay loaded and still load on demand whatever the level reads
  (`speech.shed_for_memory` drops nothing — [Voice is left
  alone](#memory-voice-is-left-alone)); they go only by the time-based idle
  unload.

### CPU distress and long commands

On 2026-12-14 an 8-core laptop crawled at load average 34, with processes
waiting for a CPU 79 % of the time, while the memory gauge read a calm
"8.1 / 25.4 GB". The cause was two agent shell commands that had run for ~20
minutes: a `grep -r` over the whole home folder and a `find /` that also
walked the Windows drive over 9p. Their shells had exited, so both hung off
`systemd --user` and nothing tied them to a session.

**The CPU reading** (`backend/cpu_pressure.py`) is the gauge's second line.
Its level comes from `/proc/pressure/cpu`, the `some avg60` share: *busy* at
40 %, *overloaded* at 70 %, stepping down only below 25 % / 55 %. The load
average alone is not used where PSI exists, because on Linux it also counts
tasks blocked on I/O. Without PSI (macOS, an old kernel) the load per core
stands in: busy at 2, overloaded at 4. With neither (native Windows) the
level is *unknown* and nothing shows.

**CPU does not hold starts.** An agent CLI costs about 0.1 core while it
starts and 0.3–9 % of one core afterwards (measured on 11 live agents on
2026-12-14), so holding starts back frees almost nothing. CPU starvation
slows everything but, unlike a full memory, kills nothing. The one effect on
the launch gate: while the CPU reads *overloaded*, automatic starts keep the
full 20 s stagger instead of the short one. The other way round, while the
CPU is idle (PSI `some avg60` under 10 %) with memory ok and room for 3+ more
sessions, there is no stagger at all: a burst of automatic starts goes at
once, each counted as warming, until the room falls under 3. A person's start
is never asked.

**Fair share** (`backend/web/core/fair_share.py`, [scheduling.md](scheduling.md))
acts on what this reading and the long-command watch find. While the CPU is
busy, it lowers the systemd `CPUWeight` of the agent scopes whose commands
kept the CPU busy for minutes (a share, never a cap). It raises the weight
of a scope in its first five minutes, and puts each agent CLI ahead of its
own jobs. Under memory distress, it puts a soft `MemoryHigh` on the biggest
slowed or idle split scopes. Everything goes back when the pressure passes
and at every server start. When an automatic start would queue for lack of
room, the gate asks device placement where to run it first.

**Long commands** (`backend/web/core/long_commands.py`) runs every 30 s. A
process belongs to a session through, strongest first:

1. the session's systemd scope (`mindflock-<tmux name>-<ms>.scope`). A process
   keeps its cgroup when its parent dies, so a reparented command is still
   found;
2. the pane's process tree, below the agent CLI;
3. its own environment (`TMUX_PANE` of the agent pane,
   `MINDFLOCK_SESSION_TITLE`, `MINDFLOCK_PORT_BASE`), for a command that left
   its scope. None of these is unique on the machine: a pane id like `%3` is
   unique only within one tmux server, so `TMUX_PANE` counts only when the
   process's `$TMUX` names this server's tmux socket; a process of another
   tmux server (a person's own tmux, a preview sandbox, another MindFlock)
   matches no marker; and a process that started before the session was
   created is not its (a closed session's orphan keeps a title and port
   block a later session may reuse).

The *command* is the topmost process of the session that is not the agent,
an MCP server, the pane's launcher or a persistent shell. It counts once it
has run `general.long_command_minutes` (default 5) and, over the last 30 s,
its tree used 10 % of a core, read or wrote 1 MB/s, or was blocked on I/O on
two looks running. Never counted: anything listening on a TCP port, known
servers and watchers, commands declared long (`MINDFLOCK_EXPECT=`,
`expect_background_job`), and the server's own process tree. Stop re-checks
everything against a fresh `/proc` read, then signals only that process and
its descendants owned by this user: SIGTERM, then SIGKILL after 5 s for the
same processes (same pid and start time) still alive.

### Launch gate

Every reading above is of memory *now*. An agent reads near zero the second
it starts and 350-800 MB a minute later, so a burst of starts passes every
check before any of them has grown. On 2026-11-04 that happened three ways:
Start all over 18 held sessions, an orchestrator fanning out a dozen workers,
and a PR scan launching a review per PR. The OOM killer fired three times and
WSL wedged. `backend/web/core/launch_gate.py` is the one admission gate every
agent start asks first. It answers **go / wait / refuse** from:

- **memory** (the level above);
- **agents still warming up** — every MindFlock agent tmux session created
  in the last 90 s (read from tmux's own `session_created`, so starts from
  any path and any process count), plus starts this server admitted that
  have no tmux session yet. Each still has the learned peak (below) minus
  what it reads now to come (all of it when unmeasured; ~700 MB, i.e.
  `general.agent_warmup_mb` / `MINDFLOCK_AGENT_WARMUP_MB`, with no
  measurements yet). The gate works out what memory would read once they
  have grown, and that projection counts like the level;
- **the budget** — how many more sessions fit, at what one has been
  *measured* to cost (below). An automatic start waits while the room is 0,
  checked after the cap. A person's start is never asked over the budget or
  the warming projection (since 0.14.3): only over the level now;
- **live agents** against a machine-wide cap (`general.max_live_agents`,
  the `MINDFLOCK_MAX_LIVE_AGENTS` env var wins; default one per 1.2 GB of
  RAM, 16 on 20 GB; `0` = no cap). The cap applies to automatic starts only.
  Both settings are per device and never synced.

#### Spawn intent: who asked

Every queued launch also records **who it is for**
(`backend/web/core/spawn_intent.py`): `person` / `command` (a person's click
or command) or a system start — `restore` (the revive sweep after a restart),
`schedule`, `route`, `pipeline`, `agent` (an orchestrator's worker),
`queue` (a queued prompt or message waking a session). Callers may pass
`intent=`; otherwise it is read from the gate's `kind` and `source`. Only a
caller can say a person asked.

- A person's start is **never queued or refused** by the memory gate:
  `gate_auto(..., intent="person")` answers go, and `enqueue(...,
  intent="person")` starts it at once (`started: true`). The confirm/refuse
  flow for a person (`person_refusal`, *start anyway*) is unchanged — it
  warns.
- A system start the queue refuses (`QueueFull`) is **recorded**:
  `launch_gate.refused()` and `GET /api/launch-gate`'s `refused` (last hour)
  list `{title, kind, source, intent, intent_label, at, error}`.
- A refused **automatic restore** also holds its session offline (reason
  *"its automatic restore was refused (too many starts waiting for
  memory)"*) with its **resume command** (`held_resume`, e.g. `cd
  '<worktree>' && claude --continue`, from the provider's `resume_flag`), so
  it shows on the session as held, never silently dropped, and raises ONE
  To-do (`key: "restore-refused:<title>"`, `needs_you`) naming the session
  and that command; a second refusal updates the same item, and releasing
  the hold (the person's Start) checks it off. The revive sweep
  says who asked: an automatic sweep queues with `intent="restore"`, a
  person's **Start all** with `intent="person", paced=True` — it waits its
  turn for memory like any start (the person was asked first) but is never
  refused (`QueueFull` cannot happen to it).

Queued records and the persisted queue carry `intent`; `_public` adds
`intent` and `intent_label`. The memory gauge and levels are unchanged.

#### Memory: admission by measured cost

The budget (`launch_gate.budget`, `GET /api/memory/capacity`) replaces a guess
per agent with what this machine's sessions really take:

```
room = floor((available − reserve − penalties − to_come) / session_mb)
```

- **`session_mb`** — what one more session's **agent** costs: the 75th
  percentile of the steady `agent_mb + mcp_mb` the memory sampler measures
  per session (the agent CLI and the MCP servers it started; the sampler is
  `core.memory_watch`, read through the `launch_gate.set_agent_sizes_source`
  seam, else the rows' `memory.agent_mb + mcp_mb`). Not `other_mb`, what
  else runs in the session's panes (a test run, a build, a dev server):
  that memory is already out of `available` and the pressure readings, and
  counting it again as the cost of every future session double-counted it
  (2026-11-12: one session's test run moved `session_mb` 637 → 1,780 →
  1,220 → 709 MB and `room` 17 → 5 → 7 → 9 in three minutes, nothing
  opened or closed).
  So a worker that runs heavy work needs that memory on top of `session_mb`;
  it is held for only once it is running. Sessions still warming and ones
  whose agent reads under 50 MB (asleep, exited, closing) are not samples;
  sleeping, closed and other devices' sessions never are. Fewer than 3
  samples: 700 MB. Never under 200 MB.
- **`peak_mb`** — the 75th percentile of the agents' peaks (`agent_mb +
  mcp_mb`, highest since the panes were relaunched), never under
  `session_mb` nor over 2.5× it. Warming agents count at it (all of it while
  not measured yet); fewer than 3 peaks: 700 MB.
- **`reserve`** — the low floor: `max(2 GB, general.memory_low_pct of RAM)`
  (8 % by default: 2 GB on 20 GB, 2.1 GB on 26 GB). The room is what fits
  *above* it.
- **`penalties`** — swap in use while it is being **swapped back in**
  (`swap_in_mb_s` ≥ 1 MB/s; up to 10 % of RAM: pages the agents are faulting
  back, and on WSL a disk-backed swap that drags the Windows host — swap
  merely parked costs nothing; a snapshot without the rate keeps the
  penalty; on a Mac both halves of the minute must have swapped, so one burst
  costs nothing), and a **rising** PSI stall (`some avg10` ≥ 5 % and above `avg60`):
  `avg10 / 200` of RAM, at most 15 % (20 % stalled → 10 % of RAM).
- **`to_come`** — the warming agents' growth still to come.

The room is 0 while the level reads critical, and while it reads low unless
there is still room for 3 sessions (`LOW_ADMIT_ROOM`) after the reserve,
the penalties and the growth to come; it is never past the live cap. On 20 GB with 15.6 GB available, no swap-in, no stall, nothing
warming and no measurements yet: (15.6 − 2.0) GB / 0.7 GB → room 19 (the live
cap, 16 by default, then bounds it). Measured at 1 GB per agent it is 13.

What still stops a machine whose sessions really are running heavy work in
their terminals: that work is out of `available` (the room shrinks by
exactly what it takes), and the level — PSI stalls, swap-in, OOM kills, the
available floor and, inside WSL, Windows' commit charge and headroom.
`critical` holds every automatic start and refuses a person's until they
confirm, whatever the room by arithmetic. `low` asks a person, and holds
automatic starts only when that room is under 3 sessions: with clear room
left they go on one per full stagger (20 s), never the short one. (Through
0.17.0 `low` held them all: on 2026-12-11, 27 automatic starts waited 6
minutes on average, 15 at most, with 8-14 GB of 26 available, and routes
parked on "couldn't start the reviewer".) The live cap (one agent per 1.2 GB of RAM) bounds automatic
starts whatever either says.

What the room changes: an agent's `spawn_session` past it queues (`queued:
waiting for memory`, the reason saying what one more needs: *one more
session needs ~1.0 GB; only 0.4 GB is free above the reserve*); a team
run's pass starts at most `room` new lines; the MCP `whoami`,
`spawn_session` and `start_team_run` results carry `capacity: {room,
session_mb, hint}` so an orchestrator plans its worker count from it
(*room for 2 more sessions now (~950 MB per agent, plus what it runs); more
will queue*: a worker that will run a big test suite or build needs that on
top). A
person's own start asks only while the level reads low or critical, and the
dialog (`launch_gate.person_refusal`, the 409's `message`) leads with the
signals behind the level — *Memory is critical: processes stalled on memory
34% of the last minute. Starting another agent will likely freeze the
machine.* — never the room estimate (the level is always the cause; it
once read "critically low: 13.0 GB free. No room for another session" over a
stall). The 409 also carries `reason` and `capacity`.

#### Memory: shedding before it bricks

Holding new agents back does nothing for the ones already running. On
2026-11-05 the owner's PC had to be rebooted: ~10 sessions, a 5 GB app and
Voice Lab's F5 voice (4.1 GB + 1 GB swap) on 19.5 GB of WSL. The **memory
shield** (`core/memory_shield.py`, called by the server's memory watch every
10 s) acts:

- **When**: only on **sustained** critical distress of the guest. Its level
  turns `critical` only after a distress signal held 30 s (above); it must
  then read `critical` for 60 s more — or, already critical, PSI `full avg10`
  is at 25 % or past it (every runnable task stalled on memory a quarter of
  the last 10 s: a thrash under way, where waiting the minute would cost
  ~15 s of total stall). A 10 s burst with the level not critical sheds
  nothing. At most once per 90 s, so the next shed acts on readings taken
  after the memory came back. The log line names the signal: *acting on
  memory has been critical for 61s (swapping 9.5 MB/s back in from disk)*.
- **Not without a target** (`memory_shield.shed_has_target`): the minute of
  `critical` sheds only when there are bytes to free (available under the
  `low` floor), PSI `full avg60` is at its critical line (15 %), or the OOM
  killer ran. A critical with memory over the floor and nothing stalled
  sheds nobody (an idle agent's ~180 MB moves neither): on 2026-12-11 the
  shield put 29 agents to sleep in 100 minutes, each time logging "need ~0
  MB". One log line says why nobody was put to sleep. The 10 s thrash path
  above is unchanged.
- **Not for Windows alone**: a `critical` that rests only on the host's
  signals inside WSL (Windows' commit charge at 97 %, its headroom or own
  available at a floor; `guest_level` below critical) sheds nothing
  (`memory_shield.host_only_critical`). Sleeping a WSL agent frees memory
  inside the VM, which Windows gets back late if at all — on 2026-11-10 a
  3 GB `memory.reclaim` moved Windows' available by ~0 — and the commit
  charge counts the VM's whole `memory=` size; through 0.14.7 the shield put an
  idle agent to sleep every 90 s for a reading it could not move. New starts
  stay held; `shield.last_decision` and one log line say why.
- **Which**: idle agent sessions that `sleep.veto` allows with a two-minute
  idle window — never one working, asking or on a dialog, open in a
  terminal, driven by a person, typed into or woken in the last two minutes,
  holding a background job, in a team run, or with workers that are working
  or have not begun yet (still being created, waiting at the launch gate,
  or idle with prompts queued).
  Largest-and-longest-idle first (measured MB × idle time, capped at an hour).
- **How many**: only enough to bring available memory back over the `low`
  floor, counting each at its measured size (else the learned cost); at least
  one (critical from a stall, a swap-in storm or an OOM kill has no byte
  target: one at a time, the cooldown letting the next pass see the effect),
  at most six. Inside WSL the need is the larger of the guest's
  shortfall and Windows' shortfall under its 2 GB headroom floor
  (`host_low_line`).
- They are put to sleep exactly as *Put idle agents to sleep* does (Wake,
  opening or messaging one brings it back with its conversation). One notice
  (`system.sessions_slept`): *Memory critical — put 3 idle sessions to sleep
  (Wake brings them back): a, b, c*. Every decision is logged (`memory
  shield:` lines: the trigger, what was needed, the picks, what was kept
  awake and why). The episode collector (`core/memory_episode.py`,
  docs/placement.md "One notice per memory episode") folds it, with the
  other steps of the same memory episode, into one `system.memory_eased`
  bell entry when memory eases.
- `general.agent_memory.shed_idle: false` (or `MINDFLOCK_SHED_IDLE=0`)
  turns it off. `GET /api/memory/capacity` → `shield` shows the last shed
  and `shield.episode` the memory episode under way and the recent ones.

#### Memory: voice is left alone

Voice is exempt from memory gating (the owner's rule, 2026-11-10: *"I don't
want voice models off when memory gets low"*). Whatever the level reads —
`low` or `critical` — local recognition (the Moonshine fast lane and the
faster-whisper accurate pass) loads, warms (the boot warm-up included) and
transcribes; Kokoro and piper load and speak; a local voice host (Voice Lab,
or any OpenAI-compatible model server on this machine or network) is woken
and called for lines, warms, prewarms and probes (`speech.host_held_back` is
always `""`). The memory watch sheds no voice model
(`speech.shed_for_memory` drops nothing) and the shield never stops Voice
Lab's backend. A voice model still unloads after
`speech.IDLE_SECONDS` without use — time-based, never memory-based. Room is
made by shedding idle agents (above) instead.

**Automatic starts wait in a FIFO queue.** That means an agent-spawned
create, a queued prompt relaunching or waking its agent, a mailbox wake, a
revive sweep's rest, and auto-revive after a kill. A newcomer never jumps the
queue, but for what a person asked for that waits its turn (the rest of New's
lines, a paced Start all): it goes ahead of every automatic start, after the
others a person asked for, and the live-agent cap, which is for automatic
starts, does not hold it (`spawn_intent.asked`). The queue drains by itself, one launch at a time, at least 20 s apart
(`MINDFLOCK_AUTO_LAUNCH_SPACING`), as the gate allows. Past 32 waiting
(`MINDFLOCK_LAUNCH_QUEUE_MAX`) a new one is refused. A waiting session's row
carries `waiting_for_memory` (`{id, title, kind, source, parent, since,
reason, position, creates}`); the rail says **Waits · memory** on it, with
**Start anyway** on hover. An agent-spawned create that waits has no session
yet. It is listed as a provisioning placeholder row (`pending`, the one
force-starts use), so the orchestrator's `wait_for_session` and the rail both
see it. The queue is saved to `<config dir>/launch_queue.json`
(`MINDFLOCK_LAUNCH_QUEUE_FILE`) on every change. At boot each saved entry
comes back through its kind's factory (`launch_gate.register_kind`): a queued
create (`spawn` / `flight` / `schedule`, with its placeholder row), a queued
prompt's relaunch, a wake, a revive. Each waits for the gate again. An entry
whose session is gone (or no longer asleep) is dropped. An agent's queued
ticket start is not saved: its pending row does not survive a restart
either, so the orchestrator's `wait_for_session` reads it as `gone`.
Renaming a session (`core.rename_stores`, `launch_gate.rename`) moves its
waiting entry to the new name, rebuilt through the same factory (a launch
closes over the title it was queued with), and re-parents any worker still
waiting to be created under it, in the saved file too.

**A person's start asks first.** That covers New session, Duplicate, Start
(`/revive`), Start all (`/revive-all`), Resume and Wake. While the gate reads
low (now or projected), these answer **409** `{memory_confirm: true, level,
message, free, warming, live}`. The app shows its own dialog: *Start anyway*
(resend with `start_anyway: true`), *Put idle agents to sleep first* (`POST
/api/server/sleep-idle`, then try again), *Cancel*. Critical is the same
dialog with stronger words. A person is never queued and never capped. Start
all still paces its launches through the gate after the confirm.

**Paths.** Every place that launches an agent CLI, and how it is gated:

| Path | Gate |
|---|---|
| New session (`POST /api/instances`, person) | confirm |
| MCP `spawn_session` (`POST /api/instances` `spawned: true`) | queue (202 `queued`) |
| MCP `spawn_ticket_session` (an agent's `/api/tickets/start`) | queue (202 `queued`, `memory_reason`; its launch waits its turn) |
| A flight step starting a session (`create_result(auto="flight")`) | queue (the flight reads the pending row as provisioning) |
| A scheduled template fire (`auto="schedule"`) | queue. A person's Run now is not queued |
| Duplicate (`/copy`), Start (`/revive`), Resume, Wake, Start all | confirm |
| A spoken "new session" (voice) | says why instead of starting while memory is low |
| Revive sweep (boot / Start all's rest) | paced by warming; the rest queued |
| Auto-revive after a kill (`revive.auto_tick`) | holds while the gate says wait |
| Prompt-queue drain relaunching or waking its agent | queue |
| Mailbox delivery waking a sleeper | queue |
| Team runs | the planner holds new lines on memory, warming or the cap (`decide(...)["why"]`), and a pass starts at most `launch_gate.room()` new ones |
| Ticket pipeline (`ticket_ingestion.session_runner`, another process) | its own wait loop on `launch_gate.decide` (memory, warming, cap), capped at 30 min |
| The phone (`/m`): Restart, Wake, Resume, New session | confirm (its ask sheet, Start anyway) |
| A terminal attach / Send waking a sleeper | not gated (a person's action) |

A queued create runs *gated*: its own older memory check
(`session_create.memory_refusal`) is skipped, so **Start anyway** on a queued
worker starts it even while memory still reads low.

**A squeeze must not wedge the server.** On 2026-11-04 the server twice kept
its listen sockets but answered nothing for minutes (the accept backlog full,
~190 % CPU, every thread on a futex): the signature of the process thrashing
— whichever thread holds the GIL takes a major page fault, and every other
thread, the event loop's included, waits on the GIL behind it. Three things
keep it answering, and say why when it doesn't:

- **The ticks have their own pool.** The always-on loops (instances, state,
  dialog watch, Ctrl+F index, red zone, sleep) run on `server._BG_POOL` (6
  threads, `mf-tick-*`) via `_in_bg_pool`, not on asyncio's default executor
  (12 threads) that every request handler's `await asyncio.to_thread` waits
  on. A tick stuck on a slow child can delay other ticks, never a request.
- **Less to page in** — the shedding above: fewer threads and children
  touching memory at once, and the server's largest allocation released.
- **A stall writes itself down** (`core/loop_watchdog.py`). The loop stamps
  a heartbeat every second; a daemon thread checks it, and when it is 10 s
  old (`MINDFLOCK_LOOP_STALL_S`) appends to `<config dir>/logs/stacks.log` a
  header — time, how long, memory level / available / PSI, load, the
  server's RSS and thread count — then every thread's stack (`faulthandler`),
  again every minute of a long stall, and an "answered again after N s" line
  when it recovers. `MINDFLOCK_LOOP_WATCHDOG=0` turns it off. `kill -USR1
  <server pid>` still dumps on demand (no header) into the same file.

The server's memory watch polls every 10 s, logs each level change and emits
`system.memory_changed`. It starts from `ok`, so a server that boots already
low emits `ok → low` on its first reading; `unknown` never emits. The web UI
polls `GET /api/system/memory` and shows a notice while the level is low.
`MINDFLOCK_MEMORY_GUARD=0` forces `unknown`, which turns it all off.

**The guard gates agents, not their work.** The OOM it was built for turned out
(measured 2026-10) to come mostly from inside sessions that were already
running: pre-commit hooks running `pytest -n auto` suites (~1.2-1.5 GB per
xdist worker), a documentarian starting more agent CLIs, an indexer — ~8 GB per
commit, with several agents committing at once. Nothing above holds those.
[`mindflock slot`](cli.md#mindflock-slot---pool-name---max-n---timeout-secs---no-wait-memory----cmd-args)
does: a repo prefixes its heavy hooks with it, and those commands take turns
for N machine-wide slots (`general.heavy_slots`; 1 below ~32 GB of RAM) and,
once holding one, wait (capped at 10 min) for this same reading to leave
`low`. It is a flock-based semaphore in `~/.mindflock/run/slots/` that needs no
server; `GET /api/system/slots` shows who holds and who waits, and the memory
notice adds a line for them while it is up.
#### When the OOM killer fires anyway: agents go first, and come back

**Agents are the preferred victims.** On 2026-10-14 the kernel killed the
MindFlock *server* (2.1 GB, the biggest single process, `oom_score_adj` 0)
rather than the 1.3 GB pytest workers agents had started — and every agent
went down with it. Every agent launch now raises its own `oom_score_adj` to
`launch_script.OOM_SCORE_ADJ` (500) before it starts the CLI, with one
statement (`launch_script.oom_score_line()`:
`{ echo 500 >/proc/self/oom_score_adj; } 2>/dev/null || :` — silent where
`/proc` is missing, i.e. macOS). The score is inherited across fork and exec,
so the CLI, its MCP servers and everything the agent runs carry it. The kernel
picks the process with the highest *badness* — its memory plus `adj/1000` of
RAM+swap — so at 500 any agent-tree process outranks the server, and the
largest of them (the runaway test run, usually) goes first; often the agent
itself survives and just sees its tool call fail. Raising needs no privilege.
Every launch path carries it: the exit-marker wrapper (`_wrap_launch_cmd`,
every web relaunch and the Assistant), the engine's first start
(`TmuxSession.start`), the provisioned launcher (before its `exec bash -ilc`),
the ticket pipeline's standalone launch (`launch_script.launch_command`, used
by `AgentCliRunner` and `PRClaudeRunner`), a session's shell tab, and the
usage-refresh windows. `MINDFLOCK_OOM_SCORE_ADJ` overrides the value (`0`
turns it off; the launch strings are then byte-identical to before). The tmux
server keeps its own score. The server never goes **below 0**: that needs
`CAP_SYS_RESOURCE`, which a normal install never has, and if it did run
privileged the lowered score would be inherited by everything it starts that
doesn't raise its own (the tmux server, git, the pipeline child) — raising the
agents already puts the server behind them. At boot it does come back *down*
to the lowest non-negative value the kernel allows (`run.protect_from_oom`):
nothing to do when started from a shell or WSL's init (0), 100 instead of 200
under a systemd user manager. `MINDFLOCK_SERVER_OOM_PROTECT=0` skips it.

#### Before the OOM killer: each agent in its own memory-limited scope

**What crashed WSL on 2026-11-04 was the swap, not the victim choice.** The
kernel log of the dead boot (`journalctl -k -b -1`) shows RAM and all 16 GB of
swap full (~35 GB of anonymous memory across ~18 agent trees) before the OOM
killer fired; it did take agent-tree processes (score 500), but only after
minutes of swap thrash, and WSL never recovered. The biggest processes were
`gitnexus analyze --force` runs from a repo's pre-commit hook — 3.8, 4.3 and
4.6 GB each, several at once (every agent that commits starts one, and
GitNexus sizes its V8 heap to 0.75x RAM: `--max-old-space-size=16384`) —
then `pytest -n 8` suites (8 workers x ~0.7 GB) in other sessions.

So every agent launch (the exit-marker wrapper and `TmuxSession.start`) now
runs inside `systemd-run --user --scope` (`backend.providers.agent_limits`):

- **Per agent**: `MemoryHigh` 30% of RAM (the kernel throttles and reclaims
  that tree above it), `MemoryMax` 40% (above it the OOM killer acts *inside
  that agent's cgroup* — its biggest process, the test worker or the indexer —
  long before the machine is out), `MemorySwapMax` 15%.
- **The agent apart from its jobs** (cgroup v2; `agent_limits.split_prelude`,
  `web/core/agent_cgroups.py`): the scope is delegated (`Delegate=yes`) and
  the launch makes two groups in it. `agent/` holds the launch shell and the
  CLI with `memory.low` 1 GB (`general.agent_memory.agent_low`; the scope
  carries the same `MemoryLow`, without which the group's would not count):
  while an unprotected group has memory to give, the kernel takes it there
  first, so the process that draws the terminal keeps its memory. `jobs/`
  holds what the CLI runs. A process is born in its parent's group, so the
  server moves jobs over every 2 s: a process in `agent/` with no
  controlling terminal is a job (agent CLIs start commands in a new
  session). With the split, the 30% `MemoryHigh` is on each of the two
  groups, not on the scope. Scopes launched before the split, or where it
  failed, stay one group. What it cannot do: `memory.low` only counts
  against reclaim that starts at or below a cgroup that has it on every
  level down, and `user.slice` above the user manager needs root — so when
  the whole machine is short (not just the agents' slice over its cap),
  agents are reclaimed like anything else.
- **Slowing the jobs, not the agents** (`agent_cgroups.govern`): every 2 s
  the server reads what the slice holds that it cannot simply drop:
  `memory.current` less its file cache (`active_file` + `inactive_file` in
  `memory.stat`; `agent_cgroups.working_bytes`). The kernel charges every
  file a job reads to its group, so judged on `memory.current` the agents
  "held 16,000 MB of a 16,932 MB budget" on 2026-12-11 with 7.1 GB of it
  file cache, and the jobs were narrowed 64 times in 95 minutes. Near or
  over `fleet_high` it writes a lower `memory.high` on each `jobs/` group
  (an unsplit scope is narrowed whole), in proportion to what each holds
  and never below 256 MB, and puts the per-agent cap back once the total
  has been under 90% of the budget for 30 s in a row (`WIDEN_AFTER_S`). On shutdown every cap goes back. After a keystroke the
  terminal websocket reads the agent group's `memory.pressure` over 2 s
  windows and sends `{"type": "stalled"}` frames, which the pane shows as
  "This agent is stalled on memory" until a window reads clear.
- **All agents together**: every scope sits in `app-mindflock.slice`, which
  gets `MemoryHigh` 65% (70%, halfway to the ceiling, when the server
  governs the jobs as above) / `MemoryMax` 75% / `MemorySwapMax` 40%
  (`general.agent_memory.fleet_high` / `fleet_max` / `fleet_swap`), so the
  kernel throttles and reclaims the agents *collectively* before the whole
  machine thrashes: ten agents each under their own cap would still swap the
  box. The properties are set with `systemctl --user set-property --runtime`
  (idempotent) at server start (`agent_limits.ensure_fleet_slice`) and again
  on every fresh scope probe (at most every 10 min), so a restarted user
  manager gets them back; the server, the tmux server, the editor and the OS
  keep the rest whatever the agents do.
- The scope is named `mindflock-<session>-<ms>.scope`
  (`systemctl --user status 'mindflock-*'` shows each agent's memory). The
  pane's terminal, environment, cwd and exit status are the agent's own:
  `systemd-run --scope` execs `sh -c <launch>` in place.
- Availability is probed with a throwaway scope (cached 10 min, a "no" for
  1 min — WSL starts the user manager lazily, so a boot-time "no" is picked up
  a minute later). No `systemd-run`, no user bus, macOS: the launch string is
  exactly what it was.

**`gitnexus analyze` takes turns.** When GitNexus is installed, launches put
`<run dir>/bin` first on the agent's `PATH`; its `gitnexus` shim runs
`analyze` through `mindflock slot --pool gitnexus --max 1 --timeout 1800`
(one at a time machine-wide, first come first served, waits for memory; an
analyze of an index already running or queued — same `--name`, else same
folder — exits 0 at once, and one still waiting after 30 min is skipped, not
run: the next commit's re-index catches up) with
`NODE_OPTIONS=--max-old-space-size=4096` (GitNexus honours a user heap instead
of its 0.75x RAM default; a heap already in `NODE_OPTIONS` is kept) and
`oom_score_adj` 800. Everything else (`gitnexus mcp`, `augment`, `status`…)
execs the real binary untouched. That covers a pre-commit `gitnexus analyze`,
`node .gitnexus/run.cjs analyze` (it looks `gitnexus` up on `PATH`) and an
agent running the command itself; `npx gitnexus` bypasses it.

All of it is `general.agent_memory` in settings.json (see
[configuration.md](configuration.md)); `MINDFLOCK_AGENT_SCOPE=0` turns the
scopes off and `MINDFLOCK_GITNEXUS_GATE=0` the shim (the test suite sets
both). It applies to agents launched after the change; running ones keep
the cgroup they started in.

#### Heavy-job gate

2026-12-21, an 8-core 25 GB box: six agents' pytest suites at `-n 8` / `-n 6`
/ `-n 4` across worktrees (9.1 GB), five re-indexes (6 GB) and a `tsc` + `npm
ci` on top of the agents themselves — load 155, 88-92 % of CPU in memory
reclaim. The commit hooks' jobs queued in `mindflock slot`; what the agents
typed did not. Now, for a Claude Code agent, a Bash call that runs a test
suite or a build is rewritten before it runs (`backend/heavy_gate.py`).
**Heavy commands take turns only in sessions that don't ask for permission**
(bypass permissions); in a session that asks they run as typed and are
counted, see "Only where nobody is asked" below:

- `pytest` (also via `uv run`, `poetry run`, `python -m pytest`), `tsc`,
  `vitest`, `npm ci`, `npm test`, `npm run build` / `test` / `typecheck`
  (and `pnpm`/`yarn`/`bun`, `npx`) get `mindflock-slot --pool heavy --timeout
  1800 --on-timeout fail --` in front — the `heavy` pool the commit hooks
  use, so an agent's ad-hoc run and a commit's suite take turns, waiting for
  memory too; a run that gets no slot in 30 min exits 75 with one line;
- `pytest -n N` above this machine's cap (`auto`/`logical` included) is
  lowered to it: `general.agent_memory.test_workers`, `0` = a quarter of the
  CPUs, 1 to 4 (8 cores → 2);
- a `timeout N` in front gets `-k 30` when it has no kill-after (one run
  under `timeout 900` lived 37 min that day), and the slot goes before it so
  the wait does not eat the limit;
- `NAME=value` assignments stay in front (they reach the run); only offsets
  are edited, so quoting survives. Left alone: anything already gated,
  `MINDFLOCK_SLOT=0`/`MINDFLOCK_HEAVY_GATE=0 cmd`, command substitution,
  backticks, heredocs, `sudo`/`xargs` in front.

How: Claude's PreToolUse hook runs in the `pre-gate` phase (a provider opts
in with `[activity] tool_hook_events = {PreToolUse = "pre-gate"}` — only for
a CLI whose PreToolUse takes a rewritten command); for a Bash call that
mentions one of those programs it runs `backend.heavy_gate` with the server's
interpreter, which answers `hookSpecificOutput.updatedInput` (the whole input,
only `command` changed) with **no** permission decision — the person's own
permission rules still judge the call — and an `additionalContext` line
telling the agent what changed.

Only where nobody is asked. Claude Code judges the *rewritten* input, so in a
mode that can ask the permission question showed the wrapper, and "Yes, and
don't ask again" offered `…/mindflock-slot *`: one rule that allows every
command behind the wrapper. The hook payload's `permission_mode` decides
(checked on 2.1.358: manual reads `default`, the others their own names). In
`bypassPermissions` (or from a CLI that sends no mode) the rewrite goes on as
above. In every other mode, `dontAsk` included (a rewritten command no longer
matches the person's own allow rules), the command runs as written and one
is counted in `<run dir>/heavy_ungated.json`: per day and per mode, how
many ran (`n`) and for how many of them another heavy job held a slot at
that moment (`busy`; a gated run or a commit hook's job: ungated runs hold
no slot, so two ungated runs at once are not seen). Numbers only, never the
command's text, the last 60 days. `mindflock slot --status` shows them:

    heavy commands that did not take turns (the session asks for permission): 12, 4 of them while another heavy job ran; last at 14:02:10
      2026-12-29  default               9 ungated     3 with another heavy job
      2026-12-29  acceptEdits           3 ungated     1 with another heavy job
 A rule saved before this is
never edited: `heavy_gate.saved_slot_rules` finds it in `~/.claude/` or a
project's `.claude/` settings, with what it allows, and `new_slot_rules`
gives each one once, for Needs you to show. Gating those modes through shell
functions sourced from `CLAUDE_ENV_FILE` was tried against the real CLI and
not taken. It works (SessionStart's file is sourced before every Bash
call), but a `python3` function turns `command -v python3` into the bare
word, so `[ -x "$(command -v python3)" ]` fails, and `type` names a function.

Every launch writes the gate file
`<run dir>/heavy_gate.json` (`{slot, workers, timeout, python, root}`) and the
`<run dir>/bin/mindflock-slot` shim (`mindflock slot` with this install's
interpreter and package; the package goes on `sys.path`, never
`PYTHONPATH`, which the test run would inherit). No file, no rewrite:
`general.agent_memory.heavy_gate = false` (or `enabled = false`) removes it at
the next launch; `MINDFLOCK_HEAVY_GATE=0` in the server's environment writes
none, in an agent's switches its hook off; it is off under pytest and on
native Windows.

**A SIGKILL is not a failed resume.** A resume chain's fallbacks (`claude
--continue || { sleep 3; retry } || fresh`, a generic CLI's `resume || fresh`,
which re-seeds the task for a CLI that takes its prompt as an argument) used to
fire on *any* non-zero exit — including an OOM kill an hour into the run, which
relaunched the CLI three seconds later straight back into the squeeze, and on a
second kill started a fresh conversation. Each fallback is now wrapped in
`launch_script.unless_killed`, which passes exit 137 through (`(exit 137)`,
so the wrapper still records it) and runs the fallback on any other failure.
The provisioned launcher ends with 137 straight after the launch instead of
falling to its in-session loop, so the pane closes and the server takes over.
(That loop's `cs_code=$?` reads the status of `while true`, i.e. 0, so as
written it always breaks to the shell — pinned as-is by the goldens.)

**Auto-revive.** The other half (`revive.observe` / `revive.auto_tick`, driven
by the 4 s instances tick — no loop of its own): an agent this server saw live
that then reads Offline, and died to SIGKILL — exit marker 137, or no marker at
all (the engine's first start runs without the wrapper) while its hooks last
said `working` (a SIGKILL fires no Stop/SessionEnd hook; a quit does) — is
queued, and relaunched through `revive.relaunch` (so a mid-turn death gets its
*continue*) once memory reads `ok`:

- one at a time, `GAP_SECONDS` apart, never while a sweep runs, on its own
  thread (never blocking the tick); while memory is low it waits without
  spending the agent's budget, logging the hold once;
- at most `AUTO_MAX_PER_WINDOW` (3) per session per `AUTO_WINDOW_SECONDS`
  (1 h) — an agent whose own work OOMs the box every time is not relaunched
  into it forever; after that it stays Offline and its row's `auto_revive`
  says why (`{state: "gave_up", reason}`, shown as the Offline chip's hint);
- the sweep's skip rules are re-checked at launch (paused, provisioning, peer,
  workspace missing, quit by user, usage limit); a session already Offline when
  the server booted is the startup sweep's, never this;
- switched by `general.revive_on_start` (the same "agents come back on their
  own" switch — unset = off, and then the killed agent is
  [held offline](#held-offline-the-default-after-a-crash) instead) and
  `MINDFLOCK_REVIVE_ON_START=0`; off under pytest;
- quiet: while an agent is queued (and for `AUTO_SETTLE_SECONDS` after its
  relaunch) `_emit_state_changes` keeps announcing its previous activity, so
  the trip through Offline rings no bell, toast, ntfy push or hook, and the
  row (`auto_revive: {state: "pending"}`) keeps it out of the bell. One given
  up on is announced like any Offline;
- one log line per auto-revive (`auto-revive <title>: agent relaunched after
  it was killed (exit 137; 1/3 this hour, 1.2s) — queued a continue`).

Not covered: a CLI with no activity hooks that dies on its first start (no
marker, no `working`) stays Offline as before, and an agent killed while idle
on its first start likewise; the queue driver's own reboot of an Offline
session with queued prompts is not memory-gated.

**Nothing disappears silently.** The engine still drops, at load, a session
whose worktree folder **and** tmux session are both gone (outside the 120 s
grace window; paused sessions are exempt) — but it now records each one in
Recently closed first (`recently_closed.record_missing_workspace`, called from
`Engine.__init__`) with `reason: "workspace missing"`, `wiped: true` (nothing
left to reopen) and `branch_exists` — one `git show-ref --verify` against the
recorded repo, so the entry can say whether the branch survives and the work
can be recovered by hand — plus a log line. The adopt loop's and merge-on-save's
own dead-instance culls (entries written by *another* process) do not record:
they run every few seconds and were never this server's sessions.

## Finished sub-sessions: auto-close and leftovers

A session an agent spawned closes itself once it is finished and its work is
accounted for (`backend/web/core/auto_close.py`; the rules in
[mcp.md](mcp.md#finished-workers-close-themselves)). Closing is the person's
own ✕ (`session_end.end_session(wipe=False)`): the agent stops, the worktree
and branch stay, Recently closed reopens it.

**Ticket, PR and issue sessions** an agent started (`spawn_ticket_session`;
`pending.session_kind`: a `pr-…` / `issue-…` title or a `feature/<title>/…`
branch) close by their own PR: once it is **merged or closed** (the row's
cached `_pr_info`, or `pr_merged`), the tree is clean and no commit is past
the PR's head (`auto_close.intake_finished`), and the session is idle with
nothing queued, asking or running, it closes after the grace window like any
worker. Its PR open, or no PR yet, keeps it (*an intake session, its PR not
merged or closed*). Everything else about intake is unchanged; a ticket
session the person started (not `Spawned`) is never swept.

What the sweep keeps but is done — unmerged commits, uncommitted changes, a
background job, more given after a report — is a **leftover**
(`backend/web/core/leftovers.py`): listed in To-do → Left over with the safe
action for each, and closable in bulk there or by the parent agent
(`kill_session(mode="tidy")`), always re-judged at close time and never when
the folder has uncommitted changes.

**After the close** the folder goes too, but only when nothing in it can be
lost: 10 minutes after an agent's session closes (a day for one you
started), a clean folder whose commits are all on its branch, whose ignored
files are rebuildable or the main checkout's and with no program in it is
removed (`git worktree remove`, never `--force`) and Reopen rebuilds it at
the same path from the branch. Any other folder stays, loses only its
rebuildable folders, and is offered in Tidy up with its reason
(`backend/web/core/finished_tidy.py`; the rule table is in
[configuration.md](configuration.md#finished-works-folders-and-the-one-rule-for-what-goes)).
The branch, the conversation and the Recently closed entry stay.

## Known quirks

- `config.toml`'s engine section must be `[mindflock]`; sections under older
  project names are silently ignored (see
  [configuration.md](configuration.md)).
- `InstancesFileName = "instances.json"` is declared for Go parity but unused —
  instances live inside `state.json`.
- `provisioned.write_launcher` is called directly by `Instance._configure_launch_command`
  (it resolves the launching provider's spec itself); the resolved provider is still
  asked to `install_activity_hooks` first, which is where Claude also pre-trusts the
  worktree. `ClaudeProvider.write_launcher` remains as the provider-framework seam.
