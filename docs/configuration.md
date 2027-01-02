# Configuration

MindFlock reads configuration from four places:

1. **`config.toml`** (repo root, gitignored) — the ingestion pipeline and workspace-
   mode. Contains secrets; never commit it.
2. **`.mindflock.toml`** (in each *managed* repo, **committed**) — per-repo
   worktree setup + verification gate. No secrets; shared with the team.
3. **`~/.mindflock/`** — engine config and session state (JSON).
4. **`~/.mindflock-assistant/`** — provider definitions and small persisted UI/agent
   settings.

Plus a handful of environment variables.

Most people never edit these files: Settings (the gear, Ctrl+,) shows every
setting, and **Search settings** finds one by name. Each row's ⋯ › **Copy
key** copies the key this page uses, and `mindflock settings get|set|list|reset
<key>` reads and writes it from a terminal. The full list of keys, with each
one's section, default and scope, is `docs/schemas/settings.registry.json`.

## What 1.0 adds and changes

Keys marked **new** did not exist in 0.24. Keys marked **changed** exist and
read differently now. "Updating" is what a person who updates from 0.24 gets;
the update never turns on more than they had
([Moving to 1.0](moving-to-1.0.md#what-the-update-never-turns-on-by-itself)).

| Key | Mark | Where in Settings | New install | Updating from 0.24 |
|---|---|---|---|---|
| `ui.bars` | new | right-click a bar › Show in the bar; Appearance › Optional items | each item's default | each item's default |
| `ui.row_items` | new | Appearance › Optional items | off | off |
| `ui.density` | new | Appearance › Density › Row height | `comfortable` | `comfortable` |
| `ui.terminal_font_size` | new | Appearance › Terminal › Font size | 13 | 13 |
| `ui.experimental` | new | Experimental | every item off | every item off |
| `browser.card_words` | new (this browser only) | General › Card buttons | `friendly` | `friendly` |
| `work.send_ask_first` | new | New work › Sending tasks › Always ask before sending | off | off |
| `ideas.auto`, `ideas.session_limit`, `ideas.weekly_limit`, `ideas.max_running` | changed: now in Settings | New work › Ideas | `ideas.auto` off | kept as they were |
| `auth_profiles.pools` | new | Accounts & limits › Accounts | `{}` | `{}` |
| `auth_profiles.pools.<agent>.on_limit` | new | Accounts & limits › When an account hits its limit | `switch` (Switch and continue) | `wait` (Wait for reset); a 0.24 hidden limit-swap of `ask` or `auto` reads as `ask` |
| `placement.auto_move` (placement store) | changed | Your computers › When this computer runs short › ③ | Ask me | Ask me (`off` stays Never) |
| `placement.targets.<computer>.takes` (placement store) | new | Your computers › When this computer runs short › Move them to | off, until Needs you asks once and you say Yes | off, the same |
| `notifications.rule.todo_review_ready` | changed default | Notifications › What sends one › Work ready to check | on | as it was (off unless you turned it on) |
| How far "looks good" goes (`carry.json` in the MindFlock home, not settings.json) | new | each project's page › When you say it looks good | commit, push, open PR | as far as each session's route went in 0.24; saved 0.24 per-project defaults are offered on the project's page, never applied by themselves |
| `prefs.settings_advanced` ("Show all settings") | retired | — | every setting is visible | ignored: every setting is visible |

Birds on the Canvas (Appearance › Motion & comfort) is kept in this browser.
It is off for everyone until turned on.

## `.mindflock.toml` — per-repo workspace config

Commit this file to the root of a repo you run sessions on. It is read from
the source repo at session-create time and from the worktree afterwards
(re-run / check endpoints). Everything in it is opt-in.

**Without any file**, every new plain worktree session is still *prepared*
(see [session-engine.md](session-engine.md#preparing-a-new-worktree-backendworktree_preparepy)):
tool-version pins like `.python-version` are carried from the source
checkout (never a secret), and each lockfile's dependencies are made ready the
way the source checkout has them — `uv sync --frozen` from uv's cache,
`node_modules` cloned (copy-on-write, or a hard-link tree on ext4) when the
lockfile matches the source's, else `npm ci` / `yarn` / `pnpm install`. That
runs in the background and never holds prompts; the agent's first prompt
says so. An install runs the branch's code (a build backend, `preinstall`),
so it runs as is only when the branch's install is one you already trust —
see **Trust: installs** below.

```toml
[workspace]
# O2: run in every fresh worktree, in order, before queued prompts are
# delivered (a failed setup HOLDS the prompts instead of losing them; the
# session chip shows "setting up" / "setup ✗" with a re-run action).
# Output: .mindflock_setup.log in the worktree (git-excluded).
setup_commands = ["npm install"]

# O2: untracked files/dirs copied from the source repo into each new
# worktree before setup runs (never overwrites, skips missing). Added to the
# default pin files; a secret (.env) rides only when listed here or in your
# own repository.worktree_setup block.
copy_untracked = [".env", ".env.local"]

# The automatic dependency step: "auto" (default — what the source checkout
# has installed, reused when the lockfile matches, else installed), "install"
# (every lockfile, always through its package manager; pick it for a repo
# whose tools edit node_modules in place, e.g. patch-package) or "off".
dependencies = "auto"

# O3: the verification gate. Auto-runs after each commit (when the session
# reaches the committed stage); its ✓/✗ chip shows on the session card and
# Push is soft-gated (409 + "push anyway" override) until it passes for the
# current HEAD. Output: .mindflock_check.log.
check_command = "npm test"

# The environment variable NAMES this project needs, never their values
# (`^[A-Z_][A-Z0-9_]{0,127}$`, at most 100). A name set nowhere a session
# sees it (not in the server's environment, not in the worktree's .env) is
# reported at session start: the session card, `secrets_missing` in the
# setup status, a line in .mindflock_setup.log. Nothing else changes.
secrets = ["STRIPE_KEY", "DATABASE_URL"]

# Verify: opt this repo in to automatic behaviors. The first push of each
# branch in this repo gets its behaviors written from its diff (one set per
# branch, even when several windows share it), which turn up to be checked once
# that commit reaches the repo's live branch. See web-ui.md#verify.
#
# This is the team-wide, committed half of the opt-in, and the ONLY one
# available to a checkout with no GitHub origin — the other half is
# `repository.verify_repos` in settings, which lists repos by `owner/name`.
# The two are OR'd: neither can switch the other off. Must be a real boolean;
# anything else is ignored rather than guessed at.
verify_on_push = true
```

**Your own per-repo recipe** (not committed, for a repo you don't control or
a step only you want) lives in settings, `repository.worktree_setup`, keyed by
the repo's `owner/name` or by the source checkout's absolute path:

```json
"worktree_setup": {
  "acme/app": {
    "setup_commands": ["make seed-db"],
    "copy_untracked": [".env"],
    "dependencies": "install"
  }
}
```

Its commands run after the repo's own, its files are carried too, and its
`dependencies` wins. Edited on the project's page in Settings (Projects ›
the repo › **Worktree setup**), or saved with `POST /api/settings`
(`{"repository": {"worktree_setup": {…}}}`).

**Trust: the repository's commands run only once you approved their text.**
A pull, a fork's PR checked out for review, or an agent's edit in its own
worktree can change `.mindflock.toml`. So `setup_commands` and
`check_command` from the file (and a provisioned workspace's
`auto_fix_precommit_hook.py`, in both provisioning paths — a session's and
unattended ticket intake's) run only when the SHA-256 of their exact text
is one you approved for that repository (`backend/web/core/setup_trust.py`).
Every earlier approval is remembered, so going back to a branch with an
approved version never asks again. That holds for your own work only: in a
folder that holds someone else's code (the pull request rows below) `npm
test` runs whatever that pull request put behind it, so the approval there
names the folder's exact content (its commit's git tree and a hash of the
files as they are, uncommitted changes included) and covers nothing else — not the next push, not another pull
request, not your own branches — and a check never starts there by itself
after a commit. Until you approve:

- the worktree is made and the automatic preparation runs, but nothing of the
  repository's runs: the setup status reads `state: "approval"` with the text
  (`approval`) and queued prompts wait; a check reads `state: "approval"` and
  the push gate stays shut; the provisioning script is skipped;
- the session pane shows the exact text with **Approve and run** / **Don't
  run**, and a To-do item ("needs you") names the repository. A ticket
  session from unattended intake waits the same way; a repository you have
  approved runs as before.

Approving runs what waited, in every session that waited for it. Declining
runs nothing: setup reads `declined` and stops holding prompts, a check reads
`failed`, and the same text asks again next time.

Only you can approve: `POST /api/setup-trust/approve` (`{id, hash}`, the hash
you were shown), `/decline` and `/forget` answer 403 unless
`auth.may_configure` says the request is the person at this device (never one
relayed by another MindFlock, never a guest link), and no MCP tool reaches
them. `GET /api/setup-trust` lists what waits and what is approved. The store
is `~/.mindflock/setup_trust.json` (`MINDFLOCK_SETUP_TRUST_FILE` overrides).

Needs no approval: the commands in **your own** `repository.worktree_setup`
block (and `config.toml`'s `[workspace]`), and the automatic preparation (pin
files, a lockfile's install) — both only in a tree whose install is trusted
(next).

**Trust: installs.** The install commands are MindFlock's, but what they run
is the tree's: `uv sync` builds the project with whatever build backend
`pyproject.toml` names (an in-tree one is plain Python from the branch),
`npm ci` runs `preinstall` / `postinstall`, a `.pnpmfile.cjs` or a `.yarnrc`
`yarn-path` loads, a `.python-version` that names a path or a committed
`.venv` is executed, and `uv run … pre-commit install` syncs first. So an
install (and any setup command after it, yours included) runs as is only
when nothing that decides what it runs differs from what you already
trust — `backend/worktree_prepare.py` `install_trust`:

| Situation | What runs | What waits | Sentence shown |
|---|---|---|---|
| Your own worktree: the manifests, lock files, build-backend files, the files a setting names as code (a hatch build hook's `path`, yarn's `yarnPath` / `yarn-path`, pnpm's `pnpmfile`), package-manager settings (`.npmrc`, `.yarnrc*`, `.pnpmfile.*`, `pnpm-workspace.yaml`, `uv.toml`, `.python-version`), anything committed named `.venv` and the pre-commit config are the same as in the checkout you installed from, or the commit is reachable from that checkout's branch / the remote's default branch with nothing changed since. Names count in any case (a case-insensitive disk reads `PYPROJECT.toml`); a file that is a link counts by what it points at | everything, as before | nothing | none |
| A provisioned workspace (ticket, warm workspace) whose files match the base branch (`origin/<base>`), or whose commit is on it | everything, as before | nothing | none |
| Any of those files differ (a branch that changed `pyproject.toml`, a lock file, `.npmrc` …) | the **safe install**: `uv sync --frozen --no-build --no-install-project --no-install-workspace --no-install-local --no-python-downloads`, `npm ci --ignore-scripts`, `pnpm install --ignore-scripts --ignore-pnpmfile`, `yarn install --ignore-scripts` (yarn 2+: `--mode=skip-build`) — no code of the repository runs | the full install, and the setup commands after it (in a provisioned workspace also `auto_fix_precommit_hook.py`, `pre-commit install` and opening the IDE) | "The full install waits for your approval because uv.lock is not the same as in /path/to/checkout; MindFlock installed the dependencies with scripts and builds switched off, so none of the repository's code ran." |
| A pull request review whose author is not you (or can't be told: no GitHub login, no author) — a fork's too — and any session in that folder, built on any commit its folder was at (a force-push keeps the earlier ones), or made from that folder (a folder found so stays so, whatever a rebase, an amend or a merge makes of its commits, until you answer that its code is yours; the question names the commits, and a yes covers those, so more of the pull request brought in later asks again): a child session, or a Verify checkout made from the pull request's worktree (that worktree never vouches for anything) | uv's safe install only; **no npm, pnpm or yarn install at all** (a package can run code with scripts off — a git dependency's `prepare` — and a lock file names one more ways than a reader can be sure to see), whatever the files say | as above | "… because pull request #7 is by alice, not you; …" |
| A pull request review made by an earlier MindFlock (titled `pr-<repo>-<number>`; it recorded no author): marked once per home at the first start, with no network call | as for someone else's pull request | as above, plus one question per folder: "Is the code in <folder> yours?" — a yes takes the mark away | "… because it was made before MindFlock recorded whose pull request it is; …" and, on the question, "pr-repo-12 was made before MindFlock recorded whose pull request it is. Is the code in <folder> yours?" |
| A deciding file is a link to outside the repository | the safe install | as above | "… because pyproject.toml is a link to somewhere MindFlock can't compare; …" |
| The safe install can't be shown to run nothing of the tree — it is an allow-list: every package each lock file the tool reads (`uv.lock`; npm: `npm-shrinkwrap.json` and `package-lock.json`, parsed; `pnpm-lock.yaml`; `yarn.lock`) must come from a registry over https (a registry tarball for node, whatever the entry's `inBundle` / `bundled` flags say: a git dependency's `prepare` runs even with scripts off; a lockfile v1 entry with no `resolved` a plain version), `package.json` and every workspace's (its own file and its lock entry) must ask for registry versions only, and nothing may choose the interpreter or environment: anything committed named `.venv` (any case, a folder or a link), a `.python-version` naming an interpreter inside the tree (or, changed, any path), a changed `uv.toml` / `[tool.uv]` setting a key MindFlock doesn't know as harmless (`cache-dir`, `python-install-mirror`, `keyring-provider` …), a changed `.npmrc` / `.yarnrc*` / `pnpm-workspace.yaml` / yarn 2+ release or plugin / file a setting names as code, a `packageManager` or `devEngines.packageManager` that isn't a plain version | nothing for that step | the full install | "… MindFlock installed nothing: npm (.) (package.json takes dep from git+ssh://…, not a registry)." |
| MindFlock's trust record (`setup_trust.json` in the config folder) can't be read | the first launch or install that looks repairs it: the unreadable copy is kept beside it as `setup_trust.json.unreadable-<time>` and a new record starts. Your own checkout (one MindFlock didn't make) and folders made after from your base branch are judged as usual; a folder MindFlock made before, or one made since from such a folder's work, gets uv's safe install and its agent starts with the folder's own configuration off | **one question per folder**, "Is the code in <folder> yours?" (kind `folder`, the only card for that folder's setup); a yes clears it for good, for its agents and installs alike, and runs what waited | "MindFlock lost its record of whose pull requests are whose (it kept the unreadable copy as …), and this folder was made before that, so it can't tell whether it is yours. Is the code in <folder> yours?" |
| Exactly this content was approved before (any session, any branch) | everything, as before | nothing | none |

The session starts either way and the agent can read code; its prompts are
held only when declared setup commands wait (as before). The request is kind
`install`, its text is the commands plus each deciding file's git blob id, so
a changed file asks again; approving it also approves the repository's
`setup_commands` text it named (in someone else's folder it names the
folder's whole content instead, and approves that alone). An approval is checked again when it is
released: the setup, check and install kinds work their text out again
before they run, and the pre-commit script and a held agent start only when
the folder still holds what was approved (otherwise a new request asks for
what is there now). A session's pane and To-do show it like the
others. Every value of the tree in an approval text, a sentence, a To-do or
a log line (a command, a file name, a lock-file value) is shown on one line:
a command or file name with a newline or another control character in it is
shown as a JSON string, so it can't pass for two lines or hide one. MindFlock
never writes through a link a tree commits: its log and status files in the
worktree are opened without following links (a link under one of their names
is taken away first, and a status file goes through a temporary file whose
name can't be guessed), and a file carried over from your checkout
(`copy_untracked`) is skipped when the folder it would land in is a link. No
setting changes this; `dependencies = "off"` still skips the step.

**Trust: commands MindFlock runs by itself.** A route's Command, Test and
Preview stops, a schedule's precheck and ticket intake's setup commands run
a shell in a folder. In a folder whose code isn't yours (the same marks:
someone else's pull request, a tree built on one) none of them runs until
you approve that command with exactly the code in the folder now (kind
`command`, `setup_trust.ask_command`): a route stop waits on you and goes on
by itself once you approve (declining ends the route), a precheck's or a
setup's run is skipped with the reason and the next one due after your
approval goes ahead. A Preview's `stop_command` is never run there;
MindFlock stops the process group it started instead. The editor never
opens by itself on such a folder (`open_cursor`), even with nothing to
install. Your own work runs these as before, with no question; docs/flights.md
"Someone else's code".

**Trust: agents.** The agent itself is the next thing that would run the
tree: Claude Code runs a project's hooks, status line and `.mcp.json`
servers, Codex its `.codex/` MCP servers, and so on, and MindFlock answers
their folder-trust questions for you. In a tree whose code nobody here
vouched for (the pull request rows above, and any session that keeps that
folder or is built on that commit before your base branch has it):

| Situation | What happens | What you see |
|---|---|---|
| Claude Code | starts with none of the tree's settings files read (`--setting-sources=user`): not its `.claude/settings.json`, not a `.claude/settings.local.json` it commits or a later pull brings, not its `.mcp.json`. Your user-level settings and MCP servers and MindFlock's still load, and MindFlock's own hooks and status line come from a file outside the tree (`<config>/tree_guard/settings/`). The tree's `.claude` is never written to | nothing different |
| A CLI with no such switch in a folder with none of its configuration files (and none removed) | starts as today | nothing different |
| Such a CLI in a folder that has any (changed by the pull request, or the base branch's own: an unchanged `.codex/config.toml` can start a script the pull request did change), or a CLI MindFlock knows no file list for | the terminal says it waits and the agent does not start | a To-do item (Needs you): "Codex waits for your approval before it starts in this folder because pull request #7 is by alice, not you, and it changes .codex/config.toml, which Codex runs by itself; nothing of the folder has run." Approving starts it as usual, but only if the folder is still what you approved; otherwise a new item shows them as they are now. Declining leaves it unstarted |
| A launch that couldn't be built with the switch on (a launcher that couldn't be written) | the agent does not start | the start fails with "MindFlock didn't start this agent: …", and the terminal says so |

"Your base branch" here means a branch you already have: the base branches
Settings name for the repository, or the remote's default branch. It is
never the session's own base, which for a child of a pull request is the
pull request itself. Deleting a session frees its name, but a session built
on the pull request's commits stays marked until your base branch has them.

MindFlock never answers the agent's trust or new-MCP-server question there
unless the tree's configuration is switched off, there is none, or you
approved it. Git run by MindFlock in or from such a tree (a child
worktree, a checkout, a flight's sync) runs with `core.hooksPath` pointed at
the null device, so a relative hooks path (`.husky/_`, `.githooks`) can't
run the tree's scripts; so do the terminals of such a session, its agent's
own git included. MindFlock's background git (`status`, `diff`, `fetch` …)
runs no hook in any repository (`backend/git_quiet.py`). The per-CLI lists and what was checked against the
real CLIs are in [providers.md](providers.md#someone-elses-code-tree_config-tree_config_off_args).
`CLAUDE.md` / `AGENTS.md` are read as usual: they are text, but they can
steer the agent. MindFlock's own hooks and status line run Python in
isolated mode (`python3 -I`), so a `json.py` the tree puts at its root is
never imported.

**Upgrading.** Once per home, two things are approved as they stand, each
with `how: "migrated"` and one WARNING log line naming the session or
workspace it came from:

- every live or Recently closed session's repository commands its status
  files show were already running (setup ok/failed/running, a recorded
  check), and a provisioned session's precommit script;
- the precommit script of every provisioned checkout still on disk under the
  provisioning folders (a session's `repository.workspace_dir`, default
  `~/.mindflock/workspaces`, and ticket intake's `workspace_dir`, default
  `./workspaces` under the server's folder) — provisioning ran it unasked
  before. This covers a repository intake provisions whose sessions are all
  closed.

The server does this at boot, but whichever process gates first does it
before deciding — the ticket pipeline runs in its own process, and a check
can start seconds after boot — and the checkout being gated never counts as
evidence. So an upgraded server with an active pipeline starts with nothing
waiting; a repository that never ran its commands here, or changes them
later, asks, and its ticket still gets its workspace (the step waits; the
ticket is not failed). A repository with no forge remote is keyed by the
checkout its clones came from, so each fresh clone shares one approval.

**Known limit.** The approvals live in `~/.mindflock/setup_trust.json`, a
file your user can write, and the approve route accepts the local device's
own token. A local agent running as you with shell access could therefore
edit the file or call the route itself — the same as for every person-only
route. The red-zone guard does not protect this file. The gate stops a
repository's text from running unseen; it is not a sandbox against an agent
you already run.

Nothing of `.mindflock.toml` ever runs for a shared (peer-link) folder: it
came from another machine.

Verify's other per-repo settings are *not* here: they are keyed by GitHub slug
in `repository.verify_repo_settings["owner/name"]` and edited in Verify →
**Sources**, on each repo's card.

| Key | What it decides |
| --- | --- |
| `live_branch` | Which branch counts as shipped for this repo. A branch's behaviors come due when its commit lands on it. Resolves first-non-empty through this override → `repository.live_branch` → `pr_base_branch` → `base_branch` → `main`. The card's "merged into" chip is independent of this: it keeps following the work for a week after each landing, so it can name a branch beyond the live one (`main` in a repo whose live branch is `staging`). |
| `deploy_delay_minutes` | How long after merging the change is actually running. Behaviors wait this long before they turn up to be checked — merged is not deployed, and checking too early records a failure against code that is fine. `0` when merging *is* shipping. Blank inherits the flock-wide default (5). |
| `target` | Where this repo's running product is — a URL, plus whatever is needed to reach it. **This is the key that decides what "it works" is checked against.** With it set, both the behaviors and the agent that checks them are aimed at that deployment. Blank is a real answer, not a missing one: a library or a CLI has no environment to point at, and its behaviors are checked against a fresh checkout of the live branch on this machine. |
| `prompt` | Standing instructions for this repo — where the app runs, what to always check, what to ignore. Folded into **both** the prompt that writes the behaviors and the one the agent checks them with. Steers *what* gets tested; it can never change the format either model must answer in. |
| `environments` | The places a route's **Verify** stop can check this repo's work (its **Where** choice), as a list of `{"name", "reach", "branch", "deploy_minutes"}` — a sandbox that only takes squash PRs, a staging site, a canary. See below. |

**Environments.** The repo's own `target` / `live_branch` /
`deploy_delay_minutes` are always an environment named **`live`** (listed
first); `environments` adds more, and an entry named `live` overrides the
implicit one. Each entry:

| Field | Rule |
| --- | --- |
| `name` | 1–40 of lowercase letters, digits, `-`, `_` (case is folded on save), unique per repo, and never `branch` — that is the stop's other **Where** answer ("this branch's own code, no deployment"). A bad or repeated name is dropped (the first of a repeat wins). |
| `reach` | How the checker reaches and drives that environment — a URL, a Slack channel, a log search, or blank for "use what you know about this repo". Up to 500 characters. |
| `branch` | The git branch the environment deploys from. A Verify stop set to **ready when it reaches the branch** waits until the work's commit is an ancestor of `origin/<branch>`, then its `deploy_minutes`; the checker checks it out to read code (the plan's own commit when blank). Blank, or anything that is not a plausible ref name (up to 200 of letters, digits, `.`, `_`, `/`, `-`, not starting with `/` or `-`, no `..`), means none. A branch that only takes **squash** merges never shows the original commit — wait on time ("after the previous stop") instead. |
| `deploy_minutes` | Minutes from reaching the branch to being deployed, `0`–`1440`; larger is clamped to 1440, blank or not a number reads as `0`. |

At most 20 per repo (`VERIFY_ENVIRONMENTS_MAX`; the rest are dropped). Bad
entries are dropped on load, never an error. An `environments` list alone is
enough to keep a repo's block; an empty list drops the key. See
[behaviors.md](behaviors.md#where-ready-who-notes-post-to-the-pr-2026-11-09)
for how a route's Verify stop uses them.

```json
"verify_repo_settings": {
  "acme/app": {
    "target": "https://app.acme.dev",
    "live_branch": "main",
    "environments": [
      {"name": "sandbox", "reach": "https://sandbox.acme.dev",
       "branch": "sandbox", "deploy_minutes": 10}
    ]
  }
}
```

Here the repo has two environments: the implicit `live` (`https://app.acme.dev`
from `main`, after `deploy_delay_minutes`) and `sandbox`.

Saved like the rest of the block, with `POST
/api/settings` (`{"repository": {"verify_repo_settings": {"owner/name": {…,
"environments": [...]}}}}`), and listed for pickers by `GET
/api/test-plans/environments`.

Each session also gets a **port block** (O4): 10 consecutive ports starting
at a deterministic base (persisted in `~/.mindflock/ports.json`), exported
as `PORT` / `MINDFLOCK_PORT_BASE` / `MINDFLOCK_PORT_COUNT` into both the
agent's tmux session and the environment `setup_commands` / `check_command`
run in. `setup_commands` / `check_command` also see `MINDFLOCK_ROOT_PATH` (the
main checkout), `MINDFLOCK_WORKTREE_PATH` and `MINDFLOCK_WORKSPACE_NAME` (the
worktree's folder name), and the same values under the names other worktree
tools set — `CONDUCTOR_ROOT_PATH`, `CONDUCTOR_WORKSPACE_PATH`,
`CONDUCTOR_WORKSPACE_NAME`, `GHOSTX_ROOT_PATH` — so a repository's setup
scripts written for those run unchanged. The same environment carries `MINDFLOCK_AGENT_SERVER_PORT`, the
MindFlock server's own port, which `mindflock agent` in the session's shell
uses ([mcp.md](mcp.md#from-a-shell-mindflock-agent)). Point your dev server at `$PORT` and the sidebar's "Open preview ↗"
action opens it.

## `config.toml`

Search order (used by provisioned mode and the web UI): `$MINDFLOCK_CONFIG` →
`./config.toml` → the MindFlock repo root. The pipeline itself always reads
`./config.toml` from its working directory.

```toml
# --- Ticketing (generic) --------------------------------------------------- #
# The preferred, provider-agnostic schema. `provider` selects the source; the
# other keys are the credentials/scope that provider needs (see the per-provider
# table below).
[ticketing]
provider = "jira"               # shortcut | jira | linear | github_issues | asana
api_token = "…"                 # secret — the provider's token/API key/PAT
base_url = "https://you.atlassian.net"   # Jira only — your site URL
email = "you@company.com"       # Jira only — account email (basic auth with api_token)
member_id = "…"                 # "assigned to me" identity; auto-filled by Test in the UI
                                # also the assignee of a ticket filed from New -> Ticket
project = "owner/repo"          # scope AND filing target: GitHub owner/repo, Asana
                                # workspace gid, Jira project key, Linear team key
poll_interval_seconds = 20      # optional, default 20 — poll cadence
workflow_state_id = 500000007   # Shortcut only — restrict the story search to one state

# --- Multiple ticketing sources -------------------------------------------- #
# Connect several sources at once — different providers AND several of the same
# provider with different credentials — with an array of [[ticketing.source]].
# Each source is polled independently on its own cadence. `id` is an optional
# stable discriminator (also the branch/slug prefix + poll checkpoint key); it's
# auto-assigned when omitted (jira, jira-2, …). Use EITHER the single [ticketing]
# above OR this array, not both.
# [[ticketing.source]]
# id = "shortcut"
# provider = "shortcut"
# api_token = "…"
# member_id = "…"
# agent = "claude"             # which coding CLI this queue's tickets run on
# effort = "xhigh"             # how hard it thinks about them — see below
# repo_url = "git@github.com:acme/vnext-backend.git"   # the repo its tickets clone into
#
# # …or a SET of repos when this queue's tickets span several. Each ticket is
# # routed to the one(s) it needs — see "A source spanning several repos" below.
# # repo_url then mirrors the first entry (the default) and may be omitted.
# repos = [
#   { url = "git@github.com:acme/vnext-backend.git", hint = "api, django" },
#   { url = "git@github.com:acme/vnext-frontend.git", hint = "frontend, ui" },
#   "/Users/me/code/sitecheck",  # a bare URL / path: no hint
# ]
#
# [[ticketing.source]]
# id = "jira-eu"
# label = "Jira – EU"           # optional display name in the UI / Connections
# provider = "jira"
# base_url = "https://eu.atlassian.net"
# email = "you@company.com"
# api_token = "…"
#
# [[ticketing.source]]
# id = "jira-us"                 # a SECOND Jira site, distinct id => no collisions
# provider = "jira"
# base_url = "https://us.atlassian.net"
# email = "you@company.com"
# api_token = "…"

# `effort` is a per-source THINKING EFFORT: one of low | medium | high | xhigh |
# max | ultra, or omitted for "whatever the CLI does on its own". It applies to
# every ticket from that source — the ones the pipeline ingests on its own and
# the ones you start by hand from Intake — and an individual ticket can still
# override it on its row.
#
# The rungs are NEUTRAL. Whichever CLI ends up running the ticket translates them
# into its own spelling (`claude --effort ultracode`, `codex -c
# model_reasoning_effort=high`, …) and CLAMPS anything above its own ceiling, so
# a source may ask for more than its CLI can give without breaking the launch. A
# rung no provider knows is refused at load with a named problem rather than
# silently ignored. Edited in Intake → Tickets, directly under Agent CLI.
#
# There is deliberately no flock-wide `effort`: how hard to think is a property
# of the work, and one global rung would quietly re-price every queue.

[repository]
# OPTIONAL fallback repo. There is no global "default repo" in the UI anymore:
# each ticketing source names its own repo (`[[ticketing.source]].repo_url` /
# the Repo URL field per source). `url` here is only used when a source omits
# its own repo_url. Ingestion refuses to start unless SOME repo is resolvable.
# url = "git@github.com:Org/repo.git"
workspace_dir = "./workspaces"        # REQUIRED — where story/PR workspaces live
git_transport = "auto"                # "auto" (default) | "ssh" | "https"

[validation]
min_description_length = 20     # REQUIRED — shorter descriptions trigger a clarification session

[logging]
log_file = "./logs/pipeline.log"  # REQUIRED
log_level = "INFO"                # REQUIRED

[workspace]                      # all optional — generic workspace setup
# Shell commands run (in order) in every freshly provisioned workspace. When
# UNSET they are auto-detected: a uv/Python project gets `uv sync --all-groups`
# (plus `uv run pre-commit install` when .pre-commit-config.yaml exists); other
# project types get none. An explicit empty list disables setup entirely.
# setup_commands = ["npm ci", "npm run build"]

# Warm cache seeds: host-side artifacts copied into each fresh workspace so
# work starts warm (a testmon DB, a build cache, a compiled-deps tarball, ...).
# Seeding NEVER overwrites a file already present in the workspace. With a
# refresh_command, a background refresher rebuilds the artifact against
# refresh_branch every refresh_interval_seconds and publishes it back to
# seed_path. The refresher runs inside ticket ingestion; `mindflock doctor`
# (check `cache-seeds`) warns once a seed is older than 3 intervals (min 6h)
# and says how far the refresher's checkout is behind refresh_branch. A
# cycle is skipped (retried in 5 min) while Linux memory pressure is >= 10%. For
# testmon, a stale seed means the FULL suite: testmon re-runs everything when
# any installed package's minor version differs from the seed's (list volatile
# deps under pytest's `testmon_ignore_dependencies` ini to exempt them).
# [[workspace.cache]]
# name = "testmon"
# seed_path = "./.cache/testmondata"       # host-side warm copy
# workspace_path = ".testmondata"          # where it lands in the workspace
# refresh_enabled = true                   # default true
# refresh_branch = "main"                  # default "main"
# refresh_interval_seconds = 3600          # default 3600
# refresh_command = "uv run pytest --testmon -q"
# env = { TESTMON_ENV = "shared" }         # exported for the cache's tooling

[github]                         # whole section optional; PR flow runs only if present
repos = ["Org/repo"]             # repos scanned by the PR flow (empty — PR flow off)
base_branch = "main"             # default "main" — PRs into this base are scanned
min_age_minutes = 15             # default 15 — ignore PRs younger than this
poll_interval_seconds = 60       # default 60
enabled = true                   # default true
skip_authors = []                # review comments by these authors are ignored
token = ""                       # DEPRECATED, last in the chain (see "GitHub credential" below);
                                 # use Settings → Connections → GitHub → Connect instead
# With several of "Your computers", PR review and issue handling run on ONE of
# them: settings.json's synced `github.automation_device` (Settings → Your computers →
# PR review and issue handling → Run here) — see "Where PR review and issue
# handling run" under Web-exposed settings.
# Automated issue handling (opt-in, OFF by default): new issues in issue_repos
# each get a coding session on a fresh branch. issue_repos is separate from the
# PR-review `repos`; these knobs are independent of the PR ones above.
issues_enabled = false           # default false
issue_repos = ["Org/repo"]       # ["owner/name", ...] to watch for new issues
issue_min_age_minutes = 15       # default 15
issue_poll_interval_seconds = 60 # default 60
issue_skip_authors = []          # issue authors to ignore
# Per-repo overrides of the PR-review knobs above, keyed by the "owner/name"
# slug (quoted — a slash is not a bare key). Each watched repo is its own card
# in Intake → Pull requests, so each can carry its own agent CLI, base branch,
# grace period and skip list; the flat fields above stay the DEFAULTS, inherited
# by every table that omits the key. A slug that is not in `repos` is never
# consulted. Keep these tables LAST in the section — after this header every
# bare key belongs to IT, not to [github].
[github.repo_settings."Org/repo"]
agent = "codex"                  # only this repo's reviews run on codex
base_branch = "develop"          # its PRs target develop, not `main` above
min_age_minutes = 0              # review it as soon as the PR opens
skip_authors = ["renovate[bot]"] # whose review comments to ignore here
# The issue-handling twin, keyed by a repo in `issue_repos`. Same keys minus
# `base_branch`, which issue work never honours (an issue session branches off
# the repo's own default).
[github.issue_repo_settings."Org/repo"]
agent = "aider"                  # only this repo's issues run on aider
min_age_minutes = 60             # let issues here settle for an hour

[mindflock]                        # engine routing — see WARNING below
enabled = true                   # default true — route pipeline sessions through the engine
mode = "worktree"                # "worktree" (default) or "clone"
open_cursor = true               # default false — open each provisioned workspace in Cursor
skip_permissions = true          # default true — launch claude with --dangerously-skip-permissions
max_sessions = 5                 # default 0 (no limit) — ingested sessions (tickets, PRs, issues) alive at once
```

> **WARNING — section must be named `[mindflock]`.** Both the pipeline
> (`ticket_ingestion/config.py`) and the engine (`session/provisioned.py`) read the
> engine-routing section as `raw.get("mindflock")`. A leftover section from an
> earlier project name is **silently ignored** — every key in it, including an
> `enabled = false` you meant to apply, reverts to its default. If you migrated
> an old config, rename the section.

### Ticketing providers

`[ticketing].provider` selects the source; each provider reads the subset of
`[ticketing]` keys it needs. The web Incoming work (formerly Intake) → **Tickets** tab renders exactly
these fields and a "Test connection" button that auto-fills `member_id`.

| Provider | Required keys | Notes |
|---|---|---|
| `github_issues` | **none** | The zero-config on-ramp, and the catalog's first entry. The credential is the one GitHub connection (see "GitHub credential" below) — the card offers no Token field; an `api_token` a previous release stored on the source is still read as the last fallback this release, with a notice in Settings → Connections, and ignored from the next. `project` falls back to the source's `repo_url`, then `[repository].url`, then this checkout's `origin`. No workflow states. |
| `shortcut` | `api_token`, `member_id` | `workflow_state` optional (workflow-state id; integer `workflow_state_id` also works), `ingest_labels` optional (see below), `start_state` optional. Archived stories, and stories under an archived epic, are always excluded — see below. |
| `jira` | `base_url`, `email`, `api_token` | Jira Cloud, `assignee = currentUser()`. `member_id` (accountId) optional. `workflow_state` optional (status id → `status = <id>`), `start_state` optional. |
| `linear` | `api_token` | GraphQL `viewer.assignedIssues`. `workflow_state` optional (state id), `start_state` optional. |
| `asana` | `api_token`, `project` (workspace gid) | Tasks with `assignee = me`. No workflow states. |

Every source also takes an OPTIONAL-in-TOML-but-required-in-the-UI `repo_url`
(the repo that source's tickets clone into) — set it per source; there is no
global default repo. A source whose tickets span several repos lists them in
`repos` instead (see "A source spanning several repos" below). `workflow_state` gates ingestion so a ticket only gets a
session once it reaches the chosen state (blank = any state — except on a
source with `needs_filter = "on"`, which every source added in Incoming work gets:
there blank means *start nothing* until a state or `ingest_labels` is set. A
state still holding a typed name rather than an id also starts nothing until
Incoming work's Test swaps it for the id). The Incoming work →
**Tickets** tab loads the live state list per source (Shortcut/Jira/Linear).
The same list feeds the optional **`start_state`** ("Move to state on start"),
which is the other direction: where a ticket goes once a session starts for it.
In the provider catalog (`GET /api/settings/providers/ticketing`) it is a field
of type **`state_one`** — a single destination, as against the multi-select
filter `workflow_state` renders as — and it is only offered by the providers
that can write a state back.

**Ingest filters are enforced twice.** `workflow_state` and `ingest_labels`
gate the scan, and they are checked again against a fresh read just before a
queued ticket launches (and when a restart re-enqueues it). Moving a queued
ticket out of the ingest state, or removing its ingest label, cancels it; see
[ingestion-pipeline.md](ingestion-pipeline.md#story-flow), step 2.

**Shortcut can also gate ingestion on a label.** `ingest_labels` takes one or
more comma-separated label names (`ingest_labels = "brainflight"`); a story is
only auto-ingested once it carries at least one of them, matched
case-insensitively. It stacks with `workflow_state` (in an ingest state AND
labelled), so it is the opt-in for a board where every story sits in the same
state for everyone and the label is how you hand one ticket to MindFlock. It
also bounds `assignee_scope = "anyone"` on its own — "anyone's stories labelled
`qa`" is as narrow as "anyone's stories in Ready for QA". The Assigned tickets
panel still lists unlabelled stories, marked *missing an auto-start label*, and they
can still be started by hand. A story filed from MindFlock (New → **Ticket**)
gets the first label, so the source can see it. Other providers reject the key
at load time.

**`project` has a second job: it is the FILING target.** Reading tickets works
without it on three of the five providers; filing one (New → **Ticket**, which
every provider supports) does not, because a tracker has no workspace-level
ticket to create:

| Provider | What `project` must hold before a ticket can be filed |
|---|---|
| `jira` | The **project key** (`ENG`). Required — a Jira site has dozens of projects owned by teams who would not thank you for a stray ticket, so there is nothing to guess. Without it the source is shown disabled in the picker, with that sentence. |
| `linear` | The **team key** (`ENG`), which MindFlock translates to the team id `issueCreate` wants. Optional only in a **single-team** workspace, where there is exactly one right answer; with two or more teams it is required. |
| `asana` | The **workspace gid**, which this provider already required for reading. |
| `github_issues` | Nothing new — it resolves through the existing repo ladder (`project` → `repo_url` → `[repository].url` → this checkout's `origin`). |
| `shortcut` | Nothing — a new story lands in the **first state this source ingests from** (`workflow_state`), or Shortcut's own default when the source ingests from everywhere, carrying the first `ingest_labels` label when one is set. |

**`member_id` becomes the assignee of a filed ticket** on every provider that
supports it. That is not a nicety: `search_assigned` looks tickets up *by*
assignee, so a ticket filed onto nobody is one the source can never list again —
and never auto-ingest. (GitHub's assignment is best effort: a token without push
rights makes GitHub drop the field silently, and the issue is still filed.)

**Shortcut also filters archived work, implicitly.** Alongside `workflow_state`,
`ingest_labels` and `assignee_scope`, a Shortcut source silently narrows to what Shortcut's own
boards show: archived stories, and stories under an archived epic, are neither
ingested nor listed, so an otherwise-matching `workflow_state` will ingest less
than the state's own count suggests. **No setting disables it**, it applies to
no other provider, and it does not cover a force-start by id
([ingestion-pipeline.md](ingestion-pipeline.md#current-behavior-caveats)).

Each source also takes an optional **`agent`** — the coding CLI its sessions run
(`claude`, `codex`, `aider`, `goose`, `opencode`, `cline`, `antigravity`, or a
provider you defined yourself). Unset falls back to `[mindflock].agent` and then
the app's default program, so omitting it changes nothing; set it to route
different queues to different CLIs (one to a hosted CLI, another to a fully local
model). An unknown name is rejected at load time with the valid list. See
[ingestion-pipeline.md](ingestion-pipeline.md#which-agent-cli-a-ticket-runs).

Every ticket becomes a branch `feature/<slug>/<name>` and a session titled
`<slug>`, where `<slug>` is source-scoped (`sc-123`, `jira-PROJ-1`,
`lin-ENG-5`, `gh-42`, `asana-<gid>`) so workspaces never collide. With multiple
sources the slug prefix is the source `id`, so two of the same provider stay
distinct (`jira-PROJ-1` vs `jira-us-PROJ-1`). Dedup state in `state.json` keys on
the slug and each source keeps its own poll checkpoint under
`last_run_timestamps`, and processed tickets are recorded under their
provider-scoped slugs (`sc-<id>`, `jira-PROJ-1`, …).

Layered/env resolution (productization path, no `config.toml` needed):
`MINDFLOCK_TICKET_PROVIDER`, `MINDFLOCK_TICKET_TOKEN`, `MINDFLOCK_TICKET_BASE_URL`,
`MINDFLOCK_TICKET_EMAIL`, `MINDFLOCK_TICKET_MEMBER_ID`, `MINDFLOCK_TICKET_PROJECT`,
`MINDFLOCK_TICKET_AGENT` override the settings store, which overrides
`[ticketing]`. `MINDFLOCK_INGESTION_AGENT` does the same for `[mindflock].agent`.
While `MINDFLOCK_TICKET_PROVIDER` is set the pipeline polls that one env-built
source and **ignores every source saved in Incoming work**; `GET /api/mindflock/status`
says so (`env_override: {provider, hides_ui_sources: true}`) so the UI can.

**Edits reach the running pipeline.** The pipeline reads its sources, the
GitHub token / repos / switches and which device runs them once, at boot. Every
write of one of those — a local save in Incoming work or Settings
(`PUT /api/settings/ticketing/sources`, `POST /api/settings` with a `github`
group), or a value synced in from another device — is compared against a
restart signature (`settings_hooks.pipeline_signature`: a digest of every field
of every source, secrets hashed, plus the GitHub token hash, repos and switches,
plus `automation_here`). When it moved and the pipeline is wanted, the server
restarts its child **2 s after the last change** of a burst, so a form that
saves on every blur restarts once, and logs one line naming the changed keys
(`github`, `ticketing.<id>`, `automation` — never values). A GitHub grace
period or skip author doesn't restart anything. A source missing a required
field (a Shortcut card without its member id yet) no longer makes the pipeline
exit: that source is skipped — the status names it and the field — and the
other sources and PR review keep running. PR review and issue handling boot
the pipeline on their own; they no longer need a ticketing source to exist.

### A source spanning several repos

A source's `repo_url` names one repo. When its tickets span several (a backend,
a frontend, a scanner), give it `repos` instead — a list of `{url, hint}`
(settings.json, and config.toml, which also takes bare URL strings). In Incoming work →
**Tickets** that is the source's **+ Add repo** (Edit on its heading): a URL plus an optional
hint per row.

- **Back-compat both ways.** A source with one repo is stored exactly as before:
  `repo_url` only, no `repos` key. With two or more, `repos` is stored AND
  `repo_url` is kept equal to its first entry, so anything that only knows
  `repo_url` (an older MindFlock on a synced device, a script) still sees a
  working repo. A source with no `repos` reads as the one-element set
  `[repo_url]` (`TicketingSource.repo_entries`,
  `TicketProviderConfig.repo_targets`).
- **`hint`** is optional free text: comma-, semicolon- or newline-separated
  terms (`frontend, ui`) that a ticket's labels and title are matched against.
  The repo's own name and the words of its name no other repo shares already
  count, so a hint is only needed for words the name doesn't contain. Hints mean
  nothing with one repo and are not stored then.
- **Routing**, for every ticket of a multi-repo source, the pipeline's and a
  manual **Begin work** alike: a matching label → a title naming exactly one
  repo → the agent CLI's one-shot answer → the first repo. A ticket that needs
  several starts in the first and is told, by absolute path, to make the change
  in each other repo on its own branch and open a separate PR. The full rules,
  the recorded decision (`state.json` `ticket_routes`) and the prompt text are in
  [ingestion-pipeline.md](ingestion-pipeline.md#a-source-spanning-several-repos).

### Local model (`[local_model]`, settings store only)

Runs sessions against a model served on this machine — no subscription, no API
key, and nothing typed or edited leaves the box. Configured in the Settings →
**Agents → Local model** screen (not `config.toml`, because the screen probes your server
to list its models), stored in `~/.mindflock/settings.json`:

| Key | Values | Notes |
|---|---|---|
| `enabled` | bool | Off (the default) is an exact no-op on every launch path |
| `runtime` | `ollama` \| `lmstudio` \| `custom` | `custom` = any other OpenAI-compatible server (llama.cpp, vLLM, a LiteLLM proxy) |
| `base_url` | URL | Blank = that runtime's documented default (`:11434`, `:1234/v1`). Point it at a LAN box to share one GPU across a flock |
| `model` | string | Exactly as the server names it; MindFlock adds whichever prefix the CLI needs |

Supported by **codex**, **aider** and **goose**. Claude Code speaks only the
Anthropic API, so a session on it keeps using that — `mindflock doctor`'s
`local-model` check says so explicitly rather than letting it pass silently. See
[providers.md](providers.md#local-models-local_modelspy) for the per-CLI mappings
and where each was verified.

Local models **outrank** an auth profile. Where both would route the same CLI,
the local overlay wins on env and the profile's routing flags are dropped, so a
session configured to stay on this machine cannot be pulled off it by an account
pin.

### Routes (`flights`, settings store only)

The `flights` group of `~/.mindflock/settings.json` (`FlightsSettings` in
`backend/config/settings.py`). Saved with the usual partial `POST
/api/settings` (`{"flights": {"pr_review_plan": "…"}}`; `""` clears it) and
returned by `GET /api/settings` under `settings.flights` **only when set** —
an absent key reads as `""`.

| Key | Values | Notes |
|---|---|---|
| `pr_review_plan` | a saved route's id (`p_xxxxxx`) or name | The route **Run the PR review** flies on an open PR's session (`POST /api/pr-review`, MCP `run_pr_review`, docs/flights.md "Run the PR review on an open PR") when the call names none. `""` (the default) = none: the action then answers 400 `no_plan` unless a `plan` is passed. A name is matched case-insensitively; a route deleted later answers 404 `unknown_plan` |

### Updates (`updates`, settings store only)

The `updates` group of `~/.mindflock/settings.json` (`UpdatesSettings` in
`backend/config/settings.py`): how THIS machine takes a new MindFlock version.
Machine-local — never synced to your other devices (each install updates
itself). Set it in Settings → Updates, with `POST /api/update/mode`, or with
`mindflock update --auto on|ask|off`; `GET /api/update/check` reports it as
`mode` / `mode_set`.

| Key | Values | Notes |
|---|---|---|
| `mode` | `auto` \| `ask` \| `off` \| `""` | `auto`: a new version is installed as soon as it is found (checked every 30 min) and the server restarts onto it at the first minute nobody types into a terminal, or after 30 min regardless — sessions keep running. A development checkout updates from its own default branch (fast-forward only, nothing uncommitted) and starts at that quiet moment. A failed automatic attempt at a version is reported once and not retried for 6 h. When a desktop app manages the engine it does this itself and the server stands aside. `ask`: one `update.available` per version, only when this device can act on it. `off`: no checks and no announcements (a manual check still works). `""` (never chosen) acts as `ask`; the desktop app migrates its own old "Install updates automatically" switch into it once |

### Disk cleanup (`cleanup`, settings store only)

The `cleanup` group of `~/.mindflock/settings.json` (`CleanupSettings` in
`backend/config/settings.py`): the worktree garbage collector on THIS machine
(`backend/web/core/worktree_gc_driver.py`). Machine-local — never synced (what
is on this disk is this disk's business). Set it in Settings → **Disk
cleanup**, with `POST /api/cleanup/settings`, or with `mindflock clean --mode
auto|ask|off --after-days N`. `MINDFLOCK_WORKTREE_GC=0` turns the background
pass off whatever the mode says.

The same setting covers what sessions' agents leave behind outside
MindFlock's folders (`backend/web/core/disk_ledger.py`): Claude Code's temp
folders (`$TMPDIR/claude-<uid>/…`), UI-preview sandboxes and run folders,
throwaway clones in the temp dir, agents' own worktrees
(`<repo>/.claude/worktrees/…`, only once merged) and GitNexus indexes whose
checkout is gone. Each pass also ties every leftover to the session that left
it and keeps a ledger with a log of what went to Left over and how big it
was (`~/.mindflock/disk_ledger.json`). `after_days` is their age line too (a
preview sandbox: one hour). `MINDFLOCK_DISK_LEDGER=0` leaves them out.

| Key | Values | Notes |
|---|---|---|
| `mode` | `auto` \| `ask` \| `off` \| `""` | `""` (never chosen) is `off`: **nothing moves without a press** (below). `auto` (Settings › Experimental, marked not yet proven): a background pass (15 min after start, then every 6 h) moves the provably safe leftovers to Left over by itself (nothing is deleted: below), at most 25 per pass, and so do the finished-folder tidy, the stray and temp sweeps, the merged-branch tidy and the home's own removals. `ask`: the pass only looks, and the first time the safe set is big enough (≥ 2 GB or ≥ 10 items) it says so ONCE (`system.cleanup_available`, the bell's "Leftover worktrees can be cleaned up" rule); it says so again only after something has been collected and a new pile has built up. `off`: no pass, no notice — Left over, the Settings list and `mindflock clean` still work on demand. An `auto` chosen before 1.0 is switched to `off` once (`core/tidy_default.py`) and the 1.0 news says so in one line |
| `after_days` | integer 1–3650 (unset = 14) | How long a worktree must sit unused before it can count as safe. "Used" is read only from signals a read cannot move: the newest entry of the worktree's own HEAD reflog (a commit, checkout, reset, the `worktree add` itself; else its HEAD commit's time), its creation record, and MindFlock's session records (a close, a session's last update). Never the folder's or the git index's mtime: anyone's `git status` rewrites the index, and that would reset the clock on every scan. Work that never reached a commit shows as uncommitted and keeps the worktree anyway. A folder a session in Recently closed names is not on this line: it is judged as Left over judges it (`finished_tidy.may_put_away`, one function for both lists): it can go a day after the close (an agent's session: 10 minutes) when nothing in it would be lost, and putting it away keeps its Recently closed row, so Reopen brings it back |

#### Nothing goes without a press (1.0)

The owner, 2026-12-30: "List, one click". With the default settings no code
path removes a folder, branch or file, or ends a program, without a press:
the **Left over** list is the product (To-do → Left over, one calm place,
grouped: folders, branches, programs still running, sessions still open).
Each closed session's folder that can lose nothing is listed with its size
and one line of why it is safe, with **Put away** and, for all of them, **Put
away all that are safe · 4.2 GB** (their size: they move to Put away, nothing is freed yet) (`GET /api/leftovers` → `ready`, judged in the
background; `POST /api/leftovers/remove`, owner-only, judged again per
folder through `finished_tidy.may_go` and `removals.away`). Automatic tidy is
`cleanup.mode = auto` only, under Settings › Experimental, marked not yet
proven. Stopping an agent (sleep, auto-close of a finished worker, a quiet
session) stays on: it is resumable and its folder is kept; what else its
pane left is ended only after a close or sleep a person pressed, and is
otherwise listed under Programs still running with End it.
`tests/unit/test_nothing_goes_without_a_press.py` walks every caller of the
removals door and says what stands behind each (a press, `auto`, MindFlock's
own scratch, a session someone asked for, a route the person started), and
runs every automatic pass with the default settings to prove the door is
never called.

#### Nothing is deleted in place: the holding folder (1.0)

The owner, after judge 8: eight judges in a row found a way for an in-place
delete to lose something (a `git worktree remove` that stops half way, a
file written during the last process read, a `node_modules` git tracks a
patched package in, a pin dropped by an undo). So no press and no pass
deletes the person's bytes in place. A folder that "goes" — **Remove**,
**Put it away**, **Throw it away**, Disk cleanup's **Clear**, **Delete**
of a session or workspace, a launch that needs a closed folder's branch,
the tidy under `auto` — is MOVED whole, by one `rename` on the same volume,
into `<home>/held/<id>/` (`core/holding.py`, next to the worktrees root so
the rename never crosses a volume). Nothing is copied then deleted: a folder
that can't be renamed (another volume, a lock) stays, and says why. A linked
worktree stays registered with git (`git worktree repair`; if git can't be
told, the folder goes back by the same rename), its HEAD is detached at the
same commit so its branch is free, and a pin (`refs/mindflock/held/<id>`)
holds that commit. Left over lists the holding folder as one more group,
**Put away · N folders · X GB**: **Put back** per row (the rename back, git
repaired, HEAD back on its branch when the branch is free and unmoved, the
branch made again at the same commit when it was deleted meanwhile;
Reopen does the same) and **Move all to Trash** for all, or **Move to
Trash** per row under More — asked first, owner-only (`POST
/api/leftovers/empty`). MindFlock never deletes a person's folder: Move to
Trash moves it whole into the operating system's own Trash (below). Nothing
goes to the Trash by itself in 1.0. No pass and no undo deletes a pin; Put
back (and the Trash) drops one only when a local branch or tag holds its
commit too. Within a closed folder
that stays, nothing is deleted either (no `node_modules` slimming).

The move sits at the door that deletes, not at its callers (judge 9): the
engine's `GitWorktree.Cleanup` (Kill), `Remove` and `Setup` (a folder found
at a new session's path), the provisioned clone's `Cleanup`,
`cleanup_worktrees`, and `removals.remove` for any folder with a `.git` at
its top (a temp clone Disk cleanup removes, by its button or its pass) all
call `holding.put`, whatever root the folder sits under; when the move is
impossible nothing is deleted instead, and the caller says why.

One delete, by structure (judge 10). In the whole backend a tree or a
person's file is deleted in place by one function only, `removals.remove`,
and only with a proof (`removals.Made`) that the same call made the path and nobody has touched
it since — `removals.mkdtemp` (a private folder, mode 0700, a random name),
`removals.made` (taken right after the caller's own last write: a change
since, or another name for it, and it moves instead) or
`removals.pristine_checkout` (a failed start's checkout while git sees
nothing changed, untracked, ignored, hidden or nested in it). A name is no
proof: everything else `remove` is given — a working folder, a plain folder,
a scratchpad, a preview sandbox, a single file, a failed clone's leftovers,
a `*.clone-tmp` stray, a deleted peer share, what a re-clone needs the path
of (no more `<path>.kept-<time>`), a stale verify checkout — is MOVED to
the holding folder, and nothing in the holding folder is ever deleted.
MindFlock's own state files (its records, markers,
lists) go through `removals.drop_state`, which deletes a file only where
MindFlock keeps its state. `tests/unit/test_one_delete.py` walks the AST of
every backend module for `shutil.rmtree`, `os.remove`/`unlink`/`rmdir`, a
`.unlink()`/`.rmdir()` and a git line with `worktree remove`, `branch -D`
or `clean -f`, and fails on any function not named in its short allowlist,
each entry with what it deletes and why that is never someone's work; a new
door fails there, in unit. The one delete in place that stays outside it is
`mindflock uninstall`, the person's own: its words say that worktrees are
deleted, not put away, and that `--purge` deletes the holding folder
(`~/.mindflock/held`) with everything in it.

MindFlock never destroys a person's folder (judge 12). Twelve judges found
each fault in the one place MindFlock still deleted bytes itself (Empty),
and each cure grew new holes (counting commits, then keeping every commit:
blobless clones that could never be emptied, a `.kept.git` nobody saw,
borrowed objects, a row per remote branch). So that place is gone. **Move
to Trash** moves a held folder whole and untouched — its `.git`, nested
repositories, ignored files, everything — into the operating system's own
Trash by one rename on the same volume, or one system call that does that
rename (`core/os_trash.py`): on macOS `NSFileManager trashItemAtURL` (what
Finder uses, so the Trash's **Put Back** knows where it came from) into
`~/.Trash` or the volume's `.Trashes/<uid>`; on Linux and WSL the
freedesktop.org Trash (`$XDG_DATA_HOME/Trash`, else the volume's
`.Trash/<uid>` or `.Trash-<uid>`), a `.trashinfo` written first (its
`Path` the held folder, `DeletionDate` local time); on Windows the Recycle
Bin (`SHFileOperationW` with undo; a drive with none is refused, never
deleted outright). There is no copy-then-delete: with no Trash on the
folder's volume the press is not offered, and the row says why and where
the folder is, for the person to remove themselves. The dialog says "Moves
it to the Trash. It leaves your disk when you empty the Trash." git's note
of a held worktree (the main repository's `.git/worktrees/<id>`: its
index, HEAD, `refs/worktree/*` and its submodules' repositories under
`modules/`) is **locked** from Put until its record goes (`git worktree
lock --reason "put away by MindFlock"`), so the person's own `git gc`
never prunes it while the folder is held or in the Trash, and the Trash's
Put Back (into the holding folder, where it was trashed from) is a working
checkout again, and its row comes back in Left over. Put back unlocks it;
a lock the person set (another reason) is never taken off. At Move to
Trash, and again when the record goes, every commit the note names is
pinned in the same repository (plain `update-ref`, no fetch): HEAD as it
is then (a commit made after the Put too), `refs/worktree/*`,
`refs/bisect/*` and what a stopped merge, rebase, cherry-pick or revert
needs, under `refs/mindflock/kept/<id>/…`. The record waits out of the
list while the folder is in the Trash. **An emptied Trash asks for nothing**
(the owner's rule, 2027-01-02, over judge 14's row until Forget it): when the
folder is no longer at its Trash path, nor back in the holding folder or at
its path, and that Trash folder can be read, the next look at Left over
forgets it by itself, as Forget it would (below), with one line in
`logs/removals.log`. A folder dragged out of the Trash looks the same and is
forgotten too: it keeps its files, not its link to the repository. Unsure
keeps everything, with no row: a Trash that can't be read (a drive not
mounted, no permission) or Windows' Recycle Bin, which names no path
MindFlock can look at. Left over lists only folders that exist; the API's
Forget still takes such a record by id
(Windows: a move into the holding folder or the Recycle Bin that Windows
refuses says why in words, not its code: most often a program has the
folder, or a file in it, open, and Windows moves no folder while one does.
A directory junction is a link there, as a symlink is: never entered when
a folder is sized or compared, never put away itself)
(`POST /api/leftovers/forget`, owner-only; `mindflock leftovers forget`).
Until then the note stays locked and pinned; a folder that shows up again
at its Trash path or in the holding folder is its old row again by itself.
Forgetting pins every commit the note names AND every
entry of the note's HEAD reflog (`refs/mindflock/kept/<id>/reflog-<n>`,
listed under Commits kept) and what was staged (the note's index written
as a tree, a commit "<name>-staged" under `refs/mindflock/kept/<id>/staged`
when it differs from HEAD's), then the note is unlocked and, when the folder
is gone for good, that ONE note is removed (`git worktree remove` of that
entry, never a blanket `git worktree prune` that could take another tool's
notes; Forget means gone: the owner's rule, 2027-01-02, over judge 15 X2).
Unsure (a Recycle Bin MindFlock can't look in) leaves the unlocked note to
git's own prune. Then the record goes, and so does MindFlock's line that it
made the worktree (`worktrees_created.jsonl`) once its branch is gone too; a folder
that turns up in the holding folder afterwards is listed as "a folder
without its git record", Move to Trash only. A whole clone is not put away
while any worktree note in it belongs to a live record (held, in the Trash,
no longer in the Trash) or a folder that exists (judge 15). Only branches,
tags and MindFlock's pins (`refs/mindflock/kept/*`, `refs/mindflock/held/*`)
hold a commit; MindFlock's other refs (checkpoints, PR heads) are deleted
or moved only through `holding.move_ref`, which pins the old value first; a note
holding submodule repositories stays locked instead, as its own row
("History of w1's submodules, 12 MB · Drop": `POST
/api/leftovers/drop-note {note, seen}`, owner-only, `seen` the name the
dialog named). A record is honoured only when its id is its folder's name
and its folder is directly in that record folder of the holding folder;
any other is never listed, moved or cleared, and is logged once. Its pins
stay, listed under **Commits kept** with **Drop**. No commit is counted or fetched: `keep_commits`,
`held/.kept.git` and the per-commit rows are gone. `MINDFLOCK_TRASH_DIR`
names a Trash folder to use instead (freedesktop layout); the test suite
sets it per test, and a test run that names none is refused, so tests never
touch the owner's Trash. Drop never trusts a remote-tracking ref: a commit
is "held elsewhere" only when a local branch, a tag or another of
MindFlock's pins has it, and Drop deletes the ref only — git deletes the
commit at its own next `gc`; its words say so.

Where a row's commits are is always said (judge 14), never counted: a
worktree's row "Its commits stay in <repo>, under Commits kept"; a held
folder that is a whole clone (its own `.git` directory) "A whole clone:
commits never pushed exist only in it", one holding a clone "Holds a whole
clone (<path>): …", and its Move to Trash dialog adds "…and leave with it
when you empty the Trash". The clone search (judge 16) has no depth stop
and skips nothing by name but `node_modules` (where only `<pkg>/.git` and
`@scope/<pkg>/.git` are looked at), so `.venv/src` and `venv/src` are
searched; it stops at 0.8 s or 400,000 folder entries instead
(`holding.CLONE_SEARCH_S`, `CLONE_SEARCH_ENTRIES`). When it stops, or
node_modules holds a `.git`, the row says "May hold a whole clone (not all
of it was searched): commits never pushed could exist only in it" and the
dialog says so too.

Forget pins every commit, the reflog's and what was staged before it
unlocks anything; if any pin fails, nothing is unlocked and the row stays,
saying why ("couldn't keep what was staged: …"). A stopped merge's index is
kept too: its resolved files as they are, and each unmerged file's staged
versions beside it as `<path>.BASE`, `.OURS` and `.THEIRS`. A note kept for
its submodules has each submodule repository's `core.worktree` unset when it
points at a gone folder (git refuses to open the repository otherwise);
the old values are kept in its record.

One door moves a branch: `holding.move_branch` (judge 14). Before it moves
or deletes a local branch it pins the old tip under
`refs/mindflock/kept/<label>-tip-<time>` (Commits kept) unless the tip
stays held: in the new tip's history, or in a local branch, a tag or a
MindFlock ref — never a remote-tracking ref (`keep_tip` trusts those no
more either). If the pin can't be made, nothing moves. Every site calls
it: a clone's resume, a PR refresh (the PR branch's own tip, not only
HEAD), the base clone's refresh, a story's branch, the cache refresher,
`mindflock update`'s move back, session cleanup and Delete, Disk cleanup,
branch tidy, a landed flight, a verify run's leftover, uninstall and a
Rewind. `tests/unit/test_one_delete.py` fails on any `checkout -B`,
`branch -f/-M/-D`, `reset` of no paths or `update-ref` of `refs/heads`
outside it (the only names allowed: a branch the same call just made).
`keep_worktree` (before a Rewind or a PR refresh overwrites a checkout)
also keeps the index: the staged tree, written read-only from a copy of
the real index, as a second kept commit (`<label>-index-<time>`) when it
differs from both HEAD and the working tree.

The Shell tab's programs are the person's (judge 14). Which are theirs
is judged with no list of names (`session_reap.jobs_of`): an interactive
shell gives every job it runs its own process group, so a person's
program is in a group other than the shell's own and is the terminal's
foreground group or holds the terminal (stdin, stdout or stderr; Linux
reads `/proc/<pid>/fd`, elsewhere `lsof`). What the shell starts by
itself — gitstatusd, zsh-async or powerlevel10k workers, a precmd hook,
an agent started from an rc file — stays in the shell's group or holds no
end of the terminal: it is the shell's, ends with it, is never named and
never listed. A shell at its prompt never makes Delete ask. Close and
Move never signal anything in it: a tab still running the person's
programs stays open, and they are listed under Programs still running. A
Delete answers **409** `{"error": "shell busy", "programs", "detached"}`
and changes nothing; the dialog offers **End them and delete** (the
request's `end_shell`) or Cancel, and only that press ends them before the
folder moves. A job detached on purpose — `nohup` (it ignores the hangup;
Linux reads `/proc/<pid>/status`, macOS `kern.proc.pid`'s
`p_sigignore`) or `setsid` (another session) — is never signalled by any
of this, the agent pane's reap included: it is listed as left running and
the folder still moves. The session's own agent is never named: the agent
pane's own process and every one in its process group (the agent CLI the
launcher started, such as Claude Code, whose process is named by its
version) end with the hangup, even while they serve a port; only what
outlives the hangup (what the agent started in a session of its own, or
what ignores the hangup) is named.

A process of yours that is neither pane's (your own terminal, a dev server
started outside MindFlock) but works inside the folder is found by one
look at every process of yours (`lsof -a -d cwd -u <you>`, or `/proc` on
Linux; at most a second, and one look for a bulk Delete). MindFlock never
signals it. Delete answers **409** `{"error": "in use", "others": [names]}`
and changes nothing; the card says *Also in use by programs MindFlock
didn't start: <names>. They keep running; the folder moves under them.*
and offers **Delete anyway** (the request's `anyway`) or Cancel. Move to
Trash in Left over asks the same, with **Move anyway**. A look that can't
run (no `lsof`, past its second) says nothing about what runs there
(judge 17, Z2).

Put refuses, with words and touching nothing, a clone whose linked
worktrees live outside it (it names them: remove them first, or move them
in), since moving it would break them; a linked worktree whose folder is
gone, or one inside the clone, is no dependent. A repository that borrows
the clone's objects (`git clone --shared` / `--reference`) can't be seen
from the clone: it fails while the clone is held or in the Trash, and works
again the moment the clone is put back (from Left over, or from the Trash
into the holding folder and then Put back), since nothing was destroyed.

What overwrites a checkout in place keeps it first, too. **Rewind to here**
(`flight_kinds/checkpoint.py`) commits the worktree as it is — tracked and
untracked files, and since judge 12 each ignored file the reset (or the
stash it re-applies) would overwrite or remove (`holding.in_the_way`: git
overwrites an ignored file in its way without a word, e.g. an `.env`
ignored now but tracked at the checkpoint), added with `add -f` — through a
private index, so nothing of it is touched, on top of its HEAD, and keeps
it under `refs/mindflock/kept/rewind-<time>` before its `reset --hard`; if
the keep fails, the Rewind is refused. A PR checkout's refresh does the
same for its `checkout -B` and `reset --hard` (`holding.needs_keep`, which
looks at ignored files in the way too), and so does a clone session's
resume when its checkout is on another branch.
`tests/unit/test_one_delete.py` also finds `reset --hard`, `checkout -f` /
`checkout -- <path>`, a `checkout` of a ref or `-B`, `switch`, `restore`,
`update-ref -d`, `merge`/`rebase`/`cherry-pick`/`revert`/`am --abort`,
`stash apply`/`pop`/`drop`/`clear`, `worktree prune`, `gc --prune` and
`reflog expire`: each use keeps first or is named with its reason (most
write no file: `-B` with no start point, `--detach` where HEAD is). A failed start never forgets a worktree note it
did not make: a path git already notes for another worktree (moved by
hand, or missing) is refused with words and nothing is touched.
`removals.pristine_checkout` reads the checkout's shape before git's checks
and again after; a record stuck in "moving" whose rename never happened is
cleared after an hour.

Delete, Close and Kill end the agent and its tmux session first, and its
shell's tmux session, then move the folder, then take its pins; an agent
or a shell that won't end leaves the folder where it is, and the teardown
says what is still running. A Delete also ends what the shell's panes ran
that outlived the hangup, before the folder moves. Any other close — a
Move's included, which is the person's press — ends only what the agent
pane's own process tree left; a job the agent detached and what the Shell
tab runs stay running, listed under left running. A clone session's resume pins its branch's tip first
(`refs/mindflock/kept/resume-tip-<time>`), and moves the branch with
`checkout -B` only when that tip is in its HEAD's history; otherwise it
refuses with words and leaves the branch and the checkout as they were.
`tests/unit/test_one_delete.py` finds `branch -f`/`-M`, `reset` that moves
a branch and `update-ref refs/heads/…` too. A pin Put back keeps (its
commit was on no branch then), and a pin of a folder that went to the
Trash, is recorded and listed under **Commits kept**, with **Drop**, asked
first, naming the commits only it holds (`POST /api/leftovers/drop-pin
{ref, seen}`, owner-only; more by then and it stays). If the holding
folder's `flock` can't be taken, Put, Put back, Move to Trash and Drop
refuse rather than run on a lock only this process sees. Disk cleanup's
"safe" for a checkout counts a detached HEAD's commit as work. A worktree
nested in the folder (an agent's `.claude/worktrees/<name>`) is told to git
at its new place too, its HEAD detached and pinned (`<id>-n1`, …); a
submodule whose git folder lives outside gets its two notes pointed there;
Move to Trash points its `core.worktree` into the Trash (git works in it
there), the Trash's Put Back points it at the holding folder again, and Put
back points them home again. Before a branch is deleted
(`holding.keep_tip`) a ref other than it must hold its tip, else the held
folder pins it (`<id>-t1`). Put, Put back, Move to Trash and that check take
turns (one lock: the process's threads and an `flock` on
`<home>/held/.lock`). Move to Trash acts only on a held folder that is
there; a stop half way ("trashing" in its record) is finished by the next
read of the list. Disk cleanup's "safe" for a checkout reads its gitignored
files (`at_risk_ignored`) and its hidden edits (skip-worktree,
assume-unchanged) as well. A kept file is written back only where nothing
is at that moment (linked into place, never written over a file made
meanwhile). `tests/unit/test_holding_doors.py` traces each route on real
folders under and outside today's roots, hammers Put back and Move to
Trash on one id 200 times, and covers nested worktrees, submodules and the
tip pin. `tests/unit/test_holding.py` traces every removal path (one
`rename` of the folder, no delete inside it, no `git worktree remove`), Put
back's byte-for-byte return (ignored files, a staged file, a detached
HEAD), a failed rename that leaves everything as it was, the one rename
into the Trash and the Trash's Put Back, and that no `pressed_by_person`
delete is left. `tests/unit/test_leftovers_r12.py` covers the Trash on each
system (a scratch Trash, never the owner's), its refusals, Drop, Put's
refusal and the ignored files in the way.

#### Finished work's folders, and the one rule for what goes

A closed session no longer needs to keep its folder so that it can be
reopened: when the folder goes, **Reopen puts it back at the same path**
from its branch (`backend/web/core/finished_tidy.py`; the person's Remove,
or the pass in `finished_tidy_driver.py` every 2 minutes under `auto`). The
agent's conversation is found again because the path is the same. Every way
back uses it: Recently closed, Undo, a follow-up to a closed session, Not
done yet, sent-back work, `mindflock reopen`, MCP and the phone all go
through the one reopen (`server._reopen_closed_entry`).

Under `auto` new work follows this by itself, and work closed before this
version first ran goes too. With `ask`, one quiet card says how much of it
can go ("139 GB of finished work can go. Everything is saved in git.") with
**Clear it** and the list one click away (`GET /api/cleanup/finished`);
Clear it takes all of it at once in the background with one progress line
(`POST /api/cleanup/finished/clear`; letting the card go, or `POST
/api/cleanup/finished/not-now`, is Not now).

**Only what cannot lose anything can go, by a press or under `auto`.**
Everything else stays and is offered in To-do → Left over with its one
reason and its size (under `auto` it also loses its rebuildable folders).

| What | When it can go (a press, or by itself under `auto`) | What stays | What keeps it |
|---|---|---|---|
| A session an agent started (worker, ticket, PR review, judge, team-run task), once closed | 10 minutes after the close (an Undo inside that finds it untouched), when nothing in it can be lost (below) | Its branch, its conversation, its Recently closed entry | Anything in the "kept" list below: then it is offered |
| A session you started, once closed | A day after the close, on the same rule | The same | The same |
| A sleeping, paused or running session, or one a route, team run, queued prompt or queued launch names | Never: it is not finished | Everything | — |
| `.venv`, `node_modules`, caches | With the folder; in a folder that stays, they alone go (never `dist`, `build`, `out`, `vendor`), each a whole folder git ignores, inside the worktree, with the processes read again right before; the worktree's preparation rebuilds them | — | A program in the folder, a reading that can't tell, a `.git` file or folder anywhere inside (a checkout with its own commits, e.g. `pip install -e git+…` into `.venv/src/`), a folder just reopened, held by a session or locked |
| A `.env` (any ignored file) with the same bytes as the main checkout's | With the folder; Reopen copies a top-level `.env*` back from the main checkout | — | Different bytes: the folder stays and is offered |
| The agent CLI's local settings file (`.claude/settings.local.*`) holding only what MindFlock wrote (its hooks and status line) or copied from your checkout | With the folder | — | A setting someone added: the folder stays |
| A `*.clone-tmp` a crashed clone left | An hour after its last change | — | A process in it |
| An empty folder of the worktrees root's own levels (`~/.mindflock/worktrees/<owner>/…`), an empty General folder | An hour after its last change (General: after `after_days` unused) | — | Anything in it, a session, closed entry or creation record naming it; the inside of a worktree is never looked at |
| A `git worktree list` entry whose folder is merely missing | Never: only the step that removed a folder forgets its entry, by name (a worktree moved by hand or on an unplugged drive keeps its git) | Everything | — |
| A folder a crashed session left with no Recently closed entry, or one renamed by hand | Never by itself: Disk cleanup offers it, and a person removes it | Everything | — |
| A merged branch MindFlock cut | Only with Disk cleanup's own removal of its worktree, as before | — | Not merged, or not cut by MindFlock |
| Preview sandboxes, agents' temp folders and clones | Disk cleanup's pass, as before (one hour for a preview sandbox) | — | A process in it |

**Kept (and offered), whatever the mode:** uncommitted changes or untracked
files, bytes git's "clean" can't vouch for (a clean or smudge filter
covers some file — a notebook's outputs a filter strips, Git LFS — or a
file's bytes on disk are not what git would check out under its
line-ending rules: "clean" to git, yet those bytes exist only there), a
merge, rebase, bisect, cherry-pick or revert under way (asked by
every door that removes or moves a worktree: the tidy, Disk cleanup, the
re-run reclaim, the hand-off), an edit git was told not to look at, a commit no local branch or tag has
(a commit only its own reflog names, or only a remote-tracking ref: that is
a cache of the server's branch, gone at the next `fetch --prune`; the tidy
pins a detached HEAD under `refs/mindflock/tidied/<id>` first, so that one
goes, and Reopen brings it back at that commit), ignored files that
exist nowhere else (`.env`, notes, output), another git checkout inside it,
a folder a live process works in, in-place sessions, General folders, full
clones, folders MindFlock didn't make (not under the worktrees root, not a
worktree its repository lists, or locked). The branch always stays. A stash
lives in the repository, not the folder: it never keeps one. The removal is
plain `git worktree remove` (never `--force`): it is measured first, the
programs are read again right before — the reading that lets it go is
taken at that moment, never an older one of the pass, and the removal
reads them once more just before it runs — then the files git ignores
(any new or changed since they were judged keeps the folder), and git
itself refuses a tree with any change. "A live process works in it" is read from `/proc` on Linux and
from one `lsof` call on a Mac (20 s at most, a folder compared by the case
on disk, a name with a newline read back): a folder is in use only by a
process whose working folder or an open file is inside it, never by a path
named in its arguments or environment (judge 19: the tmux server's own
argument line names the first session's folder for as long as any session
lives), except an editor's arguments: `nano <folder>/notes.txt` run from
elsewhere read the file and closed it, and holds its unsaved text for that
path ("process 812 (nano) is editing a file in it"). An editor is known by
its program's name or the name it was started as (vim, nano, emacs, code,
…; the list MindFlock never ends). MindFlock's
own tmux server is never "a program running in it"; its sessions' programs
are read as any process. Where it can't be read, the folder stays, and the reason says MindFlock can't see which programs are
running. A reading that was cut can't tell either: a process with more
than 4000 open files (only that many are read), or one whose folder was
read but an open file couldn't be, may hold a file in any folder,
so every folder stays while it runs ("MindFlock can't tell whether
process 812 (indexer) holds a file in it: it has 5210 files open, more
than MindFlock reads"); an `lsof` that ends with an error is read as
blind. Arguments `ps` couldn't read leave only a running editor unable to
tell ("ps couldn't read which files it was opened on"). Other users' processes
are not read (finding which of them could hold a folder isn't cheap:
system programs always run), and neither is one of your own that Linux
won't show you at all (its working folder refused: it holds powers your
other programs lack, as a `systemd --user` often does; read as holding
every folder, it kept every leftover on such a machine): the Left over
list says so, end such a program before you tidy.

**Put it away** (Tidy up, the person's press) takes a kept folder: its mark
"going" is written first, then the last look (a program started, a Reopen
meanwhile), then one rename moves the folder whole into the holding folder
(below): uncommitted work, ignored files of any size and the index as they
are. Reopen or Put back brings it back as it was. Killed at any step, the
folder is either where it was (untouched: the mark is taken back) or whole
in the holding folder (the next pass says so, and Reopen puts it back; a
Put back stopped after its rename finishes on the next one). A mark is a
claim, not a fact: every pass (the first one at startup) looks again at an
entry marked "going" whose folder still stands. A 1.0 mark says its
removal is a move (`moves`), so a folder that stands was never touched:
nothing is written into it, and a tidy nobody pressed is finished through
the same rule, asked again, or its mark is taken back. An older version's
mark is mended only with what it says its removal took. With Cleanup off a
pass touches no file: it only takes marks back. No pass and no undo
deletes a pin; the copies an older version kept aside move to the holding
folder once Reopen has put every file back. A new pin never writes over an earlier one (`<id>-2`, …). A second Put it away of the same
folder never removes an older kept copy: the new one gets its own name
beside it. A kept copy a Reopen couldn't put back (a different file is
there now) stays, and Tidy up lists it until you delete it. **Delete**, for a folder kept for
large ignored files, says their size first. Pins under `refs/mindflock/`
show in `git log --all`; hiding them would need a change to your git
config, so MindFlock leaves that to you
(`git config log.excludeDecoration refs/mindflock/` hides their names).

**Every removal and kill** of the cleanup goes through one module
(`backend/web/core/removals.py`) and is written, with its reason, to
`~/.mindflock/logs/removals.log`. A worktree nobody asked to remove goes
only when one rule lets it (the questions above, the ignored files read
again last): the tidy, Disk cleanup's pass and its **Clear**, the re-run and
review reclaims and the General sweep all ask the same one. Clear takes
only that much: a folder with its own ignored files (a `.env`), a full
clone or a worktree MindFlock didn't make stays, skipped with its reason,
and is removed by the person's own Remove of that one item; a merged branch
goes only while it still points at the commit that was judged. The ticket
pipeline asks the same: a re-provision, a PR review's re-clone and the
refresher's workspace move a folder that can't go aside beside it
(`<path>.kept-<time>`), and its startup prune removes only an empty stale
folder (a clone stays for Disk cleanup to offer).

**A close ends only what the agent started**: what is still in its agent
pane's process tree when the close reads it, in the same boot, each
process by its start time — never what the Shell tab started, never a job
the agent detached from its pane (`nohup … &`, `setsid`, a double fork:
found by the pane's mark in its environment, it left the tree on purpose),
never a program that serves a port or a named socket (a database, a dev
server, tmux, an editor's server), never an editor, a pager or a
multiplexer even in the pane's tree (vim, nano, emacs, less, tmux, screen,
zellij: it may hold unsaved text or other sessions), nor one MindFlock
can't tell about. Those are listed in Tidy up ("still running on port
8000", "it was detached from the session to keep running", "it is an
editor (vim), which may hold your unsaved work: yours to close") with
**End it**. A sleep's reap follows the same rule.

A removal's key (`removals.Pass`, granted only by that one rule) is frozen
and short-lived: its folder can't be changed after the grant, and it opens
one removal within 60 s; past that the folder is asked again. Just before
it removes, it reads the programs in the folder once more: one that
started since the grant keeps the folder.

**Two servers on one home** take one lock (`~/.mindflock/finished_tidy.lock`,
an `flock` the system drops when its holder dies) before they tidy a folder
or put one back, and a Reopen says on the Recently closed entry when it put
the folder back (`back_at`), so no server tidies it in the next 30 minutes.

**Putting it back** refuses, with the reason and nothing changed, when its
path is taken by something else, its repository is gone or the disk is
nearly full; a branch deleted meanwhile comes back from the pinned commit
(or, with no pin, its commit while git still has it), and a branch that
moved on comes back at its new tip. A removal cut half way (killed, power)
is recognised by its mark: a clean folder that still has its `.git` gets
its missing tracked files back from git and is used where it is (anything
changed there since is left as it is); a pinned one that doesn't hold all
of its pin (index, tracked and untracked files) is never written over from
HEAD, and a pin or kept copy goes only once all of it is proven to be in
the folder, byte for byte — what is left is set aside and the folder is
rebuilt from the pin; when its `.git` went too, what was left is moved to
`~/.mindflock/kept-work/left-behind/` (never deleted; Tidy up lists it
until you delete it) and the folder is rebuilt. A Reopen that was itself stopped half way says so on the mark
(`rebuilding`, then `built`): the next Reopen takes out a folder that holds
exactly its commit and nothing else (only the folder that Reopen made
itself, by its inode: one made at the path meanwhile is left as it is and
the Reopen says so), moves anything more to `left-behind/`,
and rebuilds it with every saved file; after `built` it only drops the pin
and the kept copies.

The pin (`refs/mindflock/tidied/<id>`) and the kept-aside files stay until
the person removes the entry from Recently closed or deletes it there.
Recently closed has no cap, and nothing else drops them.

### Transfers (`transfers`, settings store only)

The `transfers` group of `~/.mindflock/settings.json` (`TransfersSettings`
in `backend/config/settings.py`): what THIS device sends to and accepts from
your other devices — `send_files` and `send_session`'s git bundle
([devices.md](devices.md#send-files-to-another-computer)). Machine-local:
never synced. Owner-only through `POST /api/settings` (`{"transfers":
{"allow_secrets": true}}`); there is no Settings screen for it yet.

| Key | Values | Notes |
|---|---|---|
| `max_mb` | integer 1–65536 (unset = 512) | The most one transfer may carry, in MB. The sender checks its own value before anything leaves (a bundle: its size once built); the receiver checks ITS value on the manifest |
| `max_files` | integer (unset = 5000) | The most files one transfer may carry, on both sides alike |
| `inbox_mb` | integer (unset = 4096) | This device's inbox quota (`~/.mindflock/inbox`; every unfinished transfer counts at its declared size, and a bundle's unpacked checkout counts too). A transfer, chunk or bundle checkout that would go past it is refused (`inbox_full`) |
| `keep_days` | integer 1–3650 (unset = 14) | A received transfer no live session works in is removed after this many days — checked on the next receive — if it still holds exactly what arrived (a file, an ignored file, a commit or a stash made there keeps it; the log says why). An unfinished transfer goes after 6 h, or 1 h with nothing written (also on a 5-minute timer) |
| `allow_secrets` | bool (default false) | Whether a sender on this device may pass `include_secrets` at all. Off: `.env*`, keys, certificates, credential files and the files `.secrets.baseline` names are left out of every send (and of every commit of a bundle). A name-based guardrail, not a content scan. Never covers `.git`, agent login/config/transcripts or credential stores — those are never sent |

### Shared files (`hub`, settings store only)

The `hub` group of `~/.mindflock/settings.json` (`HubSettings` in
`backend/config/settings.py`): the limits of this device's Shared files
(`~/.mindflock/hub`, [web-ui.md](web-ui.md#shared-files); the group keeps its
first name, so saved settings keep working). Machine-local: never
synced. Through `POST /api/settings` (`{"hub": {"max_mb": 2048}}`); there is
no Settings screen for it — Settings → Disk cleanup shows how full it is.

| Key | Values | Notes |
|---|---|---|
| `max_mb` | integer 1–1048576 (unset = 1024) | The quota of all shared files, in MB. Removed items still in their 10-minute Undo window count. An add that would pass it is refused (`hub_full`) before a byte is written; adds in flight count at their declared size |
| `item_mb` | integer 1–65536 (unset = 100) | The most one item can be (`too_large`) |
| `max_items` | integer (unset = 300) | How many items Shared files holds (`hub_full`) |
| `keep_days` | integer 1–3650 (unset = 14) | An unpinned item is removed this many days after it was added or last used (a code sent, a copy into a session, a pin) — on the server's 5-minute timer. Pinned items stay |
| `offer_to_devices` | `true` / `false` (unset = on) | Whether THIS device offers its shared files to your other devices (they list them and fetch one when it is used — [devices.md](devices.md#shared-files-on-your-other-computers)). Off: they are told "keeps its shared files to itself". Enforced here, where the items live; one item can also be kept here with its "Keep on this computer only" mark. The drawer footer's **Show these on my other computers** sets it |

### Auth profiles (`[auth_profiles]`, settings store only)

Which identity a session's CLI runs as — a second Claude subscription, an API
key, an OpenRouter key. Configured in Settings → **Accounts & limits** or
`mindflock accounts`, stored in `~/.mindflock/settings.json` (mode 0600) and
masked on every API read. Full guide: [accounts.md](accounts.md).

| Key | Values | Notes |
|---|---|---|
| `default_profile` | profile id \| `default` \| `""` | The identity new sessions inherit when they pin none. `default` = the CLI's own ambient login; `""` = the same. Overridden by `$MINDFLOCK_AUTH_PROFILE` |
| `profiles[].id` | slug | Lowercase letters/digits/`-`/`_`, max 64, unique. `default` is **reserved** (it is the "no profile" sentinel) |
| `profiles[].kind` | `account` \| `api_key` \| `openrouter` | `account` = a second login of the CLI itself, isolated in its own config dir; the other two inject a key at launch |
| `profiles[].provider` | `claude` \| `codex` \| … | Which CLI the profile is for. Blank = inferred |
| `profiles[].label` | string | What the pickers and the pane chip show |
| `profiles[].api_key` | string | Key kinds only. Reads back as a mask; a PUT that sends the mask keeps the stored value |
| `profiles[].base_url` | URL | `openrouter` only; blank = OpenRouter's own endpoint |
| `profiles[].model` | string | The profile's model pin, overridable per session |
| `profiles[].config_dir` | path | `account` only; blank = `~/.mindflock/accounts/<id>` |
| `profiles[].env` | table | Raw env overrides applied to **any** CLI — the escape hatch for user-defined providers. No UI or CLI field yet: edit `settings.json` directly |

With no profiles configured every overlay is empty and every launch path is
byte-identical to before the feature existed.

Notes on individual keys:

- `start_state` (per source, optional) — the state a ticket is **moved into**
  when a session starts for it, so a board stops showing work as untouched the
  moment an agent picks it up. One provider-native state id, from the same list
  `workflow_state` picks from; blank (the default) leaves the ticket where it
  is. Applies to both launch paths — the pipeline's own ingestion and a
  force-start from Incoming work → Tickets. Only `shortcut`, `jira` and `linear` can
  move a ticket, and the two halves of that answer differently on purpose:
  **config validation reports** `start_state` on `github_issues`/`asana` as a
  problem (silently ignoring it is how "my tickets stopped moving" becomes
  invisible), while at **runtime** `start_state_id()` fails narrow and answers
  `""` — so a key left behind by a provider switch moves nothing rather than
  erroring on every launch. Jira moves along the transitions its workflow offers
  from the issue's current status, so a status that is real but unreachable is
  reported as a warning and the session still starts — the move never fails a
  launch.
- `start_comment` (per source, optional, **off by default**) — when the
  `start_state` move happens, also post `MindFlock (<first name>) is taking this
  on.` on the ticket, so the people watching it see who picked it up. The name
  is the connected tracker account's (Shortcut profile name, Jira
  `displayName`, Linear `name`), looked up once per account per process; with
  no name it reads `MindFlock is taking this on.` Does nothing without a
  `start_state`, and is skipped when the ticket was already in that state, so
  relaunching a ticket doesn't comment twice. Best-effort like the move: a
  refused comment is a warning. The Incoming work card stores it as `"on"`/`""` (a
  `choice` field in the catalog); `config.toml` also accepts `true`/`false`.
  Unlike `start_state`, setting it on a provider that can't move tickets
  produces no validation warning — it is simply inert. The name is cached for
  the process lifetime (the pipeline and the server each keep their own), so a
  renamed account needs the pipeline restarted — and the server too, for
  **Run ticket**.
- `plan` (per ticket source in `settings.json`, and per repo in
  `github.repo_settings` / `github.issue_repo_settings`; optional) — the
  **saved route** an item started from there runs ([flights.md](flights.md)):
  a saved route's plan id from `GET /api/flights/plans` (`builtin:ticket`, `p_7f3a2c`…).
  Blank = the built-in saved route for that kind (`builtin:ticket` for tickets and
  issues, `builtin:pr` for PRs) cut at the source's `depth` (its Goes as far as), which is no route
  at all while `depth` is blank/off/agent — so a source saved before the field
  existed behaves exactly as before. A plan id that no longer exists falls
  back to the depth. A per-start `plan` or `depth` (the Incoming work row, the Overview (formerly the Sky),
  an agent's `spawn_ticket_session`) outranks it; the full order is in
  [ingestion-pipeline.md](ingestion-pipeline.md#which-route-a-started-item-takes).
  Synced with the rest of the source / repo block (the saved routes themselves sync
  as `store:flight_plans`). Changing it restarts the pipeline like any source
  field, and the pipeline also reads it fresh at every launch.
- `workflow_state` (per source) — the state a ticket must be in to be ingested.
  In the web UI this is a live dropdown (Incoming work → Tickets) populated from the
  provider, so you rarely need the raw id. For Shortcut you can also list ids with
  `uv run python scripts/list_workflows.py`. The integer `workflow_state_id`
  (integer) is still honoured when `workflow_state` is empty.
- `repository.workspace_dir` — resolved relative to the config file's directory.
- `repository.git_transport` — `auto` (default), `ssh` or `https`. The
  ingestion monitors discover work by `owner/repo` **slug**, not by remote URL,
  so at some point the pipeline has to turn a slug into a clone URL. This
  setting decides which spelling it picks — and *only* that. It is not a
  rewriter:

  - `auto` — prefer your own `[repository].url`, **verbatim**, whenever it names
    the same repo. So a config repo of `git@github.com:Org/repo.git` means slugs
    for that repo clone over SSH, with your key, no HTTPS credential needed. The
    match is transport-independent (`same_repo()` in
    `backend/session/git/remote_url.py`), so `https://github.com/Org/repo` and
    `git@github.com:Org/repo.git` count as the same repo. When nothing you
    configured names the repo, it falls back to the API's HTTPS clone URL and
    then to a synthesized one.
  - `ssh` / `https` — an explicit instruction, respelling whatever URL we
    started with. Always wins over `auto`'s inference.

  Resolved in the usual layered order: `$MINDFLOCK_GIT_TRANSPORT` → the settings
  store → this key → `auto`. An unrecognised value logs a warning and degrades
  to `auto` rather than taking the pipeline down.

  **URLs you supply are used verbatim.** A remote that already exists on a repo
  is never rewritten, converted or "normalised" by MindFlock, and a `url` you
  set here is passed to git exactly as written — so git's own
  `url.<base>.insteadOf` / `pushInsteadOf` rewrites still apply and still win,
  the same way they do when you run `git clone` yourself. (Which is why an SSH
  user with an `insteadOf` rule needs nothing here at all: git rewrites our
  HTTPS URL before it dials out.) Pushing never consults this setting either —
  it is plain `git push` over the remote the repo already has.
- `github.base_branch` — also used by provisioned mode as the base branch
  worktrees fork from (default `main`).
- `repository.repo_routes` (settings store; Settings → Projects → the repo →
  **Default route**) — the route New preselects for a session in that repo,
  over the Default route for new sessions (`repository.default_route`),
  keyed like `repo_branches` (`owner/name`, or the checkout's path for a repo
  with no forge remote): `{"acme/beacon": "<route id>"}` (`"none"` = Just the
  agent). Absent = your default; written only when set. New asks
  `GET /api/repos/project?path=<folder>` → `{"repo", "route", "gap"}` for the
  folder in its Folder field (`gap`: the repository has no remote, so its
  route stops at commit; New says so before Start).
- `repository.repo_branches` (settings store; Settings → Projects & git →
  **Per-repo branches**, and each project's page) — per-repo overrides of the flock-wide
  `repository.base_branch` / `repository.pr_base_branch`, keyed by `owner/name`
  (a repo with no forge remote: its main checkout's real path, as its project
  page names it):
  `{"acme/beacon": {"base_branch": "main", "pr_base_branch": "main"}}`. Where a
  session forks from: the repo's `base_branch` → `MINDFLOCK_BASE_BRANCH` →
  `repository.base_branch` → `github.base_branch` → `main` (ticket and
  provisioned sessions; a local-repo provisioned session otherwise uses the
  checkout's current branch). Where **Open PR** / Goes as far as points: the
  repo's `pr_base_branch` → the repo's `base_branch` → `repository.pr_base_branch`
  → the session's own fork base. A block's blank `pr_base_branch` means its own
  `base_branch`, never the flat PR base — a main-only repo must not inherit a
  `staging` target. Extra repos of a multi-repo ticket get the same answer in
  their prompt instructions.

  **One resolver, no configuration needed** (`backend/repo_base.py`). Every
  caller — Open PR (the button, the route's Open PR stop, MCP
  `ship_session`), the ship dialog's default, Merge's post-merge fetch, a team
  run's release PR, the base a provisioned workspace is cut from (ticket
  sessions, the pipeline's PR workspaces), an epic lead's prompt and a
  multi-repo ticket's prompt — goes through the same order:
  1. the repo's own `repository.repo_branches` row, used as written;
  2. the flat value (`repository.pr_base_branch`, or for the fork base
     `MINDFLOCK_BASE_BRANCH` → `repository.base_branch` → `github.base_branch`)
     **only if that branch exists on this repository** — its `origin/<name>`
     ref, a local branch, or the remote itself (`git ls-remote`, cached ~10
     min per remote) says so. An unreachable remote keeps the setting: "missing"
     is only said on evidence;
  3. (Open PR only) the session's own fork base, when the repository has it;
  4. the repository's default branch — `origin/HEAD`, else the remote's answer
     to `git ls-remote --symref`;
  5. `main` or `master`, whichever the repository has.

  A flat value that was passed over is said once, in plain words, where you
  see it: "Using main: this repository has no staging branch" — on the Open PR
  dialog under the picker, in the toast after a PR opens, and on the route's
  Open PR stop receipt ("PR #291 · Using main: …"). If nothing resolves, Open
  PR answers 409 with a sentence naming the remedy (set a base for that
  repository in Settings → Projects & git → Per-repo branches) instead of a git
  error. **Per-repo branches** lists each repository MindFlock knows about
  (live sessions, `repository.url`, existing rows) with the branch it will use
  and why — "main · the repository's default", "staging · your setting" — and
  a **Set** link that starts a row for it.

  The pipeline's PR monitor applies the same rule to its base filter: a
  screen-wide `github.base_branch` that a watched repo does not have (one
  GitHub call per repo per ~10 min) is dropped for that repo, so its PRs are
  still seen; a repo's own `base_branch` override is used as written.
- `github.repo_settings` / `github.issue_repo_settings` — the per-repo override
  tables, spelled as nested tables whose key is the quoted repo slug
  (`[github.repo_settings."owner/name"]`). Each block accepts `agent`,
  `min_age_minutes`, `skip_authors`, `depth`, `plan` (see below) and — PR
  review only — `base_branch`; any other key is dropped, and so is any key whose value is blank or empty, which
  is how a card's cleared field means "inherit the flat field above" rather than
  "set it to nothing". `0` is a real value (no grace period at all), not blank.
  Both tables go through the same normalizer the Incoming work tab's cards save
  through (`_repo_overrides` in `config/settings.py`, reached from the pipeline
  as `_repo_override_map`), so a hand-written table and a saved one are cleaned
  identically — and a bad slug or block is dropped rather than raising. Layering
  is per TABLE, not per key: a non-empty `repo_settings` in `settings.json`
  replaces this file's table whole (like `repos` and `skip_authors` do), because
  the card is the only editor either table has and a per-key merge would make
  "I cleared that field" indistinguishable from "I never set it".
- `[mindflock].enabled` — **default `true`, including when the whole `[mindflock]`
  section (or the entire `config.toml`) is absent.** On, each ingested ticket
  becomes a real MindFlock session: worktree + branch + seeded agent, listed in
  the app grid with the stage badge and the guided commit → push → PR bar. The
  bridge is in-process (`session_runner` imports `backend.session` directly), so
  it needs no running server and works headless; sessions land in
  `~/.mindflock/state.json` and a running server adopts them within ~4s. Set
  `false` for the standalone path instead: a detached tmux session plus an OS
  terminal tab, no app session. Also settable from Settings → **Incoming → Ticket sessions**, which overrides this file.
- `[mindflock].mode` — `worktree`: sessions are git worktrees off a single canonical
  blobless clone at `<workspace_dir>/_base_<repo-slug>` (fast, disk-cheap, native
  to pause/resume). `clone`: a full standalone clone per session (strongest
  isolation; preserved across pause). Anything else is a `ConfigError`.
- `[mindflock].skip_permissions` — suppresses Claude's per-folder trust prompt
  (each worktree is a new path, which would otherwise prompt every time).
- `[mindflock].max_sessions` — the most ingested sessions alive at once
  (Incoming work → Auto-start → *Max ticket sessions at once*; `settings.json`
  `engine.max_sessions`, env `MINDFLOCK_INGESTION_MAX_SESSIONS`). Tickets, PR
  reviews (`pr-<repo>-<n>`) and GitHub issues (`issue-<repo>-<n>`) all count
  and all wait: past the cap the pipeline holds the next one until an
  ingested session's tmux session ends, re-reading the cap every 10 s, so a
  change applies without a restart. A PR with no comments to address never
  waits (nothing launches). Force-started tickets count toward it but are
  never held. `0` = no limit.
- **Launch spacing** — each automatic launch (ticket, PR review, issue)
  starts at least 60 s after the previous one came up, and the memory guard
  reads the machine only after that, so a burst can't pass the guard on a
  reading taken before the sessions it just started had grown (env
  `MINDFLOCK_LAUNCH_SPACING`, seconds, `0` = off). The hold also asks the
  server's [launch gate](session-engine.md#launch-gate): agents any path
  started in the last 90 s count as still growing, and the machine-wide
  live-agent cap (`MINDFLOCK_MAX_LIVE_AGENTS`) applies.

## `~/.mindflock/` — engine config and state

Created on first use. All JSON is written 2-space-indented, byte-compatible with
the original Go engine.

### `config.json`

| Field | Default | Meaning |
|---|---|---|
| `default_program` | auto-detected `claude` command | Program new sessions run. Detection sources `~/.zshrc`/`~/.bashrc` and resolves aliases via `which claude`, falling back to a plain `$PATH` lookup — including if the rc-sourcing shell hangs past a 15 s timeout (`_CLAUDE_LOOKUP_TIMEOUT_SECONDS` in `config/config.py`). (At startup the server also **enriches `PATH`** from the login shell so GUI-launched backends see the same CLIs the terminal does — see the `MINDFLOCK_NO_PATH_ENRICH` env var below and [architecture.md](architecture.md).) |
| `auto_yes` | `false` | Reserved; currently forced off for all sessions. |
| `daemon_poll_interval` | `1000` | Reserved (TUI daemon heritage). |
| `branch_prefix` | `<username>/` (or `session/`) | Prefix for default session branches. |
| `profiles` | omitted | Optional named `{name, program}` presets. |

### `state.json`

`{"help_screens_seen": <bitmask>, "instances": [...]}` — sessions are embedded
here (there is no separate `instances.json`). Managed by the engine; the web
server merges on save so multiple processes can share it.

Saves are atomic (temp file + rename, under the `state.json.lock` flock). The
server keeps a ring of earlier good copies in `backups/state.json.<YYYYmmdd-HHMMSS>`
(`core/state_backup.py`: at most one an hour, five kept, never a copy that
doesn't parse). When `state.json` doesn't parse at server boot it is moved to
`state.json.corrupt-<ts>`, the newest good backup is put in its place, the log
says so, and a **needs you** to-do ("Session list restored from a backup")
names the backup's time and the kept file. With no good backup it starts empty
as before. A file from a newer MindFlock is not corruption: it is moved aside
as `state.json.newer-<ts>` (the downgrade notice). MindFlock never removes a
`state.json.newer-*`: it is the newer version's list of sessions, and only
you know when it is no longer needed. Of the `state.json.corrupt-*` copies
the newest five are kept.

### `user_guards.json`

The person's guard hooks: scripts run before a session is created, an agent
is launched or a prompt is sent, which can refuse it or rewrite the prompt
(protocol and events: [extensions.md](extensions.md#1b-guard-hooks-can-refuse-or-rewrite-a-prompt)).
Written by Settings → Agent teams → Shared tools → More options → Checks before a start or a prompt (guard hooks) (`PUT
/api/user-guards`, owner-only), mode 0600. Never read from a repository and
never changed by an MCP tool. Absent = no hooks, and nothing runs.

Beside it, `user_guards_runs.json` (mode 0600, written by MindFlock): each
hook's last result and the last 50 denials and failures, from the server and
the ticket pipeline alike. Safe to delete.

```json
{"hooks": [
  {"id": "g1a2b3c4", "name": "no keys in prompts", "event": "prompt.send",
   "command": "~/bin/check-prompt", "timeout": 5, "fail": "open", "enabled": true}
]}
```

| Field | Default | Meaning |
|---|---|---|
| `event` | — | `session.create`, `agent.launch` or `prompt.send` |
| `command` | — | Run with `sh -c` in your home folder; ≤ 2000 characters |
| `timeout` | `5` | Seconds (0.5–60); past it the run is a failure and its process group is killed |
| `fail` | `open` | On a failure: `open` lets the action through with a visible warning, `closed` refuses it |
| `enabled` | `true` | Off keeps the hook listed but never runs it |
| `name` | `""` | Shown with a denial ("refused by your guard hook “name”") |
| `id` | generated | Stable key for the hook's last-run line |

A hand edit is picked up on the next action (the file is re-read when its
modification time changes); an entry that does not validate is skipped and
logged. At most 32 hooks.

### Other files

- `worktrees/` — worktree-mode session directories,
  `<sanitized-branch>_<hex-timestamp>`.
- `recently_closed.json` — closed-but-reopenable sessions (cap 50).
- `inbox/` — files and session work received from your other devices
  (`core/inbox.py`): `inbox/<from-device>/<id>/…` per transfer (never
  overwritten, never run; files `0644`) with its record `<id>.json`, and
  unfinished ones in `inbox/.partial/<id>/` (manifest `transfer.json`, data
  under `data/`). A git bundle is unpacked into `inbox/<from-device>/<id>/
  <name>/`. Quota `transfers.inbox_mb`; pruned after `transfers.keep_days`.
- `red_zones.json` — red zones per repo (keyed by the normalized `origin`) and
  per worktree, per-worktree waivers, each repo's Plan-first flag (applied
  to intake starts of CLIs that support plans) and companion patterns
  ("derived outputs" writable outside a green scope), plus per-worktree GREEN
  zones (`worktrees[wt].green` — worktree scope only, under their own key so an
  older build never reads them as red) and their exemptions
  (`green_exempt: {rel: "sha [sha …]"}` — work already changed outside the
  scope when it was set, with every blob it had then: working tree, `HEAD`,
  `origin/<branch>`). A worktree's own zones go when
  its folder is removed — not when an in-place session on it is deleted. Written
  atomically by the web routes; an edit made outside MindFlock is reported as
  `session.red_zone_tampered` (never reverted). Override with
  `$MINDFLOCK_RED_ZONES_FILE`. See [web-api.md](web-api.md#code-map--red-zones).
- `run/<tmux-session>.env` — the credentials one running session needs, as
  sourceable `export` lines (mode 0600, dir 0700). Written at launch, replaced
  on every relaunch, removed when the session closes; absent for a session with
  no credentials. Exists so a key never lands in `/proc/<pid>/cmdline`. Override
  the directory with `$MINDFLOCK_RUN_DIR`.
- `run/mcp-<tmux-session>.json` — a Claude session's `--mcp-config` document
  for the MindFlock MCP: the interpreter, `-P -m backend.mcp`, the session's
  title, the server port and the scope (mode 0600, written atomically). It
  holds **no** token. The tmux name is sanitized for the file name, and a
  12-character digest is appended when that changed it, so two sessions never
  share a file. It is rewritten on every launch (emptied to
  `{"mcpServers": {}}` on a provisioned relaunch with attaching off), deleted
  when the session is deleted, closed or cleaned up, and swept by
  `mindflock uninstall` (even without `--purge`). See
  [mcp.md](mcp.md#how-it-gets-attached).
- `mailbox.json` (+ `mailbox.json.lock`) — inter-agent messages, keyed by
  recipient title, each with its exactly-once delivery state. It is capped at
  500 messages and about 1 MB per recipient and about 20 MB overall (the
  oldest consumed messages go first). A session's box is dropped when the
  session is removed. Written atomically under an `fcntl` lock, because more
  than one process writes it. Override with `$MINDFLOCK_MAILBOX_FILE`. See
  [mcp.md](mcp.md#messages).
- `runs/` — one file per team run (`<id>.json`: its tasks, their states and
  the facts the server needs to resume it after a restart) plus a `<id>.lease`
  naming the server that drives it, so two servers never drive one run.
  Finished runs move to `runs/archive/` after 30 days. Override with
  `$MINDFLOCK_RUNS_DIR`. See [team-runs.md](team-runs.md).
- `dbclient/drivers.json` — the Database explorer drivers this machine
  installed from the app, so they survive engine updates:
  `{"version": 1, "drivers": {"<engine>": {"package": "psycopg[binary]",
  "installed_at": "<ISO 8601 UTC>", "python": "3.12"}}}`. Written on a
  successful **Install driver**; read by the updater (`--with` / `pipx inject`),
  by the explorer's self-heal at startup, and by `mindflock doctor`. Follows
  `$MINDFLOCK_HOME` (like `install.json`). See
  [extensions.md](extensions.md#worked-example-the-database-client).
- `voice/` — the optional local speech backend's model files
  (`backend/web/core/speech.py`, `voice.stt_backend` / `tts_backend` =
  `"local"`; the built-in `system` engine keeps nothing here): `whisper/` (faster-whisper's download root — the CTranslate2
  models: `small.en` for English and `small` for other languages unless
  `voice.stt_model` names a size, and the live
  transcript's `base.en` unless `voice.stt_stream_model` names one),
  `moonshine/` (the Moonshine `tiny-streaming` model, ~200 MB, that types
  the live words in English once installed — Settings → Voice → *Install
  fast recognition*),
  `piper/<voice>.onnx` + `.onnx.json` (~60 MB each) and `models/kokoro/`
  (the built-in Kokoro voice: `kokoro-v1.0.int8.onnx` + `voices-v1.0.bin`,
  ~120 MB, from the kokoro-onnx GitHub release, each checked against its
  pinned size and sha256 — `backend/web/core/speech_kokoro.py`). Whisper and
  piper download from Hugging Face on first use, Kokoro only through the
  one-click installs (Settings → Voice, `POST /api/voice/install-local`);
  nothing downloads at server start. Override with
  `$MINDFLOCK_VOICE_DIR`. See
  [web-api.md](web-api.md#voice-talking-to-a-session-from-the-phone).
- `accounts/<id>/` — an `account`-kind auth profile's isolated CLI config dir
  (mode 0700), created on save and pointed at by `CLAUDE_CONFIG_DIR` /
  `CODEX_HOME` when a session runs under that profile. **Holds real
  credentials** — the CLI's own login lands here. Under the app's config dir so
  an uninstall `--purge` sweeps it with everything else; override per profile
  with `profiles[].config_dir`. See [accounts.md](accounts.md).

## `~/.mindflock-assistant/` — providers and small settings

Override the directory with `MINDFLOCK_ASSISTANT_DIR`.

| File | Purpose |
|---|---|
| `CLAUDE.md`, `todos.json` | The Assistant addon's instructions and todo list |
| `providers/*.toml` | User-defined coding-agent providers, including their launch/classify/activity and `[connect]` install-and-login hints ([providers.md](providers.md)) |
| `pricing.json` | Cached model-pricing feed (24 h TTL) |
| `usage-history.json` | Durable daily token/cost ledger |
| `usage-parse-cache.json` | Each transcript's parsed usage turns, keyed on (mtime, size, inode) and the byte offset read to: a restart re-reads only what changed, a grown transcript only its new lines. Safe to delete (the next scan rebuilds it) |
| `scroll-speed` | Terminal wheel speed, ⅓–3 in thirds (also settable in the UI; the `ui.scroll_speed` setting wins) |
| `.exit-markers/<session>.code` | Last exit code per session (clean-quit vs crash detection) |
| `.activity-markers/<session>.json`, `<session>.reply.json` | The per-session `{state, ts}` activity marker the CLI's lifecycle hooks write ([providers.md](providers.md#activity-signal-activity_markerspy)), and beside it the reply the `Stop` hook files — `{"ts", "text"}`, the payload's `last_assistant_message` cut at 8000 chars — which is where a session's spoken `Say:` line is read from (the `last_say` row field, the `say` event data, `GET …/voice`). Both keyed by tmux session name; the reply file goes with the session. The server watches this directory to publish a reply the moment it lands. Override the directory with `MINDFLOCK_ACTIVITY_MARKER_DIR` (below) — on a network or coarse-mtime filesystem replies fall back to the 1 s rescan |
| `.voice/<session>.on`, `.voice/<session>.next` | The per-session **voice files** (`backend/web/core/voice.py`). `.on` exists while a phone is in a voice conversation with that session (the row's `voice`; `POST …/voice` writes and removes it) and asks nothing of the session. `.next` is the **one-shot** request for a spoken reply: `POST …/send {say: true}` arms it right before the keystrokes (it holds the arming time), the installed `UserPromptSubmit` hook reads it at fire time, deletes it, and prints the voice instruction for Claude Code to inject only when it is under 120 s old — so a typed prompt costs no `Say:` tokens and a prompt that never got submitted cannot attach its line to the next one. Session removal drops both, so a closed session leaves nothing behind and a namesake inherits none. Override the directory with `MINDFLOCK_VOICE_FLAG_DIR` |
| `prompts/` | Generated ticket prompts (pruned after 1 h) |
| `.red-zones/<sha1>.json` | Per-worktree zone guard files the tool hook reads at fire time (`v: 2`: red `rules`/`files`/`dirs`/`sym`, green `green_rules` + `companions`; GC'd a day after their worktree stops being live) |
| `.tool-feed/.snap/<tool_use_id>.json` | The Bash backstop's pre-command snapshot (zoned-file stats + the `git status` dirty set), consumed by the post hook; stale ones GC'd hourly |
| `.code-map-cache/<sha1>.v1.py<XY>.scan` | The Code Map's per-file import-scan memo for one worktree (`<sha1>` = the first 20 hex digits of sha1(realpath(worktree)); marshal, tagged with the Python version), so a restart re-reads only changed files; ignored and rebuilt when stale or unreadable; not written above 96 MB; the newest 40 are kept and stray `.scan-*` temp files are deleted after an hour. The directory sits beside the tool-feed dir, so `MINDFLOCK_TOOL_FEED_DIR` moves it to that path's parent |
| `.tool-feed/<session>.jsonl` | Per-session tool feed the hook appends to — the Code Map's live trail; trimmed to its tail past 2 MB. A feed no registered session owns (a manual `claude` in a checkout that keeps MindFlock's hooks, the `_sh` shell pane) is trimmed too and deleted after a day without writes |

## Session purposes

Each session row's `purpose` ([web-api.md](web-api.md)) is one sentence a
cheap model writes about what the session is for. Where it comes from and
how to turn it off:

- **Model**: the flock's own one-shot CLI — the default provider, else
  `claude` — on the cheapest model of its ladder (`claude -p --model haiku`),
  run headless with no tools or MCP servers in a MindFlock-owned folder
  (`~/.mindflock-assistant/oneshot`), exactly like the ✨ commit message. It
  uses the CLI's own login; MindFlock never reads or copies a token. A CLI
  with no headless mode, or none installed, means no model path.
- **Switch**: `PUT /api/session-purposes/settings` `{"enabled": true|false|null}`
  stores the choice; `null` (the default) is on exactly when a model path
  exists. The env var `MINDFLOCK_SESSION_PURPOSES=0` (or `1`) wins over the
  stored choice. Off: `purpose` is the rule headline (`task_headline`),
  `purpose_source: "prompt"`.
- **Budget**: one call per session per change of its meaningful prompts; at
  most 6 calls a minute and 2 at once across all sessions; 45 s timeout;
  failures back off (60 s doubling to 1 h per session, every session after 3
  failures in a row). No call is started while memory reads low.
- **Store**: `~/.mindflock/session-purposes.json` — `{"enabled": <the
  stored choice>, "sessions": {<title>: {"purpose", "hash", "at", "first",
  "last", "want", "fails", "retry_at", "seen", "born"}}}`; entries not seen
  for 7 days are dropped when it is loaded. Safe to delete (each session is
  asked once again). `MINDFLOCK_SESSION_PURPOSES_FILE` moves it.

## Your git config and MindFlock's own git calls

A person's git config never changes what a git call made by MindFlock
overwrites or drops. Every git MindFlock runs gets the settings below
pinned, in that one call's environment (`GIT_CONFIG_COUNT`, plus
`GIT_CONFIG_PARAMETERS`, the only form older gits read). Both have
command-line scope, so they outrank the repository's config, yours and the
system's. Your own git, your agents' git and your hooks' own settings are
untouched. The table lives in `backend/gitutil.py` (`SAFE_CONFIG`), and
`tests/unit/test_git_pins.py` fails if any git subprocess in `backend/` skips
it.

A remote's own `remote.<name>.prune` and `remote.<name>.pruneTags` outrank
`fetch.prune`, and pinning them in config would make git see a remote of that
name in a repository that has none. So every fetch and pull MindFlock runs
says `--no-prune` on its command line instead (`gitutil.pin_argv`, applied by
the same runners; the test checks every git argv goes through it). The one
fetch that prunes on purpose, refreshing a project's remote-tracking branches,
says `--no-prune-tags`, so only those refs are pruned and never your tags.

| Setting | Pinned to | Why |
|---|---|---|
| `submodule.recurse` | `false` | With it set, reset, checkout, switch, read-tree and pull also reset or check out every submodule's working tree, overwriting an uncommitted edit there. MindFlock also keeps a dirty submodule's files before any overwrite of its own, so the keep never depends on this pin. |
| `fetch.prune` | `false` | A fetch would delete each remote-tracking ref whose branch is gone from the remote, and that ref may be the only local name for its commits. |
| `fetch.pruneTags` | `false` | A fetch would delete local tags the remote doesn't have, and a tag holds a commit. |
| `merge.autoStash` | `false` | A merge would stash uncommitted work. If re-applying it conflicts, the work is left only in the stash. Without the setting, git refuses to merge into a dirty tree. |
| `rebase.autoStash` | `false` | The same for a rebase. |
| `rebase.updateRefs` | `false` | A rebase would also move every other local branch that points into the rebased commits, such as your own backup branch, leaving its old tip on no ref. |
| `rebase.forkPoint` | `false` | A rebase onto a named branch would leave out commits of your branch that the upstream's reflog once had, dropping them. |
| `push.followTags` | `false` | A push would also push every annotated tag the pushed commits reach: tags you didn't mean to publish. |
| `push.recurseSubmodules` | `no` | A push would also push each submodule's commits to its own remote, or refuse the push. |
| `pull.rebase` | `false` | A pull would rewrite local commits instead of merging them, leaving the old ones only in the reflog. |
| `gc.auto` | `0` | A git that writes objects (fetch, commit, merge) may start an automatic gc. That gc deletes unreachable objects older than `gc.pruneExpire` (at once if you set it to `now`), expires reflogs and prunes worktree records. A commit held only by a reflog, or by a keep MindFlock is still making, could be lost. Your own git still runs gc as you set it. |
| `maintenance.auto` | `false` | git 2.29 and later run `git maintenance run --auto` there instead, with the same effect. |
| `status.showUntrackedFiles` | `normal` | Set to `no`, status hides untracked files, so a check whether a checkout holds anything would say it is clean. |
| `diff.ignoreSubmodules` | `none` | Set to `all` or `dirty`, status and diff hide a submodule's changes, with the same effect. |

These were reviewed and are not pinned:

| Setting | Why not |
|---|---|
| `gc.pruneExpire`, `gc.worktreePruneExpire`, `gc.reflogExpire`, `gc.reflogExpireUnreachable` | They act only inside a gc. MindFlock never starts one: `gc.auto` is `0`, `maintenance.auto` is `false`, and it makes no `git gc` call. Your own gc keeps your values. |
| `fetch.recurseSubmodules` | A fetch into submodule repositories only adds objects. It never touches a working tree. |
| `core.hooksPath` (post-checkout, post-merge hooks) | Your hooks are your own tooling and still run on MindFlock's commits and pushes. Reset, read-tree, update-ref and commit-tree run no hooks. A checkout in a tree nobody vouched for already runs with hooks off, and every overwrite keeps the tree first. |
| `core.excludesFile`, `info/exclude` | Ignored files that a reset or checkout would overwrite are kept first, whatever ignores them. |
| `core.autocrlf`, filters (LFS) | They change how a file is written or stored, as they do in your own checkouts. Nothing is dropped. |
| `remote.<name>.fetch` (refspecs) | Multi-valued and set per remote, so it can't be pinned generically. MindFlock's fetches name what they fetch or use the remote's own refspec. |
| `remote.<name>.prune`, `remote.<name>.pruneTags` | Pinned in config they would make git see a remote of that name in a repository without one. The command line's `--no-prune` (or `--no-prune-tags`) covers them instead: see above. |
| `rebase.autoSquash` | It only reorders and squashes the commits being rebased, and only in an interactive rebase, which MindFlock never runs. |
| `fetch.fsckObjects`, `transfer.fsckObjects` | They can only make a fetch refuse. Nothing is moved or deleted. |
| `branch.autoSetupRebase`, `branch.<name>.rebase` | Set per branch. MindFlock's only pull says `--rebase` itself, and its merges are merges. |
| `merge.ff`, `pull.ff` | They refuse a merge or add a merge commit. Only the branch being worked on moves. |
| `push.default`, `remote.pushDefault`, `push.autoSetupRemote`, `remote.<name>.push` | They choose what a push with no refspec pushes. Every push MindFlock makes names its remote and its refspec, and a test checks it. |
| `advice.*`, `alias.*` | Advice only prints, and an alias never replaces a git command. |
| `checkout.overwriteIgnore` | Not a git setting; it exists only as a flag of checkout and merge. |

### Git in a shell line: MindFlock's own, or yours

Some git runs as a shell line rather than a direct call. The same rule holds
there:

- **MindFlock's own lines are pinned.** The flight Sync step's rebase or
  merge runs with the pins in its environment. The development checkout's
  update script defines its own `git` function carrying them, so nothing it
  restarts inherits them, and its fetch says `--no-prune`. The **Push**
  button's line names its remote and refspec and pushes no tag or submodule
  (`--no-follow-tags --recurse-submodules=no`).
- **A line you wrote runs with your git config untouched.** This covers a
  Command step's shell line and a project's own test or deploy command. It is
  yours.

`gitutil.SHELL_GIT` and `flight_driver.RUN_SHELL` list each one with whose
it is, and `tests/unit/test_leftovers_r19.py` fails on a new one that is in
neither list.

### Git that writes your checkout from other commits

Wherever MindFlock itself runs a git that writes the working tree from other
commits, it keeps your checkout first, the way Rewind does. This covers Rebase
and push, the Sync step's rebase or merge, a team run's lead merge, a merge
from `kill_session`, a worker's fast-forward and the development checkout's
update. Untracked files, and any ignored file the incoming commits would
write or remove (a `.env` with your own values that the other branch now
tracks), are kept under Commits kept, and the answer names them. If the keep
can't be made, nothing runs. After an aborted rebase or merge, MindFlock
compares the checkout with that keep and puts back what the abort changed
before it says "nothing changed"; if something still differs, it says
exactly what and where the copy is. `holding.REWRITES` lists every such call
with its keep.

## Environment variables

| Variable | Default | Used by |
|---|---|---|
| `MINDFLOCK_CONFIG` | — | Overrides the `config.toml` search path (engine/web) |
| `MINDFLOCK_REPO_ROOT` | — | Where the web server resolves the pipeline's repo root (`config.toml`, `state.json`); unset → nearest ancestor with `config.toml` → cwd. Set it for installed (uv-tool/pipx) copies — a wrong root splits the processed-story ledger. It is only where the pipeline keeps its files: the pipeline always runs the server's own interpreter and `backend` package (`python -P`), never a `.venv` or checkout found there |
| `MINDFLOCK_TICKET_PROVIDER` | — | Pins the pipeline to ONE ticketing source built from `MINDFLOCK_TICKET_TOKEN` / `_BASE_URL` / `_EMAIL` / `_MEMBER_ID` / `_PROJECT` / `_AGENT`, hiding every source saved in Incoming work; the status payload carries `env_override` while it is set |
| `MINDFLOCK_PIPELINE_AUTOMATION` | set by the server | `1` / `0`: whether this device runs PR review and issue handling (see `github.automation_device`), passed by the web server to the pipeline it starts — the pipeline can't tell which of your devices it is on, and is restarted when the answer changes. Unset (a pipeline started by hand) → decided from `settings.json` |
| `MINDFLOCK_GITHUB_CLIENT_ID` | unset | A GitHub OAuth App client id (device flow enabled) for **Connect GitHub** — wins over `github.oauth_client_id` and the build's `DEFAULT_GITHUB_OAUTH_CLIENT_ID`. `mindflock serve --github-client-id ID` sets it for that server. Unset: the build's own MindFlock OAuth App id is used, so **Sign in with GitHub** works out of the box; only a build with an empty constant falls back to the token path and `gh auth login --web` |
| `MINDFLOCK_PIPELINE_FLEET` | set by the server | `1` / `0`: whether this device is in a group of "Your computers" with another live member, passed by the web server to the pipeline it starts. When `1`, a PR review / issue handling loop that has never run on this device seeds its ledger with what is open before its first scan (see [ingestion-pipeline.md](ingestion-pipeline.md#state-and-files)). Unset (a pipeline started by hand) → read from the fleet store |
| `MINDFLOCK_REPO_URL` | — | Overrides `[repository].url` — the repo provisioning clones/worktrees from (engine + pipeline) |
| `MINDFLOCK_WORKSPACE_DIR` | `./workspaces` | Overrides `[repository].workspace_dir` — where per-session workspaces are created |
| `MINDFLOCK_GIT_TRANSPORT` | `auto` | Overrides `[repository].git_transport` — `auto` \| `ssh` \| `https`, the URL form used when the pipeline must build a clone URL from an `owner/repo` slug. Never affects pushing, and never rewrites a URL you configured |
| `MINDFLOCK_BASE_BRANCH` | `main` | Overrides `[github].base_branch` — the fork point for new branches |
| `MINDFLOCK_GITHUB_REPO` | — | Single-repo override for `[github].repos` (the PR monitor's `owner/name`) |
| `MINDFLOCK_INGESTION_MAX_SESSIONS` | — | Overrides `[mindflock].max_sessions` — the cap on concurrently alive ingested sessions — tickets, PR reviews and issues (`0` = no limit) |
| `MINDFLOCK_LAUNCH_SPACING` | `60` | Seconds between the ticket pipeline's automatic launches (tickets, PR reviews, issues), counted from when the previous session came up; the memory guard is read after it. `0` turns spacing off |
| `MINDFLOCK_INGESTION_AGENT` | — | Overrides `[mindflock].agent` — the coding CLI ingested sessions run when their source names none. The headless/CI knob for a cron pipeline that must not touch `settings.json` |
| `MINDFLOCK_TICKET_AGENT` | — | The `agent` of the single ticketing source built from the `MINDFLOCK_TICKET_*` env override |
| `SHORTCUT_API_TOKEN` | — | Fallback Shortcut API token when the Settings/ticketing store has none — used by the Settings connection test and Shortcut ingestion |
| `MINDFLOCK_IDE` | `cursor` | Editor CLI that opens workspaces (`code`, `windsurf`, …); also settable in Settings → Projects & git → Editor |
| `MINDFLOCK_ASSISTANT_DIR` | `~/.mindflock-assistant` | Providers, assistant, settings files |
| `MINDFLOCK_PROVIDERS_DIR` | `$MINDFLOCK_ASSISTANT_DIR/providers` | User provider TOMLs |
| `MINDFLOCK_SCROLL_SPEED_FILE` | `$MINDFLOCK_ASSISTANT_DIR/scroll-speed` | Terminal bridge |
| `MINDFLOCK_EXIT_MARKER_DIR` | `$MINDFLOCK_ASSISTANT_DIR/.exit-markers` | Exit markers |
| `MINDFLOCK_NO_PATH_ENRICH` | unset | Set (any non-empty value) to **disable** the startup `PATH` enrichment (`backend.pathenv`) — the login-shell probe + well-known-bin-dir union that lets a GUI-launched backend find user CLIs. Left unset, enrichment runs once before serving; it only *adds* directories, so a tool already on `PATH` resolves exactly as before. See [architecture.md](architecture.md) |
| `MINDFLOCK_PATH_PROBE` | — | **Internal** reentrancy sentinel set on the shell subprocess the `PATH` probe spawns, so the probed shell doesn't recursively re-enrich. Not meant to be set by hand |
| `CS_WEB_MODE` | `local` | `run.py` — `local` binds 127.0.0.1 (and refuses non-loopback `Host` headers), `tailscale` binds 127.0.0.1 + this node's Tailscale IPs (0.0.0.0 while Tailscale is down or its IPs can't be bound here) and auto-enables the auth-token gate |
| `PORT` / `UVICORN_PORT` | `8765` | Web server port |
| `MINDFLOCK_BIND_ALL` | unset | `1` makes tailscale mode bind every interface (`0.0.0.0`, your LAN included) instead of 127.0.0.1 + this node's Tailscale IPs — for a phone reaching the server over the LAN without Tailscale. `run.py`'s positional mode word `all` (`python -m backend.web.run all`) sets it too |
| `MINDFLOCK_BIND_FALLBACK` | — | **Internal**: set by `run.py` when tailscale mode fell back to `0.0.0.0` because Tailscale wasn't running at boot; the server then re-execs (mode kept, at most twice per boot chain) once Tailscale is up and one of its addresses can be bound. The ticket pipeline it started survives the re-exec and is adopted back by the new image (not duplicated or orphaned) |
| `MINDFLOCK_TAILNET_MSS` | auto | The TCP segment size cap on tailnet connections (`web/core/tailnet_mtu.py`). Left unset, MindFlock (Linux only) clamps its tailnet listening sockets and its own outgoing tailnet connections to underlay MTU − 120 when the network adapter's MTU leaves no room for Tailscale's 80 bytes of headers (e.g. `tailscale0` 1280 over a 1280 `eth0` on WSL2 → 1160), and leaves them alone otherwise. `0` (or `off`) turns the clamp off; an integer (88–65535) forces that MSS whatever the MTUs say. `mindflock doctor`'s `tailnet-mtu` row shows the MTUs it found |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Which peers' `X-Forwarded-*` headers rewrite the request's client address/scheme. `run.py` starts uvicorn with `proxy_headers=False` and the app applies the rewrite itself (`PeerCaptureMiddleware`, after recording the raw peer for Tailscale trust) |
| `CS_CURSOR_AUTOADOPT` | on | `0` starts the Cursor auto-adopt loop disabled |
| `MINDFLOCK_CODE_MAP_WARM` | off | `1` turns on the boot warm-up that builds every open session's Code Map snapshot in the background. Off by default: the Code tree builds only when its tab is opened (it is always off under pytest) |
| `MINDFLOCK_LOOP_WATCHDOG` | on | `0` turns off the event-loop stall watchdog ([session-engine.md](session-engine.md#memory-guard)): a loop stuck past `MINDFLOCK_LOOP_STALL_S` (default `10`) seconds appends a header and every thread's stack to `logs/stacks.log`. |
| `MINDFLOCK_MARKER_SWEEP` | on | `0` turns off the activity-marker sweep ([architecture.md](architecture.md)): every 6 hours it removes the marker files of sessions that are neither in MindFlock's state nor a live tmux session and are over 7 days old (at most 500 a pass). |
| `MINDFLOCK_MEMORY_GUARD` | on | `0` turns off the memory guard ([session-engine.md](session-engine.md#memory-guard)): the level reads `unknown`, so agent spawns, team-run starts, pipeline launches and the revive sweep are never held for memory |
| `MINDFLOCK_INTERVIEW_WAIT_S` | `120` | Seconds an opened interview (or notes waiting for Yes) waits before the work starts by itself with what it has (`web/core/start_right.py`). For tests: the e2e journey sets it short so it does not sit out two minutes |
| `MINDFLOCK_LAUNCH_QUEUE_FILE` | `~/.mindflock/launch_queue.json` | Where the launch gate saves what waits for memory, so a restart keeps it |
| `MINDFLOCK_MAX_LIVE_AGENTS` | `general.max_live_agents`, else RAM ÷ 1.2 GB (16 on 20 GB) | The launch gate's machine-wide cap on live agents that **automatic** starts respect (an agent's spawned worker, a queued prompt relaunching its agent, the revive sweep, the ticket pipeline); a person's own starts are never capped. `0` = no cap ([session-engine.md](session-engine.md#launch-gate)) |
| `MINDFLOCK_AGENT_WARMUP_MB` | `general.agent_warmup_mb`, else `700` | What one session costs (steady and peak) until the memory sampler has measured at least 3; the launch gate's budget divides by the measured cost after that |
| `MINDFLOCK_AUTO_LAUNCH_SPACING` | `20` | Seconds between two automatic launches the launch gate lets through (its queue drains one at a time). `0` = no spacing |
| `MINDFLOCK_LAUNCH_QUEUE_MAX` | `32` | Launches that may wait in the launch gate's queue; past it a new automatic start is refused (`memory_queue_full`). `0` = no limit |
| `MINDFLOCK_SLOT` | on | `0` makes `mindflock slot` run its command straight away, no slot and no memory hold ([cli.md](cli.md#mindflock-slot---pool-name---max-n---timeout-secs---no-wait-memory----cmd-args)) |
| `MINDFLOCK_HOST_MEMORY` | on (WSL only) | `0` stops reading Windows' own memory from inside WSL ([session-engine.md](session-engine.md#memory-guard)); the memory guard then sees only the WSL VM |
| `MINDFLOCK_SHED_IDLE` | unset | `0` stops the memory shield putting idle agents to sleep when memory stays critical (`general.agent_memory.shed_idle`) |
| `MINDFLOCK_AGENT_SCOPE` | unset | `0` launches agents without their memory-limited systemd scope (`general.agent_memory`) |
| `MINDFLOCK_GITNEXUS_GATE` | unset | `0` leaves the `gitnexus` shim off agents' `PATH` (and makes an existing shim pass `analyze` straight through) |
| `MINDFLOCK_HEAVY_GATE` | unset | `0` turns the [heavy-job gate](session-engine.md#heavy-job-gate) off: in the server's environment no gate file is written; in an agent's, its hook rewrites nothing (also per command: `MINDFLOCK_HEAVY_GATE=0 pytest …`). Off under pytest. On or off, heavy commands take turns only in sessions that don't ask for permission |
| `MINDFLOCK_SLOT_KILL_GRACE` | `30` | Seconds `mindflock slot` gives its command after forwarding SIGTERM/SIGHUP before it sends SIGKILL |
| `MINDFLOCK_DISCOVER_SCAN` | on | `0` stops `mindflock` commands with no `--port` from looking past `127.0.0.1:8765` for a running server ([cli.md](cli.md#session-commands)) |
| `MINDFLOCK_SERVER_OOM_PROTECT` | unset | `0` stops the server lowering its own `oom_score_adj` at boot |
| `MINDFLOCK_HEAVY_SLOTS` | — | How many heavy commands `mindflock slot` lets run at once; wins over `general.heavy_slots` (`--max` wins over both) |
| `MINDFLOCK_SLOT_HELD` | — | **Internal**: set by `mindflock slot` on the command it runs (the pools held, comma-separated), so a nested `mindflock slot` for the same pool runs straight through |
| `MINDFLOCK_REVIVE_ON_START` | on | `0` starts the server without the background revive sweep or the auto-revive of agents the OOM killer took (sandboxed or scratch servers), whatever `general.revive_on_start` says. Agents that died are still **held offline** (that launches nothing) |
| `MINDFLOCK_HOME_GUARD` | unset | `1` makes every store refuse a path inside the real user's `~/.mindflock` / `~/.mindflock-assistant` (the password-database home, not `$HOME`), as it always does under pytest (`backend/config/home_guard.py`): a write raises, a read falls back to defaults. The UI preview (`scripts/preview.py`) runs its scratch server with it |
| `MINDFLOCK_HELD_FILE` | `~/.mindflock/held.json` | Path of the held-offline store (`title -> {since, reason}`): sessions whose agent died in a crash and that wait for a person's Start ([session-engine.md](session-engine.md#held-offline-the-default-after-a-crash)) |
| `MALLOC_ARENA_MAX` | `2` (server only) | glibc malloc arenas for the web server process. Unset, `run.py` caps them at 2 with `mallopt` before any thread starts (not via the environment, so agent shells keep glibc's default); set it (or `GLIBC_TUNABLES=glibc.malloc.arena_max=…`) to choose another cap — glibc applies yours and the server leaves it alone. Uncapped, every worker thread grew its own arena of freed-but-kept memory (~1 GB RSS on a busy server). See [architecture.md](architecture.md) |
| `MINDFLOCK_OOM_SCORE_ADJ` | `500` | The `oom_score_adj` every agent launch (and shell tab) gives itself, so under memory pressure the kernel kills an agent's process tree before the server ([session-engine.md](session-engine.md#when-the-oom-killer-fires-anyway-agents-go-first-and-come-back)); an integer up to 1000, `0` turns it off. Read when a launch command or launcher script is generated (a provisioned launcher keeps the value it was written with) |
| `MINDFLOCK_AUTO_CLOSE` | on | `0` starts the server without the auto-close sweep ([mcp.md](mcp.md#finished-workers-close-themselves)) — no finished worker is closed by itself, whatever `general.auto_close_children` says (sandboxed or scratch servers) |
| `MINDFLOCK_MODEL_DOWNSHIFT` | on | `0` starts the server without the model-downshift sweep ([session-engine.md](session-engine.md#one-model-runs-out)) — no session is switched to another model by itself, whatever `general.model_downshift` says (sandboxed or scratch servers) |
| `MINDFLOCK_SLEEP` | on | `0` starts the server without the sleep sweep ([session-engine.md](session-engine.md#sleeping-agents)) — no idle agent is put to sleep, whatever `general.sleep_idle_minutes` says (sandboxed or scratch servers). Sleepers already recorded still wake normally |
| `MINDFLOCK_MULTIPLEXER` | the setting | `auto` \| `tmux` \| `herdr`: what sessions run in on Linux and macOS; wins over `general.multiplexer` ([herdr.md](herdr.md)) |
| `MINDFLOCK_SCROLLBACK` | on | `0` stops saving agent panes' scrollback to `~/.mindflock/scrollback/` and replaying it into a revived pane; `1` forces it on — whatever `general.save_scrollback` says |
| `MINDFLOCK_KEEP_AWAKE` | off | `off` / `auto` / `on`: the server's sleep lock while agents work ([above](#web-exposed-settings) `general.keep_awake`), whatever the setting says |
| `MINDFLOCK_SERVICE` | unset | Set to `1` by the login service (`mindflock serve service install`): the server prints the redacted phone banner (no token, no QR) to stdout, which is the journal there |
| `CLAUDE_CONFIG_DIR` | — | Extra Claude config root — scanned for token usage, and probed for login evidence (`.claude.json` / `.credentials.json`) by the provider auth probe (legacy/backend-only; see [providers.md](providers.md)) |
| `GH_TOKEN` / `GITHUB_TOKEN` | — | GitHub auth fallback for the PR flow |
| `SHELL` | — | Shell used by each session's Terminal tab |
| `MINDFLOCK_AUTH` | unset | Web auth gate override — `1` forces it on, `0` off (wins over settings) |
| `MINDFLOCK_AUTH_TOKEN` | — | Web auth token; setting it enables the auth gate. The CLI's session commands and the MindFlock MCP send it as `Authorization: Bearer`, falling back to `general.auth_token` in the settings file (that fallback goes to loopback addresses only; set this variable to reach a server on another host) |
| `MINDFLOCK_AUTH_PROFILE` | unset | App-wide default **auth profile** id — the identity new sessions run under when they pin none. Wins over `auth_profiles.default_profile` in settings; `default` means the CLI's own ambient login. `GET /api/settings/auth-profiles` reports it (`default_profile_env`, `default_profile_locked`) and the Accounts screen disables its picker while it is set. See [accounts.md](accounts.md) |
| `MINDFLOCK_RUN_DIR` | `~/.mindflock/run` | Where a session's per-run files are written (mode 0600, removed on close): the credential file that lets API keys reach the CLI without passing through argv (see [accounts.md](accounts.md#where-the-credentials-go)), and Claude's MindFlock-MCP `--mcp-config` file `mcp-<tmux name>.json`. Also holds `slots/<pool>/`, the lock files of `mindflock slot` |
| `MINDFLOCK_HOST` / `MINDFLOCK_PORT` | `127.0.0.1` / `8765` | CLI client and MindFlock MCP: where to find the running server (after `--host`/`--port` flags). Auto-attach sets both for each session's MCP |
| `MINDFLOCK_AGENT_MCP` | unset | **Kill switch** for MindFlock-MCP auto-attach: `0`/`false`/`no`/`off` in the server's environment stops new launches from attaching it, and wins over `general.agent_mcp`. A truthy value does not force it on. See [mcp.md](mcp.md#turning-it-off-and-how-far-it-reaches) |
| `MINDFLOCK_MCP_SHARE` | unset | **Kill switch** for shared MCP servers: `0`/`false`/`no`/`off` makes every launch keep its own copies, whatever `general.mcp_shared_servers` says. See [mcp.md](mcp.md#shared-mcp-servers-one-copy-per-machine) |
| `MINDFLOCK_MCP_BRIDGE_DEBUG` | unset | `1` makes the shared-MCP bridge log every HTTP request (and each POST's methods) to `~/.mindflock/run/mcp-shared/logs/bridge.log`. Read when the bridge starts |
| `MINDFLOCK_MCP_SCOPE` | `children` | The MindFlock MCP server's scope (`readonly`, `children` or `all`) when `--scope` isn't given. Auto-attach sets it from `general.agent_mcp_scope`. An unknown value runs `readonly` |
| `MINDFLOCK_SESSION_TITLE` | — | Set by auto-attach in each session's MCP environment: the session the MCP acts as. Unset, the MCP falls back to the tmux pane's session, else it is an external client |
| `MINDFLOCK_MCP_MANAGED` | — | Set to `1` by auto-attach. An MCP that MindFlock attached but that can't confirm its session then fails closed to `readonly` |
| `MINDFLOCK_MCP_PLUGIN` | — | Set to `1` by the Claude Code plugin's server entry (`plugins/mindflock/.mcp.json`). A MindFlock MCP server started with it inside a MindFlock session or the Assistant window serves no tools, so the plugin never adds a second copy next to the attached one. See [mcp.md](mcp.md#add-it-from-inside-claude-code) |
| `MINDFLOCK_MCP_LOG` | `WARNING` | Log level of the MindFlock MCP server (to stderr) |
| `MINDFLOCK_MCP_PYTHON` | the server's own interpreter | Interpreter auto-attach starts the MCP with. The web server hands its own to the ticket-pipeline child, which may run another venv |
| `MINDFLOCK_MCP_PYTHONPATH` | the directory holding the running `backend/` | `PYTHONPATH` auto-attach gives the MCP. Travels with `MINDFLOCK_MCP_PYTHON` to the pipeline child |
| `MINDFLOCK_SERVER_PORT` | — | The web server's port as auto-attach should bake it, checked before `UVICORN_PORT`, a `--port` argument and 8765 (never `PORT`, which inside an agent shell is the session's dev port). The web server passes it to the pipeline child |
| `MINDFLOCK_MAILBOX_FILE` | `~/.mindflock/mailbox.json` | Path of the inter-agent mailbox store |
| `MINDFLOCK_RUNS_DIR` | `~/.mindflock/runs` | Directory of the team-run files (`<id>.json` + `<id>.lease`; finished runs move to `archive/` after 30 days) |
| `MINDFLOCK_MSG_MAX_HOPS` | `6` | Reply-chain ceiling for inter-agent messages. A pushed reply deeper than this is held in the recipient's inbox instead of typed in. Read on every send |
| `MINDFLOCK_MAX_CHILDREN` | `8` | Live children one session may have (`POST /api/instances` with `parent`, and adopting through `POST /api/instances/{title}/parent`; 409 beyond). Also the most pieces a split may have. Read per request. When set it **overrides** `general.agent_max_children` (Settings → Agent teams); a malformed or negative value is ignored, falling back to the setting, then the default |
| `MINDFLOCK_MAX_SPAWN_DEPTH` | `3` | Deepest a session may sit in a parent chain (root = 0), checked at create and on adoption. Overrides `general.agent_max_spawn_depth` |
| `MINDFLOCK_MAX_SPAWNED` | `24` | Agent-spawned (`spawned: true`) sessions live at once, with or without a parent. Overrides `general.agent_max_spawned` |
| `MINDFLOCK_FINISHED_CHILDREN_FILE` | `~/.mindflock/finished_children.json` | Path of the finished-children store an orchestrator's Thread lists its closed / deleted workers from |
| `MINDFLOCK_WSL_DISTRO` | — (your default distro) | Pins the WSL distro used for terminal/server launches. Unset, `wsl.exe` picks the default one — which is where the Windows installer puts the CLI. `wsl -l -v` lists them |
| `MINDFLOCK_WT_COMMAND` | `wt.exe` | Windows Terminal executable used to open session terminals |
| `MINDFLOCK_TERMINAL` | — | Preferred Linux terminal emulator (else gnome-terminal/konsole/… autodetect) |
| `MINDFLOCK_REPO` | — | Electron desktop shell only (nothing in `backend/` reads it) — **developer mode**: path of a MindFlock *source checkout* (inside WSL on Windows); the shell then launches `.venv/bin/python backend/web/run.py` from it. Unset (the default), the shell launches the installed CLI instead: `mindflock serve` from the login PATH, falling back to `~/.local/bin/mindflock` |
| `MINDFLOCK_URL` | `http://localhost:8765` | Electron desktop shell — server URL the window loads (also the only origin the window may navigate to) |
| `MINDFLOCK_WSL_LOG` | `~/.mindflock/desktop-server.log` | Electron desktop shell only (nothing in `backend/` reads it) — file the auto-started server's stdout+stderr append to (inside WSL on Windows; 2 MB cap) |
| `MINDFLOCK_LOG_MAX_BYTES` | `5242880` (5 MB) | Engine/web log (`$TMPDIR/mindflock.log`, Settings → Health → System logs) rotation cap — past it the file rotates to `<file>.1` (one backup kept); `0` disables rotation |
| `MINDFLOCK_LOG_QUIET` | unset | Web server request log — by default **every** request is logged; set `1` to drop the UI's high-frequency poll endpoints (`/api/instances`, `/api/events`, `/static/…`, `/vendor/…`, favicon), which are still logged when they error or take ≥ 1.5 s |
| `MINDFLOCK_PIPELINE_LOG_MAX_BYTES` | `51200` (50 KB) | Ingestion pipeline log (`[logging].log_file`) rotation cap — current file ≤ this plus one rollover backup |
| `MINDFLOCK_SETTINGS_FILE` | `~/.mindflock/settings.json` | Path of the web settings store (tests point it at a tmp file) |
| `MINDFLOCK_NTFY_TOPIC` | — | ntfy topic session notifications are pushed to. Setting it is an **implicit opt-in** (a headless box has no Settings screen to flip the switch in); wins over `notifications.ntfy_topic` |
| `MINDFLOCK_NTFY_SERVER` | `https://ntfy.sh` | ntfy server the pushes go to — point it at your own instance to keep session titles off the public one |
| `MINDFLOCK_NTFY_TOKEN` | — | ntfy access token, for a protected topic or an authenticated self-hosted server |
| `MINDFLOCK_NTFY_ENABLED` | unset | Master switch for the ntfy channel (`1`/`0`). Redundant when `MINDFLOCK_NTFY_TOPIC` is set, which already implies on — but not powerless against it: setting this **explicitly** wins either way, so `MINDFLOCK_NTFY_ENABLED=0` silences a box whose topic var stays exported |
| `MINDFLOCK_NTFY_CLICK_URL` | — | URL a tapped ntfy notification opens (e.g. your tailnet `/m` URL). Never put an access token in it — it is stored on the ntfy server |
| `MINDFLOCK_PUSH_RELAY` | — | The push relay's base URL for the iPhone app's notifications (tests and self-hosted relays); wins over `notifications.app_push_relay`. `https://` only (plain `http://` only to a loopback host), no user name, password, query or fragment; a bad one is treated as none. Unset and with no setting, nothing is ever called ([push-relay.md](push-relay.md)) |
| `MINDFLOCK_TEMPLATES_FILE` | `~/.mindflock/session_templates.json` | Path of the session-template store |
| `MINDFLOCK_FOLLOWUPS_FILE` | `~/.mindflock/followups.json` | Path of the follow-ups store ([followups.md](followups.md)) |
| `MINDFLOCK_PROMPT_QUEUE_FILE` | `~/.mindflock/prompt_queues.json` | Path of the per-session prompt-queue store (queued prompts, loop/enabled flags) |
| `MINDFLOCK_PORTS_FILE` | `~/.mindflock/ports.json` | Path of the session port-block allocation store (the O4 `PORT`/`MINDFLOCK_PORT_BASE` blocks) |
| `MINDFLOCK_DETECT_PORTS` | `1` | `0` turns off detected listening ports per session (the `:5173` chips; `core.session_ports`). Linux only either way: on macOS and Windows nothing is detected or shown |
| `MINDFLOCK_USER_GUARDS_FILE` | `~/.mindflock/user_guards.json` | Path of the guard-hooks store (tests point it at a tmp file) |
| `MINDFLOCK_WINDOW_REFRESH_FILE` | `~/.mindflock/window_refresh.json` | Path of the scheduled window-refresh keepalive's config + per-provider `last_fired` state |
| `MINDFLOCK_RED_ZONES_FILE` | `~/.mindflock/red_zones.json` | Path of the zone store (per-repo and per-worktree red zones, per-worktree green zones + exemptions, waivers, the per-repo Plan-first flag and companion patterns) — see [web-api.md](web-api.md#code-map--red-zones) |
| `MINDFLOCK_RED_ZONE_DIR` | `~/.mindflock-assistant/.red-zones` | Per-worktree guard files the red-zone hook reads **at fire time** (resolved in the firing CLI's environment, like the marker dirs). Follows `MINDFLOCK_ASSISTANT_DIR` |
| `MINDFLOCK_TOOL_FEED_DIR` | `~/.mindflock-assistant/.tool-feed` | Per-session tool-feed `.jsonl` files the hook appends to (the Map's live trail, blocked/breach records). Follows `MINDFLOCK_ASSISTANT_DIR` |
| `MINDFLOCK_SESSION_NAME` | — | Read by the injected CLI hook commands at fire time to attribute activity/thread markers to a MindFlock window; unset, the hooks fall back to the live tmux `#{session_name}` |
| `MINDFLOCK_START_CHECK` | — | Set by MindFlock in an agent's pane on a relaunch that resumes: the path of the script the resume chain asks before it starts a fresh session ("did the CLI fail to start for a reason outside the task?", `backend/providers/start_check.py`). Not a setting; unset, the chain starts fresh as before |
| `MINDFLOCK_PROVIDER_BIN_<NAME>` | — | Per-provider binary override (provider name uppercased, non-alphanumerics → `_`; e.g. `MINDFLOCK_PROVIDER_BIN_CLAUDE=/opt/claude`). Wins over Settings → `coding_cli.binary_paths` and the provider TOML's `binary_path` |
| `MINDFLOCK_ACTIVITY_MARKER_DIR` | `~/.mindflock-assistant/.activity-markers` | Per-session `{state, ts}` markers the CLI activity hooks write (working/idle/clarify detection — Claude, Codex, and opt-in TOML providers; see [providers.md](providers.md)). Read by the hook **at fire-time from the firing CLI's environment**, not by the server at install time — so a sandboxed CLI (redirected `HOME`) writes into its own sandbox instead of poisoning the shared hooks file's path for cohabiting sessions. Note: does **not** follow `MINDFLOCK_ASSISTANT_DIR` |
| `MINDFLOCK_VOICE_FLAG_DIR` | `~/.mindflock-assistant/.voice` | Per-session voice files: `<session>.on` (a phone is in a voice conversation with that session — written by `POST /api/instances/{title}/voice`, the row's `voice`) and the one-shot `<session>.next` (armed by `POST …/send {say: true}`, consumed **at fire time** by the installed `UserPromptSubmit` hook from the firing CLI's environment, exactly like the marker dir above, which prints the voice instruction for Claude Code to inject when the file is under 120 s old). Through the home guard, so a test can never flip a real session's flag. Does **not** follow `MINDFLOCK_ASSISTANT_DIR` |
| `MINDFLOCK_VOICE_DIR` | `~/.mindflock/voice` | Where the optional local speech backend keeps its downloaded models (`whisper/`, `piper/`, `models/kokoro/`) when `voice.stt_backend` / `tts_backend` is `local` or `kokoro`, or the voice assistant speaks (the built-in `system` engine needs no files) |
| `MINDFLOCK_KOKORO_THREADS` | `2` | ONNX Runtime threads for one synthesis of the built-in Kokoro voice (`backend/web/core/speech_kokoro.py`; capped at the CPU count). Two measured fastest on an 8-core laptop under load; all cores was slower |
| `MINDFLOCK_SPEECH_PROBE` | unset | `1` lets the built-in speech engine (`core/speech_system.py`) probe the OS **under pytest**, where it otherwise spawns nothing (the suite reads `GET /api/voice` and the doctor everywhere); the real smoke test sets it. Ignored outside pytest |
| `MINDFLOCK_SPEECH_WARM` | unset | `1` lets the built-in Windows/WSL engine keep its **warm** PowerShell under pytest (one long-lived `powershell.exe` per server with `System.Speech` loaded, fed one request per line — a call takes ~0.05–0.2 s instead of the ~1 s start-up; it exits after 10 idle minutes and is restarted after any failure). Outside pytest it is always on, with the one-shot script as the fallback when it cannot start. Ignored outside pytest |
| `MINDFLOCK_THREAD_MARKER_DIR` | `~/.mindflock-assistant/.thread-markers` | Per-window conversation-id markers so sessions sharing a directory each resume their *own* thread. Note: does **not** follow `MINDFLOCK_ASSISTANT_DIR` |
| `CODEX_HOME` | `~/.codex` | Codex CLI data dir; usage is read from `$CODEX_HOME/sessions` |
| `ANTIGRAVITY_CLI_DIR` | `~/.gemini/antigravity-cli` | Antigravity CLI state dir (conversation DBs, usage) |
| `MINDFLOCK_CLAUDE_JSON` | `~/.claude.json` | Path of the `.claude.json` used for pre-trust seeding of workspaces |
| `MINDFLOCK_SEED_PROMPT_DIR` | `~/.mindflock-assistant/.seed-prompts` | Where generated seed prompts are written |
| `MINDFLOCK_DEVICES_ANYWHERE_LOOPBACK` | — | Tests and sandboxes only — "Reach my computers from anywhere" runs no cloudflared: the relay ingress itself is the published address (`wss://127.0.0.1:<port>/<token>`, plain WebSocket), and only such addresses are accepted. The two-server trial (`tests/e2e/test_devices_anywhere_trial.py`) uses it |
| `MINDFLOCK_DEVICES_ANYWHERE_STORE` | — | Tests and sandboxes only — keep "Reach my computers from anywhere" records in this local folder instead of the private GitHub repo |
| `MINDFLOCK_TAILSCALE_STATUS_FILE` | — | Tests and sandboxes only — every Tailscale status reader (device discovery, phone URLs, the shared link, trusted accounts, the health card) reads this `tailscale status --json` document instead of running the `tailscale` CLI (the fleet end-to-end test gives each server a fake tailnet this way) |
| `MINDFLOCK_TAILSCALE_BIN` | — | The `tailscale` CLI to use (a path, or a name on `PATH`), ahead of discovery. Without it MindFlock looks on `PATH`, then (macOS) the app's own CLI at `/Applications/Tailscale.app/Contents/MacOS/Tailscale`. On WSL, a Windows-side `tailscale.exe` is reported (Settings → Your computers, the doctor) but never used — it is a different tailnet device (`backend/tailscale_cli.py`) |
| `MINDFLOCK_UV_VERSION` | pinned in `install.sh` | `install.sh` only — uv version to install; overriding the pin **skips the sha256 verification** (a warning is printed) |
| `MINDFLOCK_NONINTERACTIVE` | — | `install.sh` only — set to `1` to force the read-only `mindflock doctor` report instead of the guided `--fix` prompts. The desktop app sets it for its in-window install (a GUI process has no terminal to answer prompts on) |
| `MINDFLOCK_INSTALL_SCRIPT` | bundled `install.sh` | Desktop app only — path to the installer the offline page's **Set up MindFlock on this computer** button runs. Point it at a stub to exercise that flow without reinstalling anything |

> Naming note: launcher variables kept their historical `CS_` prefix

> **`MINDFLOCK_NTFY_*` wins over Settings → Notifications.** Each of the five
> resolves `env → settings.json → default` **per field** (the standard
> `config/settings.py` resolver: a non-empty env var short-circuits, an empty one
> counts as unset). The consequence is worth stating plainly because it is
> invisible from the UI: on a box where these are exported the Notifications
> screen still renders as editable and still saves, but the saved value has no
> effect while the env var is set — and since `GET /api/notify/ntfy` reports the
> *resolved* value, the screen shows the env value rather than what was typed.
> Precedence being per field, exporting only `MINDFLOCK_NTFY_SERVER` pins the
> server while topic and token still come from the UI. Pick one source per field.

### Peer links (`peer`, settings store only)

[Peer links](peer-link.md) — pair-coding with another MindFlock user in one
sandboxed shared folder. Settings → People, stored in
`~/.mindflock/settings.json`. Another MindFlock device (tailnet remote
control) can't change this group: `POST /api/settings` answers 403 for it.

| Field | Default | Meaning |
|---|---|---|
| `enabled` | `false` | Whether peer links are on. Off: no listener, no dialing, no shared sessions start. Not a gate you have to open first: **Invite someone** and **Join someone** (and `mindflock peer invite` / `join`) turn it on by themselves (since 0.7.1); turning it off again is the deliberate step, under Settings → People → *Advanced* (or `POST /api/peer/disable`). Off closes each shared session (its folder kept) but keeps every link and share — they stay listed and reopen from the link card when it's back on. |
| `listen_host` | `0.0.0.0` | Where the inviter's TLS listener binds. It runs only while an invite or a link you accepted exists. |
| `listen_port` | `8799` | The listener's port — must be reachable by the joiner (Tailscale recommended). |
| `advertise_host` | `""` | The address written into invite codes. Blank = this machine's Tailscale IPv4, else its LAN address. |
| `display_name` | hostname | The name your peer sees (`[A-Za-z0-9 ._-]`, ≤ 32). |
| `egress_allow` | `[]` | Extra hosts the sandboxed agent may `CONNECT` to on 443, besides its CLI's own API hosts. A leading `.` allows subdomains; IPs, ports and schemes are dropped. |
| `relay` | `auto` | How joiners on **other networks** reach your invites ([Connecting across networks](peer-link.md#connecting-across-networks)): `auto` (the default — invites go through a Cloudflare quick tunnel whenever `cloudflared` is installed, else direct), `off` (direct TCP to `listen_port`), `cloudflare` (always the quick tunnel, through a locally installed `cloudflared`; no account), or `url` (your own WebSocket-capable HTTPS reverse proxy). With a relay in use, the direct listener stays closed. |
| `relay_url` | `""` | `relay = "url"` only: the public `wss://host[:port][/prefix]` that forwards, path unchanged, to the relay port. |
| `relay_port` | auto | Loopback port of the relay ingress (blank = any free port). Set it when your own proxy has to find it. |

State lives under `~/.mindflock/peer/` (`MINDFLOCK_PEER_HOME` overrides):
`identity/` (this instance's Ed25519 key), `links.json` (0600),
`shares/<id>/` (one shared folder each), `mirror/<link_id>.json` (a link's
standing mirror, see [The mirror](peer-link.md#the-mirror--contract-mirrorpy)) and `relay/` (the relay's ingress
token and cloudflared's private home/config). `cloudflared` is found on
`PATH`, or at the absolute path in the `MINDFLOCK_CLOUDFLARED` environment
variable (deliberately not a setting); MindFlock never downloads it.

## Web-exposed settings

Settable from the Settings page (the gear) and persisted server-side:

- **IDE** (`platform.ide_command`, Settings → Projects & git → Editor) — the editor CLI used to
  open workspaces (default `cursor`; e.g. `code`, `windsurf`, `zed`, or a full
  command like `flatpak run com.visualstudio.code`). Window focus/close and
  auto-adopt work best with VS Code-family editors; resolved by
  `backend/config/ide.py`.
- **IDE auto-adopt** (`/api/cursor/autoadopt`) — automatically adopt workspaces
  opened in the linked IDE as sessions (requires a VS Code-family editor).
- **Scroll speed** (`/api/scroll-speed`, `ui.scroll_speed`) — tmux wheel lines
  per notch, ⅓–3 in thirds, applied live to all sessions (Settings →
  Appearance → Terminal, *Scroll speed on desktop*).
- **Phone scroll speed** (`ui.mobile_scroll_speed`, `/api/mobile-scroll-speed`,
  the phone's ⋯ → Scroll speed) — lines the phone's terminal scrolls per row the
  finger drags, whole lines 1–8 (clamped); unset = 3, how the phone felt before
  it had its own. Independent of the desktop speed: the phone divides the
  desktop's lines per wheel tick back out. Synced, labelled *Phone scroll
  speed*.
- **Terminal font size** (`ui.terminal_font_size`, Settings → Appearance →
  Terminal) — the text size, in px, of every terminal in the web UI and the
  desktop app (the grid's panes and the terminal windows), whole px 9–24
  (clamped); unset = 13. A change resizes every open terminal at once, no
  reload. Synced, labelled *Terminal font size*.
- **Items in the bars** (`ui.bars`, right-click the upper bar, the lower bar or
  the bottom bar → *Show in the bar*) — `{"items": {"<item id>": true|false}}`,
  the optional items you turned on or off. An id you never ticked takes its
  item's default; the bars themselves cannot be hidden. Only string ids and
  real booleans are kept. Synced, labelled *Items shown in the bars*.
  Four of these start hidden and are listed again under Settings → Appearance →
  *Optional items*: the version beside the logo (`upper.version`),
  Memory and CPU in the bottom bar while the computer is calm
  (`bottom.memcpu`), and the Scheduled and Ideas buttons (`upper.scheduled`,
  `upper.ideas`).
- **Optional items on rows** (`ui.row_items`, Settings → Appearance →
  *Optional items*) — `{"items": {"state-word": true, "running-time": true}}`:
  the state word ("Asks you", "Failed") and how long the session has been
  running, on each sidebar row. Off until turned on. Synced, labelled
  *Optional items on rows*.
- **Experiments** (`ui.experimental`, Settings → Experimental) —
  `{"items": {"<id>": true|false}, "kept": ["<id>", …]}`: the advanced and
  unfinished things, each off until turned on. Ids: `own-ext` (load
  `~/.mindflock/extensions`; read at start-up), `shell-hooks` (run the scripts
  in `~/.mindflock/hooks`), `placement`, `wait-run`, `loops` (queue loops),
  `engine` (heavy slots and memory allowances), `own-window`, `logs-pane`,
  `joint`, `guest-chat` (off: a guest's message to a session is refused),
  `people-canvas`, `start-branch`, `trust`. **Per computer**, never synced. On the first start
  of 1.0 the server writes it once from what this computer already used (a
  looping queued prompt, scripts in the hooks folder, an extension, engine
  numbers, a joint task, guest links, trusted logins…); those ids are listed
  in `kept`, and the screen marks them *On: you used it before* until the
  person moves the switch. A new install starts with every experiment off.
- **Default provider** (`coding_cli.default_provider`, Settings → Agents) —
  the provider new sessions launch by default. It **must reference an installed
  CLI**: the Settings picker lists only installed providers and a `POST
  /api/settings` that names an absent CLI is rejected (see
  [web-api.md](web-api.md)). If the stored default goes missing (its CLI is
  uninstalled), the Settings screen falls back to the first installed CLI and
  **persists the correction**, so the default is never a CLI that isn't there.
- **Default launch flags** (`coding_cli.default_launch_args`, Settings → Agents / provider management) — a **provider-name-keyed map** of default flag
  strings applied to every new session of that provider (e.g.
  `{"claude": "--dangerously-skip-permissions"}`). Each value is a raw flag
  string; at session-creation time it is split into argv tokens (shell rules) and
  validated with the same guard as provider `[launch] args`. Flags are
  provider-specific — a default set for `claude` never applies to a `codex`
  session. The New-session dialog pre-fills its launch-flags field from this map
  (see [web-ui.md](web-ui.md)); an explicit per-session value (even empty) is used
  verbatim rather than re-applying the default. Persisted shapes: normally a dict
  (empty entries dropped); a **bare string** left by an older build is coerced to
  the current `default_provider` key on load (dropped if no default provider is
  set).
- **Shared phone link** (`general.shared_link`; Settings → Your computers →
  **One link for all computers**): a Tailscale Service name (`mindflock` →
  `https://mindflock.<tailnet>.ts.net/m`), `""` for off. Every device with the
  same name advertises the same service, and Tailscale routes the phone to
  whichever is up. It needs tagged devices, the service defined in the
  Tailscale admin console, and host approval (an `autoApprovers.services`
  rule does it automatically). On Linux, `tailscale serve` also needs
  `sudo tailscale set --operator=$USER` once. Applied on save and at every
  boot. While it is on, it is re-checked every 60 seconds, and re-applied
  when the live serve config, the port or this device's tags have drifted.
  Settings → Your computers → One link for all computers shows a setup
  checklist with each step's live status and its fix. See
  [web-ui.md](web-ui.md) (Settings → Your computers).
- **Search past sessions** (`general.session_search`, bool, default
  `false`; Settings → General, `PUT /api/session-search/settings`): keep a
  full-text index of the user and assistant turns of this device's Claude
  Code and Codex conversations in `~/.mindflock/session-search/index.sqlite3`
  (0600), a second copy of that text, for the palette's past-session search,
  `mindflock search` and the `search_sessions` MCP tool. Turning it off
  deletes the index. Per device, never synced. See
  [web-api.md](web-api.md) "Session search and hand-off".
- **Each phone signs in on its own** (`general.phone_pairing`, bool,
  default `false`; Settings → Your phone, `PUT /api/mobile/pairing`): with
  the sign-in gate on, the phone QR carries a one-time ticket (one phone,
  once, within 10 minutes) instead of the access token, and each phone keeps
  a sign-in of its own (`~/.mindflock/phones.json`, 0600, hashed), listed and
  signed out one at a time. Off: links carry the token as before and paired
  phones' sign-ins are not accepted. Per device, never synced. See
  [web-api.md](web-api.md) "Paired phones".
- **Reach my computers from anywhere** (`general.devices_anywhere`, bool,
  default `false`; Settings → Your computers, `POST /api/devices/anywhere`):
  this device keeps a Cloudflare quick tunnel up and leaves its address,
  encrypted with the group's key, in a private repo `mindflock-devices` in
  your own GitHub account (created on first use; needs the `repo` permission
  MindFlock's GitHub sign-in already has). It finds your other devices the
  same way, for the ones Tailscale or your network can't reach. Per device,
  never synced, and only its own routes set it — the switch, and adding a
  device that isn't on your network (`/api/devices/anywhere/invite` with
  `turn_on`, `/api/devices/anywhere/join`), all from this device itself; the
  generic `POST /api/settings` drops the field. State is in `~/.mindflock/devices_anywhere/` (`state.json`:
  the record's counter and file name, plus the highest counter seen per
  device; `status.json`: a no-secrets snapshot for `mindflock doctor`;
  `tunnel/`: cloudflared's private home). A new device pairing through the
  tunnel, and the alarms for pairing codes used without the join finishing,
  are kept beside `fleet.json` in `fleet_pairing.json` (0600). See
  [devices-anywhere.md](devices-anywhere.md).
- **Trusted Tailscale accounts** (`general.tailnet_trusted_logins`; Settings →
  Your computers → Advanced): a list of Tailscale login names whose **untagged** devices skip
  the access token. Empty or absent means off. Stored lower-cased and
  de-duplicated, with blanks and non-strings dropped, and left out of
  `settings.json` when empty. Not a secret, so `GET /api/settings` returns it
  unmasked. Read fresh on every gated request, so a save applies at once with
  no restart. A ticked login's phone has full agent-terminal control, and
  rotating the token does not revoke it: untick the login instead. See
  [web-api.md](web-api.md#authentication).
- **Your computers** (Settings → Your computers, `mindflock devices`; state in
  `fleet.json` beside `settings.json`, not a setting itself): the computers
  you own as one group sharing one key, which every member accepts as a
  credential. Joining or admitting a device turns `general.remote_control` on
  there. **Removing** one gives the rest a new key (a member that is offline
  gets it when it is next seen) and, by default, a new access token on every
  device, so phones signed in before scan the QR again. A lost or stolen
  device should also be removed from your tailnet in the Tailscale admin
  console: until an offline member hears of the removal, the old key still
  opens it. A removal stays: gossip never brings back a device that another
  device removed, and if one member lets it back in, each member that knew of
  the removal keeps it out and offers **Allow it here**. Leaving changes no key or token, and a
  device that left can be added again from any member. **Security → Rotate
  token** in a group also replaces the shared key and every reachable member's
  own token (it names the members to rotate by hand). Each member is only as
  locked as the least locked one: a member with the access gate off (and
  reachable beyond localhost) lets anyone who can reach it control your other
  devices through it, and Settings → Your computers warns about that. See
  [web-api.md](web-api.md#your-computers-fleet).
  **Update all my computers** (Settings → Your computers, `mindflock devices update`)
  updates every member to the newest release one at a time, this device last,
  and stops at the first that fails or doesn't come back; a member row shows
  when it is behind, can't be updated from here (a dev checkout), or has a
  desktop app that updates on its next launch.
- **Where PR review and issue handling run** (`github.automation_device`;
  Settings → Your computers → **PR review and issue handling** → **Run here**): the
  key of the one device of "Your computers" that runs them. It is synced, so
  every device reads the same choice (and it can't be kept different on one
  device), because the GitHub settings themselves follow you and every device
  would otherwise review the same PRs. A device on its own (no group, or a
  group of one) always runs them. In a group of two or more only the device
  `automation_device` names runs them while it is a live member; when it is
  unset or names a device that isn't one, the member with the lowest device
  key does (every device computes the same answer, so exactly one runs them).
  Joining sets it only where the group hasn't chosen: to the joining device
  when it already runs PR review or issue handling (its processed-PR history
  is there), otherwise to the device it joins through. Removing the device
  that runs them moves them to the device doing the removing; leaving on the
  device that runs them hands them to the remaining member with the lowest
  key first. To move them, choose **Run here** on the device that should run
  them (there is no "off": pick another device instead). When they move to a
  device, its pipeline first marks every PR and issue open right now as
  already handled (logged as "PR review moved here — n open PRs already
  handled on X are skipped"; the last answer is kept in `automation_here.json`
  next to the pipeline's `state.json`), so nothing the other device reviewed is
  reviewed again. Incoming work says *runs on <device>* where this device doesn't
  (`GET /api/mindflock/status` → `automation_here`, `automation_device`).
  While this device can't yet tell which member it is (Tailscale isn't up,
  so its key is the OS hostname rather than its roster key), it runs neither,
  records nothing in `automation_here.json` and Incoming work names no device; once
  the roster resolves the pipeline restarts with the real answer within 30 s.
  A recorded hand-over whose runner is this machine's own hostname is ignored
  (logged "Ignoring an automation hand-over from <name>: that is this
  machine"), so it never seeds the processed-PR ledger.
- **Setup's devices answer** (`general.setup_devices`: `first` · `join` ·
  unset; per device, never synced): the answer to Setup's "First computer, or
  join one you already have?". It orders the first-run plan (`GET
  /api/onboarding`, `mindflock init`): while a join is still to come, the
  agent and GitHub steps wait for it, and Tailscale becomes a step.
- **GitHub credential** (`github.token`; synced, a secret): THE one place
  the GitHub token lives, written by **Connect GitHub** (Setup's step, and
  the same dialog from Settings → Connections → GitHub → **Connect**, or the
  **Connect GitHub** button on Incoming work's Pull requests / Issues tabs). Every
  consumer — Open PR / Merge, PR review, issue handling, GitHub Issues
  sources, the repo access test — resolves the token through one chain
  (`backend/web/core/github_auth.resolve_token`; the pipeline delegates to it
  and re-resolves every poll with a 60 s memo, so a token pasted here reaches
  the loops within a minute without a restart), in this order and nowhere
  else:

  1. `github.token` in Settings (Connect GitHub);
  2. `$GH_TOKEN`, then `$GITHUB_TOKEN`;
  3. `gh auth token` (the GitHub CLI's own sign-in);
  4. `[github].token` in `config.toml` — **deprecated**: it used to come
     first, which let Setup say "connected as @x" while the pipeline used
     another token. It is last now, logged about once at startup, and ignored
     from the next release.

  **git uses it too.** While a sign-in is connected (rungs 1–2: Settings or
  the env — a gh-only sign-in already made gh git's helper), every git call
  MindFlock makes that may reach GitHub — the clone/fetch behind a new
  session, the ticket pipeline's clones, Check I can push, pushes, the
  divergence fetch — and git inside every session (the agent's own push, the
  Push button's, typed into the session's shell) run with git's per-process
  config (`GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_n`/`GIT_CONFIG_VALUE_n`, git ≥
  2.31) that makes `mindflock git-credential` the **one** credential helper
  for `https://github.com`: an empty value first, which resets the helper list
  git built from the system, global and repo config (macOS's `osxkeychain`,
  Git Credential Manager, `store`), then MindFlock's. The same thing `gh auth
  setup-git` writes to the global git config, done per process instead: no
  git config file is written, every other host keeps your own helpers, and
  the OS keychain is never consulted for github.com — so a Mac whose keychain
  item was made by a different git no longer gets "git-credential-osxkeychain
  wants to use your confidential information" at every clone and push. The
  helper resolves the token afresh each time it is asked (`backend/
  git_auth_hints.py`; implementation detail: it is run as this install's
  interpreter in isolated mode, `python -I -m backend.cli git-credential`, so
  a worktree with a `backend/` of its own cannot shadow it). Without a
  sign-in nothing is added and git's own helpers answer exactly as before.
  SSH remotes are untouched either way.

  Two things to know. The helper list for github.com is **replaced**, not
  extended, while connected: a Settings token without push (`repo`) scope
  fails a push that gh or Git Credential Manager would have made — reconnect
  with a wider token, or disconnect and git's own helpers are back. And it
  needs git ≥ 2.31: an older git ignores `GIT_CONFIG_*` and silently keeps
  the old behaviour. A running session keeps the interpreter path it was
  launched with in that helper command, so after moving or reinstalling
  MindFlock relaunch the session before its next push.

  The dialog's **Test** is real: `POST /api/settings/test/github` does a
  `GET /user` with the resolved token and one repo-access check against the
  first configured repository (`github.repos`, else `github.issue_repos`).
- **GitHub sign-in app** (`github.oauth_client_id`; synced, not a secret —
  `$MINDFLOCK_GITHUB_CLIENT_ID` / `mindflock serve --github-client-id` wins
  over it, and the build's `DEFAULT_GITHUB_OAUTH_CLIENT_ID` in
  `backend/web/core/github_auth.py` is the fallback): the client id of a
  GitHub OAuth App with the device flow enabled (github.com → Settings →
  Developer settings → OAuth Apps → *Enable Device Flow*). When one resolves,
  **Connect GitHub** signs in with a code typed at github.com/login/device.
  The shipped constant is the registered "MindFlock" OAuth App's client id
  (public by design; no secret ships), so every install has the one-button
  sign-in. A build with the constant emptied leads with the pre-filled token
  page and a paste box, and offers `gh auth login --web` when gh is
  installed. Either way the token lands in `github.token`.
- **Settings sync** (Settings → Your computers → **Settings sync**; state in
  `settings_sync.json` beside `settings.json`, not a setting itself): keeps the
  shareable settings identical on every one of "Your computers" — two-way, last
  edit wins per field or per list entry (ticket sources by id, prompt presets
  by name), deletes included, pulled every 30 s and nudged at once on a save.
  It only ever talks to fleet members, with the fleet key: a MindFlock that is
  merely on the same tailnet is never pulled from. Shared: ticket sources,
  GitHub options/repos/token, repository branches and Verify options, default
  agents and launch args, budgets, agent limits, trusted Tailscale accounts,
  notification rules and ntfy (the agent-words push toggle included), the
  voice approval policy and voice keywords (`voice.approve_dialogs`, `voice.words`), accent and scroll speed, disabled extensions,
  UI preferences (`prefs`: keymap, prompt presets, theme, diff view, bars,
  break/idle reminders, hints, Map tour seen), session templates, red zones of repos with a
  remote, and user agent-CLI providers (`~/.mindflock/providers/*.toml`; a
  machine's own `coding_cli.binary_paths` still overrides a synced provider's
  `binary_path`). Never shared: paths, binary paths, workspace dir, bind/serve
  mode, the access token and gate mode, remote control, shared link, ingestion
  autostart, the engine mode/session cap, the local model, platform/IDE
  commands, the speech backends and their keys (the rest of `voice`),
  signed-in accounts and peer links. A
  repository given as a local checkout travels as its origin URL and lands as
  the other machine's checkout of the same repo. A default agent that isn't
  installed on a machine is held back there ("not applied here") until it is.
  **Keep different on this computer** pins a field, a whole store, or one entry
  (`ticketing.sources#<id>`) so it neither sends nor receives. A ticket source
  needs an `id` to sync; one without stays on its device (with a warning).
  Joining a device starts sync from the device you joined, so the
  longest-used machine leads: this device takes the values that device set,
  and keeps its own only where that device has none. A ticket source whose id
  names a different source on the device you joined is kept separate (pinned
  per entry, with a warning) rather than renamed. Guards: a settings.json that
  won't parse is never saved over (writes answer 409) and nothing is exported
  from it. A background scan (a change nobody made through MindFlock, such
  as a replaced or restored file) that would clear 3 or more settings and at
  least half of what's set here, once 8 or more are set, **pauses** sync
  (event `settings.sync_paused`) and asks whether to take your other devices'
  settings back or keep this device's (`POST /api/settings/sync/resume`). A
  save through Settings or the API explains only the settings it wrote: a
  cleared setting under what that save wrote (the field, the group's fields,
  the store, or its entries) never counts, while one cleared anywhere else in
  the same scan still does — so a reset file followed by any save still
  pauses. Nothing waits for a clock: an edit made after seeing another
  device's value always wins over it, however fast either clock runs, and
  only a stamp that can't be a real time (more than a year ahead, negative,
  not finite) is ignored — that device is named in a warning ("X's clock is
  far ahead — its changes are ignored until it's fixed"). A `settings_sync.json` written by
  an earlier version (no `"v": 2`) drops its stamps and pins. If it had sync
  on and this device is already in a group with another live device, sync
  turns back on at once, seeded: what's set here is stamped older than any
  real edit, so where another device has a value it wins (logged "sync is
  back on — seeded"); a field unset here is stamped older still, so it never
  clears another device's value. Otherwise sync stays off (logged once) until
  the device joins your others again.
- **Restart agents when MindFlock starts again**
  (`general.revive_on_start`; Settings → General, note: "Off: after the computer was turned off, sessions come back asleep and wake on your next message; after a crash their agent stays closed until you press Start, so a crash can't refill memory."). Unset = **off**
  (since 2026-11-04): a session whose agent died in a crash — killed by the
  OOM killer, crashed, or (found at a server restart) its machine went down
  with memory in distress — is **held offline**
  ([session-engine.md](session-engine.md#held-offline-the-default-after-a-crash)):
  nothing relaunches it, not a pane attaching, a sent or queued prompt, a
  wake or a sweep, until someone presses Start (the Offline chip, the pane's
  Start button, Start all). A prompt sent to it waits on its queue. A session
  whose agent simply went down with the computer (no sign of a crash) comes
  back **asleep** instead
  ([session-engine.md](session-engine.md#asleep-after-a-shutdown)): opening
  it or sending it something wakes it; nothing automatic does. `true` opts in
  to the old behaviour: the startup revive sweep relaunches every agent that
  was running, and the auto-revive brings back one the OOM killer took once
  memory recovers; nothing is held or slept at boot. Per device: never synced (it is
  about what THIS machine relaunches when its own server boots). Read at boot
  and per death.
- **Saved scrollback** (`general.save_scrollback`; unset = **on**): each
  agent pane's text is saved to `~/.mindflock/scrollback/` when it changed,
  and shown, dimmed under a dated divider, above the agent's new screen when
  the session comes back in a new pane — after a reboot, or a sleep
  ([session-engine.md](session-engine.md#saved-scrollback)). `false` stops the
  saving and the replay (files already saved stay until their session is
  removed). On by default because it costs almost nothing: an idle pass is one
  `tmux list-panes` (about 2 ms), a full 10,000-line pane captures in about
  11 ms and saves in about 16 ms, off the event loop, at most every 30 s and
  only when it changed; a file is capped at 512 KB. Settings → General →
  Cost, restarts, memory and sleep → **Keep each agent's earlier output after a
  restart**. Per device (never synced). `MINDFLOCK_SCROLLBACK` wins.
- **Run sessions in** (`general.multiplexer`: `auto` | `tmux` | `herdr`;
  unset = **auto**, tmux if it is installed, otherwise herdr): what sessions
  run in on Linux and macOS ([herdr.md](herdr.md)). With tmux installed,
  automatic keeps tmux whatever else is there. Read once when MindFlock
  starts (from `settings.json` itself, so a hook or the MCP server learns it
  without loading the settings code); running sessions are not moved.
  Settings → Health → This computer → **Run sessions in**. Per device (never
  synced). `MINDFLOCK_MULTIPLEXER` wins.
- **Keep the machine awake** (`general.keep_awake`: `off` | `auto` | `on`;
  unset = **off**): `auto` holds a sleep lock while any local session is
  working, released 90 s after the last working turn; `on` holds it while the
  server runs. Linux: `systemd-inhibit --what=sleep:idle --mode=block … cat`
  on a pipe, so the lock goes when the server dies, even killed; closing the
  lid still suspends (logind's `LidSwitchIgnoreInhibited` default). A session
  logind won't grant a block lock to (SSH, headless: "Access denied") is
  reported and retried every 10 minutes, not respawned. macOS: `caffeinate
  -i -s -w <server pid>`. **WSL: nothing** — the Windows host decides when
  the machine sleeps; use the desktop app's keep-awake (its tray menu).
  `GET /api/server/keep-awake` shows the mode, the platform, whether the lock
  is held, and why not. Settings → General → Cost, restarts, memory and sleep →
  **Keep this computer awake while agents work** (Off / While agents are
  working / Always), with that answer under it. Per device (never synced).
  `MINDFLOCK_KEEP_AWAKE` wins.
- **Sleeping agents** (`general.sleep_idle_minutes`; Settings → General →
  **Put idle agents to sleep after**): how many minutes an agent must have
  sat idle — its turn ended, nobody's terminal attached, nothing queued or
  waiting for it — before its CLI and MCP servers are stopped to free their
  memory ([session-engine.md](session-engine.md#sleeping-agents)). Unset = 45;
  `0` turns the everyday sleeping off. While memory reads low the wait is
  `general.memory_sleep_minutes` instead (below). Opening a sleeping session or sending it anything
  wakes it, resuming the conversation. Owner only (`auth.may_configure`), and
  per device: never synced (it is about this machine's memory). Read per
  sweep, so a save applies within a minute.
- **Finished sub-sessions close themselves** (`general.auto_close_children`,
  `general.auto_close_grace_minutes`; Settings → Agent teams →
  **Close finished sub-sessions automatically**): a worker an agent spawned
  is CLOSED (worktree and branch kept, in Recently closed) once it reported
  done or failed (or never reported but its commits are all merged), sits
  idle, and its work is merged into its parent's HEAD or its repository's
  main checkout, has no commits of its own, its PR merged or was closed, or
  it is handed off to its parent (its branch pushed, or its PR open at its
  last commit — the parent carries the PR from there) — after the grace
  minutes (unset = 10, at least 1) and while nobody has it open
  ([mcp.md](mcp.md#finished-workers-close-themselves)). Unset reads as ON;
  `false` turns it off; a session's ⋯ → Keep open opts one out. Synced (it is
  how the person likes their rail). Read per sweep, so a save applies within
  a minute.
- **Switch to the next model when one runs out** (`general.model_downshift`;
  Settings → Agent teams): when a session's newest notice is a limit
  on ONE model while the plan still has room (Claude Code: "your Fable limit
  resets Nov 30"), MindFlock types `/model opus` (the next model down: Fable →
  Opus → Sonnet → Haiku) and tells the agent to carry on with the request that
  bounced ([session-engine.md](session-engine.md#one-model-runs-out)). Until
  that model resets, every new launch on the same account starts on the next
  one down (`--model opus`; kept in `~/.mindflock/model-spent.json`). Unset
  reads as ON; `false` turns it off. Synced.
- **Finished cards leave Needs you** (`general.needs_you_expire_days`; JSON /
  `PUT /api/settings`): a finished card (Ready to check; changed, not
  committed) that nobody touched for this many days leaves Needs you by
  itself, and any card whose session is closed leaves at once. A permission,
  a question, a failure or a to-do never leaves while its session lives.
  Touched is any button pressed on the card (Open session too). Nothing else
  changes: the work stays, and a Ready to check card stays not reviewed. Unset
  = 3; `0` turns it off. Checked every 5 minutes. Synced.
- **Shell tab scrollback** (`general.shell_history_lines`; JSON /
  `PUT /api/settings`): how many lines of history tmux keeps for a session's
  shell tab. Unset = 20,000 (it was a fixed 100,000); held within
  1,000–200,000. tmux keeps a pane's history in its own server process for
  as long as the session lives, so this is memory per open shell. It applies
  to shells opened from then on; an agent's own pane keeps 10,000. Per
  device (not synced).
- **Long commands** (`general.long_command_minutes`; Settings → General "Tell
  me when an agent's command runs longer than"; JSON / `PUT /api/settings`):
  a command an agent started that is still using CPU or disk after this many
  minutes is named on its session's row and in a card at the bottom right,
  with **Stop it** / **Leave it**, and announced once (the notify rule
  `long_command`). Unset = 5; `0` turns the watch off. Dev servers, watchers,
  MCP servers, the agent itself and commands declared long
  (`MINDFLOCK_EXPECT=6h …`, `expect_background_job`) are never counted. Per
  device (not synced): it is about this machine's cores and disks.
  `MINDFLOCK_LONG_COMMANDS=0` turns the watch off for one server;
  `MINDFLOCK_CPU_GUARD=0` blanks the CPU line; `MINDFLOCK_CPU_PROC_ROOT=<dir>`
  reads a fake `/proc` (`pressure/cpu`, `loadavg`) instead, for previews.
- **Memory thresholds** (`general.memory_low_pct`, `general.memory_critical_pct`,
  `general.memory_sleep_minutes`; JSON / `PUT /api/settings`): when this
  machine counts as short of memory — the share of RAM the kernel reports
  available at or below which the [memory guard](session-engine.md#memory-guard)
  reads low (unset = 8) / critical (unset = 4; never above low; `0` drops
  the share, the 1.5 GB / 1 GB floors still count) — and how many idle
  minutes an agent gets while it does before it is put to sleep (unset = 5;
  `0` = never sleep for memory). The share is a floor, one distress signal
  among several: PSI stalls, the swap-in rate and OOM kills raise the level
  whatever it says, each only once it has held 30 s. Until 2026-11-10 the
  defaults were 15 / 7, which read a 26 GB box with 3.9 GB available as low.
  The memory sleep applies even with `sleep_idle_minutes` 0, and each pass
  that sleeps any sends one notice. Per device, never synced; re-read within
  30 s. Inside WSL these lines are the VM's only: Windows' own signals
  (commit charge low at 85 % / critical at 90 %, sustained hard paging,
  a 2 GB / 1 GB headroom floor, 256 MB of its own available;
  `MINDFLOCK_HOST_MEMORY`) are fixed and not affected by them.
  `MINDFLOCK_MEMORY_PROC_ROOT=<dir>` reads a fake `/proc` (`meminfo`, and
  optionally `pressure/memory`, `vmstat`) instead, on every OS, for previews.
- **Launch gate** (`general.max_live_agents`, `general.agent_warmup_mb`; JSON /
  `PUT /api/settings`): the most live agents that automatic starts bring this
  machine to (unset = one per 1.2 GB of RAM, 16 on 20 GB; `0` = no cap), and
  what one session costs until the memory sampler has measured at least 3
  (unset = 700 MB; past that the gate uses the measured 75th percentile, and
  warming agents count at the measured peak) — see
  [session-engine.md](session-engine.md#memory-admission-by-measured-cost).
  A person's own starts are never capped. `MINDFLOCK_MAX_LIVE_AGENTS` /
  `MINDFLOCK_AGENT_WARMUP_MB` win over them. Per device, never synced;
  re-read within 30 s. The reserve the budget keeps is the low floor
  (`max(2 GB, general.memory_low_pct)`); swap in use counts against the
  room only while it is being swapped back in. `GET /api/memory/capacity`
  shows the room it gives.
- **Agent MCP** (`general.agent_mcp`, `general.agent_mcp_scope`; Settings →
  Agent teams → **Give agents the MindFlock MCP** and **Agent MCP
  scope**): whether
  every session's agent CLI is launched with the MindFlock MCP server attached,
  so agents can list, message, spawn and steer each other (see
  [mcp.md](mcp.md)). `agent_mcp` unset means **on**; `false` turns it off for
  new launches, and live sessions keep what they started with until their next
  launch. `MINDFLOCK_AGENT_MCP=0` in the server's environment wins.
  `agent_mcp_scope` is how far an attached agent may *manage* other sessions:
  `readonly`, `children` (the default, also for `""`: only the sessions it
  spawned or adopted, and their descendants) or `all`. Reading and messaging
  are not limited beyond `readonly`. Unknown values read as the default. Both
  are read fresh from the file at each launch, so a save reaches the ticket
  pipeline's launches without a restart. Written through `POST /api/settings`
  (`{"general": {"agent_mcp": false}}`); `GET /api/config` reports the live
  state as `caps.agent_mcp`.
- **Shared MCP servers** (`general.mcp_shared_servers`; Settings → Agent
  teams → **Shared MCP servers**): names of your own user-scope
  stdio MCP servers (from your Claude config) to run **once per machine** in
  MindFlock's bridge instead of once per agent window. `[]` (the default)
  shares nothing. Per device, never synced. `mindflock` is refused. Read
  fresh at each launch, so a change applies on each session's next launch.
  `MINDFLOCK_MCP_SHARE=0` in the server's environment turns it off. Needs the
  Agent MCP attach on. `GET /api/settings/mcp-shared` lists the servers, what
  is shared and the bridge's state. See
  [mcp.md](mcp.md#shared-mcp-servers-one-copy-per-machine) for what is safe
  to share.
- **Spawn limits** (`general.agent_max_children`,
  `general.agent_max_spawned`, `general.agent_max_spawn_depth`; Settings →
  Agent teams → **Spawn limits**): live sub-sessions per
  orchestrator (default 8, also the most pieces a split may have),
  agent-spawned sessions alive at once (24) and how deep spawns may nest (3).
  Unset or negative means the default. Read per request, so a save applies to
  the next spawn. The matching `MINDFLOCK_MAX_*` env var, when set, wins.
  `GET /api/config` reports each one's effective value, default and source
  (`env` / `settings` / `default`) as `caps.orchestration`, and a refusal
  names the limit and where to raise it.
- **Workers request** (`general.workers_request`, `general.workers_model`;
  synced): the words Flock mode adds to a prompt to ask the session for
  MindFlock workers (`core/flock_mode.py`). `workers_request` is a template
  whose `{model}` is replaced by `workers_model` (default
  `claude-opus-5-5`); the default request is *"Use MindFlock workers for
  this: spawn as many MindFlock agents as the work needs (model {model}),
  each fenced to disjoint files with a self-contained brief; wait for them,
  review and merge their branches, then report. Do the small connecting
  pieces yourself."* Blank reads as the default, and the default is never
  written to `settings.json`. Owner-only writes (`auth.may_configure`, like
  every synced field: the text reaches an agent's prompt). A save — or one
  adopted from another device by settings sync — re-writes every session's
  `.flock` flag so its next prompt carries the new words. `GET /api/config`
  serves the filled-in text as `flock.request`.
- **Let the agent decide where each prompt goes** (`general.workers_decide`;
  synced; Settings → Agent teams → Workers). What **Workers on every
  prompt** adds. On (the default, and what unset means): the agent places
  each prompt. A small follow-up to what the session is doing, it does
  itself. A large one it splits across workers with the workers request above
  and merges back. A separate idea, one that does not need the branch's
  unfinished work, it starts as its own session with
  `spawn_session(separate=true)`: its own worktree and branch off the base
  branch, never merged into the session's branch ([mcp.md](mcp.md)). So you
  can keep sending ideas to one session and unrelated work still lands on
  separate branches. Off: every prompt carries the workers request, as
  before. **Ask for workers once** always types the workers request itself.
  A save re-writes every `.flock` flag, and the server re-writes them at
  start, so an upgrade's new default words reach sessions already in the
  mode. `GET /api/config` serves `flock.decide` and the mode's words as
  `flock.every_prompt`.
- **Goes as far as** (`repository.*`, synced; Settings → Projects & git):
  `fasttrack_depth` is the rung new batches start on (`commit` · `push` ·
  `pr` · `merge` · `off`; blank = the built-in default).
  `precommit_retry_hooks` is a comma-separated list of pre-commit hook **ids**
  whose failure Goes as far as may retry, then skip with `SKIP=` (test and
  secret-scanning hooks are always refused). `fasttrack_failure_notes`
  (Advanced → the switch that tells the agent when shipping stops, default on) leaves
  the agent a `[MindFlock note …]` saying what failed when a run stops on
  something it can fix — a failed pre-commit hook's own output included, and
  the steps it will still ship by itself — typed at once when the
  agent is idle, then waits for the fix and carries on from it (twice
  per run at most; see [team-runs.md](team-runs.md)). Off, such a stop halts
  the run (see [web-ui.md](web-ui.md)). Only `false` is
  written, and anything other than an explicit `false` reads as on.
- **Heavy-job slots** (`general.heavy_slots`): how many commands wrapped in
  `mindflock slot` run at once on this machine (see
  [cli.md](cli.md#mindflock-slot---pool-name---max-n---timeout-secs---no-wait-memory----cmd-args)).
  Unset (or below 1) means by RAM: 1 below ~32 GB, else 2. Per device — it
  is sized to this machine's memory, so settings sync never carries it.
  `MINDFLOCK_HEAVY_SLOTS` and `--max` win. `mindflock slot` reads the file
  directly on every run (no server, no restart); `GET /api/system/slots`
  reports the effective count and its source. Written through
  `POST /api/settings` (`{"general": {"heavy_slots": 2}}`, owner only); no
  Settings screen shows it yet.
- **Agent memory limits** (`general.agent_memory`): the memory-limited
  systemd user scope every agent launch runs in, and the `gitnexus analyze`
  gate (see [session-engine.md](session-engine.md#before-the-oom-killer-each-agent-in-its-own-memory-limited-scope)).
  Keys, all optional: `enabled` (`false` = neither), per agent `high` /
  `max` / `swap` (default `"30%"` / `"40%"` / `"15%"` of RAM), all agents
  together `fleet_high` / `fleet_max` / `fleet_swap` (`"65%"` / `"75%"` /
  `"40%"`), `agent_low` (`"1G"`: the agent CLI's protected memory, in its
  own group apart from the jobs it runs; `"off"` = one group for both, as
  before), `gitnexus_heap_mb` (4096; `0` = no gate), `gitnexus_at_once`
  (1), `shed_idle` (`true`; `false` = the memory shield never puts idle
  agents to sleep when memory stays critical, see
  [session-engine.md](session-engine.md#memory-shedding-before-it-bricks)),
  `heavy_gate` (`true`: agents' test runs and builds take turns through
  `mindflock slot`, only in sessions that don't ask for permission; in a
  session that asks they run as typed and are counted; `false` = never, see
  [session-engine.md](session-engine.md#heavy-job-gate)) and `test_workers`
  (`0` = a quarter of the CPUs, 1 to 4: the `pytest -n` an agent's run is
  capped at).
  `fleet_high` is the agents' shared ceiling: the share of RAM all agents
  together may use before something is slowed. With the agent/jobs split
  (cgroup v2) the server keeps it by narrowing the jobs groups, and
  `app-mindflock.slice` carries `MemoryHigh` halfway between `fleet_high`
  and `fleet_max`; without the split the slice's `MemoryHigh` is
  `fleet_high` itself and the kernel throttles the agents as one. Sizes are a share of RAM, bytes with a K/M/G/T suffix, or `"off"`;
  anything unreadable reads as the default and is dropped on save. Per
  device, so settings sync never carries it. Read at each launch. Linux
  with a systemd user manager only — elsewhere launches are unchanged.
  `MINDFLOCK_AGENT_SCOPE=0` / `MINDFLOCK_GITNEXUS_GATE=0` turn the two
  halves off; `MINDFLOCK_AGENT_SPLIT=0` keeps the scope but not the split,
  `MINDFLOCK_AGENT_GOVERNOR=0` stops the server moving jobs and narrowing
  them. No Settings screen shows it yet.
- **Phone delivery switches** (`quiet_while_viewing`,
  `push_only_when_away`; Settings → Notifications → More options) — saved in
  the same `notifications.muted_rules` list as default-on rules: on unless
  their id is there. With both on (the default), the phone push stays quiet
  about a session you are looking at and while you are active at the desktop
  (a question still reaches the phone once the desktop is idle). See
  [web-ui.md](web-ui.md) "Quiet while you're looking".
- **Notification rules** (`notifications.muted_rules` / `enabled_rules`,
  Settings → Notifications) — which session events notify you.
  `unattended_failed` (**A scheduled or automatic run didn't succeed**,
  under Schedule; on by default) is one alert per run that a schedule, a
  watched branch, a hook or the ticket pipeline started and that didn't
  succeed, or a due time that passed with no run — with the reason and the
  fix; switching it off silences the toast, the bell row, the OS
  notification and the phone push together, and the older rules that it
  covered (`flight_finished`, `flight_needs_you`, `template_run_failed`)
  speak exactly as before. Its push carries only fixed words, the run's
  name and the device ("… didn't succeed" / "The agent is logged out on
  ethans-mac-mini. Open MindFlock to see why"), whatever `ntfy_agent_words`
  says: it fires with nobody watching, so no agent or command output goes
  to the push server (the full reason is in the app). A route started by hand, Intake included, never
  raises one, nor does a ticket you start from Intake by hand. Its store is
  `<config dir>/unattended.json`
  (`MINDFLOCK_UNATTENDED_FILE` overrides it), with the watchdog's marks in
  `unattended_alive.json` beside it; docs/flights.md "Unattended runs".
  Default-on rules
  are opt-*out* (their id lands in `muted_rules`), noisier ones are opt-*in*
  (`enabled_rules`), so a rule added in a later release starts in the state its
  author intended. A rule's own on/off governs both delivery channels, as it
  did in 0.24; since 1.0 a rule that is on can be off for one channel only,
  saved as `"<rule id>@computer"` or `"<rule id>@phone"` in `muted_rules`
  (Settings → Notifications → What sends one: a switch per group and
  channel, and per rule in each group). A 0.24 file has no such entry, so
  it means exactly what it meant; an older MindFlock ignores the entries and
  sends to both. The ids are stable
  across releases even when a rule's *meaning* is tightened — `session_idle` is
  now labelled **"A session finishes its work and stays idle"** and fires on
  `session.turn_ended` (MindFlock watched the agent work — corroborated by the
  CLI's own hooks or its status line, not just CPU — it has been idle since for
  a dwell sized to that evidence, 12–45 s, and nothing is queued to wake it;
  see [web-api.md](web-api.md)), rather than on the activity
  chip going grey at the end of every assistant turn. An existing opt-in simply
  gets quieter; **no migration is needed**, by hand or otherwise. Since
  2026-10 it is **on by default** (labelled *"A session finishes its work"*) —
  but only for someone who never saved a rule choice: anyone with either list
  non-empty keeps the "off" that absence from `enabled_rules` meant, and its
  toggle then records on in `enabled_rules` and off in `muted_rules`. Every
  rule also carries a one-line `description` for the Settings screen.
  `needs_input` (**A session asks you a question**) covers both ways an agent
  waits on you: a dialog (`session.activity_changed` → `clarify`) and a
  question it asked in plain prose at the end of its turn
  (`session.question` — the rule's `also` list). Its phone push is deduped on
  *what* is asked — one push per dialog id, or per question, for 5 minutes —
  so a second, different dialog right after the first still pushes while the
  same one re-read does not; and a turn that ends on a question pushes only
  the question, not *has finished* as well (while `needs_input` is on).
- **iPhone app push** (`notifications.app_push`, default on;
  `notifications.app_push_relay`, default empty) — the iPhone app's notifications
  through the push relay ([push-relay.md](push-relay.md)). `app_push` is the plain
  off switch (owner decision 69); `app_push_relay` is the relay's base URL, empty
  until a relay is hosted, and with it empty nothing is ever called
  (`MINDFLOCK_PUSH_RELAY` overrides it). The switch counts as on only while both
  hold; off means no request to the relay of any kind. Both are this computer's
  own (never synced).
- **ntfy push** (`notifications.ntfy_enabled` / `_server` / `_topic` / `_token` /
  `_click_url`, Settings → Notifications) — the optional server-side push channel
  that reaches a phone with no browser tab open (see
  [web-ui.md](web-ui.md#notifications-) for the UI and
  [web-api.md](web-api.md) for the endpoints). Off until configured. `_server`
  defaults to the public `https://ntfy.sh`; `_topic` is the address your phone
  subscribes to and, on a public server, the *only* thing keeping strangers out —
  so let the UI generate a random one. `_token` is a secret (masked on read, kept
  on an empty write, and dropped if `_server` is retargeted at a different host).
  `_click_url` is opened when you tap the notification; a `token=` parameter is
  stripped from it, since it is stored on the ntfy server.
  `_agent_words` (**Include the agent's words in pushes**, default on; synced
  like the rest of the channel) is pocket mode: the *has finished* push's
  body is the session's spoken `Say:` line and the *needs you: Question*
  push's body is the dialog's question and command, so a phone that reads
  notifications aloud (iOS Announce Notifications) says something useful. Off
  keeps every body generic — the words would otherwise travel through the
  ntfy server. *A scheduled or automatic run didn't succeed* is generic
  either way (its own fixed words, the run's name and the device): it fires
  with nobody watching. The two pushes' click URL (`/m?s=<title>&voice=1`) and the
  dialog push's one-tap Yes and its No… / Open buttons do not depend on it. With it on, a
  dialog no parser recognizes still says its best-effort question line, and a
  question asked in prose is the body itself. See
  [web-ui.md](web-ui.md#voice-talking-to-a-session) and
  [web-api.md](web-api.md#addon-routes).
- **Question pop-up** (`notifications.ask_popup`, default **on**, Settings →
  Notifications) — whether a session's question (a dialog, or a question its
  turn ended on: the instance rows' `asking`) pops up in the middle of the
  screen. The desktop app follows it; the phone page never opens its
  answer sheet by itself whatever it says (SPEC §6.6.1: it opens on a tap,
  and the phone has push). It is read off
  `GET /api/notify/ntfy` (and `GET /api/voice` for the phone) and saved with
  `POST /api/notify/ntfy {"ask_popup": false}` or `POST /api/settings`
  (owner only). Written to `settings.json` only when off.
- **Questions in plain words** (`notifications.prose_questions`, default
  **off**, Settings → Notifications, under the pop-up switch) — whether a
  reply that ends with a question in plain words counts as the session
  asking at all (the rows' `asking` of kind `question`, the
  `session.question` event, the outbox's question rows, the needs-input
  push). Off, only a real prompt — a permission, a plan approval, Claude's
  question menu — raises a Question. Saved with `POST /api/notify/ntfy
  {"prose_questions": true}`; written to `settings.json` only when on.
- **Voice** (`voice.*`, Settings → Voice) — talking to a session from the
  phone page and the desktop app's mic
  ([web-ui.md](web-ui.md#voice-talking-to-a-session)). The phone page uses its
  own engines unless `stt` / `tts` say server; the desktop app always uses the
  server's (Electron has no working Web Speech recognition). **On a fresh
  install the server's speech is the operating system's own engine** —
  nothing to install, no key: Windows (and WSL, through `powershell.exe`)
  uses .NET `System.Speech` (its recognizer cultures, e.g. `en-US`, and voices
  such as Microsoft David / Zira Desktop), macOS uses `say` and Apple's
  Speech framework (on-device where supported). macOS recognition needs
  Dictation turned on (System Settings → Keyboard → Dictation) — the voice
  does not; `GET /api/voice`'s `system.detail` says so when it is off, and a
  denied Speech Recognition permission (System Settings → Privacy & Security
  → Speech Recognition) the same way. Plain Linux has no built-in engine: there the
  `local` models or an OpenAI-compatible host are the way to server speech.
  `mindflock doctor` lists what this machine has under "Built-in speech".
  Swapping in another engine is optional:
  - `approve_dialogs` (default `true`) — whether a spoken "yes" / "no" may
    answer a permission dialog after its command was read aloud ("always"
    only when said literally). `false`: dialogs are read out, never answered
    by voice. A personal policy, so it is **synced** across your devices.
  - `words` (default `{}` = ours) — the voice keywords, editable in
    Settings → Voice; **the clients, the router and the wake word all read
    it** (`GET /api/voice` serves the effective set as `words`). Kinds and
    defaults: `send` `["over"]` (type the pending words and press Enter, keep
    listening), `end` `["over and out", "over, out"]` (send and stop
    listening), `clear` `["disregard"]` (drop the pending words), `stop`
    `["stop", "stop listening", "mic off", "pause listening", "that's all",
    "done talking"]` (stop listening, typed words stay), `hush` `["stop
    talking", "be quiet", "quiet", "hush", "shut up", "enough"]` (stop
    talking, keep listening) and `wake` `"mindflock"` (one string). Limits:
    each phrase 1–40 characters of letters, digits, spaces, apostrophes and
    commas, at most 6 per kind; `wake` one or two words of letters, 3–20
    characters. Stored normalised (`core.voice_words.normalize`): lower
    case, trimmed, deduplicated, invalid phrases dropped, and a kind left
    empty — or equal to ours — is not written, so it follows the default.
    The router still hears a kept default's variants ("stop the
    microphone", "that's enough") and what the recogniser writes for it
    (`GET /api/voice` adds `words.heard`: "stop listing", "be quite", "ova",
    "this regard", "mind lock" — a table keyed by phrase, so a default you
    keep keeps its forms wherever you put it); a phrase you add is matched
    whole, or a letter off by one shared sound rule (a phonetic key plus an
    edit margin that shrinks with the phrase: "rodger" for "roger", never
    "hover" for "over" — see [Voice words](web-api.md#voice-words)).
    Personal, so **synced** like `approve_dialogs`.
  - `pronounce` (default `[]`) — your own pronunciations, editable in
    Settings → Voice → **Say it as**: an ordered list of `{say, as}` rows
    (`[{"say": "live", "as": "lyve"}, {"say": "mindflock", "as": "mind
    flock"}]`). `say` is a whole word or phrase, matched case-insensitively
    (letters, digits, spaces and `' . + # _ -`); `as` is spoken as written.
    At most 40 rows, 40 characters a side; stored normalised
    (`core.spoken_text.normalize_pronounce`): `say` lower case, both sides
    trimmed, a repeated `say` dropped. **Every voice applies them first** —
    the server inside `POST /api/voice/speak`, the desktop app and the phone
    page before `speechSynthesis` (`GET /api/voice` serves them as
    `pronounce`) — ahead of the built-in shaping (the tech words, the
    heteronyms by context, paths and numbers: `backend/web/core/spoken_text.py`),
    and a caption never shows the respelling. Personal, meant to **sync**
    like `words`.
  - `stt` / `tts` — `"phone"` (default) or `"server"`: which engine the
    **phone page** prefers. Server recognition is what lets an iOS
    home-screen icon hear you (Web Speech recognition exists only in a Safari
    tab). Not a gate: `POST /api/voice/transcribe` / `speak` serve any
    signed-in client (the desktop app's mic included) whenever a backend of
    that kind is ready.
  - `stt_backend` / `tts_backend` — which server backend
    (`backend/web/core/speech.py`): `""` (default) = the first ready one,
    which is the built-in engine wherever it exists; `"system"` = this
    computer's own speech engine (above); `"openai"` = any OpenAI-compatible
    host (OpenAI, Groq, a self-hosted server); `"kokoro"` (voice only) = the
    built-in natural voice, Kokoro-82M on this machine (below, under
    `assistant_voice`); `"local"` = faster-whisper /
    piper on this machine — the optional upgrade (models under
    `~/.mindflock/voice/` or `$MINDFLOCK_VOICE_DIR`, refused while memory is
    low). With `stt_backend = "local"` the recognition models (`stt_model` for a
    phrase sent whole and the accurate pass, the live transcript's — Moonshine
    or `stt_stream_model`, below — `stt_stream_model`'s whisper model for the
    wake word, `stt_final` when it names a third) are loaded 8 s after boot
    and otherwise **only while a listening mode is on** (~1.1 GB): never by
    a status read, but when the wake-word standby turns on (it holds
    a listening lease, `POST /api/voice/listen`, renewed every minute —
    while any page holds one the models stay resident, so a wake is answered
    at once) or when a phrase's stream opens. With nobody listening they are
    idle-unloaded after 30 unused minutes like any model, so the first
    dictation after that waits a few seconds for them: the mic's pill and
    the phone's strip say **Starting the mic…** until the first words come
    back. A piper voice is unloaded after 30 idle minutes. **The voice warms when voice is in use**: at boot (6 s
    after start) only while "Read everything" is on, and on
    `GET /api/voice` unless it carries `?warm=0`. A `local` piper voice is
    loaded, an `openai` host on this machine or network (Voice Lab at
    `http://127.0.0.1:8770/v1`) is asked to say one word with `tts_voice` so
    it loads its model — a remote, paid host never is — and the `system`
    engine is probed. **Voice Lab starts on first use and stops after 10
    idle minutes** (its socket-activated proxy exits after 10 min with no
    connection), so nothing but speech may reach it: every client reads
    `GET /api/voice?warm=0` unless something will be SAID soon — the
    desktop while replies are read out or standby is on, and on a mic press
    only when a reply, a spoken confirmation or "Read everything" will
    follow; the phone page while voice is on with replies or confirmations,
    on Everything, or with standby on; Settings → Voice never (it shows a
    local host as "starts when you use voice", and **Say a test sentence**
    is the one explicit try). Dictation alone never wakes it: recognition
    runs inside the server. The first line after an idle stop takes as
    long as the host needs to start and load its model: the desktop pill
    and the phone's strip say **Starting voice…** once it has taken over a
    second. The server waits up to 90 s for a starting host, in its own
    voice, instead of saying the line with piper or marking the host down
    (a refused connection is still down at once), and the phone lets that
    line's clips take up to 100 s instead of handing it to its own voice.
    Reading the status with `?warm=0` never re-checks a host marked down
    or too slow, so it sends Voice Lab nothing. Only `local` recognition **streams**
    (words appear while the person speaks: `POST /api/voice/stream`,
    `GET /api/voice`'s `server_ready.stt_stream`); with `system` or
    `openai` the mic sends one clip per phrase. The built-in Windows recognizer is
    basic (`GET /api/voice`'s `system.stt_quality`): SAPI 5 desktop
    dictation is the only Windows engine that reads a recorded clip offline,
    so `local` is the accurate one there. **One-click install**: Settings →
    Voice → *Install local models* (`POST /api/voice/install-local`, owner
    only) installs `faster-whisper`, `piper-tts` and `kokoro-onnx` into the interpreter the
    server runs (`uv pip install --python <it>`, or its own pip without
    `uv`), downloads the recognition models (`stt_model`, default
    `small.en` — the English-only twin of `small`; another language's
    `small` downloads on its first phrase — and `stt_stream_model`, default
    `base.en`) into `<voice dir>/whisper/` and the voice (`tts_voice`, default
    `en_US-lessac-medium`) into `<voice dir>/piper/` and the built-in Kokoro
    voice's model into `<voice dir>/models/kokoro/`, then sets
    `stt_backend` to `"local"` (the voice backend is left alone). The
    manual equivalent, from a source checkout, is `uv sync --group voice`
    (the models then download on first use). The install **survives a
    release**: the packages are recorded in `~/.mindflock/voice/packages.json`,
    an engine update carries them through the venv rebuild (`--with` on the
    uv line, `pipx inject` after pipx — the Database explorer's drivers ride
    the same way), and a rebuild that dropped them is healed at the next boot
    or `GET /api/voice` (the Settings screen shows that reinstall as a running
    install). Settings → Voice offers the install right where recognition is
    reported not ready, under *Try it*, as well as under *Recognition*.
  - `assistant_model` / `assistant_talk` / `assistant_voice` — the
    **voice assistant** (talking to MindFlock itself: "MindFlock, …"):
    the model that maps a request to the app's actions (blank =
    `claude-haiku-5-5`); how much it says aloud — `"quiet"` (only questions,
    confirmations and errors are spoken; the rest is captions), `"brief"`
    (blank, the default: also its answers; what it just did is a chime and a
    caption, never words) or `"chatty"` (also says what it did); and its
    voice, a Kokoro voice id (blank = `af_heart`; the English ones:
    `af_heart`, `af_bella`, `af_nicole`, `am_michael`, `am_fenrir`,
    `am_puck`, `bf_emma`, `bm_george` …, listed by `GET
    /api/voice/voices?engine=kokoro`). The assistant speaks through `POST
    /api/voice/speak` with `"as": "assistant"`: the **built-in Kokoro
    voice** (Kokoro-82M, int8 ONNX, ~120 MB on disk and ~270 MB in memory
    once loaded; about 1 s to load and a real-time factor of ~0.3–0.4 on a
    laptop CPU with 2 ONNX threads — `$MINDFLOCK_KOKORO_THREADS` changes
    that), whichever `tts_backend` is configured; until Kokoro is installed
    (Settings → Voice → *Assistant* → *Install the built-in voice*, `POST
    /api/voice/install-local {"what": "kokoro"}`, or the local-models
    install, which includes it) it falls back to the normal voice. Kokoro is
    also a regular voice backend (`tts_backend = "kokoro"`, voice `tts_voice`
    when it names a Kokoro voice, else `assistant_voice`) and the first local
    fallback when the configured voice is down, ahead of piper. Like the
    other local models it is refused while memory is low and unloaded after
    30 idle minutes; `GET /api/voice?assistant=1` loads it ahead of the first
    reply. Its package, `kokoro-onnx`, rides the same release-survival record
    as the local models. **Licenses**: `kokoro-onnx` is MIT and the Kokoro-82M
    weights are Apache-2.0; text becomes phonemes through `phonemizer`
    (GPL-3.0-or-later) and espeak-ng (GPL-3.0, its library and data bundled
    in the `espeakng-loader` wheels for Linux, macOS and Windows, so no
    system package is needed) — the same espeak-ng piper uses. None of them
    ships inside MindFlock: they are installed on request into the
    server's environment. This machine's, never synced (like the backends).
  - `stt_url` / `tts_url` — base URL of a compatible host (blank =
    `https://api.openai.com/v1`); `stt_model` / `tts_model` / `tts_voice` —
    the model and voice names it wants (blank = `gpt-transcribe`,
    `gpt-4o-mini-tts`, `alloy`; for the local backend the whisper size,
    default `small.en` for English (`lang` empty or `en*`) and `small` for
    any other language — a size you name is used as is in every language;
    an install from before `small.en` keeps `small` and downloads
    `small.en` in the background on its first warm or phrase, switching
    once it lands — and the piper voice, default `en_US-lessac-medium` —
    the fields are shared, so a name that is not a faster-whisper size or a
    piper voice (`whisper-1`, `Microsoft Zira Desktop`) reads as the default
    there; `stt_stream_model` — the live transcript's engine on `local`:
    blank = **Moonshine** `tiny-streaming` for English when it is installed
    (`moonshine-voice` and its model, ~200 MB: Settings → Voice → *Install
    fast recognition (Moonshine, ~200 MB)*, `POST /api/voice/install-local
    {"what": "moonshine"}`; it changes no setting) — a true streaming model
    that hears the live words and the control words ("over", the stop
    phrases, a session's name) ~30 ms after they are said, while the
    accurate pass (`stt_final`) still writes every phrase's final text —
    Moonshine's words are never typed: a phrase that pass does not write
    types nothing and the mic says to say it again; a
    phrase that is only a control phrase is acted on at once, on
    Moonshine's words — else
    `base.en`, and `base` for any other language (Moonshine is English
    only); `"moonshine"` asks for Moonshine explicitly (still whisper while
    it is not installed, and for other languages); any faster-whisper size
    or `org/repo` id keeps that whisper model (~5× faster than `small` on a
    CPU at a small accuracy cost; any other name reads as the default).
    `GET /api/voice`'s `stream_engine` / `stream_label` say which is live,
    Settings → Voice shows it as *Live words: Moonshine* or *Live words:
    Whisper base.en*, and `mindflock doctor --all` warns (*Fast
    recognition*) while local recognition is on without Moonshine;
    `stt_final` — **the balance
    between speed and accuracy**: the live transcript types the fast
    model's words as the person speaks, then at the end of the phrase the
    accurate pass re-decodes the whole phrase and corrects it (blank = with
    `stt_model`, i.e. `small.en` for English and `small` otherwise —
    prompted with the message dictated before the phrase, the stream's
    `context`: the pass is ~1.1–1.3 s on an 8-core CPU
    whatever the phrase's length, started once 0.5 s of quiet follows the speech so the
    correction usually lands within a second of the person stopping; it is
    skipped only under 0.2 s of speech, so a lone "stop" is still corrected,
    and waited for at most 1.5 s, after which whisper's fast words stand —
    with Moonshine live, nothing of the phrase is typed; `"off"`
    = no accurate pass — fastest, whisper's fast words stand; with Moonshine
    live, dictation types nothing at all (only the control words work:
    Settings → Voice's *Live words* row says so and turns it back on); any faster-whisper size
    or `org/repo` id = that model, e.g. `medium.en` for more accuracy at
    more delay; a non-size name reads as blank). A third model is loaded and
    kept resident with the other two. The wake word ("MindFlock") is judged
    on the fast model. All three this machine's, never synced;
    for
    `system`, `tts_voice` is the OS voice name — `Microsoft Zira Desktop` on
    Windows, `Samantha` on macOS — and a name the OS does not have falls back
    to its default voice).
  - `stt_api_key` / `tts_api_key` — secrets (masked on read as `•••set`,
    kept on an empty write; `POST /api/voice/clear-key {kind}` forgets one).
    **A local host needs none**: with the URL on this machine or a private
    network (loopback, `localhost`, a `.local` / `.ts.net` name, an RFC 1918
    address, or any plain `http://` host) the `openai` backends are ready
    without a key and send no bearer header — so your own model server that
    speaks the OpenAI shape (Voice Lab's `/v1/audio/speech`, Kokoro-FastAPI,
    openedai-speech, a local whisper server) plugs in as *OpenAI-compatible
    host* with just its URL, and swapping models is a matter of its `model`
    / `voice` fields.

  Everything but `approve_dialogs` and `words` names **this** machine's backends and keys
  and stays local (never synced). Read on every call, so a save applies at
  once. Written through `POST /api/settings` (`{"voice": {"stt": "server"}}`,
  owner only); `GET /api/voice` reports the effective state plus the server's
  readiness verdict. See [web-api.md](web-api.md#voice-talking-to-a-session-from-the-phone).

The whole `notifications` group as it lands in `settings.json`:

```jsonc
"notifications": {
  "muted_rules": ["pr_closed"],          // default-on rules switched OFF
  "enabled_rules": ["session_idle"],     // default-off rules switched ON (id is stable)
  "ntfy_enabled": true,
  "ntfy_server": "https://ntfy.sh",      // omitted = the public default
  "ntfy_topic": "mindflock-xTPq…",       // on a public server this IS the credential
  "ntfy_token": "tk_…",                  // secret: masked on read as "•••set"
  "ntfy_click_url": "https://box.tailnet.ts.net/m",
  "ntfy_agent_words": false,             // only written when OFF (pocket mode is the default)
  "ask_popup": false                     // only written when OFF (the question pop-up is the default)
}
```

And the `voice` group, with every field at its default left out the same way
(`approve_dialogs` is written only when `false`, `stt` / `tts` only when
`"server"`, the strings only when set, `words` only the kinds you changed):

```jsonc
"voice": {
  "stt": "server",                       // recognition on a server backend
  "stt_backend": "openai",               // "" = whichever is ready (the built-in engine first), "system", "openai", "local"
  "stt_url": "https://api.groq.com/openai/v1",   // any OpenAI-compatible host; blank = api.openai.com
  "stt_api_key": "gsk_…",                // pragma: allowlist secret — an example; masked on read as "•••set"
  "stt_model": "whisper-large-v3-turbo", // the host's model name; a whisper size ("small") for "local"
  "tts": "server",
  "tts_backend": "local",                // piper on this machine; "kokoro" = the built-in natural voice
  "tts_voice": "en_US-lessac-medium",    // the piper voice; a host's voice name ("alloy") for "openai"
  "approve_dialogs": false,              // dialogs are read out, never answered by voice
  "assistant_talk": "quiet",             // the voice assistant: "quiet" | "brief" (blank) | "chatty"
  "assistant_voice": "bm_george",        // its Kokoro voice; blank = af_heart
  "words": {"send": ["send it"], "wake": "jarvis"}   // the rest stay ours
}
```

**Absent means default, not corrupt.** Every key here is omitted from the written
file when its value is falsy (`NotificationSettings.to_dict` writes only what is
set), so a freshly-configured install shows `"notifications": {"ntfy_enabled":
true, "ntfy_topic": "…"}` and nothing else — no empty strings, no `false`. A group
missing entirely means "all defaults". Editing the file by hand works, but the
server caches the store per process, so a hand edit needs a restart to be seen.
